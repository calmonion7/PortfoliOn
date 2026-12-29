import json
from collections import OrderedDict
from contextlib import contextmanager
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from routers.report import router
from auth import get_current_user, require_admin, get_current_user_or_api_key, require_admin_or_api_key, _API_KEY_USER_ID


@pytest.fixture(autouse=True)
def _stub_job_runs(monkeypatch):
    """백그라운드 워커에 추가된 job_runs.record 계측이 테스트 DB를 건드리지 않도록 no-op로 대체."""
    import services.job_runs as job_runs

    @contextmanager
    def _noop(job_id, trigger):
        yield 1

    monkeypatch.setattr(job_runs, "record", _noop)


app = FastAPI()
app.include_router(router)
app.dependency_overrides[get_current_user] = lambda: "test-user-id"
app.dependency_overrides[require_admin] = lambda: "test-user-id"
app.dependency_overrides[get_current_user_or_api_key] = lambda: "test-user-id"
app.dependency_overrides[require_admin_or_api_key] = lambda: "test-user-id"
client = TestClient(app)

FULL_PORTFOLIO = {
    "stocks": [{"ticker": "LLY", "quantity": 3.0, "avg_cost": 886.6,
                "name": "일라이 릴리", "competitors": [], "moat": "", "growth_plan": ""}],
    "watchlist": [],
}

SAMPLE_SUMMARY = {
    "ticker": "LLY", "name": "일라이 릴리", "date": "2026-05-05",
    "price": 890.0, "target_mean": 980.0, "buy": 15, "hold": 3, "sell": 1,
    "finviz_recom": 1.8, "moat": "Strong brand", "risks": "IRA risk",
    "growth_plan": "GLP1", "recent_disclosures": "Q1 호조",
    "competitors_data": [{"ticker": "LLY", "price": 890.0}],
    "news": [{"title": "News", "link": "http://x.com", "publisher": "Reuters", "published_at": "2026-05-05"}],
    "daily_rsi": {"rsi": 45.2, "target_20": 800.0},
}


