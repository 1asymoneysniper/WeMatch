"""照片审核服务

负责照片的审核流程管理、状态转换、信任分数整合。
预留自动审核扩展接口。
"""

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.models.moderation import ModerationLog
from app.models.profile import Photo, Profile, check_profile_completeness
from app.models.user import User
from app.services.file_storage import file_storage
from app.services.trust_score import TrustScoreService

logger = logging.getLogger(__name__)


class PhotoModerationService:
    """照片审核服务"""

    # 审核状态常量
    STATUS_PENDING = "PENDING"
    STATUS_APPROVED = "APPROVED"
    STATUS_REJECTED = "REJECTED"

    # 违规类型
    VIOLATION_TYPES = {
        "NUDITY": "裸露内容",
        "VIOLENCE": "暴力内容",
        "HATE": "仇恨言论",
        "FAKE": "假照片/非本人",
        "SPAM": "垃圾内容",
        "OTHER": "其他违规",
    }

    # Session factory（供测试注入）
    _session_factory: async_sessionmaker | None = None

    @classmethod
    def set_session_factory(cls, factory: async_sessionmaker) -> None:
        """设定 session factory（供测试注入）

        Args:
            factory: SQLAlchemy async session maker
        """
        cls._session_factory = factory

    @classmethod
    def reset_session_factory(cls) -> None:
        """重设 session factory 为预设（正式环境）"""
        cls._session_factory = None

    @classmethod
    def _get_session_factory(cls) -> async_sessionmaker:
        """取得要使用的 session factory

        Returns:
            注入的 factory（如果有设定），否则预设的 AsyncSessionLocal
        """
        if cls._session_factory is not None:
            return cls._session_factory
        from app.core.database import AsyncSessionLocal

        return AsyncSessionLocal

    @classmethod
    async def get_pending_photos(
        cls, db: AsyncSession, page: int = 1, page_size: int = 20, status: str | None = None
    ) -> tuple[list[dict[str, Any]], int]:
        """
        取得待审核照片列表

        Args:
            db: 资料库 Session
            page: 页码
            page_size: 每页数量
            status: 筛选状态（可选）

        Returns:
            (photos, total): 照片列表和总数
        """
        # 建立基础查询
        query = (
            select(Photo, Profile, User)
            .join(Profile, Photo.profile_id == Profile.id)
            .join(User, Profile.user_id == User.id)
        )

        # 状态筛选
        if status:
            query = query.where(Photo.moderation_status == status)
        else:
            query = query.where(Photo.moderation_status == cls.STATUS_PENDING)

        # 计算总数
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total = total_result.scalar() or 0

        # 分页和排序（最旧的优先审核）
        offset = (page - 1) * page_size
        query = query.order_by(Photo.created_at.asc()).offset(offset).limit(page_size)

        result = await db.execute(query)
        rows = result.all()

        photos = []
        for photo, profile, user in rows:
            photos.append(
                {
                    "id": str(photo.id),
                    "url": photo.url,
                    "thumbnail_url": photo.thumbnail_url,
                    "profile_id": str(profile.id),
                    "user_id": str(user.id),
                    "user_email": cls._mask_email(user.email),
                    "display_name": profile.display_name,
                    "moderation_status": photo.moderation_status,
                    "created_at": photo.created_at.isoformat() if photo.created_at else None,
                    "file_size": photo.file_size,
                    "width": photo.width,
                    "height": photo.height,
                }
            )

        return photos, total

    @classmethod
    async def get_photo_detail(cls, db: AsyncSession, photo_id: uuid.UUID) -> dict[str, Any] | None:
        """
        取得照片详情

        Args:
            db: 资料库 Session
            photo_id: 照片 ID

        Returns:
            照片详情或 None
        """
        query = (
            select(Photo, Profile, User)
            .join(Profile, Photo.profile_id == Profile.id)
            .join(User, Profile.user_id == User.id)
            .where(Photo.id == photo_id)
        )

        result = await db.execute(query)
        row = result.first()

        if not row:
            return None

        photo, profile, user = row
        return {
            "id": str(photo.id),
            "url": photo.url,
            "thumbnail_url": photo.thumbnail_url,
            "profile_id": str(profile.id),
            "user_id": str(user.id),
            "user_email": cls._mask_email(user.email),
            "display_name": profile.display_name,
            "moderation_status": photo.moderation_status,
            "rejection_reason": photo.rejection_reason,
            "reviewed_at": photo.reviewed_at.isoformat() if photo.reviewed_at else None,
            "created_at": photo.created_at.isoformat() if photo.created_at else None,
            "file_size": photo.file_size,
            "width": photo.width,
            "height": photo.height,
            "mime_type": photo.mime_type,
            "auto_moderation_score": photo.auto_moderation_score,
            "auto_moderation_labels": photo.auto_moderation_labels,
        }

    @classmethod
    async def review_photo(
        cls,
        db: AsyncSession,
        photo_id: uuid.UUID,
        admin_id: uuid.UUID,
        status: str,
        rejection_reason: str | None = None,
    ) -> tuple[bool, str]:
        """
        审核照片

        Args:
            db: 资料库 Session
            photo_id: 照片 ID
            admin_id: 管理员 ID
            status: 审核结果 (APPROVED/REJECTED)
            rejection_reason: 拒绝原因

        Returns:
            (success, message): 操作结果
        """
        # 验证状态
        if status not in [cls.STATUS_APPROVED, cls.STATUS_REJECTED]:
            return False, "无效的审核状态"

        if status == cls.STATUS_REJECTED and not rejection_reason:
            return False, "拒绝时必须提供原因"

        # 查询照片
        result = await db.execute(
            select(Photo).options(selectinload(Photo.profile)).where(Photo.id == photo_id)
        )
        photo = result.scalar_one_or_none()

        if not photo:
            return False, "照片不存在"

        # REJECTED 不可经此端点重审：重新上架的正规途径是申诉通过
        # （restore_photo_from_appeal）或用户重新上传
        if photo.moderation_status == cls.STATUS_REJECTED:
            return False, "照片已驳回下架，重新上架请透过申诉或重新上传"

        # 取得用户档案（含照片与兴趣：驳回时需递补主头像并重算完整度）
        profile_result = await db.execute(
            select(Profile)
            .options(selectinload(Profile.photos), selectinload(Profile.interests))
            .where(Profile.id == photo.profile_id)
        )
        profile = profile_result.scalar_one_or_none()
        if not profile:
            return False, "个人档案不存在"

        # 更新照片状态
        photo.moderation_status = status
        photo.reviewed_by = admin_id
        photo.reviewed_at = datetime.now(UTC)

        if status == cls.STATUS_REJECTED:
            photo.rejection_reason = rejection_reason

            # 下架：驳回照片不可再作为主头像，并重算档案完整度
            # （没有未驳回照片时 is_complete 转为 False，用户自动退出探索池）
            if photo.is_profile_picture:
                profile.reassign_primary_photo()
            profile.is_complete = check_profile_completeness(profile)

            # 扣除信任分数
            await TrustScoreService.adjust_score(db, profile.user_id, "content_violation")

        # 记录审核日志
        await cls._log_moderation(
            user_id=profile.user_id,
            photo_id=photo_id,
            is_approved=(status == cls.STATUS_APPROVED),
            rejection_reason=rejection_reason,
        )

        await db.commit()

        # 实体档案移入隔离区：即刻下架但保留供申诉审阅，
        # 申诉审结后由 review_appeal 清除（best-effort：搬移失败不影响审核结果）
        if status == cls.STATUS_REJECTED and not await file_storage.quarantine_photo(photo.url):
            logger.warning(f"Rejected photo file not quarantined: {photo.url}")

        return True, "审核完成"

    # 申诉还原结果代码（供 review_appeal 决定隔离档案处置）
    RESTORE_RESTORED = "RESTORED"  # 已还原，档案已搬回上传目录
    RESTORE_NOT_FOUND = "NOT_FOUND"  # 照片记录不存在（用户已删除），隔离档可清
    RESTORE_NOT_OWNED = "NOT_OWNED"  # 照片不属于申诉人，不可动他人的隔离档
    RESTORE_NOT_REJECTED = "NOT_REJECTED"  # 照片已非驳回状态（如已被先前申诉还原）
    RESTORE_FILE_MISSING = "FILE_MISSING"  # 隔离档不存在，还原会产生破图，不改状态

    @classmethod
    async def restore_photo_from_appeal(
        cls, db: AsyncSession, photo_url: str, appellant_user_id: uuid.UUID
    ) -> str:
        """
        申诉通过后还原照片（重新上架）

        照片状态直接改 APPROVED（管理员审申诉时已人工看过图），
        并补主头像、重算档案完整度。不负责 commit，由呼叫端统一提交。

        Args:
            db: 资料库 Session
            photo_url: 照片 URL（来自申诉的 rejected_content，用户提交、不可信）
            appellant_user_id: 申诉人 ID（用于归属验证）

        Returns:
            RESTORE_* 结果代码
        """
        result = await db.execute(select(Photo).where(Photo.url == photo_url))
        photo = result.scalar_one_or_none()
        if not photo:
            return cls.RESTORE_NOT_FOUND

        profile_result = await db.execute(
            select(Profile)
            .options(selectinload(Profile.photos), selectinload(Profile.interests))
            .where(Profile.id == photo.profile_id)
        )
        profile = profile_result.scalar_one_or_none()
        if not profile or profile.user_id != appellant_user_id:
            return cls.RESTORE_NOT_OWNED

        if photo.moderation_status != cls.STATUS_REJECTED:
            return cls.RESTORE_NOT_REJECTED

        if file_storage.get_quarantined_path(photo_url) is None:
            return cls.RESTORE_FILE_MISSING

        photo.moderation_status = cls.STATUS_APPROVED
        photo.rejection_reason = None

        # 驳回时主头像可能已被递补；若目前没有主头像，还原的这张补上
        if not any(p.is_profile_picture for p in profile.photos):
            photo.is_profile_picture = True
        profile.is_complete = check_profile_completeness(profile)

        # 实体档案搬回（best-effort：失败仅记录警告，照片仍为 APPROVED 可由用户重传补救）
        if not await file_storage.restore_photo(photo_url):
            logger.warning(f"Restored photo file not moved back: {photo_url}")

        return cls.RESTORE_RESTORED

    @classmethod
    async def get_stats(cls, db: AsyncSession) -> dict[str, int]:
        """
        取得照片审核统计

        Args:
            db: 资料库 Session

        Returns:
            统计数据字典
        """
        # 总数统计
        total_result = await db.execute(select(func.count(Photo.id)))
        total = total_result.scalar() or 0

        # 各状态统计
        pending_result = await db.execute(
            select(func.count(Photo.id)).where(Photo.moderation_status == cls.STATUS_PENDING)
        )
        pending = pending_result.scalar() or 0

        approved_result = await db.execute(
            select(func.count(Photo.id)).where(Photo.moderation_status == cls.STATUS_APPROVED)
        )
        approved = approved_result.scalar() or 0

        rejected_result = await db.execute(
            select(func.count(Photo.id)).where(Photo.moderation_status == cls.STATUS_REJECTED)
        )
        rejected = rejected_result.scalar() or 0

        # 今日统计
        today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

        today_pending_result = await db.execute(
            select(func.count(Photo.id)).where(
                Photo.moderation_status == cls.STATUS_PENDING, Photo.created_at >= today_start
            )
        )
        today_pending = today_pending_result.scalar() or 0

        today_reviewed_result = await db.execute(
            select(func.count(Photo.id)).where(Photo.reviewed_at >= today_start)
        )
        today_reviewed = today_reviewed_result.scalar() or 0

        return {
            "total_photos": total,
            "pending_photos": pending,
            "approved_photos": approved,
            "rejected_photos": rejected,
            "today_pending": today_pending,
            "today_reviewed": today_reviewed,
        }

    @classmethod
    async def _log_moderation(
        cls,
        user_id: uuid.UUID,
        photo_id: uuid.UUID,
        is_approved: bool,
        rejection_reason: str | None,
    ) -> None:
        """记录审核日志（使用独立事务确保日志不遗失）"""
        SessionFactory = cls._get_session_factory()
        async with SessionFactory() as log_db:
            try:
                log = ModerationLog(
                    user_id=user_id,
                    content_type="PHOTO",
                    original_content=str(photo_id),
                    is_approved=is_approved,
                    violations=json.dumps(
                        [rejection_reason] if rejection_reason else [], ensure_ascii=False
                    ),
                    action_taken="APPROVED" if is_approved else "REJECTED",
                )
                log_db.add(log)
                await log_db.commit()
            except Exception as e:
                logger.error(f"Failed to log photo moderation: {e}")
                await log_db.rollback()

    @staticmethod
    def _mask_email(email: str) -> str:
        """遮罩 Email（保护隐私）"""
        if not email or "@" not in email:
            return email
        local, domain = email.split("@", 1)
        masked_local = (  # noqa: SIM108
            local[:1] + "***" if len(local) <= 2 else local[0] + "***" + local[-1]
        )
        return f"{masked_local}@{domain}"

    # ==================== 自动审核扩展接口 ====================

    @classmethod
    async def auto_moderate(
        cls, photo_id: uuid.UUID, image_data: bytes, db: AsyncSession
    ) -> tuple[bool, int, list[str]]:
        """
        自动审核接口（预留扩展）

        Args:
            photo_id: 照片 ID
            image_data: 图片二进制数据
            db: 资料库 Session

        Returns:
            (should_auto_approve, confidence_score, detected_labels)

        注意：此方法目前为占位符，未来可整合:
        - AWS Rekognition
        - Google Cloud Vision
        - Azure Computer Vision
        - 自建 ML 模型
        """
        # TODO: 整合第三方图片审核 API
        # 目前返回预设值，需人工审核
        return False, 0, []

    @classmethod
    async def process_auto_moderation_result(
        cls, db: AsyncSession, photo_id: uuid.UUID, score: int, labels: list[str]
    ) -> None:
        """
        处理自动审核结果（预留扩展）

        Args:
            db: 资料库 Session
            photo_id: 照片 ID
            score: 信心分数 (0-100)
            labels: 检测到的标签
        """
        result = await db.execute(select(Photo).where(Photo.id == photo_id))
        photo = result.scalar_one_or_none()

        if photo:
            photo.auto_moderation_score = score
            photo.auto_moderation_labels = json.dumps(labels, ensure_ascii=False)

            # 可选：高信心度自动审核
            # AUTO_APPROVE_THRESHOLD = 95
            # if score >= AUTO_APPROVE_THRESHOLD and not any_suspicious_label(labels):
            #     photo.moderation_status = cls.STATUS_APPROVED
            #     photo.reviewed_at = datetime.now(timezone.utc)

            await db.commit()
