"""探索与配对 API

TODO [Redis 扩展] 效能优化时可加入 Redis 快取

目前每次请求都直接查询资料库。当用户量增加、查询效能成为瓶颈时，
可以考虑使用 Redis 快取以下资料：

1. 推荐用户快取（browse_users）：
   Redis Key 设计：
   - discovery:browse:{user_id}:{hash(偏好设定)} - 推荐用户 ID 列表 (List, TTL: 5-10 分钟)
   - 当用户更新偏好设定时，清除该用户的快取

2. 配对列表快取（get_matches）：
   Redis Key 设计：
   - discovery:matches:{user_id} - 配对摘要 JSON (String, TTL: 1-2 分钟)
   - 当有新配对、配对状态变更、新讯息时，清除相关用户的快取

3. 热门用户快取：
   Redis Key 设计：
   - discovery:popular - 热门用户 ID 列表 (Sorted Set by 活跃度分数)
   - 定期更新（每小时）

快取失效策略：
- 用户互动（like/pass/unmatch）时主动清除相关快取
- 使用较短的 TTL 确保资料新鲜度
- 可考虑使用 Redis 的 pub/sub 做跨实例快取失效通知
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import redis.asyncio as redis
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, case, delete, func, null, or_, select, union_all
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.match import BlockedUser, Like, Match, Message, Pass
from app.models.notification import Notification
from app.models.profile import Profile
from app.models.user import User
from app.schemas.discovery import (
    ExpandSuggestionsResponse,
    LikeResponse,
    MatchSummary,
    PassResponse,
    ProfileCard,
    RewindResponse,
    UnmatchResponse,
)
from app.services.matching_service import compute_common_interests, matching_service
from app.services.redis_client import redis_client
from app.services.trust_score import TrustScoreService

logger = logging.getLogger(__name__)

# 每日喜欢次数限制
FREE_DAILY_LIKE_LIMIT = 50

router = APIRouter()


async def _get_browse_profile(db: AsyncSession, user_id: uuid.UUID) -> Profile:
    """取得浏览者 profile（预先加载 interests），未建档或未设位置则 400"""
    result = await db.execute(
        select(Profile).options(selectinload(Profile.interests)).where(Profile.user_id == user_id)
    )
    my_profile = result.scalar_one_or_none()

    if not my_profile:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请先完成个人档案设定")

    if not my_profile.location:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请先设定您的位置")

    return my_profile


@router.get("/browse", response_model=list[ProfileCard])
async def browse_users(
    limit: int = Query(20, ge=1, le=50, description="返回数量"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    浏览可配对用户

    筛选条件:
    - 根据用户的偏好设定（年龄、距离、性别）
    - 排除已喜欢、已配对、已封锁的用户
    - 按配对分数排序
    """
    my_profile = await _get_browse_profile(db, current_user.id)
    return await matching_service.browse_candidates(db, current_user.id, my_profile, limit)


