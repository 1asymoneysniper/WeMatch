"""信任分数自动恢复测试

验证：
- 每日衰减恢复：低于预设分（50）的活跃用户 +1，封顶于 50
- 排除软删除与停权用户
- Redis 日期锁：当日重复执行不重复加分
- 举报驳回补偿：+5（上限 50、不降分、不重复发放）
- 所有恢复写入审计日志
"""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import get_password_hash
from app.models.report import Report
from app.models.trust_score_log import TrustScoreLog
from app.models.user import User
from app.services import trust_score_recovery
from app.services.redis_client import redis_client
from app.services.trust_score import TrustScoreService
from app.services.trust_score_recovery import (
    RECOVERY_CHECK_INTERVAL_SECONDS,
    RECOVERY_LOCK_TTL_SECONDS,
    apply_daily_recovery,
    run_daily_recovery_once,
    start_recovery_task,
    stop_recovery_task,
)

# ==================== Fixtures ====================


def make_user(email: str, trust_score: int, **kwargs) -> User:
    kwargs.setdefault("is_active", True)
    return User(
        id=uuid.uuid4(),
        email=email,
        password_hash="dummy_hash",
        date_of_birth=date(1995, 1, 1),
        trust_score=trust_score,
        **kwargs,
    )


@pytest_asyncio.fixture
async def recovery_lock_cleanup(client: AsyncClient):
    """清除当日的恢复日期锁（测试前后），避免跨测试/跨次执行污染

    依赖 client fixture：确保全域 Redis 连线池已由 conftest 在当前测试
    事件循环初始化，避免自行 close/重建连线池导致跨 loop 连线错误。
    """
    redis_conn = await redis_client.get_connection()
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    lock_key = f"trust:daily_recovery:{today}"
    await redis_conn.delete(lock_key)
    yield
    await redis_conn.delete(lock_key)


async def get_scores(db: AsyncSession, users: list[User]) -> dict[str, int]:
    """取得各用户当前分数（email -> score）"""
    result = await db.execute(
        select(User.email, User.trust_score).where(User.id.in_([u.id for u in users]))
    )
    return dict(result.all())


# ==================== 每日衰减恢复 ====================


@pytest.mark.asyncio
class TestDailyRecovery:
    """apply_daily_recovery：低于预设分的活跃用户每日 +1"""

    async def test_only_users_below_default_recover(self, test_db: AsyncSession):
        """低于 50 的用户 +1；50 以上不变"""
        users = [
            make_user("low30@example.com", 30),
            make_user("low49@example.com", 49),
            make_user("default50@example.com", 50),
            make_user("high80@example.com", 80),
        ]
        test_db.add_all(users)
        await test_db.commit()

        recovered = await apply_daily_recovery(test_db)

        assert recovered == 2
        scores = await get_scores(test_db, users)
        assert scores["low30@example.com"] == 31
        assert scores["low49@example.com"] == 50  # 封顶于预设分
        assert scores["default50@example.com"] == 50
        assert scores["high80@example.com"] == 80

    async def test_excludes_deleted_and_inactive_users(self, test_db: AsyncSession):
        """软删除与停权用户不恢复"""
        users = [
            make_user("active@example.com", 30),
            make_user("deleted@example.com", 30, deleted_at=datetime.now(UTC)),
            make_user("banned@example.com", 30, is_active=False),
        ]
        test_db.add_all(users)
        await test_db.commit()

        recovered = await apply_daily_recovery(test_db)

        assert recovered == 1
        scores = await get_scores(test_db, users)
        assert scores["active@example.com"] == 31
        assert scores["deleted@example.com"] == 30
        assert scores["banned@example.com"] == 30

    async def test_recovery_writes_audit_logs(self, test_db: AsyncSession):
        """每笔恢复写入审计日志"""
        user = make_user("audit@example.com", 40)
        test_db.add(user)
        await test_db.commit()

        await apply_daily_recovery(test_db)

        result = await test_db.execute(
            select(TrustScoreLog).where(TrustScoreLog.user_id == user.id)
        )
        logs = list(result.scalars().all())
        assert len(logs) == 1
        assert logs[0].action == "daily_recovery"
        assert logs[0].adjustment == 1
        assert logs[0].new_score == 41
        assert logs[0].reason == "每日自动恢复"

    async def test_no_eligible_users_is_noop(self, test_db: AsyncSession):
        """无符合条件用户时不动作"""
        test_db.add(make_user("fine@example.com", 75))
        await test_db.commit()

        assert await apply_daily_recovery(test_db) == 0

    async def test_creates_own_session_when_not_injected(self, test_db: AsyncSession, monkeypatch):
        """未注入 session 时自建 session（正式环境背景任务走的路径）"""
        user = make_user("own-session@example.com", 30)
        test_db.add(user)
        await test_db.commit()
        monkeypatch.setattr(
            trust_score_recovery,
            "AsyncSessionLocal",
            async_sessionmaker(test_db.bind, expire_on_commit=False),
        )

        assert await apply_daily_recovery() == 1
        scores = await get_scores(test_db, [user])
        assert scores["own-session@example.com"] == 31


