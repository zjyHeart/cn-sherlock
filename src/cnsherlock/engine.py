from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime, timezone
from typing import Callable

import httpx

from cnsherlock.models import CheckResult, CheckStatus, ScanReport, SiteRule, TrackType
from cnsherlock.probes.direct import probe_direct
from cnsherlock.probes.search import probe_search


class ScanEngine:
    """混合检索引擎：统一编排轨道 A（直连）与轨道 B（搜索引擎聚合），内置温和限流。"""

    def __init__(
        self,
        timeout: float = 10.0,
        max_concurrency: int = 8,
        search_delay: float = 0.6,
        search_provider: str = "bing",
        enable_live_search: bool = True,
        proxy: str | None = None,
    ) -> None:
        self.timeout = timeout
        self.max_concurrency = max(1, max_concurrency)
        self.search_delay = max(0.0, search_delay)
        self.search_provider = search_provider
        self.enable_live_search = enable_live_search
        self.proxy = proxy

    async def scan(
        self,
        query: str,
        rules: list[SiteRule],
        keywords: list[str] | None = None,
        on_result: Callable[[CheckResult], None] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> ScanReport:
        """执行全量双轨扫描，返回结构化 ScanReport。"""
        direct_sem = asyncio.Semaphore(self.max_concurrency)
        # 搜索引擎轨道严格串行 + 温和间隔，避免触发搜索引擎限流
        search_lock = asyncio.Lock()

        async def _probe(active_client: httpx.AsyncClient, rule: SiteRule) -> CheckResult:
            if rule.track == TrackType.DIRECT:
                async with direct_sem:
                    res = await probe_direct(active_client, rule, query, keywords=keywords)
            else:
                async with search_lock:
                    res = await probe_search(
                        active_client,
                        rule,
                        query,
                        keywords=keywords,
                        search_provider=self.search_provider,
                        enable_live_search=self.enable_live_search,
                    )
                    if self.enable_live_search and self.search_delay > 0:
                        await asyncio.sleep(self.search_delay)
            return res

        async def _run_one(active_client: httpx.AsyncClient, rule: SiteRule) -> CheckResult:
            try:
                res = await _probe(active_client, rule)
            except Exception as exc:
                # 隔离规则和解析异常，避免把请求参数写入错误信息。
                res = CheckResult(
                    site_id=rule.id, site_name=rule.name, category=rule.category,
                    track=rule.track, query=query, status=CheckStatus.ERROR,
                    message=f"站点处理失败（{type(exc).__name__}），请检查规则或稍后重试",
                )
            if on_result:
                on_result(res)
            return res

        if client is not None:
            results = await asyncio.gather(*[_run_one(client, rule) for rule in rules])
        else:
            client_kwargs: dict = {
                "timeout": httpx.Timeout(self.timeout),
                "http2": False,
            }
            if self.proxy:
                client_kwargs["proxy"] = self.proxy
            async with httpx.AsyncClient(**client_kwargs) as managed_client:
                results = await asyncio.gather(*[_run_one(managed_client, rule) for rule in rules])

        return build_report(query, results, keywords)


def build_report(query: str, results: list[CheckResult], keywords: list[str] | None) -> ScanReport:
    # 按重要程度排序：已占用 > 疑似重名 > 需人工确认 > 未发现 > 异常
    order = {
        CheckStatus.FOUND: 0,
        CheckStatus.CANDIDATE: 1,
        CheckStatus.MANUAL_CHECK: 2,
        CheckStatus.NOT_FOUND: 3,
        CheckStatus.ERROR: 4,
    }
    sorted_results = sorted(results, key=lambda r: (order[r.status], -r.confidence, r.site_name))

    counts = Counter(r.status.value for r in sorted_results)
    summary = {status.value: counts.get(status.value, 0) for status in CheckStatus}

    return ScanReport(
        query=query,
        keywords=keywords or [],
        generated_at=datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
        total_sites=len(sorted_results),
        summary=summary,
        results=sorted_results,
    )
