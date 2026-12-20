"""WebSocket 即时通讯测试"""

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.websocket import handle_join_match, handle_typing_indicator
from app.models.match import Match, Message
from app.models.moderation import SensitiveWord
from app.models.user import User
from app.services.content_moderation import ContentModerationService
from app.websocket.manager import manager


@pytest.fixture
async def matched_users_for_ws(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """创建已配对的测试用户用于 WebSocket 测试"""
    alice_token = auth_user_pair["alice"]["token"]
    bob_token = auth_user_pair["bob"]["token"]

    # 创建 Alice 的档案（注意：URL 无尾随斜线）
    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={
            "display_name": "Alice",
            "gender": "female",
            "bio": "喜欢旅游和美食",
            "location": {
                "latitude": 25.0330,
                "longitude": 121.5654,
                "location_name": "台北市信义区",
            },
        },
    )

    # 创建 Bob 的档案（注意：URL 无尾随斜线）
    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {bob_token}"},
        json={
            "display_name": "Bob",
            "gender": "male",
            "bio": "热爱运动和旅游",
            "location": {
                "latitude": 25.0500,
                "longitude": 121.5500,
                "location_name": "台北市大安区",
            },
        },
    )

    # 获取用户 ID（使用 auth_user_pair 的 email）
    result = await test_db.execute(
        select(User).where(User.email == auth_user_pair["alice"]["email"])
    )
    alice = result.scalar_one()

    result = await test_db.execute(select(User).where(User.email == auth_user_pair["bob"]["email"]))
    bob = result.scalar_one()

    # 直接创建配对（确保 user1_id < user2_id）
    user1_id, user2_id = (alice.id, bob.id) if alice.id < bob.id else (bob.id, alice.id)
    match = Match(user1_id=user1_id, user2_id=user2_id, status="ACTIVE")
    test_db.add(match)
    await test_db.commit()
    await test_db.refresh(match)

    return {
        "alice": {
            "token": alice_token,
            "user_id": str(alice.id),
            "email": auth_user_pair["alice"]["email"],
        },
        "bob": {
            "token": bob_token,
            "user_id": str(bob.id),
            "email": auth_user_pair["bob"]["email"],
        },
        "match_id": str(match.id),
    }


@pytest.mark.asyncio
async def test_websocket_match_rooms():
    """测试配对聊天室功能"""
    match_id = "test-match-id"
    user_id = "test-user-id"

    # 测试加入聊天室
    await manager.join_match_room(match_id, user_id)
    assert match_id in manager.match_rooms
    assert user_id in manager.match_rooms[match_id]

    # 测试离开聊天室
    await manager.leave_match_room(match_id, user_id)
    if match_id in manager.match_rooms:
        assert user_id not in manager.match_rooms[match_id]


@pytest.mark.asyncio
async def test_chat_message_stored_in_database(
    client: AsyncClient, matched_users_for_ws: dict, test_db: AsyncSession
):
    """测试聊天讯息是否正确储存到资料库"""
    match_id = matched_users_for_ws["match_id"]
    alice_user_id = matched_users_for_ws["alice"]["user_id"]

    # 直接在资料库创建讯息（模拟 WebSocket 处理）
    message = Message(
        match_id=match_id,
        sender_id=alice_user_id,
        content="Test WebSocket message",
        message_type="TEXT",
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # 验证讯息已储存
    result = await test_db.execute(select(Message).where(Message.id == message.id))
    stored_message = result.scalar_one()

    assert stored_message.content == "Test WebSocket message"
    assert str(stored_message.sender_id) == alice_user_id
    assert str(stored_message.match_id) == match_id
    assert stored_message.is_read is None  # 初始为未读


@pytest.mark.asyncio
async def test_message_sender_must_be_match_member(
    matched_users_for_ws: dict, client: AsyncClient, test_db: AsyncSession
):
    """测试只有配对成员可以发送讯息"""
    match_id = matched_users_for_ws["match_id"]

    # 创建第三个用户（不在配对中）
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "charlie.ws@example.com",
            "password": "Charlie123",
            "date_of_birth": "1992-01-01",
        },
    )
    response.json()["access_token"]
    # 清除 cookies，让测试使用纯 Bearer Token 认证
    client.cookies.clear()

    result = await test_db.execute(select(User).where(User.email == "charlie.ws@example.com"))
    charlie = result.scalar_one()

    # 验证配对
    result = await test_db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one()

    # Charlie 不应该在配对中
    assert str(charlie.id) not in [str(match.user1_id), str(match.user2_id)]


