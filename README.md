# PortfoliOn

주식 포트폴리오 관리 & AI 리포트 생성 앱 (다중 사용자 SPA)

## 인프라

Mac 로컬 Docker 구성 + Cloudflare Tunnel로 외부 접근. 배포는 taebro-infra 표준 배포(`~/runtime/taebro-infra/bin/deploy`, 계약 v5)가 `docker-compose.yml`로 backend·nginx를 띄우고, postgres는 그 compose 밖의 기존 컨테이너다.

| 컨테이너 | 역할 |
|---------|------|
| nginx | HTTP(:80) 서빙, `/api/*` → backend:8000 프록시, 프론트 정적 서빙(`dist`를 이미지에 굽는다 — `nginx/Dockerfile`) |
| backend | FastAPI(:8000) |
| postgres | taebro-infra 공용 postgres(`taebro-postgres:5432`)의 발급 DB(prod `portfolion` · dev `portfolion_dev`) — 이 레포 compose 밖 |

HTTPS는 Cloudflare가 종단하므로 인증서 컨테이너가 없다. **Cloudflare Tunnel**(`portfolion.taebro.com` → `localhost:80`)은 compose 컨테이너가 아니라 **launchd**로 실행한다. 재부팅 복구는 Docker Desktop 자동 시작 + `restart: unless-stopped`가 맡는다.

## 배포

`git push origin main`이 곧 배포다 — self-hosted 러너가 `.github/workflows/deploy.yml` → `bin/deploy portfolion prod`를 돌려 빌드 → 실행 자리 `~/runtime/portfolion/prod/`에서 기동 → 헬스(`deploy/taebro.env`) → 실패 시 직전 이미지로 자동 롤백한다. `.forge/**`·`*.md`만 바뀐 push는 배포하지 않는다. `dev` 브랜치는 dev 스택(127.0.0.1:8084)으로 간다.

```bash
gh workflow run deploy.yml --ref main                                      # 수동 재배포
~/runtime/taebro-infra/bin/deploy --rollback portfolion prod <세대>        # 늦은 롤백
cat ~/runtime/portfolion/prod/.taebro-deploy                               # 현재 세대
```

> 수동 `docker compose build` / `up`은 하지 않는다 — 실행 자리 밖에서 띄우면 라벨·`.env`가 어긋난다.

### 로컬 개발 (Docker 없이)

```bash
# 백엔드
cd backend && .venv/bin/python -m uvicorn main:app --reload --port 8000

# 프론트엔드
cd frontend && npm run dev
```

## 접속 주소

| 서비스 | 주소 |
|--------|------|
| 프론트엔드 (로컬) | http://localhost:5173 |
| 백엔드 API (로컬) | http://localhost:8000 |
| API 문서 | http://localhost:8000/docs |
| 외부 접근 | https://portfolion.taebro.com |

## 환경변수

크리덴셜은 **파일 3개**에 나뉘어 있고 DB 비밀번호를 바꿀 땐 셋을 함께 갱신해야 한다
(`scripts/rotate-postgres-password.sh`가 그 절차를 자동화한다):

| 파일 | 담는 것 |
|---|---|
| `~/runtime/portfolion/prod/.env` | 컨테이너 백엔드(prod 비밀 정본, 600) — `DATABASE_URL` 및 아래 키 전부. `backend/.env.docker`는 이 파일을 가리키는 심링크 |
| `backend/.env` | 로컬 venv·pytest·스크립트 — `DATABASE_URL` |
| `.env` (루트) | 쓰지 않는다 — 옛 `POSTGRES_PASSWORD` 는 옛 postgres 정리(2026-10-16)로 소비자가 없다 |

```
# 필수
JWT_SECRET=...
SESSION_SECRET=...        # 세션 서명 + OAuth state HMAC — 폴백 없음(미설정이면 기동 실패)

# 시세·데이터 소스 키 (미설정 시 해당 기능 휴면)
KIWOOM_APP_KEY=...        # KR 1차 시세(키움 REST, 읽기전용)
KIWOOM_SECRET_KEY=...
KIWOOM_BASE_URL=...
KIS_APP_KEY=...           # KR+US 백업 시세(한국투자증권, 읽기전용)
KIS_APP_SECRET=...
KIS_BASE_URL=...
FRED_API_KEY=...          # 경제지표(미 연준)
KOFIA_API_KEY=...         # 신용잔고·반대매매·대차잔고
DART_API_KEY=...          # 수주잔고
KITA_API_KEY=...          # 관세청 수출(미설정 시 UN Comtrade 폴백)

# OAuth
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GITHUB_CLIENT_ID=...
GITHUB_CLIENT_SECRET=...

# 가입 확인 메일 (선택 — 가입 화면은 쓰지 않는다. 하나라도 비면 POST /api/auth/register가 503)
SMTP_HOST=...
SMTP_PORT=...             # STARTTLS 포트
SMTP_USER=...
SMTP_PASSWORD=...
MAIL_FROM=...             # 보내는 사람 주소

# 기타
TELEGRAM_BOT_TOKEN=...    # 일일 다이제스트 발송
TELEGRAM_CHAT_ID=...
COWORK_API_KEY=...        # 외부 AI(루틴/Cowork) enrich·발행 API 인증
COWORK_ROUTINE_FIRE_URL=...   # Claude Code 루틴 API 트리거 fire URL (미설정 시 휴면)
COWORK_ROUTINE_FIRE_TOKEN=... # 루틴 fire bearer 토큰
FRONTEND_URL=...          # CORS 허용 origin · OAuth 콜백과 가입 확인 링크의 앞부분
SCHEDULER_ENABLED=false   # dev 스택 전용 — 배치 스케줄러를 끈다(prod는 두지 않는다 = 켜짐)
```

