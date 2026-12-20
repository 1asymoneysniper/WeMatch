"""个人档案相关的 Pydantic Schemas"""

import uuid as uuid_module
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator


class GenderEnum(str, Enum):  # noqa: UP042
    """性别枚举"""

    MALE = "male"
    FEMALE = "female"
    NON_BINARY = "non_binary"
    PREFER_NOT_TO_SAY = "prefer_not_to_say"


class GenderPreferenceEnum(str, Enum):  # noqa: UP042
    """性别偏好枚举"""

    MALE = "male"
    FEMALE = "female"
    BOTH = "both"
    ALL = "all"


class LocationRequest(BaseModel):
    """地理位置请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"latitude": 25.0330, "longitude": 121.5654, "location_name": "台北市"}
        }
    )

    latitude: float = Field(..., ge=-90, le=90, description="纬度")
    longitude: float = Field(..., ge=-180, le=180, description="经度")
    location_name: str | None = Field(None, max_length=255, description="地点名称")


class ProfileCreateRequest(BaseModel):
    """建立个人档案请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "display_name": "小明",
                "gender": "male",
                "bio": "喜欢旅游和美食",
                "location": {"latitude": 25.0330, "longitude": 121.5654, "location_name": "台北市"},
            }
        }
    )

    display_name: str = Field(..., min_length=1, max_length=100, description="显示名称")
    gender: GenderEnum = Field(..., description="性别")
    bio: str | None = Field(None, max_length=500, description="自我介绍")
    location: LocationRequest | None = Field(None, description="地理位置")


class ProfileUpdateRequest(BaseModel):
    """更新个人档案请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "display_name": "小明",
                "bio": "喜欢旅游、美食和运动",
                "min_age_preference": 25,
                "max_age_preference": 35,
                "max_distance_km": 50,
                "gender_preference": "female",
            }
        }
    )

    display_name: str | None = Field(None, min_length=1, max_length=100, description="显示名称")
    gender: GenderEnum | None = Field(None, description="性别")
    bio: str | None = Field(None, max_length=500, description="自我介绍")
    location: LocationRequest | None = Field(None, description="地理位置")
    min_age_preference: int | None = Field(None, ge=18, le=99, description="最小年龄偏好")
    max_age_preference: int | None = Field(None, ge=18, le=99, description="最大年龄偏好")
    max_distance_km: int | None = Field(None, ge=1, le=500, description="最大距离（公里）")
    gender_preference: GenderPreferenceEnum | None = Field(None, description="性别偏好")

    @field_validator("max_age_preference")
    @classmethod
    def validate_age_range(cls, v: int | None, info: ValidationInfo) -> int | None:
        """验证年龄范围"""
        if (
            info.data.get("min_age_preference") is not None
            and v is not None
            and v < info.data["min_age_preference"]
        ):
            raise ValueError("最大年龄必须大于或等于最小年龄")
        return v


class PhotoModerationStatusEnum(str, Enum):  # noqa: UP042
    """照片审核状态枚举"""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PhotoResponse(BaseModel):
    """照片回应"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="照片 ID")
    url: str = Field(..., description="照片 URL")
    thumbnail_url: str | None = Field(None, description="缩图 URL")
    display_order: int = Field(..., description="显示顺序")
    is_profile_picture: bool = Field(..., description="是否为头像")
    moderation_status: str = Field(..., description="审核状态")
    rejection_reason: str | None = Field(None, description="拒绝原因")
    created_at: datetime = Field(..., description="建立时间")


class InterestTagResponse(BaseModel):
    """兴趣标签回应"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="标签 ID")
    name: str = Field(..., description="标签名称")
    category: str = Field(..., description="标签分类")
    icon: str | None = Field(None, description="图示")


class ProfileResponse(BaseModel):
    """个人档案回应"""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "user_id": "550e8400-e29b-41d4-a716-446655440001",
                "display_name": "小明",
                "gender": "male",
                "bio": "喜欢旅游和美食",
                "location_name": "台北市",
                "age": 28,
                "min_age_preference": 25,
                "max_age_preference": 35,
                "max_distance_km": 50,
                "gender_preference": "female",
                "is_complete": True,
                "is_visible": True,
                "photos": [],
                "interests": [],
                "created_at": "2024-01-01T00:00:00Z",
            }
        },
    )

    id: str = Field(..., description="档案 ID")
    user_id: str = Field(..., description="用户 ID")
    display_name: str = Field(..., description="显示名称")
    gender: str | None = Field(None, description="性别")
    bio: str | None = Field(None, description="自我介绍")
    location_name: str | None = Field(None, description="地点名称")
    age: int | None = Field(None, description="年龄")

    # 偏好设定
    min_age_preference: int = Field(..., description="最小年龄偏好")
    max_age_preference: int = Field(..., description="最大年龄偏好")
    max_distance_km: int = Field(..., description="最大距离（公里）")
    gender_preference: str | None = Field(None, description="性别偏好")

    # 状态
    is_complete: bool = Field(..., description="档案是否完整")
    is_visible: bool = Field(..., description="档案是否可见")

    # 照片和兴趣
    photos: list[PhotoResponse] = Field(default=[], description="照片列表")
    interests: list[InterestTagResponse] = Field(default=[], description="兴趣标签")

    created_at: datetime = Field(..., description="建立时间")
    updated_at: datetime | None = Field(None, description="更新时间")


class InterestTagCreateRequest(BaseModel):
    """建立兴趣标签请求"""

    model_config = ConfigDict(
        json_schema_extra={"example": {"name": "篮球", "category": "sports", "icon": "🏀"}}
    )

    name: str = Field(..., min_length=1, max_length=50, description="标签名称")
    category: str = Field(..., min_length=1, max_length=50, description="标签分类")
    icon: str | None = Field(None, max_length=10, description="图示（emoji）")


class UpdateInterestsRequest(BaseModel):
    """更新兴趣标签请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "interest_ids": [
                    "550e8400-e29b-41d4-a716-446655440000",
                    "550e8400-e29b-41d4-a716-446655440001",
                    "550e8400-e29b-41d4-a716-446655440002",
                ]
            }
        }
    )

    interest_ids: list[str] = Field(
        ..., min_length=3, max_length=10, description="兴趣标签 ID 列表（3-10个）"
    )

    @field_validator("interest_ids")
    @classmethod
    def validate_uuid_list(cls, v: list[str]) -> list[str]:
        """验证每个 ID 都是有效的 UUID 格式"""
        for id_str in v:
            if id_str is None:
                raise ValueError("标签 ID 不能为空")
            try:
                uuid_module.UUID(id_str)
            except (ValueError, TypeError) as e:
                raise ValueError(f"无效的标签 ID 格式: {id_str}") from e
        return v


class PhotoOrderRequest(BaseModel):
    """照片顺序调整请求"""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "photo_ids": [
                    "550e8400-e29b-41d4-a716-446655440000",
                    "550e8400-e29b-41d4-a716-446655440001",
                    "550e8400-e29b-41d4-a716-446655440002",
                ]
            }
        }
    )

    photo_ids: list[str] = Field(
        ..., min_length=1, max_length=6, description="照片 ID 阵列，按新顺序排列"
    )
