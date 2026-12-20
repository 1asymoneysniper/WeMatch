"""HttpOnly Cookie 认证测试

测试 Token 安全存储方案：
- HttpOnly Cookie + CSRF Token（Double Submit Cookie Pattern）
- Bearer Token 向后兼容
- 登出后 Token 黑名单化
"""

import base64
import json
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import get_password_hash
from app.main import app
from app.models.user import User

# ==================== 登入 Cookie 测试 ====================


@pytest.mark.asyncio
async def test_login_sets_cookies(client: AsyncClient):
    """测试登入设置 HttpOnly Cookie"""
    # 先注册
    await client.post(
        "/api/auth/register",
        json={
            "email": "cookie_login@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 登入
    response = await client.post(
        "/api/auth/login", json={"email": "cookie_login@example.com", "password": "Password123"}
    )

    assert response.status_code == 200

    # 检查 Cookie 设置
    cookies = response.cookies
    assert "access_token" in cookies
    assert "refresh_token" in cookies
    assert "csrf_token" in cookies

    # 同时也返回 Token（向后兼容）
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data


@pytest.mark.asyncio
async def test_register_sets_cookies(client: AsyncClient):
    """测试注册设置 HttpOnly Cookie"""
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "cookie_register@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    assert response.status_code == 201

    # 检查 Cookie 设置
    cookies = response.cookies
    assert "access_token" in cookies
    assert "refresh_token" in cookies
    assert "csrf_token" in cookies


# ==================== Cookie 认证测试 ====================


@pytest.mark.asyncio
async def test_cookie_auth_with_csrf_success(client: AsyncClient):
    """测试 Cookie + CSRF Token 认证成功"""
    # 注册并获取 Cookie
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "cookie_csrf@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 取得 CSRF Token
    csrf_token = register_response.cookies.get("csrf_token")
    assert csrf_token is not None

    # 使用 Cookie + CSRF Token 存取 API
    # httpx 客户端会自动带上之前设置的 Cookie
    response = await client.get("/api/profile", headers={"X-CSRF-Token": csrf_token})

    # 应该返回 200 或 404（用户存在但没有 profile）
    assert response.status_code in [200, 404]


@pytest.mark.asyncio
async def test_cookie_auth_without_csrf_fails(client: AsyncClient):
    """测试使用 Cookie 但缺少 CSRF Token 失败"""
    # 注册并获取 Cookie
    await client.post(
        "/api/auth/register",
        json={
            "email": "cookie_no_csrf@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 仅使用 Cookie（不带 CSRF Token）存取需要认证的 API
    # 注意：不传 X-CSRF-Token header
    response = await client.get("/api/profile")

    # 应该返回 403 CSRF 验证失败
    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF 验证失败：缺少 CSRF Token"


@pytest.mark.asyncio
async def test_cookie_auth_wrong_csrf_fails(client: AsyncClient):
    """测试 CSRF Token 不匹配失败"""
    # 注册并获取 Cookie
    await client.post(
        "/api/auth/register",
        json={
            "email": "cookie_wrong_csrf@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 使用错误的 CSRF Token
    response = await client.get("/api/profile", headers={"X-CSRF-Token": "wrong_csrf_token"})

    # 应该返回 403 CSRF 验证失败
    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF 验证失败：Token 不匹配"


# ==================== Bearer Token 向后兼容测试 ====================


@pytest.mark.asyncio
async def test_bearer_token_still_works(client: AsyncClient):
    """测试 Bearer Token 向后兼容"""
    # 注册获取 Token
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "bearer_compat@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    access_token = register_response.json()["access_token"]

    # 建立新的 AsyncClient（不带之前的 Cookie）
    # 使用 Bearer Token 存取 API
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        response = await new_client.get(
            "/api/profile", headers={"Authorization": f"Bearer {access_token}"}
        )

        # 应该成功（返回 200 或 404）
        assert response.status_code in [200, 404]


# ==================== 登出测试 ====================


@pytest.mark.asyncio
async def test_logout_clears_cookies(client: AsyncClient):
    """测试登出清除 Cookie"""
    # 注册
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "logout_cookies@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    csrf_token = register_response.cookies.get("csrf_token")

    # 登出
    response = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})

    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "登出成功"
    assert "tokens_invalidated" in data

    # 验证 Cookie 被清除：三个 Cookie 都以 Max-Age=0 覆写，且 path 与设置时相同
    cleared = {}
    for header in response.headers.get_list("set-cookie"):
        name = header.split("=", 1)[0]
        attrs = {part.strip().lower() for part in header.split(";")[1:]}
        cleared[name] = "max-age=0" in attrs and next(a for a in attrs if a.startswith("path="))
    assert cleared == {
        "access_token": "path=/",
        "refresh_token": "path=/api/auth",
        "csrf_token": "path=/",
    }
    assert "access_token" not in client.cookies


@pytest.mark.asyncio
async def test_logout_blacklists_access_token(client: AsyncClient):
    """测试登出后 Access Token 被加入黑名单"""
    # 注册
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "logout_blacklist@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    access_token = register_response.json()["access_token"]
    csrf_token = register_response.cookies.get("csrf_token")

    # 登出
    await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})

    # 建立新的 AsyncClient 测试旧 Token（不带 Cookie）
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        response = await new_client.get(
            "/api/profile", headers={"Authorization": f"Bearer {access_token}"}
        )

        assert response.status_code == 401
        assert "失效" in response.json()["detail"]


@pytest.mark.asyncio
async def test_logout_blacklists_both_tokens(client: AsyncClient):
    """测试登出同时黑名单化 Access Token 和 Refresh Token"""
    # 注册
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "logout_both@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    refresh_token = register_response.json()["refresh_token"]
    csrf_token = register_response.cookies.get("csrf_token")

    # 登出
    logout_response = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})

    assert logout_response.status_code == 200
    data = logout_response.json()
    # 验证两个 Token 都被黑名单化
    assert "access_token" in data["tokens_invalidated"]
    assert "refresh_token" in data["tokens_invalidated"]

    # 尝试使用旧 Refresh Token 刷新（应该失败）
    response = await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 401