> 백엔드에는 **LLM/Anthropic 호출이 없다**. AI 분석 텍스트는 claude.ai **루틴**(일일 리포트 배치 완료 시 백엔드가 fire로 깨우는 클라우드 에이전트, ADR-0028)이 enrich·애널리스트 리포트 발행·주요기술 리포트 발행 API(`CLAUDE_COWORK_API.md`)로 작성하며, 백엔드 리포트 생성은 시장 데이터 스냅샷만 만든다. 수동 트리거는 `POST /api/admin/cowork/fire`. 여기에 더해 배치 `cowork_enrich_nightly`(공통, 매일 02:00 KST)가 **갱신 대상 집합**(어느 사용자든 보유 중인 종목 ∪ 최근 30일 안에 리포트 상세가 열린 종목 — ADR `260916-132605`)을 대상으로 루틴을 깨워, 리스너가 5종목씩 잘라 세션을 순차 스폰한다(야간 갱신). 집합 밖 종목은 사용자가 리포트 상세를 열 때 `POST /api/stocks/{ticker}/enrich/request`로 **온디맨드** 갱신된다(분석이 7일 넘게 묵었을 때만, 종목당 진행 중 요청 1건). 그 02:00 fire는 「접수됨」만 기록하고 실제 갱신 여부는 다른 프로세스(리스너)에서 수 시간에 걸쳐 정해지므로, 배치 `cowork_enrich_verify`(공통, 매일 08:00 KST)가 다음날 아침 `tickers.enriched_at`을 대조해 그 02:00 실행의 상태를 실제 갱신 여부로 다시 판정한다.

## 초기 DB 설정

PostgreSQL 스키마를 순서대로 실행 (인증 → 앱):

```bash
# 1. 인증 스키마 (users, refresh_tokens)
docker exec -i portfolion-postgres psql -U postgres -d portfolion < backend/auth_schema.sql

# 2. 앱 스키마 (tickers, user_stocks, snapshots, ...)
docker exec -i portfolion-postgres psql -U postgres -d portfolion < backend/app_schema.sql
```

> 신규 테이블/컬럼은 기동 시 `main._migrate()`의 `CREATE TABLE IF NOT EXISTS`가 정본이다(app_schema.sql은 빈 DB 최초 1회만 적용).

Admin 계정 설정:

```sql
UPDATE users SET role = 'admin' WHERE email = 'your@email.com';
```

## 화면 구성

PC는 **좌측 사이드바** 5섹션(리서치·포트폴리오·시장·일정·인컴·구루) + 하단 설정·행동(admin)으로, 모바일은 하단 **MobileNav** 5탭(사이드바 5섹션 미러)으로 내비게이션하고 설정·행동(admin)은 상단 헤더 진입점으로 도달한다(상단 가로 nav 폐지 — 프로 금융 터미널 아이덴티티·다크 기본, ADR-0025). 사이드바 각 항목은 **개별 URL 라우트**라 딥링크·새로고침 복원이 된다(구 URL은 리다이렉트). 홈(`/`)은 리서치(`/reports`)로 리다이렉트된다. 상단 헤더에는 **전역 종목 검색**이 있어 어느 화면에서든 종목을 찾을 수 있다 — 추적(보유/관심) 종목이면 그 리포트 상세로 점프하고, 미추적 종목이면 관심종목 추가 모달이 프리필로 열린다(발굴).

### 포트폴리오 (Portfolio, `/portfolio`)

포트폴리오 집계 대시보드와 분석 탭. (보유·관심 종목 추가·수정·삭제·승격은 리서치 리포트 탭에서 한다.)