@router.get(
    "/expand-suggestions",
    response_model=ExpandSuggestionsResponse,
    response_model_exclude_none=True,
)
async def get_expand_suggestions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    空池时的偏好放宽建议

    试算放宽距离（×2）或年龄（±5）后能多看到几位候选人，只回传有帮助的建议。
    不会自动修改偏好，由前端让用户一键套用（PATCH /api/profile）。
    """
    my_profile = await _get_browse_profile(db, current_user.id)
    suggestions = await matching_service.expand_suggestions(db, current_user.id, my_profile)
    return ExpandSuggestionsResponse(suggestions=suggestions)


@router.get("/likes-you", response_model=list[ProfileCard])
async def get_likes_you(
    limit: int = Query(50, ge=1, le=100, description="返回数量"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """谁喜欢我 - 喜欢我但我尚未回应的用户列表

    从这里按喜欢必定触发配对（对方已喜欢我）。

    排除:
    - 我已喜欢的用户（互相喜欢时配对必已成立，涵盖已配对与曾配对）
    - 已封锁（双向）的用户
    - 24 小时内我跳过的用户（与探索列表的排除规则一致）

    不需完成个人档案即可查看；浏览者未设定位置时距离为 None。
    依对方喜欢我的时间排序（新到旧）。
    """
    # 浏览者自己的 profile（用于算共同兴趣与距离）；未建档不阻挡查看
    viewer_result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.interests))
        .where(Profile.user_id == current_user.id)
    )
    viewer_profile = viewer_result.scalar_one_or_none()
    viewer_interests = [i.name for i in viewer_profile.interests] if viewer_profile else []

    if viewer_profile is not None and viewer_profile.location is not None:
        distance_col = (
            func.ST_Distance(Profile.location, viewer_profile.location, True) / 1000
        ).label("distance_km")
    else:
        distance_col = null().label("distance_km")

    # 排除清单（与 matching_service._candidate_query 的排除语意一致）
    pass_cutoff = datetime.now(UTC) - timedelta(hours=24)
    excluded_users = union_all(
        # 我已喜欢的用户（互相喜欢必成配对，故也涵盖配对状态）
        select(Like.to_user_id.label("user_id")).where(Like.from_user_id == current_user.id),
        # 已配对的用户（防御性排除：即使 like 记录异常遗失也不泄漏）
        select(
            case((Match.user1_id == current_user.id, Match.user2_id), else_=Match.user1_id).label(
                "user_id"
            )
        ).where(
            or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
            Match.status == "ACTIVE",
        ),
        # 我封锁的用户
        select(BlockedUser.blocked_id.label("user_id")).where(
            BlockedUser.blocker_id == current_user.id
        ),
        # 封锁我的用户
        select(BlockedUser.blocker_id.label("user_id")).where(
            BlockedUser.blocked_id == current_user.id
        ),
        # 24h 内我跳过的用户
        select(Pass.to_user_id.label("user_id")).where(
            Pass.from_user_id == current_user.id,
            Pass.passed_at > pass_cutoff,
        ),
    ).subquery("excluded")

    result = await db.execute(
        select(Profile, distance_col)
        .join(Like, Like.from_user_id == Profile.user_id)
        .join(User, Profile.user_id == User.id)
        .options(
            selectinload(Profile.user),
            selectinload(Profile.photos),
            selectinload(Profile.interests),
        )
        .where(
            and_(
                Like.to_user_id == current_user.id,
                Profile.is_visible.is_(True),
                Profile.is_complete.is_(True),
                User.is_active.is_(True),
                Profile.user_id.notin_(select(excluded_users.c.user_id)),
            )
        )
        .order_by(Like.created_at.desc())
        .limit(limit)
    )

    today = datetime.today().date()
    cards = []
    for profile, distance_km in result.all():
        age = relativedelta(today, profile.user.date_of_birth).years
        interests = [interest.name for interest in profile.interests]
        cards.append(
            ProfileCard(
                user_id=profile.user_id,
                display_name=profile.display_name,
                age=age,
                gender=profile.gender,
                bio=profile.bio,
                location_name=profile.location_name,
                distance_km=round(distance_km, 1) if distance_km is not None else None,
                interests=interests,
                common_interests=compute_common_interests(viewer_interests, interests),
                photos=[photo.url for photo in profile.public_photos],
                last_active=profile.last_active,
            )
        )

    return cards


# ========== like_user 辅助函数 ==========


def _get_user_avatar(profile: Profile | None) -> str | None:
    """取得用户头像 URL（仅公开可见照片，排除审核驳回）

    Args:
        profile: 用户的 Profile 对象

    Returns:
        头像 URL，如果没有则返回 None
    """
    if not profile:
        return None
    public_photos = profile.public_photos
    if not public_photos:
        return None
    # 优先取 is_profile_picture 的照片，否则取第一张
    profile_photo = next((p for p in public_photos if p.is_profile_picture), None)
    return profile_photo.url if profile_photo else public_photos[0].url


async def _validate_like_request(
    user_id: uuid.UUID, current_user: User, db: AsyncSession
) -> tuple[bool, int, str, Profile | None]:
    """验证喜欢请求

    验证:
    - 不能喜欢自己
    - 是否已经喜欢过
    - 对方用户是否存在且可见

    Args:
        user_id: 目标用户 ID
        current_user: 当前用户
        db: 资料库 session

    Returns:
        (is_valid, status_code, error_detail, target_profile)
    """
    # 不能喜欢自己
    if user_id == current_user.id:
        return False, status.HTTP_400_BAD_REQUEST, "不能喜欢自己", None

    # 检查是否已经喜欢
    result = await db.execute(
        select(Like).where(and_(Like.from_user_id == current_user.id, Like.to_user_id == user_id))
    )
    if result.scalar_one_or_none():
        return False, status.HTTP_400_BAD_REQUEST, "已经喜欢过此用户", None

    # 检查对方用户是否存在且可见（排除已停用/已删除帐号）
    result = await db.execute(
        select(Profile)
        .join(User, Profile.user_id == User.id)
        .where(
            and_(
                Profile.user_id == user_id,
                Profile.is_visible.is_(True),
                Profile.is_complete.is_(True),
                User.is_active.is_(True),
            )
        )
    )
    target_profile = result.scalar_one_or_none()
    if not target_profile:
        return False, status.HTTP_404_NOT_FOUND, "用户不存在或不可见", None

    return True, 0, "", target_profile


async def _create_like_record(
    from_user_id: uuid.UUID, to_user_id: uuid.UUID, db: AsyncSession
) -> tuple[bool, int, str, Like | None]:
    """创建 Like 记录（含并发处理）

    Args:
        from_user_id: 发起者 ID
        to_user_id: 目标用户 ID
        db: 资料库 session

    Returns:
        (success, status_code, error_detail, like_record)
    """
    like = Like(from_user_id=from_user_id, to_user_id=to_user_id)
    db.add(like)

    try:
        await db.flush()  # 先刷新以检测唯一约束
        return True, 0, "", like
    except IntegrityError:
        # 并发情况下，另一个请求已创建了同样的喜欢记录
        await db.rollback()
        return False, status.HTTP_400_BAD_REQUEST, "已经喜欢过此用户", None


async def _check_mutual_like_and_create_match(
    current_user_id: uuid.UUID, target_user_id: uuid.UUID, db: AsyncSession
) -> tuple[bool, uuid.UUID | None, str | None]:
    """检查是否互相喜欢并创建配对

    Args:
        current_user_id: 当前用户 ID
        target_user_id: 目标用户 ID
        db: 资料库 session

    Returns:
        (is_match, match_id, error_detail)
    """
    # 检查对方是否也喜欢我（使用 SELECT FOR UPDATE 锁定，避免竞态条件）
    result = await db.execute(
        select(Like)
        .where(and_(Like.from_user_id == target_user_id, Like.to_user_id == current_user_id))
        .with_for_update()
    )
    mutual_like = result.scalar_one_or_none()

    if not mutual_like:
        return False, None, None

    # 有互相喜欢，建立配对
    # 保证 user1_id < user2_id
    user1_id = min(current_user_id, target_user_id, key=lambda x: str(x))
    user2_id = max(current_user_id, target_user_id, key=lambda x: str(x))

    # 检查是否已存在配对
    result = await db.execute(
        select(Match).where(and_(Match.user1_id == user1_id, Match.user2_id == user2_id))
    )
    existing_match = result.scalar_one_or_none()

    if existing_match:
        # 如果配对曾经取消，重新启用
        if existing_match.status == "UNMATCHED":
            existing_match.status = "ACTIVE"
            existing_match.matched_at = func.now()
            existing_match.unmatched_at = None
            existing_match.unmatched_by = None
        return True, existing_match.id, None

    # 建立新配对
    match = Match(user1_id=user1_id, user2_id=user2_id, status="ACTIVE")
    db.add(match)

    try:
        await db.flush()
        return True, match.id, None
    except IntegrityError:
        # 并发情况下，另一个请求已创建了配对
        db.expunge(match)  # 从 session 移除失败的 match 对象
        result = await db.execute(
            select(Match).where(and_(Match.user1_id == user1_id, Match.user2_id == user2_id))
        )
        existing_match = result.scalar_one_or_none()
        if existing_match:
            return True, existing_match.id, None
        # 如果还是查不到，说明有其他问题
        await db.rollback()
        return False, None, "配对创建失败"


async def _send_like_notifications(
    is_match: bool,
    match_id: uuid.UUID | None,
    current_user_id: uuid.UUID,
    target_user_id: uuid.UUID,
    db: AsyncSession,
) -> None:
    """发送喜欢/配对通知（含持久化）

    Args:
        is_match: 是否为配对
        match_id: 配对 ID（如果是配对）
        current_user_id: 当前用户 ID
        target_user_id: 目标用户 ID
        db: 资料库 session
    """
    # 在函数内部 import 避免循环依赖
    from app.websocket.manager import manager

    if is_match and match_id:
        # 【通知类型 1】新配对通知 (notification_match)
        # 查询当前用户的 Profile 资讯（用于通知内容）
        current_profile_result = await db.execute(
            select(Profile)
            .options(selectinload(Profile.photos))
            .where(Profile.user_id == current_user_id)
        )
        current_profile = current_profile_result.scalar_one_or_none()

        # 查询对方的 Profile 资讯（用 selectinload 载入 photos）
        target_profile_result = await db.execute(
            select(Profile)
            .options(selectinload(Profile.photos))
            .where(Profile.user_id == target_user_id)
        )
        target_profile = target_profile_result.scalar_one_or_none()

        current_name = current_profile.display_name if current_profile else "用户"
        target_name = target_profile.display_name if target_profile else "用户"
        current_avatar = _get_user_avatar(current_profile)
        target_avatar = _get_user_avatar(target_profile)

        # 持久化通知到资料库（给对方）
        notification_for_target = Notification(
            user_id=target_user_id,
            type="notification_match",
            title="新配对成功！",
            content=f"你和 {current_name} 配对成功了！",
            data={
                "match_id": str(match_id),
                "matched_user_id": str(current_user_id),
                "matched_user_name": current_name,
                "matched_user_avatar": current_avatar,
            },
        )
        db.add(notification_for_target)

        # 持久化通知到资料库（给当前用户）
        notification_for_current = Notification(
            user_id=current_user_id,
            type="notification_match",
            title="新配对成功！",
            content=f"你和 {target_name} 配对成功了！",
            data={
                "match_id": str(match_id),
                "matched_user_id": str(target_user_id),
                "matched_user_name": target_name,
                "matched_user_avatar": target_avatar,
            },
        )
        db.add(notification_for_current)
        await db.commit()
        logger.info(
            f"Persisted notification_match for users {target_user_id} and {current_user_id}"
        )

        # 发送 WebSocket 通知给对方（配对成功，包含 notification_id 让前端可以标记已读）
        await manager.send_personal_message(
            str(target_user_id),
            {
                "type": "notification_match",
                "notification_id": str(notification_for_target.id),
                "match_id": str(match_id),
                "matched_user_id": str(current_user_id),
                "matched_user_name": current_name,
                "matched_user_avatar": current_avatar,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )
        logger.info(f"Sent notification_match to user {target_user_id} for match {match_id}")

        # 发送 WebSocket 通知给当前用户（配对成功，包含 notification_id 让前端可以标记已读）
        await manager.send_personal_message(
            str(current_user_id),
            {
                "type": "notification_match",
                "notification_id": str(notification_for_current.id),
                "match_id": str(match_id),
                "matched_user_id": str(target_user_id),
                "matched_user_name": target_name,
                "matched_user_avatar": target_avatar,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )
        logger.info(f"Sent notification_match to user {current_user_id} for match {match_id}")
    else:
        # 【通知类型 2】有人喜欢你通知 (notification_liked)
        # 对方还没喜欢我，发送「有人喜欢你」通知给对方
        # 注意：通知本身不透露是谁喜欢，由「谁喜欢我」页揭晓

        # 持久化通知到资料库
        notification_liked = Notification(
            user_id=target_user_id,
            type="notification_liked",
            title="有人喜欢你！",
            content="有人对你心动了，快去看看是谁吧！",
            data={},
        )
        db.add(notification_liked)
        await db.commit()
        logger.info(f"Persisted notification_liked for user {target_user_id}")

        # 发送 WebSocket 通知（包含 notification_id 让前端可以标记已读）
        await manager.send_personal_message(
            str(target_user_id),
            {
                "type": "notification_liked",
                "notification_id": str(notification_liked.id),
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )
        logger.info(f"Sent notification_liked to user {target_user_id}")


async def _check_and_increment_daily_like(user_id: uuid.UUID) -> tuple[bool, int]:
    """原子性检查并增加每日喜欢计数

    使用 INCR-then-check 避免 GET+INCR 的 TOCTOU 竞态条件。

    Returns:
        (allowed, count): 是否允许喜欢，以及当前计数。
        Redis 不可用时回传 (True, -1) 放行。
    """
    try:
        conn = await redis_client.get_connection()
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        key = f"like:daily:{user_id}:{today}"
        new_count = await conn.incr(key)
        if new_count == 1:
            await conn.expire(key, 86400)
        if new_count > FREE_DAILY_LIKE_LIMIT:
            await conn.decr(key)
            return False, new_count - 1
        return True, new_count
    except (ConnectionError, redis.RedisError):
        logger.warning(f"Redis unavailable, skipping daily like limit for user {user_id}")
        return True, -1


@router.post("/like/{user_id}", response_model=LikeResponse)
async def like_user(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """喜欢用户 - 协调器

    流程：
    0. 检查每日喜欢次数限制
    1. 验证请求（不能喜欢自己、已喜欢、对方存在）
    2. 创建 Like 记录
    3. 检查互相喜欢并创建配对
    4. 提交事务
    5. 发送通知
    """
    # 0. 检查每日喜欢次数限制（原子性 INCR-then-check）
    allowed, _count = await _check_and_increment_daily_like(current_user.id)
    if not allowed:
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0, tzinfo=UTC
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "message": "今日喜欢次数已达上限",
                "daily_limit": FREE_DAILY_LIKE_LIMIT,
                "remaining": 0,
                "reset_at": tomorrow.isoformat(),
            },
        )

    # 1. 验证请求
    is_valid, status_code, error, _ = await _validate_like_request(user_id, current_user, db)
    if not is_valid:
        raise HTTPException(status_code=status_code, detail=error)

    # 2. 创建 Like 记录
    success, status_code, error, _ = await _create_like_record(current_user.id, user_id, db)
    if not success:
        raise HTTPException(status_code=status_code, detail=error)

    # 3. 检查互相喜欢并创建配对
    is_match, match_id, error = await _check_mutual_like_and_create_match(
        current_user.id, user_id, db
    )
    if error:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=error)

    # 4. 提交事务
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    # 5. 信任分数调整
    # 被喜欢者 +1 分
    await TrustScoreService.adjust_score(db, user_id, "received_like")
    logger.info(f"Trust score +1 for user {user_id} (received_like)")

    # 配对成功时：双方各 +2 分
    if is_match:
        await TrustScoreService.adjust_score(db, current_user.id, "match_created")
        await TrustScoreService.adjust_score(db, user_id, "match_created")
        logger.info(f"Trust score +2 for users {current_user.id} and {user_id} (match_created)")

    # 6. 发送通知
    await _send_like_notifications(is_match, match_id, current_user.id, user_id, db)

    return LikeResponse(liked=True, is_match=is_match, match_id=match_id)


@router.post("/pass/{user_id}", response_model=PassResponse)
async def pass_user(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    跳过用户

    记录跳过操作，24 小时内跳过的用户不会再次出现。
    24 小时后可重新配对（类似 Tinder），给用户第二次机会。
    """
    # 不能跳过自己
    if user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能跳过自己")

    # 原子 upsert：已跳过则更新时间，避免「先查再删再插」在并发双击时撞唯一约束回 500
    stmt = (
        pg_insert(Pass)
        .values(from_user_id=current_user.id, to_user_id=user_id)
        .on_conflict_do_update(constraint="unique_pass", set_={"passed_at": func.now()})
    )
    try:
        await db.execute(stmt)
        await db.commit()
    except IntegrityError:
        # 目标用户不存在（外键违反）
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在") from None

    return {"passed": True, "message": "已跳过此用户"}


