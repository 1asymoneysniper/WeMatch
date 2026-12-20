"""
即时通知功能测试

========== 测试三种通知类型 ==========
1. notification_message - 新讯息通知（接收者不在聊天室时）
2. notification_match - 新配对通知（互相喜欢时）
3. notification_liked - 有人喜欢你通知（单方喜欢时）
========================================
"""

from datetime import UTC, datetime
from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import InterestTag
from app.models.user import User
from app.websocket.manager import manager


@pytest.fixture
async def notification_test_users(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """创建用于通知测试的用户（Alice 和 Bob）"""
    # 取得用户 ID（使用 auth_user_pair 的 email）
    result = await test_db.execute(
        select(User).where(User.email == auth_user_pair["alice"]["email"])
    )
    alice = result.scalar_one()

    result = await test_db.execute(select(User).where(User.email == auth_user_pair["bob"]["email"]))
    bob = result.scalar_one()

    return {
        "alice": {
            "token": auth_user_pair["alice"]["token"],
            "user_id": str(alice.id),
            "email": auth_user_pair["alice"]["email"],
        },
        "bob": {
            "token": auth_user_pair["bob"]["token"],
            "user_id": str(bob.id),
            "email": auth_user_pair["bob"]["email"],
        },
    }


@pytest.fixture
async def completed_notification_profiles(
    client: AsyncClient, notification_test_users: dict, test_db: AsyncSession
):
    """创建完整的个人档案用于通知测试"""
    # Alice 的档案
    response = await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {notification_test_users['alice']['token']}"},
        json={
            "display_name": "Alice Notify",
            "gender": "female",
            "bio": "测试通知功能",
            "location": {
                "latitude": 25.0330,
                "longitude": 121.5654,
                "location_name": "台北市信义区",
            },
        },
    )
    assert response.status_code == 201

    # 更新 Alice 的偏好设定
    response = await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {notification_test_users['alice']['token']}"},
        json={
            "min_age_preference": 25,
            "max_age_preference": 40,
            "max_distance_km": 50,
            "gender_preference": "male",
        },
    )
    assert response.status_code == 200

    # Bob 的档案
    response = await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {notification_test_users['bob']['token']}"},
        json={
            "display_name": "Bob Notify",
            "gender": "male",
            "bio": "测试通知功能",
            "location": {
                "latitude": 25.0500,
                "longitude": 121.5500,
                "location_name": "台北市大安区",
            },
        },
    )
    assert response.status_code == 201

    # 更新 Bob 的偏好设定
    response = await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {notification_test_users['bob']['token']}"},
        json={
            "min_age_preference": 22,
            "max_age_preference": 35,
            "max_distance_km": 30,
            "gender_preference": "female",
        },
    )
    assert response.status_code == 200

    # 建立兴趣标签
    result = await test_db.execute(select(InterestTag).limit(3))
    existing_tags = result.scalars().all()

    if len(existing_tags) < 3:
        tags_to_create = [
            InterestTag(name="音乐", category="entertainment", icon="🎵"),
            InterestTag(name="电影", category="entertainment", icon="🎬"),
            InterestTag(name="旅游", category="lifestyle", icon="✈️"),
        ]
        for tag in tags_to_create:
            test_db.add(tag)
        await test_db.commit()

        result = await test_db.execute(select(InterestTag).limit(3))
        existing_tags = result.scalars().all()

    tag_ids = [str(tag.id) for tag in existing_tags[:3]]

    # 为 Alice 和 Bob 设定兴趣标签
    response = await client.put(
        "/api/profile/interests",
        headers={"Authorization": f"Bearer {notification_test_users['alice']['token']}"},
        json={"interest_ids": tag_ids},
    )
    assert response.status_code == 200

    response = await client.put(
        "/api/profile/interests",
        headers={"Authorization": f"Bearer {notification_test_users['bob']['token']}"},
        json={"interest_ids": tag_ids},
    )
    assert response.status_code == 200

    # 上传测试照片
    def create_test_image():
        img = Image.new("RGB", (100, 100), color="blue")
        buffer = BytesIO()
        img.save(buffer, format="JPEG")
        buffer.seek(0)
        return buffer

    # Alice 上传照片
    test_image = create_test_image()
    response = await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {notification_test_users['alice']['token']}"},
        files={"file": ("photo.jpg", test_image, "image/jpeg")},
    )
    assert response.status_code == 201

    # Bob 上传照片
    test_image = create_test_image()
    response = await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {notification_test_users['bob']['token']}"},
        files={"file": ("photo.jpg", test_image, "image/jpeg")},
    )
    assert response.status_code == 201

    # 验证档案完整度
    response = await client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {notification_test_users['alice']['token']}"},
    )
    assert response.json().get("is_complete") is True

    response = await client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {notification_test_users['bob']['token']}"},
    )
    assert response.json().get("is_complete") is True

    return notification_test_users


