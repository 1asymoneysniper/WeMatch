"""聊天图片上传功能测试"""

import io
import json
import uuid

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import Match, Message
from app.models.user import User


def create_test_image(width: int = 100, height: int = 100, format: str = "JPEG") -> bytes:
    """创建测试图片"""
    img = Image.new("RGB", (width, height), color="red")
    buffer = io.BytesIO()
    img.save(buffer, format=format)
    buffer.seek(0)
    return buffer.read()


def create_test_gif() -> bytes:
    """创建测试 GIF"""
    frames = []
    for color in ["red", "green", "blue"]:
        img = Image.new("RGB", (100, 100), color=color)
        frames.append(img)

    buffer = io.BytesIO()
    frames[0].save(
        buffer, format="GIF", save_all=True, append_images=frames[1:], duration=100, loop=0
    )
    buffer.seek(0)
    return buffer.read()


@pytest.fixture
async def matched_users_for_image(client: AsyncClient, auth_user_pair: dict, test_db: AsyncSession):
    """创建已配对的测试用户（用于图片测试）"""
    alice_token = auth_user_pair["alice"]["token"]
    bob_token = auth_user_pair["bob"]["token"]

    # 创建 Alice 的档案（注意：URL 无尾随斜线）
    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={
            "display_name": "Alice",
            "gender": "female",
            "bio": "测试用户",
            "location": {"latitude": 25.0330, "longitude": 121.5654, "location_name": "台北市"},
        },
    )

    # 创建 Bob 的档案（注意：URL 无尾随斜线）
    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {bob_token}"},
        json={
            "display_name": "Bob",
            "gender": "male",
            "bio": "测试用户",
            "location": {"latitude": 25.0500, "longitude": 121.5500, "location_name": "台北市"},
        },
    )

    # 获取用户 ID（使用 auth_user_pair 的 email）
    result = await test_db.execute(
        select(User).where(User.email == auth_user_pair["alice"]["email"])
    )
    alice = result.scalar_one()

    result = await test_db.execute(select(User).where(User.email == auth_user_pair["bob"]["email"]))
    bob = result.scalar_one()

    # 直接创建配对
    user1_id, user2_id = (alice.id, bob.id) if alice.id < bob.id else (bob.id, alice.id)
    match = Match(user1_id=user1_id, user2_id=user2_id, status="ACTIVE")
    test_db.add(match)
    await test_db.commit()
    await test_db.refresh(match)

    return {
        "alice": {"token": alice_token, "user_id": str(alice.id)},
        "bob": {"token": bob_token, "user_id": str(bob.id)},
        "match_id": str(match.id),
    }


@pytest.mark.asyncio
async def test_upload_image_success(client: AsyncClient, matched_users_for_image: dict):
    """测试成功上传图片"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]

    # 创建测试图片
    image_content = create_test_image(800, 600)

    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.jpg", image_content, "image/jpeg")},
    )

    assert response.status_code == 200
    data = response.json()
    assert "image_id" in data
    assert "image_url" in data
    assert "thumbnail_url" in data
    assert data["width"] == 800
    assert data["height"] == 600
    assert data["is_gif"] is False
    assert f"/uploads/chat/{match_id}/" in data["image_url"]
    assert f"/uploads/chat/{match_id}/" in data["thumbnail_url"]


@pytest.mark.asyncio
async def test_upload_gif_success(client: AsyncClient, matched_users_for_image: dict):
    """测试成功上传 GIF"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]

    # 创建测试 GIF
    gif_content = create_test_gif()

    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.gif", gif_content, "image/gif")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["is_gif"] is True
    assert data["image_url"].endswith(".gif")
    assert data["thumbnail_url"].endswith(".jpg")  # 缩图仍是 JPG