@router.delete("/pass/{user_id}", response_model=RewindResponse)
async def rewind_pass(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """撤销跳过（Rewind）

    删除我对该用户的跳过记录，让对方立即重新出现在探索列表。
    只支援撤销 Pass：Like 可能已触发配对与通知（对方甚至已发讯息），
    撤销会伤及对方体验，故不提供。
    """
    result = await db.execute(
        delete(Pass).where(and_(Pass.from_user_id == current_user.id, Pass.to_user_id == user_id))
    )
    await db.commit()

    if result.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="没有可撤销的跳过记录")

    return {"rewound": True, "message": "已撤销跳过"}


@router.get("/matches", response_model=list[MatchSummary])
async def get_matches(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """
    取得我的所有配对

    返回配对列表，包含对方的基本资讯

    优化：批次载入资料，避免 N+1 查询问题
    """
    # 查询所有活跃的配对
    result = await db.execute(
        select(Match)
        .where(
            and_(
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
                Match.status == "ACTIVE",
            )
        )
        .order_by(Match.matched_at.desc())
    )
    matches = result.scalars().all()

    if not matches:
        return []

    # 浏览者自己的兴趣（用于算共同兴趣）；未建档视为无兴趣，不阻挡配对列表
    viewer_result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.interests))
        .where(Profile.user_id == current_user.id)
    )
    viewer_profile = viewer_result.scalar_one_or_none()
    viewer_interests = [i.name for i in viewer_profile.interests] if viewer_profile else []

    # 批次载入：收集所有需要的 ID
    match_ids = [match.id for match in matches]
    matched_user_ids = [
        match.user2_id if match.user1_id == current_user.id else match.user1_id for match in matches
    ]

    # 批次查询 1：所有配对用户的 profiles（1 次查询取代 N 次，排除已停用/已删除帐号）
    # 一并计算与浏览者的距离（与探索卡片同一套球面算法）；浏览者未设定位置时距离为 None
    if viewer_profile is not None and viewer_profile.location is not None:
        distance_col = (
            func.ST_Distance(Profile.location, viewer_profile.location, True) / 1000
        ).label("distance_km")
    else:
        distance_col = null().label("distance_km")
    profiles_result = await db.execute(
        select(Profile, distance_col)
        .join(User, Profile.user_id == User.id)
        .options(
            selectinload(Profile.user),
            selectinload(Profile.photos),
            selectinload(Profile.interests),
        )
        .where(and_(Profile.user_id.in_(matched_user_ids), User.is_active.is_(True)))
    )
    profiles_by_user_id = {
        profile.user_id: (profile, distance_km) for profile, distance_km in profiles_result.all()
    }

    # 批次查询 2：所有未读讯息数（1 次查询取代 N 次）
    unread_counts_result = await db.execute(
        select(Message.match_id, func.count(Message.id).label("count"))
        .where(
            and_(
                Message.match_id.in_(match_ids),
                Message.sender_id.in_(matched_user_ids),
                Message.is_read.is_(None),
                Message.deleted_at.is_(None),
            )
        )
        .group_by(Message.match_id)
    )
    unread_counts_by_match = {row.match_id: row.count for row in unread_counts_result.all()}

    # 组装回应
    today = datetime.today().date()
    match_summaries = []

    for match in matches:
        # 取得配对对象的 user_id
        matched_user_id = match.user2_id if match.user1_id == current_user.id else match.user1_id

        # 从批次载入的数据中获取
        matched_profile, distance_km = profiles_by_user_id.get(matched_user_id, (None, None))

        if not matched_profile:
            continue

        # 计算年龄
        age = relativedelta(today, matched_profile.user.date_of_birth).years

        # 取得兴趣和照片（仅公开可见照片，排除审核驳回）
        interests = [interest.name for interest in matched_profile.interests]
        photos = [photo.url for photo in matched_profile.public_photos]

        # 建立 ProfileCard
        profile_card = ProfileCard(
            user_id=matched_profile.user_id,
            display_name=matched_profile.display_name,
            age=age,
            gender=matched_profile.gender,
            bio=matched_profile.bio,
            location_name=matched_profile.location_name,
            distance_km=round(distance_km, 1) if distance_km is not None else None,
            interests=interests,
            common_interests=compute_common_interests(viewer_interests, interests),
            photos=photos,
            last_active=matched_profile.last_active,
        )

        # 从批次载入的数据中获取未读数
        unread_count = unread_counts_by_match.get(match.id, 0)

        match_summary = MatchSummary(
            match_id=match.id,
            matched_user=profile_card,
            matched_at=match.matched_at,
            unread_count=unread_count,
        )

        match_summaries.append(match_summary)

    return match_summaries


@router.delete("/unmatch/{match_id}", response_model=UnmatchResponse)
async def unmatch(
    match_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取消配对

    - 将配对状态设为 UNMATCHED
    - 记录取消者和取消时间
    """
    # 查询配对
    result = await db.execute(
        select(Match).where(
            and_(
                Match.id == match_id,
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
                Match.status == "ACTIVE",
            )
        )
    )
    match = result.scalar_one_or_none()

    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="配对不存在或已取消")

    # 更新配对状态
    match.status = "UNMATCHED"
    match.unmatched_at = func.now()
    match.unmatched_by = current_user.id

    await db.commit()

    return {"message": "已取消配对"}
