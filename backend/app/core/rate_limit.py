"""全域 IP 速率限制（slowapi + Redis）

与既有 email-based 防护（LoginLimiter / VerificationLimiter）互补：
- 全域限制：所有 API 端点共用一个 per-IP 计数（application_limits，scope=global）
- 认证端点：登入/注册/管理员登入另设更严格的 per-IP 限制（@limiter.limit 装饰器，
  由装饰器独立计数，不计入全域计数）
- 豁免：/health 健康检查；/uploads 静态档案（Mount 路由不经过 SlowAPIMiddleware）
- Redis 不可用时自动回退内存计数（单实例部署下行为一致）

反向代理注意事项：
get_remote_address 取自 request.client.host。生产环境位于 Nginx 等反向代理后方时，
uvicorn 需以 --proxy-headers --forwarded-allow-ips='<代理 IP>' 启动，
request.client.host 才会是 X-Forwarded-For 中的真实用户 IP（直接信任
X-Forwarded-For header 会被伪造，故不在应用层解析）。
"""

from fastapi import Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import settings

limiter = Limiter(
    key_func=get_remote_address,
    application_limits=[settings.RATE_LIMIT_GLOBAL],
    storage_uri=settings.REDIS_URL,
    in_memory_fallback_enabled=True,
    headers_enabled=True,  # 注入 X-RateLimit-* 与 Retry-After headers
    enabled=settings.RATE_LIMIT_ENABLED,
)


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """429 回应处理（同步函数：SlowAPIMiddleware 的同步路径也能使用）"""
    response = JSONResponse(
        {"detail": "请求过于频繁，请稍后再试"},
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
    )
    # 注入 Retry-After / X-RateLimit-* headers
    return request.app.state.limiter._inject_headers(response, request.state.view_rate_limit)
