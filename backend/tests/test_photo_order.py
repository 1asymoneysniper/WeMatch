"""照片排序与主头像设定 API 测试"""

import io
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import Photo


def create_test_image():
    """创建一个有效的测试 JPEG 图片"""
    img = Image.new("RGB", (800, 600), color="red")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer


@pytest.fixture
def mock_file_storage():
    """Mock 档案储存服务"""
    with patch("app.api.profile.file_storage") as mock:
        # save_photo 返回 (photo_id, photo_url, thumbnail_url)
        mock.save_photo = AsyncMock(
            return_value=(
                str(uuid.uuid4()),
                "/uploads/photos/test/test.jpg",
                "/uploads/photos/test/test_thumb.jpg",
            )
        )
        mock.delete_photo = AsyncMock(return_value=True)
        yield mock


async def create_profile_with_photos(
    client: AsyncClient, headers: dict, mock_file_storage, num_photos: int = 3
) -> list[str]:
    """建立 Profile 并上传指定数量的照片

    Returns:
        list[str]: 按 display_order 排序的照片 ID 列表
    """
    # 建立 Profile
    profile_data = {"display_name": "测试用户", "gender": "male", "bio": "测试个人简介"}
    resp = await client.post("/api/profile", json=profile_data, headers=headers)
    assert resp.status_code == 201

    # 上传照片
    photo_ids = []
    for i in range(num_photos):
        # 使用有效的 JPEG 图片
        file_content = create_test_image()
        files = {"file": (f"test_{i}.jpg", file_content, "image/jpeg")}
        resp = await client.post("/api/profile/photos", files=files, headers=headers)
        assert resp.status_code == 201
        photo_ids.append(resp.json()["id"])

    return photo_ids


