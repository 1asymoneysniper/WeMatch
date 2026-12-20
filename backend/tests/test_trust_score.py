"""信任分数服务测试"""

import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.services import trust_score as trust_score_module
from app.services.trust_score import TrustScoreService


@pytest_asyncio.fixture
async def test_user(test_db: AsyncSession):
    """创建测试用户"""
    user = User(
        id=uuid.uuid4(),
        email="trust_test@example.com",
        password_hash="dummy_hash",
        date_of_birth=date(1995, 1, 1),
        is_active=True,
        trust_score=50,  # 预设分数
        warning_count=0,
    )
    test_db.add(user)
    await test_db.commit()
    await test_db.refresh(user)
    return user


@pytest_asyncio.fixture
async def low_trust_user(test_db: AsyncSession):
    """创建低信任分数用户"""
    user = User(
        id=uuid.uuid4(),
        email="low_trust@example.com",
        password_hash="dummy_hash",
        date_of_birth=date(1995, 1, 1),
        is_active=True,
        trust_score=15,  # 低于阈值 20
        warning_count=5,
    )
    test_db.add(user)
    await test_db.commit()
    await test_db.refresh(user)
    return user


@pytest.fixture
def mock_redis():
    """Mock Redis 连线"""
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock(return_value=True)
    redis.ttl = AsyncMock(return_value=-2)
    return redis


# =============================================================================
# 测试：分数调整
# =============================================================================
@pytest.mark.asyncio
class TestTrustScoreAdjustments:
    """测试信任分数调整逻辑"""

    async def test_email_verified_increases_score(self, test_db: AsyncSession, test_user: User):
        """测试：Email 验证增加 5 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "email_verified")

        await test_db.refresh(test_user)
        assert new_score == initial_score + 5
        assert test_user.trust_score == initial_score + 5

    async def test_received_like_increases_score(self, test_db: AsyncSession, test_user: User):
        """测试：被喜欢增加 1 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "received_like")

        await test_db.refresh(test_user)
        assert new_score == initial_score + 1
        assert test_user.trust_score == initial_score + 1

    async def test_match_created_increases_score(self, test_db: AsyncSession, test_user: User):
        """测试：配对成功增加 2 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "match_created")

        await test_db.refresh(test_user)
        assert new_score == initial_score + 2
        assert test_user.trust_score == initial_score + 2

    async def test_report_confirmed_decreases_score(self, test_db: AsyncSession, test_user: User):
        """测试：举报确认减少 10 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "report_confirmed")

        await test_db.refresh(test_user)
        assert new_score == initial_score - 10
        assert test_user.trust_score == initial_score - 10

    async def test_content_violation_decreases_score(self, test_db: AsyncSession, test_user: User):
        """测试：发送违规内容减少 3 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "content_violation")

        await test_db.refresh(test_user)
        assert new_score == initial_score - 3
        assert test_user.trust_score == initial_score - 3

    async def test_blocked_decreases_score(self, test_db: AsyncSession, test_user: User):
        """测试：被封锁减少 2 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "blocked")

        await test_db.refresh(test_user)
        assert new_score == initial_score - 2
        assert test_user.trust_score == initial_score - 2


# =============================================================================
# 测试：分数边界
# =============================================================================
@pytest.mark.asyncio
class TestScoreBoundaries:
    """测试分数边界处理"""

    async def test_score_never_exceeds_max(self, test_db: AsyncSession, test_user: User):
        """测试：分数不会超过 100"""
        # 设定高分数
        test_user.trust_score = 98
        await test_db.commit()

        # 尝试增加 5 分（email_verified）
        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "email_verified")

        await test_db.refresh(test_user)
        assert new_score == TrustScoreService.MAX_SCORE
        assert test_user.trust_score == TrustScoreService.MAX_SCORE

    async def test_score_never_below_min(self, test_db: AsyncSession, test_user: User):
        """测试：分数不会低于 0"""
        # 设定低分数
        test_user.trust_score = 3
        await test_db.commit()

        # 尝试减少 10 分（report_confirmed）
        new_score = await TrustScoreService.adjust_score(test_db, test_user.id, "report_confirmed")

        await test_db.refresh(test_user)
        assert new_score == TrustScoreService.MIN_SCORE
        assert test_user.trust_score == TrustScoreService.MIN_SCORE

    async def test_invalid_action_raises_error(self, test_db: AsyncSession, test_user: User):
        """测试：无效的动作会抛出错误"""
        with pytest.raises(ValueError, match="未知的行为类型"):
            await TrustScoreService.adjust_score(test_db, test_user.id, "invalid_action")

    async def test_unknown_user_raises_error(self, test_db: AsyncSession):
        """测试：调整不存在的用户会抛错并指出是哪个用户（不可静默略过）"""
        user_id = uuid.uuid4()

        with pytest.raises(ValueError, match=f"用户不存在: {user_id}"):
            await TrustScoreService.adjust_score(test_db, user_id, "email_verified")


