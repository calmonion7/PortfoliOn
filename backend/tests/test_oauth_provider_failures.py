"""소셜 로그인 중 제공자와 통신하지 못했거나 답을 읽지 못하면 로그인 화면으로 돌아간다.

우리 서버의 설정·DB 고장은 로그인 실패로 바꾸지 않는다 — 가려지면 늦게 발견된다.
"""
import base64
import json
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import routers.auth as auth_mod

FRONTEND = "https://front.example"

app = FastAPI()
app.include_router(auth_mod.router)
client = TestClient(app, follow_redirects=False)


@pytest.fixture(autouse=True)
def _oauth_env(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", FRONTEND)
    for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "SESSION_SECRET"):
        monkeypatch.setenv(key, "x")


@pytest.fixture
def upsert():
    with patch.object(auth_mod.auth_service, "upsert_oauth_user", return_value={"id": "u1"}) as spy, \
         patch.object(auth_mod.auth_service, "apply_default_permissions"), \
         patch.object(auth_mod.auth_service, "issue_tokens", return_value={"access_token": "a", "refresh_token": "r"}):
        yield spy


class _FakeProvider:
    """httpx.AsyncClient 대역 — 요청마다 정해 둔 예외를 던지거나 진짜 httpx.Response를 준다."""

    def __init__(self, token, profile=None, emails=None):
        self.token, self.profile, self.emails = token, profile, emails
        self.gets = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def post(self, url, **_k):
        return self._answer(self.token)

    async def get(self, url, **_k):
        self.gets.append(url)
        return self._answer(self.emails if url.endswith("/user/emails") else self.profile)

    @staticmethod
    def _answer(answer):
        if isinstance(answer, Exception):
            raise answer
        return answer


def _callback(provider, fake):
    """유효한 state와, 시작할 때 심은 것과 같은 쿠키를 함께 보낸다."""
    state = auth_mod._make_state()
    with patch("routers.auth.httpx.AsyncClient", return_value=fake):
        return client.get(
            f"/api/auth/oauth/{provider}/callback",
            params={"code": "one-time-code", "state": state},
            headers={"Cookie": f"oauth_state={state}"},
        )


def _assert_back_to_login(resp, upsert):
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == f"{FRONTEND}/?error=oauth_failed"
    assert "no-store" in resp.headers["cache-control"]
    assert "set-cookie" not in resp.headers, "진행 중인 로그인의 쿠키를 건드렸다"
    assert upsert.call_count == 0


disconnected = pytest.mark.parametrize(
    "error", [httpx.ConnectTimeout("t"), httpx.ReadTimeout("t"), httpx.ReadError("t")],
    ids=lambda e: type(e).__name__,
)
unreadable = pytest.mark.parametrize(
    "body",
    [httpx.Response(502, text="<html>secret-body"), httpx.Response(200, text=""), httpx.Response(200, content=b"\xff\xfe\xfd")],
    ids=["html", "빈 본문", "글자가 아닌 바이트"],
)
not_an_object = pytest.mark.parametrize("text", ["null", "[]", '"x"', "1"])


def _logged(caplog) -> list[tuple[str, str]]:
    """콜백이 남긴 기록만 본다 — 시험용 클라이언트도 요청 주소를 기록한다."""
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == "routers.auth"]


# --- 구글 ---

def _id_token(claims) -> str:
    payload = claims if isinstance(claims, bytes) else json.dumps(claims).encode()
    return f"h.{base64.urlsafe_b64encode(payload).decode().rstrip('=')}.s"


def _google(id_token):
    return _callback("google", _FakeProvider(httpx.Response(200, json={"id_token": id_token})))


def test_google_readable_answer_logs_in(upsert):
    """대조군 — 같은 대역으로 성공하는 길이 있어야 아래 실패들이 뜻을 가진다."""
    resp = _google(_id_token({"email": "a@b.com", "sub": "g-1", "email_verified": True}))
    assert resp.headers["location"].startswith(f"{FRONTEND}/?oauth=")
    upsert.assert_called_once_with("a@b.com", "google", "g-1", email_verified=True)


@disconnected
def test_google_disconnected_goes_back_to_login(upsert, caplog, error):
    _assert_back_to_login(_callback("google", _FakeProvider(error)), upsert)
    [(level, message)] = _logged(caplog)
    assert level == "WARNING"
    assert "[OAuth] google" in message and type(error).__name__ in message


@unreadable
def test_google_unreadable_body_goes_back_to_login(upsert, caplog, body):
    _assert_back_to_login(_callback("google", _FakeProvider(body)), upsert)
    [(_, message)] = _logged(caplog)
    assert "[OAuth] google" in message
    assert "one-time-code" not in message and "secret-body" not in message


@not_an_object
def test_google_body_that_is_not_an_object_goes_back_to_login(upsert, text):
    _assert_back_to_login(_callback("google", _FakeProvider(httpx.Response(200, text=text))), upsert)


@pytest.mark.parametrize(
    "id_token",
    [1, "h.a.s", "h.가.s", _id_token(b"not json"), _id_token(b"\xff"), _id_token(["email", "sub"]),
     _id_token({"sub": "g-1"}), _id_token({"email": "a@b.com"})],
    ids=["글자가 아님", "base64가 아님", "ASCII가 아님", "JSON이 아님", "UTF-8이 아님", "객체가 아님", "email 없음", "sub 없음"],
)
def test_google_unreadable_id_token_goes_back_to_login(upsert, caplog, id_token):
    _assert_back_to_login(_google(id_token), upsert)
    assert all(str(id_token) not in message for _, message in _logged(caplog))


