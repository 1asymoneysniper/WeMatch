"""信任分数每日恢复服务

低于预设分（50）的用户每日 +1，恢复到预设分为止：
- 解决被误报用户因配对权重降低、难以透过互动翻身的恶性循环
- 上限为预设分：真正违规者无法靠时间恢复高信任状态
- 排除软删除（deleted_at）与被停权（is_active=False）用户
- 以 Redis 日期锁（SET NX）确保每日只执行一次（应用重启不重复加分）
- 每笔恢复写入 trust_score_logs 审计日志

背景任务模式同 account_cleanup：lifespan 启动/停止，先等待再执行。
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.expression import func

from app.core.database import AsyncSessionLocal
from app.models.trust_score_log import TrustScoreLog
from app.models.user import User
from app.services.redis_client import redis_client
from app.services.trust_score import TrustScoreService

logger = logging.getLogger(__name__)

DAILY_RECOVERY_ACTION = "daily_recovery"

# 检查间隔（秒）：每小时检查当日是否已执行
RECOVERY_CHECK_INTERVAL_SECONDS = 60 * 60

# Redis 日期锁 TTL（48 小时，跨日后自动过期）
RECOVERY_LOCK_TTL_SECONDS = 48 * 60 * 60

_recovery_task: asyncio.Task | None = None


def _lock_key(date_str: str) -> str:
    return f"trust:daily_recovery:{date_str}"


async def apply_daily_recovery(db: AsyncSession | None = None) -> int:
    """为低于预设分的活跃用户加分（含审计日志）

    Note:
        不含防重复执行保护，呼叫端需确保每日只执行一次
        （见 run_daily_recovery_once）。

    Args:
        db: 测试时可注入 session；未提供时自建

    Returns:
        int: 本次恢复的用户数
    """
    if db is not None:
        return await _apply(db)

    async with AsyncSessionLocal() as session:
        return await _apply(session)


async def _apply(db: AsyncSession) -> int:
    adjustment = TrustScoreService.ADJUSTMENTS[DAILY_RECOVERY_ACTION]

    # 批次原子更新并取回新分数，供审计日志写入（同一交易提交）
    result = await db.execute(
        update(User)
        .where(
            User.trust_score < TrustScoreService.DEFAULT_SCORE,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        .values(
            trust_score=func.least(TrustScoreService.DEFAULT_SCORE, User.trust_score + adjustment)
        )
        .returning(User.id, User.trust_score)
    )
    rows = result.all()

    db.add_all(
        TrustScoreLog(
            user_id=row.id,
            action=DAILY_RECOVERY_ACTION,
            adjustment=adjustment,
            new_score=row.trust_score,
            reason="每日自动恢复",
        )
        for row in rows
    )
    await db.commit()

    return len(rows)


async def run_daily_recovery_once(db: AsyncSession | None = None) -> int:
    """若今日尚未执行则执行恢复（Redis SET NX 日期锁防重复）

    Args:
        db: 测试时可注入 session；未提供时自建

    Returns:
        int: 本次恢复的用户数（已执行过或 Redis 不可用时为 0）
    """
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    try:
        redis_conn = await redis_client.get_connection()
        acquired = await redis_conn.set(
            _lock_key(today), "1", nx=True, ex=RECOVERY_LOCK_TTL_SECONDS
        )
    except Exception as e:
        # 无锁时跳过本轮（宁可延后也不重复加分），下一轮再试
        logger.warning(f"Trust score recovery skipped, Redis unavailable: {e}")
        return 0

    if not acquired:
        return 0

    try:
        recovered = await apply_daily_recovery(db)
        if recovered:
            logger.info(f"Trust score daily recovery: +1 for {recovered} users")
        return recovered
    except Exception:
        # 执行失败时释放日期锁，让下一轮重试
        with contextlib.suppress(Exception):
            await redis_conn.delete(_lock_key(today))
        raise


async def start_recovery_task() -> None:
    """启动定期恢复任务（lifespan 启动时呼叫）"""
    global _recovery_task
    if _recovery_task is None:
        _recovery_task = asyncio.create_task(_periodic_recovery())
        logger.info("Started trust score recovery task")


async def stop_recovery_task() -> None:
    """停止定期恢复任务（lifespan 关闭时呼叫）"""
    global _recovery_task
    if _recovery_task is not None:
        _recovery_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _recovery_task
        _recovery_task = None
        logger.info("Stopped trust score recovery task")


async def _periodic_recovery() -> None:
    """每小时检查当日是否已执行（先等待再执行，避免启动时抢占资源）"""
    while True:
        try:
            await asyncio.sleep(RECOVERY_CHECK_INTERVAL_SECONDS)
            await run_daily_recovery_once()
        except asyncio.CancelledError:
            logger.info("Trust score recovery task cancelled")
            break
        except Exception as e:
            logger.error(f"Error in trust score recovery: {e}", exc_info=True)