# =============================================================================
# 测试：获取分数
# =============================================================================
@pytest.mark.asyncio
class TestGetScore:
    """测试获取分数功能"""

    async def test_get_score_returns_current_score(self, test_db: AsyncSession, test_user: User):
        """测试：获取当前分数"""
        score = await TrustScoreService.get_score(test_db, test_user.id)
        assert score == test_user.trust_score

    async def test_get_score_user_not_found(self, test_db: AsyncSession):
        """测试：用户不存在时返回预设分数"""
        fake_user_id = uuid.uuid4()
        score = await TrustScoreService.get_score(test_db, fake_user_id)
        assert score == TrustScoreService.DEFAULT_SCORE


# =============================================================================
# 测试：受限状态
# =============================================================================
@pytest.mark.asyncio
class TestRestrictions:
    """测试受限状态检查"""

    async def test_normal_user_not_restricted(self, test_db: AsyncSession, test_user: User):
        """测试：正常用户不受限"""
        is_restricted = await TrustScoreService.is_restricted(test_db, test_user.id)
        assert is_restricted is False

    async def test_low_trust_user_is_restricted(self, test_db: AsyncSession, low_trust_user: User):
        """测试：低信任用户受限"""
        is_restricted = await TrustScoreService.is_restricted(test_db, low_trust_user.id)
        assert is_restricted is True

    async def test_boundary_score_not_restricted(self, test_db: AsyncSession, test_user: User):
        """测试：刚好 20 分不受限"""
        test_user.trust_score = 20
        await test_db.commit()

        is_restricted = await TrustScoreService.is_restricted(test_db, test_user.id)
        assert is_restricted is False


