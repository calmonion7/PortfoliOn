"""분기별 실적 예상·실제 비교(`services/earnings_comparison.py`)와 읽기 API.

쌓아 둔 스냅샷만 읽는다. 행은 SQL이 날짜 오름차순으로 주는 모양 그대로 만든다.
"""
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.earnings_comparison import get_earnings_comparison

URL = "/api/report/ZZCHECK/earnings-comparison"


def _kr_q(period, revenue, operating_income, est=False):
    return {"period": period, "revenue": revenue, "operating_income": operating_income,
            "eps": 999, "is_consensus": est}


def _kr(date, *quarters):
    return {"date": date, "market": "KR", "financials": list(quarters), "earnings_history": []}


def _us_q(period, estimate, actual):
    return {"period": period, "eps_estimate": estimate, "eps_actual": actual}


def _us(date, *quarters):
    # financials의 eps는 산정 기준이 달라 비교에 쓰이면 안 된다 — 섞이면 드러나게 다른 값을 넣는다.
    return {"date": date, "market": "US", "earnings_history": list(quarters),
            "financials": [{"period": "2026-06", "eps": 999, "is_consensus": False}]}


def _compare(*rows):
    with patch("services.earnings_comparison.query", return_value=list(rows)):
        return get_earnings_comparison("ZZCHECK")["quarters"]


def _metrics(quarter):
    return {m["key"]: m for m in quarter["metrics"]}


# ── KR ───────────────────────────────────────────────────────────────────────

def test_kr_pairs_last_estimate_with_later_actual():
    """발표 전 마지막 예상과, 같은 분기가 확정으로 바뀐 뒤의 값을 짝짓는다."""
    got = _compare(
        _kr("2026-09-01", _kr_q("2026-09", 900, 90, est=True)),
        _kr("2026-10-01", _kr_q("2026-09", 1000, 100, est=True)),
        _kr("2026-11-01", _kr_q("2026-09", 1100, 95)),
    )
    assert got == [{"period": "2026-09", "metrics": [
        {"key": "revenue", "estimate": 1000, "actual": 1100, "diff": 100, "diff_pct": 10.0},
        {"key": "operating_income", "estimate": 100, "actual": 95, "diff": -5, "diff_pct": -5.0},
    ]}]


def test_kr_quarter_without_estimate_has_null_comparison():
    got = _compare(_kr("2026-11-01", _kr_q("2026-03", 1100, 95)))
    assert [q["period"] for q in got] == ["2026-03"]
    assert _metrics(got[0])["revenue"] == {
        "key": "revenue", "estimate": None, "actual": 1100, "diff": None, "diff_pct": None}


def test_kr_metric_without_actual_has_null_comparison():
    """한 지표만 확정값이 있으면 분기는 나오고, 확정값이 없는 지표의 차이는 비운다."""
    got = _compare(
        _kr("2026-10-01", _kr_q("2026-09", 1000, 100, est=True)),
        _kr("2026-11-01", _kr_q("2026-09", 1100, None)),
    )
    assert _metrics(got[0])["operating_income"] == {
        "key": "operating_income", "estimate": 100, "actual": None, "diff": None, "diff_pct": None}


def test_kr_unannounced_quarter_is_excluded():
    got = _compare(_kr(
        "2026-11-01",
        _kr_q("2026-12", 1200, 120, est=True),
        _kr_q("2026-09", 1100, 95),
        _kr_q("2026-06", None, None),  # 확정 표시만 있고 값이 없으면 견줄 것이 없다
    ))
    assert [q["period"] for q in got] == ["2026-09"]


def test_kr_estimate_survives_actual_backfilled_on_earlier_date():
    """백필은 뒤에 받은 확정값을 과거 날짜에 적는다 — 예상보다 앞선 날짜의 확정 행이 있어도 그대로."""
    got = _compare(
        _kr("2026-09-15", _kr_q("2026-09", 1100, 95)),
        _kr("2026-10-01", _kr_q("2026-09", 1000, 100, est=True)),
    )
    assert _metrics(got[0])["revenue"] == {
        "key": "revenue", "estimate": 1000, "actual": 1100, "diff": 100, "diff_pct": 10.0}


