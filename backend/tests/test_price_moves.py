"""크게 움직인 날 계산 — 일봉 등락과 저장된 뉴스·공시를 날짜로 잇는다.

일봉(mkt.get_history_df)과 DB(query)는 mock 한다. 시각은 now 로 고정해 실행 시각과 무관하다.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from services import disclosures as disc
from services import price_moves as svc

_SEOUL = ZoneInfo("Asia/Seoul")
_NY = ZoneInfo("America/New_York")
_COLS = ["Open", "High", "Low", "Close", "Volume"]

# 2026-12-29(화) 20시 — 두 시장 모두 그날 장이 끝난 시각
_KR_NOW = datetime(2026, 12, 29, 20, 0, tzinfo=_SEOUL)
_US_NOW = datetime(2026, 12, 29, 20, 0, tzinfo=_NY)


def _df(closes: dict, tz=None) -> pd.DataFrame:
    """{'2026-12-18': 100.0} → 일봉. 키움은 tz 없는 인덱스, yfinance 는 시장 tz 인덱스를 준다."""
    idx = pd.DatetimeIndex(pd.to_datetime(list(closes)))
    if tz:
        idx = idx.tz_localize(tz)
    return pd.DataFrame({c: list(closes.values()) for c in _COLS}, index=idx)


def _setup(monkeypatch, closes, market="KR", exchange="KS", snapshots=(), disclosures=()):
    """돌려주는 calls: 일봉 조회 인자(history)와 실행된 (sql, params) 목록(sql)."""
    calls = {"history": [], "sql": []}
    df = closes if isinstance(closes, pd.DataFrame) else _df(closes, _NY if market == "US" else None)

    def fake_history(*args, **kwargs):
        calls["history"].append((args, kwargs))
        return df

    def fake_query(sql, params=None):
        calls["sql"].append((sql, params))
        if "FROM tickers" in sql:
            return [{"market": market, "exchange": exchange}]
        if "FROM snapshots" in sql:
            return [{"news": n} for n in snapshots]
        if "FROM stock_disclosures" in sql:
            return [dict(r) for r in disclosures]
        raise AssertionError(f"예상하지 않은 조회: {sql}")

    monkeypatch.setattr(svc.mkt, "get_history_df", fake_history)
    monkeypatch.setattr(svc, "query", fake_query)
    monkeypatch.setattr(disc, "query", fake_query)
    return calls


def _news(title, published_at, link=None):
    return {"title": title, "link": link or f"https://news.example/{title}",
            "publisher": "가상일보", "published_at": published_at}


def _disclosure(rcept_no, rcept_dt):
    return {"rcept_no": rcept_no, "rcept_dt": rcept_dt, "report_nm": "주요사항보고서", "pblntf_ty": "B"}


def _titles(move):
    return [n["title"] for n in move["news"]]


# ── 어느 날이 뽑히나 ────────────────────────────────────────────────────

def test_threshold_includes_exactly_five_percent_both_ways(monkeypatch):
    _setup(monkeypatch, {
        "2026-12-14": 100.0,
        "2026-12-15": 105.0,      # +5.00%
        "2026-12-16": 99.75,      # -5.00%
        "2026-12-17": 104.727525,  # +4.99%
    })
    result = svc.get_price_moves("ZZCHECK", now=_KR_NOW)
    assert result["threshold_pct"] == 5.0
    assert [(m["date"], m["change_pct"]) for m in result["moves"]] == [
        ("2026-12-16", -5.0), ("2026-12-15", 5.0),
    ]


def test_threshold_is_the_digest_anomaly_threshold():
    from services import digest_service
    assert svc.ANOMALY_THRESHOLD is digest_service.ANOMALY_THRESHOLD


def test_only_last_30_days_latest_first(monkeypatch):
    _setup(monkeypatch, {
        "2026-11-27": 100.0,
        "2026-11-28": 110.0,  # 31일 전
        "2026-11-29": 121.0,  # 30일 전
        "2026-12-10": 121.0,
        "2026-12-11": 133.1,
        "2026-12-28": 146.41,
    })
    moves = svc.get_price_moves("ZZCHECK", now=_KR_NOW)["moves"]
    assert [m["date"] for m in moves] == ["2026-12-28", "2026-12-11", "2026-11-29"]


@pytest.mark.parametrize("market,tz", [("KR", _SEOUL), ("US", _NY)])
def test_today_bar_counts_only_after_16_local(monkeypatch, market, tz):
    _setup(monkeypatch, {"2026-12-28": 100.0, "2026-12-29": 110.0}, market=market)
    before = svc.get_price_moves("ZZCHECK", now=datetime(2026, 12, 29, 15, 59, tzinfo=tz))
    after = svc.get_price_moves("ZZCHECK", now=datetime(2026, 12, 29, 16, 0, tzinfo=tz))
    assert before["moves"] == []
    assert [m["date"] for m in after["moves"]] == ["2026-12-29"]


def test_us_today_is_read_in_new_york_not_in_server_time(monkeypatch):
    """서울 12-30 04:00 = 뉴욕 12-29 14:00 — 뉴욕 장중이라 12-29 봉은 아직 뺀다."""
    _setup(monkeypatch, {"2026-12-28": 100.0, "2026-12-29": 110.0}, market="US")
    result = svc.get_price_moves("ZZCHECK", now=datetime(2026, 12, 30, 4, 0, tzinfo=_SEOUL))
    assert result["moves"] == []


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), 0.0])
def test_unusable_close_is_skipped_not_turned_into_a_move(monkeypatch, bad):
    _setup(monkeypatch, {"2026-12-21": 100.0, "2026-12-22": bad, "2026-12-23": 101.0})
    assert svc.get_price_moves("ZZCHECK", now=_KR_NOW)["moves"] == []


# ── 못 받은 것과 없는 것 ────────────────────────────────────────────────

@pytest.mark.parametrize("df", [
    pd.DataFrame(columns=_COLS),
    _df({"2026-12-21": float("nan"), "2026-12-22": float("nan")}),
])
def test_missing_daily_bars_raise_instead_of_zero_moves(monkeypatch, df):
    _setup(monkeypatch, df)
    with pytest.raises(svc.DailyBarsUnavailable):
        svc.get_price_moves("ZZCHECK", now=_KR_NOW)


def test_no_moves_is_empty_list_and_reads_no_news(monkeypatch):
    calls = _setup(monkeypatch, {"2026-12-21": 100.0, "2026-12-22": 101.0})
    assert svc.get_price_moves("ZZCHECK", now=_KR_NOW) == {
        "threshold_pct": 5.0,
        "moves": [],
        "closes": [{"date": "2026-12-21", "close": 100.0}, {"date": "2026-12-22", "close": 101.0}],
    }
    assert len(calls["sql"]) == 1  # tickers 조회뿐


def test_unknown_ticker_is_none_and_fetches_nothing(monkeypatch):
    monkeypatch.setattr(svc, "query", lambda sql, params=None: [])
    monkeypatch.setattr(svc.mkt, "get_history_df", lambda *a, **k: pytest.fail("일봉을 부르면 안 된다"))
    assert svc.get_price_moves("ZZNONE", now=_KR_NOW) is None


def test_daily_bars_use_regular_session(monkeypatch):
    calls = _setup(monkeypatch, {"2026-12-21": 100.0, "2026-12-22": 101.0})
    svc.get_price_moves("zzcheck", now=_KR_NOW)
    args, kwargs = calls["history"][0]
    assert args == ("ZZCHECK", "KR", "KS", "daily")
    assert kwargs == {"yf_period": "3mo", "max_items": 40, "regular": True}


# ── 한 달 종가 ─────────────────────────────────────────────────────────

def _close_dates(result):
    return [c["date"] for c in result["closes"]]


def test_closes_start_one_trading_day_before_the_window_oldest_first(monkeypatch):
    _setup(monkeypatch, {
        "2026-11-26": 90.0,
        "2026-11-27": 100.0,  # 창(11-29~) 바로 앞 거래일
        "2026-11-30": 110.0,  # 창의 첫 거래일
        "2026-12-28": 111.0,
        "2026-12-29": 112.0,
    })
    assert svc.get_price_moves("ZZCHECK", now=_KR_NOW)["closes"] == [
        {"date": "2026-11-27", "close": 100.0},
        {"date": "2026-11-30", "close": 110.0},
        {"date": "2026-12-28", "close": 111.0},
        {"date": "2026-12-29", "close": 112.0},
    ]


def test_closes_start_at_the_first_bar_when_nothing_is_before_the_window(monkeypatch):
    """새로 상장한 종목 — 창 앞의 거래일이 없다."""
    _setup(monkeypatch, {"2026-12-21": 100.0, "2026-12-22": 101.0, "2026-12-23": 102.0})
    assert _close_dates(svc.get_price_moves("ZZCHECK", now=_KR_NOW)) == ["2026-12-21", "2026-12-22", "2026-12-23"]


@pytest.mark.parametrize("market,tz", [("KR", _SEOUL), ("US", _NY)])
def test_today_close_appears_only_after_16_local(monkeypatch, market, tz):
    _setup(monkeypatch, {"2026-12-28": 100.0, "2026-12-29": 110.0}, market=market)
    before = svc.get_price_moves("ZZCHECK", now=datetime(2026, 12, 29, 15, 59, tzinfo=tz))
    after = svc.get_price_moves("ZZCHECK", now=datetime(2026, 12, 29, 16, 0, tzinfo=tz))
    assert _close_dates(before) == ["2026-12-28"]
    assert _close_dates(after) == ["2026-12-28", "2026-12-29"]


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), 0.0])
def test_unusable_close_is_left_out_of_closes(monkeypatch, bad):
    _setup(monkeypatch, {"2026-12-21": 100.0, "2026-12-22": bad, "2026-12-23": 101.0})
    assert _close_dates(svc.get_price_moves("ZZCHECK", now=_KR_NOW)) == ["2026-12-21", "2026-12-23"]


def test_every_move_day_is_in_closes(monkeypatch):
    _setup(monkeypatch, {
        "2026-11-27": 100.0,
        "2026-11-29": 110.0,  # 창의 첫날(30일 전)
        "2026-12-10": 100.0,
        "2026-12-29": 120.0,  # 마지막 날
    })
    result = svc.get_price_moves("ZZCHECK", now=_KR_NOW)
    assert [m["date"] for m in result["moves"]] == ["2026-12-29", "2026-12-10", "2026-11-29"]
    assert {m["date"] for m in result["moves"]} <= set(_close_dates(result))


def test_no_trading_day_in_the_window_means_no_closes(monkeypatch):
    """거래가 멈춘 종목 — 창 앞의 하루만으로 선을 그리지 않는다."""
    _setup(monkeypatch, {"2026-11-26": 100.0, "2026-11-27": 110.0})
    result = svc.get_price_moves("ZZCHECK", now=_KR_NOW)
    assert (result["moves"], result["closes"]) == ([], [])


# ── 그 무렵 소식 ────────────────────────────────────────────────────────

# 목·금·월·화. 월요일(12-21)만 움직였다.
_MONDAY_MOVE = {"2026-12-17": 100.0, "2026-12-18": 100.0, "2026-12-21": 110.0, "2026-12-22": 110.0}


def test_monday_move_takes_friday_through_monday(monkeypatch):
    calls = _setup(
        monkeypatch, _MONDAY_MOVE,
        snapshots=[[
            _news("화", "2026-12-22 00:00"),
            _news("월", "2026-12-21 23:59"),
            _news("일", "2026-12-20 12:00"),
            _news("금", "2026-12-18 00:00"),
            _news("목", "2026-12-17 23:59"),
        ]],
        disclosures=[
            _disclosure("4", date(2026, 12, 22)),
            _disclosure("3", date(2026, 12, 21)),
            _disclosure("2", date(2026, 12, 18)),
            _disclosure("1", date(2026, 12, 17)),
        ],
    )
    [move] = svc.get_price_moves("ZZCHECK", now=_KR_NOW)["moves"]
    assert _titles(move) == ["월", "일", "금"]
    assert move["news"][0] == {"title": "월", "link": "https://news.example/월",
                               "publisher": "가상일보", "date": "2026-12-21"}
    assert move["disclosures"] == [
        {"rcept_no": "3", "rcept_dt": "2026-12-21", "report_nm": "주요사항보고서", "pblntf_ty": "B",
         "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=3"},
        {"rcept_no": "2", "rcept_dt": "2026-12-18", "report_nm": "주요사항보고서", "pblntf_ty": "B",
         "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=2"},
    ]
    params = {("snapshots" if "FROM snapshots" in s else "disclosures" if "stock_disclosures" in s else "tickers"): p
              for s, p in calls["sql"]}
    assert params["snapshots"] == ("ZZCHECK", date(2026, 12, 18))
    assert params["disclosures"] == ("ZZCHECK", date(2026, 12, 18), date(2026, 12, 21))


def test_us_news_time_is_utc_read_as_new_york_date(monkeypatch):
    """UTC 12-22 02:30 = 뉴욕 12-21 21:30 → 월요일 소식. UTC 12-18 04:59 = 뉴욕 목요일 → 빠진다."""
    _setup(monkeypatch, _MONDAY_MOVE, market="US", exchange="", snapshots=[[
        _news("월요일 밤", "2026-12-22 02:30"),
        _news("화요일 0시", "2026-12-22 05:00"),
        _news("목요일 밤", "2026-12-18 04:59"),
    ]])
    [move] = svc.get_price_moves("ZZCHECK", now=_US_NOW)["moves"]
    assert [(n["title"], n["date"]) for n in move["news"]] == [("월요일 밤", "2026-12-21")]


def test_kr_news_time_is_already_kst(monkeypatch):
    """대조군 — 같은 02:30 이 KR 에서는 적힌 날짜(화요일) 그대로라 월요일에 붙지 않는다."""
    _setup(monkeypatch, _MONDAY_MOVE, snapshots=[[_news("화요일 새벽", "2026-12-22 02:30")]])
    [move] = svc.get_price_moves("ZZCHECK", now=_KR_NOW)["moves"]
    assert move["news"] == []


def test_same_link_in_many_snapshots_appears_once(monkeypatch):
    item = _news("하나", "2026-12-21 09:00")
    no_link = {"title": "링크 없음", "publisher": "가상일보", "published_at": "2026-12-21 08:00"}
    _setup(monkeypatch, _MONDAY_MOVE, snapshots=[[item, no_link], None, [item, no_link]])
    [move] = svc.get_price_moves("ZZCHECK", now=_KR_NOW)["moves"]
    assert [(n["title"], n["link"]) for n in move["news"]] == [
        ("하나", "https://news.example/하나"), ("링크 없음", ""),
    ]


def test_news_with_unreadable_time_is_left_out(monkeypatch):
    _setup(monkeypatch, _MONDAY_MOVE, snapshots=[[
        _news("빈 시각", ""), _news("시각 없음", None), _news("다른 모양", "2026-12-21T09:00"),
        _news("정상", "2026-12-21 09:00"),
    ]])
    [move] = svc.get_price_moves("ZZCHECK", now=_KR_NOW)["moves"]
    assert _titles(move) == ["정상"]


def test_us_never_reads_disclosures(monkeypatch):
    calls = _setup(monkeypatch, _MONDAY_MOVE, market="US", exchange="")
    [move] = svc.get_price_moves("ZZCHECK", now=_US_NOW)["moves"]
    assert move["disclosures"] == []
    assert not [s for s, _ in calls["sql"] if "stock_disclosures" in s]


def test_disclosures_between_has_no_count_limit(monkeypatch):
    seen = {}
    rows = [_disclosure(str(i), date(2026, 12, 21) - timedelta(days=i % 3)) for i in range(25)]

    def fake_query(sql, params):
        seen["sql"], seen["params"] = sql, params
        return rows

    monkeypatch.setattr(disc, "query", fake_query)
    out = disc.get_disclosures_between("zzcheck", date(2026, 12, 18), date(2026, 12, 21))
    assert len(out) == 25
    assert "LIMIT" not in seen["sql"]
    assert "ORDER BY rcept_dt DESC" in seen["sql"]
    assert seen["params"] == ("ZZCHECK", date(2026, 12, 18), date(2026, 12, 21))
