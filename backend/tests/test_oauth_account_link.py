"""소셜 로그인은 이메일 확인이 끝난 계정에만 비밀번호와 로그인 상태를 남기고, 확인된 이메일로만 새로 잇는다.

`services.db._get_pool`만 가짜로 바꿔 실제 `db.get_connection`(commit/rollback 계약의 정본)과
실제 `upsert_oauth_user`가 돈다 — test_user_delete_atomic.py와 같은 방식이다.
"""
import base64
import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import routers.auth as auth_mod
from services import auth_service
from services import db as db_svc

FRONTEND = "https://front.example"
_NOW = datetime.now(timezone.utc)


def _user(password_hash=None, email_verified_at=None, provider=None, sub=None):
    return {
        "id": "u1", "email": "a@b.com", "password_hash": password_hash,
        "oauth_provider": provider, "oauth_sub": sub, "email_verified_at": email_verified_at,
    }


class FakeCursor:
    """조회 조건(sub·이메일)별로 정해 둔 행을 돌려준다. RETURNING은 어느 행을 썼는지만 알려 준다."""

    def __init__(self, by_sub, by_email, fail_on):
        self.by_sub, self.by_email, self.fail_on = by_sub, by_email, fail_on
        self.executed = []
        self._row = None

    def execute(self, sql, params=None):
        sql = " ".join(sql.split())
        self.executed.append((sql, params))
        if self.fail_on and sql.startswith(self.fail_on):
            raise RuntimeError("simulated DB failure")
        if sql.startswith("SELECT"):
            self._row = self.by_sub if "oauth_sub = %s" in sql else self.by_email
        elif sql.startswith("INSERT"):
            self._row = {"id": "new"}
        elif sql.startswith("UPDATE"):
            self._row = self.by_sub or self.by_email

    def fetchone(self):
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakePool:
    """풀이자 커넥션 — 얻은 횟수와 커밋·롤백 횟수를 센다."""

    def __init__(self, cur):
        self.cur = cur
        self.getconn_count = self.commits = self.rollbacks = 0

    def getconn(self):
        self.getconn_count += 1
        return self

    def putconn(self, conn):
        pass

    def cursor(self, cursor_factory=None):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def writes(self):
        return [(s, p) for s, p in self.cur.executed if not s.startswith("SELECT")]


@pytest.fixture
def fake_db(monkeypatch):
    def install(by_sub=None, by_email=None, fail_on=None) -> FakePool:
        pool = FakePool(FakeCursor(by_sub, by_email, fail_on))
        monkeypatch.setattr(db_svc, "_get_pool", lambda: pool)
        return pool

    return install


def _assert_password_and_sessions_cleared(pool):
    """비밀번호 비우기·확인 시각 기록·그 사용자의 갱신 토큰 삭제가 커밋 하나에 들어 있다."""
    clears = [p for s, p in pool.writes()
              if s.startswith("UPDATE users SET") and "password_hash = NULL" in s and "email_verified_at = NOW()" in s]
    assert clears == [("u1",)]
    assert ("DELETE FROM refresh_tokens WHERE user_id = %s", ("u1",)) in pool.writes()
    assert (pool.getconn_count, pool.commits, pool.rollbacks) == (1, 1, 0)


def _links(pool):
    return [p for s, p in pool.writes() if "oauth_provider" in s and s.startswith("UPDATE")]


# --- 이메일로 찾은 계정에 잇기 ---

def test_linking_unverified_account_clears_password_and_sessions_in_one_commit(fake_db):
    pool = fake_db(by_email=_user(password_hash="h"))
    user = auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=True)
    assert user["id"] == "u1"
    _assert_password_and_sessions_cleared(pool)
    assert _links(pool) == [("google", "g-1", "u1")]


