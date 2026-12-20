"""聊天讯息 REST API"""

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.match import Match, Message
from app.models.profile import Profile
from app.models.user import User
from app.schemas.message import (
    ChatHistoryResponse,
    ChatImageUploadResponse,
    MarkAsReadRequest,
    MatchWithLastMessageResponse,
    MessageResponse,
)
from app.services.file_storage import file_storage
from app.websocket.manager import manager

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/matches/{match_id}/messages", response_model=ChatHistoryResponse)
async def get_chat_history(
    match_id: uuid.UUID,
    before_id: uuid.UUID | None = Query(None, description="Cursor: 载入比此讯息 ID 更早的讯息"),
    limit: int = Query(50, ge=1, le=100, description="每次载入讯息数"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得配对的聊天记录 (Cursor-based pagination)

    - 初次载入：不传 before_id，取最新 N 条讯息
    - 载入更多：传入 before_id，取比该讯息更早的 N 条
    - 讯息按时间正序返回（旧的在前，新的在后）
    - 只有配对的成员可以查看
    """
    # 验证配对是否存在且用户是成员
    result = await db.execute(
        select(Match).where(
            and_(
                Match.id == match_id,
                Match.status == "ACTIVE",
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
            )
        )
    )
    match = result.scalar_one_or_none()

    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="配对不存在或您无权查看")

    # 计算总讯息数
    count_result = await db.execute(
        select(func.count(Message.id)).where(
            and_(Message.match_id == match_id, Message.deleted_at.is_(None))
        )
    )
    total = count_result.scalar()

    # 构建查询条件
    conditions = [Message.match_id == match_id, Message.deleted_at.is_(None)]

    # 如果有 cursor，添加 before 条件
    if before_id:
        # 先查询 cursor 讯息的 sent_at
        cursor_result = await db.execute(select(Message.sent_at).where(Message.id == before_id))
        cursor_sent_at = cursor_result.scalar_one_or_none()

        if cursor_sent_at:
            # 取比 cursor 更早的讯息
            # 使用 (sent_at, id) 组合条件处理相同时间的讯息
            conditions.append(
                or_(
                    Message.sent_at < cursor_sent_at,
                    and_(Message.sent_at == cursor_sent_at, Message.id < before_id),
                )
            )

    # 查询讯息：倒序取 limit+1 条（多取一条判断 has_more）
    result = await db.execute(
        select(Message)
        .where(and_(*conditions))
        .order_by(desc(Message.sent_at), desc(Message.id))
        .limit(limit + 1)
    )
    messages = result.scalars().all()

    # 判断是否有更多
    has_more = len(messages) > limit
    if has_more:
        messages = messages[:limit]  # 移除多取的一条

    # 反转为正序（旧的在前，前端期望的格式）
    messages = list(reversed(messages))

    # 计算 next_cursor（本次结果中最旧讯息的 ID，供下次查询使用）
    next_cursor = messages[0].id if messages and has_more else None

    return ChatHistoryResponse(
        messages=[MessageResponse.model_validate(msg) for msg in messages],
        has_more=has_more,
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/conversations", response_model=list[MatchWithLastMessageResponse])
async def get_conversations(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """
    取得所有对话列表

    - 显示所有活跃的配对
    - 包含最后一条讯息
    - 显示未读讯息数量
    - 按最后讯息时间排序

    优化：批次载入资料，避免 N+1 查询问题
    """
    # 查询用户的所有活跃配对
    result = await db.execute(
        select(Match)
        .where(
            and_(
                Match.status == "ACTIVE",
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
            )
        )
        .order_by(desc(Match.matched_at))
    )
    matches = result.scalars().all()

    if not matches:
        return []

    # 批次载入：收集所有需要的 ID
    match_ids = [match.id for match in matches]
    other_user_ids = [
        match.user2_id if match.user1_id == current_user.id else match.user1_id for match in matches
    ]

    # 批次查询 1：所有对方的个人资料（1 次查询取代 N 次，排除已停用/已删除帐号）
    profiles_result = await db.execute(
        select(Profile)
        .join(User, Profile.user_id == User.id)
        .options(selectinload(Profile.photos))
        .where(and_(Profile.user_id.in_(other_user_ids), User.is_active.is_(True)))
    )
    profiles_by_user_id = {p.user_id: p for p in profiles_result.scalars().all()}

    # 批次查询 2：用窗口函数取每个 match 的最后一条讯息
    row_num = (
        func.row_number()
        .over(
            partition_by=Message.match_id,
            order_by=[desc(Message.sent_at), desc(Message.id)],
        )
        .label("rn")
    )
    subq = (
        select(Message.id, row_num)
        .where(and_(Message.match_id.in_(match_ids), Message.deleted_at.is_(None)))
        .subquery()
    )
    last_msgs_result = await db.execute(
        select(Message).join(subq, Message.id == subq.c.id).where(subq.c.rn == 1)
    )
    last_messages_by_match = {msg.match_id: msg for msg in last_msgs_result.scalars().all()}

    # 批次查询 3：所有未读讯息数（1 次查询取代 N 次）
    unread_counts_result = await db.execute(
        select(Message.match_id, func.count(Message.id).label("count"))
        .where(
            and_(
                Message.match_id.in_(match_ids),
                Message.sender_id.in_(other_user_ids),
                Message.is_read.is_(None),
                Message.deleted_at.is_(None),
            )
        )
        .group_by(Message.match_id)
    )
    unread_counts_by_match = {row.match_id: row.count for row in unread_counts_result.all()}

    conversations = []

    for match in matches:
        # 确定对方用户 ID
        other_user_id = match.user2_id if match.user1_id == current_user.id else match.user1_id

        # 从批次载入的数据中获取（无 profile 表示对方帐号已停用/已删除，跳过该对话）
        other_profile = profiles_by_user_id.get(other_user_id)
        if not other_profile:
            continue

        last_message = last_messages_by_match.get(match.id)
        unread_count = unread_counts_by_match.get(match.id, 0)

        # 获取对方的头像（仅公开可见照片，排除审核驳回）
        # 缩图为正方形小图，供列表/头像显示以节省流量；无缩图时退回原图
        other_user_avatar = None
        other_user_avatar_thumb = None
        public_photos = other_profile.public_photos
        if public_photos:
            profile_photo = next((p for p in public_photos if p.is_profile_picture), None)
            avatar_photo = profile_photo or public_photos[0]
            other_user_avatar = avatar_photo.url
            other_user_avatar_thumb = avatar_photo.thumbnail_url or avatar_photo.url

        conversations.append(
            MatchWithLastMessageResponse(
                match_id=match.id,
                other_user_id=other_user_id,
                other_user_name=other_profile.display_name,
                other_user_avatar=other_user_avatar,
                other_user_avatar_thumb=other_user_avatar_thumb,
                last_message=MessageResponse.model_validate(last_message) if last_message else None,
                unread_count=unread_count,
                matched_at=match.matched_at,
            )
        )

    # 按最后讯息时间排序 (有讯息的在前)
    conversations.sort(
        key=lambda x: x.last_message.sent_at if x.last_message else x.matched_at, reverse=True
    )

    return conversations


@router.post("/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_messages_as_read(
    request: MarkAsReadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    标记讯息为已读

    - 批量标记多条讯息
    - 只能标记发送给自己的讯息
    """
    # 查询讯息并验证权限
    result = await db.execute(
        select(Message).where(
            and_(Message.id.in_(request.message_ids), Message.deleted_at.is_(None))
        )
    )
    messages = result.scalars().all()

    # 获取这些讯息所属的配对
    match_ids = list(set([msg.match_id for msg in messages]))
    matches_result = await db.execute(
        select(Match).where(
            and_(
                Match.id.in_(match_ids),
                Match.status == "ACTIVE",
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
            )
        )
    )
    user_matches = {m.id for m in matches_result.scalars().all()}

    # 更新讯息状态
    updated_count = 0

    for message in messages:
        # 验证：讯息必须属于用户的配对，且不是自己发送的，且未读
        if (  # noqa: SIM102
            message.match_id in user_matches
            and message.sender_id != current_user.id
            and not message.is_read
        ):
            message.is_read = func.now()
            updated_count += 1

    if updated_count > 0:
        await db.commit()

    return None


@router.post("/matches/{match_id}/read-all", status_code=status.HTTP_204_NO_CONTENT)
async def mark_all_messages_as_read(
    match_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    标记该对话中所有未读讯息为已读

    当用户进入聊天室时调用此 API，确保所有未读讯息（包括因分页未载入的旧讯息）
    都被正确标记为已读。

    - 只标记对方发送给自己的讯息
    - 幂等操作：重复调用不会有副作用
    """
    # 验证用户属于该配对
    match_result = await db.execute(
        select(Match).where(
            and_(
                Match.id == match_id,
                Match.status == "ACTIVE",
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
            )
        )
    )
    match = match_result.scalar_one_or_none()

    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="配对不存在或您无权操作")

    # 1. 先查询待标记的讯息（取得 id 和 sender_id，用于发送 WebSocket 通知）
    unread_result = await db.execute(
        select(Message.id, Message.sender_id).where(
            and_(
                Message.match_id == match_id,
                Message.sender_id != current_user.id,  # 对方发送的
                Message.is_read.is_(None),  # 未读
                Message.deleted_at.is_(None),  # 未删除
            )
        )
    )
    unread_messages = unread_result.all()

    # 2. 批量更新所有未读讯息
    read_time = datetime.now(UTC)
    if unread_messages:
        await db.execute(
            Message.__table__.update()
            .where(
                and_(
                    Message.match_id == match_id,
                    Message.sender_id != current_user.id,
                    Message.is_read.is_(None),
                    Message.deleted_at.is_(None),
                )
            )
            .values(is_read=read_time)
        )
        await db.commit()

        # 3. 发送 WebSocket 通知给发送者（让发送者即时看到已读状态）
        for msg_id, sender_id in unread_messages:
            await manager.send_personal_message(
                str(sender_id),
                {
                    "type": "read_receipt",
                    "message_id": str(msg_id),
                    "read_by": str(current_user.id),
                    "read_at": read_time.isoformat(),
                },
            )

        logger.info(
            f"Marked {len(unread_messages)} messages as read in match {match_id} "
            f"and sent WebSocket notifications"
        )

    return None


@router.delete("/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(
    message_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    删除讯息 (软删除)

    - 只有发送者可以删除自己的讯息
    - 使用软删除，不实际从资料库移除
    - 通过 WebSocket 即时通知配对中的另一方
    """
    # 查询讯息
    result = await db.execute(select(Message).where(Message.id == message_id))
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="讯息不存在")

    # 验证是否为发送者
    if message.sender_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="您只能删除自己的讯息")

    # 保存 match_id 用于 WebSocket 广播
    match_id = str(message.match_id)

    # 软删除 (带异常处理确保事务完整性)
    try:
        message.deleted_at = func.now()
        await db.commit()
    except Exception as e:
        await db.rollback()
        logger.error(f"Failed to delete message {message_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="讯息删除失败，请稍后再试"
        ) from None

    # 通过 WebSocket 通知配对中的另一方
    await manager.send_to_match(
        match_id,
        {
            "type": "message_deleted",
            "message_id": str(message_id),
            "match_id": match_id,
            "deleted_by": str(current_user.id),
        },
        exclude_user=str(current_user.id),  # 排除删除者本人
    )

    return None


@router.post("/matches/{match_id}/upload-image", response_model=ChatImageUploadResponse)
async def upload_chat_image(
    match_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    上传聊天图片

    - 支援 JPEG, PNG, GIF, WebP 格式
    - 最大档案大小: 5MB
    - 只有配对成员可以上传
    - 返回图片和缩图 URL
    """
    # 验证配对是否存在且用户是成员
    result = await db.execute(
        select(Match).where(
            and_(
                Match.id == match_id,
                Match.status == "ACTIVE",
                or_(Match.user1_id == current_user.id, Match.user2_id == current_user.id),
            )
        )
    )
    match = result.scalar_one_or_none()

    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="配对不存在或您无权上传")

    # 验证 MIME 类型
    content_type = file.content_type
    if content_type not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支援的图片格式，仅支援 JPEG, PNG, GIF, WebP",
        )

    # 读取档案内容（流式读取防止 DoS）
    file_content = b""
    chunk_size = 64 * 1024  # 64KB
    max_size = settings.MAX_UPLOAD_SIZE

    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        file_content += chunk
        if len(file_content) > max_size:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"档案过大，最大允许 {max_size // 1024 // 1024}MB",
            )

    if len(file_content) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="档案不能为空")

    # 储存图片
    try:
        (
            image_id,
            image_url,
            thumbnail_url,
            width,
            height,
            is_gif,
        ) = await file_storage.save_chat_image(
            match_id=str(match_id),
            user_id=str(current_user.id),
            file_content=file_content,
            filename=file.filename or "image",
            content_type=content_type,
        )
    except Exception as e:
        logger.error(f"Failed to save chat image: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="图片储存失败，请稍后再试"
        ) from None

    return ChatImageUploadResponse(
        image_id=image_id,
        image_url=image_url,
        thumbnail_url=thumbnail_url,
        width=width,
        height=height,
        is_gif=is_gif,
    )
