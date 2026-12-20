"""个人档案相关资料模型"""

import uuid

from geoalchemy2 import Geography
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Profile(Base):
    """个人档案模型"""

    __tablename__ = "profiles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )

    # 基本资讯
    display_name = Column(String(100), nullable=False)
    gender = Column(String(20))  # male, female, non_binary, prefer_not_to_say
    bio = Column(Text)

    # 地理位置 (PostGIS)
    location = Column(Geography(geometry_type="POINT", srid=4326))
    location_name = Column(String(255))

    # 搜寻偏好
    min_age_preference = Column(Integer, default=18)
    max_age_preference = Column(Integer, default=99)
    max_distance_km = Column(Integer, default=50)
    gender_preference = Column(String(20), nullable=True)  # male, female, both, all

    # 状态
    is_complete = Column(Boolean, default=False)
    is_visible = Column(Boolean, default=True)
    last_active = Column(DateTime(timezone=True))

    # 时间戳记
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # 关联
    user = relationship("User", back_populates="profile")
    photos = relationship(
        "Photo",
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="Photo.display_order",
    )
    interests = relationship(
        "InterestTag", secondary="profile_interests", back_populates="profiles"
    )

    @property
    def public_photos(self) -> list["Photo"]:
        """公开可见的照片（排除审核驳回），依 display_order 排序

        巡逻制审核语意：PENDING 照片先上架、事后审核，REJECTED 立即下架。
        所有对其他用户输出照片的地方（探索、配对、对话头像）都必须使用此属性。
        """
        return sorted(
            (photo for photo in self.photos if photo.moderation_status != "REJECTED"),
            key=lambda photo: photo.display_order,
        )

    def reassign_primary_photo(self) -> None:
        """将主头像指到第一张未被驳回的照片；无合格照片时清除所有主头像标记"""
        for photo in self.photos:
            photo.is_profile_picture = False
        candidates = self.public_photos
        if candidates:
            candidates[0].is_profile_picture = True

    def __repr__(self):
        return f"<Profile {self.display_name}>"


def check_profile_completeness(profile: Profile) -> bool:
    """
    检查个人档案完整度

    完整的档案需要：
    - 基本资料：显示名称、性别、自我介绍
    - 至少 1 张未被驳回的照片
    - 3-10 个兴趣标签
    """
    has_basic_info = bool(profile.display_name and profile.gender and profile.bio)
    has_photos = len(profile.public_photos) >= 1
    has_interests = 3 <= len(profile.interests) <= 10

    return has_basic_info and has_photos and has_interests


class Photo(Base):
    """照片模型"""

    __tablename__ = "photos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    profile_id = Column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    url = Column(String(500), nullable=False)
    thumbnail_url = Column(String(500))
    display_order = Column(Integer, default=0)
    is_profile_picture = Column(Boolean, default=False)

    # 元资料
    file_size = Column(Integer)
    width = Column(Integer)
    height = Column(Integer)
    mime_type = Column(String(50))

    # 审核相关栏位
    moderation_status = Column(
        String(20), default="PENDING", nullable=False, index=True
    )  # PENDING, APPROVED, REJECTED
    rejection_reason = Column(Text, nullable=True)
    reviewed_by = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    # 自动审核结果（目前由人工审核流程留白，仅在管理后台照片详情回传）
    auto_moderation_score = Column(Integer, nullable=True)  # 0-100
    auto_moderation_labels = Column(Text, nullable=True)  # JSON 格式

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 关联
    profile = relationship("Profile", back_populates="photos")
    reviewer = relationship("User", foreign_keys=[reviewed_by])

    def __repr__(self):
        return f"<Photo {self.id}>"


class InterestTag(Base):
    """兴趣标签模型"""

    __tablename__ = "interest_tags"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(50), unique=True, nullable=False, index=True)
    # sports, music, food, travel, etc.
    category = Column(String(50), nullable=False, index=True)
    icon = Column(String(10))  # emoji icon
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 关联
    profiles = relationship("Profile", secondary="profile_interests", back_populates="interests")

    def __repr__(self):
        return f"<InterestTag {self.name}>"


# 多对多关联表：Profile <-> InterestTag
profile_interests = Table(
    "profile_interests",
    Base.metadata,
    Column(
        "profile_id",
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "interest_id",
        UUID(as_uuid=True),
        ForeignKey("interest_tags.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
)
