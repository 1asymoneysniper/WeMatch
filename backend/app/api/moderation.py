"""内容审核管理 API - 敏感词管理和申诉处理"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_admin_user, get_current_user
from app.models.moderation import ContentAppeal, ModerationLog, SensitiveWord
from app.models.profile import Photo, Profile
from app.models.user import User
from app.schemas.moderation import (
    ContentAppealCreate,
    ContentAppealListResponse,
    ContentAppealResponse,
    ContentAppealReview,
    ModerationLogListResponse,
    ModerationLogResponse,
    ModerationStatsResponse,
    SensitiveWordCreate,
    SensitiveWordListResponse,
    SensitiveWordResponse,
    SensitiveWordUpdate,
)
from app.services.content_moderation import ContentModerationService
from app.services.file_storage import file_storage
from app.services.photo_moderation import PhotoModerationService
from app.services.trust_score import TrustScoreService

router = APIRouter()


# ============ 敏感词管理 API（管理员专用）============


@router.get("/sensitive-words", response_model=SensitiveWordListResponse)
async def get_sensitive_words(
    category: str | None = None,
    is_active: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得敏感词列表（管理员）

    Query 参数：
    - category: 筛选分类（可选）
    - is_active: 筛选启用状态（可选）
    - page: 页码
    - page_size: 每页数量
    """
    query = select(SensitiveWord)

    # 筛选条件
    if category:
        query = query.where(SensitiveWord.category == category)
    if is_active is not None:
        query = query.where(SensitiveWord.is_active == is_active)

    # 计算总数
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # 分页查询
    query = query.order_by(desc(SensitiveWord.created_at))
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    words = result.scalars().all()

    return SensitiveWordListResponse(
        words=[SensitiveWordResponse.model_validate(word) for word in words], total=total
    )


@router.post(
    "/sensitive-words", response_model=SensitiveWordResponse, status_code=status.HTTP_201_CREATED
)
async def create_sensitive_word(
    word_data: SensitiveWordCreate,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    新增敏感词（管理员）
    """
    # 纯文字统一小写（比对时内容也转小写）；正则以 IGNORECASE 比对，不可转小写，
    # 否则 \S、\D、\W 会变成语意相反的 \s、\d、\w
    word = word_data.word if word_data.is_regex else word_data.word.lower()

    # 检查是否已存在
    result = await db.execute(select(SensitiveWord).where(SensitiveWord.word == word))
    existing_word = result.scalar_one_or_none()

    if existing_word:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"敏感词 '{word_data.word}' 已存在"
        )

    # 创建新敏感词
    new_word = SensitiveWord(
        word=word,
        category=word_data.category,
        severity=word_data.severity,
        action=word_data.action,
        is_regex=word_data.is_regex,
        description=word_data.description,
        created_by=current_admin.id,
    )

    db.add(new_word)
    await db.commit()
    await db.refresh(new_word)

    # 清除快取
    await ContentModerationService.clear_cache()

    return SensitiveWordResponse.model_validate(new_word)


@router.get("/sensitive-words/{word_id}", response_model=SensitiveWordResponse)
async def get_sensitive_word(
    word_id: uuid.UUID,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得单一敏感词详情（管理员）
    """
    result = await db.execute(select(SensitiveWord).where(SensitiveWord.id == word_id))
    word = result.scalar_one_or_none()

    if not word:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="敏感词不存在")

    return SensitiveWordResponse.model_validate(word)


@router.patch("/sensitive-words/{word_id}", response_model=SensitiveWordResponse)
async def update_sensitive_word(
    word_id: uuid.UUID,
    word_data: SensitiveWordUpdate,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    更新敏感词（管理员）
    """
    result = await db.execute(select(SensitiveWord).where(SensitiveWord.id == word_id))
    word = result.scalar_one_or_none()

    if not word:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="敏感词不存在")

    # 更新栏位
    update_data = word_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(word, field, value)

    word.updated_at = func.now()

    await db.commit()
    await db.refresh(word)

    # 清除快取
    await ContentModerationService.clear_cache()

    return SensitiveWordResponse.model_validate(word)


@router.delete("/sensitive-words/{word_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_sensitive_word(
    word_id: uuid.UUID,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    删除敏感词（管理员）

    注意：这是软删除，实际上是将 is_active 设为 False
    """
    result = await db.execute(select(SensitiveWord).where(SensitiveWord.id == word_id))
    word = result.scalar_one_or_none()

    if not word:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="敏感词不存在")

    # 软删除
    word.is_active = False
    word.updated_at = func.now()

    await db.commit()

    # 清除快取
    await ContentModerationService.clear_cache()


