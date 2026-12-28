from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from routers.stocks import router
from auth import get_current_user, get_current_user_or_api_key, require_admin_or_api_key


app = FastAPI()
app.include_router(router)
app.dependency_overrides[get_current_user] = lambda: "test-user-id"
app.dependency_overrides[get_current_user_or_api_key] = lambda: "test-user-id"
# enrich/batch는 require_admin_or_api_key로 게이트(task#108) — 인가된 호출자로 오버라이드.
app.dependency_overrides[require_admin_or_api_key] = lambda: "test-user-id"
client = TestClient(app)

SAMPLE_PORTFOLIO = {
    "stocks": [
        {"ticker": "LLY", "name": "일라이 릴리", "quantity": 3.0, "avg_cost": 886.6,
         "competitors": ["NVO"], "moat": "", "growth_plan": "", "recent_disclosures": ""}
    ],
    "watchlist": [
        {"ticker": "AVAV", "name": "에어로바이런먼트", "competitors": [], "moat": "", "growth_plan": "", "recent_disclosures": ""}
    ],
}


def test_get_stocks_returns_flat_list_with_type():
    with patch("routers.stocks.storage.get_full_portfolio", return_value=SAMPLE_PORTFOLIO):
        resp = client.get("/api/stocks")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    holding = next(s for s in data if s["ticker"] == "LLY")
    watchlist = next(s for s in data if s["ticker"] == "AVAV")
    assert holding["type"] == "holding"
    assert watchlist["type"] == "watchlist"
    assert holding["name"] == "일라이 릴리"


def test_get_stocks_shows_shared_names():
    """storage를 통째로 mock하지 않는다 — 개인 이름이 있는 행에서 어떤 이름을 고르는지가 볼 것이다."""
    rows = [
        {"ticker": "ZZHOLD", "type": "holding", "quantity": 1, "avg_cost": 1.0, "name": "공용 보유", "custom_name": "내 보유"},
        {"ticker": "ZZWATCH", "type": "watchlist", "quantity": None, "avg_cost": None, "name": "공용 관심", "custom_name": "내 관심"},
    ]
    with patch("services.storage.portfolio.query", return_value=rows), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks")
    assert resp.status_code == 200
    assert {s["ticker"]: s["name"] for s in resp.json()} == {"ZZHOLD": "공용 보유", "ZZWATCH": "공용 관심"}


def test_enrich_single_stock_returns_updated_fields():
    with patch("routers.stocks.storage.enrich_stock", return_value=True):
        resp = client.put("/api/stocks/LLY/enrich", json={
            "moat": "특허 포트폴리오",
            "growth_plan": "GLP 확장",
        })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticker"] == "LLY"
    assert set(body["updated"]) == {"moat", "growth_plan"}


def test_enrich_single_stock_returns_404_when_not_found():
    with patch("routers.stocks.storage.enrich_stock", return_value=False):
        resp = client.put("/api/stocks/FAKE/enrich", json={"moat": "x"})
    assert resp.status_code == 404


def test_enrich_single_stock_returns_400_when_no_fields():
    resp = client.put("/api/stocks/LLY/enrich", json={})
    assert resp.status_code == 400


def test_enrich_batch_returns_updated_and_not_found():
    def mock_enrich(ticker, fields):
        return ticker.upper() != "FAKE"

    with patch("routers.stocks.storage.enrich_stock", side_effect=mock_enrich):
        resp = client.put("/api/stocks/enrich/batch", json=[
            {"ticker": "LLY", "moat": "특허"},
            {"ticker": "FAKE", "moat": "x"},
        ])
    assert resp.status_code == 200
    body = resp.json()
    assert "LLY" in body["updated"]
    assert "FAKE" in body["not_found"]


def test_enrich_batch_returns_400_when_empty():
    resp = client.put("/api/stocks/enrich/batch", json=[])
    assert resp.status_code == 400


def test_enrich_batch_item_with_no_fields_appears_in_not_found():
    with patch("routers.stocks.storage.enrich_stock", return_value=True):
        resp = client.put("/api/stocks/enrich/batch", json=[
            {"ticker": "LLY"},
        ])
    assert resp.status_code == 200
    body = resp.json()
    assert "LLY" in body["not_found"]
    assert "LLY" not in body["updated"]


def test_enrich_single_stock_with_competitors():
    captured = {}

    def mock_enrich(ticker, fields):
        captured.update(fields)
        return True

    with patch("routers.stocks.storage.enrich_stock", side_effect=mock_enrich):
        resp = client.put("/api/stocks/LLY/enrich", json={"competitors": ["NVO", "AZN"]})
    assert resp.status_code == 200
    assert captured["competitors"] == ["NVO", "AZN"]


