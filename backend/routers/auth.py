# backend/routers/auth.py
from __future__ import annotations
import hashlib
import hmac
import logging
import os
import re
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from starlette.requests import Request

from auth import get_current_user
from services import auth_service
from services import db as db_service
from services import mailer
from services import rate_limit

import time

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# B20 — bcrypt(login/confirm)·메일 발송(register) 남용 방어 임계. 근거: .forge/adr/260823-085145-auth-rate-limit-in-process-cf-ip.md
_LOGIN_LIMIT, _LOGIN_WINDOW_S = 10, 300.0
_REGISTER_LIMIT, _REGISTER_WINDOW_S = 3, 3600.0  # IP마다, 그리고 받는 주소마다
_CONFIRM_LIMIT, _CONFIRM_WINDOW_S = 10, 300.0

# 주소 하나만 받는다(이름·목록·줄바꿈 없이). 브라우저의 type=email 과 같은 글자 집합에 점 있는 도메인.
_EMAIL_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_EMAIL_MAX = 254


def _enforce_rate_limit(
    request: Request, scope: str, limit: int, window_s: float, key: str | None = None
) -> None:
    """key를 주지 않으면 클라이언트 IP마다 센다."""
    retry_after = rate_limit.check(f"{scope}:{key or rate_limit.client_ip(request)}", limit, window_s)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="요청이 너무 많아요. 잠시 뒤 다시 시도해 주세요.",
            headers={"Retry-After": str(max(1, round(retry_after)))},
        )

# Temp codes for OAuth token exchange (code -> (tokens, state, expiry))
_oauth_codes: dict = {}

def _store_oauth_tokens(tokens: dict, state: str) -> str:
    now = time.time()
    # eco: O(n) sweep on every insert; acceptable for low-volume OAuth flow
    expired = [k for k, (_, _, exp) in _oauth_codes.items() if exp < now]
    for k in expired:
        _oauth_codes.pop(k, None)  # pop: 동시 exchange가 먼저 제거해도 KeyError 없이 관용
    code = secrets.token_urlsafe(24)
    _oauth_codes[code] = (tokens, state, now + 120)
    return code

def _pop_oauth_tokens(code: str, state: str) -> dict | None:
    entry = _oauth_codes.pop(code, None)
    if entry is None:
        return None
    tokens, stored_state, expiry = entry
    if time.time() > expiry:
        return None
    if not hmac.compare_digest(state.encode(), stored_state.encode()):
        return None
    return tokens

def _hmac_secret() -> bytes:
    """OAuth state 서명키를 *호출 시점*에 해석한다 — 하드코딩 폴백 없음.

    임포트타임 바인딩 + 리터럴 폴백을 쓰면, main.py를 거치지 않는 진입점
    (스크립트·워커·테스트)이 load_dotenv 이전에 이 모듈을 임포트할 때
    그 리터럴이 실제 서명키로 박혀 누구나 state를 위조할 수 있다.
    미설정이면 조용히 서명하지 않고 명확히 실패한다 (wrong < missing).
    임포트타임 raise는 하지 않는다 — main 밖 진입점의 임포트를 통째로 막기 때문.
    """
    secret = os.environ.get("SESSION_SECRET")
    if not secret:
        raise RuntimeError("SESSION_SECRET is not set — cannot sign/verify OAuth state")
    return secret.encode()

def _make_state() -> str:
    nonce = secrets.token_urlsafe(16)
    sig = hmac.new(_hmac_secret(), nonce.encode(), hashlib.sha256).hexdigest()[:20]
    return f"{nonce}.{sig}"

def _verify_state(state: str) -> bool:
    parts = state.rsplit(".", 1)
    if len(parts) != 2:
        return False
    nonce, sig = parts
    expected = hmac.new(_hmac_secret(), nonce.encode(), hashlib.sha256).hexdigest()[:20]
    return hmac.compare_digest(sig.encode(), expected.encode())  # 문자열로 비교하면 비ASCII에서 TypeError


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str


class RegisterConfirmRequest(BaseModel):
    token: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


