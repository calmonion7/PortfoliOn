import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch

from routers.portfolio import router
from auth import get_current_user

app = FastAPI()
app.include_router(router)
app.dependency_overrides[get_current_user] = lambda: "test-user-id"
client = TestClient(app)

SAMPLE_STOCKS = [
    {"ticker": "NFLX", "name": "Netflix", "competitors": ["DIS"], "moat": "Content", "growth_plan": "Gaming"}
]
SAMPLE_HOLDINGS = [
    {"ticker": "NFLX", "quantity": 10, "avg_cost": 85.59}
]
SAMPLE_FULL = {
    "stocks": [{"ticker": "NFLX", "name": "Netflix", "quantity": 10, "avg_cost": 85.59,
                "competitors": ["DIS"], "moat": "Content", "growth_plan": "Gaming"}],
    "watchlist": []
}


def _shared(ticker, name, market="US", exchange=""):
    """storage.get_shared_stock이 돌려주는 공용 한 행."""
    return {"ticker": ticker, "name": name, "market": market, "exchange": exchange,
            "competitors": [], "moat": "", "growth_plan": "", "is_etf": False}


def test_get_portfolio_returns_full_portfolio():
    with patch("routers.portfolio.storage.get_full_portfolio", return_value=SAMPLE_FULL):
        resp = client.get("/api/portfolio")
    assert resp.status_code == 200
    assert resp.json()["stocks"][0]["ticker"] == "NFLX"


