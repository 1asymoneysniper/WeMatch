"""照片审核功能测试"""

import io
import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.moderation import ModerationLog
from app.models.profile import InterestTag, Photo, Profile
from app.models.user import User
from app.services import photo_moderation
from app.services.photo_moderation import PhotoModerationService

# ========== Fixtures ==========


@pytest_asyncio.fixture
async def test_user(test_db: AsyncSession):
    """建立测试用户"""
    user = User(
        id=uuid.uuid4(),
        email="photo_test@example.com",
        password_hash="$2b$12$dummy_hash_for_testing",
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
async def test_profile(test_db: AsyncSession, test_user: User):
    """建立测试个人档案"""
    profile = Profile(
        id=uuid.uuid4(),
        user_id=test_user.id,
        display_name="测试用户",
        gender="male",
        bio="这是测试简介",
    )
    test_db.add(profile)
    await test_db.commit()
    await test_db.refresh(profile)
    return profile


@pytest_asyncio.fixture
async def admin_user(test_db: AsyncSession):
    """建立管理员用户"""
    admin = User(
        id=uuid.uuid4(),
        email="admin@example.com",
        password_hash="$2b$12$dummy_hash_for_testing",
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
async def pending_photo(test_db: AsyncSession, test_profile: Profile):
    """建立待审核照片"""
    photo = Photo(
        id=uuid.uuid4(),
        profile_id=test_profile.id,
        url="/uploads/photos/test/test_photo.jpg",
        thumbnail_url="/uploads/photos/test/test_photo_thumb.jpg",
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


@pytest_asyncio.fixture
async def approved_photo(test_db: AsyncSession, test_profile: Profile):
    """建立已审核照片"""
    photo = Photo(
        id=uuid.uuid4(),
        profile_id=test_profile.id,
        url="/uploads/photos/test/approved_photo.jpg",
        thumbnail_url="/uploads/photos/test/approved_photo_thumb.jpg",
        display_order=1,
        is_profile_picture=False,
        moderation_status="APPROVED",
        reviewed_at=datetime.now(UTC),
        file_size=204800,
        width=1200,
        height=900,
        mime_type="image/jpeg",
    )
    test_db.add(photo)
    await test_db.commit()
    await test_db.refresh(photo)
    return photo


@pytest.fixture
def sample_image_bytes():
    """产生测试用 JPEG 图片"""
    img = Image.new("RGB", (800, 600), color="blue")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer.read()


# ========== Service Tests ==========


@pytest.mark.asyncio
class TestPhotoModerationService:
    """PhotoModerationService 测试"""

    async def test_get_pending_photos_success(self, test_db: AsyncSession, pending_photo: Photo):
        """测试：成功取得待审核照片列表"""
        photos, total = await PhotoModerationService.get_pending_photos(
            db=test_db, page=1, page_size=20
        )

        assert total >= 1
        assert any(p["id"] == str(pending_photo.id) for p in photos)

    async def test_get_pending_photos_excludes_approved(
        self, test_db: AsyncSession, approved_photo: Photo
    ):
        """测试：已审核照片不在待审核列表中"""
        photos, total = await PhotoModerationService.get_pending_photos(db=test_db)

        # 已审核照片不应出现在待审核列表
        assert not any(p["id"] == str(approved_photo.id) for p in photos)

    async def test_get_pending_photos_with_status_filter(
        self, test_db: AsyncSession, approved_photo: Photo
    ):
        """测试：使用状态筛选"""
        photos, total = await PhotoModerationService.get_pending_photos(
            db=test_db, status="APPROVED"
        )

        assert any(p["id"] == str(approved_photo.id) for p in photos)

    async def test_review_photo_approve_success(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """测试：成功批准照片"""
        success, message = await PhotoModerationService.review_photo(
            db=test_db, photo_id=pending_photo.id, admin_id=admin_user.id, status="APPROVED"
        )

        assert success is True
        assert message == "审核完成"

        # 验证状态已更新
        await test_db.refresh(pending_photo)
        assert pending_photo.moderation_status == "APPROVED"
        assert pending_photo.reviewed_by == admin_user.id
        assert pending_photo.reviewed_at is not None

    async def test_review_photo_reject_success(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """测试：成功拒绝照片"""
        success, message = await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            rejection_reason="包含不当内容",
        )

        assert success is True

        await test_db.refresh(pending_photo)
        assert pending_photo.moderation_status == "REJECTED"
        assert pending_photo.rejection_reason == "包含不当内容"

    async def test_review_photo_reject_without_reason_fails(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """测试：拒绝时未提供原因应失败"""
        success, message = await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            # 缺少 rejection_reason
        )

        assert success is False
        assert message == "拒绝时必须提供原因"

    async def test_review_photo_invalid_status_fails(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """测试：无效状态应失败"""
        success, message = await PhotoModerationService.review_photo(
            db=test_db, photo_id=pending_photo.id, admin_id=admin_user.id, status="INVALID"
        )

        assert success is False
        assert message == "无效的审核状态"

    async def test_review_nonexistent_photo_fails(self, test_db: AsyncSession, admin_user: User):
        """测试：审核不存在的照片应失败"""
        fake_id = uuid.uuid4()
        success, message = await PhotoModerationService.review_photo(
            db=test_db, photo_id=fake_id, admin_id=admin_user.id, status="APPROVED"
        )

        assert success is False
        assert message == "照片不存在"

    async def test_get_stats(
        self, test_db: AsyncSession, pending_photo: Photo, approved_photo: Photo
    ):
        """测试：取得统计数据"""
        stats = await PhotoModerationService.get_stats(test_db)

        assert "pending_photos" in stats
        assert "approved_photos" in stats
        assert "rejected_photos" in stats
        assert stats["pending_photos"] >= 1
        assert stats["approved_photos"] >= 1

    async def test_get_photo_detail(self, test_db: AsyncSession, pending_photo: Photo):
        """测试：取得照片详情"""
        detail = await PhotoModerationService.get_photo_detail(test_db, pending_photo.id)

        assert detail is not None
        assert detail["id"] == str(pending_photo.id)
        assert detail["url"] == pending_photo.url
        assert detail["moderation_status"] == "PENDING"

    async def test_get_photo_detail_nonexistent(self, test_db: AsyncSession):
        """测试：取得不存在照片的详情"""
        fake_id = uuid.uuid4()
        detail = await PhotoModerationService.get_photo_detail(test_db, fake_id)
        assert detail is None

    async def test_mask_email(self):
        """测试：Email 遮罩"""
        assert PhotoModerationService._mask_email("test@example.com") == "t***t@example.com"
        assert PhotoModerationService._mask_email("abc@example.com") == "a***c@example.com"
        assert PhotoModerationService._mask_email("ab@example.com") == "a***@example.com"
        assert PhotoModerationService._mask_email("@example.com") == "***@example.com"
        assert PhotoModerationService._mask_email("") == ""
        assert PhotoModerationService._mask_email("noemail") == "noemail"


@pytest.mark.asyncio
class TestTrustScoreIntegration:
    """信任分数整合测试"""

    async def test_rejected_photo_decreases_trust_score(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User, test_user: User
    ):
        """测试：照片被拒绝时扣除信任分数"""
        initial_score = test_user.trust_score

        await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            rejection_reason="违规内容",
        )

        await test_db.refresh(test_user)
        # content_violation 扣 3 分
        assert test_user.trust_score == initial_score - 3

    async def test_approved_photo_does_not_change_trust_score(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User, test_user: User
    ):
        """测试：照片通过审核不影响信任分数"""
        initial_score = test_user.trust_score

        await PhotoModerationService.review_photo(
            db=test_db, photo_id=pending_photo.id, admin_id=admin_user.id, status="APPROVED"
        )

        await test_db.refresh(test_user)
        assert test_user.trust_score == initial_score


# ========== Photo Model Tests ==========


@pytest.mark.asyncio
class TestPhotoModel:
    """Photo 模型测试"""

    async def test_new_photo_default_status_is_pending(
        self, test_db: AsyncSession, test_profile: Profile
    ):
        """测试：新建照片预设状态为 PENDING"""
        photo = Photo(
            profile_id=test_profile.id,
            url="/uploads/test.jpg",
            thumbnail_url="/uploads/test_thumb.jpg",
        )
        test_db.add(photo)
        await test_db.commit()
        await test_db.refresh(photo)

        assert photo.moderation_status == "PENDING"
        assert photo.reviewed_by is None
        assert photo.reviewed_at is None
        assert photo.rejection_reason is None

    async def test_photo_has_auto_moderation_fields(
        self, test_db: AsyncSession, test_profile: Profile
    ):
        """测试：照片有自动审核栏位"""
        photo = Photo(
            profile_id=test_profile.id,
            url="/uploads/test.jpg",
            auto_moderation_score=85,
            auto_moderation_labels='["safe", "portrait"]',
        )
        test_db.add(photo)
        await test_db.commit()
        await test_db.refresh(photo)

        assert photo.auto_moderation_score == 85
        assert photo.auto_moderation_labels == '["safe", "portrait"]'


# ========== Rejection Takedown Tests ==========


@pytest.mark.asyncio
class TestRejectionTakedown:
    """照片驳回下架链测试"""

    async def test_reject_primary_promotes_next_photo(
        self,
        test_db: AsyncSession,
        pending_photo: Photo,
        approved_photo: Photo,
        admin_user: User,
    ):
        """驳回主头像后，主头像递补到下一张未被驳回的照片"""
        success, _ = await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            rejection_reason="违规内容",
        )

        assert success is True
        await test_db.refresh(pending_photo)
        await test_db.refresh(approved_photo)
        assert pending_photo.is_profile_picture is False
        assert approved_photo.is_profile_picture is True

    async def test_reject_last_photo_marks_profile_incomplete(
        self,
        test_db: AsyncSession,
        test_profile: Profile,
        pending_photo: Photo,
        admin_user: User,
    ):
        """驳回唯一照片后，档案完整度转为 False（自动退出探索池）"""
        # 补齐兴趣让档案先处于完整状态
        tags = [
            InterestTag(name=f"下架测试-{uuid.uuid4().hex[:6]}", category="lifestyle")
            for _ in range(3)
        ]
        for tag in tags:
            test_db.add(tag)
        await test_db.commit()

        await test_db.refresh(test_profile, ["interests"])
        test_profile.interests.extend(tags)
        test_profile.is_complete = True
        await test_db.commit()

        await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            rejection_reason="违规内容",
        )

        await test_db.refresh(test_profile)
        assert test_profile.is_complete is False

    async def test_reject_quarantines_photo_file(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """驳回后实体档案移入隔离区（下架但保留供申诉审阅）"""
        with patch(
            "app.services.photo_moderation.file_storage.quarantine_photo",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_quarantine:
            success, _ = await PhotoModerationService.review_photo(
                db=test_db,
                photo_id=pending_photo.id,
                admin_id=admin_user.id,
                status="REJECTED",
                rejection_reason="违规内容",
            )

        assert success is True
        mock_quarantine.assert_awaited_once_with(pending_photo.url)

    async def test_rejected_photo_cannot_be_rereviewed(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """REJECTED 为终态：档案已下架，不可重审复活（申诉成功应重新上传）"""
        await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            rejection_reason="违规内容",
        )

        success, message = await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="APPROVED",
        )

        assert success is False
        assert message == "照片已驳回下架，重新上架请透过申诉或重新上传"

    async def test_approve_keeps_primary_and_file(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User
    ):
        """通过审核不影响主头像，档案也不会被隔离"""
        with patch(
            "app.services.photo_moderation.file_storage.quarantine_photo",
            new_callable=AsyncMock,
        ) as mock_quarantine:
            success, _ = await PhotoModerationService.review_photo(
                db=test_db,
                photo_id=pending_photo.id,
                admin_id=admin_user.id,
                status="APPROVED",
            )

        assert success is True
        mock_quarantine.assert_not_awaited()
        await test_db.refresh(pending_photo)
        assert pending_photo.is_profile_picture is True


def make_photo(profile: Profile, name: str, status: str, **fields) -> Photo:
    return Photo(
        id=uuid.uuid4(),
        profile_id=profile.id,
        url=f"/uploads/photos/test/{name}.jpg",
        thumbnail_url=f"/uploads/photos/test/{name}_thumb.jpg",
        display_order=0,
        moderation_status=status,
        file_size=1000,
        width=100,
        height=80,
        mime_type="image/jpeg",
        **fields,
    )


@pytest.mark.asyncio
class TestModerationLog:
    """审核结果写入审核日志（独立 session，审核失败也不遗失）"""

    async def _logs(self, db: AsyncSession, user: User) -> list[ModerationLog]:
        result = await db.execute(select(ModerationLog).where(ModerationLog.user_id == user.id))
        return result.scalars().all()

    async def test_approve_logged(
        self, test_db: AsyncSession, test_user: User, pending_photo: Photo, admin_user: User
    ):
        await PhotoModerationService.review_photo(
            db=test_db, photo_id=pending_photo.id, admin_id=admin_user.id, status="APPROVED"
        )

        [log] = await self._logs(test_db, test_user)
        assert (
            log.content_type,
            log.original_content,
            log.is_approved,
            log.violations,
            log.action_taken,
        ) == ("PHOTO", str(pending_photo.id), True, "[]", "APPROVED")

    async def test_reject_logged_with_reason(
        self, test_db: AsyncSession, test_user: User, pending_photo: Photo, admin_user: User
    ):
        await PhotoModerationService.review_photo(
            db=test_db,
            photo_id=pending_photo.id,
            admin_id=admin_user.id,
            status="REJECTED",
            rejection_reason="包含不当内容",
        )

        [log] = await self._logs(test_db, test_user)
        assert (
            log.content_type,
            log.original_content,
            log.is_approved,
            log.violations,
            log.action_taken,
        ) == ("PHOTO", str(pending_photo.id), False, '["包含不当内容"]', "REJECTED")


@pytest.mark.asyncio
class TestPhotoQueries:
    """列表分页、详情栏位与统计数字"""

    async def test_pending_list_paginates_oldest_first(
        self, test_db: AsyncSession, test_user: User, test_profile: Profile, admin_user: User
    ):
        """依上传时间由旧到新分页；列表栏位属于照片拥有者而非审核者"""
        base = datetime(2026, 1, 1, tzinfo=UTC)
        # 依新到旧插入，避免结果碰巧符合插入顺序
        photos = [
            make_photo(test_profile, f"page{i}", "PENDING", created_at=base + timedelta(hours=i))
            for i in (2, 0, 1)
        ]
        approved = make_photo(
            test_profile, "approved", "APPROVED", created_at=base, reviewed_by=admin_user.id
        )
        test_db.add_all([*photos, approved])
        await test_db.commit()
        by_hour = {p.created_at.hour: p for p in photos}

        page1, total1 = await PhotoModerationService.get_pending_photos(
            db=test_db, page=1, page_size=2
        )
        page2, total2 = await PhotoModerationService.get_pending_photos(
            db=test_db, page=2, page_size=2
        )

        assert (total1, total2) == (3, 3)
        assert [p["id"] for p in page1] == [str(by_hour[0].id), str(by_hour[1].id)]
        assert [p["id"] for p in page2] == [str(by_hour[2].id)]
        assert page1[0] == {
            "id": str(by_hour[0].id),
            "url": "/uploads/photos/test/page0.jpg",
            "thumbnail_url": "/uploads/photos/test/page0_thumb.jpg",
            "profile_id": str(test_profile.id),
            "user_id": str(test_user.id),
            "user_email": "p***t@example.com",
            "display_name": "测试用户",
            "moderation_status": "PENDING",
            "created_at": base.isoformat(),
            "file_size": 1000,
            "width": 100,
            "height": 80,
        }

        # 依状态筛选时，使用者栏位仍是照片拥有者（照片也以 reviewed_by 关联到审核者）
        [approved_row], _ = await PhotoModerationService.get_pending_photos(
            db=test_db, status="APPROVED"
        )
        assert approved_row["user_id"] == str(test_user.id)

    async def test_detail_includes_review_fields(
        self, test_db: AsyncSession, test_user: User, test_profile: Profile, admin_user: User
    ):
        created = datetime(2026, 1, 1, tzinfo=UTC)
        reviewed = datetime(2026, 1, 2, tzinfo=UTC)
        photo = make_photo(
            test_profile,
            "detail",
            "REJECTED",
            created_at=created,
            reviewed_at=reviewed,
            reviewed_by=admin_user.id,
            rejection_reason="裸露内容",
            auto_moderation_score=12,
            auto_moderation_labels='["label"]',
        )
        test_db.add(photo)
        await test_db.commit()

        detail = await PhotoModerationService.get_photo_detail(test_db, photo.id)

        assert detail == {
            "id": str(photo.id),
            "url": "/uploads/photos/test/detail.jpg",
            "thumbnail_url": "/uploads/photos/test/detail_thumb.jpg",
            "profile_id": str(test_profile.id),
            "user_id": str(test_user.id),
            "user_email": "p***t@example.com",
            "display_name": "测试用户",
            "moderation_status": "REJECTED",
            "rejection_reason": "裸露内容",
            "reviewed_at": reviewed.isoformat(),
            "created_at": created.isoformat(),
            "file_size": 1000,
            "width": 100,
            "height": 80,
            "mime_type": "image/jpeg",
            "auto_moderation_score": 12,
            "auto_moderation_labels": '["label"]',
        }

    async def test_detail_of_unreviewed_photo(self, test_db: AsyncSession, pending_photo: Photo):
        detail = await PhotoModerationService.get_photo_detail(test_db, pending_photo.id)

        assert (detail["reviewed_at"], detail["rejection_reason"]) == (None, None)

    async def test_stats_counts_today_by_utc_date(
        self, test_db: AsyncSession, test_profile: Profile, monkeypatch
    ):
        """「今日」以 UTC 日期计算，从 00:00:00 起算（含）

        模拟部署在 UTC+8 主机、UTC 时间 1/1 20:34:56.789（当地已是 1/2 04:34）。
        时分秒都不为 0，才看得出「今日起点」是否归零到 00:00:00.000000。
        """
        frozen_utc = datetime(2026, 1, 1, 20, 34, 56, 789000, tzinfo=UTC)
        real_datetime = photo_moderation.datetime

        class _Utc8Datetime(real_datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is None:
                    return (frozen_utc + timedelta(hours=8)).replace(tzinfo=None)
                return frozen_utc.astimezone(tz)

        today = datetime(2026, 1, 1, tzinfo=UTC)
        just_before = today - timedelta(seconds=1)
        test_db.add_all(
            [
                make_photo(test_profile, "p_today", "PENDING", created_at=today),
                make_photo(test_profile, "p_yesterday", "PENDING", created_at=just_before),
                make_photo(test_profile, "a_today", "APPROVED", reviewed_at=today),
                make_photo(test_profile, "a_yesterday", "APPROVED", reviewed_at=just_before),
                make_photo(
                    test_profile,
                    "r_today",
                    "REJECTED",
                    created_at=today + timedelta(hours=5),
                    reviewed_at=today + timedelta(hours=6),
                ),
            ]
        )
        await test_db.commit()
        monkeypatch.setattr(photo_moderation, "datetime", _Utc8Datetime)

        stats = await PhotoModerationService.get_stats(test_db)

        assert stats == {
            "total_photos": 5,
            "pending_photos": 2,
            "approved_photos": 2,
            "rejected_photos": 1,
            "today_pending": 1,
            "today_reviewed": 2,
        }

    async def test_pending_list_empty(self, test_db: AsyncSession):
        assert await PhotoModerationService.get_pending_photos(db=test_db) == ([], 0)

    async def test_reviewed_at_is_utc_on_utc8_host(
        self, test_db: AsyncSession, pending_photo: Photo, admin_user: User, monkeypatch
    ):
        """审核时间以 UTC 记录：在 UTC+8 主机误用 now() 会存成 8 小时后"""
        real_datetime = photo_moderation.datetime

        class _Utc8Datetime(real_datetime):
            @classmethod
            def now(cls, tz=None):
                utc_now = real_datetime.now(UTC)
                if tz is None:
                    return (utc_now + timedelta(hours=8)).replace(tzinfo=None)
                return utc_now.astimezone(tz)

        monkeypatch.setattr(photo_moderation, "datetime", _Utc8Datetime)
        before = datetime.now(UTC)

        await PhotoModerationService.review_photo(
            db=test_db, photo_id=pending_photo.id, admin_id=admin_user.id, status="APPROVED"
        )

        await test_db.refresh(pending_photo)
        assert before <= pending_photo.reviewed_at <= datetime.now(UTC)

    async def test_stats_empty(self, test_db: AsyncSession):
        assert await PhotoModerationService.get_stats(test_db) == {
            "total_photos": 0,
            "pending_photos": 0,
            "approved_photos": 0,
            "rejected_photos": 0,
            "today_pending": 0,
            "today_reviewed": 0,
        }
