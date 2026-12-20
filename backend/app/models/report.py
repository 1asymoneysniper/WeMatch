"""举报相关资料模型"""

import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class Report(Base):
    """举报记录模型"""

    __tablename__ = "reports"

    # 主键
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 举报关系
    reporter_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reported_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # 举报内容 (INAPPROPRIATE, HARASSMENT, FAKE, SCAM, OTHER)
    report_type = Column(String(50), nullable=False)
    reason = Column(Text, nullable=False)
    evidence = Column(Text, nullable=True)

    # 处理状态 (PENDING, UNDER_REVIEW, RESOLVED, DISMISSED)
    status = Column(String(20), default="PENDING")

    # 管理员备注
    admin_notes = Column(Text, nullable=True)
    reviewed_by = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    # 时间戳记
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # 资料库约束：不能举报自己
    __table_args__ = (CheckConstraint("reporter_id != reported_user_id", name="no_self_report"),)

    def __repr__(self):
        return f"<Report {self.id} by {self.reporter_id} against {self.reported_user_id}>"
