"""시험 계정과 지어낸 종목 ZZCHECK 를 넣는다. 여러 번 돌려도 같다. 비밀번호는 VERIFY_PASSWORD 로 받는다.

DB 이름이 portfolion_dev(배포된 dev)나 portfolion_verify(launch-local.sh)가 아니면 아무것도 하지 않는다 —
운영 DB 에는 이 계정이 생기지 않는다. 백엔드 폴더에서 `python - < 이 파일` 로 부른다(services 를 쓴다).
"""
import json
import os
import sys

sys.path.insert(0, os.getcwd())
from services.auth_service import hash_password  # noqa: E402
from services.db import get_connection  # noqa: E402

EMAIL, TICKER = "catalyst-check@example.invalid", "ZZCHECK"
RSI = {"rsi": 48.0, "target_20": 80, "target_25": 84, "target_30": 88, "target_70": 112, "target_75": 116, "target_80": 120}
REPORT = {
    "ticker": TICKER, "name": "검증용 가짜 종목", "market": "US", "price": 100.0, "sector": "Test", "industry": "Fictional",
    "target_mean": 150.0, "target_high": 170.0, "target_low": 130.0, "buy": 8, "hold": 4, "sell": 1,
    "per": 15.0, "pbr": 2.0, "daily_rsi": RSI, "weekly_rsi": RSI, "monthly_rsi": RSI,
    # earnings-comparison.mjs 가 이 값을 본다: 웃돎, 예상 없음, 밑돎, 적자 예상
    "earnings_history": [
        {"period": "2024-12", "eps_estimate": -0.20, "eps_actual": 0.05},
        {"period": "2025-03", "eps_estimate": 1.30, "eps_actual": 1.17},
        {"period": "2025-06", "eps_estimate": None, "eps_actual": 1.40},
        {"period": "2025-09", "eps_estimate": 1.50, "eps_actual": 1.65},
    ],
}

password = os.environ["VERIFY_PASSWORD"]
if len(password) < 16:
    sys.exit("VERIFY_PASSWORD 가 너무 짧다(16자 이상)")
with get_connection() as conn, conn.cursor() as cur:
    cur.execute("SELECT current_database()")
    name = cur.fetchone()[0]
    if name not in ("portfolion_dev", "portfolion_verify"):
        sys.exit(f"시험 계정을 둘 수 있는 DB 가 아니다: {name}")
    # 새 판을 배포하기 전의 dev 에도 넣을 수 있게 컬럼을 먼저 더한다(main._migrate 와 같은 문장)
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMPTZ")
    cur.execute(
        "INSERT INTO users (email, password_hash, role, email_verified_at) VALUES (%s, %s, 'user', NOW()) "
        "ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash, role = 'user', email_verified_at = NOW() RETURNING id",
        (EMAIL, hash_password(password)),
    )
    uid = cur.fetchone()[0]
    for menu in ("research", "portfolio"):
        cur.execute("INSERT INTO user_menu_permissions (user_id, menu, enabled) VALUES (%s, %s, true) ON CONFLICT (user_id, menu) DO UPDATE SET enabled = true", (uid, menu))
    cur.execute("INSERT INTO tickers (ticker, name, market) VALUES (%s, %s, 'US') ON CONFLICT (ticker) DO NOTHING", (TICKER, REPORT["name"]))
    cur.execute("INSERT INTO user_stocks (user_id, ticker, type) VALUES (%s, %s, 'watchlist') ON CONFLICT (user_id, ticker) DO NOTHING", (uid, TICKER))
    cur.execute("INSERT INTO snapshots (ticker, date, data) VALUES (%s, '2026-01-02', %s) ON CONFLICT (ticker, date) DO UPDATE SET data = EXCLUDED.data", (TICKER, json.dumps(REPORT)))
print(f"시험 계정 준비됨: {EMAIL} ({name})")