def test_add_stock_saves_to_holdings_and_stocks():
    with patch("routers.portfolio.storage.get_shared_stock", side_effect=[None, _shared("NVDA", "Nvidia")]), \
         patch("routers.portfolio.storage.set_custom_name"), \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.market_svc.get_quote", return_value={}), \
         patch("routers.portfolio.storage.get_holdings", return_value=[]), \
         patch("routers.portfolio.storage.get_stocks", return_value=[]), \
         patch("routers.portfolio.storage.save_stocks") as mock_save_stocks, \
         patch("routers.portfolio.storage.save_holdings") as mock_save_holdings, \
         patch("routers.portfolio.storage.get_schedule", return_value={}), \
         patch("routers.portfolio.market_svc.resolve_name", return_value="Nvidia"), \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.portfolio._generate_with_consensus") as mock_generate, \
         patch("routers.portfolio.db_query", return_value=[]):
        resp = client.post("/api/portfolio", json={
            "ticker": "NVDA", "name": "Nvidia", "quantity": 5, "avg_cost": 200.0,
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 201
    # 새 종목이면 리포트 만들기를 뒤에서 건다 — 진짜로 돌면 바깥 시세(야후)를 부른다
    assert mock_generate.call_args[0][0]["ticker"] == "NVDA"
    saved_holdings = mock_save_holdings.call_args[0][1]
    assert saved_holdings[0]["ticker"] == "NVDA"
    assert saved_holdings[0]["quantity"] == 5
    saved_stocks = mock_save_stocks.call_args[0][1]
    assert saved_stocks[0]["ticker"] == "NVDA"


def test_add_duplicate_ticker_returns_400():
    with patch("routers.portfolio.storage.get_shared_stock", return_value=_shared("NFLX", "Netflix")), \
         patch("routers.portfolio.storage.get_holdings", return_value=SAMPLE_HOLDINGS):
        resp = client.post("/api/portfolio", json={
            "ticker": "NFLX", "name": "Netflix", "quantity": 5, "avg_cost": 90.0,
            "competitors": [], "moat": "", "growth_plan": ""
        })
    assert resp.status_code == 400
    assert resp.json()["detail"] == "이미 담은 종목입니다. (NFLX)"


def test_update_stock_updates_holdings_and_preserves_structured_analysis():
    """관리자의 수정은 수량/평단을 갱신하고 name·competitors만 마스터에 반영하되,
    구조화된 moat/growth_plan 등은 덮어쓰지 않고 보존해야 한다."""
    structured = [{
        "ticker": "NFLX", "name": "Netflix", "competitors": ["DIS"],
        "moat": {"summary": "Content moat", "factors": []},
        "growth_plan": {"initiatives": []},
    }]
    with patch("routers.portfolio.storage.get_holdings", return_value=list(SAMPLE_HOLDINGS)), \
         patch("routers.portfolio.is_admin", return_value=True), \
         patch("routers.portfolio.storage.get_stocks", return_value=structured), \
         patch("routers.portfolio.storage.save_holdings") as mock_save_holdings, \
         patch("routers.portfolio.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.portfolio.storage.set_custom_name") as mock_custom_name, \
         patch("routers.portfolio.storage.save_stocks") as mock_save_stocks, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"):
        resp = client.put("/api/portfolio/NFLX", json={
            "ticker": "NFLX", "name": "Netflix Inc", "quantity": 20, "avg_cost": 90.0,
            "competitors": ["DIS", "WBD"]
        })
    assert resp.status_code == 200
    # 보유 수량 갱신
    assert mock_save_holdings.call_args[0][1][0]["quantity"] == 20
    # 편집 가능 필드만 갱신 (ticker, name, competitors)
    mock_update_meta.assert_called_once_with("NFLX", "Netflix Inc", ["DIS", "WBD"])
    # 관리자는 공용 이름을 그대로 본다 — 내 이름은 비운다
    mock_custom_name.assert_called_once_with("test-user-id", "NFLX", "")
    # 구조화 분석을 덮어쓰는 save_stocks 경로는 호출되지 않아야 함
    mock_save_stocks.assert_not_called()


def test_update_stock_by_user_saves_own_values_and_keeps_shared_info():
    """보통 사용자의 수정은 내 이름과 수량·평단·목표가·손절가만 바꾸고, 응답의 공용 값은 저장된 값이다."""
    holding = {**SAMPLE_HOLDINGS[0], "market": "KR", "exchange": "KQ"}
    mine = [{"ticker": "NFLX", "name": "내 이름", "competitors": ["DIS"], "market": "KR", "exchange": "KQ"}]
    with patch("routers.portfolio.storage.get_holdings", return_value=[holding]), \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.storage.get_stocks", return_value=mine), \
         patch("routers.portfolio.storage.save_holdings") as mock_save_holdings, \
         patch("routers.portfolio.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.portfolio.storage.set_custom_name") as mock_custom_name, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches") as mock_invalidate:
        resp = client.put("/api/portfolio/nflx", json={
            "ticker": "NFLX", "name": "내 이름", "quantity": 20, "avg_cost": 90.0,
            "target_price": 120.0, "stop_price": 70.0,
            "competitors": ["ZZOTHER"], "market": "US", "exchange": "NYSE"
        })
    assert resp.status_code == 200
    mock_update_meta.assert_not_called()
    mock_custom_name.assert_called_once_with("test-user-id", "nflx", "내 이름")
    saved = {"ticker": "NFLX", "quantity": 20, "avg_cost": 90.0, "target_price": 120.0, "stop_price": 70.0,
             "market": "KR", "exchange": "KQ"}
    mock_save_holdings.assert_called_once_with("test-user-id", [saved])
    assert resp.json() == {**saved, "name": "내 이름", "competitors": ["DIS"]}
    mock_invalidate.assert_called_once_with("test-user-id")


@pytest.mark.parametrize("admin", [False, True])
def test_update_stock_without_name_keeps_names(admin):
    """이름을 보내지 않은 수정은 이름을 그대로 두고, 수량·평단과 (관리자의) 경쟁사만 바꾼다."""
    mine = [{"ticker": "NFLX", "name": "내 이름", "competitors": ["DIS"], "market": "US", "exchange": ""}]
    with patch("routers.portfolio.storage.get_holdings", return_value=[dict(SAMPLE_HOLDINGS[0])]), \
         patch("routers.portfolio.is_admin", return_value=admin), \
         patch("routers.portfolio.storage.get_stocks", return_value=mine), \
         patch("routers.portfolio.storage.save_holdings") as mock_save_holdings, \
         patch("routers.portfolio.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.portfolio.storage.set_custom_name") as mock_custom_name, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"):
        resp = client.put("/api/portfolio/NFLX", json={
            "ticker": "NFLX", "quantity": 20, "avg_cost": 90.0, "competitors": ["DIS", "WBD"]
        })
    assert resp.status_code == 200
    saved = mock_save_holdings.call_args[0][1][0]
    assert (saved["quantity"], saved["avg_cost"]) == (20, 90.0)
    if admin:
        mock_update_meta.assert_called_once_with("NFLX", "", ["DIS", "WBD"])
        mock_custom_name.assert_called_once_with("test-user-id", "NFLX", "")
    else:
        mock_update_meta.assert_not_called()
        mock_custom_name.assert_not_called()


def test_update_stock_by_user_with_empty_name_clears_own_name():
    """이름을 비워 보내면 내 이름을 지운다 — 보내지 않은 것과 다르다."""
    with patch("routers.portfolio.storage.get_holdings", return_value=[dict(SAMPLE_HOLDINGS[0])]), \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.storage.get_stocks", return_value=SAMPLE_STOCKS), \
         patch("routers.portfolio.storage.save_holdings"), \
         patch("routers.portfolio.storage.set_custom_name") as mock_custom_name, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"):
        resp = client.put("/api/portfolio/NFLX", json={"ticker": "NFLX", "name": "", "quantity": 20, "avg_cost": 90.0})
    assert resp.status_code == 200
    mock_custom_name.assert_called_once_with("test-user-id", "NFLX", "")