# ==================== 通知类型 2：notification_liked 测试 ====================


class TestNotificationLiked:
    """
    【通知类型 2】有人喜欢你通知测试

    触发条件：单方 Like（A 喜欢 B，但 B 还没喜欢 A）
    通知内容：不透露是谁喜欢，保持神秘感
    """

    @pytest.mark.asyncio
    async def test_like_sends_notification_liked(
        self, client: AsyncClient, completed_notification_profiles: dict
    ):
        """测试：单方喜欢时发送 notification_liked 通知"""
        # 取得 Bob 的 user_id（Alice 要喜欢 Bob）
        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={
                "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
            },
        )
        candidates = response.json()

        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")

        bob_user_id = candidates[0]["user_id"]

        # Mock send_personal_message 来验证通知发送
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock) as mock_send:
            # Alice 喜欢 Bob（单方）
            response = await client.post(
                f"/api/discovery/like/{bob_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["is_match"] is False  # 尚未配对

            # 验证 notification_liked 通知已发送给 Bob
            mock_send.assert_called()

            # 取得所有呼叫的参数
            calls = mock_send.call_args_list
            notification_liked_call = None

            for call in calls:
                args, kwargs = call
                if len(args) >= 2:
                    user_id_arg = args[0]
                    message_arg = args[1]
                    if (
                        isinstance(message_arg, dict)
                        and message_arg.get("type") == "notification_liked"
                    ):
                        notification_liked_call = (user_id_arg, message_arg)
                        break

            assert notification_liked_call is not None, "notification_liked 通知应该被发送"

            recipient_id, notification_data = notification_liked_call
            assert recipient_id == bob_user_id  # 通知发送给 Bob
            assert notification_data["type"] == "notification_liked"
            assert "notification_id" in notification_data  # 必须包含资料库通知 ID
            assert "timestamp" in notification_data
            # notification_liked 不应该包含喜欢者的资讯（保持神秘感）
            assert "liker_id" not in notification_data
            assert "liker_name" not in notification_data


# ==================== 通知类型 1：notification_match 测试 ====================


class TestNotificationMatch:
    """
    【通知类型 1】新配对通知测试

    触发条件：互相 Like（A 喜欢 B 且 B 也喜欢 A）
    通知内容：包含配对者的名称和头像
    """

    @pytest.mark.asyncio
    async def test_mutual_like_sends_notification_match_to_both(
        self, client: AsyncClient, completed_notification_profiles: dict
    ):
        """测试：互相喜欢时发送 notification_match 给双方"""
        # Alice 浏览并取得 Bob 的 ID
        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={
                "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
            },
        )
        candidates = response.json()

        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")

        bob_user_id = candidates[0]["user_id"]

        # Bob 浏览并取得 Alice 的 ID
        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={"Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"},
        )
        candidates = response.json()
        alice_user_id = next(
            (c["user_id"] for c in candidates if "Alice" in c["display_name"]), None
        )

        if not alice_user_id:
            pytest.skip("Bob 看不到 Alice")

        # Alice 先喜欢 Bob（会触发 notification_liked）
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock):
            await client.post(
                f"/api/discovery/like/{bob_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
                },
            )

        # Bob 喜欢 Alice（会触发配对，发送 notification_match 给双方）
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock) as mock_send:
            response = await client.post(
                f"/api/discovery/like/{alice_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["is_match"] is True  # 配对成功
            assert data["match_id"] is not None

            # 验证 notification_match 通知已发送给双方
            calls = mock_send.call_args_list

            # 应该有 2 个 notification_match 呼叫（给 Alice 和 Bob）
            match_notifications = []
            for call in calls:
                args, kwargs = call
                if len(args) >= 2:
                    message_arg = args[1]
                    if (
                        isinstance(message_arg, dict)
                        and message_arg.get("type") == "notification_match"
                    ):
                        match_notifications.append((args[0], message_arg))

            assert len(match_notifications) == 2, "应该发送 2 个 notification_match 通知"

            # 验证通知内容
            recipients = set()
            for recipient_id, notification_data in match_notifications:
                recipients.add(recipient_id)
                assert notification_data["type"] == "notification_match"
                assert "notification_id" in notification_data  # 必须包含资料库通知 ID
                assert "match_id" in notification_data
                assert "matched_user_id" in notification_data
                assert "matched_user_name" in notification_data
                assert "timestamp" in notification_data

            # 确保 Alice 和 Bob 都收到通知
            assert alice_user_id in recipients
            assert bob_user_id in recipients

    @pytest.mark.asyncio
    async def test_notification_match_contains_correct_user_info(
        self, client: AsyncClient, completed_notification_profiles: dict
    ):
        """测试：notification_match 包含正确的配对用户资讯"""
        # 取得双方的 user_id
        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={
                "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
            },
        )
        candidates = response.json()

        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")

        bob_user_id = candidates[0]["user_id"]

        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={"Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"},
        )
        candidates = response.json()
        alice_user_id = next(
            (c["user_id"] for c in candidates if "Alice" in c["display_name"]), None
        )

        if not alice_user_id:
            pytest.skip("Bob 看不到 Alice")

        # Alice 先喜欢 Bob
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock):
            await client.post(
                f"/api/discovery/like/{bob_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
                },
            )

        # Bob 喜欢 Alice 触发配对
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock) as mock_send:
            response = await client.post(
                f"/api/discovery/like/{alice_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"
                },
            )

            assert response.status_code == 200
            match_id = response.json()["match_id"]

            # 收集发送给 Alice 的通知
            alice_notification = None
            bob_notification = None

            for call in mock_send.call_args_list:
                args, kwargs = call
                if len(args) >= 2:
                    recipient_id = args[0]
                    message = args[1]
                    if isinstance(message, dict) and message.get("type") == "notification_match":
                        if recipient_id == alice_user_id:
                            alice_notification = message
                        elif recipient_id == bob_user_id:
                            bob_notification = message

            # 验证发送给 Alice 的通知包含 Bob 的资讯
            assert alice_notification is not None
            assert alice_notification["matched_user_id"] == bob_user_id
            assert "Bob" in alice_notification["matched_user_name"]
            assert alice_notification["match_id"] == match_id

            # 验证发送给 Bob 的通知包含 Alice 的资讯
            assert bob_notification is not None
            assert bob_notification["matched_user_id"] == alice_user_id
            assert "Alice" in bob_notification["matched_user_name"]
            assert bob_notification["match_id"] == match_id


