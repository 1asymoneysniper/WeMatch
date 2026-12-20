"""照片审核 API 测试"""

import io
import uuid
from datetime import UTC, date, datetime
from unittest.mock import patch

import pytest
import pytest_asyncio
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.profile import Photo, Profile
from app.models.user import User

# ========== Fixtures ==========


@pytest_asyncio.fixture
async def test_user(test_db: AsyncSession):
    """建立测试用户"""
    user = User(
        id=uuid.uuid4(),
        email="user@example.com",
        password_hash="$2b$12$dummy_hash",
        date_of_birth=date(1995, 1, 1),
        is_active=True,
        email_verified=True,
        trust_score=50,
    )
    test_db.add(user)
    await test_db.commit()
    await test_db.refresh(user)
    return user


@pytest_asyncio.fixture
async def admin_user(test_db: AsyncSession):
    """建立管理员用户"""
    admin = User(
        id=uuid.uuid4(),
        email="admin@example.com",
        password_hash="$2b$12$dummy_hash",
        date_of_birth=date(1990, 1, 1),
        is_active=True,
        email_verified=True,
        is_admin=True,
        trust_score=100,
    )
    test_db.add(admin)
    await test_db.commit()
    await test_db.refresh(admin)
    return admin


@pytest_asyncio.fixture
async def test_profile(test_db: AsyncSession, test_user: User):
    """建立测试个人档案"""
    profile = Profile(
        id=uuid.uuid4(),
        user_id=test_user.id,
        display_name="测试用户",
        gender="male",
        bio="测试简介",
    )
    test_db.add(profile)
    await test_db.commit()
    await test_db.refresh(profile)
    return profile


@pytest_asyncio.fixture
async def pending_photo(test_db: AsyncSession, test_profile: Profile):
    """建立待审核照片"""
    photo = Photo(
        id=uuid.uuid4(),
        profile_id=test_profile.id,
        url="/uploads/photos/test/pending.jpg",
        thumbnail_url="/uploads/photos/test/pending_thumb.jpg",
        display_order=0,
        is_profile_picture=True,
        moderation_status="PENDING",
        file_size=102400,
        width=800,
        height=600,
        mime_type="image/jpeg",
    )
    test_db.add(photo)
    await test_db.commit()
    await test_db.refresh(photo)
    return photo


@pytest.fixture
def user_token(test_user: User):
    """一般用户 Token"""
    return create_access_token(data={"sub": str(test_user.id)})


@pytest.fixture
def admin_token(admin_user: User):
    """管理员 Token"""
    return create_access_token(data={"sub": str(admin_user.id)})


@pytest.fixture
def sample_image_bytes():
    """产生测试用 JPEG 图片"""
    img = Image.new("RGB", (800, 600), color="blue")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer.read()


# ========== API Tests ==========


@pytest.mark.asyncio
class TestPhotoModerationAPIPermissions:
    """照片审核 API 权限测试"""

    async def test_get_pending_photos_requires_admin(self, client: AsyncClient, user_token: str):
        """测试：一般用户无法存取待审核照片列表"""
        response = await client.get(
            "/api/admin/photos/pending", headers={"Authorization": f"Bearer {user_token}"}
        )
        assert response.status_code == 403
        assert response.json()["detail"] == "需要管理员权限"

    async def test_get_pending_photos_requires_auth(self, client: AsyncClient):
        """测试：未认证无法存取待审核照片列表"""
        response = await client.get("/api/admin/photos/pending")
        assert response.status_code == 401

    async def test_review_photo_requires_admin(
        self, client: AsyncClient, user_token: str, pending_photo: Photo
    ):
        """测试：一般用户无法审核照片"""
        response = await client.post(
            f"/api/admin/photos/{pending_photo.id}/review",
            headers={"Authorization": f"Bearer {user_token}"},
            json={"status": "APPROVED"},
        )
        assert response.status_code == 403