def test_list_reports_detects_json_snapshots():
    date_rows = [{"ticker": "LLY", "date": "2026-05-05"}]
    summary_rows = [{"ticker": "LLY", "date": "2026-05-05", "data": SAMPLE_SUMMARY}]
    with patch("routers.report.query", side_effect=[date_rows, summary_rows]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.storage.get_full_portfolio", return_value=FULL_PORTFOLIO), \
         patch("routers.report.storage.get_schedule", return_value={}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()):
        resp = client.get("/api/report/list")
    assert resp.status_code == 200
    data = resp.json()["stocks"]
    assert "LLY" in data
    assert data["LLY"]["summary"]["target_mean"] == 980.0
    assert "2026-05-05" in data["LLY"]["dates"]


def test_list_reports_no_markdown_in_dates():
    date_rows = [{"ticker": "LLY", "date": "2026-05-05"}]
    summary_rows = [{"ticker": "LLY", "date": "2026-05-05", "data": SAMPLE_SUMMARY}]
    with patch("routers.report.query", side_effect=[date_rows, summary_rows]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.storage.get_full_portfolio", return_value=FULL_PORTFOLIO), \
         patch("routers.report.storage.get_schedule", return_value={}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()):
        resp = client.get("/api/report/list")
    dates = resp.json()["stocks"]["LLY"]["dates"]
    assert all(not d.endswith(".md") for d in dates)


def test_list_reports_exposes_is_etf():
    """목록 엔트리에 is_etf가 노출돼야 프론트가 ETF를 '경고' 분류에서 제외할 수 있다."""
    portfolio = {
        "stocks": [{"ticker": "069500", "name": "KODEX 200", "is_etf": True,
                    "competitors": [], "moat": "", "growth_plan": ""}],
        "watchlist": [],
    }
    date_rows = [{"ticker": "069500", "date": "2026-05-05"}]
    summary_rows = [{"ticker": "069500", "date": "2026-05-05",
                     "data": {"name": "KODEX 200", "price": 100.0}}]
    with patch("routers.report.query", side_effect=[date_rows, summary_rows]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.report.storage.get_schedule", return_value={}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()):
        resp = client.get("/api/report/list")
    assert resp.status_code == 200
    assert resp.json()["stocks"]["069500"]["is_etf"] is True


def test_list_reports_overrides_target_and_opinion_from_mart_asof():
    """목록 목표가·의견수는 동결 snapshot이 아니라 mart as-of 정본에서 와 상세와 일치한다. ADR-0008."""
    date_rows = [{"ticker": "LLY", "date": "2026-05-05"}]
    summary_rows = [{"ticker": "LLY", "date": "2026-05-05", "data": SAMPLE_SUMMARY}]  # snapshot target_mean=980
    mart_row = [{"ticker": "LLY", "target_mean": 1000.0, "target_high": 1200.0, "target_low": 900.0,
                 "buy": 20, "hold": 2, "sell": 0}]
    with patch("routers.report.query", side_effect=[date_rows, summary_rows]), \
         patch("services.consensus.query", return_value=mart_row), \
         patch("routers.report.storage.get_full_portfolio", return_value=FULL_PORTFOLIO), \
         patch("routers.report.storage.get_schedule", return_value={}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()):
        resp = client.get("/api/report/list")
    assert resp.status_code == 200
    s = resp.json()["stocks"]["LLY"]["summary"]
    assert s["target_mean"] == 1000.0   # snapshot 980 → mart as-of 1000
    assert s["buy"] == 20 and s["hold"] == 2 and s["sell"] == 0


def test_list_reports_all_scope_uses_requesters_own_pinned():
    """공유 티커의 pinned는 전역집계(DISTINCT ON 비결정 tie-break)가 아니라 요청자 본인의
    pin 값이어야 한다 — get_global_portfolio가 다른 유저의 pinned(True)를 올려도 무시. task M2."""
    global_portfolio = {
        "stocks": [{"ticker": "SHARED", "name": "Shared Co", "competitors": [], "moat": "", "growth_plan": "",
                    "pinned": True}],  # 타 유저 pinned가 tie-break로 노출된 상황을 시뮬레이션
        "watchlist": [],
    }
    my_stocks = [{"ticker": "SHARED", "name": "Shared Co", "pinned": False}]  # 요청자 본인은 pin 안 함
    with patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "admin"}), \
         patch("routers.report.query", return_value=[]), \
         patch("routers.report.storage.get_global_portfolio", return_value=global_portfolio), \
         patch("routers.report.storage.get_all_stocks", return_value=my_stocks), \
         patch("routers.report.storage.expected_report_dates", return_value={}):
        resp = client.get("/api/report/list?scope=all")
    assert resp.status_code == 200
    assert resp.json()["stocks"]["SHARED"]["pinned"] is False


def test_get_report_returns_summary_no_content(tmp_path):
    ticker_dir = tmp_path / "LLY"
    ticker_dir.mkdir()
    (ticker_dir / "2026-05-05.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", return_value=[]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-05")
    assert resp.status_code == 200
    body = resp.json()
    assert "content" not in body
    assert body["summary"]["target_mean"] == 980.0
    assert body["summary"]["moat"] == "Strong brand"
    assert body["summary"]["risks"] == "IRA risk"


def test_get_report_fallback_to_reports_dir(tmp_path):
    legacy_dir = tmp_path / "legacy"
    legacy_ticker = legacy_dir / "LLY"
    legacy_ticker.mkdir(parents=True)
    (legacy_ticker / "2026-05-01.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    snapshots_dir = tmp_path / "snapshots"
    snapshots_dir.mkdir()
    with patch("routers.report.SNAPSHOTS_DIR", snapshots_dir), \
         patch("routers.report.REPORTS_DIR", legacy_dir), \
         patch("routers.report.query", return_value=[]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-01")
    assert resp.status_code == 200
    assert resp.json()["summary"]["target_mean"] == 980.0


def test_get_report_404_when_not_found(tmp_path):
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", return_value=[]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2000-01-01")
    assert resp.status_code == 404


# ── B80: 경로 조각 date 검증 (미검증이면 SQL date 캐스트로 직행해 500) ─────────
# 형제 `routers/analyst_reports.py::get_detail`가 이미 같은 가드를 갖고 있다.
# 아래 두 축은 `query`에 DB의 실제 거절을 흉내낸 예외를 심는다 — 가드가 없으면 그 예외가
# 그대로 올라가 500이 되고(라이브 실측과 동일: AAPL/notadate → 500), 가드가 있으면 query에
# 닿지도 않는다. **상태코드만 재면 가드가 DB *뒤*에 있어도 통과**하므로 호출 0을 쌍으로 둔다.


def _malformed_date_probe(path, tmp_path):
    q = MagicMock(side_effect=Exception("invalid input syntax for type date"))
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", q), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get(path)
    return resp, q


def test_get_report_malformed_date_is_404_and_never_reaches_db(tmp_path):
    resp, q = _malformed_date_probe("/api/report/LLY/notadate", tmp_path)
    assert resp.status_code == 404
    q.assert_not_called()


def test_get_report_impossible_date_is_404_and_never_reaches_db(tmp_path):
    # 날짜 *모양*이지만 존재할 수 없는 값(13월 45일).
    # ⚠️ `20260829`(ISO basic)는 축으로 쓰지 말 것 — `date.fromisoformat`이 로컬 .venv(3.9)에서는
    # 거절하고 컨테이너(3.12)에서는 통과해 **환경별로 결과가 갈린다**. 13월은 모든 버전이 거절한다.
    resp, q = _malformed_date_probe("/api/report/LLY/2026-13-45", tmp_path)
    assert resp.status_code == 404
    q.assert_not_called()


def test_get_report_valid_date_still_reaches_db(tmp_path):
    """대조군 — 가드가 정상 경로까지 막지 않는다.

    이 축이 없으면 위 두 축은 「무조건 404를 내고 DB를 안 부른다」는 구현으로도 통과한다.
    """
    q = MagicMock(return_value=[])
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.query", q), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-05")
    assert resp.status_code == 404          # 스냅샷이 없으니 404 — 단 DB에는 닿았다
    assert q.call_count >= 1


SAMPLE_SUMMARY_WITH_RSI = {
    "ticker": "LLY", "name": "일라이 릴리", "date": "2026-05-05",
    "price": 890.0, "target_mean": 980.0, "target_high": 1100.0, "target_low": 850.0,
    "buy": 15, "hold": 3, "sell": 1,
    "daily_rsi": {"rsi": 45.2, "target_20": 800.0},
    "weekly_rsi": {"rsi": 55.1, "target_20": 780.0},
    "monthly_rsi": {"rsi": 62.3, "target_20": 760.0},
}

SAMPLE_SUMMARY_2 = {
    "ticker": "LLY", "name": "일라이 릴리", "date": "2026-05-06",
    "price": 900.0, "target_mean": 990.0, "target_high": 1110.0, "target_low": 860.0,
    "buy": 16, "hold": 3, "sell": 1,
    "daily_rsi": {"rsi": 47.0, "target_20": 810.0},
    "weekly_rsi": {"rsi": 56.0, "target_20": 790.0},
    "monthly_rsi": None,
}


# 목표가·의견 시계열은 지표 차트와 동일 정본(consensus_svc.get_history = mart-first → consensus_history 폴백)에서
# 오고, price/RSI·has_snapshot은 snapshots에서 join한다. consensus_svc.get_history는 DESC를 반환.
CONSENSUS_SERIES = [
    {"date": "2026-05-06", "target_high": 1110.0, "target_mean": 990.0, "target_low": 860.0, "buy": 16, "hold": 3, "sell": 1},
    {"date": "2026-05-05", "target_high": 1100.0, "target_mean": 980.0, "target_low": 850.0, "buy": 15, "hold": 3, "sell": 1},
]


def test_get_history_uses_consensus_series_joined_with_snapshot():
    snap_rows = [
        {"date": "2026-05-05", "data": SAMPLE_SUMMARY_WITH_RSI},
        {"date": "2026-05-06", "data": SAMPLE_SUMMARY_2},
    ]
    with patch("routers.report.consensus_svc.get_history", return_value=CONSENSUS_SERIES), \
         patch("routers.report.query", return_value=snap_rows):
        resp = client.get("/api/report/LLY/history")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert data[0]["date"] == "2026-05-05"   # 오름차순
    assert data[1]["date"] == "2026-05-06"
    # 목표가·의견은 정본 시계열에서
    assert data[0]["target_mean"] == 980.0
    assert data[0]["target_high"] == 1100.0
    assert data[0]["target_low"] == 850.0
    assert data[0]["buy"] == 15 and data[0]["hold"] == 3 and data[0]["sell"] == 1
    assert data[1]["target_mean"] == 990.0
    # price/RSI는 snapshot에서 join
    assert data[0]["price"] == 890.0
    assert data[0]["rsi_daily"] == 45.2
    assert data[0]["rsi_weekly"] == 55.1
    assert data[0]["rsi_monthly"] == 62.3
    assert data[0]["has_snapshot"] is True


def test_get_history_unions_consensus_and_snapshot_dates():
    """정본 시계열에만 있는 날짜도 dense하게 포함(price/RSI는 null·has_snapshot=false),
    snapshot에만 있는 날짜는 동결 목표가로 폴백된다."""
    series = [{"date": "2026-05-07", "target_high": 1120.0, "target_mean": 1000.0, "target_low": 870.0, "buy": 17, "hold": 2, "sell": 1}]
    snap_rows = [{"date": "2026-05-05", "data": SAMPLE_SUMMARY_WITH_RSI}]
    with patch("routers.report.consensus_svc.get_history", return_value=series), \
         patch("routers.report.query", return_value=snap_rows):
        resp = client.get("/api/report/LLY/history")
    data = resp.json()
    assert [d["date"] for d in data] == ["2026-05-05", "2026-05-07"]
    c = next(d for d in data if d["date"] == "2026-05-07")
    assert c["target_mean"] == 1000.0 and c["has_snapshot"] is False and c["price"] is None
    s = next(d for d in data if d["date"] == "2026-05-05")
    assert s["target_mean"] == 980.0 and s["has_snapshot"] is True   # snapshot 동결값 폴백


def test_get_history_falls_back_to_snapshots_when_no_consensus():
    rows = [{"date": "2026-05-05", "data": SAMPLE_SUMMARY_WITH_RSI}]
    with patch("routers.report.consensus_svc.get_history", return_value=[]), \
         patch("routers.report.query", return_value=rows):
        resp = client.get("/api/report/LLY/history")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["target_mean"] == 980.0
    assert data[0]["rsi_monthly"] == 62.3


def test_get_history_handles_null_rsi():
    rows = [{"date": "2026-05-06", "data": SAMPLE_SUMMARY_2}]
    with patch("routers.report.consensus_svc.get_history", return_value=[]), \
         patch("routers.report.query", return_value=rows):
        resp = client.get("/api/report/LLY/history")
    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["rsi_monthly"] is None


def test_get_history_empty_when_no_data():
    with patch("routers.report.consensus_svc.get_history", return_value=[]), \
         patch("routers.report.query", return_value=[]):
        resp = client.get("/api/report/LLY/history")
    assert resp.status_code == 200
    assert resp.json() == []


def test_generate_all_runs_all_stocks():
    two_stocks = {
        "stocks": [
            {"ticker": "AAPL", "quantity": 1.0, "avg_cost": 150.0, "name": "Apple", "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""},
            {"ticker": "MSFT", "quantity": 1.0, "avg_cost": 300.0, "name": "Microsoft", "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""},
        ],
        "watchlist": [],
    }
    generated = []

    def _fake_generate(stock, target_date=None):
        generated.append(stock["ticker"])

    with patch("routers.report.storage.get_global_portfolio", return_value=two_stocks), \
         patch("routers.report.storage.get_schedule", return_value={}), \
         patch("routers.report.report_generator.generate_report", side_effect=_fake_generate), \
         patch("routers.report.cache_svc.invalidate"), \
         patch("routers.report._pipeline.run_daily"):
        resp = client.post("/api/report/generate")
    assert resp.status_code == 202
    assert set(generated) == {"AAPL", "MSFT"}


def test_generate_all_continues_on_one_failure():
    two_stocks = {
        "stocks": [
            {"ticker": "AAPL", "quantity": 1.0, "avg_cost": 150.0, "name": "Apple", "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""},
            {"ticker": "MSFT", "quantity": 1.0, "avg_cost": 300.0, "name": "Microsoft", "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""},
        ],
        "watchlist": [],
    }
    generated = []

    def _fake_generate(stock, target_date=None):
        if stock["ticker"] == "AAPL":
            raise RuntimeError("api down")
        generated.append(stock["ticker"])

    with patch("routers.report.storage.get_global_portfolio", return_value=two_stocks), \
         patch("routers.report.storage.get_schedule", return_value={}), \
         patch("routers.report.report_generator.generate_report", side_effect=_fake_generate), \
         patch("routers.report.cache_svc.invalidate"), \
         patch("routers.report._pipeline.run_daily"):
        resp = client.post("/api/report/generate")
    assert resp.status_code == 202
    assert "MSFT" in generated


# --- 403 tests: use a separate app without require_admin override ---

_nonadmin_app = FastAPI()
_nonadmin_app.include_router(router)
_nonadmin_app.dependency_overrides[get_current_user] = lambda: "test-user-id"
_nonadmin_app.dependency_overrides[get_current_user_or_api_key] = lambda: "test-user-id"
_nonadmin_client = TestClient(_nonadmin_app)


def test_generate_one_allowed_for_user():
    stock = {"ticker": "AAPL", "name": "Apple", "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""}
    with patch("routers.report.storage.get_all_stocks", return_value=[stock]), \
         patch("routers.report.report_generator.generate_report"), \
         patch("routers.report.cache_svc.invalidate"), \
         patch("routers.report._pipeline.run_daily"):
        resp = _nonadmin_client.post("/api/report/generate/AAPL")
    assert resp.status_code == 202


def test_generate_batch_blocked_for_non_admin():
    with patch("auth.auth_service.get_user_by_id", return_value={"role": "user"}):
        resp = _nonadmin_client.post("/api/report/generate?tickers=AAPL")
    assert resp.status_code == 403


def test_backfill_blocked_for_non_admin():
    with patch("auth.auth_service.get_user_by_id", return_value={"role": "user"}):
        resp = _nonadmin_client.post("/api/report/backfill")
    assert resp.status_code == 403


def test_put_backlog_blocked_for_non_admin():
    with patch("auth.auth_service.get_user_by_id", return_value={"role": "user"}):
        resp = _nonadmin_client.put("/api/report/AAPL/backlog", json=[])
    assert resp.status_code == 403


def test_put_backlog_allowed_for_admin():
    with patch("services.backlog.save_llm_backlog", return_value=None) as mock_save:
        resp = client.put("/api/report/AAPL/backlog", json=[{"period": "2026Q1"}])
    assert resp.status_code == 200
    mock_save.assert_called_once_with("AAPL", [{"period": "2026Q1"}])


# ── get_report: ETF 플래그(is_etf) 노출 ──────────────────────────────────────
# detail 응답의 summary.is_etf는 tickers.is_etf에서 읽어 주입한다(스냅샷 재생성 불필요).
# query 호출: routers.report.query = ① _read_snapshot ② tickers(enriched_at,is_etf).
# 목표가·의견 as-of(mart→consensus_history)는 consensus_svc.apply_asof → services.consensus.query로 분리됐다.

def test_get_report_surfaces_is_etf_true(tmp_path):
    ticker_dir = tmp_path / "SPY"
    ticker_dir.mkdir()
    (ticker_dir / "2026-05-05.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", side_effect=[[], [{"enriched_at": None, "is_etf": True}]]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/SPY/2026-05-05")
    assert resp.status_code == 200
    assert resp.json()["summary"]["is_etf"] is True


def test_get_report_is_etf_false_for_equity(tmp_path):
    ticker_dir = tmp_path / "LLY"
    ticker_dir.mkdir()
    (ticker_dir / "2026-05-05.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", side_effect=[[], [{"enriched_at": None, "is_etf": False}]]), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-05")
    assert resp.status_code == 200
    assert resp.json()["summary"]["is_etf"] is False


# ── 개인 종목명(user_stocks.custom_name): 정한 사람의 목록·상세에만 보인다 ────────

def _list_name(portfolio_patch, caller="test-user-id", path="/api/report/list", mart_rows=()):
    """목록을 한 번 부르고 LLY 요약의 name을 돌려준다. 스냅샷의 name은 공용 이름(일라이 릴리)이다."""
    date_rows = [{"ticker": "LLY", "date": "2026-05-05"}]
    summary_rows = [{"ticker": "LLY", "date": "2026-05-05", "data": SAMPLE_SUMMARY}]
    with patch.dict(app.dependency_overrides, {get_current_user_or_api_key: lambda: caller}), \
         patch("routers.report.query", side_effect=[date_rows, summary_rows]), \
         patch("services.consensus.query", return_value=list(mart_rows)), \
         patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "admin"}), \
         patch("routers.report.storage.expected_report_dates", return_value={}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()), \
         portfolio_patch:
        resp = client.get(path)
    assert resp.status_code == 200
    return resp.json()["stocks"]["LLY"]["summary"]["name"]


def _named_portfolio(custom_name):
    return {"stocks": [{**FULL_PORTFOLIO["stocks"][0], "name": custom_name or "일라이 릴리",
                        "custom_name": custom_name}], "watchlist": []}


@pytest.mark.parametrize("mart_rows", [
    [], [{"ticker": "LLY", "target_mean": 1000.0, "target_high": None, "target_low": None, "buy": 1, "hold": 0, "sell": 0}],
])
def test_list_reports_shows_my_custom_name(mart_rows):
    p = patch("routers.report.storage.get_full_portfolio", return_value=_named_portfolio("내 릴리"))
    assert _list_name(p, mart_rows=mart_rows) == "내 릴리"


def test_list_reports_keeps_shared_name_without_custom_name():
    p = patch("routers.report.storage.get_full_portfolio", return_value=_named_portfolio(None))
    assert _list_name(p) == "일라이 릴리"


def test_list_reports_all_scope_and_api_key_keep_shared_name():
    # 관리자 본인이 개인 이름을 정했어도 전체 목록은 공용 이름이다.
    with patch("routers.report.storage.get_all_stocks", return_value=_named_portfolio("내 릴리")["stocks"]):
        for caller, path in (("test-user-id", "/api/report/list?scope=all"), (_API_KEY_USER_ID, "/api/report/list")):
            p = patch("routers.report.storage.get_global_portfolio", return_value=FULL_PORTFOLIO)
            assert _list_name(p, caller=caller, path=path) == "일라이 릴리"


@pytest.mark.parametrize("caller,path,custom_name,expected", [
    ("test-user-id", "/api/report/list", "내 릴리", "내 릴리"),
    ("test-user-id", "/api/report/list", None, "일라이 릴리"),
    ("test-user-id", "/api/report/list?scope=all", "내 릴리", "일라이 릴리"),
    (_API_KEY_USER_ID, "/api/report/list", "내 릴리", "일라이 릴리"),
])
def test_list_reports_names_stock_without_snapshot(caller, path, custom_name, expected):
    # 어느 이름을 고르는지 보려고 저장 계층의 query만 바꾼다. 스냅샷 조회는 빈 결과다.
    row = {"ticker": "LLY", "type": "watchlist", "name": "일라이 릴리", "custom_name": custom_name}
    with patch.dict(app.dependency_overrides, {get_current_user_or_api_key: lambda: caller}), \
         patch("services.storage.portfolio.query", return_value=[row]), \
         patch("routers.report.query", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "admin"}), \
         patch("routers.report.storage.expected_report_dates", return_value={}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()):
        resp = client.get(path)
    assert resp.status_code == 200
    entry = resp.json()["stocks"]["LLY"]
    assert entry["name"] == expected
    assert entry["summary"] is None


def test_get_report_custom_name_is_per_user_and_does_not_touch_shared_cache():
    custom_names = {"user-a": "내 릴리"}
    calls = []

    def fake_query(sql, params=()):
        calls.append((sql, params))
        if "FROM snapshots" in sql:
            return [{"data": dict(SAMPLE_SUMMARY)}]
        name = next((custom_names[p] for p in params if p in custom_names), None)
        return [{"enriched_at": None, "is_etf": False, "analyst_target": False, "custom_name": name}]

    snapshots = OrderedDict()
    names, shared_names = [], []
    with patch("routers.report.query", side_effect=fake_query), \
         patch("services.consensus.query", return_value=[]), \
         patch("routers.report.cache_svc._snapshots", snapshots):
        for caller in ("user-a", "user-b", _API_KEY_USER_ID):
            with patch.dict(app.dependency_overrides, {get_current_user_or_api_key: lambda c=caller: c}):
                resp = client.get("/api/report/LLY/2026-05-05")
            assert resp.status_code == 200
            names.append(resp.json()["summary"]["name"])
            shared_names.append(resp.json()["summary"]["shared_name"])

    assert names == ["내 릴리", "일라이 릴리", "일라이 릴리"]
    assert shared_names == ["일라이 릴리"] * 3
    assert snapshots["LLY/2026-05-05"] == SAMPLE_SUMMARY
    # 스냅샷은 한 번만 읽고(이후 캐시), 사람마다 tickers 조회 한 번뿐이다.
    assert [("FROM snapshots" in sql) for sql, _ in calls] == [True, False, False, False]
    # API 키 표식은 uuid가 아니므로 SQL로 넘기지 않는다.
    assert _API_KEY_USER_ID not in calls[-1][1] and None in calls[-1][1]


# ── get_report: 목표가·의견수 정본 = daily_consensus_mart (as-of-date) ──────────
# summary.target_mean/high/low + buy/hold/sell은 base_date<=리포트날짜의 최신 mart행에서 온다.
# mart 없으면 consensus_history(date<=리포트날짜 최신) → snapshot 동결값으로 폴백. (ADR-0008)

def test_get_report_overrides_target_and_opinion_from_mart_as_of_date(tmp_path):
    ticker_dir = tmp_path / "LLY"
    ticker_dir.mkdir()
    (ticker_dir / "2026-05-05.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    mart_row = [{"target_mean": 1000.0, "target_high": 1200.0, "target_low": 900.0,
                 "buy": 20, "hold": 2, "sell": 0}]
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", side_effect=[[], [{"enriched_at": None, "is_etf": False}]]), \
         patch("services.consensus.query", return_value=mart_row), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-05")
    assert resp.status_code == 200
    s = resp.json()["summary"]
    assert s["target_mean"] == 1000.0      # snapshot 980 → mart 1000으로 덮어씀
    assert s["target_high"] == 1200.0
    assert s["target_low"] == 900.0
    assert s["buy"] == 20 and s["hold"] == 2 and s["sell"] == 0


def test_get_report_keeps_snapshot_target_when_mart_target_null(tmp_path):
    ticker_dir = tmp_path / "LLY"
    ticker_dir.mkdir()
    (ticker_dir / "2026-05-05.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    mart_row = [{"target_mean": None, "target_high": None, "target_low": None,
                 "buy": 5, "hold": 1, "sell": 0}]
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", side_effect=[[], [{"enriched_at": None, "is_etf": False}]]), \
         patch("services.consensus.query", return_value=mart_row), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-05")
    s = resp.json()["summary"]
    assert s["target_mean"] == 980.0       # mart 목표가 NULL → snapshot 동결값 보존
    assert s["buy"] == 5                    # 의견수는 mart로 덮어씀


def test_get_report_falls_back_to_consensus_history_when_no_mart(tmp_path):
    ticker_dir = tmp_path / "LLY"
    ticker_dir.mkdir()
    (ticker_dir / "2026-05-05.json").write_text(json.dumps(SAMPLE_SUMMARY), encoding="utf-8")
    cons_row = [{"target_high": 1050.0, "target_mean": 970.0, "target_low": 880.0,
                 "buy": 12, "hold": 4, "sell": 2}]
    with patch("routers.report.SNAPSHOTS_DIR", tmp_path), \
         patch("routers.report.REPORTS_DIR", tmp_path / "legacy"), \
         patch("routers.report.query", side_effect=[[], [{"enriched_at": None, "is_etf": False}]]), \
         patch("services.consensus.query", side_effect=[[], cons_row]), \
         patch("routers.report.cache_svc._snapshots", {}), \
         patch("routers.report.cache_svc._list_cache", {"data": None, "ts": 0.0}):
        resp = client.get("/api/report/LLY/2026-05-05")
    s = resp.json()["summary"]
    assert s["target_mean"] == 970.0
    assert s["buy"] == 12 and s["hold"] == 4 and s["sell"] == 2


# ── 라우트 순서 회귀: /report/{ticker}/backlog 가 catch-all /{date_str}에 가려지면 안 됨 ──
# 가려지면 "backlog"가 date_str로 매칭돼 snapshots를 date='backlog'로 조회하다 500.

def test_backlog_route_not_shadowed_by_date_str():
    sample = [{"quarter": "2025Q4", "amount": 1168007.29, "unit": "억원", "source": "llm"}]
    with patch("services.backlog.get_backlog", return_value=sample):
        resp = client.get("/api/report/012450/backlog")
    assert resp.status_code == 200
    assert resp.json() == sample


# ── 소유권 OR admin 게이트 (task#291, B50) ──────────────────────────────────
# 두 엔드포인트(refresh_analyst · backfill_consensus)가 공통 헬퍼
# report._require_owner_or_admin을 쓴다: find_ticker(storage.get_all_stocks(user_id),
# upper)가 없고 동시에 caller가 admin이 아니면 403.
# 각 엔드포인트마다 4케이스를 둔다 — 거부(비소유·caller=None) 2건 + 통과 2건(소유·admin).
# 통과 케이스는 query를 []로 목해 "게이트를 지나면 무엇이 나오는지"를 코드로 고정한다
# (refresh_analyst는 404, backfill_consensus는 400 — 둘 다 403이 아니라는 것이 판정축).
# 게이트가 없으면 거부 2건이 통과 코드를 내며 FAIL하고, 게이트가 무조건 403이면
# 통과 2건이 FAIL한다(양방향 이빨).

def test_refresh_analyst_blocked_for_non_owner():
    with patch("routers.report.storage.get_all_stocks", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "user"}), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/report/AAPL/refresh-analyst")
    assert resp.status_code == 403


