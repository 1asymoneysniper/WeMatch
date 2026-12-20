"""配对评分演算法单元测试

纯函数测试，不依赖 DB / mock。目标：
1. 固定各评分因素的分层边界（< vs >= 的方向重构时最容易改坏）
2. 验证各因素上限封顶与权重总和 = 100
3. 把 MIN_MATCH_SCORE 门槛的实际效果写成可执行规格
4. 固定脏资料 fallback 路径（None / ISO 字串 / 缺栏位预设值）
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.services import matching_service as matching_service_module
from app.services.matching_service import (
    MIN_MATCH_SCORE,
    MatchingService,
    _calculate_activity_score,
    _calculate_completeness_score,
    _calculate_distance_score,
    _calculate_trust_score_weight,
    compute_common_interests,
)

matching = MatchingService()


@pytest.fixture
def frozen_now(monkeypatch):
    """冻结 matching_service 内的 datetime.now

    测试与被测函式各呼叫一次 now()，两者之间的微秒差会让「刚好 1 小时」
    变成 1.000001 小时，`<` 与 `<=` 就无从区分（变异测试抓到的盲点）。
    """
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(matching_service_module, "datetime", _FrozenDatetime)
    return now


# ---------------------------------------------------------------------------
# 距离分数（最高 20 分）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("distance_km", "expected"),
    [
        (0, 20),
        (4.9, 20),
        (5, 15),  # 边界：刚好 5km 落入下一层
        (9.9, 15),
        (10, 10),  # 边界
        (24.9, 10),
        (25, 5),  # 边界
        (49.9, 5),
        (50, 0),  # 边界
        (999, 0),
    ],
)
def test_distance_score_tiers(distance_km, expected):
    """距离分层边界：5 / 10 / 25 / 50 km，边界值落入较低分层"""
    assert _calculate_distance_score(distance_km) == expected


# ---------------------------------------------------------------------------
# 活跃度分数（最高 20 分）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hours_ago", "expected"),
    [
        (0.5, 20),
        (1, 15),  # 边界：刚好 1 小时落入下一层
        (23, 15),
        (24, 10),  # 边界
        (71, 10),
        (72, 5),  # 边界
        (167, 5),
        (168, 0),  # 边界：刚好 7 天 = 不活跃
        (500, 0),
    ],
)
def test_activity_score_tiers(frozen_now, hours_ago, expected):
    """活跃度分层边界：1h / 24h / 72h / 168h，边界值落入较低分层"""
    last_active = frozen_now - timedelta(hours=hours_ago)
    assert _calculate_activity_score(last_active) == expected


def test_activity_score_none_returns_zero():
    """从未上线（last_active 为 None）→ 0 分，不应抛错"""
    assert _calculate_activity_score(None) == 0


def test_activity_score_accepts_iso_string_with_z_suffix():
    """接受带 Z 后缀的 ISO 字串（Redis / JSON 来源的序列化格式）"""
    last_active = (datetime.now(UTC) - timedelta(minutes=30)).isoformat()
    last_active = last_active.replace("+00:00", "Z")
    assert _calculate_activity_score(last_active) == 20


# ---------------------------------------------------------------------------
# 档案完整度分数（最高 5 分）
# ---------------------------------------------------------------------------


def test_completeness_empty_profile_is_zero():
    assert _calculate_completeness_score({}) == 0


@pytest.mark.parametrize(
    ("photo_count", "expected"),
    [(1, 0.5), (2, 1.0), (5, 2.5), (6, 3.0)],
)
def test_completeness_photo_score_per_photo(photo_count, expected):
    """照片每张 0.5 分（封顶前的线性区段）"""
    assert _calculate_completeness_score({"photo_count": photo_count}) == expected


def test_completeness_photo_score_caps_at_three():
    """照片每张 0.5 分，超过 6 张仍封顶 3 分"""
    assert _calculate_completeness_score({"photo_count": 10}) == 3


def test_completeness_bio_adds_two():
    assert _calculate_completeness_score({"bio": "哈啰"}) == 2


def test_completeness_empty_bio_does_not_count():
    """空字串 bio 不算有自我介绍"""
    assert _calculate_completeness_score({"bio": ""}) == 0


def test_completeness_max_is_five():
    assert _calculate_completeness_score({"photo_count": 6, "bio": "哈啰"}) == 5


# ---------------------------------------------------------------------------
# 信任分数权重（最高 5 分）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("trust_score", "expected"),
    [
        (100, 5.0),
        (70, 5.0),  # 边界：>= 70 高度信任
        (69, 4.0),
        (50, 4.0),  # 边界：>= 50 正常
        (49, 2.5),
        (30, 2.5),  # 边界：>= 30 需关注
        (29, 1.0),
        (20, 1.0),  # 边界：>= 20 受限
        (19, 0.0),
        (0, 0.0),
    ],
)
def test_trust_score_weight_tiers(trust_score, expected):
    """信任分数分层边界：70 / 50 / 30 / 20，边界值落入较高分层（>=）"""
    assert _calculate_trust_score_weight(trust_score) == expected


# ---------------------------------------------------------------------------
# 总分计算（calculate_match_score）
# ---------------------------------------------------------------------------


def test_perfect_candidate_scores_exactly_100():
    """满分候选人 = 100 分，验证权重总和 50+20+20+5+5 = 100

    未来调整任一因素权重而未重新配平时，此测试会失败。
    """
    user = {"interests": ["旅游", "美食", "音乐", "电影", "运动"]}
    candidate = {
        "interests": ["旅游", "美食", "音乐", "电影", "运动"],
        "distance_km": 1,
        "last_active": datetime.now(UTC),
        "photo_count": 6,
        "bio": "自我介绍",
        "trust_score": 70,
    }
    assert matching.calculate_match_score(user, candidate) == 100


def test_common_interests_cap_at_50():
    """超过 5 个共同兴趣仍封顶 50 分"""
    interests = ["a", "b", "c", "d", "e", "f", "g"]
    score_7_common = matching.calculate_match_score(
        {"interests": interests}, {"interests": interests}
    )
    score_5_common = matching.calculate_match_score(
        {"interests": interests[:5]}, {"interests": interests[:5]}
    )
    assert score_7_common == score_5_common


def test_duplicate_interests_not_double_counted():
    """重复的兴趣标签只算一次（set 语意）"""
    score = matching.calculate_match_score({"interests": ["旅游", "旅游"]}, {"interests": ["旅游"]})
    score_single = matching.calculate_match_score({"interests": ["旅游"]}, {"interests": ["旅游"]})
    assert score == score_single


def test_missing_fields_fall_back_to_defaults():
    """缺栏位时的预设值：距离 999→0 分、无活跃纪录→0 分、
    无照片无 bio→0 分、信任分数预设 50→4 分。总分 = 4。
    """
    assert matching.calculate_match_score({}, {}) == 4.0


def test_low_affinity_candidate_hidden_by_threshold():
    """可执行规格：零共同兴趣 + 20km + 一周未上线 + 空档案 + 预设信任分
    → 10 + 0 + 0 + 0 + 4 = 14 分，低于门槛，会从探索列表消失。
    """
    user = {"interests": ["旅游", "美食"]}
    candidate = {
        "interests": ["运动", "游戏"],
        "distance_km": 20,
        "last_active": datetime.now(UTC) - timedelta(days=8),
        "photo_count": 0,
        "bio": None,
    }
    score = matching.calculate_match_score(user, candidate)
    assert score == 14.0
    assert score < MIN_MATCH_SCORE


def test_one_common_interest_lifts_above_threshold():
    """同上情境加 1 个共同兴趣 → 24 分，超过门槛可见"""
    user = {"interests": ["旅游", "美食"]}
    candidate = {
        "interests": ["旅游", "游戏"],
        "distance_km": 20,
        "last_active": datetime.now(UTC) - timedelta(days=8),
        "photo_count": 0,
        "bio": None,
    }
    score = matching.calculate_match_score(user, candidate)
    assert score == 24.0
    assert score >= MIN_MATCH_SCORE


# ---------------------------------------------------------------------------
# 共同兴趣（探索卡片「配对理由」）
# ---------------------------------------------------------------------------


def test_common_interests_preserves_candidate_order():
    """输出顺序跟随候选人的兴趣顺序，而非 set 的随机顺序"""
    viewer = ["音乐", "旅游", "美食"]
    candidate = ["美食", "运动", "旅游", "音乐"]
    assert compute_common_interests(viewer, candidate) == ["美食", "旅游", "音乐"]


def test_common_interests_dedupes_candidate_duplicates():
    assert compute_common_interests(["旅游"], ["旅游", "旅游"]) == ["旅游"]


@pytest.mark.parametrize(
    ("viewer", "candidate"),
    [
        ([], ["旅游"]),
        (["旅游"], []),
        (["旅游"], ["美食"]),
    ],
)
def test_common_interests_empty_when_no_overlap(viewer, candidate):
    assert compute_common_interests(viewer, candidate) == []
