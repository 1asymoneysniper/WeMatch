"""安全功能相关 Schema"""

import uuid as uuid_module
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BlockUserRequest(BaseModel):
    """封锁用户请求"""

    reason: str | None = Field(None, max_length=500, description="封锁原因")


class UnblockUserRequest(BaseModel):
    """解除封锁请求"""


class BlockedUserResponse(BaseModel):
    """封锁用户回应"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    blocked_user_id: str
    blocked_user_display_name: str
    reason: str | None
    created_at: datetime


class BlockResponse(BaseModel):
    """封锁用户回应"""

    blocked: bool
    message: str
    match_cancelled: bool


class UnblockResponse(BaseModel):
    """解除封锁回应"""

    unblocked: bool
    message: str


class ReportUserRequest(BaseModel):
    """举报用户请求"""

    reported_user_id: str = Field(..., description="被举报用户 ID")
    report_type: str = Field(..., description="举报类型")
    reason: str = Field(..., min_length=10, max_length=1000, description="举报原因")
    evidence: str | None = Field(None, max_length=2000, description="证据说明")

    @field_validator("reported_user_id")
    @classmethod
    def validate_uuid(cls, v: str) -> str:
        """验证 UUID 格式"""
        if v is None:
            raise ValueError("用户 ID 不能为空")
        try:
            uuid_module.UUID(v)
        except (ValueError, TypeError) as e:
            raise ValueError("无效的用户 ID 格式") from e
        return v


class ReportResponse(BaseModel):
    """举报回应"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    reported_user_id: str
    report_type: str
    reason: str
    status: str
    created_at: datetime
