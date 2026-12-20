"""WeMatch FastAPI 主应用"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api import (
    admin,
    auth,
    discovery,
    messages,
    moderation,
    notifications,
    photo_moderation,
    profile,
    safety,
    websocket,
)
from app.core.config import settings
from app.core.database import close_db
from app.core.rate_limit import limiter, rate_limit_exceeded_handler
from app.middleware.last_active import LastActiveMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.services import account_cleanup, pass_cleanup, trust_score_recovery
from app.services.content_moderation import ContentModerationService
from app.services.redis_client import get_redis, redis_client
from app.services.token_blacklist import token_blacklist
from app.services.token_invalidator import TokenInvalidator
from app.services.verification_code import verification_codes
from app.websocket.manager import manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用程式生命周期管理"""
    # 启动时执行
    logger.info("🚀 WeMatch 启动中...")
    # await init_db()  # 暂时注解，等资料库启动后再开启

    # 初始化 Redis 连线给各服务
    try:
        redis_conn = await get_redis()
        logger.info("✅ Redis 连线成功")

        # 设置 Token 黑名单 Redis 连线
        await token_blacklist.set_redis(redis_conn)

        # 设置验证码存储 Redis 连线
        await verification_codes.set_redis(redis_conn)

        # 设置内容审核服务 Redis 连线
        await ContentModerationService.set_redis(redis_conn)

        # 设置 Token 全局失效服务 Redis 连线
        TokenInvalidator.set_redis(redis_conn)

        logger.info("✅ Redis 已整合至 Token 黑名单、验证码存储、内容审核快取、Token 失效服务")
    except Exception as e:
        logger.warning(f"⚠️ Redis 连线失败，服务将使用内存回退模式: {e}")

    # 启动 Token 黑名单定期清理任务（用于内存回退时）
    await token_blacklist.start_cleanup_task()

    # 启动 WebSocket 心跳和清理任务
    await manager.start_background_tasks()

    # 启动删除帐号到期清理任务（30 天宽限期）
    await account_cleanup.start_cleanup_task()

    # 启动信任分数每日恢复任务（低于预设分的用户每日 +1）
    await trust_score_recovery.start_recovery_task()

    # 启动 Pass 记录清理任务（删除 7 天前的跳过记录）
    await pass_cleanup.start_cleanup_task()

    yield
    # 关闭时执行
    logger.info("👋 WeMatch 关闭中...")

    # 停止 Pass 记录清理任务
    await pass_cleanup.stop_cleanup_task()

    # 停止信任分数每日恢复任务
    await trust_score_recovery.stop_recovery_task()

    # 停止删除帐号到期清理任务
    await account_cleanup.stop_cleanup_task()

    # 停止 Token 黑名单清理任务
    await token_blacklist.stop_cleanup_task()

    await redis_client.close()
    await close_db()


# 建立 FastAPI 应用
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="WeMatch 交友平台 API",
    lifespan=lifespan,
    redirect_slashes=False,  # 禁用自动重定向，统一不使用 trailing slash
)

# 全域 IP 速率限制（最先注册 = 最内层，429 回应仍会经过 CORS 取得跨域 Headers）
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# CORS 中间件（安全配置）
# 支援 HttpOnly Cookie + CSRF Token 双重认证模式
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,  # 仅允许指定来源
    allow_credentials=True,  # 允许 Cookie 跨域传送
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],  # 明确指定允许的 HTTP 方法
    allow_headers=[
        "Authorization",  # Bearer Token 认证
        "Content-Type",  # 请求内容类型
        "Accept",  # 接受的响应类型
        "X-CSRF-Token",  # CSRF Token（Double Submit Cookie Pattern）
    ],
    expose_headers=[
        "X-RateLimit-Limit",  # 速率限制上限
        "X-RateLimit-Remaining",  # 剩余可用次数（登入限制与全域速率限制共用）
        "X-RateLimit-Reset",  # 限制重置时间
        "Retry-After",  # 429 时建议的重试等待秒数
        "X-Lockout-Seconds",  # 锁定剩余秒数
    ],
)

# 安全 Headers Middleware（最后注册 = 最外层，确保 CORS preflight 响应也带安全 Headers）
app.add_middleware(SecurityHeadersMiddleware)

# 用户活跃时间更新 Middleware
# 在每个已认证请求成功后自动更新 Profile.last_active
app.add_middleware(LastActiveMiddleware)

# 静态档案（照片上传）
uploads_dir = Path(settings.UPLOAD_DIR)
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")


# ==================== 路由 ====================


@app.get("/")
async def root():
    """根路径"""
    return {"message": "欢迎使用 WeMatch API", "version": settings.VERSION, "docs": "/docs"}


@app.get("/health")
@limiter.exempt
async def health_check():
    """健康检查（包含 Redis 状态，豁免速率限制供监控轮询）

    Returns:
        健康状态资讯，包含服务版本和 Redis 连接状态
    """
    health_status = {
        "status": "healthy",
        "service": "WeMatch API",
        "version": settings.VERSION,
        "redis": {
            "token_blacklist": token_blacklist.is_using_redis(),
            "verification_codes": verification_codes.is_using_redis(),
            "content_moderation": ContentModerationService.is_using_redis(),
        },
    }

    # 尝试 ping Redis（带超时保护）
    try:
        redis_conn = await get_redis()
        # 使用 asyncio.wait_for 添加 1 秒超时
        await asyncio.wait_for(redis_conn.ping(), timeout=1.0)
        health_status["redis"]["connected"] = True
    except TimeoutError:
        health_status["redis"]["connected"] = False
        health_status["redis"]["error"] = "Timeout"
        logger.warning("Redis health check timeout")
    except Exception as e:
        health_status["redis"]["connected"] = False
        health_status["redis"]["error"] = "unavailable"
        logger.warning(f"Redis health check failed: {e}")

    return health_status


# ==================== API 路由 ====================

app.include_router(auth.router, prefix=f"{settings.API_V1_PREFIX}/auth", tags=["认证"])
app.include_router(profile.router, prefix=f"{settings.API_V1_PREFIX}/profile", tags=["个人档案"])
app.include_router(
    discovery.router, prefix=f"{settings.API_V1_PREFIX}/discovery", tags=["探索配对"]
)
app.include_router(websocket.router, tags=["WebSocket"])  # /ws 不在 API prefix 下
app.include_router(messages.router, prefix=f"{settings.API_V1_PREFIX}/messages", tags=["聊天讯息"])
app.include_router(safety.router, prefix=f"{settings.API_V1_PREFIX}/safety", tags=["安全功能"])
app.include_router(admin.router, prefix=f"{settings.API_V1_PREFIX}/admin", tags=["管理后台"])
app.include_router(
    moderation.router, prefix=f"{settings.API_V1_PREFIX}/moderation", tags=["内容审核"]
)
app.include_router(
    notifications.router, prefix=f"{settings.API_V1_PREFIX}/notifications", tags=["通知"]
)
app.include_router(
    photo_moderation.router, prefix=f"{settings.API_V1_PREFIX}/admin/photos", tags=["照片审核"]
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
