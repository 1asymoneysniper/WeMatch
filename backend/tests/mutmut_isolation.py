"""mutmut 平行变异测试的资源隔离（pytest plugin）

mutmut 会 fork 多个 worker 同时跑测试，但本专案测试共用同一个 PostgreSQL 测试库
（每个测试 create_all / drop_all，session fixture 还会 pg_terminate_backend 其他连线）
与同一个 Redis，平行执行会互相干扰。

此 plugin 让每个 pytest session 以 flock 取得一个独占 slot：
- PostgreSQL：改用 ``<测试库>_mm<slot>``（不存在时自动建立）
- Redis：改用 db ``<slot + 1>``（db 0 保留给一般开发）

worker 结束（含逾时被 kill）时 fd 关闭，flock 自动释放。

另需搭配 ``process_isolation = "forkserver"``：预设的 fork 模式会在同一个行程里
连续跑多次 pytest session，ContentModerationService 等单例持有的 Redis 连线
会绑在上一个 session 已关闭的 event loop 上（Event loop is closed）。

仅供 mutmut 使用（pyproject.toml 的 ``[tool.mutmut]`` 以 ``-p tests.mutmut_isolation`` 载入），
一般 ``pytest`` 不会载入此模组。
"""

import fcntl
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import create_engine, text

MAX_SLOTS = 15  # Redis 预设 16 个 db，db 0 保留
LOCK_DIR = Path(tempfile.gettempdir()) / "wematch-mutmut-slots"

_lock_fd: int | None = None


def _acquire_slot() -> int:
    global _lock_fd
    LOCK_DIR.mkdir(exist_ok=True)
    for slot in range(MAX_SLOTS):
        fd = os.open(LOCK_DIR / f"slot{slot}.lock", os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            continue
        _lock_fd = fd
        return slot
    raise RuntimeError(f"mutmut 隔离 slot 已满（{MAX_SLOTS}），请降低 --max-children")


def _with_path(url: str, path: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path=path))


def _ensure_database(base_sync_url: str, db_name: str) -> None:
    # 连到 postgres 维护库：若连到测试库，同时执行的一般 pytest 会
    # pg_terminate_backend 掉这条连线
    engine = create_engine(_with_path(base_sync_url, "/postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": db_name}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    engine.dispose()


def _drop_leftover_tables(sync_url: str) -> None:
    """清掉逾时被 kill 的 worker 可能残留的资料表"""
    from app.core.database import Base

    engine = create_engine(sync_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid != pg_backend_pid()"
            )
        )
        Base.metadata.drop_all(conn)
    engine.dispose()


def pytest_sessionstart(session):
    # forkserver 暖机只做 --collect-only，不连 DB，不需要 slot
    if session.config.option.collectonly:
        return

    conftest = sys.modules.get("tests.conftest")
    if conftest is None:
        raise RuntimeError("tests.conftest 尚未载入，无法套用 mutmut 隔离")

    slot = _acquire_slot()

    # fork 出来的 worker 会继承父行程已改写的 URL，因此以第一次看到的原值为准
    if not hasattr(conftest, "_mutmut_original_urls"):
        conftest._mutmut_original_urls = (
            conftest.TEST_DATABASE_URL,
            conftest.TEST_DATABASE_URL_SYNC,
        )
    base_url, base_sync_url = conftest._mutmut_original_urls

    slot_db = f"{urlsplit(base_url).path.lstrip('/')}_mm{slot}"
    _ensure_database(base_sync_url, slot_db)

    conftest.TEST_DATABASE_URL = _with_path(base_url, f"/{slot_db}")
    conftest.TEST_DATABASE_URL_SYNC = _with_path(base_sync_url, f"/{slot_db}")
    _drop_leftover_tables(conftest.TEST_DATABASE_URL_SYNC)

    from app.core.config import settings
    from app.services.redis_client import redis_client

    settings.REDIS_URL = _with_path(settings.REDIS_URL, f"/{slot + 1}")
    # fork 出来的 worker 会继承父行程的连线池（绑定已关闭的 event loop），强制重建
    redis_client._pool = None


def pytest_sessionfinish(session, exitstatus):
    global _lock_fd
    if _lock_fd is not None:
        os.close(_lock_fd)
        _lock_fd = None
