"""个人档案相关 API"""

import io
import json
import logging
import uuid
from datetime import date

import redis.asyncio as aioredis
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from geoalchemy2.functions import ST_MakePoint, ST_SetSRID
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_admin_user, get_current_user
from app.models.profile import InterestTag, Photo, Profile, check_profile_completeness
from app.models.user import User
from app.schemas.profile import (
    InterestTagCreateRequest,
    InterestTagResponse,
    PhotoOrderRequest,
    PhotoResponse,
    ProfileCreateRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    UpdateInterestsRequest,
)
from app.services.content_moderation import ContentModerationService
from app.services.file_storage import file_storage
from app.services.redis_client import INTEREST_TAGS_CACHE_KEY, get_redis

router = APIRouter()
logger = logging.getLogger(__name__)


def calculate_age(date_of_birth: date) -> int:
    """计算年龄"""
    today = date.today()
    age = relativedelta(today, date_of_birth).years
    return age


@router.post("", response_model=ProfileResponse, status_code=status.HTTP_201_CREATED)
async def create_profile(
    request: ProfileCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    建立个人档案

    - 一个用户只能有一个档案
    - 可选地理位置
    """
    # 检查是否已有档案
    result = await db.execute(select(Profile).where(Profile.user_id == current_user.id))
    existing_profile = result.scalar_one_or_none()

    if existing_profile:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="个人档案已存在")

    # 内容审核：检查个人简介
    if request.bio:
        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=db, user_id=current_user.id, bio=request.bio
        )
        if not is_approved:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "个人简介包含不当内容",
                    "violations": violations,
                    "action": action,
                },
            )

    # 建立档案
    new_profile = Profile(
        user_id=current_user.id,
        display_name=request.display_name,
        gender=request.gender.value,
        bio=request.bio,
    )

    # 设置地理位置（使用 GeoAlchemy2 函数避免 SQL 注入）
    if request.location:
        new_profile.location = ST_SetSRID(
            ST_MakePoint(request.location.longitude, request.location.latitude), 4326
        )
        new_profile.location_name = request.location.location_name

    db.add(new_profile)
    await db.commit()
    await db.refresh(new_profile)

    # 计算年龄
    age = calculate_age(current_user.date_of_birth)

    return ProfileResponse(
        id=str(new_profile.id),
        user_id=str(new_profile.user_id),
        display_name=new_profile.display_name,
        gender=new_profile.gender,
        bio=new_profile.bio,
        location_name=new_profile.location_name,
        age=age,
        min_age_preference=new_profile.min_age_preference,
        max_age_preference=new_profile.max_age_preference,
        max_distance_km=new_profile.max_distance_km,
        gender_preference=new_profile.gender_preference,
        is_complete=new_profile.is_complete,
        is_visible=new_profile.is_visible,
        photos=[],
        interests=[],
        created_at=new_profile.created_at,
        updated_at=new_profile.updated_at,
    )


@router.get("", response_model=ProfileResponse)
async def get_my_profile(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """取得自己的个人档案"""
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos), selectinload(Profile.interests))
        .where(Profile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="个人档案不存在，请先建立"
        )

    age = calculate_age(current_user.date_of_birth)
    return _build_profile_response(profile, age)


# ========== update_profile 辅助函数 ==========


async def _validate_bio_content(
    db: AsyncSession, user_id: uuid.UUID, bio: str | None
) -> tuple[bool, int, str | dict]:
    """验证个人简介内容

    Args:
        db: 资料库 session
        user_id: 用户 ID
        bio: 个人简介内容

    Returns:
        (is_valid, status_code, error_detail)
    """
    if bio is None:
        return True, 0, ""

    is_approved, violations, action = await ContentModerationService.check_profile_content(
        db=db, user_id=user_id, bio=bio
    )
    if not is_approved:
        return (
            False,
            status.HTTP_400_BAD_REQUEST,
            {"message": "个人简介包含不当内容", "violations": violations, "action": action},
        )
    return True, 0, ""


def _apply_profile_updates(profile: Profile, request: ProfileUpdateRequest) -> None:
    """套用所有栏位更新到 profile

    Args:
        profile: 个人档案对象
        request: 更新请求
    """
    if request.display_name is not None:
        profile.display_name = request.display_name
    if request.gender is not None:
        profile.gender = request.gender.value
    if request.bio is not None:
        profile.bio = request.bio
    if request.location is not None:
        profile.location = ST_SetSRID(
            ST_MakePoint(request.location.longitude, request.location.latitude), 4326
        )
        profile.location_name = request.location.location_name
    if request.min_age_preference is not None:
        profile.min_age_preference = request.min_age_preference
    if request.max_age_preference is not None:
        profile.max_age_preference = request.max_age_preference
    if request.max_distance_km is not None:
        profile.max_distance_km = request.max_distance_km
    if request.gender_preference is not None:
        profile.gender_preference = request.gender_preference.value


def _build_profile_response(profile: Profile, age: int) -> ProfileResponse:
    """构建 ProfileResponse（共用辅助函数）

    仅用于用户查看自己的档案，因此包含所有照片（含待审核与被驳回，
    用户需要看到驳回原因）。对其他用户输出照片请使用 Profile.public_photos。

    Args:
        profile: 个人档案对象（需预载入 photos 和 interests）
        age: 用户年龄

    Returns:
        ProfileResponse 对象
    """
    photos = [
        PhotoResponse(
            id=str(photo.id),
            url=photo.url,
            thumbnail_url=photo.thumbnail_url,
            display_order=photo.display_order,
            is_profile_picture=photo.is_profile_picture,
            moderation_status=photo.moderation_status,
            rejection_reason=photo.rejection_reason,
            created_at=photo.created_at,
        )
        for photo in profile.photos
    ]

    interests = [
        InterestTagResponse(id=str(tag.id), name=tag.name, category=tag.category, icon=tag.icon)
        for tag in profile.interests
    ]

    return ProfileResponse(
        id=str(profile.id),
        user_id=str(profile.user_id),
        display_name=profile.display_name,
        gender=profile.gender,
        bio=profile.bio,
        location_name=profile.location_name,
        age=age,
        min_age_preference=profile.min_age_preference,
        max_age_preference=profile.max_age_preference,
        max_distance_km=profile.max_distance_km,
        gender_preference=profile.gender_preference,
        is_complete=profile.is_complete,
        is_visible=profile.is_visible,
        photos=photos,
        interests=interests,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.patch("", response_model=ProfileResponse)
async def update_profile(
    request: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新个人档案"""
    # 1. 取得 profile
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos), selectinload(Profile.interests))
        .where(Profile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="个人档案不存在，请先建立"
        )

    # 2. 内容审核
    is_valid, status_code, error = await _validate_bio_content(db, current_user.id, request.bio)
    if not is_valid:
        raise HTTPException(status_code=status_code, detail=error)

    # 3. 套用更新
    _apply_profile_updates(profile, request)

    # 4. 检查完整度并储存
    profile.is_complete = check_profile_completeness(profile)
    await db.commit()
    await db.refresh(profile)

    # 5. 回传响应
    age = calculate_age(current_user.date_of_birth)
    return _build_profile_response(profile, age)


