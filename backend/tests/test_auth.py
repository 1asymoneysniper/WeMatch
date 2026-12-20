"""认证 API 测试"""

import asyncio
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import generate_verification_code
from app.core.security import get_password_hash
from app.main import app
from app.models.user import User
from app.services.redis_client import get_redis
from app.services.token_invalidator import TokenInvalidator
from app.services.verification_code import verification_codes


@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    """测试注册成功"""
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "newuser@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0


@pytest.mark.asyncio
async def test_register_underage(client: AsyncClient):
    """测试未满 18 岁无法注册"""
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "young@example.com",
            "password": "Password123",
            "date_of_birth": "2010-01-01",
        },
    )

    assert response.status_code == 400
    assert "18 岁" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient):
    """测试重复 Email 无法注册（使用模糊讯息防止用户枚举）"""
    # 第一次注册
    await client.post(
        "/api/auth/register",
        json={
            "email": "duplicate@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 第二次注册同一个 Email
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "duplicate@example.com",
            "password": "Password456",
            "date_of_birth": "1996-01-01",
        },
    )

    assert response.status_code == 400
    # 安全考量：不透露 Email 是否已注册（防止用户枚举）
    assert "注册失败" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_weak_password(client: AsyncClient):
    """测试弱密码无法注册"""
    # 没有大写字母
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "weak1@example.com",
            "password": "password123",
            "date_of_birth": "1995-01-01",
        },
    )
    assert response.status_code == 422

    # 没有小写字母
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "weak2@example.com",
            "password": "PASSWORD123",
            "date_of_birth": "1995-01-01",
        },
    )
    assert response.status_code == 422

    # 没有数字
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "weak3@example.com",
            "password": "PasswordOnly",
            "date_of_birth": "1995-01-01",
        },
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient):
    """测试登入成功"""
    # 先注册
    await client.post(
        "/api/auth/register",
        json={
            "email": "logintest@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 登入
    response = await client.post(
        "/api/auth/login", json={"email": "logintest@example.com", "password": "Password123"}
    )

    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    """测试密码错误"""
    # 先注册
    await client.post(
        "/api/auth/register",
        json={
            "email": "wrongpass@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 使用错误密码登入
    response = await client.post(
        "/api/auth/login", json={"email": "wrongpass@example.com", "password": "WrongPassword"}
    )

    assert response.status_code == 401
    assert "错误" in response.json()["detail"]


@pytest.mark.asyncio
async def test_login_overlong_password(client: AsyncClient):
    """测试超过长度上限（128 字元）的密码视为密码错误，而非 500"""
    await client.post(
        "/api/auth/register",
        json={
            "email": "longpass@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    response = await client.post(
        "/api/auth/login", json={"email": "longpass@example.com", "password": "x" * 200}
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_user(client: AsyncClient):
    """测试不存在的用户"""
    response = await client.post(
        "/api/auth/login", json={"email": "nonexistent@example.com", "password": "Password123"}
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_refresh_token(client: AsyncClient):
    """测试刷新 Token"""
    # 先注册
    register_response = await client.post(
        "/api/auth/register",
        json={
            "email": "refreshtest@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    refresh_token = register_response.json()["refresh_token"]

    # 刷新 Token
    response = await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data


@pytest.mark.asyncio
async def test_refresh_token_invalid(client: AsyncClient):
    """测试无效的 Refresh Token"""
    response = await client.post("/api/auth/refresh", json={"refresh_token": "invalid_token"})

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_verify_email_success(client: AsyncClient):
    """测试 Email 验证成功"""
    # 先注册（这会生成验证码）
    await client.post(
        "/api/auth/register",
        json={
            "email": "verify@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 从 auth.py 的 verification_codes 字典中取得验证码
    code = await verification_codes.get("verify@example.com")  # ✅ 添加 await

    # 验证 Email
    response = await client.post(
        "/api/auth/verify-email", json={"email": "verify@example.com", "verification_code": code}
    )

    assert response.status_code == 200
    assert response.json()["verified"] is True


@pytest.mark.asyncio
async def test_verify_email_wrong_code(client: AsyncClient):
    """测试错误的验证码"""
    # 先注册
    await client.post(
        "/api/auth/register",
        json={
            "email": "wrongcode@example.com",
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 使用错误的验证码
    response = await client.post(
        "/api/auth/verify-email",
        json={"email": "wrongcode@example.com", "verification_code": "000000"},
    )

    assert response.status_code == 400
    assert "错误" in response.json()["detail"]


@pytest.mark.asyncio
async def test_resend_verification(client: AsyncClient):
    """测试重新发送验证码"""
    # 使用唯一 email 避免 Redis 速率限制状态跨测试执行残留
    unique_email = f"resend_{uuid.uuid4().hex[:8]}@example.com"

    # 先注册
    await client.post(
        "/api/auth/register",
        json={
            "email": unique_email,
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 重新发送验证码（使用 JSON body）
    response = await client.post("/api/auth/resend-verification", json={"email": unique_email})

    assert response.status_code == 200
    # 讯息格式已更新为防止用户枚举的模糊讯息
    assert "已注册" in response.json()["message"] or "已发送" in response.json()["message"]


@pytest.mark.asyncio
async def test_resend_verification_cooldown(client: AsyncClient):
    """测试重新发送验证码 - 60 秒冷却期内重复请求被拒绝"""
    unique_email = f"cooldown_{uuid.uuid4().hex[:8]}@example.com"

    # 第一次请求成功
    response = await client.post("/api/auth/resend-verification", json={"email": unique_email})
    assert response.status_code == 200

    # 冷却期内立即重发应被拒绝
    response = await client.post("/api/auth/resend-verification", json={"email": unique_email})
    assert response.status_code == 429
    assert "发送过于频繁" in response.json()["detail"]


@pytest.mark.asyncio
async def test_resend_verification_invalid_email_format(client: AsyncClient):
    """测试重新发送验证码 - 无效 email 格式被拒绝"""
    response = await client.post(
        "/api/auth/resend-verification", json={"email": "not-a-valid-email"}
    )

    # Pydantic EmailStr 验证应返回 422
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_resend_verification_nonexistent_email_no_leak(client: AsyncClient):
    """测试重新发送验证码 - 不存在的 email 不泄露资讯（防止用户枚举）"""
    unique_email = f"nonexistent_{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post("/api/auth/resend-verification", json={"email": unique_email})

    # 应返回 200 而非 404（防止攻击者探测 email 是否存在）
    assert response.status_code == 200
    assert "已注册" in response.json()["message"]


@pytest.mark.asyncio
async def test_resend_verification_already_verified_no_leak(
    client: AsyncClient, db_session: AsyncSession
):
    """测试重新发送验证码 - 已验证的 email 不泄露资讯"""
    unique_email = f"verified_{uuid.uuid4().hex[:8]}@example.com"

    # 注册用户
    await client.post(
        "/api/auth/register",
        json={
            "email": unique_email,
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 手动设置为已验证
    result = await db_session.execute(select(User).where(User.email == unique_email))
    user = result.scalar_one()
    user.email_verified = True
    await db_session.commit()

    # 重新发送验证码
    response = await client.post("/api/auth/resend-verification", json={"email": unique_email})

    # 应返回 200 而非 400（防止攻击者探测 email 验证状态）
    assert response.status_code == 200
    assert "已注册" in response.json()["message"]


@pytest.mark.asyncio
async def test_verify_email_nonexistent_user_no_leak(client: AsyncClient):
    """测试验证 Email - 不存在的用户不泄露资讯（防止用户枚举）"""
    response = await client.post(
        "/api/auth/verify-email",
        json={"email": "nonexistent_verify_12345@example.com", "verification_code": "123456"},
    )

    # 应返回 400 而非 404，且讯息与验证码错误相同
    assert response.status_code == 400
    assert "验证码" in response.json()["detail"]


# ==================== 密码修改功能测试 ====================


@pytest.fixture
async def user_for_password_change(client: AsyncClient):
    """建立测试用户（用于密码修改测试）"""
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "pwdchange@example.com",
            "password": "OldPassword123",
            "date_of_birth": "1995-01-01",
        },
    )
    assert response.status_code == 201
    return {
        "token": response.json()["access_token"],
        "csrf_token": response.cookies.get("csrf_token"),  # 新增：CSRF Token
        "email": "pwdchange@example.com",
        "password": "OldPassword123",
    }


# === 成功案例 ===


@pytest.mark.asyncio
async def test_change_password_success(client: AsyncClient, user_for_password_change: dict):
    """测试密码修改成功"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
    )

    assert response.status_code == 200
    data = response.json()
    assert "成功" in data["message"]
    assert data["tokens_invalidated"] is True


@pytest.mark.asyncio
async def test_change_password_token_invalidated(
    client: AsyncClient, user_for_password_change: dict
):
    """测试修改密码后原 Token 失效"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    # 修改密码
    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
    )
    assert response.status_code == 200

    # 使用旧 Token 存取 API 应失败（建立新 client 避免 Cookie 影响）
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        response = await new_client.get(
            "/api/profile", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_change_password_can_login_with_new(
    client: AsyncClient, user_for_password_change: dict
):
    """测试修改密码后可用新密码登入"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]
    email = user_for_password_change["email"]

    # 修改密码
    await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
    )

    # 用新密码登入
    response = await client.post(
        "/api/auth/login", json={"email": email, "password": "NewPassword456"}
    )
    assert response.status_code == 200
    assert "access_token" in response.json()


@pytest.mark.asyncio
async def test_change_password_cannot_login_with_old(
    client: AsyncClient, user_for_password_change: dict
):
    """测试修改密码后旧密码无法登入"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]
    email = user_for_password_change["email"]

    # 修改密码
    await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
    )

    # 用旧密码登入应失败
    response = await client.post(
        "/api/auth/login", json={"email": email, "password": "OldPassword123"}
    )
    assert response.status_code == 401


# === 当前密码验证 ===


@pytest.mark.asyncio
async def test_change_password_wrong_current(client: AsyncClient, user_for_password_change: dict):
    """测试当前密码错误"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "WrongPassword123", "new_password": "NewPassword456"},
    )

    assert response.status_code == 400
    assert "当前密码错误" in response.json()["detail"]


@pytest.mark.asyncio
async def test_change_password_empty_current(client: AsyncClient, user_for_password_change: dict):
    """测试当前密码为空"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "", "new_password": "NewPassword456"},
    )

    assert response.status_code == 422


# === 新密码验证 ===


@pytest.mark.asyncio
async def test_change_password_same_as_current(client: AsyncClient, user_for_password_change: dict):
    """测试新密码与旧密码相同"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "OldPassword123"},
    )

    assert response.status_code == 400
    assert "相同" in response.json()["detail"]


@pytest.mark.asyncio
async def test_change_password_too_short(client: AsyncClient, user_for_password_change: dict):
    """测试新密码少于 8 字元"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "Short1"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_change_password_no_uppercase(client: AsyncClient, user_for_password_change: dict):
    """测试新密码无大写字母"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "newpassword123"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_change_password_no_lowercase(client: AsyncClient, user_for_password_change: dict):
    """测试新密码无小写字母"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "NEWPASSWORD123"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_change_password_no_digit(client: AsyncClient, user_for_password_change: dict):
    """测试新密码无数字"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={"current_password": "OldPassword123", "new_password": "NewPasswordOnly"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_change_password_weak(client: AsyncClient, user_for_password_change: dict):
    """测试新密码为弱密码"""
    token = user_for_password_change["token"]
    csrf_token = user_for_password_change["csrf_token"]

    response = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_token},
        json={
            "current_password": "OldPassword123",
            "new_password": "Password",  # 常见弱密码
        },
    )

    assert response.status_code == 422


# === 认证 ===


@pytest.mark.asyncio
async def test_change_password_unauthorized(client: AsyncClient):
    """测试未带 Token 修改密码"""
    # 使用新的 client 避免之前测试留下的 Cookie 影响
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        response = await new_client.post(
            "/api/auth/change-password",
            json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
        )

        assert response.status_code in [401, 403]


@pytest.mark.asyncio
async def test_change_password_invalid_token(client: AsyncClient):
    """测试无效 Token 修改密码"""
    # 使用新的 client 避免之前测试留下的 Cookie 影响
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        response = await new_client.post(
            "/api/auth/change-password",
            headers={"Authorization": "Bearer invalid_token_here"},
            json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
        )

        assert response.status_code == 401


# ==================== 密码重置功能测试 ====================


@pytest.mark.asyncio
async def test_forgot_password(client: AsyncClient):
    """测试忘记密码 - 发送重置邮件"""
    unique_email = f"forgot_{uuid.uuid4().hex[:8]}@example.com"

    # 先注册
    await client.post(
        "/api/auth/register",
        json={
            "email": unique_email,
            "password": "Password123",
            "date_of_birth": "1995-01-01",
        },
    )

    # 请求密码重置
    response = await client.post("/api/auth/forgot-password", json={"email": unique_email})

    assert response.status_code == 200
    # 不透露 email 是否存在
    assert "如果" in response.json()["message"]


@pytest.mark.asyncio
async def test_forgot_password_nonexistent_email(client: AsyncClient):
    """测试忘记密码 - 不存在的 email 也返回相同讯息（防止枚举）"""
    unique_email = f"forgotnone_{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post("/api/auth/forgot-password", json={"email": unique_email})

    # 应该返回成功（防止 email 枚举）
    assert response.status_code == 200
    assert "如果" in response.json()["message"]


@pytest.mark.asyncio
async def test_verify_reset_token_returns_masked_email(
    client: AsyncClient, db_session: AsyncSession
):
    """测试验证重置 Token 返回遮罩 email"""
    # 直接创建用户并设置重置 token
    reset_token = secrets.token_urlsafe(32)
    user = User(
        email="resettest@example.com",
        password_hash=get_password_hash("Password123"),
        date_of_birth=date(1995, 1, 1),
        password_reset_token=reset_token,
        password_reset_expires=datetime.now(UTC) + timedelta(hours=1),
    )
    db_session.add(user)
    await db_session.commit()

    # 验证 token
    response = await client.get("/api/auth/verify-reset-token", params={"token": reset_token})

    assert response.status_code == 200
    data = response.json()
    assert data["valid"] is True
    # 确认 email 已被遮罩（不是完整 email）
    assert data["email"] is not None
    assert "***" in data["email"]
    assert data["email"] != "resettest@example.com"


@pytest.mark.asyncio
async def test_verify_reset_token_invalid(client: AsyncClient):
    """测试验证无效的重置 Token"""
    response = await client.get(
        "/api/auth/verify-reset-token", params={"token": "invalid_token_here"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["valid"] is False
    assert data["email"] is None


# ==================== 验证码生成测试 ====================


@pytest.mark.asyncio
async def test_verification_code_format():
    """测试验证码格式（6 位数字）"""
    for _ in range(10):
        code = generate_verification_code()
        assert len(code) == 6
        assert code.isdigit()


# ==================== 验证码暴力破解防护测试 ====================


@pytest.mark.asyncio
async def test_verify_email_rate_limit(client: AsyncClient):
    """测试验证码尝试次数限制（5 次失败后锁定）"""
    # 使用唯一 email 避免与其他测试冲突
    unique_email = f"ratelimit_{uuid.uuid4().hex[:8]}@example.com"

    # 先注册
    await client.post(
        "/api/auth/register",
        json={"email": unique_email, "password": "Password123", "date_of_birth": "1995-01-01"},
    )

    # 尝试 5 次错误验证码
    for i in range(5):
        response = await client.post(
            "/api/auth/verify-email", json={"email": unique_email, "verification_code": "000000"}
        )
        if i < 4:
            assert response.status_code == 400, f"Attempt {i + 1}: {response.json()}"
            assert "剩余" in response.json()["detail"]
        else:
            # 第 5 次应该触发锁定
            assert response.status_code == 429, f"Attempt {i + 1}: {response.json()}"
            assert "尝试次数过多" in response.json()["detail"]

    # 被锁定后再次尝试应该返回 429
    response = await client.post(
        "/api/auth/verify-email", json={"email": unique_email, "verification_code": "123456"}
    )
    assert response.status_code == 429


# ==================== 密码重置 Token 失效测试 ====================


@pytest.mark.asyncio
async def test_reset_password_invalidates_tokens(client: AsyncClient, db_session: AsyncSession):
    """测试密码重置后旧 Token 失效"""
    # 使用唯一 email 避免与其他测试冲突
    unique_email = f"resetinvalidate_{uuid.uuid4().hex[:8]}@example.com"

    # 初始化 TokenInvalidator（测试环境）
    try:
        redis_conn = await get_redis()
        TokenInvalidator.set_redis(redis_conn)
    except Exception:
        pytest.skip("Redis not available")

    # 注册并取得 Token
    register_response = await client.post(
        "/api/auth/register",
        json={"email": unique_email, "password": "Password123", "date_of_birth": "1995-01-01"},
    )
    assert register_response.status_code == 201
    old_token = register_response.json()["access_token"]

    # 设置密码重置 Token
    reset_token = secrets.token_urlsafe(32)
    result = await db_session.execute(select(User).where(User.email == unique_email))
    user = result.scalar_one()
    user.password_reset_token = reset_token
    user.password_reset_expires = datetime.now(UTC) + timedelta(hours=1)
    await db_session.commit()

    # 等待一秒确保 Token iat 早于失效时间戳（秒级精度）
    await asyncio.sleep(1)

    # 执行密码重置
    reset_response = await client.post(
        "/api/auth/reset-password", json={"token": reset_token, "new_password": "NewPassword456"}
    )
    assert reset_response.status_code == 200

    # 使用旧 Token 尝试登出应该失败（Token 已失效）
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as new_client:
        logout_response = await new_client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {old_token}"}
        )
        assert logout_response.status_code == 401, (
            f"Expected 401, got {logout_response.status_code}: {logout_response.json()}"
        )
        assert "密码已变更" in logout_response.json()["detail"]
