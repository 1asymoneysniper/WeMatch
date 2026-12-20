"""认证相关 API

提供用户注册、登入、登出、Token 刷新、Email 验证等功能。

已实现功能:
- ✅ 登入失败次数限制：5 次失败后锁定 15 分钟（使用 Redis）
- ✅ 密码重置功能：发送邮件 + 重置 Token
- ✅ 密码修改功能：POST /change-password（需旧密码验证，修改后 Token 失效）
"""

import logging
import secrets
import string
from datetime import UTC, date, datetime, timedelta

import redis.asyncio as aioredis
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.cookie_utils import clear_auth_cookies, generate_csrf_token, set_auth_cookies
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter as ip_limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    verify_password,
)
from app.core.utils import mask_email
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    DeleteAccountRequest,
    DeleteAccountResponse,
    EmailVerificationRequest,
    EmailVerificationResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    LogoutResponse,
    RefreshTokenRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResendVerificationResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    TokenResponse,
    VerifyResetTokenResponse,
)
from app.services.account_cleanup import GRACE_PERIOD_DAYS
from app.services.email import EmailService
from app.services.email_rate_limiter import EmailRateLimiter
from app.services.login_limiter import LoginLimiter
from app.services.redis_client import get_redis
from app.services.token_blacklist import token_blacklist
from app.services.token_invalidator import TokenInvalidator
from app.services.trust_score import TrustScoreService
from app.services.verification_code import verification_codes
from app.services.verification_limiter import VerificationLimiter
from app.websocket.manager import manager

router = APIRouter()
logger = logging.getLogger(__name__)


def _generate_auth_tokens(
    user_id: str,
    email: str | None = None,
    email_verified: bool | None = None,
    is_admin: bool | None = None,
) -> tuple[str, str]:
    """生成认证 token (access + refresh)

    Args:
        user_id: 用户 ID (字串格式)
        email: 用户 Email (可选)
        email_verified: Email 是否已验证 (可选)
        is_admin: 是否为管理员 (可选)

    Returns:
        Tuple[str, str]: (access_token, refresh_token)
    """
    token_data = {"sub": user_id}
    if email is not None:
        token_data["email"] = email
    if email_verified is not None:
        token_data["email_verified"] = email_verified
    if is_admin is not None:
        token_data["is_admin"] = is_admin

    access_token = create_access_token(data=token_data)
    refresh_token = create_refresh_token(data={"sub": user_id})
    return access_token, refresh_token


async def check_email_rate_limit(redis_conn: aioredis.Redis, email: str) -> None:
    """
    检查 Email 发送速率限制

    规则:
    - 60 秒内只能发送 1 次
    - 每天最多发送 5 次

    Raises:
        HTTPException 如果超过限制
    """
    limiter = EmailRateLimiter(redis_conn)
    result = await limiter.check_and_record(email)

    if result.allowed:
        return

    if result.daily_limit_reached:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="今日发送次数已达上限（5 次），请明天再试",
        )

    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"发送过于频繁，请等待 {result.cooldown_seconds} 秒后再试",
    )


