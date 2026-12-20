"""安全相关工具：JWT 认证、密码加密"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from jwt.exceptions import PyJWTError

from app.core.config import settings


def _pre_hash_password(password: str) -> str:
    """
    对密码进行预处理（SHA256），避免 bcrypt 的 72 bytes 限制

    Args:
        password: 原始密码

    Returns:
        SHA256 哈希后的十六进制字串

    Raises:
        ValueError: 密码长度超过限制
    """
    # 防止 DoS 攻击：限制密码最大长度
    MAX_PASSWORD_LENGTH = 128
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"密码长度不能超过 {MAX_PASSWORD_LENGTH} 字元")

    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    验证密码

    Args:
        plain_password: 明文密码
        hashed_password: bcrypt 加密后的密码

    Returns:
        密码是否正确
    """
    # 先对密码进行 SHA256 预处理，再用 bcrypt 验证
    # 超过长度上限的密码不可能是有效密码（预处理抛 ValueError），视为验证失败而非 500
    try:
        pre_hashed = _pre_hash_password(plain_password)
        return bcrypt.checkpw(pre_hashed.encode("utf-8"), hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def get_password_hash(password: str) -> str:
    """
    将密码加密

    Args:
        password: 明文密码

    Returns:
        bcrypt 加密后的密码
    """
    # 先对密码进行 SHA256 预处理，避免 bcrypt 的 72 bytes 限制
    pre_hashed = _pre_hash_password(password)
    return bcrypt.hashpw(pre_hashed.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """
    建立 JWT Access Token

    Args:
        data: 要编码的资料（通常包含 sub: user_id）
        expires_delta: 过期时间（预设从设定档读取）

    Returns:
        JWT Token 字串
    """
    to_encode = data.copy()

    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    # iat (issued at) 用于 Token 全局失效检查（密码重置后）
    # jti 确保同一秒内签发的 Token 字串不同，避免黑名单误封新 Token
    iat = int(datetime.now(UTC).timestamp())
    to_encode.update({"exp": expire, "type": "access", "iat": iat, "jti": uuid.uuid4().hex})

    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

    return encoded_jwt


def create_refresh_token(data: dict) -> str:
    """
    建立 JWT Refresh Token

    Args:
        data: 要编码的资料（通常包含 sub: user_id）

    Returns:
        JWT Refresh Token 字串
    """
    to_encode = data.copy()
    expire = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    # iat (issued at) 用于 Token 全局失效检查（密码重置后）
    # jti 确保同一秒内轮换出的新 Token 与旧 Token 不同，否则旧 Token 进黑名单会连新 Token 一起封掉
    iat = int(datetime.now(UTC).timestamp())
    to_encode.update({"exp": expire, "type": "refresh", "iat": iat, "jti": uuid.uuid4().hex})

    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

    return encoded_jwt


def decode_token(token: str) -> dict | None:
    """
    解码 JWT Token

    Args:
        token: JWT Token 字串

    Returns:
        解码后的资料，若失败则返回 None
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except PyJWTError:
        return None
