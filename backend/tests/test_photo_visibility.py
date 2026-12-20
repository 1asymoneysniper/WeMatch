"""照片公开可见性测试

验证巡逻制审核语意在所有公开面的落地：
- PENDING 照片可见（先上架、事后审核）
- REJECTED 照片不得出现在探索卡片、配对列表、对话头像
- 完整度只计算未被驳回的照片
"""

import uuid
from io import BytesIO

import pytest
import pytest_asyncio
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.discovery import _get_user_avatar
from app.models.match import Match
from app.models.profile import InterestTag, Photo, Profile, check_profile_completeness
from app.models.user import User


def _create_test_image() -> BytesIO:
    """创建一个有效的测试 JPEG 图片"""
    img = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    img.save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer


async def _upload_photo(client: AsyncClient, token: str) -> dict:
    """上传一张照片并回传 PhotoResponse"""
    response = await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("photo.jpg", _create_test_image(), "image/jpeg")},
    )
    assert response.status_code == 201, f"Failed to upload photo: {response.text}"
    return response.json()


async def _reject_photo(test_db: AsyncSession, photo_id: str):
    """将照片标记为审核驳回"""
    result = await test_db.execute(select(Photo).where(Photo.id == uuid.UUID(photo_id)))
    photo = result.scalar_one()
    photo.moderation_status = "REJECTED"
    photo.rejection_reason = "测试驳回"
    await test_db.commit()


async def _create_match(test_db: AsyncSession, user_a: uuid.UUID, user_b: uuid.UUID) -> str:
    """直接建立配对（确保 user1_id < user2_id）"""
    user1_id, user2_id = (user_a, user_b) if user_a < user_b else (user_b, user_a)
    match = Match(user1_id=user1_id, user2_id=user2_id, status="ACTIVE")
    test_db.add(match)
    await test_db.commit()
    await test_db.refresh(match)
    return str(match.id)


@pytest_asyncio.fixture
async def visibility_profiles(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """建立 Alice / Bob 完整档案；Bob 有两张照片（第一张为主头像）"""
    alice_token = auth_user_pair["alice"]["token"]
    bob_token = auth_user_pair["bob"]["token"]

    for name, gender, token, prefs in [
        ("Alice", "female", alice_token, {"gender_preference": "male"}),
        ("Bob", "male", bob_token, {"gender_preference": "female"}),
    ]:
        response = await client.post(
            "/api/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "display_name": name,
                "gender": gender,
                "bio": "喜欢旅游和美食",
                "location": {
                    "latitude": 25.0330,
                    "longitude": 121.5654,
                    "location_name": "台北市信义区",
                },
            },
        )
        assert response.status_code == 201, f"Failed to create {name} profile: {response.text}"

        response = await client.patch(
            "/api/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"min_age_preference": 18, "max_age_preference": 99, **prefs},
        )
        assert response.status_code == 200, f"Failed to update {name} prefs: {response.text}"

    # 建立兴趣标签并设定给双方
    result = await test_db.execute(select(InterestTag).limit(4))
    tags = result.scalars().all()
    if len(tags) < 4:
        for tag in [
            InterestTag(name="旅游", category="lifestyle", icon="✈️"),
            InterestTag(name="美食", category="lifestyle", icon="🍔"),
            InterestTag(name="运动", category="sports", icon="⚽"),
            InterestTag(name="音乐", category="entertainment", icon="🎵"),
        ]:
            test_db.add(tag)
        await test_db.commit()
        result = await test_db.execute(select(InterestTag).limit(4))
        tags = result.scalars().all()

    tag_ids = [str(tag.id) for tag in tags[:4]]
    for token in (alice_token, bob_token):
        response = await client.put(
            "/api/profile/interests",
            headers={"Authorization": f"Bearer {token}"},
            json={"interest_ids": tag_ids},
        )
        assert response.status_code == 200, f"Failed to set interests: {response.text}"

    # Alice 一张照片、Bob 两张照片（第一张自动成为主头像）
    await _upload_photo(client, alice_token)
    bob_photos = [await _upload_photo(client, bob_token) for _ in range(2)]

    # 取得双方 user_id
    users = {}
    for name in ("alice", "bob"):
        result = await test_db.execute(
            select(User).where(User.email == auth_user_pair[name]["email"])
        )
        users[name] = result.scalar_one()

    return {
        "alice": {"token": alice_token, "user_id": users["alice"].id},
        "bob": {"token": bob_token, "user_id": users["bob"].id},
        "bob_photos": bob_photos,
    }


