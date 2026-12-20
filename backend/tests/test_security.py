"""安全工具测试（密码杂凑与验证、JWT 过期时间）"""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core import security
from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    get_password_hash,
    verify_password,
)

FROZEN_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    """冻结 security 内的 datetime.now，并模拟部署在台湾时区（UTC+8）的主机

    PyJWT 把 naive datetime 当作 UTC；若误用不带时区的 now()，
    在 UTC+8 主机上 Token 会多活 8 小时（在 UTC 主机上无从察觉）。
    """

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return (FROZEN_NOW + timedelta(hours=8)).replace(tzinfo=None)
            return FROZEN_NOW.astimezone(tz)

    monkeypatch.setattr(security, "datetime", _FrozenDatetime)


@pytest.mark.parametrize(
    ("create_token", "token_type", "lifetime"),
    [
        (create_access_token, "access", timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)),
        (create_refresh_token, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)),
    ],
)
def test_token_expiry_counted_from_utc_now(create_token, token_type, lifetime):
    """测试：Token 的 exp / iat 以 UTC 现在时间计算"""
    claims = jwt.decode(
        create_token({"sub": "user-1"}),
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
        options={"verify_exp": False},
    )

    assert claims["type"] == token_type
    assert claims["exp"] == int((FROZEN_NOW + lifetime).timestamp())
    assert claims["iat"] == int(FROZEN_NOW.timestamp())


def test_access_token_custom_lifetime():
    """测试：指定 expires_delta 时以它计算过期时间（同样以 UTC 为准）"""
    claims = jwt.decode(
        create_access_token({"sub": "user-1"}, expires_delta=timedelta(minutes=5)),
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
        options={"verify_exp": False},
    )

    assert claims["exp"] == int((FROZEN_NOW + timedelta(minutes=5)).timestamp())


class TestPassword:
    """密码杂凑与验证"""

    def test_verify_correct_and_wrong_password(self):
        hashed = get_password_hash("Correct123")

        assert verify_password("Correct123", hashed) is True
        assert verify_password("Wrong12345", hashed) is False

    def test_malformed_stored_hash_rejects_any_password(self):
        """资料库中的杂凑格式错误时一律验证失败：不可抛错，更不可放行"""
        assert verify_password("anything", "not-a-bcrypt-hash") is False

    def test_passwords_differ_only_beyond_bcrypt_72_bytes(self):
        """SHA256 预处理：bcrypt 只看前 72 bytes，后段不同的长密码仍须能区分"""
        prefix = "a" * 80
        hashed = get_password_hash(prefix + "1")

        assert verify_password(prefix + "2", hashed) is False

    def test_password_length_limit(self):
        """128 字元以内可用；超过时拒绝杂凑，验证则视为失败（登入回 401 而非 500）"""
        hashed = get_password_hash("a" * 128)

        assert verify_password("a" * 128, hashed) is True
        assert verify_password("a" * 129, hashed) is False
        with pytest.raises(ValueError, match="128"):
            get_password_hash("a" * 129)


@pytest.mark.parametrize("create_token", [create_access_token, create_refresh_token])
def test_tokens_issued_in_same_second_are_distinct(create_token):
    """测试：同一秒内签发的两个 Token 字串不同（jti 随机）

    Refresh Token 轮换时会把旧 Token 加入黑名单；若新旧 Token 完全相同
    （iat/exp 皆为秒级），新 Token 会一起被封掉，下一次刷新必失败。
    """
    first = create_token({"sub": "user-1"})
    second = create_token({"sub": "user-1"})

    assert first != second

    decode = lambda t: jwt.decode(  # noqa: E731
        t, settings.SECRET_KEY, algorithms=[settings.ALGORITHM], options={"verify_exp": False}
    )
    assert decode(first)["iat"] == decode(second)["iat"]
    assert decode(first)["jti"] != decode(second)["jti"]
