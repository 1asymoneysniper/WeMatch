"""探索与配对相关的 Schema"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProfileCard(BaseModel):
    """探索卡片显示的个人档案资讯"""

    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    display_name: str
    age: int
    gender: str | None
    bio: str | None
    location_name: str | None
    distance_km: float | None = Field(None, description="距离（公里）")
    interests: list[str] = []
    common_interests: list[str] = Field(
        default_factory=list, description="与浏览者的共同兴趣（配对理由），依候选人兴趣顺序"
    )
    photos: list[str] = []  # 照片 URL 列表
    match_score: float | None = Field(None, description="配对分数（0-100）")
    last_active: datetime | None = Field(
        None,
        description=(
            "最后活跃时间（供前端显示在线状态）。"
            "配对列表与谁喜欢我会回传；探索卡片不回传，活跃度已折算进 match_score"
        ),
    )


class ExpandSuggestion(BaseModel):
    """空池时的偏好放宽建议（前端一键套用，后端不自动改偏好）"""

    type: Literal["distance", "age"]
    additional_candidates: int = Field(..., ge=1, description="放宽后可多看到的候选人数")
    # type == "distance"
    current_max_distance_km: int | None = None
    suggested_max_distance_km: int | None = None
    # type == "age"
    current_min_age: int | None = None
    current_max_age: int | None = None
    suggested_min_age: int | None = None
    suggested_max_age: int | None = None


class ExpandSuggestionsResponse(BaseModel):
    suggestions: list[ExpandSuggestion] = []


class LikeAction(BaseModel):
    """喜欢动作"""

    user_id: UUID


class LikeResponse(BaseModel):
    """喜欢回应"""

    model_config = ConfigDict(from_attributes=True)

    liked: bool
    is_match: bool
    match_id: UUID | None = None


class MatchSummary(BaseModel):
    """配对摘要"""

    model_config = ConfigDict(from_attributes=True)

    match_id: UUID
    matched_user: ProfileCard
    matched_at: datetime
    unread_count: int = 0


class PassResponse(BaseModel):
    """跳过用户回应"""

    passed: bool
    message: str


class RewindResponse(BaseModel):
    """撤销跳过（Rewind）回应"""

    rewound: bool
    message: str


class UnmatchResponse(BaseModel):
    """取消配对回应"""

    message: str


class MatchDetail(BaseModel):
    """配对详细资讯"""

    model_config = ConfigDict(from_attributes=True)

    match_id: UUID
    user1_id: UUID
    user2_id: UUID
    status: str
    matched_at: datetime
    unmatched_at: datetime | None = None
    unmatched_by: UUID | None = None
