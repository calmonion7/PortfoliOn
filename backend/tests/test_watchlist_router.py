from copy import deepcopy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch

from routers.watchlist import router
from auth import get_current_user

app = FastAPI()
app.include_router(router)
app.dependency_overrides[get_current_user] = lambda: "test-user-id"
client = TestClient(app)

SAMPLE_STOCKS = [
    {"ticker": "NFLX", "name": "Netflix", "competitors": [], "moat": "", "growth_plan": ""},
    {"ticker": "NVDA", "name": "Nvidia", "competitors": [], "moat": "", "growth_plan": ""},
]
SAMPLE_HOLDINGS = [{"ticker": "NFLX", "quantity": 10, "avg_cost": 85.59}]
SAMPLE_WATCHLIST = ["NVDA"]


def _shared(ticker, name, market="US", exchange=""):
    """storage.get_shared_stock이 돌려주는 공용 한 행."""
    return {"ticker": ticker, "name": name, "market": market, "exchange": exchange,
            "competitors": [], "moat": "", "growth_plan": "", "is_etf": False}


def test_get_watchlist_returns_items():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=SAMPLE_WATCHLIST), \
         patch("routers.watchlist.storage.get_stocks", return_value=SAMPLE_STOCKS):
        resp = client.get("/api/watchlist")
    assert resp.status_code == 200
    assert resp.json()[0]["ticker"] == "NVDA"
    assert resp.json()[0]["name"] == "Nvidia"


def test_add_watchlist_stock_saves_ticker_and_stock_data():
    with patch("routers.watchlist.storage.get_shared_stock", side_effect=[None, _shared("TSLA", "Tesla")]), \
         patch("routers.watchlist.storage.set_custom_name"), \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.market_svc.get_quote", return_value={}), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", return_value=[]), \
         patch("routers.watchlist.storage.save_stocks") as mock_save_stocks, \
         patch("routers.watchlist.storage.save_watchlist_tickers") as mock_save_watchlist, \
         patch("routers.watchlist.storage.get_schedule", return_value={}), \
         patch("routers.watchlist.market_svc.resolve_name", return_value="Tesla"), \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.watchlist._generate_with_consensus") as mock_generate, \
         patch("routers.watchlist.db_query", return_value=[]):
        resp = client.post("/api/watchlist", json={
            "ticker": "TSLA", "name": "Tesla",
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 201
    # 새 종목이면 리포트 만들기를 뒤에서 건다 — 진짜로 돌면 바깥 시세(야후)를 부른다
    assert mock_generate.call_args[0][0]["ticker"] == "TSLA"
    saved_tickers = mock_save_watchlist.call_args[0][1]
    assert "TSLA" in saved_tickers
    saved_stocks = mock_save_stocks.call_args[0][1]
    assert saved_stocks[0]["ticker"] == "TSLA"


def test_add_duplicate_in_holdings_returns_400():
    with patch("routers.watchlist.storage.get_shared_stock", return_value=_shared("NFLX", "Netflix")), \
         patch("routers.watchlist.storage.get_holdings", return_value=SAMPLE_HOLDINGS), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]):
        resp = client.post("/api/watchlist", json={
            "ticker": "NFLX", "name": "Netflix",
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 400
    assert resp.json()["detail"] == "이미 담은 종목입니다. (NFLX)"


def test_add_duplicate_in_watchlist_returns_400():
    with patch("routers.watchlist.storage.get_shared_stock", return_value=_shared("NVDA", "Nvidia")), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=SAMPLE_WATCHLIST):
        resp = client.post("/api/watchlist", json={
            "ticker": "NVDA", "name": "Nvidia",
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 400
    assert resp.json()["detail"] == "이미 담은 종목입니다. (NVDA)"


def test_update_watchlist_stock_preserves_structured_analysis():
    """관리자의 관심종목 수정도 name·competitors만 갱신하고 구조화 분석은 보존해야 한다."""
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.is_admin", return_value=True), \
         patch("routers.watchlist.storage.get_stocks", return_value=[
             {"ticker": "NVDA", "name": "Nvidia", "competitors": [], "market": "US", "exchange": "",
              "moat": {"summary": "GPU dominance", "factors": []}, "growth_plan": {"initiatives": []}}
         ]), \
         patch("routers.watchlist.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.watchlist.storage.set_custom_name") as mock_custom_name, \
         patch("routers.watchlist.storage.save_stocks") as mock_save_stocks, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"):
        resp = client.put("/api/watchlist/NVDA", json={
            "ticker": "NVDA", "name": "NVIDIA Corp", "competitors": ["AMD"]
        })
    assert resp.status_code == 200
    mock_update_meta.assert_called_once_with("NVDA", "NVIDIA Corp", ["AMD"])
    # 관리자는 공용 이름을 그대로 본다 — 내 이름은 비운다
    mock_custom_name.assert_called_once_with("test-user-id", "NVDA", "")
    mock_save_stocks.assert_not_called()


def test_update_watchlist_stock_by_user_saves_own_name_and_keeps_shared_info():
    """보통 사용자의 수정은 내 이름만 바꾸고, 응답의 공용 값은 저장된 값이다."""
    mine = [{"ticker": "NVDA", "name": "내 이름", "competitors": ["AMD"], "market": "KR", "exchange": "KQ"}]
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.storage.get_stocks", return_value=mine), \
         patch("routers.watchlist.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.watchlist.storage.set_custom_name") as mock_custom_name, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches") as mock_invalidate:
        resp = client.put("/api/watchlist/nvda", json={
            "ticker": "NVDA", "name": "내 이름", "competitors": ["ZZOTHER"], "market": "US", "exchange": "NYSE"
        })
    assert resp.status_code == 200
    mock_update_meta.assert_not_called()
    mock_custom_name.assert_called_once_with("test-user-id", "nvda", "내 이름")
    assert resp.json() == mine[0]
    mock_invalidate.assert_called_once_with("test-user-id")


