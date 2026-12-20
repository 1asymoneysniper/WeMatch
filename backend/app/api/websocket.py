"""WebSocket API 端点

安全性改进：使用首次讯息认证机制，Token 不再透过 Query Parameter 传递。

认证流程：
1. 客户端建立 WebSocket 连接（无需 Query Parameters）
2. 连接成功后立即发送认证讯息：{"type": "auth", "token": "...", "user_id": "..."}
3. 伺服器验证 Token 并标记连接为已认证
4. 认证成功后才允许其他操作
"""

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import and_, select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.match import Match, Message
from app.models.notification import Notification
from app.models.profile import Profile
from app.models.user import User
from app.services.content_moderation import ContentModerationService
from app.services.redis_client import redis_client
from app.services.trust_score import TrustScoreService
from app.websocket.manager import manager

logger = logging.getLogger(__name__)
router = APIRouter()


def validate_uuid(value: str, field_name: str = "ID") -> uuid.UUID | None:
    """验证字串是否为有效的 UUID 格式

    Args:
        value: 要验证的字串
        field_name: 栏位名称（用于日志记录）

    Returns:
        有效的 UUID 对象，或 None（如果无效）
    """
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError):
        logger.warning(f"Invalid {field_name} format: {value}")
        return None


# ========== handle_chat_message 辅助函数 ==========


async def _send_error(sender_id: uuid.UUID, message: str) -> None:
    """发送错误讯息给用户"""
    await manager.send_personal_message(str(sender_id), {"type": "error", "message": message})


def _validate_chat_input(data: dict, sender_id: uuid.UUID) -> tuple[bool, str | None, dict | None]:
    """验证聊天讯息输入

    Args:
        data: 讯息资料
        sender_id: 发送者 ID

    Returns:
        (is_valid, error_message, parsed_data)
        parsed_data 包含: match_id (UUID), content (str), message_type (str)
    """
    match_id_str = data.get("match_id")
    content = data.get("content", "").strip()
    message_type = data.get("message_type", "TEXT").upper()

    # 验证讯息类型
    if message_type not in ("TEXT", "IMAGE", "GIF"):
        message_type = "TEXT"

    # 验证 match_id 格式
    match_id = validate_uuid(match_id_str, "match_id")
    if not match_id or not content:
        logger.warning(f"Invalid message data from {sender_id}: {data}")
        return False, "无效的配对 ID 或讯息内容", None

    return True, None, {"match_id": match_id, "content": content, "message_type": message_type}


def _validate_image_content(content: str, sender_id: uuid.UUID) -> tuple[bool, str | None]:
    """验证图片/GIF 讯息格式

    Args:
        content: 讯息内容（应为 JSON 字串）
        sender_id: 发送者 ID

    Returns:
        (is_valid, error_message)
    """
    try:
        image_data = json.loads(content)
        if not image_data.get("image_url") or not image_data.get("thumbnail_url"):
            raise ValueError("Missing required fields")
        return True, None
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Invalid image message format from {sender_id}: {e}")
        return False, "无效的图片讯息格式"


async def _validate_text_content(
    content: str, sender_id: uuid.UUID, db
) -> tuple[bool, str | None, list | None]:
    """验证文字讯息（长度和内容审核）

    Args:
        content: 讯息内容
        sender_id: 发送者 ID
        db: 资料库 session

    Returns:
        (is_valid, error_message, violations)
    """
    # 验证讯息长度
    if len(content) > settings.MAX_MESSAGE_LENGTH:
        logger.warning(f"Message too long from {sender_id}: {len(content)} chars")
        return False, f"讯息过长，最多 {settings.MAX_MESSAGE_LENGTH} 字符", None

    # 内容审核
    is_approved, violations, _ = await ContentModerationService.check_message_content(
        content, db, sender_id
    )
    if not is_approved:
        logger.warning(f"Unsafe content detected from {sender_id}: {violations}")
        return False, "讯息包含不当内容，已被系统拒绝", violations

    return True, None, None