def test_enrich_batch_with_competitors():
    captured = {}

    def mock_enrich(ticker, fields):
        captured[ticker.upper()] = fields
        return True

    with patch("routers.stocks.storage.enrich_stock", side_effect=mock_enrich):
        resp = client.put("/api/stocks/enrich/batch", json=[
            {"ticker": "LLY", "competitors": ["NVO"]},
        ])
    assert resp.status_code == 200
    assert resp.json()["updated"] == ["LLY"]
    assert captured["LLY"]["competitors"] == ["NVO"]


def test_dashboard_returns_cards_for_holdings():
    portfolio = {
        "stocks": [
            {"ticker": "AAPL", "name": "Apple Inc.", "market": "US",
             "avg_cost": 150.0, "quantity": 10, "exchange": ""},
        ],
        "watchlist": [
            {"ticker": "TSLA", "name": "Tesla", "market": "US",
             "avg_cost": None, "quantity": None, "exchange": ""},
        ]
    }
    quote = {
        "ticker": "AAPL", "price": 185.2,
        "daily_change_pct": 1.4, "weekly_change_pct": 2.1, "monthly_change_pct": 5.8,
        "name": "Apple Inc.", "market": "US",
    }
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value={"AAPL": quote}), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    data = resp.json()
    # 신규 shape: {"holdings": [...], "totals": {...}}
    cards = data["holdings"]
    # watchlist excluded — only holdings
    assert len(cards) == 1
    card = cards[0]
    assert card["ticker"] == "AAPL"
    assert card["current_price"] == 185.2
    assert card["daily_change_pct"] == 1.4
    assert card["weekly_change_pct"] == 2.1
    assert card["monthly_change_pct"] == 5.8
    assert card["rsi"] is None      # no snapshot
    assert card["target_mean"] is None
    # 무배당(get_dividend None) — graceful None/0
    assert card["annual_dividend_per_share"] is None
    assert card["dividend_yield"] is None
    assert card["yield_on_cost"] is None
    assert card["expected_annual_income"] is None


def test_dashboard_dividend_fields_per_holding():
    """배당 저장값이 있으면 per-holding 배당필드·yield_on_cost·expected_income을 계산."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [{"ticker": "KO", "name": "Coca-Cola", "market": "US",
                    "avg_cost": 50.0, "quantity": 10, "exchange": ""}],
        "watchlist": [],
    }
    quote = {"ticker": "KO", "price": 82.0, "daily_change_pct": 0.5,
             "weekly_change_pct": 1.0, "monthly_change_pct": 2.0, "market": "US"}
    div = {"annual_dividend_per_share": 2.0, "dividend_yield": 2.44,
           "currency": "USD", "source": "yfinance"}
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value={"KO": quote}), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", return_value=div), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    card = resp.json()["holdings"][0]
    assert card["annual_dividend_per_share"] == 2.0
    assert card["dividend_yield"] == 2.44
    assert card["yield_on_cost"] == 4.0           # 2.0/50.0*100
    assert card["expected_annual_income"] == 20.0  # 2.0*10


def test_dashboard_dividend_decimal_avg_cost_no_throw():
    """avg_cost/quantity가 DB NUMERIC→Decimal로 와도 yield_on_cost/expected_income 계산이
    float/Decimal TypeError로 throw하지 않는다 — throw하면 카드가 minimal로 폴백돼
    enrichment(RSI·컨센서스·매물대·배당)가 전멸한다(대시보드 데이터 안나옴 회귀 차단)."""
    from decimal import Decimal
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [{"ticker": "KO", "name": "Coca-Cola", "market": "US",
                    "avg_cost": Decimal("50.0"), "quantity": Decimal("10"), "exchange": ""}],
        "watchlist": [],
    }
    quote = {"ticker": "KO", "price": 82.0, "daily_change_pct": 0.5,
             "weekly_change_pct": 1.0, "monthly_change_pct": 2.0, "market": "US"}
    div = {"annual_dividend_per_share": 2.0, "dividend_yield": 2.44,
           "currency": "USD", "source": "yfinance"}
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value={"KO": quote}), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", return_value=div), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    card = resp.json()["holdings"][0]
    # full 카드(enrichment 살아있음) — minimal 폴백이면 아래가 전부 None
    assert card["yield_on_cost"] == 4.0            # 2.0/50.0*100
    assert card["expected_annual_income"] == 20.0  # 2.0*10
    assert card["annual_dividend_per_share"] == 2.0


def test_dashboard_totals_krw_conversion_mixed_currency():
    """포트 총계: US$ 배당을 _to_krw(저장 FX)로 환산해 KR원과 합산. 평균 수익률=총배당/총평가."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [
            {"ticker": "KO", "name": "Coca-Cola", "market": "US",
             "avg_cost": 50.0, "quantity": 10, "exchange": ""},
            {"ticker": "005930.KS", "name": "삼성전자", "market": "KR",
             "avg_cost": 60000.0, "quantity": 100, "exchange": "KS"},
        ],
        "watchlist": [],
    }
    quotes = {
        "KO": {"ticker": "KO", "price": 80.0, "market": "US"},
        "005930.KS": {"ticker": "005930.KS", "price": 70000.0, "market": "KR"},
    }

    def fake_get_div(t):
        if t.upper() == "KO":
            return {"annual_dividend_per_share": 2.0, "dividend_yield": 2.5,
                    "currency": "USD", "source": "yfinance"}
        return {"annual_dividend_per_share": 1500.0, "dividend_yield": 2.1,
                "currency": "KRW", "source": "dart"}

    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value=quotes), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", side_effect=fake_get_div), \
         patch("routers.stocks._usdkrw_rate", return_value=1300.0), \
         patch("routers.stocks.supply_score.read_score", return_value=None), \
         patch("routers.stocks.insider_trades.compute_net_signal",
               return_value={"direction": "neutral", "net_shares": 0, "count": 0, "window_days": 90}), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    totals = resp.json()["totals"]
    # 연 예상배당: KO 2.0*10=20$ → 26000원, 삼성 1500*100=150000원 → 합 176000원
    assert totals["total_expected_annual_income_krw"] == 176000.0
    # 총 평가액: KO 80*10=800$ → 1,040,000원, 삼성 70000*100=7,000,000원 → 합 8,040,000원
    assert totals["total_market_value_krw"] == 8040000.0
    # 평균 배당수익률 = 176000/8040000*100 ≈ 2.19%
    assert totals["avg_dividend_yield"] == round(176000.0 / 8040000.0 * 100, 2)