def test_refresh_analyst_allowed_for_owner_when_no_snapshot():
    with patch("routers.report.storage.get_all_stocks", return_value=[{"ticker": "AAPL"}]), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/report/AAPL/refresh-analyst")
    assert resp.status_code == 404


def test_refresh_analyst_allowed_for_admin_non_owner():
    with patch("routers.report.storage.get_all_stocks", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "admin"}), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/report/AAPL/refresh-analyst")
    assert resp.status_code == 404


def test_refresh_analyst_blocked_when_caller_lookup_fails():
    # caller=None(사용자 조회 실패·계정 삭제)은 fail-closed로 403이어야 한다. 위 세
    # 테스트는 get_user_by_id가 늘 dict를 주는 경로만 커버하므로, 이 분기를 단언하지
    # 않으면 `if not caller or caller.get(...) != "admin"` → `if caller and ...`처럼
    # 동치로 보이는 리팩터가 caller=None에서 게이트를 우회시켜도 스위트가 초록으로
    # 남는다 (task#291 적대적 리뷰 L3).
    with patch("routers.report.storage.get_all_stocks", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value=None), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/report/AAPL/refresh-analyst")
    assert resp.status_code == 403


# backfill_consensus도 같은 헬퍼를 쓴다. 처음엔 require_admin으로 좁혔다가 되돌렸다 —
# ConsensusChart.jsx:54의 「백필」 버튼에 role 게이팅이 없어서, admin 전용으로 만들면
# 전 비admin 사용자가 자기 보유 종목에서도 403을 받는 기능 회귀였다 (task#291 fork).
# 통과 시 코드가 404가 아니라 400인 것이 refresh_analyst와의 유일한 차이다.

