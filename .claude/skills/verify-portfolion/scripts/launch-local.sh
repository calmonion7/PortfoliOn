#!/usr/bin/env bash
# 백엔드와 화면을 프로세스로 띄운다(Docker 없이). 마지막에 EVIDENCE_DIR 등을 내고, 그 뒤 구동 스크립트와 teardown.sh 에 그대로 넘긴다.
# 사용:  DEV_DB_PORT=<전용 DB 포트> RUN=<run> bash .claude/skills/verify-portfolion/scripts/launch-local.sh
#   전용 DB(portfolion/portfolion@127.0.0.1:$DEV_DB_PORT/portfolion_verify)를 비우고 시작한다.
#   SKIP_BUILD=1 = 있는 frontend/dist 를 쓴다. VERIFY_DIR = 증거를 둘 곳(기본 .forge/verify).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../../.." && pwd)"
RUN="${RUN:-fg-verify}" VERIFY_DIR="${VERIFY_DIR:-$ROOT/.forge/verify}"
export EVIDENCE_DIR="$VERIFY_DIR/$RUN/$(date +%y%m%d-%H%M%S)"
PORT=4370 APORT=4371 PY="$ROOT/backend/.venv/bin/python"
BASE="http://127.0.0.1:$PORT"
export DATABASE_URL="postgresql://portfolion:portfolion@127.0.0.1:${DEV_DB_PORT:?DEV_DB_PORT 가 필요하다(비워도 되는 전용 DB)}/portfolion_verify"

mkdir -p "$EVIDENCE_DIR"
[ -f "$VERIFY_DIR/.gitignore" ] || printf '*\n' > "$VERIFY_DIR/.gitignore"
for p in $PORT $APORT; do ! curl -s -m 2 -o /dev/null "http://127.0.0.1:$p/health" || { echo "launch-local: 포트 $p 를 이미 쓰고 있다. 앞에 띄운 것을 teardown.sh 로 내린다" >&2; exit 2; }; done

[ "${SKIP_BUILD:-}" = 1 ] && [ -f "$ROOT/frontend/dist/index.html" ] || (cd "$ROOT/frontend" && node_modules/.bin/vite build) >&2

# backend/.env 를 읽지 않는다. 거기에는 사람의 DB 주소와 바깥 서비스의 키가 있을 수 있다. 비밀 값은 이 실행에서만 쓴다
PASSWORD="$(openssl rand -hex 16)"
export PYTHON_DOTENV_DISABLED=1 PYTHONDONTWRITEBYTECODE=1 SCHEDULER_ENABLED=false FRONTEND_URL="$BASE"
JWT_SECRET="$(openssl rand -hex 32)" SESSION_SECRET="$(openssl rand -hex 32)"
export JWT_SECRET SESSION_SECRET
cd "$ROOT/backend"
"$PY" - > "$EVIDENCE_DIR/schema.log" 2>&1 << 'PY' || { cat "$EVIDENCE_DIR/schema.log" >&2; exit 3; }
import os, psycopg2
with psycopg2.connect(os.environ["DATABASE_URL"]) as c, c.cursor() as q:
    q.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    for f in ("auth_schema.sql", "app_schema.sql"):
        q.execute(open(f, encoding="utf-8").read())
PY

"$PY" -m uvicorn main:app --host 127.0.0.1 --port "$APORT" > "$EVIDENCE_DIR/backend.log" 2>&1 & API=$!
node "$HERE/serve.mjs" "$PORT" "$APORT" "$ROOT/frontend/dist" > "$EVIDENCE_DIR/web.log" 2>&1 & WEB=$!

{
  printf 'export EVIDENCE_DIR=%q\n' "$EVIDENCE_DIR"
  printf 'export BASE=%q\n' "$BASE"
  printf 'export PORTFOLION_TEST_PASSWORD=%q\n' "$PASSWORD"
  printf 'export VERIFY_DATABASE_URL=%q\n' "$DATABASE_URL"
  printf 'export LOCAL_PIDS=%q\n' "$API $WEB"
} > "$EVIDENCE_DIR/instance.env"

for _ in $(seq 1 90); do
  if curl -fs -m 2 "$BASE/health" 2>/dev/null | grep -q '"service":"portfolion"'; then
    # 표를 늘리는 _migrate 가 끝난 뒤에 넣는다
    VERIFY_PASSWORD="$PASSWORD" "$PY" - < "$HERE/seed-test-account.py" > "$EVIDENCE_DIR/seed.log" 2>&1 && { cat "$EVIDENCE_DIR/instance.env"; exit 0; }
    break
  fi
  sleep 1
done
echo "launch-local: 뜨지 않았거나 시험 계정을 넣지 못했다. 정리한다" >&2
tail -20 "$EVIDENCE_DIR"/*.log >&2
bash "$HERE/teardown.sh" >&2 || true
exit 3
