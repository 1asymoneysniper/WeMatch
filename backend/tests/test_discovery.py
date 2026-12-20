"""探索与配对功能测试"""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest
from dateutil.relativedelta import relativedelta
from geoalchemy2.functions import ST_MakePoint, ST_SetSRID
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.discovery import FREE_DAILY_LIKE_LIMIT
from app.models.match import BlockedUser, Like, Pass
from app.models.profile import InterestTag, Photo, Profile, profile_interests
from app.models.user import User
from app.services import matching_service


@pytest.fixture
async def completed_profiles(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """创建完整的个人档案（包含照片和兴趣）"""
    # Alice 的档案
    response = await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {auth_user_pair['alice']['token']}"},
        json={
            "display_name": "Alice",
            "gender": "female",
            "bio": "喜欢旅游和美食",
            "location": {
                "latitude": 25.0330,
                "longitude": 121.5654,
                "location_name": "台北市信义区",
            },
        },
    )
    assert response.status_code == 201, (
        f"Failed to create Alice profile: status={response.status_code}, body={response.text}"
    )

    # 更新 Alice 的偏好设定
    response = await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {auth_user_pair['alice']['token']}"},
        json={
            "min_age_preference": 25,
            "max_age_preference": 40,
            "max_distance_km": 50,
            "gender_preference": "male",
        },
    )
    assert response.status_code == 200, (
        f"Failed to update Alice preferences: status={response.status_code}, body={response.text}"
    )

    # Bob 的档案
    response = await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {auth_user_pair['bob']['token']}"},
        json={
            "display_name": "Bob",
            "gender": "male",
            "bio": "热爱运动和旅游",
            "location": {
                "latitude": 25.0500,
                "longitude": 121.5500,
                "location_name": "台北市大安区",
            },
        },
    )
    assert response.status_code == 201, (
        f"Failed to create Bob profile: status={response.status_code}, body={response.text}"
    )

    # 更新 Bob 的偏好设定
    response = await client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {auth_user_pair['bob']['token']}"},
        json={
            "min_age_preference": 22,
            "max_age_preference": 35,
            "max_distance_km": 30,
            "gender_preference": "female",
        },
    )
    assert response.status_code == 200, (
        f"Failed to update Bob preferences: status={response.status_code}, body={response.text}"
    )

    # 建立测试用的兴趣标签
    result = await test_db.execute(select(InterestTag).limit(5))
    existing_tags = result.scalars().all()

    # 如果没有兴趣标签，先建立一些
    if len(existing_tags) < 5:
        tags_to_create = [
            InterestTag(name="旅游", category="lifestyle", icon="✈️"),
            InterestTag(name="美食", category="lifestyle", icon="🍔"),
            InterestTag(name="运动", category="sports", icon="⚽"),
            InterestTag(name="音乐", category="entertainment", icon="🎵"),
            InterestTag(name="电影", category="entertainment", icon="🎬"),
        ]
        for tag in tags_to_create:
            test_db.add(tag)
        await test_db.commit()

        # 重新取得标签
        result = await test_db.execute(select(InterestTag).limit(5))
        existing_tags = result.scalars().all()

    # 取得标签 ID
    tag_ids = [str(tag.id) for tag in existing_tags[:5]]

    # 为 Alice 和 Bob 设定兴趣标签
    response = await client.put(
        "/api/profile/interests",
        headers={"Authorization": f"Bearer {auth_user_pair['alice']['token']}"},
        json={"interest_ids": tag_ids[:4]},  # 使用前 4 个标签
    )
    assert response.status_code == 200, (
        f"Failed to set Alice interests: status={response.status_code}, body={response.text}"
    )

    response = await client.put(
        "/api/profile/interests",
        headers={"Authorization": f"Bearer {auth_user_pair['bob']['token']}"},
        json={"interest_ids": tag_ids[1:5]},  # 使用后 4 个标签（有共同兴趣）
    )
    assert response.status_code == 200, (
        f"Failed to set Bob interests: status={response.status_code}, body={response.text}"
    )

    # 上传测试照片
    def create_test_image():
        """创建一个有效的测试图片"""
        img = Image.new("RGB", (100, 100), color="red")
        buffer = BytesIO()
        img.save(buffer, format="JPEG")
        buffer.seek(0)
        return buffer

    # Alice 上传照片
    test_image = create_test_image()
    response = await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {auth_user_pair['alice']['token']}"},
        files={"file": ("photo.jpg", test_image, "image/jpeg")},
    )
    assert response.status_code == 201, (
        f"Failed to upload Alice photo: status={response.status_code}, body={response.text}"
    )

    # Bob 上传照片
    test_image = create_test_image()
    response = await client.post(
        "/api/profile/photos",
        headers={"Authorization": f"Bearer {auth_user_pair['bob']['token']}"},
        files={"file": ("photo.jpg", test_image, "image/jpeg")},
    )
    assert response.status_code == 201, (
        f"Failed to upload Bob photo: status={response.status_code}, body={response.text}"
    )

    # 验证档案完整度
    response = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {auth_user_pair['alice']['token']}"}
    )
    alice_profile = response.json()
    assert alice_profile.get("is_complete") is True, f"Alice profile not complete: {alice_profile}"

    response = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {auth_user_pair['bob']['token']}"}
    )
    bob_profile = response.json()
    assert bob_profile.get("is_complete") is True, f"Bob profile not complete: {bob_profile}"

    return auth_user_pair


@pytest.mark.asyncio
async def test_browse_users_without_profile(client: AsyncClient, auth_user_pair: dict):
    """测试：未完成档案无法浏览"""
    response = await client.get(
        "/api/discovery/browse",
        headers={"Authorization": f"Bearer {auth_user_pair['alice']['token']}"},
    )

    assert response.status_code == 400
    assert "个人档案" in response.json()["detail"]


@pytest.mark.asyncio
async def test_browse_users_success(client: AsyncClient, completed_profiles: dict):
    """测试：成功浏览候选人"""
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    candidates = response.json()

    # Alice 应该看到 Bob（原本以 if len > 0 包住断言，回传空阵列也会通过）
    assert [c["display_name"] for c in candidates] == ["Bob"]
    candidate = candidates[0]
    assert "age" in candidate
    assert "distance_km" in candidate
    assert "interests" in candidate
    assert "match_score" in candidate


async def test_browse_returns_common_interests_with_viewer(
    client: AsyncClient, completed_profiles: dict
):
    """探索卡片回传与浏览者的共同兴趣（配对理由）

    fixture：Alice 持有 tags[0:4]、Bob 持有 tags[1:5]
    → 共同兴趣 = tags[1:4]（3 个），Bob 独有 tags[4] 不得出现在 common_interests
    """
    alice_headers = completed_profiles["alice"]["headers"]
    bob_headers = completed_profiles["bob"]["headers"]
    alice_interests = {
        i["name"]
        for i in (await client.get("/api/profile", headers=alice_headers)).json()["interests"]
    }
    bob_user_id = (await client.get("/api/profile", headers=bob_headers)).json()["user_id"]

    response = await client.get("/api/discovery/browse?limit=10", headers=alice_headers)
    assert response.status_code == 200
    bob = next(c for c in response.json() if c["user_id"] == bob_user_id)

    assert "common_interests" in bob
    assert len(bob["common_interests"]) == 3
    assert set(bob["common_interests"]) == alice_interests & set(bob["interests"])
    # Bob 独有的兴趣不能混进共同兴趣
    assert set(bob["interests"]) - set(bob["common_interests"])


