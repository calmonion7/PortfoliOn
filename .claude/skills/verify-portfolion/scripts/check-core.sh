#!/usr/bin/env bash
# 앱을 launch-local.sh 로 띄워 핵심 흐름을 구동하고, 하나라도 실패하면 1 로 끝난다. Catalyst 자동 진행의 「브라우저 테스트」다.
# 사용:  DEV_DB_PORT=<전용 DB 포트> bash .claude/skills/verify-portfolion/scripts/check-core.sh <증거 폴더>
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export VERIFY_DIR="${1:?증거를 둘 폴더가 필요하다}" RUN=core
mkdir -p "$VERIFY_DIR"
bash "$HERE/launch-local.sh" > "$VERIFY_DIR/launch.env" || exit 1
. "$VERIFY_DIR/launch.env"
trap 'bash "$HERE/teardown.sh"' EXIT
# dev-check 는 dev 배포 뒤에 돌릴 확인이 이 코드에서도 통과하는지 본다. 같은 종목을 옮기므로 하나씩 돌린다
rc=0
for s in holdings-flow dev-check; do
  node "$HERE/$s.mjs" --base "$BASE" --out "$EVIDENCE_DIR/$s" || { rc=1; echo "실패: $s"; }
done
[ "$rc" = 0 ] || tail -30 "$EVIDENCE_DIR/backend.log"
exit "$rc"