@pytest.mark.parametrize("admin", [False, True])
def test_update_watchlist_stock_without_name_keeps_names(admin):
    """이름을 보내지 않은 수정은 이름을 그대로 두고, (관리자의) 경쟁사만 바꾼다."""
    mine = [{"ticker": "NVDA", "name": "내 이름", "competitors": ["AMD"], "market": "US", "exchange": ""}]
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.is_admin", return_value=admin), \
         patch("routers.watchlist.storage.get_stocks", return_value=mine), \
         patch("routers.watchlist.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.watchlist.storage.set_custom_name") as mock_custom_name, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"):
        resp = client.put("/api/watchlist/NVDA", json={"ticker": "NVDA", "competitors": ["AMD", "INTC"]})
    assert resp.status_code == 200
    if admin:
        mock_update_meta.assert_called_once_with("NVDA", "", ["AMD", "INTC"])
        mock_custom_name.assert_called_once_with("test-user-id", "NVDA", "")
    else:
        mock_update_meta.assert_not_called()
        mock_custom_name.assert_not_called()


def test_update_watchlist_stock_by_user_with_empty_name_clears_own_name():
    """이름을 비워 보내면 내 이름을 지운다 — 보내지 않은 것과 다르다."""
    mine = [{"ticker": "NVDA", "name": "Nvidia", "competitors": [], "market": "US", "exchange": ""}]
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.storage.get_stocks", return_value=mine), \
         patch("routers.watchlist.storage.set_custom_name") as mock_custom_name, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"):
        resp = client.put("/api/watchlist/NVDA", json={"ticker": "NVDA", "name": ""})
    assert resp.status_code == 200
    mock_custom_name.assert_called_once_with("test-user-id", "NVDA", "")


def test_add_watchlist_stock_without_name_shows_shared_name():
    """이름 없이 추가하면 내 이름을 정하지 않은 것이다 — 공용 이름이 보인다."""
    with patch("routers.watchlist.storage.get_shared_stock", return_value=_shared("TSLA", "Tesla")), \
         patch("routers.watchlist.storage.set_custom_name") as mock_custom_name, \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", side_effect=[[], [_shared("TSLA", "Tesla")]]), \
         patch("routers.watchlist.storage.save_stocks"), \
         patch("routers.watchlist.storage.save_watchlist_tickers"), \
         patch("routers.watchlist.storage.expected_report_date", return_value="2026-01-02"), \
         patch("routers.watchlist.market_svc.get_quote", return_value={}), \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.watchlist.db_query", return_value=[{"?column?": 1}]):
        resp = client.post("/api/watchlist", json={"ticker": "TSLA"})
    assert resp.status_code == 201
    assert resp.json()["name"] == "Tesla"
    mock_custom_name.assert_called_once_with("test-user-id", "TSLA", "")


def test_update_not_in_watchlist_returns_404():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.watchlist.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.watchlist.storage.set_custom_name") as mock_custom_name:
        resp = client.put("/api/watchlist/NVDA", json={"ticker": "NVDA", "name": "내 이름"})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "관심종목에 없는 종목입니다. (NVDA)"
    mock_update_meta.assert_not_called()
    mock_custom_name.assert_not_called()


def test_delete_watchlist_removes_from_watchlist_and_stocks():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.save_watchlist_tickers") as mock_save_watchlist, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"):
        resp = client.delete("/api/watchlist/NVDA")
    assert resp.status_code == 200
    assert mock_save_watchlist.call_args[0][1] == []


def test_delete_watchlist_keeps_stock_data_when_in_holdings():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NFLX"]), \
         patch("routers.watchlist.storage.get_holdings", return_value=SAMPLE_HOLDINGS), \
         patch("routers.watchlist.storage.save_watchlist_tickers"), \
         patch("routers.watchlist.storage.save_stocks") as mock_save_stocks, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"):
        resp = client.delete("/api/watchlist/NFLX")
    assert resp.status_code == 200
    mock_save_stocks.assert_not_called()


def test_delete_nonexistent_returns_404():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]):
        resp = client.delete("/api/watchlist/FAKE")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "관심종목에 없는 종목입니다. (FAKE)"


