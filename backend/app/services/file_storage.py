"""本地档案储存服务"""

import io
import logging
import shutil
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from app.core.config import settings

logger = logging.getLogger(__name__)

# 支援的图片格式
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}

# 缩图尺寸
THUMBNAIL_SIZE = (200, 200)
# 主图最大尺寸
MAX_IMAGE_SIZE = (1200, 1200)


class FileStorageService:
    """本地档案储存服务"""

    def __init__(self):
        """初始化储存服务，建立上传目录"""
        self.upload_dir = Path(settings.UPLOAD_DIR)
        self.photos_dir = self.upload_dir / "photos"
        self.chat_dir = self.upload_dir / "chat"
        # 隔离目录必须在 /uploads 静态挂载之外，驳回照片搬入后即不对外服务，
        # 仅供管理员审阅申诉（见 api/photo_moderation.py 的 quarantine 端点）
        self.quarantine_dir = self.upload_dir.parent / f"{self.upload_dir.name}_quarantine"
        self._ensure_directories()

    def _ensure_directories(self):
        """确保上传目录存在"""
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.photos_dir.mkdir(parents=True, exist_ok=True)
        self.chat_dir.mkdir(parents=True, exist_ok=True)
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)

    def _url_to_relative_path(self, photo_url: str) -> str:
        """将 /uploads/... URL 转为相对于上传根目录的路径"""
        relative_path = photo_url.lstrip("/")
        if relative_path.startswith("uploads/"):
            relative_path = relative_path[8:]  # 移除 "uploads/"
        return relative_path

    def _get_user_photo_dir(self, user_id: str) -> Path:
        """取得使用者照片目录"""
        user_dir = self.photos_dir / str(user_id)
        user_dir.mkdir(parents=True, exist_ok=True)
        return user_dir

    def _get_chat_image_dir(self, match_id: str) -> Path:
        """取得聊天图片目录"""
        chat_image_dir = self.chat_dir / str(match_id)
        chat_image_dir.mkdir(parents=True, exist_ok=True)
        return chat_image_dir

    def _get_file_extension(self, filename: str, content_type: str) -> str:
        """取得档案副档名"""
        # 优先从 content_type 判断
        mime_to_ext = {
            "image/jpeg": "jpg",
            "image/png": "png",
            "image/gif": "gif",
            "image/webp": "webp",
        }
        if content_type in mime_to_ext:
            return mime_to_ext[content_type]

        # 从档名取得
        if filename and "." in filename:
            ext = filename.rsplit(".", 1)[1].lower()
            if ext in ALLOWED_EXTENSIONS:
                return ext

        # 预设使用 jpg
        return "jpg"

    def _process_image(self, file_content: bytes, max_size: tuple[int, int]) -> bytes:
        """
        处理图片：调整大小并压缩

        重新编码会去除所有 EXIF 元资料（GPS、设备资讯等，隐私保护），
        因此需先套用 EXIF Orientation，避免手机照片方向错误。

        Args:
            file_content: 原始档案内容
            max_size: 最大尺寸 (width, height)

        Returns:
            处理后的图片内容
        """
        img = Image.open(io.BytesIO(file_content))

        # 套用 EXIF Orientation（去除 EXIF 前必须先转正）
        img = ImageOps.exif_transpose(img)

        # 转换为 RGB（处理 RGBA 或其他模式）
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")

        # 调整大小（保持比例）
        img.thumbnail(max_size, Image.Resampling.LANCZOS)

        # 储存到记忆体
        output = io.BytesIO()
        img.save(output, format="JPEG", quality=85, optimize=True)
        output.seek(0)

        return output.read()

    def _create_thumbnail(self, file_content: bytes) -> bytes:
        """
        建立缩图

        Args:
            file_content: 原始档案内容

        Returns:
            缩图内容
        """
        img = Image.open(io.BytesIO(file_content))

        # 套用 EXIF Orientation（去除 EXIF 前必须先转正）
        img = ImageOps.exif_transpose(img)

        # 转换为 RGB
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")

        # 建立缩图（裁切为正方形）
        width, height = img.size
        min_dim = min(width, height)

        # 从中心裁切
        left = (width - min_dim) // 2
        top = (height - min_dim) // 2
        right = left + min_dim
        bottom = top + min_dim

        img = img.crop((left, top, right, bottom))
        img.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)

        # 储存到记忆体
        output = io.BytesIO()
        img.save(output, format="JPEG", quality=80, optimize=True)
        output.seek(0)

        return output.read()

    async def save_photo(
        self,
        user_id: str,
        file_content: bytes,
        filename: str,
        content_type: str,
    ) -> tuple[str, str, str]:
        """
        储存照片及缩图

        Args:
            user_id: 使用者 ID
            file_content: 档案内容
            filename: 原始档名
            content_type: MIME 类型

        Returns:
            Tuple[photo_id, photo_url, thumbnail_url]
        """
        # 产生唯一 ID
        photo_id = str(uuid.uuid4())

        # 取得使用者目录
        user_dir = self._get_user_photo_dir(user_id)

        # 处理主图
        processed_image = self._process_image(file_content, MAX_IMAGE_SIZE)
        photo_filename = f"{photo_id}.jpg"
        photo_path = user_dir / photo_filename

        # 建立缩图
        thumbnail_content = self._create_thumbnail(file_content)
        thumbnail_filename = f"{photo_id}_thumb.jpg"
        thumbnail_path = user_dir / thumbnail_filename

        # 写入档案
        try:
            with open(photo_path, "wb") as f:
                f.write(processed_image)

            with open(thumbnail_path, "wb") as f:
                f.write(thumbnail_content)

            logger.info(f"Photo saved: {photo_path}")

        except Exception as e:
            # 清理失败的档案
            if photo_path.exists():
                photo_path.unlink()
            if thumbnail_path.exists():
                thumbnail_path.unlink()
            logger.error(f"Failed to save photo: {e}")
            raise

        # 回传 URL 路径
        photo_url = f"/uploads/photos/{user_id}/{photo_filename}"
        thumbnail_url = f"/uploads/photos/{user_id}/{thumbnail_filename}"

        return photo_id, photo_url, thumbnail_url

    async def delete_photo(self, photo_url: str) -> bool:
        """
        删除照片及其缩图

        Args:
            photo_url: 照片 URL 路径

        Returns:
            是否删除成功
        """
        if not photo_url:
            return False

        try:
            photo_path = self.upload_dir / self._url_to_relative_path(photo_url)

            # 删除主图
            if photo_path.exists():
                photo_path.unlink()
                logger.info(f"Deleted photo: {photo_path}")
            else:
                logger.warning(f"Photo not found: {photo_path}")
                return False

            # 删除缩图（如果原本不是缩图的话）
            if "_thumb" not in photo_path.stem:
                thumbnail_path = photo_path.with_name(
                    photo_path.stem + "_thumb" + photo_path.suffix
                )
                if thumbnail_path.exists():
                    thumbnail_path.unlink()
                    logger.info(f"Deleted thumbnail: {thumbnail_path}")

            return True

        except Exception as e:
            logger.error(f"Failed to delete photo {photo_url}: {e}")
            return False

    async def quarantine_photo(self, photo_url: str) -> bool:
        """
        将照片及缩图移入隔离目录（驳回下架，保留供申诉审阅）

        Args:
            photo_url: 照片 URL 路径

        Returns:
            是否搬移成功
        """
        if not photo_url:
            return False

        try:
            relative_path = self._url_to_relative_path(photo_url)
            photo_path = self.upload_dir / relative_path
            dest_path = self.quarantine_dir / relative_path

            if not photo_path.exists():
                logger.warning(f"Photo not found for quarantine: {photo_path}")
                return False

            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(photo_path), str(dest_path))
            logger.info(f"Quarantined photo: {photo_path} -> {dest_path}")

            # 缩图一并隔离
            if "_thumb" not in photo_path.stem:
                thumbnail_path = photo_path.with_name(
                    photo_path.stem + "_thumb" + photo_path.suffix
                )
                if thumbnail_path.exists():
                    shutil.move(str(thumbnail_path), str(dest_path.parent / thumbnail_path.name))

            return True

        except Exception as e:
            logger.error(f"Failed to quarantine photo {photo_url}: {e}")
            return False

    async def restore_photo(self, photo_url: str) -> bool:
        """
        将隔离中的照片及缩图搬回上传目录（申诉通过重新上架）

        Args:
            photo_url: 原照片 URL 路径

        Returns:
            是否搬回成功
        """
        quarantined_path = self.get_quarantined_path(photo_url)
        if quarantined_path is None:
            logger.warning(f"Quarantined photo not found for restore: {photo_url}")
            return False

        try:
            dest_path = self.upload_dir / self._url_to_relative_path(photo_url)
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(quarantined_path), str(dest_path))
            logger.info(f"Restored photo: {quarantined_path} -> {dest_path}")

            # 缩图一并搬回
            thumbnail_path = quarantined_path.with_name(
                quarantined_path.stem + "_thumb" + quarantined_path.suffix
            )
            if thumbnail_path.exists():
                shutil.move(str(thumbnail_path), str(dest_path.parent / thumbnail_path.name))

            return True

        except Exception as e:
            logger.error(f"Failed to restore photo {photo_url}: {e}")
            return False

    def get_quarantined_path(self, photo_url: str) -> Path | None:
        """
        取得隔离中照片的实体路径

        Args:
            photo_url: 原照片 URL 路径

        Returns:
            实体路径；档案不存在或路径逸出隔离目录时回传 None
        """
        if not photo_url:
            return None

        path = (self.quarantine_dir / self._url_to_relative_path(photo_url)).resolve()

        # 防止路径穿越（URL 可能来自用户提交的申诉内容）
        if not path.is_relative_to(self.quarantine_dir.resolve()):
            logger.warning(f"Quarantine path traversal blocked: {photo_url}")
            return None

        return path if path.is_file() else None

    def delete_quarantined_photo(self, photo_url: str) -> None:
        """申诉审结后清除隔离档案（含缩图）"""
        path = self.get_quarantined_path(photo_url)
        if path is None:
            return

        path.unlink(missing_ok=True)
        thumbnail_path = path.with_name(path.stem + "_thumb" + path.suffix)
        thumbnail_path.unlink(missing_ok=True)
        logger.info(f"Purged quarantined photo: {path}")

    def delete_user_photo_dir(self, user_id: str) -> None:
        """删除使用者整个照片目录（含缩图、孤儿档案与隔离区档案，删除帐号时使用）"""
        shutil.rmtree(self.photos_dir / str(user_id), ignore_errors=True)
        shutil.rmtree(self.quarantine_dir / "photos" / str(user_id), ignore_errors=True)
        logger.info(f"Deleted photo directory for user {user_id}")

    def delete_chat_image_dir(self, match_id: str) -> None:
        """删除聊天图片目录（删除帐号清理配对时使用）"""
        shutil.rmtree(self.chat_dir / str(match_id), ignore_errors=True)
        logger.info(f"Deleted chat image directory for match {match_id}")

    def validate_image(self, content_type: str, file_size: int) -> str | None:
        """
        验证图片

        Args:
            content_type: MIME 类型
            file_size: 档案大小

        Returns:
            错误讯息，None 表示通过验证
        """
        if content_type not in ALLOWED_MIME_TYPES:
            return f"不支援的图片格式，仅支援: {', '.join(ALLOWED_EXTENSIONS)}"

        if file_size > settings.MAX_UPLOAD_SIZE:
            max_mb = settings.MAX_UPLOAD_SIZE / 1024 / 1024
            return f"档案过大，最大允许 {max_mb:.0f}MB"

        if file_size == 0:
            return "档案不能为空"

        return None

    def _process_gif_thumbnail(self, file_content: bytes) -> bytes:
        """
        建立 GIF 缩图（使用第一帧）

        Args:
            file_content: 原始 GIF 档案内容

        Returns:
            缩图内容（JPEG 格式）
        """
        img = Image.open(io.BytesIO(file_content))

        # 取得第一帧
        if hasattr(img, "n_frames") and img.n_frames > 1:
            img.seek(0)

        # 转换为 RGB
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")

        # 建立缩图（裁切为正方形）
        width, height = img.size
        min_dim = min(width, height)

        # 从中心裁切
        left = (width - min_dim) // 2
        top = (height - min_dim) // 2
        right = left + min_dim
        bottom = top + min_dim

        img = img.crop((left, top, right, bottom))
        img.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)

        # 储存到记忆体
        output = io.BytesIO()
        img.save(output, format="JPEG", quality=80, optimize=True)
        output.seek(0)

        return output.read()

    async def save_chat_image(
        self,
        match_id: str,
        user_id: str,
        file_content: bytes,
        filename: str,
        content_type: str,
    ) -> tuple[str, str, str, int, int, bool]:
        """
        储存聊天图片及缩图

        Args:
            match_id: 配对 ID
            user_id: 使用者 ID
            file_content: 档案内容
            filename: 原始档名
            content_type: MIME 类型

        Returns:
            Tuple[image_id, image_url, thumbnail_url, width, height, is_gif]
        """
        # 产生唯一 ID
        image_id = str(uuid.uuid4())

        # 取得聊天图片目录
        chat_image_dir = self._get_chat_image_dir(match_id)

        # 判断是否为 GIF
        is_gif = content_type == "image/gif"

        # 取得原始图片尺寸（先套用 EXIF Orientation，与处理后的实际尺寸一致）
        img = Image.open(io.BytesIO(file_content))
        if not is_gif:
            img = ImageOps.exif_transpose(img)
        original_width, original_height = img.size

        if is_gif:
            # GIF 保持原格式
            image_filename = f"{image_id}.gif"
            image_path = chat_image_dir / image_filename

            # 缩图使用第一帧
            thumbnail_content = self._process_gif_thumbnail(file_content)
            thumbnail_filename = f"{image_id}_thumb.jpg"
            thumbnail_path = chat_image_dir / thumbnail_filename

            # 写入档案
            try:
                with open(image_path, "wb") as f:
                    f.write(file_content)

                with open(thumbnail_path, "wb") as f:
                    f.write(thumbnail_content)

                logger.info(f"Chat GIF saved: {image_path}")

            except Exception as e:
                # 清理失败的档案
                if image_path.exists():
                    image_path.unlink()
                if thumbnail_path.exists():
                    thumbnail_path.unlink()
                logger.error(f"Failed to save chat GIF: {e}")
                raise

        else:
            # 一般图片处理
            processed_image = self._process_image(file_content, MAX_IMAGE_SIZE)
            image_filename = f"{image_id}.jpg"
            image_path = chat_image_dir / image_filename

            # 建立缩图
            thumbnail_content = self._create_thumbnail(file_content)
            thumbnail_filename = f"{image_id}_thumb.jpg"
            thumbnail_path = chat_image_dir / thumbnail_filename

            # 写入档案
            try:
                with open(image_path, "wb") as f:
                    f.write(processed_image)

                with open(thumbnail_path, "wb") as f:
                    f.write(thumbnail_content)

                logger.info(f"Chat image saved: {image_path}")

            except Exception as e:
                # 清理失败的档案
                if image_path.exists():
                    image_path.unlink()
                if thumbnail_path.exists():
                    thumbnail_path.unlink()
                logger.error(f"Failed to save chat image: {e}")
                raise

        # 回传 URL 路径
        image_url = f"/uploads/chat/{match_id}/{image_filename}"
        thumbnail_url = f"/uploads/chat/{match_id}/{thumbnail_filename}"

        return image_id, image_url, thumbnail_url, original_width, original_height, is_gif


# 建立单例
file_storage = FileStorageService()
