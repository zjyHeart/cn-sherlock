from __future__ import annotations

import re
import time
from urllib.parse import quote_plus, unquote, urlparse, parse_qs

import httpx
from bs4 import BeautifulSoup

from cnsherlock.models import AccountCandidate, CheckResult, CheckStatus, SiteRule
from cnsherlock.probes.direct import DEFAULT_HEADERS, build_manual_search_url
from cnsherlock.scorer import score_candidate

_SITE_DORK_RE = re.compile(r"site:([^\s]+)", re.IGNORECASE)


def _extract_expected_host(dork: str) -> str | None:
    """从 site:xxx 语法中提取目标域名，用于过滤搜索引擎放宽条件后的无关结果。"""
    m = _SITE_DORK_RE.search(dork)
    if not m:
        return None
    raw = m.group(1).strip().lower()
    host = raw.split("/", 1)[0]
    return host or None


def _matches_expected_host(url: str, expected_host: str | None) -> bool:
    if not expected_host:
        return True
    parsed_host = (urlparse(url).hostname or "").lower()
    if not parsed_host:
        return False
    return parsed_host == expected_host or parsed_host.endswith(f".{expected_host}")


def _clean_ddg_url(raw_href: str) -> str:
    """解析 DuckDuckGo HTML 版结果中的跳转链接。"""
    if not raw_href:
        return ""
    if "uddg=" in raw_href:
        parsed = urlparse(raw_href)
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    if raw_href.startswith("//"):
        return f"https:{raw_href}"
    return raw_href


def parse_bing_html(html: str, max_results: int = 5) -> list[AccountCandidate]:
    """解析 Bing 公开网页搜索结果。"""
    soup = BeautifulSoup(html, "html.parser")
    candidates: list[AccountCandidate] = []
    for li in soup.select("li.b_algo"):
        a_tag = li.select_one("h2 a")
        if not a_tag or not a_tag.get("href"):
            continue
        href = str(a_tag["href"]).strip()
        if not href.startswith("http"):
            continue
        title = a_tag.get_text(" ", strip=True)
        snippet_tag = li.select_one(".b_caption p") or li.select_one("p")
        snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
        candidates.append(
            AccountCandidate(
                display_name=title[:120],
                url=href,
                bio=snippet[:240],
                source="bing_dork",
            )
        )
        if len(candidates) >= max_results:
            break
    return candidates


def parse_ddg_html(html: str, max_results: int = 5) -> list[AccountCandidate]:
    """解析 DuckDuckGo HTML 版公开搜索结果。"""
    soup = BeautifulSoup(html, "html.parser")
    candidates: list[AccountCandidate] = []
    for block in soup.select(".result"):
        a_tag = block.select_one("a.result__a")
        if not a_tag or not a_tag.get("href"):
            continue
        href = _clean_ddg_url(str(a_tag["href"]).strip())
        if not href.startswith("http"):
            continue
        title = a_tag.get_text(" ", strip=True)
        snippet_tag = block.select_one(".result__snippet")
        snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
        candidates.append(
            AccountCandidate(
                display_name=title[:120],
                url=href,
                bio=snippet[:240],
                source="ddg_dork",
            )
        )
        if len(candidates) >= max_results:
            break
    return candidates


async def _fetch_search_candidates(
    client: httpx.AsyncClient,
    dork: str,
    provider: str = "bing",
    max_results: int = 5,
) -> tuple[list[AccountCandidate], str]:
    """通过公开搜索引擎获取索引线索（不绕过验证码，遇限流则优雅降级）。"""
    q = quote_plus(dork)
    if provider == "ddg":
        url = f"https://html.duckduckgo.com/html/?q={q}"
        parser = parse_ddg_html
    else:
        url = f"https://cn.bing.com/search?q={q}&ensearch=0"
        parser = parse_bing_html

    resp = await client.get(url, headers=DEFAULT_HEADERS, follow_redirects=True)
    if resp.status_code != 200:
        return [], f"搜索引擎返回 HTTP {resp.status_code}"

    text = resp.text or ""
    # 若触发搜索引擎人机校验，直接放弃并提示人工确认，不做任何绕过
    if "captcha" in text.lower() or "人机验证" in text or "unusual traffic" in text.lower():
        return [], "搜索引擎触发频控提示，已降级为人工核验"

    raw_candidates = parser(text, max_results=max_results * 2)
    expected_host = _extract_expected_host(dork)
    filtered = [c for c in raw_candidates if _matches_expected_host(c.url, expected_host)]
    return filtered[:max_results], ""


async def probe_search(
    client: httpx.AsyncClient,
    rule: SiteRule,
    query: str,
    keywords: list[str] | None = None,
    search_provider: str = "bing",
    max_candidates: int = 5,
    enable_live_search: bool = True,
) -> CheckResult:
    """
    轨道 B：针对强登录墙主流平台（小红书/微博/抖音/公众号等），
    通过搜索引擎公开索引聚合线索，并提供一键跳转官方搜索页。
    """
    t0 = time.perf_counter()
    manual_url = build_manual_search_url(rule, query)

    if not enable_live_search or not rule.dork_query:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message="已生成官方直达搜索链接，建议点击人工核验",
        )

    dork = rule.dork_query.format(query=query)
    try:
        candidates, warn_msg = await _fetch_search_candidates(
            client, dork=dork, provider=search_provider, max_results=max_candidates
        )
    except httpx.TimeoutException:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message="搜索引擎查询超时，请通过官方搜索链接人工核验",
        )
    except httpx.HTTPError as exc:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message=f"搜索引擎网络异常（{exc.__class__.__name__}），请人工核验",
        )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    if warn_msg:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=elapsed_ms,
            message=warn_msg,
        )

    if not candidates:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=elapsed_ms,
            message="公开索引暂未收录匹配主页（可能未注册或未被搜索引擎收录），建议点开官方链接复核",
        )

    scored = [score_candidate(query, c, keywords=keywords, is_direct_hit=False) for c in candidates]
    scored.sort(key=lambda c: c.match_score, reverse=True)
    top_score = scored[0].match_score

    # 搜索引擎轨道默认归类为 CANDIDATE（疑似重名/候选线索），需要用户在报告页肉眼核验
    return CheckResult(
        site_id=rule.id,
        site_name=rule.name,
        category=rule.category,
        track=rule.track,
        status=CheckStatus.CANDIDATE,
        query=query,
        profile_url=scored[0].url,
        manual_search_url=manual_url,
        candidates=scored,
        confidence=top_score,
        elapsed_ms=elapsed_ms,
        message=f"从公开搜索索引聚合到 {len(scored)} 条候选线索，请在报告中人工比对",
    )