@pytest.mark.asyncio
class TestGetPendingPhotosAPI:
    """取得待审核照片 API 测试"""

    async def test_get_pending_photos_success(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：管理员成功取得待审核照片"""
        response = await client.get(
            "/api/admin/photos/pending", headers={"Authorization": f"Bearer {admin_token}"}
        )

        assert response.status_code == 200
        data = response.json()
        assert "photos" in data
        assert "total" in data
        assert data["total"] >= 1

    async def test_get_pending_photos_with_pagination(self, client: AsyncClient, admin_token: str):
        """测试：分页功能"""
        response = await client.get(
            "/api/admin/photos/pending?page=1&page_size=10",
            headers={"Authorization": f"Bearer {admin_token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["page"] == 1
        assert data["page_size"] == 10

    async def test_get_pending_photos_with_status_filter(
        self, client: AsyncClient, admin_token: str
    ):
        """测试：状态筛选"""
        response = await client.get(
            "/api/admin/photos/pending?status=PENDING",
            headers={"Authorization": f"Bearer {admin_token}"},
        )

        assert response.status_code == 200

    async def test_page_and_status_are_applied(
        self, client: AsyncClient, test_db: AsyncSession, admin_token: str, test_profile: Profile
    ):
        """分页参数与状态筛选确实传给查询（不只是原样回传）"""
        photos = [
            Photo(
                profile_id=test_profile.id,
                url=f"/uploads/photos/test/{status.lower()}{i}.jpg",
                display_order=i,
                moderation_status=status,
                created_at=datetime(2026, 1, 1, i, tzinfo=UTC),
            )
            for i, status in enumerate(["PENDING", "PENDING", "PENDING", "APPROVED"])
        ]
        test_db.add_all(photos)
        await test_db.commit()
        headers = {"Authorization": f"Bearer {admin_token}"}

        page2 = (
            await client.get("/api/admin/photos/pending?page=2&page_size=2", headers=headers)
        ).json()
        approved = (
            await client.get("/api/admin/photos/pending?status=APPROVED", headers=headers)
        ).json()

        assert (page2["total"], [p["id"] for p in page2["photos"]]) == (3, [str(photos[2].id)])
        assert (approved["total"], [p["id"] for p in approved["photos"]]) == (
            1,
            [str(photos[3].id)],
        )


@pytest.mark.asyncio
class TestGetPhotoStatsAPI:
    """照片统计 API 测试"""

    async def test_get_photo_stats_success(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：成功取得统计数据"""
        response = await client.get(
            "/api/admin/photos/stats", headers={"Authorization": f"Bearer {admin_token}"}
        )

        assert response.status_code == 200
        data = response.json()
        assert "total_photos" in data
        assert "pending_photos" in data
        assert "approved_photos" in data
        assert "rejected_photos" in data
        assert "today_pending" in data
        assert "today_reviewed" in data


@pytest.mark.asyncio
class TestGetPhotoDetailAPI:
    """照片详情 API 测试"""

    async def test_get_photo_detail_success(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：成功取得照片详情"""
        response = await client.get(
            f"/api/admin/photos/{pending_photo.id}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(pending_photo.id)
        assert data["moderation_status"] == "PENDING"

    async def test_get_photo_detail_not_found(self, client: AsyncClient, admin_token: str):
        """测试：照片不存在"""
        fake_id = uuid.uuid4()
        response = await client.get(
            f"/api/admin/photos/{fake_id}", headers={"Authorization": f"Bearer {admin_token}"}
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "照片不存在"

    async def test_get_photo_detail_invalid_id(self, client: AsyncClient, admin_token: str):
        """测试：无效照片 ID"""
        response = await client.get(
            "/api/admin/photos/invalid-uuid", headers={"Authorization": f"Bearer {admin_token}"}
        )

        # FastAPI 使用 UUID 类型注解，无效 UUID 会返回 422 Validation Error
        assert response.status_code == 422


@pytest.mark.asyncio
class TestReviewPhotoAPI:
    """审核照片 API 测试"""

    async def test_approve_photo_success(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：成功批准照片"""
        response = await client.post(
            f"/api/admin/photos/{pending_photo.id}/review",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "APPROVED"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["status"] == "APPROVED"

    async def test_reject_photo_with_reason_success(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：成功拒绝照片（附原因）"""
        response = await client.post(
            f"/api/admin/photos/{pending_photo.id}/review",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "REJECTED", "rejection_reason": "照片包含不当内容"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["status"] == "REJECTED"

    async def test_reject_photo_without_reason_fails(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：拒绝照片未提供原因应失败"""
        response = await client.post(
            f"/api/admin/photos/{pending_photo.id}/review",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "REJECTED"},
        )

        assert response.status_code == 400
        assert response.json()["detail"] == "拒绝照片时必须提供原因"

    async def test_review_photo_invalid_status(
        self, client: AsyncClient, admin_token: str, pending_photo: Photo
    ):
        """测试：无效审核状态"""
        response = await client.post(
            f"/api/admin/photos/{pending_photo.id}/review",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "INVALID"},
        )

        assert response.status_code == 422  # Pydantic validation error

    async def test_review_nonexistent_photo(self, client: AsyncClient, admin_token: str):
        """测试：审核不存在的照片"""
        fake_id = uuid.uuid4()
        response = await client.post(
            f"/api/admin/photos/{fake_id}/review",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "APPROVED"},
        )

        assert response.status_code == 400
        assert response.json()["detail"] == "照片不存在"

    async def test_review_records_admin_and_returns_photo_id(
        self,
        client: AsyncClient,
        test_db: AsyncSession,
        admin_user: User,
        admin_token: str,
        pending_photo: Photo,
    ):
        response = await client.post(
            f"/api/admin/photos/{pending_photo.id}/review",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "APPROVED"},
        )

        assert response.json() == {
            "success": True,
            "message": "审核完成",
            "photo_id": str(pending_photo.id),
            "status": "APPROVED",
        }
        await test_db.refresh(pending_photo)
        assert pending_photo.reviewed_by == admin_user.id