def test_dashboard_reads_stored_fx_no_live_call():
    """_usdkrw_rate는 market_cache 저장값만 읽는다(요청 경로 라이브 FX 호출 0)."""
    from routers import stocks as s
    captured = {}

    def fake_mc_load(key):
        captured["key"] = key
        return {"data": {"rates": {"usdkrw": {"current": 1325.5}}}}

    with patch("routers.stocks._mc_load", fake_mc_load):
        assert s._usdkrw_rate() == 1325.5
    assert captured["key"] == "fx"


def test_dashboard_us_regression_no_dividend_unchanged():
    """배당 없는 US 보유의 기존 평가/손익 경로 필드는 그대로(회귀 0)."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [{"ticker": "GOOGL", "name": "Alphabet", "market": "US",
                    "avg_cost": 100.0, "quantity": 5, "exchange": ""}],
        "watchlist": [],
    }
    quote = {"ticker": "GOOGL", "price": 150.0, "daily_change_pct": 1.0,
             "weekly_change_pct": 2.0, "monthly_change_pct": 3.0, "market": "US"}
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value={"GOOGL": quote}), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    card = resp.json()["holdings"][0]
    assert card["ticker"] == "GOOGL"
    assert card["current_price"] == 150.0
    assert card["avg_cost"] == 100.0
    assert card["quantity"] == 5
    assert card["expected_annual_income"] is None


def test_dashboard_uses_mart_asof_for_target_and_opinion():
    """대시보드 카드 목표가·의견수는 동결 snapshot이 아니라 mart as-of 정본에서 와 상세와 일치한다. ADR-0008."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [{"ticker": "AAPL", "name": "Apple Inc.", "market": "US",
                    "avg_cost": 150.0, "quantity": 10, "exchange": ""}],
        "watchlist": []
    }
    quote = {"ticker": "AAPL", "price": 185.2, "daily_change_pct": 1.4,
             "weekly_change_pct": 2.1, "monthly_change_pct": 5.8,
             "name": "Apple Inc.", "market": "US"}
    snap_row = [{"date": "2026-05-05",
                 "data": {"target_mean": 200.0, "buy": 3, "hold": 1, "sell": 0,
                          "daily_rsi": {"rsi": 50.0}, "volume_profile": {"poc": 180.0}}}]
    mart_row = [{"target_mean": 250.0, "target_high": 270.0, "target_low": 230.0,
                 "buy": 12, "hold": 2, "sell": 1}]
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value={"AAPL": quote}), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks.query", return_value=snap_row), \
         patch("services.consensus.query", return_value=mart_row):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    card = resp.json()["holdings"][0]
    assert card["target_mean"] == 250.0   # snapshot 200 → mart as-of 250
    assert card["buy"] == 12 and card["hold"] == 2 and card["sell"] == 1