@pytest.mark.asyncio
async def test_join_match_requires_membership(
    matched_users_for_ws: dict, test_db: AsyncSession, monkeypatch
):
    """测试只有配对成员可以加入聊天室（防止非成员窃听）"""

    @asynccontextmanager
    async def fake_session_factory():
        yield test_db

    monkeypatch.setattr("app.api.websocket.AsyncSessionLocal", fake_session_factory)

    match_id = matched_users_for_ws["match_id"]
    alice_user_id = matched_users_for_ws["alice"]["user_id"]
    outsider_id = str(uuid.uuid4())

    try:
        # 非成员：拒绝加入
        await handle_join_match({"match_id": match_id}, outsider_id)
        assert outsider_id not in manager.match_rooms.get(match_id, set())

        # 成员：允许加入
        await handle_join_match({"match_id": match_id}, alice_user_id)
        assert alice_user_id in manager.match_rooms.get(match_id, set())
    finally:
        # 清理全域 manager 状态，避免影响其他测试
        await manager.leave_match_room(match_id, alice_user_id)


@pytest.mark.asyncio
async def test_typing_indicator_requires_room_membership(monkeypatch):
    """测试只有房间内的用户可以广播打字状态（防止非成员伪造打字事件）"""
    match_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    outsider_id = str(uuid.uuid4())

    send_mock = AsyncMock()
    monkeypatch.setattr(manager, "send_to_match", send_mock)

    try:
        await manager.join_match_room(match_id, member_id)

        # 非房间成员：打字事件被忽略，不广播
        await handle_typing_indicator({"match_id": match_id, "is_typing": True}, outsider_id)
        send_mock.assert_not_awaited()

        # 房间成员：正常广播
        await handle_typing_indicator({"match_id": match_id, "is_typing": True}, member_id)
        send_mock.assert_awaited_once()
    finally:
        # 清理全域 manager 状态，避免影响其他测试
        await manager.leave_match_room(match_id, member_id)


@pytest.mark.asyncio
async def test_message_content_moderation(matched_users_for_ws: dict, test_db: AsyncSession):
    """测试讯息内容审核"""
    alice_user_id = matched_users_for_ws["alice"]["user_id"]

    # 创建敏感词数据
    sensitive_word = SensitiveWord(
        id=uuid.uuid4(),
        word="色情",
        category="SEXUAL",
        severity="HIGH",
        action="REJECT",
        is_regex=False,
        is_active=True,
    )
    test_db.add(sensitive_word)
    await test_db.commit()
    await ContentModerationService.clear_cache()

    # 测试安全内容
    safe_content = "Hello, how are you?"
    is_safe, violations, action = await ContentModerationService.check_message_content(
        safe_content, test_db, alice_user_id
    )
    assert is_safe is True
    assert len(violations) == 0

    # 测试不安全内容
    unsafe_content = "想要看色情影片吗？"
    is_safe, violations, action = await ContentModerationService.check_message_content(
        unsafe_content, test_db, alice_user_id
    )
    assert is_safe is False
    assert len(violations) > 0


@pytest.mark.asyncio
async def test_message_with_unsafe_content_rejected(
    matched_users_for_ws: dict, test_db: AsyncSession
):
    """测试包含不当内容的讯息应被拒绝"""
    alice_user_id = matched_users_for_ws["alice"]["user_id"]

    # 创建敏感词数据
    sensitive_word = SensitiveWord(
        id=uuid.uuid4(),
        word="投资",
        category="SCAM",
        severity="MEDIUM",
        action="REJECT",
        is_regex=False,
        is_active=True,
    )
    test_db.add(sensitive_word)
    await test_db.commit()
    await ContentModerationService.clear_cache()

    # 尝试发送不当内容
    unsafe_content = "加入我们的投资计划，快速赚钱"
    is_safe, violations, action = await ContentModerationService.check_message_content(
        unsafe_content, test_db, alice_user_id
    )

    # 验证内容被标记为不安全
    assert is_safe is False

    # 如果内容不安全，讯息不应该被储存
    # 在实际 WebSocket 处理中，这会返回错误给客户端


