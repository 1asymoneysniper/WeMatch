"""
通知持久化功能测试 (TDD)

========== 测试范围 ==========
1. Notification Model 测试
2. Notification API 测试 (5 端点)
3. 通知自动建立测试 (Like/Match/Message 触发)
============================
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification
from app.models.profile import InterestTag
from app.models.user import User
from app.websocket.manager import manager

# ==================== Fixtures ====================


@pytest.fixture
async def test_user_with_token(client: AsyncClient, auth_user: dict, test_db: AsyncSession):
    """创建测试用户并返回 token"""
    result = await test_db.execute(select(User).where(User.email == auth_user["email"]))
    user = result.scalar_one()

    return {"token": auth_user["token"], "user_id": str(user.id), "user": user}


@pytest.fixture
async def notification_users(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """创建用于通知测试的用户（Alice 和 Bob）含完整档案"""
    from io import BytesIO

    from PIL import Image

    token_a = auth_user_pair["alice"]["token"]
    token_b = auth_user_pair["bob"]["token"]

    # 取得用户 ID（使用 auth_user_pair 的 email）
    result = await test_db.execute(
        select(User).where(User.email == auth_user_pair["alice"]["email"])
    )
    alice = result.scalar_one()

    result = await test_db.execute(select(User).where(User.email == auth_user_pair["bob"]["email"]))
    bob = result.scalar_one()

    # 建立 Profile
    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "display_name": "Alice Persist",
            "gender": "female",
            "bio": "测试通知持久化",
            "location": {"latitude": 25.0330, "longitude": 121.5654},
        },
    )
    await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "min_age_preference": 25,
            "max_age_preference": 45,
            "max_distance_km": 50,
            "gender_preference": "male",
        },
    )

    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_b}"},
        json={
            "display_name": "Bob Persist",
            "gender": "male",
            "bio": "测试通知持久化",
            "location": {"latitude": 25.0500, "longitude": 121.5500},
        },
    )
    await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_b}"},
        json={
            "min_age_preference": 22,
            "max_age_preference": 40,
            "max_distance_km": 30,
            "gender_preference": "female",
        },
    )

    # 建立兴趣标签
    result = await test_db.execute(select(InterestTag).limit(3))
    existing_tags = result.scalars().all()

    if len(existing_tags) < 3:
        tags_to_create = [
            InterestTag(name="音乐P", category="entertainment", icon="🎵"),
            InterestTag(name="电影P", category="entertainment", icon="🎬"),
            InterestTag(name="旅游P", category="lifestyle", icon="✈️"),
        ]
        for tag in tags_to_create:
            test_db.add(tag)
        await test_db.commit()

        result = await test_db.execute(select(InterestTag).limit(3))
        existing_tags = result.scalars().all()

    tag_ids = [str(tag.id) for tag in existing_tags[:3]]

    await client.put(
        "/api/profile/interests",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"interest_ids": tag_ids},
    )
    await client.put(
        "/api/profile/interests",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"interest_ids": tag_ids},
    )

    # 上传照片
    def create_test_image():
        img = Image.new("RGB", (100, 100), color="blue")
        buffer = BytesIO()
        img.save(buffer, format="JPEG")
        buffer.seek(0)
        return buffer

    await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {token_a}"},
        files={"file": ("photo.jpg", create_test_image(), "image/jpeg")},
    )
    await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {token_b}"},
        files={"file": ("photo.jpg", create_test_image(), "image/jpeg")},
    )

    return {
        "alice": {"token": token_a, "user_id": str(alice.id), "user": alice},
        "bob": {"token": token_b, "user_id": str(bob.id), "user": bob},
    }


# ==================== TestNotificationModel ====================


class TestNotificationModel:
    """Notification Model 测试"""

    @pytest.mark.asyncio
    async def test_create_notification_message_type(
        self, test_db: AsyncSession, test_user_with_token
    ):
        """测试：建立 notification_message 类型通知"""
        user = test_user_with_token["user"]

        notification = Notification(
            user_id=user.id,
            type="notification_message",
            title="Bob 发送了讯息",
            content="你好吗？",
            data={
                "match_id": str(uuid.uuid4()),
                "sender_id": str(uuid.uuid4()),
                "sender_name": "Bob",
            },
        )
        test_db.add(notification)
        await test_db.commit()
        await test_db.refresh(notification)

        assert notification.id is not None
        assert notification.type == "notification_message"
        assert notification.title == "Bob 发送了讯息"
        assert notification.is_read is False
        assert notification.data["sender_name"] == "Bob"

    @pytest.mark.asyncio
    async def test_create_notification_match_type(
        self, test_db: AsyncSession, test_user_with_token
    ):
        """测试：建立 notification_match 类型通知"""
        user = test_user_with_token["user"]

        notification = Notification(
            user_id=user.id,
            type="notification_match",
            title="新配对！",
            content="你和 Alice 配对成功！",
            data={
                "match_id": str(uuid.uuid4()),
                "matched_user_id": str(uuid.uuid4()),
                "matched_user_name": "Alice",
                "matched_user_avatar": "/uploads/alice.jpg",
            },
        )
        test_db.add(notification)
        await test_db.commit()

        assert notification.type == "notification_match"
        assert notification.data["matched_user_name"] == "Alice"

    @pytest.mark.asyncio
    async def test_create_notification_liked_type(
        self, test_db: AsyncSession, test_user_with_token
    ):
        """测试：建立 notification_liked 类型通知"""
        user = test_user_with_token["user"]

        notification = Notification(
            user_id=user.id, type="notification_liked", title="有人喜欢你！", content=None, data={}
        )
        test_db.add(notification)
        await test_db.commit()

        assert notification.type == "notification_liked"
        assert notification.data == {}

    @pytest.mark.asyncio
    async def test_notification_user_relationship(
        self, test_db: AsyncSession, test_user_with_token
    ):
        """测试：Notification 与 User 关联"""
        user = test_user_with_token["user"]

        notification = Notification(
            user_id=user.id, type="notification_liked", title="有人喜欢你！"
        )
        test_db.add(notification)
        await test_db.commit()
        await test_db.refresh(notification)

        # 验证关联
        assert notification.user_id == user.id

    @pytest.mark.asyncio
    async def test_notification_default_values(self, test_db: AsyncSession, test_user_with_token):
        """测试：Notification 预设值"""
        user = test_user_with_token["user"]

        notification = Notification(user_id=user.id, type="notification_message", title="测试")
        test_db.add(notification)
        await test_db.commit()
        await test_db.refresh(notification)

        assert notification.is_read is False
        assert notification.created_at is not None
        assert notification.data == {} or notification.data is None


# ==================== TestNotificationAPI ====================


class TestNotificationAPI:
    """Notification API 测试"""

    @pytest.mark.asyncio
    async def test_get_notifications_list_empty(self, client: AsyncClient, test_user_with_token):
        """测试：取得空的通知列表"""
        response = await client.get(
            "/api/notifications",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert "notifications" in data
        assert data["notifications"] == []
        assert data["total"] == 0
        assert data["unread_count"] == 0

    @pytest.mark.asyncio
    async def test_get_notifications_list_with_data(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：取得有资料的通知列表"""
        user = test_user_with_token["user"]

        # 建立测试通知
        notification1 = Notification(
            user_id=user.id, type="notification_liked", title="有人喜欢你！"
        )
        notification2 = Notification(
            user_id=user.id,
            type="notification_match",
            title="新配对！",
            data={"match_id": str(uuid.uuid4())},
        )
        test_db.add(notification1)
        test_db.add(notification2)
        await test_db.commit()

        response = await client.get(
            "/api/notifications",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["notifications"]) == 2
        assert data["total"] == 2
        assert data["unread_count"] == 2

    @pytest.mark.asyncio
    async def test_get_notifications_pagination(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：通知列表分页"""
        user = test_user_with_token["user"]

        # 建立 5 个通知
        for i in range(5):
            notification = Notification(
                user_id=user.id, type="notification_liked", title=f"通知 {i}"
            )
            test_db.add(notification)
        await test_db.commit()

        # 取得前 2 个
        response = await client.get(
            "/api/notifications?limit=2&offset=0",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["notifications"]) == 2
        assert data["total"] == 5

        # 取得后 2 个
        response = await client.get(
            "/api/notifications?limit=2&offset=2",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["notifications"]) == 2

    @pytest.mark.asyncio
    async def test_get_notifications_unread_only(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：只取得未读通知"""
        user = test_user_with_token["user"]

        # 建立 2 个未读 + 1 个已读
        notification1 = Notification(
            user_id=user.id, type="notification_liked", title="未读 1", is_read=False
        )
        notification2 = Notification(
            user_id=user.id, type="notification_liked", title="未读 2", is_read=False
        )
        notification3 = Notification(
            user_id=user.id, type="notification_liked", title="已读", is_read=True
        )
        test_db.add_all([notification1, notification2, notification3])
        await test_db.commit()

        response = await client.get(
            "/api/notifications?unread_only=true",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["notifications"]) == 2
        assert all(n["is_read"] is False for n in data["notifications"])

    @pytest.mark.asyncio
    async def test_get_unread_count_zero(self, client: AsyncClient, test_user_with_token):
        """测试：取得未读数量（为 0）"""
        response = await client.get(
            "/api/notifications/unread-count",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["unread_count"] == 0

    @pytest.mark.asyncio
    async def test_get_unread_count_with_unread(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：取得未读数量（有未读）"""
        user = test_user_with_token["user"]

        # 建立 3 个未读通知
        for _ in range(3):
            notification = Notification(
                user_id=user.id, type="notification_liked", title="有人喜欢你！"
            )
            test_db.add(notification)
        await test_db.commit()

        response = await client.get(
            "/api/notifications/unread-count",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["unread_count"] == 3

    @pytest.mark.asyncio
    async def test_mark_single_notification_as_read(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：标记单个通知为已读"""
        user = test_user_with_token["user"]

        notification = Notification(
            user_id=user.id, type="notification_liked", title="有人喜欢你！", is_read=False
        )
        test_db.add(notification)
        await test_db.commit()
        await test_db.refresh(notification)

        response = await client.put(
            f"/api/notifications/{notification.id}/read",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # 验证资料库
        await test_db.refresh(notification)
        assert notification.is_read is True

    @pytest.mark.asyncio
    async def test_mark_all_notifications_as_read(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：标记全部通知为已读"""
        user = test_user_with_token["user"]

        # 建立 3 个未读通知
        notifications = []
        for _ in range(3):
            notification = Notification(
                user_id=user.id, type="notification_liked", title="有人喜欢你！", is_read=False
            )
            test_db.add(notification)
            notifications.append(notification)
        await test_db.commit()

        response = await client.put(
            "/api/notifications/read-all",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # 验证未读数量为 0
        response = await client.get(
            "/api/notifications/unread-count",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )
        assert response.json()["unread_count"] == 0

    @pytest.mark.asyncio
    async def test_delete_notification(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：删除通知"""
        user = test_user_with_token["user"]

        notification = Notification(
            user_id=user.id, type="notification_liked", title="有人喜欢你！"
        )
        test_db.add(notification)
        await test_db.commit()
        await test_db.refresh(notification)
        notification_id = notification.id

        response = await client.delete(
            f"/api/notifications/{notification_id}",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200

        # 验证已删除
        result = await test_db.execute(
            select(Notification).where(Notification.id == notification_id)
        )
        assert result.scalar_one_or_none() is None

    @pytest.mark.asyncio
    async def test_mark_as_read_by_match_id(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：标记指定配对的讯息通知为已读"""
        user = test_user_with_token["user"]
        match_id = uuid.uuid4()

        # 建立 3 个同 match_id 的未读讯息通知
        for i in range(3):
            test_db.add(
                Notification(
                    user_id=user.id,
                    type="notification_message",
                    title=f"讯息 {i}",
                    data={"match_id": str(match_id), "sender_id": str(uuid.uuid4())},
                    is_read=False,
                )
            )
        await test_db.commit()

        response = await client.put(
            f"/api/notifications/read-by-match/{match_id}",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        assert response.json()["success"] is True

        # 验证全部已标记为已读
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.type == "notification_message",
                Notification.data["match_id"].astext == str(match_id),
            )
        )
        for n in result.scalars().all():
            assert n.is_read is True

    @pytest.mark.asyncio
    async def test_mark_as_read_by_match_id_does_not_affect_other_matches(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：不影响其他配对的通知"""
        user = test_user_with_token["user"]
        target_match_id = uuid.uuid4()
        other_match_id = uuid.uuid4()

        # 目标配对的通知
        test_db.add(
            Notification(
                user_id=user.id,
                type="notification_message",
                title="目标配对",
                data={"match_id": str(target_match_id)},
                is_read=False,
            )
        )
        # 其他配对的通知
        test_db.add(
            Notification(
                user_id=user.id,
                type="notification_message",
                title="其他配对",
                data={"match_id": str(other_match_id)},
                is_read=False,
            )
        )
        await test_db.commit()

        await client.put(
            f"/api/notifications/read-by-match/{target_match_id}",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        # 其他配对的通知应该仍未读
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.data["match_id"].astext == str(other_match_id),
            )
        )
        other_notification = result.scalar_one()
        assert other_notification.is_read is False

    @pytest.mark.asyncio
    async def test_mark_as_read_by_match_id_does_not_affect_other_types(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：不影响其他类型的通知（如 notification_match）"""
        user = test_user_with_token["user"]
        match_id = uuid.uuid4()

        # 讯息通知
        test_db.add(
            Notification(
                user_id=user.id,
                type="notification_message",
                title="讯息",
                data={"match_id": str(match_id)},
                is_read=False,
            )
        )
        # 配对通知（同 match_id 但不同类型）
        test_db.add(
            Notification(
                user_id=user.id,
                type="notification_match",
                title="配对",
                data={"match_id": str(match_id)},
                is_read=False,
            )
        )
        await test_db.commit()

        await client.put(
            f"/api/notifications/read-by-match/{match_id}",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        # notification_match 应该仍未读
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.type == "notification_match",
            )
        )
        match_notification = result.scalar_one()
        assert match_notification.is_read is False

    @pytest.mark.asyncio
    async def test_mark_as_read_by_match_id_no_matching_notifications(
        self, client: AsyncClient, test_user_with_token
    ):
        """测试：无符合通知时回传成功（空操作）"""
        fake_match_id = uuid.uuid4()

        response = await client.put(
            f"/api/notifications/read-by-match/{fake_match_id}",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200
        assert response.json()["success"] is True

    @pytest.mark.asyncio
    async def test_mark_as_read_by_match_id_skips_already_read(
        self, client: AsyncClient, test_db: AsyncSession, test_user_with_token
    ):
        """测试：已读通知不会出错"""
        user = test_user_with_token["user"]
        match_id = uuid.uuid4()

        # 建立 1 个已读 + 1 个未读
        test_db.add(
            Notification(
                user_id=user.id,
                type="notification_message",
                title="已读",
                data={"match_id": str(match_id)},
                is_read=True,
            )
        )
        test_db.add(
            Notification(
                user_id=user.id,
                type="notification_message",
                title="未读",
                data={"match_id": str(match_id)},
                is_read=False,
            )
        )
        await test_db.commit()

        response = await client.put(
            f"/api/notifications/read-by-match/{match_id}",
            headers={"Authorization": f"Bearer {test_user_with_token['token']}"},
        )

        assert response.status_code == 200

        # 两个都应该是已读
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.data["match_id"].astext == str(match_id),
            )
        )
        for n in result.scalars().all():
            assert n.is_read is True

    @pytest.mark.asyncio
    async def test_mark_as_read_by_match_id_unauthorized(self, client: AsyncClient):
        """测试：未授权存取"""
        fake_match_id = uuid.uuid4()
        response = await client.put(f"/api/notifications/read-by-match/{fake_match_id}")
        assert response.status_code in [401, 403]

    @pytest.mark.asyncio
    async def test_unauthorized_access(self, client: AsyncClient):
        """测试：未授权存取"""
        response = await client.get("/api/notifications")
        assert response.status_code in [401, 403]

        response = await client.get("/api/notifications/unread-count")
        assert response.status_code in [401, 403]


# ==================== TestNotificationAutoCreate ====================


class TestNotificationAutoCreate:
    """通知自动建立测试（Like/Match/Message 触发时写入 DB）"""

    @pytest.mark.asyncio
    async def test_like_creates_notification_liked_in_db(
        self, client: AsyncClient, test_db: AsyncSession, notification_users: dict
    ):
        """测试：单方 Like 时在 DB 建立 notification_liked"""
        alice = notification_users["alice"]

        # Alice 浏览取得 Bob
        response = await client.get(
            "/api/discovery/browse?limit=10", headers={"Authorization": f"Bearer {alice['token']}"}
        )
        candidates = response.json()
        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")

        bob_user_id = candidates[0]["user_id"]

        # Mock WebSocket 发送
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock):
            # Alice 喜欢 Bob
            response = await client.post(
                f"/api/discovery/like/{bob_user_id}",
                headers={"Authorization": f"Bearer {alice['token']}"},
            )
            assert response.status_code == 200
            assert response.json()["is_match"] is False

        # 验证 DB 中有 notification_liked 通知
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == uuid.UUID(bob_user_id),
                Notification.type == "notification_liked",
            )
        )
        notification = result.scalar_one_or_none()

        assert notification is not None, "应该在 DB 建立 notification_liked"
        assert notification.type == "notification_liked"
        assert notification.is_read is False

    @pytest.mark.asyncio
    async def test_match_creates_notification_match_in_db(
        self, client: AsyncClient, test_db: AsyncSession, notification_users: dict
    ):
        """测试：互相 Like 时在 DB 建立 notification_match 给双方"""
        alice = notification_users["alice"]
        bob = notification_users["bob"]

        # 取得双方 user_id
        response = await client.get(
            "/api/discovery/browse?limit=10", headers={"Authorization": f"Bearer {alice['token']}"}
        )
        candidates = response.json()
        if len(candidates) == 0:
            pytest.skip("没有可配对的候选人")
        bob_user_id = candidates[0]["user_id"]

        response = await client.get(
            "/api/discovery/browse?limit=10", headers={"Authorization": f"Bearer {bob['token']}"}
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
                headers={"Authorization": f"Bearer {alice['token']}"},
            )

        # Bob 喜欢 Alice（触发配对）
        with patch.object(manager, "send_personal_message", new_callable=AsyncMock):
            response = await client.post(
                f"/api/discovery/like/{alice_user_id}",
                headers={"Authorization": f"Bearer {bob['token']}"},
            )
            assert response.status_code == 200
            assert response.json()["is_match"] is True

        # 验证 DB 中有给 Alice 的 notification_match
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == uuid.UUID(alice_user_id),
                Notification.type == "notification_match",
            )
        )
        alice_notification = result.scalar_one_or_none()
        assert alice_notification is not None, "Alice 应该收到 notification_match"

        # 验证 DB 中有给 Bob 的 notification_match
        result = await test_db.execute(
            select(Notification).where(
                Notification.user_id == uuid.UUID(bob_user_id),
                Notification.type == "notification_match",
            )
        )
        bob_notification = result.scalar_one_or_none()
        assert bob_notification is not None, "Bob 应该收到 notification_match"