async def _validate_match_access(
    match_id: uuid.UUID, sender_id: uuid.UUID, db
) -> tuple[bool, str | None, Match | None]:
    """验证配对存在且发送者是成员

    Args:
        match_id: 配对 ID
        sender_id: 发送者 ID
        db: 资料库 session

    Returns:
        (is_valid, error_message, match_object)
    """
    result = await db.execute(
        select(Match).where(and_(Match.id == match_id, Match.status == "ACTIVE"))
    )
    match = result.scalar_one_or_none()

    if not match:
        logger.warning(f"Match {match_id} not found or inactive")
        return False, "配对不存在或已取消", None

    if sender_id not in [match.user1_id, match.user2_id]:
        logger.warning(f"User {sender_id} not in match {match_id}")
        return False, "您不是这个配对的成员", None

    return True, None, match


async def _record_content_violation(sender_id: uuid.UUID, db) -> None:
    """记录用户内容违规"""
    try:
        result = await db.execute(select(User).where(User.id == sender_id))
        user = result.scalar_one_or_none()
        if user:
            user.warning_count += 1
            await db.commit()
            logger.info(f"User {sender_id} warning count increased to {user.warning_count}")

            # 信任分数减分：内容违规 -3 分
            await TrustScoreService.adjust_score(db, sender_id, "content_violation")
            logger.info(f"Trust score -3 for user {sender_id} (content_violation)")
    except Exception as e:
        await db.rollback()
        logger.error(f"Failed to update warning count: {e}")


async def _check_message_rate_limit(sender_id: uuid.UUID, db) -> tuple[bool, str | None]:
    """检查低信任用户的讯息发送限制

    Args:
        sender_id: 发送者 ID
        db: 资料库 session

    Returns:
        (can_send, error_message): 是否可发送，错误讯息
    """
    try:
        # 获取用户信任分数
        result = await db.execute(select(User.trust_score).where(User.id == sender_id))
        trust_score = result.scalar_one_or_none()

        if trust_score is None:
            return True, None  # 用户不存在，跳过限制

        # 正常用户无限制
        if trust_score >= TrustScoreService.RESTRICTION_THRESHOLD:
            return True, None

        # 低信任用户检查限制
        redis = await redis_client.get_connection()
        can_send, remaining = await TrustScoreService.check_message_rate_limit(
            sender_id, trust_score, redis
        )

        if not can_send:
            return False, (
                f"讯息发送限制：您今日已达上限 ({TrustScoreService.LOW_TRUST_MESSAGE_LIMIT} 则)"
            )

        # 记录讯息发送
        await TrustScoreService.record_message_sent(sender_id, redis)
        logger.info(f"Low trust user {sender_id} sent message, remaining: {remaining - 1}")
        return True, None

    except Exception as e:
        logger.error(f"Error checking message rate limit: {e}")
        return True, None  # 出错时不阻挡发送


async def _save_and_broadcast_message(
    match: Match, sender_id: uuid.UUID, parsed: dict, db
) -> Message:
    """储存讯息到资料库并广播

    Args:
        match: 配对对象
        sender_id: 发送者 ID
        parsed: 解析后的讯息资料
        db: 资料库 session

    Returns:
        储存的 Message 对象
    """
    message = Message(
        match_id=parsed["match_id"],
        sender_id=sender_id,
        content=parsed["content"],
        message_type=parsed["message_type"],
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)

    message_payload = {
        "type": "new_message",
        "message": {
            "id": str(message.id),
            "match_id": str(message.match_id),
            "sender_id": str(message.sender_id),
            "content": message.content,
            "message_type": message.message_type,
            "sent_at": message.sent_at.isoformat(),
            "is_read": message.is_read.isoformat() if message.is_read else None,
        },
    }

    logger.info(f"Preparing to send message {message.id} to match {parsed['match_id']}")
    logger.debug(f"Message payload: {message_payload}")

    await manager.send_to_match(str(parsed["match_id"]), message_payload)
    logger.info(f"Message {message.id} sent in match {parsed['match_id']}")

    return message


