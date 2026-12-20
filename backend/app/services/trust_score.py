"""信任分数服务

管理用户信任分数的调整、查询和限制功能。

Redis Key 设计:
- trust:daily_messages:{user_id}:{YYYY-MM-DD} - 每日讯息计数 (TTL: 86400 秒)
- chat:last_sender:{match_id} - 配对最后发送者 (TTL: 86400 秒)
- trust:positive_interaction:{match_id}:{YYYY-MM-DD} - 配对每日正向互动状态 (TTL: 86400 秒)
- trust:positive_daily_total:{user_id}:{YYYY-MM-DD} - 用户每日正向互动总获得量 (TTL: 86400 秒)

分数范围: 0-100
- 100: 高度信任用户
- 50: 新用户预设值
- 20: 限制阈值
- 0: 最低分（高度可疑）
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.expression import func

from app.models.trust_score_log import TrustScoreLog
from app.models.user import User


class TrustScoreService:
    """信任分数管理服务"""

    # 分数边界
    MIN_SCORE = 0
    MAX_SCORE = 100
    DEFAULT_SCORE = 50

    # 限制阈值
    RESTRICTION_THRESHOLD = 20

    # 低信任用户每日讯息上限
    LOW_TRUST_MESSAGE_LIMIT = 20

    # 分数调整值
    ADJUSTMENTS = {
        # 正向行为
        "email_verified": +5,
        "received_like": +1,
        "match_created": +2,
        # 配对内双向回讯（websocket 触发，每配对每日 3 次、每人每日 +3 上限）
        "positive_interaction": +1,
        # 负向行为（举报需管理员确认后才扣分）
        "report_confirmed": -10,
        "content_violation": -3,
        "blocked": -2,
        # 恢复行为（上限为预设分 50，不降低现有分数）
        "report_rejected": +5,  # 举报被驳回的补偿
        "daily_recovery": +1,  # 每日自动恢复（由 trust_score_recovery 批次套用）
        # 误判救济：content_violation 的镜像退还，不设 50 分上限
        "appeal_approved": +3,
    }

    # 恢复类行为：加分以 DEFAULT_SCORE 为上限，避免违规者轻易恢复高信任状态
    RECOVERY_ACTIONS = frozenset({"report_rejected", "daily_recovery"})

    @classmethod
    async def adjust_score(
        cls, db: AsyncSession, user_id: uuid.UUID, action: str, reason: str | None = None
    ) -> int:
        """
        调整用户信任分数

        Args:
            db: 资料库 Session
            user_id: 用户 ID
            action: 行为类型（见 ADJUSTMENTS）
            reason: 调整原因（可选，写入审计日志）

        Returns:
            调整后的分数

        Raises:
            ValueError: 未知的行为类型
        """
        if action not in cls.ADJUSTMENTS:
            raise ValueError(f"未知的行为类型: {action}")

        adjustment = cls.ADJUSTMENTS[action]

        if action in cls.RECOVERY_ACTIONS:
            # 恢复类行为：以预设分为上限，且不降低已高于上限的分数
            new_score_expr = func.greatest(
                User.trust_score,
                func.least(cls.DEFAULT_SCORE, User.trust_score + adjustment),
            )
        else:
            new_score_expr = func.least(
                cls.MAX_SCORE,
                func.greatest(cls.MIN_SCORE, User.trust_score + adjustment),
            )

        # 原子更新：在资料库端计算新分数，避免 read-then-write 竞态条件
        result = await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(trust_score=new_score_expr)
            .returning(User.trust_score)
        )
        row = result.scalar_one_or_none()

        if row is None:
            raise ValueError(f"用户不存在: {user_id}")

        # 审计日志与分数更新在同一交易提交
        db.add(
            TrustScoreLog(
                user_id=user_id,
                action=action,
                adjustment=adjustment,
                new_score=row,
                reason=reason,
            )
        )
        await db.commit()

        return row

    @classmethod
    async def get_score(cls, db: AsyncSession, user_id: uuid.UUID) -> int:
        """
        获取用户当前信任分数

        Args:
            db: 资料库 Session
            user_id: 用户 ID

        Returns:
            信任分数（用户不存在时返回预设值）
        """
        result = await db.execute(select(User.trust_score).where(User.id == user_id))
        score = result.scalar_one_or_none()

        return score if score is not None else cls.DEFAULT_SCORE

    @classmethod
    async def is_restricted(cls, db: AsyncSession, user_id: uuid.UUID) -> bool:
        """
        检查用户是否处于受限状态

        Args:
            db: 资料库 Session
            user_id: 用户 ID

        Returns:
            True 表示受限，False 表示正常
        """
        score = await cls.get_score(db, user_id)
        return score < cls.RESTRICTION_THRESHOLD

    @classmethod
    async def check_message_rate_limit(
        cls, user_id: uuid.UUID, trust_score: int, redis
    ) -> tuple[bool, int]:
        """
        检查低信任用户的讯息速率限制

        Args:
            user_id: 用户 ID
            trust_score: 用户当前信任分数
            redis: Redis 连线

        Returns:
            (can_send, remaining): 是否可发送, 剩余可发送数量
            - can_send: True 表示可以发送
            - remaining: 剩余可发送数量（-1 表示无限制）
        """
        # 正常用户无限制
        if trust_score >= cls.RESTRICTION_THRESHOLD:
            return True, -1

        # 获取今日已发送数量
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        key = f"trust:daily_messages:{user_id}:{today}"

        count_str = await redis.get(key)
        current_count = int(count_str) if count_str else 0

        remaining = cls.LOW_TRUST_MESSAGE_LIMIT - current_count
        can_send = remaining > 0

        return can_send, max(0, remaining)

    @classmethod
    async def record_message_sent(cls, user_id: uuid.UUID, redis) -> int:
        """
        记录用户发送讯息（用于限制计数）

        Args:
            user_id: 用户 ID
            redis: Redis 连线

        Returns:
            今日已发送的讯息数量
        """
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        key = f"trust:daily_messages:{user_id}:{today}"

        # 增加计数
        count = await redis.incr(key)

        # 设定过期时间（24 小时）
        await redis.expire(key, 86400)

        return count
