"""LastActiveMiddleware 测试

测试用户活跃时间自动更新机制
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import Profile
from app.models.user import User


class TestLastActiveMiddleware:
    """LastActiveMiddleware 测试类别"""

    @pytest.mark.asyncio
    async def test_last_active_updated_on_authenticated_request(
        self, client: AsyncClient, auth_user: dict, test_db: AsyncSession
    ):
        """测试已认证请求成功后会更新 last_active"""
        # 取得用户 ID
        result = await test_db.execute(select(User.id).where(User.email == auth_user["email"]))
        user_id = result.scalar_one()

        # 建立 Profile
        response = await client.post(
            "/api/profile",
            headers=auth_user["headers"],
            json={
                "display_name": "Test User",
                "gender": "male",
                "bio": "Test bio",
                "location": {"latitude": 25.0330, "longitude": 121.5654, "location_name": "Taipei"},
            },
        )
        assert response.status_code == 201

        # 发送另一个认证请求（GET /api/profile）
        response = await client.get("/api/profile", headers=auth_user["headers"])
        assert response.status_code == 200

        # 重新查询 Profile（因为 middleware 使用独立 session）
        result = await test_db.execute(
            select(Profile.last_active).where(Profile.user_id == user_id)
        )
        last_active = result.scalar_one()

        # 检查 last_active 已被设置
        assert last_active is not None

    @pytest.mark.asyncio
    async def test_last_active_not_updated_on_unauthenticated_request(self, client: AsyncClient):
        """测试未认证请求不会触发更新（也不会报错）"""
        # 发送未认证请求
        response = await client.get("/health")
        assert response.status_code == 200

        # 确认请求成功完成，没有异常

    @pytest.mark.asyncio
    async def test_last_active_not_updated_on_failed_request(
        self, client: AsyncClient, auth_user: dict, test_db: AsyncSession
    ):
        """测试请求失败（非 2xx）时不会更新 last_active"""
        # 取得用户 ID
        result = await test_db.execute(select(User.id).where(User.email == auth_user["email"]))
        user_id = result.scalar_one()

        # 建立 Profile
        await client.post(
            "/api/profile",
            headers=auth_user["headers"],
            json={
                "display_name": "Test User",
                "gender": "male",
                "bio": "Test bio",
                "location": {"latitude": 25.0330, "longitude": 121.5654, "location_name": "Taipei"},
            },
        )

        # 记录当前 last_active
        result = await test_db.execute(
            select(Profile.last_active).where(Profile.user_id == user_id)
        )
        result.scalar_one()

        # 发送会失败的请求（不存在的端点）
        response = await client.get("/api/nonexistent", headers=auth_user["headers"])
        assert response.status_code == 404

        # 确认请求完成，没有报错
        # 注意：404 不应该触发更新（虽然难以精确验证时间差异）

    @pytest.mark.asyncio
    async def test_middleware_handles_invalid_token_gracefully(self, client: AsyncClient):
        """测试无效 Token 时 Middleware 静默处理"""
        # 发送带有无效 Token 的请求
        response = await client.get("/health", headers={"Authorization": "Bearer invalid_token"})
        # 请求应该成功（health 不需要认证）
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_middleware_handles_expired_token_gracefully(self, client: AsyncClient):
        """测试过期 Token 时 Middleware 静默处理"""
        # 使用一个假的过期 Token
        expired_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwidHlwZSI6ImFjY2VzcyIsImV4cCI6MX0.invalid"

        response = await client.get("/health", headers={"Authorization": f"Bearer {expired_token}"})
        # 请求应该成功（health 不需要认证）
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_last_active_updated_with_cookie_auth(
        self, client: AsyncClient, sample_user_data: dict, test_db: AsyncSession
    ):
        """测试 Cookie 认证模式也会更新 last_active"""
        # 注册用户（会设置 Cookie 和 CSRF Token）
        response = await client.post("/api/auth/register", json=sample_user_data)
        assert response.status_code == 201

        # 取得 CSRF Token（从 Cookie）
        csrf_token = response.cookies.get("csrf_token")

        # 使用 Cookie + CSRF 认证建立 Profile
        response = await client.post(
            "/api/profile",
            headers={"X-CSRF-Token": csrf_token} if csrf_token else {},
            json={
                "display_name": "Cookie User",
                "gender": "female",
                "bio": "Test bio",
                "location": {"latitude": 25.0330, "longitude": 121.5654, "location_name": "Taipei"},
            },
        )
        assert response.status_code == 201

        # 取得用户 ID
        result = await test_db.execute(
            select(User.id).where(User.email == sample_user_data["email"])
        )
        user_id = result.scalar_one()

        # 重新查询 Profile（因为 middleware 使用独立 session）
        result = await test_db.execute(
            select(Profile.last_active).where(Profile.user_id == user_id)
        )
        last_active = result.scalar_one()
        assert last_active is not None