async def _check_and_reward_positive_interaction(match: Match, sender_id: uuid.UUID, db) -> None:
    """检查并奖励正向互动

    当发送者与上一个发送者不同时，视为「回应」，
    双方各获得 +1 信任分数。

    限制机制：
    - 每个配对每天最多奖励三次
    - 每个用户每天最多获得 +3 分（跨配对总限制）

    Args:
        match: 配对对象
        sender_id: 当前发送者 ID
        db: 资料库 session
    """
    try:
        redis = await redis_client.get_connection()
        match_id_str = str(match.id)
        sender_id_str = str(sender_id)
        today = datetime.now(UTC).strftime("%Y-%m-%d")

        # Redis Key 定义
        last_sender_key = f"chat:last_sender:{match_id_str}"
        match_reward_key = f"trust:positive_interaction:{match_id_str}:{today}"
        sender_daily_key = f"trust:positive_daily_total:{sender_id_str}:{today}"

        # 1. 取得上一个发送者
        last_sender = await redis.get(last_sender_key)

        # 2. 更新为当前发送者
        await redis.set(last_sender_key, sender_id_str, ex=86400)

        # 3. 检查是否为回应（发送者不同）
        if last_sender is None or last_sender == sender_id_str:
            return  # 首次讯息或连续发送，不奖励

        # 4. 原子递增配对奖励计数
        match_count = await redis.incr(match_reward_key)

        # 5. 首次递增时设定 TTL（key 不存在时 INCR 会创建）
        if match_count == 1:
            await redis.expire(match_reward_key, 86400)

        # 6. 检查是否超过配对每日上限（3 次）
        if match_count > 3:
            logger.debug(
                f"Match {match_id_str} reached daily limit (3), current count: {match_count}"
            )
            return

        # 7. 奖励双方（检查每日上限）
        previous_sender_id = uuid.UUID(last_sender)
        previous_daily_key = f"trust:positive_daily_total:{last_sender}:{today}"

        # 检查并奖励被回应者（上一个发送者）
        previous_daily_count = await redis.get(previous_daily_key)
        previous_count = int(previous_daily_count) if previous_daily_count else 0
        if previous_count < 3:
            await TrustScoreService.adjust_score(
                db,
                previous_sender_id,
                "positive_interaction",
                reason=f"Received response in match {match_id_str}",
            )
            await redis.set(previous_daily_key, str(previous_count + 1), ex=86400)
            logger.debug(
                f"Positive interaction: User {last_sender} rewarded +1 "
                f"(match: {match_id_str}, match_count: {match_count}/3, daily: {previous_count + 1}/3)"
            )

        # 检查并奖励回应者（当前发送者）
        sender_daily_count = await redis.get(sender_daily_key)
        sender_count = int(sender_daily_count) if sender_daily_count else 0
        if sender_count < 3:
            await TrustScoreService.adjust_score(
                db, sender_id, "positive_interaction", reason=f"Responded in match {match_id_str}"
            )
            await redis.set(sender_daily_key, str(sender_count + 1), ex=86400)
            logger.debug(
                f"Positive interaction: User {sender_id_str} rewarded +1 "
                f"(match: {match_id_str}, match_count: {match_count}/3, daily: {sender_count + 1}/3)"
            )

    except Exception as e:
        # 不影响讯息发送
        logger.error(f"Error processing positive interaction: {e}")


async def _send_message_notification(
    match: Match, sender_id: uuid.UUID, message: Message, db
) -> None:
    """如果接收者不在聊天室，发送通知（含持久化）

    Args:
        match: 配对对象
        sender_id: 发送者 ID
        message: 讯息对象
        db: 资料库 session
    """
    receiver_id = match.user2_id if match.user1_id == sender_id else match.user1_id
    receiver_id_str = str(receiver_id)
    match_id_str = str(match.id)
    users_in_room = manager.match_rooms.get(match_id_str, [])

    if receiver_id_str in users_in_room:
        return

    # 查询发送者 Profile
    sender_profile_result = await db.execute(select(Profile).where(Profile.user_id == sender_id))
    sender_profile = sender_profile_result.scalar_one_or_none()
    sender_name = sender_profile.display_name if sender_profile else "用户"

    # 准备讯息预览
    if message.message_type == "IMAGE":
        preview = "[图片]"
    elif message.message_type == "GIF":
        preview = "[GIF]"
    else:
        preview = message.content[:50] + "..." if len(message.content) > 50 else message.content

    # 持久化通知到资料库
    notification = Notification(
        user_id=receiver_id,
        type="notification_message",
        title=f"{sender_name} 传来新讯息",
        content=preview,
        data={
            "match_id": str(match.id),
            "sender_id": str(sender_id),
            "sender_name": sender_name,
            "message_id": str(message.id),
        },
    )
    db.add(notification)
    await db.commit()
    logger.info(f"Persisted notification_message for user {receiver_id_str}")

    # 发送 WebSocket 通知（包含 notification_id 让前端可以标记已读）
    await manager.send_personal_message(
        receiver_id_str,
        {
            "type": "notification_message",
            "notification_id": str(notification.id),
            "match_id": str(match.id),
            "sender_id": str(sender_id),
            "sender_name": sender_name,
            "preview": preview,
            "timestamp": datetime.now(UTC).isoformat(),
        },
    )
    logger.info(f"Sent notification_message to user {receiver_id_str} (not in chat room)")


