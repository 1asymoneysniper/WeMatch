"""内容审核相关资料模型"""

import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class SensitiveWord(Base):
    """敏感词模型"""

    __tablename__ = "sensitive_words"

    # 主键
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 敏感词内容
    word = Column(String(100), nullable=False, unique=True, index=True)

    # 分类
    # SEXUAL, SCAM, HARASSMENT, VIOLENCE, PERSONAL_INFO, OTHER
    category = Column(String(50), nullable=False)

    # 严重程度
    severity = Column(String(20), nullable=False, default="MEDIUM")  # LOW, MEDIUM, HIGH, CRITICAL

    # 处理动作
    action = Column(String(20), nullable=False, default="WARN")  # WARN, REJECT, AUTO_BAN

    # 是否为正则表达式
    is_regex = Column(Boolean, default=False)

    # 描述说明
    description = Column(Text, nullable=True)

    # 是否启用
    is_active = Column(Boolean, default=True, index=True)

    # 创建者（管理员）
    created_by = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # 时间戳记
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def __repr__(self):
        return f"<SensitiveWord {self.word} ({self.category})>"


class ContentAppeal(Base):
    """内容申诉模型"""

    __tablename__ = "content_appeals"

    # 主键
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 申诉者
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # 申诉类型
    appeal_type = Column(String(50), nullable=False)  # MESSAGE, PROFILE, PHOTO

    # 被拒绝的内容
    rejected_content = Column(Text, nullable=False)

    # 触发的违规项目
    violations = Column(Text, nullable=False)  # JSON array as string

    # 申诉理由
    reason = Column(Text, nullable=False)

    # 处理状态 (PENDING, APPROVED, REJECTED)
    status = Column(String(20), default="PENDING", index=True)

    # 管理员回覆
    admin_response = Column(Text, nullable=True)
    reviewed_by = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    # 时间戳记
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def __repr__(self):
        return f"<ContentAppeal {self.id} by {self.user_id} ({self.status})>"


class ModerationLog(Base):
    """审核日志模型 - 记录所有审核动作"""

    __tablename__ = "moderation_logs"

    # 主键
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 被审核的用户
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # 内容类型
    content_type = Column(String(50), nullable=False)  # MESSAGE, PROFILE, PHOTO

    # 原始内容
    original_content = Column(Text, nullable=False)

    # 审核结果
    is_approved = Column(Boolean, nullable=False)

    # 违规项目
    violations = Column(Text, nullable=True)  # JSON array as string

    # 触发的敏感词 ID
    triggered_word_ids = Column(Text, nullable=True)  # JSON array of UUIDs as string

    # 处理动作 (APPROVED, REJECTED, WARNING_ISSUED, USER_BANNED)
    action_taken = Column(String(50), nullable=False)

    # 时间戳记
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    def __repr__(self):
        return f"<ModerationLog {self.id} for user {self.user_id}>"