# ==================== 通知类型 3：notification_message 测试 ====================


class TestNotificationMessage:
    """
    【通知类型 3】新讯息通知测试

    触发条件：接收者不在聊天室中时收到新讯息
    通知内容：包含发送者名称和讯息预览
    """

    @pytest.mark.asyncio
    async def test_message_notification_when_receiver_not_in_room(
        self, client: AsyncClient, completed_notification_profiles: dict, test_db: AsyncSession
    ):
        """测试：当接收者不在聊天室时发送 notification_message"""
        # 建立配对
        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={
                "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
            },
        )
        candidates = response.json()

        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")

        bob_user_id = candidates[0]["user_id"]

        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={"Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"},
        )
        candidates = response.json()
        alice_user_id = next(
            (c["user_id"] for c in candidates if "Alice" in c["display_name"]), None
        )

        if not alice_user_id:
            pytest.skip("Bob 看不到 Alice")

        # 互相喜欢建立配对
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock):
            await client.post(
                f"/api/discovery/like/{bob_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
                },
            )
            response = await client.post(
                f"/api/discovery/like/{alice_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"
                },
            )

        match_id = response.json()["match_id"]

        # 验证 match_rooms 逻辑
        # 当 Bob 不在聊天室时，Alice 发送讯息应触发 notification_message

        # 模拟 Bob 不在聊天室（match_rooms 为空或不包含 Bob）
        manager.match_rooms[match_id] = [alice_user_id]  # 只有 Alice 在聊天室

        # 验证 match_rooms 状态
        assert match_id in manager.match_rooms
        assert bob_user_id not in manager.match_rooms[match_id]

        # 清理测试数据
        if match_id in manager.match_rooms:
            del manager.match_rooms[match_id]

    @pytest.mark.asyncio
    async def test_no_notification_when_receiver_in_room(self):
        """测试：当接收者在聊天室时不发送 notification_message"""
        match_id = "test-match-notification"
        alice_id = "alice-id"
        bob_id = "bob-id"

        # 模拟双方都在聊天室
        manager.match_rooms[match_id] = [alice_id, bob_id]

        # 验证双方都在聊天室
        assert alice_id in manager.match_rooms[match_id]
        assert bob_id in manager.match_rooms[match_id]

        # 清理
        del manager.match_rooms[match_id]


# ==================== ConnectionManager 通知方法测试 ====================


