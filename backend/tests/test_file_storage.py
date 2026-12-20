"""档案储存服务测试"""

import asyncio
import io
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from app.core.config import settings
from app.services.file_storage import FileStorageService


@pytest.fixture
def temp_upload_dir():
    """建立临时上传目录"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    # 清理（隔离目录是上传目录的同层 sibling，需一并清除）
    shutil.rmtree(temp_dir, ignore_errors=True)
    shutil.rmtree(f"{temp_dir}_quarantine", ignore_errors=True)


@pytest.fixture
def storage_service(temp_upload_dir):
    """建立使用临时目录的储存服务"""
    with patch.object(settings, "UPLOAD_DIR", temp_upload_dir):
        service = FileStorageService()
        yield service


@pytest.fixture
def sample_image_bytes():
    """产生测试用 JPEG 图片"""
    img = Image.new("RGB", (800, 600), color="red")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer.read()


@pytest.fixture
def large_image_bytes():
    """产生大型测试图片（超过 1200x1200）"""
    img = Image.new("RGB", (2000, 1500), color="blue")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer.read()


@pytest.fixture
def exif_image_bytes():
    """产生带 EXIF 的测试图片（Orientation=6、设备资讯、GPS 座标）"""
    img = Image.new("RGB", (800, 600), color="green")
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: Rotate 90 CW（显示时需转正为 600x800）
    exif[0x010F] = "TestPhone"  # Make（设备资讯）
    exif[0x8825] = {  # GPSInfo（隐私敏感）
        1: "N",
        2: (25.0, 2.0, 0.0),  # 纬度
        3: "E",
        4: (121.0, 31.0, 0.0),  # 经度
    }
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", exif=exif)
    buffer.seek(0)
    return buffer.read()


@pytest.fixture
def png_image_bytes():
    """产生测试用 PNG 图片（含透明通道）"""
    img = Image.new("RGBA", (400, 400), color=(255, 0, 0, 128))
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer.read()


class TestFileStorageService:
    """档案储存服务单元测试"""

    def test_init_creates_directories(self, temp_upload_dir):
        """测试初始化时建立必要目录"""
        with patch.object(settings, "UPLOAD_DIR", temp_upload_dir):
            service = FileStorageService()

            assert service.upload_dir.exists()
            assert service.photos_dir.exists()

    def test_get_user_photo_dir_creates_directory(self, storage_service, temp_upload_dir):
        """测试取得使用者目录时会自动建立"""
        user_id = "test-user-123"
        user_dir = storage_service._get_user_photo_dir(user_id)

        expected_path = Path(temp_upload_dir) / "photos" / user_id
        assert user_dir == expected_path
        assert user_dir.exists()

    def test_get_file_extension_from_content_type(self, storage_service):
        """测试从 content_type 取得副档名"""
        assert storage_service._get_file_extension("test.jpg", "image/jpeg") == "jpg"
        assert storage_service._get_file_extension("test.png", "image/png") == "png"
        assert storage_service._get_file_extension("test.gif", "image/gif") == "gif"
        assert storage_service._get_file_extension("test.webp", "image/webp") == "webp"

    def test_get_file_extension_from_filename(self, storage_service):
        """测试从档名取得副档名（当 content_type 无效时）"""
        assert storage_service._get_file_extension("photo.jpg", "application/octet-stream") == "jpg"
        assert storage_service._get_file_extension("photo.png", "unknown") == "png"

    def test_get_file_extension_default(self, storage_service):
        """测试预设副档名"""
        assert storage_service._get_file_extension("noext", "unknown") == "jpg"
        assert storage_service._get_file_extension("", "") == "jpg"


class TestImageValidation:
    """图片验证测试"""

    def test_validate_image_valid_jpeg(self, storage_service):
        """测试有效的 JPEG 图片"""
        error = storage_service.validate_image("image/jpeg", 1024 * 1024)  # 1MB
        assert error is None

    def test_validate_image_valid_png(self, storage_service):
        """测试有效的 PNG 图片"""
        error = storage_service.validate_image("image/png", 2 * 1024 * 1024)  # 2MB
        assert error is None

    def test_validate_image_invalid_type(self, storage_service):
        """测试无效的档案类型"""
        error = storage_service.validate_image("application/pdf", 1024)
        assert error is not None
        assert "不支援" in error

    def test_validate_image_too_large(self, storage_service):
        """测试档案过大"""
        error = storage_service.validate_image("image/jpeg", 10 * 1024 * 1024)  # 10MB
        assert error is not None
        assert "过大" in error

    def test_validate_image_empty_file(self, storage_service):
        """测试空档案"""
        error = storage_service.validate_image("image/jpeg", 0)
        assert error is not None
        assert "空" in error

    def test_validate_image_text_file(self, storage_service):
        """测试文字档案"""
        error = storage_service.validate_image("text/plain", 100)
        assert error is not None


class TestImageProcessing:
    """图片处理测试"""

    def test_process_image_resize(self, storage_service, large_image_bytes):
        """测试图片缩放"""
        processed = storage_service._process_image(large_image_bytes, (1200, 1200))

        # 验证处理后的图片
        img = Image.open(io.BytesIO(processed))
        assert img.width <= 1200
        assert img.height <= 1200

    def test_process_image_keeps_smaller(self, storage_service, sample_image_bytes):
        """测试小于最大尺寸的图片不会放大"""
        processed = storage_service._process_image(sample_image_bytes, (1200, 1200))

        img = Image.open(io.BytesIO(processed))
        # 原始 800x600，不应该被放大
        assert img.width <= 800
        assert img.height <= 600

    def test_process_image_converts_to_rgb(self, storage_service, png_image_bytes):
        """测试 RGBA 转换为 RGB"""
        processed = storage_service._process_image(png_image_bytes, (1200, 1200))

        img = Image.open(io.BytesIO(processed))
        assert img.mode == "RGB"

    def test_create_thumbnail_square(self, storage_service, sample_image_bytes):
        """测试缩图为正方形"""
        thumbnail = storage_service._create_thumbnail(sample_image_bytes)

        img = Image.open(io.BytesIO(thumbnail))
        assert img.width == img.height  # 正方形
        assert img.width <= 200

    def test_create_thumbnail_center_crop(self, storage_service, large_image_bytes):
        """测试缩图中心裁切"""
        thumbnail = storage_service._create_thumbnail(large_image_bytes)

        img = Image.open(io.BytesIO(thumbnail))
        assert img.width == 200
        assert img.height == 200


class TestExifHandling:
    """EXIF 元资料处理测试（隐私保护）"""

    def test_process_image_strips_exif(self, storage_service, exif_image_bytes):
        """测试处理后的图片不含任何 EXIF（GPS、设备资讯）"""
        processed = storage_service._process_image(exif_image_bytes, (1200, 1200))

        img = Image.open(io.BytesIO(processed))
        assert dict(img.getexif()) == {}

    def test_process_image_applies_orientation(self, storage_service, exif_image_bytes):
        """测试去除 EXIF 前先套用 Orientation（避免照片横躺）"""
        processed = storage_service._process_image(exif_image_bytes, (1200, 1200))

        img = Image.open(io.BytesIO(processed))
        # 原始 800x600 + Orientation=6（旋转 90 度）→ 600x800
        assert (img.width, img.height) == (600, 800)

    def test_create_thumbnail_strips_exif(self, storage_service, exif_image_bytes):
        """测试缩图不含任何 EXIF"""
        thumbnail = storage_service._create_thumbnail(exif_image_bytes)

        img = Image.open(io.BytesIO(thumbnail))
        assert dict(img.getexif()) == {}

    @pytest.mark.asyncio
    async def test_save_photo_strips_exif(self, storage_service, exif_image_bytes, temp_upload_dir):
        """测试储存的主图与缩图都不含 EXIF（端到端）"""
        user_id = "exif-user"

        photo_id, _, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=exif_image_bytes,
            filename="with_gps.jpg",
            content_type="image/jpeg",
        )

        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        thumbnail_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}_thumb.jpg"

        with open(photo_path, "rb") as f:
            assert dict(Image.open(f).getexif()) == {}

        with open(thumbnail_path, "rb") as f:
            assert dict(Image.open(f).getexif()) == {}

    @pytest.mark.asyncio
    async def test_save_chat_image_returns_transposed_dimensions(
        self, storage_service, exif_image_bytes
    ):
        """测试聊天图片回传的尺寸与转正后的实际储存尺寸一致"""
        _, _, _, width, height, is_gif = await storage_service.save_chat_image(
            match_id="match-exif",
            user_id="exif-user",
            file_content=exif_image_bytes,
            filename="with_gps.jpg",
            content_type="image/jpeg",
        )

        # 原始 800x600 + Orientation=6 → 转正后 600x800
        assert (width, height) == (600, 800)
        assert is_gif is False


class TestSavePhoto:
    """照片储存测试"""

    @pytest.mark.asyncio
    async def test_save_photo_creates_files(
        self, storage_service, sample_image_bytes, temp_upload_dir
    ):
        """测试储存照片会建立主图和缩图"""
        user_id = "user-123"

        photo_id, photo_url, thumbnail_url = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="test.jpg",
            content_type="image/jpeg",
        )

        # 验证回传值
        assert photo_id is not None
        assert f"/uploads/photos/{user_id}/" in photo_url
        assert f"/uploads/photos/{user_id}/" in thumbnail_url
        assert "_thumb" in thumbnail_url

        # 验证档案存在
        photo_path = Path(temp_upload_dir) / photo_url.removeprefix("/uploads/")  # noqa: B005
        thumbnail_path = Path(temp_upload_dir) / thumbnail_url.removeprefix("/uploads/")  # noqa: B005

        # 由于路径是 /uploads/photos/... 而 temp_dir 不包含 uploads
        # 需要调整路径
        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        thumbnail_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}_thumb.jpg"

        assert photo_path.exists()
        assert thumbnail_path.exists()

    @pytest.mark.asyncio
    async def test_save_photo_processes_image(
        self, storage_service, large_image_bytes, temp_upload_dir
    ):
        """测试储存照片时会处理图片"""
        user_id = "user-456"

        photo_id, photo_url, thumbnail_url = await storage_service.save_photo(
            user_id=user_id,
            file_content=large_image_bytes,
            filename="large.jpg",
            content_type="image/jpeg",
        )

        # 读取储存的主图
        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        with open(photo_path, "rb") as f:
            saved_image = Image.open(f)
            # 确认已缩小
            assert saved_image.width <= 1200
            assert saved_image.height <= 1200

    @pytest.mark.asyncio
    async def test_save_photo_unique_ids(self, storage_service, sample_image_bytes):
        """测试每次储存产生唯一 ID"""
        user_id = "user-789"

        id1, _, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="test1.jpg",
            content_type="image/jpeg",
        )

        id2, _, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="test2.jpg",
            content_type="image/jpeg",
        )

        assert id1 != id2


class TestDeletePhoto:
    """照片删除测试"""

    @pytest.mark.asyncio
    async def test_delete_photo_removes_files(
        self, storage_service, sample_image_bytes, temp_upload_dir
    ):
        """测试删除照片会移除档案"""
        user_id = "user-del-1"

        # 先储存照片
        photo_id, photo_url, thumbnail_url = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="to_delete.jpg",
            content_type="image/jpeg",
        )

        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        thumbnail_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}_thumb.jpg"

        # 确认档案存在
        assert photo_path.exists()
        assert thumbnail_path.exists()

        # 删除主图
        result = await storage_service.delete_photo(photo_url)
        assert result is True

        # 确认主图已删除
        assert not photo_path.exists()

    @pytest.mark.asyncio
    async def test_delete_nonexistent_photo(self, storage_service):
        """测试删除不存在的照片"""
        result = await storage_service.delete_photo("/uploads/photos/fake/nonexistent.jpg")
        assert result is False

    @pytest.mark.asyncio
    async def test_delete_photo_empty_url(self, storage_service):
        """测试删除空 URL"""
        result = await storage_service.delete_photo("")
        assert result is False

        result = await storage_service.delete_photo(None)
        assert result is False


class TestQuarantinePhoto:
    """照片隔离测试（驳回下架，保留供申诉审阅）"""

    @pytest.mark.asyncio
    async def test_quarantine_moves_files(
        self, storage_service, sample_image_bytes, temp_upload_dir
    ):
        """隔离会把主图与缩图移出上传目录，搬入隔离目录"""
        user_id = "user-q-1"
        photo_id, photo_url, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="to_quarantine.jpg",
            content_type="image/jpeg",
        )

        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        thumbnail_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}_thumb.jpg"
        assert photo_path.exists()
        assert thumbnail_path.exists()

        result = await storage_service.quarantine_photo(photo_url)
        assert result is True

        # 原目录不再有档案（公开面即刻下架）
        assert not photo_path.exists()
        assert not thumbnail_path.exists()

        # 隔离目录保留主图与缩图
        quarantine_dir = storage_service.quarantine_dir / "photos" / user_id
        assert (quarantine_dir / f"{photo_id}.jpg").exists()
        assert (quarantine_dir / f"{photo_id}_thumb.jpg").exists()

    @pytest.mark.asyncio
    async def test_quarantine_nonexistent_photo(self, storage_service):
        """隔离不存在的照片回传 False"""
        result = await storage_service.quarantine_photo("/uploads/photos/fake/nonexistent.jpg")
        assert result is False

    @pytest.mark.asyncio
    async def test_quarantine_empty_url(self, storage_service):
        """隔离空 URL 回传 False"""
        assert await storage_service.quarantine_photo("") is False
        assert await storage_service.quarantine_photo(None) is False

    @pytest.mark.asyncio
    async def test_get_quarantined_path(self, storage_service, sample_image_bytes):
        """可解析隔离中照片的实体路径；未隔离的回传 None"""
        user_id = "user-q-2"
        _, photo_url, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="path_test.jpg",
            content_type="image/jpeg",
        )

        # 尚未隔离
        assert storage_service.get_quarantined_path(photo_url) is None

        await storage_service.quarantine_photo(photo_url)

        path = storage_service.get_quarantined_path(photo_url)
        assert path is not None
        assert path.is_file()

    def test_get_quarantined_path_blocks_traversal(self, storage_service):
        """路径穿越攻击被阻挡（URL 可能来自用户提交的申诉内容）"""
        assert storage_service.get_quarantined_path("/uploads/photos/../../etc/passwd") is None

    @pytest.mark.asyncio
    async def test_restore_photo_moves_files_back(
        self, storage_service, sample_image_bytes, temp_upload_dir
    ):
        """还原会把主图与缩图从隔离区搬回上传目录（申诉通过重新上架）"""
        user_id = "user-q-restore"
        photo_id, photo_url, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="restore_test.jpg",
            content_type="image/jpeg",
        )
        await storage_service.quarantine_photo(photo_url)

        result = await storage_service.restore_photo(photo_url)
        assert result is True

        # 档案回到上传目录
        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        thumbnail_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}_thumb.jpg"
        assert photo_path.exists()
        assert thumbnail_path.exists()

        # 隔离区已清空
        assert storage_service.get_quarantined_path(photo_url) is None

    @pytest.mark.asyncio
    async def test_restore_photo_not_quarantined(self, storage_service):
        """还原不在隔离区的照片回传 False"""
        result = await storage_service.restore_photo("/uploads/photos/fake/nonexistent.jpg")
        assert result is False

    @pytest.mark.asyncio
    async def test_delete_quarantined_photo(self, storage_service, sample_image_bytes):
        """申诉审结后清除隔离档案（含缩图）"""
        user_id = "user-q-3"
        photo_id, photo_url, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="purge_test.jpg",
            content_type="image/jpeg",
        )
        await storage_service.quarantine_photo(photo_url)

        storage_service.delete_quarantined_photo(photo_url)

        quarantine_dir = storage_service.quarantine_dir / "photos" / user_id
        assert not (quarantine_dir / f"{photo_id}.jpg").exists()
        assert not (quarantine_dir / f"{photo_id}_thumb.jpg").exists()
        assert storage_service.get_quarantined_path(photo_url) is None

    @pytest.mark.asyncio
    async def test_delete_user_photo_dir_cleans_quarantine(
        self, storage_service, sample_image_bytes
    ):
        """删除帐号时一并清除该用户的隔离区档案"""
        user_id = "user-q-4"
        _, photo_url, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="account_delete.jpg",
            content_type="image/jpeg",
        )
        await storage_service.quarantine_photo(photo_url)
        assert storage_service.get_quarantined_path(photo_url) is not None

        storage_service.delete_user_photo_dir(user_id)

        assert storage_service.get_quarantined_path(photo_url) is None


class TestIntegration:
    """整合测试"""

    @pytest.mark.asyncio
    async def test_full_upload_delete_cycle(
        self, storage_service, sample_image_bytes, temp_upload_dir
    ):
        """测试完整的上传-删除流程"""
        user_id = "integration-user"

        # 1. 上传照片
        photo_id, photo_url, thumbnail_url = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="lifecycle.jpg",
            content_type="image/jpeg",
        )

        photo_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}.jpg"
        thumbnail_path = Path(temp_upload_dir) / "photos" / user_id / f"{photo_id}_thumb.jpg"

        # 2. 验证档案存在
        assert photo_path.exists()
        assert thumbnail_path.exists()

        # 3. 验证可以读取图片
        with open(photo_path, "rb") as f:
            img = Image.open(f)
            assert img.format == "JPEG"

        with open(thumbnail_path, "rb") as f:
            thumb = Image.open(f)
            assert thumb.format == "JPEG"
            assert thumb.width == thumb.height  # 正方形

        # 4. 删除照片
        await storage_service.delete_photo(photo_url)
        await storage_service.delete_photo(thumbnail_url)

        # 5. 验证档案已删除
        assert not photo_path.exists()
        assert not thumbnail_path.exists()

    @pytest.mark.asyncio
    async def test_multiple_users_isolation(
        self, storage_service, sample_image_bytes, temp_upload_dir
    ):
        """测试多个使用者的档案隔离"""
        user1 = "user-a"
        user2 = "user-b"

        # 为两个使用者上传照片
        id1, url1, _ = await storage_service.save_photo(
            user_id=user1,
            file_content=sample_image_bytes,
            filename="photo1.jpg",
            content_type="image/jpeg",
        )

        id2, url2, _ = await storage_service.save_photo(
            user_id=user2,
            file_content=sample_image_bytes,
            filename="photo2.jpg",
            content_type="image/jpeg",
        )

        # 确认存放在不同目录
        assert user1 in url1
        assert user2 in url2
        assert user1 not in url2
        assert user2 not in url1

        # 确认各自的档案存在
        path1 = Path(temp_upload_dir) / "photos" / user1 / f"{id1}.jpg"
        path2 = Path(temp_upload_dir) / "photos" / user2 / f"{id2}.jpg"

        assert path1.exists()
        assert path2.exists()

        # 删除 user1 的照片不影响 user2
        await storage_service.delete_photo(url1)

        assert not path1.exists()
        assert path2.exists()


class TestEdgeCases:
    """边界情况测试"""

    @pytest.mark.asyncio
    async def test_special_characters_in_user_id(self, storage_service, sample_image_bytes):
        """测试特殊字元的使用者 ID"""
        # UUID 格式的使用者 ID
        user_id = "550e8400-e29b-41d4-a716-446655440000"

        photo_id, photo_url, _ = await storage_service.save_photo(
            user_id=user_id,
            file_content=sample_image_bytes,
            filename="test.jpg",
            content_type="image/jpeg",
        )

        assert user_id in photo_url
        assert photo_id is not None

    def test_validate_boundary_file_size(self, storage_service):
        """测试档案大小边界值"""
        # 刚好 5MB（假设限制是 5MB）
        max_size = settings.MAX_UPLOAD_SIZE

        # 刚好在限制内
        error = storage_service.validate_image("image/jpeg", max_size)
        assert error is None

        # 超过限制 1 byte
        error = storage_service.validate_image("image/jpeg", max_size + 1)
        assert error is not None

    @pytest.mark.asyncio
    async def test_concurrent_uploads(self, storage_service, sample_image_bytes):
        """测试并发上传"""
        user_id = "concurrent-user"

        async def upload():
            return await storage_service.save_photo(
                user_id=user_id,
                file_content=sample_image_bytes,
                filename="concurrent.jpg",
                content_type="image/jpeg",
            )

        # 同时上传 5 张照片
        results = await asyncio.gather(*[upload() for _ in range(5)])

        # 确认所有 ID 都不同
        ids = [r[0] for r in results]
        assert len(set(ids)) == 5  # 5 个唯一 ID