@router.post("/register", status_code=202)
def register(req: RegisterRequest, request: Request):
    """확인 메일만 보낸다. 계정은 메일의 링크를 연 뒤 register_confirm이 만든다."""
    if len(req.email) > _EMAIL_MAX or not _EMAIL_RE.fullmatch(req.email):
        raise HTTPException(400, "이메일 주소를 다시 확인해 주세요.")
    _enforce_rate_limit(request, "register", _REGISTER_LIMIT, _REGISTER_WINDOW_S)
    user = auth_service.get_user_by_email(req.email)
    if user and not auth_service.needs_email_verification(user):
        raise HTTPException(400, "이미 가입된 이메일이에요.")
    _enforce_rate_limit(
        request, "register-to", _REGISTER_LIMIT, _REGISTER_WINDOW_S, key=req.email.lower()
    )
    # 토큰은 # 뒤에 둔다 — 브라우저가 서버로 보내지 않아 접속 기록에 남지 않는다.
    link = f"{os.environ['FRONTEND_URL']}/#signup={auth_service.make_signup_token(req.email)}"
    try:
        mailer.send_mail(
            req.email,
            "PortfoliOn 이메일 확인",
            "아래 링크를 열어 비밀번호를 정하면 PortfoliOn을 쓸 수 있어요. 링크는 30분 동안만 열려요.\n\n"
            f"{link}\n\n"
            "직접 요청하지 않았다면 링크를 열지 말고 이 메일을 지워 주세요.\n",
        )
    except mailer.MailError:
        logger.exception("가입 확인 메일을 보내지 못했다")
        raise HTTPException(503, "지금은 확인 메일을 보낼 수 없어요. 잠시 뒤 다시 시도해 주세요.")
    return {"message": "Verification email sent"}


@router.post("/register/confirm")
def register_confirm(req: RegisterConfirmRequest, request: Request):
    _enforce_rate_limit(request, "register-confirm", _CONFIRM_LIMIT, _CONFIRM_WINDOW_S)
    email = auth_service.read_signup_token(req.token)
    if email and auth_service.password_too_long(req.password):
        raise HTTPException(400, "비밀번호가 너무 길어요. 영문·숫자는 72자, 한글은 24자까지 쓸 수 있어요.")
    user = auth_service.confirm_signup(email, req.password) if email else None
    if not user:
        raise HTTPException(400, "링크가 만료됐거나 이미 사용됐어요. 로그인 화면에서 다시 들어와 주세요.")
    auth_service.apply_default_permissions(str(user["id"]))
    return auth_service.issue_tokens(str(user["id"]))


@router.post("/login")
def login(req: LoginRequest, request: Request):
    _enforce_rate_limit(request, "login", _LOGIN_LIMIT, _LOGIN_WINDOW_S)
    user = auth_service.get_user_by_email(req.email)
    if not user or not user.get("password_hash"):
        raise HTTPException(401, "이메일이나 비밀번호가 맞지 않아요.")
    if not auth_service.verify_password(req.password, user["password_hash"]):
        raise HTTPException(401, "이메일이나 비밀번호가 맞지 않아요.")
    if auth_service.needs_email_verification(user):
        raise HTTPException(403, "이메일 확인이 필요해요. 이메일이 같은 Google이나 GitHub 계정으로 로그인해 주세요.")
    return auth_service.issue_tokens(str(user["id"]))


@router.post("/refresh")
def refresh(req: RefreshRequest):
    user_id = auth_service.consume_refresh_token(req.refresh_token)
    if not user_id:
        raise HTTPException(401, "Invalid or expired refresh token")
    return auth_service.issue_tokens(user_id)


@router.post("/logout")
def logout(req: RefreshRequest):
    auth_service.revoke_refresh_token(req.refresh_token)
    return {"message": "Logged out"}


# 메뉴 권한 키 정본 — admin.py·PermissionPanel.jsx·app_schema.sql 시드와 같은 집합이어야 한다
# (ADR-0025 "ALL_MENUS 5키 불변"). 드리프트 감시: tests/test_all_menus_single_source.py.
ALL_MENUS = ["portfolio", "research", "market", "guru", "settings"]


