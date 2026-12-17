from __future__ import annotations

import asyncio
import os
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.prompt import Prompt
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from cnsherlock import __version__
from cnsherlock.engine import ScanEngine, build_report
from cnsherlock.models import CheckStatus, STATUS_LABELS, TrackType
from cnsherlock.registry import BUILTIN_RULES_DIR, load_rules, load_rules_from_file
from cnsherlock.settings import Settings, config_path, load_settings
from cnsherlock.reporter import export_csv, export_html, export_json, export_markdown

app = typer.Typer(
    name="cnsherlock",
    help="面向中国大陆社交与技术平台的开源品牌/ID 查重与隐私自查工具（混合检索引擎）。",
    no_args_is_help=False,
)
console = Console()

STATUS_STYLES: dict[CheckStatus, str] = {
    CheckStatus.FOUND: "bold green",
    CheckStatus.CANDIDATE: "bold yellow",
    CheckStatus.MANUAL_CHECK: "cyan",
    CheckStatus.NOT_FOUND: "dim",
    CheckStatus.ERROR: "red",
}


def _settings() -> Settings:
    try:
        return load_settings()
    except (OSError, ValueError, yaml.YAMLError) as exc:
        typer.echo(f"配置读取失败 {config_path()}  {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command()
def doctor() -> None:
    """检查本地配置、内置规则、模板和输出目录。"""
    from cnsherlock.web import home_template, history_path
    from cnsherlock.reporter import report_template

    settings = _settings()
    typer.echo(f"Python {sys.version.split()[0]} · cn-sherlock {__version__}")
    typer.echo(f"配置 {config_path()}  超时 {settings.timeout:g} 秒")
    try:
        rules = load_rules()
        if not rules:
            raise ValueError("缺少内置规则")
        report_template()
        home_template()
        for directory in (settings.report_dir, history_path().parent):
            parent = directory.resolve()
            while not parent.exists():
                parent = parent.parent
            if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
                raise OSError(f"无法写入 {directory}")
        typer.echo(f"{len(rules)} 条规则，报告与网页模板正常，输出目录 {settings.report_dir.resolve()}")
    except Exception as exc:
        typer.echo(f"诊断失败 {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command()
def web(no_open: bool = typer.Option(False, "--no-open", help="仅显示本机地址")) -> None:
    """启动本地网页，按 Ctrl+C 停止。"""
    from cnsherlock.web import serve

    try:
        serve(_settings(), not no_open)
    except OSError as exc:
        typer.echo(f"启动失败 {exc}", err=True)
        raise typer.Exit(1) from exc


def _report_path(prefix: str = "report") -> Path:
    return _settings().report_dir / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S_%f}.html"


@app.callback(invoke_without_command=True)
def menu(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand:
        return
    if not sys.stdin.isatty():
        typer.echo(ctx.get_help())
        return
    console.print("[bold]cn-sherlock[/bold]   1 品牌查重与隐私自查   2 查看平台   3 校验规则   0 退出")
    choice = Prompt.ask("选择操作", choices=["1", "2", "3", "0"], default="1")
    if choice == "2":
        sites(track=None, category=None, rules_file=None)
    elif choice == "3":
        validate(path=None)
    elif choice == "1":
        query = typer.prompt("输入自己的用户名或品牌名").strip()
        direct = load_rules(tracks=[TrackType.DIRECT])
        console.print("直连会将查询词发送到支持该名称的平台：" + "、".join(r.name for r in direct))
        mode = Prompt.ask(
            "1 仅生成本地复核清单   2 直连及复核清单   3 直连并将查询词发送给 Bing",
            choices=["1", "2", "3"], default="2",
        )
        args = ["check", "--html", str(_report_path())]
        if mode == "1":
            args.extend(["--track", "search"])
        if mode != "3":
            args.append("--no-live-search")
        if typer.confirm("完成后打开报告？", default=True):
            args.append("--open")
        code = app(args=[*args, "--", query], standalone_mode=False)
        if code:
            raise typer.Exit(code)


@app.command()
def version() -> None:
    """显示当前版本号。"""
    console.print(f"cn-sherlock [bold cyan]{__version__}[/bold cyan]")


@app.command()
def sites(
    track: Optional[str] = typer.Option(None, "--track", help="按轨道过滤：direct / search"),
    category: Optional[str] = typer.Option(None, "--category", help="按分类过滤，如 开发者社区 / 主流社交"),
    rules_file: Optional[list[Path]] = typer.Option(None, "--rules", help="加载自定义 YAML 规则文件"),
) -> None:
    """列出当前支持的所有平台及探测轨道。"""
    track_filter = [TrackType(track)] if track else None
    cat_filter = [category] if category else None
    loaded = load_rules(extra_rule_files=rules_file, categories=cat_filter, tracks=track_filter)

    table = Table(title=f"已加载平台清单（共 {len(loaded)} 个）")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("平台名称", style="bold")
    table.add_column("分类")
    table.add_column("轨道")
    table.add_column("中文支持")
    table.add_column("说明", style="dim")

    for r in loaded:
        track_str = "A · 公开直连" if r.track == TrackType.DIRECT else "B · 搜索聚合"
        zh_str = "是" if r.supports_chinese else "仅英文/数字"
        table.add_row(r.id, r.name, r.category, track_str, zh_str, r.notes)

    console.print(table)


@app.command()
def validate(
    path: Optional[Path] = typer.Argument(None, help="要校验的 YAML 规则文件（省略则校验所有内置规则）"),
) -> None:
    """校验站点规则 YAML 文件格式是否正确（用于社区贡献 PR 检查）。"""
    files = [path] if path else sorted(BUILTIN_RULES_DIR.glob("*.yaml"))
    total = 0
    for f in files:
        try:
            rules = load_rules_from_file(f)
            console.print(f"[green]✓[/green] {f.name}: 校验通过（{len(rules)} 条规则）")
            total += len(rules)
        except Exception as exc:
            console.print(f"[red]✗[/red] {f}: 校验失败 -> {exc}")
            raise typer.Exit(code=1)
    console.print(f"\n[bold green]全部校验通过[/bold green]，共 {total} 条站点规则。")


@app.command()
def check(
    query: str = typer.Argument(..., help="待查重的用户名、昵称或品牌名"),
    keyword: Optional[list[str]] = typer.Option(
        None, "-k", "--keyword", help="辅助消歧关键词（可多次指定，如 -k 独立开发 -k 上海）"
    ),
    track: str = typer.Option("all", "--track", help="选择轨道：all / direct / search"),
    site: Optional[list[str]] = typer.Option(None, "--site", help="仅检测指定站点 ID 或名称（可多次指定）"),
    category: Optional[list[str]] = typer.Option(None, "--category", help="仅检测指定分类（可多次指定）"),
    rules_file: Optional[list[Path]] = typer.Option(None, "--rules", help="附加自定义 YAML 规则文件"),
    search_provider: str = typer.Option("bing", "--search-provider", help="轨道 B 搜索引擎：bing / ddg"),
    no_live_search: bool = typer.Option(
        False, "--no-live-search", help="关闭轨道 B 在线搜索，仅生成官方直达复核链接（极速模式）"
    ),
    concurrency: int = typer.Option(8, "--concurrency", min=1, max=20, help="轨道 A 并发数（默认 8，温和限流）"),
    timeout: Optional[float] = typer.Option(None, "--timeout", min=0.01, help="单次请求超时秒数"),
    proxy: Optional[str] = typer.Option(None, "--proxy", help="可选 HTTP/SOCKS5 代理地址"),
    html_out: Optional[Path] = typer.Option(None, "--html", help="导出离线可交互 HTML 报告路径"),
    json_out: Optional[Path] = typer.Option(None, "--json", help="导出 JSON 报告路径"),
    csv_out: Optional[Path] = typer.Option(None, "--csv", help="导出 CSV 报告路径"),
    md_out: Optional[Path] = typer.Option(None, "--md", help="导出 Markdown 报告路径"),
    open_browser: bool = typer.Option(False, "--open", help="生成 HTML 报告后自动在浏览器中打开"),
) -> None:
    """执行双轨查重与隐私自查。"""
    query = query.strip()
    if not query:
        raise typer.BadParameter("查询名称不能为空")
    if track == "all":
        tracks = None
    elif track in ("direct", "search"):
        tracks = [TrackType(track)]
    else:
        console.print("[red]错误：--track 仅支持 all / direct / search[/red]")
        raise typer.Exit(code=2)

    rules = load_rules(
        extra_rule_files=rules_file,
        sites=site,
        categories=category,
        tracks=tracks,
    )
    if not rules:
        console.print("[yellow]未匹配到任何启用的站点规则，请检查过滤条件。[/yellow]")
        raise typer.Exit(code=1)

    console.print(
        f"\n[bold]cn-sherlock[/bold] 开始检测：[bold cyan]{query}[/bold cyan] "
        f"（共 {len(rules)} 个站点，轨道：{track}）"
    )
    if keyword:
        console.print(f"辅助消歧词：[yellow]{'、'.join(keyword)}[/yellow]")

    engine = ScanEngine(
        timeout=timeout if timeout is not None else _settings().timeout,
        max_concurrency=concurrency,
        search_provider=search_provider,
        enable_live_search=not no_live_search,
        proxy=proxy,
    )

    completed = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("正在探测公开信息...", total=len(rules))

        def _on_result(_res) -> None:
            completed.append(_res)
            progress.advance(task_id, 1)

        try:
            report = asyncio.run(engine.scan(query=query, rules=rules, keywords=keyword, on_result=_on_result))
        except KeyboardInterrupt:
            if not completed:
                raise typer.Exit(130)
            report = build_report(query, completed, keyword)
            report.interrupted = True
            if html_out is None:
                html_out = _report_path("partial")
            open_browser = False
            console.print(f"已中断，仅保留完成的 {len(completed)}/{len(rules)} 项。")

    # 渲染终端结果汇总表
    table = Table(title=f"检测结果：{report.query}")
    table.add_column("平台", style="bold")
    table.add_column("轨道", style="dim", no_wrap=True)
    table.add_column("状态", no_wrap=True)
    table.add_column("匹配分", justify="right", no_wrap=True)
    table.add_column("线索 / 链接")

    for r in report.results:
        style = STATUS_STYLES.get(r.status, "")
        status_text = f"[{style}]{STATUS_LABELS[r.status]}[/{style}]"
        track_short = "A·直连" if r.track == TrackType.DIRECT else "B·搜索"
        conf_str = f"{r.confidence:.0f}" if r.confidence > 0 else "-"
        detail = r.profile_url or r.manual_search_url or r.message
        if r.candidates and r.candidates[0].matched_keywords:
            kws = ",".join(r.candidates[0].matched_keywords)
            detail = f"{detail}  [yellow](命中: {kws})[/yellow]"
        table.add_row(r.site_name, track_short, status_text, conf_str, detail)

    console.print(table)
    console.print(
        f"汇总：[green]已占用 {report.summary['found']}[/green] ｜ "
        f"[yellow]疑似重名 {report.summary['candidate']}[/yellow] ｜ "
        f"[cyan]需人工确认 {report.summary['manual_check']}[/cyan] ｜ "
        f"[dim]未发现 {report.summary['not_found']}[/dim] ｜ "
        f"[red]异常 {report.summary['error']}[/red]"
    )

    if html_out is None and open_browser:
        html_out = _report_path()

    if html_out:
        path = export_html(report, html_out)
        console.print(f"[green]✓[/green] 已生成离线交互 HTML 报告：{path.resolve()}")
        if open_browser:
            webbrowser.open(path.resolve().as_uri())
    if json_out:
        path = export_json(report, json_out)
        console.print(f"[green]✓[/green] 已导出 JSON：{path.resolve()}")
    if csv_out:
        path = export_csv(report, csv_out)
        console.print(f"[green]✓[/green] 已导出 CSV：{path.resolve()}")
    if md_out:
        path = export_markdown(report, md_out)
        console.print(f"[green]✓[/green] 已导出 Markdown：{path.resolve()}")

    if report.interrupted:
        raise typer.Exit(130)


if __name__ == "__main__":
    app()