@router.put("/interests", response_model=ProfileResponse)
async def update_interests(
    request: UpdateInterestsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新兴趣标签（3-10个）"""
    # 取得档案
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos), selectinload(Profile.interests))
        .where(Profile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="个人档案不存在，请先建立"
        )

    # UUID 格式已在 Schema 层验证，这里直接转换
    interest_uuids = [uuid.UUID(id_str) for id_str in request.interest_ids]

    # 验证所有标签都存在
    result = await db.execute(select(InterestTag).where(InterestTag.id.in_(interest_uuids)))
    tags = result.scalars().all()

    if len(tags) != len(request.interest_ids):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="部分兴趣标签不存在")

    # 更新兴趣标签
    profile.interests = list(tags)

    # 检查档案完整度并储存
    profile.is_complete = check_profile_completeness(profile)
    await db.commit()
    await db.refresh(profile)

    # 回传响应
    age = calculate_age(current_user.date_of_birth)
    return _build_profile_response(profile, age)


# ========== upload_photo 辅助函数 ==========


def _validate_photo_content_type(content_type: str | None) -> tuple[bool, int, str]:
    """验证照片 Content-Type

    Args:
        content_type: 档案的 MIME 类型

    Returns:
        (is_valid, status_code, error_detail)
    """
    ALLOWED_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
    if content_type not in ALLOWED_TYPES:
        return (
            False,
            status.HTTP_400_BAD_REQUEST,
            "不支援的图片格式，仅支援: jpg, jpeg, png, gif, webp",
        )
    return True, 0, ""


async def _read_file_with_size_limit(
    file: UploadFile,
    max_size: int = settings.MAX_UPLOAD_SIZE,
    chunk_size: int = 64 * 1024,
) -> tuple[bool, int, str, bytes | None]:
    """流式读取档案并限制大小（防止 DoS）

    Args:
        file: 上传的档案
        max_size: 最大允许大小（bytes）
        chunk_size: 读取区块大小

    Returns:
        (is_valid, status_code, error_detail, file_content)
    """
    chunks = []
    total_size = 0

    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_size:
            return (
                False,
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"档案过大，最大允许 {max_size / 1024 / 1024:.0f}MB",
                None,
            )
        chunks.append(chunk)

    file_content = b"".join(chunks)
    if len(file_content) == 0:
        return False, status.HTTP_400_BAD_REQUEST, "档案不能为空", None

    return True, 0, "", file_content


def _validate_image_format(file_content: bytes) -> tuple[bool, int, str]:
    """验证实际图片格式（使用 PIL，防止伪造 Content-Type）

    Args:
        file_content: 档案二进制内容

    Returns:
        (is_valid, status_code, error_detail)
    """
    ALLOWED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
    try:
        img = Image.open(io.BytesIO(file_content))
        img.verify()
        if img.format not in ALLOWED_FORMATS:
            return False, status.HTTP_400_BAD_REQUEST, "无效的图片格式"
    except (OSError, Image.UnidentifiedImageError, ValueError):
        return (
            False,
            status.HTTP_400_BAD_REQUEST,
            "无效的图片档案，请上传有效的图片",
        )
    return True, 0, ""


async def _get_profile_with_photos(
    user_id: uuid.UUID, db: AsyncSession
) -> tuple[bool, int, str, Profile | None]:
    """取得用户个人档案并检查照片数量限制

    Args:
        user_id: 用户 ID
        db: 资料库 session

    Returns:
        (is_valid, status_code, error_detail, profile)
    """
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos), selectinload(Profile.interests))
        .where(Profile.user_id == user_id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        return False, status.HTTP_404_NOT_FOUND, "个人档案不存在，请先建立", None
    if len(profile.photos) >= 6:
        return False, status.HTTP_400_BAD_REQUEST, "最多只能上传 6 张照片", None
    return True, 0, "", profile


async def _save_photo_file(
    user_id: uuid.UUID,
    file_content: bytes,
    filename: str | None,
    content_type: str | None,
) -> tuple[bool, int, str, tuple | None]:
    """储存照片到本地储存

    Args:
        user_id: 用户 ID
        file_content: 档案二进制内容
        filename: 原始档名
        content_type: MIME 类型

    Returns:
        (success, status_code, error_detail, (photo_id, photo_url, thumbnail_url))
    """
    try:
        photo_id, photo_url, thumbnail_url = await file_storage.save_photo(
            user_id=str(user_id),
            file_content=file_content,
            filename=filename or "photo.jpg",
            content_type=content_type,
        )
        return True, 0, "", (photo_id, photo_url, thumbnail_url)
    except Exception as e:
        logger.error(f"Failed to save photo for user {user_id}: {e}")
        return (
            False,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "照片储存失败，请稍后再试",
            None,
        )


async def _create_photo_record(
    profile: Profile,
    photo_url: str,
    thumbnail_url: str,
    content_type: str | None,
    db: AsyncSession,
) -> tuple[bool, int, str, Photo | None]:
    """建立照片资料库记录并更新个人档案完整度

    Args:
        profile: 个人档案对象
        photo_url: 照片 URL
        thumbnail_url: 缩图 URL
        content_type: MIME 类型
        db: 资料库 session

    Returns:
        (success, status_code, error_detail, photo)
    """
    existing_count = len(profile.photos)
    new_photo = Photo(
        profile_id=profile.id,
        url=photo_url,
        thumbnail_url=thumbnail_url,
        display_order=existing_count,
        is_profile_picture=(existing_count == 0),
        mime_type=content_type,
        moderation_status="PENDING",  # 新上传的照片预设待审核
    )

    try:
        db.add(new_photo)
        await db.flush()
        await db.refresh(profile, ["photos", "interests"])
        profile.is_complete = check_profile_completeness(profile)
        await db.commit()
        await db.refresh(new_photo)
        return True, 0, "", new_photo
    except Exception as e:
        await db.rollback()
        logger.error(f"Failed to add photo for profile {profile.id}: {e}", exc_info=True)
        return (
            False,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "照片上传失败，请稍后再试",
            None,
        )


@router.post("/photos", response_model=PhotoResponse, status_code=status.HTTP_201_CREATED)
async def upload_photo(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """上传照片 - 协调器

    流程：
    1. 验证 Content-Type
    2. 流式读取并验证大小
    3. 验证图片格式（PIL）
    4. 取得个人档案并检查照片数量
    5. 储存照片档案
    6. 建立资料库记录

    安全措施：
    - 档案大小限制（5MB）
    - MIME 类型验证
    - 实际图片格式验证（使用 PIL）
    """
    # 1. 验证 Content-Type
    is_valid, status_code, error = _validate_photo_content_type(file.content_type)
    if not is_valid:
        raise HTTPException(status_code=status_code, detail=error)

    # 2. 流式读取并验证大小
    is_valid, status_code, error, file_content = await _read_file_with_size_limit(file)
    if not is_valid:
        raise HTTPException(status_code=status_code, detail=error)

    # 3. 验证图片格式（PIL）
    is_valid, status_code, error = _validate_image_format(file_content)
    if not is_valid:
        raise HTTPException(status_code=status_code, detail=error)

    # 4. 取得个人档案并检查照片数量
    is_valid, status_code, error, profile = await _get_profile_with_photos(current_user.id, db)
    if not is_valid:
        raise HTTPException(status_code=status_code, detail=error)

    # 5. 储存照片档案
    success, status_code, error, photo_data = await _save_photo_file(
        current_user.id, file_content, file.filename, file.content_type
    )
    if not success:
        raise HTTPException(status_code=status_code, detail=error)

    _, photo_url, thumbnail_url = photo_data

    # 6. 建立资料库记录
    success, status_code, error, new_photo = await _create_photo_record(
        profile, photo_url, thumbnail_url, file.content_type, db
    )
    if not success:
        raise HTTPException(status_code=status_code, detail=error)

    return PhotoResponse(
        id=str(new_photo.id),
        url=new_photo.url,
        thumbnail_url=new_photo.thumbnail_url,
        display_order=new_photo.display_order,
        is_profile_picture=new_photo.is_profile_picture,
        moderation_status=new_photo.moderation_status,
        rejection_reason=new_photo.rejection_reason,
        created_at=new_photo.created_at,
    )


@router.delete("/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_photo(
    photo_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除照片"""
    # 取得照片
    result = await db.execute(
        select(Photo).join(Profile).where(Photo.id == photo_id, Profile.user_id == current_user.id)
    )
    photo = result.scalar_one_or_none()

    if not photo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="照片不存在")

    # 取得 profile 以便检查完整度和重新排序
    profile_id = photo.profile_id
    photo_url = photo.url
    thumbnail_url = photo.thumbnail_url

    # 先删除实际档案（避免资料库提交后档案删除失败导致不一致）
    try:
        await file_storage.delete_photo(photo_url)
        if thumbnail_url:
            await file_storage.delete_photo(thumbnail_url)
    except Exception as e:
        logger.error(f"Failed to delete photo files: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="照片档案删除失败"
        ) from None

    # 档案删除成功后，再删除资料库记录
    await db.delete(photo)
    await db.commit()

    # 重新载入 profile 及其照片
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos), selectinload(Profile.interests))
        .where(Profile.id == profile_id)
    )
    profile = result.scalar_one_or_none()

    if profile:
        # 重新排序照片（让顺序连续）
        remaining_photos = sorted(profile.photos, key=lambda p: p.display_order)
        for index, photo_item in enumerate(remaining_photos):
            photo_item.display_order = index

        # 若删除后没有任何照片持有主头像标记（含删掉主头像本身，
        # 以及主头像先前被驳回递补到非首位的情况），递补第一张未被驳回的照片
        if remaining_photos and not any(p.is_profile_picture for p in remaining_photos):
            profile.reassign_primary_photo()

        # 检查档案完整度
        profile.is_complete = check_profile_completeness(profile)
        await db.commit()


