"""聊天讯息 REST API 测试"""

import uuid
from datetime import UTC
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import Match, Message
from app.models.user import User


@pytest.fixture
async def matched_users(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """创建已配对的测试用户"""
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
        "alice": {"token": alice_token, "user_id": str(alice.id)},
        "bob": {"token": bob_token, "user_id": str(bob.id)},
        "match_id": str(match.id),
    }


@pytest.mark.asyncio
async def test_get_chat_history_empty(client: AsyncClient, matched_users: dict):
    """测试取得空的聊天记录"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]

    response = await client.get(
        f"/api/messages/matches/{match_id}/messages",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["messages"] == []
    assert data["total"] == 0
    assert data["has_more"] is False
    assert data["next_cursor"] is None


@pytest.mark.asyncio
async def test_get_chat_history_with_messages(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试取得有讯息的聊天记录"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # 直接在资料库创建讯息
    for i in range(5):
        message = Message(
            match_id=match_id,
            sender_id=alice_user_id,
            content=f"Test message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
    await test_db.commit()

    # 取得聊天记录
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 5
    assert data["total"] == 5
    assert data["has_more"] is False
    assert data["next_cursor"] is None


@pytest.mark.asyncio
async def test_get_chat_history_cursor_pagination(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试 cursor-based 聊天记录分页"""
    from datetime import datetime, timedelta

    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # 创建 15 条讯息（确保有时间间隔以便排序）
    base_time = datetime.now()
    for i in range(15):
        message = Message(
            match_id=match_id,
            sender_id=alice_user_id,
            content=f"Test message {i + 1}",
            message_type="TEXT",
        )
        # 手动设置 sent_at 确保顺序
        message.sent_at = base_time + timedelta(seconds=i)
        test_db.add(message)
        await test_db.flush()
    await test_db.commit()

    # 初次载入（不传 before_id）- 取最新 10 条
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages?limit=10",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 10
    assert data["total"] == 15
    assert data["has_more"] is True
    assert data["next_cursor"] is not None

    # 验证讯息顺序（旧的在前）- 最新 10 条是 message 6-15
    assert data["messages"][0]["content"] == "Test message 6"
    assert data["messages"][-1]["content"] == "Test message 15"

    # 载入更多（使用 cursor）- 应该取到剩余 5 条
    next_cursor = data["next_cursor"]
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages?before_id={next_cursor}&limit=10",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 5
    assert data["has_more"] is False
    assert data["next_cursor"] is None

    # 验证讯息顺序
    assert data["messages"][0]["content"] == "Test message 1"
    assert data["messages"][-1]["content"] == "Test message 5"


