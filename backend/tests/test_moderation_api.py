"""Moderation API 端点测试

测试敏感词管理 API 的序列化和权限控制。
确保 Schema 中的 UUID 类型正确序列化。
"""

import uuid
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash
from app.models.moderation import ContentAppeal, SensitiveWord
from app.models.profile import InterestTag, Photo, Profile
from app.models.user import User
from app.services.content_moderation import ContentModerationService

# ==================== Fixtures ====================


@pytest_asyncio.fixture
async def admin_user(test_db: AsyncSession) -> User:
    """创建管理员用户"""
    user = User(
        id=uuid.uuid4(),
        email="admin_test@example.com",
        password_hash=get_password_hash("Admin123"),
        date_of_birth=date(1990, 1, 1),
        is_active=True,
        is_admin=True,
    )
    test_db.add(user)
    await test_db.commit()
    await test_db.refresh(user)
    return user


@pytest_asyncio.fixture
async def normal_user(test_db: AsyncSession) -> User:
    """创建一般用户（非管理员）"""
    user = User(
        id=uuid.uuid4(),
        email="normal_test@example.com",
        password_hash=get_password_hash("Normal123"),
        date_of_birth=date(1990, 1, 1),
        is_active=True,
        is_admin=False,
    )
    test_db.add(user)
    await test_db.commit()
    await test_db.refresh(user)
    return user


@pytest_asyncio.fixture
async def admin_headers(client: AsyncClient, admin_user: User) -> dict:
    """获取管理员认证 Headers"""
    response = await client.post(
        "/api/auth/admin-login", json={"email": "admin_test@example.com", "password": "Admin123"}
    )
    token = response.json()["access_token"]
    # 清除 cookies，让测试使用纯 Bearer Token 认证
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def normal_headers(client: AsyncClient, normal_user: User) -> dict:
    """获取一般用户认证 Headers"""
    response = await client.post(
        "/api/auth/login", json={"email": "normal_test@example.com", "password": "Normal123"}
    )
    token = response.json()["access_token"]
    # 清除 cookies，让测试使用纯 Bearer Token 认证
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def sensitive_words(test_db: AsyncSession) -> list:
    """创建测试敏感词"""
    words = [
        SensitiveWord(
            id=uuid.uuid4(),
            word="测试敏感词1",
            category="SEXUAL",
            severity="HIGH",
            action="REJECT",
            is_regex=False,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word="测试敏感词2",
            category="SCAM",
            severity="MEDIUM",
            action="WARN",
            is_regex=False,
            is_active=True,
        ),
    ]
    for word in words:
        test_db.add(word)
    await test_db.commit()
    return words


# ==================== 敏感词列表 API 测试 ====================


@pytest.mark.asyncio
class TestGetSensitiveWords:
    """GET /api/moderation/sensitive-words 测试"""

    async def test_get_sensitive_words_success(
        self, client: AsyncClient, admin_headers: dict, sensitive_words: list
    ):
        """测试：管理员成功获取敏感词列表"""
        response = await client.get("/api/moderation/sensitive-words", headers=admin_headers)

        assert response.status_code == 200
        data = response.json()

        # 验证结构
        assert "words" in data
        assert "total" in data
        assert data["total"] >= 2

        # 验证 UUID 序列化正确（关键测试点）
        for word in data["words"]:
            assert "id" in word
            # UUID 应该是有效的 UUID 字串格式
            uuid.UUID(word["id"])  # 如果格式错误会抛出异常

    async def test_get_sensitive_words_unauthorized(self, client: AsyncClient):
        """测试：无 Token 返回 401 Unauthorized"""
        response = await client.get("/api/moderation/sensitive-words")

        assert response.status_code == 401

    async def test_get_sensitive_words_forbidden(self, client: AsyncClient, normal_headers: dict):
        """测试：非管理员返回 403"""
        response = await client.get("/api/moderation/sensitive-words", headers=normal_headers)

        assert response.status_code == 403


# ==================== 新增敏感词 API 测试 ====================


