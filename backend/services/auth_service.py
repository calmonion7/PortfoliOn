# backend/services/auth_service.py
from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt as _bcrypt
from jose import jwt
from psycopg2.extras import RealDictCursor

from services.db import get_connection, query, execute

_ACCESS_EXPIRE = timedelta(hours=1)
_REFRESH_EXPIRE = timedelta(days=30)


def _secret() -> str:
    return os.environ["JWT_SECRET"]


# ── 비밀번호 ──────────────────────────────────────────────────────────────────

def hash_password(plain: str) -> str:
    return _bcrypt.hashpw(plain.encode(), _bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return _bcrypt.checkpw(plain.encode(), hashed.encode())


# ── 사용자 조회/생성 ───────────────────────────────────────────────────────────

def get_user_by_email(email: str) -> dict | None:
    rows = query("SELECT * FROM users WHERE email = %s", (email,))
    return rows[0] if rows else None


def get_user_by_id(user_id: str) -> dict | None:
    rows = query("SELECT * FROM users WHERE id = %s", (user_id,))
    return rows[0] if rows else None


def needs_email_verification(user: dict) -> bool:
    """비밀번호가 있는데 이메일 확인이 안 끝난 계정인가. 소셜 전용 계정(비밀번호 없음)은 해당하지 않는다."""
    return bool(user.get("password_hash")) and user.get("email_verified_at") is None


def apply_default_permissions(user_id: str) -> None:
    """신규 사용자에게 default_menu_permissions 설정을 적용한다. 이미 권한이 있으면 스킵."""
    if query("SELECT 1 FROM user_menu_permissions WHERE user_id = %s LIMIT 1", (user_id,)):
        return
    defaults = query("SELECT menu, enabled FROM default_menu_permissions")
    for row in defaults:
        execute(
            "INSERT INTO user_menu_permissions (user_id, menu, enabled) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (user_id, row["menu"], row["enabled"]),
        )


def create_user(email: str, password: str | None = None) -> dict:
    rows = query(
        "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING *",
        (email, hash_password(password) if password else None),
    )
    return rows[0]


def _clear_unverified_login(cur, row: dict) -> dict:
    """이메일 확인 전인 계정이면 비밀번호와 로그인 상태를 지우고 확인된 계정으로 바꾼다. 아니면 그대로 둔다.

    호출자의 트랜잭션 안에서 돈다 — 셋 중 일부만 반영된 상태가 남지 않는다.
    """
    if not needs_email_verification(row):
        return row
    cur.execute(
        "UPDATE users SET password_hash = NULL, email_verified_at = NOW() WHERE id = %s RETURNING *",
        (row["id"],),
    )
    row = cur.fetchone()
    cur.execute("DELETE FROM refresh_tokens WHERE user_id = %s", (row["id"],))
    return row


def upsert_oauth_user(email: str, provider: str, sub: str, email_verified: bool) -> dict | None:
    """OAuth 사용자 조회 → 없으면 생성, 있으면 provider 연결.

    email_verified는 제공자가 그 이메일을 확인했는지다. False면 이미 이어진 회원만 돌려주고,
    새로 잇거나 만들지 않는다(None).
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # FOR UPDATE: 확인 여부를 읽고 바꾸는 사이에 다른 요청이 그 행을 바꾸지 못하게 한다.
            cur.execute(
                "SELECT * FROM users WHERE oauth_provider = %s AND oauth_sub = %s FOR UPDATE",
                (provider, sub),
            )
            row = cur.fetchone()
            if row:
                return dict(_clear_unverified_login(cur, row))

            if not email_verified:
                return None

            cur.execute("SELECT * FROM users WHERE email = %s FOR UPDATE", (email,))
            row = cur.fetchone()
            if row:
                _clear_unverified_login(cur, row)
                cur.execute(
                    "UPDATE users SET oauth_provider=%s, oauth_sub=%s WHERE id=%s RETURNING *",
                    (provider, sub, row["id"]),
                )
                return dict(cur.fetchone())

            cur.execute(
                "INSERT INTO users (email, oauth_provider, oauth_sub, email_verified_at) "
                "VALUES (%s, %s, %s, NOW()) RETURNING *",
                (email, provider, sub),
            )
            return dict(cur.fetchone())


# ── JWT / Refresh Token ───────────────────────────────────────────────────────

def issue_tokens(user_id: str) -> dict:
    now = datetime.now(timezone.utc)
    access = jwt.encode(
        {"sub": user_id, "exp": now + _ACCESS_EXPIRE},
        _secret(),
        algorithm="HS256",
    )
    refresh = secrets.token_urlsafe(64)
    execute(
        "INSERT INTO refresh_tokens (user_id, token, expires_at) VALUES (%s, %s, %s)",
        (user_id, refresh, now + _REFRESH_EXPIRE),
    )
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}


def verify_access_token(token: str) -> str:
    """유효한 토큰이면 user_id(str) 반환, 아니면 JWTError 발생."""
    payload = jwt.decode(token, _secret(), algorithms=["HS256"])
    return payload["sub"]


def consume_refresh_token(token: str) -> str | None:
    """유효한 refresh token이면 user_id 반환하고 그 자리에서 폐기한다 (없거나 만료이거나 이메일 확인 전이면 None).

    회전: refresh token은 1회용 — 사용 즉시 폐기해 탈취 토큰 재사용 차단 (task#108).
    SELECT 후 별도 DELETE(TOCTOU)면 동시 로그아웃/중복 refresh가 그 틈에 같은 행을 지워도
    이 함수는 SELECT 스냅샷만 보고 성공을 반환해 버린다 — 폐기된 세션이 새 토큰을 받는다
    (검토 지적 HIGH: 로그아웃과 refresh가 경합하면 로그아웃이 무효화될 수 있었음). 검증과
    폐기를 `DELETE ... RETURNING` 단일 원자문으로 묶어 그 틈을 없앤다.
    """
    rows = query(
        "DELETE FROM refresh_tokens rt USING users u WHERE rt.token = %s AND u.id = rt.user_id "
        "RETURNING rt.user_id, rt.expires_at, u.password_hash, u.email_verified_at",
        (token,),
    )
    if not rows:
        return None
    expires_at = rows[0]["expires_at"]
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        return None
    if needs_email_verification(rows[0]):
        return None
    return str(rows[0]["user_id"])


def revoke_refresh_token(token: str) -> None:
    execute("DELETE FROM refresh_tokens WHERE token = %s", (token,))
