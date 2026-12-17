from __future__ import annotations

import time
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

from cnsherlock.models import AccountCandidate, CheckResult, CheckStatus, SiteRule
from cnsherlock.scorer import contains_chinese, score_candidate

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def build_manual_search_url(rule: SiteRule, query: str) -> str | None:
    if not rule.manual_search_url:
        return None
    return rule.manual_search_url.format(query=query, query_quoted=quote(query))


def _extract_page_metadata(soup: BeautifulSoup) -> tuple[str, str, str]:
    """从公开 HTML 页面中提取标题、简介与头像（基于标准 title / OpenGraph meta）。"""

    def meta_content(attr: str, val: str) -> str:
        tag = soup.find("meta", attrs={attr: val})
        if tag and tag.get("content"):
            return str(tag["content"]).strip()
        return ""

    title = meta_content("property", "og:title")
    if not title and soup.title and soup.title.string:
        title = soup.title.string.strip()

    bio = meta_content("property", "og:description") or meta_content("name", "description")
    avatar = meta_content("property", "og:image") or meta_content("name", "twitter:image")

    return title[:120], bio[:240], avatar[:500]


async def probe_direct(
    client: httpx.AsyncClient,
    rule: SiteRule,
    query: str,
    keywords: list[str] | None = None,
) -> CheckResult:
    """轨道 A：对支持公开主页直连的站点发送免登录 HTTP 请求并解析元信息。"""
    t0 = time.perf_counter()
    manual_url = build_manual_search_url(rule, query)

    if not rule.supports_chinese and contains_chinese(query):
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message="该站点主页 URL 仅支持英文/数字 ID，请使用站内搜索人工确认中文昵称",
        )

    if not rule.url_template:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.ERROR,
            query=query,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message="规则缺少 url_template",
        )

    profile_url = rule.url_template.format(query=query, query_quoted=quote(query))
    headers = {**DEFAULT_HEADERS, **rule.headers}

    try:
        resp = await client.get(profile_url, headers=headers, follow_redirects=True)
    except httpx.TimeoutException:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.ERROR,
            query=query,
            profile_url=profile_url,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message="请求超时",
        )
    except httpx.HTTPError as exc:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.ERROR,
            query=query,
            profile_url=profile_url,
            manual_search_url=manual_url,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message=f"网络异常: {exc.__class__.__name__}",
        )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    body = resp.text or ""
    final_url = str(resp.url)

    # 1. 检测登录墙 / 频控 / 验证码 -> 优雅降级为「需人工确认」
    if resp.status_code in (401, 403, 429):
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            profile_url=profile_url,
            manual_search_url=manual_url,
            elapsed_ms=elapsed_ms,
            message=f"站点返回 HTTP {resp.status_code}（需登录或触发频控），建议人工核验",
        )

    for indicator in rule.login_wall_indicators:
        if indicator and (indicator in body or indicator in final_url):
            return CheckResult(
                site_id=rule.id,
                site_name=rule.name,
                category=rule.category,
                track=rule.track,
                status=CheckStatus.MANUAL_CHECK,
                query=query,
                profile_url=profile_url,
                manual_search_url=manual_url,
                elapsed_ms=elapsed_ms,
                message="检测到登录墙或风控提示，已降级为人工核验",
            )

    # 2. 检测明确不存在
    if resp.status_code == 404:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.NOT_FOUND,
            query=query,
            profile_url=profile_url,
            manual_search_url=manual_url,
            elapsed_ms=elapsed_ms,
            message="公开主页返回 404，未发现该 ID",
        )

    for indicator in rule.not_found_indicators:
        if indicator and indicator in body:
            return CheckResult(
                site_id=rule.id,
                site_name=rule.name,
                category=rule.category,
                track=rule.track,
                status=CheckStatus.NOT_FOUND,
                query=query,
                profile_url=profile_url,
                manual_search_url=manual_url,
                elapsed_ms=elapsed_ms,
                message="页面特征显示该账号不存在",
            )

    if rule.error_type == "redirect" and final_url.rstrip("/") != profile_url.rstrip("/"):
        # 重定向到首页或错误页
        if final_url.count("/") <= 3 or "404" in final_url or "error" in final_url.lower():
            return CheckResult(
                site_id=rule.id,
                site_name=rule.name,
                category=rule.category,
                track=rule.track,
                status=CheckStatus.NOT_FOUND,
                query=query,
                profile_url=profile_url,
                manual_search_url=manual_url,
                elapsed_ms=elapsed_ms,
                message="页面重定向至首页/错误页，未发现该 ID",
            )

    # 3. 命中逻辑
    title, bio, avatar = "", "", ""
    is_hit = 200 <= resp.status_code < 300 and bool(body.strip())
    if is_hit:
        soup = BeautifulSoup(body, "html.parser")
        if rule.extract_bio_meta:
            title, bio, avatar = _extract_page_metadata(soup)
        if rule.found_indicators:
            is_hit = any(ind and ind in body for ind in rule.found_indicators)
        else:
            is_hit = bool(title or bio or soup.get_text(strip=True))

    if not is_hit:
        return CheckResult(
            site_id=rule.id,
            site_name=rule.name,
            category=rule.category,
            track=rule.track,
            status=CheckStatus.MANUAL_CHECK,
            query=query,
            profile_url=profile_url,
            manual_search_url=manual_url,
            elapsed_ms=elapsed_ms,
            message=f"HTTP {resp.status_code}，缺少有效主页信息，请人工核验",
        )

    candidate = AccountCandidate(
        display_name=title,
        url=final_url,
        bio=bio,
        avatar_url=avatar,
        source="direct_profile",
    )
    score_candidate(query, candidate, keywords=keywords, is_direct_hit=True)

    return CheckResult(
        site_id=rule.id,
        site_name=rule.name,
        category=rule.category,
        track=rule.track,
        status=CheckStatus.FOUND,
        query=query,
        profile_url=final_url,
        manual_search_url=manual_url,
        candidates=[candidate],
        confidence=candidate.match_score,
        elapsed_ms=elapsed_ms,
        message="公开主页可访问，该 ID 已被占用",
    )