| 기능 | 설명 |
|------|------|
| 대시보드 | 보유 종목 P&L·비중, 배당 트래킹(배당수익률·매수가 대비 수익률·연 예상배당), 사용자 목표가·손절가 대비 거리(설정 시), 포트폴리오 KRW 환산 총계(환율은 배치 `fx_fetch` 사전계산 저장값 — 시장지표 탭 열람과 무관하게 매일 갱신된다) |
| 분석 탭 | 섹터 모멘텀(US=11개 섹터 ETF / KR=KRX 업종 모멘텀, KR/US 토글), 매크로 상관(TLT/UUP/USO/VIX), 보유 종목 상관관계 히트맵, 노출(통화·섹터·단일종목 비중 + 집중도·임계 초과 경고 + 포트폴리오 베타 + **기술 노출 상한** — 주요기술 리포트 `players[].ticker`와 내 보유를 교차한 기술별 비중 합, ADR-0043. 그 업체의 전사 비중이라 실제 노출의 *상한*이고 한 종목이 여러 기술에 들어가 **기술 간 합은 100%를 넘는다** — 그래서 임계 경고를 붙이지 않는다. 관심종목은 수량이 없어 막대에서 제외하고 개수만 부기. **노출>0 기술마다 「안 가진 업체」 후보 칩** 최대 3개 + 「+N」 — 그 기술의 상장 업체 중 보유·관심 둘 다에 없는 곳을 `tech_level↓ → gap_years↑ → name↑`으로 골라 보이고, 칩을 누르면 관심종목 추가로 이어진다(task#323). 노출 0인 기술은 후보를 내지 않는다) |

### 리서치 (Research 허브, 홈 `/`)

| 탭 | 설명 |
|------|------|
<<<<<<< HEAD
| 리포트 | 종목별 탭(**요약·지표·사업분석·히스토리** — 발행물이 있는 종목은 「심층 리포트」 탭이 하나 더 붙어 최대 5탭, ADR-0047), 주가·RSI 차트, 목표가 컨센서스·괴리율, 실적 예상 비교(지표 탭 → 재무·수주: 발표를 마친 최근 4개 분기의 시장 예상·실제·차이 — KR은 매출·영업이익, US는 EPS), 수주잔고, 공매도·수급 추이(수급 종합 밴드·근거 헤더, KR 종목만), 내부자·5% 지분변동(신호 배지, KR), 최신 공시(DART), 히스토리 탭의 **크게 움직인 날**(최근 30일 중 전 거래일 종가 대비 5% 이상 오르거나 내린 날)과 그 무렵 소식(직전 거래일부터 그날까지의 뉴스, 국내 종목은 공시도), 상대 밸류에이션(종목·경쟁사 PER/PBR/PSR/EV·EBITDA 비교 + peer 중앙값 대비 지표별 할인/할증 칩); 사업분석 탭은 **7단 뼈대**(ADR `260921-091825`)로 읽는다 — 결론(권고 인사이트 한 줄 + stance 칩, 그룹 헤더 없이 최상단)·**시장**(시장 전망 — 시장 규모·CAGR·자사 매출 CAGR 대조·사업부문 시장 분석: 부문별 매출비중 증감·시장규모·자사 점유율→금액 환산, `market_outlook.segments`)·**경쟁**(경쟁사 비교축 + **관련 기술** — 이 종목이 등장하는 주요기술 리포트별 단계·선두 격차·참여 업체 수와 리포트/해부 링크, ADR-0043)·**우위**(해자·핵심 자원 — 업종별 핵심자원 지표·유지동력, Cowork 작성)·**전망**(성장 계획)·**리스크**(발행물이 있으면 심층 리포트 탭으로 가는 줄이 붙는다)·**확인할 것**(공시·내부자) 6개 그룹 헤더로 구획된다(단의 섹션이 하나도 없으면 그 헤더도 렌더하지 않는다). 같은 단 이름이 주요기술 리포트에도 쓰여 두 문서가 같은 순서로 읽힌다; 지표 탭 → 기술·수급 서브탭에 52주 고/저·EMA 20/50/200·추세 요약·베타·역사적 변동성(HV) 표시, US 종목에 공매도 비중(유통주식 대비·Days to Cover·잔량)·기관 보유 상위(보유비중·전분기 대비)·내부자 거래(Form4: 6개월 순매수 요약 + 거래 목록)·보유 구루 드릴다운(13F 역인덱스: 운용역명·운용사·포트폴리오 비중·Top10 순위, /api/guru/managers 재사용) 추가. 즉시 생성·과거 백필(admin). 보유/관심 종목 관리(라이브 P&L·편집·삭제·승격·추가)도 여기서 하며, 종목별 고정핀으로 리포트 목록 맨 위에 고정할 수 있다. admin은 "그외" 탭(타 사용자 종목)에서 전체 사용자 제거도 가능 발행물이 있는 종목은 목록의 행·카드에 **「심층」 배지**가 붙는다. **심층 리포트**(= 애널리스트 리포트, ADR-0027)는 이 상세의 탭으로 읽고, 종목을 가로지르는 목록은 「심층」 탭(아래 행)이 맡는다 — 발행물 누적형 단일 스크롤이며, 형식은 **구조 축·렌즈**다(렌즈 1~10 — 렌즈 10 「위험의 전례」는 대상 위험의 과거 전례를 현실화·부분·비현실화 건수로, task#391·392. 그 이전 판은 렌즈 1~9)(ADR 261006-232406 — 한줄 논지·렌즈 신호(집계 + 렌즈별 신호·바뀜 조건 한 행 — 계산 렌즈는 바뀜 조건을 색 구간 게이지로)·구조 축 3값·렌즈 상세, 그 뒤에 사업부문 시장 분석(`market_outlook.segments` 있을 때만)·발행 시점 숫자(PER 밴드 차트+피어 멀티플)·컨센서스 근거·실적 추정). 렌즈 3·4·5·8의 숫자·신호·바뀜 조건은 서버가 루틴이 보낸 공시 원자료로 계산해 박제한다. 옛 형식(투자의견·적정주가 밴드) 판은 task#370에서 폐지돼 발행도 렌더도 하지 않는다(남은 판이 있으면 안내만 보인다). 과거 판은 그 탭 안의 「이전 판」으로 갈아탄다. 탭에 임베드될 때는 컨센서스 근거 섹션이 기본 접힌다(사업분석 탭에 컨센서스 하위탭이 따로 있어 같은 근거가 두 번 길어진다 — 「근거 펼치기」로 연다). 판단·서사는 루틴이 발행(ADR-0028), 숫자 블록은 서버가 발행 시점 스냅샷에서 자동 박제. 문서 단독 라우트 `/analyst-report/:ticker/:date`는 살아 있고(딥링크·공유) 거기서 「← 심층 목록」(`/analyst-reports`)으로 돌아온다. 상세 헤더의 「애널리스트 리포트 →」·기술 칩 2종은 제거됐다 — 같은 목적지를 탭(심층 리포트)과 본문 섹션(경쟁 단의 관련 기술)이 대신한다 |
=======
| 리포트 | 종목별 탭(**요약·지표·사업분석·히스토리** — 발행물이 있는 종목은 「심층 리포트」 탭이 하나 더 붙어 최대 5탭, ADR-0047), 주가·RSI 차트, 목표가 컨센서스·괴리율, 수주잔고, 공매도·수급 추이(수급 종합 밴드·근거 헤더, KR 종목만), 내부자·5% 지분변동(신호 배지, KR), 최신 공시(DART), 히스토리 탭의 **크게 움직인 날**(최근 30일 중 전 거래일 종가 대비 5% 이상 오르거나 내린 날)을 점으로 찍은 한 달 주가 선과 그 무렵 소식(직전 거래일부터 그날까지의 뉴스, 국내 종목은 공시도), 상대 밸류에이션(종목·경쟁사 PER/PBR/PSR/EV·EBITDA 비교 + peer 중앙값 대비 지표별 할인/할증 칩); 사업분석 탭은 **7단 뼈대**(ADR `260921-091825`)로 읽는다 — 결론(권고 인사이트 한 줄 + stance 칩, 그룹 헤더 없이 최상단)·**시장**(시장 전망 — 시장 규모·CAGR·자사 매출 CAGR 대조·사업부문 시장 분석: 부문별 매출비중 증감·시장규모·자사 점유율→금액 환산, `market_outlook.segments`)·**경쟁**(경쟁사 비교축 + **관련 기술** — 이 종목이 등장하는 주요기술 리포트별 단계·선두 격차·참여 업체 수와 리포트/해부 링크, ADR-0043)·**우위**(해자·핵심 자원 — 업종별 핵심자원 지표·유지동력, Cowork 작성)·**전망**(성장 계획)·**리스크**(발행물이 있으면 심층 리포트 탭으로 가는 줄이 붙는다)·**확인할 것**(공시·내부자) 6개 그룹 헤더로 구획된다(단의 섹션이 하나도 없으면 그 헤더도 렌더하지 않는다). 같은 단 이름이 주요기술 리포트에도 쓰여 두 문서가 같은 순서로 읽힌다; 지표 탭 → 기술·수급 서브탭에 52주 고/저·EMA 20/50/200·추세 요약·베타·역사적 변동성(HV) 표시, US 종목에 공매도 비중(유통주식 대비·Days to Cover·잔량)·기관 보유 상위(보유비중·전분기 대비)·내부자 거래(Form4: 6개월 순매수 요약 + 거래 목록)·보유 구루 드릴다운(13F 역인덱스: 운용역명·운용사·포트폴리오 비중·Top10 순위, /api/guru/managers 재사용) 추가. 즉시 생성·과거 백필(admin). 보유/관심 종목 관리(라이브 P&L·편집·삭제·승격·추가)도 여기서 하며, 종목별 고정핀으로 리포트 목록 맨 위에 고정할 수 있다. admin은 "그외" 탭(타 사용자 종목)에서 전체 사용자 제거도 가능 발행물이 있는 종목은 목록의 행·카드에 **「심층」 배지**가 붙는다. **심층 리포트**(= 애널리스트 리포트, ADR-0027)는 이 상세의 탭으로 읽고, 종목을 가로지르는 목록은 「심층」 탭(아래 행)이 맡는다 — 발행물 누적형 단일 스크롤이며, 형식은 **구조 축·렌즈**다(렌즈 1~10 — 렌즈 10 「위험의 전례」는 대상 위험의 과거 전례를 현실화·부분·비현실화 건수로, task#391·392. 그 이전 판은 렌즈 1~9)(ADR 261006-232406 — 한줄 논지·렌즈 신호(집계 + 렌즈별 신호·바뀜 조건 한 행 — 계산 렌즈는 바뀜 조건을 색 구간 게이지로)·구조 축 3값·렌즈 상세, 그 뒤에 사업부문 시장 분석(`market_outlook.segments` 있을 때만)·발행 시점 숫자(PER 밴드 차트+피어 멀티플)·컨센서스 근거·실적 추정). 렌즈 3·4·5·8의 숫자·신호·바뀜 조건은 서버가 루틴이 보낸 공시 원자료로 계산해 박제한다. 옛 형식(투자의견·적정주가 밴드) 판은 task#370에서 폐지돼 발행도 렌더도 하지 않는다(남은 판이 있으면 안내만 보인다). 과거 판은 그 탭 안의 「이전 판」으로 갈아탄다. 탭에 임베드될 때는 컨센서스 근거 섹션이 기본 접힌다(사업분석 탭에 컨센서스 하위탭이 따로 있어 같은 근거가 두 번 길어진다 — 「근거 펼치기」로 연다). 판단·서사는 루틴이 발행(ADR-0028), 숫자 블록은 서버가 발행 시점 스냅샷에서 자동 박제. 문서 단독 라우트 `/analyst-report/:ticker/:date`는 살아 있고(딥링크·공유) 거기서 「← 심층 목록」(`/analyst-reports`)으로 돌아온다. 상세 헤더의 「애널리스트 리포트 →」·기술 칩 2종은 제거됐다 — 같은 목적지를 탭(심층 리포트)과 본문 섹션(경쟁 단의 관련 기술)이 대신한다 |
>>>>>>> refs/pipeline/main
| 심층 | 심층 리포트 목록(`/analyst-reports`) — 발행물이 있는 종목의 **최신 판**을 카드 목록으로(종목명·티커·렌즈 신호 집계 / 한줄 논지·발행일), 누르면 문서(`/analyst-report/:ticker/:date`)로 간다. **전 사용자**가 본다(task#396 — task#324에서 admin 발행 관리로 좁히고 비-admin을 리다이렉트했던 것을 되돌렸다, ADR-0047 결정 5 개정). admin에게는 같은 화면 안에 자동 발행 대상 지정·해제·즉시 발행 지시·종목 단위 발행물 삭제가 더 보인다. 문서 경로에서도 이 탭이 켜진다 |
| 기술 | 주요기술 리포트 허브(`/tech-reports`) — **종목이 아니라 기술 단위**의 발행물(ADR-0033, 저장모델 개정 ADR-0038, 대상 개정 ADR-0039). 대상은 백엔드 상수 `TECH_TOPICS`가 정본이고(ADR-0039 1차 개정 → ADR-0044 2차 개정으로 15종), 편입 판정은 「지금 투자 지형에서 중요한가」다 — 넓은 이름은 한 문서가 감당할 범위로 좁혀 등재한다(예: 양자는 컴퓨팅만). 그 목록(기술당 1건 — 이력 없음, 재발행은 그 행을 덮어쓰는 갱신, 표시명·한줄 제목·마지막 갱신일·기술난이도·업체 수·시장 규모 요약). **그 발행물 그리드 아래에는 「발행 대기」 구역**이 있어 **등록됐지만 아직 발행되지 않은 기술을 이름 칩으로** 보인다 — 목록 응답이 등록 정본 `topics[]`(15종, 발행 여부 무관)를 함께 내리고 화면이 발행물 `reports[]`와의 차집합을 그린다. 등록 대상과 발행물은 서로 다른 집합인데 화면이 발행물만 그려서 미발행 종이 **존재하지 않는 것처럼** 보이던 것을 없앤 것이다(칩을 누르면 그 기술 상세의 「아직 발행된 리포트가 없습니다」 안내로 가고, 발행이 진행돼 대기가 0이 되면 구역이 스스로 사라진다). → 상세(`/tech-report/:slug`)는 **지표·표 먼저, 산문은 하단**이고 **순서는 독자의 질문 순서이며 11섹션이 4장으로 묶인다**(task#319 · ADR-0045 — 전체 파이(시장 규모)를 분할(점유율)보다 앞에 두고 맥락(연관 기술)을 앞쪽으로 올렸다. 장 라벨은 한 줄 + 얇은 구분선이고 그 장에 표시 섹션이 하나라도 있을 때만 렌더된다): 기술명 헤더 + 한줄 제목 리드 → KPI 스트립(기술난이도·선두 업체·시장 규모·CAGR·주요 업체 수·양산상용 업체 수, 결측은 `—`) → 전역 목차(렌더된 섹션에서 파생한 앵커 칩, sticky 아님) 〔장 1 개요〕 핵심 포인트 카드(결론 3~4장 — 지표 칩 최대 4개 + 1~2문장) → 계열 비교(축마다 2열 표 — 계열·대표 사례 | 이점·대가, 업체 분류 축과 병존 — 계열의 성질 vs 업체의 소속) → 구성과 연관(task#320 · ADR-0046 — 소제목 2개. 「무엇으로 이뤄졌나」= 기술 해부의 필요기술 축을 요약으로 재사용해 뿌리 노드(대상 기술 + 「남은 난제 100% 기준」 분모 상시 노출)와 항목별 막대를 지분 내림차순으로 그린다 — 색은 한 색 농도 램프이고 순위가 아니라 지분 값에서 계산돼 같은 지분은 같은 색이며, 「기타」는 잔여분이라 램프 밖 중립색으로 항상 마지막이다. 해부 미작성이면 「아직 해부되지 않음 →」 안내. 「무엇과 이어지나」= related 4분류(전제·선행 ↓ 대상 ↓ 파생·응용 세로 흐름 + 방향 없는 보완·경합은 구분선 아래 칩)이고 다른 발행물과 이름이 일치하는 칩은 그 리포트로 가는 링크가 된다. 자체 가로 스크롤러·말줄임 없이 어떤 폭에서도 리플로우) 〔장 2 시장·경쟁〕 시장 규모 성장 곡선(실측 실선/예상 점선) + 기관별 시장 추정치(조사기관별 가로 막대, 있을 때만 — 최대·최소 배수·성장 곡선 채택 기관 마커) → 주요업체 표(업체·기술 성숙 단계 1~5·선두 대비 격차 년수·시장점유율 — 전 행 결측 열은 생략되고 국가·정부주도 배지·티커·보유/관심 배지는 업체 셀 안 메타줄, 비상장·국영 업체도 포함, 업체별 코멘트는 상시 노출·모바일 가로 스크롤 0. **상장 업체의 티커는 그 종목 리포트 상세로 가는 링크**다(기술 축은 종목과 N:M이라 화면을 합치지 않고 연결한다 — ADR-0047; 보유/관심 배지는 링크 밖의 상태 표시로 남는다). 기술 성숙 단계는 채워진 칸 수(최대 5)로 그려지는 밴드로 표시되고 표 위에 단계 범례가 1줄 있다. 업체 분류 축이 채워진 판은 표가 축별 소제목 행으로 묶이고 그 소제목에 분야 선두가 병기되며, 없으면 평면 표) → 점유율 차트(업체 분류 축이 있으면 축별 막대 그룹, Σ 100% 초과 경고도 그룹 단위) 〔장 3 진척·리스크〕 진척 타임라인(연도 그룹 세로 목록, 상태 마커 완료·진행 중·예정) → 기술 난제 → 확인할 지표(번호 체크리스트 — 판정문 + 「신호 아님」 경고를 본문과 색으로 분리) 〔장 4 근거〕 상세 설명(산문 전문을 대괄호 헤딩 기준 소제목으로 승격 — 접기 없이 상시 노출, 문단 단위 분리) → 출처. 데이터가 없는 섹션은 생략된다(별도 「계보 분류」 칩 섹션은 없음 — 표·점유율 그룹핑이 그 역할을 대신한다). 애널리스트 리포트와 달리 서버가 발행 시점에 자동 첨부하는 숫자가 전혀 없어(전방 시장 데이터 소스 부재) 판단·수치 전부를 루틴이 조사해 발행한다. 같은 기술의 **두 번째 시선**으로 「기술 해부」(`/tech-anatomy/:slug`, ADR-0042)가 있다 — 「이 기술 하나를 완성하려면 무엇이 얼마나 필요한가」를 **자가 서로 다른 지분 축 3개**(필요 기술=남은 난제 총량 / 핵심 광물=원재료비 / 전문가=인력 병목 총량)로 분해해 축마다 100% 누적 가로 막대 1줄 + 항목 목록(지분·근거 1문장·선도 업체 칩·산지·채굴사 칩)을 세로로 쌓는다. **세 축은 분모가 달라 합칠 수 없으므로** 축마다 「기준」 문구가 상시 노출되고 세 축을 합친 단일 지표는 없다. 해부에 등장하는 업체 칩에는 내 보유·관심 종목이 「◆ 보유 · ◇ 관심」 기호로 표시되고(항목마다 걸린 개수 배지 + 상단 「이 기술에 걸린 내 종목」 요약, 개수만 세고 지분은 섞지 않음), 그 대조는 업체를 붙이는 필요 기술·핵심 광물 축에서만 성립하며 조회 실패·대조 대상 없음은 「없음」이라 말하지 않고 요약을 감춘다. 진입은 목록 카드의 「해부」 링크와 리포트 상단 상호링크 2곳이며(nav 신규 항목 없음), 미기입 기술은 백지가 아니라 「아직 해부되지 않았습니다」 안내와 리포트 링크를 보여준다(자동 수집 소스가 없어 전량 루틴 기입이라 배포 직후엔 대부분 비어 있다) |
| 추천 | 보유 액션(추매/익절/홀딩 신호·평가손익·비중), 관심 재정렬(점수순), 발굴 종목 카드(합성 점수·근거 플래그·딥다이브로 관심 추가). US 종목 카드는 근거 플래그에 "구루 N명 보유"(13F 보유 구루 수, /api/guru/managers 역인덱스) 표시 |
| 랭킹 | 거래대금·거래량·등락률 상위(KR/US) + 외국인/기관/개인 수급(랭킹·리포트 상세 공유) |
| 비교 | 보유·관심 종목 2~4개 다중선택 → 밸류에이션(PER·PBR·PSR·EV/EBITDA·목표가·상승여력)·재무(ROE·영업이익률·부채비율·FCF)·기술(RSI·52주 위치·HV·베타) 지표를 종목=열로 나란히 비교, 방향 자명 지표는 최적값 하이라이트. 최신 스냅샷 재활용(신규 수집 없음) |

### 일정·인컴 (Schedule·Income, `/calendar` · `/dividends` · `/digest`)

리서치와 같은 권한 그룹(`research`)이나 사이드바에선 독립 섹션으로 승격됐다(ADR-0025).

| 탭 | 설명 |
|------|------|
| 캘린더 | 실적 발표일(US+KR, yfinance)·배당락일(US: 정확한 ex-date)·주총 일정(KR, DART)·경제지표 발표일(FRED)·FOMC 정책결정일(정적, FRED_API_KEY 불필요) 월간 그리드 |
| 배당 | 보유·관심 종목의 다가오는 배당 스케줄(향후 12개월, 배당락일순) + 보유 12개월 예상 수령액(KRW). KR/그외는 이력 주기 기반 예상(projected), US는 확정(confirmed)+지급일. 배치(dividend_fetch) 사전계산 저장값만 조회 |
| 다이제스트 | 보유·관심 종목 요약 + 최신 공시 + 내부자 순매수 + 종목 뉴스 라인 매일 자동 생성(텔레그램 발송) |

### 시장 (MarketHub)

| 탭 | 설명 |
|------|------|
| 시장지표 | 국채, FX(환율 3종 — 배치 `fx_fetch`가 매일 사전 수집, 수동 갱신 가능), VIX(변동성지수), CNN Fear & Greed(시장 투자심리 지수, US 전용), 원자재, 경제지표(FRED), 매크로 신호(금리차·HY 스프레드·M2·기준금리 + 신호 해석), 신규 창업 신청(FRED Business Formation Statistics, 정보·전문/과학/기술서비스 2부문 월별 시계열 + 3개월 이동평균, US 전용 — 창업 *신청* 건수이며 실제 창업 여부와는 다름), 고용 조사 격차(기업조사 PAYEMS·가계조사 CE16OV 월별 시계열 + 최신값 + 12개월 전 대비 변화, US 전용 — 두 조사는 방법론이 달라 절대 수준 차가 상시 존재하고 그 자체는 신호가 아니며 증감 부호의 발산이 신호), 절사평균 물가(코어/헤드라인 PCE + Dallas Fed 절사평균 PCE·Cleveland Fed 16% 절사평균 CPI, YoY % 통일, US 전용 — 코어는 식품·에너지라는 고정 범주를 항상 제외하고 절사평균은 그 달 극단 품목을 그때그때 제외하는 별개 방법론), 코스피 방향 신호(S&P500·나스닥·USD/KRW·SOX 가중 합성 오버나잇 프록시, 적응형 밴드 + 적중률 누적, 1년 백테스트로 재조정), M7/KR Top2 실적, KR 수출, 글로벌 지수(S&P 500·KOSPI·KOSDAQ 레벨·등락률·시계열) + S&P 500 Shiller CAPE 밸류에이션, 코스피200 선물(최근월물 현재가·등락률·베이시스 + 일봉 시계열, KIS), 반도체 카드(「주요 지수」 바로 아래 — 필라델피아 반도체지수 SOX 타일·1년 차트 + DRAMeXchange 메모리 현물가 분류 콤보(6분류)로 고른 표와 행 탭으로 전환되는 품목 추이 차트. 분류별 소스 갱신일을 함께 표시하며 분류마다 갱신 주기가 다르다. 현물가는 배치 `memory_spot_fetch`가 매일 수집·누적하고, 과거 1년 이력은 인터넷 아카이브(Wayback) 스냅샷으로 admin이 1회 백필) |
| 수급지표 | 신용잔고·반대매매, 내외국인 대차잔고 |

### 구루 (Guru)

[dataroma](https://www.dataroma.com) 기반 유명 가치투자자 포트폴리오 분석.

| 기능 | 설명 |
|------|------|
| 매니저 목록 | 포트폴리오 가치, 보유 종목 수, Top 10 (탑3 배지는 비중%·보유 구루 수 표시) |
| 매니저 상세 | 비중 도넛(상위 10 + 기타) + 전 종목 목록. 각 종목에 **직전 분기 대비 활동**(신규/추가/축소 — 주식수 증감률·비중 임팩트)을 표시하고, 목록 아래 **이번 분기 전량매도** 종목을 모아 보여준다. 기준 신고 분기는 매니저마다 다르게 표기 |
| 추천 통계 | 여러 구루 공통 보유 종목 랭킹·가중치 (상위 10종목 층 기준) |
| 투자금 | **포트폴리오 규모(13F 신고 자산) 상위 N명** 코호트의 전 종목을 티커별로 합산한 자산 배분 랭킹 — 투자금($)·그 코호트 자산 대비 비율%·보유 구루 수. 스코프 필(10/20/50/전체)이 표시 줄 수가 아니라 **집계 범위 자체**를 바꾸고(전체가 기본값), 검색도 선택한 코호트로 한정(코호트 밖 결과는 전체로 전환 안내). 듀얼클래스(GOOGL/GOOG)는 별개 티커 |
| 즉시 크롤링 | 전체 매니저 데이터 즉시 수집 (admin) |

### 설정 (Settings)

| 기능 | 설명 |
|------|------|
| 배치 현황 허브 | 전 배치의 주기·데이터 소스(fetch 출처)·사용처·다음 실행·실행 이력 열람. 스케줄 편집·즉시 실행은 admin. 국내/해외/공통 시장 탭으로 구분. 세션에 묶인 배치(일일 리포트 국내·해외)는 거래소 휴장일 건너뛰기 스위치를 지원 |
| 권한 관리 | 사용자별 메뉴 접근 권한 (admin) |

### 행동 (AdminAnalytics, admin 전용)

사용자 행동 이벤트 집계 분석 (`/admin-analytics`).

---

## 개발 환경 요구사항

| 항목 | 최소 버전 |
|------|-----------|
| Python | 3.9+ |
| Node.js | 18+ |
| Docker | 24+ |

## 기술 스택

**백엔드**

| 라이브러리 | 용도 |
|-----------|------|
| FastAPI / uvicorn | REST API + ASGI 서버 |
| psycopg2 | PostgreSQL 드라이버 |
| python-jose | HS256 JWT 인증 |
| APScheduler | 배치(리포트·크롤링·시세·지표) 자동 스케줄 |
| yfinance | US 주가·시장 데이터 (US 1차 소스) |
| 키움 / 한국투자증권(KIS) REST | KR 시세(1차=키움, 백업=KIS), US 백업 시세 — 읽기전용 |
| pandas / numpy | 데이터 처리 |
| beautifulsoup4 / lxml | HTML 파싱 (Naver, dataroma, DART, DRAMeXchange) |
| DRAMeXchange(HTML, 키 불필요) / Wayback CDX | 메모리 현물가 수집 / 과거 이력 백필(스냅샷 재파싱) |

**프론트엔드**

| 라이브러리 | 용도 |
|-----------|------|
| React 19 + Vite 8 (rolldown) | UI 프레임워크 + 빌드 도구 |
| react-router-dom 7 | 클라이언트 라우팅 |
| axios | HTTP 클라이언트 |
| recharts (+d3) | 주가·지표 차트 |

## 아키텍처

```
Browser (React 19 / Vite 8 :5173)
        │  REST API
        ▼
    nginx (:80)   ─ /api/* proxy + 프론트 정적 서빙(이미지에 구운 dist)
        ▼
FastAPI (:8000)
 ├─ routers/    portfolio, watchlist, stocks, report, guru, calendar,
 │              digest, market_indicators, analytics, analysis, auth,
 │              admin, events, batches, rankings, investor, short_sell,
 │              tech_reports
 ├─ services/   market(yfinance+키움/KIS+Naver), charts, indicators,
 │              report_generator(시장데이터 스냅샷·LLM 미호출),
 │              consensus / consensus_pipeline, digest_service,
 │              market_indicators/(fx·vix·commodities·earnings·econ·exports·macro·formation·labor·inflation·semiconductor),
 │              leverage_service, lending_service, ranking_service,
 │              investor_service, short_sell_service, supply_score, backlog, disclosures, insider_trades,
 │              dividends, analysis_service, kr_sector_service, us_sector_service,
 │              guru_scraper / guru_stats, batch_registry, job_runs, tech_reports(비-티커 발행물),
 │              kiwoom/, kis/, auth_service, cache, db, errors, parallel, progress, mailer(가입 확인 메일), rate_limit(로그인·가입 레이트리밋)
 ├─ scheduler.py  APScheduler 배치(시장별 분리 포함)
 │
 └─ PostgreSQL 16
     ├─ users / refresh_tokens                  (인증)
     ├─ tickers / user_stocks / stock_dividends / stock_supply_score   (종목·배당·수급 스코어)
     ├─ enrich_history                           (enrich 판 이력 — 덮어쓴 직전 판 보존·세대 대조)
     ├─ snapshots / raw_reports / stock_disclosures / stock_insider_trades   (리포트·공시·내부자)
     ├─ schedules / guru_schedules / guru_managers   (스케줄·구루)
     ├─ digests / consensus_history / daily_consensus_mart
     ├─ calendar_cache / market_cache
     ├─ user_menu_permissions / default_menu_permissions   (권한)
     ├─ user_events                              (행동 로그)
     ├─ market_leverage_indicators / market_lending_balance   (수급지표)
     └─ tech_reports                             (주요기술 리포트, 비-티커 발행물, slug당 1행)
```

> AI 분석 텍스트는 백엔드가 생성하지 않는다 — 외부 Cowork 클라이언트가 enrich API로 작성한다.

## 프로젝트 구조

```
PortfoliOn/
├── docker-compose.yml         # 표준 배포 compose(backend·nginx)
├── deploy/                    # taebro.env(배포 선언)
├── nginx/                     # nginx.conf + Dockerfile(프론트를 이미지에 굽는다)
├── backend/
│   ├── main.py
│   ├── scheduler.py
│   ├── auth_schema.sql        # 인증 스키마 (먼저 실행)
│   ├── app_schema.sql         # 앱 스키마
│   ├── routers/
│   ├── services/
│   │   ├── market_indicators/ # fx·vix·commodities·earnings·econ·exports·macro·formation·labor·inflation·semiconductor
│   │   ├── kiwoom/            # 키움 REST(KR 시세, 읽기전용)
│   │   └── kis/               # 한국투자증권 REST(KR+US 백업 시세)
│   └── data/                  # sp500_tickers.json, kospi_tickers.json (정적 참조)
└── frontend/
    └── src/
        ├── pages/             # Portfolio, Research·MarketHub 허브, Guru, Settings 등
        ├── components/
        └── contexts/          # AuthContext (role + 메뉴 권한)
```

## 참고 문서

- `API_SPEC.md` — REST API 전체 스펙
- `CLAUDE_COWORK_API.md` — 외부 AI(Cowork) 연동용 API (리포트 enrich)
- `KIWOOM_API.md` — 키움 REST 연동 카탈로그·경계
- `KIS_API.md` — 한국투자증권(KIS) 백업 시세 연동 카탈로그·경계
- `CLAUDE.md` — 프로젝트 컨텍스트·아키텍처·gotcha (개발 가이드)
