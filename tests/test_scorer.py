from cnsherlock.models import AccountCandidate
from cnsherlock.scorer import contains_chinese, score_candidate


def test_contains_chinese():
    assert contains_chinese("极客公园") is True
    assert contains_chinese("abc极客") is True
    assert contains_chinese("torvalds_123") is False


def test_score_candidate_exact_and_keywords():
    cand = AccountCandidate(
        display_name="极客公园",
        url="https://example.com/u/1",
        bio="专注科技与独立开发的媒体账号，坐标上海",
    )
    scored = score_candidate("极客公园", cand, keywords=["独立开发", "上海"], is_direct_hit=False)
    assert scored.match_score >= 65.0
    assert set(scored.matched_keywords) == {"独立开发", "上海"}


def test_score_candidate_direct_hit_caps_at_100():
    cand = AccountCandidate(
        display_name="mybrand",
        url="https://gitee.com/mybrand",
        bio="mybrand official",
    )
    scored = score_candidate("mybrand", cand, keywords=["official"], is_direct_hit=True)
    assert scored.match_score == 100.0