async def _create_candidate_pool(
    test_db: AsyncSession,
    count: int,
    *,
    prefix: str,
    latitude: float,
    last_active: datetime | None = None,
    date_of_birth: date = date(1995, 1, 1),
    gender: str = "male",
    id_start: int | None = None,
):
    """直接在 DB 建立候选人（绕过 API 以加速大量建立）

    分数构成（viewer 位于台北 25.0330, 121.5654）：
    - latitude=25.33（约 33km）+ last_active=None：距离 5 + 信任 4 = 9 分（低于门槛 15）
    - latitude=25.034（约 0.1km）+ last_active=now：距离 20 + 活跃 20 + 信任 4 = 44 分

    id_start：指定 user_id 为 UUID(int=id_start + i)。browse 依 user_id 分批扫描，
    需要控制候选人落在哪一批时使用（预设随机 UUID，批次归属不可预期）。
    """
    users = []
    for i in range(count):
        user = User(
            id=uuid.UUID(int=id_start + i) if id_start is not None else uuid.uuid4(),
            email=f"{prefix}{i}@example.com",
            password_hash="test-hash",
            date_of_birth=date_of_birth,
            is_active=True,
        )
        test_db.add(user)
        users.append(user)
    await test_db.flush()

    for i, user in enumerate(users):
        test_db.add(
            Profile(
                user_id=user.id,
                display_name=f"{prefix}{i}",
                gender=gender,
                location=ST_SetSRID(ST_MakePoint(121.5654, latitude), 4326),
                is_complete=True,
                is_visible=True,
                last_active=last_active,
            )
        )
    await test_db.commit()


@pytest.fixture
async def viewer_with_profile(client: AsyncClient, auth_user: dict) -> dict:
    """建立一个只有基本档案（含位置）的浏览者"""
    response = await client.post(
        "/api/profile",
        headers=auth_user["headers"],
        json={
            "display_name": "Viewer",
            "gender": "female",
            "location": {
                "latitude": 25.0330,
                "longitude": 121.5654,
                "location_name": "台北市信义区",
            },
        },
    )
    assert response.status_code == 201, f"Failed to create viewer profile: {response.text}"
    return auth_user


