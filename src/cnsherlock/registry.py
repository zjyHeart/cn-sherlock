from __future__ import annotations

from pathlib import Path
from typing import Iterable

import yaml

from cnsherlock.models import SiteRule, TrackType

BUILTIN_RULES_DIR = Path(__file__).parent / "rules"


def load_rules_from_file(path: Path) -> list[SiteRule]:
    """从单个 YAML 文件加载并校验站点规则。"""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not raw:
        return []
    sites_data = raw.get("sites", raw) if isinstance(raw, dict) else raw
    if not isinstance(sites_data, list):
        raise ValueError(f"规则文件格式错误（需要 sites 列表）: {path}")
    return [SiteRule.model_validate(item) for item in sites_data]


def load_rules(
    extra_rule_files: Iterable[Path] | None = None,
    include_builtin: bool = True,
    sites: Iterable[str] | None = None,
    categories: Iterable[str] | None = None,
    tracks: Iterable[TrackType] | None = None,
    only_enabled: bool = True,
) -> list[SiteRule]:
    """加载内置与自定义站点规则，并按条件过滤。"""
    rules_by_id: dict[str, SiteRule] = {}

    if include_builtin and BUILTIN_RULES_DIR.exists():
        for yaml_file in sorted(BUILTIN_RULES_DIR.glob("*.yaml")):
            for rule in load_rules_from_file(yaml_file):
                rules_by_id[rule.id] = rule

    if extra_rule_files:
        for extra in extra_rule_files:
            for rule in load_rules_from_file(extra):
                rules_by_id[rule.id] = rule

    site_filter = {s.strip().lower() for s in sites} if sites else None
    category_filter = {c.strip().lower() for c in categories} if categories else None
    track_filter = set(tracks) if tracks else None

    filtered: list[SiteRule] = []
    for rule in rules_by_id.values():
        if only_enabled and not rule.enabled:
            continue
        if site_filter and rule.id.lower() not in site_filter and rule.name.lower() not in site_filter:
            continue
        if category_filter and rule.category.lower() not in category_filter:
            continue
        if track_filter and rule.track not in track_filter:
            continue
        filtered.append(rule)

    return filtered
