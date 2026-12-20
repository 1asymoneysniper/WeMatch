"""用户活跃时间更新 Middleware

在每个已认证请求成功后自动更新 Profile.last_active，
让配对算法的活跃度评分能正常运作。
"""

import contextlib
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.database import AsyncSessionLocal
from app.core.security import decode_token
from app.models.profile import Profile
from app.services.redis_client import redis_client

logger = logging.getLogger(__name__)

# 可覆写的 session factory（用于测试）
_session_factory: async_sessionmaker | None = None

# 节流设定（秒），0 表示不节流
_throttle_seconds: int = 300


def set_session_factory(factory: async_sessionmaker) -> None:
    """设置 session factory（用于测试）"""
    global _session_factory
    _session_factory = factory


def reset_session_factory() -> None:
    """重置 session factory"""
    global _session_factory
    _session_factory = None


def get_session_factory() -> async_sessionmaker:
    """取得 session factory"""
    return _session_factory or AsyncSessionLocal


def set_throttle_seconds(seconds: int) -> None:
    """设置节流秒数（用于测试，0 表示不节流）"""
    global _throttle_seconds
    _throttle_seconds = seconds


def reset_throttle_seconds() -> None:
    """重置节流秒数为预设值（300 秒）"""
    global _throttle_seconds
    _throttle_seconds = 300


class LastActiveMiddleware:
    """更新用户最后活跃时间的 Middleware（纯 ASGI）

    设计考量：
    1. 使用纯 ASGI middleware（避免 BaseHTTPMiddleware 的 anyio task 开销）
    2. 使用 Redis 节流（同一用户 5 分钟内只更新一次 DB）
    3. 使用独立的 DB session（避免影响请求的事务）
    4. 错误静默处理（不影响原请求）
    5. 仅在请求成功（2xx）时更新
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        status_code: int | None = None

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        await self.app(scope, receive, send_wrapper)

        # 请求成功后（2xx），尝试更新 last_active
        if status_code and 200 <= status_code < 300:
            request = Request(scope)
            user_id = _extract_user_id(request)
            if user_id:
                await _throttled_update(user_id)


def _extract_user_id(request: Request) -> str | None:
    """从请求中提取 user_id

    支援两种认证模式：
    1. Cookie 认证：从 access_token cookie 读取
    2. Bearer Token：从 Authorization header 读取
    """
    # 优先尝试 Cookie
    token = request.cookies.get("access_token")

    # 回退到 Bearer Token
    if not token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]

    if not token:
        return None

    # 解码 Token（仅提取 user_id）
    try:
        payload = decode_token(token)
        if payload and payload.get("type") == "access":
            return payload.get("sub")
    except Exception:
        pass

    return None


async def _throttled_update(user_id: str) -> None:
    """节流更新 last_active（同一用户在节流时间内只更新一次 DB）

    使用 Redis 记录最近更新时间，避免高频端点产生大量 DB 写入。
    Redis 不可用时降级为每次更新（维持原有行为）。
    """
    conn = None
    redis_key = f"last_active:{user_id}"

    # 尝试 Redis 节流检查
    if _throttle_seconds > 0:
        try:
            conn = await redis_client.get_connection()
            if await conn.get(redis_key):
                return
        except Exception:
            conn = None

    # 更新 DB
    await _update_last_active(user_id)

    # 更新成功后设置节流 key
    if conn:
        with contextlib.suppress(Exception):
            await conn.set(redis_key, "1", ex=_throttle_seconds)


async def _update_last_active(user_id: str) -> None:
    """更新用户的 last_active 时间

    使用独立 session，错误静默处理。
    """
    try:
        session_factory = get_session_factory()
        async with session_factory() as session:
            await session.execute(
                update(Profile)
                .where(Profile.user_id == UUID(user_id))
                .values(last_active=datetime.now(UTC))
            )
            await session.commit()
            logger.debug(f"Updated last_active for user {user_id}")
    except Exception as e:
        # 错误静默处理，不影响原请求
        logger.warning(f"Failed to update last_active for user {user_id}: {e}")
