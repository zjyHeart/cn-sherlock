import json
from pathlib import Path

from cnsherlock.models import AccountCandidate, CheckResult, CheckStatus, ScanReport, TrackType
from cnsherlock.reporter import export_csv, export_html, export_json, export_markdown


def _sample_report() -> ScanReport:
    return ScanReport(
        query="测试品牌",
        keywords=["开源"],
        generated_at="2026-11-30 18:40:00 CST",
        total_sites=2,
        summary={"found": 1, "candidate": 1, "not_found": 0, "manual_check": 0, "error": 0},
        results=[
            CheckResult(
                site_id="gitee",
                site_name="Gitee 码云",
                category="开发者社区",
                track=TrackType.DIRECT,
                status=CheckStatus.FOUND,
                query="测试品牌",
                profile_url="https://gitee.com/test",
                manual_search_url="https://search.gitee.com/?q=test",
                candidates=[
                    AccountCandidate(
                        display_name="测试品牌",
                        url="https://gitee.com/test",
                        bio="开源项目主页",
                        match_score=95.0,
                        matched_keywords=["开源"],
                        source="direct_profile",
                    )
                ],
                confidence=95.0,
                elapsed_ms=120,
                message="公开主页可访问",
            ),
            CheckResult(
                site_id="xiaohongshu",
                site_name="小红书",
                category="主流社交",
                track=TrackType.SEARCH,
                status=CheckStatus.CANDIDATE,
                query="测试品牌",
                profile_url="https://www.xiaohongshu.com/user/profile/123",
                manual_search_url="https://www.xiaohongshu.com/search_result?keyword=test",
                candidates=[
                    AccountCandidate(
                        display_name="测试品牌官方",
                        url="https://www.xiaohongshu.com/user/profile/123",
                        bio="分享日常",
                        match_score=45.0,
                        source="bing_dork",
                    )
                ],
                confidence=45.0,
                elapsed_ms=340,
                message="聚合到 1 条候选线索",
            ),
        ],
    )


def test_all_exporters(tmp_path: Path):
    report = _sample_report()

    json_path = export_json(report, tmp_path / "out.json")
    csv_path = export_csv(report, tmp_path / "out.csv")
    md_path = export_markdown(report, tmp_path / "out.md")
    html_path = export_html(report, tmp_path / "out.html")

    assert json.loads(json_path.read_text(encoding="utf-8"))["query"] == "测试品牌"
    assert "Gitee 码云" in csv_path.read_text(encoding="utf-8-sig")
    assert "# cn-sherlock 查重与自查报告" in md_path.read_text(encoding="utf-8")
    html_text = html_path.read_text(encoding="utf-8")
    assert "测试品牌官方" in html_text
    assert "命中：开源" in html_text


def test_html_escapes_external_text_and_filters_links(tmp_path):
    report = _sample_report()
    item = report.results[0]
    item.candidates[0].display_name = "<b>示例</b>"
    item.candidates[0].url = "javascript:void(0)"
    item.profile_url = "file:///example"
    item.manual_search_url = "data:text/plain,test"
    html = export_html(report, tmp_path / "out.html").read_text(encoding="utf-8")
    assert "&lt;b&gt;示例&lt;/b&gt;" in html
    assert "<b>示例</b>" not in html
    for url in (item.candidates[0].url, item.profile_url, item.manual_search_url):
        assert url not in html
    assert report.results[1].profile_url in html


def test_html_keeps_avatars_offline(tmp_path):
    report = _sample_report()
    report.results[0].candidates[0].avatar_url = "https://example.org/avatar.png"
    html = export_html(report, tmp_path / "out.html").read_text(encoding="utf-8")
    assert "https://example.org/avatar.png" not in html