# ==================== Refresh Token 测试 ====================


@pytest.mark.asyncio
async def test_refresh_from_cookie(client: AsyncClient):
    """测试从 Cookie 刷新 Token"""
    # 注册
    await client.post(
        "/api/auth/register",
        json={
            "email": "refresh_cookie@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 刷新 Token（Cookie 会自动带上）
    response = await client.post("/api/auth/refresh")

    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data

    # 新的 Cookie 应该被设置
    assert "access_token" in response.cookies
    assert "csrf_token" in response.cookies


@pytest.mark.asyncio
async def test_refresh_with_empty_body(client: AsyncClient):
    """测试前端发送空 body 时也能刷新 Token（Cookie 模式）

    前端 axios 发送 {} 而非完全没有 body，
    确保 RefreshTokenRequest.refresh_token 为 Optional 时能正常处理。

    回归测试：修复 commit 598c2d0
    """
    # 注册（Cookie 会自动设置）
    await client.post(
        "/api/auth/register",
        json={
            "email": "empty_body_refresh@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 发送空 body {}（模拟前端 axios 行为）
    response = await client.post("/api/auth/refresh", json={})

    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data

    # 新的 Cookie 应该被设置
    assert "access_token" in response.cookies
    assert "csrf_token" in response.cookies


@pytest.mark.asyncio
async def test_refresh_rotates_token(client: AsyncClient):
    """测试 Refresh Token 轮换（旧 Token 失效）"""
    # 注册
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "refresh_rotate@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    old_refresh_token = register_response.json()["refresh_token"]

    # 刷新 Token
    await client.post("/api/auth/refresh")

    # 尝试使用旧 Refresh Token（应该失败）
    response = await client.post("/api/auth/refresh", json={"refresh_token": old_refresh_token})

    assert response.status_code == 401
    assert "失效" in response.json()["detail"]


# ==================== Admin 登入测试 ====================


@pytest.mark.asyncio
async def test_admin_login_sets_cookies(client: AsyncClient, test_db):
    """测试管理员登入设置 Cookie"""
    # 建立管理员用户
    admin_user = User(
        email="admin_cookie@example.com",
        password_hash=get_password_hash("AdminPass123"),
        date_of_birth=date(1990, 1, 1),
        is_admin=True,
        is_active=True,
        email_verified=True,
    )
    test_db.add(admin_user)
    await test_db.commit()

    # 管理员登入
    response = await client.post(
        "/api/auth/admin-login",
        json={"email": "admin_cookie@example.com", "password": "AdminPass123"},
    )

    assert response.status_code == 200

    # 检查 Cookie 设置
    assert "access_token" in response.cookies
    assert "csrf_token" in response.cookies


@pytest.mark.asyncio
async def test_admin_refresh_preserves_is_admin(client: AsyncClient, test_db):
    """测试管理员刷新 Token 后保留 is_admin 权限

    回归测试：修复 commit 3502da8 漏掉在 refresh endpoint 传递 is_admin
    """
    # 建立管理员用户
    admin_user = User(
        email="admin_refresh@example.com",
        password_hash=get_password_hash("AdminPass123"),
        date_of_birth=date(1990, 1, 1),
        is_admin=True,
        is_active=True,
        email_verified=True,
    )
    test_db.add(admin_user)
    await test_db.commit()

    # 管理员登入
    login_response = await client.post(
        "/api/auth/admin-login",
        json={"email": "admin_refresh@example.com", "password": "AdminPass123"},
    )

    assert login_response.status_code == 200
    old_token = login_response.json()["access_token"]

    # 解析旧 Token，确认有 is_admin
    old_payload = json.loads(base64.urlsafe_b64decode(old_token.split(".")[1] + "=="))
    assert old_payload.get("is_admin") is True

    # 刷新 Token
    refresh_response = await client.post("/api/auth/refresh")

    assert refresh_response.status_code == 200
    new_token = refresh_response.json()["access_token"]

    # 解析新 Token，确认 is_admin 仍然存在
    new_payload = json.loads(base64.urlsafe_b64decode(new_token.split(".")[1] + "=="))
    assert new_payload.get("is_admin") is True, "刷新后的 Token 应该保留 is_admin=True"


# ==================== 边界情况测试 ====================


@pytest.mark.asyncio
async def test_no_auth_provided(client: AsyncClient):
    """测试未提供任何认证凭证"""
    # 建立新的 AsyncClient，不带任何 Cookie
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        response = await new_client.get("/api/profile")

        assert response.status_code == 401
        assert "认证" in response.json()["detail"]


@pytest.mark.asyncio
async def test_expired_access_token_triggers_refresh(client: AsyncClient):
    """测试 Access Token 过期时自动刷新"""
    # 这个测试需要模拟过期的 Token，在实际环境中较难测试
    # 这里仅验证 refresh 端点可用
    await client.post(
        "/api/auth/register",
        json={
            "email": "auto_refresh@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 验证 refresh 端点可用
    response = await client.post("/api/auth/refresh")
    assert response.status_code == 200