def test_dashboard_returns_empty_list_when_no_holdings():
    portfolio = {"stocks": [], "watchlist": []}
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    assert resp.json() == {"holdings": [], "totals": None}


def test_dashboard_card_includes_sector():
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [
            {"ticker": "AAPL", "name": "Apple Inc.", "market": "US",
             "avg_cost": 150.0, "quantity": 10, "exchange": ""},
        ],
        "watchlist": []
    }
    quote = {"price": 185.2, "daily_change_pct": 1.4,
             "weekly_change_pct": 2.1, "monthly_change_pct": 5.8}
    # sector는 이제 snapshot에서 오며, _norm_sector로 정규화된다(raw "Financial Services" → "Financials")
    snap_row = [{"date": "2026-05-05", "data": {"sector": "Financial Services", "daily_rsi": {"rsi": 50.0}}}]
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value={"AAPL": quote}), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks.query", return_value=snap_row), \
         patch("services.consensus.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    card = resp.json()["holdings"][0]
    assert card["sector"] == "Financials"


def test_dashboard_supply_kr_populated_us_null():
    """수급 스코어(ADR-0014): KR 보유만 저장값 {band,flags,as_of} 투영, US는 null."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [
            {"ticker": "005930.KS", "name": "삼성전자", "market": "KR",
             "avg_cost": 60000.0, "quantity": 100, "exchange": "KS"},
            {"ticker": "AAPL", "name": "Apple Inc.", "market": "US",
             "avg_cost": 150.0, "quantity": 10, "exchange": ""},
        ],
        "watchlist": [],
    }
    quotes = {
        "005930.KS": {"ticker": "005930.KS", "price": 70000.0, "market": "KR"},
        "AAPL": {"ticker": "AAPL", "price": 185.2, "market": "US"},
    }
    score_row = {"ticker": "005930.KS", "computed_date": "2026-06-17",
                 "band": "caution", "flags": ["공매도 비중 급증"],
                 "as_of": {"short_sell": "2026-06-16", "investor": "2026-06-16"}}
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value=quotes), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks.supply_score.read_score",
               side_effect=lambda t: score_row if t.upper() == "005930.KS" else None), \
         patch("routers.stocks.insider_trades.compute_net_signal",
               return_value={"direction": "neutral", "net_shares": 0, "count": 0, "window_days": 90}), \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    cards = {c["ticker"]: c for c in resp.json()["holdings"]}
    kr = cards["005930.KS"]
    assert kr["supply"] == {"band": "caution", "flags": ["공매도 비중 급증"],
                            "as_of": {"short_sell": "2026-06-16", "investor": "2026-06-16"}}
    # US는 read_score 결과 무관하게 null (KR 게이트)
    assert cards["AAPL"]["supply"] is None


def test_dashboard_insider_kr_populated_us_null():
    """S6 내부자 신호: KR 보유만 compute_net_signal 투영, US는 null(additive)."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    portfolio = {
        "stocks": [
            {"ticker": "005930.KS", "name": "삼성전자", "market": "KR",
             "avg_cost": 60000.0, "quantity": 100, "exchange": "KS"},
            {"ticker": "AAPL", "name": "Apple Inc.", "market": "US",
             "avg_cost": 150.0, "quantity": 10, "exchange": ""},
        ],
        "watchlist": [],
    }
    quotes = {
        "005930.KS": {"ticker": "005930.KS", "price": 70000.0, "market": "KR"},
        "AAPL": {"ticker": "AAPL", "price": 185.2, "market": "US"},
    }
    signal = {"direction": "buy", "net_shares": 12000, "count": 3, "window_days": 90}
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=portfolio), \
         patch("routers.stocks.market.get_quotes_batch", return_value=quotes), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks.supply_score.read_score", return_value=None), \
         patch("routers.stocks.insider_trades.compute_net_signal",
               return_value=signal) as cns, \
         patch("routers.stocks.query", return_value=[]):
        resp = client.get("/api/stocks/dashboard")
    cards = {c["ticker"]: c for c in resp.json()["holdings"]}
    assert cards["005930.KS"]["insider"] == signal
    # US는 KR 게이트로 null이며 compute_net_signal을 호출하지 않음
    assert cards["AAPL"]["insider"] is None
    assert all(c.args[0] == "005930.KS" for c in cns.call_args_list)


def test_supply_score_endpoint_returns_projection():
    score_row = {"ticker": "005930.KS", "computed_date": "2026-06-17",
                 "band": "favorable", "flags": ["공매도 비중 둔화"],
                 "as_of": {"short_sell": "2026-06-16", "investor": None}}
    with patch("routers.stocks.supply_score.read_score", return_value=score_row):
        resp = client.get("/api/stocks/005930.KS/supply-score")
    assert resp.status_code == 200
    assert resp.json() == {"band": "favorable", "flags": ["공매도 비중 둔화"],
                           "as_of": {"short_sell": "2026-06-16", "investor": None}}


