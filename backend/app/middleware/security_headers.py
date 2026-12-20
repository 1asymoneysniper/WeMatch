"""HTTP Security Headers Middleware

为所有响应加上安全相关 HTTP Headers：
- Strict-Transport-Security (HSTS)：强制浏览器使用 HTTPS（HTTP 连线下浏览器会忽略此 header，开发环境无影响）
- X-Content-Type-Options：防止 MIME 嗅探攻击
- X-Frame-Options：防止点击劫持（Clickjacking）
- Referrer-Policy：避免跨站泄漏来源 URL（交友平台隐私考量）
- Content-Security-Policy：API 响应采最严格策略；img-src 'self' 允许直接浏览 /uploads 图片

/docs 与 /redoc 不套用 CSP（Swagger UI / ReDoc 需载入 CDN 脚本与 inline script）。
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Receive, Scope, Send

# CSP 豁免路径前缀（API 文件页面）
CSP_EXEMPT_PREFIXES = ("/docs", "/redoc")

SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}

CONTENT_SECURITY_POLICY = "default-src 'none'; img-src 'self'; frame-ancestors 'none'"


class SecurityHeadersMiddleware:
    """为所有 HTTP 响应加上安全 Headers 的 Middleware（纯 ASGI）"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if not path.startswith(CSP_EXEMPT_PREFIXES):
                    headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
            await send(message)

        await self.app(scope, receive, send_wrapper)
