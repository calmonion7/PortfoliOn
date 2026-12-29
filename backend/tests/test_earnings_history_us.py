"""미국 종목의 지난 분기 EPS 예상·실제 수집(`get_earnings_history_us`).

yfinance `Ticker.earnings_history`는 분기 말 날짜를 index로 갖는 DataFrame이고 열 이름은
Yahoo 키 그대로(`epsEstimate`·`epsActual`)다. 결과는 스냅샷(jsonb)에 저장되므로 비유한값이
남으면 저장이 통째로 거부된다.
"""
import json
import logging
from unittest.mock import MagicMock, PropertyMock, patch

import pandas as pd
import pytest

from services import market


def _history(rows):
    """rows: [(분기 말 날짜, 예상, 실제)] → yfinance와 같은 모양의 DataFrame."""
    return pd.DataFrame(
        {
            "epsActual": [r[2] for r in rows],
            "epsEstimate": [r[1] for r in rows],
            "epsDifference": [0.0] * len(rows),
            "surprisePercent": [0.0] * len(rows),
        },
        index=pd.DatetimeIndex([r[0] for r in rows], name="quarter"),
    )


def _call(history, ticker="ZZCHECK", exchange=""):
    with patch("yfinance.Ticker", return_value=MagicMock(earnings_history=history)) as ticker_cls:
        return market.get_earnings_history_us(ticker, exchange), ticker_cls


def test_returns_estimate_and_actual_per_quarter():
    got, _ = _call(_history([("2026-03-31", 1.5, 1.65), ("2026-06-30", 1.43, 1.4)]))
    assert got == [
        {"period": "2026-03", "eps_estimate": 1.5, "eps_actual": 1.65},
        {"period": "2026-06", "eps_estimate": 1.43, "eps_actual": 1.4},
    ]


def test_uses_yfinance_symbol():
    """클래스주는 yfinance 표기(점 → 하이픈)로 조회한다."""
    _, ticker_cls = _call(_history([("2026-03-31", 1.0, 1.1)]), ticker="ZZ.B")
    ticker_cls.assert_called_once_with("ZZ-B")


def test_integer_values_are_kept():
    """전부 정수면 열이 int64가 된다 — numpy 정수도 값으로 읽는다."""
    got, _ = _call(_history([("2026-03-31", 2, 3)]))
    assert got == [{"period": "2026-03", "eps_estimate": 2.0, "eps_actual": 3.0}]


def test_zero_and_negative_eps_are_kept():
    got, _ = _call(_history([("2026-03-31", -0.2, 0.0)]))
    assert got == [{"period": "2026-03", "eps_estimate": -0.2, "eps_actual": 0.0}]


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), float("-inf")])
def test_nonfinite_estimate_becomes_none(bad):
    got, _ = _call(_history([("2026-03-31", bad, 1.65), ("2026-06-30", 1.43, 1.4)]))
    assert got == [
        {"period": "2026-03", "eps_estimate": None, "eps_actual": 1.65},
        {"period": "2026-06", "eps_estimate": 1.43, "eps_actual": 1.4},
    ]
    json.dumps(got, allow_nan=False)


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf")])
def test_quarter_without_actual_is_excluded(bad):
    """발표 전 분기(실제 값 없음)는 넣지 않는다."""
    got, _ = _call(_history([("2026-06-30", 1.43, 1.4), ("2026-09-30", 1.7, bad)]))
    assert [r["period"] for r in got] == ["2026-06"]


def test_row_without_quarter_date_is_excluded():
    got, _ = _call(_history([(None, 1.0, 1.1), ("2026-06-30", 1.43, 1.4)]))
    assert [r["period"] for r in got] == ["2026-06"]


def test_missing_estimate_column_becomes_none():
    """모든 분기에 예상이 없으면 yfinance는 그 열을 만들지 않는다."""
    got, _ = _call(_history([("2026-06-30", 1.43, 1.4)]).drop(columns="epsEstimate"))
    assert got == [{"period": "2026-06", "eps_estimate": None, "eps_actual": 1.4}]


@pytest.mark.parametrize("empty", [None, pd.DataFrame()])
def test_empty_response_returns_empty_list_with_warning(empty, caplog):
    with caplog.at_level(logging.WARNING, logger="services.market.us"):
        got, _ = _call(empty)
    assert got == []
    assert [r for r in caplog.records if "ZZCHECK" in r.message]


def test_exception_returns_empty_list_with_warning(caplog):
    failing = MagicMock()
    type(failing).earnings_history = PropertyMock(side_effect=RuntimeError("rate limit"))
    with patch("yfinance.Ticker", return_value=failing), \
            caplog.at_level(logging.WARNING, logger="services.market.us"):
        assert market.get_earnings_history_us("ZZCHECK") == []
    assert [r for r in caplog.records if "ZZCHECK" in r.message and "rate limit" in r.message]
