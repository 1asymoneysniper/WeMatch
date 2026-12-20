"""通知模型 - 持久化用户通知"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Notification(Base):
    """通知模型

    支援三种通知类型：
    - notification_message: 新讯息通知
    - notification_match: 新配对通知
    - notification_liked: 有人喜欢你通知
    """

    __tablename__ = "notifications"

    # 主键
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 用户关联
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # 通知类型
    type = Column(String(50), nullable=False)

    # 通知内容
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=True)

    # 额外资料 (JSON 格式)
    # notification_message: { match_id, sender_id, sender_name, preview }
    # notification_match: { match_id, matched_user_id, matched_user_name, matched_user_avatar }
    # notification_liked: {} (保持神秘感，不透露是谁)
    data = Column(JSONB, default=dict)

    # 状态
    is_read = Column(Boolean, default=False, index=True)

    # 时间戳记
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=func.now()
    )

    # 关联
    user = relationship("User", back_populates="notifications")

    # 复合索引优化查询
    __table_args__ = (
        Index("idx_notifications_user_unread", "user_id", "is_read"),
        Index("idx_notifications_user_created", "user_id", "created_at"),
    )

    def __repr__(self):
        return f"<Notification {self.type} for user {self.user_id}>"