def test_google_missing_setting_is_not_a_login_failure(upsert, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET")
    with pytest.raises(KeyError, match="GOOGLE_CLIENT_SECRET"):
        _google(_id_token({"email": "a@b.com", "sub": "g-1"}))


@pytest.mark.parametrize("error", [ValueError("db"), KeyError("db"), TypeError("db")], ids=lambda e: type(e).__name__)
def test_google_account_save_failure_is_not_a_login_failure(upsert, error):
    upsert.side_effect = error
    with pytest.raises(type(error)):
        _google(_id_token({"email": "a@b.com", "sub": "g-1"}))


# --- 깃허브 ---

_GH_TOKEN = httpx.Response(200, json={"access_token": "gh-token"})
_GH_PROFILE = httpx.Response(200, json={"id": 7, "email": "public@b.com"})
_GH_PROFILE_WITHOUT_EMAIL = httpx.Response(200, json={"id": 7, "email": None})
_GH_EMAILS = httpx.Response(200, json=[{"email": "a@b.com", "primary": True, "verified": True}])


def _github(token=_GH_TOKEN, profile=_GH_PROFILE, emails=_GH_EMAILS):
    """콜백을 태우고 (응답, 제공자 대역)을 준다."""
    fake = _FakeProvider(token, profile, emails)
    return _callback("github", fake), fake


def _assert_logged_without_answers(caplog, reason=""):
    [(level, message)] = _logged(caplog)
    assert level == "WARNING"
    assert "[OAuth] github" in message and reason in message
    for kept_out in ("one-time-code", "gh-token", "secret-body", "@b.com"):
        assert kept_out not in message


def test_github_readable_answers_log_in(upsert, caplog):
    """대조군 — 같은 대역으로 성공하는 길이 있어야 아래 실패들이 뜻을 가진다."""
    resp, _ = _github()
    assert resp.headers["location"].startswith(f"{FRONTEND}/?oauth=")
    upsert.assert_called_once_with("a@b.com", "github", "7", email_verified=True)
    assert _logged(caplog) == []


@disconnected
def test_github_disconnected_token_exchange_goes_back_to_login(upsert, caplog, error):
    resp, fake = _github(token=error)
    _assert_back_to_login(resp, upsert)
    assert fake.gets == []
    _assert_logged_without_answers(caplog, type(error).__name__)


@unreadable
def test_github_unreadable_token_answer_goes_back_to_login(upsert, caplog, body):
    resp, fake = _github(token=body)
    _assert_back_to_login(resp, upsert)
    assert fake.gets == []
    _assert_logged_without_answers(caplog)


@not_an_object
def test_github_token_answer_that_is_not_an_object_goes_back_to_login(upsert, text):
    resp, fake = _github(token=httpx.Response(200, text=text))
    _assert_back_to_login(resp, upsert)
    assert fake.gets == []


@disconnected
def test_github_disconnected_profile_goes_back_to_login(upsert, caplog, error):
    resp, _ = _github(profile=error)
    _assert_back_to_login(resp, upsert)
    _assert_logged_without_answers(caplog, type(error).__name__)


@unreadable
def test_github_unreadable_profile_goes_back_to_login(upsert, caplog, body):
    resp, _ = _github(profile=body)
    _assert_back_to_login(resp, upsert)
    _assert_logged_without_answers(caplog)


# 이메일 목록만 받지 못하면 로그인은 이어 간다. 확인된 이메일이 아니라고 넘기므로,
# 이미 이어진 회원만 들어오고 새로 잇거나 만들지 않는다(그 규칙은 test_oauth_account_link.py).
no_email_list = pytest.mark.parametrize(
    "emails",
    [httpx.ConnectTimeout("t"), httpx.ReadTimeout("t"), httpx.ReadError("t"),
     httpx.Response(502, text="<html>secret-body"), httpx.Response(200, text="")],
    ids=["ConnectTimeout", "ReadTimeout", "ReadError", "html", "빈 본문"],
)


@no_email_list
def test_github_without_email_list_lets_linked_member_in(upsert, caplog, emails):
    resp, _ = _github(emails=emails)
    assert resp.headers["location"].startswith(f"{FRONTEND}/?oauth=")
    upsert.assert_called_once_with("public@b.com", "github", "7", email_verified=False)
    _assert_logged_without_answers(caplog, type(emails).__name__ if isinstance(emails, Exception) else "")


@no_email_list
def test_github_without_email_list_turns_away_unlinked_visitor(upsert, emails):
    upsert.return_value = None
    resp, _ = _github(emails=emails)
    assert resp.headers["location"] == f"{FRONTEND}/?error=oauth_failed"
    upsert.assert_called_once_with("public@b.com", "github", "7", email_verified=False)


@no_email_list
def test_github_without_any_email_goes_back_to_login(upsert, emails):
    resp, _ = _github(profile=_GH_PROFILE_WITHOUT_EMAIL, emails=emails)
    _assert_back_to_login(resp, upsert)


def test_github_missing_setting_is_not_a_login_failure(upsert, monkeypatch):
    monkeypatch.delenv("GITHUB_CLIENT_SECRET")
    with pytest.raises(KeyError, match="GITHUB_CLIENT_SECRET"):
        _github()


@pytest.mark.parametrize("error", [ValueError("db"), KeyError("db"), TypeError("db")], ids=lambda e: type(e).__name__)
def test_github_account_save_failure_is_not_a_login_failure(upsert, error):
    upsert.side_effect = error
    with pytest.raises(type(error)):
        _github()