# ========== websocket_endpoint 辅助函数 ==========


async def _authenticate_websocket(websocket: WebSocket) -> tuple[str | None, uuid.UUID | None]:
    """处理 WebSocket 认证流程

    认证步骤：
    1. 等待认证讯息（5 秒超时）
    2. 验证讯息类型为 auth
    3. 提取并验证 token 和 user_id
    4. 通过 manager 验证 token 有效性

    Args:
        websocket: WebSocket 连接

    Returns:
        (user_id_str, user_uuid) 认证成功
        (None, None) 认证失败（连接已关闭）
    """
    # 等待首次认证讯息（5 秒超时）
    try:
        auth_data = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)
    except TimeoutError:
        await websocket.close(code=1008, reason="Authentication timeout")
        logger.warning("WebSocket authentication timeout")
        return None, None

    # 验证是否为认证讯息
    if auth_data.get("type") != "auth":
        await websocket.close(code=1008, reason="First message must be auth")
        logger.warning(f"WebSocket first message not auth: {auth_data.get('type')}")
        return None, None

    # 提取认证资讯
    token = auth_data.get("token")
    user_id_str = auth_data.get("user_id")

    if not token or not user_id_str:
        await websocket.close(code=1008, reason="Missing token or user_id")
        logger.warning("WebSocket auth missing credentials")
        return None, None

    # 验证 user_id 格式
    user_uuid = validate_uuid(user_id_str, "user_id")
    if not user_uuid:
        await websocket.close(code=1008, reason="Invalid user_id format")
        return None, None

    # 建立连接并验证 Token（连接已接受，传入 already_accepted=True）
    connected = await manager.connect(websocket, user_id_str, token, already_accepted=True)
    if not connected:
        # 连接已 accept，manager 不会代为关闭；以 1008 明确关闭让前端能辨识是认证失败
        # （而非框架预设的 1000 正常关闭），前端据此刷新 token 后重连
        await websocket.close(code=1008, reason="Authentication failed")
        return None, None

    # 发送认证成功回应
    await websocket.send_json(
        {"type": "auth_success", "message": "Authentication successful", "user_id": user_id_str}
    )
    logger.info(f"WebSocket authenticated successfully for user {user_id_str}")

    return user_id_str, user_uuid


async def _handle_pong(user_id: str, _user_uuid: uuid.UUID) -> None:
    """处理心跳回应

    Args:
        user_id: 用户 ID 字串
        _user_uuid: 用户 UUID（未使用，保持介面一致）
    """
    await manager.update_heartbeat(user_id)
    logger.debug(f"Received pong from user {user_id}")


async def _handle_chat_message_wrapper(user_id: str, user_uuid: uuid.UUID, data: dict) -> None:
    """聊天讯息处理包装器（统一介面）

    Args:
        user_id: 用户 ID 字串（未使用）
        user_uuid: 用户 UUID
        data: 讯息资料
    """
    await handle_chat_message(data, user_uuid)


async def _handle_typing_wrapper(user_id: str, _user_uuid: uuid.UUID, data: dict) -> None:
    """打字指示器处理包装器"""
    await handle_typing_indicator(data, user_id)


async def _handle_read_receipt_wrapper(user_id: str, _user_uuid: uuid.UUID, data: dict) -> None:
    """已读回条处理包装器"""
    await handle_read_receipt(data, user_id)


async def _handle_join_match_wrapper(user_id: str, _user_uuid: uuid.UUID, data: dict) -> None:
    """加入配对处理包装器"""
    await handle_join_match(data, user_id)


async def _handle_leave_match_wrapper(user_id: str, _user_uuid: uuid.UUID, data: dict) -> None:
    """离开配对处理包装器"""
    await handle_leave_match(data, user_id)