@pytest.mark.asyncio
class TestDailyRecoveryLock:
    """run_daily_recovery_once：Redis 日期锁防止当日重复执行"""

    async def test_runs_only_once_per_day(self, test_db: AsyncSession, recovery_lock_cleanup):
        user = make_user("once@example.com", 30)
        test_db.add(user)
        await test_db.commit()

        first = await run_daily_recovery_once(test_db)
        second = await run_daily_recovery_once(test_db)

        assert first == 1
        assert second == 0  # 当日已执行，不重复加分

        scores = await get_scores(test_db, [user])
        assert scores["once@example.com"] == 31

    async def test_lock_key_is_today_utc_date_with_ttl(
        self, test_db: AsyncSession, recovery_lock_cleanup
    ):
        """日期锁以当日 UTC 日期命名并带 48h TTL

        key 格式若跑掉（例如 %M 误用成分钟），每小时检查都会重复加分；
        没有 TTL 则每天的锁永久残留在 Redis。
        """
        await run_daily_recovery_once(test_db)

        redis_conn = await redis_client.get_connection()
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        ttl = await redis_conn.ttl(f"trust:daily_recovery:{today}")
        assert RECOVERY_LOCK_TTL_SECONDS - 60 < ttl <= RECOVERY_LOCK_TTL_SECONDS

    async def test_redis_unavailable_skips_recovery(self, test_db: AsyncSession, monkeypatch):
        """Redis 不可用时跳过本轮（宁可延后也不冒重复加分的风险）"""
        user = make_user("no-redis@example.com", 30)
        test_db.add(user)
        await test_db.commit()

        async def _unavailable():
            raise ConnectionError("Redis down")

        monkeypatch.setattr(redis_client, "get_connection", _unavailable)

        assert await run_daily_recovery_once(test_db) == 0
        scores = await get_scores(test_db, [user])
        assert scores["no-redis@example.com"] == 30

    async def test_failure_releases_lock_for_retry(
        self, test_db: AsyncSession, recovery_lock_cleanup, monkeypatch
    ):
        """恢复失败时释放日期锁，下一轮检查可重试"""
        user = make_user("retry@example.com", 30)
        test_db.add(user)
        await test_db.commit()

        async def _fail(db=None):
            raise RuntimeError("DB error")

        monkeypatch.setattr(trust_score_recovery, "apply_daily_recovery", _fail)
        with pytest.raises(RuntimeError):
            await run_daily_recovery_once(test_db)
        monkeypatch.undo()

        assert await run_daily_recovery_once(test_db) == 1


