"""소셜 로그인은 시작한 브라우저에서 끝난다 — 시작 응답의 쿠키와 콜백의 state가 같아야 한다.

FRONTEND_URL이 https라 쿠키에 Secure가 붙는다. 쿠키를 자동으로 주고받으려면 클라이언트도 https여야 한다.
"""
import base64
import json
from http.cookies import SimpleCookie
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import routers.auth as auth_mod

FRONTEND = "https://front.example"

app = FastAPI()
app.include_router(auth_mod.router)

both_providers = pytest.mark.parametrize("provider", ["google", "github"])


@pytest.fixture(autouse=True)
def _oauth_env(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", FRONTEND)
    for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "SESSION_SECRET"):
        monkeypatch.setenv(key, "x")


@pytest.fixture
def client():
    """테스트마다 새로 만들어 쿠키가 비어 있다."""
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class _FakeProvider:
    """httpx.AsyncClient 대역 — 두 제공자의 정상 응답을 주고 토큰 교환 횟수를 센다."""

    def __init__(self):
        self.posts = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def post(self, url, **_k):
        self.posts.append(url)
        claims = json.dumps({"email": "a@b.com", "sub": "g-1", "email_verified": True}).encode()
        return _Resp({
            "id_token": f"h.{base64.urlsafe_b64encode(claims).decode().rstrip('=')}.s",
            "access_token": "t",
        })

    async def get(self, url, **_k):
        if url.endswith("/user/emails"):
            return _Resp([{"email": "a@b.com", "primary": True, "verified": True}])
        return _Resp({"id": 7, "email": "a@b.com"})


@pytest.fixture
def idp():
    fake = _FakeProvider()
    with patch("routers.auth.httpx.AsyncClient", return_value=fake):
        yield fake


@pytest.fixture
def upsert():
    with patch.object(auth_mod.auth_service, "upsert_oauth_user", return_value={"id": "u1"}) as spy, \
         patch.object(auth_mod.auth_service, "apply_default_permissions"), \
         patch.object(auth_mod.auth_service, "issue_tokens", return_value={"access_token": "a", "refresh_token": "r"}):
        yield spy


def _start(client, provider):
    """시작 요청을 보내고 (제공자에게 넘긴 state, oauth_state 쿠키)를 준다."""
    resp = client.get(f"/api/auth/oauth/{provider}")
    assert resp.status_code in (302, 307)
    state = parse_qs(urlsplit(resp.headers["location"]).query)["state"][0]
    return state, SimpleCookie(resp.headers.get("set-cookie", "")).get("oauth_state")


def _assert_turned_away(resp, idp, upsert):
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == f"{FRONTEND}/?error=oauth_failed"
    assert "no-store" in resp.headers["cache-control"]
    assert "set-cookie" not in resp.headers, "진행 중인 로그인의 쿠키를 건드렸다"
    assert idp.posts == []
    assert upsert.call_count == 0


@both_providers
def test_start_plants_the_same_state_in_cookie(client, provider):
    state, cookie = _start(client, provider)
    assert cookie is not None
    assert cookie.value == state
    assert cookie["httponly"] is True
    assert cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/api/auth/oauth"
    assert cookie["max-age"] == "600"
    assert cookie["domain"] == ""


@both_providers
@pytest.mark.parametrize("frontend,secure", [(FRONTEND, True), ("http://127.0.0.1:8084", False)], ids=["https", "http"])
def test_cookie_is_secure_only_when_frontend_is_https(client, monkeypatch, provider, frontend, secure):
    """서버가 받는 요청은 앞단 때문에 늘 http로 보인다 — 요청이 아니라 FRONTEND_URL로 정한다."""
    monkeypatch.setenv("FRONTEND_URL", frontend)
    client.base_url = "http://testserver" if secure else "https://testserver"
    _, cookie = _start(client, provider)
    assert bool(cookie["secure"]) is secure


@both_providers
def test_same_browser_finishes_login(client, idp, upsert, provider):
    state, _ = _start(client, provider)
    resp = client.get(f"/api/auth/oauth/{provider}/callback", params={"code": "c", "state": state})
    assert resp.status_code in (302, 307)
    assert resp.headers["location"].startswith(f"{FRONTEND}/?oauth=")
    assert len(idp.posts) == 1
    assert upsert.call_count == 1


@both_providers
def test_callback_without_cookie_goes_to_first_screen(client, idp, upsert, provider):
    resp = client.get(f"/api/auth/oauth/{provider}/callback", params={"code": "c", "state": auth_mod._make_state()})
    _assert_turned_away(resp, idp, upsert)


@both_providers
def test_callback_with_another_state_goes_to_first_screen(client, idp, upsert, provider):
    """쿠키도 state도 서명은 맞지만 서로 다르다."""
    _start(client, provider)
    resp = client.get(f"/api/auth/oauth/{provider}/callback", params={"code": "c", "state": auth_mod._make_state()})
    _assert_turned_away(resp, idp, upsert)


@both_providers
def test_state_must_be_signed_even_when_cookie_matches(client, idp, upsert, provider):
    resp = client.get(
        f"/api/auth/oauth/{provider}/callback",
        params={"code": "c", "state": "nonce.sig"},
        headers={"Cookie": "oauth_state=nonce.sig"},
    )
    _assert_turned_away(resp, idp, upsert)


@both_providers
@pytest.mark.parametrize("state", ["", "가나다", "가.나", "nonce.서명"])
def test_malformed_state_goes_to_first_screen(client, idp, upsert, provider, state):
    _start(client, provider)
    resp = client.get(f"/api/auth/oauth/{provider}/callback", params={"code": "c", "state": state})
    _assert_turned_away(resp, idp, upsert)


@both_providers
def test_non_ascii_cookie_goes_to_first_screen(client, idp, upsert, provider):
    resp = client.get(
        f"/api/auth/oauth/{provider}/callback",
        params={"code": "c", "state": auth_mod._make_state()},
        headers={"Cookie": "oauth_state=가나다".encode()},
    )
    _assert_turned_away(resp, idp, upsert)
