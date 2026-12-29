"""분기별 실적 예상 비교 — 쌓아 둔 스냅샷에서 시장 예상과 실제 실적을 짝지어 읽는다.

최신 스냅샷에는 발표를 마친 KR 분기의 예상이 없다(같은 분기 행이 확정값으로 바뀐다). 발표 전
날짜의 스냅샷에 남은 예상 행을 찾아 짝짓는다. 저장값만 읽고 라이브 호출은 0이다.
"""
from __future__ import annotations

from services.db import query

_MAX_QUARTERS = 4  # US 소스(yfinance earnings_history)가 한 번에 주는 범위
_KR_METRICS = ("revenue", "operating_income")
_US_METRICS = ("eps",)


def _values(row: dict, is_kr: bool):
    """스냅샷 한 행 → (period, 지표, "estimate"|"actual", 값)들.

    KR의 예상·확정은 is_consensus로만 가른다 — 백필이 뒤에 받은 확정값을 과거 날짜에 적으므로
    스냅샷 날짜의 앞뒤로는 발표 여부를 알 수 없다. US의 financials.eps는 산정 기준이 달라 쓰지 않는다."""
    if is_kr:
        for f in row["financials"] or []:
            side = "estimate" if f.get("is_consensus") else "actual"
            for key in _KR_METRICS:
                yield f["period"], key, side, f.get(key)
    else:
        for e in row["earnings_history"] or []:
            yield e["period"], "eps", "estimate", e.get("eps_estimate")
            yield e["period"], "eps", "actual", e.get("eps_actual")


def _metric(key: str, estimate, actual) -> dict:
    diff = diff_pct = None
    if estimate is not None and actual is not None:
        diff = round(actual - estimate, 4)
        if estimate > 0:  # 0·적자 예상 대비 퍼센트는 부호와 크기가 뜻을 잃는다
            diff_pct = round((actual - estimate) / estimate * 100, 2)
    return {"key": key, "estimate": estimate, "actual": actual, "diff": diff, "diff_pct": diff_pct}


def get_earnings_comparison(ticker: str) -> dict:
    """발표를 마친 최근 4개 분기의 예상·실제·차이(최신 분기 먼저). 구하지 못한 값은 None."""
    rows = query(
        "SELECT date, data->>'market' AS market, data->'financials' AS financials,"
        " data->'earnings_history' AS earnings_history"
        " FROM snapshots WHERE ticker = %s ORDER BY date",
        (ticker.upper(),),
    )
    if not rows:
        return {"quarters": []}
    is_kr = rows[-1]["market"] == "KR"
    metrics = _KR_METRICS if is_kr else _US_METRICS

    quarters: dict = {}  # {period: {(지표, "estimate"|"actual"): 가장 늦은 스냅샷의 non-null 값}}
    for row in rows:
        for period, key, side, value in _values(row, is_kr):
            if value is not None:
                quarters.setdefault(period, {})[(key, side)] = value

    announced = [p for p, v in quarters.items() if any((k, "actual") in v for k in metrics)]
    return {"quarters": [
        {
            "period": p,
            "metrics": [
                _metric(k, quarters[p].get((k, "estimate")), quarters[p].get((k, "actual")))
                for k in metrics
            ],
        }
        for p in sorted(announced, reverse=True)[:_MAX_QUARTERS]
    ]}