@pytest.mark.asyncio
async def test_browse_fills_limit_when_first_batch_is_low_score(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：候选池前段大多低分时，仍应凑满 limit 笔高分候选人

    回归测试：旧实作只捞 limit*3 笔（且无排序）再过滤低分者，
    当低分者集中在前段时会回传不足 limit 笔，即使资料库还有高分候选人。
    """
    # 15 个低分候选人 user_id 较小 → 第一批（limit*3 = 15 笔）全是低分
    await _create_candidate_pool(test_db, 15, prefix="lowscore", latitude=25.33, id_start=1)
    # 5 个高分候选人 user_id 较大 → 只会出现在第二批
    await _create_candidate_pool(
        test_db,
        5,
        prefix="highscore",
        latitude=25.034,
        last_active=datetime.now(UTC),
        id_start=1000,
    )

    response = await client.get(
        "/api/discovery/browse?limit=5",
        headers=viewer_with_profile["headers"],
    )

    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 5, f"应回传 5 笔高分候选人，实际只有 {len(candidates)} 笔"
    assert all(c["display_name"].startswith("highscore") for c in candidates)
    assert len({c["user_id"] for c in candidates}) == 5  # 分批 offset 正确，不重复


@pytest.mark.asyncio
async def test_browse_returns_all_qualified_when_fewer_than_limit(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：合格候选人少于 limit 时，回传全部且正常终止"""
    await _create_candidate_pool(test_db, 3, prefix="lowscore", latitude=25.33)
    await _create_candidate_pool(
        test_db, 2, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )

    response = await client.get(
        "/api/discovery/browse?limit=5",
        headers=viewer_with_profile["headers"],
    )

    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 2
    assert all(c["display_name"].startswith("highscore") for c in candidates)


def _birth_date(age: int) -> date:
    """昨天刚满 age 岁的生日（避开生日当天的边界）"""
    return date.today() - relativedelta(years=age, days=1)


@pytest.mark.asyncio
async def test_browse_card_age_and_match_score_use_candidate_data(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：卡片内容与配对分数由候选人实际资料算出

    评分函式本身有单元测试；这里验证 browse 把每个栏位都正确传了进去，
    因此每个因素都设成非预设值：
    共同兴趣 2 个 20 + 距离约 0.1km 20 + 刚上线 20 + 照片 1 张 0.5 + 自介 2 + 信任 80 分 5 = 67.5
    """
    await _create_candidate_pool(
        test_db,
        1,
        prefix="wired",
        latitude=25.034,
        last_active=datetime.now(UTC),
        date_of_birth=_birth_date(30),
    )
    candidate = (
        await test_db.execute(select(Profile).where(Profile.display_name == "wired0"))
    ).scalar_one()
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    viewer = (
        await test_db.execute(select(Profile).where(Profile.user_id == viewer_id))
    ).scalar_one()

    tags = [InterestTag(name=f"评分兴趣{i}", category="test") for i in range(3)]
    test_db.add_all(tags)
    await test_db.flush()
    await test_db.execute(
        insert(profile_interests),
        [{"profile_id": viewer.id, "interest_id": tag.id} for tag in tags[:2]]
        + [{"profile_id": candidate.id, "interest_id": tag.id} for tag in tags],
    )
    test_db.add(
        Photo(
            profile_id=candidate.id,
            url="/uploads/wired0.jpg",
            display_order=0,
            moderation_status="APPROVED",
        )
    )
    candidate.bio = "喜欢爬山"
    candidate.location_name = "台北市信义区"
    await test_db.execute(update(User).where(User.id == candidate.user_id).values(trust_score=80))
    await test_db.commit()
    test_db.expire_all()  # 兴趣以 core insert 写入，让已载入的 relationship 重新读取

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    [card] = response.json()
    assert card["age"] == 30
    assert card["match_score"] == 67.5  # 保留一位小数
    assert card["distance_km"] == 0.1  # 约 111 公尺，四舍五入到一位小数
    assert (card["gender"], card["bio"], card["location_name"]) == (
        "male",
        "喜欢爬山",
        "台北市信义区",
    )
    assert card["photos"] == ["/uploads/wired0.jpg"]


@pytest.mark.asyncio
async def test_browse_respects_viewer_age_and_distance_preferences(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：浏览者自订的年龄与距离偏好会过滤候选人"""
    response = await client.patch(
        "/api/profile",
        headers=viewer_with_profile["headers"],
        json={"min_age_preference": 30, "max_age_preference": 35, "max_distance_km": 10},
    )
    assert response.status_code == 200
    now = datetime.now(UTC)
    for prefix, latitude, age in [
        ("match", 25.034, 32),
        ("far", 25.30, 32),  # 约 30km，超出 10km
        ("young", 25.034, 25),
        ("old", 25.034, 40),
    ]:
        await _create_candidate_pool(
            test_db,
            1,
            prefix=prefix,
            latitude=latitude,
            last_active=now,
            date_of_birth=_birth_date(age),
        )

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert [c["display_name"] for c in response.json()] == ["match0"]


@pytest.mark.asyncio
async def test_browse_excludes_hidden_incomplete_inactive_and_self(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：隐藏、未完成、停权的用户与浏览者自己都不会出现在探索

    浏览者自己的档案也设为完整可见，确保是 user_id 条件（而非其他条件）把自己排除。
    """
    now = datetime.now(UTC)
    for prefix in ["visible", "hidden", "incomplete", "banned"]:
        await _create_candidate_pool(test_db, 1, prefix=prefix, latitude=25.034, last_active=now)
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    for condition, values in [
        (Profile.display_name == "hidden0", {"is_visible": False}),
        (Profile.display_name == "incomplete0", {"is_complete": False}),
        (Profile.user_id == viewer_id, {"is_complete": True, "is_visible": True}),
    ]:
        await test_db.execute(update(Profile).where(condition).values(**values))
    await test_db.execute(
        update(User).where(User.email == "banned0@example.com").values(is_active=False)
    )
    await test_db.commit()
    test_db.expire_all()

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert [c["display_name"] for c in response.json()] == ["visible0"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("preference", "expected"),
    [
        ("male", ["male0"]),
        ("female", ["female0"]),
        ("both", ["female0", "male0"]),
        ("all", ["female0", "male0", "non_binary0"]),
    ],
)
async def test_browse_gender_preference(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession, preference, expected
):
    """测试：性别偏好过滤（both = 男 + 女；all = 不限）"""
    response = await client.patch(
        "/api/profile",
        headers=viewer_with_profile["headers"],
        json={"gender_preference": preference},
    )
    assert response.status_code == 200
    for gender in ["male", "female", "non_binary"]:
        await _create_candidate_pool(
            test_db, 1, prefix=gender, latitude=25.034, last_active=datetime.now(UTC), gender=gender
        )

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert sorted(c["display_name"] for c in response.json()) == expected


@pytest.mark.asyncio
async def test_browse_excludes_blocks_both_ways_and_only_my_passes(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：排除我封锁的、封锁我的、我 24h 内跳过的；别人之间的跳过不影响我"""
    now = datetime.now(UTC)
    prefixes = ["visible", "blocked_by_me", "blocked_me", "passed_by_me", "passed_by_other"]
    for prefix in prefixes:
        await _create_candidate_pool(test_db, 1, prefix=prefix, latitude=25.034, last_active=now)
    ids = dict(
        (
            await test_db.execute(
                select(User.email, User.id).where(
                    User.email.in_([f"{p}0@example.com" for p in prefixes])
                )
            )
        ).all()
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    test_db.add_all(
        [
            BlockedUser(blocker_id=viewer_id, blocked_id=ids["blocked_by_me0@example.com"]),
            BlockedUser(blocker_id=ids["blocked_me0@example.com"], blocked_id=viewer_id),
            Pass(from_user_id=viewer_id, to_user_id=ids["passed_by_me0@example.com"]),
            Pass(
                from_user_id=ids["visible0@example.com"],
                to_user_id=ids["passed_by_other0@example.com"],
            ),
        ]
    )
    await test_db.commit()

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert sorted(c["display_name"] for c in response.json()) == [
        "passed_by_other0",
        "visible0",
    ]


@pytest.mark.asyncio
async def test_browse_age_preference_boundaries(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：年龄偏好 30–35 的边界以生日当天为准

    今天满 30 → 纳入；明天才满 30（29 岁）→ 排除；
    明天才满 36（仍 35 岁）→ 纳入；今天满 36 → 排除。
    """
    response = await client.patch(
        "/api/profile",
        headers=viewer_with_profile["headers"],
        json={"min_age_preference": 30, "max_age_preference": 35},
    )
    assert response.status_code == 200
    today = date.today()
    for prefix, date_of_birth in [
        ("turns30today", today - relativedelta(years=30)),
        ("turns30tomorrow", today - relativedelta(years=30) + timedelta(days=1)),
        ("turns36tomorrow", today - relativedelta(years=36) + timedelta(days=1)),
        ("turns36today", today - relativedelta(years=36)),
    ]:
        await _create_candidate_pool(
            test_db,
            1,
            prefix=prefix,
            latitude=25.034,
            last_active=datetime.now(UTC),
            date_of_birth=date_of_birth,
        )

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    cards = {c["display_name"]: c["age"] for c in response.json()}
    assert cards == {"turns30today0": 30, "turns36tomorrow0": 35}


async def _viewer_user_id(test_db: AsyncSession, viewer: dict) -> uuid.UUID:
    return (
        await test_db.execute(select(User.id).where(User.email == viewer["email"]))
    ).scalar_one()


async def _candidate_user_ids_sorted(test_db: AsyncSession, prefix: str) -> list[uuid.UUID]:
    """依 user_id 升幂回传候选人 id（browse 分批扫描即依此顺序）"""
    result = await test_db.execute(
        select(User.id).where(User.email.like(f"{prefix}%")).order_by(User.id)
    )
    return list(result.scalars())


async def _like_viewer(test_db: AsyncSession, from_user_id: uuid.UUID, viewer_id: uuid.UUID):
    test_db.add(Like(from_user_id=from_user_id, to_user_id=viewer_id))
    await test_db.commit()


@pytest.mark.asyncio
async def test_browse_liked_me_candidate_bypasses_score_threshold(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """喜欢我的人即使配对分数低于门槛（9 < 15），仍要出现在候选列表"""
    await _create_candidate_pool(test_db, 3, prefix="lowscore", latitude=25.33)
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    admirer_id = (await _candidate_user_ids_sorted(test_db, "lowscore"))[1]
    await _like_viewer(test_db, admirer_id, viewer_id)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert [c["user_id"] for c in candidates] == [str(admirer_id)]
    # 分数本身维持真实值（低于门槛），只是豁免过滤
    assert candidates[0]["match_score"] < 15


@pytest.mark.asyncio
async def test_browse_liked_me_candidate_ranked_first_among_equal_scores(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """同分情况下，喜欢我的人排在最前面；且 match_score 不因加权而改变"""
    await _create_candidate_pool(
        test_db, 5, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    # 挑 user_id 最大者（稳定排序下原本会排最后）
    admirer_id = (await _candidate_user_ids_sorted(test_db, "highscore"))[-1]
    await _like_viewer(test_db, admirer_id, viewer_id)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 5
    assert candidates[0]["user_id"] == str(admirer_id)
    # 排序加权不可写进回传分数（卡片百分比须维持真实，避免泄漏讯号）
    scores = {c["match_score"] for c in candidates}
    assert len(scores) == 1, f"加权不应改变 match_score，实际出现多种分数：{scores}"


@pytest.mark.asyncio
async def test_browse_liked_me_candidate_found_beyond_first_batch(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """喜欢我的人排在扫描顺序尾端时，仍须被捞到

    limit=5 → 每批 15 笔；40 个高分候选人第一批就凑满 limit 后停止扫描。
    若 DB 查询不把「喜欢我的人」排前，user_id 最大者永远不会被扫到。
    """
    await _create_candidate_pool(
        test_db, 40, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    admirer_id = (await _candidate_user_ids_sorted(test_db, "highscore"))[-1]
    await _like_viewer(test_db, admirer_id, viewer_id)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 5
    assert candidates[0]["user_id"] == str(admirer_id)


@pytest.mark.asyncio
async def test_browse_liked_me_bonus_outranks_slightly_higher_scores(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """喜欢我的人分数略低（差距小于 LIKED_ME_SORT_BONUS）时，排序加权让他排在前面"""
    await _create_candidate_pool(
        test_db, 3, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    admirer_id, *others = await _candidate_user_ids_sorted(test_db, "highscore")
    # 其他人多了自介（+2 分），不加权时会排在喜欢我的人前面
    await test_db.execute(update(Profile).where(Profile.user_id.in_(others)).values(bio="嗨"))
    await test_db.commit()
    await _like_viewer(test_db, admirer_id, viewer_id)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert [c["user_id"] for c in candidates] == [str(i) for i in [admirer_id, *others]]
    assert [c["match_score"] for c in candidates] == [44.0, 46.0, 46.0]


@pytest.mark.asyncio
async def test_browse_only_likes_to_me_are_scanned_first(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """优先扫描只看「喜欢我」，喜欢别人的候选人不会插队

    limit=5 → 每批 15 笔。19 个候选人喜欢的是别人（不是我），若误把他们也排前，
    第一批就被他们占满，user_id 最大的喜欢我的人扫不到。
    """
    await _create_candidate_pool(
        test_db, 40, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    ids = await _candidate_user_ids_sorted(test_db, "highscore")
    admirer_id = ids[-1]
    test_db.add_all(Like(from_user_id=uid, to_user_id=ids[0]) for uid in ids[20:-1])
    await test_db.commit()
    await _like_viewer(test_db, admirer_id, viewer_id)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    # 同分时依 user_id 排序（分批 offset 依赖固定顺序）
    assert [c["user_id"] for c in response.json()] == [str(i) for i in [admirer_id, *ids[:4]]]


@pytest.mark.asyncio
async def test_browse_score_exactly_at_threshold_is_qualified(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """配对分数刚好等于门槛（15）算合格，此时不混入低分者

    约 13km 距离 10 + 信任 70 分 5 = 15
    """
    await _create_candidate_pool(test_db, 1, prefix="boundary", latitude=25.15)
    await _create_candidate_pool(test_db, 1, prefix="lowscore", latitude=25.33)
    [boundary_id] = await _candidate_user_ids_sorted(test_db, "boundary")
    await test_db.execute(update(User).where(User.id == boundary_id).values(trust_score=70))
    await test_db.commit()

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert [(c["display_name"], c["match_score"]) for c in candidates] == [("boundary0", 15.0)]


@pytest.mark.asyncio
async def test_browse_does_not_expose_liked_me_signal(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """回传栏位不得透露「对方已喜欢你」（等同免费送出 Likes You 功能）"""
    await _create_candidate_pool(
        test_db, 2, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    admirer_id = (await _candidate_user_ids_sorted(test_db, "highscore"))[0]
    await _like_viewer(test_db, admirer_id, viewer_id)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    for candidate in response.json():
        leaked = [k for k in candidate if "like" in k.lower()]
        assert not leaked, f"回传栏位泄漏喜欢讯号：{leaked}"


@pytest.mark.asyncio
async def test_browse_falls_back_to_low_score_when_no_qualified_candidates(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """合格池（>= MIN_MATCH_SCORE）为空时，自动放宽门槛回传低分候选人，而非空列表"""
    await _create_candidate_pool(test_db, 3, prefix="lowscore", latitude=25.33)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 3
    assert all(c["display_name"].startswith("lowscore") for c in candidates)
    assert all(c["match_score"] < 15 for c in candidates)


@pytest.mark.asyncio
async def test_browse_fallback_not_used_while_qualified_candidates_remain(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """只要还有合格候选人，就不混入低分者（门槛放宽只在合格池耗尽后启动）"""
    await _create_candidate_pool(test_db, 3, prefix="lowscore", latitude=25.33)
    await _create_candidate_pool(
        test_db, 1, prefix="highscore", latitude=25.034, last_active=datetime.now(UTC)
    )

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    candidates = response.json()
    assert [c["display_name"] for c in candidates] == ["highscore0"]


@pytest.mark.asyncio
async def test_browse_sorted_by_match_score_desc(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """测试：回传结果依配对分数由高到低排序

    inactive 组（近距离但无活跃纪录）约 24 分，active 组约 44 分，
    先插入低分组确保排序不是插入顺序的巧合。
    """
    await _create_candidate_pool(test_db, 3, prefix="inactive", latitude=25.034)
    await _create_candidate_pool(
        test_db, 3, prefix="active", latitude=25.034, last_active=datetime.now(UTC)
    )

    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers=viewer_with_profile["headers"],
    )

    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 6
    scores = [c["match_score"] for c in candidates]
    assert scores == sorted(scores, reverse=True), f"分数未由高到低排序: {scores}"
    assert all(c["display_name"].startswith("active") for c in candidates[:3])


# ========== 空池放宽建议 ==========


@pytest.mark.asyncio
async def test_expand_suggestions_distance(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """距离 50km 内没人、100km 内有 3 人 → 建议放宽距离到 100km（+3）"""
    # viewer 在台北 (25.0330)；latitude=25.75 约 80km
    await _create_candidate_pool(test_db, 3, prefix="far", latitude=25.75)
    await client.patch(
        "/api/profile", headers=viewer_with_profile["headers"], json={"max_distance_km": 50}
    )

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    data = response.json()
    distance = next(s for s in data["suggestions"] if s["type"] == "distance")
    assert distance["current_max_distance_km"] == 50
    assert distance["suggested_max_distance_km"] == 100
    assert distance["additional_candidates"] == 3
    # 年龄偏好为预设 18–99，无法再放宽 → 不应出现年龄建议
    assert not [s for s in data["suggestions"] if s["type"] == "age"]


@pytest.mark.asyncio
async def test_expand_suggestions_age(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """候选人 31 岁、偏好 22–27 → 建议放宽到 18–32（+N）"""
    await _create_candidate_pool(
        test_db, 2, prefix="near", latitude=25.034, last_active=datetime.now(UTC)
    )
    await client.patch(
        "/api/profile",
        headers=viewer_with_profile["headers"],
        json={"min_age_preference": 22, "max_age_preference": 27},
    )

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    data = response.json()
    age = next(s for s in data["suggestions"] if s["type"] == "age")
    assert (age["current_min_age"], age["current_max_age"]) == (22, 27)
    assert (age["suggested_min_age"], age["suggested_max_age"]) == (18, 32)
    assert age["additional_candidates"] == 2
    # 50km 内已有人但被年龄挡掉；距离放宽不会多出任何人 → 不建议距离
    assert not [s for s in data["suggestions"] if s["type"] == "distance"]


@pytest.mark.asyncio
async def test_expand_suggestions_count_only_additional_candidates(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """建议人数只计「放宽后多出来的」，不含目前已看得到的人

    目前可见 1 人（近、32 岁）；距离放宽到 100km 多 3 人（约 80km、32 岁）；
    年龄放宽到 20–40 多 1 人（近、38 岁）。
    """
    await client.patch(
        "/api/profile",
        headers=viewer_with_profile["headers"],
        json={"min_age_preference": 25, "max_age_preference": 35, "max_distance_km": 50},
    )
    for prefix, count, latitude, age in [
        ("visible", 1, 25.034, 32),
        ("far", 3, 25.75, 32),
        ("older", 1, 25.034, 38),
    ]:
        await _create_candidate_pool(
            test_db, count, prefix=prefix, latitude=latitude, date_of_birth=_birth_date(age)
        )

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    by_type = {s["type"]: s for s in response.json()["suggestions"]}
    assert by_type["distance"]["additional_candidates"] == 3
    assert (by_type["age"]["suggested_min_age"], by_type["age"]["suggested_max_age"]) == (20, 40)
    assert by_type["age"]["additional_candidates"] == 1


@pytest.mark.asyncio
async def test_expand_suggestions_omit_age_when_it_adds_nobody(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """年龄还能放宽，但放宽后没有多出任何人 → 只给距离建议"""
    await client.patch(
        "/api/profile",
        headers=viewer_with_profile["headers"],
        json={"min_age_preference": 25, "max_age_preference": 35},
    )
    await _create_candidate_pool(
        test_db, 2, prefix="far", latitude=25.75, date_of_birth=_birth_date(32)
    )

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert [s["type"] for s in response.json()["suggestions"]] == ["distance"]


@pytest.mark.asyncio
async def test_expand_suggestions_empty_when_relaxing_does_not_help(
    client: AsyncClient, viewer_with_profile: dict
):
    """放宽后仍然没人 → 不给任何建议"""
    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert response.json()["suggestions"] == []


@pytest.mark.asyncio
async def test_expand_suggestions_skip_distance_at_cap(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """距离已是上限 500km 时不建议再放宽距离"""
    await _create_candidate_pool(test_db, 1, prefix="far", latitude=25.75)
    await client.patch(
        "/api/profile", headers=viewer_with_profile["headers"], json={"max_distance_km": 500}
    )

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert not [s for s in response.json()["suggestions"] if s["type"] == "distance"]


@pytest.mark.asyncio
async def test_expand_suggestions_excludes_liked_and_blocked(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """放宽后多出来的人数要套用与 browse 相同的排除规则（已喜欢者不计）"""
    await _create_candidate_pool(test_db, 2, prefix="far", latitude=25.75)
    await client.patch(
        "/api/profile", headers=viewer_with_profile["headers"], json={"max_distance_km": 50}
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    liked_id = (await _candidate_user_ids_sorted(test_db, "far"))[0]
    test_db.add(Like(from_user_id=viewer_id, to_user_id=liked_id))
    await test_db.commit()

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    distance = next(s for s in response.json()["suggestions"] if s["type"] == "distance")
    assert distance["additional_candidates"] == 1


async def _clear_viewer_preferences(test_db: AsyncSession, viewer: dict) -> None:
    """把浏览者的年龄／距离偏好设为 NULL（模拟栏位加上预设值之前建立的旧资料）"""
    viewer_id = await _viewer_user_id(test_db, viewer)
    await test_db.execute(
        update(Profile)
        .where(Profile.user_id == viewer_id)
        .values(min_age_preference=None, max_age_preference=None, max_distance_km=None)
    )
    await test_db.commit()


@pytest.mark.asyncio
async def test_browse_null_preferences_fall_back_to_defaults(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """偏好为 NULL 时套用预设 18–99 岁、50 公里

    距离以 PostGIS 球面距离计算：纬度 25.47 约 48.4km、25.4889 约 50.5km（viewer 在 25.0330）
    """
    await _clear_viewer_preferences(test_db, viewer_with_profile)
    now = datetime.now(UTC)
    for prefix, age, latitude in [
        ("age18_", 18, 25.034),
        ("age99_", 99, 25.034),
        ("age100_", 100, 25.034),
        ("km48_", 30, 25.47),
        ("km50_5_", 30, 25.4889),
    ]:
        await _create_candidate_pool(
            test_db,
            1,
            prefix=prefix,
            latitude=latitude,
            last_active=now,
            date_of_birth=_birth_date(age),
        )

    response = await client.get(
        "/api/discovery/browse?limit=10", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert sorted(c["display_name"] for c in response.json()) == ["age18_0", "age99_0", "km48_0"]


@pytest.mark.asyncio
async def test_expand_suggestions_null_preferences_use_defaults(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession
):
    """偏好为 NULL 时，放宽建议以预设 50km、18–99 岁为基准

    约 60km 外有 30 岁与 100 岁各一人：放宽到 100km 只多 1 人（100 岁超出预设年龄上限）；
    18 岁的人已在预设范围内，因此不给年龄建议。
    """
    await _clear_viewer_preferences(test_db, viewer_with_profile)
    await _create_candidate_pool(
        test_db, 1, prefix="near18_", latitude=25.034, date_of_birth=_birth_date(18)
    )
    for prefix, age in [("far30_", 30), ("far100_", 100)]:
        await _create_candidate_pool(
            test_db, 1, prefix=prefix, latitude=25.575, date_of_birth=_birth_date(age)
        )

    response = await client.get(
        "/api/discovery/expand-suggestions", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert response.json()["suggestions"] == [
        {
            "type": "distance",
            "additional_candidates": 1,
            "current_max_distance_km": 50,
            "suggested_max_distance_km": 100,
        }
    ]


@pytest.mark.asyncio
async def test_expand_suggestions_requires_profile(client: AsyncClient, auth_user: dict):
    response = await client.get("/api/discovery/expand-suggestions", headers=auth_user["headers"])
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_like_user_success(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：成功喜欢用户"""
    # Alice 浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # Alice 喜欢 Bob
    response = await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["liked"] is True
    assert data["is_match"] is False  # Bob 还没喜欢 Alice
    assert data["match_id"] is None


@pytest.mark.asyncio
async def test_mutual_like_creates_match(client: AsyncClient, completed_profiles: dict):
    """测试：互相喜欢自动建立配对"""
    # Alice 浏览并取得 Bob 的 ID
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # Bob 浏览并取得 Alice 的 ID
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    candidates = response.json()
    alice_user_id = next((c["user_id"] for c in candidates if c["display_name"] == "Alice"), None)

    if not alice_user_id:
        pytest.skip("Bob 看不到 Alice")

    # Alice 喜欢 Bob
    await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    # Bob 喜欢 Alice（应该触发配对）
    response = await client.post(
        f"/api/discovery/like/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["liked"] is True
    assert data["is_match"] is True  # 配对成功！
    assert data["match_id"] is not None


@pytest.mark.asyncio
async def test_cannot_like_twice(client: AsyncClient, completed_profiles: dict):
    """测试：不能重复喜欢同一个用户"""
    # Alice 浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # 第一次喜欢（成功）
    response = await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 第二次喜欢（应该失败）
    response = await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 400
    assert "已经喜欢" in response.json()["detail"]


@pytest.mark.asyncio
async def test_pass_user(client: AsyncClient, completed_profiles: dict):
    """测试：跳过用户"""
    # Alice 浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # Alice 跳过 Bob
    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["passed"] is True


@pytest.mark.asyncio
async def test_pass_nonexistent_user_returns_404(client: AsyncClient, completed_profiles: dict):
    """测试：跳过不存在的用户回 404（外键违反不应回 500）"""
    response = await client.post(
        f"/api/discovery/pass/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_passed_user_not_shown_in_browse(client: AsyncClient, completed_profiles: dict):
    """测试：24 小时内跳过的用户不会出现在浏览列表"""
    # Alice 浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates_before = response.json()

    if len(candidates_before) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates_before[0]["user_id"]
    bob_name = candidates_before[0]["display_name"]

    # Alice 跳过 Bob
    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 重新浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates_after = response.json()

    # Bob 不应该出现在列表中（24 小时内）
    bob_in_list = any(c["user_id"] == bob_user_id for c in candidates_after)
    assert not bob_in_list, f"{bob_name} 应该被排除但仍出现在候选人列表"


@pytest.mark.asyncio
async def test_pass_window_counted_in_utc_on_utc8_host(
    client: AsyncClient, viewer_with_profile: dict, test_db: AsyncSession, monkeypatch
):
    """测试：跳过 24 小时的期限以 UTC 计算，与主机时区无关

    模拟部署在 UTC+8 主机：若误用不带时区的 now()，期限会少算 8 小时，
    20 小时前跳过的人就会提早重新出现。
    """
    real_datetime = matching_service.datetime

    class _Utc8Datetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            utc_now = real_datetime.now(UTC)
            if tz is None:
                return (utc_now + timedelta(hours=8)).replace(tzinfo=None)
            return utc_now.astimezone(tz)

        @classmethod
        def today(cls):
            return cls.now()

    await _create_candidate_pool(
        test_db, 1, prefix="passed", latitude=25.034, last_active=datetime.now(UTC)
    )
    viewer_id = await _viewer_user_id(test_db, viewer_with_profile)
    [passed_id] = await _candidate_user_ids_sorted(test_db, "passed")
    test_db.add(
        Pass(
            from_user_id=viewer_id,
            to_user_id=passed_id,
            passed_at=datetime.now(UTC) - timedelta(hours=20),
        )
    )
    await test_db.commit()
    monkeypatch.setattr(matching_service, "datetime", _Utc8Datetime)

    response = await client.get(
        "/api/discovery/browse?limit=5", headers=viewer_with_profile["headers"]
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_passed_user_reappears_after_24_hours(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：24 小时后跳过的用户会重新出现"""

    # 获取 Alice 的 user_id
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["alice"]["email"])
    )
    alice_user_id = result.scalar_one()

    # Alice 浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # Alice 跳过 Bob
    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 手动修改跳过时间为刚超过 24 小时（模拟时间过去；25 小时无法区分 24h 与 25h 的期限）
    old_time = datetime.now(UTC) - timedelta(hours=24, minutes=1)
    await test_db.execute(
        Pass.__table__.update()
        .where(Pass.from_user_id == alice_user_id, Pass.to_user_id == bob_user_id)
        .values(passed_at=old_time)
    )
    await test_db.commit()

    # 重新浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates_after = response.json()

    # Bob 应该重新出现（超过 24 小时）
    bob_in_list = any(c["user_id"] == bob_user_id for c in candidates_after)
    assert bob_in_list, "Bob 应该在 24 小时后重新出现"


@pytest.mark.asyncio
async def test_cannot_pass_self(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：不能跳过自己"""

    # 获取 Alice 的 user_id
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["alice"]["email"])
    )
    alice_user_id = result.scalar_one()

    response = await client.post(
        f"/api/discovery/pass/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 400
    assert "不能跳过自己" in response.json()["detail"]


@pytest.mark.asyncio
async def test_duplicate_pass_updates_time(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：重复跳过同一用户会更新时间"""

    # 获取 Alice 的 user_id
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["alice"]["email"])
    )
    alice_user_id = result.scalar_one()

    # Alice 浏览候选人
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # 第一次跳过
    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 查询第一次跳过的时间
    result = await test_db.execute(
        select(Pass.passed_at).where(
            Pass.from_user_id == alice_user_id, Pass.to_user_id == bob_user_id
        )
    )
    first_pass_time = result.scalar_one()

    # 等待 1 秒
    await asyncio.sleep(1)

    # 第二次跳过（应该更新时间）
    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 查询第二次跳过的时间
    await test_db.rollback()  # 重新载入资料
    result = await test_db.execute(
        select(Pass.passed_at).where(
            Pass.from_user_id == alice_user_id, Pass.to_user_id == bob_user_id
        )
    )
    second_pass_time = result.scalar_one()

    # 第二次的时间应该更新
    assert second_pass_time > first_pass_time, "重复跳过应该更新时间"


@pytest.mark.asyncio
async def test_get_matches_empty(client: AsyncClient, completed_profiles: dict):
    """测试：没有配对时返回空列表"""
    response = await client.get(
        "/api/discovery/matches",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    matches = response.json()
    assert isinstance(matches, list)


@pytest.mark.asyncio
async def test_get_matches_after_match(client: AsyncClient, completed_profiles: dict):
    """测试：配对后可以查看配对列表"""
    # 先建立配对（重复上面的互相喜欢流程）
    # Alice 浏览
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # Bob 浏览
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    candidates = response.json()
    alice_user_id = next((c["user_id"] for c in candidates if c["display_name"] == "Alice"), None)

    if not alice_user_id:
        pytest.skip("Bob 看不到 Alice")

    # 互相喜欢
    await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    await client.post(
        f"/api/discovery/like/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )

    # Alice 查看配对列表
    response = await client.get(
        "/api/discovery/matches",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    matches = response.json()
    assert len(matches) > 0

    match = matches[0]
    assert "match_id" in match
    assert "matched_user" in match
    assert match["matched_user"]["display_name"] == "Bob"


async def test_matches_return_common_interests_with_viewer(
    client: AsyncClient, completed_profiles: dict
):
    """配对列表也回传共同兴趣（与探索卡片同一套配对理由）

    fixture：Alice 持有 tags[0:4]、Bob 持有 tags[1:5] → 共同兴趣 3 个。
    双方各自查配对列表时，都应看到以「自己」为基准算出的共同兴趣。
    """
    alice_headers = completed_profiles["alice"]["headers"]
    bob_headers = completed_profiles["bob"]["headers"]
    alice = (await client.get("/api/profile", headers=alice_headers)).json()
    bob = (await client.get("/api/profile", headers=bob_headers)).json()
    expected = {i["name"] for i in alice["interests"]} & {i["name"] for i in bob["interests"]}
    assert len(expected) == 3  # fixture 前提，变了就该更新这个测试

    # 互相喜欢以建立配对
    await client.post(f"/api/discovery/like/{bob['user_id']}", headers=alice_headers)
    await client.post(f"/api/discovery/like/{alice['user_id']}", headers=bob_headers)

    # Alice 视角
    response = await client.get("/api/discovery/matches", headers=alice_headers)
    assert response.status_code == 200
    matched_bob = next(
        m["matched_user"] for m in response.json() if m["matched_user"]["user_id"] == bob["user_id"]
    )
    assert set(matched_bob["common_interests"]) == expected
    # 对方独有的兴趣不能混进共同兴趣
    assert set(matched_bob["interests"]) - set(matched_bob["common_interests"])

    # Bob 视角（对称）
    response = await client.get("/api/discovery/matches", headers=bob_headers)
    assert response.status_code == 200
    matched_alice = next(
        m["matched_user"]
        for m in response.json()
        if m["matched_user"]["user_id"] == alice["user_id"]
    )
    assert set(matched_alice["common_interests"]) == expected


@pytest.mark.asyncio
async def test_matches_return_last_active(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """配对列表回传对方的 last_active（前端据此显示在线状态）

    回归测试：前端 Matches 页一直读 matched_user.last_active 判断在线，
    但后端从未回传此栏位，导致在线标记永远不显示。
    """
    alice_headers = completed_profiles["alice"]["headers"]
    bob_headers = completed_profiles["bob"]["headers"]
    alice = (await client.get("/api/profile", headers=alice_headers)).json()
    bob = (await client.get("/api/profile", headers=bob_headers)).json()

    # 互相喜欢以建立配对
    await client.post(f"/api/discovery/like/{bob['user_id']}", headers=alice_headers)
    await client.post(f"/api/discovery/like/{alice['user_id']}", headers=bob_headers)

    # 直接设定 Bob 的最后活跃时间（配对建立后，避免被 like 请求的 middleware 覆盖）
    bob_active_at = datetime.now(UTC) - timedelta(minutes=2)
    result = await test_db.execute(
        select(Profile).where(Profile.user_id == uuid.UUID(bob["user_id"]))
    )
    bob_profile = result.scalar_one()
    bob_profile.last_active = bob_active_at
    await test_db.commit()

    # Alice 查配对列表应看到 Bob 的 last_active
    response = await client.get("/api/discovery/matches", headers=alice_headers)
    assert response.status_code == 200
    matched_bob = next(
        m["matched_user"] for m in response.json() if m["matched_user"]["user_id"] == bob["user_id"]
    )
    assert matched_bob["last_active"] is not None
    returned = datetime.fromisoformat(matched_bob["last_active"])
    assert abs((returned - bob_active_at).total_seconds()) < 1


@pytest.mark.asyncio
async def test_matches_return_distance(client: AsyncClient, completed_profiles: dict):
    """配对列表回传与对方的距离（与探索卡片同一套算法）

    回归测试：前端 Matches 页与 UserDetailModal 一直读 matched_user.distance_km，
    但 get_matches 从未计算距离，导致配对列表的距离永远不显示。
    fixture：Alice 在信义区、Bob 在大安区，实际距离约 2.4 公里。
    """
    alice_headers = completed_profiles["alice"]["headers"]
    bob_headers = completed_profiles["bob"]["headers"]
    alice = (await client.get("/api/profile", headers=alice_headers)).json()
    bob = (await client.get("/api/profile", headers=bob_headers)).json()

    # 互相喜欢以建立配对
    await client.post(f"/api/discovery/like/{bob['user_id']}", headers=alice_headers)
    await client.post(f"/api/discovery/like/{alice['user_id']}", headers=bob_headers)

    response = await client.get("/api/discovery/matches", headers=alice_headers)
    assert response.status_code == 200
    matched_bob = next(
        m["matched_user"] for m in response.json() if m["matched_user"]["user_id"] == bob["user_id"]
    )
    assert matched_bob["distance_km"] is not None
    assert 0 < matched_bob["distance_km"] < 10


@pytest.mark.asyncio
async def test_matches_return_zero_distance_when_same_location(
    client: AsyncClient, completed_profiles: dict
):
    """两人位置相同时距离回传 0.0，而非 None

    回归测试：`round(distance_km, 1) if distance_km else None` 把 0.0 当成 falsy，
    导致同一座标的配对对象距离被丢成 None，画面上完全不显示距离。
    """
    alice_headers = completed_profiles["alice"]["headers"]
    bob_headers = completed_profiles["bob"]["headers"]
    alice = (await client.get("/api/profile", headers=alice_headers)).json()

    # 把 Bob 搬到与 Alice 完全相同的座标
    response = await client.patch(
        "/api/profile",
        headers=bob_headers,
        json={
            "location": {
                "latitude": 25.0330,
                "longitude": 121.5654,
                "location_name": "台北市信义区",
            }
        },
    )
    assert response.status_code == 200
    bob = (await client.get("/api/profile", headers=bob_headers)).json()

    # 互相喜欢以建立配对
    await client.post(f"/api/discovery/like/{bob['user_id']}", headers=alice_headers)
    await client.post(f"/api/discovery/like/{alice['user_id']}", headers=bob_headers)

    response = await client.get("/api/discovery/matches", headers=alice_headers)
    assert response.status_code == 200
    matched_bob = next(
        m["matched_user"] for m in response.json() if m["matched_user"]["user_id"] == bob["user_id"]
    )
    assert matched_bob["distance_km"] == 0.0


@pytest.mark.asyncio
async def test_unmatch(client: AsyncClient, completed_profiles: dict):
    """测试：取消配对"""
    # 先建立配对
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    candidates = response.json()
    alice_user_id = next((c["user_id"] for c in candidates if c["display_name"] == "Alice"), None)

    if not alice_user_id:
        pytest.skip("Bob 看不到 Alice")

    await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    response = await client.post(
        f"/api/discovery/like/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )

    match_id = response.json()["match_id"]

    # Alice 取消配对
    response = await client.delete(
        f"/api/discovery/unmatch/{match_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    assert "取消配对" in response.json()["message"]

    # 确认配对列表中没有 Bob
    response = await client.get(
        "/api/discovery/matches",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    matches = response.json()
    bob_matches = [m for m in matches if m["matched_user"]["display_name"] == "Bob"]
    assert len(bob_matches) == 0


# ==================== 每日喜欢次数限制测试 ====================


def _make_mock_redis(initial_count: int = 0):
    """建立支援 incr/decr/expire 的 Mock Redis（原子性 INCR-then-check 模式）"""
    _storage: dict[str, int] = {}
    mock_conn = AsyncMock()

    async def mock_incr(key: str):
        _storage[key] = _storage.get(key, initial_count) + 1
        return _storage[key]

    async def mock_decr(key: str):
        _storage[key] = _storage.get(key, 0) - 1
        return _storage[key]

    async def mock_expire(key: str, ttl: int):
        return True

    mock_conn.incr = AsyncMock(side_effect=mock_incr)
    mock_conn.decr = AsyncMock(side_effect=mock_decr)
    mock_conn.expire = AsyncMock(side_effect=mock_expire)
    return mock_conn


@pytest.mark.asyncio
async def test_like_within_daily_limit(client: AsyncClient, completed_profiles: dict):
    """测试：每日限制内正常 like 成功"""
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # 初始计数为 0，INCR 后变 1，未超限
    mock_conn = _make_mock_redis(initial_count=0)

    with patch("app.api.discovery.redis_client.get_connection", return_value=mock_conn):
        response = await client.post(
            f"/api/discovery/like/{bob_user_id}",
            headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
        )

    assert response.status_code == 200
    assert response.json()["liked"] is True


@pytest.mark.asyncio
async def test_like_exceeds_daily_limit(client: AsyncClient, completed_profiles: dict):
    """测试：超过每日限制回传 429"""
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # 初始计数为 50，INCR 后变 51 > 50，触发限制并 DECR 回滚
    mock_conn = _make_mock_redis(initial_count=FREE_DAILY_LIKE_LIMIT)

    with patch("app.api.discovery.redis_client.get_connection", return_value=mock_conn):
        response = await client.post(
            f"/api/discovery/like/{bob_user_id}",
            headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
        )

    assert response.status_code == 429
    data = response.json()["detail"]
    assert data["message"] == "今日喜欢次数已达上限"
    assert data["daily_limit"] == FREE_DAILY_LIKE_LIMIT
    assert data["remaining"] == 0
    assert "reset_at" in data


@pytest.mark.asyncio
async def test_like_limit_resets_next_day(client: AsyncClient, completed_profiles: dict):
    """测试：跨天后计数归零（新 key），可再次 like"""
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # 初始计数为 0（模拟跨天后新 key），INCR 后变 1，未超限
    mock_conn = _make_mock_redis(initial_count=0)

    with patch("app.api.discovery.redis_client.get_connection", return_value=mock_conn):
        response = await client.post(
            f"/api/discovery/like/{bob_user_id}",
            headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
        )

    assert response.status_code == 200
    assert response.json()["liked"] is True


@pytest.mark.asyncio
async def test_like_redis_unavailable_fallback(client: AsyncClient, completed_profiles: dict):
    """测试：Redis 不可用时放行，不阻断核心功能"""
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()

    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")

    bob_user_id = candidates[0]["user_id"]

    # Mock Redis 连线抛出 RedisError
    import redis.asyncio as aioredis

    mock_conn = AsyncMock()
    mock_conn.incr = AsyncMock(side_effect=aioredis.RedisError("Connection refused"))

    with patch("app.api.discovery.redis_client.get_connection", return_value=mock_conn):
        response = await client.post(
            f"/api/discovery/like/{bob_user_id}",
            headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
        )

    # Redis 挂掉时应放行，不阻断 like
    assert response.status_code == 200
    assert response.json()["liked"] is True


# ==================== Likes You（谁喜欢我） ====================


@pytest.mark.asyncio
async def test_likes_you_empty(client: AsyncClient, completed_profiles: dict):
    """测试：没有人喜欢我时返回空列表"""
    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_likes_you_shows_liker(client: AsyncClient, completed_profiles: dict):
    """测试：Bob 喜欢 Alice 后，Alice 的谁喜欢我列表看得到 Bob（含共同兴趣与距离）"""
    # Bob 浏览找到 Alice 并喜欢
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    alice_user_id = next(
        (c["user_id"] for c in response.json() if c["display_name"] == "Alice"), None
    )
    if not alice_user_id:
        pytest.skip("Bob 看不到 Alice")

    response = await client.post(
        f"/api/discovery/like/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    assert response.status_code == 200

    # Alice 查看谁喜欢我
    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 200
    likers = response.json()
    assert len(likers) == 1
    liker = likers[0]
    assert liker["display_name"] == "Bob"
    # 共同兴趣（fixture 中 Alice/Bob 有 3 个重叠兴趣）与距离都应回传
    assert len(liker["common_interests"]) > 0
    assert liker["distance_km"] is not None
    # 此端点不计算配对分数
    assert liker["match_score"] is None

    # Bob 自己的列表不受影响（Alice 还没喜欢 Bob）
    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    assert response.json() == []


@pytest.mark.asyncio
async def test_likes_you_excludes_matched_user(client: AsyncClient, completed_profiles: dict):
    """测试：互相喜欢成为配对后，双方的谁喜欢我列表都不再出现对方"""
    # 互相喜欢建立配对
    response = await client.get(
        "/api/discovery/browse?limit=1",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()
    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")
    bob_user_id = candidates[0]["user_id"]

    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    alice_user_id = next(
        (c["user_id"] for c in response.json() if c["display_name"] == "Alice"), None
    )
    if not alice_user_id:
        pytest.skip("Bob 看不到 Alice")

    await client.post(
        f"/api/discovery/like/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    response = await client.post(
        f"/api/discovery/like/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.json()["is_match"] is True

    # 双方的谁喜欢我列表都应为空
    for who in ("alice", "bob"):
        response = await client.get(
            "/api/discovery/likes-you",
            headers={"Authorization": f"Bearer {completed_profiles[who]['token']}"},
        )
        assert response.json() == [], f"{who} 的谁喜欢我列表应排除已配对用户"


@pytest.mark.asyncio
async def test_likes_you_excludes_passed_user_within_24h(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：24 小时内跳过的用户不出现在谁喜欢我列表，过期后重新出现"""
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["alice"]["email"])
    )
    alice_user_id = result.scalar_one()

    # Bob 喜欢 Alice
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    target_id = next((c["user_id"] for c in response.json() if c["display_name"] == "Alice"), None)
    if not target_id:
        pytest.skip("Bob 看不到 Alice")
    await client.post(
        f"/api/discovery/like/{target_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )

    # Alice 跳过 Bob
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["bob"]["email"])
    )
    bob_user_id = result.scalar_one()
    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 24h 内：Bob 不出现
    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.json() == []

    # 模拟 25 小时后：Bob 重新出现
    old_time = datetime.now(UTC) - timedelta(hours=25)
    await test_db.execute(
        Pass.__table__.update()
        .where(Pass.from_user_id == alice_user_id, Pass.to_user_id == bob_user_id)
        .values(passed_at=old_time)
    )
    await test_db.commit()

    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    likers = response.json()
    assert len(likers) == 1
    assert likers[0]["display_name"] == "Bob"


@pytest.mark.asyncio
async def test_likes_you_excludes_blocked_user(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：封锁后不再出现在谁喜欢我列表"""
    # Bob 喜欢 Alice
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    target_id = next((c["user_id"] for c in response.json() if c["display_name"] == "Alice"), None)
    if not target_id:
        pytest.skip("Bob 看不到 Alice")
    await client.post(
        f"/api/discovery/like/{target_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )

    # Alice 封锁 Bob
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["bob"]["email"])
    )
    bob_user_id = result.scalar_one()
    response = await client.post(
        f"/api/safety/block/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
        json={"reason": "测试封锁"},
    )
    assert response.status_code == 201

    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.json() == []


@pytest.mark.asyncio
async def test_likes_you_like_back_creates_match(client: AsyncClient, completed_profiles: dict):
    """测试：从谁喜欢我列表按喜欢必定触发配对"""
    # Bob 喜欢 Alice
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    target_id = next((c["user_id"] for c in response.json() if c["display_name"] == "Alice"), None)
    if not target_id:
        pytest.skip("Bob 看不到 Alice")
    await client.post(
        f"/api/discovery/like/{target_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )

    # Alice 从谁喜欢我列表拿到 Bob，回喜欢
    response = await client.get(
        "/api/discovery/likes-you",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    likers = response.json()
    assert len(likers) == 1

    response = await client.post(
        f"/api/discovery/like/{likers[0]['user_id']}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["is_match"] is True
    assert data["match_id"] is not None


# ==================== Rewind（撤销跳过） ====================


@pytest.mark.asyncio
async def test_rewind_pass_success(client: AsyncClient, completed_profiles: dict):
    """测试：撤销跳过后，用户立即重新出现在探索列表"""
    # Alice 跳过 Bob
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    candidates = response.json()
    if len(candidates) == 0:
        pytest.skip("没有可配对的候选人")
    bob_user_id = candidates[0]["user_id"]

    response = await client.post(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200

    # 确认 Bob 已被排除
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert not any(c["user_id"] == bob_user_id for c in response.json())

    # 撤销跳过
    response = await client.delete(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 200
    assert response.json()["rewound"] is True

    # Bob 立即重新出现
    response = await client.get(
        "/api/discovery/browse?limit=10",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert any(c["user_id"] == bob_user_id for c in response.json()), "撤销跳过后应重新出现"


@pytest.mark.asyncio
async def test_rewind_without_pass_returns_404(client: AsyncClient, completed_profiles: dict):
    """测试：没有跳过记录时撤销回 404"""
    response = await client.delete(
        f"/api/discovery/pass/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )

    assert response.status_code == 404
    assert "没有可撤销" in response.json()["detail"]


@pytest.mark.asyncio
async def test_rewind_only_deletes_own_pass(
    client: AsyncClient, completed_profiles: dict, test_db: AsyncSession
):
    """测试：撤销只删自己的跳过记录，不影响对方对我的跳过"""
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["alice"]["email"])
    )
    alice_user_id = result.scalar_one()
    result = await test_db.execute(
        select(User.id).where(User.email == completed_profiles["bob"]["email"])
    )
    bob_user_id = result.scalar_one()

    # Bob 跳过 Alice
    response = await client.post(
        f"/api/discovery/pass/{alice_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['bob']['token']}"},
    )
    assert response.status_code == 200

    # Alice 撤销「自己对 Bob」的跳过 → 没有记录，404
    response = await client.delete(
        f"/api/discovery/pass/{bob_user_id}",
        headers={"Authorization": f"Bearer {completed_profiles['alice']['token']}"},
    )
    assert response.status_code == 404

    # Bob 对 Alice 的跳过记录仍存在
    result = await test_db.execute(
        select(Pass).where(Pass.from_user_id == bob_user_id, Pass.to_user_id == alice_user_id)
    )
    assert result.scalar_one_or_none() is not None
