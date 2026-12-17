import httpx
import pytest
import respx

from cnsherlock.engine import ScanEngine
from cnsherlock.registry import load_rules
from cnsherlock.models import CheckStatus, SiteRule, TrackType


@pytest.mark.asyncio
async def test_dual_track_engine_direct_and_search():
    rules = [
        SiteRule(
            id="demo_found",
            name="开放社区A",
            category="开发者社区",
            track=TrackType.DIRECT,
            supports_chinese=False,
            url_template="https://example.com/u/{query}",
            manual_search_url="https://example.com/search?q={query_quoted}",
        ),
        SiteRule(
            id="demo_404",
            name="开放社区B",
            category="开发者社区",
            track=TrackType.DIRECT,
            supports_chinese=False,
            url_template="https://notfound.example.com/{query}",
        ),
        SiteRule(
            id="demo_wall",
            name="登录墙站点",
            category="问答与内容",
            track=TrackType.DIRECT,
            supports_chinese=False,
            url_template="https://wall.example.com/{query}",
            login_wall_indicators=["请先登录"],
        ),
        SiteRule(
            id="demo_search",
            name="主流社交平台",
            category="主流社交",
            track=TrackType.SEARCH,
            supports_chinese=True,
            dork_query='site:social.example.com "{query}"',
            manual_search_url="https://social.example.com/search?q={query_quoted}",
        ),
    ]

    bing_mock_html = """
    <html><body>
      <li class="b_algo">
        <h2><a href="https://unrelated.example.org/mybrand">无关域名结果</a></h2>
        <div class="b_caption"><p>搜索引擎放宽条件返回的噪声</p></div>
      </li>
      <li class="b_algo">
        <h2><a href="https://social.example.com/user/1001">mybrand 官方号</a></h2>
        <div class="b_caption"><p>专注开源工具与品牌建设</p></div>
      </li>
    </body></html>
    """

    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://example.com/u/mybrand").mock(
            return_value=httpx.Response(
                200,
                text="""
                <html><head>
                  <meta property="og:title" content="mybrand 的主页" />
                  <meta property="og:description" content="开源工具作者" />
                </head><body>ok</body></html>
                """,
            )
        )
        mock.get("https://notfound.example.com/mybrand").mock(return_value=httpx.Response(404))
        mock.get("https://wall.example.com/mybrand").mock(
            return_value=httpx.Response(200, text="<html><body>请先登录以查看更多</body></html>")
        )
        mock.get(url__startswith="https://cn.bing.com/search").mock(
            return_value=httpx.Response(200, text=bing_mock_html)
        )

        engine = ScanEngine(search_delay=0.0, search_provider="bing")
        async with httpx.AsyncClient() as client:
            report = await engine.scan("mybrand", rules, keywords=["开源"], client=client)

    by_id = {r.site_id: r for r in report.results}
    assert by_id["demo_found"].status == CheckStatus.FOUND
    assert by_id["demo_found"].candidates[0].matched_keywords == ["开源"]
    assert by_id["demo_404"].status == CheckStatus.NOT_FOUND
    assert by_id["demo_wall"].status == CheckStatus.MANUAL_CHECK
    assert by_id["demo_search"].status == CheckStatus.CANDIDATE
    assert len(by_id["demo_search"].candidates) == 1
    assert by_id["demo_search"].candidates[0].url == "https://social.example.com/user/1001"
    assert report.summary["found"] == 1
    assert report.summary["candidate"] == 1
    assert report.summary["manual_check"] == 1
    assert report.summary["not_found"] == 1


@pytest.mark.asyncio
async def test_chinese_query_skips_ascii_only_direct_site():
    rule = SiteRule(
        id="gitee",
        name="Gitee 码云",
        track=TrackType.DIRECT,
        supports_chinese=False,
        url_template="https://gitee.com/{query}",
        manual_search_url="https://search.gitee.com/?q={query_quoted}&type=user",
    )
    engine = ScanEngine()
    async with httpx.AsyncClient() as client:
        report = await engine.scan("中文昵称测试", [rule], client=client)

    assert report.results[0].status == CheckStatus.MANUAL_CHECK
    assert "search.gitee.com" in (report.results[0].manual_search_url or "")


@pytest.mark.parametrize("body", ["", "   ", "<html><body><script>init()</script></body></html>"])
async def test_empty_profiles_need_review(body):
    rules = load_rules(tracks=[TrackType.DIRECT])
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    async with httpx.AsyncClient(transport=transport) as client:
        report = await ScanEngine().scan("demo", rules, client=client)
    assert report.summary["manual_check"] == len(rules) > 0
    assert all(not item.candidates and not item.confidence for item in report.results)


@pytest.mark.parametrize("extract", [True, False])
async def test_missing_title_does_not_score_query_as_name(extract):
    rule = SiteRule(
        id="demo", name="Demo", track=TrackType.DIRECT,
        url_template="https://example.org/{query}", extract_bio_meta=extract,
        found_indicators=["profile"],
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="<p>profile</p>"))
    async with httpx.AsyncClient(transport=transport) as client:
        report = await ScanEngine().scan("demo", [rule], client=client)
    result = report.results[0]
    assert result.status == CheckStatus.FOUND
    assert result.candidates[0].display_name == ""
    assert result.confidence == 55


async def test_rule_failure_isolated():
    rules = load_rules(tracks=[TrackType.DIRECT])[:2]
    rules[0].url_template = "https://example.org/{unknown}"
    transport = httpx.MockTransport(lambda request: httpx.Response(404))
    completed = []
    async with httpx.AsyncClient(transport=transport) as client:
        report = await ScanEngine().scan("demo", rules, client=client, on_result=completed.append)
    assert len(completed) == 2
    assert report.summary["error"] == report.summary["not_found"] == 1
