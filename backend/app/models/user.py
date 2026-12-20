"""用户相关资料模型"""

import uuid

from sqlalchemy import Boolean, Column, Date, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class User(Base):
    """用户模型"""

    __tablename__ = "users"

    # 主键
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 认证资讯
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    email_verified = Column(Boolean, default=False)
    date_of_birth = Column(Date, nullable=False)

    # 密码重置
    password_reset_token = Column(String(255), nullable=True, index=True)
    password_reset_expires = Column(DateTime(timezone=True), nullable=True)

    # 信任机制（已实现：TrustScoreService）
    # 功能：
    # - 提高分数：Email 验证 +5、被喜欢 +1、配对成功 +2
    # - 降低分数：举报确认 -10、违规内容 -3、被封锁 -2
    # - 影响：低分用户在探索中排序靠后（配对算法 5 分权重）
    # - 限制：< 20 分用户每日讯息上限 20 则
    trust_score = Column(Integer, default=50, server_default="50", nullable=False)
    warning_count = Column(Integer, default=0)

    # 帐号状态
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)
    ban_reason = Column(Text, nullable=True)
    banned_until = Column(DateTime(timezone=True), nullable=True)
    # 软删除：用户请求删除帐号的时间，30 天宽限期内重新登入可复原
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    # 时间戳记
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # 关联
    profile = relationship(
        "Profile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    notifications = relationship(
        "Notification",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="desc(Notification.created_at)",
    )

    def __repr__(self):
        return f"<User {self.email}>"
