"""task 45 — 일일 리포트 시장별(KR/US) 2배치 분리.

S3: storage.expected_report_date(market) / expected_report_dates() 시각인지 계산.
S4: /api/report/list 응답 last_scheduled_date 객체 형태 + 종목 추가 시 market별 기대날짜.
"""
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from services import storage

_KST = ZoneInfo("Asia/Seoul")
# 2026-06-15는 월요일(weekday=0).
_MON_2030 = datetime(2026, 6, 15, 20, 30, tzinfo=_KST)
_MON_1000 = datetime(2026, 6, 15, 10, 0, tzinfo=_KST)
_MON_0600 = datetime(2026, 6, 15, 6, 0, tzinfo=_KST)
_MON_0800 = datetime(2026, 6, 15, 8, 0, tzinfo=_KST)

_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]


def _sched(time, enabled=True, days=None):
    return {"enabled": enabled, "type": "weekly",
            "days": _WEEKDAYS if days is None else days, "time": time}


# ── S3: expected_report_date ────────────────────────────────────────────────

def test_kr_after_2030_returns_today(monkeypatch):
    """KR 배치(20:30)가 오늘 지났으면 오늘 날짜."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_2030)
    monkeypatch.setattr(storage.dates, "get_batch_schedule", lambda jid: _sched("20:30"))
    assert storage.expected_report_date("KR") == "2026-06-15"


def test_kr_before_2030_returns_prev_weekday(monkeypatch):
    """KR 배치 시각 전(오전)이면 직전 영업일(금요일 2026-06-12)."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_1000)
    monkeypatch.setattr(storage.dates, "get_batch_schedule", lambda jid: _sched("20:30"))
    assert storage.expected_report_date("KR") == "2026-06-12"


def test_us_after_0700_returns_today(monkeypatch):
    """US 배치(07:00)가 오늘 지났으면(오전 8시) 오늘."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_0800)
    monkeypatch.setattr(storage.dates, "get_batch_schedule", lambda jid: _sched("07:00"))
    assert storage.expected_report_date("US") == "2026-06-15"


def test_us_before_0700_returns_prev_weekday(monkeypatch):
    """US 배치 시각 전(06:00)이면 직전 영업일(금요일)."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_0600)
    monkeypatch.setattr(storage.dates, "get_batch_schedule", lambda jid: _sched("07:00"))
    assert storage.expected_report_date("US") == "2026-06-12"


def test_disabled_schedule_returns_today(monkeypatch):
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_1000)
    monkeypatch.setattr(storage.dates, "get_batch_schedule", lambda jid: _sched("20:30", enabled=False))
    assert storage.expected_report_date("KR") == "2026-06-15"


def test_non_scheduled_weekday_returns_prev_scheduled(monkeypatch):
    """오늘이 스케줄 요일이 아니면(월요일인데 화·수만 스케줄) 직전 스케줄 요일."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_2030)
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: _sched("20:30", days=["tue", "wed"]))
    # 직전 스케줄 요일 = 지난주 수요일 2026-06-10
    assert storage.expected_report_date("KR") == "2026-06-10"


def test_missing_schedule_returns_today(monkeypatch):
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_1000)
    monkeypatch.setattr(storage.dates, "get_batch_schedule", lambda jid: None)
    assert storage.expected_report_date("US") == "2026-06-15"


def test_expected_report_dates_returns_both_markets(monkeypatch):
    """expected_report_dates는 {KR, US} 객체 — KR/US 임계값이 달라 다른 날짜가 나올 수 있다."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_1000)  # 10:00: US 07:00은 지남, KR 20:30은 전

    def sched(jid):
        return _sched("20:30") if jid == "daily_report_kr" else _sched("07:00")

    monkeypatch.setattr(storage.dates, "get_batch_schedule", sched)
    dates = storage.expected_report_dates()
    assert dates == {"KR": "2026-06-12", "US": "2026-06-15"}


# ── S3: market 분류 (US가 비-KR 전부를 흡수) ──────────────────────────────────

def test_unknown_market_treated_as_us(monkeypatch):
    """알 수 없는 market 문자열은 US 배치로 매핑(누락 방지)."""
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: _MON_0800)
    seen = []
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: seen.append(jid) or _sched("07:00"))
    storage.expected_report_date("HK")
    assert seen == ["daily_report_us"]


# ── S4: /api/report/list 응답 형태 ───────────────────────────────────────────

