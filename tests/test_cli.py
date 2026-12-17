from unittest.mock import Mock

from typer.testing import CliRunner

from cnsherlock.cli import app
from cnsherlock.engine import ScanEngine
from cnsherlock.models import CheckResult, CheckStatus


runner = CliRunner()


def test_non_interactive_help():
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "check" in result.output


def test_offline_menu(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("cnsherlock.cli.sys", Mock())
    result = runner.invoke(app, [], input="1\n测试品牌\n1\nn\n")
    assert result.exit_code == 0, result.output
    report, = (tmp_path / "reports").glob("report_*.html")
    assert "测试品牌" not in report.name
    assert "测试品牌" in report.read_text(encoding="utf-8")


def test_interrupted_scan(tmp_path, monkeypatch):
    async def interrupt(self, query, rules, keywords, on_result):
        rule = rules[0]
        on_result(CheckResult(
            site_id=rule.id, site_name=rule.name, category=rule.category,
            track=rule.track, status=CheckStatus.MANUAL_CHECK, query=query,
        ))
        raise KeyboardInterrupt

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ScanEngine, "scan", interrupt)
    result = runner.invoke(app, ["check", "demo"])
    assert result.exit_code == 130, result.output
    report, = (tmp_path / "reports").glob("partial_*.html")
    html = report.read_text(encoding="utf-8")
    assert "已中断" in html
    assert html.count('data-site="') == 1