@router.put("/photos/order", response_model=list[PhotoResponse])
async def reorder_photos(
    request: PhotoOrderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """调整照片顺序

    根据传入的照片 ID 阵列重新排序所有照片。
    阵列中的顺序即为新的 display_order。

    验证规则：
    - photo_ids 数量必须与用户现有照片数量一致
    - 所有 photo_ids 必须属于该用户
    """
    # 取得用户的 Profile 及其照片
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos))
        .where(Profile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="个人档案不存在")

    existing_photos = {str(photo.id): photo for photo in profile.photos}
    existing_count = len(existing_photos)

    # 验证 photo_ids 数量
    if len(request.photo_ids) != existing_count:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"照片数量不符：预期 {existing_count} 张，收到 {len(request.photo_ids)} 张",
        )

    # 验证所有 photo_ids 都属于该用户，且无重复
    seen_ids = set()
    for photo_id in request.photo_ids:
        if photo_id in seen_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=f"重复的照片 ID：{photo_id}"
            )
        seen_ids.add(photo_id)

        if photo_id not in existing_photos:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"照片 ID 不存在或不属于此用户：{photo_id}",
            )

    # 更新 display_order
    for new_order, photo_id in enumerate(request.photo_ids):
        existing_photos[photo_id].display_order = new_order

    await db.commit()

    # 返回排序后的照片列表
    sorted_photos = sorted(profile.photos, key=lambda p: p.display_order)
    return [
        PhotoResponse(
            id=str(photo.id),
            url=photo.url,
            thumbnail_url=photo.thumbnail_url,
            display_order=photo.display_order,
            is_profile_picture=photo.is_profile_picture,
            moderation_status=photo.moderation_status,
            rejection_reason=photo.rejection_reason,
            created_at=photo.created_at,
        )
        for photo in sorted_photos
    ]


