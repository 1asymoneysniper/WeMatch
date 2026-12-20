"""配对相关资料模型"""

import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Like(Base):
    """喜欢记录"""

    __tablename__ = "likes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    from_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    to_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 约束：不能喜欢自己，且同一对用户只能有一个喜欢记录
    __table_args__ = (
        CheckConstraint("from_user_id != to_user_id", name="no_self_like"),
        UniqueConstraint("from_user_id", "to_user_id", name="unique_like"),
    )

    def __repr__(self):
        return f"<Like {self.from_user_id} -> {self.to_user_id}>"


class Pass(Base):
    """跳过记录

    记录用户跳过操作，24 小时内跳过的用户不会再次出现。
    24 小时后可重新配对（类似 Tinder 做法），给用户第二次机会。

    简化实现：不需要 expires_at 栏位，直接在查询时用 passed_at 计算。

    记录清理：7 天前的记录由背景任务每日删除，
    避免资料表无限增长（见 services/pass_cleanup.py）。
    """

    __tablename__ = "passes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    from_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    to_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    passed_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    # 约束：不能跳过自己
    __table_args__ = (
        CheckConstraint("from_user_id != to_user_id", name="no_self_pass"),
        UniqueConstraint("from_user_id", "to_user_id", name="unique_pass"),
    )

    def __repr__(self):
        return f"<Pass {self.from_user_id} -> {self.to_user_id}>"


class Match(Base):
    """配对记录"""

    __tablename__ = "matches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 用户 ID（保证 user1_id < user2_id，避免重复）
    user1_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    user2_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # 配对状态: ACTIVE(活跃), UNMATCHED(已取消)
    status = Column(String(20), nullable=False, default="ACTIVE", index=True)

    # 时间戳记
    matched_at = Column(DateTime(timezone=True), server_default=func.now())
    unmatched_at = Column(DateTime(timezone=True), nullable=True)
    unmatched_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    # 关联
    messages = relationship("Message", back_populates="match", cascade="all, delete-orphan")

    # 约束：保证 user1_id < user2_id，避免重复配对
    __table_args__ = (
        CheckConstraint("user1_id < user2_id", name="user_order"),
        UniqueConstraint("user1_id", "user2_id", name="unique_match"),
    )

    def __repr__(self):
        return f"<Match {self.user1_id} <-> {self.user2_id} ({self.status})>"


class Message(Base):
    """聊天讯息"""

    __tablename__ = "messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    match_id = Column(
        UUID(as_uuid=True), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # 讯息内容
    content = Column(Text, nullable=False)
    message_type = Column(String(20), default="TEXT")  # TEXT, IMAGE, GIF

    # 状态
    is_read = Column(DateTime(timezone=True), nullable=True)  # 读取时间
    deleted_at = Column(DateTime(timezone=True), nullable=True)  # 删除时间

    # 时间戳记
    sent_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    # 关联
    match = relationship("Match", back_populates="messages")

    def __repr__(self):
        return f"<Message {self.id} from {self.sender_id}>"


class BlockedUser(Base):
    """封锁用户记录"""

    __tablename__ = "blocked_users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    blocker_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    blocked_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 约束：不能封锁自己，且同一对用户只能有一个封锁记录
    __table_args__ = (
        CheckConstraint("blocker_id != blocked_id", name="no_self_block"),
        UniqueConstraint("blocker_id", "blocked_id", name="unique_block"),
    )

    def __repr__(self):
        return f"<BlockedUser {self.blocker_id} blocked {self.blocked_id}>"