def test_add_stock_without_name_shows_shared_name():
    """이름 없이 추가하면 내 이름을 정하지 않은 것이다 — 공용 이름이 보인다."""
    with patch("routers.portfolio.storage.get_shared_stock", return_value=_shared("NVDA", "Nvidia")), \
         patch("routers.portfolio.storage.set_custom_name") as mock_custom_name, \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.storage.get_holdings", return_value=[]), \
         patch("routers.portfolio.storage.get_stocks", side_effect=[[], [_shared("NVDA", "Nvidia")]]), \
         patch("routers.portfolio.storage.save_stocks"), \
         patch("routers.portfolio.storage.save_holdings"), \
         patch("routers.portfolio.storage.expected_report_date", return_value="2026-01-02"), \
         patch("routers.portfolio.market_svc.get_quote", return_value={}), \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.portfolio.db_query", return_value=[{"?column?": 1}]):
        resp = client.post("/api/portfolio", json={"ticker": "NVDA", "quantity": 5, "avg_cost": 200.0})
    assert resp.status_code == 201
    assert resp.json()["name"] == "Nvidia"
    mock_custom_name.assert_called_once_with("test-user-id", "NVDA", "")


def test_update_stock_not_in_holdings_returns_404():
    with patch("routers.portfolio.storage.get_holdings", return_value=[]), \
         patch("routers.portfolio.storage.save_holdings") as mock_save_holdings, \
         patch("routers.portfolio.storage.update_ticker_meta") as mock_update_meta, \
         patch("routers.portfolio.storage.set_custom_name") as mock_custom_name:
        resp = client.put("/api/portfolio/NFLX", json={
            "ticker": "NFLX", "name": "내 이름", "quantity": 20, "avg_cost": 90.0
        })
    assert resp.status_code == 404
    assert resp.json()["detail"] == "보유종목에 없는 종목입니다. (NFLX)"
    for m in (mock_save_holdings, mock_update_meta, mock_custom_name):
        m.assert_not_called()


def test_delete_stock_removes_from_holdings_and_adds_to_watchlist():
    with patch("routers.portfolio.storage.get_holdings", return_value=list(SAMPLE_HOLDINGS)), \
         patch("routers.portfolio.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.portfolio.storage.save_holdings") as mock_save_holdings, \
         patch("routers.portfolio.storage.save_watchlist_tickers") as mock_save_watchlist, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"):
        resp = client.delete("/api/portfolio/NFLX")
    assert resp.status_code == 200
    assert mock_save_holdings.call_args[0][1] == []
    assert "NFLX" in mock_save_watchlist.call_args[0][1]


def test_delete_stock_keeps_stock_data_when_in_watchlist():
    with patch("routers.portfolio.storage.get_holdings", return_value=list(SAMPLE_HOLDINGS)), \
         patch("routers.portfolio.storage.get_watchlist_tickers", return_value=["NFLX"]), \
         patch("routers.portfolio.storage.save_holdings"), \
         patch("routers.portfolio.storage.save_stocks") as mock_save_stocks, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"):
        resp = client.delete("/api/portfolio/NFLX")
    assert resp.status_code == 200
    mock_save_stocks.assert_not_called()