@router.put("/photos/{photo_id}/primary", response_model=PhotoResponse)
async def set_profile_picture(
    photo_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """设定主头像

    将指定照片设为主头像，并自动移到第一位。
    审核驳回 (REJECTED) 的照片不可设为主头像；待审核 (PENDING) 照片
    比照公开可见规则允许设定。
    """
    # 取得用户的 Profile 及其照片
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.photos))
        .where(Profile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="个人档案不存在")

    # 找到目标照片
    target_photo = None
    for photo in profile.photos:
        if str(photo.id) == photo_id:
            target_photo = photo
            break

    if not target_photo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="照片不存在或不属于此用户"
        )

    # 检查审核状态
    if target_photo.moderation_status == "REJECTED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="审核驳回的照片不可设为主头像"
        )

    # 更新主头像标记并重新排序
    old_order = target_photo.display_order

    for photo in profile.photos:
        if str(photo.id) == photo_id:
            photo.is_profile_picture = True
            photo.display_order = 0  # 移到第一位
        else:
            photo.is_profile_picture = False
            # 原本在目标照片前面的照片，顺序 +1
            if photo.display_order < old_order:
                photo.display_order += 1

    await db.commit()
    await db.refresh(target_photo)

    return PhotoResponse(
        id=str(target_photo.id),
        url=target_photo.url,
        thumbnail_url=target_photo.thumbnail_url,
        display_order=target_photo.display_order,
        is_profile_picture=target_photo.is_profile_picture,
        moderation_status=target_photo.moderation_status,
        rejection_reason=target_photo.rejection_reason,
        created_at=target_photo.created_at,
    )