def test_linking_locks_the_row_before_judging_it(fake_db):
    """확인 여부를 읽은 뒤 바꾸기 전까지 다른 요청이 그 계정을 바꾸지 못한다(잠금 동작은 PostgreSQL의 계약)."""
    pool = fake_db(by_email=_user(password_hash="h"))
    auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=True)
    reads = [s for s, _ in pool.cur.executed if s.startswith("SELECT")]
    assert len(reads) == 2  # sub로 찾고, 없으면 이메일로 찾는다
    assert all(s.endswith("FOR UPDATE") for s in reads)


def test_email_lookup_ignores_letter_case_and_prefers_exact_then_oldest(fake_db):
    """영문 대소문자만 가리지 않고 한 행을 고른다(고르는 동작은 PostgreSQL의 계약)."""
    pool = fake_db(by_email=_user())
    auth_service.upsert_oauth_user("A@b.com", "google", "g-1", email_verified=True)
    sql, params = [e for e in pool.cur.executed if e[0].startswith("SELECT")][1]
    assert sql == (
        'SELECT * FROM users WHERE lower(email COLLATE "C") = lower(%s COLLATE "C") '
        "ORDER BY (email = %s) DESC, created_at LIMIT 1 FOR UPDATE"
    )
    assert params == ("A@b.com", "A@b.com")


def test_linking_failure_leaves_nothing_committed(fake_db):
    pool = fake_db(by_email=_user(password_hash="h"), fail_on="DELETE FROM refresh_tokens")
    with pytest.raises(RuntimeError):
        auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=True)
    assert (pool.commits, pool.rollbacks) == (0, 1)


@pytest.mark.parametrize(
    "row",
    [_user(password_hash="h", email_verified_at=_NOW), _user(provider="github", sub="h-1")],
    ids=["확인된 비밀번호 계정", "소셜 전용 계정"],
)
def test_linking_keeps_password_and_sessions_of_other_accounts(fake_db, row):
    pool = fake_db(by_email=row)
    assert auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=True)["id"] == "u1"
    assert _links(pool) == [("google", "g-1", "u1")]
    assert len(pool.writes()) == 1  # 잇기 말고는 아무것도 바꾸지 않는다
    assert "password_hash" not in pool.writes()[0][0]


# --- 이미 이어진 계정 ---

@pytest.mark.parametrize("email_verified", [True, False])
def test_already_linked_unverified_account_is_cleared_on_social_login(fake_db, email_verified):
    pool = fake_db(by_sub=_user(password_hash="h", provider="google", sub="g-1"))
    user = auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=email_verified)
    assert user["id"] == "u1"
    _assert_password_and_sessions_cleared(pool)


@pytest.mark.parametrize("email_verified", [True, False])
@pytest.mark.parametrize(
    "password_hash,email_verified_at", [("h", _NOW), (None, None)], ids=["확인된 비밀번호 계정", "소셜 전용 계정"]
)
def test_already_linked_member_enters_unchanged(fake_db, password_hash, email_verified_at, email_verified):
    row = _user(password_hash, email_verified_at, provider="google", sub="g-1")
    pool = fake_db(by_sub=row)
    assert auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=email_verified) == row
    assert pool.writes() == []


# --- 새 계정 ---

def test_new_social_account_is_created_as_verified(fake_db):
    pool = fake_db()
    assert auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=True) == {"id": "new"}
    [(sql, params)] = pool.writes()
    assert sql.startswith("INSERT INTO users") and "email_verified_at" in sql and "NOW()" in sql
    assert 'VALUES (lower(%s COLLATE "C"), ' in sql  # 새 계정의 이메일은 소문자로 저장한다
    assert params == ("a@b.com", "google", "g-1")


@pytest.mark.parametrize("by_email", [None, _user(password_hash="h"), _user(password_hash="h", email_verified_at=_NOW)],
                         ids=["계정 없음", "미확인 계정", "확인된 계정"])
def test_unconfirmed_social_email_neither_links_nor_creates(fake_db, by_email):
    pool = fake_db(by_email=by_email)
    assert auth_service.upsert_oauth_user("a@b.com", "google", "g-1", email_verified=False) is None
    assert pool.writes() == []


