from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class TrackType(str, Enum):
    """探测轨道类型。"""

    DIRECT = "direct"  # 轨道 A：公开主页直连探测
    SEARCH = "search"  # 轨道 B：搜索引擎公开索引聚合


class CheckStatus(str, Enum):
    """四态分类结果 + 异常态。"""

    FOUND = "found"  # 已占用 / 精确匹配
    CANDIDATE = "candidate"  # 疑似重名 / 候选线索
    NOT_FOUND = "not_found"  # 未发现
    MANUAL_CHECK = "manual_check"  # 需人工确认（如触发登录墙或仅支持跳转核验）
    ERROR = "error"  # 请求异常或超时


STATUS_LABELS: dict[CheckStatus, str] = {
    CheckStatus.FOUND: "已占用",
    CheckStatus.CANDIDATE: "疑似重名",
    CheckStatus.NOT_FOUND: "未发现",
    CheckStatus.MANUAL_CHECK: "需人工确认",
    CheckStatus.ERROR: "请求异常",
}


class SiteRule(BaseModel):
    """单个站点的声明式探测规则。"""

    id: str
    name: str
    category: str = "综合平台"
    track: TrackType
    enabled: bool = True
    supports_chinese: bool = True
    url_template: str | None = None
    manual_search_url: str | None = None
    dork_query: str | None = None
    error_type: Literal["status_code", "response_text", "redirect"] = "status_code"
    not_found_indicators: list[str] = Field(default_factory=list)
    found_indicators: list[str] = Field(default_factory=list)
    login_wall_indicators: list[str] = Field(default_factory=list)
    extract_bio_meta: bool = True
    headers: dict[str, str] = Field(default_factory=dict)
    notes: str = ""


class AccountCandidate(BaseModel):
    """单个候选账号卡片信息，便于报告页人工二次核验。"""

    display_name: str
    url: str
    bio: str = ""
    avatar_url: str = ""
    match_score: float = 0.0
    matched_keywords: list[str] = Field(default_factory=list)
    source: str = ""


class CheckResult(BaseModel):
    """单个站点的检测结果。"""

    site_id: str
    site_name: str
    category: str
    track: TrackType
    status: CheckStatus
    query: str
    profile_url: str | None = None
    manual_search_url: str | None = None
    candidates: list[AccountCandidate] = Field(default_factory=list)
    confidence: float = 0.0
    elapsed_ms: int = 0
    message: str = ""


class ScanReport(BaseModel):
    """完整扫描报告对象。"""

    query: str
    keywords: list[str] = Field(default_factory=list)
    generated_at: str
    interrupted: bool = False
    total_sites: int
    summary: dict[str, int]
    results: list[CheckResult]