def test_list_response_last_scheduled_date_is_object(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers.report import router
    from auth import get_current_user, get_current_user_or_api_key

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: "u1"
    app.dependency_overrides[get_current_user_or_api_key] = lambda: "u1"
    client = TestClient(app)

    with patch("routers.report.query", return_value=[]), \
         patch("routers.report.storage.get_full_portfolio", return_value={"stocks": [], "watchlist": []}), \
         patch("routers.report.storage.expected_report_dates",
               return_value={"KR": "2026-06-12", "US": "2026-06-15"}), \
         patch("routers.report.cache_svc.get_list", side_effect=lambda uid, f: f()):
        resp = client.get("/api/report/list")
    assert resp.status_code == 200
    lsd = resp.json()["last_scheduled_date"]
    assert lsd == {"KR": "2026-06-12", "US": "2026-06-15"}


# ── S4: 종목 추가 시 market별 기대날짜로 스냅샷 존재확인 ───────────────────────

def _add_client(module):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from auth import get_current_user
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_current_user] = lambda: "u1"
    return TestClient(app)


def _shared(ticker, name, market="US", exchange=""):
    """storage.get_shared_stock이 돌려주는 공용 한 행."""
    return {"ticker": ticker, "name": name, "market": market, "exchange": exchange,
            "competitors": [], "moat": "", "growth_plan": "", "is_etf": False}


def test_portfolio_add_kr_uses_kr_expected_date(monkeypatch):
    import routers.portfolio as portfolio
    client = _add_client(portfolio)
    captured = {}

    def db_q(sql, params=None):
        if "snapshots" in sql:
            captured["date"] = params[1]
            return [{"x": 1}]  # 존재 → 생성 큐잉 안 함
        return []

    with patch("routers.portfolio.storage.get_shared_stock", side_effect=[None, _shared("005930", "삼성전자", "KR", "KS")]), \
         patch("routers.portfolio.storage.set_custom_name"), \
         patch("routers.portfolio.is_admin", return_value=False), \
         patch("routers.portfolio.storage.get_holdings", return_value=[]), \
         patch("routers.portfolio.storage.get_stocks", return_value=[]), \
         patch("routers.portfolio.storage.save_stocks"), \
         patch("routers.portfolio.storage.save_holdings"), \
         patch("routers.portfolio.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.portfolio.market_svc.get_quote", return_value={}), \
         patch("routers.portfolio.market_svc.resolve_name", return_value="삼성전자"), \
         patch("routers.portfolio.storage.expected_report_date",
               side_effect=lambda m: "2026-06-12" if m == "KR" else "2026-06-15"), \
         patch("routers.portfolio.db_query", side_effect=db_q):
        resp = client.post("/api/portfolio", json={
            "ticker": "005930", "name": "삼성전자", "quantity": 1, "avg_cost": 70000.0,
            "market": "KR", "exchange": "KOSPI",
        })
    assert resp.status_code == 201
    assert captured["date"] == "2026-06-12"


# ── S4 (task#347): skip_holidays 스위치 — expected_report_date read-side 쌍둥이 ──────

def test_expected_date_skip_holidays_on_falls_back_past_holiday(monkeypatch):
    """스위치 on + 판정일이 휴장일 → 그 전 스케줄 요일로 폴백.

    실행 시각은 계획서가 든 2026-09-25(금, 21:00 KST) 그대로 쓰되, 휴장 판정은
    `market_session.is_session_day`를 목킹해 결정한다(실측: 실제 XKRX 캘린더는
    2026-09-24도 휴장이라 계획서의 '9/25→9/24' 폴백 쌍은 실제 캘린더로는 재현되지
    않는다 — 이 테스트는 목킹으로 폴백 로직 자체만 검증한다)."""
    from services import market_session
    fri_2100 = datetime(2026, 9, 25, 21, 0, tzinfo=_KST)
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: fri_2100)
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: {**_sched("20:30", days=_WEEKDAYS), "skip_holidays": True})
    monkeypatch.setattr(market_session, "exchange_for", lambda jid: "XKRX")
    monkeypatch.setattr(market_session, "is_session_day",
                        lambda exchange, d: d != date(2026, 9, 25))
    assert storage.expected_report_date("KR") == "2026-09-24"


def test_expected_date_skip_holidays_off_ignores_session_day(monkeypatch):
    """대조군 — 스위치 off면 판정일이 휴장이어도 요일 필터만 적용(현행 그대로)."""
    from services import market_session
    fri_2100 = datetime(2026, 9, 25, 21, 0, tzinfo=_KST)
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: fri_2100)
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: {**_sched("20:30", days=_WEEKDAYS), "skip_holidays": False})
    monkeypatch.setattr(market_session, "exchange_for", lambda jid: "XKRX")
    monkeypatch.setattr(market_session, "is_session_day",
                        lambda exchange, d: d != date(2026, 9, 25))
    assert storage.expected_report_date("KR") == "2026-09-25"