def test_supply_score_endpoint_null_when_absent():
    with patch("routers.stocks.supply_score.read_score", return_value=None):
        resp = client.get("/api/stocks/AAPL/supply-score")
    assert resp.status_code == 200
    assert resp.json() is None


def test_get_stock_news_returns_list_and_calls_scraper():
    sample = [
        {"title": "삼성전자 신고가", "link": "https://x/1", "publisher": "한국경제", "published_at": "2026-06-06 09:00"},
        {"title": "반도체 업황 개선", "link": "https://x/2", "publisher": "매일경제", "published_at": "2026-06-05 18:00"},
    ]
    with patch("routers.stocks.scraper.get_news", return_value=sample) as mock_news:
        resp = client.get("/api/stocks/005930/news?market=KR")
    assert resp.status_code == 200
    assert resp.json() == {"news": sample}
    mock_news.assert_called_once_with("005930", "KR")


def test_get_stock_news_defaults_market_us():
    with patch("routers.stocks.scraper.get_news", return_value=[]) as mock_news:
        resp = client.get("/api/stocks/AAPL/news")
    assert resp.status_code == 200
    assert resp.json() == {"news": []}
    mock_news.assert_called_once_with("AAPL", "US")


def test_get_stock_news_invalid_market_400():
    resp = client.get("/api/stocks/AAPL/news?market=JP")
    assert resp.status_code == 400


def test_get_stock_news_scraper_error_returns_empty():
    with patch("routers.stocks.scraper.get_news", side_effect=RuntimeError("network")):
        resp = client.get("/api/stocks/AAPL/news?market=US")
    assert resp.status_code == 200
    assert resp.json() == {"news": []}


# --- _latest_snapshots 배치 헬퍼 (task#71) ---

def test_latest_snapshots_returns_latest_per_ticker_in_one_query():
    """여러 티커 최신 1건/티커 정확 반환 + DB 존재 전건이면 배치 쿼리 1회·폴백 0회."""
    from datetime import date
    from routers.stocks import _latest_snapshots
    rows = [
        {"ticker": "AAPL", "date": date(2026, 6, 18), "data": {"price": 185.0}},
        {"ticker": "MSFT", "date": date(2026, 6, 18), "data": {"price": 410.0}},
    ]
    with patch("routers.stocks.query", return_value=rows) as mock_q, \
         patch("routers.stocks._latest_snapshot") as mock_single:
        result = _latest_snapshots(["AAPL", "MSFT"])
    assert result["AAPL"] == ({"price": 185.0}, date(2026, 6, 18))
    assert result["MSFT"] == ({"price": 410.0}, date(2026, 6, 18))
    # 배치 쿼리 1회, per-ticker 폴백 미발화(전건 DB 존재)
    assert mock_q.call_count == 1
    mock_single.assert_not_called()


def test_latest_snapshots_falls_back_per_ticker_for_db_miss():
    """배치 결과에 없는 티커는 per-ticker _latest_snapshot 폴백으로 채워짐."""
    from datetime import date
    from routers.stocks import _latest_snapshots
    rows = [{"ticker": "AAPL", "date": date(2026, 6, 18), "data": {"price": 185.0}}]  # DB엔 AAPL만
    with patch("routers.stocks.query", return_value=rows), \
         patch("routers.stocks._latest_snapshot",
               return_value=({"price": 99.0}, date(2026, 6, 17))) as mock_single:
        result = _latest_snapshots(["AAPL", "MSFT"])
    assert result["AAPL"] == ({"price": 185.0}, date(2026, 6, 18))
    assert result["MSFT"] == ({"price": 99.0}, date(2026, 6, 17))  # 폴백 값
    # 폴백은 배치 누락 티커(MSFT)에 대해서만 호출
    mock_single.assert_called_once_with("MSFT")


def test_latest_snapshots_empty_or_none_input_graceful():
    """빈 리스트/None/None원소 → {} 이고 DB·폴백 모두 미발화."""
    from routers.stocks import _latest_snapshots
    with patch("routers.stocks.query") as mock_q, \
         patch("routers.stocks._latest_snapshot") as mock_single:
        assert _latest_snapshots([]) == {}
        assert _latest_snapshots(None) == {}
        assert _latest_snapshots([None, ""]) == {}
    mock_q.assert_not_called()
    mock_single.assert_not_called()


