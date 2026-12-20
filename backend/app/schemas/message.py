"""讯息相关 Schema"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MessageResponse(BaseModel):
    """讯息回应"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    match_id: UUID
    sender_id: UUID
    content: str
    message_type: str
    is_read: datetime | None = None
    sent_at: datetime


class ChatHistoryResponse(BaseModel):
    """聊天记录回应 (Cursor-based pagination)

    使用游标分页而非传统的 offset 分页，适合聊天等即时场景：
    - 初次载入：不传 before_id，取最新 N 条
    - 载入更多：传入 next_cursor，取更早的讯息
    """

    messages: list[MessageResponse]
    has_more: bool
    next_cursor: UUID | None = None  # 最旧讯息 ID，供下次查询
    total: int  # 总讯息数（供 UI 显示）


class MatchWithLastMessageResponse(BaseModel):
    """配对与最后一条讯息"""

    model_config = ConfigDict(from_attributes=True)

    match_id: UUID
    other_user_id: UUID
    other_user_name: str
    other_user_avatar: str | None = None
    other_user_avatar_thumb: str | None = Field(
        None, description="头像缩图 URL（正方形小图，供列表/头像显示；无缩图时等同原图）"
    )
    last_message: MessageResponse | None = None
    unread_count: int
    matched_at: datetime


class SendMessageRequest(BaseModel):
    """发送讯息请求

    讯息长度限制：1-2000 字符
    即时聊天讯息不宜过长，防止滥用和 DoS 攻击
    """

    match_id: UUID
    content: str = Field(..., min_length=1, max_length=2000)
    message_type: str = Field(default="TEXT", pattern="^(TEXT|IMAGE|GIF)$")


class MarkAsReadRequest(BaseModel):
    """标记为已读请求"""

    message_ids: list[UUID] = Field(..., min_length=1)


class ChatImageUploadResponse(BaseModel):
    """聊天图片上传回应"""

    image_id: UUID
    image_url: str
    thumbnail_url: str
    width: int
    height: int
    is_gif: bool = False
