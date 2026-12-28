import pytest
from unittest.mock import patch, MagicMock
import pandas as pd

def _make_mock_ticker(price=150.0, market_cap=100_000_000_000, prev_close=148.0):
    mock = MagicMock()
    mock.info = {
        "currentPrice": price,
        "marketCap": market_cap,
        "shortName": "Test Corp",
    }
    import numpy as np
    dates = pd.date_range("2026-01-02", periods=100, freq="B")
    closes = [prev_close] + [price] * 99
    mock.history.return_value = pd.DataFrame(
        {"Close": closes, "High": [c + 2 for c in closes], "Low": [c - 2 for c in closes]},
        index=dates,
    )
    # quarterly_income_stmt: index=dates, columns=["Total Revenue","Operating Income"]
    q_dates = pd.date_range("2025-12-31", periods=4, freq="-1QE")
    mock.quarterly_income_stmt = pd.DataFrame(
        {"Total Revenue": [10e9, 9.5e9, 9e9, 8.5e9],
         "Operating Income": [2e9, 1.9e9, 1.8e9, 1.7e9]},
        index=q_dates,
    ).T
    mock.analyst_price_targets = {"mean": 180.0, "high": 220.0, "low": 140.0}
    mock.recommendations_summary = pd.DataFrame(
        [{"period": "0m", "strongBuy": 5, "buy": 10, "hold": 8, "sell": 2, "strongSell": 1}]
    )
    return mock

def test_get_quote_returns_expected_fields():
    with patch("services.market.yf.Ticker", return_value=_make_mock_ticker()):
        from services import market
        result = market.get_quote("TEST")
    assert result["ticker"] == "TEST"
    assert result["price"] == 150.0
    assert result["market_cap"] == 100_000_000_000
    assert result["name"] == "Test Corp"
    assert "ytd_return" in result
    assert "prev_close" in result
    assert "daily_change" in result

@pytest.mark.parametrize("short_name", ["", None])
def test_get_quote_name_is_ticker_when_provider_has_none(short_name):
    mock = _make_mock_ticker()
    mock.info["shortName"] = short_name
    with patch("services.market.yf.Ticker", return_value=mock):
        from services import market
        result = market.get_quote("ZZCHECK")
    assert result["price"] == 150.0
    assert result["name"] == "ZZCHECK"

def test_get_financials_returns_four_quarters():
    with patch("services.market.yf.Ticker", return_value=_make_mock_ticker()):
        from services import market
        import importlib; importlib.reload(market)
        result = market.get_financials("TEST")
    assert len(result) == 4
    assert "period" in result[0]
    assert "revenue" in result[0]
    assert "operating_income" in result[0]

def test_get_analyst_data_returns_consensus():
    with patch("services.market.yf.Ticker", return_value=_make_mock_ticker()):
        from services import market
        import importlib; importlib.reload(market)
        result = market.get_analyst_data("TEST")
    assert result["target_mean"] == 180.0
    assert result["buy"] == 15   # strongBuy(5) + buy(10)
    assert result["hold"] == 8
    assert result["sell"] == 3   # sell(2) + strongSell(1)

def test_get_quote_handles_exception_gracefully():
    mock = MagicMock()
    mock.info = {}
    mock.history.side_effect = Exception("API error")
    with patch("services.market.yf.Ticker", return_value=mock):
        from services import market
        import importlib; importlib.reload(market)
        result = market.get_quote("FAIL")
    assert result["ticker"] == "FAIL"
    assert result["price"] is None
    assert "error" in result

def test_get_quote_includes_weekly_monthly_change_fields():
    with patch("services.market.yf.Ticker", return_value=_make_mock_ticker()):
        from services import market
        import importlib; importlib.reload(market)
        result = market.get_quote("TEST")
    assert "daily_change_pct" in result
    assert "weekly_change_pct" in result
    assert "monthly_change_pct" in result
    for key in ("daily_change_pct", "weekly_change_pct", "monthly_change_pct"):
        assert result[key] is None or isinstance(result[key], float)

def test_get_quote_caches_within_ttl():
    from services import market
    import importlib; importlib.reload(market)
    mock = _make_mock_ticker()
    with patch("services.market.yf.Ticker", return_value=mock) as mk:
        market.get_quote("CACHEME")
        market.get_quote("CACHEME")
    # 두 번째 호출은 TTL 캐시 히트 → 하부 yfinance fetch는 1회만.
    assert mk.call_count == 1


def test_get_quotes_batch_us_computes_changes():
    from services import market
    import importlib; importlib.reload(market)
    # 다종목 download DataFrame: 컬럼 MultiIndex (sym, field), 마지막 종가만 +10%
    dates = pd.date_range("2026-01-02", periods=30, freq="B")
    frames = {("AAPL", "Close"): [100.0] * 29 + [110.0],
              ("MSFT", "Close"): [200.0] * 29 + [220.0]}
    df = pd.DataFrame(frames, index=dates)
    df.columns = pd.MultiIndex.from_tuples(df.columns)
    with patch("services.market.yf.download", return_value=df):
        result = market.get_quotes_batch([{"ticker": "AAPL", "market": "US"},
                                          {"ticker": "MSFT", "market": "US"}])
    assert result["AAPL"]["price"] == 110.0
    assert result["AAPL"]["daily_change_pct"] == 10.0   # (110-100)/100
    assert result["MSFT"]["price"] == 220.0
    # sector는 batch가 아니라 snapshot에서 옴(여기 미포함)
    assert "sector" not in result["AAPL"]


def test_get_quote_includes_sector():
    mock = _make_mock_ticker()
    mock.info["sector"] = "Technology"
    mock.info["industry"] = "Consumer Electronics"
    with patch("services.market.yf.Ticker", return_value=mock):
        from services import market
        import importlib; importlib.reload(market)
        result = market.get_quote("AAPL")
    assert result["sector"] == "Technology"
    assert result["industry"] == "Consumer Electronics"

def test_get_quote_kr_sector_from_yfinance_fallback():
    naver_basic = {
        "closePrice": "75000",
        "compareToPreviousClosePrice": "500",
        "fluctuationsRatio": "0.67",
        "marketValue": "447000000000000",
        "stockName": "삼성전자",
    }
    mock_yf = MagicMock()
    mock_yf.info = {"sector": "Technology", "industry": "Semiconductors"}
    dates = pd.date_range("2026-01-02", periods=100, freq="B")
    mock_yf.history.return_value = pd.DataFrame(
        {"Close": [74000.0] + [75000.0] * 99},
        index=dates,
    )
    with patch("services.market.kr._naver_get", return_value=naver_basic), \
         patch("services.market.yf.Ticker", return_value=mock_yf):
        from services import market
        import importlib; importlib.reload(market)
        result = market.get_quote_kr("005930")
    assert result["sector"] == "Technology"
    assert "industry" in result
