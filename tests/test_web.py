from threading import Thread

import httpx
from typer.testing import CliRunner

from cnsherlock.cli import app
from cnsherlock.settings import Settings, load_settings
from cnsherlock.web import LocalServer, history_path


def test_settings_and_doctor(tmp_path, monkeypatch):
    config = tmp_path / "config.yaml"
    monkeypatch.setenv("CNSHERLOCK_CONFIG", str(config))
    config.write_text("report_dir: saved", encoding="utf-8")
    assert load_settings().report_dir == tmp_path / "saved"
    assert CliRunner().invoke(app, ["doctor"]).exit_code == 0
    config.write_text("port: 65536", encoding="utf-8")
    assert CliRunner().invoke(app, ["doctor"]).exit_code == 1


def test_local_history(tmp_path, monkeypatch):
    monkeypatch.setenv("CNSHERLOCK_CONFIG", str(tmp_path / "config.yaml"))
    with LocalServer(Settings()) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = "http://" + server.host
            with httpx.Client(base_url=origin, trust_env=False) as client:
                assert client.get("/").status_code == 200
                form = {"query": "<demo>", "mode": "offline"}
                assert client.post("/check", data=form).status_code == 403
                client.headers["Origin"] = origin
                report = client.post("/check", data=form)
                assert "&lt;demo&gt;" in report.text
                assert not history_path().exists()
                assert client.post("/check", data={**form, "save": "on"}).is_success
                assert "&lt;demo&gt;" in client.get("/").text
                assert "导出脱敏汇总" in client.get("/report/1").text
                assert client.post("/remove", data={"id": 1}).status_code == 303
                assert client.get("/report/1").status_code == 404
        finally:
            server.shutdown()
            thread.join()