INTEREST_TAGS_CACHE_TTL = 86400  # 24 小时（Redis）
INTEREST_TAGS_BROWSER_MAX_AGE = 600  # 10 分钟（浏览器）


@router.get("/interest-tags", response_model=list[InterestTagResponse])
async def get_interest_tags(
    response: Response,
    category: str = None,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """取得所有兴趣标签"""
    response.headers["Cache-Control"] = f"public, max-age={INTEREST_TAGS_BROWSER_MAX_AGE}"

    # 尝试从 Redis 读取快取
    cache_key = f"{INTEREST_TAGS_CACHE_KEY}:{category}" if category else INTEREST_TAGS_CACHE_KEY
    try:
        cached = await redis_conn.get(cache_key)
        if cached:
            return json.loads(cached)
    except aioredis.RedisError:
        logger.warning("Redis 快取读取失败，回退到资料库查询")

    # 快取未命中，查询资料库
    query = select(InterestTag).where(InterestTag.is_active.is_(True))

    if category:
        query = query.where(InterestTag.category == category)

    result = await db.execute(query.order_by(InterestTag.category, InterestTag.name))
    tags = result.scalars().all()

    tag_dicts = [
        {"id": str(tag.id), "name": tag.name, "category": tag.category, "icon": tag.icon}
        for tag in tags
    ]

    # 写入 Redis 快取
    try:
        await redis_conn.set(cache_key, json.dumps(tag_dicts), ex=INTEREST_TAGS_CACHE_TTL)
    except aioredis.RedisError:
        logger.warning("Redis 快取写入失败")

    return tag_dicts


@router.post(
    "/interest-tags", response_model=InterestTagResponse, status_code=status.HTTP_201_CREATED
)
async def create_interest_tag(
    request: InterestTagCreateRequest,
    current_user: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis),
):
    """建立兴趣标签（仅管理员）"""
    # 检查标签是否已存在
    result = await db.execute(select(InterestTag).where(InterestTag.name == request.name))
    existing_tag = result.scalar_one_or_none()

    if existing_tag:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="标签已存在")

    # 建立标签
    new_tag = InterestTag(
        name=request.name,
        category=request.category,
        icon=request.icon,
    )

    db.add(new_tag)
    await db.commit()
    await db.refresh(new_tag)

    # 清除兴趣标签快取（全量 + 该 category）
    try:
        await redis_conn.delete(
            INTEREST_TAGS_CACHE_KEY,
            f"{INTEREST_TAGS_CACHE_KEY}:{request.category}",
        )
    except aioredis.RedisError:
        logger.warning("清除兴趣标签快取失败")

    return InterestTagResponse(
        id=str(new_tag.id), name=new_tag.name, category=new_tag.category, icon=new_tag.icon
    )