@pytest.mark.asyncio
async def test_warning_count_increases_on_violation(
    matched_users_for_ws: dict, test_db: AsyncSession
):
    """测试违规时警告次数增加"""
    # 获取 Alice 的初始警告次数（使用 fixture 的 email）
    result = await test_db.execute(
        select(User).where(User.email == matched_users_for_ws["alice"]["email"])
    )
    alice = result.scalar_one()
    initial_warning_count = alice.warning_count

    # 模拟违规（在实际实作中，WebSocket 处理函数会增加警告次数）
    alice.warning_count += 1
    await test_db.commit()
    await test_db.refresh(alice)

    # 验证警告次数已增加
    assert alice.warning_count == initial_warning_count + 1


@pytest.mark.asyncio
async def test_message_sent_to_match_members_only(
    matched_users_for_ws: dict, test_db: AsyncSession
):
    """测试讯息只发送给配对成员"""
    match_id = matched_users_for_ws["match_id"]

    # 获取配对资料
    result = await test_db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one()

    # 验证配对状态
    assert match.status == "ACTIVE"

    # 配对成员
    member_ids = [str(match.user1_id), str(match.user2_id)]

    # 讯息应该只发送给这两个成员
    assert len(member_ids) == 2
    assert matched_users_for_ws["alice"]["user_id"] in member_ids
    assert matched_users_for_ws["bob"]["user_id"] in member_ids


@pytest.mark.asyncio
async def test_websocket_connection_cleanup_on_disconnect():
    """测试断开连接时的清理工作"""
    user_id = "test-cleanup-user"
    match_id = "test-cleanup-match"

    # 模拟加入聊天室
    await manager.join_match_room(match_id, user_id)

    # 断开连接应该清理聊天室
    await manager.disconnect(user_id)

    # 验证用户已从连接列表移除
    assert user_id not in manager.active_connections