class TestReorderPhotos:
    """照片排序测试"""

    @pytest.mark.asyncio
    async def test_reorder_photos_success(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """正常排序：反转照片顺序"""
        # 建立 3 张照片
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )

        # 反转顺序
        new_order = list(reversed(photo_ids))
        resp = await client.put(
            "/api/profile/photos/order", json={"photo_ids": new_order}, headers=auth_headers
        )

        assert resp.status_code == 200
        result = resp.json()
        assert len(result) == 3

        # 验证顺序已更新
        for i, photo in enumerate(result):
            assert photo["id"] == new_order[i]
            assert photo["display_order"] == i

    @pytest.mark.asyncio
    async def test_reorder_photos_partial_swap(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """正常排序：交换前两张照片"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )

        # 交换前两张
        new_order = [photo_ids[1], photo_ids[0], photo_ids[2]]
        resp = await client.put(
            "/api/profile/photos/order", json={"photo_ids": new_order}, headers=auth_headers
        )

        assert resp.status_code == 200
        result = resp.json()
        assert result[0]["id"] == photo_ids[1]
        assert result[1]["id"] == photo_ids[0]
        assert result[2]["id"] == photo_ids[2]

    @pytest.mark.asyncio
    async def test_reorder_photos_invalid_count(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """错误：照片数量不符"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )

        # 只传 2 张照片 ID
        resp = await client.put(
            "/api/profile/photos/order", json={"photo_ids": photo_ids[:2]}, headers=auth_headers
        )

        assert resp.status_code == 400
        assert "数量不符" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_reorder_photos_invalid_id(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """错误：传入不存在的照片 ID"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=2
        )

        # 替换一个 ID 为假的
        fake_id = str(uuid.uuid4())
        resp = await client.put(
            "/api/profile/photos/order",
            json={"photo_ids": [photo_ids[0], fake_id]},
            headers=auth_headers,
        )

        assert resp.status_code == 400
        assert "不存在或不属于此用户" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_reorder_photos_duplicate_id(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """错误：传入重复的照片 ID"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=2
        )

        # 重复传入同一个 ID
        resp = await client.put(
            "/api/profile/photos/order",
            json={"photo_ids": [photo_ids[0], photo_ids[0]]},
            headers=auth_headers,
        )

        assert resp.status_code == 400
        assert "重复" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_reorder_photos_unauthorized(self, client: AsyncClient):
        """错误：未登入"""
        resp = await client.put(
            "/api/profile/photos/order", json={"photo_ids": [str(uuid.uuid4())]}
        )

        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_reorder_photos_no_profile(self, client: AsyncClient, auth_headers: dict):
        """错误：无 Profile"""
        resp = await client.put(
            "/api/profile/photos/order",
            json={"photo_ids": [str(uuid.uuid4())]},
            headers=auth_headers,
        )

        assert resp.status_code == 404
        assert "个人档案不存在" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_reorder_single_photo(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """边界：只有一张照片时也能正常排序"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=1
        )

        resp = await client.put(
            "/api/profile/photos/order", json={"photo_ids": photo_ids}, headers=auth_headers
        )

        assert resp.status_code == 200
        result = resp.json()
        assert len(result) == 1
        assert result[0]["id"] == photo_ids[0]

    @pytest.mark.asyncio
    async def test_order_persists_after_fetch(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """验证：排序后重新取得 Profile 顺序正确"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )

        # 反转顺序
        new_order = list(reversed(photo_ids))
        await client.put(
            "/api/profile/photos/order", json={"photo_ids": new_order}, headers=auth_headers
        )

        # 重新取得 Profile
        resp = await client.get("/api/profile", headers=auth_headers)
        assert resp.status_code == 200

        photos = resp.json()["photos"]
        for i, photo in enumerate(photos):
            assert photo["id"] == new_order[i]
            assert photo["display_order"] == i


async def approve_photos(test_db: AsyncSession, photo_ids: list[str]):
    """将指定照片设为已审核通过"""
    for photo_id in photo_ids:
        result = await test_db.execute(select(Photo).where(Photo.id == uuid.UUID(photo_id)))
        photo = result.scalar_one_or_none()
        if photo:
            photo.moderation_status = "APPROVED"
    await test_db.commit()


class TestSetProfilePicture:
    """设定主头像测试"""

    @pytest.mark.asyncio
    async def test_set_profile_picture_success(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage, test_db: AsyncSession
    ):
        """正常设定主头像：将第二张照片设为主头像"""
        # 建立 3 张照片
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )

        # 将所有照片设为已审核通过
        await approve_photos(test_db, photo_ids)

        # 将第二张照片设为主头像
        resp = await client.put(f"/api/profile/photos/{photo_ids[1]}/primary", headers=auth_headers)

        assert resp.status_code == 200
        result = resp.json()
        assert result["id"] == photo_ids[1]
        assert result["is_profile_picture"] is True
        assert result["display_order"] == 0  # 应该移到第一位

    @pytest.mark.asyncio
    async def test_set_profile_picture_reorders(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage, test_db: AsyncSession
    ):
        """验证设定主头像后顺序调整正确"""
        # 建立 3 张照片：[0, 1, 2]
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )
        await approve_photos(test_db, photo_ids)

        # 将第三张（index=2）设为主头像
        await client.put(f"/api/profile/photos/{photo_ids[2]}/primary", headers=auth_headers)

        # 取得 Profile 验证顺序
        resp = await client.get("/api/profile", headers=auth_headers)
        assert resp.status_code == 200

        photos = resp.json()["photos"]
        # 新顺序应为 [photo_ids[2], photo_ids[0], photo_ids[1]]
        assert photos[0]["id"] == photo_ids[2]
        assert photos[0]["display_order"] == 0
        assert photos[0]["is_profile_picture"] is True

        assert photos[1]["id"] == photo_ids[0]
        assert photos[1]["display_order"] == 1

        assert photos[2]["id"] == photo_ids[1]
        assert photos[2]["display_order"] == 2

    @pytest.mark.asyncio
    async def test_set_profile_picture_pending_photo(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """待审核 (PENDING) 照片允许设为主头像（巡逻制：先上架、事后审核）"""
        # 建立照片（预设为 PENDING 状态）
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=2
        )

        # 将 PENDING 照片设为主头像
        resp = await client.put(f"/api/profile/photos/{photo_ids[1]}/primary", headers=auth_headers)

        assert resp.status_code == 200
        result = resp.json()
        assert result["is_profile_picture"] is True
        assert result["display_order"] == 0

    @pytest.mark.asyncio
    async def test_set_profile_picture_rejected_photo(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage, test_db: AsyncSession
    ):
        """错误：被拒绝的照片不能设为主头像"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=2
        )

        # 将第二张照片设为 REJECTED
        result = await test_db.execute(select(Photo).where(Photo.id == uuid.UUID(photo_ids[1])))
        photo = result.scalar_one()
        photo.moderation_status = "REJECTED"
        await test_db.commit()

        # 尝试将 REJECTED 照片设为主头像
        resp = await client.put(f"/api/profile/photos/{photo_ids[1]}/primary", headers=auth_headers)

        assert resp.status_code == 400
        assert "驳回" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_set_profile_picture_invalid_id(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage
    ):
        """错误：照片 ID 不存在"""
        # 建立 Profile
        await create_profile_with_photos(client, auth_headers, mock_file_storage, num_photos=1)

        # 使用不存在的照片 ID
        fake_id = str(uuid.uuid4())
        resp = await client.put(f"/api/profile/photos/{fake_id}/primary", headers=auth_headers)

        assert resp.status_code == 404
        assert "不存在或不属于此用户" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_set_profile_picture_unauthorized(self, client: AsyncClient):
        """错误：未登入"""
        fake_id = str(uuid.uuid4())
        resp = await client.put(f"/api/profile/photos/{fake_id}/primary")

        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_set_profile_picture_no_profile(self, client: AsyncClient, auth_headers: dict):
        """错误：无 Profile"""
        fake_id = str(uuid.uuid4())
        resp = await client.put(f"/api/profile/photos/{fake_id}/primary", headers=auth_headers)

        assert resp.status_code == 404
        assert "个人档案不存在" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_set_profile_picture_already_primary(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage, test_db: AsyncSession
    ):
        """边界：将已是主头像的照片再次设定"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=2
        )
        await approve_photos(test_db, photo_ids)

        # 第一张照片预设就是主头像，将其再次设为主头像
        resp = await client.put(f"/api/profile/photos/{photo_ids[0]}/primary", headers=auth_headers)

        assert resp.status_code == 200
        result = resp.json()
        assert result["id"] == photo_ids[0]
        assert result["is_profile_picture"] is True
        assert result["display_order"] == 0  # 顺序不变

    @pytest.mark.asyncio
    async def test_set_profile_picture_persists_after_fetch(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage, test_db: AsyncSession
    ):
        """验证：设定后重新取得 Profile 主头像正确"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )
        await approve_photos(test_db, photo_ids)

        # 将第三张设为主头像
        await client.put(f"/api/profile/photos/{photo_ids[2]}/primary", headers=auth_headers)

        # 重新取得 Profile
        resp = await client.get("/api/profile", headers=auth_headers)
        assert resp.status_code == 200

        photos = resp.json()["photos"]
        # 主头像应该在第一位
        assert photos[0]["id"] == photo_ids[2]
        assert photos[0]["is_profile_picture"] is True

        # 其他照片不是主头像
        assert photos[1]["is_profile_picture"] is False
        assert photos[2]["is_profile_picture"] is False


class TestDeletePrimaryPhotoReassign:
    """删除主头像后的递补测试"""

    @pytest.mark.asyncio
    async def test_delete_non_first_primary_reassigns(
        self, client: AsyncClient, auth_headers: dict, mock_file_storage, test_db: AsyncSession
    ):
        """主头像不在第一位时（驳回递补造成），删除它仍会递补主头像"""
        photo_ids = await create_profile_with_photos(
            client, auth_headers, mock_file_storage, num_photos=3
        )

        # 模拟「主头像被驳回后递补」的状态：
        # photo0 (order 0) REJECTED 且非主头像、photo1 (order 1) 为主头像
        result = await test_db.execute(select(Photo).where(Photo.id == uuid.UUID(photo_ids[0])))
        photo0 = result.scalar_one()
        photo0.moderation_status = "REJECTED"
        photo0.is_profile_picture = False

        result = await test_db.execute(select(Photo).where(Photo.id == uuid.UUID(photo_ids[1])))
        photo1 = result.scalar_one()
        photo1.is_profile_picture = True
        await test_db.commit()

        # 删除 order 1 的主头像
        resp = await client.delete(f"/api/profile/photos/{photo_ids[1]}", headers=auth_headers)
        assert resp.status_code == 204

        # 剩余唯一未被驳回的 photo2 应递补为主头像
        result = await test_db.execute(select(Photo).where(Photo.id == uuid.UUID(photo_ids[2])))
        photo2 = result.scalar_one()
        await test_db.refresh(photo2)
        assert photo2.is_profile_picture is True