def test_delete_nonexistent_ticker_returns_404():
    with patch("routers.portfolio.storage.get_holdings", return_value=[]):
        resp = client.delete("/api/portfolio/FAKE")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "보유종목에 없는 종목입니다. (FAKE)"


def test_add_stock_triggers_report_when_no_snapshot():
    with patch("routers.portfolio.storage.get_shared_stock", side_effect=[None, _shared("TSLA", "Tesla")]), \
         patch("routers.portfolio.storage.set_custom_name"), \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.market_svc.get_quote", return_value={}), \
         patch("routers.portfolio.storage.get_holdings", return_value=[]), \
         patch("routers.portfolio.storage.get_stocks", return_value=[]), \
         patch("routers.portfolio.storage.save_stocks"), \
         patch("routers.portfolio.storage.save_holdings"), \
         patch("routers.portfolio.storage.get_schedule", return_value={}), \
         patch("routers.portfolio.market_svc.resolve_name", return_value="Nvidia"), \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.portfolio.db_query", return_value=[]) as mock_query, \
         patch("routers.portfolio.report_generator.generate_report") as mock_gen:
        resp = client.post("/api/portfolio", json={
            "ticker": "TSLA", "name": "Tesla", "quantity": 5,
            "avg_cost": 200.0, "market": "US", "exchange": ""
        })
    assert resp.status_code == 201
    assert mock_query.call_count >= 1
    call_args = mock_query.call_args
    assert "snapshots" in call_args[0][0]
    assert "TSLA" in call_args[0][1]
    mock_gen.assert_called_once()


def test_add_stock_skips_report_when_snapshot_exists():
    with patch("routers.portfolio.storage.get_shared_stock", side_effect=[None, _shared("TSLA", "Tesla")]), \
         patch("routers.portfolio.storage.set_custom_name"), \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.market_svc.get_quote", return_value={}), \
         patch("routers.portfolio.storage.get_holdings", return_value=[]), \
         patch("routers.portfolio.storage.get_stocks", return_value=[]), \
         patch("routers.portfolio.storage.save_stocks"), \
         patch("routers.portfolio.storage.save_holdings"), \
         patch("routers.portfolio.storage.get_schedule", return_value={}), \
         patch("routers.portfolio.market_svc.resolve_name", return_value="Nvidia"), \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.portfolio.db_query", return_value=[{"ticker": "TSLA", "date": "2026-05-01"}]), \
         patch("routers.portfolio.report_generator.generate_report") as mock_gen:
        resp = client.post("/api/portfolio", json={
            "ticker": "TSLA", "name": "Tesla", "quantity": 5,
            "avg_cost": 200.0, "market": "US", "exchange": ""
        })
    assert resp.status_code == 201
    mock_gen.assert_not_called()


def test_get_rebalance_computes_drift_from_holdings_and_quotes():
    holdings = [
        {"ticker": "AAPL", "market": "US", "quantity": 10, "target_weight": 100.0, "exchange": ""},
    ]
    with patch("routers.portfolio.storage.get_holdings", return_value=holdings), \
         patch("routers.portfolio.market_svc.get_quotes_batch", return_value={"AAPL": {"price": 150.0}}), \
         patch("routers.portfolio._usdkrw_rate", return_value=1300.0), \
         patch("routers.portfolio.cache_svc.get_rebalance", side_effect=lambda user_id, loader: loader()):
        resp = client.get("/api/portfolio/rebalance")
    assert resp.status_code == 200
    body = resp.json()
    assert body["holdings"][0]["ticker"] == "AAPL"
    assert body["holdings"][0]["current_weight"] == pytest.approx(100.0)
    assert body["holdings"][0]["target_weight"] == pytest.approx(100.0)


def test_get_rebalance_caches_within_ttl_avoids_repeat_quote_fetch():
    """S3: TTL 내 재요청은 라이브 시세를 재조회하지 않는다."""
    from services import cache as cache_svc
    holdings = [{"ticker": "AAPL", "market": "US", "quantity": 10, "target_weight": 100.0, "exchange": ""}]
    cache_svc.invalidate_rebalance("test-user-id")
    with patch("routers.portfolio.storage.get_holdings", return_value=holdings), \
         patch("routers.portfolio.market_svc.get_quotes_batch", return_value={"AAPL": {"price": 150.0}}) as mock_quotes, \
         patch("routers.portfolio._usdkrw_rate", return_value=1300.0):
        client.get("/api/portfolio/rebalance")
        client.get("/api/portfolio/rebalance")
    assert mock_quotes.call_count == 1