@pytest.mark.asyncio
class TestCreateSensitiveWord:
    """POST /api/moderation/sensitive-words 测试"""

    async def test_create_sensitive_word_success(self, client: AsyncClient, admin_headers: dict):
        """测试：管理员成功新增敏感词"""
        new_word = {
            "word": "新测试敏感词",
            "category": "HARASSMENT",
            "severity": "HIGH",
            "action": "REJECT",
        }

        response = await client.post(
            "/api/moderation/sensitive-words", json=new_word, headers=admin_headers
        )

        assert response.status_code == 201
        data = response.json()

        # 验证 UUID 序列化正确
        assert "id" in data
        uuid.UUID(data["id"])  # 验证 UUID 格式

        # 验证内容
        assert data["word"] == "新测试敏感词"
        assert data["category"] == "HARASSMENT"

    async def test_create_sensitive_word_duplicate(
        self, client: AsyncClient, admin_headers: dict, sensitive_words: list
    ):
        """测试：重复敏感词返回 400"""
        duplicate_word = {
            "word": "测试敏感词1",  # 已存在
            "category": "SEXUAL",
            "severity": "HIGH",
            "action": "REJECT",
        }

        response = await client.post(
            "/api/moderation/sensitive-words", json=duplicate_word, headers=admin_headers
        )

        assert response.status_code == 400
        assert "已存在" in response.json()["detail"]

    @pytest.mark.parametrize(
        "field,value", [("severity", "high"), ("severity", "URGENT"), ("action", "BAN")]
    )
    async def test_create_rejects_unknown_severity_or_action(
        self, client: AsyncClient, admin_headers: dict, field: str, value: str
    ):
        """测试：严重程度／动作只接受固定值（打错会让该词永远不挡）"""
        new_word = {"word": "打错栏位", "category": "OTHER", field: value}

        response = await client.post(
            "/api/moderation/sensitive-words", json=new_word, headers=admin_headers
        )

        assert response.status_code == 422

    async def test_update_rejects_unknown_severity(
        self, client: AsyncClient, admin_headers: dict, sensitive_words: list
    ):
        """测试：更新敏感词时同样验证严重程度"""
        response = await client.patch(
            f"/api/moderation/sensitive-words/{sensitive_words[0].id}",
            json={"severity": "high"},
            headers=admin_headers,
        )

        assert response.status_code == 422

    async def test_create_literal_word_is_lowercased(
        self, client: AsyncClient, admin_headers: dict
    ):
        """测试：纯文字敏感词统一存小写（比对时内容也会转小写）"""
        response = await client.post(
            "/api/moderation/sensitive-words",
            json={"word": "SPAM", "category": "OTHER"},
            headers=admin_headers,
        )

        assert response.status_code == 201
        assert response.json()["word"] == "spam"

    async def test_create_regex_word_keeps_original_case(
        self, client: AsyncClient, admin_headers: dict, test_db: AsyncSession
    ):
        """测试：正则敏感词保留原样

        正则以 IGNORECASE 比对，不需转小写；转了反而改变语意
        （\\S 非空白 → \\s 空白），导致规则永远比对不到。
        """
        response = await client.post(
            "/api/moderation/sensitive-words",
            json={"word": r"\S+@\S+", "category": "PERSONAL_INFO", "is_regex": True},
            headers=admin_headers,
        )

        assert response.status_code == 201
        assert response.json()["word"] == r"\S+@\S+"
        _, violations, _, _ = await ContentModerationService.check_content(
            "写信给我 me@example.com", test_db
        )
        assert violations == [r"PERSONAL_INFO: \S+@\S+"]


# ==================== 统计 API 测试 ====================


@pytest.mark.asyncio
class TestModerationStats:
    """GET /api/moderation/stats 测试"""

    async def test_get_moderation_stats_success(
        self, client: AsyncClient, admin_headers: dict, sensitive_words: list
    ):
        """测试：管理员成功获取统计数据"""
        response = await client.get("/api/moderation/stats", headers=admin_headers)

        assert response.status_code == 200
        data = response.json()

        # 验证统计栏位存在且为数字
        assert isinstance(data["total_sensitive_words"], int)
        assert isinstance(data["active_sensitive_words"], int)
        assert isinstance(data["total_appeals"], int)
        assert isinstance(data["pending_appeals"], int)
        assert data["total_sensitive_words"] >= 2


# ==================== 申诉审核 API 测试 ====================


@pytest_asyncio.fixture
async def photo_appeal(test_db: AsyncSession, normal_user: User) -> ContentAppeal:
    """建立照片类申诉（照片已驳回、实体档案在隔离区）"""
    appeal = ContentAppeal(
        id=uuid.uuid4(),
        user_id=normal_user.id,
        appeal_type="PHOTO",
        rejected_content="/uploads/photos/test-user/rejected.jpg",
        violations='["垃圾内容"]',
        reason="这张照片是我本人的生活照，并没有任何违规内容，请重新审视。",
    )
    test_db.add(appeal)
    await test_db.commit()
    await test_db.refresh(appeal)
    return appeal