# =============================================================================
# 测试：讯息速率限制
# =============================================================================
@pytest.mark.asyncio
class TestMessageRateLimiting:
    """测试讯息速率限制"""

    async def test_normal_user_no_limit(self, test_db: AsyncSession, test_user: User, mock_redis):
        """测试：正常用户无讯息限制"""
        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            test_user.id, test_user.trust_score, mock_redis
        )
        assert can_send is True
        assert remaining == -1  # -1 表示无限制

    async def test_low_trust_user_has_limit(
        self, test_db: AsyncSession, low_trust_user: User, mock_redis
    ):
        """测试：低信任用户有讯息限制"""
        # 模拟已发送 5 则讯息
        mock_redis.get.return_value = b"5"

        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            low_trust_user.id, low_trust_user.trust_score, mock_redis
        )

        assert can_send is True
        assert remaining == TrustScoreService.LOW_TRUST_MESSAGE_LIMIT - 5

    async def test_exceeded_limit_blocks_message(
        self, test_db: AsyncSession, low_trust_user: User, mock_redis
    ):
        """测试：超过限制后无法发送讯息"""
        # 模拟已达上限
        mock_redis.get.return_value = str(TrustScoreService.LOW_TRUST_MESSAGE_LIMIT).encode()

        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            low_trust_user.id, low_trust_user.trust_score, mock_redis
        )

        assert can_send is False
        assert remaining == 0

    async def test_record_message_increments_counter(
        self, test_db: AsyncSession, low_trust_user: User, mock_redis
    ):
        """测试：记录讯息会增加计数器"""
        await TrustScoreService.record_message_sent(low_trust_user.id, mock_redis)

        mock_redis.incr.assert_called_once()
        mock_redis.expire.assert_called_once()

    async def test_threshold_score_not_rate_limited(self, mock_redis):
        """测试：信任分数刚好 20（阈值）不受限，与 is_restricted 的 < 20 一致"""
        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            uuid.uuid4(), TrustScoreService.RESTRICTION_THRESHOLD, mock_redis
        )

        assert (can_send, remaining) == (True, -1)
        mock_redis.get.assert_not_called()

    async def test_low_trust_user_no_messages_today(self, mock_redis):
        """测试：今日尚未发讯（Redis 无计数）→ 额度完整"""
        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            uuid.uuid4(), 15, mock_redis
        )

        assert (can_send, remaining) == (True, TrustScoreService.LOW_TRUST_MESSAGE_LIMIT)

    async def test_last_message_of_the_day_allowed(self, mock_redis):
        """测试：已发 19 则时仍可发第 20 则"""
        mock_redis.get.return_value = str(TrustScoreService.LOW_TRUST_MESSAGE_LIMIT - 1).encode()

        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            uuid.uuid4(), 15, mock_redis
        )

        assert (can_send, remaining) == (True, 1)

    async def test_record_and_check_share_daily_key(self, mock_redis):
        """测试：记录与检查使用同一个当日计数 key，且 TTL 24 小时

        两个函式各自组 key，任一边格式跑掉，低信任用户的每日上限就形同虚设。
        """
        counts: dict[str, int] = {}

        async def incr(key):
            counts[key] = counts.get(key, 0) + 1
            return counts[key]

        async def get(key):
            return str(counts[key]).encode() if key in counts else None

        mock_redis.incr.side_effect = incr
        mock_redis.get.side_effect = get
        user_id = uuid.uuid4()

        for _ in range(TrustScoreService.LOW_TRUST_MESSAGE_LIMIT):
            await TrustScoreService.record_message_sent(user_id, mock_redis)
        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            user_id, 15, mock_redis
        )

        assert (can_send, remaining) == (False, 0)
        key = f"trust:daily_messages:{user_id}:{datetime.now(UTC):%Y-%m-%d}"
        assert list(counts) == [key]
        mock_redis.expire.assert_called_with(key, 86400)

    async def test_daily_key_uses_utc_date_on_utc8_host(self, mock_redis, monkeypatch):
        """测试：当日计数 key 以 UTC 日期命名，与主机时区无关

        模拟部署在 UTC+8 主机的台湾时间 1/2 00:30（UTC 仍是 1/1）。记录与检查若有一边
        误用不带时区的 now()，凌晨 0–8 点两边会用不同日期的 key，每日上限失效。
        """
        utc_now = datetime(2026, 1, 1, 16, 30, tzinfo=UTC)

        class _Utc8Datetime(datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is None:
                    return (utc_now + timedelta(hours=8)).replace(tzinfo=None)
                return utc_now.astimezone(tz)

        monkeypatch.setattr(trust_score_module, "datetime", _Utc8Datetime)
        mock_redis.incr = AsyncMock(return_value=1)
        user_id = uuid.uuid4()

        await TrustScoreService.record_message_sent(user_id, mock_redis)
        await TrustScoreService.check_message_rate_limit(user_id, 15, mock_redis)

        key = f"trust:daily_messages:{user_id}:2026-01-01"
        mock_redis.incr.assert_called_once_with(key)
        mock_redis.get.assert_called_once_with(key)


# =============================================================================
# 测试：多次调整
# =============================================================================
@pytest.mark.asyncio
class TestMultipleAdjustments:
    """测试多次分数调整"""

    async def test_cumulative_positive_adjustments(self, test_db: AsyncSession, test_user: User):
        """测试：累积正向调整"""
        initial_score = test_user.trust_score

        # 连续正向行为
        await TrustScoreService.adjust_score(test_db, test_user.id, "email_verified")
        await TrustScoreService.adjust_score(test_db, test_user.id, "received_like")
        await TrustScoreService.adjust_score(test_db, test_user.id, "match_created")

        await test_db.refresh(test_user)
        expected_score = initial_score + 5 + 1 + 2
        assert test_user.trust_score == expected_score

    async def test_cumulative_negative_adjustments(self, test_db: AsyncSession, test_user: User):
        """测试：累积负向调整"""
        initial_score = test_user.trust_score

        # 连续负向行为
        await TrustScoreService.adjust_score(test_db, test_user.id, "report_confirmed")
        await TrustScoreService.adjust_score(test_db, test_user.id, "blocked")

        await test_db.refresh(test_user)
        expected_score = initial_score - 10 - 2
        assert test_user.trust_score == expected_score

    async def test_mixed_adjustments(self, test_db: AsyncSession, test_user: User):
        """测试：混合调整"""
        initial_score = test_user.trust_score

        # 正向
        await TrustScoreService.adjust_score(test_db, test_user.id, "received_like")
        # 负向
        await TrustScoreService.adjust_score(test_db, test_user.id, "report_confirmed")

        await test_db.refresh(test_user)
        expected_score = initial_score + 1 - 10
        assert test_user.trust_score == expected_score


# =============================================================================
# 测试：正向互动
# =============================================================================
@pytest.mark.asyncio
class TestPositiveInteraction:
    """测试正向互动奖励"""

    async def test_positive_interaction_increases_score(
        self, test_db: AsyncSession, test_user: User
    ):
        """测试：正向互动增加 1 分"""
        initial_score = test_user.trust_score

        new_score = await TrustScoreService.adjust_score(
            test_db, test_user.id, "positive_interaction"
        )

        await test_db.refresh(test_user)
        assert new_score == initial_score + 1
        assert test_user.trust_score == initial_score + 1

    async def test_positive_interaction_multiple_times(
        self, test_db: AsyncSession, test_user: User
    ):
        """测试：多次正向互动累积"""
        initial_score = test_user.trust_score

        # 模拟 3 次正向互动（每日上限）
        await TrustScoreService.adjust_score(test_db, test_user.id, "positive_interaction")
        await TrustScoreService.adjust_score(test_db, test_user.id, "positive_interaction")
        await TrustScoreService.adjust_score(test_db, test_user.id, "positive_interaction")

        await test_db.refresh(test_user)
        assert test_user.trust_score == initial_score + 3

    async def test_positive_interaction_with_max_score(
        self, test_db: AsyncSession, test_user: User
    ):
        """测试：正向互动不会超过最高分数"""
        test_user.trust_score = 100
        await test_db.commit()

        new_score = await TrustScoreService.adjust_score(
            test_db, test_user.id, "positive_interaction"
        )

        await test_db.refresh(test_user)
        assert new_score == TrustScoreService.MAX_SCORE
        assert test_user.trust_score == TrustScoreService.MAX_SCORE