def test_get_exposure_caches_within_ttl_avoids_repeat_quote_fetch():
    """S3: TTL 내 재요청은 라이브 시세를 재조회하지 않는다."""
    from services import cache as cache_svc
    holdings = [{"ticker": "AAPL", "market": "US", "quantity": 10, "exchange": ""}]
    cache_svc.invalidate_exposure("test-user-id")
    with patch("routers.portfolio.storage.get_holdings", return_value=holdings), \
         patch("routers.portfolio.market_svc.get_quotes_batch", return_value={"AAPL": {"price": 150.0}}) as mock_quotes, \
         patch("routers.portfolio.db_query", return_value=[]), \
         patch("routers.portfolio.kr_sector_service.map_holdings_to_sectors", return_value={}), \
         patch("routers.portfolio._usdkrw_rate", return_value=1300.0):
        client.get("/api/portfolio/exposure")
        client.get("/api/portfolio/exposure")
    assert mock_quotes.call_count == 1


def test_put_rebalance_targets_saves_only_held_tickers():
    holdings = [{"ticker": "AAPL", "market": "US", "quantity": 10}]
    with patch("routers.portfolio.storage.get_holdings", return_value=holdings), \
         patch("routers.portfolio.storage.set_target_weights") as mock_set, \
         patch("routers.portfolio.cache_svc.invalidate_rebalance") as mock_inv:
        resp = client.put("/api/portfolio/rebalance/targets", json={"AAPL": 60, "NOTHELD": 40})
    assert resp.status_code == 200
    assert resp.json() == {"updated": 1, "targets": {"AAPL": 60}}
    mock_set.assert_called_once_with("test-user-id", {"AAPL": 60})
    mock_inv.assert_called_once_with("test-user-id")  # 타겟 변경 시 캐시된 rebalance가 stale로 남지 않도록


def test_set_pin_updates_and_invalidates_cache():
    with patch("routers.portfolio.storage.set_pinned", return_value=True) as mock_set, \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches") as mock_inv:
        resp = client.patch("/api/portfolio/AAPL/pin", json={"pinned": True})
    assert resp.status_code == 200
    assert resp.json() == {"ticker": "AAPL", "pinned": True}
    mock_set.assert_called_once_with("test-user-id", "AAPL", True)
    mock_inv.assert_called_once_with("test-user-id")


def test_set_pin_returns_404_when_not_owned():
    with patch("routers.portfolio.storage.set_pinned", return_value=False):
        resp = client.patch("/api/portfolio/FAKE/pin", json={"pinned": True})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "목록에 없는 종목입니다. (FAKE)"


def test_generate_with_consensus_backfills_via_pipeline():
    """종목 추가 후 자동 리포트가 정본 _pipeline.backfill(→ mart)로 백필한다 (ADR-0008)."""
    from routers import portfolio
    stock = {"ticker": "AAPL", "market": "US"}
    with patch("routers.portfolio.report_generator.generate_report"), \
         patch("routers.portfolio.cache_svc.invalidate"), \
         patch("routers.portfolio._pipeline.backfill", return_value=3) as mock_bf:
        portfolio._generate_with_consensus(dict(stock))
    mock_bf.assert_called_once_with([stock], days=180)