@router.get("/me")
def me(user_id: str = Depends(get_current_user)):
    user = auth_service.get_user_by_id(user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user["role"] == "admin":
        menu_permissions = ALL_MENUS
    else:
        rows = db_service.query(
            "SELECT menu FROM user_menu_permissions WHERE user_id = %s AND enabled = true",
            (user_id,),
        )
        menu_permissions = [r["menu"] for r in rows]
    return {
        "user_id": user_id,
        "email": user["email"],
        "role": user["role"],
        "menu_permissions": menu_permissions,
    }


def _no_cache_redirect(url: str) -> RedirectResponse:
    r = RedirectResponse(url)
    r.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    r.headers["Pragma"] = "no-cache"
    return r


# 소셜 로그인은 시작한 브라우저에서 끝낸다 — 시작할 때 state를 쿠키에도 심고 콜백과 마지막 교환에서 맞춰 본다.
_STATE_COOKIE = "oauth_state"
_STATE_COOKIE_PATH = "/api/auth/oauth"


def _start_redirect(url: str, state: str) -> RedirectResponse:
    r = _no_cache_redirect(url)
    r.set_cookie(
        _STATE_COOKIE, state, max_age=600, path=_STATE_COOKIE_PATH,
        # nginx가 X-Forwarded-Proto를 http로 넘겨 request.url.scheme으로는 알 수 없다.
        secure=os.environ["FRONTEND_URL"].startswith("https://"), httponly=True, samesite="lax",
    )
    return r


def _state_ok(request: Request, state: str) -> bool:
    cookie = request.cookies.get(_STATE_COOKIE, "")
    return _verify_state(state) and hmac.compare_digest(cookie.encode(), state.encode())


@router.get("/oauth/google")
async def oauth_google(request: Request):
    # 하나만 있어도 보내지 않는다 — SECRET은 돌아온 뒤에 쓰므로 그대로 보내면 다녀온 뒤에 실패한다.
    if not (os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET")):
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_unavailable")
    state = _make_state()
    redirect_uri = os.environ["FRONTEND_URL"] + "/api/auth/oauth/google/callback"
    params = urlencode({
        "response_type": "code",
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "scope": "openid email profile",
        "state": state,
    })
    return _start_redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}", state)


@router.get("/oauth/google/callback")
async def oauth_google_callback(request: Request):
    if request.query_params.get("error"):
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_denied")
    state = request.query_params.get("state", "")
    if not _state_ok(request, state):
        # 쿠키는 지우지 않는다 — 이 브라우저에서 진행 중인 다른 로그인이 쓰고 있을 수 있다.
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    code = request.query_params.get("code")
    redirect_uri = os.environ["FRONTEND_URL"] + "/api/auth/oauth/google/callback"
    async with httpx.AsyncClient() as client:
        try:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={"code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
                      "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                      "redirect_uri": redirect_uri, "grant_type": "authorization_code"},
            )
            token_data = token_resp.json()
        except (httpx.HTTPError, ValueError) as e:
            # KeyError는 잡지 않는다 — 환경변수 누락이 로그인 실패로 가려진다.
            logger.warning(f"[OAuth] google 토큰 교환 실패: {type(e).__name__}")
            frontend = os.environ.get("FRONTEND_URL", "")
            return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    id_token = token_data.get("id_token") if isinstance(token_data, dict) else None
    if not isinstance(id_token, str) or id_token.count(".") < 2:
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    import base64 as _b64, json as _json
    _payload = id_token.split(".")[1] + "=="
    try:
        userinfo = _json.loads(_b64.urlsafe_b64decode(_payload))
        email, sub = userinfo["email"], userinfo["sub"]
    except (ValueError, KeyError, TypeError) as e:
        logger.warning(f"[OAuth] google id_token 해석 실패: {type(e).__name__}")
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    user = auth_service.upsert_oauth_user(
        email, "google", sub,
        email_verified=userinfo.get("email_verified") in (True, "true"),
    )
    if user is None:
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    auth_service.apply_default_permissions(str(user["id"]))
    tokens = auth_service.issue_tokens(str(user["id"]))
    code = _store_oauth_tokens(tokens, state)
    frontend = os.environ["FRONTEND_URL"]
    return _no_cache_redirect(f"{frontend}/?oauth={code}")


@router.get("/oauth/github")
async def oauth_github(request: Request):
    if not (os.environ.get("GITHUB_CLIENT_ID") and os.environ.get("GITHUB_CLIENT_SECRET")):
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_unavailable")
    state = _make_state()
    redirect_uri = os.environ["FRONTEND_URL"] + "/api/auth/oauth/github/callback"
    params = urlencode({
        "client_id": os.environ["GITHUB_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "scope": "user:email",
        "state": state,
    })
    return _start_redirect(f"https://github.com/login/oauth/authorize?{params}", state)


@router.get("/oauth/github/callback")
async def oauth_github_callback(request: Request):
    # 거절/에러 콜백엔 code가 없다 — state 검증보다 먼저 판정해 프론트로 되돌린다
    # (구글 콜백과 같은 순서·같은 에러 파라미터).
    if request.query_params.get("error"):
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_denied")
    state = request.query_params.get("state", "")
    if not _state_ok(request, state):
        # 쿠키는 지우지 않는다 — 이 브라우저에서 진행 중인 다른 로그인이 쓰고 있을 수 있다.
        frontend = os.environ.get("FRONTEND_URL", "")
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    code = request.query_params.get("code")
    redirect_uri = os.environ["FRONTEND_URL"] + "/api/auth/oauth/github/callback"
    async with httpx.AsyncClient() as client:
        try:
            token_resp = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={"code": code, "client_id": os.environ["GITHUB_CLIENT_ID"],
                      "client_secret": os.environ["GITHUB_CLIENT_SECRET"],
                      "redirect_uri": redirect_uri},
            )
            token_data = token_resp.json()
        except (httpx.HTTPError, ValueError) as e:
            # KeyError는 잡지 않는다 — 환경변수 누락이 로그인 실패로 가려진다.
            logger.warning(f"[OAuth] github 토큰 교환 실패: {type(e).__name__}")
            frontend = os.environ.get("FRONTEND_URL", "")
            return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
        access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
        if not access_token:
            # 토큰교환 실패(만료 code·client_secret 불일치 등) — 프로필 조회로 진행하면
            # 401 응답을 파싱하다 raw 500이 된다.
            frontend = os.environ.get("FRONTEND_URL", "")
            return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
        headers = {"Authorization": f"token {access_token}", "Accept": "application/json"}
        try:
            profile_resp = await client.get("https://api.github.com/user", headers=headers)
            profile = profile_resp.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.warning(f"[OAuth] github 프로필 조회 실패: {type(e).__name__}")
            frontend = os.environ.get("FRONTEND_URL", "")
            return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
        try:
            emails_resp = await client.get("https://api.github.com/user/emails", headers=headers)
            emails = emails_resp.json()
        except (httpx.HTTPError, ValueError) as e:
            # 멈추지 않는다 — 목록이 없으면 아래에서 프로필 이메일로, 확인 안 된 것으로 넘긴다.
            logger.warning(f"[OAuth] github 이메일 목록 조회 실패: {type(e).__name__}")
            emails = None
    frontend = os.environ.get("FRONTEND_URL", "")
    # 토큰교환 *이후* 두 콜의 에러 본문을 성공 본문처럼 파싱하면 미포착 500이 된다:
    #   ⓐ `/user`가 에러 dict면 `profile["id"]` → KeyError
    #   ⓑ `/user/emails`가 리스트가 아닌 에러 dict면 `for e in emails`가 키 문자열을 순회 →
    #      AttributeError('str' object has no attribute 'get')
    #   ⓒ primary+verified도 프로필 이메일도 없으면 email=None이 upsert까지 도달 →
    #      `users.email TEXT UNIQUE NOT NULL` 위반(IntegrityError)
    # 판정은 status_code가 아니라 **본문 형태**로 한다 — `/user/emails`만 실패해도 이미 이어진
    # 회원은 프로필 이메일로 계속 로그인할 수 있어야 하며, status_code 일괄 검사는 성공 가능한
    # 로그인을 막는다. 새로 잇거나 만드는 것은 목록에서 고른 primary+verified 이메일만 된다.
    if not isinstance(profile, dict) or not profile.get("id"):
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    verified_email = next(
        (
            e["email"]
            for e in (emails if isinstance(emails, list) else [])
            if isinstance(e, dict) and e.get("primary") and e.get("verified") and e.get("email")
        ),
        None,
    )
    email = verified_email or profile.get("email")
    if not email:
        # 이메일을 확정하지 못했다 — 여기서 멈추지 않으면 NOT NULL 위반으로 raw 500이 된다.
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    user = auth_service.upsert_oauth_user(
        email, "github", str(profile["id"]), email_verified=verified_email is not None
    )
    if user is None:
        return _no_cache_redirect(f"{frontend}/?error=oauth_failed")
    auth_service.apply_default_permissions(str(user["id"]))
    tokens = auth_service.issue_tokens(str(user["id"]))
    code = _store_oauth_tokens(tokens, state)
    frontend = os.environ["FRONTEND_URL"]
    return _no_cache_redirect(f"{frontend}/?oauth={code}")

@router.get("/oauth/token")
def oauth_token_exchange(code: str, request: Request, response: Response):
    tokens = _pop_oauth_tokens(code, request.cookies.get(_STATE_COOKIE, ""))
    if not tokens:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth code")
    response.delete_cookie(_STATE_COOKIE, path=_STATE_COOKIE_PATH)
    return tokens
