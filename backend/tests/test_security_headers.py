"""Security Headers Middleware 测试"""

import pytest
from httpx import AsyncClient

from app.middleware.security_headers import CONTENT_SECURITY_POLICY


@pytest.mark.asyncio
async def test_security_headers_on_api_response(client: AsyncClient):
    """测试 API 响应包含所有安全 Headers"""
    response = await client.get("/health")
    assert response.status_code == 200

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "max-age=31536000" in response.headers["Strict-Transport-Security"]
    assert response.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY


@pytest.mark.asyncio
async def test_csp_blocks_external_resources(client: AsyncClient):
    """测试 CSP 采最严格策略（default-src 'none'）"""
    response = await client.get("/")
    csp = response.headers["Content-Security-Policy"]

    assert "default-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    # 允许直接浏览 /uploads 图片
    assert "img-src 'self'" in csp


@pytest.mark.asyncio
async def test_docs_exempt_from_csp(client: AsyncClient):
    """测试 /docs 豁免 CSP（Swagger UI 需载入 CDN 脚本），但仍有其他安全 Headers"""
    response = await client.get("/docs")
    assert response.status_code == 200

    assert "Content-Security-Policy" not in response.headers
    # 其他安全 Headers 仍须存在
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


@pytest.mark.asyncio
async def test_security_headers_on_error_response(client: AsyncClient):
    """测试错误响应（404）也包含安全 Headers"""
    response = await client.get("/api/nonexistent-path")
    assert response.status_code == 404

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
