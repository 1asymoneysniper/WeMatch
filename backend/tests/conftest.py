"""测试配置与 Fixtures"""

import asyncio
import os
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import bcrypt
import pytest
import pytest_asyncio
from dotenv import load_dotenv
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# 载入 .env 档案（让 os.getenv 可以读取）
load_dotenv()

# bcrypt 预设 12 rounds，每次杂凑或比对约 0.3 秒；注册／登入密集的测试大半时间花在这里。
# 测试只验证杂凑与比对的行为，不需要正式环境的运算成本（rounds 会记在杂凑值内，比对不受影响）
_bcrypt_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda rounds=4, prefix=b"2b": _bcrypt_gensalt(rounds, prefix)

from app.core.database import Base, get_db  # noqa: E402
from app.core.rate_limit import limiter as ip_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.middleware.last_active import (  # noqa: E402
    reset_session_factory,
    reset_throttle_seconds,
    set_session_factory,
    set_throttle_seconds,
)
from app.services.content_moderation import ContentModerationService  # noqa: E402
from app.services.photo_moderation import PhotoModerationService  # noqa: E402
from app.services.redis_client import INTEREST_TAGS_CACHE_KEY, get_redis  # noqa: E402
from app.services.token_blacklist import token_blacklist  # noqa: E402
from app.services.token_invalidator import TokenInvalidator  # noqa: E402

# 测试资料库 URL（使用独立的 PostgreSQL 测试资料库）
# 优先从环境变数读取，预设值仅作为提醒
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://wematch:YOUR_DB_PASSWORD_HERE@localhost:5432/wematch_test",
)

# 同步版本 URL（用于清除残留连线，使用 psycopg3 同步驱动）
TEST_DATABASE_URL_SYNC = TEST_DATABASE_URL.replace("+asyncpg", "+psycopg")


@pytest.fixture(scope="session", autouse=True)
def cleanup_stale_connections():
    """测试开始前清除残留的 DB 连线

    防止先前被中断的测试留下殭尸连线，导致 DDL 死锁。
    """
    from sqlalchemy import create_engine

    engine = create_engine(TEST_DATABASE_URL_SYNC)
    with engine.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) "
                "FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid != pg_backend_pid()"
            )
        )
        conn.commit()
    engine.dispose()


