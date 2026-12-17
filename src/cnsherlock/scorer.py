from __future__ import annotations

import re
from difflib import SequenceMatcher

from cnsherlock.models import AccountCandidate

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def contains_chinese(text: str) -> bool:
    """判断字符串是否包含中文字符。"""
    return bool(_CJK_RE.search(text))


def normalize_text(text: str) -> str:
    """归一化用于比对的名称（去首尾空白、转小写）。"""
    return re.sub(r"\s+", " ", text or "").strip().lower()


def score_candidate(
    query: str,
    candidate: AccountCandidate,
    keywords: list[str] | None = None,
    is_direct_hit: bool = False,
) -> AccountCandidate:
    """
    为候选账号计算综合匹配度（0~100），并标记命中的消歧关键词。

    评分维度：
    1. 名称/标题匹配度（精确匹配 > 包含匹配 > 模糊相似度）
    2. 直连精确主页加成
    3. 辅助消歧关键词命中（在名称、简介或 URL 中出现）
    """
    q = normalize_text(query)
    name = normalize_text(candidate.display_name)
    bio = normalize_text(candidate.bio)
    url = normalize_text(candidate.url)

    score = 0.0

    if is_direct_hit:
        score += 55.0

    if q and name:
        if q == name:
            score += 45.0
        elif q in name:
            # 标题中包含完整查询词（常见于 "张三 - 知乎"、"张三的个人空间 - Bilibili"）
            score += 35.0
        else:
            ratio = SequenceMatcher(None, q, name).ratio()
            score += round(ratio * 28.0, 1)
    elif not is_direct_hit and q and q in url:
        score += 25.0

    if q and q in bio:
        score += 10.0

    matched_kw: list[str] = []
    if keywords:
        haystack = f"{name} {bio} {url}"
        for kw in keywords:
            kw_norm = normalize_text(kw)
            if kw_norm and kw_norm in haystack:
                matched_kw.append(kw)
        if matched_kw:
            # 每个命中的辅助词加 12 分，最高加 25 分
            score += min(25.0, len(matched_kw) * 12.0)

    candidate.match_score = round(min(100.0, score), 1)
    candidate.matched_keywords = matched_kw
    return candidate
