"""通知 API - 持久化通知管理"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import (
    NotificationListResponse,
    NotificationResponse,
    SuccessResponse,
    UnreadCountResponse,
)

router = APIRouter()


@router.get("", response_model=NotificationListResponse)
async def get_notifications(
    limit: int = Query(default=20, ge=1, le=100, description="每页数量"),
    offset: int = Query(default=0, ge=0, description="偏移量"),
    unread_only: bool = Query(default=False, description="只取未读"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """取得通知列表（分页）"""
    # 基础查询
    query = select(Notification).where(Notification.user_id == current_user.id)

    # 只取未读
    if unread_only:
        query = query.where(Notification.is_read == False)  # noqa: E712

    # 排序（最新优先）
    query = query.order_by(Notification.created_at.desc())

    # 取得总数
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # 分页
    query = query.offset(offset).limit(limit)
    result = await db.execute(query)
    notifications = result.scalars().all()

    # 取得未读数量
    unread_query = select(func.count()).where(
        Notification.user_id == current_user.id,
        Notification.is_read == False,  # noqa: E712
    )
    unread_result = await db.execute(unread_query)
    unread_count = unread_result.scalar() or 0

    return NotificationListResponse(
        notifications=[NotificationResponse.model_validate(n) for n in notifications],
        total=total,
        unread_count=unread_count,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
async def get_unread_count(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """取得未读通知数量"""
    query = select(func.count()).where(
        Notification.user_id == current_user.id,
        Notification.is_read == False,  # noqa: E712
    )
    result = await db.execute(query)
    count = result.scalar() or 0

    return UnreadCountResponse(unread_count=count)


@router.put("/{notification_id}/read", response_model=SuccessResponse)
async def mark_as_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """标记单个通知为已读"""
    # 查询通知
    result = await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == current_user.id
        )
    )
    notification = result.scalar_one_or_none()

    if not notification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知不存在")

    # 标记为已读
    notification.is_read = True
    await db.commit()

    return SuccessResponse(success=True)


@router.put("/read-all", response_model=SuccessResponse)
async def mark_all_as_read(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """标记全部通知为已读"""
    await db.execute(
        update(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read == False,  # noqa: E712
        )
        .values(is_read=True)
    )
    await db.commit()

    return SuccessResponse(success=True)


@router.put("/read-by-match/{match_id}", response_model=SuccessResponse)
async def mark_as_read_by_match(
    match_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """标记指定配对的所有讯息通知为已读"""
    await db.execute(
        update(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.type == "notification_message",
            Notification.is_read == False,  # noqa: E712
            Notification.data["match_id"].astext == str(match_id),
        )
        .values(is_read=True)
    )
    await db.commit()

    return SuccessResponse(success=True)


@router.delete("/{notification_id}", response_model=SuccessResponse)
async def delete_notification(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除单个通知"""
    # 查询通知
    result = await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == current_user.id
        )
    )
    notification = result.scalar_one_or_none()

    if not notification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知不存在")

    # 删除
    await db.delete(notification)
    await db.commit()

    return SuccessResponse(success=True)