@pytest.mark.asyncio
async def test_browse_hides_rejected_photo(
    client: AsyncClient, visibility_profiles: dict, test_db: AsyncSession
):
    """探索卡片不含 REJECTED 照片，但 PENDING 照片可见（巡逻制）"""
    rejected, pending = visibility_profiles["bob_photos"]
    await _reject_photo(test_db, rejected["id"])

    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {visibility_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    bob_card = next(
        (u for u in response.json() if u["user_id"] == str(visibility_profiles["bob"]["user_id"])),
        None,
    )
    assert bob_card is not None, "Bob 应出现在探索结果中（PENDING 照片不影响上架）"
    assert rejected["url"] not in bob_card["photos"]
    assert pending["url"] in bob_card["photos"]


@pytest.mark.asyncio
async def test_matches_list_hides_rejected_photo(
    client: AsyncClient, visibility_profiles: dict, test_db: AsyncSession
):
    """配对列表不含 REJECTED 照片"""
    rejected, pending = visibility_profiles["bob_photos"]
    await _reject_photo(test_db, rejected["id"])
    await _create_match(
        test_db, visibility_profiles["alice"]["user_id"], visibility_profiles["bob"]["user_id"]
    )

    response = await client.get(
        "/api/discovery/matches",
        headers={"Authorization": f"Bearer {visibility_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    matches = response.json()
    assert len(matches) == 1
    photos = matches[0]["matched_user"]["photos"]
    assert rejected["url"] not in photos
    assert pending["url"] in photos


@pytest.mark.asyncio
async def test_conversation_avatar_skips_rejected_photo(
    client: AsyncClient, visibility_profiles: dict, test_db: AsyncSession
):
    """对话列表头像不使用 REJECTED 照片，改用下一张可见照片"""
    rejected, pending = visibility_profiles["bob_photos"]
    await _reject_photo(test_db, rejected["id"])  # 主头像被驳回
    await _create_match(
        test_db, visibility_profiles["alice"]["user_id"], visibility_profiles["bob"]["user_id"]
    )

    response = await client.get(
        "/api/messages/conversations",
        headers={"Authorization": f"Bearer {visibility_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    conversations = response.json()
    assert len(conversations) == 1
    assert conversations[0]["other_user_avatar"] == pending["url"]
    assert conversations[0]["other_user_avatar_thumb"] == pending["thumbnail_url"]


@pytest.mark.asyncio
async def test_conversation_avatar_none_when_all_rejected(
    client: AsyncClient, visibility_profiles: dict, test_db: AsyncSession
):
    """对方所有照片皆被驳回时，头像为 None"""
    for photo in visibility_profiles["bob_photos"]:
        await _reject_photo(test_db, photo["id"])
    await _create_match(
        test_db, visibility_profiles["alice"]["user_id"], visibility_profiles["bob"]["user_id"]
    )

    response = await client.get(
        "/api/messages/conversations",
        headers={"Authorization": f"Bearer {visibility_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    conversations = response.json()
    assert len(conversations) == 1
    assert conversations[0]["other_user_avatar"] is None
    assert conversations[0]["other_user_avatar_thumb"] is None


# ========== 完整度与 public_photos 单元测试（不需资料库） ==========


def _make_profile(photos: list[Photo]) -> Profile:
    """建立含基本资料与 3 个兴趣的暂时性 Profile"""
    profile = Profile(display_name="测试用户", gender="male", bio="测试简介")
    profile.photos = photos
    profile.interests = [InterestTag(name=f"tag{i}", category="lifestyle") for i in range(3)]
    return profile


def test_completeness_ignores_rejected_photos():
    """完整度：只有被驳回的照片时不算完整"""
    profile = _make_profile(
        [Photo(url="/uploads/a.jpg", display_order=0, moderation_status="REJECTED")]
    )
    assert check_profile_completeness(profile) is False


def test_completeness_counts_pending_photo():
    """完整度：PENDING 照片计入（巡逻制）"""
    profile = _make_profile(
        [Photo(url="/uploads/a.jpg", display_order=0, moderation_status="PENDING")]
    )
    assert check_profile_completeness(profile) is True


def test_public_photos_filters_rejected_and_sorts():
    """public_photos：排除 REJECTED 并依 display_order 排序"""
    photo_b = Photo(url="/uploads/b.jpg", display_order=1, moderation_status="APPROVED")
    photo_a = Photo(url="/uploads/a.jpg", display_order=0, moderation_status="PENDING")
    rejected = Photo(url="/uploads/x.jpg", display_order=2, moderation_status="REJECTED")
    profile = _make_profile([photo_b, rejected, photo_a])

    assert [p.url for p in profile.public_photos] == ["/uploads/a.jpg", "/uploads/b.jpg"]


def test_match_notification_avatar_skips_rejected_photo():
    """配对通知头像：REJECTED 照片即使挂着主头像旗标也不得回传"""
    rejected_primary = Photo(
        url="/uploads/x.jpg",
        display_order=0,
        moderation_status="REJECTED",
        is_profile_picture=True,
    )
    pending = Photo(
        url="/uploads/a.jpg",
        display_order=1,
        moderation_status="PENDING",
        is_profile_picture=False,
    )
    profile = _make_profile([rejected_primary, pending])

    assert _get_user_avatar(profile) == "/uploads/a.jpg"


def test_match_notification_avatar_none_when_all_rejected():
    """配对通知头像：全部照片被驳回时回传 None"""
    rejected = Photo(
        url="/uploads/x.jpg",
        display_order=0,
        moderation_status="REJECTED",
        is_profile_picture=True,
    )

    assert _get_user_avatar(_make_profile([rejected])) is None
    assert _get_user_avatar(None) is None
