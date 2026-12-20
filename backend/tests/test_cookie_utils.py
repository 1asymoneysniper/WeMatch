"""认证 Cookie 属性测试

Cookie 的属性决定安全性：access/refresh token 必须 HttpOnly（防 XSS 读取），
CSRF token 必须能被前端读取；清除时 path／domain 必须与设置时相同，否则浏览器不会删除。
"""

from http.cookies import SimpleCookie

import pytest
from starlette.responses import Response

from app.core.config import settings
from app.core.cookie_utils import clear_auth_cookies, generate_csrf_token, set_auth_cookies


def parse_set_cookies(response: Response) -> dict[str, dict]:
    """把每个 Set-Cookie header 解析成 {name: {"value": ..., 属性: ...}}"""
    cookies = {}
    for header in response.headers.getlist("set-cookie"):
        parsed = SimpleCookie()
        parsed.load(header)
        [(name, morsel)] = parsed.items()
        cookies[name] = {
            "value": morsel.value,
            **{key: morsel[key] for key in morsel if morsel[key] != ""},
        }
    return cookies


@pytest.fixture
def cookie_settings(monkeypatch):
    monkeypatch.setattr(settings, "COOKIE_SECURE", True)
    monkeypatch.setattr(settings, "COOKIE_SAMESITE", "strict")
    monkeypatch.setattr(settings, "COOKIE_DOMAIN", "wematch.example")
    monkeypatch.setattr(settings, "COOKIE_PATH", "/app")
    monkeypatch.setattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", 30)
    monkeypatch.setattr(settings, "REFRESH_TOKEN_EXPIRE_DAYS", 7)


def test_set_auth_cookies_attributes(cookie_settings):
    response = Response()

    set_auth_cookies(response, "access-jwt", "refresh-jwt", "csrf-value")

    common = {"secure": True, "samesite": "strict", "domain": "wematch.example"}
    assert parse_set_cookies(response) == {
        "access_token": {
            "value": "access-jwt",
            "httponly": True,
            "max-age": "1800",
            "path": "/app",
            **common,
        },
        # refresh token 只送往 /api/auth，其他 API 请求不会带上
        "refresh_token": {
            "value": "refresh-jwt",
            "httponly": True,
            "max-age": str(7 * 24 * 60 * 60),
            "path": "/api/auth",
            **common,
        },
        # 前端 JS 要读取后放进 X-CSRF-Token header，不可 HttpOnly
        "csrf_token": {"value": "csrf-value", "max-age": "1800", "path": "/app", **common},
    }


def test_clear_auth_cookies_matches_set_path_and_domain(cookie_settings):
    response = Response()

    clear_auth_cookies(response)

    cookies = parse_set_cookies(response)
    assert set(cookies) == {"access_token", "refresh_token", "csrf_token"}
    assert {name: (c["path"], c["domain"], c["max-age"]) for name, c in cookies.items()} == {
        "access_token": ("/app", "wematch.example", "0"),
        "refresh_token": ("/api/auth", "wematch.example", "0"),
        "csrf_token": ("/app", "wematch.example", "0"),
    }


def test_empty_domain_omits_domain_attribute(monkeypatch):
    """COOKIE_DOMAIN 为空字串时不设 Domain（只属于当前网域）"""
    monkeypatch.setattr(settings, "COOKIE_DOMAIN", "")
    set_response, clear_response = Response(), Response()

    set_auth_cookies(set_response, "a", "r", "c")
    clear_auth_cookies(clear_response)

    for response in (set_response, clear_response):
        assert all("domain" not in c for c in parse_set_cookies(response).values())


def test_generate_csrf_token_is_random_with_configured_length(monkeypatch):
    monkeypatch.setattr(settings, "CSRF_TOKEN_LENGTH", 48)

    tokens = {generate_csrf_token() for _ in range(5)}

    assert len(tokens) == 5
    # token_urlsafe(n) 以 n bytes 乱数产生 base64url 字串：48 bytes 为 64 字元
    assert {len(token) for token in tokens} == {64}