@pytest.mark.asyncio
class TestReviewAppeal:
    """POST /api/moderation/appeals/{id}/review 测试"""

    async def test_approve_refunds_trust_score_and_purges_quarantine(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        normal_user: User,
        photo_appeal: ContentAppeal,
    ):
        """申诉通过：退还信任分（content_violation 的镜像 +3）并清除隔离档案"""
        normal_user.trust_score = 40
        await test_db.commit()

        with patch("app.api.moderation.file_storage.delete_quarantined_photo") as mock_purge:
            response = await client.post(
                f"/api/moderation/appeals/{photo_appeal.id}/review",
                headers=admin_headers,
                json={"status": "APPROVED", "admin_response": "确认为误判，造成不便敬请见谅"},
            )

        assert response.status_code == 200
        assert response.json()["status"] == "APPROVED"

        await test_db.refresh(normal_user)
        assert normal_user.trust_score == 43

        mock_purge.assert_called_once_with("/uploads/photos/test-user/rejected.jpg")

    async def test_reject_appeal_no_refund_but_purges_quarantine(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        normal_user: User,
        photo_appeal: ContentAppeal,
    ):
        """申诉驳回：不退分，但照片申诉已审结、隔离档案一样清除"""
        normal_user.trust_score = 40
        await test_db.commit()

        with patch("app.api.moderation.file_storage.delete_quarantined_photo") as mock_purge:
            response = await client.post(
                f"/api/moderation/appeals/{photo_appeal.id}/review",
                headers=admin_headers,
                json={"status": "REJECTED", "admin_response": "经复审后确认仍属违规内容"},
            )

        assert response.status_code == 200
        assert response.json()["status"] == "REJECTED"

        await test_db.refresh(normal_user)
        assert normal_user.trust_score == 40

        mock_purge.assert_called_once_with("/uploads/photos/test-user/rejected.jpg")

    async def test_approve_non_photo_appeal_refunds_without_purge(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        normal_user: User,
    ):
        """非照片类申诉通过：退分但不动隔离区"""
        appeal = ContentAppeal(
            id=uuid.uuid4(),
            user_id=normal_user.id,
            appeal_type="MESSAGE",
            rejected_content="被误判的讯息内容",
            violations='["测试敏感词"]',
            reason="这句话只是日常对话，没有任何违规意图，请重新审视。",
        )
        test_db.add(appeal)
        normal_user.trust_score = 40
        await test_db.commit()

        with patch("app.api.moderation.file_storage.delete_quarantined_photo") as mock_purge:
            response = await client.post(
                f"/api/moderation/appeals/{appeal.id}/review",
                headers=admin_headers,
                json={"status": "APPROVED", "admin_response": "经复审确认为系统误判"},
            )

        assert response.status_code == 200

        await test_db.refresh(normal_user)
        assert normal_user.trust_score == 43

        mock_purge.assert_not_called()

    async def test_review_appeal_requires_admin(
        self,
        client: AsyncClient,
        normal_headers: dict,
        photo_appeal: ContentAppeal,
    ):
        """一般用户无法审核申诉"""
        response = await client.post(
            f"/api/moderation/appeals/{photo_appeal.id}/review",
            headers=normal_headers,
            json={"status": "APPROVED", "admin_response": "回覆"},
        )
        assert response.status_code == 403


# ==================== 申诉建立与照片还原测试 ====================


@pytest_asyncio.fixture
async def rejected_photo(test_db: AsyncSession, normal_user: User) -> Photo:
    """建立 normal_user 名下的驳回照片"""
    profile = Profile(
        id=uuid.uuid4(),
        user_id=normal_user.id,
        display_name="申诉测试用户",
        gender="female",
        bio="测试简介",
    )
    test_db.add(profile)
    await test_db.commit()

    photo = Photo(
        id=uuid.uuid4(),
        profile_id=profile.id,
        url=f"/uploads/photos/{normal_user.id}/rejected.jpg",
        thumbnail_url=f"/uploads/photos/{normal_user.id}/rejected_thumb.jpg",
        display_order=0,
        is_profile_picture=False,
        moderation_status="REJECTED",
        rejection_reason="仇恨言论",
        file_size=102400,
        width=800,
        height=600,
        mime_type="image/jpeg",
    )
    test_db.add(photo)
    await test_db.commit()
    await test_db.refresh(photo)
    return photo


