---
last_mapped_commit: 7cb0f0de3c1a4b8bf4863af380eebfdb3d7fcbb2
mapped: 2026-10-10
---

# STACK — 언어·런타임·프레임워크·의존성·설정

이 문서는 **구현 사실**만 담는다(도메인 용어 정의는 `.forge/CONTEXT.md` 소관).
외부 API·DB·인증 제공자·웹훅의 상세는 자매 문서 `.forge/codebase/INTEGRATIONS.md`.

---

## 0. 한눈에

| 층 | 스택 | 정본 파일 |
|---|---|---|
| 백엔드 | Python 3.12(컨테이너) / FastAPI + uvicorn + APScheduler | `backend/requirements.txt`, `backend/Dockerfile`, `backend/main.py` |
| 백엔드 로컬 | Python **3.9.6** venv (`backend/.venv/`) — 컨테이너와 다름 | (gitignored) |
| 프론트 | React 19 + Vite 8(rolldown) + plain CSS + react-router 7 + recharts 3 | `frontend/package.json`, `frontend/vite.config.js` |
| DB | PostgreSQL 16 (Docker `postgres:16-alpine`) | `docker-compose.yml`, `backend/app_schema.sql`, `backend/auth_schema.sql` |
| 웹서버 | nginx:alpine (정적 서빙 + `/api/` 프록시) | `nginx/nginx.conf` |
| TLS | Cloudflare Tunnel이 종단 — 인증서 컨테이너·443 게시 없음(certbot은 task#384에서 은퇴) | `docker-compose.yml`, `nginx/nginx.conf` |
| 배포 | GitHub Actions self-hosted 러너(arm64) → `~/runtime/taebro-infra/bin/deploy portfolion prod`(task#386; 옛 launchd 폴러·`deploy.sh`는 은퇴) | `.github/workflows/deploy.yml`, `deploy/taebro.env`, `docker-compose.yml`, `nginx/Dockerfile` |
| 백엔드 테스트 | pytest (`backend/tests/`, 테스트 파일 184개) | `backend/pytest.ini`, `backend/tests/conftest.py` |
| 프론트 테스트 | vitest + jsdom + @testing-library (테스트 파일 105개) | `frontend/vite.config.js`의 `test` 블록, `frontend/src/test/setup.js` |
| 라이브 UAT | Playwright (별도 워크스페이스) | `scripts/package.json`, `scripts/uat*.mjs` |

측정 시점 규모: 백엔드 `services/`+`routers/`+`scheduler/` 약 22,770줄, 프론트 `src/` .jsx/.js 285 파일.

---

## 1. 백엔드 — Python / FastAPI

### 1.1 런타임

- **컨테이너**: `backend/Dockerfile` = `FROM python:3.12-slim` → `pip install -r requirements.txt` → `CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]`.
- **로컬 개발/테스트**: `backend/.venv/` = **Python 3.9.6**. 이 비대칭이 하드 제약 두 개를 만든다.
  - **PEP604 union(`X | None`)을 런타임 평가 어노테이션에 쓰면 로컬에서 `TypeError`** — Pydantic 모델·FastAPI 시그니처는 `Optional[X]`를 쓴다. (모듈 상단 `from __future__ import annotations`가 있는 파일은 *함수 어노테이션*이 지연 평가되므로 `int | None`이 통과하지만, Pydantic 필드처럼 실제로 평가되는 자리에서는 여전히 깨진다. 실제로 `services/db.py`·`services/kiwoom/client.py` 등은 `from __future__ import annotations` 아래에서 `X | None`을 쓰고 있다.)
  - **`lxml`은 `requirements.txt`에 있고 이미지엔 설치되지만 로컬 venv엔 없다** — 로컬 pytest가 게이트이므로 HTML 파싱은 `BeautifulSoup(html, "html.parser")`로 통일돼 있다(`services/market_indicators/indices.py`의 `_parse_multpl_cape`, `services/market/kr.py`).
- **`backend/Procfile`** (`web: uvicorn main:app --host 0.0.0.0 --port $PORT`)은 과거 PaaS 배포 잔재 — 현재 배포 경로(`bin/deploy` → compose, 옛 `deploy.sh` → `docker run`은 은퇴)에서 쓰이지 않는다.

### 1.2 의존성 (`backend/requirements.txt`)

| 패키지 | 제약 | 어디서 쓰나 |
|---|---|---|
| `fastapi` | `>=0.104.0` | 앱·라우터 전부. ⚠️ **배포 이미지는 0.138.x대** — `app.include_router()`가 `_IncludedRouter`로 감싸 `app.routes`가 평탄하지 않다(로컬 구버전과 다름). 라우트 열거 코드는 `routes`와 `original_router`를 **양쪽 재귀 하강**해야 한다(`scripts/audit_unauth_endpoints.py`의 `_walk`) |
| `uvicorn[standard]` | `>=0.24.0` | ASGI 서버 |
| `apscheduler` | `>=3.10.4` | `backend/scheduler/` — `BackgroundScheduler` + `CronTrigger` |
| `yfinance` | `>=0.2.40` | 시세·재무·수급·지수·랭킹. 임포트 모듈 19개(§1.6 표) |
| `pandas` | `>=2.1.0` | 시계열·재무 DataFrame, `services/indicators.py` |
| `numpy` | `>=1.26.0` | `services/indicators.py`, `services/analysis_service.py`(상관·베타) |
| `requests` | `>=2.31.0` | 외부 HTTP **주 클라이언트**(26개 모듈) |
| `beautifulsoup4` | `>=4.12.0` | HTML 파싱 6곳(`scraper`, `backlog_parser`, `guru_scraper`, `market/kr`, `market_indicators/earnings`, `market_indicators/indices`) |
| `lxml` | `>=4.9.0` | 이미지에만 존재 — 위 제약대로 **코드는 의존하지 않는다** |
| `httpx` | `>=0.25.0` | **OAuth 토큰 교환 전용** — `backend/routers/auth.py`의 `oauth_google_callback`/`oauth_github_callback`이 `httpx.AsyncClient`를 쓰는 유일한 소비처 |
| `pytest` | `>=7.4.0` | 테스트 |
| `exchange_calendars` | `>=4.5` | `import exchange_calendars as xcals` 소비처 2곳 — `backend/routers/calendar.py`(휴장일 이벤트) · **`backend/services/market_session.py`**(배치 `skip_holidays`의 거래소 영업일 판정, §1.8) |
| `psycopg2-binary` | `>=2.9.0` | `services/db.py`의 `ThreadedConnectionPool`·`RealDictCursor`·`execute_batch` |
| `authlib` | `>=1.3.0` | ⚠️ **선언만 되어 있고 임포트 0건** — OAuth는 `httpx` + 수동 state HMAC으로 직접 구현돼 있다(`routers/auth.py`의 `_make_state`/`_verify_state`) |
| `python-jose[cryptography]` | `>=3.3.0` | JWT — `backend/auth.py`, `services/auth_service.py`, `middleware/event_tracker.py` |
| `bcrypt` | `>=4.0.0` | `services/auth_service.py`의 `hash_password`/`verify_password` |
| `itsdangerous` | `>=2.0.0` | starlette `SessionMiddleware`의 전이 의존(직접 임포트 없음) |
| `python-dotenv` | (무제약) | `main.py` 최상단 `load_dotenv()` |

`anthropic` 패키지는 **없다** — 백엔드에 LLM 호출이 없다(AI 텍스트는 외부 Cowork 클라이언트가 enrich API로 써 넣는다; `INTEGRATIONS.md` §9).

### 1.3 앱 엔트리 (`backend/main.py`, 435줄)

임포트 순서 자체가 계약이다: `load_dotenv()` → `_configure_logging()` → 그 다음에야 `scheduler`·`routers` 임포트.

1. **`_configure_logging()`** — `logging.basicConfig(level=INFO, format="%(levelname)s %(name)s: %(message)s")` + `urllib3`/`yfinance`/`apscheduler`/`asyncio`를 WARNING으로 억제 + `uvicorn`/`uvicorn.error`/`uvicorn.access`의 `propagate=False`(root 핸들러 중복 emit 차단). 이 배선이 없으면 root lastResort가 WARNING+만 내보내 `logger.info`가 `docker logs`에 안 뜬다.
2. **`_migrate()`** — 기동 시 idempotent DDL(ADR-0006). `CREATE TABLE IF NOT EXISTS` + `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`를 개별 `try/except`로 감싸 하나가 실패해도 나머지가 진행된다(실패는 `logger.warning(f"[Migrate] ...")`). **`app_schema.sql`은 신규 설치용이고 라이브 DB는 이 경로만 탄다** — 컬럼 추가는 두 파일 쌍이 DoD.
3. **`lifespan`** — `_migrate()` → `sched.start()` → `threading.Thread(target=_warm_market_cache, daemon=True).start()` → yield → `sched.stop()`.
4. **예외 핸들러 2종** —
   - `RequestValidationError` → `sanitize(jsonable_encoder(exc.errors()))`로 감싼 422. starlette `JSONResponse`가 `allow_nan=False`라, 입력 NaN을 그대로 echo하면 422가 **500**으로 터지는 것을 앱 전역에서 막는다.
   - `@app.exception_handler(Exception)` → 고정 본문 `{"detail": "Internal Server Error"}` 500 + `logger.error(..., exc_info=True)`. 없으면 starlette 기본 경로가 `text/plain` raw 500을 내고 내부 메시지·스택 흔적이 응답으로 샐 수 있다. **`HTTPException`은 삼키지 않는다** — starlette `build_middleware_stack`이 `Exception`/500 키만 `ServerErrorMiddleware`로 보내고 `HTTPException`·`RequestValidationError`는 `ExceptionMiddleware`에 남기므로 404·401·403의 상태·본문 계약이 보존되고 422 경로도 이 핸들러에 도달하지 않는다. 본문을 `sanitize`로 감싸는 것은 **핸들러 자신이 NaN으로 500을 내는 상태**를 원리적으로 막는 래퍼다(지금은 정적 문자열이라 no-op). `ServerErrorMiddleware`가 호출 뒤에도 예외를 재raise하므로 uvicorn 스택 로그·TestClient 예외 전파는 그대로다. 가드: `backend/tests/test_global_exception_handler.py`.
5. **미들웨어 스택**(추가 순서) — `SessionMiddleware(secret_key=_session_secret)`, `EventTrackerMiddleware`, `CORSMiddleware`. CORS origin은 `http://localhost:3000`·`http://localhost:5173`·`FRONTEND_URL`(빈 값은 필터링).
6. **라우터 20개 등록** — `auth`가 첫 번째, `admin`이 마지막.
7. **`/health`** — `@app.api_route("/health", methods=["GET","HEAD"])` → `{"status":"ok"}`. nginx에 별도 `location /health` 프록시가 있다.

⚠️ `SESSION_SECRET`은 모듈 로드 시점에 `os.environ.get(...) or ""`로 읽고 **빈 값이면 `RuntimeError`로 기동을 거부**한다(fail-fast). bare `os.environ[...]`는 키 *부재*에만 `KeyError`를 내고 **빈 문자열은 통과**시켰는데, 그러면 컨테이너는 정상 기동하고 `/health`도 통하지만(access/refresh는 `JWT_SECRET`이라 무영향) `routers/auth.py::_hmac_secret`만 `RuntimeError`를 던져 **신규·재로그인만 전면 불가**한 무음 고장이 된다(시크릿 회전 중 `SESSION_SECRET=`가 남는 것이 실제 도달 경로). 부재와 빈 값을 같은 기동 실패로 수렴시킨 것. 가드: `backend/tests/test_session_secret_no_fallback.py`.

### 1.4 패키지 레이아웃

```
backend/
  main.py                앱 엔트리(위)
  auth.py                FastAPI 인증 의존성 4종(§1.5)
  Dockerfile / Procfile / requirements.txt / pytest.ini
  auth_schema.sql        users, refresh_tokens (app_schema보다 먼저 실행)
  app_schema.sql         앱 테이블 전체
  migrations/            001_user_events.sql, 002_backlog_history.sql (수기 참조용)
  middleware/
    event_tracker.py     EventTrackerMiddleware
  routers/               20개 (§1.7)
  scheduler/             패키지 — __init__.py(배선)·jobs.py(831줄)·schedule.py·_state.py
  services/              도메인 서비스 (§1.6)
  tests/                 pytest 184 파일 + fixtures/ + conftest.py + _routes.py
  data/                  정적 참조 데이터(읽기 전용 시드) + 런타임 JSON 잔재
  snapshots/ reports/    gitignored 런타임 산출물
```

`services/` 하위 **서브패키지 6개**: `market/`(`__init__`·`format`·`kr`·`us`), `market_indicators/`(14모듈), `kiwoom/`(6모듈), `kis/`(4모듈), `storage/`(`portfolio`·`names`·`schedule`·`dates`), `recommendation/`(`universe`·`funnel`·`scoring`·`actions`·`store`).

**패키지 분리는 re-export로 공개 표면을 보존한다**(ADR-0017) — `services/market/__init__.py`와 `services/storage/__init__.py`가 서브모듈의 public+외부참조 private 심볼(`_naver_get`, `_kr_basic_kis`, `_yf_sym`, `_ANALYST_KEYS` …)까지 패키지 루트로 끌어올린다. 그래서 `from services import market; market._kr_basic_naver(...)` 같은 모듈 속성 접근과 테스트의 monkeypatch 경로가 분리 전후로 동일하다.

### 1.5 인증 배선 (`backend/auth.py`)

의존성 4종이 전부이고, 라우터는 이 중 하나를 `Depends`로 문다.

| 의존성 | 허용 자격 | 반환 |
|---|---|---|
| `get_current_user` | JWT Bearer만 | `payload["sub"]` |
| `get_current_user_or_api_key` | `X-API-Key` 헤더(=`COWORK_API_KEY`) **또는** JWT | API 키면 sentinel `"__api_key__"` |
| `require_admin` | JWT + `users.role == 'admin'` — **API 키를 거부한다** | user_id |
| `require_admin_or_api_key` | API 키 통과, 아니면 admin JWT 요구 | user_id 또는 sentinel |

- JWT는 `python-jose`, 알고리즘 **HS256**, 시크릿 `JWT_SECRET`. `HTTPBearer(auto_error=False)`라 미인증은 핸들러에서 401을 던진다.
- 토큰 수명은 `services/auth_service.py`: access `timedelta(hours=1)`, refresh `timedelta(days=30)`.
- `get_current_user_or_api_key`는 **진짜 OR**다 — 한쪽 자격증명이 무효여도 다른 한쪽이 유효하면 통과한다(둘 다 유효하면 키 우선). 실측: 유효 Bearer + 틀린 키 → 200 · 비-admin Bearer + 틀린 키 → 403(`require_admin_or_api_key`) · 키만 틀림 → 401 `detail="Invalid API key"` · 둘 다 없음 → 401 `detail="Not authenticated"`. ⚠️ 이전 판은 「키 헤더가 존재하면 값이 틀릴 때 즉시 401 — JWT로 폴백하지 않는다」로 적혀 있었는데, 그것이 바로 제거된 결함(B73)이다 — 그 서술을 근거로 폴스루를 「회귀」로 판정하지 말 것. 가드: `backend/tests/test_api_key_bearer_or_eval.py`.

### 1.6 서비스 계층 (`backend/services/`)

인프라·공통:

| 모듈 | 역할 |
|---|---|
| `db.py` | psycopg2 `ThreadedConnectionPool(minconn=1, maxconn=20)` 싱글톤(+`threading.Lock` 이중검사). `get_connection()` 컨텍스트매니저(성공 시 commit·예외 시 rollback·항상 putconn), `query`(RealDictCursor→dict 리스트), `execute`(rowcount), `execute_many`(`execute_batch`, 빈 리스트는 no-op). `maxconn=20`은 최대 ThreadPool 동시성(calendar 15·analysis 11)보다 크게 잡은 값 — psycopg2 풀은 소진 시 블록이 아니라 `PoolError`를 던진다 |
| `cache.py` | 인메모리 캐시 전용 모듈. `TTLCache(ttl, maxsize=200)` 클래스 + 스냅샷 LRU(`OrderedDict`, `_MAX=50`). 인스턴스: list 60s · dashboard 300s · correlation 300s · sector 300s · macro 300s · quote 60s · live_prices 15s · rebalance 300s · exposure 300s. `invalidate_portfolio_caches(user_id)`가 묶음 무효화. **스레드 안전(B69)**: `threading.Lock`은 dict 조작 구간만 감싸고 `loader()`는 락 밖에서 돈다(dashboard loader가 10-워커 ThreadPool 수 초짜리라 락 안에 넣으면 남의 조회·`invalidate()`가 막힌다) — 그 대가로 **세대 카운터**(`_gen`/`_snap_gen`)가 loader 실행 중 들어온 무효화를 감지해 적재를 건너뛴다. 만료 정리는 **in-place 삭제**(옛 구현은 `self._store = {...}` 재바인딩이라 그 창의 `invalidate(key)`가 버려질 dict에 적용돼 유실됐다). 락 중첩 0(데드락 불가) — `invalidate(ticker)`도 `_snap_lock`을 놓은 뒤 파생 캐시를 무효화한다 |
| `utils.py` | `today_kst()`(달력일 — 컨테이너가 UTC라 bare `date.today()` 금지)·`now_kst()`(사용자 노출 타임스탬프, bare `datetime.now()` 금지), `sanitize()`(NaN/inf 재귀 제거 — **float뿐 아니라 `Decimal`도 검사**), `is_valid_ticker()`(`^[A-Za-z0-9.\-]{1,15}$`), `find_ticker*` 헬퍼 |
| `parallel.py` | `parallel_map(func, items, max_workers=10)` — `ThreadPoolExecutor`, 빈 리스트는 즉시 `[]` |
| `progress.py` | `ProgressTracker` — `threading.Lock` 보호 dict(`running/done/total/current/failed`), 장기 크롤 진행률. `try_start(total)`은 진행 중이면 **상태를 건드리지 않고 False**(이중 실행 거부; `start()`는 무조건 리셋이라 `done > total`을 만든다)이되 **무활동 `_STALE_AFTER`(15분)** 를 넘긴 트래커는 회수한다(백그라운드가 시작조차 못 한 경우의 영구 409 탈출구). `ProgressRegistry`는 키(=사용자)별 트래커 보관소 — `for_key`(등록)·`peek`(등록 없이 읽기, 없으면 초기 상태), 상한 `_MAX=64`이고 축출은 **유휴 또는 고착** 트래커만 |
| `errors.py` | `not_found()`/`already_exists()` `HTTPException` 팩토리 |
| `job_runs.py` | 배치 실행로그. `record(job_id, trigger)` 컨텍스트매니저가 **`Run` 핸들을 yield**(`.run_id` + `.set_status()`). 상태 어휘 `running\|success\|partial\|skipped\|failed`, 본문이 예외를 전파하면 `failed`가 지정을 이긴다. job_id별 최근 `KEEP=20`건 보관. **어느 잡이 `set_status`로 배선됐는지의 정본은 그 모듈 docstring의 수동 목록**이다(여기 복제하지 않는다 — 복제하면 배선이 늘 때마다 드리프트한다). 배선 없는 잡은 실패를 삼키고 정상 종료하면 `success`로 기록되니, 그 잡의 초록을 '내부 오류 없음'으로 읽지 말 것. **`Run.set_payload(dict)`**(신규) — 그 실행이 무엇을 대상으로 했는지를 종료 UPDATE에 `job_runs.payload`(JSONB, nullable)로 함께 싣는다. 부르지 않으면 payload 컬럼을 건드리지 않고(기존 잡 무회귀), payload 쓰기 실패는 버리고 상태만 확정한다(run이 영구 `running`으로 남지 않게). `recent`/`recent_map`이 `payload`도 돌려준다. `cowork_enrich_nightly`가 02:00에 기록하는 `success`는 그 시점엔 「fire 트리거가 접수됨」이지만, 이제 **08:00 `cowork_enrich_verify`가 그 run의 payload(쏜 ticker 목록)를 `tickers.enriched_at`과 대조해 그 run 행의 status/error를 직접 다시 쓴다**(§1.8) — 즉 이 잡의 *최종* 상태는 대조를 거친 값이다 |
| `batch_registry.py` | `BATCHES` 정적 리스트 **35개** — `id`/`label`/`category`/`schedule_desc`/`usage`/`source`/`market`/`editable`/`trigger_kinds`/`manual_endpoint`/`scheduler_job_id`/`timezone`/`default_schedule` + 선택 키 **`exchange`**(거래소 캘린더 코드)·**`session_offset_days`**(세션 판정일 = 실행일 + offset) — 현재 `daily_report_kr`(`XKRX`, 0)·`daily_report_us`(`XNYS`, −1)만 가진다. `GET /api/batches` 응답에 `exchange`가 실린다. `job_id`는 스케줄러 잡 id 및 `job_runs.record` 인자와 반드시 일치 |
| `market_session.py` | 신규 — `exchange_calendars` 래퍼(캘린더 인스턴스 모듈 캐시). `is_session_day(exchange, day)`는 캘린더 범위 밖·로드 실패를 **fail-open(영업일 취급)** 한다. `exchange_for(job_id)`·`session_date_for(job_id, run_dt)`는 레지스트리의 `exchange`/`session_offset_days`를 읽는다(`exchange` 없는 잡은 None = 판정 대상 아님) |
| `enrich_targets.py` | 신규 — `compute_enrich_target_set(now, window_days=30)`: (어느 사용자든 `holding`인 종목) ∪ (최근 30일 `user_events`의 `report_view_open`·`ranking_row_click` 이벤트 ticker ∩ `user_stocks` 추적 종목). 야간 enrich의 대상 집합(ADR `260916-132605`) |
| `enrich_verify.py` | 신규 — 순수 함수 `judge(fired, enriched, window_start)` → `(success\|partial\|failed\|skipped, 미갱신 목록)`. `enriched_at >= window_start`면 갱신으로 보고, aware/naive 불일치 비교는 미갱신으로 명시 분기한다(tz 정합은 호출측 책임) |
| `rate_limit.py` | 무인증 login/register용 IP 슬라이딩 윈도우 레이트리밋(신설, ADR `260823-085145`). `client_ip(request)`는 `CF-Connecting-IP`만 신뢰(`X-Forwarded-For`는 위조 가능이라 미신뢰, 없으면 `request.client.host`로 페일클로즈). `check(key, limit, window_s)`는 프로세스 전역 `OrderedDict[str, deque]`(`_MAX_KEYS=10_000`, LRU 축출)에 판정+기록을 `threading.Lock`으로 원자화한다 — `login`/`register`가 sync `def`라 uvicorn이 스레드풀에서 진짜 병렬 실행하므로 락 없이는 만료 경계 `IndexError`·과다허용·기록 소실이 실제로 재현된다(단일 프로세스 가정 자체는 `backend/Dockerfile` CMD에 `--workers` 없음에 의존 — 워커를 늘리면 워커마다 독립 카운터라 실효 임계가 곱해진다). `backend/routers/auth.py`가 `_enforce_rate_limit`으로 배선: login `10회/5분`, register `3회/1시간`, 초과 시 429 + `Retry-After` 헤더 |
| `schedule_spec.py` | 스케줄 스펙 dict → APScheduler `CronTrigger` kwargs. 스펙에 선택 bool **`skip_holidays`**(신규)가 있으면 검증하고, `describe_schedule`이 「· 휴장일 건너뜀」 접미를 붙인다. `PUT` 배치 스케줄은 `exchange` 없는 배치에 `skip_holidays`를 켜면 422(`routers/batches.py::update_batch_schedule`) |
| `storage/` | 포트폴리오·종목명·스케줄·기대일자 (DB 접근) |

도메인/데이터 서비스(외부 연동은 `INTEGRATIONS.md`에서 상세):

`market/`(시세·재무 파사드) · `market_indicators/`(시장지표 14모듈 — `formation`·`labor`·`inflation`이 2026-08 추가분) · `kiwoom/`·`kis/`(증권사 REST) · `report_generator.py`(762줄, 스냅샷 생성) · `consensus.py`·`consensus_pipeline.py` · `indicators.py`(RSI/EMA/베타 등 numpy·pandas) · `analysis_service.py`(섹터 ETF 11종·매크로 4종 상관) · `kr_sector_service.py`·`us_sector_service.py` · `ranking_service.py` · `investor_service.py`·`short_sell_service.py`·`supply_score.py`·`us_supply.py` · `backlog.py`+`backlog_parser.py` · `disclosures.py`·`agm.py`·`insider_trades.py`·`dividends.py`·`beta.py` · `leverage_service.py`·`lending_service.py` · `guru_scraper.py`·`guru_stats.py` · `digest_service.py` · `recommendation/` · `analyst_reports.py`·**`analyst_lenses.py`**(신규 — 심층 리포트 v2의 계산 렌즈 3·4·5·8 순수 계산 + `build_lens_report`, ADR `261006-232406`)·`tech_reports.py` · `exposure.py`·`rebalance.py` · `scraper.py` · `cowork_trigger.py` · `auth_service.py`.

**yfinance를 임포트하는 19개 모듈**: `services/{scraper, beta, consensus_pipeline, report_generator, dividends, us_supply, analysis_service, ranking_service}`, `services/recommendation/funnel.py`, `services/market/{kr, us, __init__}`, `services/market_indicators/{cache, kospi_signal, earnings}`, `routers/{stocks, calendar, analytics, report}`.

### 1.7 라우터 (`backend/routers/`, 20개)

| 파일 | prefix | 비고 |
|---|---|---|
| `auth.py` | `/api/auth` | 유일하게 인증 없이 여는 표면(ADR-0029) |
| `portfolio.py` | `/api/portfolio` | |
| `watchlist.py` | `/api/watchlist` | |
| `stocks.py` | `/api/stocks` | 882줄. `PUT /enrich/batch`를 `PUT /{ticker}/enrich`보다 **먼저** 등록해야 `enrich`가 티커로 라우팅되지 않는다. 신규 `POST /{ticker}/enrich/request`(온디맨드 갱신 — 7일 초과·미분석이면 `cowork_trigger.fire(..., tickers=[t], chunk=1)`, 종목당 in-flight 가드는 프로세스 인메모리 dict + `threading.Lock`·TTL 15분) |
| `report.py` | `/api` | 649줄 |
| `guru.py` | `/api/guru` | |
| `calendar.py` | `/api` | |
| `digest.py` | `/api` | |
| `market_indicators.py` | `/api/market` | **prefix는 이것 하나** — `/api/market-indicators`는 존재하지 않는다 |
| `analytics.py` | `/api/analytics` | |
| `analysis.py` | `/api/analysis` | |
| `events.py` | `/api/events` | |
| `rankings.py` | `/api` | |
| `investor.py` | `/api` | |
| `short_sell.py` | `/api` | |
| `batches.py` | `/api` | |
| `recommendations.py` | `/api/recommendations` | |
| `analyst_reports.py` | `/api/analyst-reports` | 발행 본문이 v2(구조 축 3종 + 9렌즈)로 교체 — 요청 모델 전부 `extra="forbid"`(`_FORBID`), 계산 렌즈 원자료 검증은 `services/analyst_lenses.py` 상수(`COMPUTED_LENSES`·`UNIT_SCALE`·`TABLE_ENGINES` 등)를 그대로 쓴다 |
| `tech_reports.py` | `/api/tech-reports` | `GET /index`를 `GET /{slug}`보다 **먼저** 등록해야 한다 — `slug` 경로 파라미터가 `Literal` 타입이라 `/{slug}`가 먼저 잡으면 `"index"`가 허용값이 아니어서 **그 자리에서 422로 죽고** 인덱스 핸들러에 도달하지 못한다(`stocks.py`의 `enrich/batch` 순서 함정과 같은 계열). 순서 회귀 가드 `tests/test_tech_reports_index.py` |
| `admin.py` | `/api/admin` | |

문서 정본은 `API_SPEC.md`(전체) / `CLAUDE_COWORK_API.md`(Cowork 스코프). `backend/tests/test_api_doc_sync.py`가 라이브 `app.routes` ↔ 두 문서의 `### \`METHOD /path\`` 헤더를 대조해 **엔드포인트 존재 drift만** 자동 검출한다(요청/응답 스키마·인증 산문은 미검증).

### 1.8 스케줄러 (`backend/scheduler/`)

- **패키지**(단일 `scheduler.py` 아님): `_state.py`(공유 `_scheduler` 인스턴스·상수 — leaf 모듈로 두어 부분초기화 순환 회피) / `jobs.py`(잡 함수 + `_JOB_FUNCS` 매핑) / `schedule.py`(트리거 빌드·리스케줄·시드·누락복구) / `__init__.py`(전부 re-export + `start()`/`stop()`/`reload()`).
- `start()` 순서: `_seed_batch_schedules()` → `editable` 배치 전부 `_reschedule_job` → `_check_missed_report()` → `_seed_rankings_if_empty()` → `_seed_kr_sector_if_empty()` → `_seed_us_sector_if_empty()` → `_scheduler.start()`.
- 트리거는 `CronTrigger(**build_trigger_kwargs(spec), timezone=entry["timezone"])`, 대부분 `Asia/Seoul`.
- `misfire_grace_time`은 **명시된 배치에만** 전달한다 — `None`을 넘기면 APScheduler가 '유예 무제한'으로 해석해 거동이 바뀌므로 미지정 시 인자 자체를 뺀다(현재 `daily_report_kr/us`만 `82800`).
- 스케줄 저장소는 `batch_schedules` 테이블(job_id PK, jsonb) — `_seed_spec_for`가 레거시 `schedules`/`guru_schedules`에서 승계 마이그레이션.
- **휴장일 건너뜀(`skip_holidays`, 신규)** — 스펙의 `skip_holidays`가 켜져 있고 레지스트리에 `exchange`가 있는 배치만 대상이다. 세 지점이 같은 판정(`services/market_session.py`)을 쓴다: ① `scheduler/jobs.py::_holiday_skip`(`_generate_all` 진입 시 세션 판정일이 휴장이면 run을 `skipped`로 남기고 반환, 스펙 조회 실패는 판정 생략 = 기존대로 실행) ② `scheduler/schedule.py::_check_missed_report_for`(기동 누락복구 생략) ③ `services/storage/dates.py::expected_report_date`(「미생성」 판정의 기대일자 후보에서 휴장일 제외). US 리포트는 `session_offset_days=-1`이라 07:00 KST 실행이 **전날** NYSE 세션으로 판정된다.

**등록 배치 35종**(id | market | 기본 스케줄) — `batch_registry.BATCHES` 순서:

`daily_report_kr`|KR|설정 · `daily_report_us`|US|설정 · `consensus`|공통|리포트에 내장(스케줄러 잡 없음 — `scheduler_job_id: None`) · `daily_digest`|공통|매일 08:00 · `backlog_fetch`|KR|일 04:00 · `dividend_fetch`|공통|일 05:00 · `beta_fetch`|공통|일 05:30 · `disclosure_fetch`|KR|매일 07:30 · `agm_fetch`|KR|매일 08:00 · `insider_fetch`|KR|매일 07:45 · `earnings_kr`/`earnings_us`|일 03:00 · `monthly_kr`/`monthly_us`|매월 1일 02:00 · `macro_signals_fetch`|US|매일 06:00 · `business_formation_fetch`|US|매일 06:10 · `labor_surveys_fetch`|US|매일 06:20 · `trimmed_inflation_fetch`|US|매일 06:30 · `fx_fetch`|공통|매일 06:40 · `kospi_signal_fetch`|KR|평일 08:30 · `leverage_fetch`|KR|매일 07:00 · `lending_fetch`|KR|매월 5일 08:00 · `kr_rankings_fetch`|KR|장중 10분 · `us_rankings_fetch`|US|장중 10분 · `investor_trend_fetch`|KR|매일 18:00 · `short_sell_fetch`|KR|매일 18:30 · `supply_score_fetch`|KR|매일 19:00 · `kr_sector_fetch`|KR|매일 16:00 · `us_sector_fetch`|US|매일 07:20 · **`cowork_enrich_nightly`|공통|매일 02:00** · **`cowork_enrich_verify`|공통|매일 08:00** · `guru_crawl`|공통|설정 · `recommendation_kr`|KR|매일 20:30 · `recommendation_us`|US|매일 07:00 · `us_supply_fetch`|US|일 06:00.

2026-08 추가분(`macro_signals_fetch` 이후 4종, `business_formation_fetch`~`fx_fetch`)은 06:10~06:40 KST에 몰려 있다 — 앞선 `macro_signals_fetch`(06:00)와 같은 FRED 창을 10분 간격으로 나눠 쓴다. `fx_fetch`는 신설 이유가 다르다: 환율은 요청경로 증분(`get_fx`)이 이미 있었지만 소비자가 시장지표 탭 **밖**에도 있어(`routers/stocks.py::_usdkrw_rate` · `services/digest_service.py`, 둘 다 나이 검사 없는 raw `_mc_load("fx")`) 아무도 탭을 안 열면 포트폴리오 KRW 환산이 무기한 stale해졌다(`INTEGRATIONS.md` §10.1).

**`cowork_enrich_nightly`(ADR `260913-013425` → 대상 개정 ADR `260916-132605`)와 `cowork_enrich_verify`는 다른 33종과 성격이 다르다** — 02:00 잡(`scheduler/jobs.py::_run_nightly_enrich`)이 하는 일은 **갱신 대상 집합**(`services/enrich_targets.py::compute_enrich_target_set` — 보유 ∪ 30일 열람, 더는 `storage.get_global_portfolio` 전량이 아니다)을 실어 `cowork_trigger.fire(..., tickers=, model="opus", chunk=5)` 하나를 쏘고 `run.set_payload({"tickers", "chunk", "model"})`로 쏜 목록을 남기는 것뿐이다. 실제 청크 분할·순차 세션 스폰은 `scripts/cowork-fire-listener.py`라는 **다른 프로세스**가 수 시간에 걸쳐 수행한다(§3.4·`INTEGRATIONS.md` §9.3). 08:00 잡(`_verify_nightly_enrich`)은 최신 `cowork_enrich_nightly` run을 **`job_runs.recent()`가 아니라 직접 `query`로** 읽고(`recent()`는 DB 예외를 `[]`로 삼켜 「조회 실패」가 「run 없음」으로 붕괴하므로), 24시간보다 오래된 run이면 `failed`, payload가 없으면 `skipped`, 아니면 `enrich_verify.judge`로 판정해 **그 02:00 run 행을 UPDATE**하고 자기 run에도 같은 상태를 남긴다. 둘 다 `manual_endpoint: None`, `trigger_kinds: ["auto"]`뿐.

배치 id를 추가·은퇴할 때 갱신할 테스트 지점은 **4파일 8곳 이상**이다(`test_scheduler_seed`·`test_batch_market_split`·`test_batches_router`·`test_macro_signals_batch`). 흔한 grep 패턴(`BATCHES) ==`·`len(data) ==`·`EXPECTED_IDS`)이 그중 일부에 **블라인드**하다 — `test_scheduler_seed.py`의 `set(...) ==` 2곳, `test_batch_market_split.py`의 `_MARKET_BY_ID`(id→market 완전 매핑 dict)와 시장별 개수 dict(현재 `{"KR": 16, "US": 11, "공통": 8}`)다. 실제 게이트는 grep이 아니라 **전체 스위트**이니 네 파일을 직접 열 것.

### 1.9 환경변수 (이름만)

- `.env`(루트, docker-compose 보간용): `FRED_API_KEY`, `KITA_API_KEY`.
- `backend/.env.docker`(gitignored, 컨테이너 `env_file`): `DATABASE_URL`, `JWT_SECRET`, `SESSION_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `ANTHROPIC_API_KEY`, `FRED_API_KEY`, `KITA_API_KEY`, `KOFIA_API_KEY`, `DART_API_KEY`, `FRONTEND_URL`, `COWORK_API_KEY`, `KIWOOM_BASE_URL`, `KIWOOM_APP_KEY`, `KIWOOM_SECRET_KEY`, `KIS_APP_KEY`, `KIS_APP_SECRET`, `COWORK_ROUTINE_FIRE_URL`, `COWORK_ROUTINE_FIRE_TOKEN`.
- 코드가 읽지만 `.env.docker` 목록에 **없는** 키: `TELEGRAM_BOT_TOKEN`·`TELEGRAM_CHAT_ID`(`services/digest_service.py`의 `send_telegram` — 미설정이면 조용히 스킵), `KIS_BASE_URL`(기본값 있음), `POSTGRES_PASSWORD`(compose용).
- `.env.docker`에 있지만 백엔드가 **쓰지 않는** 키: `ANTHROPIC_API_KEY`(백엔드에 LLM 호출 없음).
- 소비 빈도 상위: `FRONTEND_URL`(9) · `DART_API_KEY`(7) · `FRED_API_KEY`(4) · `JWT_SECRET`(3).
- **읽는 방식이 두 가지**이고 의미가 다르다 — `os.environ["X"]`(없으면 KeyError=fail-fast: `SESSION_SECRET`, `DATABASE_URL`, `JWT_SECRET`, OAuth 시크릿) vs `os.getenv("X", "")`/`os.environ.get`(미설정 시 **휴면**: 키움·KIS·DART·FRED·KOFIA·Cowork fire). 후자는 "키 미설정이 안전 기본값"이라는 설계 — 코드를 먼저 머지해도 무해하다.
- 클라이언트 모듈은 env를 **호출 시점에** 읽는다(`_creds()`/`_base_url()` 함수) — 테스트에서 monkeypatch 가능하게 하려는 의도(키움/KIS 클라이언트가 동일 패턴으로 동결).

### 1.10 백엔드 테스트 스택

- `backend/pytest.ini`: `testpaths = tests`, `pythonpath = .`. 실행 `cd backend && .venv/bin/python -m pytest`.
- `tests/conftest.py`:
  - `sys.path`에 backend 루트 삽입, `main.app`에 `app.dependency_overrides[get_current_user] = lambda: "test-user-id"`를 **모듈 레벨**로 건다.
  - `client` fixture = `TestClient(app)`.
  - autouse `_clear_quote_cache` — 테스트 간 quote TTL 캐시 교차오염 차단.
  - autouse **`_block_real_db`** — `services.db._get_pool`을 raise로 monkeypatch. 로컬 `DATABASE_URL`이 라이브 Docker postgres를 가리켜 테스트가 prod 데이터를 덮은 사고(005930 스냅샷 클로버) 이후 도입. **가드가 raise하면 그 테스트가 실 DB에 닿고 있다는 뜻이므로 가드를 풀지 말고 mock을 추가**한다.
- 다수 라우터 테스트는 conftest의 `client`가 아니라 **모듈 상단에서 `FastAPI()`를 직접 만들어** `app.dependency_overrides`로 auth를 우회한다(`test_stocks_router.py`, `test_consensus_router.py` 등) — conftest는 `main.app`의 `get_current_user`만 override하므로 이 자체-app 테스트엔 안 걸린다.
- 특수 테스트: `test_api_doc_sync.py`(문서 drift), `test_no_print.py`(앱 코드 `print(` 0건 단언), `tests/_routes.py`(라우트 열거 헬퍼), `tests/fixtures/`.

### 1.11 로깅 규약

- 모듈 `logger = logging.getLogger(__name__)`로 통일, **`print` 신규 금지**(`tests/test_no_print.py`가 단언).
- 포맷 `logger.x(f"[Component] <무엇> (<ids>): {e}")` — formatter에 이름 프리픽스가 없어 메시지 안의 `[Component]` 마커가 유일한 grep 앵커다. PascalCase·개념당 1스펠링(`[Cache]`, `[Migrate]`, `[FX]`, `[Index]`, `[Commodities]`, `[Econ]`, `[KospiFutures]`, `[UsSector]`, `[ShortSell]`, `[InvestorTrend]`, `[CoworkTrigger]`, `[Report]`, `[Consensus]`, `[Scheduler]` …).
- 레벨: `warning`=graceful 담화(외부 fetch 실패·폴백) / `error`=예상치 못함·데이터 손실(아껴 씀) / `info`=배치·라이프사이클.

---

## 2. 프론트엔드 — React 19 / Vite 8

### 2.1 의존성 (`frontend/package.json`)

**runtime**: `react` ^19.2.5 · `react-dom` ^19.2.5 · `react-router-dom` ^7.18.5 · `axios` ^1.22.0 · `recharts` ^3.8.1. **그게 전부다** — UI 프레임워크·CSS-in-JS·상태관리 라이브러리 없음(**plain CSS**, TailwindCSS 아님).

**dev**: `vite` ^8.1.7 · `@vitejs/plugin-react` ^6 · `vite-plugin-pwa` ^1.3.0 · `vitest` ^4.1.12 · `jsdom` ^29 · `@testing-library/react` ^16.3.2 · `@testing-library/jest-dom` ^6 · `eslint` ^10.15.0 + `@eslint/js` + `eslint-plugin-react-hooks` ^7 + `eslint-plugin-react-refresh` + `globals` · `@types/react*`.

스크립트: `dev`(vite) · `build`(vite build) · `test`(vitest run) · `lint`(eslint .) · `preview`.

### 2.2 `frontend/vite.config.js`

- **플러그인 3종**
  1. `react()`
  2. `VitePWA({...})` — `registerType: 'autoUpdate'`, `injectRegister: 'auto'`. workbox: `cacheId: 'portfolion-<BUILD_DATE>'`(모듈 로드 시각 `YYYYMMDDHHmmss`), `globPatterns: ['**/*.{js,css,svg,png,woff2}']`, `skipWaiting: true`, `clientsClaim: true`, `navigateFallback: null`. `runtimeCaching`은 **2건뿐**: Google Fonts(CacheFirst 1년) · jsdelivr CDN(CacheFirst 1년). manifest: name `PortfoliOn`, `display: standalone`, `theme_color`/`background_color` `#f6f6f4`, `lang: 'ko'`.
     ⚠️ **`/api/` NetworkFirst 규칙은 제거됐다(ADR-0036)** — Workbox는 URL만으로 캐시 키를 잡고 `Authorization` 헤더도 `Vary`도 키에 안 들어가므로 같은 URL이면 **어느 사용자의 응답이든 같은 한 항목**이었다(A 로그아웃 → 5분 내 B 로그인 → 네트워크 실패·10초 타임아웃 시 A의 보유종목이 B에게 서빙, 게다가 `/api/auth/*`만 제외돼 있어 **신원은 B·데이터는 A**). 부수로 10초 타임아웃 폴백이 최대 5분 된 시세를 "방금"으로 표시하던 무표시 stale도 함께 사라졌다. **인증된 API 응답은 SW에 캐시하지 않는다**가 이제 규칙이고, 새 런타임 캐시 규칙을 되살리지 말 것.
     규칙 제거만으로는 이미 기기에 저장된 `api-cache` 저장소가 남는다(`cleanupOutdatedCaches`는 precache만 다룬다) → `src/apiCachePurge.js`의 `purgeApiCache()`가 `caches.delete('api-cache')`를 **두 지점**에서 돈다: `main.jsx`(부팅 1회) + `App.jsx::doLogout`. 후자가 필요한 이유는 `doLogout`이 SPA 전용(리로드 없음)이라 "A 로그아웃 → 같은 문서에서 B 로그인"이 부팅을 재실행하지 않기 때문이고, **옛 SW가 아직 살아 있는 전환 창 한정 보험**이다(새 SW 활성 후엔 채우는 자가 없어 no-op). `caches` 부재(jsdom)·delete 거절 모두 던지지 않고 `console.warn`으로만 남긴다.
  3. **커스텀 `sw-cache-bust`**(`apply: 'build'`, `closeBundle` post) — `dist/index.html`의 `registerSW.js`·`manifest.webmanifest`와 `registerSW.js` 안의 `/sw.js`에 `?<BUILD_DATE>` 쿼리를 붙인다. `configResolved`에서 **실제 `config.build.outDir`를 캡처**한다 — `dist` 하드코딩이던 시절 `--outDir` throwaway 빌드가 라이브 `dist/index.html`을 매 빌드 오염시켰다.
- **`test`**: `{ environment: 'jsdom', globals: true, setupFiles: './src/test/setup.js' }` — 별도 vitest 설정 파일 없이 vite config에 얹혀 있다.
- **`build.rollupOptions.output.manualChunks`**: Vite 8 = **rolldown 번들러라 함수 형식만** 받는다(객체형은 `Expected Function but received Object`로 빌드 실패). 현재 분기 — `node_modules` 아니면 undefined, `recharts`/`/d3-`/`victory-vendor` → `'charts'`, 나머지 → `'vendor'`.
- **`server`**: port 5173, `/api` → `http://localhost:8000` 프록시(`changeOrigin`), `watch: { usePolling: true, interval: 500 }`.

### 2.3 `frontend/index.html` — 첫 페인트 계약

`<head>` 안의 **순서 자체가 계약**이다:
1. 인라인 `<style>`로 `html{background:#f6f6f4}` / `html[data-theme="dark"]{background:#171310}` — `data-theme`만 세우고 배경을 안 칠하면 번들 CSS 로드 전까지 브라우저 기본 흰색이라 플래시가 남는다.
2. **테마 부트스트랩 동기 스크립트** — `localStorage.theme==='dark'`면 `<html data-theme="dark">` + `meta[theme-color]` 교체. `<!-- theme-boot:start/end -->` 마커로 감싸여 있고 **`src/themeBoot.js`와 바이트 동일**해야 한다(테스트가 지킨다: `theme-boot-twin.test.js`, `theme-boot-exec.test.js`, `theme-boot-handoff.test.jsx`).
3. **폰트 `<link rel="stylesheet">`는 반드시 그 뒤** — 동기 스크립트는 자기보다 앞선 미완료 스타일시트가 로드될 때까지 실행이 차단되는데, 이 링크들은 외부 CDN이라 지연이 크다.
4. OAuth 스플래시 `<style>` + `#root` 안의 `#oauth-splash`(마커 `<!-- oauth-splash:start/end -->`, `src/oauthSplash.js`와 쌍 — `oauth-splash-twin.test.js`). `<script>`가 `/[?&](oauth|error)=/.test(location.search)`일 때만 `hidden`을 푼다.
   ⚠️ **React `createRoot().render()`가 첫 커밋에서 `#root`의 정적 자식을 지운다** — 스플래시 제거 코드가 따로 없는 이유이자, 인계 구간(그 순간 `authLoading`이 아직 true면 빈 화면)이 실재하는 이유.
5. 외부 CDN 4곳: `fonts.googleapis.com`/`fonts.gstatic.com` preconnect + Inter·Noto Serif KR 스타일시트, `cdn.jsdelivr.net` preconnect + Pretendard v1.3.9 스타일시트.

### 2.4 `frontend/src/` 레이아웃

```
src/
  main.jsx        createRoot + StrictMode. CSS 임포트 순서: styles/tokens.css → styles/motion.css → index.css
                  + purgeApiCache() 부팅 1회 호출(ADR-0036)
  apiCachePurge.js  caches.delete('api-cache') 한 키만. 소비처 2곳(main.jsx 부팅 · App.jsx doLogout)
  App.jsx         BrowserRouter + AuthProvider + ToastProvider, 라우트 정의, doLogout
  api.js          axios 인스턴스(§2.5)
  routes.js       REDIRECTS 구URL→신규 라우트 맵(ADR-0025) — App.jsx와 route-redirects 테스트가 공유
  navSections.js  nav IA 5섹션 단일 소스 — NAV_SECTIONS + matchesSection/matchesItem
  themeBoot.js / oauthSplash.js   index.html 인라인 코드의 트윈(테스트가 동일성 단언)
  utils.js utils.test.js
  index.css App.css
  styles/         tokens.css · motion.css · pc.css · mobile.css · guru.css
  contexts/       AuthContext.jsx
  hooks/          훅 19개 (§2.6) + co-located 테스트 7
  pages/          49 파일
  routes/         AnalystReportsRoute.jsx — admin 게이트(loading이면 null, 비-admin은 /reports로 replace)
  components/     최상위 + market/ portfolio/ reports/ recommendations/ tech/ sketches/ ui/
  utils/          analytics.js diag.js guruName.js marketHours.js oauthHistory.js priceFlash.js pwa.js
  glossary/       terms.js match.js
  test/           53개 통합/회귀 테스트 + setup.js
  assets/
```

- **`navSections.js`가 nav 단일 소스** — 소비처 3곳이 파생한다: `components/Masthead.jsx`(PC 카테고리+서브바), `components/MobileNav.jsx`(모바일 하단 탭바), `pages/ResearchShell.jsx`(모바일 seg). 아이콘 매핑은 소비처마다 달라(`components/sketches` vs `components/ui/icons`) 공유 모듈엔 순수 경로·라벨 데이터만 둔다. 회귀 가드 `src/test/nav-active-matching.test.jsx`.
  `matchesItem`은 `item.match`로 **문자열 하나 또는 배열**을 받는다(`Array.isArray` 분기 후 `some(startsWith)`) — 「심층 리포트」 항목이 nav에서 빠지고 그 경로들이 「리포트」 항목에 흡수되면서(ADR-0047) 한 항목이 접두사 관계 없는 여러 경로(`/reports` + `/analyst-report`)를 덮어야 했기 때문이다. 접두사 매칭은 앱 전역 관례이고, 형제 항목끼리 접두사 관계가 생기면 그때 세그먼트 경계 매칭으로 올려야 한다(현재 그런 쌍은 없다).
  ⚠️ **`MobileNav`는 권한 필터와 이벤트명을 둘 다 `section.perm`에서 뽑는다**(`menuPermissions.includes(s.perm)` · `trackEvent('nav_' + section.perm)`); `section.key`는 아이콘 매핑과 React key 전용이다. 이름이 비슷해 이벤트명을 `section.key`로 파생하기 쉬운데, 그러면 백엔드 `routers/events.py::VALID_EVENTS` 화이트리스트에서 조용히 탈락한다(요청은 200이고 이벤트만 사라진다 — 예: 일정 탭의 `key`는 `schedule`, `perm`은 `research`).
- **`components/ui/`가 디자인 시스템 프리미티브**: `Badge`·`Button`·`Card`·`Input`·`Stat`·`Skeleton`·`icons.jsx` + 도메인 배지 3종(`GuruActivityBadge`·`InsiderBadge`·`SupplyBadge`), 배럴 `index.js`.
- **`components/ErrorBoundary.jsx`**(신규, class component) — 렌더 트리 예외 1건이 앱 전체를 백지로 만드는 것을 막는 최소 경계. 두 지점에서 감싼다: `main.jsx`(앱 전역, 1회) + `App.jsx`(라우트 영역, `key={location.key}`로 라우트 전환마다 리셋). React 공식 한계대로 렌더·라이프사이클 throw만 잡는다 — 이벤트 핸들러·Promise 거부·타이머 콜백의 throw는 안 걸린다. 자동 새로고침 없음(폴백 버튼이 유일한 복구 경로 — 자동 리로드를 넣으면 렌더 throw 재발 시 무한 루프가 된다).
- 라우트(`App.jsx`): `/reports` `/recommend` `/ranking` `/compare` `/calendar` `/dividends` `/digest` `/analyst-reports` `/analyst-report/:ticker/:date` `/tech-reports` `/tech-report/:slug` **`/tech-anatomy/:slug`**(이상 `<ResearchShell>` 래핑) · `/portfolio` · `/market/indicators` `/market/flow` · `/guru` `/guru/:id` · `/settings` · `/admin-analytics` · `/dev/showcase`. `/tech-anatomy/:slug`는 nav 항목이 없다 — 진입은 목록 카드 링크와 리포트 상단 상호링크 2곳뿐이다.

### 2.5 API 클라이언트 (`frontend/src/api.js`)

- `axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || '' })` — **프론트가 읽는 유일한 Vite 환경변수**(코드 내 4곳). 미설정 시 상대경로(nginx 동일 오리진).
- 요청 인터셉터: `localStorage.access_token` → `Authorization: Bearer`.
- **응답 인터셉터(401) — 이제 즉시 로그아웃이 아니라 반사적 토큰 갱신을 한 번 시도한다(task#336)**: `config._retried`가 아직 없고 `refresh_token`이 있으면 `refreshTokens()`(모듈 레벨 **단일비행** in-flight promise — 동시에 여러 요청이 401을 맞아도 `/api/auth/refresh`는 1회만 나간다)을 기다려 새 access_token으로 원 요청을 1회 재시도한다. 갱신이 실패하거나(토큰 없음·응답 비정상·타임아웃) 재시도할 자격이 없으면 `logoutRedirect()`(두 토큰 제거 + `window.location.replace('/')`, `replace`라 만료 시점 딥링크가 히스토리에 안 남는다).
  `refreshTokens()`의 안전장치 셋: ① **10초 타임아웃**(`AbortController` + `setTimeout` — `AbortSignal.timeout`은 Safari 16+ 전용이라 구형 iOS PWA 지원 때문에 안 쓴다; 타임아웃이 없으면 응답이 무기한 pending일 때 in-flight promise가 영영 안 비워져 이후 모든 401이 거기 걸린다) ② **`stillCurrent` 가드**(요청이 나가 있는 동안 로그아웃 또는 다른 탭의 회전이 저장된 `refresh_token`을 이미 바꿔놨으면 이 응답으로 덮지 않는다 — 로그아웃이었다면 새로 발급된 토큰을 버리는 게 맞고, 다른 탭이 먼저 회전했다면 그 최신값을 보존하는 게 맞다) ③ 성공·실패 **무관하게 `finally`에서 `refreshInFlight = null`**(안 비우면 첫 실패가 세션 내내 갱신을 막는다). 원요청 재시도는 `config.headers`를 새 토큰으로 덮은 뒤 `api.request(config)`로.
- axios를 거치지 않는 fetch도 있다: `App.jsx`의 `doLogout`(`/api/auth/logout`), `utils/analytics.js`의 `trackEvent`(`/api/events`, 토큰 없으면 no-op·실패는 `.catch(() => {})`로 삼킴).

### 2.6 훅 (`frontend/src/hooks/`, 훅 19개 + co-located 테스트 7)

인증·부팅: `useAuth` · `useAuthBootstrap`(OAuth 코드교환 + `history.replaceState`로 search 제거 + 부팅 구간 계측 `bootTimings()`) · `useBfcacheAuthGuard`(뒤로가기 캐시 복원 시 세션 in-place 뒤집기, ADR-0035) · `useSwUpdateReload`.
데이터: `usePortfolioData` · `useTrackedStocks` · `useReportList` · `useReportFilters` · `useReportGeneration` · `useStockManagement` · **`useTechIndex`**(`GET /api/tech-reports/index` — 종목↔기술 역인덱스) · **`useEnrichOnDemand`**(신규 — 리포트 상세 진입마다 `POST /api/stocks/{ticker}/enrich/request` 1회, `fired:true`일 때만 `GET /api/report/{ticker}/{date}`를 30초 간격으로 **유계** 폴링(`MAX_TICKS=30`·`MAX_FAIL_STREAK=3`·언마운트) — 완료 판정은 첫 폴의 `enriched_at`을 baseline으로 한 변화. `fired:false`와 404(옛 백엔드)는 조용히 끝낸다).
UI: `useTheme` · `useIsMobile` · `useBodyScrollLock` · `useCountUp` · `usePriceFlash` · `useReveal` · **`useActiveChapter`**(스크롤 위치 → 현재 장, 주요기술 리포트 목차·플로팅 바).

**`useTechIndex`는 실패를 빈 배열로 붕괴시키지 않는다** — 조회 실패는 `null` 반환 + `failed` 플래그이고, 소비처(포트폴리오 「기술 노출」 카드)는 그때 카드를 아예 숨긴다. 빈 배열의 의미가 셋(아직 안 옴 · 받았는데 0건 · 조회 실패)이라 `ready` 하나로는 「없음」이라는 거짓 진술을 막을 수 없다. 실패는 캐시하지 않아 다음 마운트가 재시도한다.

**`useSwUpdateReload`**는 이 스택 조합의 구멍을 메운다 — `vite-plugin-pwa`의 `autoUpdate`+`skipWaiting`+`clientsClaim`은 새 SW가 열린 탭을 즉시 claim하지만 **앱을 리로드하진 않아** 열린 탭이 무기한 옛 번들을 실행한다. 훅이 라우트 전환·탭 재활성 시점에 그 창을 닫는다. 마운트 시점 `navigator.serviceWorker.controller` 유무(`hadController`)로 "첫 SW 설치"와 "진짜 갱신"을 가른다(안 가르면 첫 방문마다 리로드).

### 2.7 프론트 테스트 스택

- vitest + jsdom + `@testing-library/react`, `setupFiles`는 `@testing-library/jest-dom` 임포트 한 줄.
- 테스트 파일 105개 — 컴포넌트·훅 옆 co-located 52개(`*.test.js[x]`)와 `src/test/` 53개(크로스컷 회귀)로 나뉜다. 이번 구간에 늘어난 `src/test/`의 대부분은 비동기 레이스 회귀(`*-race.test.jsx`·`*-poll-overlap.test.jsx`)다.
- **jsdom 한계가 테스트 설계를 규정한다**: `ResponsiveContainer`가 0크기라 **recharts는 렌더되지 않는다** → 차트 테스트는 SVG가 아니라 주변 DOM(범례 텍스트·캡션·분기)을 단언한다. 레이아웃 수치·색 적용·잘림은 원리적으로 볼 수 없다 → 라이브 Playwright 프로브가 그 축의 게이트(§3.4).

### 2.8 ESLint (`frontend/eslint.config.js`)

flat config. `globalIgnores(['dist'])` + `**/*.{js,jsx}`에 `js.configs.recommended` · `reactHooks.configs.flat.recommended` · `reactRefresh.configs.vite`. `languageOptions.globals = globals.browser`, `parserOptions.ecmaFeatures.jsx`. **`console.*`에 대한 lint 가드는 없다**(규약만 존재).

---

## 3. 인프라 · 배포

### 3.1 컨테이너 (`docker-compose.yml` — `backend`·`nginx`만 정의, task#386)

| 서비스 | 이미지/빌드 | 포트 | 볼륨 |
|---|---|---|---|
| `backend` | `build: ./backend` · `env_file: .env`(실행 자리 `~/runtime/portfolion/prod/.env`) · `mem_limit: 1g` | (미노출, 내부 8000) | — |
| `nginx` | `build: nginx/Dockerfile`(프론트 dist를 이미지에 굽는다) · `depends_on: backend` · `mem_limit: 64m` | `127.0.0.1:${TAEBRO_HTTP_PORT}:80`(루프백 전용 — prod 80·dev 8084, `bin/deploy`가 주입) | — (마운트 없음) |
| `postgres` — **배포 compose 밖** | `postgres:16-alpine`, 정의는 `deploy/legacy-postgres.compose.yml`에 보존 | `127.0.0.1:5432:5432`(루프백 전용) | `pgdata`(볼륨 `portfolion_pgdata`) + `auth_schema.sql`→`01-auth.sql`, `app_schema.sql`→`02-app.sql` |

`certbot` 서비스와 `./certbot/*` 볼륨은 **은퇴했다(task#384)** — TLS는 Cloudflare가 종단하고(터널 → `localhost:80`), 443 게시·인증서 갱신 컨테이너는 없다. 그래서 **런타임은 3컨테이너**다: `backend`·`nginx`(compose 소유, 프로젝트 `portfolion`) + `postgres`(컨테이너 `portfolion-postgres-1`, 배포 compose 밖 — 아래 ⚠️).

`postgres` healthcheck는 `pg_isready -U portfolion`(5s 간격·10회, 보존 정의 `deploy/legacy-postgres.compose.yml`에 있다). `backend`/`nginx`는 compose에서 `restart: unless-stopped`, `backend`에 compose healthcheck는 없다(헬스는 `bin/deploy`가 `/health`로 본다, §3.3).

⚠️ **포트 게시가 전부 `127.0.0.1`로 좁혀졌다(B82 대응)** — 이전엔 `5432:5432`/`80:80`/`443:443`으로 전 인터페이스에 열려 있어 LAN에서 postgres·nginx에 직접 도달할 수 있었다(`CF-Connecting-IP` 위조로 로그인 레이트리밋을 우회하거나 표적 잠금을 거는 경로). 공개 경로는 Cloudflare Tunnel(`cloudflared` → `http://localhost:80`)뿐이라는 전제(ADR `260823-085145`)를 배포 구성으로 실제 강제한 것. 호스트 `127.0.0.1:5432`를 보고 접속하는 곳의 전수 목록(공용 postgres 이전 체크리스트)은 `docs/ops/postgres-5432-consumers.md`. `POSTGRES_PASSWORD`는 **폴백이 제거돼 `${POSTGRES_PASSWORD:?...}`로 미설정 시 `docker compose` 자체가 실패**한다(task#386 이후 이 보간은 보존 정의 `deploy/legacy-postgres.compose.yml`에 남아 있고, 비밀 정본은 `~/runtime/portfolion/prod/.env`(600) — `backend/.env.docker`는 그것을 가리키는 심링크) — 옛 폴백값이 공개 저장소 커밋 이력에 남아 실운영 크리덴셜로 쓰이고 있었기 때문(B21). 비밀번호 교체 절차는 `scripts/rotate-postgres-password.sh`(§3.4).

⚠️ **postgres는 배포 compose에 없다**(ADR `261011-074335` 결정 1) — `bin/deploy`가 매번 `up --force-recreate`라 넣으면 유일한 prod DB 컨테이너가 배포마다 재생성된다. 컨테이너는 그대로 두고(compose orphan 경고만) backend가 `portfolion_default` 네트워크의 `postgres:5432`로 붙는다. backend·nginx는 이제 compose 소유라 `docker compose ps`에 잡힌다(옛 「`docker run`이라 안 잡힌다」는 `deploy.sh` 은퇴와 함께 사라졌다). ⑥-2(공용 DB 이전)까지 이 상태다.

**Cloudflare Tunnel**(`portfolion.taebro.com` → localhost:80)은 compose 서비스가 아니라 launchd로 돈다.

### 3.2 nginx (`nginx/nginx.conf`)

단일 `server { listen 80 }`뿐이다(acme-challenge location과 주석 처리돼 있던 443 블록은 certbot 은퇴와 함께 제거됐다, task#384). location 우선순위 순:
- `/health` → `proxy_pass http://backend:8000`
- `/api/` → `proxy_pass http://backend:8000` + `Host`/`X-Real-IP`/`X-Forwarded-For`/`X-Forwarded-Proto`
- `= /index.html` → **캐시 금지**(`no-cache, no-store, must-revalidate` + Pragma + Expires 0)
- `~* ^/(sw\.js|workbox-[^/]+\.js)$` → **캐시 금지**(해시 없는 파일명)
- `~* \.(js|css|png|jpg|jpeg|gif|ico|svg|woff2?)$` → `public, max-age=31536000, immutable`(Vite 해시 파일명)
- `/` → `try_files $uri /index.html`(SPA 폴백)

### 3.3 배포 파이프라인

**단일 경로다**(task#386, ADR `261011-074335`가 `261009-105247`을 대체; 계약 정본 `~/runtime/taebro-infra/docs/CONTRACT.md` v5) — `git push origin main` → self-hosted 러너(`~/actions-runner-portfolion`, arm64, `runs-on: [self-hosted, ARM64]`) → `.github/workflows/deploy.yml` → `~/runtime/taebro-infra/bin/deploy portfolion prod`. `dev` 브랜치 push는 dev 스택(127.0.0.1:8084, task#387). 트리거는 `push: [main, dev]` + `workflow_dispatch`이고 `.forge/**`·`**/*.md`만 바뀐 push는 `paths-ignore`로 배포하지 않으며, PR 트리거는 없다(공개 레포라 포크 PR이 호스트 러너에서 코드를 실행하는 구멍이 된다). `concurrency: deploy-<ref>`.

옛 경로(task#386 은퇴): 러너 잡 `scripts/runner-deploy.sh` + launchd 폴러 `scripts/auto-deploy-poll.sh`(2분 주기)가 배포 기록 `~/.portfolion-deployed-sha`(`DEPLOY_MARKER`)를 `origin/main`과 대조해 옛 `deploy.sh`(`docker run` 4단계)를 부르던 이중 경로였다. 실패 기록 `~/.portfolion-deploy-failed-sha`·`/tmp/portfolion-deploy.lock`·폴러 로그·회귀 가드 `scripts/test_deploy_guard.py`(40테스트)와 함께 모두 삭제됐다. 옛 부팅 잡 `com.portfolion.docker-compose`(`scripts/start-docker-compose.sh`·`apply-docker-autostart.sh`·plist)도 은퇴했고 재부팅 복구는 Docker Desktop 자동 시작 + `restart: unless-stopped`다. 은퇴 작업은 1회성 `scripts/cutover/01-retire-launchd.sh`·`02-prod-cutover.sh`가 했다.

**`bin/deploy portfolion prod`** 순서:
1. 러너 체크아웃에서 이미지 빌드 — `portfolion-backend`(`./backend`)·`portfolion-nginx`(`nginx/Dockerfile` 멀티스테이지: `node:24-alpine`에서 `npm ci` + `npm run build` → `nginx:alpine`에 `nginx.conf`와 dist를 COPY, 루트 `.dockerignore`가 frontend·nginx.conf만 들인다).
2. 돌던 이미지를 `:prev`로 태그.
3. `docker-compose.yml`만 실행 자리 `~/runtime/portfolion/prod/`로 복사 — 거기엔 이 파일과 `.env`(비밀 정본, 600)만 있다.
4. 거기서 `compose up -d --no-build --force-recreate`.
5. 헬스 — `/health` 본문에 `portfolion`(`deploy/taebro.env`: `HEALTH_PATH=/health`·`HEALTH_EXPECT=portfolion`·`HEALTH_TIMEOUT=600` — 기동 배치로 포트가 수 분 안 열리는 창을 정상 기동으로 보려는 값이다). `/health`는 `{"status":"ok","service":"portfolion"}`.
6. 세대 기록 `~/runtime/portfolion/prod/.taebro-deploy`(`generation=<YYMMDD-HHMMSS>-<커밋7자>`).
7. 실패 시 `:prev`로 자동 롤백(첫 배포는 롤백 대상 없음). 잠금은 실행 자리의 `.taebro-deploy.lock`(infra 소유).

**종료코드**: 0 성공 · 1 실패+롤백 성공 · 2 실패+롤백 실패(다운 가능) · 3 시작 전 거부(변경 없음). 옛 `deploy.sh`의 「2 = 사전 거부 · 1 = 실패」(은퇴)와 의미가 다르다.

**판정·운영**: 배포 판정은 Deploy run success(`headSha`로) + 세대 기록이다(옛 `배포된 커밋:` 줄·기록 SHA·폴러 로그 `Deploy complete`는 은퇴한 판정). 수동 재배포 `gh workflow run deploy.yml --ref main`, 롤백 `~/runtime/taebro-infra/bin/deploy --rollback portfolion prod <세대>`. 러너 등록·재설치(`config.sh`·`svc.sh`)는 에이전트 하드 차단이라 사람 몫이다.

**프론트도 같은 배포로 나간다** — nginx가 `frontend/dist`를 마운트하지 않고 이미지에 굽는다. 옛 「로컬 `npm run build`는 배포 없이 즉시 라이브 ↔ 백엔드는 지연 → 새 프론트 ↔ 옛 백엔드 창」 비대칭은 은퇴했다. 로컬 빌드는 라이브에 영향이 없고, 라이브를 재는 프로브가 도는 동안의 push·`gh workflow run`이 배포성 행위다.

**`SCHEDULER_ENABLED=false`**면 `main.py` lifespan이 스케줄러를 건너뛴다(dev 스택용 — prod DB 복사본에서 배치가 돌지 않게; 미설정=켜짐, ADR 결정 3).

### 3.4 도구 워크스페이스 (`scripts/`, 188개 엔트리)

- **`scripts/package.json`** = `{ "name": "portfolion-screenshots", "private": true, "dependencies": { "playwright": "^1.50.0" } }`. `scripts/node_modules/`는 gitignored이고 `playwright`/`playwright-core`만 들어 있다. **프론트 워크스페이스에는 Playwright가 없다** — 라이브 UAT는 이 별도 워크스페이스에서 돈다.
- `uat*.mjs` 라이브 프로브 다수(현재 `uat379-*`까지; `uat222`·`uat225`·`uat254`·`uat275` 4종은 삭제됨), `probe*.mjs`/`probe*.py`, `smoke23x-auth.mjs`, `capture-*.js`, `screenshot.js`.
- **게이트 스크립트**(프로브를 감싸 판정만 내는 얇은 층): `check-uat311-ratchet.sh`가 `uat311-tech15-visual.mjs`를 돌려 **FAIL 0 · 단언 총계 ≥ 49 · `uat311-baseline-tags.txt`의 태그 전부 생존**을 한꺼번에 본다(면제 2건은 `grep -v`로 하한에서 뺀다). 이 3항 형태가 이 저장소의 회귀 가드 관례다 — `exit 0` 단독은 축이 조용히 사라져도(커버리지 붕괴) 통과하므로 쓰지 않는다. `loopcheck-*`(tech5·tech15·market-sections·**enrich-on-demand-live**(`.mjs`)·**enrich-target-set**(`.py` — `backend/.env`의 `DATABASE_URL`로 psycopg2 직접 연결해 `enrich_targets`를 독립 SQL로 대조))·`check-tech15-substance.mjs`는 fg-loop 정지조건용 판정 스크립트다.
- 하니스 관례: **컨텍스트를 `serviceWorkers: 'block'`으로** 만든다. ⚠️ 원래 근거(「SW가 `/api/*`를 NetworkFirst로 가로채 `page.route` 응답 주입을 무력화한다」)는 **ADR-0036 이후 더 이상 성립하지 않는다** — `/api/` 런타임 캐시 규칙이 제거돼 SW는 앱 셸·폰트만 캐시하고 `navigateFallback`도 `null`이다. 관례는 남아 있고(무해한 belt-and-braces) 신규 프로브도 그대로 쓰지만, **프로브 헤더 주석에 남은 그 근거 문장은 stale**하니 사실로 인용하지 말 것. 예외는 SW 설치 여부 자체가 측정축인 프로브(`uat288-oauth-boot-timing.mjs`가 `'allow'`를 쓰고 이유를 헤더에 명시).
- 파이썬 도구: `audit_unauth_endpoints.py`(FastAPI 라우트 재귀 열거), `kospi_signal_backtest.py`, `contrast_probe.py`, `repair-005930-snapshots.py`, `probe32x-*.py`(키움 종가 파서·수주잔고 단위 캡션 전수·랭킹 시세·KST 날짜 경계 — 라이브/실문서 대조로 임계값을 고정한 근거 프로브), **`enrich-ab.py`**(신규 — enrich 8필드 A/B 대조 하네스. `seed`/`list`/`fire`/`restore`/`diff`/`ab` 서브커맨드. `enrich_history` 테이블 위에서 두 모델(기본 sonnet·opus)의 산출물을 같은 base에서 비교한다 — 루틴 프롬프트가 스냅샷의 직전 enrich 7필드를 보고 쓰므로 두 런 사이에 `restore`로 base를 복원해야 대칭 비교가 된다. `restore`의 리포트 재생성은 루틴 자신의 `POST /report/generate`와 겹치는 409를 유계 재시도한다).
- **발행 레인 A/B 하네스 `ab-*.py`**(신규, task#350) — `ab-publish.py`(3팔: opus 기준선은 세션 없이 현행 산출물 재사용 · muse · muse 초안→opus 검수. 세션은 리스너를 거치지 않고 `_runner_argv`만 재사용해 직접 띄운다) · **`ab-proxy.py`**(쓰기 차단 프록시 — `127.0.0.1`에서 GET/HEAD만 prod로 중계하고 그 외 메서드는 업스트림 미호출·본문 캡처·성공 응답; 판정은 순수 함수 `handle_request()`) · `ab-run-all.py`(순차 본 실행, 실패는 `*.error.json`) · `ab-compare.py`/`ab-summary.py`(판정하지 않는 비교표 — 시점 간격·커버리지·prod 무쓰기 전후값을 함께 싣는다) · `ab-finalize.py`. 무쓰기 보장은 **독립 2겹**: 프롬프트의 BASE URL을 프록시로 치환(정확히 1건이 아니면 발사 안 함) + 자식 env `PORTFOLION_API_KEY`는 더미(진짜 키는 프록시만). 가드 `backend/tests/test_ab_proxy.py`·`test_ab_publish.py`. 세션 노이즈(`out/*/*/*/run.log` 등)는 gitignored.
- **`scripts/rotate-postgres-password.sh`**(신규, B21 대응) — postgres 비밀번호를 회전하고 `backend/.env.docker`·`backend/.env`·루트 `.env` 3파일의 `DATABASE_URL`/`POSTGRES_PASSWORD` 성분을 함께 갱신한 뒤 `gh workflow run deploy.yml --ref main`(표준 배포, task#386)으로 백엔드를 재생성한다 — 옛 `deploy.sh` 호출은 은퇴. 실패 시 DB `ALTER USER`+3파일+재배포까지 전부 롤백. `backend/.env.docker`는 실행 자리 `.env`를 가리키는 심링크다. 새 비밀번호 검증은 **컨테이너 밖에서** 별도 일회용 postgres 컨테이너로 접속해야 한다 — `docker exec <pg> psql -h 127.0.0.1`은 `pg_hba.conf`의 `trust` 규칙에 걸려 아무 비밀번호로나 통과하는 이빨 없는 검사가 된다. `.rotate-backup-*/`(gitignored)에 백업을 남긴다.
- **`scripts/cowork-fire-listener.py`** — 표준 라이브러리 `http.server`만 쓰는 로컬 리스너. `127.0.0.1:8787` 바인드(컨테이너에서는 `host.docker.internal:8787`), `Authorization: Bearer <COWORK_ROUTINE_FIRE_TOKEN>` 검증, `scripts/cowork-routine-prompt.md`를 읽어 **stdin으로** 실행기에 넘긴다(argv에 보이지 않게). API 키 **값은 프롬프트에 싣지 않는다**(task#349) — `{{COWORK_API_KEY}}` 자리표시자를 `$PORTFOLION_API_KEY` 참조로 바꾸고 값은 자식 env `PORTFOLION_API_KEY`(부모 env 위에 얹음)로만 준다. OpenCode `run`이 실행한 bash 명령을 `run.log`에 에코하므로 프롬프트에 값이 있으면 평문 로그로 샜다. `run.log`는 생성 시점부터 0600(`os.open(..., 0o600)`). 실행기는 `model`로 갈린다(`_runner_argv`, task#348) — `/` 없으면 기존 `claude -p --model <model>(기본 opus) --allowedTools Bash,WebSearch,WebFetch,Read,Write`(무회귀), `/` 있으면 OpenCode `opencode run -m <model> --auto`(야간 전량 회차가 `opencode/muse-spark-1.3-contributor-free`로 이 경로를 탄다). 실행 cwd는 `tempfile.mkdtemp`로 **원자 생성**한 빈 디렉터리(레포 컨텍스트 차단 + 같은 초 2회 fire의 로그 truncate 방지).
  요청 본문이 `tickers[]`를 실으면 **전량 모드**로 갈린다 — `chunk`(기본 5)개씩 잘라 단일 워커 스레드의 큐에서 **순차** 스폰(동시 세션 0), 한도 초과 문구(`_LIMIT_MARKERS` — `no payment method` 추가)가 로그 앞부분에 보이면 잔여 청크를 포기, 청크당 `_CHUNK_TIMEOUT=3600s`. `tickers` 없는 기존 호출은 그대로 병행 논블로킹 스폰(무회귀). 거부 응답(401/404)은 `Content-Length: 0`을 명시(없으면 간헐 `ConnectionReset`으로 호출측 로그에서 401이 통째로 사라질 수 있었다). 로그는 전부 `_log()`(KST 타임스탬프 접두)로 통일. launchd 서비스 `com.portfolion.cowork-fire-listener`.
- ~~`scripts/start-docker-compose.sh` + `scripts/com.portfolion.docker-compose.plist`(launchd 잡 `com.portfolion.docker-compose`)·`apply-docker-autostart.sh`·`README-docker-autostart.md`~~ — **은퇴(task#386)**: 옛 부팅 스택 복구 잡(compose 소유 postgres만 올리고 옛 `deploy.sh` 소유 컨테이너는 건드리지 않았다)은 삭제됐다. 재부팅 복구는 Docker Desktop 자동 시작 + 서비스별 `restart: unless-stopped`다(§3.3).
- **launchd 서비스들**(레포 밖 설정, 코드가 전제함): `actions.runner.calmonion7-PortfoliOn.macbook-portfolion`(러너 — `~/actions-runner-portfolion`, arm64 재설치), cloudflared, `com.portfolion.cowork-fire-listener`(옛 `com.portfolion.auto-deploy-poll`·`com.portfolion.docker-compose`는 task#386에서 은퇴). `claude -p`처럼 keychain OAuth를 쓰는 서비스는 plist `EnvironmentVariables`에 `HOME`/`USER`/`LOGNAME`이 필요하다.

### 3.5 `.gitignore`가 규정하는 경계

`backend/.env.docker`·`.env`(시크릿 — `certbot/conf/` 항목은 certbot 은퇴와 함께 빠졌다) · `backend/.venv/`·`frontend/node_modules/`·`scripts/node_modules/` · **`frontend/dist/`**(로컬 빌드 산출물 — task#386부터 nginx는 이걸 마운트하지 않고 이미지에 굽는다) · `backend/snapshots/`·`backend/reports/`·`backend/data/calendar/`·`backend/data/consensus/` + `backend/data/{holdings,watchlist,stocks,schedule,guru_managers,guru_schedule,kr_exports}.json`(런타임 산출) · `screenshots/`·`.worktrees/`·`.claude/settings.local.json` · **`.rotate-backup-*/`**(`scripts/rotate-postgres-password.sh`가 만드는 크리덴셜 백업, 절대 커밋 금지) · A/B 하네스 세션 노이즈 `out/*/*/*/{run.log,proxy.log,capture/}`·`out/run-all.log`·`out/finalize.log`(산출물 `compare.md`·`summary.md`·`<arm>.json`은 남긴다).

⚠️ `backend/data/`는 **추적되는 정적 시드**(`sp500_tickers.json`·`kospi_tickers.json`)와 **무시되는 런타임 JSON**이 한 디렉터리에 섞여 있다. 시드 두 개는 read-only이며, 7일 티커 캐시는 파일이 아니라 `market_cache` 테이블(`sp500_tickers`·`kospi_tickers` 키)에 있다.

---

## 4. 설정 파일 인벤토리

| 파일 | 무엇을 정하나 |
|---|---|
| `backend/requirements.txt` | 파이썬 의존성(§1.2) |
| `backend/Dockerfile` | 컨테이너 파이썬 3.12 + uvicorn 커맨드 |
| `backend/pytest.ini` | `testpaths`/`pythonpath` |
| `backend/auth_schema.sql` → `backend/app_schema.sql` | DB 스키마(실행 순서 고정) |
| `backend/migrations/*.sql` | 수기 참조 마이그레이션(라이브 적용은 `main._migrate`) |
| `frontend/package.json` | JS 의존성·스크립트 |
| `frontend/vite.config.js` | 빌드·PWA·vitest·프록시·청크(§2.2) |
| `frontend/eslint.config.js` | lint |
| `frontend/index.html` | 첫 페인트 계약(§2.3) |
| `frontend/vercel.json` | 과거 Vercel 잔재(현 배포 경로에서 미사용) |
| `docker-compose.yml` / `nginx/Dockerfile` / `nginx/nginx.conf` / `deploy/taebro.env` / `deploy/legacy-postgres.compose.yml` | 인프라(§3) — 옛 `deploy.sh`는 은퇴 |
| `.github/workflows/deploy.yml` | CI 배포 — `bin/deploy portfolion prod`(`dev` 브랜치는 dev 스택) |
| `scripts/cutover/01-retire-launchd.sh` / `02-prod-cutover.sh` | task#386 1회성 컷오버(옛 폴러·부팅 잡 은퇴, §3.3) |
| `docs/ops/deploy.md` / `docs/ops/postgres-5432-consumers.md` | 운영 문서 — 배포 절차 / 호스트 5432 사용처 조사(공용 postgres 이전 체크리스트) |
| `scripts/package.json` | Playwright 워크스페이스 |
| `start.sh`/`start.bat`/`stop.sh`/`stop.bat` | 로컬 개발 편의(백엔드+프론트 동시 기동) |
| `API_SPEC.md` / `CLAUDE_COWORK_API.md` / `README.md` | 문서 정본(코드 변경 시 동기 갱신이 DoD) |
| `KIWOOM_API.md` / `KIS_API.md` | 증권사 API 카탈로그·대체 로드맵 |
| `CLAUDE.md` / `backend/CLAUDE.md` / `frontend/CLAUDE.md` | 디렉터리 스코프 에이전트 지시. 루트는 항상 로드되고 하위 둘은 그 디렉터리 아래를 만질 때만 로드된다(백엔드 = 외부 데이터소스 인벤토리, 프론트 = 색 토큰·nav 단일소스·차트 규약) |
| `.claude/skills/{live-uat-probes,subagent-orchestration}/SKILL.md` | 호출형 지식 — 프로브 저작·시각 검증 / 병렬 서브에이전트 오염 |

---

## 5. 스택이 만드는 제약 (요약)

1. **로컬 3.9 vs 컨테이너 3.12** — 런타임 평가 어노테이션에 PEP604 금지, `lxml` 로컬 부재.
2. **로컬 vs 배포 FastAPI 버전차** — `app.routes`가 평탄하지 않을 수 있어 라우트 열거는 `original_router` 재귀 필요. "라이브 게이트"를 자칭하는 스크립트는 배포 환경에서도 돌려 **숫자가 실제로 나오는지** 확인해야 완성이다(0/빈 결과를 성공으로 읽는 게이트는 게이트가 아니다).
3. **Vite 8 = rolldown** — `manualChunks`는 함수만.
4. **jsdom엔 레이아웃·스타일시트·`getComputedTextLength`가 없다** — recharts 미렌더, 색/치수/잘림 미검출. 그 축은 Playwright 라이브 프로브가 유일한 게이트이고, SVG 텍스트 실측을 쓰는 코드는 **추정 폴백을 반드시 남겨야** 단위 테스트가 깨지지 않는다.
5. **SW는 인증된 `/api/*`를 캐시하지 않는다(ADR-0036)** — Workbox 캐시 키가 URL만이라 사용자 간 응답 누출이 가능했기 때문이다. 남은 SW 표면은 앱 셸 precache + 폰트 CacheFirst뿐이고, 기존 기기의 `api-cache`는 `purgeApiCache()`가 부팅·로그아웃 두 지점에서 지운다. 프로브의 `serviceWorkers: 'block'`은 관례로 남아 있으나 그 헤더 주석의 근거는 stale하다(§3.4).
6. **프론트는 nginx 이미지에 구워진다**(task#386) — 로컬 빌드는 라이브에 영향이 없고, 프론트·백엔드가 같은 배포로 함께 나간다. 라이브를 재는 프로브가 도는 동안의 push·`gh workflow run`은 측정 대상을 바꾸는 배포 행위다(옛 「`frontend/dist` 직마운트 — 빌드 = 배포」는 은퇴).
7. **배포는 push된 `origin/main`(러너 체크아웃)만 빌드한다** — 로컬 작업트리의 미커밋 변경은 배포되지 않는다(옛 `deploy.sh`는 작업트리를 ff하고 미커밋 변경을 exit 2로 거부했다 — 은퇴). 그러니 commit과 push를 묶는 습관은 그대로 유지한다. 판정은 Deploy run success(`headSha`) + 세대 기록 `.taebro-deploy`(옛 `배포된 커밋:` 줄·`~/.portfolion-deployed-sha`는 은퇴).
8. **psycopg2 풀은 소진 시 블록이 아니라 예외** — ThreadPool 동시성을 `maxconn=20` 아래로 유지해야 한다.
9. **starlette `allow_nan=False`** — 응답에 NaN/inf가 있으면 500. 입력측은 `main.py`의 검증 핸들러가, 출력측은 `services.utils.sanitize`와 소스 `math.isfinite` 가드가 막는다.
10. **`backend/Dockerfile`의 CMD에 `--workers`가 없어 uvicorn이 단일 프로세스** — `services/rate_limit.py`(인메모리 IP 버킷)와 `routers/auth.py`의 `_oauth_codes`(인프로세스 dict)가 이 가정에 기대 정확하다. 워커를 늘리면 각각 독립 상태를 가져 레이트리밋 실효 임계가 곱해지고 OAuth 코드 교환이 다른 워커로 가면 깨진다. 단, **단일 프로세스가 스레드 경합까지 없앤다는 뜻은 아니다** — sync `def` 핸들러(`login`/`register`)는 Starlette가 스레드풀에서 진짜 병렬 실행하므로 `rate_limit.check`는 `threading.Lock`으로 판정+기록을 원자화해야 한다(task#337).
11. **postgres·nginx 컨테이너 포트 게시는 `127.0.0.1`로 제한**(B82) — LAN에서 직접 도달할 수 없다. 공개 경로는 Cloudflare Tunnel(`cloudflared` → `localhost:80`)뿐이며, 이 좁힘이 그 전제를 배포 구성으로 강제한다. `POSTGRES_PASSWORD`는 폴백 없이 `${VAR:?...}`라 미설정 시 `docker compose`가 실패한다(B21).