@pytest.mark.asyncio
class TestPhotoUploadWithModeration:
    """照片上传审核状态测试"""

    async def test_uploaded_photo_has_pending_status(
        self,
        client: AsyncClient,
        test_user: User,
        test_profile: Profile,
        user_token: str,
        sample_image_bytes,
    ):
        """测试：上传的照片状态为 PENDING"""
        with patch("app.services.file_storage.file_storage.save_photo") as mock_save:
            mock_save.return_value = (
                str(uuid.uuid4()),
                "/uploads/photos/test/new.jpg",
                "/uploads/photos/test/new_thumb.jpg",
            )

            response = await client.post(
                "/api/profile/photos",
                headers={"Authorization": f"Bearer {user_token}"},
                files={"file": ("test.jpg", io.BytesIO(sample_image_bytes), "image/jpeg")},
            )

            assert response.status_code == 201
            data = response.json()
            assert data["moderation_status"] == "PENDING"


@pytest.mark.asyncio
class TestQuarantinePhotoAPI:
    """隔离照片检视端点测试（申诉审阅用）"""

    async def test_get_quarantined_photo_requires_admin(self, client: AsyncClient, user_token: str):
        """测试：一般用户无法检视隔离照片"""
        response = await client.get(
            "/api/admin/photos/quarantine/some-user/photo.jpg",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        assert response.status_code == 403

    async def test_get_quarantined_photo_requires_auth(self, client: AsyncClient):
        """测试：未认证无法检视隔离照片"""
        response = await client.get("/api/admin/photos/quarantine/some-user/photo.jpg")
        assert response.status_code == 401

    async def test_get_quarantined_photo_success(
        self, client: AsyncClient, admin_token: str, sample_image_bytes, tmp_path
    ):
        """测试：管理员可取得隔离中的照片"""
        quarantined_file = tmp_path / "photo.jpg"
        quarantined_file.write_bytes(sample_image_bytes)

        with patch(
            "app.api.photo_moderation.file_storage.get_quarantined_path",
            return_value=quarantined_file,
        ) as mock_path:
            response = await client.get(
                "/api/admin/photos/quarantine/some-user/photo.jpg",
                headers={"Authorization": f"Bearer {admin_token}"},
            )

        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.content == sample_image_bytes
        mock_path.assert_called_once_with("/uploads/photos/some-user/photo.jpg")

    async def test_get_quarantined_photo_not_found(self, client: AsyncClient, admin_token: str):
        """测试：隔离照片不存在（已清除或路径无效）回 404"""
        with patch(
            "app.api.photo_moderation.file_storage.get_quarantined_path",
            return_value=None,
        ):
            response = await client.get(
                "/api/admin/photos/quarantine/some-user/gone.jpg",
                headers={"Authorization": f"Bearer {admin_token}"},
            )

        assert response.status_code == 404
        assert response.json()["detail"] == "隔离照片不存在"