APPEAL_REASON = "这张照片是我本人的生活照，并没有任何违规内容，请重新审视，谢谢。"


@pytest.mark.asyncio
class TestCreateAppeal:
    """POST /api/moderation/appeals 测试（防重复与归属验证）"""

    async def test_create_photo_appeal_success(
        self, client: AsyncClient, normal_headers: dict, rejected_photo: Photo
    ):
        """本人的驳回照片可以申诉"""
        response = await client.post(
            "/api/moderation/appeals",
            headers=normal_headers,
            json={
                "appeal_type": "PHOTO",
                "rejected_content": rejected_photo.url,
                "violations": '["仇恨言论"]',
                "reason": APPEAL_REASON,
            },
        )
        assert response.status_code == 201
        assert response.json()["status"] == "PENDING"

    async def test_duplicate_appeal_blocked(
        self, client: AsyncClient, normal_headers: dict, rejected_photo: Photo
    ):
        """同一内容不可重复申诉（防重复退分刷分）"""
        payload = {
            "appeal_type": "PHOTO",
            "rejected_content": rejected_photo.url,
            "violations": '["仇恨言论"]',
            "reason": APPEAL_REASON,
        }
        first = await client.post("/api/moderation/appeals", headers=normal_headers, json=payload)
        assert first.status_code == 201

        second = await client.post("/api/moderation/appeals", headers=normal_headers, json=payload)
        assert second.status_code == 400
        assert "已提出过申诉" in second.json()["detail"]

    async def test_appeal_nonexistent_photo_blocked(
        self, client: AsyncClient, normal_headers: dict
    ):
        """不存在的照片 URL 不可申诉"""
        response = await client.post(
            "/api/moderation/appeals",
            headers=normal_headers,
            json={
                "appeal_type": "PHOTO",
                "rejected_content": "/uploads/photos/nobody/ghost.jpg",
                "violations": '["垃圾内容"]',
                "reason": APPEAL_REASON,
            },
        )
        assert response.status_code == 400
        assert "只能申诉自己被驳回的照片" in response.json()["detail"]

    async def test_appeal_non_rejected_photo_blocked(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        normal_headers: dict,
        rejected_photo: Photo,
    ):
        """非驳回状态的照片不可申诉（还原后不可再申诉）"""
        rejected_photo.moderation_status = "APPROVED"
        await test_db.commit()

        response = await client.post(
            "/api/moderation/appeals",
            headers=normal_headers,
            json={
                "appeal_type": "PHOTO",
                "rejected_content": rejected_photo.url,
                "violations": '["仇恨言论"]',
                "reason": APPEAL_REASON,
            },
        )
        assert response.status_code == 400
        assert "只能申诉自己被驳回的照片" in response.json()["detail"]