# --- 콜백: 제공자의 확인 표시가 위 규칙까지 전해진다 ---

class _FakeProvider:
    """httpx.AsyncClient 대역 — 구글 토큰 교환과 깃허브 3콜의 응답을 준다."""

    def __init__(self, token, profile=None, emails=None):
        self.token, self.profile, self.emails = token, profile, emails

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def post(self, url, **_k):
        return _Resp(self.token)

    async def get(self, url, **_k):
        return _Resp(self.emails if url.endswith("/user/emails") else self.profile)


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _google(**claims):
    payload = base64.urlsafe_b64encode(json.dumps({"email": "a@b.com", "sub": "g-1", **claims}).encode()).decode()
    return "google", _FakeProvider({"id_token": f"h.{payload.rstrip('=')}.s"})


def _github(emails, profile_email="a@b.com"):
    return "github", _FakeProvider({"access_token": "t"}, {"id": 7, "email": profile_email}, emails)


_GH_VERIFIED = [{"email": "a@b.com", "primary": True, "verified": True}]
_GH_UNVERIFIED = [{"email": "a@b.com", "primary": True, "verified": False}]


def _callback(monkeypatch, provider, fake):
    """콜백을 태우고 (돌려보낸 주소, 토큰을 받은 사용자 id 목록)을 준다."""
    for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "SESSION_SECRET"):
        monkeypatch.setenv(key, "x")
    monkeypatch.setenv("FRONTEND_URL", FRONTEND)
    app = FastAPI()
    app.include_router(auth_mod.router)
    state = auth_mod._make_state()
    with patch("routers.auth.httpx.AsyncClient", return_value=fake), \
         patch.object(auth_service, "apply_default_permissions"), \
         patch.object(auth_service, "issue_tokens", return_value={"access_token": "a"}) as issue:
        resp = TestClient(app, follow_redirects=False).get(
            f"/api/auth/oauth/{provider}/callback?code=c&state={state}",
            headers={"Cookie": f"oauth_state={state}"},
        )
    assert resp.status_code in (302, 307)
    assert "no-store" in resp.headers["cache-control"]
    return resp.headers["location"], [c.args[0] for c in issue.call_args_list]


@pytest.mark.parametrize(
    "provider,fake",
    [_google(email_verified=True), _google(email_verified="true"), _github(_GH_VERIFIED)],
    ids=["구글", "구글(문자열 표시)", "깃허브"],
)
def test_callback_with_confirmed_email_links_and_logs_in(fake_db, monkeypatch, provider, fake):
    pool = fake_db(by_email=_user(password_hash="h"))
    location, issued = _callback(monkeypatch, provider, fake)
    assert location.startswith(f"{FRONTEND}/?oauth=")
    assert issued == ["u1"]
    _assert_password_and_sessions_cleared(pool)
    assert [p[0] for p in _links(pool)] == [provider]


_UNCONFIRMED = pytest.mark.parametrize(
    "provider,fake",
    [_google(email_verified=False), _google(email_verified="false"), _google(),
     _github(_GH_UNVERIFIED), _github({"message": "Bad credentials"})],
    ids=["구글", "구글(문자열 표시)", "구글(표시 없음)", "깃허브", "깃허브(이메일 목록 실패)"],
)


@_UNCONFIRMED
def test_callback_with_unconfirmed_email_is_turned_away(fake_db, monkeypatch, provider, fake):
    pool = fake_db(by_email=_user(password_hash="h", email_verified_at=_NOW))
    location, issued = _callback(monkeypatch, provider, fake)
    assert location == f"{FRONTEND}/?error=oauth_failed"
    assert issued == []
    assert pool.writes() == []


@_UNCONFIRMED
def test_callback_lets_already_linked_member_in(fake_db, monkeypatch, provider, fake):
    fake_db(by_sub=_user(provider=provider, sub="s"))
    location, issued = _callback(monkeypatch, provider, fake)
    assert location.startswith(f"{FRONTEND}/?oauth=")
    assert issued == ["u1"]
