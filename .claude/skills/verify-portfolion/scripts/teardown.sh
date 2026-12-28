#!/usr/bin/env bash
# launch-local.sh 가 띄우고 기록한 프로세스만 내린다. 증거 폴더는 지우지 않는다.
# 사용:  EVIDENCE_DIR=<launch 가 낸 값> bash .claude/skills/verify-portfolion/scripts/teardown.sh
set -uo pipefail
ENVF="${EVIDENCE_DIR:?EVIDENCE_DIR 가 필요하다}/instance.env"
[ -f "$ENVF" ] || { echo "teardown: $ENVF 없음. 이 실행이 띄운 것이 아니다" >&2; exit 1; }
. "$ENVF"
left() { local p; for p in $LOCAL_PIDS; do ! kill -0 "$p" 2>/dev/null || return 0; done; return 1; }
kill $LOCAL_PIDS 2>/dev/null
for _ in $(seq 1 20); do left || break; sleep 0.5; done
kill -9 $LOCAL_PIDS 2>/dev/null
if curl -fs -m 2 "$BASE/health" >/dev/null 2>&1; then echo "teardown: $BASE 가 아직 답한다" >&2; exit 1; fi
echo "teardown OK (증거 폴더는 보존: $EVIDENCE_DIR)"
