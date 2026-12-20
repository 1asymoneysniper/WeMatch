"""Pass 记录清理服务

跳过记录仅在 24 小时内影响探索结果（以 passed_at 计算），
保留 7 天缓冲后即可删除，避免资料表无限增长。

背景任务模式同 account_cleanup：lifespan 启动/停止，先等待再执行。
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.match import Pass

logger = logging.getLogger(__name__)

# 保留天数（查询仅用到 24 小时内的记录，7 天提供充足缓冲）
PASS_RETENTION_DAYS = 7

# 清理任务执行间隔（秒）：每日一次
CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60

_cleanup_task: asyncio.Task | None = None


async def purge_old_passes(db: AsyncSession | None = None) -> int:
    """删除保留期外的跳过记录

    Args:
        db: 测试时可注入 session；未提供时自建

    Returns:
        int: 本次删除的记录数
    """
    if db is not None:
        return await _purge(db)

    async with AsyncSessionLocal() as session:
        return await _purge(session)


async def _purge(db: AsyncSession) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=PASS_RETENTION_DAYS)
    result = await db.execute(delete(Pass).where(Pass.passed_at < cutoff))
    await db.commit()
    return result.rowcount or 0


async def start_cleanup_task() -> None:
    """启动定期清理任务（lifespan 启动时呼叫）"""
    global _cleanup_task
    if _cleanup_task is None:
        _cleanup_task = asyncio.create_task(_periodic_cleanup())
        logger.info("Started pass cleanup task")


async def stop_cleanup_task() -> None:
    """停止定期清理任务（lifespan 关闭时呼叫）"""
    global _cleanup_task
    if _cleanup_task is not None:
        _cleanup_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _cleanup_task
        _cleanup_task = None
        logger.info("Stopped pass cleanup task")


async def _periodic_cleanup() -> None:
    """定期清除过期跳过记录（先等待再执行，避免启动时抢占资源）"""
    while True:
        try:
            await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
            purged = await purge_old_passes()
            if purged:
                logger.info(f"Pass cleanup: purged {purged} old pass records")
        except asyncio.CancelledError:
            logger.info("Pass cleanup task cancelled")
            break
        except Exception as e:
            logger.error(f"Error in pass cleanup: {e}", exc_info=True)