def test_backfill_consensus_blocked_for_non_owner():
    with patch("routers.report.storage.get_all_stocks", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "user"}), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/consensus/AAPL/backfill")
    assert resp.status_code == 403


def test_backfill_consensus_allowed_for_owner_when_no_snapshot():
    with patch("routers.report.storage.get_all_stocks", return_value=[{"ticker": "AAPL"}]), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/consensus/AAPL/backfill")
    assert resp.status_code == 400


def test_backfill_consensus_allowed_for_admin_non_owner():
    with patch("routers.report.storage.get_all_stocks", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value={"role": "admin"}), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/consensus/AAPL/backfill")
    assert resp.status_code == 400


def test_backfill_consensus_blocked_when_caller_lookup_fails():
    with patch("routers.report.storage.get_all_stocks", return_value=[]), \
         patch("routers.report._auth_svc.get_user_by_id", return_value=None), \
         patch("routers.report.query", return_value=[]):
        resp = client.post("/api/consensus/AAPL/backfill")
    assert resp.status_code == 403


# ── GET /report/{ticker}/moves — 움직인 날 ──────────────────────────────────

def test_moves_returns_200_and_is_not_shadowed_by_date_str():
    result = {"threshold_pct": 5.0, "moves": [{"date": "2026-05-05", "change_pct": 6.2, "news": [], "disclosures": []}]}
    with patch("routers.report.price_moves_svc.get_price_moves", return_value=result) as get_moves:
        resp = client.get("/api/report/LLY/moves")
    assert resp.status_code == 200
    assert resp.json() == result
    get_moves.assert_called_once_with("LLY")


def test_moves_sanitizes_non_finite_values():
    result = {"threshold_pct": 5.0, "moves": [{"date": "2026-05-05", "change_pct": float("nan"), "news": [], "disclosures": []}]}
    with patch("routers.report.price_moves_svc.get_price_moves", return_value=result):
        resp = client.get("/api/report/LLY/moves")
    assert resp.status_code == 200
    assert resp.json()["moves"][0]["change_pct"] is None


def test_moves_unknown_ticker_is_404():
    with patch("routers.report.price_moves_svc.get_price_moves", return_value=None):
        resp = client.get("/api/report/NOPE/moves")
    assert resp.status_code == 404


def test_moves_daily_bars_unavailable_is_502():
    from services.price_moves import DailyBarsUnavailable
    with patch("routers.report.price_moves_svc.get_price_moves", side_effect=DailyBarsUnavailable("일봉 없음: LLY")):
        resp = client.get("/api/report/LLY/moves")
    assert resp.status_code == 502
