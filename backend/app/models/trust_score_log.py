"""信任分数审计日志模型"""

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class TrustScoreLog(Base):
    """信任分数变更日志

    每次 trust_score 变更时同交易写入，供用户争议追溯与管理员审计。
    """

    __tablename__ = "trust_score_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # 行为类型（TrustScoreService.ADJUSTMENTS 的 key）
    action = Column(String(50), nullable=False)
    # 名目调整值；实际变化受 0-100 边界与恢复上限影响，以 new_score 为准
    adjustment = Column(Integer, nullable=False)
    new_score = Column(Integer, nullable=False)
    reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 复合索引：依用户查询变更历史（最新在前）
    __table_args__ = (Index("ix_trust_score_logs_user_created", "user_id", "created_at"),)

    def __repr__(self):
        return (
            f"<TrustScoreLog {self.user_id} {self.action} {self.adjustment:+d} -> {self.new_score}>"
        )