async def _handle_pong_wrapper(user_id: str, user_uuid: uuid.UUID, _data: dict) -> None:
    """心跳回应处理包装器"""
    await _handle_pong(user_id, user_uuid)


# 消息类型处理器映射（字典分发模式）
# 注意：这些包装器在档案稍后定义，但 Python 在运行时会正确解析
MESSAGE_HANDLERS: dict[str, callable] = {}


def _init_message_handlers() -> None:
    """初始化消息处理器映射（延迟初始化以避免循环引用）"""
    global MESSAGE_HANDLERS
    MESSAGE_HANDLERS = {
        "chat_message": _handle_chat_message_wrapper,
        "typing": _handle_typing_wrapper,
        "read_receipt": _handle_read_receipt_wrapper,
        "join_match": _handle_join_match_wrapper,
        "leave_match": _handle_leave_match_wrapper,
        "pong": _handle_pong_wrapper,
    }


async def _process_messages(websocket: WebSocket, user_id: str, user_uuid: uuid.UUID) -> None:
    """处理 WebSocket 讯息循环

    使用字典分发模式处理不同类型的讯息。

    Args:
        websocket: WebSocket 连接
        user_id: 用户 ID 字串
        user_uuid: 用户 UUID
    """
    # 确保处理器已初始化
    if not MESSAGE_HANDLERS:
        _init_message_handlers()

    while True:
        data = await websocket.receive_text()
        message_data = json.loads(data)
        message_type = message_data.get("type")

        handler = MESSAGE_HANDLERS.get(message_type)
        if handler:
            await handler(user_id, user_uuid, message_data)
        else:
            logger.warning(f"Unknown message type: {message_type}")


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket 连接端点（首次讯息认证机制）

    安全认证流程：
    1. 客户端建立连接（无 Query Parameters，Token 不暴露在 URL）
    2. 伺服器接受连接并等待认证讯息（5 秒超时）
    3. 客户端发送：{"type": "auth", "token": "JWT...", "user_id": "uuid"}
    4. 伺服器验证 Token 并建立连接
    5. 认证成功后才允许其他操作

    支援功能：
    - 聊天讯息发送/接收
    - 打字状态指示器
    - 讯息已读回条
    - 加入/离开配对聊天室
    - 心跳 ping/pong
    """
    # 接受连接（但尚未认证）
    await websocket.accept()

    user_id = None

    try:
        # 执行认证流程
        user_id, user_uuid = await _authenticate_websocket(websocket)
        if not user_id:
            return

        # 进入讯息处理循环
        await _process_messages(websocket, user_id, user_uuid)

    except WebSocketDisconnect:
        await manager.disconnect(user_id)
        logger.info(f"User {user_id} disconnected normally")
    except Exception as e:
        logger.error(f"WebSocket error for user {user_id}: {e}", exc_info=True)
        await manager.disconnect(user_id)


async def handle_chat_message(data: dict, sender_id: uuid.UUID):
    """处理聊天讯息 - 协调器

    Args:
        data: 讯息资料，包含 match_id 和 content
        sender_id: 发送者 ID (UUID 类型)
    """
    async with AsyncSessionLocal() as db:
        try:
            # 1. 输入验证
            is_valid, error, parsed = _validate_chat_input(data, sender_id)
            if not is_valid:
                await _send_error(sender_id, error)
                return

            # 2. 讯息限制检查（低信任用户）
            can_send, rate_error = await _check_message_rate_limit(sender_id, db)
            if not can_send:
                await _send_error(sender_id, rate_error)
                return

            # 3. 内容验证（根据类型）
            if parsed["message_type"] in ("IMAGE", "GIF"):
                is_valid, error = _validate_image_content(parsed["content"], sender_id)
                if not is_valid:
                    await _send_error(sender_id, error)
                    return
            else:
                is_valid, error, violations = await _validate_text_content(
                    parsed["content"], sender_id, db
                )
                if not is_valid:
                    if violations:
                        await _record_content_violation(sender_id, db)
                    await _send_error(sender_id, error)
                    return

            # 4. 配对验证
            is_valid, error, match = await _validate_match_access(parsed["match_id"], sender_id, db)
            if not is_valid:
                await _send_error(sender_id, error)
                return

            # 5. 存储并发送
            message = await _save_and_broadcast_message(match, sender_id, parsed, db)

            # 5.5 正向互动检查与奖励
            await _check_and_reward_positive_interaction(match, sender_id, db)

            # 6. 离线通知
            await _send_message_notification(match, sender_id, message, db)

        except Exception as e:
            logger.error(f"Error handling chat message: {e}", exc_info=True)
            await _send_error(sender_id, "讯息发送失败")


async def handle_typing_indicator(data: dict, user_id: str):
    """处理打字指示器

    Args:
        data: 包含 match_id 和 is_typing 的资料
        user_id: 正在打字的用户 ID
    """
    match_id_str = data.get("match_id")
    is_typing = data.get("is_typing", False)

    # 验证 match_id 格式
    match_id = validate_uuid(match_id_str, "match_id")
    if not match_id:
        return

    # 成员检查：发送者必须已在房间内（join_match 已做过 DB 成员验证）
    # 打字事件频率高，用 in-memory 房间成员检查取代逐事件 DB 查询
    if user_id not in manager.match_rooms.get(str(match_id), []):
        logger.warning(f"User {user_id} not in match room {match_id}, typing ignored")
        return

    # 发送打字状态给配对中的其他用户
    await manager.send_to_match(
        str(match_id),
        {"type": "typing", "user_id": user_id, "is_typing": is_typing, "match_id": str(match_id)},
        exclude_user=user_id,
    )


async def handle_read_receipt(data: dict, user_id: str):
    """处理讯息已读回条

    Args:
        data: 包含 message_id 的资料
        user_id: 读取讯息的用户 ID
    """
    async with AsyncSessionLocal() as db:
        try:
            message_id_str = data.get("message_id")

            # 验证 message_id 格式
            message_id = validate_uuid(message_id_str, "message_id")
            if not message_id:
                return

            # 查询讯息
            result = await db.execute(select(Message).where(Message.id == message_id))
            message = result.scalar_one_or_none()

            if not message:
                logger.warning(f"Message {message_id} not found")
                return

            # 只有接收者才能标记讯息为已读
            if str(message.sender_id) == user_id:
                return

            # 标记为已读（如果尚未标记）
            if not message.is_read:
                read_time = datetime.now(UTC)
                message.is_read = read_time
                await db.commit()

                # 通知发送者（只用 WebSocket，避免与 REST API 重复）
                await manager.send_personal_message(
                    str(message.sender_id),
                    {
                        "type": "read_receipt",
                        "message_id": str(message.id),
                        "read_by": user_id,
                        "read_at": read_time.isoformat(),
                    },
                )

                logger.info(f"Message {message_id} marked as read by {user_id} via WebSocket")
            else:
                logger.debug(f"Message {message_id} already marked as read, skipping")

        except Exception as e:
            logger.error(f"Error handling read receipt: {e}", exc_info=True)


async def handle_join_match(data: dict, user_id: str):
    """处理加入配对聊天室

    Args:
        data: 包含 match_id 的资料
        user_id: 要加入的用户 ID
    """
    match_id_str = data.get("match_id")

    # 验证 match_id 格式
    match_id = validate_uuid(match_id_str, "match_id")
    if not match_id:
        return

    # 验证成员资格，防止非成员取得 match_id 后加入房间窃听讯息
    user_uuid = uuid.UUID(user_id)
    async with AsyncSessionLocal() as db:
        is_valid, error, _ = await _validate_match_access(match_id, user_uuid, db)
    if not is_valid:
        await _send_error(user_uuid, error)
        return

    await manager.join_match_room(str(match_id), user_id)

    # 通知用户已加入聊天室
    await manager.send_personal_message(
        user_id, {"type": "joined_match", "match_id": str(match_id)}
    )


async def handle_leave_match(data: dict, user_id: str):
    """处理离开配对聊天室

    Args:
        data: 包含 match_id 的资料
        user_id: 要离开的用户 ID
    """
    match_id_str = data.get("match_id")

    # 验证 match_id 格式
    match_id = validate_uuid(match_id_str, "match_id")
    if not match_id:
        return

    await manager.leave_match_room(str(match_id), user_id)

    logger.info(f"User {user_id} left match {match_id}")
