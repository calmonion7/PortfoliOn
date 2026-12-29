"""이메일 확인이 끝난 비밀번호 계정과 소셜 전용 계정만 로그인 토큰을 받는다.

fresh app(main.app 아님)으로 `routers.auth.router`만 얹어 실제 HTTP를 태운다.
DB는 `services.auth_service`의 query/execute를 mock한다 — conftest `_block_real_db`가 실 DB를 막는다.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import bcrypt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers.auth import router as auth_router
from services import auth_service, rate_limit

_NOW = datetime.now(timezone.utc)
_TOKENS = {"access_token": "a", "refresh_token": "r", "token_type": "bearer"}


@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    # 프로세스 전역 상태 — 없으면 앞 테스트의 로그인 횟수를 물려받는다.
    rate_limit.reset()
    yield
    rate_limit.reset()


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_router)
    return TestClient(app)


def _login(email_verified_at, password_ok=True):
    user = {"id": "u1", "email": "a@b.com", "password_hash": "h", "email_verified_at": email_verified_at}
    with patch.object(auth_service, "get_user_by_email", return_value=user), \
         patch.object(auth_service, "verify_password", return_value=password_ok), \
         patch.object(auth_service, "issue_tokens", return_value=_TOKENS) as issue:
        r = _client().post("/api/auth/login", json={"email": "a@b.com", "password": "x"})
    return r, issue


def test_login_requires_verified_email():
    r, issue = _login(email_verified_at=None)
    assert r.status_code == 403
    # 무엇을 해야 하는지 화면에 그대로 보인다 — 가입 화면은 확인 메일을 보내지 않으므로 소셜로 안내한다
    assert "Google이나 GitHub" in r.json()["detail"]
    issue.assert_not_called()


def test_login_wrong_password_is_401_before_verification_is_told():
    """확인 여부는 비밀번호가 맞은 사람에게만 알린다."""
    r, issue = _login(email_verified_at=None, password_ok=False)
    assert r.status_code == 401
<<<<<<< HEAD
    assert r.json()["detail"] == "이메일이나 비밀번호가 맞지 않아요."
=======
    assert r.json()["detail"] == "이메일 또는 비밀번호가 맞지 않아요."
>>>>>>> refs/pipeline/main
    issue.assert_not_called()


def test_login_succeeds_for_verified_email():
    r, issue = _login(email_verified_at=_NOW)
    assert r.status_code == 200
    assert r.json() == _TOKENS
    issue.assert_called_once_with("u1")


def _login_checking_hash(stored_password, typed_password):
    """비밀번호 검사를 mock하지 않고 진짜 해시에 대본다."""
    user = {
        "id": "u1", "email": "a@b.com", "email_verified_at": _NOW,
        "password_hash": bcrypt.hashpw(stored_password.encode(), bcrypt.gensalt(4)).decode(),
    }
    with patch.object(auth_service, "get_user_by_email", return_value=user), \
         patch.object(auth_service, "issue_tokens", return_value=_TOKENS) as issue:
        r = _client().post("/api/auth/login", json={"email": "a@b.com", "password": typed_password})
    return r, issue


@pytest.mark.parametrize(
    "stored,typed",
    [("p" * 8, "a" * 73), ("p" * 8, "가" * 25), ("a" * 72, "a" * 73), ("가" * 24, "가" * 24 + "a")],
    ids=["영문 73자", "한글 25자", "영문 72바이트 뒤에 한 글자", "한글 72바이트 뒤에 한 글자"],
)
def test_login_with_too_long_password_is_401(stored, typed):
    r, issue = _login_checking_hash(stored, typed)
    assert r.status_code == 401
    assert r.json()["detail"] == "이메일 또는 비밀번호가 맞지 않아요."
    issue.assert_not_called()


@pytest.mark.parametrize("password", ["a" * 72, "가" * 24], ids=["영문 72자", "한글 24자"])
def test_login_accepts_password_of_exactly_72_bytes(password):
    r, issue = _login_checking_hash(password, password)
    assert r.status_code == 200
    issue.assert_called_once_with("u1")


def test_email_lookup_ignores_letter_case_and_prefers_exact_then_oldest():
    with patch.object(auth_service, "query", return_value=[{"id": "u1"}]) as query:
        assert auth_service.get_user_by_email("A@b.com") == {"id": "u1"}
    sql, params = query.call_args.args
    assert " ".join(sql.split()) == (
        'SELECT * FROM users WHERE lower(email COLLATE "C") = lower(%s COLLATE "C") '
        "ORDER BY (email = %s) DESC, created_at LIMIT 1"
    )
    assert params == ("A@b.com", "A@b.com")


def _refresh(password_hash, email_verified_at, expires_at=_NOW + timedelta(days=1)):
    row = {
        "user_id": "u1", "expires_at": expires_at,
        "password_hash": password_hash, "email_verified_at": email_verified_at,
    }
    with patch.object(auth_service, "query", return_value=[row]) as query, \
         patch.object(auth_service, "issue_tokens", return_value=_TOKENS) as issue:
        r = _client().post("/api/auth/refresh", json={"refresh_token": "tok"})
    return r, issue, query


def test_refresh_requires_verified_email():
    r, issue, query = _refresh(password_hash="h", email_verified_at=None)
    assert r.status_code == 401
    issue.assert_not_called()
    # 폐기와 확인 여부 읽기가 한 문장이다 — 나누면 그 틈에 상태가 바뀔 수 있다.
    assert query.call_count == 1
    sql = " ".join(query.call_args.args[0].split())
    assert sql.startswith("DELETE FROM refresh_tokens")
    assert "email_verified_at" in sql.split("RETURNING")[1]
    assert "password_hash" in sql.split("RETURNING")[1]


@pytest.mark.parametrize(
    "password_hash,email_verified_at",
    [("h", _NOW), (None, None), (None, _NOW)],
    ids=["확인된 비밀번호 계정", "소셜 전용 계정", "확인 시각이 있는 소셜 전용 계정"],
)
def test_refresh_succeeds_for_verified_or_social_only(password_hash, email_verified_at):
    r, issue, _ = _refresh(password_hash, email_verified_at)
    assert r.status_code == 200
    assert r.json() == _TOKENS
    issue.assert_called_once_with("u1")


def test_refresh_expired_token_is_401_even_when_verified():
    r, issue, _ = _refresh("h", _NOW, expires_at=_NOW - timedelta(seconds=1))
    assert r.status_code == 401
    issue.assert_not_called()