def test_expected_date_no_exchange_ignores_skip_holidays(monkeypatch):
    """exchange 미등록 job(session 판정 대상 아님)이면 skip_holidays on이어도 요일 필터만."""
    from services import market_session
    fri_2100 = datetime(2026, 9, 25, 21, 0, tzinfo=_KST)
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: fri_2100)
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: {**_sched("20:30", days=_WEEKDAYS), "skip_holidays": True})
    monkeypatch.setattr(market_session, "exchange_for", lambda jid: None)
    called = {"is_session_day": False}

    def _spy(exchange, d):
        called["is_session_day"] = True
        return False

    monkeypatch.setattr(market_session, "is_session_day", _spy)
    assert storage.expected_report_date("KR") == "2026-09-25"
    assert called["is_session_day"] is False


# US 배치(화~토 07:00 KST)는 전날 NYSE 세션을 박제한다 — 휴장은 리포트 날짜가 아니라
# 세션 판정일(리포트 날짜 −1일)로 본다. 아래는 목킹 없이 실제 XNYS 캘린더·레지스트리를 쓴다.
_TUE_TO_SAT = ["tue", "wed", "thu", "fri", "sat"]


@pytest.mark.parametrize("now, expected", [
    # 토 12/26 리포트의 세션은 성탄절(금) 휴장 → 목 12/24 세션을 박제한 12/25 리포트
    (datetime(2026, 12, 28, 10, 0, tzinfo=_KST), "2026-12-25"),
    (datetime(2026, 12, 26, 8, 0, tzinfo=_KST), "2026-12-25"),
    # 평소 토요일 — 금요일 세션을 박제한 토요일 리포트
    (datetime(2026, 12, 19, 8, 0, tzinfo=_KST), "2026-12-19"),
    # Labor Day(월 9/7) 다음 날 → 금 9/4 세션을 박제한 토 9/5 리포트
    (datetime(2026, 9, 8, 8, 0, tzinfo=_KST), "2026-09-05"),
])
def test_us_expected_date_judges_holiday_by_session_date(monkeypatch, now, expected):
    monkeypatch.setattr(storage.dates, "_now_kst", lambda: now)
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: {**_sched("07:00", days=_TUE_TO_SAT), "skip_holidays": True})
    assert storage.expected_report_date("US") == expected


def test_us_expected_date_skip_holidays_off_uses_weekday_only(monkeypatch):
    """대조군 — 스위치 off면 세션이 휴장이어도 직전 스케줄 요일(토 12/26)."""
    monkeypatch.setattr(storage.dates, "_now_kst",
                        lambda: datetime(2026, 12, 28, 10, 0, tzinfo=_KST))
    monkeypatch.setattr(storage.dates, "get_batch_schedule",
                        lambda jid: {**_sched("07:00", days=_TUE_TO_SAT), "skip_holidays": False})
    assert storage.expected_report_date("US") == "2026-12-26"


def test_watchlist_add_us_uses_us_expected_date(monkeypatch):
    import routers.watchlist as watchlist
    client = _add_client(watchlist)
    captured = {}

    def db_q(sql, params=None):
        if "snapshots" in sql:
            captured["date"] = params[1]
            return [{"x": 1}]
        return []

    with patch("routers.watchlist.storage.get_shared_stock", side_effect=[None, _shared("AAPL", "Apple")]), \
         patch("routers.watchlist.storage.set_custom_name"), \
         patch("routers.watchlist.is_admin", return_value=False), \
         patch("routers.watchlist.market_svc.get_quote", return_value={}), \
         patch("routers.watchlist.storage.get_holdings", return_value=[]), \
         patch("routers.watchlist.storage.get_watchlist_tickers", return_value=[]), \
         patch("routers.watchlist.storage.get_stocks", return_value=[]), \
         patch("routers.watchlist.storage.save_stocks"), \
         patch("routers.watchlist.storage.save_watchlist_tickers"), \
         patch("routers.watchlist.cache_svc.invalidate_portfolio_caches"), \
         patch("routers.watchlist.market_svc.resolve_name", return_value="Apple"), \
         patch("routers.watchlist.storage.expected_report_date",
               side_effect=lambda m: "2026-06-12" if m == "KR" else "2026-06-15"), \
         patch("routers.watchlist.db_query", side_effect=db_q):
        resp = client.post("/api/watchlist", json={
            "ticker": "AAPL", "name": "Apple", "market": "US", "exchange": "",
        })
    assert resp.status_code == 201
    assert captured["date"] == "2026-06-15"
