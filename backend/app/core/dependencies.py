"""依赖注入函数"""

from fastapi import Cookie, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_token
from app.models.user import User
from app.services.token_blacklist import token_blacklist
from app.services.token_invalidator import TokenInvalidator

# 可选的 Bearer Token（用于支援双模式认证）
security = HTTPBearer(auto_error=False)


def _extract_token_from_cookie(
    access_token_cookie: str | None, csrf_token_header: str | None, csrf_token_cookie: str | None
) -> str:
    """从 Cookie 提取并验证 Token

    Args:
        access_token_cookie: Cookie 中的 Access Token
        csrf_token_header: Header 中的 CSRF Token
        csrf_token_cookie: Cookie 中的 CSRF Token

    Returns:
        str: 验证后的 Token

    Raises:
        HTTPException: CSRF 验证失败
    """
    if not csrf_token_header or not csrf_token_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="CSRF 验证失败：缺少 CSRF Token"
        )
    if csrf_token_header != csrf_token_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="CSRF 验证失败：Token 不匹配"
        )
    return access_token_cookie


def _validate_token_payload(payload: dict | None) -> str:
    """验证 Token payload 并返回 user_id

    Args:
        payload: 解码后的 Token payload

    Returns:
        str: 用户 ID

    Raises:
        HTTPException: Token 无效
    """
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的 Token 类型",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的 Token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user_id


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    access_token_cookie: str | None = Cookie(None, alias="access_token"),
    csrf_token_header: str | None = Header(None, alias="X-CSRF-Token"),
    csrf_token_cookie: str | None = Cookie(None, alias="csrf_token"),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    取得当前登入用户（支援双模式认证）

    认证方式：
    1. Cookie + CSRF Token（优先）- Web 前端使用，防止 XSS
    2. Bearer Token（回退）- API 客户端 / 移动端使用

    Args:
        credentials: Bearer Token 认证凭证（可选）
        access_token_cookie: Cookie 中的 Access Token（可选）
        csrf_token_header: Header 中的 CSRF Token
        csrf_token_cookie: Cookie 中的 CSRF Token
        db: 资料库 Session

    Raises:
        HTTPException: 如果认证失败
    """
    # 优先使用 Cookie 认证，回退到 Bearer Token
    if access_token_cookie:
        token = _extract_token_from_cookie(
            access_token_cookie, csrf_token_header, csrf_token_cookie
        )
    elif credentials:
        token = credentials.credentials
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 检查 Token 是否在黑名单中（已登出）
    if await token_blacklist.is_blacklisted(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 已失效，请重新登入",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 解码并验证 Token
    payload = decode_token(token)
    user_id = _validate_token_payload(payload)

    # 检查 Token 是否被全局失效（密码重置后）
    token_iat = payload.get("iat", 0)
    if not await TokenInvalidator.is_token_valid(user_id, token_iat):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 已失效（密码已变更），请重新登入",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 从资料库查询用户
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="帐号已被停用")

    return user


async def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """
    取得当前启用的用户

    这是 get_current_user 的别名，用于明确表示需要启用的用户
    """
    return current_user


async def get_current_admin_user(current_user: User = Depends(get_current_user)) -> User:
    """
    取得当前管理员用户

    检查用户是否具有管理员权限

    Raises:
        HTTPException: 如果用户不是管理员
    """
    if not current_user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")

    return current_user