def generate_verification_code() -> str:
    """生成 6 位数验证码（使用加密安全随机数）"""
    return "".join(secrets.choice(string.digits) for _ in range(6))


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@ip_limiter.limit(settings.RATE_LIMIT_AUTH)
async def register(
    request: Request,
    payload: RegisterRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    用户注册（支援 HttpOnly Cookie + Bearer Token 双模式）

    - IP 速率限制：10 次/5 分钟（slowapi）
    - 验证年龄（必须 >= 18）
    - 检查 Email 唯一性
    - 建立用户帐号
    - 发送验证码
    - 设置 HttpOnly Cookie（Web 前端 XSS 防护）
    - 同时返回 JWT Token（API 客户端 / 移动端）
    """
    # 年龄验证
    today = date.today()
    age = relativedelta(today, payload.date_of_birth).years

    if age < 18:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="必须年满 18 岁才能注册"
        )

    # 检查 Email 是否已注册
    result = await db.execute(select(User).where(User.email == payload.email))
    existing_user = result.scalar_one_or_none()

    if existing_user:
        # 防止用户枚举：不透露 Email 是否已注册
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="注册失败，请检查输入资料",  # 模糊讯息
        )

    # 建立用户（修复：使用资料库唯一约束处理并发注册）
    new_user = User(
        email=payload.email,
        password_hash=get_password_hash(payload.password),
        date_of_birth=payload.date_of_birth,
        email_verified=False,
        is_active=True,  # 明确设置为启用状态
    )

    db.add(new_user)

    try:
        await db.commit()
        await db.refresh(new_user)
    except IntegrityError:
        # 并发情况下，另一个请求已创建了同样的用户
        await db.rollback()
        logger.warning(f"Concurrent registration attempt for email: {mask_email(payload.email)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="注册失败，请检查输入资料"
        ) from None

    # 生成验证码并发送 Email
    verification_code = generate_verification_code()
    await verification_codes.set(payload.email, verification_code)

    # 发送验证邮件
    username = payload.email.split("@")[0]
    email_sent = await EmailService.send_verification_email(
        to_email=payload.email, username=username, verification_code=verification_code
    )

    if email_sent:
        logger.info(f"Verification email sent to {mask_email(payload.email)}")
    else:
        logger.error(f"Failed to send verification email to {mask_email(payload.email)}")

    # 生成 JWT Token（包含 email 和 is_admin 资讯供前端使用）
    access_token, refresh_token = _generate_auth_tokens(
        str(new_user.id),
        email=new_user.email,
        email_verified=new_user.email_verified,
        is_admin=new_user.is_admin if new_user.is_admin else None,
    )

    # 生成 CSRF Token 并设置 Cookie（HttpOnly Cookie 模式）
    csrf_token = generate_csrf_token()
    set_auth_cookies(response, access_token, refresh_token, csrf_token)

    # 同时返回 Token（向后兼容 Bearer Token 模式）
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/login", response_model=TokenResponse)
@ip_limiter.limit(settings.RATE_LIMIT_AUTH)
async def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """
    用户登入（支援 HttpOnly Cookie + Bearer Token 双模式）

    - IP 速率限制：10 次/5 分钟（slowapi，与 email-based 登入失败限制互补）
    - 验证 Email 和密码
    - 检查帐号状态
    - 登入失败限制：5 次失败后锁定 15 分钟
    - 设置 HttpOnly Cookie（Web 前端 XSS 防护）
    - 同时返回 JWT Token（API 客户端 / 移动端）

    Response Headers:
        X-RateLimit-Remaining: 剩余尝试次数
        X-Lockout-Seconds: 锁定剩余秒数（锁定时）

    Cookie 设置:
        access_token: HttpOnly Cookie
        refresh_token: HttpOnly Cookie（限 /api/auth 路径）
        csrf_token: 非 HttpOnly（前端需读取放入 Header）
    """
    limiter = LoginLimiter(redis_conn)

    # 检查是否被锁定
    limit_status = await limiter.check_status(payload.email)
    if limit_status.is_locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登入尝试次数过多，帐号已暂时锁定",
            headers={
                "X-RateLimit-Remaining": "0",
                "X-Lockout-Seconds": str(limit_status.lockout_seconds),
            },
        )

    # 查找用户
    result = await db.execute(select(User).where(User.email == payload.email))
    user = result.scalar_one_or_none()

    # 验证用户存在且密码正确
    if not user or not verify_password(payload.password, user.password_hash):
        # 记录失败并获取更新状态
        attempt_result = await limiter.record_failure(payload.email)

        # 根据是否触发锁定决定状态码
        if attempt_result.is_locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="登入尝试次数过多，帐号已暂时锁定",
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-Lockout-Seconds": str(attempt_result.lockout_seconds),
                },
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email 或密码错误",
                headers={
                    "WWW-Authenticate": "Bearer",
                    "X-RateLimit-Remaining": str(attempt_result.remaining_attempts),
                    "X-Lockout-Seconds": "0",
                },
            )

    # 软删除帐号：宽限期内登入自动复原，逾期拒绝
    account_restored = False
    if user.deleted_at is not None:
        if datetime.now(UTC) - user.deleted_at > timedelta(days=GRACE_PERIOD_DAYS):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="帐号已删除，无法复原"
            )
        user.deleted_at = None
        user.is_active = True
        await db.commit()
        account_restored = True
        logger.info(f"Account restored for user: {mask_email(user.email)}")

    # 检查帐号是否启用
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="帐号已被停用")

    # 检查是否被封禁（修复：使用 datetime 而非 date）
    if user.banned_until and user.banned_until > datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=f"帐号已被封禁至 {user.banned_until}"
        )

    # 登入成功，清除失败记录
    await limiter.clear_attempts(payload.email)

    # 生成 JWT Token（包含 email 和 is_admin 资讯供前端使用）
    access_token, refresh_token = _generate_auth_tokens(
        str(user.id),
        email=user.email,
        email_verified=user.email_verified,
        is_admin=user.is_admin if user.is_admin else None,
    )

    # 生成 CSRF Token 并设置 Cookie（HttpOnly Cookie 模式）
    csrf_token = generate_csrf_token()
    set_auth_cookies(response, access_token, refresh_token, csrf_token)

    # 同时返回 Token（向后兼容 Bearer Token 模式）
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        account_restored=account_restored,
    )


@router.post("/admin-login", response_model=TokenResponse)
@ip_limiter.limit(settings.RATE_LIMIT_AUTH)
async def admin_login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """
    管理员登入（支援 HttpOnly Cookie + Bearer Token 双模式）

    - IP 速率限制：10 次/5 分钟（slowapi）
    - 验证 Email 和密码
    - 检查管理员权限
    - 登入失败限制：5 次失败后锁定 15 分钟
    - 设置 HttpOnly Cookie（Web 前端 XSS 防护）
    - 同时返回 JWT Token（API 客户端 / 移动端）

    Response Headers:
        X-RateLimit-Remaining: 剩余尝试次数
        X-Lockout-Seconds: 锁定剩余秒数（锁定时）
    """
    limiter = LoginLimiter(redis_conn)

    # 检查是否被锁定
    limit_status = await limiter.check_status(payload.email)
    if limit_status.is_locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登入尝试次数过多，帐号已暂时锁定",
            headers={
                "X-RateLimit-Remaining": "0",
                "X-Lockout-Seconds": str(limit_status.lockout_seconds),
            },
        )

    # 查找用户
    result = await db.execute(select(User).where(User.email == payload.email))
    user = result.scalar_one_or_none()

    # 验证用户存在且密码正确
    if not user or not verify_password(payload.password, user.password_hash):
        # 记录失败并获取更新状态
        attempt_result = await limiter.record_failure(payload.email)

        if attempt_result.is_locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="登入尝试次数过多，帐号已暂时锁定",
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-Lockout-Seconds": str(attempt_result.lockout_seconds),
                },
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email 或密码错误",
                headers={
                    "WWW-Authenticate": "Bearer",
                    "X-RateLimit-Remaining": str(attempt_result.remaining_attempts),
                    "X-Lockout-Seconds": "0",
                },
            )

    # 检查是否为管理员
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="没有管理员权限")

    # 检查帐号是否启用
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="帐号已被停用")

    # 检查是否被封禁（修复：使用 datetime 而非 date）
    if user.banned_until and user.banned_until > datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=f"帐号已被封禁至 {user.banned_until}"
        )

    # 登入成功，清除失败记录
    await limiter.clear_attempts(payload.email)

    # 生成 JWT Token（包含 email 和 is_admin 资讯供前端使用）
    access_token, refresh_token = _generate_auth_tokens(
        str(user.id), email=user.email, email_verified=user.email_verified, is_admin=True
    )

    # 生成 CSRF Token 并设置 Cookie（HttpOnly Cookie 模式）
    csrf_token = generate_csrf_token()
    set_auth_cookies(response, access_token, refresh_token, csrf_token)

    # 同时返回 Token（向后兼容 Bearer Token 模式）
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token_endpoint(
    response: Response,
    request: RefreshTokenRequest | None = None,
    refresh_token_cookie: str | None = Cookie(None, alias="refresh_token"),
    db: AsyncSession = Depends(get_db),
):
    """
    刷新 Access Token（支援 HttpOnly Cookie + Bearer Token 双模式）

    - 优先从 Cookie 读取 Refresh Token
    - 回退到请求体中的 Refresh Token
    - 验证并返回新的 Token
    - 设置新的 HttpOnly Cookie
    """
    # 获取 Refresh Token（优先 Cookie，回退 Request Body）
    token = refresh_token_cookie or (request.refresh_token if request else None)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供 Refresh Token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 检查 Token 是否在黑名单中
    if await token_blacklist.is_blacklisted(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh Token 已失效，请重新登入",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 解码 Refresh Token
    payload = decode_token(token)

    if not payload or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的 Refresh Token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的 Token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 验证用户存在
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在或已停用",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 将旧的 Refresh Token 加入黑名单（Token 轮换，增强安全性）
    if payload.get("exp"):
        old_expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
    else:
        old_expires_at = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    await token_blacklist.add(token, old_expires_at)

    # 生成新的 Token（包含 email 和 is_admin 资讯供前端使用）
    new_access_token, new_refresh_token = _generate_auth_tokens(
        str(user.id),
        email=user.email,
        email_verified=user.email_verified,
        is_admin=user.is_admin if user.is_admin else None,
    )

    # 生成 CSRF Token 并设置新 Cookie
    csrf_token = generate_csrf_token()
    set_auth_cookies(response, new_access_token, new_refresh_token, csrf_token)

    # 同时返回 Token（向后兼容 Bearer Token 模式）
    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
    access_token_cookie: str | None = Cookie(None, alias="access_token"),
    refresh_token_cookie: str | None = Cookie(None, alias="refresh_token"),
):
    """
    用户登出（支援 HttpOnly Cookie + Bearer Token 双模式）

    - 将 Access Token 和 Refresh Token 加入黑名单
    - Token 在过期前都无法再使用
    - 清除所有认证 Cookie
    - 同时使 WebSocket 连接失效
    """
    tokens_blacklisted = []

    # 1. 黑名单化 Access Token（优先 Cookie，回退 Bearer）
    access_token = access_token_cookie or (credentials.credentials if credentials else None)
    if access_token:
        payload = decode_token(access_token)
        if payload and payload.get("exp"):
            expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        else:
            expires_at = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        await token_blacklist.add(access_token, expires_at)
        tokens_blacklisted.append("access_token")

    # 2. 黑名单化 Refresh Token（从 Cookie 获取）
    if refresh_token_cookie:
        payload = decode_token(refresh_token_cookie)
        if payload and payload.get("exp"):
            expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        else:
            expires_at = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
        await token_blacklist.add(refresh_token_cookie, expires_at)
        tokens_blacklisted.append("refresh_token")

    # 3. 清除所有认证 Cookie
    clear_auth_cookies(response)

    logger.info(f"User {current_user.id} logged out, tokens blacklisted: {tokens_blacklisted}")

    return {
        "message": "登出成功",
        "user_id": str(current_user.id),
        "tokens_invalidated": tokens_blacklisted,
    }


@router.post("/verify-email", response_model=EmailVerificationResponse)
async def verify_email(
    request: EmailVerificationRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """
    验证 Email

    - 检查暴力破解防护（5 次失败后锁定 15 分钟）
    - 检查验证码是否正确
    - 更新用户的 email_verified 状态
    """
    limiter = VerificationLimiter(redis_conn)

    # 检查是否被锁定
    limit_status = await limiter.check_status(request.email)
    if limit_status.is_locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"验证尝试次数过多，请等待 {limit_status.lockout_seconds // 60} 分钟后再试",
            headers={
                "X-RateLimit-Remaining": "0",
                "X-Lockout-Seconds": str(limit_status.lockout_seconds),
            },
        )

    # 检查验证码
    stored_code = await verification_codes.get(request.email)

    if not stored_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="验证码不存在或已过期（10分钟有效期），请重新发送",
        )

    if stored_code != request.verification_code:
        # 记录失败并获取更新状态
        attempt_result = await limiter.record_failure(request.email)

        if attempt_result.is_locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="验证尝试次数过多，请等待 15 分钟后再试",
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-Lockout-Seconds": str(attempt_result.lockout_seconds),
                },
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"验证码错误，剩余 {attempt_result.remaining_attempts} 次尝试机会",
                headers={"X-RateLimit-Remaining": str(attempt_result.remaining_attempts)},
            )

    # 更新用户状态
    result = await db.execute(select(User).where(User.email == request.email))
    user = result.scalar_one_or_none()

    if not user:
        # 安全考量：返回与验证码错误相同的讯息，防止用户枚举
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="验证码错误或已过期")

    user.email_verified = True
    await db.commit()

    # 验证成功，清除尝试记录
    await limiter.clear_attempts(request.email)

    # 信任分数加分：Email 验证完成 +5
    await TrustScoreService.adjust_score(db, user.id, "email_verified")
    logger.info(f"Trust score increased for user {user.id} (email_verified)")

    # 删除已使用的验证码
    await verification_codes.delete(request.email)

    return {"message": "Email 验证成功", "email": request.email, "verified": True}


@router.post("/resend-verification", response_model=ResendVerificationResponse)
async def resend_verification(
    request: ResendVerificationRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """
    重新发送验证码

    - 检查速率限制（60 秒冷却 + 每日 5 次限制）
    - 生成新的验证码
    - 发送 Email

    安全设计：
    - 无论用户是否存在，都返回相同讯息（防止用户枚举）
    """
    email = request.email
    # 检查速率限制（会自动抛出 HTTPException 如果超过限制）
    await check_email_rate_limit(redis_conn, email)

    # 统一回应讯息（防止用户枚举）
    success_message = {"message": "如果该信箱已注册且未验证，验证码已发送", "email": email}

    # 检查用户
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    # 用户不存在或已验证，直接返回成功讯息（不泄露资讯）
    if not user:
        logger.info(f"Resend verification requested for non-existent email: {mask_email(email)}")
        return success_message

    if user.email_verified:
        logger.info(
            f"Resend verification requested for already verified email: {mask_email(email)}"
        )
        return success_message

    # 生成新的验证码并发送 Email
    verification_code = generate_verification_code()
    await verification_codes.set(email, verification_code)

    # 发送验证邮件
    username = email.split("@")[0]
    email_sent = await EmailService.send_verification_email(
        to_email=email, username=username, verification_code=verification_code
    )

    if email_sent:
        logger.info(f"Verification email resent to {mask_email(email)}")
    else:
        logger.error(f"Failed to resend verification email to {mask_email(email)}")

    return success_message


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    request: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """
    忘记密码 - 发送密码重置邮件

    - 检查速率限制（60 秒冷却 + 每日 5 次限制）
    - 生成重置 Token（32 字符，30 分钟有效）
    - 发送密码重置邮件到 Mailpit

    安全设计：
    - 无论 Email 是否存在，都返回相同讯息（防止用户枚举）
    - 使用 secrets.token_urlsafe() 生成强 Token
    - Token 存储在资料库，支援多实例部署
    """
    # 检查速率限制
    await check_email_rate_limit(redis_conn, request.email)

    # 查找用户
    result = await db.execute(select(User).where(User.email == request.email))
    user = result.scalar_one_or_none()

    # 即使用户不存在也返回成功（安全考量，不泄漏用户是否存在）
    if not user:
        logger.info(f"Password reset requested for non-existent email: {mask_email(request.email)}")
        return {"message": "如果该信箱已注册，我们已发送密码重置邮件"}

    # 检查帐号状态
    if not user.is_active:
        logger.warning(f"Password reset requested for inactive user: {mask_email(request.email)}")
        return {"message": "如果该信箱已注册，我们已发送密码重置邮件"}

    # 生成重置 Token
    reset_token = secrets.token_urlsafe(32)
    user.password_reset_token = reset_token
    user.password_reset_expires = datetime.now(UTC) + timedelta(
        minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
    )

    await db.commit()

    # 发送邮件
    username = request.email.split("@")[0]  # 使用 Email 前缀作为暂时用户名
    email_sent = await EmailService.send_password_reset_email(
        to_email=request.email, username=username, reset_token=reset_token
    )

    if email_sent:
        logger.info(f"Password reset email sent to {mask_email(request.email)}")
    else:
        logger.error(f"Failed to send password reset email to {mask_email(request.email)}")

    return {"message": "如果该信箱已注册，我们已发送密码重置邮件"}


@router.get("/verify-reset-token", response_model=VerifyResetTokenResponse)
async def verify_reset_token(token: str, db: AsyncSession = Depends(get_db)):
    """
    验证密码重置 Token 是否有效

    用于前端在显示重置密码表单前，先验证 Token 是否有效。

    Returns:
        - valid=True: Token 有效，返回关联的 Email
        - valid=False: Token 无效或已过期
    """
    # 查找拥有此 Token 的用户
    result = await db.execute(select(User).where(User.password_reset_token == token))
    user = result.scalar_one_or_none()

    if not user:
        return VerifyResetTokenResponse(valid=False, email=None)

    # 检查 Token 是否过期
    if user.password_reset_expires < datetime.now(UTC):
        # 清除过期的 Token
        user.password_reset_token = None
        user.password_reset_expires = None
        await db.commit()

        return VerifyResetTokenResponse(valid=False, email=None)

    # 返回遮罩 email 避免泄露完整地址
    return VerifyResetTokenResponse(valid=True, email=mask_email(user.email))


@router.post("/reset-password", response_model=ResetPasswordResponse)
async def reset_password(request: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    """
    重置密码 - 使用重置 Token 设定新密码

    安全设计：
    - Token 一次性使用，使用后立即清除
    - 验证 Token 有效期
    - 使用 bcrypt 加密新密码
    """
    # 查找拥有此 Token 的用户
    result = await db.execute(select(User).where(User.password_reset_token == request.token))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无效的重置链接")

    # 检查 Token 是否过期
    if user.password_reset_expires < datetime.now(UTC):
        # 清除过期的 Token
        user.password_reset_token = None
        user.password_reset_expires = None
        await db.commit()

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="重置链接已过期，请重新申请"
        )

    # 更新密码
    user.password_hash = get_password_hash(request.new_password)
    user.password_reset_token = None
    user.password_reset_expires = None

    await db.commit()

    # 使该用户所有现有 Token 失效（强制重新登入）
    await TokenInvalidator.invalidate_all_tokens(str(user.id))

    logger.info(f"Password reset successful for user: {mask_email(user.email)}")

    return {"message": "密码重置成功，请使用新密码登入"}


@router.post("/change-password", response_model=ChangePasswordResponse)
async def change_password(
    request: ChangePasswordRequest,
    credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer()),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    修改密码

    已登入用户修改自己的密码：
    - 验证当前密码
    - 检查新密码不能与旧密码相同
    - 更新密码
    - 使当前 Token 失效（强制重新登入）
    - 发送密码变更通知 Email
    """
    # 1. 验证当前密码
    if not verify_password(request.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码错误")

    # 2. 检查新密码不能与旧密码相同
    if verify_password(request.new_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="新密码不能与当前密码相同"
        )

    # 3. 更新密码
    current_user.password_hash = get_password_hash(request.new_password)
    await db.commit()

    # 4. 将当前 Token 加入黑名单（使其失效）
    token = credentials.credentials
    payload = decode_token(token)
    if payload and payload.get("exp"):
        expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
    else:
        expires_at = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    await token_blacklist.add(token, expires_at)

    # 5. 发送密码变更通知 Email
    username = current_user.email.split("@")[0]
    email_sent = await EmailService.send_password_changed_email(
        to_email=current_user.email, username=username
    )

    if email_sent:
        logger.info(f"Password changed notification sent to {mask_email(current_user.email)}")
    else:
        logger.warning(
            f"Failed to send password changed notification to {mask_email(current_user.email)}"
        )

    logger.info(f"Password changed for user: {mask_email(current_user.email)}")

    return ChangePasswordResponse(message="密码修改成功，请重新登入", tokens_invalidated=True)


@router.post("/delete-account", response_model=DeleteAccountResponse)
async def delete_account(
    request: DeleteAccountRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
    access_token_cookie: str | None = Cookie(None, alias="access_token"),
    refresh_token_cookie: str | None = Cookie(None, alias="refresh_token"),
    db: AsyncSession = Depends(get_db),
):
    """
    删除帐号（软删除 + 30 天宽限期）

    - 验证当前密码
    - 标记 deleted_at 并停用帐号，宽限期内重新登入可自动复原
    - 使所有 Token 失效、断开 WebSocket、发送通知 Email
    - 宽限期过后由背景清理任务永久删除所有资料与照片

    已知限制：宽限期内「忘记密码」流程会因帐号停用而不可用，
    需先重新登入复原帐号。
    """
    # 1. 验证当前密码
    if not verify_password(request.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="密码错误")

    # 2. 防御检查
    if current_user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="帐号已在删除程序中")
    if current_user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="管理员帐号无法自行删除")

    # 3. 标记软删除并停用（先 commit，后续任一步失败时 is_active=False 仍会挡住所有请求）
    deleted_at = datetime.now(UTC)
    current_user.deleted_at = deleted_at
    current_user.is_active = False
    await db.commit()

    # 4. 使该用户所有现有 Token 失效（全装置登出）
    await TokenInvalidator.invalidate_all_tokens(str(current_user.id))

    # 5. 黑名单化当前 Token 并清除 Cookie（优先 Cookie，回退 Bearer）
    access_token = access_token_cookie or (credentials.credentials if credentials else None)
    if access_token:
        payload = decode_token(access_token)
        if payload and payload.get("exp"):
            expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        else:
            expires_at = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        await token_blacklist.add(access_token, expires_at)

    if refresh_token_cookie:
        payload = decode_token(refresh_token_cookie)
        if payload and payload.get("exp"):
            expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        else:
            expires_at = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
        await token_blacklist.add(refresh_token_cookie, expires_at)

    clear_auth_cookies(response)

    # 6. 断开 WebSocket 连接
    await manager.disconnect(str(current_user.id))

    # 7. 发送删除通知 Email（best-effort，失败不影响删除流程）
    restore_deadline = deleted_at + timedelta(days=GRACE_PERIOD_DAYS)
    username = current_user.email.split("@")[0]
    email_sent = await EmailService.send_account_deleted_email(
        to_email=current_user.email, username=username, restore_deadline=restore_deadline
    )
    if not email_sent:
        logger.warning(
            f"Failed to send account deleted notification to {mask_email(current_user.email)}"
        )

    logger.info(f"Account deletion scheduled for user: {mask_email(current_user.email)}")

    return DeleteAccountResponse(
        message=f"帐号已排定删除，{GRACE_PERIOD_DAYS} 天内重新登入可复原",
        deleted_at=deleted_at,
        restore_deadline=restore_deadline,
    )
