---
name: verify-portfolion
description: PortfoliOn(FastAPI 백엔드 + React 화면)을 전용 DB 로 띄워 Playwright 로 사용자처럼 구동하고 캡처를 남긴다. 로그인, 관심·보유 종목 옮기기, 수량 고치기, 리포트 상세, 포트폴리오 화면을 증명할 때 쓴다. 화면 동작을 눈으로 확인해야 하거나 DoD 에 `verify-portfolion: features/<feature>.md` 가 있을 때 읽는다.
---

# verify-portfolion

무엇을 증명할지는 `features/` 의 파일이 정한다. 구동하는 앱은 **이 실행이 직접 띄운 것**이어야 한다. Docker 도 바깥 시세도 쓰지 않는다. 종목은 지어낸 `ZZCHECK` 하나만 쓴다. 진짜 보유 자료를 넣거나 읽지 않는다.

라이브 프로브(`scripts/uat*.mjs`)의 판정 규칙은 `live-uat-probes` 스킬이 정본이다. 여기는 앱을 띄우고 핵심 흐름을 지나가 보는 것만 맡는다.

## 처음 한 번

```
python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements-dev.txt
npm ci --prefix frontend
npm ci --prefix .claude/skills/verify-portfolion
```

Playwright 는 `1.64.1` 로 고정돼 있다. 이 Mac 에 있는 Chromium 과 맞는 판이다.

## 띄우기

```
DEV_DB_PORT=<비워도 되는 전용 DB 포트> RUN=<run> bash .claude/skills/verify-portfolion/scripts/launch-local.sh
```

- 화면은 4370, 백엔드는 4371. nginx 대신 `scripts/serve.mjs` 가 화면을 주고 `/api`·`/health` 를 넘긴다. 띄울 때마다 전용 DB(`portfolion_verify`)를 비운다. **공용 DB 의 포트를 주지 않는다.**
- 전용 DB 가 없으면: `docker run -d --rm --name portfolion-verify-db -e POSTGRES_USER=portfolion -e POSTGRES_PASSWORD=portfolion -e POSTGRES_DB=portfolion_verify -p 127.0.0.1:55496:5432 postgres:17-alpine`
- `backend/.env` 는 읽지 않는다(`PYTHON_DOTENV_DISABLED`). 바깥 시세 키와 AI 주소가 없고 배치도 꺼져 있다.
- 마지막에 나오는 `export …` 줄을 뒤의 명령에 그대로 준다(`. <EVIDENCE_DIR>/instance.env`).
- `SKIP_BUILD=1` 이면 이미 빌드한 `frontend/dist` 를 쓴다.
- 90초 안에 안 뜨면 스스로 정리하고 3 으로 끝난다.

## 살펴보기(Doctor)

```
. <EVIDENCE_DIR>/instance.env && curl -fs "$BASE/health" && kill -0 $LOCAL_PIDS
```

`"service":"portfolion"` 이 나오고 0 으로 끝나야 구동한다. `instance.env` 가 없는 앱은 구동하지 않는다.

## 구동

```
. <EVIDENCE_DIR>/instance.env
node .claude/skills/verify-portfolion/scripts/<script>.mjs --out "$EVIDENCE_DIR/<script>"
```

| 기능 | 스크립트 |
|---|---|
| [chart-axis](./features/chart-axis.md) | `chart-axis.mjs` |
| [digest-events](./features/digest-events.md) | `digest-events.mjs` |
| [earnings-comparison](./features/earnings-comparison.md) | `earnings-comparison.mjs` |
| [global-search](./features/global-search.md) | `global-search.mjs` |
| [history-moves](./features/history-moves.md) | `history-moves.mjs` |
| [holdings-flow](./features/holdings-flow.md) | `holdings-flow.mjs` |
| [login-and-move](./features/login-and-move.md) | `dev-check.mjs` |
| [market-card-title](./features/market-card-title.md) | `market-card-title.mjs` |
| [market-date-axis](./features/market-date-axis.md) | `market-date-axis.mjs` |
| [my-name](./features/my-name.md) | `my-name.mjs` |
| [screen-width](./features/screen-width.md) | `screen-width.mjs` |
| [social-login-notice](./features/social-login-notice.md) | `social-login-notice.mjs` |

- `0` 은 모두 통과, `1` 은 실패이거나 단언이 없음.
- `holdings-flow`·`dev-check`·`my-name` 은 같은 계정의 같은 종목을 옮기고, `drive` 를 쓰는 스크립트는 로그인한 뒤와 끝날 때 그 종목을 관심으로 돌려놓는다. **함께 돌리지 않는다.**
- 로그인은 5분에 10번까지다(`rate_limit.py`). 한 번 구동에 두 번까지 쓴다. 되풀이할 때 429 가 나오면 앱 탓이 아니라 이 한도다.
- 실패하면 단언을 고쳐 통과시키지 않는다. 먼저 살펴보기를 하고, 앱과 지도 가운데 어느 쪽이 틀렸는지 가린다.
- 새 화면은 `scripts/lib.mjs` 의 `drive` 로 스크립트를 하나 더 쓴다.

`scripts/check-core.sh <증거 폴더>` 는 띄우기, `holdings-flow` 와 `dev-check` 구동, 내리기를 한 번에 한다.

## 떠 있는 dev 확인

```
PORTFOLION_TEST_PASSWORD=<시험 계정의 비밀번호> node .claude/skills/verify-portfolion/scripts/dev-check.mjs --out <캡처 폴더>
```

배포된 dev(`http://127.0.0.1:8084`)를 쓴다. Catalyst 자동 진행이 dev 배포 뒤 합격을 정하는 명령이다. 종목을 새로 추가하거나 리포트를 만들지 않는다. 시세 주소는 브라우저에서 막아 바깥을 부르지 않는다.

dev DB 는 운영의 사본이라 다시 복사하면 시험 계정이 사라진다. 그때는 다시 넣는다. 비밀번호는 저장소와 기록에 남기지 않는다.

```
VERIFY_PASSWORD="$(cat <비밀번호 파일>)" docker exec -i -e VERIFY_PASSWORD portfolion-dev-backend-1 python - < .claude/skills/verify-portfolion/scripts/seed-test-account.py
```

이 스크립트는 DB 이름이 `portfolion_dev` 나 `portfolion_verify` 가 아니면 아무것도 하지 않고 끝난다. 그래서 운영에는 이 계정이 생기지 않는다.

## 내리기

```
EVIDENCE_DIR=<경로> bash .claude/skills/verify-portfolion/scripts/teardown.sh
```

기록한 프로세스만 내린다. 띄우기나 구동이 실패해도 마지막에 항상 한다. 증거는 남는다.