def test_latest_snapshots_db_error_falls_back_all():
    """DB 쿼리 예외 시 except pass 후 전건 per-ticker 폴백(기존 동작 동치)."""
    from datetime import date
    from routers.stocks import _latest_snapshots
    with patch("routers.stocks.query", side_effect=Exception("db down")), \
         patch("routers.stocks._latest_snapshot",
               side_effect=lambda t: ({"price": 1.0}, date(2026, 6, 18))) as mock_single:
        result = _latest_snapshots(["AAPL", "MSFT"])
    assert set(result.keys()) == {"AAPL", "MSFT"}
    assert mock_single.call_count == 2


# ── 대시보드 graceful 빌드: holdings=N → 항상 N카드, 500-to-empty 금지 (task#102) ──
def _dash_portfolio(n=1):
    stocks = [{"ticker": f"AAA{i}", "name": f"종목{i}", "market": "US",
               "avg_cost": 100.0 + i, "quantity": 10 + i, "exchange": ""} for i in range(n)]
    return {"stocks": stocks, "watchlist": []}


def _dash_quotes(n=1):
    return {f"AAA{i}": {"ticker": f"AAA{i}", "price": 185.2 + i, "daily_change_pct": 1.4,
                        "weekly_change_pct": 2.1, "monthly_change_pct": 5.8} for i in range(n)}


def test_dashboard_card_build_failure_yields_minimal_card_not_500():
    """카드당 enrichment(get_dividend) throw → 500 아님, 최소카드(price는 quote서 보존)."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=_dash_portfolio(1)), \
         patch("routers.stocks.market.get_quotes_batch", return_value=_dash_quotes(1)), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.query", return_value=[]), \
         patch("routers.stocks.dividends.get_dividend", side_effect=RuntimeError("cold dep")):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    cards = resp.json()["holdings"]
    assert len(cards) == 1                          # holdings=1 → 1카드(빈 그리드 아님)
    assert cards[0]["ticker"] == "AAA0"
    assert cards[0]["current_price"] == 185.2       # 최소카드도 quote price 보존
    assert cards[0]["annual_dividend_per_share"] is None  # 실패한 enrichment는 None


def test_dashboard_all_cards_fail_still_returns_n_cards():
    """모든 카드 enrichment throw → 여전히 N카드(holdings 수만큼), 500 아님."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=_dash_portfolio(3)), \
         patch("routers.stocks.market.get_quotes_batch", return_value=_dash_quotes(3)), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.query", return_value=[]), \
         patch("routers.stocks.dividends.get_dividend", side_effect=RuntimeError("cold dep")):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    assert len(resp.json()["holdings"]) == 3


