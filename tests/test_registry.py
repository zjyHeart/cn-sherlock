from pathlib import Path

from cnsherlock.models import TrackType
from cnsherlock.registry import load_rules


def test_load_builtin_rules():
    rules = load_rules()
    assert len(rules) >= 15
    ids = {r.id for r in rules}
    assert "gitee" in ids
    assert "xiaohongshu" in ids
    assert "bilibili" in ids


def test_filter_by_track():
    direct_rules = load_rules(tracks=[TrackType.DIRECT])
    search_rules = load_rules(tracks=[TrackType.SEARCH])
    assert direct_rules and all(r.track == TrackType.DIRECT for r in direct_rules)
    assert search_rules and all(r.track == TrackType.SEARCH for r in search_rules)


def test_custom_rule_override(tmp_path: Path):
    custom = tmp_path / "custom.yaml"
    custom.write_text(
        """
sites:
  - id: custom_demo
    name: 自定义测试站点
    category: 测试
    track: direct
    url_template: "https://example.com/{query}"
""",
        encoding="utf-8",
    )
    rules = load_rules(extra_rule_files=[custom], include_builtin=False)
    assert len(rules) == 1
    assert rules[0].id == "custom_demo"