@pytest.fixture(scope="session")
def event_loop():
    """建立事件循环"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def test_schema(cleanup_stale_connections):
    """整个 pytest session 只建立一次资料表，每个测试结束后由 db_session 以 TRUNCATE 清空

    每个测试都 create_all／drop_all 约 0.3–0.4 秒，TRUNCATE 约 0.1 秒（API 测试整体约快 25%）。
    开始时先 drop_all，清掉上次中断残留或模型修改前的旧结构。
    """
    from sqlalchemy import create_engine

    engine = create_engine(TEST_DATABASE_URL_SYNC)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        Base.metadata.drop_all(conn)
        Base.metadata.create_all(conn)
    yield ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        Base.metadata.drop_all(conn)
    engine.dispose()


@pytest.fixture(scope="function")
async def db_session(test_schema: str) -> AsyncGenerator[AsyncSession]:
    """测试资料库 Session（主要使用名称）"""
    # 建立测试引擎
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        poolclass=NullPool,
    )

    TestSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    ContentModerationService.set_session_factory(TestSessionLocal)
    PhotoModerationService.set_session_factory(TestSessionLocal)
    set_session_factory(TestSessionLocal)
    set_throttle_seconds(0)  # 测试时禁用节流，确保每次请求都更新 DB

    async with TestSessionLocal() as session:
        yield session
        await session.rollback()

    ContentModerationService.reset_session_factory()
    PhotoModerationService.reset_session_factory()
    reset_session_factory()
    reset_throttle_seconds()

    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {test_schema} RESTART IDENTITY CASCADE"))

    await engine.dispose()


@pytest.fixture(scope="function")
async def test_db(db_session: AsyncSession) -> AsyncGenerator[AsyncSession]:
    """测试资料库 Session（别名，向后兼容）"""
    yield db_session


@pytest.fixture(scope="function")
async def client(test_db: AsyncSession) -> AsyncGenerator[AsyncClient]:
    """测试 HTTP Client

    Note:
        httpx AsyncClient 不会触发 ASGI lifespan 事件，
        因此需要手动初始化 Redis 相关服务（模拟 main.py lifespan 的行为）。
    """

    async def override_get_db():
        yield test_db

    app.dependency_overrides[get_db] = override_get_db

    # 测试一律停用全域 IP 速率限制（test_rate_limit.py 会自行启用）
    ip_limiter.enabled = False

    # 手动初始化 Redis（httpx 不触发 lifespan，需模拟 main.py 的启动逻辑）
    try:
        redis_conn = await get_redis()
        await token_blacklist.set_redis(redis_conn)
        TokenInvalidator.set_redis(redis_conn)
        # 清除兴趣标签快取与各种限流计数，避免残留状态干扰测试：
        # 测试用固定 email，计数跨 pytest session 累积（例如登入失败 5 次即锁定 15 分钟，
        # 连续跑 5 次 test_login_wrong_password 第 5 次就会收到 429）
        for pattern in (
            f"{INTEREST_TAGS_CACHE_KEY}*",
            "login_attempts:*",
            "login_lockout:*",
            "verify_attempts:*",
            "verify_lockout:*",
            "email_rate:*",
        ):
            keys = [key async for key in redis_conn.scan_iter(match=pattern)]
            if keys:
                await redis_conn.delete(*keys)
    except Exception:
        pass  # Redis 不可用时回退到内存模式

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", follow_redirects=True
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
def sample_user_data():
    """范例用户资料"""
    return {"email": "test@example.com", "password": "Test1234!", "date_of_birth": "1995-01-01"}


# ==================== Redis Mock Fixtures ====================


@pytest.fixture
def mock_redis():
    """建立 Mock Redis 连线

    模拟 Redis 的基本操作：set, get, exists, delete, ttl
    """
    redis = AsyncMock()
    # 内部存储（模拟 Redis 行为）
    _storage = {}

    async def mock_set(key: str, value: str, ex: int | None = None):
        _storage[key] = value
        return True

    async def mock_get(key: str):
        return _storage.get(key)

    async def mock_exists(key: str):
        return 1 if key in _storage else 0

    async def mock_delete(key: str):
        if key in _storage:
            del _storage[key]
            return 1
        return 0

    async def mock_ttl(key: str):
        return 300 if key in _storage else -2

    redis.set = AsyncMock(side_effect=mock_set)
    redis.get = AsyncMock(side_effect=mock_get)
    redis.exists = AsyncMock(side_effect=mock_exists)
    redis.delete = AsyncMock(side_effect=mock_delete)
    redis.ttl = AsyncMock(side_effect=mock_ttl)
    redis._storage = _storage  # 暴露存储供测试使用

    return redis


@pytest.fixture
def mock_redis_error():
    """建立会抛出 RedisError 的 Mock Redis

    用于测试 Redis 不可用时的回退行为
    """
    import redis.asyncio as aioredis

    redis = AsyncMock()
    redis.set = AsyncMock(side_effect=aioredis.RedisError("Connection refused"))
    redis.get = AsyncMock(side_effect=aioredis.RedisError("Connection refused"))
    redis.exists = AsyncMock(side_effect=aioredis.RedisError("Connection refused"))
    redis.delete = AsyncMock(side_effect=aioredis.RedisError("Connection refused"))

    return redis


# ==================== 认证 Fixtures ====================


@pytest_asyncio.fixture
async def auth_token(client: AsyncClient, sample_user_data: dict) -> str:
    """取得认证 Token（纯 Bearer Token 模式）

    自动处理 Cookie 清除，确保测试使用 Bearer Token 认证。
    用于测试业务逻辑，不测试认证机制本身。

    Note:
        Cookie + CSRF 认证的测试请参考 test_cookie_auth.py
    """
    response = await client.post("/api/auth/register", json=sample_user_data)
    assert response.status_code == 201
    token = response.json()["access_token"]
    client.cookies.clear()
    return token


@pytest_asyncio.fixture
async def auth_headers(auth_token: str) -> dict:
    """认证 Headers（便捷用法）

    Example:
        async def test_get_profile(client, auth_headers):
            response = await client.get("/api/profile", headers=auth_headers)
            assert response.status_code == 200
    """
    return {"Authorization": f"Bearer {auth_token}"}


@pytest_asyncio.fixture
async def auth_user(client: AsyncClient, sample_user_data: dict) -> dict:
    """取得认证用户完整资讯

    Returns:
        dict: {"token": str, "email": str, "headers": dict}
    """
    response = await client.post("/api/auth/register", json=sample_user_data)
    assert response.status_code == 201
    token = response.json()["access_token"]
    client.cookies.clear()
    return {
        "token": token,
        "email": sample_user_data["email"],
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest_asyncio.fixture
async def auth_user_pair(client: AsyncClient) -> dict:
    """建立两个已认证用户（Alice & Bob）

    Returns:
        dict: {"alice": {...}, "bob": {...}}
    """
    alice_data = {
        "email": "alice@example.com",
        "password": "Alice1234!",
        "date_of_birth": "1995-01-01",
    }
    bob_data = {"email": "bob@example.com", "password": "Bob12345!", "date_of_birth": "1996-06-15"}

    # 注册 Alice
    resp_a = await client.post("/api/auth/register", json=alice_data)
    assert resp_a.status_code == 201
    token_a = resp_a.json()["access_token"]
    client.cookies.clear()

    # 注册 Bob
    resp_b = await client.post("/api/auth/register", json=bob_data)
    assert resp_b.status_code == 201
    token_b = resp_b.json()["access_token"]
    client.cookies.clear()

    return {
        "alice": {
            "token": token_a,
            "email": alice_data["email"],
            "headers": {"Authorization": f"Bearer {token_a}"},
        },
        "bob": {
            "token": token_b,
            "email": bob_data["email"],
            "headers": {"Authorization": f"Bearer {token_b}"},
        },
    }


@pytest_asyncio.fixture
async def auth_user_trio(client: AsyncClient) -> dict:
    """建立三个已认证用户（Alice, Bob, Charlie）

    用于需要三方互动的测试场景（如封锁功能）

    Returns:
        dict: {"alice": {...}, "bob": {...}, "charlie": {...}}
    """
    users_data = [
        {"email": "alice@example.com", "password": "Alice1234!", "date_of_birth": "1995-01-01"},
        {"email": "bob@example.com", "password": "Bob12345!", "date_of_birth": "1996-06-15"},
        {"email": "charlie@example.com", "password": "Charlie1!", "date_of_birth": "1994-03-20"},
    ]

    result = {}
    for user_data, name in zip(users_data, ["alice", "bob", "charlie"], strict=True):
        resp = await client.post("/api/auth/register", json=user_data)
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        client.cookies.clear()
        result[name] = {
            "token": token,
            "email": user_data["email"],
            "headers": {"Authorization": f"Bearer {token}"},
        }

    return result