def test_dashboard_quotes_batch_failure_still_returns_cards():
    """get_quotes_batch 자체 throw → 500 아님, N카드(price None, 폴링이 채움)."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=_dash_portfolio(2)), \
         patch("routers.stocks.market.get_quotes_batch", side_effect=RuntimeError("cold batch")), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.query", return_value=[]), \
         patch("routers.stocks.dividends.get_dividend", return_value=None):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    cards = resp.json()["holdings"]
    assert len(cards) == 2
    assert all(c["current_price"] is None for c in cards)   # 시세배치 실패 → price None, 카드는 존재


def test_dashboard_empty_holdings_still_empty():
    """holdings=[] → {holdings:[], totals:None} (기존 동작 보존, 무회귀)."""
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    with patch("routers.stocks.storage.get_full_portfolio", return_value={"stocks": [], "watchlist": []}):
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200
    assert resp.json() == {"holdings": [], "totals": None}


# ── NaN/inf 직렬화 500 방지: holdings=N이면 절대 500 금지 (task#104, CONCERNS §3) ──
def test_dashboard_nan_fx_does_not_500():
    """totals에 NaN이 섞여도(FX가 nan) 응답이 500이 아니라 200·NaN 없이 sanitize된다."""
    import math
    import services.cache as cache_svc
    cache_svc.invalidate_dashboard()
    from pathlib import Path
    with patch("routers.stocks.storage.get_full_portfolio", return_value=_dash_portfolio(1)), \
         patch("routers.stocks.market.get_quotes_batch", return_value=_dash_quotes(1)), \
         patch("routers.stocks.SNAPSHOTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.REPORTS_DIR", Path("/nonexistent")), \
         patch("routers.stocks.query", return_value=[]), \
         patch("routers.stocks.dividends.get_dividend", return_value=None), \
         patch("routers.stocks._usdkrw_rate", return_value=float("nan")):  # FX nan → US totals nan 유발
        resp = client.get("/api/stocks/dashboard")
    assert resp.status_code == 200                       # was 500 (NaN 직렬화)
    data = resp.json()
    assert len(data["holdings"]) == 1
    tv = (data["totals"] or {}).get("total_market_value_krw")
    assert tv is None or math.isfinite(tv)               # 응답에 NaN 없음(sanitize)


def test_usdkrw_rate_non_finite_returns_none():
    """저장 FX current가 nan/inf면 _usdkrw_rate()는 None(US 카드 totals 제외 → graceful)."""
    from routers.stocks import _usdkrw_rate
    nan_fx = {"data": {"rates": {"usdkrw": {"current": float("nan")}}}}
    with patch("routers.stocks._mc_load", return_value=nan_fx):
        assert _usdkrw_rate() is None
    inf_fx = {"data": {"rates": {"usdkrw": {"current": float("inf")}}}}
    with patch("routers.stocks._mc_load", return_value=inf_fx):
        assert _usdkrw_rate() is None


# --- GET /api/stocks/compare (task#153) ---

def test_compare_best_lower_is_better_picks_min():
    from routers.stocks import _compare_best
    assert _compare_best({"AAPL": 25.0, "MSFT": 30.0}, "lower") == ["AAPL"]


def test_compare_best_higher_is_better_picks_max():
    from routers.stocks import _compare_best
    assert _compare_best({"AAPL": 25.0, "MSFT": 30.0}, "higher") == ["MSFT"]


def test_compare_best_excludes_missing_and_non_finite():
    from routers.stocks import _compare_best
    import math
    values = {"AAPL": 25.0, "MSFT": None, "TSLA": float("nan"), "NVDA": float("inf")}
    assert _compare_best(values, "lower") == ["AAPL"]


def test_compare_best_all_missing_returns_empty():
    from routers.stocks import _compare_best
    assert _compare_best({"AAPL": None, "MSFT": None}, "lower") == []


def test_compare_best_tie_returns_joint_best():
    from routers.stocks import _compare_best
    assert _compare_best({"AAPL": 20.0, "MSFT": 20.0, "TSLA": 25.0}, "lower") == ["AAPL", "MSFT"]


def test_compare_best_ambiguous_direction_returns_empty():
    """RSI·베타·52주 위치처럼 방향이 없는(None) 지표는 값이 있어도 하이라이트하지 않는다."""
    from routers.stocks import _compare_best
    assert _compare_best({"AAPL": 50.0, "MSFT": 70.0}, None) == []


def test_compare_extract_missing_snapshot_returns_all_none():
    from routers.stocks import _compare_extract, _COMPARE_METRICS
    result = _compare_extract(None, None, None)
    assert result == {k: None for k, _, _ in _COMPARE_METRICS}


def test_compare_extract_computes_upside_and_week52_position():
    from routers.stocks import _compare_extract
    snapshot = {
        "price": 100.0, "per": 20.0, "pbr": 3.0, "psr": 5.0, "ev_ebitda": 15.0,
        "week52_high": 120.0, "week52_low": 80.0, "hv": 0.3,
        "daily_rsi": {"rsi": 55.0},
        "financials_annual": [
            {"period": "2027", "is_consensus": True, "roe": None},
            {"period": "2026", "is_consensus": False, "roe": 18.0, "operating_margin": 25.0,
             "debt_ratio": 40.0, "fcf": 1000},
        ],
    }
    result = _compare_extract(snapshot, 120.0, 1.1)
    assert result["upside"] == 20.0            # (120-100)/100*100
    assert result["week52_position"] == 50.0   # (100-80)/(120-80)*100
    assert result["roe"] == 18.0                # 최신 non-consensus 항목에서 추출
    assert result["operating_margin"] == 25.0
    assert result["debt_ratio"] == 40.0
    assert result["fcf"] == 1000
    assert result["rsi"] == 55.0
    assert result["beta"] == 1.1
    assert result["per"] == 20.0 and result["pbr"] == 3.0 and result["psr"] == 5.0
    assert result["ev_ebitda"] == 15.0


def test_compare_extract_decimal_inputs_no_typeerror():
    """target_mean(daily_consensus_mart NUMERIC)·beta(stock_beta NUMERIC)·스냅샷 값이 Decimal로 와도
    Decimal-float 산술 TypeError 없이 float로 정규화된다(라이브 500 회귀 — fixture가 float만 써 못 잡던 케이스)."""
    from decimal import Decimal
    from routers.stocks import _compare_extract
    snapshot = {
        "price": Decimal("100.0"), "per": Decimal("20.0"),
        "week52_high": Decimal("120.0"), "week52_low": Decimal("80.0"),
        "financials_annual": [{"is_consensus": False, "roe": Decimal("18.0")}],
    }
    result = _compare_extract(snapshot, Decimal("120.0"), Decimal("1.1"))
    assert result["upside"] == 20.0
    assert result["week52_position"] == 50.0
    assert isinstance(result["per"], float) and isinstance(result["beta"], float)
    assert result["roe"] == 18.0 and result["target_mean"] == 120.0


def test_compare_endpoint_snapshot_missing_ticker_graceful():
    """스냅샷 없는 ticker는 available:false로 표기되고 예외 없이 값이 전부 None."""
    with patch("routers.stocks._latest_snapshots", return_value={
        "AAPL": ({"price": 100.0, "per": 20.0, "name": "Apple Inc."}, "2026-07-01"),
        "FAKE": (None, None),
    }), \
         patch("routers.stocks.query", return_value=[]), \
         patch("routers.stocks.consensus_svc.get_asof_batch", return_value={}):
        resp = client.get("/api/stocks/compare?tickers=AAPL,FAKE")
    assert resp.status_code == 200
    body = resp.json()
    tickers_info = {t["ticker"]: t for t in body["tickers"]}
    assert tickers_info["AAPL"]["available"] is True
    assert tickers_info["FAKE"]["available"] is False
    assert tickers_info["FAKE"]["name"] == "FAKE"
    per_metric = next(m for m in body["metrics"] if m["key"] == "per")
    assert per_metric["values"] == {"AAPL": 20.0, "FAKE": None}
    assert per_metric["best"] == ["AAPL"]  # FAKE 결측 제외


def test_compare_endpoint_rejects_more_than_four_tickers():
    resp = client.get("/api/stocks/compare?tickers=A,B,C,D,E")
    assert resp.status_code == 400


def test_compare_endpoint_uses_mart_asof_for_target_and_upside():
    """목표가는 스냅샷 동결값이 아니라 daily_consensus_mart as-of 정본을 쓴다(ADR-0008)."""
    with patch("routers.stocks._latest_snapshots", return_value={
        "AAPL": ({"price": 100.0, "target_mean": 110.0, "name": "Apple Inc."}, "2026-07-01"),
        "MSFT": ({"price": 200.0, "target_mean": 210.0, "name": "Microsoft"}, "2026-07-01"),
    }), \
         patch("routers.stocks.query", return_value=[]), \
         patch("routers.stocks.consensus_svc.get_asof_batch",
               return_value={"AAPL": {"target_mean": 150.0}, "MSFT": {"target_mean": None}}):
        resp = client.get("/api/stocks/compare?tickers=AAPL,MSFT")
    assert resp.status_code == 200
    body = resp.json()
    target_metric = next(m for m in body["metrics"] if m["key"] == "target_mean")
    upside_metric = next(m for m in body["metrics"] if m["key"] == "upside")
    assert target_metric["values"]["AAPL"] == 150.0    # mart as-of 150 (snapshot 동결 110 아님)
    assert target_metric["values"]["MSFT"] == 210.0    # mart target_mean None → snapshot 폴백
    assert target_metric["best"] == []                 # 목표가는 방향 애매 → 하이라이트 없음
    assert upside_metric["values"]["AAPL"] == 50.0      # (150-100)/100*100


# ── DELETE /api/stocks/dashboard/cache: 사용자별 스코프 (B46) ──

def test_dashboard_cache_clear_does_not_leak_across_users():
    """사용자 A의 캐시 삭제 요청이 사용자 B의 대시보드 캐시까지 지우면 안 된다.
    쌍으로: A 자신의 캐시는 여전히 무효화되어야 한다."""
    import services.cache as cache_svc

    current_user = {"id": "user-a"}
    a_app = FastAPI()
    a_app.include_router(router)
    a_app.dependency_overrides[get_current_user] = lambda: current_user["id"]
    a_client = TestClient(a_app)

    calls = {"a": 0, "b": 0}
    cache_svc.get_dashboard("user-a", lambda: (calls.__setitem__("a", calls["a"] + 1), {"h": "a"})[1])
    cache_svc.get_dashboard("user-b", lambda: (calls.__setitem__("b", calls["b"] + 1), {"h": "b"})[1])

    resp = a_client.delete("/api/stocks/dashboard/cache")
    assert resp.status_code == 200

    # B는 여전히 캐시 히트여야 한다 (loader 재호출 없음)
    cache_svc.get_dashboard("user-b", lambda: (calls.__setitem__("b", calls["b"] + 1), {"h": "b"})[1])
    assert calls["b"] == 1, "사용자 A의 캐시 삭제가 사용자 B의 캐시까지 지웠다"

    # A는 무효화되어 캐시 미스여야 한다 (loader 재호출됨)
    cache_svc.get_dashboard("user-a", lambda: (calls.__setitem__("a", calls["a"] + 1), {"h": "a"})[1])
    assert calls["a"] == 2, "사용자 A 자신의 캐시는 여전히 무효화되어야 한다"