@pytest.mark.asyncio
async def test_get_chat_history_invalid_cursor(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试无效 cursor 的情况"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # 创建一些讯息
    for i in range(5):
        message = Message(
            match_id=match_id,
            sender_id=alice_user_id,
            content=f"Test message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
    await test_db.commit()

    # 使用不存在的 cursor
    fake_cursor = "00000000-0000-0000-0000-000000000000"
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages?before_id={fake_cursor}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    # 应该返回最新讯息（cursor 不存在时忽略条件）
    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 5


@pytest.mark.asyncio
async def test_get_chat_history_boundary(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试边界条件：讯息数量刚好等于 limit"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # 创建刚好 10 条讯息
    for i in range(10):
        message = Message(
            match_id=match_id,
            sender_id=alice_user_id,
            content=f"Test message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
    await test_db.commit()

    # 请求 limit=10
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages?limit=10",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 10
    assert data["has_more"] is False
    assert data["next_cursor"] is None


@pytest.mark.asyncio
async def test_get_chat_history_unauthorized(client: AsyncClient, matched_users: dict):
    """测试未授权用户无法查看聊天记录"""
    # 创建第三个用户
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "charlie@example.com",
            "password": "Charlie123",
            "date_of_birth": "1992-01-01",
        },
    )
    charlie_token = response.json()["access_token"]
    # 清除 cookies，让测试使用纯 Bearer Token 认证
    client.cookies.clear()

    match_id = matched_users["match_id"]

    # Charlie 尝试查看 Alice 和 Bob 的聊天记录
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages",
        headers={"Authorization": f"Bearer {charlie_token}"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "配对不存在或您无权查看"


@pytest.mark.asyncio
async def test_get_conversations_empty(client: AsyncClient, matched_users: dict):
    """测试取得空的对话列表"""
    alice_token = matched_users["alice"]["token"]

    response = await client.get(
        "/api/messages/conversations", headers={"Authorization": f"Bearer {alice_token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    # 应该有一个配对但没有讯息
    assert len(data) >= 1


@pytest.mark.asyncio
async def test_get_conversations_with_messages(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试取得有讯息的对话列表"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送讯息给 Alice
    message = Message(
        match_id=match_id, sender_id=bob_user_id, content="Hello Alice!", message_type="TEXT"
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # Alice 查看对话列表
    response = await client.get(
        "/api/messages/conversations", headers={"Authorization": f"Bearer {alice_token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1

    # 检查第一个对话
    conversation = data[0]
    assert "match_id" in conversation
    assert "other_user_id" in conversation
    assert "other_user_name" in conversation
    assert "last_message" in conversation
    # ✅ 检查 last_message 是否为 None 再访问
    assert conversation["last_message"] is not None, "last_message 应该不为 None"
    assert conversation["last_message"]["content"] == "Hello Alice!"
    assert "unread_count" in conversation


@pytest.mark.asyncio
async def test_get_conversations_unread_count(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试对话列表的未读讯息计数"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送 3 条讯息给 Alice
    for i in range(3):
        message = Message(
            match_id=match_id,
            sender_id=bob_user_id,
            content=f"Message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
    await test_db.commit()

    # Alice 查看对话列表
    response = await client.get(
        "/api/messages/conversations", headers={"Authorization": f"Bearer {alice_token}"}
    )

    assert response.status_code == 200
    data = response.json()
    conversation = data[0]
    assert conversation["unread_count"] == 3


@pytest.mark.asyncio
async def test_mark_messages_as_read(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试标记讯息为已读"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送讯息给 Alice
    message = Message(
        match_id=match_id, sender_id=bob_user_id, content="Hello Alice!", message_type="TEXT"
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # 确认讯息未读
    assert message.is_read is None

    # Alice 标记讯息为已读
    response = await client.post(
        "/api/messages/read",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"message_ids": [str(message.id)]},
    )

    assert response.status_code == 204

    # 验证讯息已标记为已读
    await test_db.refresh(message)
    assert message.is_read is not None


@pytest.mark.asyncio
async def test_mark_multiple_messages_as_read(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试批量标记讯息为已读"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送多条讯息
    message_ids = []
    for i in range(3):
        message = Message(
            match_id=match_id,
            sender_id=bob_user_id,
            content=f"Message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
        await test_db.flush()
        message_ids.append(str(message.id))
    await test_db.commit()

    # Alice 批量标记为已读
    response = await client.post(
        "/api/messages/read",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"message_ids": message_ids},
    )

    assert response.status_code == 204


@pytest.mark.asyncio
async def test_cannot_mark_own_messages_as_read(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试无法标记自己的讯息为已读"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # Alice 发送讯息
    message = Message(
        match_id=match_id, sender_id=alice_user_id, content="My message", message_type="TEXT"
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # Alice 尝试标记自己的讯息为已读
    response = await client.post(
        "/api/messages/read",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"message_ids": [str(message.id)]},
    )

    # 应该成功但不更新（因为是自己的讯息）
    assert response.status_code == 204

    # 验证讯息仍未读
    await test_db.refresh(message)
    assert message.is_read is None


@pytest.mark.asyncio
async def test_delete_message_success(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试成功删除讯息"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # Alice 发送讯息
    message = Message(
        match_id=match_id, sender_id=alice_user_id, content="Test message", message_type="TEXT"
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # Alice 删除讯息
    response = await client.delete(
        f"/api/messages/{message.id}", headers={"Authorization": f"Bearer {alice_token}"}
    )

    assert response.status_code == 204

    # 验证讯息已软删除
    await test_db.refresh(message)
    assert message.deleted_at is not None


@pytest.mark.asyncio
async def test_delete_message_not_owner(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试无法删除他人的讯息"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送讯息
    message = Message(
        match_id=match_id, sender_id=bob_user_id, content="Bob's message", message_type="TEXT"
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # Alice 尝试删除 Bob 的讯息
    response = await client.delete(
        f"/api/messages/{message.id}", headers={"Authorization": f"Bearer {alice_token}"}
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "您只能删除自己的讯息"


@pytest.mark.asyncio
async def test_delete_nonexistent_message(client: AsyncClient, matched_users: dict):
    """测试删除不存在的讯息"""
    alice_token = matched_users["alice"]["token"]
    fake_message_id = "00000000-0000-0000-0000-000000000000"

    response = await client.delete(
        f"/api/messages/{fake_message_id}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "讯息不存在"


@pytest.mark.asyncio
async def test_deleted_messages_not_in_history(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试已删除的讯息不出现在聊天记录中"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # 创建两条讯息
    message1 = Message(
        match_id=match_id, sender_id=alice_user_id, content="Message 1", message_type="TEXT"
    )
    message2 = Message(
        match_id=match_id, sender_id=alice_user_id, content="Message 2", message_type="TEXT"
    )
    test_db.add(message1)
    test_db.add(message2)
    await test_db.commit()
    await test_db.refresh(message1)

    # 删除第一条讯息
    await client.delete(
        f"/api/messages/{message1.id}", headers={"Authorization": f"Bearer {alice_token}"}
    )

    # 查看聊天记录
    response = await client.get(
        f"/api/messages/matches/{match_id}/messages",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["messages"]) == 1  # 只应该看到一条讯息
    assert data["messages"][0]["content"] == "Message 2"


@pytest.mark.asyncio
async def test_delete_message_websocket_broadcast(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试删除讯息时 WebSocket 广播通知"""

    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]

    # Alice 发送讯息
    message = Message(
        match_id=match_id,
        sender_id=alice_user_id,
        content="Test message to delete",
        message_type="TEXT",
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)
    message_id = str(message.id)

    # Mock WebSocket manager 的 send_to_match 方法
    with patch("app.websocket.manager.manager.send_to_match", new_callable=AsyncMock) as mock_send:
        # Alice 删除讯息
        response = await client.delete(
            f"/api/messages/{message_id}",
            headers={"Authorization": f"Bearer {alice_token}"},
        )

        assert response.status_code == 204

        # 验证 WebSocket 广播被调用
        mock_send.assert_called_once()

        # 验证广播的参数
        call_args = mock_send.call_args
        assert call_args[0][0] == match_id  # match_id

        broadcast_data = call_args[0][1]  # 广播的数据
        assert broadcast_data["type"] == "message_deleted"
        assert broadcast_data["message_id"] == message_id
        assert broadcast_data["match_id"] == match_id
        assert broadcast_data["deleted_by"] == alice_user_id

        # 验证排除了删除者
        assert call_args[1]["exclude_user"] == alice_user_id


@pytest.mark.asyncio
async def test_delete_message_websocket_event_format(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试删除讯息 WebSocket 事件格式正确性"""

    match_id = matched_users["match_id"]
    bob_token = matched_users["bob"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送讯息
    message = Message(
        match_id=match_id, sender_id=bob_user_id, content="Bob's test message", message_type="TEXT"
    )
    test_db.add(message)
    await test_db.commit()
    await test_db.refresh(message)

    # Mock WebSocket manager
    with patch("app.websocket.manager.manager.send_to_match", new_callable=AsyncMock) as mock_send:
        # Bob 删除讯息
        await client.delete(
            f"/api/messages/{message.id}", headers={"Authorization": f"Bearer {bob_token}"}
        )

        # 获取广播的事件数据
        broadcast_data = mock_send.call_args[0][1]

        # 验证事件包含所有必要栏位
        required_fields = ["type", "message_id", "match_id", "deleted_by"]
        for field in required_fields:
            assert field in broadcast_data, f"Missing required field: {field}"

        # 验证事件类型
        assert broadcast_data["type"] == "message_deleted"

        # 验证 UUID 格式
        assert uuid.UUID(broadcast_data["message_id"])
        assert uuid.UUID(broadcast_data["match_id"])
        assert uuid.UUID(broadcast_data["deleted_by"])


# ==================== 标记所有讯息为已读 API 测试 ====================


@pytest.mark.asyncio
async def test_mark_all_messages_as_read_success(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试成功标记所有未读讯息为已读"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送 5 条讯息给 Alice
    for i in range(5):
        message = Message(
            match_id=match_id,
            sender_id=bob_user_id,
            content=f"Message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
    await test_db.commit()

    # 确认有 5 条未读讯息
    result = await test_db.execute(
        select(Message).where(Message.match_id == match_id, Message.is_read.is_(None))
    )
    unread_before = len(result.scalars().all())
    assert unread_before == 5

    # Alice 调用 read-all API
    response = await client.post(
        f"/api/messages/matches/{match_id}/read-all",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 204

    # 验证所有讯息已标记为已读
    result = await test_db.execute(
        select(Message).where(Message.match_id == match_id, Message.is_read.is_(None))
    )
    unread_after = len(result.scalars().all())
    assert unread_after == 0


@pytest.mark.asyncio
async def test_mark_all_messages_as_read_unauthorized(client: AsyncClient, matched_users: dict):
    """测试未授权用户无法标记讯息"""
    # 创建第三个用户
    response = await client.post(
        "/api/auth/register",
        json={"email": "eve@example.com", "password": "Eve12345", "date_of_birth": "1993-01-01"},
    )
    eve_token = response.json()["access_token"]
    client.cookies.clear()

    match_id = matched_users["match_id"]

    # Eve 尝试标记 Alice 和 Bob 的对话
    response = await client.post(
        f"/api/messages/matches/{match_id}/read-all",
        headers={"Authorization": f"Bearer {eve_token}"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "配对不存在或您无权操作"


@pytest.mark.asyncio
async def test_mark_all_messages_as_read_no_unread(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试没有未读讯息时也能正常调用（幂等）"""
    from datetime import datetime

    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送已读讯息
    message = Message(
        match_id=match_id,
        sender_id=bob_user_id,
        content="Already read message",
        message_type="TEXT",
        is_read=datetime.now(UTC),  # 已读
    )
    test_db.add(message)
    await test_db.commit()

    # Alice 调用 read-all API（应该成功但不做任何更新）
    response = await client.post(
        f"/api/messages/matches/{match_id}/read-all",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 204


@pytest.mark.asyncio
async def test_mark_all_only_marks_others_messages(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试只标记对方的讯息，不标记自己的讯息"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Alice 发送讯息
    alice_msg = Message(
        match_id=match_id, sender_id=alice_user_id, content="Alice's message", message_type="TEXT"
    )
    # Bob 发送讯息
    bob_msg = Message(
        match_id=match_id, sender_id=bob_user_id, content="Bob's message", message_type="TEXT"
    )
    test_db.add(alice_msg)
    test_db.add(bob_msg)
    await test_db.commit()
    await test_db.refresh(alice_msg)
    await test_db.refresh(bob_msg)

    # Alice 调用 read-all API
    response = await client.post(
        f"/api/messages/matches/{match_id}/read-all",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert response.status_code == 204

    # 验证：Bob 的讯息已读，Alice 的讯息仍未读
    await test_db.refresh(alice_msg)
    await test_db.refresh(bob_msg)

    assert alice_msg.is_read is None  # Alice 自己的讯息不应被标记
    assert bob_msg.is_read is not None  # Bob 的讯息应被标记为已读


@pytest.mark.asyncio
async def test_mark_all_clears_unread_count(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试标记后 unread_count 归零"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送 3 条讯息
    for i in range(3):
        message = Message(
            match_id=match_id,
            sender_id=bob_user_id,
            content=f"Message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
    await test_db.commit()

    # 确认 unread_count = 3
    response = await client.get(
        "/api/messages/conversations", headers={"Authorization": f"Bearer {alice_token}"}
    )
    assert response.status_code == 200
    conversations = response.json()
    conv = next((c for c in conversations if c["match_id"] == match_id), None)
    assert conv is not None
    assert conv["unread_count"] == 3

    # Alice 调用 read-all API
    await client.post(
        f"/api/messages/matches/{match_id}/read-all",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    # 确认 unread_count = 0
    response = await client.get(
        "/api/messages/conversations", headers={"Authorization": f"Bearer {alice_token}"}
    )
    conversations = response.json()
    conv = next((c for c in conversations if c["match_id"] == match_id), None)
    assert conv["unread_count"] == 0


@pytest.mark.asyncio
async def test_mark_all_messages_sends_websocket_notification(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试标记所有讯息为已读时发送 WebSocket 通知给发送者"""
    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    alice_user_id = matched_users["alice"]["user_id"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送 3 条讯息给 Alice
    messages_to_create = []
    for i in range(3):
        message = Message(
            match_id=match_id,
            sender_id=bob_user_id,
            content=f"Message {i + 1}",
            message_type="TEXT",
        )
        test_db.add(message)
        messages_to_create.append(message)
    await test_db.commit()

    # 取得建立的讯息 ID
    for msg in messages_to_create:
        await test_db.refresh(msg)
    message_ids = [str(msg.id) for msg in messages_to_create]

    # Mock WebSocket manager
    with patch(
        "app.api.messages.manager.send_personal_message", new_callable=AsyncMock
    ) as mock_send:
        # Alice 调用 read-all API
        response = await client.post(
            f"/api/messages/matches/{match_id}/read-all",
            headers={"Authorization": f"Bearer {alice_token}"},
        )

        assert response.status_code == 204

        # 验证 WebSocket 通知被发送
        assert mock_send.call_count == 3  # 3 条讯息应该发送 3 次通知

        # 验证每次通知都发送给 Bob（讯息发送者）
        for call in mock_send.call_args_list:
            args, kwargs = call
            assert args[0] == str(bob_user_id)  # 通知发送给 Bob
            payload = args[1]
            assert payload["type"] == "read_receipt"
            assert payload["message_id"] in message_ids
            assert payload["read_by"] == str(alice_user_id)
            assert "read_at" in payload


@pytest.mark.asyncio
async def test_mark_all_messages_no_notification_when_no_unread(
    client: AsyncClient, matched_users: dict, test_db: AsyncSession
):
    """测试没有未读讯息时不发送 WebSocket 通知"""
    from datetime import datetime

    match_id = matched_users["match_id"]
    alice_token = matched_users["alice"]["token"]
    bob_user_id = matched_users["bob"]["user_id"]

    # Bob 发送 1 条已读讯息
    message = Message(
        match_id=match_id,
        sender_id=bob_user_id,
        content="Already read message",
        message_type="TEXT",
        is_read=datetime.now(UTC),  # 已读
    )
    test_db.add(message)
    await test_db.commit()

    # Mock WebSocket manager
    with patch(
        "app.api.messages.manager.send_personal_message", new_callable=AsyncMock
    ) as mock_send:
        # Alice 调用 read-all API
        response = await client.post(
            f"/api/messages/matches/{match_id}/read-all",
            headers={"Authorization": f"Bearer {alice_token}"},
        )

        assert response.status_code == 204

        # 验证没有发送任何 WebSocket 通知
        assert mock_send.call_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/messages/matches/not-a-uuid/messages"),
        ("get", "/api/messages/matches/{match_id}/messages?before_id=not-a-uuid"),
        ("post", "/api/messages/matches/not-a-uuid/read-all"),
        ("delete", "/api/messages/not-a-uuid"),
        ("post", "/api/messages/matches/not-a-uuid/upload-image"),
    ],
)
async def test_invalid_id_returns_422(
    client: AsyncClient, matched_users: dict, method: str, path: str
):
    """ID 格式错误由参数验证挡下（422），而非查询资料库时抛错（500）"""
    response = await getattr(client, method)(
        path.format(match_id=matched_users["match_id"]),
        headers={"Authorization": f"Bearer {matched_users['alice']['token']}"},
    )

    assert response.status_code == 422
    assert any(error["type"] == "uuid_parsing" for error in response.json()["detail"])