class TestDailyRecoveryLockEdgeCases:
    """日期锁的时区与 Redis 故障情境（以假 Redis 模拟，不需资料库）"""

    @pytest.fixture
    def fake_redis(self, monkeypatch):
        redis = AsyncMock()
        redis.set = AsyncMock(return_value=True)

        async def _get_connection():
            return redis

        monkeypatch.setattr(redis_client, "get_connection", _get_connection)
        return redis

    async def test_lock_key_uses_utc_date_on_utc8_host(self, fake_redis, monkeypatch):
        """模拟 UTC+8 主机的台湾时间 1/2 00:30（UTC 仍是 1/1）：锁以 UTC 日期命名"""
        utc_now = datetime(2026, 1, 1, 16, 30, tzinfo=UTC)

        class _Utc8Datetime(datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is None:
                    return (utc_now + timedelta(hours=8)).replace(tzinfo=None)
                return utc_now.astimezone(tz)

        monkeypatch.setattr(trust_score_recovery, "datetime", _Utc8Datetime)
        monkeypatch.setattr(trust_score_recovery, "apply_daily_recovery", AsyncMock(return_value=0))

        await run_daily_recovery_once()

        fake_redis.set.assert_called_once_with(
            "trust:daily_recovery:2026-01-01", "1", nx=True, ex=RECOVERY_LOCK_TTL_SECONDS
        )

    async def test_lock_release_failure_keeps_original_error(self, fake_redis, monkeypatch):
        """恢复失败后释放锁时 Redis 也故障：抛出的仍是原本的恢复错误"""
        fake_redis.delete = AsyncMock(side_effect=ConnectionError("Redis down"))
        monkeypatch.setattr(
            trust_score_recovery,
            "apply_daily_recovery",
            AsyncMock(side_effect=RuntimeError("DB error")),
        )

        with pytest.raises(RuntimeError, match="DB error"):
            await run_daily_recovery_once()


class TestRecoveryTask:
    """背景任务：启动／停止与每小时回圈"""

    async def test_start_is_idempotent_and_stop_cancels(self, monkeypatch):
        running = asyncio.Event()

        async def _forever():
            running.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(trust_score_recovery, "_periodic_recovery", _forever)

        await start_recovery_task()
        task = trust_score_recovery._recovery_task
        await start_recovery_task()  # 已启动时不重复建立
        assert trust_score_recovery._recovery_task is task
        await asyncio.wait_for(running.wait(), timeout=1)  # 任务没启动时直接失败而非卡住

        await stop_recovery_task()

        assert task.cancelled()
        assert trust_score_recovery._recovery_task is None

    async def test_periodic_loop_survives_errors_until_cancelled(self, monkeypatch):
        """每轮先等待间隔再执行；单轮失败不中止回圈，取消时结束"""
        sleeps: list[int] = []
        runs = 0

        async def _sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 3:
                raise asyncio.CancelledError

        async def _run():
            nonlocal runs
            runs += 1
            if runs == 1:
                raise RuntimeError("第一轮失败")
            return 0

        monkeypatch.setattr(trust_score_recovery.asyncio, "sleep", _sleep)
        monkeypatch.setattr(trust_score_recovery, "run_daily_recovery_once", _run)

        await trust_score_recovery._periodic_recovery()

        assert sleeps == [RECOVERY_CHECK_INTERVAL_SECONDS] * 3
        assert runs == 2


# ==================== 举报驳回补偿 ====================


@pytest.mark.asyncio
class TestReportRejectedCompensation:
    """report_rejected：+5、上限 50、不降分"""

    async def test_compensation_capped_at_default_score(self, test_db: AsyncSession):
        """40 -> 45；48 -> 50（封顶）；60 -> 60（不降分）"""
        cases = [
            (make_user("c40@example.com", 40), 45),
            (make_user("c48@example.com", 48), 50),
            (make_user("c60@example.com", 60), 60),
        ]
        test_db.add_all([user for user, _ in cases])
        await test_db.commit()

        for user, expected in cases:
            new_score = await TrustScoreService.adjust_score(test_db, user.id, "report_rejected")
            assert new_score == expected, user.email

    async def test_compensation_writes_audit_log(self, test_db: AsyncSession):
        """补偿写入审计日志（记名目 +5 与实际 new_score）"""
        user = make_user("c_log@example.com", 60)
        test_db.add(user)
        await test_db.commit()

        await TrustScoreService.adjust_score(
            test_db, user.id, "report_rejected", reason="举报 xxx 驳回补偿"
        )

        result = await test_db.execute(
            select(TrustScoreLog).where(TrustScoreLog.user_id == user.id)
        )
        log = result.scalar_one()
        assert log.adjustment == 5
        assert log.new_score == 60  # 不降分也不超过原分数
        assert log.reason == "举报 xxx 驳回补偿"


@pytest.mark.asyncio
class TestReviewReportRejected:
    """POST /api/admin/reports/{id}/review 驳回时触发补偿"""

    @pytest_asyncio.fixture
    async def setup(self, client: AsyncClient, test_db: AsyncSession) -> dict:
        """建立管理员、被举报用户（40 分）与 PENDING 举报"""
        admin = User(
            id=uuid.uuid4(),
            email="recovery_admin@example.com",
            password_hash=get_password_hash("Admin123"),
            date_of_birth=date(1990, 1, 1),
            is_active=True,
            is_admin=True,
        )
        reporter = make_user("reporter@example.com", 50)
        reported = make_user("reported@example.com", 40)
        test_db.add_all([admin, reporter, reported])
        await test_db.commit()  # 先写入用户，Report 的 FK 才有效

        report = Report(
            id=uuid.uuid4(),
            reporter_id=reporter.id,
            reported_user_id=reported.id,
            report_type="SPAM",
            reason="测试举报",
        )
        test_db.add(report)
        await test_db.commit()

        response = await client.post(
            "/api/auth/admin-login",
            json={"email": "recovery_admin@example.com", "password": "Admin123"},
        )
        token = response.json()["access_token"]
        client.cookies.clear()

        return {
            "headers": {"Authorization": f"Bearer {token}"},
            "report": report,
            "reported": reported,
        }

    async def test_rejected_report_compensates_reported_user(
        self, client: AsyncClient, test_db: AsyncSession, setup: dict
    ):
        """驳回举报后被举报用户 +5"""
        response = await client.post(
            f"/api/admin/reports/{setup['report'].id}/review",
            json={"status": "REJECTED", "admin_notes": "查无不当行为"},
            headers=setup["headers"],
        )

        assert response.status_code == 200
        scores = await get_scores(test_db, [setup["reported"]])
        assert scores["reported@example.com"] == 45

    async def test_re_rejecting_does_not_compensate_twice(
        self, client: AsyncClient, test_db: AsyncSession, setup: dict
    ):
        """重复驳回同一举报不重复补偿"""
        for _ in range(2):
            response = await client.post(
                f"/api/admin/reports/{setup['report'].id}/review",
                json={"status": "REJECTED"},
                headers=setup["headers"],
            )
            assert response.status_code == 200

        scores = await get_scores(test_db, [setup["reported"]])
        assert scores["reported@example.com"] == 45


@pytest.mark.asyncio
class TestReviewReportApproved:
    """POST /api/admin/reports/{id}/review 成立时扣分（与驳回补偿对称的防重复）"""

    @pytest_asyncio.fixture
    async def setup(self, client: AsyncClient, test_db: AsyncSession) -> dict:
        """建立管理员、被举报用户（40 分）与 PENDING 举报"""
        admin = User(
            id=uuid.uuid4(),
            email="approve_admin@example.com",
            password_hash=get_password_hash("Admin123"),
            date_of_birth=date(1990, 1, 1),
            is_active=True,
            is_admin=True,
        )
        reporter = make_user("approve_reporter@example.com", 50)
        reported = make_user("approve_reported@example.com", 40)
        test_db.add_all([admin, reporter, reported])
        await test_db.commit()  # 先写入用户，Report 的 FK 才有效

        report = Report(
            id=uuid.uuid4(),
            reporter_id=reporter.id,
            reported_user_id=reported.id,
            report_type="SPAM",
            reason="测试举报",
        )
        test_db.add(report)
        await test_db.commit()

        response = await client.post(
            "/api/auth/admin-login",
            json={"email": "approve_admin@example.com", "password": "Admin123"},
        )
        token = response.json()["access_token"]
        client.cookies.clear()

        return {
            "headers": {"Authorization": f"Bearer {token}"},
            "report": report,
            "reported": reported,
        }

    async def test_approved_report_deducts_score(
        self, client: AsyncClient, test_db: AsyncSession, setup: dict
    ):
        """成立举报后被举报用户 -10 且警告次数 +1"""
        response = await client.post(
            f"/api/admin/reports/{setup['report'].id}/review",
            json={"status": "APPROVED", "admin_notes": "违规属实"},
            headers=setup["headers"],
        )

        assert response.status_code == 200
        scores = await get_scores(test_db, [setup["reported"]])
        assert scores["approve_reported@example.com"] == 30

        result = await test_db.execute(
            select(User.warning_count).where(User.id == setup["reported"].id)
        )
        assert result.scalar_one() == 1

    async def test_re_approving_does_not_deduct_twice(
        self, client: AsyncClient, test_db: AsyncSession, setup: dict
    ):
        """重复成立同一举报不重复扣分、不重复累加警告"""
        for _ in range(2):
            response = await client.post(
                f"/api/admin/reports/{setup['report'].id}/review",
                json={"status": "APPROVED"},
                headers=setup["headers"],
            )
            assert response.status_code == 200

        scores = await get_scores(test_db, [setup["reported"]])
        assert scores["approve_reported@example.com"] == 30

        result = await test_db.execute(
            select(User.warning_count).where(User.id == setup["reported"].id)
        )
        assert result.scalar_one() == 1
