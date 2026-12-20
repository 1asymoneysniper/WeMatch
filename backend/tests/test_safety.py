"""安全功能测试 - 封锁与举报"""

import uuid
from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import BlockedUser, Match
from app.models.profile import Profile
from app.models.report import Report
from app.models.user import User


@pytest.fixture
async def test_users_for_safety(auth_user_trio: dict):
    """创建测试用户（Alice, Bob, Charlie）"""
    return {
        "alice": {
            "token": auth_user_trio["alice"]["token"],
            "email": auth_user_trio["alice"]["email"],
        },
        "bob": {"token": auth_user_trio["bob"]["token"], "email": auth_user_trio["bob"]["email"]},
        "charlie": {
            "token": auth_user_trio["charlie"]["token"],
            "email": auth_user_trio["charlie"]["email"],
        },
    }


@pytest.mark.asyncio
async def test_block_user_success(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：成功封锁用户"""
    # 取得 Bob 的 user_id
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    # Alice 封锁 Bob
    response = await client.post(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "不当行为"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["blocked"] is True
    assert data["message"] == "已封锁用户"


@pytest.mark.asyncio
async def test_cannot_block_self(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：无法封锁自己"""
    # 取得 Alice 自己的 user_id
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["alice"]["email"])
    )
    alice = result.scalar_one()

    # Alice 尝试封锁自己
    response = await client.post(
        f"/api/safety/block/{alice.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "测试"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "无法封锁自己"


@pytest.mark.asyncio
async def test_cannot_block_twice(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：无法重复封锁同一用户"""
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    # Alice 第一次封锁 Bob
    await client.post(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "不当行为"},
    )

    # Alice 第二次尝试封锁 Bob
    response = await client.post(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "再次封锁"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "已经封锁此用户"


@pytest.mark.asyncio
async def test_unblock_user_success(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：成功解除封锁"""
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    # Alice 先封锁 Bob
    await client.post(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "不当行为"},
    )

    # Alice 解除封锁 Bob
    response = await client.delete(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["unblocked"] is True
    assert data["message"] == "已解除封锁"


@pytest.mark.asyncio
async def test_get_blocked_users_list(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：取得封锁列表"""

    # 取得 Bob 和 Charlie 的 user_id
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["charlie"]["email"])
    )
    charlie = result.scalar_one()

    # Alice 封锁 Bob 和 Charlie
    await client.post(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "原因1"},
    )
    await client.post(
        f"/api/safety/block/{charlie.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "原因2"},
    )

    # 取得封锁列表
    response = await client.get(
        "/api/safety/blocked",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    # 验证不泄露 email，改为显示 display_name（测试中未建立 Profile，应为 fallback 值）
    for u in data:
        assert "blocked_user_email" not in u
        assert "blocked_user_display_name" in u


@pytest.mark.asyncio
async def test_block_cancels_match(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：封锁自动取消配对"""

    # 取得 Alice 和 Bob 的 user_id
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["alice"]["email"])
    )
    alice = result.scalar_one()

    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    # 手动创建一个配对记录
    user1_id = min(alice.id, bob.id)
    user2_id = max(alice.id, bob.id)

    match = Match(user1_id=user1_id, user2_id=user2_id, status="ACTIVE")
    test_db.add(match)
    await test_db.commit()

    # Alice 封锁 Bob
    response = await client.post(
        f"/api/safety/block/{bob.id}",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={"reason": "不当行为"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["match_cancelled"] is True

    # 验证配对已取消
    result = await test_db.execute(select(Match).where(Match.id == match.id))
    updated_match = result.scalar_one()
    assert updated_match.status == "UNMATCHED"
    assert updated_match.unmatched_by == alice.id


# ==================== 举报功能测试 ====================


@pytest.mark.asyncio
async def test_report_user_success(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：成功举报用户"""
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    # Alice 举报 Bob
    response = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": str(bob.id),
            "report_type": "HARASSMENT",
            "reason": "此用户传送不当讯息，让我感到不舒服",
            "evidence": "多次传送骚扰讯息",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["reported_user_id"] == str(bob.id)
    assert data["report_type"] == "HARASSMENT"
    assert data["status"] == "PENDING"


@pytest.mark.asyncio
async def test_cannot_report_self(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：无法举报自己"""
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["alice"]["email"])
    )
    alice = result.scalar_one()

    # Alice 尝试举报自己
    response = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": str(alice.id),
            "report_type": "OTHER",
            "reason": "测试用的举报原因文字",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "无法举报自己"


@pytest.mark.asyncio
async def test_report_requires_valid_type(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：举报类型必须有效"""
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    # Alice 使用无效的举报类型
    response = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": str(bob.id),
            "report_type": "INVALID_TYPE",
            "reason": "这是一个测试举报的原因",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "无效的举报类型。有效类型：INAPPROPRIATE, HARASSMENT, FAKE, SCAM, OTHER"
    )


@pytest.mark.asyncio
async def test_report_nonexistent_user(client: AsyncClient, test_users_for_safety: dict):
    """测试：举报不存在的用户"""

    # Alice 举报不存在的用户
    fake_user_id = str(uuid.uuid4())
    response = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": fake_user_id,
            "report_type": "FAKE",
            "reason": "这是一个测试举报的原因",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "被举报用户不存在"


@pytest.mark.asyncio
async def test_get_my_reports(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：取得我的举报记录"""

    # 取得 Bob 和 Charlie 的 user_id
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["charlie"]["email"])
    )
    charlie = result.scalar_one()

    # Alice 举报 Bob
    await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": str(bob.id),
            "report_type": "HARASSMENT",
            "reason": "骚扰行为让我感到不适",
        },
    )

    # Alice 举报 Charlie
    await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": str(charlie.id),
            "report_type": "FAKE",
            "reason": "疑似假帐号，个人资料可疑",
        },
    )

    # 取得举报记录
    response = await client.get(
        "/api/safety/reports",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert any(r["report_type"] == "HARASSMENT" for r in data)
    assert any(r["report_type"] == "FAKE" for r in data)


@pytest.mark.asyncio
async def test_report_does_not_change_score_or_warning(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：提交举报不会立即扣分或增加警告次数（需管理员确认后才执行）"""

    # 取得 Bob 的初始状态
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()
    initial_warning_count = bob.warning_count
    initial_trust_score = bob.trust_score

    # Alice 举报 Bob
    response = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json={
            "reported_user_id": str(bob.id),
            "report_type": "INAPPROPRIATE",
            "reason": "不当行为让我感到不舒服",
        },
    )
    assert response.status_code == 201

    # 刷新并检查：分数和警告次数都不应改变
    await test_db.refresh(bob)
    assert bob.warning_count == initial_warning_count
    assert bob.trust_score == initial_trust_score


@pytest.mark.asyncio
async def test_duplicate_report_rejected(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """测试：对同一用户重复提交举报（PENDING 状态）应被拒绝"""

    # 取得 Bob
    result = await test_db.execute(
        select(User).where(User.email == test_users_for_safety["bob"]["email"])
    )
    bob = result.scalar_one()

    report_data = {
        "reported_user_id": str(bob.id),
        "report_type": "HARASSMENT",
        "reason": "骚扰行为让我感到不舒服的体验",
    }

    # 第一次举报应成功
    response1 = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json=report_data,
    )
    assert response1.status_code == 201

    # 第二次举报同一人应被拒绝
    response2 = await client.post(
        "/api/safety/report",
        headers={"Authorization": f"Bearer {test_users_for_safety['alice']['token']}"},
        json=report_data,
    )
    assert response2.status_code == 400
    assert response2.json()["detail"] == "您已对该用户提交过举报，目前正在处理中"


# ==================== 封锁／举报的归属与边界 ====================


async def _users(db: AsyncSession, users: dict) -> dict[str, User]:
    result = await db.execute(select(User))
    by_email = {user.email: user for user in result.scalars().all()}
    return {name: by_email[info["email"]] for name, info in users.items()}


def _headers(users: dict, name: str) -> dict:
    return {"Authorization": f"Bearer {users[name]['token']}"}


@pytest.mark.asyncio
async def test_block_nonexistent_user(client: AsyncClient, test_users_for_safety: dict):
    response = await client.post(
        f"/api/safety/block/{uuid.uuid4()}",
        headers=_headers(test_users_for_safety, "alice"),
        json={},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "用户不存在"


@pytest.mark.asyncio
async def test_block_not_prevented_by_others_block(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """别人封锁过 Bob，不影响 Alice 封锁 Bob"""
    users = await _users(test_db, test_users_for_safety)
    test_db.add(BlockedUser(blocker_id=users["charlie"].id, blocked_id=users["bob"].id))
    await test_db.commit()

    response = await client.post(
        f"/api/safety/block/{users['bob'].id}",
        headers=_headers(test_users_for_safety, "alice"),
        json={},
    )

    assert response.status_code == 201


@pytest.mark.asyncio
async def test_block_cancels_match_whichever_side_blocks(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """配对中 user1 封锁 user2、或 user2 封锁 user1，都会取消配对并记录时间与执行者"""
    users = await _users(test_db, test_users_for_safety)
    names = {user.id: name for name, user in users.items()}
    pairs = [
        sorted([users["alice"].id, users["bob"].id]),
        sorted([users["alice"].id, users["charlie"].id]),
    ]
    matches = [Match(user1_id=low, user2_id=high, status="ACTIVE") for low, high in pairs]
    # 每个人都另有与 id 最小、最大者的配对：条件只比对一边时会找到这些无关的配对
    lowest = User(
        id=uuid.UUID(int=1),
        email="low@example.com",
        password_hash="x",
        date_of_birth=date(1995, 1, 1),
    )
    highest = User(
        id=uuid.UUID(int=2**128 - 1),
        email="high@example.com",
        password_hash="x",
        date_of_birth=date(1995, 1, 1),
    )
    test_db.add_all([lowest, highest])
    await test_db.commit()
    unrelated = [
        Match(user1_id=lowest.id, user2_id=user.id, status="ACTIVE") for user in users.values()
    ] + [Match(user1_id=user.id, user2_id=highest.id, status="ACTIVE") for user in users.values()]
    test_db.add_all([*matches, *unrelated])
    await test_db.commit()

    # 第一组由 user1（id 较小者）封锁，第二组由 user2 封锁
    for (blocker, blocked), match in zip(
        [(pairs[0][0], pairs[0][1]), (pairs[1][1], pairs[1][0])], matches, strict=True
    ):
        response = await client.post(
            f"/api/safety/block/{blocked}",
            headers=_headers(test_users_for_safety, names[blocker]),
            json={},
        )
        assert response.status_code == 201
        assert response.json()["match_cancelled"] is True

        await test_db.refresh(match)
        assert (match.status, match.unmatched_by) == ("UNMATCHED", blocker)
        assert match.unmatched_at is not None

    for match in unrelated:
        await test_db.refresh(match)
    assert {match.status for match in unrelated} == {"ACTIVE"}


@pytest.mark.asyncio
async def test_block_leaves_already_unmatched_match_untouched(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """已解除的配对不会再被「取消」一次（不覆写原本的解除者）"""
    users = await _users(test_db, test_users_for_safety)
    low, high = sorted([users["alice"].id, users["bob"].id])
    match = Match(user1_id=low, user2_id=high, status="UNMATCHED", unmatched_by=users["bob"].id)
    test_db.add(match)
    await test_db.commit()

    response = await client.post(
        f"/api/safety/block/{users['bob'].id}",
        headers=_headers(test_users_for_safety, "alice"),
        json={},
    )

    assert response.json()["match_cancelled"] is False
    await test_db.refresh(match)
    assert match.unmatched_by == users["bob"].id


@pytest.mark.asyncio
async def test_blocked_list_newest_first_with_names_and_reasons(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """封锁列表：最新的在前；有档案显示名称、没有档案显示「未知用户」；保留封锁原因"""
    users = await _users(test_db, test_users_for_safety)
    test_db.add(Profile(user_id=users["bob"].id, display_name="Bob 的名字"))
    await test_db.commit()
    alice = _headers(test_users_for_safety, "alice")

    await client.post(
        f"/api/safety/block/{users['bob'].id}", headers=alice, json={"reason": "骚扰"}
    )
    await client.post(f"/api/safety/block/{users['charlie'].id}", headers=alice, json={})
    response = await client.get("/api/safety/blocked", headers=alice)

    assert response.status_code == 200
    blocks = (await test_db.execute(select(BlockedUser))).scalars().all()
    block_ids = {block.blocked_id: str(block.id) for block in blocks}
    assert [
        {key: item[key] for key in ("id", "blocked_user_id", "blocked_user_display_name", "reason")}
        for item in response.json()
    ] == [
        {
            "id": block_ids[users["charlie"].id],
            "blocked_user_id": str(users["charlie"].id),
            "blocked_user_display_name": "未知用户",
            "reason": None,
        },
        {
            "id": block_ids[users["bob"].id],
            "blocked_user_id": str(users["bob"].id),
            "blocked_user_display_name": "Bob 的名字",
            "reason": "骚扰",
        },
    ]


@pytest.mark.asyncio
async def test_unblock_only_removes_own_block_of_that_user(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    """只能解除自己对该用户的封锁：不能解除别人的封锁，也不会动到自己对其他人的封锁"""
    users = await _users(test_db, test_users_for_safety)
    test_db.add_all(
        [
            BlockedUser(blocker_id=users["charlie"].id, blocked_id=users["bob"].id),
            BlockedUser(blocker_id=users["alice"].id, blocked_id=users["charlie"].id),
        ]
    )
    await test_db.commit()
    alice = _headers(test_users_for_safety, "alice")

    response = await client.delete(f"/api/safety/block/{users['bob'].id}", headers=alice)
    assert response.status_code == 404
    assert response.json()["detail"] == "未封锁此用户"

    test_db.add(BlockedUser(blocker_id=users["alice"].id, blocked_id=users["bob"].id))
    await test_db.commit()
    response = await client.delete(f"/api/safety/block/{users['bob'].id}", headers=alice)
    assert response.status_code == 200

    remaining = (await test_db.execute(select(BlockedUser))).scalars().all()
    assert {(b.blocker_id, b.blocked_id) for b in remaining} == {
        (users["charlie"].id, users["bob"].id),
        (users["alice"].id, users["charlie"].id),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("report_type", ["INAPPROPRIATE", "HARASSMENT", "FAKE", "SCAM", "OTHER"])
async def test_report_accepts_every_valid_type(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession, report_type: str
):
    users = await _users(test_db, test_users_for_safety)

    response = await client.post(
        "/api/safety/report",
        headers=_headers(test_users_for_safety, "alice"),
        json={
            "reported_user_id": str(users["bob"].id),
            "report_type": report_type,
            "reason": "这是一段至少十个字的举报原因",
            "evidence": "截图说明",
        },
    )

    assert response.status_code == 201
    [report] = (await test_db.execute(select(Report))).scalars().all()
    assert response.json()["id"] == str(report.id)
    assert (report.report_type, report.evidence, report.status) == (
        report_type,
        "截图说明",
        "PENDING",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("existing_reporter", "existing_status", "expected"),
    [
        ("alice", "UNDER_REVIEW", 400),  # 处理中的举报仍算重复
        ("alice", "APPROVED", 201),  # 先前的举报已审结，可再次举报
        ("alice", "REJECTED", 201),
        ("charlie", "PENDING", 201),  # 别人的举报不影响自己举报
    ],
)
async def test_duplicate_report_only_counts_own_open_reports(
    client: AsyncClient,
    test_users_for_safety: dict,
    test_db: AsyncSession,
    existing_reporter: str,
    existing_status: str,
    expected: int,
):
    users = await _users(test_db, test_users_for_safety)
    test_db.add(
        Report(
            reporter_id=users[existing_reporter].id,
            reported_user_id=users["bob"].id,
            report_type="FAKE",
            reason="先前提交的举报原因",
            status=existing_status,
        )
    )
    await test_db.commit()

    response = await client.post(
        "/api/safety/report",
        headers=_headers(test_users_for_safety, "alice"),
        json={
            "reported_user_id": str(users["bob"].id),
            "report_type": "HARASSMENT",
            "reason": "这是一段至少十个字的举报原因",
        },
    )

    assert response.status_code == expected


@pytest.mark.asyncio
async def test_my_reports_newest_first_and_only_mine(
    client: AsyncClient, test_users_for_safety: dict, test_db: AsyncSession
):
    users = await _users(test_db, test_users_for_safety)
    alice = _headers(test_users_for_safety, "alice")
    for target in ("bob", "charlie"):
        await client.post(
            "/api/safety/report",
            headers=alice,
            json={
                "reported_user_id": str(users[target].id),
                "report_type": "OTHER",
                "reason": "这是一段至少十个字的举报原因",
            },
        )
    await client.post(
        "/api/safety/report",
        headers=_headers(test_users_for_safety, "charlie"),
        json={
            "reported_user_id": str(users["bob"].id),
            "report_type": "OTHER",
            "reason": "这是一段至少十个字的举报原因",
        },
    )

    response = await client.get("/api/safety/reports", headers=alice)

    reports = (
        (await test_db.execute(select(Report).where(Report.reporter_id == users["alice"].id)))
        .scalars()
        .all()
    )
    report_ids = {report.reported_user_id: str(report.id) for report in reports}
    assert [(r["id"], r["reported_user_id"]) for r in response.json()] == [
        (report_ids[users["charlie"].id], str(users["charlie"].id)),
        (report_ids[users["bob"].id], str(users["bob"].id)),
    ]