def test_promote_moves_ticker_to_holdings():
    # save_watchlist_tickers는 promote 경로에서 더 이상 호출되지 않는다 — save_holdings의
    # ON CONFLICT UPDATE가 기존 watchlist 행을 type='holding'으로 전환한다(pinned 보존, task#182).
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", return_value=[
             {"ticker": "NVDA", "name": "Nvidia", "competitors": ["AMD"], "moat": "GPU", "growth_plan": "AI"}
         ]), \
         patch("routers.watchlist.storage.save_watchlist_tickers") as mock_save_watchlist, \
         patch("routers.watchlist.storage.save_holdings") as mock_save_holdings, \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"):
        resp = client.post("/api/watchlist/NVDA/promote",
                           json={"quantity": 5, "avg_cost": 200.0})
    assert resp.status_code == 200
    mock_save_watchlist.assert_not_called()
    saved_holdings = mock_save_holdings.call_args[0][1]
    assert saved_holdings[0]["ticker"] == "NVDA"
    assert saved_holdings[0]["quantity"] == 5
    assert saved_holdings[0]["avg_cost"] == 200.0
    assert resp.json()["moat"] == "GPU"


def test_promote_nonexistent_returns_404():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]):
        resp = client.post("/api/watchlist/FAKE/promote",
                           json={"quantity": 1, "avg_cost": 100.0})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "관심종목에 없는 종목입니다. (FAKE)"


def test_promote_already_in_holdings_returns_400():
    with patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.storage.get_holdings", return_value=[
             {"ticker": "NVDA", "quantity": 1, "avg_cost": 100.0}
         ]):
        resp = client.post("/api/watchlist/NVDA/promote",
                           json={"quantity": 5, "avg_cost": 200.0})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "이미 보유한 종목입니다. (NVDA)"


def test_promote_invalidates_dashboard_cache():
    with patch("routers.watchlist.cache_svc") as mock_cache, \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=["NVDA"]), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", return_value=[
             {"ticker": "NVDA", "name": "Nvidia", "market": "US", "exchange": ""}
         ]), \
         patch("routers.watchlist.storage.save_watchlist_tickers"), \
         patch("routers.watchlist.storage.save_holdings"):
        resp = client.post("/api/watchlist/NVDA/promote", json={"quantity": 10, "avg_cost": 500.0})
    assert resp.status_code == 200
    mock_cache.invalidate_portfolio_caches.assert_called_once()


def test_add_watchlist_stock_triggers_report_when_no_snapshot():
    with patch("routers.watchlist.storage.get_shared_stock", side_effect=[None, _shared("TSLA", "Tesla")]), \
         patch("routers.watchlist.storage.set_custom_name"), \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.market_svc.get_quote", return_value={}), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", return_value=[]), \
         patch("routers.watchlist.storage.save_stocks"), \
         patch("routers.watchlist.storage.save_watchlist_tickers"), \
         patch("routers.watchlist.storage.get_schedule", return_value={}), \
         patch("routers.watchlist.market_svc.resolve_name", return_value="Tesla"), \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.watchlist.db_query", return_value=[]) as mock_query, \
         patch("routers.watchlist.report_generator.generate_report") as mock_gen:
        resp = client.post("/api/watchlist", json={
            "ticker": "TSLA", "name": "Tesla",
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 201
    assert mock_query.call_count >= 1
    call_args = mock_query.call_args
    assert "snapshots" in call_args[0][0]
    assert "TSLA" in call_args[0][1]
    mock_gen.assert_called_once()


def test_add_watchlist_stock_skips_report_when_snapshot_exists():
    with patch("routers.watchlist.storage.get_shared_stock", side_effect=[None, _shared("TSLA", "Tesla")]), \
         patch("routers.watchlist.storage.set_custom_name"), \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.market_svc.get_quote", return_value={}), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", return_value=[]), \
         patch("routers.watchlist.storage.save_stocks"), \
         patch("routers.watchlist.storage.save_watchlist_tickers"), \
         patch("routers.watchlist.storage.get_schedule", return_value={}), \
         patch("routers.watchlist.market_svc.resolve_name", return_value="Tesla"), \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.watchlist.db_query", return_value=[{"ticker": "TSLA", "date": "2026-05-01"}]), \
         patch("routers.watchlist.report_generator.generate_report") as mock_gen:
        resp = client.post("/api/watchlist", json={
            "ticker": "TSLA", "name": "Tesla",
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 201
    mock_gen.assert_not_called()


def test_generate_with_consensus_backfills_via_pipeline():
    """관심 종목 추가 후 자동 리포트가 정본 _pipeline.backfill(→ mart)로 백필한다 (ADR-0008)."""
    from routers import watchlist
    stock = {"ticker": "AAPL", "market": "US"}
    with patch("routers.watchlist.report_generator.generate_report"), \
         patch("routers.watchlist.cache_svc.invalidate"), \
         patch("routers.watchlist._pipeline.backfill", return_value=3) as mock_bf:
        watchlist._generate_with_consensus(dict(stock))
    mock_bf.assert_called_once_with([stock], days=180)