@pytest.mark.asyncio
class TestAppealPhotoRestore:
    """申诉通过还原照片测试"""

    async def test_approve_restores_photo(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        normal_user: User,
        rejected_photo: Photo,
    ):
        """申诉通过：照片还原为 APPROVED、清驳回原因、补主头像、档案搬回、不清隔离档"""
        appeal = ContentAppeal(
            id=uuid.uuid4(),
            user_id=normal_user.id,
            appeal_type="PHOTO",
            rejected_content=rejected_photo.url,
            violations='["仇恨言论"]',
            reason=APPEAL_REASON,
        )
        test_db.add(appeal)
        await test_db.commit()

        with (
            patch(
                "app.services.photo_moderation.file_storage.get_quarantined_path",
                return_value="/quarantine/rejected.jpg",
            ) as mock_path,
            patch(
                "app.services.photo_moderation.file_storage.restore_photo",
                new_callable=AsyncMock,
                return_value=True,
            ) as mock_restore,
            patch("app.api.moderation.file_storage.delete_quarantined_photo") as mock_purge,
        ):
            response = await client.post(
                f"/api/moderation/appeals/{appeal.id}/review",
                headers=admin_headers,
                json={"status": "APPROVED", "admin_response": "确认为误判，照片已恢复上架"},
            )

        assert response.status_code == 200

        await test_db.refresh(rejected_photo)
        assert rejected_photo.moderation_status == "APPROVED"
        assert rejected_photo.rejection_reason is None
        # 原本没有主头像，还原的照片递补
        assert rejected_photo.is_profile_picture is True

        mock_path.assert_called_once_with(rejected_photo.url)
        mock_restore.assert_awaited_once_with(rejected_photo.url)
        mock_purge.assert_not_called()

    async def test_approve_restores_profile_completeness(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        normal_user: User,
        rejected_photo: Photo,
    ):
        """还原唯一照片后档案恢复完整（重新进入探索池）"""
        profile = await test_db.get(Profile, rejected_photo.profile_id)
        tags = [InterestTag(name=f"还原测试-{i}", category="lifestyle") for i in range(3)]
        test_db.add_all(tags)
        await test_db.commit()
        await test_db.refresh(profile, ["interests"])
        profile.interests.extend(tags)
        profile.is_complete = False
        await test_db.commit()

        appeal = ContentAppeal(
            id=uuid.uuid4(),
            user_id=normal_user.id,
            appeal_type="PHOTO",
            rejected_content=rejected_photo.url,
            violations='["仇恨言论"]',
            reason=APPEAL_REASON,
        )
        test_db.add(appeal)
        await test_db.commit()

        with (
            patch(
                "app.services.photo_moderation.file_storage.get_quarantined_path",
                return_value="/quarantine/rejected.jpg",
            ),
            patch(
                "app.services.photo_moderation.file_storage.restore_photo",
                new_callable=AsyncMock,
                return_value=True,
            ),
        ):
            response = await client.post(
                f"/api/moderation/appeals/{appeal.id}/review",
                headers=admin_headers,
                json={"status": "APPROVED", "admin_response": "确认为误判，照片已恢复上架"},
            )

        assert response.status_code == 200
        await test_db.refresh(profile)
        assert profile.is_complete is True

    async def test_approve_not_owned_photo_no_restore(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        admin_user: User,
        rejected_photo: Photo,
    ):
        """申诉人非照片拥有者：不还原、也不动他人的隔离档"""
        appeal = ContentAppeal(
            id=uuid.uuid4(),
            user_id=admin_user.id,  # 申诉人不是照片拥有者
            appeal_type="PHOTO",
            rejected_content=rejected_photo.url,
            violations='["仇恨言论"]',
            reason=APPEAL_REASON,
        )
        test_db.add(appeal)
        await test_db.commit()

        with (
            # 隔离档存在，确保挡下还原的是归属检查而非档案遗失
            patch(
                "app.services.photo_moderation.file_storage.get_quarantined_path",
                return_value="/quarantine/rejected.jpg",
            ),
            patch(
                "app.services.photo_moderation.file_storage.restore_photo",
                new_callable=AsyncMock,
            ) as mock_restore,
            patch("app.api.moderation.file_storage.delete_quarantined_photo") as mock_purge,
        ):
            response = await client.post(
                f"/api/moderation/appeals/{appeal.id}/review",
                headers=admin_headers,
                json={"status": "APPROVED", "admin_response": "测试用归属不符情境回覆"},
            )

        assert response.status_code == 200

        await test_db.refresh(rejected_photo)
        assert rejected_photo.moderation_status == "REJECTED"
        mock_restore.assert_not_awaited()
        mock_purge.assert_not_called()

    async def test_approve_quarantine_file_missing_no_restore(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_headers: dict,
        normal_user: User,
        rejected_photo: Photo,
    ):
        """隔离档不存在：不改状态（避免公开面出现破图），也不清档"""
        appeal = ContentAppeal(
            id=uuid.uuid4(),
            user_id=normal_user.id,
            appeal_type="PHOTO",
            rejected_content=rejected_photo.url,
            violations='["仇恨言论"]',
            reason=APPEAL_REASON,
        )
        test_db.add(appeal)
        await test_db.commit()

        with (
            patch(
                "app.services.photo_moderation.file_storage.get_quarantined_path",
                return_value=None,
            ),
            patch("app.api.moderation.file_storage.delete_quarantined_photo") as mock_purge,
        ):
            response = await client.post(
                f"/api/moderation/appeals/{appeal.id}/review",
                headers=admin_headers,
                json={"status": "APPROVED", "admin_response": "测试用隔离档遗失情境回覆"},
            )

        assert response.status_code == 200

        await test_db.refresh(rejected_photo)
        assert rejected_photo.moderation_status == "REJECTED"
        mock_purge.assert_not_called()