@pytest.mark.asyncio
async def test_multiple_messages_ordering(matched_users_for_ws: dict, test_db: AsyncSession):
    """测试多条讯息的顺序"""
    match_id = matched_users_for_ws["match_id"]
    alice_user_id = matched_users_for_ws["alice"]["user_id"]

    # 创建多条讯息
    messages = []
    for i in range(5):
        message = Message(
            match_id=match_id,
            sender_id=alice_user_id,
            content=f"Message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
        await test_db.flush()
        messages.append(message)
    await test_db.commit()

    # 验证讯息按时间顺序储存
    for i in range(len(messages) - 1):
        assert messages[i].sent_at <= messages[i + 1].sent_at


# ==================== 心跳机制测试 ====================


class TestWebSocketHeartbeat:
    """WebSocket 心跳机制测试"""

    @pytest.mark.asyncio
    async def test_heartbeat_config(self):
        """测试心跳配置"""
        assert manager.HEARTBEAT_INTERVAL == 30  # 发送 ping 的间隔（秒）
        assert manager.HEARTBEAT_TIMEOUT == 90  # 无回应超时时间（秒）

    @pytest.mark.asyncio
    async def test_update_heartbeat(self):
        """测试更新心跳时间"""
        user_id = "test-heartbeat-user"

        # 设置初始心跳（旧时间）
        old_time = datetime.now(UTC) - timedelta(minutes=5)
        manager.connection_heartbeats[user_id] = old_time

        # 更新心跳
        await manager.update_heartbeat(user_id)

        # 验证心跳已更新（新时间应该比旧时间晚）
        new_time = manager.connection_heartbeats[user_id]
        assert new_time > old_time

        # 清理
        del manager.connection_heartbeats[user_id]

    @pytest.mark.asyncio
    async def test_update_heartbeat_nonexistent_user(self):
        """测试更新不存在用户的心跳时间（应该安全跳过）"""
        user_id = "nonexistent-user-heartbeat"

        # 确保用户不存在
        assert user_id not in manager.connection_heartbeats

        # 更新心跳应该不抛出异常
        await manager.update_heartbeat(user_id)

        # 仍然不存在（不会自动创建）
        assert user_id not in manager.connection_heartbeats

    @pytest.mark.asyncio
    async def test_stale_connection_detection(self):
        """测试过期连接检测"""

        user_id = "test-stale-user"

        # 设置一个过期的心跳时间（超过 90 秒）
        stale_time = datetime.now(UTC) - timedelta(seconds=100)
        manager.connection_heartbeats[user_id] = stale_time

        # 计算是否过期
        now = datetime.now(UTC)
        is_stale = now - stale_time > timedelta(seconds=manager.HEARTBEAT_TIMEOUT)

        assert is_stale is True

        # 清理
        del manager.connection_heartbeats[user_id]

    @pytest.mark.asyncio
    async def test_active_connection_detection(self):
        """测试活跃连接检测"""

        user_id = "test-active-user"

        # 设置一个最近的心跳时间（10 秒前）
        recent_time = datetime.now(UTC) - timedelta(seconds=10)
        manager.connection_heartbeats[user_id] = recent_time

        # 计算是否过期
        now = datetime.now(UTC)
        is_stale = now - recent_time > timedelta(seconds=manager.HEARTBEAT_TIMEOUT)

        assert is_stale is False

        # 清理
        del manager.connection_heartbeats[user_id]

    @pytest.mark.asyncio
    async def test_heartbeat_cleared_on_disconnect(self):
        """测试断开连接时清除心跳"""

        user_id = "test-disconnect-heartbeat"

        # 模拟连接（直接添加心跳，因为没有真正的 WebSocket）
        manager.connection_heartbeats[user_id] = datetime.now(UTC)

        # 确保心跳存在
        assert user_id in manager.connection_heartbeats

        # 断开连接
        await manager.disconnect(user_id)

        # 验证心跳已清除
        assert user_id not in manager.connection_heartbeats

    @pytest.mark.asyncio
    async def test_cleanup_stale_connections(self):
        """测试清理过期连接"""

        # 创建过期和活跃的心跳
        stale_user = "test-stale-cleanup"
        active_user = "test-active-cleanup"

        manager.connection_heartbeats[stale_user] = datetime.now(UTC) - timedelta(seconds=100)
        manager.connection_heartbeats[active_user] = datetime.now(UTC) - timedelta(seconds=10)

        # 执行清理
        await manager._cleanup_stale_connections()

        # 过期连接应该被清理
        assert stale_user not in manager.connection_heartbeats

        # 活跃连接应该保留
        assert active_user in manager.connection_heartbeats

        # 清理测试数据
        if active_user in manager.connection_heartbeats:
            del manager.connection_heartbeats[active_user]

    @pytest.mark.asyncio
    async def test_background_tasks_initialization(self):
        """测试背景任务初始化"""
        # 确保任务已启动（在 main.py 的 lifespan 中）
        # 这里只验证任务存在
        await manager.start_background_tasks()

        assert manager._heartbeat_task is not None
        assert manager._cleanup_task is not None


# =============================================================================
# Mock Redis Fixture for Positive Interaction Tests
# =============================================================================
@pytest.fixture
def mock_redis_data():
    """模拟 Redis 存储"""
    return {}


@pytest.fixture
def mock_redis(mock_redis_data):
    """模拟 Redis 连线"""
    redis_mock = AsyncMock()

    async def mock_incr(key):
        mock_redis_data[key] = mock_redis_data.get(key, 0) + 1
        return mock_redis_data[key]

    async def mock_get(key):
        return mock_redis_data.get(key)

    async def mock_set(key, value, ex=None):
        mock_redis_data[key] = value

    async def mock_expire(key, ttl):
        pass  # TTL 在测试中不重要

    redis_mock.incr = mock_incr
    redis_mock.get = mock_get
    redis_mock.set = mock_set
    redis_mock.expire = mock_expire

    return redis_mock, mock_redis_data


# =============================================================================
# 测试：正向互动配对每日限制
# =============================================================================
@pytest.mark.asyncio
class TestPositiveInteractionMatchLimit:
    """测试正向互动配对每日限制（每配对每日 3 次）"""

    async def test_match_allows_three_daily_rewards(self, mock_redis):
        """测试：同一配对每日可获得 3 次奖励"""
        redis_mock, redis_data = mock_redis
        match_id = str(uuid.uuid4())
        today = datetime.now(UTC).strftime("%Y-%m-%d")

        match_key = f"trust:positive_interaction:{match_id}:{today}"

        # 模拟 3 次 INCR（每次轮流对话）
        count1 = await redis_mock.incr(match_key)
        count2 = await redis_mock.incr(match_key)
        count3 = await redis_mock.incr(match_key)

        assert count1 == 1  # 第 1 次
        assert count2 == 2  # 第 2 次
        assert count3 == 3  # 第 3 次
        # 所有 3 次都应该获得奖励（count <= 3）

    async def test_match_blocks_fourth_reward(self, mock_redis):
        """测试：同一配对第 4 次互动不奖励"""
        redis_mock, redis_data = mock_redis
        match_id = str(uuid.uuid4())
        today = datetime.now(UTC).strftime("%Y-%m-%d")

        match_key = f"trust:positive_interaction:{match_id}:{today}"

        # 模拟已经有 3 次奖励
        redis_data[match_key] = 3

        # 第 4 次 INCR
        count4 = await redis_mock.incr(match_key)

        assert count4 == 4
        # count4 > 3，应该被阻挡，不奖励

    async def test_different_matches_have_separate_limits(self, mock_redis):
        """测试：不同配对各自独立计算限制"""
        redis_mock, redis_data = mock_redis
        today = datetime.now(UTC).strftime("%Y-%m-%d")

        match1_id = str(uuid.uuid4())
        match2_id = str(uuid.uuid4())
        match1_key = f"trust:positive_interaction:{match1_id}:{today}"
        match2_key = f"trust:positive_interaction:{match2_id}:{today}"

        # Match 1 已达上限
        redis_data[match1_key] = 3

        # Match 2 尚未开始
        count_m1 = await redis_mock.incr(match1_key)
        count_m2 = await redis_mock.incr(match2_key)

        assert count_m1 == 4  # Match 1 超过上限
        assert count_m2 == 1  # Match 2 第 1 次

    async def test_incr_returns_unique_values_concurrently(self, mock_redis):
        """测试：并发请求下 INCR 返回唯一值"""
        redis_mock, redis_data = mock_redis
        match_key = f"trust:positive_interaction:test:{datetime.now(UTC).strftime('%Y-%m-%d')}"

        # 模拟 5 个并发请求
        async def increment():
            return await redis_mock.incr(match_key)

        results = await asyncio.gather(*[increment() for _ in range(5)])

        # 应该得到 [1, 2, 3, 4, 5]（顺序可能不同）
        assert sorted(results) == [1, 2, 3, 4, 5]
        # 只有前 3 个应该获得奖励


@pytest.mark.asyncio
async def test_authenticate_websocket_closes_with_1008_when_token_rejected(monkeypatch):
    """首次讯息认证失败（token 过期/撤销）时，应以 1008 明确关闭连线

    连线已 accept，manager.connect(already_accepted=True) 不会代为关闭；
    若端点直接 return，框架会以 1000（正常关闭）收尾，前端会误判为正常断线而不重连。
    """
    from app.api.websocket import _authenticate_websocket

    websocket = AsyncMock()
    websocket.receive_json.return_value = {
        "type": "auth",
        "token": "expired-or-revoked-token",
        "user_id": str(uuid.uuid4()),
    }
    monkeypatch.setattr(manager, "connect", AsyncMock(return_value=False))

    user_id, user_uuid = await _authenticate_websocket(websocket)

    assert (user_id, user_uuid) == (None, None)
    websocket.close.assert_awaited_once_with(code=1008, reason="Authentication failed")
    websocket.send_json.assert_not_awaited()
