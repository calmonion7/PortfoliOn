import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

from services import market_session
from services.market_session import is_session_day, session_date_for, exchange_for

_KST = ZoneInfo("Asia/Seoul")


def test_xkrx_holiday_false():
    assert is_session_day("XKRX", date(2026, 9, 25)) is False  # 추석


def test_xkrx_regular_day_true():
    assert is_session_day("XKRX", date(2026, 9, 28)) is True


def test_xnys_holiday_false():
    assert is_session_day("XNYS", date(2026, 9, 7)) is False  # Labor Day


def test_out_of_range_fail_open_true():
    assert is_session_day("XKRX", date(2028, 1, 3)) is True


def test_session_date_for_us_offset_minus_one():
    # 화요일 07:00 KST 실행 → 판정일은 전날(월요일)
    run_dt = datetime(2026, 9, 15, 7, 0, tzinfo=_KST)
    assert session_date_for("daily_report_us", run_dt) == date(2026, 9, 14)


def test_session_date_for_kr_offset_zero():
    run_dt = datetime(2026, 9, 15, 20, 30, tzinfo=_KST)
    assert session_date_for("daily_report_kr", run_dt) == date(2026, 9, 15)


def test_session_date_for_no_exchange_returns_none():
    run_dt = datetime(2026, 9, 15, 9, 0, tzinfo=_KST)
    assert session_date_for("us_rankings_fetch", run_dt) is None


def test_exchange_for():
    assert exchange_for("daily_report_kr") == "XKRX"
    assert exchange_for("daily_report_us") == "XNYS"
    assert exchange_for("us_rankings_fetch") is None
    assert exchange_for("nonexistent_job") is None


# ── 첫 달력 읽기의 동시성 — 겹치면 라이브러리가 오류를 내고 fail-open이 휴장일을 영업일로 답한다 ──

def _judge_concurrently(monkeypatch, targets):
    """빈 캐시에서 `targets`의 (거래소, 날짜)를 스레드 하나씩 동시에 판정한다.

    가짜 로더는 두 읽기가 barrier에서 만나면(=겹치면) 라이브러리처럼 ValueError를 내고,
    상대가 못 들어와 barrier가 깨지면(=차례로 읽으면) 진짜 달력을 준다.
    반환: (판정 목록, 로더가 불린 거래소 목록)."""
    real_get_calendar = market_session.xcals.get_calendar
    gate = threading.Barrier(2, timeout=0.5)
    loads = []

    def fake_get_calendar(exchange):
        loads.append(exchange)
        try:
            gate.wait()
        except threading.BrokenBarrierError:
            return real_get_calendar(exchange)
        raise ValueError("Length of values")

    monkeypatch.setattr(market_session, "_CALENDARS", {})
    monkeypatch.setattr(market_session.xcals, "get_calendar", fake_get_calendar)

    results = [None] * len(targets)

    def judge(i, exchange, day):
        results[i] = is_session_day(exchange, day)

    threads = [threading.Thread(target=judge, args=(i, *t), daemon=True)
               for i, t in enumerate(targets)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not any(t.is_alive() for t in threads), "데드락 — 스레드가 끝나지 않았다"
    return results, loads


def test_concurrent_first_load_same_exchange_keeps_holiday(monkeypatch):
    chuseok = ("XKRX", date(2026, 9, 25))
    results, loads = _judge_concurrently(monkeypatch, [chuseok, chuseok])
    assert results == [False, False]
    assert loads == ["XKRX"]


def test_concurrent_first_load_different_exchanges_keeps_holiday(monkeypatch):
    results, loads = _judge_concurrently(
        monkeypatch, [("XKRX", date(2026, 9, 25)), ("XNYS", date(2026, 9, 7))])
    assert results == [False, False]
    assert sorted(loads) == ["XKRX", "XNYS"]