# ============ 内容申诉 API ============


@router.post("/appeals", response_model=ContentAppealResponse, status_code=status.HTTP_201_CREATED)
async def create_appeal(
    appeal_data: ContentAppealCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    提交内容申诉（一般用户）

    - 同一内容不可重复申诉（含已审结的，防止重复退分刷分）
    - 照片类申诉仅接受本人且目前为驳回状态的照片
    """
    # 防重复：同一用户对同一内容只能申诉一次
    existing_result = await db.execute(
        select(func.count(ContentAppeal.id)).where(
            ContentAppeal.user_id == current_user.id,
            ContentAppeal.rejected_content == appeal_data.rejected_content,
        )
    )
    if existing_result.scalar():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="此内容已提出过申诉，请至申诉纪录查看"
        )

    # 照片申诉：验证照片存在、属于本人且目前为驳回状态（还原后不可再申诉）
    if appeal_data.appeal_type == "PHOTO":
        photo_result = await db.execute(
            select(Photo)
            .join(Profile, Photo.profile_id == Profile.id)
            .where(
                Photo.url == appeal_data.rejected_content,
                Profile.user_id == current_user.id,
                Photo.moderation_status == "REJECTED",
            )
        )
        if photo_result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="只能申诉自己被驳回的照片"
            )

    # 创建申诉
    appeal = ContentAppeal(
        user_id=current_user.id,
        appeal_type=appeal_data.appeal_type,
        rejected_content=appeal_data.rejected_content,
        violations=appeal_data.violations,
        reason=appeal_data.reason,
    )

    db.add(appeal)
    await db.commit()
    await db.refresh(appeal)

    return ContentAppealResponse.model_validate(appeal)


@router.get("/appeals/my", response_model=ContentAppealListResponse)
async def get_my_appeals(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得我的申诉列表（一般用户）
    """
    # 计算总数
    count_result = await db.execute(
        select(func.count(ContentAppeal.id)).where(ContentAppeal.user_id == current_user.id)
    )
    total = count_result.scalar()

    # 分页查询
    query = (
        select(ContentAppeal)
        .where(ContentAppeal.user_id == current_user.id)
        .order_by(desc(ContentAppeal.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(query)
    appeals = result.scalars().all()

    return ContentAppealListResponse(
        appeals=[ContentAppealResponse.model_validate(appeal) for appeal in appeals], total=total
    )


@router.get("/appeals", response_model=ContentAppealListResponse)
async def get_all_appeals(
    status_filter: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得所有申诉列表（管理员）
    """
    query = select(ContentAppeal)

    # 筛选状态
    if status_filter:
        query = query.where(ContentAppeal.status == status_filter)

    # 计算总数
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # 分页查询
    query = query.order_by(desc(ContentAppeal.created_at))
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    appeals = result.scalars().all()

    return ContentAppealListResponse(
        appeals=[ContentAppealResponse.model_validate(appeal) for appeal in appeals], total=total
    )


@router.post("/appeals/{appeal_id}/review", response_model=ContentAppealResponse)
async def review_appeal(
    appeal_id: uuid.UUID,
    review_data: ContentAppealReview,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    审核申诉（管理员）
    """
    result = await db.execute(select(ContentAppeal).where(ContentAppeal.id == appeal_id))
    appeal = result.scalar_one_or_none()

    if not appeal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="申诉不存在")

    if appeal.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="此申诉已被处理")

    # 更新申诉状态
    appeal.status = review_data.status
    appeal.admin_response = review_data.admin_response
    appeal.reviewed_by = current_admin.id
    appeal.reviewed_at = func.now()
    appeal.updated_at = func.now()

    # 误判救济：申诉通过退还驳回时扣除的信任分（content_violation 的镜像）
    if review_data.status == "APPROVED":
        await TrustScoreService.adjust_score(
            db, appeal.user_id, "appeal_approved", reason=f"申诉通过: {appeal.id}"
        )

    # 照片申诉通过：还原照片重新上架（状态改 APPROVED、档案搬回、补主头像、重算完整度）
    restore_result = None
    if appeal.appeal_type == "PHOTO" and review_data.status == "APPROVED":
        restore_result = await PhotoModerationService.restore_photo_from_appeal(
            db, appeal.rejected_content, appeal.user_id
        )

    await db.commit()
    await db.refresh(appeal)

    # 隔离档案处置：申诉驳回即审结可清；照片记录已被用户删除时为孤儿档也清。
    # 还原成功时档案已搬回；归属不符时不可动他人的隔离档。
    if appeal.appeal_type == "PHOTO" and (
        review_data.status == "REJECTED"
        or restore_result == PhotoModerationService.RESTORE_NOT_FOUND
    ):
        file_storage.delete_quarantined_photo(appeal.rejected_content)

    return ContentAppealResponse.model_validate(appeal)


# ============ 审核日志 API（管理员）============


@router.get("/logs", response_model=ModerationLogListResponse)
async def get_moderation_logs(
    user_id: uuid.UUID | None = None,
    content_type: str | None = None,
    is_approved: bool | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得审核日志（管理员）
    """
    query = select(ModerationLog)

    # 筛选条件
    if user_id:
        query = query.where(ModerationLog.user_id == user_id)
    if content_type:
        query = query.where(ModerationLog.content_type == content_type)
    if is_approved is not None:
        query = query.where(ModerationLog.is_approved == is_approved)
    if start_date:
        query = query.where(ModerationLog.created_at >= start_date)
    if end_date:
        query = query.where(ModerationLog.created_at <= end_date)

    # 计算总数
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # 分页查询
    query = query.order_by(desc(ModerationLog.created_at))
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    logs = result.scalars().all()

    return ModerationLogListResponse(
        logs=[ModerationLogResponse.model_validate(log) for log in logs], total=total
    )


# ============ 审核统计 API（管理员）============


@router.get("/stats", response_model=ModerationStatsResponse)
async def get_moderation_stats(
    current_admin: User = Depends(get_current_admin_user), db: AsyncSession = Depends(get_db)
):
    """
    取得审核统计数据（管理员）
    """
    # 敏感词统计（1 次查询取代 2 次）
    words_result = await db.execute(
        select(
            func.count(SensitiveWord.id).label("total"),
            func.count(SensitiveWord.id).filter(SensitiveWord.is_active.is_(True)).label("active"),
        )
    )
    words_row = words_result.one()

    # 申诉统计（1 次查询取代 4 次）
    appeals_result = await db.execute(
        select(
            func.count(ContentAppeal.id).label("total"),
            func.count(ContentAppeal.id).filter(ContentAppeal.status == "PENDING").label("pending"),
            func.count(ContentAppeal.id)
            .filter(ContentAppeal.status == "APPROVED")
            .label("approved"),
            func.count(ContentAppeal.id)
            .filter(ContentAppeal.status == "REJECTED")
            .label("rejected"),
        )
    )
    appeals_row = appeals_result.one()

    # 违规统计（1 次查询取代 3 次）
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)
    month_start = now - timedelta(days=30)

    violations_result = await db.execute(
        select(
            func.count(ModerationLog.id)
            .filter(
                and_(ModerationLog.is_approved.is_(False), ModerationLog.created_at >= today_start)
            )
            .label("today"),
            func.count(ModerationLog.id)
            .filter(
                and_(ModerationLog.is_approved.is_(False), ModerationLog.created_at >= week_start)
            )
            .label("week"),
            func.count(ModerationLog.id)
            .filter(
                and_(ModerationLog.is_approved.is_(False), ModerationLog.created_at >= month_start)
            )
            .label("month"),
        )
    )
    violations_row = violations_result.one()

    # 最常触发的敏感词（简化版，返回空列表）
    # 实际应该分析 triggered_word_ids 栏位
    most_triggered_words = []

    return ModerationStatsResponse(
        total_sensitive_words=words_row.total,
        active_sensitive_words=words_row.active,
        total_appeals=appeals_row.total,
        pending_appeals=appeals_row.pending,
        approved_appeals=appeals_row.approved,
        rejected_appeals=appeals_row.rejected,
        total_violations_today=violations_row.today,
        total_violations_this_week=violations_row.week,
        total_violations_this_month=violations_row.month,
        most_triggered_words=most_triggered_words,
    )
