"""이메일 가입은 받은 메일의 링크를 연 사람만 마칠 수 있다 — 그 전에는 계정도 로그인 토큰도 생기지 않는다.

fresh app(main.app 아님)으로 `routers.auth.router`만 얹어 실제 HTTP를 태운다. 메일은 `smtplib.SMTP`를,
DB는 `services.db._get_pool`을 가짜로 바꾼다(test_oauth_account_link.py와 같은 방식) — 그 사이의 우리 코드는 진짜다.
"""
import re
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jose import jwt

import auth
from routers.auth import router as auth_router
from services import auth_service, mailer, rate_limit
from services import db as db_svc

FRONTEND = "https://front.example"
_SECRET = "test-only"
_NOW = datetime.now(timezone.utc)
_REGISTER = "/api/auth/register"
_CONFIRM = "/api/auth/register/confirm"
_MAIL_ENV = {
    "SMTP_HOST": "smtp.example", "SMTP_PORT": "587", "SMTP_USER": "mailer",
    "SMTP_PASSWORD": "pw", "MAIL_FROM": "PortfoliOn <no-reply@front.example>",
}
_UNVERIFIED = {"id": "u1", "email": "a@b.com", "password_hash": "h", "email_verified_at": None}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    rate_limit.reset()  # 프로세스 전역 상태 — 앞 테스트의 횟수를 물려받지 않게 한다
    for key, value in {**_MAIL_ENV, "FRONTEND_URL": FRONTEND, "JWT_SECRET": _SECRET}.items():
        monkeypatch.setenv(key, value)
    yield
    rate_limit.reset()


@pytest.fixture
def smtp(monkeypatch):
    """`smtplib.SMTP` 대역. `smtp.server`가 접속 하나이고 보낸 메일은 `smtp.server.send_message`에 남는다."""
    factory = MagicMock()
    factory.server = factory.return_value.__enter__.return_value
    # 접속을 닫는 쪽이 예외를 삼키지 않는다 — MagicMock 기본값(참)이면 발송 실패가 사라진다.
    factory.return_value.__exit__.return_value = False
    monkeypatch.setattr(smtplib, "SMTP", factory)
    return factory


class FakeDb:
    """풀·커넥션·커서를 겸한다. SELECT는 `user`를, INSERT는 `saved`를 돌려주고 쓰기와 커밋 순서를 남긴다."""

    def __init__(self, user, saved, fail_on):
        self.user, self.saved, self.fail_on = user, saved, fail_on
        self.log = []
        self._row = None

    def getconn(self):
        return self

    def putconn(self, conn):
        pass

    def cursor(self, cursor_factory=None):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def commit(self):
        self.log.append("commit")

    def rollback(self):
        self.log.append("rollback")

    def execute(self, sql, params=None):
        sql = " ".join(sql.split())
        if self.fail_on and sql.startswith(self.fail_on):
            raise RuntimeError("simulated DB failure")
        if sql.startswith("SELECT"):
            self._row = self.user if "FROM users" in sql else None
        else:
            self.log.append((sql, params))
            self._row = self.saved

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row] if self._row else []

    @property
    def rowcount(self):
        return 1

    def writes(self):
        return [e for e in self.log if isinstance(e, tuple)]


@pytest.fixture
def fake_db(monkeypatch):
    def install(user=None, saved=None, fail_on=None) -> FakeDb:
        db = FakeDb(user, saved, fail_on)
        monkeypatch.setattr(db_svc, "_get_pool", lambda: db)
        return db

    return install


def _client(**kwargs) -> TestClient:
    app = FastAPI()
    app.include_router(auth_router)
    return TestClient(app, **kwargs)


def _signup_token(**claims):
    """앱이 만든 토큰의 내용 일부를 바꿔 같은 키로 다시 서명한다. 값이 None이면 그 항목을 뺀다."""
    payload = jwt.decode(auth_service.make_signup_token("a@b.com"), _SECRET, algorithms=["HS256"])
    payload = {k: v for k, v in {**payload, **claims}.items() if v is not None}
    return jwt.encode(payload, _SECRET, algorithm="HS256")


