"""聊天 API 的归属与边界测试

情境：Alice–Bob、Bob–Charlie 为进行中的配对，Alice–Charlie 已解除配对。
每个端点都要确认「只能存取自己、且仍在进行中的配对」，而不只是「自己有任何配对」。
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token
from app.models.match import Match, Message
from app.models.profile import Photo, Profile
from app.models.user import User

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def at(minutes: int) -> datetime:
    return BASE + timedelta(minutes=minutes)


def make_match(a: User, b: User, status: str = "ACTIVE", matched_minutes: int = 0) -> Match:
    low, high = sorted([a.id, b.id])
    return Match(user1_id=low, user2_id=high, status=status, matched_at=at(matched_minutes))


def message(match: Match, sender: User, content: str, minutes: int, **fields) -> Message:
    return Message(
        match_id=match.id, sender_id=sender.id, content=content, sent_at=at(minutes), **fields
    )


@pytest.fixture
async def chat(client: AsyncClient, test_db: AsyncSession) -> dict:
    users = {}
    for name in ("alice", "bob", "charlie", "dave", "eve"):
        user = User(email=f"{name}@chat.example", password_hash="x", date_of_birth=date(1995, 1, 1))
        users[name] = user
    users["eve"].is_active = False
    test_db.add_all(users.values())
    await test_db.commit()
    test_db.add_all(
        Profile(user_id=user.id, display_name=name.title(), gender="female", bio="bio")
        for name, user in users.items()
    )
    matches = {
        "ab": make_match(users["alice"], users["bob"], matched_minutes=1),
        "bc": make_match(users["bob"], users["charlie"], matched_minutes=2),
        "ac": make_match(users["alice"], users["charlie"], status="UNMATCHED", matched_minutes=3),
        "bd": make_match(users["bob"], users["dave"], matched_minutes=30),
        # 对方已停用、且是最新的配对：排在最前面，跳过它不可中断后面的对话
        "be": make_match(users["bob"], users["eve"], matched_minutes=50),
    }
    test_db.add_all(matches.values())
    await test_db.commit()
    return {
        "users": users,
        "matches": matches,
        "headers": {
            name: {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}
            for name, user in users.items()
        },
    }


async def unread_ids(db: AsyncSession) -> set[uuid.UUID]:
    result = await db.execute(select(Message.id).where(Message.is_read.is_(None)))
    return set(result.scalars().all())


# ==================== 只能存取自己的进行中配对 ====================


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("viewer", "match_key"),
    [("charlie", "ab"), ("alice", "ac")],
    ids=["other-peoples-match", "unmatched"],
)
async def test_history_read_all_and_upload_require_own_active_match(
    client: AsyncClient, chat: dict, viewer: str, match_key: str
):
    """Charlie 自己有进行中的配对，仍不能存取 Alice–Bob 的；已解除的配对也不能存取"""
    match_id = chat["matches"][match_key].id
    headers = chat["headers"][viewer]

    history = await client.get(f"/api/messages/matches/{match_id}/messages", headers=headers)
    read_all = await client.post(f"/api/messages/matches/{match_id}/read-all", headers=headers)
    upload = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers=headers,
        files={"file": ("a.png", b"png", "image/png")},
    )

    assert (history.status_code, history.json()["detail"]) == (404, "配对不存在或您无权查看")
    assert (read_all.status_code, read_all.json()["detail"]) == (404, "配对不存在或您无权操作")
    assert (upload.status_code, upload.json()["detail"]) == (404, "配对不存在或您无权上传")


# ==================== 聊天记录 ====================


@pytest.mark.asyncio
async def test_history_total_counts_only_this_match_and_not_deleted(
    client: AsyncClient, chat: dict, test_db: AsyncSession
):
    users, matches = chat["users"], chat["matches"]
    test_db.add_all(
        [
            message(matches["ab"], users["alice"], "a1", 1),
            message(matches["ab"], users["bob"], "b1", 2),
            message(matches["ab"], users["bob"], "deleted", 3, deleted_at=at(4)),
            message(matches["bc"], users["charlie"], "other match", 5),
        ]
    )
    await test_db.commit()

    response = await client.get(
        f"/api/messages/matches/{matches['ab'].id}/messages", headers=chat["headers"]["alice"]
    )

    data = response.json()
    assert [m["content"] for m in data["messages"]] == ["a1", "b1"]
    assert (data["total"], data["has_more"], data["next_cursor"]) == (2, False, None)


@pytest.mark.asyncio
async def test_cursor_pagination_with_identical_timestamps(
    client: AsyncClient, chat: dict, test_db: AsyncSession
):
    """同一时间送出的讯息以 id 排序分页，不重复也不遗漏"""
    users, match = chat["users"], chat["matches"]["ab"]
    same_time = [message(match, users["alice"], f"same{i}", 10) for i in range(4)]
    older = message(match, users["bob"], "older", 5)
    test_db.add_all([*same_time, older])
    await test_db.commit()
    expected = ["older"] + [m.content for m in sorted(same_time, key=lambda m: m.id)]
    url = f"/api/messages/matches/{match.id}/messages"
    headers = chat["headers"]["alice"]

    pages = []
    params = {"limit": 2}
    while True:
        data = (await client.get(url, headers=headers, params=params)).json()
        pages.append([m["content"] for m in data["messages"]])
        if not data["has_more"]:
            break
        assert data["next_cursor"] == data["messages"][0]["id"]
        params = {"limit": 2, "before_id": data["next_cursor"]}

    assert pages == [expected[3:], expected[1:3], expected[:1]]


# ==================== 对话列表 ====================


@pytest.mark.asyncio
async def test_conversations(client: AsyncClient, chat: dict, test_db: AsyncSession):
    """只列出自己进行中的配对；每个对话各自的最后一则（排除已删除）与未读数（只算对方未读未删）；
    有讯息的依最后讯息时间、没有的依配对时间，由新到旧；对方已停用的对话跳过"""
    users, matches = chat["users"], chat["matches"]
    # Bob 已解除的配对、与 Bob 无关的进行中配对，都不能出现
    frank = User(email="frank@chat.example", password_hash="x", date_of_birth=date(1995, 1, 1))
    test_db.add(frank)
    await test_db.commit()
    test_db.add(Profile(user_id=frank.id, display_name="Frank", gender="male", bio="bio"))
    test_db.add_all(
        [
            make_match(users["bob"], frank, status="UNMATCHED", matched_minutes=70),
            make_match(users["alice"], users["dave"], matched_minutes=80),
        ]
    )
    alice_photo = Photo(
        profile_id=(await profile_of(test_db, users["alice"])).id,
        url="/uploads/alice.jpg",
        thumbnail_url="/uploads/alice_thumb.jpg",
        display_order=0,
    )
    charlie_profile = await profile_of(test_db, users["charlie"])
    charlie_photos = [
        Photo(
            profile_id=charlie_profile.id,
            url="/uploads/c0.jpg",
            thumbnail_url="/uploads/c0_thumb.jpg",
            display_order=0,
        ),
        Photo(profile_id=charlie_profile.id, url="/uploads/c1.jpg", display_order=1),
    ]
    charlie_photos[1].is_profile_picture = True
    test_db.add_all([alice_photo, *charlie_photos])
    test_db.add_all(
        [
            message(matches["ab"], users["alice"], "a1", 10),
            message(matches["ab"], users["bob"], "b1", 20),
            message(matches["ab"], users["alice"], "a2 deleted", 25, deleted_at=at(26)),
            # 最后一则依 (sent_at, id) 由新到旧：c1 的 id 最大但最旧；c2、c3 同时送出时取 id 较大者
            message(matches["bc"], users["charlie"], "c1", 40, id=uuid.UUID(int=9)),
            message(matches["bc"], users["charlie"], "c2", 45, id=uuid.UUID(int=5)),
            message(
                matches["bc"], users["charlie"], "c3 read", 45, id=uuid.UUID(int=6), is_read=at(46)
            ),
            message(matches["ac"], users["charlie"], "unmatched", 60),
        ]
    )
    await test_db.commit()

    response = await client.get("/api/messages/conversations", headers=chat["headers"]["bob"])

    assert response.status_code == 200
    assert [
        (
            c["match_id"],
            c["other_user_name"],
            c["last_message"]["content"] if c["last_message"] else None,
            c["unread_count"],
            c["other_user_avatar"],
            c["other_user_avatar_thumb"],
        )
        for c in response.json()
    ] == [
        # 主头像（第二张、无缩图时退回原图）优先于第一张照片
        (str(matches["bc"].id), "Charlie", "c3 read", 2, "/uploads/c1.jpg", "/uploads/c1.jpg"),
        (str(matches["bd"].id), "Dave", None, 0, None, None),
        (
            str(matches["ab"].id),
            "Alice",
            "b1",
            1,
            "/uploads/alice.jpg",
            "/uploads/alice_thumb.jpg",
        ),
    ]


async def profile_of(db: AsyncSession, user: User) -> Profile:
    result = await db.execute(select(Profile).where(Profile.user_id == user.id))
    return result.scalar_one()


# ==================== 标记已读 ====================


@pytest.mark.asyncio
async def test_mark_read_only_requested_messages_in_own_active_matches(
    client: AsyncClient, chat: dict, test_db: AsyncSession
):
    users, matches = chat["users"], chat["matches"]
    msgs = {
        "from_alice": message(matches["ab"], users["alice"], "from alice", 1),
        "from_bob": message(matches["ab"], users["bob"], "from bob", 2),
        "not_requested": message(matches["ab"], users["alice"], "not requested", 3),
        "deleted": message(matches["ab"], users["alice"], "deleted", 4, deleted_at=at(5)),
        "unmatched": message(matches["ac"], users["charlie"], "unmatched", 6),
        "others_match": message(matches["bc"], users["charlie"], "bob-charlie", 7),
    }
    test_db.add_all(msgs.values())
    await test_db.commit()

    async def mark(viewer: str, *keys: str) -> None:
        response = await client.post(
            "/api/messages/read",
            headers=chat["headers"][viewer],
            json={"message_ids": [str(msgs[key].id) for key in keys]},
        )
        assert response.status_code == 204

    # 双方各自标记对方的讯息（不论自己是配对的 user1 或 user2）
    await mark("bob", "from_alice", "deleted")
    await mark("alice", "from_bob", "unmatched", "others_match")

    assert await unread_ids(test_db) == {
        msgs[key].id for key in ("not_requested", "deleted", "unmatched", "others_match")
    }


@pytest.mark.asyncio
async def test_read_all_only_this_match_and_keeps_existing_read_time(
    client: AsyncClient, chat: dict, test_db: AsyncSession
):
    users, matches = chat["users"], chat["matches"]
    already_read_at = at(100)
    msgs = {
        "unread": message(matches["ab"], users["alice"], "unread", 1),
        "already_read": message(matches["ab"], users["alice"], "read", 2, is_read=already_read_at),
        "deleted": message(matches["ab"], users["alice"], "deleted", 3, deleted_at=at(4)),
        "own": message(matches["ab"], users["bob"], "own", 5),
        "other_match": message(matches["bc"], users["charlie"], "other match", 6),
    }
    test_db.add_all(msgs.values())
    await test_db.commit()

    with patch("app.api.messages.manager.send_personal_message", new_callable=AsyncMock) as send:
        response = await client.post(
            f"/api/messages/matches/{matches['ab'].id}/read-all", headers=chat["headers"]["bob"]
        )

    assert response.status_code == 204
    assert await unread_ids(test_db) == {msgs[k].id for k in ("deleted", "own", "other_match")}
    await test_db.refresh(msgs["already_read"])
    assert msgs["already_read"].is_read == already_read_at

    # 只通知对方被标记的那一则，已读时间带 UTC 时区
    [call] = send.await_args_list
    recipient, payload = call.args
    assert recipient == str(users["alice"].id)
    assert payload["message_id"] == str(msgs["unread"].id)
    assert payload["read_by"] == str(users["bob"].id)
    assert datetime.fromisoformat(payload["read_at"]).utcoffset() == timedelta(0)


# ==================== 删除讯息 ====================


@pytest.mark.asyncio
async def test_delete_message_commit_failure_returns_500(
    client: AsyncClient, chat: dict, test_db: AsyncSession, monkeypatch
):
    users, match = chat["users"], chat["matches"]["ab"]
    msg = message(match, users["alice"], "to delete", 1)
    test_db.add(msg)
    await test_db.commit()
    monkeypatch.setattr(test_db, "commit", AsyncMock(side_effect=RuntimeError("db down")))

    with patch("app.api.messages.manager.send_to_match", new_callable=AsyncMock) as broadcast:
        response = await client.delete(f"/api/messages/{msg.id}", headers=chat["headers"]["alice"])

    assert (response.status_code, response.json()["detail"]) == (500, "讯息删除失败，请稍后再试")
    broadcast.assert_not_awaited()


# ==================== 上传聊天图片 ====================


@pytest.fixture
def save_chat_image():
    with patch(
        "app.api.messages.file_storage.save_chat_image",
        new_callable=AsyncMock,
        return_value=(
            str(uuid.uuid4()),
            "/uploads/chat/x.webp",
            "/uploads/chat/x_thumb.webp",
            10,
            20,
            False,
        ),
    ) as mock:
        yield mock


@pytest.mark.asyncio
async def test_upload_passes_complete_content(client: AsyncClient, chat: dict, save_chat_image):
    """分块读取后完整交给储存服务（超过一个 64KB 区块），支援 WebP"""
    content = bytes(range(256)) * 1024  # 256KB
    match = chat["matches"]["ab"]

    response = await client.post(
        f"/api/messages/matches/{match.id}/upload-image",
        headers=chat["headers"]["alice"],
        files={"file": ("photo.webp", content, "image/webp")},
    )

    assert response.status_code == 200
    assert response.json()["image_url"] == "/uploads/chat/x.webp"
    save_chat_image.assert_awaited_once_with(
        match_id=str(match.id),
        user_id=str(chat["users"]["alice"].id),
        file_content=content,
        filename="photo.webp",
        content_type="image/webp",
    )


@pytest.mark.asyncio
async def test_upload_size_limit_boundary(
    client: AsyncClient, chat: dict, save_chat_image, monkeypatch
):
    """刚好等于上限可上传，超过 1 byte 回 413"""
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE", 2 * 1024 * 1024)
    url = f"/api/messages/matches/{chat['matches']['ab'].id}/upload-image"
    headers = chat["headers"]["alice"]

    at_limit = await client.post(
        url, headers=headers, files={"file": ("a.png", b"x" * (2 * 1024 * 1024), "image/png")}
    )
    over_limit = await client.post(
        url, headers=headers, files={"file": ("a.png", b"x" * (2 * 1024 * 1024 + 1), "image/png")}
    )

    assert at_limit.status_code == 200
    assert (over_limit.status_code, over_limit.json()["detail"]) == (
        413,
        "档案过大，最大允许 2MB",
    )


@pytest.mark.asyncio
async def test_upload_storage_failure_returns_500(client: AsyncClient, chat: dict, save_chat_image):
    save_chat_image.side_effect = OSError("disk full")

    response = await client.post(
        f"/api/messages/matches/{chat['matches']['ab'].id}/upload-image",
        headers=chat["headers"]["alice"],
        files={"file": ("a.png", b"png", "image/png")},
    )

    assert (response.status_code, response.json()["detail"]) == (500, "图片储存失败，请稍后再试")