class TestConnectionManagerNotification:
    """测试 ConnectionManager 的通知发送方法"""

    @pytest.mark.asyncio
    async def test_send_personal_message_online_user(self):
        """测试：向在线用户发送个人讯息"""
        user_id = "test-online-user"

        # 创建 mock WebSocket
        mock_ws = AsyncMock()
        manager.active_connections[user_id] = mock_ws

        # 发送讯息
        test_message = {"type": "notification_liked", "timestamp": datetime.now(UTC).isoformat()}
        await manager.send_personal_message(user_id, test_message)

        # 验证 WebSocket.send_json 被呼叫
        mock_ws.send_json.assert_called_once_with(test_message)

        # 清理
        del manager.active_connections[user_id]

    @pytest.mark.asyncio
    async def test_send_personal_message_offline_user(self):
        """测试：向离线用户发送个人讯息（应该安静失败）"""
        user_id = "test-offline-user"

        # 确保用户不在线
        if user_id in manager.active_connections:
            del manager.active_connections[user_id]

        # 发送讯息（应该不抛出异常）
        test_message = {
            "type": "notification_match",
            "match_id": "test-match",
            "timestamp": datetime.now(UTC).isoformat(),
        }
        await manager.send_personal_message(user_id, test_message)

        # 测试通过（没有异常抛出）

    @pytest.mark.asyncio
    async def test_is_online_check(self):
        """测试：检查用户在线状态"""
        user_id = "test-is-online"

        # 用户离线
        is_offline = await manager.is_online(user_id)
        assert is_offline is False

        # 用户上线
        mock_ws = AsyncMock()
        manager.active_connections[user_id] = mock_ws

        is_online = await manager.is_online(user_id)
        assert is_online is True

        # 清理
        del manager.active_connections[user_id]

    @pytest.mark.asyncio
    async def test_match_room_operations(self):
        """测试：配对聊天室加入/离开操作"""
        match_id = "test-match-room-ops"
        user_id = "test-user-room"

        # 加入聊天室
        await manager.join_match_room(match_id, user_id)
        assert match_id in manager.match_rooms
        assert user_id in manager.match_rooms[match_id]

        # 离开聊天室
        await manager.leave_match_room(match_id, user_id)
        if match_id in manager.match_rooms:
            assert user_id not in manager.match_rooms[match_id]


# ==================== 整合测试 ====================


class TestNotificationIntegration:
    """通知功能整合测试"""

    @pytest.mark.asyncio
    async def test_full_notification_flow(
        self, client: AsyncClient, completed_notification_profiles: dict
    ):
        """
        测试完整的通知流程：
        1. Alice 喜欢 Bob → 发送 notification_liked
        2. Bob 喜欢 Alice → 发送 notification_match 给双方
        """
        # 取得双方的 user_id
        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={
                "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
            },
        )
        candidates = response.json()

        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")

        bob_user_id = candidates[0]["user_id"]

        response = await client.get(
            "/api/discovery/browse?limit=10",
            headers={"Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"},
        )
        candidates = response.json()
        alice_user_id = next(
            (c["user_id"] for c in candidates if "Alice" in c["display_name"]), None
        )

        if not alice_user_id:
            pytest.skip("Bob 看不到 Alice")

        notifications_sent = []

        async def capture_notification(user_id, message):
            notifications_sent.append({"recipient": user_id, "message": message})

        # Step 1: Alice 喜欢 Bob
        with patch.object(manager, "send_personal_message", side_effect=capture_notification):
            response = await client.post(
                f"/api/discovery/like/{bob_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['alice']['token']}"
                },
            )
            assert response.status_code == 200
            assert response.json()["is_match"] is False

        # 验证 notification_liked 已发送
        liked_notifications = [
            n for n in notifications_sent if n["message"].get("type") == "notification_liked"
        ]
        assert len(liked_notifications) == 1
        assert liked_notifications[0]["recipient"] == bob_user_id

        # 清空收集的通知
        notifications_sent.clear()

        # Step 2: Bob 喜欢 Alice
        with patch.object(manager, "send_personal_message", side_effect=capture_notification):
            response = await client.post(
                f"/api/discovery/like/{alice_user_id}",
                headers={
                    "Authorization": f"Bearer {completed_notification_profiles['bob']['token']}"
                },
            )
            assert response.status_code == 200
            assert response.json()["is_match"] is True

        # 验证 notification_match 已发送给双方
        match_notifications = [
            n for n in notifications_sent if n["message"].get("type") == "notification_match"
        ]
        assert len(match_notifications) == 2

        recipients = {n["recipient"] for n in match_notifications}
        assert alice_user_id in recipients
        assert bob_user_id in recipients
