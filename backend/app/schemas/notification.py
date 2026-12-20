"""通知相关 Schema"""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NotificationResponse(BaseModel):
    """单个通知回应"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str = Field(..., description="通知类型: notification_message/match/liked")
    title: str
    content: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    is_read: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    """通知列表回应"""

    notifications: list[NotificationResponse]
    total: int = Field(..., description="总通知数")
    unread_count: int = Field(..., description="未读通知数")


class UnreadCountResponse(BaseModel):
    """未读数量回应"""

    unread_count: int


class SuccessResponse(BaseModel):
    """操作成功回应"""

    success: bool = True
