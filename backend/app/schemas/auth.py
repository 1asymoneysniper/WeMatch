"""认证相关的 Pydantic Schemas"""

import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_WEAK_PASSWORDS = frozenset(
    {
        "12345678",
        "password",
        "qwerty123",
        "11111111",
        "88888888",
        "admin123",
        "1q2w3e4r",
    }
)


def _validate_password_strength(v: str) -> str:
    """验证密码强度（共用逻辑）

    要求:
    - 至少 8 个字元（由 Field 定义）
    - 至少包含一个大写字母
    - 至少包含一个小写字母
    - 至少包含一个数字
    - 不能是常见弱密码
    """
    if not re.search(r"[A-Z]", v):
        raise ValueError("密码必须包含至少一个大写字母")
    if not re.search(r"[a-z]", v):
        raise ValueError("密码必须包含至少一个小写字母")
    if not re.search(r"\d", v):
        raise ValueError("密码必须包含至少一个数字")

    if v.lower() in _WEAK_PASSWORDS:
        raise ValueError("密码太常见，请使用更强的密码")

    return v


class RegisterRequest(BaseModel):
    """注册请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "user@example.com",
                "password": "Password123",
                "date_of_birth": "1995-01-01",
            }
        }
    )

    email: EmailStr = Field(..., description="Email 地址")
    password: str = Field(..., min_length=8, max_length=50, description="密码（至少 8 个字元）")
    date_of_birth: date = Field(..., description="出生日期（用于年龄验证）")

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class LoginRequest(BaseModel):
    """登入请求"""

    model_config = ConfigDict(
        json_schema_extra={"example": {"email": "user@example.com", "password": "Password123"}}
    )

    email: EmailStr = Field(..., description="Email 地址")
    password: str = Field(..., description="密码")


class TokenResponse(BaseModel):
    """Token 回应"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in": 900,
            }
        }
    )

    access_token: str = Field(..., description="存取 Token（JWT）")
    refresh_token: str = Field(..., description="刷新 Token（JWT）")
    token_type: str = Field(default="bearer", description="Token 类型")
    expires_in: int = Field(..., description="过期时间（秒）")
    account_restored: bool = Field(
        default=False, description="本次登入是否触发帐号复原（取消删除程序）"
    )


class RefreshTokenRequest(BaseModel):
    """刷新 Token 请求

    refresh_token 为可选：
    - Web 前端：从 HttpOnly Cookie 读取（发送空 body 或不发送 body）
    - API 客户端/移动端：从 request body 提供
    """

    model_config = ConfigDict(
        json_schema_extra={"example": {"refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."}}
    )

    refresh_token: str | None = Field(
        None, description="刷新 Token（可选，Web 前端从 Cookie 读取）"
    )


class UserResponse(BaseModel):
    """用户回应"""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "email": "user@example.com",
                "email_verified": False,
                "is_active": True,
                "is_admin": False,
                "created_at": "2024-01-01T00:00:00Z",
            }
        },
    )

    id: str = Field(..., description="用户 ID")
    email: str = Field(..., description="Email 地址")
    email_verified: bool = Field(..., description="Email 是否已验证")
    is_active: bool = Field(..., description="帐号是否启用")
    is_admin: bool = Field(..., description="是否为管理员")
    created_at: datetime = Field(..., description="建立时间")


class EmailVerificationRequest(BaseModel):
    """Email 验证请求"""

    model_config = ConfigDict(
        json_schema_extra={"example": {"email": "user@example.com", "verification_code": "123456"}}
    )

    email: EmailStr = Field(..., description="Email 地址")
    verification_code: str = Field(..., min_length=6, max_length=6, description="6 位数验证码")


class ResendVerificationRequest(BaseModel):
    """重新发送验证码请求"""

    model_config = ConfigDict(json_schema_extra={"example": {"email": "user@example.com"}})

    email: EmailStr = Field(..., description="Email 地址")