def test_get_dividends_computes_expected_with_decimal_quantity():
    """보유 수량이 DB NUMERIC→Decimal이어도 예상수령액(float amt×qty)이 TypeError 없이 계산.

    수정 전(qty float 미정규화)이면 float*Decimal TypeError→500이던 경로 (CLAUDE.md 배당 Decimal 가토)."""
    from decimal import Decimal
    full = {
        "stocks": [{"ticker": "005930", "name": "삼성전자", "quantity": Decimal("100"), "market": "KR"}],
        "watchlist": [{"ticker": "AAPL", "name": "Apple", "market": "US"}],
    }
    sched = [
        {"ticker": "005930", "ex_date": "2026-09-26", "pay_date": None,
         "amount_per_share": 372.0, "currency": "KRW", "status": "projected", "source": "yfinance"},
        {"ticker": "AAPL", "ex_date": "2026-08-20", "pay_date": "2026-08-25",
         "amount_per_share": 0.27, "currency": "USD", "status": "confirmed", "source": "yfinance"},
    ]
    with patch("routers.portfolio.storage.get_full_portfolio", return_value=full), \
         patch("routers.portfolio.dividends_svc.get_schedule_batch", return_value=sched), \
         patch("routers.portfolio._usdkrw_rate", return_value=1385.0):
        resp = client.get("/api/portfolio/dividends")
    assert resp.status_code == 200
    body = resp.json()
    items = {i["ticker"]: i for i in body["items"]}
    # 보유(KR): expected = 372 × 100 = 37200 (float, TypeError 없음)
    assert items["005930"]["expected_amount"] == 37200.0
    assert items["005930"]["stock_type"] == "holding"
    # 관심(US): 수량 없음 → expected null
    assert items["AAPL"]["expected_amount"] is None
    assert items["AAPL"]["stock_type"] == "watchlist"
    assert items["AAPL"]["pay_date"] == "2026-08-25"
    # 요약: 보유 KRW 합계 = 37200 (US 관심은 수량 없어 제외)
    assert body["summary"]["total_expected_12m_krw"] == 37200.0


def test_get_dividends_total_excludes_beyond_365_days():
    """[#158 버그] '12개월' 합계는 today+365일 이내 이벤트만 — horizon(+385일) 누수로 5회 합산 금지."""
    from datetime import date
    full = {"stocks": [{"ticker": "005930", "name": "삼성전자", "quantity": 100, "market": "KR"}],
            "watchlist": []}
    # 분기배당 5회 — 5번째(2027-07-14)는 cutoff(2027-07-08) 초과 → 합계 제외
    sched = [{"ticker": "005930", "ex_date": d, "pay_date": None, "amount_per_share": 372.0,
              "currency": "KRW", "status": "projected", "source": "yfinance"}
             for d in ["2026-07-15", "2026-10-14", "2027-01-13", "2027-04-14", "2027-07-14"]]
    with patch("routers.portfolio.storage.get_full_portfolio", return_value=full), \
         patch("routers.portfolio.dividends_svc.get_schedule_batch", return_value=sched), \
         patch("routers.portfolio.dividends_svc._today_kst", return_value=date(2026, 7, 8)), \
         patch("routers.portfolio._usdkrw_rate", return_value=1385.0):
        resp = client.get("/api/portfolio/dividends")
    assert resp.status_code == 200
    body = resp.json()
    # 리스트는 5개 전부(horizon 유지), 합계는 4회분(372×100×4)만
    assert len(body["items"]) == 5
    assert body["summary"]["total_expected_12m_krw"] == 372.0 * 100 * 4


def test_get_dividends_counts_us_holding_without_fx():
    """[#158 버그 #5] FX 결측 시 US 보유가 holdings_with_dividend 카운트에 포함(합계엔 여전히 제외)."""
    from datetime import date
    full = {"stocks": [{"ticker": "AAPL", "name": "Apple", "quantity": 10, "market": "US"}],
            "watchlist": []}
    sched = [{"ticker": "AAPL", "ex_date": "2026-08-20", "pay_date": "2026-08-25", "amount_per_share": 0.27,
              "currency": "USD", "status": "confirmed", "source": "yfinance"}]
    with patch("routers.portfolio.storage.get_full_portfolio", return_value=full), \
         patch("routers.portfolio.dividends_svc.get_schedule_batch", return_value=sched), \
         patch("routers.portfolio.dividends_svc._today_kst", return_value=date(2026, 7, 8)), \
         patch("routers.portfolio._usdkrw_rate", return_value=None):  # FX 배치 전
        resp = client.get("/api/portfolio/dividends")
    assert resp.status_code == 200
    body = resp.json()
    # US 보유 예상배당 있음 → 카운트 포함(1), 하지만 FX 없어 KRW 합계엔 제외(0)
    assert body["summary"]["holdings_with_dividend"] == 1
    assert body["summary"]["total_expected_12m_krw"] == 0
    assert body["summary"]["holdings_with_dividend"] == 1