def test_kr_uses_latest_non_null_value_per_metric():
    """뒤 스냅샷에서 값이 비면 앞의 값을 지키고, 정정된 확정값은 최신을 쓴다."""
    got = _compare(
        _kr("2026-09-01", _kr_q("2026-09", 1000, 100, est=True)),
        _kr("2026-10-01", _kr_q("2026-09", None, 110, est=True)),
        _kr("2026-11-01", _kr_q("2026-09", 1100, 95)),
        _kr("2026-11-20", _kr_q("2026-09", 1150, None)),
    )
    m = _metrics(got[0])
    assert (m["revenue"]["estimate"], m["revenue"]["actual"]) == (1000, 1150)
    assert (m["operating_income"]["estimate"], m["operating_income"]["actual"]) == (110, 95)


@pytest.mark.parametrize("estimate,diff", [(0, 50), (-100, 150)])
def test_percent_is_null_when_estimate_is_not_positive(estimate, diff):
    got = _compare(
        _kr("2026-10-01", _kr_q("2026-09", 1000, estimate, est=True)),
        _kr("2026-11-01", _kr_q("2026-09", 1100, 50)),
    )
    m = _metrics(got[0])["operating_income"]
    assert (m["estimate"], m["diff"], m["diff_pct"]) == (estimate, diff, None)


# ── US ───────────────────────────────────────────────────────────────────────

def test_us_merges_snapshots_and_allows_missing_history():
    """earnings_history 키가 없던 옛 스냅샷은 SQL에서 None으로 온다."""
    old = {**_us("2026-05-01"), "earnings_history": None}
    got = _compare(
        old,
        _us("2026-06-01", _us_q("2025-12", 1.0, 1.2), _us_q("2026-03", 1.43, 1.4)),
        _us("2026-08-01", _us_q("2026-03", None, 1.46), _us_q("2026-06", None, 1.6)),
    )
    assert got == [
        {"period": "2026-06", "metrics": [
            {"key": "eps", "estimate": None, "actual": 1.6, "diff": None, "diff_pct": None}]},
        {"period": "2026-03", "metrics": [
            {"key": "eps", "estimate": 1.43, "actual": 1.46, "diff": 0.03, "diff_pct": 2.1}]},
        {"period": "2025-12", "metrics": [
            {"key": "eps", "estimate": 1.0, "actual": 1.2, "diff": 0.2, "diff_pct": 20.0}]},
    ]


def test_us_only_old_snapshots_gives_no_quarters():
    assert _compare({**_us("2026-05-01"), "earnings_history": None}) == []


# ── 공통 ─────────────────────────────────────────────────────────────────────

def test_no_snapshots_gives_no_quarters():
    assert _compare() == []


def test_snapshot_without_financials_gives_no_quarters():
    assert _compare({**_kr("2026-11-01"), "financials": None}) == []


def test_latest_four_quarters_newest_first():
    periods = ["2025-06", "2026-06", "2025-09", "2026-03", "2025-12", "2026-09"]
    got = _compare(_kr("2026-11-01", *[_kr_q(p, 100, 10) for p in periods]))
    assert [q["period"] for q in got] == ["2026-09", "2026-06", "2026-03", "2025-12"]


def test_reads_only_that_ticker_oldest_first():
    """합치기는 뒤의 행이 최신이라고 믿는다 — 순서는 SQL이 정한다."""
    with patch("services.earnings_comparison.query", return_value=[]) as q:
        get_earnings_comparison("zzcheck")
    sql, params = q.call_args[0]
    assert params == ("ZZCHECK",)
    assert sql.rstrip().endswith("ORDER BY date")


# ── GET /api/report/{ticker}/earnings-comparison ─────────────────────────────

def test_route_returns_comparison(client):
    """catch-all /report/{ticker}/{date_str}가 먼저 잡으면 404가 된다."""
    rows = [_kr("2026-10-01", _kr_q("2026-09", 1000, 100, est=True)),
            _kr("2026-11-01", _kr_q("2026-09", 1100, 95))]
    with patch("services.earnings_comparison.query", return_value=rows):
        r = client.get(URL)
    assert r.status_code == 200, r.text
    assert r.json() == {"quarters": [{"period": "2026-09", "metrics": [
        {"key": "revenue", "estimate": 1000, "actual": 1100, "diff": 100, "diff_pct": 10.0},
        {"key": "operating_income", "estimate": 100, "actual": 95, "diff": -5, "diff_pct": -5.0},
    ]}]}


def test_route_requires_login():
    from routers import report as report_router
    app = FastAPI()
    app.include_router(report_router.router)
    with patch("services.earnings_comparison.query") as q:
        r = TestClient(app).get(URL)
    assert r.status_code == 401
    q.assert_not_called()
