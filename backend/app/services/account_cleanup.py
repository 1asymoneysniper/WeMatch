"""帐号到期清理服务

删除帐号功能：用户请求删除后进入宽限期（User.deleted_at 标记），
宽限期内重新登入可复原；到期后由此服务永久删除资料库资料
（关联表均为 ondelete=CASCADE 连带清除）、照片档案与 Redis 记录。
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.match import Match
from app.models.user import User
from app.services.file_storage import file_storage
from app.services.redis_client import redis_client

logger = logging.getLogger(__name__)

# 宽限期天数（login 复原与到期清理共用）
GRACE_PERIOD_DAYS = 30

# 清理任务执行间隔（秒）
CLEANUP_INTERVAL_SECONDS = 6 * 60 * 60

_cleanup_task: asyncio.Task | None = None


async def purge_expired_accounts(db: AsyncSession | None = None) -> int:
    """永久删除宽限期已过的帐号

    Args:
        db: 测试时可注入 session；未提供时自建

    Returns:
        int: 本次清除的帐号数
    """
    if db is not None:
        return await _purge(db)

    async with AsyncSessionLocal() as session:
        return await _purge(session)


async def _purge(db: AsyncSession) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=GRACE_PERIOD_DAYS)
    result = await db.execute(
        select(User).where(User.deleted_at.is_not(None), User.deleted_at < cutoff)
    )
    users = result.scalars().all()

    purged = 0
    for user in users:
        user_id = str(user.id)
        try:
            # 先取出涉及的配对 ID，删除后才能清理聊天图片目录
            match_result = await db.execute(
                select(Match.id).where(or_(Match.user1_id == user.id, Match.user2_id == user.id))
            )
            match_ids = [str(match_id) for match_id in match_result.scalars().all()]

            # 关联表均为 ondelete=CASCADE，删除 User row 即连带清除
            await db.delete(user)
            await db.commit()

            file_storage.delete_user_photo_dir(user_id)
            for match_id in match_ids:
                file_storage.delete_chat_image_dir(match_id)

            await _cleanup_redis_keys(user_id)

            purged += 1
            logger.info(f"Purged expired account {user_id}")
        except Exception as e:
            # 单笔失败不影响其他帐号的清理
            await db.rollback()
            logger.error(f"Failed to purge account {user_id}: {e}", exc_info=True)

    return purged


async def _cleanup_redis_keys(user_id: str) -> None:
    """清除该用户残留的 Redis Key（其余 key 均有 TTL 会自动过期）"""
    try:
        redis_conn = await redis_client.get_connection()
        await redis_conn.delete(f"token_invalidated:{user_id}")
    except Exception as e:
        logger.warning(f"Failed to clean Redis keys for user {user_id}: {e}")


async def start_cleanup_task() -> None:
    """启动定期清理任务（lifespan 启动时呼叫）"""
    global _cleanup_task
    if _cleanup_task is None:
        _cleanup_task = asyncio.create_task(_periodic_cleanup())
        logger.info("Started account cleanup task")


async def stop_cleanup_task() -> None:
    """停止定期清理任务（lifespan 关闭时呼叫）"""
    global _cleanup_task
    if _cleanup_task is not None:
        _cleanup_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _cleanup_task
        _cleanup_task = None
        logger.info("Stopped account cleanup task")


async def _periodic_cleanup() -> None:
    """定期清除到期帐号（先等待再执行，避免启动时抢占资源）"""
    while True:
        try:
            await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
            purged = await purge_expired_accounts()
            if purged:
                logger.info(f"Account cleanup: purged {purged} expired accounts")
        except asyncio.CancelledError:
            logger.info("Account cleanup task cancelled")
            break
        except Exception as e:
            logger.error(f"Error in account cleanup: {e}", exc_info=True)