@pytest.mark.asyncio
async def test_upload_image_unauthorized(client: AsyncClient, matched_users_for_image: dict):
    """测试非配对成员无法上传"""
    match_id = matched_users_for_image["match_id"]

    # 注册新用户 Charlie（不在配对中）
    response_c = await client.post(
        "/api/auth/register",
        json={
            "email": "charlie_img@example.com",
            "password": "Charlie123",
            "date_of_birth": "1988-01-01",
        },
    )
    assert response_c.status_code == 201
    charlie_token = response_c.json()["access_token"]
    # 清除 cookies，让测试使用纯 Bearer Token 认证
    client.cookies.clear()

    # 创建 Charlie 的档案（注意：URL 无尾随斜线）
    await client.post(
        "/api/profile",
        headers={"Authorization": f"Bearer {charlie_token}"},
        json={
            "display_name": "Charlie",
            "gender": "male",
            "bio": "测试用户",
            "location": {"latitude": 25.0, "longitude": 121.5, "location_name": "台北市"},
        },
    )

    # 尝试上传到别人的配对
    image_content = create_test_image()
    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {charlie_token}"},
        files={"file": ("test.jpg", image_content, "image/jpeg")},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "配对不存在或您无权上传"


@pytest.mark.asyncio
async def test_upload_image_invalid_format(client: AsyncClient, matched_users_for_image: dict):
    """测试上传非图片格式"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]

    # 上传文字档
    text_content = b"This is not an image"
    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.txt", text_content, "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "不支援的图片格式，仅支援 JPEG, PNG, GIF, WebP"


@pytest.mark.asyncio
async def test_upload_image_empty_file(client: AsyncClient, matched_users_for_image: dict):
    """测试上传空档案"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]

    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.jpg", b"", "image/jpeg")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "档案不能为空"


@pytest.mark.asyncio
async def test_upload_image_to_inactive_match(
    client: AsyncClient, matched_users_for_image: dict, test_db: AsyncSession
):
    """测试上传到已解除配对"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]

    # 将配对设为 UNMATCHED
    result = await test_db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one()
    match.status = "UNMATCHED"
    await test_db.commit()

    # 尝试上传
    image_content = create_test_image()
    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.jpg", image_content, "image/jpeg")},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "配对不存在或您无权上传"


@pytest.mark.asyncio
async def test_upload_image_to_nonexistent_match(
    client: AsyncClient, matched_users_for_image: dict
):
    """测试上传到不存在的配对"""
    alice_token = matched_users_for_image["alice"]["token"]
    fake_match_id = str(uuid.uuid4())

    image_content = create_test_image()
    response = await client.post(
        f"/api/messages/matches/{fake_match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.jpg", image_content, "image/jpeg")},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_image_message_in_chat_history(
    client: AsyncClient, matched_users_for_image: dict, test_db: AsyncSession
):
    """测试图片讯息出现在聊天记录"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]
    alice_user_id = matched_users_for_image["alice"]["user_id"]

    # 上传图片
    image_content = create_test_image()
    upload_response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.jpg", image_content, "image/jpeg")},
    )
    assert upload_response.status_code == 200
    upload_data = upload_response.json()

    # 直接在资料库中创建图片讯息（模拟 WebSocket 发送）
    image_message_content = json.dumps(
        {
            "image_url": upload_data["image_url"],
            "thumbnail_url": upload_data["thumbnail_url"],
            "width": upload_data["width"],
            "height": upload_data["height"],
        }
    )

    message = Message(
        match_id=match_id,
        sender_id=alice_user_id,
        content=image_message_content,
        message_type="IMAGE",
    )
    test_db.add(message)
    await test_db.commit()

    # 查询聊天记录
    history_response = await client.get(
        f"/api/messages/matches/{match_id}/messages",
        headers={"Authorization": f"Bearer {alice_token}"},
    )

    assert history_response.status_code == 200
    history_data = history_response.json()
    assert len(history_data["messages"]) == 1
    assert history_data["messages"][0]["message_type"] == "IMAGE"

    # 验证 content 是有效的 JSON
    msg_content = json.loads(history_data["messages"][0]["content"])
    assert "image_url" in msg_content
    assert "thumbnail_url" in msg_content


@pytest.mark.asyncio
async def test_upload_png_success(client: AsyncClient, matched_users_for_image: dict):
    """测试成功上传 PNG 图片"""
    match_id = matched_users_for_image["match_id"]
    alice_token = matched_users_for_image["alice"]["token"]

    # 创建 PNG 测试图片
    image_content = create_test_image(400, 300, "PNG")

    response = await client.post(
        f"/api/messages/matches/{match_id}/upload-image",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"file": ("test.png", image_content, "image/png")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["is_gif"] is False
    assert data["width"] == 400
    assert data["height"] == 300