# --- 가입 요청: 메일만 보낸다 ---

@pytest.mark.parametrize("user", [None, _UNVERIFIED], ids=["계정 없음", "확인 전인 비밀번호 계정"])
def test_register_only_sends_a_link_to_that_address(fake_db, smtp, user):
    db = fake_db(user=user)
    r = _client().post(_REGISTER, json={"email": "a@b.com"})
    assert r.status_code == 202
    assert "token" not in r.text
    assert db.writes() == []

    [call] = smtp.server.send_message.call_args_list
    msg = call.args[0]
    assert msg["To"] == "a@b.com"
    assert call.kwargs["to_addrs"] == ["a@b.com"]
    [token] = re.findall(rf"{re.escape(FRONTEND)}/#signup=(\S+)", msg.get_content())
    claims = jwt.decode(token, _SECRET, algorithms=["HS256"])
    assert set(claims) == {"purpose", "email", "exp"}
    assert claims["email"] == "a@b.com"
    assert timedelta(minutes=29) < datetime.fromtimestamp(claims["exp"], timezone.utc) - _NOW < timedelta(minutes=35)


@pytest.mark.parametrize(
    "user",
    [{**_UNVERIFIED, "email_verified_at": _NOW}, {**_UNVERIFIED, "password_hash": None}],
    ids=["확인된 계정", "소셜 전용 계정"],
)
def test_register_existing_member_is_400_without_mail(fake_db, smtp, user):
    fake_db(user=user)
    r = _client().post(_REGISTER, json={"email": "a@b.com"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Email already registered"
    smtp.assert_not_called()


@pytest.mark.parametrize("email", [
    "", "a", "a@b", "@b.com", "a@", "a b@c.com", "a@b.com ", "a@b.com\n", "a@b.com\r\nBcc: c@d.com",
    "a@b.com,c@d.com", "a@b.com;c@d.com", "A <a@b.com>", "a@b.com(c)", "a@b@c.com", "a@b..com",
    "ａ@b.com", "a" * 250 + "@b.com",
])
def test_register_takes_exactly_one_plain_address(smtp, email):
    with patch.object(auth_service, "get_user_by_email") as lookup:
        r = _client().post(_REGISTER, json={"email": email})
    assert r.status_code == 400
    assert "이메일 주소" in r.json()["detail"]
    lookup.assert_not_called()
    smtp.assert_not_called()


@pytest.mark.parametrize("email", ["first.last+tag@sub.example.co.kr", "o'neil_1-2@x-y.com"])
def test_register_accepts_ordinary_addresses(fake_db, smtp, email):
    fake_db()
    assert _client().post(_REGISTER, json={"email": email}).status_code == 202
    assert smtp.server.send_message.call_args.kwargs["to_addrs"] == [email]


# --- 메일 발송 ---

def test_mail_goes_out_only_after_tls_and_login(smtp):
    mailer.send_mail("a@b.com", "제목", "본문")
    assert smtp.call_args.args == ("smtp.example", 587)
    assert smtp.call_args.kwargs["timeout"] == 10
    assert [c[0] for c in smtp.server.method_calls] == ["starttls", "login", "send_message"]
    context = smtp.server.starttls.call_args.kwargs["context"]
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    smtp.server.login.assert_called_once_with("mailer", "pw")
    msg = smtp.server.send_message.call_args.args[0]
    assert (msg["Subject"], msg["From"]) == ("제목", _MAIL_ENV["MAIL_FROM"])
    assert msg.get_content().strip() == "본문"


@pytest.mark.parametrize("key", list(_MAIL_ENV))
def test_register_is_503_when_mail_is_not_configured(fake_db, smtp, monkeypatch, key):
    monkeypatch.delenv(key)
    fake_db()
    r = _client().post(_REGISTER, json={"email": "a@b.com"})
    assert r.status_code == 503
    assert "메일" in r.json()["detail"]
    smtp.assert_not_called()


@pytest.mark.parametrize("step", ["connect", "starttls", "login", "send_message"])
def test_register_is_503_when_sending_fails(fake_db, smtp, step):
    fake_db()
    if step == "connect":
        smtp.side_effect = TimeoutError("timed out")
    else:
        getattr(smtp.server, step).side_effect = smtplib.SMTPException("refused")
    r = _client().post(_REGISTER, json={"email": "a@b.com"})
    assert r.status_code == 503
    assert "refused" not in r.text and "timed out" not in r.text


# --- 링크를 연 뒤: 비밀번호를 정하고 들어온다 ---

@pytest.fixture
def cheap_hash(monkeypatch):
    spy = MagicMock(return_value="new-hash")
    monkeypatch.setattr(auth_service, "hash_password", spy)
    return spy


def test_mailed_link_finishes_signup_and_logs_in(fake_db, smtp, cheap_hash):
    db = fake_db(saved={"id": "u1"})
    client = _client()
    client.post(_REGISTER, json={"email": "a@b.com"})
    token = smtp.server.send_message.call_args.args[0].get_content().split("#signup=")[1].split()[0]
    db.log.clear()

    with patch.object(auth_service, "apply_default_permissions") as permissions:
        r = client.post(_CONFIRM, json={"token": token, "password": "secret"})
    assert r.status_code == 200
    assert jwt.decode(r.json()["access_token"], _SECRET, algorithms=["HS256"])["sub"] == "u1"
    assert set(r.json()) == {"access_token", "refresh_token", "token_type"}
    permissions.assert_called_once_with("u1")
    cheap_hash.assert_called_once_with("secret")

    # 계정 쓰기와 옛 로그인 상태 지우기가 커밋 하나에 들어 있고, 새 토큰은 그 뒤에 나간다.
    (upsert, params), cleared, first_commit, (issued, _), _ = db.log
    assert upsert.startswith("INSERT INTO users") and params == ("a@b.com", "a@b.com", "a@b.com", "new-hash")
    assert cleared == ("DELETE FROM refresh_tokens WHERE user_id = %s", ("u1",))
    assert first_commit == "commit"
    assert issued.startswith("INSERT INTO refresh_tokens")
    # 이미 있는 계정은 비밀번호가 있고 확인 전일 때만 바뀐다(실제 DB의 동작은 SQL의 계약).
    assert "ON CONFLICT (email) DO UPDATE" in upsert
    assert "WHERE users.password_hash IS NOT NULL AND users.email_verified_at IS NULL" in upsert
    # 대소문자만 다른 계정이 있으면 그 계정의 이메일로, 없으면 소문자로 쓴다 — 읽기와 쓰기가 한 문장이다.
    assert (
        'VALUES (COALESCE((SELECT email FROM users WHERE lower(email COLLATE "C") = lower(%s COLLATE "C") '
        'ORDER BY (email = %s) DESC, created_at LIMIT 1), lower(%s COLLATE "C")), %s, NOW())'
    ) in upsert


@pytest.mark.parametrize("password", ["a" * 73, "가" * 25], ids=["영문 73자", "한글 25자"])
def test_confirm_says_the_password_is_too_long(fake_db, cheap_hash, password):
    db = fake_db(saved={"id": "u1"})
    r = _client().post(_CONFIRM, json={"token": _signup_token(), "password": password})
    assert r.status_code == 400
    assert "너무 길어요" in r.json()["detail"]
    cheap_hash.assert_not_called()
    assert db.writes() == []


@pytest.mark.parametrize("password", ["a" * 72, "가" * 24], ids=["영문 72자", "한글 24자"])
def test_confirm_accepts_password_of_exactly_72_bytes(fake_db, cheap_hash, password):
    fake_db(saved={"id": "u1"})
    with patch.object(auth_service, "apply_default_permissions"):
        r = _client().post(_CONFIRM, json={"token": _signup_token(), "password": password})
    assert r.status_code == 200
    cheap_hash.assert_called_once_with(password)


def test_confirm_with_bad_token_and_too_long_password_points_to_login(cheap_hash):
    r = _client().post(_CONFIRM, json={"token": "garbage", "password": "a" * 73})
    assert r.status_code == 400
    assert "로그인 화면" in r.json()["detail"]
    cheap_hash.assert_not_called()


def test_confirm_changes_nothing_for_accounts_it_does_not_apply_to(fake_db, cheap_hash):
    """이미 쓴 링크, 확인된 계정, 소셜 전용 계정 — DB가 행을 돌려주지 않는다."""
    db = fake_db(saved=None)
    r = _client().post(_CONFIRM, json={"token": _signup_token(), "password": "secret"})
    assert r.status_code == 400
    assert "로그인 화면" in r.json()["detail"]
    assert len(db.writes()) == 1  # 조건에 걸린 INSERT 하나뿐 — 토큰을 지우지도 새로 내지도 않는다


def test_confirm_failure_leaves_nothing_committed(fake_db, cheap_hash):
    db = fake_db(saved={"id": "u1"}, fail_on="DELETE FROM refresh_tokens")
    r = _client(raise_server_exceptions=False).post(_CONFIRM, json={"token": _signup_token(), "password": "secret"})
    assert r.status_code == 500
    assert "commit" not in db.log and db.log[-1] == "rollback"


def _tampered():
    head, body, sig = _signup_token().split(".")
    return ".".join([head, _signup_token(email="c@d.com").split(".")[1], sig])


@pytest.mark.parametrize("make_token", [
    lambda: _signup_token(exp=int((_NOW - timedelta(seconds=1)).timestamp())),
    _tampered,
    lambda: jwt.encode({"purpose": "signup", "email": "a@b.com"}, "other-key", algorithm="HS256"),
    lambda: jwt.encode({"sub": "u1", "exp": _NOW + timedelta(hours=1)}, _SECRET, algorithm="HS256"),
    lambda: _signup_token(purpose=None),
    lambda: _signup_token(purpose="other"),
    lambda: "garbage",
    lambda: "",
], ids=["만료", "내용 변조", "다른 키", "액세스 토큰", "용도 없음", "다른 용도", "토큰 아님", "빈 값"])
def test_confirm_rejects_bad_token_before_hashing(cheap_hash, make_token):
    r = _client().post(_CONFIRM, json={"token": make_token(), "password": "secret"})
    assert r.status_code == 400
    assert "로그인 화면" in r.json()["detail"]
    cheap_hash.assert_not_called()


def test_confirm_is_limited_before_the_token_is_read(cheap_hash):
    c = _client()
    headers = {"CF-Connecting-IP": "10.0.5.1"}
    body = {"token": "garbage", "password": "x"}
    with patch.object(auth_service, "read_signup_token", return_value=None) as read:
        for _ in range(10):
            assert c.post(_CONFIRM, json=body, headers=headers).status_code == 400
        blocked = c.post(_CONFIRM, json=body, headers=headers)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    assert read.call_count == 10
    cheap_hash.assert_not_called()


@pytest.mark.parametrize("dependency", [auth.get_current_user, auth.get_current_user_or_api_key])
def test_signup_token_is_not_a_login_token(dependency):
    app = FastAPI()

    @app.get("/whoami")
    def whoami(user_id: str = Depends(dependency)):
        return user_id

    def get(token):
        return TestClient(app).get("/whoami", headers={"Authorization": f"Bearer {token}"})

    login = jwt.encode({"sub": "u1", "exp": _NOW + timedelta(hours=1)}, _SECRET, algorithm="HS256")
    assert get(login).status_code == 200  # 대조군 — 같은 키로 서명한 로그인 토큰은 통한다
    assert get(auth_service.make_signup_token("a@b.com")).status_code == 401