class ForgotPasswordRequest(BaseModel):
    """忘记密码请求"""

    model_config = ConfigDict(json_schema_extra={"example": {"email": "user@example.com"}})

    email: EmailStr = Field(..., description="注册时使用的 Email")


class ResetPasswordRequest(BaseModel):
    """重置密码请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"token": "abc123def456...", "new_password": "NewPassword123"}
        }
    )

    token: str = Field(..., description="密码重置 Token")
    new_password: str = Field(
        ..., min_length=8, max_length=50, description="新密码（至少 8 个字元）"
    )

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class VerifyResetTokenResponse(BaseModel):
    """验证重置 Token 回应"""

    model_config = ConfigDict(
        json_schema_extra={"example": {"valid": True, "email": "us***r@example.com"}}
    )

    valid: bool = Field(..., description="Token 是否有效")
    email: str | None = Field(
        None, description="关联的遮罩 Email（仅当 valid=True 时返回，格式: us***r@example.com）"
    )


class ChangePasswordRequest(BaseModel):
    """修改密码请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"current_password": "OldPassword123", "new_password": "NewPassword456"}
        }
    )

    current_password: str = Field(..., min_length=1, description="当前密码")
    new_password: str = Field(
        ..., min_length=8, max_length=50, description="新密码（至少 8 个字元）"
    )

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class ChangePasswordResponse(BaseModel):
    """修改密码回应"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"message": "密码修改成功，请重新登入", "tokens_invalidated": True}
        }
    )

    message: str = Field(..., description="结果讯息")
    tokens_invalidated: bool = Field(..., description="是否已使所有 Token 失效")


class LogoutResponse(BaseModel):
    """登出回应"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "message": "登出成功",
                "user_id": "550e8400-e29b-41d4-a716-446655440000",
                "tokens_invalidated": ["access_token", "refresh_token"],
            }
        }
    )

    message: str = Field(..., description="结果讯息")
    user_id: str = Field(..., description="用户 ID")
    tokens_invalidated: list[str] = Field(
        default_factory=list, description="已失效的 Token 类型列表"
    )


class EmailVerificationResponse(BaseModel):
    """Email 验证回应"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"message": "Email 验证成功", "email": "user@example.com", "verified": True}
        }
    )

    message: str = Field(..., description="结果讯息")
    email: str = Field(..., description="已验证的 Email")
    verified: bool = Field(..., description="是否已验证")


class ResendVerificationResponse(BaseModel):
    """重新发送验证码回应"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "message": "如果该信箱已注册且未验证，验证码已发送",
                "email": "user@example.com",
            }
        }
    )

    message: str = Field(..., description="结果讯息")
    email: str = Field(..., description="目标 Email")


class ForgotPasswordResponse(BaseModel):
    """忘记密码回应"""

    model_config = ConfigDict(
        json_schema_extra={"example": {"message": "如果该信箱已注册，我们已发送密码重置邮件"}}
    )

    message: str = Field(..., description="结果讯息")


class ResetPasswordResponse(BaseModel):
    """重置密码回应"""

    model_config = ConfigDict(
        json_schema_extra={"example": {"message": "密码重置成功，请使用新密码登入"}}
    )

    message: str = Field(..., description="结果讯息")


class DeleteAccountRequest(BaseModel):
    """删除帐号请求"""

    model_config = ConfigDict(json_schema_extra={"example": {"password": "Password123"}})

    password: str = Field(..., min_length=1, description="当前密码（验证本人身分）")


class DeleteAccountResponse(BaseModel):
    """删除帐号回应"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "message": "帐号已排定删除，30 天内重新登入可复原",
                "deleted_at": "2026-06-12T00:00:00Z",
                "restore_deadline": "2026-07-12T00:00:00Z",
            }
        }
    )

    message: str = Field(..., description="结果讯息")
    deleted_at: datetime = Field(..., description="删除请求时间")
    restore_deadline: datetime = Field(..., description="复原期限（此时间后永久删除）")
