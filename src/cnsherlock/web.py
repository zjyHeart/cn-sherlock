import asyncio
import sqlite3
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from jinja2 import Environment, FileSystemLoader, Template

from cnsherlock.engine import ScanEngine
from cnsherlock.models import ScanReport, TrackType
from cnsherlock.registry import load_rules
from cnsherlock.reporter import TEMPLATES_DIR, render_html
from cnsherlock.settings import Settings, config_path


def home_template() -> Template:
    return Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=True).get_template("home.html.j2")


def history_path() -> Path:
    return config_path().parent / "history.sqlite3"


def history(sql: str, params: tuple = ()) -> list:
    path = history_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "name TEXT, created TEXT, report TEXT)")
        return db.execute(sql, params).fetchall()


class LocalServer(ThreadingHTTPServer):
    def __init__(self, settings: Settings):
        self.settings = settings
        super().__init__(("127.0.0.1", settings.port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server: LocalServer

    def log_message(self, *args):
        pass

    def reply(self, html: str, status: int = 200):
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.reply("仅允许本机访问", 403)
        try:
            if self.path == "/":
                rows = history("SELECT id,name,created FROM reports ORDER BY id DESC") if history_path().exists() else []
                return self.reply(home_template().render(rows=rows))
            if self.path.startswith("/report/") and history_path().exists():
                rows = history("SELECT report FROM reports WHERE id=?", (self.path[8:],))
                if rows:
                    return self.reply(render_html(ScanReport.model_validate_json(rows[0][0])))
        except (ValueError, OSError, sqlite3.Error):
            return self.reply("无法读取本地历史，请检查配置目录和数据库。", 500)
        self.reply("未找到该报告", 404)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.host or
                self.headers.get("Origin") != "http://" + self.server.host):
            return self.reply("请从本机首页操作", 403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8192:
                return self.reply("请检查输入长度", 400)
            form = parse_qs(self.rfile.read(size).decode("utf-8"))
            if self.path == "/remove":
                history("DELETE FROM reports WHERE id=?", (form["id"][0],))
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
                return
            if self.path != "/check":
                return self.reply("请求地址无效", 404)
            query = form["query"][0].strip()
            mode = form["mode"][0]
            if not 1 <= len(query) <= 128 or mode not in ("offline", "direct", "live"):
                return self.reply("请检查查询名称和模式", 400)
        except (KeyError, ValueError):
            return self.reply("请填写查询名称和模式", 400)
        engine = ScanEngine(timeout=self.server.settings.timeout, enable_live_search=mode == "live")
        rules = load_rules(tracks=[TrackType.SEARCH] if mode == "offline" else None)
        report = asyncio.run(engine.scan(query, rules))
        html = render_html(report)
        if "save" in form:
            try:
                history("INSERT INTO reports (name,created,report) VALUES (?,?,?)",
                        (query, report.generated_at, report.model_dump_json()))
            except (OSError, sqlite3.Error):
                html = html.replace("<body>", "<body><p>历史保存失败，请下载本次报告。</p>", 1)
        self.reply(html)


def serve(settings: Settings, open_browser: bool):
    with LocalServer(settings) as server:
        url = "http://" + server.host + "/"
        print(f"{url}  Ctrl+C 停止", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
