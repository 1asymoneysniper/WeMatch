"""内容审核相关 Schema"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# ============ Sensitive Word Schemas ============

# 审核逻辑依这两个栏位决定严重度排序与是否通过，只接受固定值
# （输入打错例如 "high" 会让该词严重度视为 0、永远不挡）
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
ModerationAction = Literal["WARN", "REJECT", "AUTO_BAN"]


class SensitiveWordCreate(BaseModel):
    """创建敏感词请求"""

    word: str = Field(..., min_length=1, max_length=100, description="敏感词")
    category: str = Field(
        ..., description="分类: SEXUAL, SCAM, HARASSMENT, VIOLENCE, PERSONAL_INFO, OTHER"
    )
    severity: Severity = Field("MEDIUM", description="严重程度: LOW, MEDIUM, HIGH, CRITICAL")
    action: ModerationAction = Field("WARN", description="处理动作: WARN, REJECT, AUTO_BAN")
    is_regex: bool = Field(False, description="是否为正则表达式")
    description: str | None = Field(None, max_length=500, description="描述说明")


class SensitiveWordUpdate(BaseModel):
    """更新敏感词请求"""

    category: str | None = None
    severity: Severity | None = None
    action: ModerationAction | None = None
    is_regex: bool | None = None
    description: str | None = None
    is_active: bool | None = None


class SensitiveWordResponse(BaseModel):
    """敏感词回应"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    word: str
    category: str
    severity: str
    action: str
    is_regex: bool
    description: str | None
    is_active: bool
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime | None


class SensitiveWordListResponse(BaseModel):
    """敏感词列表回应"""

    words: list[SensitiveWordResponse]
    total: int


# ============ Content Appeal Schemas ============


class ContentAppealCreate(BaseModel):
    """创建内容申诉请求"""

    appeal_type: str = Field(..., description="申诉类型: MESSAGE, PROFILE, PHOTO")
    rejected_content: str = Field(..., description="被拒绝的内容")
    violations: str = Field(..., description="触发的违规项目（JSON）")
    reason: str = Field(..., min_length=20, max_length=1000, description="申诉理由")


class ContentAppealReview(BaseModel):
    """审核申诉请求（管理员）"""

    status: str = Field(..., description="审核结果: APPROVED, REJECTED")
    admin_response: str = Field(..., min_length=10, max_length=500, description="管理员回覆")


class ContentAppealResponse(BaseModel):
    """申诉回应"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    appeal_type: str
    rejected_content: str
    violations: str
    reason: str
    status: str
    admin_response: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class ContentAppealListResponse(BaseModel):
    """申诉列表回应"""

    appeals: list[ContentAppealResponse]
    total: int


# ============ Moderation Log Schemas ============


class ModerationLogCreate(BaseModel):
    """创建审核日志请求"""

    user_id: str
    content_type: str
    original_content: str
    is_approved: bool
    violations: str | None = None
    triggered_word_ids: str | None = None
    action_taken: str


class ModerationLogResponse(BaseModel):
    """审核日志回应"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    content_type: str
    original_content: str
    is_approved: bool
    violations: str | None
    triggered_word_ids: str | None
    action_taken: str
    created_at: datetime


class ModerationLogListResponse(BaseModel):
    """审核日志列表回应"""

    logs: list[ModerationLogResponse]
    total: int


# ============ Moderation Statistics Schemas ============


class ModerationStatsResponse(BaseModel):
    """审核统计回应"""

    total_sensitive_words: int
    active_sensitive_words: int
    total_appeals: int
    pending_appeals: int
    approved_appeals: int
    rejected_appeals: int
    total_violations_today: int
    total_violations_this_week: int
    total_violations_this_month: int
    most_triggered_words: list[dict]  # [{word: str, count: int}]
