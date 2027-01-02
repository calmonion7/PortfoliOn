# PortfoliOn API 명세서

> **Base URL:** `http://localhost:8000`  
> **Content-Type:** `application/json`  
> **CORS 허용 Origin:** `http://localhost:3000`, `http://localhost:5173`

---

## 목차

- [Health](#health)
- [Auth (인증)](#auth-인증)
- [Admin (관리자)](#admin-관리자)
- [Portfolio (보유종목)](#portfolio-보유종목)
- [Watchlist (관심종목)](#watchlist-관심종목)
- [Stocks (종목 정보)](#stocks-종목-정보)
- [Report (리포트)](#report-리포트)
- [Analyst Reports (애널리스트 리포트 발행물)](#analyst-reports-애널리스트-리포트-발행물)
- [Tech Reports (주요기술 리포트)](#tech-reports-주요기술-리포트)
- [Consensus (컨센서스)](#consensus-컨센서스)
- [Calendar (이벤트 캘린더)](#calendar-이벤트-캘린더)
- [Digest (일일 다이제스트)](#digest-일일-다이제스트)
- [Market (시장 지표)](#market-시장-지표)
- [Guru (구루 분석)](#guru-구루-분석)
- [Batches (자동 배치 현황·스케줄)](#batches-자동-배치-현황스케줄)
- [Analytics (분석)](#analytics-분석)
- [Analysis (포트폴리오 분석)](#analysis-포트폴리오-분석)
- [Recommendations (종목 추천·발굴)](#recommendations-종목-추천발굴)
- [Rankings](#rankings)
- [Investor (수급 스크리닝)](#investor-수급-스크리닝)
- [Events (행동 로그)](#events-행동-로그)
- [공통 스키마](#공통-스키마)
- [공통 에러 응답](#공통-에러-응답)

---

## Health

### `GET /health`

서버 상태 확인. `HEAD`도 받는다.

**Response `200`**
```json
{ "status": "ok", "service": "portfolion" }
```

`service`는 표준 배포(taebro-infra `bin/deploy`)의 헬스 확인이 본문에서 찾는 문자열이다(`deploy/taebro.env`의 `HEALTH_EXPECT`). 포트가 다른 앱에 붙어 200이 나는 거짓 통과를 거른다 — 지우면 배포가 헬스 실패로 롤백된다.

---

## Auth (인증)

> **Prefix:** `/api/auth`

### `POST /api/auth/register`

이메일 가입 요청. 확인 메일만 보내고 **계정은 만들지 않는다** — 메일의 링크(`{FRONTEND_URL}/#signup=<토큰>`, 30분)를 열어 `POST /api/auth/register/confirm`으로 비밀번호를 정해야 계정이 생긴다. 이메일 확인 전인 비밀번호 계정도 같은 방법으로 확인받는다. 회원가입 화면은 이 API를 부르지 않는다 — 새 가입은 구글·깃허브로만 받는다.

**Request Body**
```json
{
  "email": "user@example.com"
}
```

**Response `202`**
```json
{ "message": "Verification email sent" }
```

**Error `400`** — 이메일 형식이 아니거나(주소 하나만 받는다), 이미 가입된 이메일(확인된 계정·소셜 전용 계정. 영문 대소문자는 가리지 않는다)

**Error `429`** — 같은 IP(`CF-Connecting-IP`, 없으면 접속 IP)에서 1시간에 3회 초과, 또는 같은 받는 주소(대소문자 무시)로 1시간에 3회 초과 시. `Retry-After`(초) 헤더 포함. 근거: ADR `260823-085145-auth-rate-limit-in-process-cf-ip`.

**Error `503`** — 메일 발송이 설정되지 않았거나 실패

---

### `POST /api/auth/register/confirm`

확인 메일의 토큰으로 비밀번호를 정하고 로그인한다. 계정이 없으면 만들고, 이메일 확인 전인 비밀번호 계정이면 `id`를 유지한 채 비밀번호를 바꾸고 옛 refresh token을 모두 지운다. 그 밖의 계정은 바뀌지 않는다. 계정은 이메일의 영문 대소문자를 가리지 않고 찾고, 새 계정의 이메일은 소문자로 저장한다.

**Request Body**
```json
{
  "token": "eyJ...",
  "password": "secret"
}
```

**Response `200`** — `POST /api/auth/login`과 같다.

**Error `400`** — 토큰이 만료·변조됐거나 이미 사용됨, 비밀번호가 72바이트를 넘음(UTF-8 기준. 영문·숫자 72자, 한글 24자)

**Error `429`** — 같은 IP에서 5분에 10회 초과 시. `Retry-After`(초) 헤더 포함.

---

### `POST /api/auth/login`

이메일/비밀번호 로그인. 이메일의 영문 대소문자는 가리지 않는다.

**Request Body**
```json
{
  "email": "user@example.com",
  "password": "secret"
}
```

**Response `200`**
```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ..."
}
```

**Error `401`** — 잘못된 이메일/비밀번호(비밀번호가 없는 소셜 전용 계정, 72바이트를 넘는 비밀번호 포함)

**Error `403`** — 비밀번호는 맞지만 이메일 확인 전인 계정. 토큰은 나가지 않는다. 이메일이 같은 구글·깃허브 계정으로 로그인하면 확인된 계정이 된다(아래 콜백의 「계정 연결」).
```json
{ "detail": "이메일 확인이 필요해요. 이메일이 같은 Google이나 GitHub 계정으로 로그인해 주세요." }
```

**Error `429`** — 같은 IP(`CF-Connecting-IP`, 없으면 접속 IP)에서 5분에 10회 초과 시. `Retry-After`(초) 헤더 포함. 근거: ADR `260823-085145-auth-rate-limit-in-process-cf-ip`.

---

### `POST /api/auth/refresh`

Access token 갱신. **회전(rotation)**: 요청에 쓴 `refresh_token`은 이 호출로 즉시 폐기되는 1회용
토큰이다(task#108) — 응답의 `refresh_token`은 **새로 발급된 값**이므로 클라이언트는 저장된
refresh_token을 반드시 이 값으로 덮어써야 한다. 옛 값을 계속 쓰면 다음 갱신 요청이 401을 받는다.
프론트는 `frontend/src/api.js`에서 401 응답을 받을 때 이 엔드포인트를 반사적으로(사전 갱신 없이)
단일비행 호출한다(task#336).

**Request Body**
```json
{ "refresh_token": "eyJ..." }
```

**Response `200`**
```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ..."
}
```

**Error `401`** — 유효하지 않거나 만료된 refresh token(이미 사용된 토큰도 여기 포함된다 — 폐기됐으므로). 이메일 확인 전인 비밀번호 계정의 token도 401이며, 그 token은 폐기된다

---

### `POST /api/auth/logout`

로그아웃 (refresh token 무효화).

**Request Body**
```json
{ "refresh_token": "eyJ..." }
```

**Response `200`**
```json
{ "message": "logged out" }
```

---

### `GET /api/auth/me`

현재 로그인 사용자 정보 조회.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "user_id": "uuid",
  "email": "user@example.com",
  "role": "user",
  "menu_permissions": ["portfolio", "research", "market"]
}
```

> `menu_permissions`는 `role: "user"`면 `user_menu_permissions`에 enabled로 저장된 메뉴만 담고, `role: "admin"`이면 `ALL_MENUS` **전체 5키**(`portfolio`·`research`·`market`·`guru`·`settings`)를 담는다 — Admin 절의 목록과 같은 집합이다.

**Error `401`** — 인증 필요

---

### `GET /api/auth/oauth/google`

Google OAuth 로그인 시작. Google 로그인 페이지로 리다이렉트하며, 같은 `state` 값을 쿠키 `oauth_state`에도 심는다(`HttpOnly`, `SameSite=Lax`, `Path=/api/auth/oauth`, `Max-Age=600`, `FRONTEND_URL`이 `https://`면 `Secure`). 콜백과 토큰 교환은 이 쿠키를 가진 같은 브라우저에서 해야 한다.

**설정이 없을 때** — `GOOGLE_CLIENT_ID`와 `GOOGLE_CLIENT_SECRET` 가운데 하나라도 없거나 빈 문자열이면 Google로 보내지 않고 `{FRONTEND_URL}/?error=oauth_unavailable`로 돌려보낸다. 이때 `state`를 만들지 않고 쿠키 `oauth_state`도 심지 않는다.

---

### `GET /api/auth/oauth/google/callback`

Google OAuth 콜백. 처리 후 `?oauth=<code>` 쿼리 파라미터와 함께 프론트엔드로 리다이렉트(토큰은 실리지 않는다 — 프론트가 그 code를 `GET /api/auth/oauth/token`으로 교환한다, 아래 참조).

**실패 경로** — 프론트엔드로 `?error=<사유>` 리다이렉트하며 500을 내지 않는다. 사용자가 인가 화면에서 **취소**하면 `?error=oauth_denied`, 토큰교환이 `id_token`을 주지 못하거나 그 값이 JWT 형태가 아니면 `?error=oauth_failed`. 구글과 통신하지 못했거나(시간 초과·끊김) 토큰교환 답이나 `id_token` 페이로드를 읽지 못한 경우, 그 안에 `email`·`sub`가 없는 경우도 `?error=oauth_failed`. 아직 이 구글 계정과 이어진 회원이 없는데 `id_token`의 `email_verified`가 참이 아니면 잇거나 만들지 않고 `?error=oauth_failed`. `state`의 서명이 틀리거나 쿠키 `oauth_state`가 없거나 `state`와 다르면 `?error=oauth_failed`(쿠키는 지우지 않는다).

**계정 연결** — 이미 이어진 회원은 그대로 로그인한다. 아니면 같은 이메일의 계정에 잇고, 없으면 만든다. 그 계정이 이메일 확인 전인 비밀번호 계정이면(이미 이어진 경우 포함) 비밀번호와 기존 refresh token을 지우고 확인된 계정으로 바꾼다. 확인된 계정의 비밀번호와 refresh token은 남는다. 같은 이메일은 영문 대소문자를 가리지 않고 판단한다(해당하는 계정이 여럿이면 표기가 똑같은 계정, 없으면 먼저 만든 계정). 새 계정의 이메일은 소문자로 저장하고, 이미 있는 계정의 표기는 바꾸지 않는다.

---

### `GET /api/auth/oauth/github`

GitHub OAuth 로그인 시작. GitHub 로그인 페이지로 리다이렉트하며, 같은 `state` 값을 쿠키 `oauth_state`에도 심는다(`HttpOnly`, `SameSite=Lax`, `Path=/api/auth/oauth`, `Max-Age=600`, `FRONTEND_URL`이 `https://`면 `Secure`). 콜백과 토큰 교환은 이 쿠키를 가진 같은 브라우저에서 해야 한다.

**설정이 없을 때** — `GITHUB_CLIENT_ID`와 `GITHUB_CLIENT_SECRET` 가운데 하나라도 없거나 빈 문자열이면 GitHub로 보내지 않고 `{FRONTEND_URL}/?error=oauth_unavailable`로 돌려보낸다. 이때 `state`를 만들지 않고 쿠키 `oauth_state`도 심지 않는다.

---

### `GET /api/auth/oauth/github/callback`

GitHub OAuth 콜백. 처리 후 `?oauth=<code>` 쿼리 파라미터와 함께 프론트엔드로 리다이렉트(토큰은 실리지 않는다 — 프론트가 그 code를 `GET /api/auth/oauth/token`으로 교환한다, 아래 참조).

**실패 경로** — 구글 콜백과 같은 파라미터로 프론트엔드에 되돌리며 500을 내지 않는다. 인가 화면 **취소**는 `?error=oauth_denied`(이 판정이 `state` 검증보다 **먼저**다 — 취소 콜백엔 `code`가 없다). 토큰교환이 `access_token`을 주지 못한 경우 · 토큰교환이나 프로필 조회에서 GitHub와 통신하지 못했거나(시간 초과·끊김) 답을 읽지 못한 경우 · 프로필 조회 응답이 성공 본문 형태가 아닌 경우 · 이메일이 하나도 없는 경우 · 아직 이 GitHub 계정과 이어진 회원이 없는데 `/user/emails`에 primary이면서 verified인 주소가 없는 경우는 모두 `?error=oauth_failed`. `state`의 서명이 틀리거나 쿠키 `oauth_state`가 없거나 `state`와 다르면 `?error=oauth_failed`(쿠키는 지우지 않는다). `/user/emails`만 통신하지 못했거나 답을 읽지 못하면 로그인을 멈추지 않는다 — 이미 이어진 회원은 프로필 이메일로 계속 로그인하고, 프로필 이메일이 없거나 이어진 회원이 아니면 `?error=oauth_failed`.

**계정 연결** — 구글 콜백과 같다.


### `GET /api/auth/oauth/token`

OAuth 로그인 콜백 후 프론트가 전달받은 일회성 `code`를 실제 토큰으로 교환한다. 콜백이 토큰을 임시 저장하고 `?oauth=<code>`로 리다이렉트하면, 프론트가 이 엔드포인트로 code를 보내 access/refresh 토큰을 받아간다(code는 1회 소비).

**Auth:** 불필요. 로그인을 시작할 때 받은 쿠키 `oauth_state`가 필요하다. 성공하면 쿠키를 지우고, 실패하면 그대로 둔다.

**Request** — query parameters

| 파라미터 | 타입 | 필수 | 설명 |
|----------|------|------|------|
| `code` | string | yes | OAuth 콜백이 발급한 일회성 교환 코드 |

**Response `200`**
```json
{
  "access_token": "<jwt>",
  "refresh_token": "<token>",
  "token_type": "bearer"
}
```

**Error `400`** — Invalid or expired OAuth code (쿠키가 없거나 다른 경우 포함)

---

## Admin (관리자)

> **Prefix:** `/api/admin`  
> **Auth:** 모든 엔드포인트에 admin role 필요

허용 메뉴 목록(`ALL_MENUS`): `portfolio`, `research`, `market`, `guru`, `settings`

> `ALL_MENUS`에 없는 키는 `PUT .../permissions`에서 **조용히 무시**된다(200 `{"ok": true}`를 반환하되 그 키는 저장되지 않는다). 과거 이 절은 `analysis`를 포함한 6키로 적혀 있었으나 서버가 받는 집합은 5키다. 이 5키는 `routers/admin.py`·`routers/auth.py`·`components/PermissionPanel.jsx`·`app_schema.sql` 시드가 **같은 집합**을 갖는다(ADR-0025 「`ALL_MENUS` 5키 불변」 — task#326이 `routers/auth.py`에만 남아 있던 6번째 키 `analysis`를 제거해 4소스를 일치시켰다).

### `GET /api/admin/users`

전체 사용자 목록 및 권한 조회.

**Response `200`**
```json
[
  {
    "id": "uuid",
    "email": "user@example.com",
    "role": "user",
    "oauth_provider": null,
    "permissions": {
      "portfolio": true,
      "research": false,
      "market": true,
      "guru": false,
      "settings": false
    }
  }
]
```

---

### `PUT /api/admin/users/{user_id}/permissions`

특정 사용자의 메뉴 권한 수정.

**Path Parameter:** `user_id` — 사용자 UUID

**Request Body**
```json
{
  "permissions": {
    "portfolio": true,
    "research": true,
    "market": true,
    "guru": false,
    "settings": false
  }
}
```

**Response `200`**
```json
{ "ok": true }
```

---

### `POST /api/admin/users/bulk-permissions`

여러 사용자의 권한 일괄 수정.

**Request Body**
```json
{
  "user_ids": ["uuid1", "uuid2"],
  "permissions": {
    "portfolio": true,
    "research": true
  }
}
```

**Response `200`**
```json
{ "ok": true, "updated": 2 }
```

### `GET /api/admin/analyst-targets`

**전역** 자동 발행 대상 목록 (task#224). `analyst_target`은 `tickers` 공유 마스터 플래그이므로, 세션 스코프인 `GET /api/stocks`(본인 보유·관심)로는 **타 사용자 종목에 켜진 지정이 보이지 않아 해제도 못 한다** — 이 엔드포인트는 소유자와 무관하게 지정된 전 종목을 반환한다. admin 화면의 "자동 발행 대상 관리" 목록이 이걸 쓴다.

**Auth:** admin Bearer token (`require_admin`) — 화면 전용, API 키 불가

**Response `200`**
```json
[
  { "ticker": "035420", "name": "NAVER", "market": "KR" },
  { "ticker": "GOOGL", "name": "Alphabet Inc.", "market": "US" }
]
```

`name`이 비면 ticker로, `market`이 비면 `"US"`로 폴백. 정렬은 ticker 오름차순.

---

### `PUT /api/admin/analyst-targets/{ticker}`

애널리스트 리포트 **자동 발행 대상** 지정/해제 (전역 opt-in, task#214). 루틴은 `analyst_target=true`인 종목만 자동 발행 후보로 삼는다(목록이 비면 자동 발행 스킵). 보유·관심 무관 지정 가능.

**Auth:** admin Bearer token 또는 `X-API-Key` (`require_admin_or_api_key`)

**Request Body**
```json
{ "enabled": true }
```

**Response `200`**
```json
{ "ok": true, "ticker": "005930", "analyst_target": true }
```

**Error `404`** — 종목 마스터(`tickers`)에 없는 종목

---

### `POST /api/admin/cowork/fire`

Claude Code 루틴 수동 fire (ADR-0028 이벤트 구동 분석 파이프라인). 일일 배치 완료 시 자동 fire되는 것과 같은 루틴을 즉시 깨운다. `text` 생략/빈값이면 기본 본문 사용 — **정책을 여기 열거하지 않고** "프롬프트(`scripts/cowork-routine-prompt.md`)에 정의된 전 정책을 순서대로 검토해 수행하라"만 지시한다(task#279 — 트리거 본문이 정책을 열거하면 프롬프트의 "트리거 우선" 규칙 때문에 stale 목록이 정본을 이겨버린다). 정책 정본(enrich 회전 갱신·애널리스트 리포트 발행·주요기술 리포트 발행 3종의 조건·상한)은 프롬프트 파일에만 있다.

**Auth:** admin Bearer token 또는 `X-API-Key` (`require_admin_or_api_key`)

**Request Body**
```json
{ "text": "005930 enrich 후 애널리스트 리포트 발행" }
```

리스너로 전달되는 본문은 3필드를 **선택적으로(additive)** 더 받는다 — 스케줄러의 야간 갱신 회차(`cowork_enrich_nightly`, 대상 = 갱신 대상 집합)와 온디맨드 갱신(`POST /api/stocks/{ticker}/enrich/request`)이 쓰는 경로이며, 이 admin 엔드포인트 자체는 `text`만 받는다. 세 키는 **생략 시 payload에서 통째로 빠진다**(구버전 리스너 무회귀).

| 필드 | 타입 | 기본 | 설명 |
|---|---|---|---|
| `tickers` | `string[]` | 없음(생략) | 전량 모드 대상 종목. **있으면** 리스너가 `chunk`개씩 잘라 세션을 **순차** 스폰하고, 각 세션 프롬프트에 `[대상 종목]` 블록으로 자기 청크만 싣는다. 세션은 그 청크의 종목만 저장·재생성할 수 있다. 티커 형식이 아닌 대상은 빼고, 남는 것이 없으면(빈 목록 포함) 리스너가 `400`으로 거부한다. 없으면 기존대로 1세션 논블로킹 스폰. |
| `model` | `string` | `"opus"` | 세션 모델 — `claude -p --model <model>`에 그대로 넘긴다. `/`가 든 값은 리스너가 `400`으로 거부한다. 07:05·20:42 회차·admin 수동 fire·야간 갱신 회차(`cowork_enrich_nightly`)·온디맨드 갱신 모두 `"opus"`. |
| `chunk` | `int` | `5` | 청크당 종목 수. |

**Response `200`**
```json
{ "ok": true, "text": "005930 enrich 후 애널리스트 리포트 발행" }
```
(`text` 생략/빈값이면 응답은 `{ "ok": true, "text": "수동 트리거 — 프롬프트에 정의된 전 정책을 순서대로 검토해 수행하라." }`)

리스너의 응답은 모드에 따라 갈린다 — 기존 경로는 `{ "ok": true, "run": "<workdir>" }`, `tickers`가 실린 전량 모드는 `{ "ok": true, "run": "queued", "chunks": <청크 수> }`(청크 수 = ⌈len(tickers)/chunk⌉). 받을 수 없는 요청은 `400`, 실행기·앱 창구 파일·앱 키가 없으면 `500`이고 본문은 `{ "ok": false, "error": "<사유>" }`다.

**Error `503`** — `COWORK_ROUTINE_FIRE_URL`/`COWORK_ROUTINE_FIRE_TOKEN` 미설정 (휴면)
**Error `502`** — fire POST 실패 (서버 로그 확인)

---

### `DELETE /api/admin/stocks/{ticker}`

관리자 전용. 한 종목을 **모든 사용자**의 보유·관심(`user_stocks`)에서 제거한다. 리서치 리포트 "그외" 탭(`scope=all` + `is_mine=false`, 다른 사용자가 담았으나 관리자 본인은 안 담은 종목)의 정리용. 스냅샷(리포트 데이터)은 건드리지 않아 보이지 않는 고아로 남는다. 없는 종목이어도 `200`(idempotent, `deleted: 0`).

**Auth:** admin 권한 필요 (`403` if not admin)

**Response `200`**
```json
{ "deleted": 2, "ticker": "AAPL" }
```


### `DELETE /api/admin/users/{user_id}`

관리자 전용. 특정 사용자를 삭제한다. `user_stocks`·`user_menu_permissions`·`refresh_tokens`·`digests`·`calendar_cache`의 연관 행을 먼저 제거한 뒤 `users` 행을 삭제하며, **6개 DELETE 전체가 단일 트랜잭션**이다 — 어느 단계가 실패해도 전체 롤백되므로 부분 삭제(「로그인은 되는데 종목·권한이 사라진 계정」·고아 행)가 남지 않는다. 어드민 계정(`403`)·소셜 로그인 계정(`403`)은 삭제할 수 없고, 존재하지 않는 사용자는 `404`. 이 세 가드의 조회는 삭제와 **같은 트랜잭션에서 행을 잠근 뒤** 수행하므로, 확인과 삭제 사이에 그 사용자가 admin으로 승격되어도 `403` 가드를 우회할 수 없다.

**Auth:** admin 권한 필요 (`403` if not admin)

**Request**

**Path Parameter:** `user_id` — 사용자 UUID

**Response `200`**
```json
{ "ok": true }
```

**Error `500`** — `{"detail": "사용자 삭제 실패 — <단계> 단계에서 롤백됨(변경된 행 없음)"}`.
`<단계>`는 실패 지점(`select` 또는 테이블명)이다. 이 응답은 **아무것도 삭제되지 않았음을 보장**하므로
클라이언트는 목록을 되돌리지 말고 그대로 재시도하면 된다(부분 삭제 상태는 존재하지 않는다).

### `GET /api/admin/analytics/events`

관리자 전용. 지정 기간(`days`) 동안의 일자별·이벤트명별 발생 건수 집계를 날짜 내림차순으로 반환한다(`user_events` 기반).

**Auth:** admin 권한 필요 (`403` if not admin)

**Request**

| Query | Type | Default | 설명 |
|-------|------|---------|------|
| `days` | int | `7` | 집계 기간(일). `9999` 이상이면 전체 기간 |

**Response `200`**
```json
[
  {
    "date": "2026-06-20",
    "event_name": "page_view",
    "count": 42
  }
]
```

### `GET /api/admin/analytics/summary`

관리자 전용. 지정 기간(`days`) 동안의 활성 사용자 수(DAU=고유 user_id), 총 이벤트 수, 상위 이벤트 10종을 요약 반환한다(`user_events` 기반).

**Auth:** admin 권한 필요 (`403` if not admin)

**Request**

| Query | Type | Default | 설명 |
|-------|------|---------|------|
| `days` | int | `7` | 집계 기간(일). `9999` 이상이면 전체 기간 |

**Response `200`**
```json
{
  "dau": 12,
  "total_events": 350,
  "top_events": [
    { "name": "page_view", "count": 120 }
  ]
}
```

### `GET /api/admin/analytics/users`

관리자 전용. 이벤트를 발생시킨 사용자별 총 이벤트 수와 마지막 활동 시각을 총 이벤트 수 내림차순으로 반환한다(`user_events` ⋈ `users`).

**Auth:** admin 권한 필요 (`403` if not admin)

**Response `200`**
```json
[
  {
    "user_id": "uuid",
    "email": "user@example.com",
    "total_events": 87,
    "last_active": "2026-06-21T08:30:00+00:00"
  }
]
```

### `GET /api/admin/analytics/users/{user_id}`

관리자 전용. 특정 사용자의 최근 이벤트 이력을 시각 내림차순으로 반환한다(최대 `limit`건). `properties`는 이벤트 저장 시의 JSON 페이로드를 그대로 담는다.

**Auth:** admin 권한 필요 (`403` if not admin)

**Request**

**Path Parameter:** `user_id` — 사용자 UUID

| Query | Type | Default | 설명 |
|-------|------|---------|------|
| `limit` | int | `200` | 반환 이벤트 최대 건수 |

**Response `200`**
```json
[
  {
    "event_name": "page_view",
    "properties": { "path": "/portfolio" },
    "created_at": "2026-06-21T08:30:00+00:00"
  }
]
```

### `GET /api/admin/default-permissions`

관리자 전용. 신규 사용자에게 적용되는 기본 메뉴 권한을 조회한다(`default_menu_permissions`). 저장된 값이 없는 메뉴는 `false`로 채운다. 메뉴 키: `portfolio`·`research`·`market`·`guru`·`settings`.

**Auth:** admin 권한 필요 (`403` if not admin)

**Response `200`**
```json
{
  "portfolio": true,
  "research": true,
  "market": false,
  "guru": false,
  "settings": false
}
```

### `PUT /api/admin/default-permissions`

관리자 전용. 신규 사용자 기본 메뉴 권한을 수정한다(`default_menu_permissions` upsert). `ALL_MENUS`(`portfolio`·`research`·`market`·`guru`·`settings`)에 없는 키는 무시한다. 응답은 전체 메뉴 기준의 갱신 후 권한 맵(미지정 메뉴는 `false`).

**Auth:** admin 권한 필요 (`403` if not admin)

**Request Body**
```json
{
  "permissions": {
    "portfolio": true,
    "research": true,
    "market": false
  }
}
```

**Response `200`**
```json
{
  "portfolio": true,
  "research": true,
  "market": false,
  "guru": false,
  "settings": false
}
```

---

## Portfolio (보유종목)

### `GET /api/portfolio`

전체 포트폴리오 조회. 보유종목(`stocks`)과 관심종목(`watchlist`) 모두 반환.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "stocks": [
    {
      "ticker": "AAPL",
      "name": "Apple Inc.",
      "custom_name": null,
      "shared_name": "Apple Inc.",
      "quantity": 10,
      "avg_cost": 150.0,
      "target_price": 220.0,
      "stop_price": 140.0,
      "competitors": ["MSFT", "GOOGL"],
      "moat": "생태계 락인, 브랜드",
      "growth_plan": "서비스 매출 확대",
      "risks": "규제 리스크, 중국 매출 의존도",
      "recent_disclosures": "2024Q4 실적 발표..."
    }
  ],
  "watchlist": [
    {
      "ticker": "TSLA",
      "name": "내 테슬라",
      "custom_name": "내 테슬라",
      "shared_name": "Tesla Inc.",
      "competitors": [],
      "moat": "",
      "growth_plan": "",
      "risks": "",
      "recent_disclosures": ""
    }
  ]
}
```

- `name` — 내가 정한 개인 이름이 있으면 그것, 없으면 모두가 함께 보는 공용 이름
- `custom_name` — 내가 정한 개인 이름. 없으면 `null`
- `shared_name` — 늘 공용 이름. 모두가 같은 이름을 보는 화면(비교)이 쓴다
- 시장·거래소·경쟁사·분석 글은 모든 사용자가 함께 보는 공용 값

---

### `POST /api/portfolio`

보유종목 추가.

**Auth:** Bearer token 필요

**Request Body**
```json
{
  "ticker": "AAPL",
  "name": "Apple Inc.",
  "quantity": 10,
  "avg_cost": 150.0,
  "target_price": 220.0,
  "stop_price": 140.0,
  "competitors": ["MSFT", "GOOGL"],
  "market": "US",
  "exchange": "",
  "security_type": "EQUITY"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `ticker` | string | ✅ | 종목 코드 (strip·자동 대문자 변환, `^[A-Za-z0-9.\-]{1,15}$` 형식 검증 — 공백/잡문자/빈값/과길이 거부) |
| `name` | string | ❌ | 내 종목명 (기본값: `""` — 비우면 공용 이름을 따른다). 아래 「공용 정보와 개인 이름」 참조 |
| `quantity` | float | ✅ | 보유 수량 |
| `avg_cost` | float | ✅ | 평균 매입 단가 |
| `target_price` | float\|null | ❌ | 사용자 목표가(익절, native 통화, 기본값: `null`) — 애널리스트 컨센서스 목표가와 별개 |
| `stop_price` | float\|null | ❌ | 사용자 손절가(native 통화, 기본값: `null`) |
| `competitors` | string[] | ❌ | 경쟁사 티커 목록 (기본값: `[]`). **관리자만** — 종목이 내 목록에 처음 들어오고 값이 비어 있지 않을 때 공용 경쟁사로 저장. 티커 형식인 것만 대문자로 남기고 나머지는 버린다 |
| `market` | string | ❌ | `US`\|`KR` (기본값: `"US"`, 그 밖의 값은 `422`). 형식만 보고 쓰지 않음. 이미 있는 종목은 공용 값, 처음 등록하는 종목은 종목코드로 정함(숫자로 시작하는 6자리면 `KR`, 아니면 `US`) |
| `exchange` | string | ❌ | 처음 등록하는 KR 종목에만 쓰임 `KS`\|`KQ` (그 밖의 값이면 `KS`) |
| `security_type` | string | ❌ | 처음 등록하는 종목에만 쓰임 `EQUITY`\|`ETF` (기본값: `"EQUITY"`) — `ETF` 종목은 컨센서스 백필 없이 리포트만 생성 |

**공용 정보와 개인 이름** (`POST /api/watchlist`도 같다)

- 종목의 이름·시장·거래소·ETF 여부·경쟁사·분석 글은 모든 사용자가 함께 쓴다. 이미 있는 종목을 추가해도 그대로다(위의 관리자 `competitors`만 예외).
- 처음 등록하는 종목의 공용 이름은 시세의 종목명이다(얻지 못하면 티커). 관리자가 적은 이름이 있으면 그것을 쓴다.
- 보통 사용자가 적은 `name`은 공용 이름과 다를 때 내 개인 이름으로 저장된다.
- 이미 관심에 있는 종목을 `POST /api/portfolio`로 담으면 `name`·`competitors`는 반영되지 않는다.

사업분석 필드(`moat`·`growth_plan` 등)는 받지 않는다(보내면 무시). `PUT /api/stocks/{ticker}/enrich`로만 쓴다.

**Response `201`**
```json
{
  "ticker": "AAPL",
  "quantity": 10,
  "avg_cost": 150.0,
  "target_price": 220.0,
  "stop_price": 140.0,
  "market": "US",
  "exchange": "",
  "name": "Apple Inc.",
  "competitors": ["MSFT", "GOOGL"],
  "moat": null,
  "growth_plan": null,
  "report_queued": true
}
```

응답의 `name`은 내게 보이는 이름이고 `market`·`exchange`·`competitors`·`moat`·`growth_plan`은 공용 값이다(분석이 없으면 `null`).

`report_queued` — 해당 시장의 기대 리포트 날짜(`expected_report_date`)에 스냅샷이 이미 있으면 `false`(신규 생성 큐잉 안 함), 없으면 `true`.

**Error `400`** — 이미 보유 중인 ticker

**Error `422`** — `ticker`가 `^[A-Za-z0-9.\-]{1,15}$` 형식이 아닌 경우 (공백/잡문자/빈값/과길이) · `market`이 `US`\|`KR`이 아닌 경우 · `quantity`/`avg_cost`/`target_price`/`stop_price`가 NaN/Infinity인 경우 · KR 상장폐지 종목(등록 불가)

---

### `PUT /api/portfolio/{ticker}`

보유종목 수정.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Request Body** — `POST /api/portfolio`와 같은 스키마다. 수량·평단·목표가·손절가는 내 것만 바뀐다. 이름과 경쟁사는 아래와 같다.

`name`은 고칠 때만 보낸다. 없으면(`null` 포함) 이름을 바꾸지 않는다. 관리자의 내 개인 이름은 이때도 비워진다.

| 필드 | 관리자 | 보통 사용자 |
|------|--------|-------------|
| `name` | 공용 이름을 바꾼다(빈 값·티커면 유지). 내 개인 이름은 비운다 | 내 개인 이름을 바꾼다. 빈 값·티커·공용 이름과 같으면 공용 이름을 따른다 |
| `competitors` | 공용 경쟁사를 바꾼다 | 무시 |
| `market`·`exchange`·`security_type` | 무시 | 무시 |

**Response `200`** — `ticker`·`quantity`·`avg_cost`·`target_price`·`stop_price`·`market`·`exchange`·`name`·`competitors`. `name`은 저장 뒤 내게 보이는 이름, `market`·`exchange`·`competitors`는 저장돼 있는 값

**Error `404`** — ticker 없음

**Error `422`** — `POST /api/portfolio`와 같은 형식 검증

---

### `DELETE /api/portfolio/{ticker}`

보유종목 삭제. 삭제 후 해당 종목이 관심종목에 없으면 자동으로 관심종목으로 이동.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Response `200`**
```json
{ "moved_to_watchlist": "AAPL" }
```

**Error `404`** — ticker 없음


### `GET /api/portfolio/prices`

보유+관심 종목의 라이브 시세(현재가·등락률)를 일괄 조회. 장중 자동폴링 대상이라 user당 15초 캐시로 다중 폴링 레이트리밋을 방어한다.

**Auth:** Bearer token 필요

**Response `200`** — ticker → {현재가, 등락률} 맵
```json
{
  "AAPL": {
    "current_price": 195.32,
    "change_pct": 1.24
  },
  "005930": {
    "current_price": 71200,
    "change_pct": -0.56
  }
}
```

---

### `GET /api/portfolio/dividends`

보유·관심 종목의 **다가오는 배당 스케줄**(향후 12개월)을 배당락일 오름차순으로 조회 + 보유 종목의 12개월 예상 수령액(KRW 환산 합계). 배치(`dividend_fetch`)가 사전계산한 `stock_dividend_schedule`을 읽으며 **요청 경로 라이브 호출 0**. KR/그 외는 이력 기반 **예상(projected)**, US는 `t.calendar` 최근접 건을 **확정(confirmed)**+지급일로 보강한다(ADR-0023). 지급일(`pay_date`)은 US만, KR은 `null`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "items": [
    {
      "ticker": "005930",
      "name": "삼성전자",
      "market": "KR",
      "stock_type": "holding",
      "ex_date": "2026-09-26",
      "pay_date": null,
      "amount_per_share": 372.0,
      "currency": "KRW",
      "status": "projected",
      "quantity": 100,
      "expected_amount": 37200.0
    },
    {
      "ticker": "AAPL",
      "name": "Apple",
      "market": "US",
      "stock_type": "watchlist",
      "ex_date": "2026-08-20",
      "pay_date": "2026-08-25",
      "amount_per_share": 0.27,
      "currency": "USD",
      "status": "confirmed",
      "quantity": null,
      "expected_amount": null
    }
  ],
  "summary": {
    "total_expected_12m_krw": 37200.0,
    "holdings_with_dividend": 1,
    "fx_usdkrw": 1385.2
  }
}
```

관심 종목(`stock_type: "watchlist"`)은 수량이 없어 `quantity`·`expected_amount`가 `null`. `total_expected_12m_krw`는 보유 종목의 예상 수령액을 KRW로 환산한 합계(US$는 저장 FX `fx_usdkrw`로 환산, FX 없으면 해당 US 종목은 합계서 제외).

---

### `GET /api/portfolio/rebalance`

보유 종목의 목표 비중(사용자 설정) 대비 현재 비중 드리프트 + 목표 도달 조정금액(KRW)을 계산. 스코프는 보유 종목만(현금·관심종목 제외). **주문 실행은 범위 밖 — 읽기전용 계산기.**

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "holdings": [
    {
      "ticker": "AAPL",
      "name": "Apple",
      "market": "US",
      "current_value_krw": 2500000,
      "current_weight": 41.7,
      "target_weight": 40.0,
      "drift_pp": 1.7,
      "suggested_trade_krw": -100000,
      "suggested_shares": -1,
      "untargeted": false,
      "no_fx": false
    },
    {
      "ticker": "035420",
      "name": "NAVER",
      "market": "KR",
      "current_value_krw": 1500000,
      "current_weight": 25.0,
      "target_weight": null,
      "drift_pp": null,
      "suggested_trade_krw": null,
      "suggested_shares": null,
      "untargeted": true,
      "no_fx": false
    }
  ],
  "summary": {
    "total_value_krw": 6000000,
    "raw_target_sum": 40.0,
    "untargeted_weight_sum": 25.0,
    "allocation_sum": 65.0,
    "has_untargeted": true,
    "has_no_fx": false
  }
}
```

현재 비중은 **전체 포트폴리오 기준**이다 — KRW 환산 가능한 모든 보유(타겟·미설정 무관, `no_fx` 제외)가 분모. 타겟 설정 종목만 드리프트/제안을 계산하고, 미설정 종목은 실제 비중만 표시하며 제안은 없다(hold). 타겟은 전체 포트 대비 %라 정규화하지 않는다.

| 필드 | 설명 |
|------|------|
| `holdings[].name` | 종목명(개인 이름이 있으면 그것, 없으면 공용 이름 `tickers.name`) |
| `holdings[].current_value_krw` | 현재 평가액(KRW 환산). US는 저장 FX(`market_cache` 'fx') 사용, 없으면 `no_fx=true`로 계산 제외 |
| `holdings[].current_weight` | **전체 포트폴리오** 대비 현재 비중(%). 미설정 종목도 표시됨. `no_fx` 종목만 `null` |
| `holdings[].target_weight` | 사용자가 설정한 목표 비중(%, 전체 포트 대비) — 미설정 시 `null`(`untargeted=true`). 정규화하지 않음 |
| `holdings[].drift_pp` | 현재 비중 − 목표 비중(퍼센트 포인트). 양수=과체중(매도), 음수=저체중(매수). 미설정/no_fx 시 `null` |
| `holdings[].suggested_trade_krw` | 목표 도달을 위한 조정금액(KRW). 양수=매수, 음수=매도. 미설정/no_fx 시 `null` |
| `holdings[].suggested_shares` | 조정 주식 수(현재가 기준 반올림한 정수). 미설정/no_fx 시 `null` |
| `holdings[].untargeted` | 목표 비중 미설정 종목 여부. 현재 비중은 표시되나 제안은 없음(hold) |
| `holdings[].no_fx` | US 종목인데 저장 FX가 없어 KRW 환산 불가(비중·계산 제외) |
| `summary.total_value_krw` | **전체 포트폴리오** 총 평가액(`no_fx` 제외 모든 보유) |
| `summary.raw_target_sum` | 사용자가 설정한 목표 비중 원값의 합(정규화하지 않음) |
| `summary.untargeted_weight_sum` | 미설정 종목들의 현재 비중 합 |
| `summary.allocation_sum` | 설정 타겟 + 미설정 현재비중 합. 100%면 포트 전액 배분(`no_fx` 제외) |

---

### `GET /api/portfolio/exposure`

보유 종목의 통화(시장)·섹터·단일종목 3축 노출·집중도를 전체 포트폴리오 KRW 환산 비중으로 계산. 스코프는 보유 종목만(관심종목 제외). 임계 초과 시 경고 플래그(단일종목·섹터)를 반환한다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "holdings": [
    { "ticker": "AAPL", "name": "Apple", "market": "US", "value_krw": 2500000, "weight": 41.7 },
    { "ticker": "035420", "name": "NAVER", "market": "KR", "value_krw": 1500000, "weight": 25.0 }
  ],
  "currency": {
    "US": { "value_krw": 2500000, "weight": 41.7 },
    "KR": { "value_krw": 1500000, "weight": 25.0 }
  },
  "sector": {
    "Technology": { "value_krw": 2500000, "weight": 41.7 },
    "기타": { "value_krw": 1500000, "weight": 25.0 }
  },
  "concentration": {
    "top3_pct": 66.7,
    "top5_pct": 66.7,
    "max_single": { "ticker": "AAPL", "weight": 41.7 }
  },
  "warnings": {
    "single_name": true,
    "sector": true
  },
  "portfolio_beta": 1.15,
  "beta_coverage_pct": 41.7,
  "beta_covered_count": 1,
  "beta_missing": ["035420"],
  "no_fx": {
    "tickers": ["MSFT"],
    "count": 1
  }
}
```

비중 기준은 리밸런싱과 동일한 **전체 포트폴리오 KRW 환산 분모**다(`no_fx` 종목 제외). 섹터를 모르는 종목(리포트 미생성 US·업종 역인덱스 배치 전 KR)은 `기타`로 묶인다.

| 필드 | 설명 |
|------|------|
| `holdings[]` | 종목별 비중 내림차순. `no_fx` 종목은 제외. `name`은 개인 이름이 있으면 그것, 없으면 공용 이름 |
| `currency` | `market`(KR/US) 기준 그룹 합. 정보성 표시 — 경고 없음 |
| `sector` | 섹터별 그룹 합(미상은 `기타`) |
| `concentration.top3_pct` / `top5_pct` | 비중 상위 3/5종목 합(%) |
| `concentration.max_single` | 최대 비중 단일종목(`ticker`, `weight`). 보유 없으면 `null` |
| `warnings.single_name` | 어떤 종목이든 비중 25% 초과 시 `true` |
| `warnings.sector` | 어떤 섹터든 비중 40% 초과 시 `true` |
| `portfolio_beta` | `stock_beta`(사전계산 저장값) 기준 베타 있는 보유의 비중가중평균. 커버 0이면 `null` |
| `beta_coverage_pct` | 베타 커버된 보유 비중 합 / 전체 비중 합(%) |
| `beta_covered_count` | 베타가 있는 보유 종목 수 |
| `beta_missing` | 베타 없는 보유 종목 티커 목록 |
| `no_fx.tickers` / `count` | 저장 FX 없어 KRW 환산 불가한 US 종목 목록/개수(집계에서 제외됨) |

---

### `PUT /api/portfolio/rebalance/targets`

보유 종목별 목표 비중(%)을 배치 저장. 값이 `null`이면 해당 종목의 목표 비중을 삭제(컬럼 NULL). 합은 100이 아니어도 저장 가능(정규화하지 않음). 보유 중이 아닌 티커는 무시된다.

**Auth:** Bearer token 필요

**Request Body** — ticker → 목표 비중(%) 맵. 값 `null`은 타겟 삭제.
```json
{
  "AAPL": 40,
  "005930": 60,
  "035420": null
}
```

**Response `200`**
```json
{
  "updated": 2,
  "targets": {
    "AAPL": 40,
    "005930": 60
  }
}
```

**Error `422`** — 목표 비중 값이 NaN/Infinity인 경우(`null`은 삭제 의미로 허용, 그 외 값은 유한해야 함)

---

### `PATCH /api/portfolio/{ticker}/pin`

추적 종목(보유/관심 무관)의 고정핀 토글. 리포트 목록에서 현재 뷰 안 최상단 정렬용 표시일 뿐, 정렬 자체는 프론트에서 처리한다.

**Auth:** Bearer token 필요

**Request Body**
```json
{ "pinned": true }
```

**Response `200`**
```json
{ "ticker": "AAPL", "pinned": true }
```

**Response `404`** — 해당 유저의 보유/관심 종목이 아님

---

## Watchlist (관심종목)

### `GET /api/watchlist`

관심종목 목록 조회.

**Auth:** Bearer token 필요

**Response `200`**
```json
[
  {
    "ticker": "TSLA",
    "name": "Tesla Inc.",
    "competitors": [],
    "moat": "",
    "growth_plan": ""
  }
]
```

`name`은 개인 이름이 있으면 그것, 없으면 공용 이름. 나머지는 공용 값.

---

### `POST /api/watchlist`

관심종목 추가.

**Auth:** Bearer token 필요

**Request Body**
```json
{
  "ticker": "TSLA",
  "name": "Tesla Inc.",
  "competitors": [],
  "market": "US",
  "exchange": "",
  "security_type": "EQUITY"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `ticker` | string | ✅ | 종목 코드 (strip·자동 대문자 변환, `^[A-Za-z0-9.\-]{1,15}$` 형식 검증 — 공백/잡문자/빈값/과길이 거부) |
| `name` | string | ❌ | 내 종목명 (기본값: `""` — 비우면 공용 이름을 따른다) |
| `competitors` | string[] | ❌ | 경쟁사 티커 목록. 관리자만. 티커 형식인 것만 대문자로 남긴다 |
| `market` | string | ❌ | `US`\|`KR` (기본값: `"US"`, 그 밖의 값은 `422`). 형식만 보고 쓰지 않음 |
| `exchange` | string | ❌ | 처음 등록하는 KR 종목에만 쓰임 `KS`\|`KQ` |
| `security_type` | string | ❌ | 처음 등록하는 종목에만 쓰임 `EQUITY`\|`ETF` |

어느 값이 공용이고 어느 값이 내 것인지는 `POST /api/portfolio`의 「공용 정보와 개인 이름」과 같다.

사업분석 필드(`moat`·`growth_plan` 등)는 받지 않는다(보내면 무시).

**Response `201`**
```json
{
  "ticker": "TSLA",
  "name": "Tesla Inc.",
  "competitors": [],
  "moat": null,
  "growth_plan": null,
  "market": "US",
  "exchange": "",
  "security_type": "EQUITY",
  "report_queued": true
}
```

`name`은 내게 보이는 이름, 나머지 종목 정보는 공용 값. `report_queued`는 `POST /api/portfolio`와 같다.

**Error `400`** — 이미 보유종목 또는 관심종목에 존재

**Error `422`** — `ticker`가 `^[A-Za-z0-9.\-]{1,15}$` 형식이 아닌 경우 (공백/잡문자/빈값/과길이) · `market`이 `US`\|`KR`이 아닌 경우 · KR 상장폐지 종목

---

### `PUT /api/watchlist/{ticker}`

관심종목 정보 수정.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Request Body** — `POST /api/watchlist`와 같은 스키마다. `name`은 고칠 때만 보낸다. `name`·`competitors`·`market`·`exchange`·`security_type`의 처리는 `PUT /api/portfolio/{ticker}`의 표와 같다.

**Response `200`** — `ticker`·`name`·`competitors`·`market`·`exchange`. `name`은 저장 뒤 내게 보이는 이름, 나머지는 저장돼 있는 값

**Error `404`** — watchlist에 없는 ticker

**Error `422`** — `POST /api/watchlist`와 같은 형식 검증

---

### `DELETE /api/watchlist/{ticker}`

관심종목 삭제.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Response `200`**
```json
{ "deleted": "TSLA" }
```

**Error `404`** — watchlist에 없는 ticker

---

### `POST /api/watchlist/{ticker}/promote`

관심종목 → 보유종목으로 승격.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Request Body**
```json
{
  "quantity": 5,
  "avg_cost": 200.0
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `quantity` | float | ✅ | 매입 수량 (0 초과) |
| `avg_cost` | float | ✅ | 평균 매입 단가 (0 초과) |

**Response `200`**
```json
{
  "ticker": "TSLA",
  "name": "Tesla Inc.",
  "competitors": [],
  "moat": "",
  "growth_plan": "",
  "quantity": 5,
  "avg_cost": 200.0
}
```

**Error `404`** — watchlist에 없는 ticker  
**Error `400`** — 이미 보유종목에 존재  
**Error `422`** — `quantity`/`avg_cost`가 0 이하이거나 NaN/Infinity인 경우

---

## Stocks (종목 정보)

### `GET /api/stocks`

보유종목 + 관심종목 전체 목록. `X-API-Key` 호출은 전 사용자 종목을 합산한다.

**Auth:** Bearer token 또는 `X-API-Key` (`get_current_user_or_api_key`)

**Response `200`**
```json
[
  { "ticker": "AAPL", "name": "Apple Inc.", "type": "holding", "market": "US", "enriched_at": "2026-07-20T01:00:00", "analyst_target": false },
  { "ticker": "TSLA", "name": "Tesla Inc.", "type": "watchlist", "market": "US", "enriched_at": null, "analyst_target": false }
]
```

- `name` — 공용 이름. 개인 이름은 `GET /api/portfolio`가 준다

| `type` 값 | 설명 |
|-----------|------|
| `"holding"` | 보유종목 |
| `"watchlist"` | 관심종목 |

---

### `PUT /api/stocks/{ticker}/enrich`

단일 종목의 분석 정보 업데이트. 제공된 필드만 덮어씀.

**Auth:** 어드민 JWT 또는 `X-API-Key`(Cowork) 필요 (`require_admin_or_api_key`) — 일반 사용자 JWT는 403 (task#108)

**Path Parameter:** `ticker` — 종목 코드

**Request Body**
```json
{
  "moat": "브랜드 파워, 네트워크 효과",
  "growth_plan": "AI 서비스 확대",
  "risks": "규제 리스크, 경쟁 심화, 매크로 불확실성",
  "recent_disclosures": "2024-11-01: 4분기 실적 가이던스 상향...",
  "key_resource": {
    "resource": "인력 (Human Capital)",
    "thesis": "우수 인력 확보·유지가 경쟁력의 핵심",
    "metrics": [
      { "label": "직원수", "unit": "명", "series": [{"period": "2025Q1", "value": 1200}] }
    ],
    "drivers": [
      { "title": "스톡옵션·RSU", "description": "핵심인력 리텐션용 주식보상 규모/조건" }
    ],
    "one_liner": "1인당 생산성은 상승세이나 이직률 관리가 관건"
  },
  "competitor_edge": {
    "axis": "원가경쟁력",
    "entries": [
      { "ticker": "MSFT", "edge": "클라우드 인프라 규모의 경제 우위", "position": "동등" }
    ],
    "one_liner": "생태계 락인은 강하나 원가 경쟁력은 대등한 수준"
  },
  "market_outlook": {
    "market_name": "글로벌 AI 서비스 시장",
    "size_current": { "value": 200, "unit": "십억달러", "year": 2025 },
    "size_forecast": { "value": 600, "unit": "십억달러", "year": 2029 },
    "cagr_pct": 31.5,
    "sources": ["Gartner (2026-01)"],
    "one_liner": "AI 서비스 시장은 연 31%대 고성장 국면"
  },
  "competitors": ["MSFT", "GOOGL"]
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `moat` | string | ❌ | 경제적 해자 |
| `growth_plan` | string | ❌ | 성장 계획 |
| `risks` | string | ❌ | 리스크 요인 |
| `recent_disclosures` | string | ❌ | 최근 공시/뉴스 요약 |
| `key_resource` | object | ❌ | 업종별 핵심 자원(인력/생산능력/파이프라인 등) + 분기별 지표 추이 + 유지 동력. 저장 후 리포트 사업분석 탭 "핵심 자원" 섹션에 표시 |
| `key_resource.resource` | string | ❌ | 핵심자원 라벨 (예: `"인력 (Human Capital)"`) |
| `key_resource.thesis` | string | ❌ | 왜 이 자원이 경쟁력인지 한줄 논지 |
| `key_resource.metrics` | `{label, unit, series}[]` | ❌ | 분기별 지표 목록. `series`는 `{period, value}[]`, `period` 형식 `YYYYQn`(예: `"2025Q1"`) |
| `key_resource.drivers` | `{title, description}[]` | ❌ | 자원 유지 동력(리텐션 인센티브) 목록 |
| `key_resource.one_liner` | string | ❌ | 한 줄 종합 요약 |
| `competitor_edge` | object | ❌ | 경쟁사 대비 사업 경쟁력의 상대 위치(업종별 비교축 기준). 저장 후 리포트 사업분석 탭 "경쟁사 기술·경쟁력 비교" 섹션에 표시. **Peer 할인/할증**(밸류에이션 멀티플 기반 자동 계산 상대위치)**과는 별개** |
| `competitor_edge.axis` | string | ❌ | 업종에 맞는 비교축 라벨 (예: `"원가경쟁력"`) |
| `competitor_edge.one_liner` | string | ❌ | 한 줄 종합 요약 |
| `competitor_edge.entries` | `{ticker, name, edge, position}[]` | ❌ | 경쟁사별 비교 목록. `ticker`로 `competitors_data`와 조인 |
| `market_outlook` | object | ❌ | 회사가 속한 전방시장의 규모·성장 전망. 저장 후 리포트 사업분석 탭 "시장 전망" 섹션에 표시. `growth_plan`(회사 전략)**과는 별개** |
| `market_outlook.market_name` | string | ❌ | 시장 정의 (예: `"글로벌 HBM 시장"`) |
| `market_outlook.size_current` | `{value, unit, year}` | ❌ | 현재 시장 규모 |
| `market_outlook.size_forecast` | `{value, unit, year}` | ❌ | 전망 시장 규모 |
| `market_outlook.cagr_pct` | number | ❌ | 연평균 성장률(%) |
| `market_outlook.company_share_pct` | number | ❌ | 회사의 해당 시장 점유율(%) |
| `market_outlook.position` | string | ❌ | 시장 내 위치 (예: `"1위"`) |
| `market_outlook.sources` | string[] | ❌(지침상 필수) | 근거 출처 목록. **출처 없는 값은 저장하지 말 것** — 단 이것은 **기입 지침이고 스키마는 강제하지 않는다**(`sources` 없는 판도 `200`이며 라이브에 1건 실재한다). 강제하면 출처를 문장에 녹여 쓴 기존 발행이 통째로 막히기 때문 |
| `market_outlook.one_liner` | string | ❌ | 한 줄 종합 요약 |
| `market_outlook.segments` | `{name,period,revenue_share_pct,...}[]` | ❌ | 부문별 매출 비중·시장 규모·자사 점유율 분해("사업부문 시장 분석"). 필드 상세·기입 지침은 `CLAUDE_COWORK_API.md` 참조. **`GET /api/report/{ticker}/backlog`의 `segments`(수주잔고 「사업부문 분해」, `{sector,entity,amount}[]`)와는 별개 개념** |
| `competitors` | string[] | ❌ | 경쟁사 티커 목록 |

> 최소 1개 이상의 필드를 포함해야 함.

> **`market_outlook`만 스키마 검증을 탄다(task#332).** 다른 enrich 필드(`moat`·`key_resource`·`competitor_edge`·`insights` 등)는 여전히 자유형(문자열도 객체도 저장됨)이지만, `market_outlook`은 **구조 객체만** 받는다 — 문자열·숫자·배열은 `422`다. 예전엔 산문 문자열도 저장됐고 그러면 리포트 사업분석 탭의 "시장 전망" 섹션이 **크래시도 경고도 없이 통째로 사라졌다**(피드백이 없어 같은 실수가 반복됐다).

**Response `200`**
```json
{
  "ticker": "AAPL",
  "updated": ["moat", "growth_plan", "recent_disclosures"]
}
```

**Error `400`** — 업데이트할 필드 없음  
**Error `404`** — 보유종목 또는 관심종목에 없는 ticker

**Error `422`** — `market_outlook`이 스키마를 위반(다른 enrich 필드는 검증 대상이 아니다). 표준 pydantic 봉투 `{"detail": [{...}]}`(배열)이고 `loc`이 어느 필드인지 말한다. **422는 아무것도 저장하지 않는다** — 같은 요청의 다른 필드까지 버려지므로 `detail`을 읽고 고쳐 재시도할 것.

| 사유 | 설명 |
|------|------|
| `market_outlook`이 객체가 아님 | 문자열(산문)·숫자·불리언·배열 전부 `422`. 문장은 `one_liner`에 쓴다 |
| 화면이 읽는 필드가 0개 | `market_name` · `size_current.value` · `size_forecast.value` · `cagr_pct` · `company_share_pct` · `one_liner` · `segments`(비어있지 않은 배열) 중 **최소 하나**가 필요하다. `{}`·`{"position": ...}`만·`{"sources": [...]}`만·정본에 없는 키(`text` 등)에 산문만 담은 판은 프론트가 섹션째 생략하므로 거부한다 |
| `segments[].name`·`period` 결측/공백 | 둘은 필수. `period`는 `financials_annual`의 `period`와 문자열이 일치해야 부문 매출 금액이 환산된다 |
| `segments[].name` 중복 | 같은 이름의 행이 두 번 그려져 독자가 서로 다른 둘로 읽는다 |
| `segments[]`의 별칭 오타 키 | `revenue_pct`·`market_share_pct`·`change_pct`·`revenue_pct_change`·`revenue_share_change_pp`·`revenue_share_change_pct`는 화면이 읽지 않으므로 거부하고, 메시지에 **정본 필드명**을 실어 준다(비중 증감은 `prev_period`+`prev_revenue_share_pct`로 실으면 화면이 계산한다). **그 밖의 미지 키는 거부하지 않고 그대로 보존한다** |
| 범위 이탈 | 비중·점유율(`company_share_pct`·`revenue_share_pct`·`prev_revenue_share_pct`·`share_pct`·`share_pct_forecast`) `0~100` 밖 · `cagr_pct`(`market.cagr_pct` 포함) `-100~1000` 밖 · 규모(`size_current.value`·`size_forecast.value`·`market.size`·`market.size_forecast`) 음수 · 연도 `1900~2200` 밖 |
| `NaN`/`Infinity` | 모든 숫자 필드가 `allow_inf_nan=False`. raw JSON의 `NaN`·`Infinity` 토큰은 여기서 걸린다(안 걸리면 응답 직렬화에서 `500`이 된다) |
| `size_forecast.year` < `size_current.year` | 전망 연도가 현재보다 앞서면 "현재→예상" 대조와 CAGR이 무의미하다 |

> **강제하지 *않는* 것**(기입 지침이지 스키마가 아니다) — `sources` 존재 · 부문 5개 상한 · `Σ revenue_share_pct ≤ 100`(프론트가 금액만 생략하고 graceful 처리) · `size_current`/`size_forecast`의 `unit` 동일성(라이브에 표기가 미세하게 다른 판이 5건 있다). 이 항목들을 강제하면 **기존에 성공하던 발행이 막힌다**.

---

### `POST /api/stocks/{ticker}/enrich/request`

**온디맨드 갱신** 요청 (ADR `260916-132605` 결정 2) — 사용자가 리포트 상세를 열 때 프론트가 부른다. 서버는 그 종목의 사업분석이 **묵어 있을 때만**(`tickers.enriched_at`이 null 또는 7일 초과) 루틴에 `fire(tickers=[ticker], model="opus", chunk=1)`를 쏜다. 야간 갱신 회차(`cowork_enrich_nightly`)의 정의역인 갱신 대상 집합(보유 ∪ 30일 열람) 밖의 종목이 콜드스타트에 갇히지 않게 하는 경로다 — 이 호출로 `report_view_open` 열람 이벤트가 남으므로 그 종목은 다음 날부터 야간 집합에 들어온다.

**Auth:** Bearer token 필요 (`get_current_user` — 로그인 사용자 전원). 비용 상한은 7일 게이트(종목당 최대 주 1회)와 정의역(추적 종목)이 묶는다.

**Path Parameter:** `ticker` — 종목 코드 (대소문자 무관)

**Request Body:** 없음

**Response `200`** — 항상 두 키
```json
{ "fired": true, "reason": "stale" }
```

| `fired` | `reason` | 뜻 |
|---|---|---|
| `true` | `stale` | `enriched_at` null 또는 7일 초과 → 루틴에 갱신 요청을 보냈다. 실제 갱신은 수 분 뒤 비동기로 일어나며 완료는 `GET /api/report/{ticker}/{date}`의 `enriched_at` 변화로 관측한다 |
| `false` | `fresh` | 7일 이내에 갱신됨 — 보내지 않았다 |
| `false` | `in_flight` | 같은 종목의 요청이 진행 중(15분 TTL, 프로세스 인메모리) — 보내지 않았다 |
| `false` | `unconfigured` | `COWORK_ROUTINE_FIRE_*` 미설정(휴면) |
| `false` | `fire_failed` | 리스너 POST 실패 — in-flight를 남기지 않으므로 재시도 가능 |

**Error `401`** — 토큰 없음
**Error `404`** — `tickers`에 없는 종목

> 왜 `GET /api/report/{ticker}/{date}` 안에서 몰래 쏘지 않는가 — 읽기 경로에 쓰기 부작용을 숨기지 않기 위해 별도 POST로 분리했다(ADR `260916-132605` 「대안과 버린 이유」).

---

### `PUT /api/stocks/enrich/batch`

여러 종목 분석 정보 일괄 업데이트.

> ⚠️ **주의:** 이 엔드포인트는 `PUT /api/stocks/{ticker}/enrich`보다 먼저 라우팅됩니다. `{ticker}` 자리에 `enrich`를 사용하지 마세요.

**Auth:** 어드민 JWT 또는 `X-API-Key`(Cowork) 필요 (`require_admin_or_api_key`) — 일반 사용자 JWT는 403 (task#108)

**Request Body**
```json
[
  {
    "ticker": "AAPL",
    "moat": "생태계 락인",
    "growth_plan": "서비스 매출 확대",
    "risks": "규제 리스크, 중국 매출 의존도",
    "recent_disclosures": "4분기 실적 발표",
    "competitors": ["MSFT"]
  },
  {
    "ticker": "TSLA",
    "moat": "전기차 선도 브랜드",
    "growth_plan": "에너지 사업 확대",
    "risks": "경쟁 심화, 수요 둔화"
  }
]
```

각 항목은 `ticker` (필수) + `PUT /api/stocks/{ticker}/enrich` Request Body와 동일한 선택 필드.

**Response `200`**
```json
{
  "updated": ["AAPL", "TSLA"],
  "not_found": ["NVDA"]
}
```

**Error `400`** — 배열이 비어 있음

**Error `422`** — 단건 enrich와 **같은 스키마·같은 사유**(위 표 참조). `loc`의 첫 원소가 문제 항목의 **배열 인덱스**다.

> ⚠️ **한 항목의 위반이 요청 전체를 되돌린다** — 본문 검증은 핸들러 진입 *전*이므로 `422`면 `enrich_stock` 호출이 **0회**이고, 같은 배열에 실린 **정상 종목의 필드까지 저장되지 않는다**. 소비자는 `detail`의 인덱스로 문제 항목만 고치거나, 그 항목의 문제 필드를 빼거나, 종목별 단건 `PUT /api/stocks/{ticker}/enrich`로 **분할**해 실패를 한 종목에 국한시킬 것(루틴 지시는 `scripts/cowork-routine-prompt.md`에 있다).

---

### `GET /api/stocks/search`

종목 검색 (한글 → Naver, 영문 → yfinance).

**Auth:** Bearer token 필요

**Query Parameters**

| 파라미터 | 타입 | 필수 | 설명 |
|---------|------|------|------|
| `q` | string | ✅ | 검색어 (최소 1자) |
| `market` | string | ❌ | `"KR"` \| `"US"` \| `"ALL"` (기본값: `"ALL"`) |

**Response `200`**
```json
[
  {
    "ticker": "005930",
    "name": "삼성전자",
    "market": "KR",
    "exchange": "KS",
    "exchange_display": "KSE"
  },
  {
    "ticker": "AAPL",
    "name": "Apple Inc.",
    "market": "US",
    "exchange": "",
    "exchange_display": "NasdaqGS"
  }
]
```

---

### `GET /api/stocks/compare`

보유+관심 종목 2~4개의 밸류에이션·재무·기술 지표를 최신 스냅샷에서 나란히 비교. 신규 수집 없음(박제 read-only) — 요청경로 라이브 fetch 0.

**Auth:** Bearer token 필요

**Query Parameters**

| 파라미터 | 타입 | 필수 | 설명 |
|---------|------|------|------|
| `tickers` | string | ✅ | 콤마구분 티커 목록, 최대 4개(초과 시 `400`) |

**Response `200`**
```json
{
  "tickers": [
    {"ticker": "AAPL", "name": "Apple Inc.", "available": true},
    {"ticker": "FAKE", "name": "FAKE", "available": false}
  ],
  "metrics": [
    {
      "key": "per", "group": "valuation", "direction": "lower",
      "values": {"AAPL": 28.5, "FAKE": null},
      "best": ["AAPL"]
    },
    {
      "key": "rsi", "group": "technical", "direction": null,
      "values": {"AAPL": 55.2, "FAKE": null},
      "best": []
    }
  ]
}
```
- `metrics[].key`: `per`·`pbr`·`psr`·`ev_ebitda`·`target_mean`·`upside`(밸류에이션) / `roe`·`operating_margin`·`debt_ratio`·`fcf`(재무) / `rsi`·`week52_position`·`hv`·`beta`(기술).
- `metrics[].direction`: `"lower"`(낮을수록 좋음) / `"higher"`(높을수록 좋음) / `null`(방향 애매 — RSI·베타·52주 위치·목표가는 하이라이트 대상 아님, `best`는 항상 `[]`).
- `metrics[].best`: 결측/비유한 제외 후 방향상 최적값의 ticker 목록(동률은 공동 best). 전부 결측이면 `[]`.
- 스냅샷 없는 ticker는 `available: false` + 모든 지표 `null`(비교 불가 graceful, 예외 없음).
- 목표가(`target_mean`)·상승여력(`upside`)은 `daily_consensus_mart` as-of 정본을 사용(ADR-0008, 스냅샷 동결값 아님).
- 베타(`beta`)는 `stock_beta` 저장값(배치 산출, 요청경로 라이브 계산 없음).

---

### `GET /api/stocks/dashboard`

보유종목 대시보드 카드 목록 (현재가, 수익률, RSI, 컨센서스, 배당) + 포트폴리오 총계. TTL 300s 캐시.

**Auth:** Bearer token 필요

**Response `200`** — `{ "holdings": [...], "totals": {...} | null }`
```json
{
  "holdings": [
    {
      "ticker": "AAPL",
      "name": "Apple Inc.",
      "market": "US",
      "exchange": "",
      "avg_cost": 150.0,
      "quantity": 10,
      "target_price": 220.0,
      "stop_price": 140.0,
      "current_price": 175.5,
      "daily_change_pct": 1.2,
      "weekly_change_pct": 3.4,
      "monthly_change_pct": 8.1,
      "rsi": 62.3,
      "poc": 168.0,
      "vah": 180.0,
      "val": 160.0,
      "hvn": [],
      "target_mean": 210.0,
      "buy": 15,
      "hold": 8,
      "sell": 2,
      "snapshot_date": "2026-05-20",
      "sector": "Technology",
      "annual_dividend_per_share": 1.0,
      "dividend_yield": 0.57,
      "yield_on_cost": 0.67,
      "expected_annual_income": 10.0,
      "supply": null,
      "insider": null
    }
  ],
  "totals": {
    "total_expected_annual_income_krw": 13800.0,
    "total_market_value_krw": 2420900.0,
    "avg_dividend_yield": 0.57
  }
}
```

| 필드 (사용자 목표가/손절가) | 타입 | 설명 |
|------|------|------|
| `target_price` | float \| null | 사용자 설정 목표가(익절, 종목 통화). 미설정은 `null`. 거리%는 프론트가 `current_price`와 계산해 "목표가까지 +X%"로 표시 — 애널리스트 `target_mean`(컨센서스)과 별개 축 |
| `stop_price` | float \| null | 사용자 설정 손절가(종목 통화). 미설정은 `null` |

| 필드 (per-holding 배당) | 타입 | 설명 |
|------|------|------|
| `annual_dividend_per_share` | float \| null | 연 주당배당(통화는 종목 통화: US=USD/KR=KRW). 저장된 배당값만 읽음(라이브 호출 0), 무배당/미수집은 `null` |
| `dividend_yield` | float \| null | 배당수익률(%) |
| `yield_on_cost` | float \| null | 매수가 대비 수익률(%) = `annual_dividend_per_share / avg_cost × 100`. `avg_cost` 없으면 `null` |
| `expected_annual_income` | float \| null | 연 예상배당 = `annual_dividend_per_share × quantity`(종목 통화). `quantity` 없으면 `null` |

| 필드 (수급 스코어) | 타입 | 설명 |
|------|------|------|
| `supply` | object \| null | 수급 종합 스코어(ADR-0014). **KR 종목만** 저장값(`stock_supply_score`)을 투영, US·미산출은 `null`. 저장값만 읽음(라이브 호출 0). 형태: `{ "band": ..., "flags": [...], "as_of": {...} }` |
| `supply.band` | string | 밴드 enum 3종: `"favorable"` \| `"neutral"` \| `"caution"` |
| `supply.flags` | string[] | 근거 플래그(한국어 문자열 리스트, 예: `"공매도 비중 급증"`, `"외인/기관 동반 순매도"`, `"외인/기관 데이터 부족"`). 켜진 신호 없으면 `[]` |
| `supply.as_of` | object | 입력 데이터 기준일 `{ "short_sell": "YYYY-MM-DD" \| null, "investor": "YYYY-MM-DD" \| null }`. 결측 소스는 `null` |

> **band enum ↔ 표시 매핑** (프론트 표시용): `favorable` = 우호, `neutral` = 중립, `caution` = 경계. 저장값은 locale-독립 영문 enum이고, 한국어 표시는 소비처(프론트)가 매핑한다.

| 필드 (내부자 신호) | 타입 | 설명 |
|------|------|------|
| `insider` | object \| null | 내부자·5%지분 순매수 신호. **KR 종목만** 저장값(`stock_insider_trades`)을 윈도(기본 90일) 집계, US·미매핑은 `null`. 저장값만 읽음(라이브 DART 0). 형태: `{ "direction": ..., "net_shares": ..., "count": ..., "window_days": ... }` |
| `insider.direction` | string | 방향 enum 3종: `"buy"`(net>0) \| `"sell"`(net<0) \| `"neutral"`(net==0 또는 데이터 없음) |
| `insider.net_shares` | int | 윈도 내 `shares_change` 합(부호 보존). 순매수면 양수, 순매도면 음수 |
| `insider.count` | int | 윈도 내 집계된 보고 행 수 |
| `insider.window_days` | int | 집계 윈도(달력일, 기본 90) |

| 필드 (`totals`) | 타입 | 설명 |
|------|------|------|
| `total_expected_annual_income_krw` | float | 연 예상배당 합계(KRW 환산: US$×usdkrw, KR원×1) |
| `total_market_value_krw` | float | 평가금액 합계(KRW 환산) |
| `avg_dividend_yield` | float \| null | 포트 평균 배당수익률(%) = 총배당/총평가. 평가금액 0이면 `null` |

> `totals`의 KRW 환산은 저장된 FX(`market_cache` `fx`의 `usdkrw`)만 사용한다. US 종목에 환율이 없으면 그 종목은 총계에서 제외(달러를 원으로 오합산 방지). 보유종목이 없으면 `{ "holdings": [], "totals": null }` 반환.

---

### `DELETE /api/stocks/dashboard/cache`

호출자 자신의 대시보드 인메모리 캐시를 초기화(user_id 스코프 — 전역이 아니다).

**Auth:** Bearer token 필요 (`get_current_user`, task#108)

**Response `200`**
```json
{ "cleared": true }
```

---

### `GET /api/stocks/{ticker}/supply-score`

종목 수급 종합 스코어(ADR-0014) 저장값(`stock_supply_score`) 조회. 저장값만 읽음(라이브 호출 0). 미산출(US·결측 포함)이면 `null`.

**Auth:** Bearer token 필요

**Response `200`** — 산출값이 있으면 객체, 없으면 `null`
```json
{
  "band": "neutral",
  "flags": ["공매도 비중 급증", "외인/기관 데이터 부족"],
  "as_of": { "short_sell": "2026-06-16", "investor": null }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `band` | string | 밴드 enum 3종: `"favorable"`(우호) \| `"neutral"`(중립) \| `"caution"`(경계) |
| `flags` | string[] | 근거 플래그(한국어 문자열 리스트). 켜진 신호 없으면 `[]` |
| `as_of` | object | 입력 데이터 기준일 `{ "short_sell": "YYYY-MM-DD" \| null, "investor": "YYYY-MM-DD" \| null }` |

> 대시보드 응답의 `supply` 필드와 동일 형태·동일 저장원. 밴드 enum ↔ 표시 매핑은 `GET /api/stocks/dashboard` 절 참고.

---

### `POST /api/stocks/dividends/refresh`

보유·관심 종목의 배당(연 주당배당·배당수익률)을 시장별 소스에서 전 종목 재수집해 `stock_dividends`에 저장. US=yfinance, KR=DART alotMatter. 백그라운드 실행(`dividend_fetch` 배치 manual lane). **admin 전용.**

**Auth:** Bearer token + admin

**Response `202`**
```json
{ "message": "배당 전 종목 수집 시작" }
```

> `dividend_fetch` 자동 배치(`GET /api/batches`)와 동일 수집 로직. 무배당/결측 종목은 저장하지 않음(빈 박제 방지).

---

### `POST /api/stocks/beta/refresh`

보유·관심 종목의 베타(시장 민감도)를 시장별 소스에서 전 종목 재수집해 `stock_beta`에 저장. US=yfinance(`beta`, 없으면 `beta3Year` 폴백)·KR=`calc_beta` vs `^KS11`. 백그라운드 실행(`beta_fetch` 배치 manual lane). **admin 전용.**

**Auth:** Bearer token + admin

**Response `202`**
```json
{ "message": "베타 전 종목 수집 시작" }
```

> `beta_fetch` 자동 배치(`GET /api/batches`)와 동일 수집 로직. 결측 종목은 저장하지 않음(빈 박제 방지). 포트폴리오 노출 탭의 베타가중 노출은 이 저장값만 읽는다(요청경로 라이브 계산 없음).

---

### `POST /api/stocks/supply-score/refresh`

보유·관심 KR 종목 수급 종합 스코어(ADR-0014)를 저장된 공매도(`market_short_sell`)+외인/기관(`market_investor_trend`) 시계열에서 전 종목 재산출해 `stock_supply_score`에 저장. 백그라운드 실행(`supply_score_fetch` 배치 manual lane). **admin 전용.**

**Auth:** Bearer token + admin

**Response `202`**
```json
{ "message": "수급 종합 스코어 전 종목 산출 시작" }
```

> `supply_score_fetch` 자동 배치(`GET /api/batches`)와 동일 산출 로직. 양쪽 시계열이 모두 결측인 종목은 저장하지 않음(직전 양호값 유지, 빈 박제 방지).

---

### `POST /api/stocks/names/backfill`

종목명이 비었거나 종목번호(티커)로 박힌 종목을 quote 실명으로 일괄 교정 (KR=키움 stk_nm/Naver, US=yfinance shortName). `tickers.name`과 기존 스냅샷의 박제 name을 동기 갱신. **admin 전용.**

**Auth:** Bearer token + admin

**Response `202`**
```json
{ "ok": true, "candidates": 12, "updated": 9, "skipped": ["CFRHF", "HKHHF"], "reconciled": 2 }
```

- `candidates` 교정 대상 수(name=''이거나 name=ticker) · `updated` 실제 실명으로 갱신된 수 · `skipped` 실명을 못 찾아 건너뛴 티커 목록(quote 일시실패 가능 — 결과가 예상보다 작으면 재실행 권장; 서버에 진단 로그도 남김) · `reconciled` 스냅샷 name 동기화 수.

---

### `GET /api/stocks/{ticker}/short-sell`

종목 공매도 추이 시계열 (KR 전용, 키움 ka10014 → `market_short_sell`). `base_date` 오름차순. 데이터 없으면 `items` 빈 배열.

**Auth:** Bearer token 필요

**Query**: `days` (기본 252, 1~1000)

**Response `200`**
```json
{
  "ticker": "005930",
  "items": [
    {
      "base_date": "2026-06-12",
      "short_volume": 1067591,
      "short_value": 351129846000,
      "short_ratio": 3.44,
      "short_balance": 19509651,
      "close_price": 322500
    }
  ]
}
```

- `short_volume` 공매도 거래량(주) · `short_value` 공매도 거래대금(원) · `short_ratio` 공매도 비중(%, **nullable**) · `short_balance` 공매도 잔량(주, 미상환) · `close_price` 종가(원, **nullable**).
- ⚠️ `short_ratio`·`close_price`는 **`null`일 수 있다** — 소스 파싱 실패·필드 부재·리터럴 `0`을 0으로 접지 않고 결측으로 둔다(`wrong < missing`: 0원 종가는 실패를 유효 시세로 위장한다). 수량·금액 필드(`short_volume`·`short_value`·`short_balance`)는 0 폴백을 유지한다(거래량 0은 「공매도 없음」이라는 유효값). 같은 `close_price` 규약이 `GET /api/stocks/{ticker}/investor-trend`·`GET /api/investor/screening`에도 적용된다. 예시 응답의 숫자는 정상 케이스이며 nullable을 부정하지 않는다.

---

### `POST /api/short-sell/refresh`

공매도 추이 배치(`short_sell_fetch`) 수동 실행. **admin 전용.** 보유/관심 KR 종목의 공매도 시계열을 키움에서 갱신.

**Auth:** Bearer token + admin

**Response `202`**
```json
{ "ok": true }
```


### `GET /api/stocks/{ticker}/investor-trend`

KR 종목의 일자별 투자자별 수급 추이(외국인/기관/개인 순매수, 외국인 보유비율, 종가) 시계열을 조회. `investor_service.read_series` 저장값을 반환한다.

**Auth:** Bearer token 필요

**Request** — query parameters

| 파라미터 | 타입 | 기본값 | 설명 |
|----------|------|--------|------|
| `days` | int | 252 | 조회 일수 (1~1000) |

**Response `200`**
```json
{
  "ticker": "005930",
  "items": [
    {
      "base_date": "2026-06-20",
      "foreign_net": 123456,
      "organ_net": -45678,
      "individual_net": -77778,
      "foreign_hold_ratio": 52.34,
      "close_price": 71200
    }
  ]
}
```

- `foreign_net`·`organ_net`·`individual_net` 순매수(주). **실패·센티널은 0** — 순매수 0은 「순매수 없음」이라는 유효값이다.
- `foreign_hold_ratio`(%, **nullable**) · `close_price` 종가(원, **nullable**). ⚠️ `close_price`는 파싱 실패·필드 부재·리터럴 `0`에서 **`null`**이다(`wrong < missing`: 0원 종가는 실패를 유효 시세로 위장한다). 키움(ka10059)·Naver 두 소스 경로가 같은 규약을 지키므로 소스에 따라 0/`null`이 섞이지 않는다. 예시의 숫자는 정상 케이스이며 nullable을 부정하지 않는다.

### `GET /api/stocks/{ticker}/news`

종목 최근 뉴스(최대 10건, 링크 기준 중복제거·published_at 최신순)를 on-demand 조회. 리포트가 없는 랭킹 종목 등에서 쓰며 `scraper.get_news`를 재사용한다(KR=Naver, US=yfinance). 공개 read.

**Auth:** Bearer token 필요

**Request** — query parameters

| 파라미터 | 타입 | 기본값 | 설명 |
|----------|------|--------|------|
| `market` | string | `US` | `KR` 또는 `US` (그 외 값은 400) |

**Response `200`**
```json
{
  "news": [
    {
      "title": "종목 관련 기사 제목",
      "link": "https://...",
      "publisher": "매체명",
      "published_at": "2026-06-20 09:22"
    }
  ]
}
```

**Error `400`** — market이 KR/US가 아님

---

## Report (리포트)

### `GET /api/report/progress`

**호출자 자신의** 리포트 생성 진행 상황 조회. 생성 중일 때 폴링용으로 사용.

진행상태는 **호출자별로 분리**돼 있다 — 다른 사용자의 생성은 여기 나타나지 않으며,
한 번도 생성한 적 없는 호출자는 초기 상태(`running:false · done:0 · total:0`)를 받는다.
API 키 레인은 `_API_KEY_USER_ID` 하나를 공유하므로 그 레인 안에서는 단일 진행상태다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "running": true,
  "done": 2,
  "total": 5,
  "current": "AAPL",
  "failed": [{ "ticker": "TSLA", "error": "quote fetch failed" }]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `running` | boolean | 생성 진행 중 여부 |
| `done` | integer | **처리 시도**가 끝난 종목 수 (실패 포함 — 저장 성공 수가 아니다) |
| `total` | integer | 전체 대상 종목 수 |
| `current` | string | 현재 처리 중인 ticker (완료 시 `""`) |
| `failed` | array | 실패 종목 `{ticker, error}` 목록 (없으면 `[]`) |

> 완료 판정은 `running === false && total > 0 && done >= total`. `done`이 시도 총계이므로
> 성공 수는 `done - failed.length`로 계산할 것.

---

### `GET /api/report/backfill/progress`

리포트 백필 진행 상황 조회. **이 진행상태는 프로세스 전역 단일 트래커**다 — 형제
`GET /api/report/progress`(호출자별로 분리)와 달리, 백필은 admin 전용 단일 작업이라
누가 조회해도 같은 상태를 본다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "running": true,
  "done": 10,
  "total": 60,
  "current": "AAPL (2026-03-15)",
  "created": 137,
  "failed": []
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `running` | boolean | 백필 진행 중 여부 |
| `done` | integer | **처리 시도**가 끝난 종목 수 (실패 포함 — 저장 성공 수가 아니다) |
| `total` | integer | 전체 대상 종목 수 |
| `current` | string | 현재 처리 중인 `ticker` (완료 시 `""`) |
| `created` | integer | 누적 **생성된 스냅샷 수**(종목 수가 아니다 — 종목당 여러 날짜가 생성된다) |
| `failed` | array | 진행상태 트래커 공용 필드. **이 엔드포인트에서는 항상 `[]`** — 백필 루프는 종목별 실패를 서버 로그(`[Backfill] Failed for …`)에만 남기고 이 목록을 채우지 않는다. 실패 종목을 여기서 읽으려 하지 말 것 |

---

### `POST /api/report/backfill`

과거 `days`일치 리포트 일괄 생성 (비동기, admin 전용).

**Auth:** admin role 필요

**Query Parameters**

| 파라미터 | 타입 | 필수 | 설명 |
|---------|------|------|------|
| `days` | integer | ❌ | 백필 일수 (기본값: `60`) |

**Response `202`**
```json
{ "message": "Backfill started for 60 days" }
```

---

### `POST /api/report/generate`

전체 포트폴리오 + 관심종목 리포트 생성 (비동기, admin 전용).

**Auth:** admin role 필요

**Response `202`**
```json
{ "message": "Generating reports for 5 stock(s)" }
```

**Error `400`** — 포트폴리오와 관심종목 모두 비어있을 때

**Error `409`** — `{"detail": "리포트 생성이 이미 진행 중입니다"}`. 진행상태 트래커는
**호출자(user_id)당 하나**이므로, 같은 호출자의 생성이 진행 중이면 `/generate`와
`/generate/{ticker}`가 **서로를 거부한다**(전체 생성 직후 개별 재생성도 여기 걸린다).
거부는 진행 중인 생성에 **아무 영향을 주지 않는다** — 진행률은 `GET /api/report/progress`로
계속 확인 가능하고, 완료를 기다린 뒤 재요청하면 된다. 클라이언트는 이 응답을 「생성 실패」로
표시하지 말 것(실제로는 앞선 생성이 정상 진행 중이다). 응답 flush 실패로 백그라운드가
아예 시작되지 않은 경우엔 **무활동 15분** 뒤 자동 회수되어 재요청이 가능해진다.

---

### `POST /api/report/generate/{ticker}`

특정 종목 리포트 생성 (비동기).

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Response `202`**
```json
{ "message": "Generating report for AAPL" }
```

**Error `404`** — 포트폴리오 또는 관심종목에 없는 ticker

**Error `409`** — `{"detail": "리포트 생성이 이미 진행 중입니다"}`. 조건·의미는
`POST /api/report/generate`의 409와 같다(트래커가 호출자당 하나라 두 엔드포인트가 공유).

---

### `GET /api/report/list`

보유·관심 종목의 리포트 목록 조회. 리포트가 아직 없는 종목도 들어 있다.

**Auth:** Bearer token 또는 `X-API-Key` (`get_current_user_or_api_key`)

**Query Parameter:** `scope` — `mine`(기본, 내 종목) \| `all`(전 사용자 종목, admin만 · 아니면 `403`). `X-API-Key` 호출은 늘 전 사용자 종목

**Response `200`**
```json
{
  "stocks": {
    "AAPL": {
      "name": "애플",
      "dates": ["2024-11-15", "2024-11-01"],
      "category": "holdings",
      "summary": {
        "name": "애플",
        "market": "US",
        "price": 175.5,
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "drop_from_high_20d": -3.2,
        "target_mean": 210.0,
        "target_high": 240.0,
        "target_low": 180.0,
        "buy": 15,
        "hold": 8,
        "sell": 2,
        "per": 28.4,
        "forward_per": 26.1,
        "pbr": 40.2,
        "finviz_recom": 1.9,
        "daily_rsi": { "rsi": 58.3, "target_30": 160.0, "target_70": 190.0 },
        "weekly_rsi": { "rsi": 62.1 },
        "monthly_rsi": null,
        "volume_profile": { "poc": 170.0 }
      },
      "market": "US",
      "exchange": "",
      "is_etf": false,
      "pinned": false
    },
    "TSLA": {
      "name": "Tesla, Inc.",
      "dates": [],
      "category": "watchlist",
      "summary": null,
      "market": "US",
      "exchange": "",
      "is_etf": false,
      "pinned": false
    }
  },
  "last_scheduled_date": { "KR": "2026-06-12", "US": "2026-06-15" }
}
```

| `category` 값 | 설명 |
|---------------|------|
| `"holdings"` | 보유종목 |
| `"watchlist"` | 관심종목 |

- `name` — 종목명(없으면 ticker 값). 리포트가 없어도 온다. 내 목록(`scope=mine`, 기본)에서는 개인 이름이 있으면 그것. `scope=all`과 `X-API-Key` 호출은 공용 이름
- `summary.name` — 최신 리포트의 이름. 내 목록에서는 개인 이름이 있으면 그것. `scope=all`과 `X-API-Key` 호출은 공용 이름
- `summary` — 리포트가 없으면 `null`(`dates`는 `[]`)
- `pinned` — 호출자가 고정한 종목인지. `X-API-Key` 호출은 늘 `false`
- `is_mine` — `scope=all`에만 있다. 호출자의 보유·관심에 있는 종목인지
- `is_etf` — ETF 여부(`tickers.is_etf` 기준). ETF는 애널리스트 의견이 없어 관심(watchlist) "⚠ 경고" 서브탭/카운트에서 제외된다.

응답에는 종목 맵과 함께 `last_scheduled_date`가 포함된다. 일일 리포트 배치가 시장별(`daily_report_kr`/`daily_report_us`)로 분리되어 시장마다 기대 리포트 날짜가 다르므로, 값은 시장별 기대날짜 **객체**다.

```json
{ "last_scheduled_date": { "KR": "2026-06-12", "US": "2026-06-15" } }
```

> `last_scheduled_date`는 과거에 단일 문자열(`"2026-05-20"`)이었으나 시장별 객체 `{ "KR": ..., "US": ... }`로 형태가 변경되었다(외부 소비자 파싱 영향).

---

### `GET /api/report/{ticker}/history`

종목의 가격·애널리스트 데이터 히스토리 조회. 차트 표시용.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Response `200`**
```json
[
  {
    "date": "2026-05-20",
    "price": 175.5,
    "target_mean": 210.0,
    "target_high": 240.0,
    "target_low": 180.0,
    "buy": 15,
    "hold": 8,
    "sell": 2,
    "rsi_daily": 62.3,
    "rsi_weekly": 58.1,
    "rsi_monthly": 55.0
  }
]
```

---

### `GET /api/report/{ticker}/moves`

최근 30일 동안 크게 움직인 날과 그 무렵 소식, 그 기간의 종가. 히스토리 탭용. 붙는 뉴스·공시는 **움직인 원인이 아니라 그 무렵 소식**이다(직전 거래일부터 그날까지 나온 것).

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Response `200`**
```json
{
  "threshold_pct": 5.0,
  "moves": [
    {
      "date": "2026-05-18",
      "change_pct": -6.12,
      "news": [
        { "title": "...", "link": "https://...", "publisher": "...", "date": "2026-05-18" }
      ],
      "disclosures": [
        { "rcept_no": "20260515000001", "rcept_dt": "2026-05-15", "report_nm": "...", "pblntf_ty": "B", "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260515000001" }
      ]
    }
  ],
  "closes": [
    { "date": "2026-05-15", "close": 98000.0 },
    { "date": "2026-05-18", "close": 92000.0 }
  ]
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `threshold_pct` | number | 움직인 날의 기준(전 거래일 종가 대비 등락률의 절댓값, %) |
| `moves` | object[] | 기준 이상 움직인 날, 최신순. 없으면 `[]` |
| `moves[].date` | string | 거래일(시장 현지 날짜, `YYYY-MM-DD`). 일봉으로 계산하며 현지 16시 전에는 오늘을 뺀다. KR은 KRX 정규장 종가 |
| `moves[].change_pct` | number | 전 거래일 종가 대비 등락률(%), 소수 둘째 자리 |
| `moves[].news` | object[] | 저장된 리포트 스냅샷의 뉴스(최신순, 중복 제거). `date`는 시장 현지 날짜, `link`·`publisher`는 없으면 `""`. 없으면 `[]` |
| `moves[].disclosures` | object[] | DART 공시(접수일 최신순). US는 항상 `[]` |
| `closes` | object[] | 한 달 종가(과거→현재). 최근 30일의 첫 거래일 **바로 앞 거래일**부터 마지막 끝난 거래일까지이고, `moves[].date`가 모두 들어 있다. 쓸 수 없는 종가는 빠지고, 최근 30일에 거래일이 없으면 `[]` |
| `closes[].date` | string | 거래일(`moves[].date`와 같은 기준) |
| `closes[].close` | number | 그날 종가(시장 현지 통화) |

**Response `404`** — 등록되지 않은 종목

**Response `502`** — 일봉을 받지 못함(움직인 날이 없는 것과 구분)

---

### `GET /api/report/{ticker}/{date_str}`

특정 날짜의 리포트 내용 조회.

**Auth:** Bearer token 또는 `X-API-Key` (`get_current_user_or_api_key`) — Cowork enrich 워크플로우가 읽는다

**Path Parameters**
- `ticker` — 종목 코드
- `date_str` — 날짜 문자열 (예: `2024-11-15`, `GET /api/report/list`의 `dates` 배열 값)

**Response `200`**
```json
{
  "ticker": "AAPL",
  "date": "2024-11-15",
  "enriched_at": "2026-08-20T09:12:44",
  "summary": {
    "score": 85,
    "recommendation": "매수",
    "one_liner": "AI 수혜 + 서비스 성장 지속",
    "ev_ebitda": 21.4,
    "earnings_history": [
      { "period": "2024-09", "eps_estimate": 1.6, "eps_actual": 1.64 }
    ],
    "competitors_data": [
      { "ticker": "AAPL", "name": "Apple Inc.", "price": 227.5, "market_cap": 3450000000000, "ytd_return": 18.2, "is_self": true, "per": 32.1, "pbr": 48.5, "psr": 8.1, "ev_ebitda": 21.4 },
      { "ticker": "MSFT", "name": "Microsoft Corporation", "price": 430.2, "market_cap": 3200000000000, "ytd_return": 15.6, "is_self": false, "per": 34.8, "pbr": 11.2, "psr": 12.3, "ev_ebitda": 24.9 }
    ]
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `enriched_at` | string \| null | AI 분석(enrich)이 마지막으로 기록된 시각(ISO). 정본은 `tickers.enriched_at` 컬럼이며 스냅샷 `data` JSON에는 없다 |
| `summary` | object \| null | 요약 JSON (없으면 `null`). 스냅샷 `data` 전체 + `shared_name`·`is_etf`·`analyst_target` |
| `summary.name` | string | 호출한 사용자의 개인 이름이 있으면 그것, 없으면 공용 이름. `X-API-Key` 호출은 공용 이름 |
| `summary.shared_name` | string | 늘 공용 이름. 모두가 같은 이름을 보는 화면(랭킹의 리포트 창)이 쓴다 |
| `summary.ev_ebitda` | number \| null | 해당 종목의 EV/EBITDA 배수. KR·US 모두 yfinance `enterpriseToEbitda` 소스(KR은 task#169부터 채워짐 — 이전엔 항상 `null` 고정, ADR-0024) |
| `summary.earnings_history` | object[] | 발표를 마친 지난 분기의 EPS 예상·실제(yfinance, 최근 4개 분기) — `{period: "YYYY-MM", eps_estimate: number\|null, eps_actual: number}`. 순서는 보장하지 않는다. KR 종목은 `[]`, 조회 실패·자료 없음도 `[]`. 옛 스냅샷과 과거 백필 스냅샷에는 키가 없다 |
| `summary.competitors_data` | object[] | 경쟁사 비교 데이터. 자기 종목(`is_self: true`)을 포함해 시가총액 내림차순 정렬 |
| `summary.competitors_data[].psr` | number \| null | 주가매출비율(additive, task#169). KR=Naver TTM 계산(메인 종목과 동일 로직), US=yfinance `priceToSalesTrailing12Months` |
| `summary.competitors_data[].ev_ebitda` | number \| null | EV/EBITDA 배수(additive, task#169). KR·US 모두 yfinance `enterpriseToEbitda` (KR은 `.KS`→`.KQ` 순 폴백 조회, 실패 시 `null`) |

> **경쟁사(peer) 멀티플은 이상치가 `null`로 빠질 수 있습니다(task#248, 판정축 교체 task#249)** — `per`·`pbr`·`psr`·`ev_ebitda`는 외부 소스(yfinance·Naver)의 단위 혼선 오값이 파싱을 성공해 들어올 수 있어, 리포트 생성 시 **값이 있는 peer 전체와 자기 종목을 합한 중앙값(기준 표본) 대비 배수가 `[1/5, 5]` 밖인 지표만** 결측 처리합니다(종목 단위 배제가 아니라 지표 단위, wrong<missing). 자기 종목(`is_self: true`)은 **판정 대상은 아니지만 기준 표본에는 포함**되며, 기준 표본이 3개 미만이거나 중앙값이 0 이하면 판정을 생략합니다.

**Error `404`** — 해당 날짜의 리포트 없음. **`date_str`이 `YYYY-MM-DD`로 파싱되지 않는 경우도 404**다(task#340, B80) — 검증 없이 넘기면 `snapshots.date`(date 컬럼) 캐스트에서 `InvalidDatetimeFormat`이 미포착 예외로 올라가 **500**이 됐다. 가드는 DB 조회 *앞*에 있어 잘못된 조각은 DB에 닿지 않는다.

---

### `POST /api/report/{ticker}/refresh-analyst`

특정 종목의 최신 애널리스트 데이터를 yfinance에서 즉시 갱신.

**Auth:** Bearer token 필요 — **호출자의 보유·관심 목록에 있는 종목 또는 admin**만 허용(`get_current_user` + 본문 소유권 검사, task#291, B50 닫힘). `POST /consensus/{ticker}/backfill`과 같은 헬퍼(`report._require_owner_or_admin`)를 쓴다. 검사는 스냅샷 조회보다 먼저라 미소유·비admin 호출은 DB에 닿지 않는다.

**Path Parameter:** `ticker` — 종목 코드

**Response `200`** — 응답은 yfinance에서 실제로 갱신된 필드만 담는다(전부 결측이면 `502`)
```json
{
  "target_mean": 210.0,
  "target_high": 240.0,
  "target_low": 180.0,
  "buy": 15,
  "hold": 8,
  "sell": 2,
  "price": 175.5,
  "drop_from_high_20d": -3.2
}
```

- ⚠️ 「갱신된 필드」의 판정은 **유한값**이다 — 소스(yfinance `analyst_price_targets` / KR FnGuide)가 `target_mean`·`target_high`·`target_low`에 `NaN`·`Infinity`를 실어 보내면 그 필드는 **결측으로 취급해 응답과 스냅샷에서 빠진다**(`wrong < missing`). 세 필드가 모두 비유한이고 나머지도 결측이면 `502`. 비유한값을 그대로 실으면 `snapshots.data`(jsonb) 저장이 거부되거나 응답 직렬화가 500이 된다.

**Error `403`** — 해당 종목이 호출자의 보유·관심 목록에 없고 admin도 아님
**Error `404`** — 해당 종목의 스냅샷 없음 (리포트를 먼저 생성해야 함)

---

### `GET /api/report/{ticker}/backlog`

종목의 수주잔고(Order Backlog) 분기별 이력 조회. KR 종목 리포트 상세의 '수주잔고 추이' 차트가 사용.

**Auth:** Bearer token 필요

**Response `200`**
```json
[
  { "quarter": "2025Q3", "amount": 1031207.96, "unit": "억원", "source": "dart",
    "segments": [ { "sector": "항공", "entity": "한화에어로스페이스㈜", "amount": 314106.0 } ] },
  { "quarter": "2024Q4", "amount": null, "unit": "억원", "source": "pending", "segments": null }
]
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `quarter` | string | 분기 (`YYYYQn`) |
| `amount` | number\|null | 수주잔고 총액(억원). `pending`이면 null |
| `unit` | string | 원본 표 단위(저장은 억원 정규화). 확정된 KRW 단위(`조원`·`십억원`·`억원`·`백만원`·`천원`·`원`) 또는 `"기타"`(**단위 미확정** — 외화·캡션 부재·원거리 캡션·화이트리스트 밖 복합단위). `"기타"`는 자동추출 대상이 아니므로 그 분기는 `source="pending"`으로 온다 |
| `source` | string | `"dart"`(코드 자동추출·검산 통과) \| `"llm"`(Cowork 수기) \| `"pending"`(미채움) |
| `segments` | `{sector,entity,amount}[]`\|null | 다중엔티티 연결 종목의 사업부문>법인별 분해(억원). 없으면 null |

---

### `GET /api/report/backlog/pending`

코드 자동 파싱(검산)에 실패해 분석 대기 중인 항목과 추출 지침(prompt)을 반환. Claude Cowork가 소비. **Auth:** `X-API-Key` 또는 로그인.

**Response `200`**
```json
{
  "prompt": "다음은 한 종목 정기보고서에서 추출한 [재무 컨텍스트]와 [수주 원문]입니다 ...",
  "items": [
    { "ticker": "000720", "quarter": "2025Q1",
      "raw_text": "[재무 컨텍스트] (단위: 억원, 연결재무제표)\n  매출액: ...\n\n회사명 | 품목 | ... | 수주잔고\n...",
      "unit": "억원" }
  ]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `prompt` | string | 수주잔고 추출 지침(단위 정규화·외화·다중엔티티·공사진행·"틀린 값<누락") |
| `items[]` | array | 대기 항목 (`ticker`, `quarter`, `raw_text`=재무 컨텍스트+수주 원문 결합, `unit`=원본 단위 — 확정된 KRW 단위(`조원`·`십억원`·`억원`·`백만원`·`천원`·`원`) 또는 `"기타"`) |

> ⚠️ `unit == "기타"`는 **「단위 미확정」**이며 「외화」만을 뜻하지 않는다 — 외화 캡션·캡션 부재·원거리 캡션·화이트리스트 밖 복합단위(`만원` 등)가 모두 여기로 온다. 소비자(Cowork)는 이 경우 `raw_text`의 표 캡션에서 단위를 직접 판정해야 한다. 상세는 `CLAUDE_COWORK_API.md`의 같은 절.

> 다중엔티티 연결 종목은 코드가 `dart`+segments로 자동 채워 pending에 없음. `items` 빈 배열이면 대기 없음.

---

### `PUT /api/report/{ticker}/backlog`

Cowork가 추출한 수주잔고 수치를 저장. `source`가 `'pending'`/`'llm'`인 행만 갱신(`'dart'` 보호). **Auth:** admin 로그인 또는 `X-API-Key`.

**Request Body** — 분기별 배열
```json
[
  { "quarter": "2024Q3", "amount": 85432.0 },
  { "quarter": "2025Q4", "amount": 1168007.29,
    "segments": [ { "sector": "방산", "entity": "한화에어로스페이스㈜", "amount": 372199.02 } ] }
]
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `quarter` | string | ✅ | 분기 (`YYYYQn`) |
| `amount` | number | ✅ | 수주잔고 총액(억원). segments가 있으면 그 합과 일치 |
| `segments` | `{sector,entity,amount}[]` | ⬜ | 사업부문>법인별 분해(억원). 미제공 시 기존값 유지(COALESCE) |

**Response `200`** — `{ "ticker": "012450", "saved": 2 }`

---

### `POST /api/report/backlog/refresh-all`

전 KR 종목 수주잔고 재수집(DART document.xml 스윕). 백그라운드 실행, 즉시 202. **Auth:** admin.

**Response `202`** — `{ "message": "수주잔고 전 종목 수집 시작" }`

---

### `POST /api/report/{ticker}/backlog/refresh`

단일 종목 수주잔고 재수집. **Auth:** admin.

**Response `202`** — `{ "ticker": "012450", "count": 6, "entries": [ ... ] }`

---

### `GET /api/report/{ticker}/disclosures`

종목의 DART 공시 피드 조회 (최신순). KR 종목 리포트 상세의 '최신 공시' 섹션이 사용. `disclosure_fetch` 배치가 채우는 `stock_disclosures` 테이블에서 읽으며, **Cowork가 enrich하는 `recent_disclosures`(애널리스트 코멘터리)와는 별도 store**다.

**Auth:** Bearer token 필요

**Response `200`**
```json
[
  { "rcept_no": "20260612000123", "rcept_dt": "2026-06-12", "report_nm": "주요사항보고서(유상증자결정)",
    "pblntf_ty": "B", "corp_name": "삼성전자", "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260612000123" }
]
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `rcept_no` | string | DART 접수번호 (dedup 키) |
| `rcept_dt` | string\|null | 접수일자 (`YYYY-MM-DD`) |
| `report_nm` | string | 공시 제목 |
| `pblntf_ty` | string | 공시 유형: `A`(정기) \| `B`(주요사항) \| `C`(발행) \| `D`(지분) — 핵심 유형만 수집 |
| `corp_name` | string | 회사명 |
| `dart_url` | string | DART 원문 뷰어 URL |

> 비-KR 종목·corp_code 미매핑 종목은 빈 배열을 반환한다.

---

### `POST /api/report/disclosures/refresh`

전 KR 종목(보유+관심) DART 공시 피드 재수집(`disclosure_fetch` 배치 수동 트리거). 백그라운드 실행, 즉시 202. **Auth:** admin.

**Response `202`** — `{ "message": "공시 피드 전 종목 수집 시작" }`

---

### `GET /api/report/{ticker}/insider-trades`

종목의 내부자·5%지분 변동 공시 피드 + 순매수/순매도 신호 조회 (최신순). KR 종목 리포트 상세의 '내부자·5% 지분변동' 섹션이 사용. `insider_fetch` 배치가 채우는 `stock_insider_trades` 테이블에서 읽으며(DART `elestock.json`=임원·주요주주 소유보고 / `majorstock.json`=5% 대량보유보고 정규화), **Cowork가 enrich하는 `recent_disclosures`(애널리스트 코멘터리)와는 별도 store**다. 저장값만 읽고 요청경로 라이브 DART 호출은 0.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "trades": [
    { "rcept_no": "20260612000123", "rcept_dt": "2026-06-12", "report_kind": "insider",
      "repror": "홍길동", "rel": "대표이사", "shares_change": 12000, "shares_after": 320000,
      "rate_after": 0.54, "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260612000123" }
  ],
  "signal": { "direction": "buy", "net_shares": 12000, "count": 3, "window_days": 90 }
}
```

| 필드 (`trades[]`) | 타입 | 설명 |
|------|------|------|
| `rcept_no` | string | DART 접수번호 |
| `rcept_dt` | string\|null | 접수일자 (`YYYY-MM-DD`) |
| `report_kind` | string | 공시 종류: `insider`(임원·주요주주 소유보고, elestock) \| `major5`(5% 대량보유보고, majorstock) |
| `repror` | string\|null | 보고자명 |
| `rel` | string\|null | 회사와의 관계 |
| `shares_change` | int\|null | 증감 주식 수(부호 보존: 양수=취득, 음수=처분) |
| `shares_after` | int\|null | 변동 후 보유 주식 수 |
| `rate_after` | float\|null | 변동 후 지분율(%) |
| `dart_url` | string | DART 원문 뷰어 URL |

| 필드 (`signal`) | 타입 | 설명 |
|------|------|------|
| `direction` | string | 윈도 순신호 enum 3종: `buy`(net>0) \| `sell`(net<0) \| `neutral`(net==0 또는 데이터 없음) |
| `net_shares` | int | 윈도 내 `shares_change` 합(부호 보존) |
| `count` | int | 윈도 내 집계된 보고 행 수 |
| `window_days` | int | 집계 윈도(달력일, 기본 90) |

> 비-KR 종목·corp_code 미매핑 종목은 `trades` 빈 배열·`signal.direction` `"neutral"`을 반환한다.

---

### `POST /api/report/insider-trades/refresh`

전 KR 종목(보유+관심) 내부자·5%지분 공시 피드 재수집(`insider_fetch` 배치 수동 트리거). 백그라운드 실행, 즉시 202. **Auth:** admin.

**Response `202`** — `{ "message": "내부자 지분공시 전 종목 수집 시작" }`

---

### `POST /api/report/agm/refresh`

전 KR 종목(보유+관심) 주총 개최일 재수집(`agm_fetch` 배치 수동 트리거). 백그라운드 실행, 즉시 202. **Auth:** admin.

**Response `202`** — `{ "message": "주총 일시 전 종목 수집 시작" }`

---

### `GET /api/report/{ticker}/us-supply`

종목의 US 공매도 비중 + 기관 보유 스냅샷 조회. `us_supply_fetch` 배치가 채우는 `us_supply_snapshot` 테이블에서 읽으며, 요청경로 라이브 yfinance 호출 없음. KR 종목·무데이터 시 `short: null, institutional: []` graceful. **Auth:** user(API 키 가능).

**Response `200`**
```json
{
  "short": {
    "short_pct_float": 0.0098,
    "short_ratio": 2.5,
    "shares_short": 75000000,
    "date_short_interest": "2026-05-01"
  },
  "institutional": [
    { "holder": "Vanguard Group Inc", "pct_held": 0.0812, "shares": 1234000, "pct_change": 0.002 }
  ],
  "fetched_at": "2026-06-29T06:00:00"
}
```

---

### `POST /api/report/us-supply/refresh`

전 US 종목(보유+관심) 공매도 비중·기관 보유 재수집(`us_supply_fetch` 배치 수동 트리거). 백그라운드 실행, 즉시 202. **Auth:** admin.

**Response `202`** — `{ "message": "US 공매도·기관 보유 전 종목 수집 시작" }`

---

### `GET /api/report/{ticker}/us-insider`

종목의 US 내부자 거래(Form4) 조회. `us_supply_fetch` 배치가 채우는 `us_supply_snapshot.insider_transactions` / `insider_net`에서 읽으며, 요청경로 라이브 yfinance 호출 없음. KR 종목·무데이터 시 `transactions: [], net: {}` graceful. **Auth:** user(API 키 가능).

**Response `200`**
```json
{
  "transactions": [
    {
      "insider": "Tim Cook",
      "position": "CEO",
      "transaction": "Sale",
      "shares": 100000,
      "value": 18500000.0,
      "start_date": "2026-05-10",
      "ownership": "Direct"
    }
  ],
  "net": {
    "net_shares": -95000,
    "pct_buy": 0.0476,
    "pct_sell": 0.9524,
    "total_held": 3200000
  },
  "fetched_at": "2026-06-29T06:00:00"
}
```

---

### `GET /api/report/{ticker}/earnings-comparison`

발표를 마친 최근 4개 분기의 시장 예상과 실제 실적 비교(최신 분기 먼저). 쌓아 둔 `snapshots`만 읽고 요청경로 라이브 호출은 0.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "quarters": [
    {
      "period": "2026-09",
      "metrics": [
        { "key": "revenue", "estimate": 79000000000000, "actual": 80000000000000, "diff": 1000000000000, "diff_pct": 1.27 },
        { "key": "operating_income", "estimate": null, "actual": 11000000000000, "diff": null, "diff_pct": null }
      ]
    }
  ]
}
```

| 필드 (`quarters[].metrics[]`) | 타입 | 설명 |
|------|------|------|
| `key` | string | KR: `revenue`·`operating_income`(원) / US: `eps`(주당순이익) |
| `estimate` | number\|null | 시장 예상. KR은 지난 스냅샷에 남은 예상 행(`is_consensus: true`)의 마지막 값, US는 `earnings_history`의 `eps_estimate` |
| `actual` | number\|null | 실제 값. US는 예상과 같은 소스의 `eps_actual`이라 `financials[].eps`와 다를 수 있다 |
| `diff` | number\|null | `actual - estimate`. 한쪽이 없으면 null |
| `diff_pct` | number\|null | 예상 대비 차이(%). `estimate`가 0 이하이거나 한쪽이 없으면 null |

> 실제 값이 하나도 없는 분기(미발표)는 빠진다. 스냅샷이 없거나 견줄 분기가 없으면 `quarters: []`.

---

## Consensus (컨센서스)

### `GET /api/consensus/batch/progress`

컨센서스 일괄 수집 진행 상황 조회. **프로세스 전역 단일 트래커**다(형제
`GET /api/report/progress`만 호출자별로 분리돼 있다).

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "running": true,
  "done": 3,
  "total": 10,
  "current": "AAPL",
  "failed": []
}
```

> `done`은 **처리 시도** 기준(실패 포함)이다. `failed`는 진행상태 트래커 공용 필드로
> **이 엔드포인트에서는 항상 `[]`** — 일괄 수집 루프는 이 목록을 채우지 않는다.

---

### `POST /api/consensus/batch`

전체 포트폴리오·관심종목 컨센서스 일괄 수집 (비동기).

**Auth:** Bearer token 필요

**Response `202`**
```json
{ "message": "Consensus batch started for 10 tickers" }
```

---

### `GET /api/consensus/{ticker}`

특정 종목의 컨센서스 히스토리 조회.

**Auth:** Bearer token 필요

**Path Parameter:** `ticker` — 종목 코드

**Response `200`**
```json
[
  {
    "date": "2026-05-20",
    "target_mean": 210.0,
    "target_high": 240.0,
    "target_low": 180.0,
    "buy": 15,
    "hold": 8,
    "sell": 2
  }
]
```

- `target_mean`·`target_high`·`target_low`는 **nullable**(정본 `daily_consensus_mart`, 없으면 legacy `consensus_history` 폴백 — ADR-0008). 집계 대상 `raw_reports.target_price`에 비유한값이 섞이면 그 행만 제외하고 나머지로 평균·최대·최소를 낸다(전 행이 오염이면 `null`).
- ⚠️ KR 종목의 `target_mean`은 파이프라인이 FnGuide `AVG_PRC`로 덮어쓰는데, 그 값이 **비유한·0·음수면 덮어쓰기를 생략**하고 `raw_reports` 평균으로 계산된 **직전 값을 유지**한다(`wrong < missing`). 즉 이 필드는 항상 「그날 FnGuide 값」이 아니라 「그날 확보된 가장 신뢰 가능한 값」이다.

---

### `POST /api/consensus/{ticker}/backfill`

특정 종목의 컨센서스 데이터를 정본 `daily_consensus_mart`로 백필 (raw_reports upsert 후 마트 재계산, ADR-0008). snapshot에서 market을 읽어 파이프라인을 호출한다.

**Auth:** Bearer token 필요 — **호출자의 보유·관심 목록에 있는 종목 또는 admin**만 허용(`get_current_user` + 본문 소유권 검사, task#291, B50 닫힘 — 이전엔 인증만 하면 자기 포트폴리오 밖 임의 종목을 백필할 수 있었다). `POST /report/{ticker}/refresh-analyst`와 같은 헬퍼(`report._require_owner_or_admin`)를 쓴다. 검사는 스냅샷 조회보다 먼저라 미소유·비admin 호출은 DB에 닿지 않는다. 프론트 소비처는 `ConsensusChart.jsx`의 「백필」 버튼이며 role 게이팅이 없으므로 admin 전용으로 좁히지 않았다.

**Path Parameter:** `ticker` — 종목 코드

**Query Parameters:**
- `days` (int, 기본 `180`) — 백필 기간
- `force` (bool, 기본 `false`) — 기존 마트 구간 삭제 후 재계산

**Response `200`**
```json
{
  "added": 12
}
```
`added` — 파이프라인이 upsert한 raw_reports 행 수.

**Error `403`** — 해당 종목이 호출자의 보유·관심 목록에 없고 admin도 아님
**Error `400`** — 해당 종목의 스냅샷 없음 (리포트를 먼저 생성해야 함)

---

## Analyst Reports (애널리스트 리포트 발행물)

발행물 누적형 애널리스트 리포트 (ADR-0027). 판단·서사(한줄 논지·구조 축·렌즈 1~10 — ADR 261006-232406)는 Cowork가 온디맨드로 제출하고, 숫자 데이터 블록(발행 시점 시세·forward 추정·피어 멀티플·PER 밴드·컨센서스 목표가)은 서버가 그 종목의 **최신 스냅샷**에서 발행 순간 자동 첨부해 문서를 자기완결적으로 박제한다. 문서는 발행 후 불변 — 수정이 필요하면 새 판을 발행(같은 날 재발행만 그날 판을 교체).

### `POST /api/analyst-reports/{ticker}`

애널리스트 리포트 발행. 스냅샷이 없는 종목은 `409`로 거부(데이터 블록을 채울 수 없음 — 먼저 리포트 생성 필요).

**Auth:** `X-API-Key` 또는 admin Bearer token (`require_admin_or_api_key`)

**Path Parameter:** `ticker` — 종목 코드

발행 계약은 **구조 축·렌즈 틀** 하나뿐이다(ADR 261006-232406, task#368) — 렌즈 **1~10 각 정확히 한 번 필수**(렌즈 10 「위험의 전례」는 task#391에 붙고 task#392부터 필수 — 9개만 보내면 422). 본문에 **`"format": 2`가 필수**이고, 생략하거나 `1`이면 422다 — 옛 형식(투자의견·적정주가·투자포인트·산정방식·리스크) 계약은 task#370에서 제거됐다. 판단 근거는 렌즈 신호다. 렌즈 **3·4·5·8은 계산 렌즈**로, 루틴은 공시에서 읽은 **원자료**만 보내고 파생 숫자·신호 색·바뀜 조건은 **서버 공식이 계산해 박제**한다. 나머지 렌즈(1·2·6·7·9, 그리고 렌즈 10)는 루틴이 신호와 바뀜 조건을 직접 쓴다. 렌즈 10은 판단 렌즈 규칙(`signal`·`flip`·`gauge`/`conditions`) 위에 대상 위험 `risk`와 전례 `precedents`를 더 받고, 서버는 색을 켜지 않고 결과별 건수(`base_rate`)만 센다.

**Request Body**
```json
{
  "format": 2,
  "title": "금리 의존 구조 그대로 — 손익분기까지 여유 1.3%p",
  "structure": {
    "revenue_engine": { "value": "balance_rate", "rationale": "준비금 잔고×금리가 매출의 95%" },
    "cost_nature":    { "value": "revenue_linked", "rationale": "분배비용이 준비금 수익에 연동" },
    "funding_source": { "value": "deposit", "rationale": "USDC 예치금이 수익 자산의 원천" }
  },
  "lenses": [
    { "id": 1, "summary": "한 줄 요약", "body": "본문", "signal": "wait", "flip": "바뀜 조건 한 줄",
      "metrics": [ { "label": "USDC 유통량", "value": "742억 달러" } ] },
    { "id": 5, "summary": "금리 하락에 취약", "body": "본문",
      "inputs": {
        "balance":           { "value": 74200, "unit": "USD M", "source": "disclosure", "ref": "10-Q 2026Q2", "url": "https://www.sec.gov/Archives/edgar/data/…/crcl-20250630.htm" },
        "current_yield_pct": { "value": 3.49, "unit": "%", "source": "disclosure", "ref": "10-Q 2026Q2" },
        "avg_share_pct":     { "value": 38.2, "unit": "%", "source": "estimate", "ref": "10-Q 2026Q2", "rationale": "RLDC ÷ 준비금 수익" },
        "rate_sens_revenue": { "value": 737, "unit": "USD M", "source": "disclosure", "ref": "10-Q Item 7A" },
        "rate_sens_cost":    { "value": 360, "unit": "USD M", "source": "disclosure", "ref": "10-Q Item 7A" },
        "other_revenue":     { "value": 140, "unit": "USD M", "source": "estimate", "ref": "가이던스", "rationale": "연 환산" },
        "operating_expense": { "value": 620, "unit": "USD M", "source": "disclosure", "ref": "가이던스 상단" }
      } },
    { "id": 9, "summary": "원자료 없음", "body": "본문", "signal": "na", "na_reason": "규제 공시 없음" }
  ]
}
```
(예시는 렌즈 3개만 발췌 — 실제 본문은 `lenses`에 **id 1~10이 정확히 한 번씩** 있어야 한다.)

| 필드 | 필수 | 설명 |
|------|------|------|
| `format` | ✅ | `2` |
| `title` | ✅ | 한줄 논지 (≤120자) — 직전 판 대비 신호 변화를 말한다 |
| `structure.revenue_engine.value` | ✅ | 수익 엔진 — `usage`(사용량·구독) \| `volume`(판매량) \| `price_exogenous`(외생 가격: 원자재·메모리) \| `balance_rate`(잔고×금리) \| `transaction`(거래×수수료율) |
| `structure.cost_nature.value` | ✅ | 비용 성격 — `fixed` \| `revenue_linked` |
| `structure.funding_source.value` | ✅ | 자금 원천 — `equity` \| `deposit` \| `debt` |
| `structure.*.rationale` | ✅ | 축마다 근거 한 줄 (상태가 아니라 **구조**로 분류할 것) |
| `lenses[].id` | ✅ | 1~10 각 정확히 한 번 필수(렌즈 10 필수화 — task#392) |
| `lenses[].summary` · `body` | ✅ | 요약 한 줄(≤200자) · 본문 |
| `lenses[].metrics` | — | 표시용 지표 칩 `{label, value, change_pct?}` 최대 4개 — `change_pct`는 생략·`null` 모두 허용, NaN/Infinity는 422 |
| `lenses[].signal` | 판단 렌즈 ✅ / 계산 렌즈 ❌ | `go` \| `wait` \| `stop` \| `na` — **계산 렌즈(3·4·5·8)에 보내면 422** |
| `lenses[].flip` | 판단 렌즈(na 제외) ✅ / 계산 렌즈 ❌ | 바뀜 조건 한 줄 — 계산 렌즈에 보내면 422 |
| `lenses[].na_reason` | `na`면 ✅ | 원자료가 없어 판정하지 않는 사유. 계산 렌즈는 `inputs` 대신 이것만 보내면 서버가 회색(`na`)으로 박제한다 |
| `lenses[].inputs` | 계산 렌즈 ✅(na_reason 없을 때) | 원자료 `{키: {value, unit, source, ref, rationale?, url?}}` — 아래 표의 키 **전부**(누락·알 수 없는 키 422) |
| `lenses[].gauge` | 판단 렌즈(na 제외) — `conditions`와 **정확히 하나** | 수치형 바뀜 조건 `{variable, unit, current, current_ref, boundaries[2, 오름차순], zones[3]}` — **세 색 모두**: `zones`는 `[stop, wait, go]` 또는 `[go, wait, stop]`(낮은 값→높은 값 순 신호). **현재값이 놓인 구간 = 그 렌즈의 `signal`**이어야 한다(다르면 422). 서버는 계산하지 않고 검증만 하며, 화면은 「루틴 판단」 게이지로 그린다 |
| `lenses[].conditions` | 판단 렌즈(na 제외) — `gauge`와 **정확히 하나** | 비수치형 바뀜 조건 `[{color, when[1~4], match: all\|any}]` — **초록·노랑·빨강 정확히 하나씩**(게이지 세 구간과 같은 레벨). 지금 색의 항목은 현재 상태, 나머지는 그 색으로 바뀌는 조건. 화면은 세 색 블록으로 그리고 지금 색을 「현재」로 강조한다. 응답은 초록→노랑→빨강 순으로 정렬돼 나온다. 숫자와 사건이 섞이면 이쪽 |
| `lenses[].sensitivity` | 렌즈 8 · 수익 엔진 `balance_rate`/`price_exogenous`일 때 ✅ | `{exogenous, endogenous}` 각 `{label, values[3], unit, source, ref, rationale?}` — 3×3 민감도 표의 행(외생)·열(내생) · **정중앙 칸**(외생 `values[1]` × 내생 `values[1]`)의 이익이 `forward_earnings`의 **±10% 안**이어야 한다(밖이면 422 — 표와 헤드라인이 같은 이익 정의 위에 서게, task#371. `forward_earnings` ≤ 0이면 검증 생략) |
| `lenses[].basis` | 렌즈 3(na 제외) ✅ / 그 밖 ❌ | 렌즈 3 비교 기간 — `forward`(끝점 `*_curr`가 회사 가이던스·애널 컨센서스의 미래 값 — 그 원자료 `source`는 `disclosure`·`consensus`만, `estimate`면 422) \| `yoy_quarter`(최근 실적 분기 vs 전년 동기). 우선순위 ① 회사 가이던스 ② 애널 컨센서스 ③ 최근 분기 전년 동기. 가이던스가 범위면 중간값을 쓰고 `ref`에 범위 원문. 렌즈 3 외 렌즈에 보내면 422 |
| `lenses[].risk` | 렌즈 10(na 제외) ✅ / 그 밖 ❌ | 대상 위험 한 줄(≤200자) — 이 종목의 논지를 가장 크게 깰 수 있는 위험 **하나**(어느 렌즈에서 나와도 된다). 렌즈 10 외 렌즈나 `na`인 렌즈 10에 보내면 422 |
| `lenses[].precedents` | 렌즈 10(na 제외) ✅ / 그 밖 ❌ | 전례 **2~5건** `[{case(≤120자), period(≤40자), outcome, note?(≤300자), ref(≤200자)}]` — 비슷한 일이 벌어졌던 **다른 시점·회사·나라**의 사례(그 회사의 과거 재무가 아니다). `outcome`은 `realized`(현실화) \| `partial`(부분 현실화) \| `not_realized`(비현실화), `note`는 같은 점·다른 점을 `"같은 점: …. 다른 점: …."` 형식으로(화면이 두 표지로 나눠 라벨 열에 그린다 — 표지가 없으면 원문 한 문단, 서버는 형식을 검증하지 않는다), `ref`(출처) 필수. 결과별 건수는 **서버가 센다**(`base_rate` — 보내면 422). 확률(%)은 만들지 않는다 |

**원자료 하나** = `{value(유한수), unit, source: "disclosure"|"consensus"|"estimate", ref(출처·기준일), rationale}` — 출처 셋(task#371): `disclosure`(공시·회사 가이던스) · `consensus`(애널 추정치 — 근거 불요, 계산 블록에 `consensus_based: true`) · `estimate`(루틴 자체 추정 — `rationale`(추정 근거) 필수). 민감도 축(`sensitivity.*.source`)도 같은 셋. 같은 렌즈의 금액 원자료는 **단위가 하나**여야 하고, `_pct` 키는 단위 `"%"`.

**원문 링크 `url`(선택, task#409)** — 값을 옮겨 온 원문 문서의 `https://` 주소(≤500자). 앞으로 발행하는 판부터 실린다(기존 판은 링크 없이 그대로). 서버가 **발행 때 URL을 열어 확인**하고 확실히 없는 것은 그 원자료의 `url`만 `null`로 비운다 — 발행은 실패시키지 않으며 응답 `dropped_urls`에 담는다. `https://`가 아니면(`http:`·`javascript:` 등)·500자 초과는 422. 리다이렉트는 따라가지 않는다.

| 확인 결과 | 처리 |
|---|---|
| 404·410 | 버림(`reason: "not_found"`) |
| 도메인 조회 실패 | 버림(`reason: "dns"`) |
| 연결 거부 | 버림(`reason: "refused"`) |
| 사설·루프백·링크로컬·예약 IP | 버림(`reason: "private"`) |
| 200 · 3xx · 403 · 429 · 5xx · 타임아웃 | 유지 |

알려진 한계: 200으로 「찾을 수 없음」 페이지를 주는 소프트 404는 잡지 못한다.


**변형별 필수 원자료** (변형은 구조 축이 고른다):

| 렌즈 | 변형(축 값) | 키 | 서버 계산 |
|------|------------|-----|----------|
| 3 비용 구조 | `fixed` | `revenue_prev` `revenue_curr` `opex_prev` `opex_curr` | 매출 증가율 ÷ 영업비용 증가율 |
| 3 | `revenue_linked` | `contribution_prev` `contribution_curr` `fixed_cost_prev` `fixed_cost_curr` | 기여몫(매출−연동비용) 증가율 ÷ 고정비 증가율 |
| 4 약정 | `fixed` | `commitment_prev` `commitment_curr` `revenue_prev` `revenue_curr` | 약정(연 환산) 증가 배수 ÷ 매출 증가 배수 |
| 4 | `revenue_linked` | `revenue_prev` `revenue_curr` `linked_cost_prev` `linked_cost_curr` | 한계 분배율 Δ연동비용 ÷ Δ매출 vs 평균 분배율 |
| 5 생존 위협 경로 | `equity` | `cash` `annual_burn`(흑자면 0 이하) | 런웨이 = 현금 ÷ 연 소진 |
| 5 | `deposit` | `balance` `current_yield_pct` `avg_share_pct` `rate_sens_revenue` `rate_sens_cost` `other_revenue` `operating_expense` | 손익분기 금리 = 현재 수익률 − 현재 이익 ÷ (잔고 × 한계 몫 ÷ 100), 한계 몫 = 1 − `rate_sens_cost`/`rate_sens_revenue` (금리 1%p당 공시 민감도) |
| 5 | `debt` | `operating_income` `interest_expense` | 이자보상 = 영업이익 ÷ 이자비용 |
| 8 밸류에이션 | 공통 | `forward_earnings`(+ 선택 `risk_free_pct`) | 시총 ÷ forward 이익, 이익수익률 vs 무위험 금리. 시총은 **서버가 스냅샷**(자사 `market_cap`)에서 |
| 8 | `balance_rate` 추가 | `current_yield_pct` `avg_share_pct` `rate_sens_revenue` `rate_sens_cost` `other_revenue` `operating_expense` + `sensitivity`(외생=금리 %, 내생=잔고) | 표 칸마다 예치금형 이익 모형으로 배수 |
| 8 | `price_exogenous` 추가 | `unit_cost` `fixed_cost` + `sensitivity`(외생=가격, 내생=판매량) | 이익 = 판매량 × (가격 − 단위원가) − 고정비 |

렌즈 8의 `forward_earnings.unit`은 `USD` \| `USD K` \| `USD M` \| `USD B` \| `KRW` \| `KRW 백만` \| `KRW 억` \| `KRW 조` 중 하나이고 종목 시장 통화(KR=KRW, 그 외 USD)와 같아야 한다. 무위험 금리는 **시장으로 갈린다**(task#371): **US 종목은 서버 캐시(미 10년물)가 먼저**이고 캐시가 없을 때만 `risk_free_pct` 원자료를 쓴다(보내도 캐시가 있으면 쓰이지 않는다 — 판끼리 같은 금리로 비교되게) · **KR 종목은 `risk_free_pct`(국고채) 필수**. 무엇을 썼는지는 `computed.risk_free_source`(`server_cache` \| `input`)에 박제된다.

**모르는 키는 422다**(task#371) — 최상위·중첩 모든 요청 객체가 정의되지 않은 키를 거부한다. 직전 판 GET 응답을 재사용하면 서버가 붙인 필드(`computed`·`tally`·`gauge.origin`·`gauge.near_boundary`·렌즈 10 `base_rate`)를 지우고 보낼 것.

**신호 문턱(초기값, 서버 상수 — `services/analyst_lenses.py`)**: 렌즈 3 비율 ≥1.0 초록 · 0.8~1.0 노랑 · <0.8 빨강 / 렌즈 4 연동형 한계 분배율 < 평균−5%p 초록 · ±5%p 노랑 · > 평균+5%p 빨강, 고정형 배수비 ≤1.0 초록 · ≤1.2 노랑 · 초과 빨강 / 렌즈 5 런웨이 ≥3년(또는 흑자) 초록 · ≥1.5년 노랑 · 미만 빨강, 손익분기 여유 ≥2%p 초록 · ≥1%p 노랑 · 미만 빨강, 이자보상 ≥5 초록 · ≥2 노랑 · 미만 빨강 / 렌즈 8 이익수익률 ≥ 무위험 금리 초록 · ≥ 무위험−1.5%p 노랑 · 그 아래 빨강. 서버는 계산 렌즈마다 **현재 색의 경계에 닿는 입력값**을 역산해 `flip`(바뀜 조건)으로 박제한다. 계산이 불가능하면(분모 0·매출 감소 구간의 한계 분배율·비유한 결과·스냅샷 시총 없음·무위험 금리 없음·렌즈 8 forward 이익 0 이하 — 적자면 이익수익률로 주가 수준을 판단할 수 없다, task#405) 추측하지 않고 `na` + `na_reason`.

**Response `201`** — `{ "ok": true, "ticker": "CRCL", "published_date": "2026-10-07", "format": 2, "dropped_urls": [] }` — `dropped_urls`는 항상 있다(없으면 빈 배열). 버려진 원문 링크는 `[{"lens": 3, "key": "fixed_cost_prev", "url": "https://…", "reason": "not_found"}]` 형태로 담기니 루틴 로그에서 확인할 것.

**Error `403`** — Bearer token 인증됐으나 admin 아님
**Error `409`** — 해당 종목의 스냅샷 없음 (발행 전제조건 미충족)

**Error `422`** — `lenses` id가 1~10 각 1회가 아님(렌즈 10 누락·id 11·중복 10 포함) · 계산 렌즈에 `signal`/`flip` 동봉 · 판단 렌즈 `signal` 누락 · `na`인데 `na_reason` 없음 · `na`가 아닌데 `flip` 없음 · 변형별 원자료 누락 또는 알 수 없는 키 · `estimate`인데 `rationale` 없음 · 금액 단위 혼재 · `_pct`가 `%`가 아님 · 구조 축 enum 위반 · NaN/Infinity · 렌즈 8 통화 불일치 · KR 렌즈 8 `risk_free_pct` 누락 · 민감도 표 유무가 수익 엔진과 어긋남 · `balance_rate` 민감도 축 단위 불일치(외생 = `%`, 내생 = 금액 원자료 단위) · `format`이 생략·`1`·`2`가 아님(문자열 `"2"` 포함) · 판단 렌즈(na 제외)에 `gauge`·`conditions`가 둘 다 있거나 둘 다 없음 · `gauge` 현재값 구간 ≠ `signal` · `gauge` 경계가 2개 오름차순이 아니거나 구간이 세 색 단조가 아님 · `conditions`가 세 색 각 하나가 아님(옛 키 `to` 포함) · `na` 렌즈나 계산 렌즈에 `gauge`/`conditions` · 모르는 키(최상위·중첩 — 서버 필드 `computed`·`tally`·`gauge.origin`·`gauge.near_boundary` 포함) · 렌즈 3(na 제외) `basis` 누락 또는 렌즈 3 외 렌즈에 `basis` · `basis: forward`인데 `*_curr` 원자료 출처가 `estimate` · 민감도 표 정중앙 칸 이익이 `forward_earnings`의 ±10% 밖 · 렌즈 10(na 제외)에 `risk`·`precedents` 누락 · `na`인 렌즈 10에 `risk`/`precedents` 동봉 · `precedents`가 2건 미만·5건 초과 · `outcome`이 `realized`·`partial`·`not_realized` 밖 · 전례 `ref` 누락 · 렌즈 10 외 렌즈에 `risk`/`precedents` · 서버 필드 `base_rate` 동봉.

---

### `GET /api/analyst-reports`

발행물 목록 — **종목당 최신 1건**만 (요약, 발행일 최신순). 목록의 정체성은 "그 종목에 대한 현재 판단"이며, 과거 판(이력)은 `GET /api/analyst-reports/{ticker}`가 전 판을 반환한다 (ADR-0027 개정, task#222).

**Auth:** Bearer token 또는 `X-API-Key` (API key는 루틴의 발행 가드레일 판단용, task#213 — 최신 1건이 "최신 발행 7일+ 경과" 판단에 정확한 형태)

**Response `200`**
```json
{
  "reports": [
    {
      "ticker": "005930",
      "published_date": "2026-07-25",
      "title": "HBM 증설이 이끄는 실적 재평가",
      "name": "삼성전자",
      "market": "KR",
      "format": 2,
      "tally": { "go": 2, "wait": 4, "stop": 2, "na": 1 }
    }
  ]
}
```

요약 행의 키는 위 7개뿐이다. `tally` — 렌즈 신호 집계 `{"go": n, "wait": n, "stop": n, "na": n}`(합 = 그 판의 렌즈 수 — 새 판은 10, 렌즈 10 필수화(task#392) 이전의 9렌즈 판은 9). `format` — 렌즈 본문(`lens_report`)이 저장된 판이면 `2`, 아니면 `1`. 발행 계약이 `format: 2`만 받으므로 새 판은 항상 `2`이고, `1`은 task#370 이전 옛 형식 판이 남아 있을 때만 나온다(그때 `tally`는 `null` — 화면은 렌즈 본문 없이 안내만 표시한다).

---

### `GET /api/analyst-reports/{ticker}`

종목별 발행 판 **전체** 목록 (최신순). 발행물이 없으면 빈 배열. 문서 상세의 이력 네비게이션(이전 판 이동)이 이 응답을 쓴다 — 목록 엔드포인트와 달리 dedup하지 않는다.

**Auth:** Bearer token 또는 `X-API-Key`

**Response `200`**
```json
{ "ticker": "005930", "reports": [ { "published_date": "2026-07-25", "title": "...", "format": 2, "tally": { "...": "..." }, "...": "..." } ] }
```

`reports[]` 행은 `GET /api/analyst-reports`의 요약 행과 같은 7개 키다.

---

### `DELETE /api/analyst-reports/{ticker}`

그 종목의 발행물 **전 판 삭제** (이력 포함). 발행물은 불변 문서지만 오발행·대상 해제 종목 정리 수단으로 종목 단위 삭제만 제공한다 — 판 단위 삭제는 없다(잘못된 판 하나는 새 판 발행으로 덮는다, ADR-0027 개정 · task#222).

**Auth:** Bearer token (**admin 세션 전용** — `X-API-Key` 불가. 루틴에 삭제 권한을 주지 않는다)

**Response `200`**
```json
{ "ok": true, "ticker": "005930", "deleted": 3 }
```

**Errors:** `403` 비admin · `404` 해당 종목 발행물 없음

---

### `GET /api/analyst-reports/{ticker}/{published_date}`

발행물 상세 — 요약 7키 + 서버 첨부 데이터 블록(`data`) + (렌즈 판이면) Cowork 판단 본문 `structure`·`lenses`.

**Auth:** Bearer token 또는 `X-API-Key`

**Path Parameters:** `ticker` — 종목 코드, `published_date` — `YYYY-MM-DD`

**Response `200`**
```json
{
  "ticker": "005930",
  "published_date": "2026-07-25",
  "title": "HBM 증설이 이끄는 실적 재평가",
  "name": "삼성전자",
  "market": "KR",
  "format": 2,
  "tally": { "go": 2, "wait": 4, "stop": 2, "na": 1 },
  "structure": { "...": "아래 렌즈 판 상세 참조" },
  "lenses": [ { "...": "아래 렌즈 판 상세 참조" } ],
  "data": {
    "snapshot_date": "2026-07-25",
    "price": 354000.0,
    "market": "KR",
    "name": "삼성전자",
    "consensus": { "target_mean": 400000.0, "buy": 25, "hold": 2, "sell": 0,
                   "target_high": 450000.0, "target_low": 320000.0, "opinion_score": 4.13,
                   "analyst_count": 2, "base_date": "2026-07-25" },
    "consensus_detail": {
      "brokerages": [
        { "brokerage": "NH투자증권", "opinion": "매수", "target_price": 430000.0, "opinion_score": 5.0, "report_date": "2026-07-24" },
        { "brokerage": "미래에셋증권", "opinion": "매수", "target_price": 420000.0, "opinion_score": 5.0, "report_date": "2026-07-22" }
      ]
    },
    "financials_annual": [
      { "period": "2024", "revenue": 300870900000000, "operating_income": 32725900000000, "eps": 4950, "per": 10.7, "is_consensus": false },
      { "period": "2026", "revenue": 365000000000000, "operating_income": 62000000000000, "eps": 9100, "per": null, "is_consensus": true }
    ],
    "competitors": [
      { "ticker": "000660", "name": "SK하이닉스", "is_self": false, "per": 8.2, "pbr": 2.1, "psr": 3.5, "ev_ebitda": 5.9, "rd_intensity": 10.2 }
    ],
    "per_band": { "min": 8.9, "max": 21.2, "avg": 13.4, "current": 12.1, "forward": 9.8 },
    "market_outlook": {
      "segments": [
        { "name": "메모리", "period": "2024", "revenue_share_pct": 58.3, "prev_period": "2023", "prev_revenue_share_pct": 51.0,
          "market": { "size": 1200, "unit": "억달러", "year": 2024, "size_forecast": 1900, "forecast_year": 2030, "cagr_pct": 8.0 },
          "share_pct": 12.0, "share_pct_forecast": 14.0, "note": "HBM 수요 확대", "sources": ["Gartner 2024"] }
      ]
    }
  }
}
```

`data.consensus` — 발행 시점 박제. `target_mean`·`buy`/`hold`/`sell`은 스냅샷 값(단 `target_mean`이 null이면 mart 평균 `avg_target_price`로 보충), `target_high`/`target_low`/`opinion_score`는 `daily_consensus_mart` 최신 행에서 additive 확장(task#260, 파이프라인 미커버 종목은 확장 필드 부재).
`analyst_count`는 **`consensus_detail.brokerages`의 행수**이며 표와 항상 일치한다(없으면 `null` → 화면 `—`). mart의 `analyst_count`는 US 집계 sentinel `__consensus__`를 세는 반면 증권사 목록은 그것을 제외해 둘이 어긋났었다(task#268).
`base_date`는 **바로 그 `target_mean`의 기준일**이다 — 스냅샷 값을 채택하면 스냅샷 날짜, mart 평균으로 보충하면 mart 기준일(task#268; 이전에는 출처와 무관하게 항상 mart 날짜였다).
같은 날 **재발행** 시 컨센서스 근거 조회가 일시 실패하면, 이미 저장돼 있던 그날 판의 `consensus_detail`과 결측 확장 필드를 **보존**한다(전체 치환으로 근거가 사라지던 것 — task#268). 보존은 같은 `(ticker, published_date)` 행에서만 하며, 다른 날 발행은 과거 판의 근거를 끌어오지 않는다.
`data.consensus_detail.brokerages` — 발행 순간 raw_reports 90일 창(마트 base_date 앵커) `DISTINCT ON(brokerage_code)` 최신 의견, 최신순. US 집계 sentinel `__consensus__`는 제외. 파이프라인 미커버 종목(구발행물 포함)은 `consensus_detail` 자체가 없음 — 프론트는 이때 컨센서스 섹션을 생략(graceful).
`data.financials_annual` — 비컨센서스 최근 3개년 + forward 컨센서스 행(`is_consensus: true`), `period` 오름차순. US는 `operating_income`이 `null`일 수 있음(yfinance forward 미제공 — graceful).
`data.per_band` — 과거 연간 PER(비컨센서스, 최근 최대 6개)의 min/max/avg + 현재/forward PER. 재료 부족(<2개)이면 `null`.
`data.market_outlook` — 스냅샷 `market_outlook.segments`가 있을 때만 첨부(발행 시점 박제). 없으면 `data`에 이 키 자체가 없음(구발행물 포함 — 프론트는 이때 "사업부문 시장 분석" 섹션을 생략). **수주잔고의 「사업부문 분해」(`GET /api/report/{ticker}/backlog`의 `segments`)와는 별개 개념** — 이쪽은 시장 전망 하위 부문별 매출비중·시장규모·자사 점유율이다. 필드 상세는 위 enrich `market_outlook.segments` 표 참조.

**렌즈 판 상세** — `structure`(구조 축 3값과 근거, 발행 본문 그대로)·`lenses`(id 순 — 1~10. 렌즈 10 필수화(task#392) 이전 판에는 렌즈 10이 없을 수 있어 1~9다). `format: 1`인 옛 판(task#370 이전 발행이 남은 경우)에는 이 두 키가 없고 요약 7키와 `data`만 실린다. 계산 렌즈의 원자료는 `url`(원문 링크, https — 없으면 `null`·키 없음)을 실을 수 있다(task#409 이후 발행 판부터).

```json
{
  "format": 2,
  "tally": { "go": 2, "wait": 4, "stop": 2, "na": 1 },
  "structure": { "revenue_engine": { "value": "balance_rate", "rationale": "..." }, "cost_nature": { "...": "..." }, "funding_source": { "...": "..." } },
  "lenses": [
    { "id": 5, "summary": "금리 하락에 취약", "body": "...", "metrics": [],
      "signal": "wait", "flip": "준비금 수익률 3.15% 아래면 빨강", "na_reason": null,
      "inputs": { "balance": { "value": 74200, "unit": "USD M", "source": "disclosure", "ref": "10-Q 2026Q2", "rationale": null, "url": null } },
      "sensitivity": null,
      "computed": { "variant": "deposit", "values": { "breakeven_pct": 2.1484, "margin_pp": 1.3416, "current_profit": 509.2, "marginal_share_pct": 51.15, "profit_per_pp": 379.56 },
                    "signal": "wait", "flip": "준비금 수익률 3.15% 아래면 빨강", "flip_value": 3.1484, "estimate_based": true } }
  ]
}
```

`lenses[].signal`·`flip` — 판단 렌즈는 발행 본문 값, 계산 렌즈(3·4·5·8)는 **서버 계산값**(`computed`와 같다). `computed` — 계산 렌즈만(`na_reason`으로 발행한 계산 렌즈는 `null`). `computed.values`는 변형별로 다르다: 렌즈 3 `ratio`·`numerator_growth_pct`·`cost_growth_pct` / 렌즈 4 `marginal_pct`·`average_pct`(연동형) 또는 `commitment_multiple`·`revenue_multiple`·`ratio`(고정형) / 렌즈 5 `runway_years`·`profitable`(equity) · `breakeven_pct`·`margin_pp`·…(deposit) · `coverage`(debt) / 렌즈 8 `market_cap`·`forward_earnings`·`multiple`·`earnings_yield_pct`·`risk_free_pct` + 외생 가격형이면 `sensitivity.{exogenous, endogenous, multiples[3][3]}`. 렌즈 8은 `computed.risk_free_source`(`input` \| `server_cache`)도 싣는다. `computed.estimate_based` — 원자료 중 하나라도 `estimate`면 `true`(화면에 「추정 기반」). `computed.consensus_based` — 원자료(렌즈 8은 민감도 축 포함) 중 하나라도 `consensus`(애널 추정치)면 `true`(화면에 「애널 추정치」 — `estimate_based`와 별개 플래그, 둘 다 참일 수 있다). 렌즈 3은 `computed.basis`(`forward` \| `yoy_quarter`, 발행 본문 그대로)도 싣는다. 두 키 모두 task#371 이전 발행물에는 없다. `flip_value` — 바뀜 조건의 경계 입력값(숫자). `computed.gauge` — 바뀜 조건 게이지 `{variable, unit, current, boundaries[], zones[]}`: 바뀜 조건 문장이 말하는 변수(예: 준비금 수익률) 축 위에서 `zones[i]`(`go`/`wait`/`stop`)가 `boundaries[i-1]`~`boundaries[i]` 구간의 신호다(낮은 값 → 높은 값). 현재값이 놓인 구간이 곧 그 렌즈의 `signal`이고 `flip_value`는 `boundaries` 중 하나다. 문턱은 서버 상수 하나에서만 나오므로 화면은 그리기만 한다. **렌즈 8만 예외다 — 게이지 축이 「색이 바뀌는 주가」다**(task#376): 발행 시점 스냅샷 주가가 있으면 `variable: "주가"` · `unit`: 시장 통화(`USD`/`KRW`) · `current`: 발행 시점 스냅샷 주가 · `boundaries`: `[초록 경계, 빨강 경계]`(주가 경계 = 주가 × 이익수익률 ÷ 기준 수익률 — 초록 = 무위험 금리, 빨강 = 무위험 금리 − 1.5%p) · `zones: ["go", "wait", "stop"]`(왼쪽 싼 쪽 초록 → 오른쪽 빨강) · `current_ref: "발행 시점 주가 (YYYY-MM-DD)"`. 무위험 금리 ≤ 1.5%면 빨강 경계가 없어 `[초록 경계]` · `zones: ["go", "wait"]`. 바뀜 조건 **문장**(`flip`)은 이익 기준 그대로라 이 게이지에서는 `flip_value`(이익)가 `boundaries`에 **없다** — 대신 `주가 × forward_earnings ÷ flip_value`가 경계 중 하나다. 폴백: 스냅샷 주가가 없거나 유한·양수가 아니면 옛 이익축 게이지(`variable: "forward 이익"`, `unit`: 이익 원자료 단위, `zones: [stop, wait, go]`, `flip_value` ∈ `boundaries`)를 그대로 싣는다. `forward_earnings` ≤ 0(적자)이면 렌즈 8은 `na`(`na_reason` 적자 사유)이고 `gauge`·`flip`은 `null`이다 — `computed.values`의 계산값(음수 이익수익률 포함)은 남는다(task#405). task#376 이전 렌즈 8 발행물은 전부 이익축이다(재발행해야 바뀐다). 단 적자 판은 task#405 소급 재계산으로 `na`가 됐다(렌즈 8과 `tally`만 바뀌고 서사·원자료는 그대로). 계산 불가(`na`)·이자비용 0·현금과 소진이 모두 0 이하인 경우 `null`이고, 게이지 도입(2026-10-07) 이전 발행물에는 키가 없다. `computed.gauge.origin`은 `"server"`. 경계가 2개인 게이지에는 `near_boundary`(가까운 경계까지 거리 ÷ 두 경계 폭 ≤ 10%면 `true` — 「경계 근접」)를 서버가 박제한다 — 계산 렌즈 게이지와 판단 렌즈 `lenses[].gauge` 모두. 경계 1개 게이지(비용이 줄어든 렌즈 3)와 task#371 이전 발행물엔 키가 없다. 판단 렌즈는 `lenses[].gauge`(발행 본문 그대로 + `origin: "routine"`) 또는 `lenses[].conditions`를 싣는다 — 계산 렌즈의 게이지와 모양은 같지만 경계가 서버 공식이 아니라 루틴 판단이다.

렌즈 10 「위험의 전례」(task#391) — `risk`·`precedents`(발행 본문 그대로)와 서버 집계 `base_rate` `{"realized": n, "partial": n, "not_realized": n, "total": n}`(결과별 건수·총 건수 — 확률은 없다)를 싣는다. `signal: na`인 렌즈 10과 렌즈 10이 없는 판에는 세 키가 없다.

**Error `404`** — 해당 ticker+date 발행물 없음

---

## Tech Reports (주요기술 리포트)

기술 단위 발행물 (ADR-0033, 저장모델 개정 ADR-0038, 대상 개정 ADR-0039·2차 개정 ADR-0044) — 종목이 아니라 **기술** 단위로 발행한다. 대상 slug의 정본은 백엔드 상수 `TECH_TOPICS`이고(15종 — 전체 목록은 바로 아래 Path Parameter), 그 밖의 slug는 경로 검증 단계(핸들러 진입 전)에서 `422`. 편입 판정은 「지금 투자 지형에서 중요한가」이며, 넓은 이름은 한 문서가 감당할 범위로 좁혀 등재한다(ADR-0044 결정 2·3 — 예: 양자는 **컴퓨팅만**, 태양광은 **셀·모듈만**). **slug당 1행 — 재발행(갱신)은 그 행을 덮어쓴다(이력 없음, ADR-0038).** analyst-reports와 달리 과거 판이 누적되지 않는다. 단 **덮어쓰기의 입도는 컬럼 단위**다 — 선택 5필드(`key_points`·`milestones`·`variants`·`watch_items`·`composition`)는 요청이 키를 **생략하면 직전 판이 보존**되고 명시적 `null`일 때만 지워진다(아래 발행 절 「생략 vs 명시적 null」). (구 `data-center` 1종은 ADR-0039로 폐기됐다 — 여섯 요소가 한 문서에 담기지 않아 매출 성격 축으로 2종 분할.)

### `POST /api/tech-reports/{slug}`

주요기술 리포트 발행(갱신) — 같은 slug로 다시 POST하면 기존 행을 덮어쓴다(단 선택 5필드는 키를 생략하면 보존 — 아래 「생략 vs 명시적 null」).

**Auth:** `X-API-Key` 또는 admin Bearer token (`require_admin_or_api_key`)

**Path Parameter:** `slug` — `reusable-rocket` \| `solid-state-battery` \| `smr` \| `robotics` \| `ai-datacenter-equipment` \| `ai-datacenter-ops` \| `autonomous-driving` \| `space-comms` \| `quantum-computing` \| `nuclear-fusion` \| `solar-pv` \| `semiconductor-equipment` \| `on-device-ai` \| `obesity-drugs` \| `unmanned-defense` (그 밖의 값은 `422`)

**Request Body**
```json
{
  "published_date": "2026-08-03",
  "title": "1단 회수가 자리를 잡으면서 경쟁축은 발사 가격에서 재사용 횟수와 정비 주기로 옮겨갔고, 추격자는 아직 회수 실증 단계에 머물러 있다",
  "description": "1단 재사용이 발사비를 낮추는 구조를 설명한다.",
  "difficulty": { "score": 4, "rationale": "극저온 추진제 재점화가 어렵다." },
  "players": [
    { "name": "SpaceX", "country": "US", "state_led": false, "ticker": null,
      "tech_level": 5, "gap_years": 0, "leader_name": "SpaceX",
      "share_pct": 60.0, "note": "재사용 1위", "category": "궤도급 완전재사용" }
  ],
  "challenges": [ { "title": "재점화 신뢰성", "body": "다회 재점화 엔진 내구성." } ],
  "related": { "prerequisites": ["정밀 유도항법"], "derivatives": [], "complements": [], "competitors": [] },
  "market": {
    "history": [ { "year": 2024, "size": { "value": 12.5, "currency": "USD", "unit": "bn" } } ],
    "forecast": [ { "year": 2030, "size": { "value": 30.5, "currency": "USD", "unit": "bn" } } ],
    "cagr_pct": 12.3, "share_basis": "발사 횟수 기준", "as_of": "2026-08-03",
    "estimates": [
      { "institution": "Morgan Stanley", "year": 2030, "size": { "value": 33.5, "currency": "USD", "unit": "bn" }, "scope": null, "is_basis": true },
      { "institution": "McKinsey", "year": 2030, "size": { "value": 32.0, "currency": "USD", "unit": "bn" }, "scope": "발사 서비스만", "is_basis": null }
    ]
  },
  "sources": [ { "title": "NASA", "url": null } ],
  "key_points": [
    { "title": "발사비가 한 자릿수로 내려왔다",
      "metrics": [ { "label": "kg당 발사비", "value": "2,700달러", "change_pct": -22.0 },
                   { "label": "연간 발사", "value": "134회" } ],
      "body": "1단 회수 성공률이 안정되며 단위비용이 소모형 대비 1/5 수준이 됐다." }
  ],
  "milestones": [
    { "year": 2015, "actor": "SpaceX", "event": "1단 지상 회수 성공", "status": "done" },
    { "year": 2026, "actor": "SpaceX", "event": "Starship 궤도 재사용 실증", "status": "in_progress" },
    { "year": 2030, "actor": null, "event": "완전 재사용 상업 운용", "status": "planned" }
  ],
  "variants": [
    { "axis_label": "회수 방식",
      "options": [
        { "name": "추진 수직착륙", "examples": ["SpaceX Falcon 9"], "strength": "정밀 착지, 재정비가 빠르다.", "tradeoff": "역분사 추진제만큼 탑재량이 줄어든다." },
        { "name": "그물 포획", "examples": ["Rocket Lab Electron"], "strength": "소형기체에 추진제 손실이 없다.", "tradeoff": "포획 성공률이 낮고 대형기체엔 부적합." }
      ] }
  ],
  "watch_items": [
    { "label": "같은 1단 기체의 회전율(재사용 횟수/년)이 늘어나는가",
      "detail": "정비 없이 재발사까지 걸리는 시간이 짧아져야 단가가 실제로 내려간다.",
      "not_signal": "발사 횟수 자체의 증가는 신규 기체 생산 확대일 수도 있어 회전율과 다르다." }
  ],
  "composition": {
    "tech": [
      { "name": "재점화 엔진", "share_pct": 40, "leaders": ["SpaceX"],
        "rationale": "다회 재점화 내구성이 재사용 횟수의 상한을 정한다." },
      { "name": "정밀 착륙 제어", "share_pct": 35, "leaders": ["SpaceX"],
        "rationale": "착륙 오차가 회수 성공률을 직접 좌우한다." },
      { "name": "열보호 소재", "share_pct": 25, "leaders": [],
        "rationale": "재진입 열부하가 정비 비용을 지배한다." }
    ],
    "minerals": [
      { "name": "니오븀", "share_pct": 45, "rationale": "고온 합금의 대체 불가 첨가원소다.",
        "top_source_country": "브라질", "top_source_pct": 88, "used_in": ["재점화 엔진"],
        "producers": [ { "name": "CBMM", "country": "브라질", "ticker": null, "share_pct": 78 } ] },
      { "name": "탄소섬유", "share_pct": 30, "rationale": "동체 경량화 원가의 다수를 차지한다.",
        "top_source_country": "일본", "top_source_pct": 62, "used_in": ["열보호 소재"], "producers": [] },
      { "name": "헬륨", "share_pct": 25, "rationale": "추진제 가압에 상용 대체재가 없다.",
        "top_source_country": "US", "top_source_pct": 55, "used_in": [], "producers": [] }
    ],
    "minerals_share_basis": "세계 생산량 기준",
    "experts": [
      { "name": "추진 시스템 설계", "share_pct": 50, "rationale": "재점화 사이클 설계 경험자가 가장 희소하다." },
      { "name": "유도항법 제어", "share_pct": 30, "rationale": "착륙 유도 알고리즘 실증 인력이 소수다." },
      { "name": "재진입 열역학", "share_pct": 20, "rationale": "실비행 열데이터를 다뤄본 인력이 극소수다." }
    ]
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `published_date` | string | ✅ | `YYYY-MM-DD` |
| `title` | string | ✅ | **결론을 담은 리드 문장, 40~120자**(미달·초과 `422`). 기술 이름을 넣지 않는다 — 상세 `<h1>`과 목록 카드 eyebrow가 이미 표시명을 말하므로 이름을 되풀이하면 같은 말이 두 번 나온다 |
| `description` | string | | 상세 기술설명 (생략 시 `""`) |
| `difficulty` | object | ✅ | `{score: 1~5, rationale}` — 기술 난이도 |
| `players` | array | | 주요업체 `{name, country, state_led, ticker?, tech_level: 1~5, gap_years?, leader_name?, share_pct?, note?, category?}` — `share_pct`를 실으면 `market.share_basis`가 반드시 있어야 함(교차검증, 없으면 `422`) |
| `players[].category` | string\|생략 | | 업체 분류 축(자유 문자열, ADR-0039 결정 4) — 노형 계열(SMR)·공급망 섹터(AI 데이터센터) 등 기술별 묶음. 채워지면 업체 표가 축별 소제목 행으로 묶이고 점유율 차트도 축별 막대 그룹으로 나뉜다(Σ 100% 초과 경고도 그룹 단위 판정). 어느 업체에도 없으면 표·차트 모두 기존 평면 렌더를 그대로 쓴다(별도 「계보 분류」 칩 섹션은 더 이상 없음 — 표·차트가 묶이는 순간 같은 정보를 두 번 그리는 것이라 제거됨) |
| `challenges` | array | | 기술 난제 `{title, body}` |
| `related` | object | | 관계 티커/기술 `{prerequisites, derivatives, complements, competitors}`(각 문자열 배열) |
| `market` | object | ✅ | `{history: [{year, size}], forecast: [{year, size}], cagr_pct?, share_basis?, as_of, estimates?}` — `size`는 `{value, currency: USD\|KRW, unit: mn\|bn\|tn}`. `history`(실측)와 `forecast`(예상)는 별개 배열 |
| `market.estimates` | array\|생략 | | 기관별 시장 추정치(ADR-0034 개정) **최대 6건**(초과 시 `422`) — `{institution: ≤40자, year, size, scope?: ≤40자, is_basis?}`. `size`는 `market.history`와 같은 구조 필드(문자열 금지)이고, 배열 내 `size.currency`·`size.unit`·`year`는 전부 동일해야 함(다르면 `422` — 섞이면 막대 길이·배수 비교가 거짓말한다). `scope`만 집계 범위 차이를 적는 **표시용 문자열**. `is_basis: true`(성장 곡선이 채택한 기관)는 배열 내 **최대 1건**(2건 이상 `422`) |
| `sources` | array | ✅ | 출처 `{title, url?}` **최소 1개** |
| `key_points` | array\|생략 | | 핵심 포인트 카드 `{title, body, metrics?}` — `metrics`는 **최대 4개**(초과 시 `422`)이고 각 항목은 `{label: ≤40자, value: ≤40자, change_pct?}`. `value`는 **표시용 문자열**("1.1조원"·"22%")이고 `change_pct`만 숫자(양수=상승·음수=하락 색, `0`도 유효값이라 무표기와 다르다). 그래프를 그리는 수치가 아니므로 문자열이다(ADR-0034) |
| `milestones` | array\|생략 | | 진척 타임라인 `{year: int, actor?, event, status}` — `status`는 `done` \| `in_progress` \| `planned` **3값 enum**(그 밖은 `422`). 구체 단계명은 기술마다 다르므로 `event` 자유 문자열이 담고 색·마커는 이 enum이 정한다 |
| `variants` | array\|생략 | | 계보 비교축(ADR-0034 개정, task#296) **최대 2개**(초과 시 `422`) — `{axis_label: ≤30자, options}`. 축의 이름은 기술마다 다른 자유 문자열("노형"·"회수 방식"·"고체 전해질 계열"). 축을 2개 실으면 **`axis_label`이 서로 달라야 한다**(중복이면 `422`) — 화면이 축마다 표 1개 + 소제목 1개를 렌더하므로 중복은 같은 제목의 표가 나란히 두 개 뜨는 것이 된다 |
| `variants[].options` | array | ✅ | 그 축의 선택지 **최소 2개·최대 6개**(1개 이하면 `422` — 비교가 아니라 서술이므로 축 자체를 생략하고 산문에 쓸 것) — `{name: ≤40자, examples?: 문자열배열 ≤6개, strength?: ≤120자, tradeoff?: ≤120자}`. `examples`·`strength`·`tradeoff`는 전부 **표시용 문자열**(그래프를 그리지 않는다 — ADR-0034). **한 축 안에서 `name`은 서로 달라야 한다**(중복이면 `422`) — 같은 이름의 행이 두 번 그려지면 독자가 서로 다른 두 계열로 읽는다. **`strength`·`tradeoff`는 둘 중 최소 하나가 필수**다(둘 다 결측이면 `422` — 그 행이 이름만 남아 「비교가 아니라 서술」이 된다). 단 **둘 다 요구하지는 않는다** — 한쪽만 아는 계열이 실제로 있어 그때 발행 전체를 `422`로 막는 대가가 이득보다 크다고 판단했다(한쪽만 실은 요청은 `201`) |
| `watch_items` | array\|생략 | | 관찰 체크리스트(ADR-0034 개정, task#296) **최대 5개**(초과 시 `422`) — `{label: ≤60자, detail?: ≤200자, not_signal?: ≤200자}`. `not_signal`은 "이건 진척 신호가 아니다"를 본문과 분리해 적는 표시용 문자열 |
| `composition` | object\|생략 | | **기술 해부** 3축(ADR-0042, task#305) — `{tech?, minerals?, experts?, minerals_share_basis?}`. 세 축은 **자(분모)가 서로 다르다**(필요기술=남은 난제 총량 · 광물=원재료비 · 전문가=인력 병목 총량) — 합쳐 하나로 읽으면 안 되고 화면도 축마다 별도 100% 막대로 그린다. 축은 전부 선택이되 **최소 한 축**은 있어야 한다(`{}`는 `422` — 「해부 없음」의 표현은 `null` 하나여야 하므로) |
| `composition.tech[]` | array\|생략 | | 필요기술 축 **3~7개**(2개 이하·8개 이상 `422`) — `{name: ≤40자, share_pct, rationale: ≤200자, leaders?: 문자열배열 ≤6개}`. `leaders[]`의 모든 이름은 **`players[].name`에 바이트 동일하게 실재**해야 한다(없으면 `422`이고 그 이름이 메시지에 실린다) — 화면이 이름으로 조인해 기술수준·점유율을 끌어오므로 문자열 일치로 조용히 결측시키지 않는다 |
| `composition.minerals[]` | array\|생략 | | 핵심 광물 축 **3~7개** — `{name, share_pct, rationale, top_source_country?: ≤30자, top_source_pct?, used_in?: 문자열배열 ≤6개, producers?: ≤6개}`. `used_in[]`의 모든 이름은 **같은 요청의 `composition.tech[].name`에 바이트 동일하게 실재**해야 한다(없으면 `422`이고 그 이름이 메시지에 실린다) — 해부 화면이 그 이름을 조인 없이 「쓰임」 문구로 렌더하므로 끊긴 참조는 결측 칩이 아니라 *없는 기술을 사실처럼 적은 문구*가 된다. ⚠️ 같은 요청에 `tech` 축이 **없으면** 이 검증은 생략된다(참조 대상 집합 자체가 없어 판정 근거가 없다 — 광물 축만 실은 부분 발행이 합법이므로). 재발행에서 그 상황(직전 판엔 `tech`가 있었는데 이번 판이 광물만 싣는 경우)은 아래 축 소실 `422`가 먼저 막는다. `producers[]`는 `{name: ≤40자, country: ≤30자, ticker?, share_pct?}`로 **`players[]`와 별개 목록**이고 `tech_level`이 없다 — 광산기업에 1~5 성숙 단계는 의미가 없다(ADR-0042 결정 4) |
| `composition.experts[]` | array\|생략 | | 전문가 축 **3~7개** — `{name, share_pct, rationale}`. **업체를 붙이지 않는다** — 붙이면 기술 축의 선도기업과 중복되거나 대학·규제기관이 섞여 축이 무너진다(인력 병목은 특정 회사가 소유한 것이 아니다) |
| `composition.minerals_share_basis` | string\|생략 | | 광물 점유의 기준 문구(≤60자, 예: `"세계 생산량 기준"`) — 어느 `producers[].share_pct`라도 실으면 **필수**(없으면 `422`). *그 광물 세계 생산*의 점유라 `market.share_basis`(그 기술 **시장**의 점유)와 **자가 다르다** |
| `composition.*[].share_pct` | number | ✅ | 그 축 안에서의 지분(%) — **5의 배수만**(`37`·`32.5`는 `422`)이고 **축마다 합이 정확히 100**(`95`·`105`는 `422`). 허위정밀 차단(ADR-0042 결정 3)이며 잔여는 숨기지 말고 **「기타」 항목**으로 명시한다. ⚠️ 5% 그리드는 **이 축 지분에만** 적용된다 — `producers[].share_pct`·`top_source_pct`는 USGS류 *출처 있는* 외부 사실이라 그리드를 강제하지 않는다(반올림하면 오히려 정확도가 깎인다) |
| `composition.*[].rationale` | string | ✅ | 그 지분이 왜 그 몫인지 **1문장**(≤200자, 공백만이면 `422`). 출처가 없는 수치의 유일한 대체 규율 — ADR-0033이 "출처 필수"로 지킨 자리를 이 축에서는 판단 근거가 지킨다. 근거를 못 쓰면 그 항목을 발행하지 않는다(`wrong < missing`) |
| `composition.*[].name` | string | ✅ | 항목명(≤40자) — **한 축 안에서 서로 달라야 한다**(중복이면 `422`). 중복이면 화면이 같은 이름의 행을 두 번 그려 독자가 서로 다른 둘로 읽는다(형제 `variants[].options[].name`과 같은 규율). **다른 축에 같은 이름은 허용**된다 — 축이 서로 독립이므로 「리튬」이 광물 축과 기술 축에 함께 나오는 것은 정당하다 |

`value`(`MoneyValue` — `market.history`/`forecast`/`estimates[].size` 전부 포함)·`cagr_pct`·`share_pct`·`key_points[].metrics[].change_pct`·`composition` 안의 모든 퍼센트 필드(`*[].share_pct`·`producers[].share_pct`·`top_source_pct`)는 `NaN`/`Infinity` 거부(`422`) — 불변 문서 오염 방지. `gap_years`·`category`·`key_points`·`milestones`·`market.estimates`·`variants`·`watch_items`·`composition` 등 선택 필드는 키 생략과 명시적 `null` 모두 허용(`Optional`, task#250 함정 회피) — 단 **재발행에서 그 둘의 뜻이 갈린다**(바로 아래).

#### 생략 vs 명시적 `null` — 재발행의 필드 보존 (task#313)

**선택 5필드 `key_points`·`milestones`·`variants`·`watch_items`·`composition`은 키를 생략하면 직전 판의 값이 보존된다.** 그 컬럼이 `DO UPDATE SET` 목록에서 빠져 갱신 대상이 아니게 되기 때문이다. 지우려면 **명시적 `null`**(`"composition": null`)을 실어야 한다. 신규 slug(직전 판이 없는 첫 발행)에서는 둘 다 결과가 같다(`null` 저장).

나머지 필드는 보존되지 않는다 — `description`·`players`·`challenges`·`related`·`market`·`sources`는 리포트 **본문**이라 생략이 부분 갱신이 아니라 잘못된 발행이므로 보존해 숨기지 않고 그대로 덮어쓴다(`market.estimates`·`players[].category`처럼 JSONB **안에** 중첩된 선택 키도 상위 필드와 함께 치환된다). `published_date`·`created_at`은 **항상** 갱신된다.

⚠️ **그래서 행은 여러 발행 시점의 모자이크가 될 수 있고, 화면의 「YYYY-MM-DD 갱신」은 *본문* 갱신일이다** — 보존된 필드는 그보다 오래된 판의 값일 수 있다(필드별 vintage는 slug당 1행 모델에 저장할 자리가 없다 — ADR-0038). 응답의 `preserved`가 그 사실을 세는 유일한 수단이다.

⚠️ **`composition`의 보존 입도는 필드가 아니라 컬럼 하나다.** `composition`을 실으면 그 필드가 통째 치환되므로, 직전 판에 있던 축(`tech`/`minerals`/`experts`)을 **말없이 빼면 `422`**다(그 축을 함께 다시 싣거나, 정말 지울 때만 `"tech": null`처럼 축에 명시적 `null`). 축 단위 자동 병합은 하지 않는다.

**Response `201`**
```json
{ "ok": true, "slug": "reusable-rocket", "published_date": "2026-08-03", "preserved": [] }
```

`preserved` — 이 요청이 **키를 생략해 보존된** 선택 필드 이름(사전순). 전부 실은 판은 `[]`이고, 예를 들어 `composition`·`watch_items`를 생략했으면 `["composition", "watch_items"]`. 명시적 `null`은 삭제이므로 여기 들어오지 않는다.

**Error `422`** — 미등록 slug · enum 밖 `currency`/`unit`/`milestones[].status` · NaN/Infinity 값 · `sources` 0개 · `key_points[].metrics` 5개 이상 · `market.estimates` 7건 이상 · `market.estimates` 내 `currency`/`unit`/`year` 불일치 · `market.estimates[].is_basis=true` 2건 이상 · `variants` 3개 이상 · `variants[].options` 1개 이하 또는 7개 이상 · `variants[].axis_label` 중복 · 같은 축 안 `variants[].options[].name` 중복 · `variants[].options[]`의 `strength`·`tradeoff` 둘 다 결측 · `watch_items` 6개 이상 · `share_pct` 있고 `share_basis` 없음 · 필수 필드 누락 · `composition` 축 항목 2개 이하 또는 8개 이상 · `composition` 축 `share_pct`가 5의 배수 아님 · `composition` 축 `share_pct` 합 ≠ 100 · `composition.*[].rationale` 공백 · `composition.tech[].leaders[]`가 `players[].name`에 없음 · `composition.minerals[].producers[].share_pct` 있고 `composition.minerals_share_basis` 없음 · `composition: {}`(축 0개) · `composition` 한 축 안의 항목 `name` 중복 · **`composition.minerals[].used_in[]`이 같은 요청의 `composition.tech[].name`에 없음** · **`composition`을 생략해 보존되는 직전 판의 `tech[].leaders`가 새 `players[]`에 없음** · **`composition`을 실었는데 직전 판에 있던 축이 빠짐**(축 소실)

> **에러 봉투가 두 형태다.** pydantic 검증(위 목록 대부분 + `used_in`)은 표준 `{"detail": [{...}]}`(배열)이고, 발행 핸들러가 직전 판을 읽어 판정하는 **보존분 `leaders` 끊김**과 **축 소실** 두 가지는 `HTTPException`이라 `{"detail": "<문자열>"}`이다. 두 문자열 메시지는 어느 이름·어느 축이 문제인지와 해법(그 값을 다시 싣기 / 업체를 `players[]`에 유지하기 / 정말 지울 때의 명시적 `null`)을 담는다. 이 두 판정은 발행 요청당 `SELECT` 1회를 쓴다 — `composition`을 생략했을 때(보존분 검증) 또는 값으로 실었을 때(축 소실 검증)만이고, 명시적 `null`은 읽지 않는다.

---

각 조회 응답의 발행물 행(`report`)은 **발행 요청 필드 전체(위 표) + 서버 부여 필드 2개**로 구성된다 — `id`(내부 PK, 정렬·비교 용도 외 의미 없음)와 `created_at`(그 판이 저장·갱신된 시각, 재발행 시 갱신).

⚠️ **선택 필드의 부재는 `null`이다 — 빈 배열이 아니다. 그리고 `null`과 `undefined`는 저장 위치로 갈린다.**

- **전용 컬럼**(`key_points`·`milestones`·`variants`·`watch_items`·`composition`)은 `SELECT *`가 늘 그 컬럼을 반환하므로 **키는 항상 있고, 미수록이면 값이 `null`**이다. 도입 이전에 발행된 판도 마찬가지다(컬럼이 나중에 생겨도 그 행의 값이 `NULL`일 뿐). 소비자는 `composition == null`을 「아직 해부되지 않음」으로 읽으면 된다.
- **JSONB 안에 중첩된 키**(`market.estimates`·`players[].category`)는 다르다 — 그 키가 스키마에 생기기 **이전**에 발행된 판은 JSONB에 박제된 옛 형태라 **키 자체가 없다**(`undefined`). 이후 발행분은 생략해도 서버가 `null`을 채워 저장하므로 키가 늘 있다.
- 어느 쪽이든 배열 자리의 `null`을 그대로 `.map()`·`.length`에 넘기지 말 것. `metrics`를 생략한 포인트도 `"metrics": null`이다.

**발행된 종만** `key_points`·`milestones`·`variants`·`watch_items`·`market.estimates`가 채워져 있고, `composition`은 ADR-0042 도입 이후 기입분만 있다(미수록은 `null`). 대상 slug이라도 아직 발행되지 않은 종은 **`reports[]`에는 없고 `topics[]`에 있다**(`GET /api/tech-reports`가 등록 정본 목록을 함께 내린다 — 아래 절). 그 slug로 `GET /api/tech-reports/{slug}`를 부르면 `{slug, reports: []}`를 준다(빈 배열이며 `404`가 아니다) — ADR-0044로 대상이 늘어난 직후가 그 상태다. 개수는 발행이 진행될수록 바뀌므로 여기에 박지 않는다.

### `GET /api/tech-reports`

목록 — **기술당 1행**(slug당 최대 1건, 이력 없음 — ADR-0038). 요약본이 아니라 위 발행물 행 **전체**를 반환한다. `published_date`는 최초 발행일이 아니라 **그 기술이 마지막으로 갱신된 날짜**다(재발행 시 이 값도 갱신되고 정렬도 이 값 기준 최신순).

응답은 **서로 다른 두 집합**을 함께 싣는다 — `reports[]`는 *발행물*이고 `topics[]`는 *등록 대상*이다. 둘의 차집합이 「발행 대기」이며, 목록 화면이 그 이름들을 칩으로 보인다(등록됐지만 아직 발행되지 않은 기술이 화면에서 통째로 존재하지 않는 것처럼 보이던 것을 없애기 위한 필드다).

| 필드 | 무엇 |
|---|---|
| `reports[]` | **발행물** — 발행된 기술만. 각 행은 발행 필드 전체 + `id`·`created_at`. `published_date` 최신순. |
| `topics[]` | **등록 정본** — 백엔드 상수 `TECH_TOPICS` 파생(ADR-0044로 15종). `slug`·`name`·`order` 세 키만이고 **발행 여부와 무관**하게 전 종이 실린다. `order` 오름차순. |

⚠️ `topics[]`에는 **발행 여부 플래그가 없다** — 발행 판정은 소비자가 `reports[]`와의 차집합으로 한다. 「발행됐다」를 말하는 숫자를 `reports[]` 하나로 유지해 두 값이 엇갈리지 않게 한 의도적 설계다.

**Auth:** Bearer token 또는 `X-API-Key`

**Response `200`**
```json
{
  "reports": [ { "id": 4, "slug": "smr", "published_date": "2026-08-03", "title": "...", "...": "...", "created_at": "2026-08-03T09:00:00" } ],
  "topics": [ { "slug": "reusable-rocket", "name": "재사용 로켓", "order": 1 }, { "slug": "solid-state-battery", "name": "전고체 배터리", "order": 2 } ]
}
```

---

### `GET /api/tech-reports/index`

**경량 인덱스** — 종목 → 기술 역방향 연결용(ADR-0043). 포트폴리오 「기술 노출」 카드와 종목 상세 헤더의 기술 칩이 소비한다.

산문(`description`·`key_points`·`challenges`·`players` 본문)을 **싣지 않는다** — 소비처는 티커 교차만 필요한데 전 발행물의 전문을 실으면 화면이 수백 KB를 받는다(대상이 늘수록 커진다).

`listed[]`는 그 규칙을 지키면서 「내가 안 가진 업체」 후보 칩(task#323)에 필요한 **축약 필드만** 나른다 — 산문 `note`(실측 최대 507자)·`share_pct`(채움률 9%)·`leader_name`은 **제외**한다. 전문 배열 키인 `players`는 여전히 싣지 않으며, 그 금지는 `test_index_excludes_prose_fields`가 항목·원소 두 수준에서 단언한다.

⚠️ 이 경로는 라우터에서 **`/{slug}`보다 먼저 선언**돼 있다. `slug`가 `Literal`이라 catch-all이 먼저 잡으면 `index`는 등록 slug이 아니어서 **`422`로 죽는다**(다른 라우트로 흘러가지 않는다).

**Auth:** Bearer token 또는 `X-API-Key`

**Response `200`**
```json
{
  "index": [
    {
      "slug": "ai-datacenter-equipment",
      "name": "AI 데이터센터 설비",
      "title": "NERC가 5월 4일 대형부하 Level 3 경보를 낸 뒤...",
      "tickers": ["000660", "005930", "010120", "015760", "028260", "298040"],
      "listed": [
        {
          "ticker": "000660",
          "name": "SK하이닉스",
          "tech_level": 5,
          "gap_years": 0,
          "country": "한국",
          "state_led": false,
          "category": "메모리"
        }
      ],
      "players_total": 25
    }
  ]
}
```

| 필드 | 뜻 |
|---|---|
| `slug` | 기술 slug(`TECH_TOPICS` 등재 slug — 그 밖은 애초에 발행될 수 없다) |
| `name` | 표시명(`TECH_TOPICS`) — `title`은 120자 이내 리드 문장이라 칩 라벨로 못 쓴다 |
| `title` | 그 판의 헤드라인 |
| `tickers` | `players[].ticker`의 **non-null 집합**(정렬·중복 제거) |
| `listed` | 티커 **보유** 업체의 축약 레코드 배열. `[p["ticker"] for p in listed] == tickers`가 **항등으로** 성립한다(ticker 기준 dedupe 후 `tickers` 순서로 세운다) — 한 판에 같은 티커가 두 번 등장해도 갈라지지 않는다. 티커 **없는** 업체(비상장·미기재)는 여기 없고 `players_total`에만 남는다 |
| `listed[].ticker` | 종목 티커(KR 6자리 / 그 외) |
| `listed[].name` | 업체명. 실측 최대 35자 — 소비처는 **말줄임하지 않는다** |
| `listed[].tech_level` | 기술 수준 1~5. ⚠️ **섹터 안에서만 비교 가능**하다(다부문 판은 섹터가 섞여 있다) → 화면은 `category`를 함께 보여 그 사실을 독자에게 넘긴다 |
| `listed[].gap_years` | 선두와의 격차(년). 실측 채움률 **86%**(90/105) — 없으면 `null` |
| `listed[].country` | 소재국 |
| `listed[].state_led` | 국영·국가주도 여부 |
| `listed[].category` | 계보/부문 분류. 실측 채움률 **88%**(92/105) — 없으면 `null`이고 화면은 `Lv<n>`만 쓴다 |
| `players_total` | 업체 **총수**. `players_total - tickers.length`가 곧 화면의 「미상장·미매칭 N개 제외」다 |

**소비처** — 포트폴리오 「기술 노출」 카드가 `tickers`로 노출%를 계산하고, `listed[]`로 **노출>0 기술마다** 보유·관심 둘 다에 없는 업체를 최대 3칩 + 「+N」으로 보인다(정렬 `tech_level↓ → gap_years↑(결측 뒤) → name↑`). 종목 상세 헤더 기술 칩은 `tickers`만 쓴다.

---

### `GET /api/tech-reports/{slug}`

그 기술의 **현재 판 1건**(없으면 빈 배열) — 과거 판은 존재하지 않는다(ADR-0038, 이력 네비게이션 없음).

**Auth:** Bearer token 또는 `X-API-Key`

**Path Parameter:** `slug` — `422` if 미등록

**Response `200`**
```json
{ "slug": "smr", "reports": [ { "id": 4, "published_date": "2026-08-03", "title": "...", "...": "...", "created_at": "2026-08-03T09:00:00" } ] }
```

---

## Batches (자동 배치 현황·스케줄)

### `GET /api/batches`

자동 배치(36종) 현황 조회. 각 배치의 메타데이터 + 다음 실행 시각 + 최근 실행 로그를 반환하며, 편집 가능한 배치에는 현재 스케줄 스펙도 포함한다. 세션 판정 거래소가 등록된 배치(`daily_report_kr`·`daily_report_us`)는 `exchange` 필드를 가지며, 그 배치의 스케줄 스펙에 `skip_holidays: true`를 설정하면 세션 판정일이 해당 거래소 휴장일일 때 실행을 건너뛴다(아래 PUT 참조).

> 일일 리포트는 시장별로 `daily_report_kr`(기본 20:30 KST, KR 종목)·`daily_report_us`(기본 07:00 KST, US 종목) 2종으로 분리되어 있다(단일 `daily_report`는 더 이상 존재하지 않음). 실적·월간 지표도 같은 방식으로 시장별 분리됨: 실적은 `earnings_kr`(KR Top2)·`earnings_us`(M7), 월간 지표는 `monthly_kr`(KR 수출)·`monthly_us`(FRED 경제지표). 단일 `earnings_refresh`/`monthly_refresh`는 더 이상 존재하지 않는다. 매크로 신호 수집 `macro_signals_fetch`(매일 06:00 KST, `market="US"` — FRED 출처)는 수동 트리거 `POST /api/market/refresh-macro-signals`를 갖는다. KR 업종 모멘텀 수집 `kr_sector_fetch`(매일 16:00 KST, `market="KR"`)는 수동 트리거 `POST /api/analysis/sector/refresh-kr`를 갖는다. DART 공시 피드 수집 `disclosure_fetch`(매일 07:30 KST, `market="KR"`)는 수동 트리거 `POST /api/report/disclosures/refresh`를 갖는다. 내부자·5%지분 공시 신호 수집 `insider_fetch`(매일 07:45 KST, `market="KR"` — DART 출처)는 수동 트리거 `POST /api/report/insider-trades/refresh`를 갖는다. 배당 수집 `dividend_fetch`(`market="공통"`, 매주 일 05:00 KST, US=yfinance/KR=DART alotMatter)는 수동 트리거 `POST /api/stocks/dividends/refresh`를 갖는다. 환율 수집 `fx_fetch`(매일 06:40 KST, `market="공통"` — 교차통화·다시장 소비)는 수동 트리거 `POST /api/market/refresh-fx`를 가지며, 이 배치가 없으면 `market_cache`의 `fx` 키를 갱신하는 주체가 없어 포트폴리오 KRW 환산이 무기한 stale해진다(요청경로 증분은 시장지표 탭을 열어야 돌고, `get_or_refresh`의 ttl은 저장값에 걸리지 않는다). 메모리 현물가 수집 `memory_spot_fetch`(매일 19:40 KST, `market="공통"`, 출처 DRAMeXchange)는 수동 트리거 `POST /api/market/refresh-memory-spot`을 가지며, 1년 이력 백필 `POST /api/market/backfill-memory-spot`의 실행도 같은 id로 기록한다(payload `backfill: true`).

**Auth:** Bearer token 필요

**Response `200`** — 배치 객체 배열
```json
[
  {
    "id": "daily_digest",
    "label": "일일 다이제스트",
    "category": "report",
    "market": "공통",
    "source": ["보유종목 다이제스트 집계"],
    "usage": ["다이제스트 탭"],
    "editable": true,
    "timezone": "Asia/Seoul",
    "scheduler_job_id": "daily_digest",
    "manual_endpoint": "/api/digest/generate-all",
    "trigger_kinds": ["auto", "manual"],
    "exchange": null,
    "next_run": "2026-06-08T08:00:00+09:00",
    "recent_runs": [],
    "schedule": { "enabled": true, "type": "daily", "time": "08:00" }
  },
  {
    "id": "daily_report_kr",
    "label": "일일 리포트 생성(국내)",
    "category": "report",
    "market": "KR",
    "source": ["키움", "KIS", "Naver", "FnGuide"],
    "usage": ["리포트 탭"],
    "editable": true,
    "timezone": "Asia/Seoul",
    "scheduler_job_id": "daily_report_kr",
    "manual_endpoint": null,
    "trigger_kinds": ["auto", "manual"],
    "exchange": "XKRX",
    "next_run": "2026-09-16T20:30:00+09:00",
    "recent_runs": [],
    "schedule": {
      "enabled": true, "type": "weekly",
      "days": ["mon", "tue", "wed", "thu", "fri"], "time": "20:30",
      "skip_holidays": true
    }
  }
]
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `market` | string | 배치 분류: `"KR"`(국내) \| `"US"`(해외) \| `"공통"`. 출처국 기준이라 FRED 경제지표(`monthly_us`)는 해외로 분류(ADR-0013) |
| `source` | string[] | 배치가 데이터를 fetch하는 출처(예: `["키움", "KIS", "Naver"]`). 소비 UI인 `usage`와 반대 방향(fetch vs. 사용처) |
| `editable` | boolean | 스케줄 편집 가능 여부 |
| `timezone` | string | 잡 타임존(편집 불가 고정값). 편집 가능 배치에만 존재 |
| `exchange` | string \| null | 세션 판정 거래소(`"XKRX"` \| `"XNYS"`). 등록된 배치(`daily_report_kr`·`daily_report_us`)만 `schedule.skip_holidays`를 켤 수 있다. 없으면 `null` |
| `schedule` | object \| null | 현재 스케줄 스펙(저장값 없으면 기본 스펙). 편집 불가 배치(`consensus`)는 `null`. 선택 필드 `skip_holidays`(bool)가 켜져 있으면 세션 판정일이 `exchange` 거래소 휴장일일 때 실행을 건너뛴다 |
| `recent_runs` | object[] | 그 배치의 최근 실행 로그(최신순, 최대 20건). 각 항목: `id`·`job_id`·`trigger`(`"auto"` \| `"manual"`)·`status`(`"running"` \| `"success"` \| `"partial"` \| `"skipped"` \| `"failed"`)·`started_at`·`finished_at`(string \| null)·`error`(string \| null — **admin에게만** 내용을 준다. 그 외 사용자는 실패한 실행도 항상 `null`이니 실패 여부는 `status`로 판단)·`payload`(object \| null) |

> 편집 불가 배치 `consensus`에는 `editable`/`timezone`/`schedule` 관련 필드가 없거나 `schedule: null`이다. `skip_holidays`가 켜진 배치는 `schedule_desc`에도 "· 휴장일 건너뜀" 접미가 붙는다(예: `"매주 월,화,수,목,금 20:30 · 휴장일 건너뜀"`).

**`recent_runs[].payload`**: 그 실행이 무엇을 대상으로 했는지(선택, nullable) — 대부분의 배치는 `null`이고, 현재는 `cowork_enrich_nightly`만 쏜 ticker 목록을 채운다(아래는 admin이 받는 예시 — 그 외 사용자는 `error`가 `null`):
```json
{
  "id": 1042,
  "job_id": "cowork_enrich_nightly",
  "trigger": "auto",
  "status": "partial",
  "started_at": "2026-09-17T02:00:03+09:00",
  "finished_at": "2026-09-17T02:00:04+09:00",
  "error": "미갱신 1종목: 005930",
  "payload": { "tickers": ["AAPL", "005930"], "chunk": 5, "model": "opus" }
}
```
`cowork_enrich_nightly`의 `status`/`error`는 **접수 시점 값이 아니라 사후 대조를 거친 최종값**일 수 있다 — 다음날 08:00 배치 `cowork_enrich_verify`가 이 `payload.tickers`를 `tickers.enriched_at`과 대조해 실제 갱신 여부(success/partial/failed)로 이 run 행의 `status`/`error`를 직접 다시 쓴다(02:00~08:00 사이에는 「접수됨」 상태 그대로 보인다).

---

### `GET /api/batches/fomc-coverage`

FOMC 정책결정일 하드코딩 목록(`calendar._FOMC_DATES`)의 커버리지 상태. 배치 허브가 소진 임박 시 '갱신 필요' 경고를 띄우는 데 쓴다(FOMC 날짜 자동 크롤 없이 무음 미표시 방지, ADR/CONCERNS §7). FOMC는 배치가 아니라 하드코딩 목록이라 `GET /api/batches` 배열에 넣지 않고 별도 엔드포인트로 분리(배열 reshape 회피).

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "last_date": "2027-12-08",
  "months_left": 17.2,
  "needs_update": false,
  "threshold_months": 6
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `last_date` | string | `_FOMC_DATES`의 마지막(최신) 날짜 = 커버리지 소진일 |
| `months_left` | float | 오늘부터 `last_date`까지 개월수(소진되면 음수) |
| `needs_update` | boolean | `months_left < threshold_months`이면 `true` — 프론트는 이때만 경고 표시 |
| `threshold_months` | int | 경고 임계(기본 6개월) |

---

### `GET /api/batches/{job_id}/schedule`

편집 가능한 배치의 스케줄 스펙 조회. 저장값이 없으면 해당 배치의 기본 스펙을 반환한다.

**Auth:** Bearer token 필요

**Response `200`** — 스케줄 스펙(아래 PUT의 스펙 스키마와 동일)

**Error `404`** — 알 수 없는 `job_id` 또는 편집 불가 배치(`consensus`)

---

### `PUT /api/batches/{job_id}/schedule`

편집 가능한 배치의 스케줄 스펙 저장 후 즉시 리스케줄.

**Auth:** admin 권한 필요

**Request Body** — 스케줄 스펙. `type`에 따라 필드가 달라진다.

| `type` | 추가 필드 | 예시 |
|--------|-----------|------|
| `"daily"` | `time` | `{"enabled": true, "type": "daily", "time": "08:00"}` |
| `"weekly"` | `days`, `time` | `{"enabled": true, "type": "weekly", "days": ["mon","fri"], "time": "08:00"}` |
| `"monthly"` | `day_of_month`, `time` | `{"enabled": true, "type": "monthly", "day_of_month": 1, "time": "02:00"}` |
| `"interval"` | `every_minutes`, `start_hour`, `end_hour` | `{"enabled": true, "type": "interval", "every_minutes": 10, "start_hour": 9, "end_hour": 15}` |

| 필드 | 타입 | 설명 |
|------|------|------|
| `enabled` | boolean | 스케줄 활성화 여부(필수) |
| `type` | string | `"daily"` \| `"weekly"` \| `"monthly"` \| `"interval"` |
| `time` | string | `"HH:MM"` (daily/weekly/monthly) |
| `days` | string[] | weekly: `mon`~`sun`의 비공집 부분집합 |
| `day_of_month` | int | monthly: 1~31 |
| `every_minutes` | int | interval: ≥ 5 |
| `start_hour` / `end_hour` | int | interval: 0~23, `start_hour ≤ end_hour` |
| `skip_holidays` | boolean | 선택. `true`면 세션 판정일이 배치의 `exchange` 거래소 휴장일일 때 실행을 건너뛰고 `job_runs`에 `skipped`로 남긴다(루틴 fire도 안 나감). `exchange`가 등록되지 않은 배치에 `true`를 보내면 422 |

> 타임존은 배치별 고정값(편집 불가). `us_rankings_fetch`만 `America/New_York`, 나머지는 `Asia/Seoul`.
> `skip_holidays`가 유효한 배치는 현재 `daily_report_kr`(`exchange: "XKRX"`)·`daily_report_us`(`exchange: "XNYS"`)뿐이다. 생략하거나 `false`로 보내면 기존과 동일하게 동작(하위호환).

**Response `200`** — 저장된 스케줄 스펙 그대로 반환

**Error `400`** — 스펙 검증 실패(잘못된 `type`/`time`/`days`/`day_of_month`/`every_minutes`/시간 범위 등)
**Error `404`** — 알 수 없는 `job_id` 또는 편집 불가 배치(`consensus`)
**Error `422`** — `skip_holidays: true`인데 해당 배치에 등록된 `exchange`가 없음

---

## Calendar (이벤트 캘린더)

### `GET /api/calendar`

보유종목·관심종목의 실적 발표일·배당락일 조회. 데이터는 yfinance에서 수집하며 DB(`calendar_cache`)에 캐싱.

**Auth:** Bearer token 필요

**Query Parameter**

| 파라미터 | 타입 | 필수 | 설명 |
|---------|------|------|------|
| `month` | string | ✅ | 조회할 월 (`YYYY-MM` 형식, 예: `2026-05`) |

**Response `200`**
```json
{
  "events": [
    {
      "date": "2026-05-20",
      "ticker": "AAPL",
      "name": "애플",
      "type": "earnings",
      "stock_type": "holding"
    },
    {
      "date": "2026-05-09",
      "ticker": "MSFT",
      "name": "마이크로소프트",
      "type": "dividend",
      "stock_type": "watchlist"
    },
    {
      "date": "2026-05-26",
      "ticker": "MARKET",
      "name": "Memorial Day",
      "type": "holiday_us",
      "stock_type": "market"
    }
  ]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `date` | string | 이벤트 날짜 (`YYYY-MM-DD`) |
| `ticker` | string | 종목 코드 |
| `name` | string | 종목명 또는 공휴일명 |
| `type` | string | `"earnings"` \| `"dividend"` \| `"agm"` \| `"econ"` \| `"holiday_us"` \| `"holiday_kr"` |
| `stock_type` | string | `"holding"` \| `"watchlist"` \| `"market"` |

> **실적 발표일(earnings):** US+KR 모두 커버. yfinance `t.calendar['Earnings Date']`에서 수집하며, KR 종목은 `.KS`(KOSPI) / `.KQ`(KOSDAQ) 접미사를 붙인 심볼(`yf.Ticker(f"{ticker}.{exchange}")`)로 조회해 미래 날짜만 필터링한다.
>
> **배당락일(dividend):** US 종목은 `t.calendar['Ex-Dividend Date']`의 확정 ex-date 사용. 과거 추정 방식(4회 평균 간격)은 더 이상 사용하지 않음.
>
> **경제지표 발표일(econ):** FRED `/fred/releases/dates`에서 수집한 주요 US 경제지표 발표 일정(CPI·고용보고서·GDP·PPI). `ticker="FRED"`, `stock_type="market"`. `FRED_API_KEY` 미설정 시 FRED 항목은 비어 있음. **FOMC 정책결정일**도 같은 `type="econ"` 이벤트로 포함(`ticker="FOMC"`, `name="FOMC 정책결정"`); 정적 목록(`_FOMC_DATES`, ~2027-12 커버)에서 제공되어 `FRED_API_KEY` 없이도 항상 노출됨.
>
> **주주총회(agm):** KR 보유·관심 종목의 주총 개최일(`stock_disclosures.meeting_date`). `disclosure_fetch` 배치(매일 07:30 KST)가 사전 수집한 저장값만 읽음(요청 시 라이브 DART 호출 없음).

**Error `422`** — `month` 파라미터가 `YYYY-MM` 형식이 아닌 경우

---

### `DELETE /api/calendar/cache`

특정 월의 캘린더 캐시를 삭제합니다. 다음 `GET /api/calendar` 요청 시 yfinance에서 재수집합니다.

**Auth:** Bearer token 필요

**Query Parameter**

| 파라미터 | 타입 | 필수 | 설명 |
|---------|------|------|------|
| `month` | string | ✅ | 초기화할 월 (`YYYY-MM` 형식) |

**Response `200`**
```json
{ "cleared": "2026-05" }
```

**Error `422`** — `month` 파라미터가 `YYYY-MM` 형식이 아닌 경우

---

## Digest (일일 다이제스트)

### `GET /api/digest/latest`

가장 최근 생성된 다이제스트 조회.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "date": "2026-05-23",
  "generated_at": "2026-05-23T08:00:00+09:00",
  "portfolio_summary": { "total_value_krw": 12345678, "daily_change_pct": 1.2, "daily_change_krw": 145000 },
  "stocks": [ { "ticker": "AAPL", "change_pct": -0.8 } ],
  "events_7d": [ { "ticker": "005930", "event_type": "earnings", "date": "2026-05-28", "days_until": 5 } ],
  "anomalies": [ { "ticker": "TSLA", "change_pct": 7.3 } ],
  "disclosures": [
    { "ticker": "005930", "rcept_dt": "20260522", "report_nm": "주요사항보고서(유상증자결정)",
      "pblntf_ty": "B", "corp_name": "삼성전자", "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=..." }
  ],
  "insider_trades": [
    { "ticker": "005930", "direction": "buy", "net_shares": 12000, "count": 3 }
  ],
  "news": [
    { "ticker": "AAPL", "title": "종목 관련 기사 제목", "link": "https://...",
      "publisher": "매체명", "published_at": "2026-05-23 09:22" }
  ]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `disclosures[]` | array | 보유 KR 종목의 최근 DART 공시 피드(`stock_disclosures`에서 읽음). Cowork 코멘터리 `recent_disclosures`와 무관 |
| `insider_trades[]` | array | 보유 KR 종목 중 내부자·5%지분 순매수/순매도 신호가 있는 종목(`stock_insider_trades` 윈도 집계). neutral(신호 없음)은 제외. 각 항목 `{ "ticker", "direction": "buy"\|"sell", "net_shares"(부호 보존), "count" }` |
| `news[]` | array | 보유+관심 종목의 최근 뉴스. 스냅샷(`snapshots.data.news`)에서 종목당 최신 2건만 읽음(라이브 스크레이프 없음). 스냅샷 없거나 news 비면 그 종목은 제외 |

**Error `404`** — 아직 생성된 다이제스트 없음

---

### `POST /api/digest/generate`

다이제스트 즉시 생성 (동기). 응답 형태는 `GET /api/digest/latest`와 동일(`disclosures`·`insider_trades`·`news` 포함).

**Auth:** Bearer token 필요


### `POST /api/digest/generate-all`

전체 holding 사용자의 일일 다이제스트를 생성하고 텔레그램으로 전송 (스케줄러 `_run_digest`와 동일 로직의 수동 트리거). `daily_digest` job_run으로 기록된다.

**Auth:** admin 권한 필요 (403 if not admin)

**Response `200`**
```json
{
  "ok": true,
  "users": 5
}
```

---

## Market (시장 지표)

### `GET /api/market/treasury`

미국 국채 금리 (2년, 10년). Supabase `market_cache`에서 읽고 없으면 yfinance 조회.

**Auth:** Bearer token 필요

**Response `200`**
```json
{ "us2y": 4.85, "us10y": 4.42 }
```

---

### `GET /api/market/fx`

주요 환율 (yfinance).

**Auth:** Bearer token 필요

**Response `200`**
```json
{ "usd_krw": 1380.5, "usd_jpy": 156.2, "eur_usd": 1.082 }
```

---

### `GET /api/market/vix`

VIX 공포지수.

**Auth:** Bearer token 필요

**Response `200`**
```json
{ "value": 18.4, "label": "보통" }
```

---

### `GET /api/market/commodities`

주요 원자재 가격.

**Auth:** Bearer token 필요

**Response `200`**
```json
{ "gold": 2345.6, "wti": 78.3, "copper": 4.52 }
```

---

### `GET /api/market/econ-indicators`

경제지표 (FRED API). `FRED_API_KEY` 환경변수 필요.

**Auth:** Bearer token 필요

**Response `200`**
```json
{ "cpi_yoy": 3.2, "unemployment": 3.9 }
```

---

### `GET /api/market/m7-earnings`

M7 빅테크 최근 실적 요약.

**Auth:** Bearer token 필요

**Response `200`** — 종목 배열 (각 항목: ticker, eps_actual, eps_estimate, surprise_pct 등)

---

### `GET /api/market/kr-top2-earnings`

삼성전자·SK하이닉스 최근 실적 요약.

**Auth:** Bearer token 필요

**Response `200`** — 종목 배열

---

### `GET /api/market/kr-exports`

한국 수출 지표. `KITA_API_KEY`(관세청 API) 미설정 시 UN Comtrade 공개 API 폴백.

**Auth:** Bearer token 필요

**Response `200`** — 월별 수출 데이터 객체

---

### `GET /api/market/macro-signals`

FRED 매크로 신호 4종 시계열 + 핵심 신호 플래그. `market_cache`에 저장된 값만 반환하며 요청 경로에서 라이브 FRED 호출은 없다(데이터는 `macro_signals_fetch` 일배치/수동 refresh가 채운다). 저장값이 없으면 각 시리즈는 빈 배열, `signals`는 `{}`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "yield_curve": [{ "date": "2026-06-13", "value": 0.32 }],
  "hy_spread":   [{ "date": "2026-06-13", "value": 3.18 }],
  "m2":          [{ "date": "2026-05-01", "value": 21800.0 }],
  "fed_funds":   [{ "date": "2026-06-13", "value": 4.33 }],
  "signals": {
    "inverted": false,
    "credit_stress": false,
    "yield_curve_latest": 0.32,
    "hy_spread_latest": 3.18
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `yield_curve` | object[] | 10Y-2Y 국채 금리차(FRED `T10Y2Y`, 일간 %p). `value<0`이면 수익률곡선 역전 |
| `hy_spread` | object[] | ICE BofA US HY OAS(FRED `BAMLH0A0HYM2`, 일간 %). 급확대 시 신용 스트레스 |
| `m2` | object[] | M2 통화량(FRED `M2SL`, 월간 십억달러) |
| `fed_funds` | object[] | 연방기금 실효금리(FRED `DFF`, 일간 %) |
| `signals.inverted` | boolean \| null | 최신 금리차 `<0`(침체 경고). 시리즈 없으면 `null` |
| `signals.credit_stress` | boolean \| null | 최신 HY 스프레드 `≥5.0%`(신용 스트레스 임계). 시리즈 없으면 `null` |
| `signals.yield_curve_latest` | number \| null | 최신 금리차 값 |
| `signals.hy_spread_latest` | number \| null | 최신 HY 스프레드 값 |

각 시계열 항목은 `{ "date": "YYYY-MM-DD", "value": number }` 형태.

---

### `GET /api/market/business-formation`

FRED 신규 창업 신청(Business Formation Statistics) 2개 부문(정보·전문/과학/기술서비스) 월별 시계열 + 3개월 이동평균(3MA). `market_cache`에 저장된 값만 반환하며 요청 경로에서 라이브 FRED 호출은 없다(데이터는 `business_formation_fetch` 일배치/수동 refresh가 채운다). ⚠️ 창업 **신청** 건수이며 실제 창업 여부와는 다르다. 저장값이 없으면 각 부문의 `history`/`ma3`는 빈 배열, `latest_*`·`prev_raw`는 `null`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "information": {
    "history": [{ "date": "2026-05-01", "value": 4200.0 }],
    "ma3": [{ "date": "2026-05-01", "value": 4150.33 }],
    "latest_raw": 4200.0,
    "latest_ma3": 4150.33,
    "latest_date": "2026-05-01",
    "prev_raw": 4080.0
  },
  "professional": {
    "history": [{ "date": "2026-05-01", "value": 12500.0 }],
    "ma3": [{ "date": "2026-05-01", "value": 12310.67 }],
    "latest_raw": 12500.0,
    "latest_ma3": 12310.67,
    "latest_date": "2026-05-01",
    "prev_raw": 12200.0
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `information` | object | 정보 부문(NAICS 51, FRED `BABANAICS51SAUS`) |
| `professional` | object | 전문·과학·기술서비스 부문(NAICS 54, FRED `BABANAICS54SAUS`) |
| `*.history` | object[] | 월별 원계열(계절조정, `{ "date": "YYYY-MM-DD", "value": number }`) |
| `*.ma3` | object[] | 원계열의 3개월 단순이동평균(앞 2개월은 값 부족으로 제외) |
| `*.latest_raw` | number \| null | 최신 원계열 값 |
| `*.latest_ma3` | number \| null | 최신 3MA 값 |
| `*.latest_date` | string \| null | 최신 관측월 |
| `*.prev_raw` | number \| null | 전월 원계열 값(전월대비 계산용) |

---

### `GET /api/market/labor-surveys`

미국 고용 조사 2종의 월별 시계열 + 최신값 + 12개월 전 대비 변화. 기업조사(`establishment`, FRED `PAYEMS` 비농업 임금근로자)와 가계조사(`household`, FRED `CE16OV` 16세 이상 취업자)는 같은 고용 규모를 서로 다른 방법론으로 재는 별개 시계열이라(가계=자영업·농업 포함, 기업=재직 복수면 중복집계) 절대 수준 차는 상시 존재하며 그 자체로 신호가 아니다 — 같은 기간 증감 부호가 갈리는 추이의 발산이 신호다. `market_cache`에 저장된 값만 반환하며 요청 경로에서 라이브 FRED 호출은 없다(데이터는 `labor_surveys_fetch` 일배치/수동 refresh가 채운다). 저장값이 없으면 각 조사의 `history`는 빈 배열, `latest`·`latest_date`·`change_12m`은 `null`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "establishment": {
    "history": [{ "date": "2026-05-01", "value": 158858.0 }],
    "latest": 158858.0,
    "latest_date": "2026-05-01",
    "change_12m": 1858.0
  },
  "household": {
    "history": [{ "date": "2026-05-01", "value": 162720.0 }],
    "latest": 162720.0,
    "latest_date": "2026-05-01",
    "change_12m": 620.0
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `establishment` | object | 기업조사(FRED `PAYEMS`, 계절조정·천 명) |
| `household` | object | 가계조사(FRED `CE16OV`, 계절조정·천 명) |
| `*.history` | object[] | 월별 시계열(`{ "date": "YYYY-MM-DD", "value": number }`) |
| `*.latest` | number \| null | 최신 값 |
| `*.latest_date` | string \| null | 최신 관측월 |
| `*.change_12m` | number \| null | 최신값 − 12개월 전 값(날짜 매칭, 결손 시 `null`) |

---

### `GET /api/market/trimmed-inflation`

미국 절사평균 물가 4종의 월별 시계열, YoY % 단위로 통일. 코어 PCE(`core_pce`, FRED `PCEPILFE`)·헤드라인 PCE(`headline_pce`, FRED `PCEPI`)는 지수라 응답에서 YoY %로 파생하고, Dallas Fed 절사평균(`dallas_trimmed`, FRED `PCETRIM12M159SFRBDAL`)·Cleveland Fed 16% 절사평균(`cleveland_trimmed`, FRED `TRMMEANCPIM159SFRBCLE`)은 FRED가 이미 YoY %로 발행해 원값 그대로 노출한다(두 번 YoY 적용 안 함). 코어는 *식품·에너지라는 정해진 범주*를 항상 빼고, 절사평균은 *그 달에 극단이었던 품목*을 그때그때 빼는 서로 다른 방법론이다 — 코어가 오르는데 절사평균이 안 오르면 소수 품목 탓이라는 해석이 나온다. `market_cache`에 저장된 값만 반환하며 요청 경로에서 라이브 FRED 호출은 없다(데이터는 `trimmed_inflation_fetch` 일배치/수동 refresh가 채운다). 저장값이 없으면 각 계열의 `history`는 빈 배열, `latest`·`latest_date`는 `null`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "core_pce": {
    "history": [{ "date": "2026-05-01", "value": 2.72 }],
    "latest": 2.72,
    "latest_date": "2026-05-01"
  },
  "headline_pce": {
    "history": [{ "date": "2026-05-01", "value": 2.64 }],
    "latest": 2.64,
    "latest_date": "2026-05-01"
  },
  "dallas_trimmed": {
    "history": [{ "date": "2026-05-01", "value": 2.9 }],
    "latest": 2.9,
    "latest_date": "2026-05-01"
  },
  "cleveland_trimmed": {
    "history": [{ "date": "2026-05-01", "value": 3.1 }],
    "latest": 3.1,
    "latest_date": "2026-05-01"
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `core_pce` | object | 코어 PCE(FRED `PCEPILFE`, 지수→YoY % 파생) |
| `headline_pce` | object | 헤드라인 PCE(FRED `PCEPI`, 지수→YoY % 파생) |
| `dallas_trimmed` | object | Dallas Fed 절사평균 PCE(FRED `PCETRIM12M159SFRBDAL`, 원천 YoY %) |
| `cleveland_trimmed` | object | Cleveland Fed 16% 절사평균 CPI(FRED `TRMMEANCPIM159SFRBCLE`, 원천 YoY %) |
| `*.history` | object[] | 월별 시계열(`{ "date": "YYYY-MM-DD", "value": number }`), 4종 모두 단위는 YoY % |
| `*.latest` | number \| null | 최신 YoY % 값 |
| `*.latest_date` | string \| null | 최신 관측월 |

---

### `GET /api/market/indices`

글로벌 주요 지수(S&P 500·KOSPI·KOSDAQ) 최근 시계열 + S&P 500 Shiller CAPE 밸류에이션. `market_cache`에 저장된 값만 반환하며 요청 경로에서 라이브 외부 호출은 없다(데이터는 `indices_fetch` 일배치가 채운다). 저장값이 없으면 `indices`는 `{}`, `valuation`은 `{}`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "indices": {
    "gspc":  { "current": 7354.02, "change_pct": -0.05, "history": [{ "date": "2026-06-26", "value": 7354.02 }] },
    "ks11":  { "current": 2780.5,  "change_pct":  0.12, "history": [{ "date": "2026-06-26", "value": 2780.5  }] },
    "kq11":  { "current":  910.3,  "change_pct": -0.30, "history": [{ "date": "2026-06-26", "value":  910.3  }] },
    "sox":   { "current": 11044.97, "change_pct": -3.99, "history": [{ "date": "2026-10-22", "value": 11044.97 }] }
  },
  "valuation": {
    "sp500_cape": { "current": 40.7, "mean": 17.39, "median": 16.1, "min": 4.78, "max": 44.19 }
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `indices.gspc` | object | S&P 500 (`^GSPC`, yfinance) |
| `indices.ks11` | object | KOSPI (`^KS11`, yfinance) |
| `indices.kq11` | object | KOSDAQ (`^KQ11`, yfinance) |
| `indices.sox` | object | 필라델피아 반도체지수 (`^SOX`, yfinance) — 시장지표 탭 「반도체」 카드에서만 쓰고 「주요 지수」 카드는 `gspc`·`ks11`·`kq11`만 표시한다 |
| `indices.*.current` | number \| null | 최신 종가 |
| `indices.*.change_pct` | number \| null | 전일 대비 등락률(%) |
| `indices.*.history` | object[] | 최근 90일 종가 시계열(`{ "date": "YYYY-MM-DD", "value": number }`) |
| `valuation.sp500_cape` | object | S&P 500 Shiller CAPE(PER10) — multpl.com 스크래핑 |
| `valuation.sp500_cape.current` | number \| null | 최신 CAPE 값 |
| `valuation.sp500_cape.mean` | number | 장기 평균 |
| `valuation.sp500_cape.median` | number | 장기 중앙값 |
| `valuation.sp500_cape.min` | number | 역사적 최솟값 |
| `valuation.sp500_cape.max` | number | 역사적 최댓값 |

---

### `GET /api/market/semiconductor`

DRAMeXchange 메모리 현물가(6분류) 저장값 + 품목별 이력. `market_cache`(키 `memory_spot`)에 저장된 값만 반환하며 요청 경로에서 외부 호출은 없다(`memory_spot_fetch` 일배치와 백필이 채운다). 저장값이 없으면 `{"categories": [], "fetched_at": null}`. `items`는 각 분류의 **가장 최신 소스 목록에 있는 품목만** 싣는다 — 소스에서 빠진 단종 품목과 옛 아카이브 스냅샷에만 있던 품목은 이력만 저장하고 응답에서 제외한다(다시 목록에 오르면 이력이 이어진 채 노출).

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "categories": [
    {
      "key": "dram_spot",
      "label": "DRAM 현물",
      "updated_at": "2026-10-22",
      "items": [
        {
          "id": "dram:475",
          "name": "DDR5 16Gb (2Gx8) 4800/5600",
          "avg": 6.12,
          "high": 7.2,
          "low": 5.0,
          "change_pct": 0.33,
          "history": [{ "date": "2026-10-21", "value": 6.1 }, { "date": "2026-10-22", "value": 6.12 }]
        }
      ]
    }
  ],
  "fetched_at": "2026-10-22T10:40:03+00:00"
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `categories` | object[] | 가격이 있는 분류만, 고정 순서: `dram_spot`(DRAM 현물)·`module`(모듈)·`flash`(Flash)·`gddr`(GDDR)·`wafer`(웨이퍼)·`memory_card`(메모리카드) |
| `categories[].updated_at` | string | 그 분류의 **소스 갱신일**(`YYYY-MM-DD`). 분류마다 다르다 — DRAM 현물만 매일 갱신되고 나머지는 며칠 전 날짜일 수 있다 |
| `categories[].items[].id` | string | `<item>:<type>` 복합키(DRAMeXchange History 링크의 `item`·`type`). `type` 단독은 분류 간 충돌하므로 복합키가 정본이다 |
| `categories[].items[].name` | string | 소스 표기 품목명. 시기마다 표기가 달라질 수 있어(`DDR5 16G`↔`DDR5 16Gb`) 식별은 `id`로 한다 |
| `categories[].items[].avg` · `high` · `low` | number \| null | 세션 평균·최고·최저가(USD, 소스 표기 그대로). 비유한값은 `null` |
| `categories[].items[].change_pct` | number \| null | 소스가 주는 등락률(%) |
| `categories[].items[].history` | object[] | `{ "date": "YYYY-MM-DD", "value": number }` 날짜 오름차순·날짜 중복 없음. 값은 `avg`이고 날짜는 **소스 갱신일** 기준(조회일이 아니다). 백필 전·신규 품목은 짧거나 `[]` |
| `fetched_at` | string \| null | 마지막 저장 시각(ISO). 저장값이 없으면 `null` |

---

### `POST /api/market/refresh-memory-spot`

메모리 현물가 수동 갱신(DRAMeXchange 홈 fetch → 파싱 → 저장값에 병합). 분류 단위로 직전값을 보존한다 — fetch 예외·빈 응답이면 저장을 생략하고, 일부 분류만 파싱되면 그 분류만 갱신한다. 실행이력은 일배치와 동일한 `memory_spot_fetch` id로 기록한다(`partial`/`skipped`는 비-success로 기록).

**Auth:** admin 권한 필요

**Response `200`**
```json
{ "status": "updated", "detail": "success", "categories": 6, "items": 23 }
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `status` | string | `updated`(저장됨) \| `skipped`(예외·빈 응답으로 저장 생략, 직전값 유지) |
| `detail` | string | `success`(6분류 전부 갱신) \| `partial`(일부 분류 누락, 그 분류는 직전값 유지) \| `skipped` |
| `categories` | integer | 응답 시점 저장값의 분류 수(`skipped`면 직전 저장값 기준) |
| `items` | integer | 같은 저장값에서 현재 목록에 있는 품목 수 합(이력만 보존된 단종 품목 제외) |

---

### `POST /api/market/backfill-memory-spot`

메모리 현물가 최근 1년 이력 백필. 인터넷 아카이브(Wayback) CDX에서 일 단위 스냅샷을 나열해 요청 간 5초 간격(인터넷 아카이브 레이트리밋 아래)으로 받고 연결 실패는 60초 뒤 1회 재시도해 같은 파서·병합 경로로 저장값에 합친다. 1년치(~134건)에 10분 남짓 걸리므로 `BackgroundTasks`로 돌리고 즉시 응답한다(Cloudflare 100초 제한 회피). 같은 날짜는 덮어써 재실행해도 이력이 늘지 않는다(멱등). 단일 비행 — 이미 돌고 있으면 새로 시작하지 않는다. 결과는 `job_runs`(`memory_spot_fetch`, payload `{backfill: true, snapshots: 병합 수, skipped: 건너뛴 수}`)에 `success`/`partial`(일부 스냅샷 건너뜀)/`failed`(CDX 실패·스냅샷 0건·전부 실패)로 기록되며 이 응답에는 실리지 않는다.

**Auth:** admin 권한 필요

**Response `200`**
```json
{ "status": "started" }
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `status` | string | `started`(백그라운드 시작) \| `already_running`(이미 실행 중) |

---

### `GET /api/market/fear-greed`

CNN 공포·탐욕 지수(Fear & Greed, US 전용, 비공식 엔드포인트). `market_cache`에 저장된 값을 요청경로 증분 갱신(fx/vix와 동일 패턴, `indices_fetch` 같은 배치 없음 — `batch_registry` 무등록). CNN이 봇차단(418 등)으로 실패하면 직전 저장값을 반환하고, 저장값도 없으면 `null`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "score": 44.85,
  "rating": "fear",
  "timestamp": "2026-07-05T12:00:00+00:00",
  "previous_close": 45.02,
  "previous_1_week": 50.13,
  "previous_1_month": 60.44,
  "history": [{ "date": "2026-06-05", "value": 52.3 }]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `score` | number | 현재 지수(0~100, 0=극단적 공포·100=극단적 탐욕) |
| `rating` | string | 등급(`extreme fear`/`fear`/`neutral`/`greed`/`extreme greed`) |
| `timestamp` | string | CNN 산출 시각 |
| `previous_close` | number \| null | 전일 값 |
| `previous_1_week` | number \| null | 1주 전 값 |
| `previous_1_month` | number \| null | 1개월 전 값 |
| `history` | object[] | 최근 추이(`{ "date": "YYYY-MM-DD", "value": number }`, 최근 최대 60포인트) |

응답 전체가 `null`이면 저장값이 아직 없음(첫 요청 CNN 실패 등).

---

### `GET /api/market/kospi-futures`

코스피200 선물(최근월물, KIS) 현재가·등락률·베이시스 + 일봉 종가 시계열(~120봉). 요청경로 전체 윈도우 단발 조회(배치 없음, ADR-0022 — 최근월물 코드가 분기마다 바뀌어 증분/스티칭은 계약을 섞는다). KIS 미설정 시 dormant(빈 응답). fetch 실패 시 `market_cache` 직전 저장값을 반환(fx.py 수동 폴백 패턴 — `get_or_refresh`는 stale-fallback 안 함), 저장값도 없으면 `current: null`.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "current": {
    "price": 1247.50,
    "change_pct": -4.33,
    "basis": 5.41,
    "contract": "F 202609",
    "last_tr_date": "20260910"
  },
  "history": [{ "date": "2026-07-06", "close": 1303.95 }]
}
```

`current`가 `null`일 때(KIS 미설정 또는 저장값 없이 fetch 실패)만 추가로 `"configured": false | true` 필드가 실린다(둘을 구분하기 위한 additive 필드 — false=KIS 미설정 dormant, true=설정됐으나 일시적 fetch 실패·저장값 없음). `current`가 값을 가지면(라이브 성공 또는 저장값 폴백) `configured` 필드는 없다.

| 필드 | 타입 | 설명 |
|------|------|------|
| `current.price` | number \| null | 최근월물 현재가 |
| `current.change_pct` | number \| null | 전일 대비 등락률(%) |
| `current.basis` | number \| null | 베이시스(선물가 - 현물가) |
| `current.contract` | string \| null | 계약명(예: `F 202609`) |
| `current.last_tr_date` | string \| null | 최종거래일(`YYYYMMDD`) |
| `history` | object[] | 일봉 종가 시계열(`{ "date": "YYYY-MM-DD", "close": number }`) |
| `configured` | boolean | `current`가 null일 때만 존재. `false`=KIS 미설정, `true`=설정됐으나 일시적 fetch 실패 |

`current`가 `null`이면 dormant(KIS 미설정, `configured: false`) 또는 저장값 없이 fetch 실패(`configured: true`).

---

### `POST /api/market/refresh-macro-signals`

FRED 매크로 신호 4종(`T10Y2Y`/`BAMLH0A0HYM2`/`M2SL`/`DFF`) 수동 재수집. 마지막 저장일 이후만 증분 조회해 `market_cache`에 병합 저장하고, 신호 플래그를 재평가한다. 실행이력은 일배치와 동일한 `macro_signals_fetch` id로 기록한다.

**Auth:** admin 권한 필요

`status`: `success`(갱신됨) / `skipped`(`FRED_API_KEY` 미설정 또는 수집 실패 — 저장을 생략하고 직전값을 유지). **`ok`만 보면 실패해도 갱신된 것으로 오인하기 쉬워** 함께 반환한다(task#341, B6): `yield_curve_points`는 실패해도 직전 저장값이 살아 있어 채워져 보이고, 키 미설정이면 `0`이라 「데이터가 없다」와 구별되지 않는다. 같은 이유로 배치 현황(`GET /api/batches`)의 실행이력도 `skipped`로 기록된다 — 배선 전에는 실패해도 매 실행이 `success`였다.

**Response `200`** — 성공
```json
{
  "ok": true,
  "status": "success",
  "yield_curve_points": 760,
  "signals": {
    "inverted": false,
    "credit_stress": false,
    "yield_curve_latest": 0.32,
    "hy_spread_latest": 3.18
  }
}
```

**Response `200`** — 키 미설정·수집 실패(저장 생략, 직전값 유지)
```json
{
  "ok": false,
  "status": "skipped",
  "error": "FRED_API_KEY 환경변수가 필요합니다."
}
```

> `partial`은 이 엔드포인트에서 발생하지 않는다 — 수집 루프가 all-or-nothing이라 한 계열의 실패가 전부를 중단시킨다(형제 `POST /api/market/refresh-econ`은 계열별 소스-폴백이라 `partial`이 있다).

---

### `POST /api/market/refresh-business-formation`

FRED 신규 창업 신청 2개 부문 수동 재수집. 부문별 독립 fetch — 한 부문이 실패해도 다른 부문은 갱신되고, 실패한 부문은 직전 저장값을 그대로 보존한다. 실행이력은 일배치와 동일한 `business_formation_fetch` id로 기록한다. `status`가 `ok`와 별도로 실리는 이유: `ok`만 보면 부분성공·스킵도 "갱신됨"으로 오인하기 쉽다.

**Auth:** admin 권한 필요

**Response `200`** (전부 갱신)
```json
{
  "ok": true,
  "status": "success",
  "information_points": 72,
  "professional_points": 72
}
```

**Response `200`** (한 부문만 실패 — `status: "partial"`, `ok: false`. 실패 부문은 직전 저장값 그대로라 `_points`는 두 부문 다 채워져 보인다)
```json
{
  "ok": false,
  "status": "partial",
  "information_points": 72,
  "professional_points": 71
}
```

**Response `200`** (`FRED_API_KEY` 미설정 또는 전 부문 실패 — 저장 생략, `status: "skipped"`, `ok: false`)
```json
{
  "ok": false,
  "status": "skipped",
  "error": "FRED_API_KEY 환경변수가 필요합니다."
}
```

---

### `POST /api/market/refresh-labor-surveys`

미국 고용 조사 2종(`PAYEMS`·`CE16OV`) 수동 재수집. 조사별 독립 fetch — 한 조사가 실패해도 다른 조사는 갱신되고, 실패한 조사는 직전 저장값을 그대로 보존한다. 실행이력은 일배치와 동일한 `labor_surveys_fetch` id로 기록한다. `status`가 `ok`와 별도로 실리는 이유: `ok`만 보면 부분성공·스킵도 "갱신됨"으로 오인하기 쉽다.

**Auth:** admin 권한 필요

**Response `200`** (전부 갱신)
```json
{
  "ok": true,
  "status": "success",
  "establishment_points": 65,
  "household_points": 65
}
```

**Response `200`** (한 조사만 실패 — `status: "partial"`, `ok: false`. 실패 조사는 직전 저장값 그대로라 `_points`는 두 조사 다 채워져 보인다)
```json
{
  "ok": false,
  "status": "partial",
  "establishment_points": 65,
  "household_points": 64
}
```

**Response `200`** (`FRED_API_KEY` 미설정 — 저장 생략, `status: "skipped"`, `ok: false`)
```json
{
  "ok": false,
  "status": "skipped",
  "error": "FRED_API_KEY 환경변수가 필요합니다."
}
```

전 조사 실패(키는 설정됐으나 양쪽 fetch 모두 실패)도 저장 생략·`status: "skipped"`이지만 이 경우 `error` 필드 없이 `_points`가 직전 저장값 기준으로 실린다.

---

### `POST /api/market/refresh-trimmed-inflation`

절사평균 물가 4종(`PCEPILFE`·`PCEPI`·`PCETRIM12M159SFRBDAL`·`TRMMEANCPIM159SFRBCLE`) 수동 재수집. 계열별 독립 fetch — 한 계열이 실패해도 다른 계열은 갱신되고, 실패한 계열은 직전 저장값을 그대로 보존한다. 실행이력은 일배치와 동일한 `trimmed_inflation_fetch` id로 기록한다. `status`가 `ok`와 별도로 실리는 이유: `ok`만 보면 부분성공·스킵도 "갱신됨"으로 오인하기 쉽다.

**Auth:** admin 권한 필요

**Response `200`** (전부 갱신)
```json
{
  "ok": true,
  "status": "success",
  "core_pce_points": 105,
  "headline_pce_points": 105,
  "dallas_trimmed_points": 65,
  "cleveland_trimmed_points": 65
}
```

**Response `200`** (일부 계열만 실패 — `status: "partial"`, `ok: false`. 실패 계열은 직전 저장값 그대로라 `_points`는 4종 다 채워져 보인다)
```json
{
  "ok": false,
  "status": "partial",
  "core_pce_points": 105,
  "headline_pce_points": 105,
  "dallas_trimmed_points": 65,
  "cleveland_trimmed_points": 64
}
```

**Response `200`** (`FRED_API_KEY` 미설정 — 저장 생략, `status: "skipped"`, `ok: false`)
```json
{
  "ok": false,
  "status": "skipped",
  "error": "FRED_API_KEY 환경변수가 필요합니다."
}
```

전 계열 실패(키는 설정됐으나 4종 fetch 모두 실패)도 저장 생략·`status: "skipped"`이지만 이 경우 `error` 필드 없이 `_points`가 직전 저장값 기준으로 실린다.

---

### `GET /api/market/kospi-signal`

다음날 코스피 방향 신호(오버나잇 프록시) 시계열 + 최신 신호 + 누적 적중률. `market_cache`(`kospi_signal`)에 저장된 값만 반환하며 요청 경로에서 라이브 yfinance 호출은 없다(데이터는 `kospi_signal_fetch` 평일 배치/수동 refresh가 채운다). 신호는 S&P500·나스닥·USD/KRW·필라델피아 반도체지수(SOX)의 가중 등락률 합성치(가중치 S&P500=2·나스닥=0.5·USD/KRW=−0.5(원화약세=비우호로 역방향 반영)·SOX=1, `composite=Σ(가중치×등락률)/Σ|가중치|`; 1년 백테스트로 채택된 구성, task#203)를 그날의 밴드(코스피 20일 실현변동성(σ)×0.5, 데이터 부족 시 고정 0.5%p 폴백)로 강세/중립/약세 판정하고, 다음 배치 실행 시 KOSPI 실제 시가·종가 데이터가 확보되는 대로 소급 채운다(고정 지연일수 없음). 저장값이 없으면 `current`는 `null`, `history`는 빈 배열.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "current": {
    "date": "2026-07-07",
    "signal": "bullish",
    "composite_pct": 0.68,
    "band": 0.42,
    "drivers": { "sp500": 0.9, "nasdaq": 1.1, "usdkrw": -0.2, "sox": 1.3 }
  },
  "history": [
    {
      "date": "2026-07-06",
      "signal": "bullish",
      "composite_pct": 0.72,
      "band": 0.38,
      "drivers": { "sp500": 0.8, "nasdaq": 1.0, "usdkrw": -0.3, "sox": 1.1 },
      "actual_gap_pct": 0.15,
      "actual_close_pct": 0.55,
      "hit": true
    }
  ],
  "hit_rate": 0.58,
  "neutral": { "total": 12, "hit": 7 },
  "timestamp": "2026-07-07T08:30:00+09:00"
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `current` | object \| null | 최신 신호(오늘자, 아직 실제 결과 미확정) |
| `current.signal` | string | `bullish`(강세) \| `neutral`(중립) \| `bearish`(약세) |
| `current.composite_pct` | number \| null | 가중 등락률 합성치(`Σ(가중치×등락률)/Σ|가중치|`, 위 채택 구성 참조) |
| `current.band` | number | 그날 사용된 밴드(%p). 적응형(코스피 20일σ×0.5) — 매일 값이 다를 수 있다 |
| `current.drivers` | object | 구성 요소별 전일 대비 등락률(%) — `sp500`·`nasdaq`·`usdkrw`·`sox` |
| `history` | object[] | 최근 약 180일 시계열(신호+확정된 실제 결과) |
| `history[].band` | number | 그 레코드 생성 당시 사용된 밴드(%p). task#203 이전 레거시 레코드는 이 필드 자체가 없을 수 있다(저장값엔 소급 기입되지 않으며, 적중 판정 시에만 내부적으로 `0.5` 기본 적용) |
| `history[].actual_gap_pct` | number \| null | `(코스피 시가 − 전일 종가) / 전일 종가 × 100`(확정 전 `null`) |
| `history[].actual_close_pct` | number \| null | `(코스피 종가 − 전일 종가) / 전일 종가 × 100`(적중 판정 기준) |
| `history[].hit` | boolean \| null | 적중 판정. 방향성(`bullish`/`bearish`)은 실제 등락률의 **부호**가 신호와 일치하면 적중(크기 무관, 0은 miss). `neutral`은 `\|실제 등락률\| <= history[].band`. 미확정이면 `null` |
| `hit_rate` | number \| null | 방향성 신호(`bullish`+`bearish`, 확정된 것만)의 적중률. 방향성 신호가 없으면 `null` |
| `neutral.total` / `neutral.hit` | number | `neutral` 신호 중 확정 건수 / 적중 건수(별도 집계, `hit_rate`에 미포함) |
| `timestamp` | string \| null | 마지막 저장 시각 |

---

### `POST /api/market/refresh-kospi-signal`

코스피 방향 신호 수동 재수집. 드라이버(S&P500·나스닥·USD/KRW·SOX) 히스토리를 증분 갱신해 오늘자 신호를 산출·저장하고, 과거 미확정 항목은 KOSPI 실제 시가/종가 데이터가 확보되는 대로 소급 채운다. 실행이력은 일배치와 동일한 `kospi_signal_fetch` id로 기록한다.

**Auth:** admin 권한 필요

**Response `200`**
```json
{
  "ok": true,
  "series_points": 128,
  "latest": {
    "date": "2026-07-07",
    "signal": "bullish",
    "composite_pct": 0.68,
    "band": 0.42,
    "drivers": { "sp500": 0.9, "nasdaq": 1.1, "usdkrw": -0.2, "sox": 1.3 },
    "actual_gap_pct": null,
    "actual_close_pct": null,
    "hit": null
  }
}
```

> 드라이버 중 하나라도 fetch 실패 시 저장 시계열은 변경하지 않고(직전 저장값 유지) 소급 확정만 반영한다.

---

### `POST /api/market/refresh-earnings`

시장별 실적 데이터 재수집. `?market=KR`은 KR Top2(삼성전자·SK하이닉스)를, `?market=US`는 M7을 갱신하며, 각 시장은 자기 배치 id(`earnings_kr`/`earnings_us`)로 실행이력을 기록한다.

**Auth:** admin 권한 필요

**Query Parameter**

| 파라미터 | 타입 | 필수 | 기본값 | 설명 |
|---------|------|------|--------|------|
| `market` | string | — | `KR` | `KR`(KR Top2) \| `US`(M7) |

**Response `200`** — `market`에 따라 필드가 달라진다.
```json
{ "ok": true, "market": "KR", "kr_quarters": 16 }
```
```json
{ "ok": true, "market": "US", "m7_quarters": 20 }
```

**Error `400`** — `market`이 `KR`/`US`가 아님

---

### `POST /api/market/refresh-econ`

FRED 경제지표(CPI, 실업률) 단독 재수집. 별도 배치 id 없이 해외 월간 배치 `monthly_us`로 흡수 기록한다(`refresh-monthly?market=US`와 동일 동작). 계열별 독립 fetch — 한 계열이 실패해도 다른 계열은 갱신되고, 실패한 계열은 직전 저장값을 그대로 보존한다. `status`가 `ok`와 별도로 실리는 이유: 실패한 계열도 직전값이 살아 있어 `*_points`는 채워져 보이므로, 건수만으로는 갱신 여부를 알 수 없다.

**Auth:** admin 권한 필요

**Response `200`** (전 계열 갱신)
```json
{
  "ok": true,
  "status": "success",
  "cpi_points": 36,
  "unemp_points": 36
}
```

**Response `200`** (한 계열만 실패 — `status: "partial"`, `ok: false`. 실패 계열은 직전 저장값 그대로)
```json
{
  "ok": false,
  "status": "partial",
  "cpi_points": 36,
  "unemp_points": 35
}
```

**Response `200`** (`FRED_API_KEY` 미설정 또는 전 계열 실패 — 저장 생략, `status: "skipped"`, `ok: false`)
```json
{
  "ok": false,
  "status": "skipped",
  "error": "FRED_API_KEY 환경변수가 필요합니다."
}
```

---

### `POST /api/market/refresh-fx`

환율 3종(USD/KRW·USD/JPY·EUR/USD) 수동 재수집 — 일배치와 동일한 `fx_fetch` id로 실행이력을 기록한다. 인메모리 TTL(3600s)을 비운 뒤 마지막 저장일 이후만 증분 조회해 `market_cache`의 `fx` 키에 병합 저장한다. 저장값은 **지우지 않는다** — 소스-폴백의 baseline이라 지우면 fetch 실패 시 폴백할 것이 없어진다(초기화 후 전 구간 재조회는 `POST /api/market/refresh-market`).

**Auth:** admin 권한 필요

**Response `200`** (전 심볼 신선)
```json
{
  "ok": true,
  "status": "success",
  "rate_count": 3,
  "usdkrw_points": 252
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `status` | string | `success`(전 심볼 신선) \| `partial`(일부 심볼이 직전 저장값) \| `skipped`(신선한 심볼 0개 — **저장 자체를 생략**한다. 내용이 직전값과 동일한데 쓰면 `fetched_at`만 갱신돼 나이 신호가 거짓이 된다) |
| `rate_count` | number | 응답에 실린 통화쌍 수. **갱신 여부와 무관하다** — fetch 실패 시에도 직전 저장값으로 채워지므로 3이 나온다 |
| `usdkrw_points` | number | USD/KRW 히스토리 점 수 |

> `ok`/`rate_count`만 보면 실패해도 "갱신됨"으로 오인하기 쉬워 `status`를 함께 반환한다.
> 신선도 판정 축은 **새 종가가 붙은 심볼 수**다 — yfinance의 지배적 실패 모드는 예외가 아니라
> **빈 DataFrame**이라 예외 가드를 그냥 통과하기 때문이다(휴장일·같은 날 재실행도 `skipped`가 된다).

---

### `POST /api/market/refresh-monthly`

시장별 월간 지표 재수집. `?market=KR`은 KR 수출을, `?market=US`는 FRED 경제지표(CPI·실업률)를 갱신하며, 각 시장은 자기 배치 id(`monthly_kr`/`monthly_us`)로 실행이력을 기록한다.

**Auth:** admin 권한 필요

**Query Parameter**

| 파라미터 | 타입 | 필수 | 기본값 | 설명 |
|---------|------|------|--------|------|
| `market` | string | — | `US` | `KR`(KR 수출) \| `US`(FRED 경제지표) |

**Response `200`** — `market`에 따라 필드가 달라진다.
```json
{ "ok": true, "market": "KR", "export_points": 12, "saved": true }
```
```json
{ "ok": true, "market": "US", "status": "success", "cpi_points": 36, "unemp_points": 36 }
```

`market=KR`의 `export_points`는 수집된 **월 수**(`months` 길이)다. `saved`는 실제 저장 여부 — 외부 API가 빈 결과(항목 0건)를 주면 직전 양호값을 보존하기 위해 저장을 생략하고 `saved: false`와 함께 **직전 저장값의** 월 수를 반환한다(task#243).

`market=US`의 `status`는 KR의 `saved`와 같은 역할이다 — `success`(전 계열 갱신) / `partial`(일부 계열 실패, 직전값 유지) / `skipped`(`FRED_API_KEY` 미설정 또는 전 계열 실패, 저장 생략 + `error` 동봉). `partial`·`skipped`면 `ok: false`다(`POST /api/market/refresh-econ` 참조).

**Error `400`** — `market`이 `KR`/`US`가 아님

---

### `POST /api/market/refresh-market`

FX·VIX·국채·원자재 캐시 초기화 후 yfinance 1년치 재수집.

**Auth:** 어드민 전용 (`require_admin`, task#108)

**Response `200`**
```json
{
  "ok": true,
  "fx_points": 252,
  "vix_points": 252,
  "treasury_points": 252,
  "commodities_gold_points": 252
}
```


### `GET /api/market/lending`

금융위원회 공공데이터 API에서 적재한 내외국인 대차잔고(대여·차입) 시계열을 반환한다. `market_lending_balance` 테이블의 최근 36개월치를 날짜 오름차순으로 읽으며, 잔고 금액은 백만 단위(`/1_000_000`)로 환산된다. 수급지표 탭 `LendingSection`이 소비한다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "history": [
    {
      "date": "2026-05-01",
      "domestic_borrow": 12.34,
      "foreign_borrow": 56.78,
      "domestic_lend": 9.01,
      "foreign_lend": 23.45,
      "borrow_foreign_ratio": 82.1
    }
  ],
  "latest": {
    "date": "2026-05-01",
    "domestic_borrow": 12.34,
    "foreign_borrow": 56.78,
    "domestic_lend": 9.01,
    "foreign_lend": 23.45,
    "borrow_foreign_ratio": 82.1
  }
}
```

> 적재 데이터가 없으면 `{ "history": [], "latest": null }`을 반환한다.

### `POST /api/market/lending/sync`

금융위원회 대차잔고 API(`GetStocLendBorrInfoService_V2`)에서 전체 페이지를 조회해 `market_lending_balance`에 upsert한다. 실행이력은 `lending_fetch` 배치 id(manual lane)로 기록한다. `KOFIA_API_KEY` 필요.

**Auth:** admin 권한 필요 (403 if not admin)

**Response `200`**
```json
{ "ok": true, "rows": 222 }
```

> `rows`는 upsert한 행 수(API에서 받은 `basDt` 8자리 유효 항목 수).

### `GET /api/market/leverage`

KOFIA 통계 API로 적재한 신용잔고·반대매매·시총 시계열(`market_leverage_indicators`)을 읽어 과열/모멘텀 시그널을 계산해 반환한다. 시그널은 전체 기간 기준으로 계산하고, `history`는 최근 90일만 반환한다(신용잔고는 조 원, 미수금·고객예탁금은 억 원 단위 환산). 수급지표 탭 `LeverageSection`이 소비한다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "history": [
    {
      "date": "2026-06-19",
      "kospi_credit": 12.34,
      "kosdaq_credit": 5.67,
      "total_credit": 18.01,
      "credit_ratio": 0.7421,
      "liquidation_ratio": 3.12,
      "misu_amt": 1234.5,
      "customer_deposit": 567890.0
    }
  ],
  "signals": {
    "credit_ratio_alert": false,
    "credit_ratio_p90": 0.8123,
    "margin_call_signal": null,
    "credit_momentum": "NEUTRAL"
  },
  "latest": {
    "date": "2026-06-19",
    "kospi_credit": 12.34,
    "kosdaq_credit": 5.67,
    "total_credit": 18.01,
    "credit_ratio": 0.7421,
    "liquidation_ratio": 3.12,
    "misu_amt": 1234.5,
    "customer_deposit": 567890.0
  }
}
```

> `margin_call_signal`은 반대매매 급증 시 `"ALERT"`, 평시 `null`. `credit_momentum`은 `ACCELERATING` \| `DECELERATING` \| `NEUTRAL`. 적재 데이터가 없으면 `history: []`, `latest: null`, 시그널은 기본값을 반환한다.

### `GET /api/market/leverage/coverage`

`market_leverage_indicators`에 적재된 레버리지 데이터의 현황(총 건수, 최소/최대 날짜, 연도별 분포)을 반환한다. 백필 진행 UI(`LeverageBackfillSettings`)가 적재 범위를 표시하는 데 쓴다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "total": 1234,
  "min_date": "2021-01-04",
  "max_date": "2026-06-19",
  "by_year": [
    { "year": 2021, "count": 248, "min": "2021-01-04", "max": "2021-12-30" },
    { "year": 2022, "count": 246, "min": "2022-01-03", "max": "2022-12-29" }
  ]
}
```

> 적재 데이터가 없으면 `total: 0`, `min_date`/`max_date`는 `null`, `by_year`는 빈 배열.

### `GET /api/market/leverage/backfill/progress`

진행 중(또는 직전)인 레버리지 백필 작업의 진행상황을 반환한다. 백그라운드 백필 태스크가 갱신하는 인메모리 진행 상태(`_backfill_progress`)를 반환하되, 오류 내용(`error`)은 **admin에게만** 준다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "running": true,
  "done": 2,
  "total": 6,
  "current": "2023년",
  "error": ""
}
```

> `total`은 백필 대상 연도(청크) 수, `done`은 완료된 청크 수, `current`는 처리 중 연도(완료 시 `"완료"`). 특정 연도 수집 실패 시 `error`에 `"<연도>: <메시지>"`가 담긴다(admin만 — 그 외 사용자는 항상 빈 문자열). 백필을 한 번도 돌리지 않았으면 `running: false`, `done: 0`, `total: 0`, `current`/`error`는 빈 문자열.

### `POST /api/market/leverage/backfill`

지정 연도 범위(`start_year`~`end_year`)의 신용잔고·반대매매·시총을 KOFIA API에서 백그라운드로 백필한다(이미 DB에 있는 날짜는 건너뜀). 즉시 응답하고 작업은 백그라운드로 진행되며, 진행상황은 `GET /api/market/leverage/backfill/progress`로 폴링한다. 실행이력은 `leverage_fetch` 배치 id(manual lane)로 기록한다. `KOFIA_API_KEY` 필요.

**Auth:** admin 권한 필요 (403 if not admin)

**Request**

| 파라미터 | 타입 | 필수 | 기본값 | 설명 |
|---------|------|------|--------|------|
| `start_year` | int | — | `2021` | 백필 시작 연도 |
| `end_year` | int | — | `2026` | 백필 종료 연도 |

**Response `200`**
```json
{ "ok": true, "start_year": 2021, "end_year": 2026 }
```

**Error `409`** — 이미 백필이 실행 중(`{"detail": "이미 백필이 실행 중입니다."}`)

---

## Guru (구루 분석)

### `GET /api/guru/managers`

dataroma 기반 구루 매니저 전체 목록. 상세 전용 계층인 전 종목 `holdings`와 전량매도 `sold_out`은 목록 응답에 포함되지 않음(상세 엔드포인트 참조).

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "last_updated": "2026-05-23T08:00:00",
  "managers": [
    {
      "name": "Warren Buffett",
      "firm": "Berkshire Hathaway",
      "portfolio_value": 350000000000,
      "period": "Q1 2026",
      "portfolio_date": "2026-03-31",
      "num_stocks": 45,
      "top10": ["AAPL", "BAC", "AXP"]
    }
  ]
}
```

`period`/`portfolio_date`는 그 매니저의 **최신 13F 신고 분기**다 — 매니저마다 다를 수 있으므로(신고 시점 차) 전역 상수로 취급하지 말 것.

---

### `GET /api/guru/managers/{manager_id}`

특정 구루 매니저 1명의 전체 상세(보유 전 종목 `holdings`, 전량매도 `sold_out` 포함). `GET /api/guru/managers`(목록)는 페이로드 절약을 위해 그 둘을 벗겨 반환하므로, 필요하면 이 엔드포인트를 쓴다.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "id": "brk",
  "name": "Warren Buffett",
  "firm": "Berkshire Hathaway",
  "portfolio_value": 350000000000,
  "period": "Q1 2026",
  "portfolio_date": "2026-03-31",
  "num_stocks": 45,
  "top10": [{ "rank": 1, "ticker": "AAPL", "name": "Apple Inc.", "name_kr": "애플", "weight_pct": 42.1,
              "activity": { "kind": "add", "share_pct": 203.99, "port_pct": 3.98 } }],
  "holdings": [{ "rank": 1, "ticker": "AAPL", "name": "Apple Inc.", "weight_pct": 42.1,
                 "activity": { "kind": "add", "share_pct": 203.99, "port_pct": 3.98 } }],
  "sold_out": [{ "ticker": "V", "name": "Visa Inc.", "port_pct": 1.06 }]
}
```

**`activity`(직전 분기 대비 활동)** — dataroma 신고 기준. **변동이 없는 종목엔 이 키가 아예 없다**(빈 객체가 아님).

| 필드 | 뜻 |
|------|-----|
| `kind` | `buy`(신규매수) · `add`(추가매수) · `reduce`(축소). locale-독립 저장 enum이고 표시 라벨은 프론트가 붙인다 |
| `share_pct` | **주식수** 증감률(%). `kind: "buy"`는 직전 보유가 0이라 `null` |
| `port_pct` | 이번 분기 거래분이 **현재 포트폴리오에서 차지하는 비중**(%). 무부호 — 방향은 `kind`가 갖는다. 활동 페이지가 실패·절단되면 `null`(그래도 `kind`/`share_pct`는 남는다) |

⚠️ `port_pct`는 `이전비중 → 현재비중` **차이가 아니다**. `현재비중 × 증감주식수/현재주식수`이므로 `weight_pct - port_pct`로 이전 분기 비중을 역산하면 틀린다.

**`sold_out`** — 이번 분기에 **전량매도**한 종목(보유 목록엔 없으므로 별도 계층). `port_pct`는 직전 비중.

없는 `manager_id`는 `404`.

---

### `GET /api/guru/stats/popularity`

여러 구루가 보유한 종목을 보유자 수 기준으로 랭킹.

**Auth:** Bearer token 필요

**Response `200`** — `[{ "ticker": "AAPL", "count": 12 }, ...]`

---

### `GET /api/guru/stats/weighted`

포트폴리오 내 순위 기반 가중치(1/rank) 합산 추천 점수.

**Auth:** Bearer token 필요

**Response `200`** — `[{ "ticker": "AAPL", "score": 5.23 }, ...]`

---

### `GET /api/guru/stats/allocation`

**포트폴리오 규모(13F 신고 자산) 상위 `top`명 코호트**의 **전 종목 층**(`holdings`)을 티커별로 합산한 자산 배분 랭킹. 투자금 내림차순 정렬.

**Query:** `top`(선택, 정수 ≥1) — 코호트 크기. 생략하면 전 구루(83명)를 코호트로 집계(기존 동작). `top`이 매니저 수보다 크면 자연히 전체와 동일. 코호트 선별은 `portfolio_value` 내림차순, 동값은 `id` 오름차순 보조키로 결정적이다(같은 입력 → 항상 같은 코호트).

투자금은 dataroma 신고 금액(`value`)이 정본이고, 그 값이 없는 행에 한해 `weight_pct/100 × portfolio_value`로 추정한다. `ratio`의 분모는 **코호트** 투자금 총합(`total_value`)이라 전 행의 `ratio` 합은 100이다(코호트 기준 — 전체가 아니다). 듀얼클래스(GOOGL/GOOG 등)는 별개 티커로 센다. `name_kr`은 `top10` 층에서 티커로 조인하며, 없으면 빈 문자열(소비측이 `name` 폴백).

**Auth:** Bearer token 필요

**Response `200`**

```json
{
  "last_updated": "2026-07-30T10:00:00",
  "total_value": 766300000000,
  "manager_count": 10,
  "all_manager_count": 83,
  "all_total_value": 1077000000000,
  "ticker_count": 412,
  "periods": { "Q1 2026": 10 },
  "estimated_count": 37,
  "rows": [
    { "ticker": "AAPL", "name": "Apple Inc.", "name_kr": "애플",
      "value": 67300000000, "ratio": 8.7744, "holder_count": 9 }
  ]
}
```

- `last_updated` — `GET /api/guru/managers`와 동일한 크롤 시각(라우터 레벨 passthrough, 코호트와 무관).
- `total_value`/`ticker_count`/`rows`/`ratio` — **코호트** 기준(`top` 적용 후).
- `manager_count` — 코호트 크기(`top` 생략 시에만 83).
- `all_manager_count`/`all_total_value` — **전체 83명** 기준 매니저 수·집계 투자금 합(`top`과 무관하게 항상 동일). `all_total_value`는 Σ`portfolio_value`가 **아니다** — `holdings` 층을 동일한 value/추정 교차검증으로 합산한 값이라 소폭 다르다(예 $1,077.8B vs $1,077.0B). `total_value / all_total_value`가 코호트의 전체 대비 비중이다.
- `periods` — 코호트 매니저의 신고분기(`period`) 구성 dict(예 `{"Q1 2026": 10}`). `period` 없는 매니저는 세지 않는다.
- `estimated_count` — 코호트 안에서 신고 금액(`value`)이 없어 추정한 보유 행 수.

---

### `GET /api/guru/crawl/progress`

구루 크롤링 진행 상황 조회.

**Auth:** Bearer token 필요

**Response `200`**
```json
{
  "running": false, "done": 83, "total": 83, "current": "",
  "result": "partial", "fresh": 40, "stale": 43, "dropped": 0, "held": 43
}
```

| 필드 | 의미 |
|------|------|
| `running` | 크롤 진행 중 여부 |
| `done` / `total` | 진행률(**시도** 기준 — 저장 건수가 아니다) |
| `current` | 현재 수집 중인 매니저명 |
| `result` | 종료 사유 — `saved`(전원 갱신) \| `partial`(일부 직전값 유지 또는 명부 축소 보류) \| `skipped`(빈 결과, 저장 생략) \| `failed`. 크롤 진행 중에는 `null` |
| `fresh` | 이번 회차에 실제로 갱신된 매니저 수 |
| `stale` | 개별 수집 실패로 직전값을 유지한 매니저 수 |
| `dropped` | 명부에서 사라져 은퇴로 반영·제거된 매니저 수 |
| `held` | 명부가 직전 저장분의 80% 미만으로 축소돼 **삭제를 보류**한 매니저 수. 0보다 크면 명부(dataroma 마크업) 확인이 필요하다 |

`result`/`fresh`/`stale`/`dropped`/`held`는 크롤이 끝나기 전에는 `null`이다.

---

### `POST /api/guru/crawl`

dataroma 전체 매니저 크롤링 시작 (비동기, admin 전용).

**Auth:** admin role 필요

**Response `202`**
```json
{ "message": "Crawl started" }
```

**Error `409`** — 크롤링 이미 진행 중

---

## Analytics (분석)

### `GET /api/analytics/correlation`

보유 종목 간 90일 수익률 상관관계 행렬. TTL 300s 캐시.

**Auth:** Bearer token 필요

- 종목이 2개 미만이거나, 데이터 20일 미만인 종목은 제외됨
- KR 종목은 `.KS` 또는 `.KQ` 심볼로 조회

**Response `200`**
```json
{
  "tickers": ["AAPL", "MSFT", "NVDA"],
  "matrix": [
    [1.0,   0.823, 0.741],
    [0.823, 1.0,   0.689],
    [0.741, 0.689, 1.0  ]
  ]
}
```

종목 수 부족 시:
```json
{ "tickers": [], "matrix": [] }
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `tickers` | string[] | 상관관계 계산에 포함된 종목 코드 목록 |
| `matrix` | number[][] | `tickers[i]`와 `tickers[j]`의 상관계수 (`matrix[i][j]`) |

---

## Analysis (포트폴리오 분석)

> **Prefix:** `/api/analysis`  
> **Auth:** Bearer token 필요

### `GET /api/analysis/sector`

보유종목 섹터 모멘텀 분석. TTL 300s 캐시. `market` 쿼리 파라미터로 시장을 분기한다.

**Query Parameters**

| 파라미터 | 타입 | 기본값 | 설명 |
|----------|------|--------|------|
| `market` | string | `"US"` | `"US"`(미지정 포함) = 섹터 ETF 기반 yfinance 경로. `"KR"` = 키움 KRX 업종 지수 모멘텀(배치 사전계산값) |

**`market=US`(기본)** — 섹터 ETF(XLK, XLV 등 11종) 기반 모멘텀 데이터와 보유종목의 섹터 배분을 결합.

**Response `200`**
```json
{
  "sector_momentum": [
    {
      "sector": "Technology",
      "etf": "XLK",
      "momentum_1m": 3.2,
      "momentum_3m": 8.1,
      "momentum_6m": 15.4
    }
  ],
  "holdings_by_sector": {
    "Technology": ["AAPL", "MSFT"],
    "Healthcare": ["JNJ"]
  }
}
```

**`market=KR`** — 키움 업종 지수(KRX KOSPI 업종) 모멘텀. `kr_sector_fetch` 배치가 사전계산해 `market_cache`에 저장한 값을 읽고(배치 미실행 시 `sectors`는 빈 배열), 보유 KR 종목을 업종에 매핑해 함께 반환한다.

**Response `200`**
```json
{
  "sectors": [
    {
      "name": "전기/전자",
      "code": "013",
      "return_1w": 1.8,
      "return_1mo": 4.2,
      "return_3mo": 9.5
    }
  ],
  "portfolio_sectors": {
    "005930": "전기/전자"
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `sectors` | object[] | KRX 업종별 모멘텀. `name`(업종명) · `code`(키움 업종코드) · `return_1w`/`return_1mo`/`return_3mo`(1주/1개월/3개월 수익률 %, 데이터 부족 시 `null`) |
| `portfolio_sectors` | object | `{보유 KR 종목코드: 업종명}`. 업종 미상 종목은 키 누락(비-KR 종목은 미포함) |

---

### `POST /api/analysis/sector/refresh-kr`

KR 업종 모멘텀 수동 갱신. 전 KRX 업종의 키움 지수 series를 다시 받아 모멘텀을 계산·저장(`market_cache`)하고 섹터 캐시를 무효화한다. `kr_sector_fetch` 배치와 동일 본문을 수동 실행하는 엔드포인트.

**Auth:** admin 권한 필요

**Response `200`**
```json
{ "ok": true, "sectors": 24, "index": 26 }
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `ok` | boolean | 성공 여부 |
| `sectors` | int | 갱신·저장된 업종 수 |
| `index` | int | 저장된 보유→업종 역인덱스의 종목 수. 역인덱스 fetch가 빈 결과면 직전값을 보존하므로(task#243) 이 값이 갱신 전과 같을 수 있다 |

**Error `500`** — 키움 조회/저장 실패 시 `detail`에 사유 포함

---

### `POST /api/analysis/sector/refresh-us`

US 섹터 모멘텀 수동 갱신. 11개 섹터 ETF(XLK·XLF 등)의 yfinance 시계열을 다시 받아 모멘텀을 계산·저장(`market_cache`)하고 섹터 캐시를 무효화한다. `us_sector_fetch` 배치와 동일 본문을 수동 실행하는 엔드포인트.

**Auth:** admin 권한 필요

**Response `200`**
```json
{ "ok": true, "status": "success", "sectors": 11 }
```
```json
{ "ok": false, "status": "skipped", "sectors": 11 }
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `ok` | boolean | `status === "success"`와 동의어 |
| `status` | string | `success`(저장됨) \| `skipped`(전 ETF 모멘텀이 all-None이라 **저장 생략**, 직전 양호값 유지) |
| `sectors` | int | fetch한 섹터 ETF 수. **저장 여부와 무관하다** — 전량 실패에도 11이 나오므로 건수만 보면 실패가 성공으로 읽힌다 |

> 일부 ETF만 all-None인 부분 실패는 그 ETF만 직전 저장값으로 백필한 뒤 저장하므로 `status: "success"`다. 직전 저장값 조회 자체가 실패하면(백필 불가) 저장하지 않고 **500**을 낸다 — all-None을 저장해 어제 값을 지우는 것보다 낫다(`wrong < missing`).

**Error `500`** — yfinance 조회/저장 실패 또는 직전 저장값 조회 실패 시 `detail`에 사유 포함

---

### `GET /api/analysis/macro-correlation`

보유종목과 매크로 지표(TLT·UUP·USO·^VIX) 간 상관관계 분석. TTL 300s 캐시.

**Response `200`**
```json
{
  "tickers": ["AAPL", "MSFT"],
  "macro": ["TLT", "UUP", "USO", "^VIX"],
  "matrix": [
    [-0.32, 0.12, 0.45, -0.67],
    [-0.28, 0.09, 0.38, -0.71]
  ]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `tickers` | string[] | 보유종목 코드 목록 |
| `macro` | string[] | 매크로 지표 티커 목록 |
| `matrix` | number[][] | `matrix[i][j]` = `tickers[i]`와 `macro[j]`의 상관계수 |

---

## Recommendations (종목 추천·발굴)

2단 깔때기·점진 유니버스로 정량 점수를 사전계산(배치)해 `stock_recommendations`에 저장하고, 조회는 저장값만 읽는다(요청 경로 외부 호출 0). 점수는 종목 공유(per-ticker)이고, 섹션은 요청 시 호출자 추적종목 기준으로 분기한다(ADR-0015 §6). 응답은 섹션 키 객체(additive).

### `GET /api/recommendations`

발굴·관심·보유 액션 세 섹션 반환. `discovery`는 글로벌 점수 유니버스에서 호출자 추적종목(보유+관심)을 제외하고 점수 내림차순으로 반환한다(저유동성 종목은 점수·저장은 유지하되 `discovery`에서만 제외 — `watchlist`/`holdings`엔 미적용). `watchlist`는 호출자 관심종목을 저장 점수로 점수 내림차순 정렬해 반환한다(점수 없는 관심종목은 `score=null`로 말미 append). `holdings`는 호출자 보유종목에 저장 EOD 가격·저장 FX로 계산한 비중·평가손익을 붙이고 정량 점수 기반 행동(`action`=추매/익절/홀딩)과 한국어 사유를 도출해 반환한다. 새 점수 계산 없이 저장값만 재사용한다. 세 섹션의 `name`은 모두 공용 이름이다(개인 이름은 싣지 않는다).

**인증**: 필요 (로그인 사용자).

**쿼리 파라미터**

| 파라미터 | 타입 | 기본 | 설명 |
|----------|------|------|------|
| `limit` | int (1~200) | 50 | 발굴(`discovery`) 항목 상한 (`watchlist`엔 미적용) |
| `market` | `KR`\|`US` | - | 발굴(`discovery`) 섹션 시장 필터. 미지정 시 전 시장 통합 반환 (`watchlist`/`holdings`엔 미적용) |

**응답** `200 OK`

```json
{
  "as_of": "2026-06-18",
  "discovery": [
    {
      "ticker": "AAPL",
      "name": "Apple",
      "market": "US",
      "score": 88.0,
      "flags": [{ "label": "목표가 대비 +20%", "kind": "value" }],
      "rank": 1,
      "exchange": ""
    }
  ],
  "watchlist": [
    {
      "ticker": "005930",
      "name": "삼성전자",
      "market": "KR",
      "score": 75.0,
      "flags": [],
      "rank": 2,
      "exchange": "KS",
      "enriched": true
    }
  ],
  "holdings": [
    {
      "ticker": "TSLA",
      "name": "Tesla",
      "market": "US",
      "score": 82.0,
      "flags": [{ "label": "12개월 모멘텀 +35%", "kind": "momentum" }],
      "rank": 5,
      "exchange": "",
      "action": "추매",
      "reasons": ["점수 82점(>= 70)으로 매력 상위", "비중 6.2%(< 10%)로 추가 여력 있음"],
      "pnl_pct": 24.3,
      "weight_pct": 6.2
    }
  ]
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `as_of` | string\|null | 발굴+관심+보유 항목 중 최신 `base_date`(ISO date), 없으면 `null` |
| `discovery` | object[] | 발굴 종목(점수 내림차순, 추적종목 제외) |
| `discovery[].score` | number | 정량 점수 0~100 |
| `discovery[].flags` | object[] | 정량 근거 `{label, kind}`. `kind`=팩터군(`value`\|`momentum`\|`smart_money`\|`missing`), 색 아님 |
| `discovery[].rank` | int\|null | 시장 내 점수 내림차순 순위(1-base) |
| `discovery[].exchange` | string | 거래소 코드(KR=`KS`\|`KQ`, US=`""`). 결측 시 `""` |
| `watchlist` | object[] | 호출자 관심종목 재정렬(점수 내림차순). 기본 shape는 `discovery`와 동일하며 아래 1필드 추가. 점수 없는 관심종목은 `score=null`·`flags=[]`·`rank=null`로 말미 append |
| `watchlist[].enriched` | boolean | AI 분석 존재 여부(`enriched_at` 기준). 분석이 채워진 종목은 `true`, 미채움은 `false` |
| `holdings` | object[] | 호출자 보유종목 액션. 기본 shape는 `discovery`와 동일하며 아래 4필드 추가. 점수 없는 보유종목은 `score=null`·`flags=[]`·`rank=null`. 보유종목 없으면 `[]` |
| `holdings[].action` | string | 행동 신호 `추매`\|`익절`\|`홀딩`(점수·비중·손익 규칙으로 도출, ADR-0015 §5) |
| `holdings[].reasons` | string[] | 행동 근거 한국어 한 줄 목록(정량 사유). 데이터 부족 시 `["데이터 부족"]` |
| `holdings[].pnl_pct` | number\|null | 평가손익률(%). 가격·평단가 결측 시 `null` |
| `holdings[].weight_pct` | number\|null | 포트폴리오 내 KRW 환산 비중(%). 가치 환산 불가 시 `null` |

### `POST /api/recommendations/refresh`

해당 시장의 추천 점수 배치를 백그라운드로 트리거한다(저장값 재계산).

**인증**: admin 전용.

**쿼리 파라미터**

| 파라미터 | 타입 | 필수 | 설명 |
|----------|------|------|------|
| `market` | `KR`\|`US` | 예 | 갱신 대상 시장 |

**응답** `202 Accepted`

```json
{ "ok": true }
```

배치 잡 id는 `recommendation_kr`/`recommendation_us`로 `job_runs`에 기록된다.

---

## Rankings

### `GET /api/rankings`

KR/US 시장 랭킹 조회. 배치가 사전계산해 `market_rankings` 테이블에 저장한 값을 읽는다 (요청 경로 라이브 호출 없음). 랭킹 탭이 거래대금·거래량·등락률 상위 종목을 카드 그리드로 표시할 때 사용. 무한스크롤용 `limit`/`offset` 지원.

**Auth:** Bearer token 필요

**Request**

| 쿼리 | 타입 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `market` | string | `KR` | 시장 (`KR` \| `US`) |
| `metric` | string | `value` | 랭킹 기준 (`value`=거래대금 \| `volume`=거래량 \| `change`=등락률 상승) |
| `type` | string | `all` | 종목 유형 필터 (`all` \| `stock` \| `etf`, `is_etf` 기준) |
| `limit` | int | `20` | 페이지 크기 (1~200) |
| `offset` | int | `0` | 오프셋 (0 이상) |

허용 외 값은 `400`. (`market` is not KR/US → `market must be KR or US`, `metric` 오류 → `metric must be value, volume, or change`, `type` 오류 → `type must be all, stock, or etf`)

**Response `200`**
```json
{
  "items": [
    {
      "rank": 1,
      "ticker": "005930",
      "name": "삼성전자",
      "price": 71000.0,
      "change_pct": 1.43,
      "trading_value": 1234567890.0,
      "trading_volume": 12345678,
      "market_cap": 423000000000000.0,
      "is_etf": false,
      "exchange": "KOSPI"
    }
  ],
  "base_ts": "2026-06-21T16:00:00",
  "market": "KR",
  "metric": "value"
}
```
`base_ts`는 데이터 기준 시각 ISO 문자열(데이터 없으면 `null`).

- ⚠️ `price`·`change_pct`·`trading_value`는 **`null`일 수 있다** — 소스(Naver marketvalue / yfinance quote) 시세 파싱 실패·비유한값을 0으로 접지 않고 결측으로 둔다(`wrong < missing`: 「0원」·「$0.00」이 현재가로 렌더되던 것을 막는다. 시세를 모르면 `trading_value`도 `null`이다). 수량 필드(`trading_volume`·`market_cap`)는 0 폴백을 유지한다(거래량 0은 유효값). 프론트는 `fmtPrice`가 `null`/비유한을 `'—'`로 표시한다.

### `POST /api/rankings/refresh`

해당 시장 랭킹을 즉시 재수집해 `market_rankings` 테이블을 교체한다 (KR=키움, US 소스). `job_runs`에 시장별 id(`kr_rankings_fetch`/`us_rankings_fetch`)로 manual 실행 기록.

**Auth:** admin 권한 필요 (`403` if not admin)

**Request**

| 쿼리 | 타입 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `market` | string | `KR` | 시장 (`KR` \| `US`) |

허용 외 `market`은 `400` (`market must be KR or US`).

**Response `200`**
```json
{ "ok": true, "market": "KR" }
```

---

## Investor (수급 스크리닝)

### `GET /api/investor/screening`

KR 랭킹 universe 종목별 최신 수급(외국인/기관/개인 순매수 + 외국인 보유율)을 외국인 보유율 내림차순으로 조회. 수급 스크리닝 화면이 사용하며, `market_investor_trend` 테이블의 종목별 최신 `base_date` 행을 읽는다. 무한스크롤용 `limit`/`offset` 지원.

**Auth:** Bearer token 필요

**Request**

| 쿼리 | 타입 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `limit` | int | `50` | 페이지 크기 (1~200) |
| `offset` | int | `0` | 오프셋 (0 이상) |

**Response `200`**
```json
{
  "items": [
    {
      "ticker": "005930",
      "name": "삼성전자",
      "base_date": "2026-06-20",
      "foreign_net": 1234567,
      "organ_net": -234567,
      "individual_net": -1000000,
      "foreign_hold_ratio": 52.34,
      "close_price": 71000
    }
  ],
  "latest_date": "2026-06-20"
}
```
`latest_date`는 반환 items 중 가장 최근 `base_date`(없으면 `null`). 순매수 3필드는 정수이며 **실패·센티널을 0으로 접는다**(순매수 0이 유효값). `foreign_hold_ratio`(float)와 `close_price`(정수)는 **nullable** — `close_price`는 파싱 실패·리터럴 `0`이 `null`이다(`wrong < missing`, `GET /api/stocks/{ticker}/short-sell` 절의 같은 규약).

### `POST /api/investor/refresh`

KR 랭킹 종목 수급 추이를 백그라운드로 갱신한다 (스케줄러 `_investor_trend_work` 로직). 즉시 `202`로 응답하고 수집은 BackgroundTask로 비동기 수행하며, `job_runs`에 `investor_trend_fetch` manual로 기록.

**Auth:** admin 권한 필요 (`403` if not admin)

**Response `202`**
```json
{ "ok": true }
```

---

## Events (행동 로그)

### `POST /api/events`

사용자 행동 이벤트를 수집해 `user_events` 테이블에 비동기 저장(BackgroundTask). `event_name`은 화이트리스트(`VALID_EVENTS`)로 검증하며, **허용 외 이벤트는 저장 없이 조용히 `{ "ok": true }` 반환**(에러 아님). 허용 이벤트: `nav_portfolio`, `nav_research`, `nav_market`, `nav_guru`, `nav_settings`, `nav_analytics`, `tab_holdings`, `tab_watch`, `tab_analysis`, `tab_dash`, `tab_reports`, `tab_digest`, `tab_calendar`, `tab_ranking`, `tab_compare`, `report_view_open`, `report_tab_switch`, `ranking_row_click`, `ranking_watch_toggle`, `stock_search`.

**Auth:** Bearer token 필요

**Request Body**
```json
{
  "event_name": "report_view_open",
  "properties": { "ticker": "005930" }
}
```
`properties`는 선택(기본 `{}`).

**Response `200`**
```json
{ "ok": true }
```
(화이트리스트 통과 여부와 무관하게 항상 `{ "ok": true }` — 허용 외 이름은 **무음 폐기**이므로 응답으로는 구별할 수 없다. 저장된 것은 admin이 `GET /api/admin/analytics/events`(일자별·이벤트명별 집계)·`/summary`로 조회한다.)

---

## 공통 스키마

### Stock (보유종목)

```json
{
  "ticker": "AAPL",
  "name": "Apple Inc.",
  "quantity": 10,
  "avg_cost": 150.0,
  "competitors": ["MSFT", "GOOGL"],
  "moat": "생태계 락인, 브랜드",
  "growth_plan": "서비스 매출 확대",
  "risks": "규제 리스크, 중국 매출 의존도",
  "recent_disclosures": "2024Q4 실적 발표..."
}
```

### WatchlistStock (관심종목)

```json
{
  "ticker": "TSLA",
  "name": "Tesla Inc.",
  "competitors": [],
  "moat": "",
  "growth_plan": "",
  "risks": "",
  "recent_disclosures": ""
}
```

---

## 공통 에러 응답

모든 에러는 아래 형식으로 반환됩니다 — **미포착 예외로 인한 `500`도 포함**한다(`main.py`의 전역 `Exception` 핸들러가 `text/plain` raw 500을 구조화 JSON으로 바꾸고, 스택·내부 메시지는 응답에 싣지 않고 서버 로그에만 남긴다).

```json
{ "detail": "에러 메시지" }
```

| HTTP 상태 | 의미 |
|-----------|------|
| `400` | 잘못된 요청 (중복, 필드 누락 등) |
| `401` | 인증 필요 (토큰 없음 또는 만료) |
| `403` | 권한 없음 (admin 전용 엔드포인트) |
| `404` | 리소스 없음 |
| `409` | 충돌 (이미 진행 중인 작업 등) |
| `422` | 요청 바디 유효성 검사 실패 (FastAPI 기본) |
| `500` | 서버 내부 오류 — 본문은 항상 고정 문자열 `{"detail": "Internal Server Error"}`이고 원인은 서버 로그에만 남는다. ⚠️ 앱이 내는 500은 `application/json`이지만 nginx/게이트웨이가 내는 500은 `text/html`이므로, 소비자는 본문 파싱 전에 `Content-Type`을 확인할 것 |
| `500` | 서버 내부 오류 — 본문은 항상 `{ "detail": "Internal Server Error" }` 고정 문자열(원인은 서버 로그의 `[UnhandledError]` 마커로만 확인) |
