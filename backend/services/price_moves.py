"""크게 움직인 날 — 최근 30일 일봉에서 하루 등락이 큰 날을 고르고 그 무렵 소식을 붙인다.

소식은 움직인 **원인이 아니라** 직전 거래일부터 그날까지 나온 뉴스·공시다.
등락은 저장된 스냅샷 가격이 아니라 일봉에서 구한다 — 스냅샷 날짜는 배치(거래일 다음 날)와
백필(거래일)의 뜻이 섞여 있고, 빠진 날·액면분할이 가짜 등락이 된다.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from services import market as mkt
from services.db import query
from services.digest_service import ANOMALY_THRESHOLD
from services.disclosures import get_disclosures_between

_WINDOW_DAYS = 30
# 이 시각 전이면 현지 오늘 봉은 아직 끝나지 않은 것으로 본다(KRX 15:30·미국 16:00 마감).
_CLOSED_HOUR = 16
_KST = ZoneInfo("Asia/Seoul")
_ET = ZoneInfo("America/New_York")


class DailyBarsUnavailable(Exception):
    """일봉을 받지 못했다 — '움직인 날 없음'과 구분한다."""


def get_price_moves(ticker: str, now: datetime | None = None) -> dict | None:
    """최근 30일의 움직인 날과 그 무렵 소식(최신순), 한 달 종가(과거→현재). 모르는 종목이면 None.

    now는 시간대가 있는 datetime(기본: 지금)."""
    ticker = ticker.upper()
    rows = query("SELECT market, exchange FROM tickers WHERE ticker = %s", (ticker,))
    if not rows:
        return None
    market = rows[0]["market"]
    tz = _KST if market == "KR" else _ET
    now = (now or datetime.now(timezone.utc)).astimezone(tz)

    closes = _daily_closes(ticker, market, rows[0]["exchange"])
    if now.hour < _CLOSED_HOUR:
        closes = [c for c in closes if c[0] < now.date()]
    since = now.date() - timedelta(days=_WINDOW_DAYS)
    moves = _big_moves(closes, since)
    news = _stored_news(ticker, market, moves[-1][0]) if moves else []
    disclosures = get_disclosures_between(ticker, moves[-1][0], moves[0][1]) if moves and market == "KR" else []

    return {
        "threshold_pct": ANOMALY_THRESHOLD,
        "moves": [
            {
                "date": day.isoformat(),
                "change_pct": pct,
                "news": [n for n in news if prev.isoformat() <= n["date"] <= day.isoformat()],
                "disclosures": [d for d in disclosures if prev.isoformat() <= d["rcept_dt"] <= day.isoformat()],
            }
            for prev, day, pct in moves
        ],
        "closes": [{"date": day.isoformat(), "close": close} for day, close in _month_closes(closes, since)],
    }


def _daily_closes(ticker: str, market: str, exchange: str) -> list[tuple[date, float]]:
    """(거래일, 종가) 과거→현재. 쓸 수 있는 종가가 하나도 없으면 예외."""
    df = mkt.get_history_df(ticker, market, exchange, "daily", yf_period="3mo", max_items=40, regular=True)
    closes = [] if df.empty else [
        (ts.date(), float(close)) for ts, close in df["Close"].items()
        # 0 이하의 종가는 조회 실패가 시세처럼 온 것이다(services/CLAUDE.md의 close_price 규약).
        if close is not None and math.isfinite(close) and close > 0
    ]
    if not closes:
        raise DailyBarsUnavailable(f"일봉 없음: {ticker}")
    return closes


def _month_closes(closes: list[tuple[date, float]], since: date) -> list[tuple[date, float]]:
    """since 이후 종가와 그 바로 앞 거래일 하나(첫날의 등락도 선으로 보이게). since 이후가 없으면 []."""
    first = next((i for i, (day, _) in enumerate(closes) if day >= since), None)
    return [] if first is None else closes[max(first - 1, 0):]


def _big_moves(closes: list[tuple[date, float]], since: date) -> list[tuple[date, date, float]]:
    """(직전 거래일, 움직인 날, 등락률%) 최신순."""
    out = []
    for (prev, prev_close), (day, close) in zip(closes, closes[1:]):
        pct = round((close / prev_close - 1) * 100, 2)
        if day >= since and abs(pct) >= ANOMALY_THRESHOLD:
            out.append((prev, day, pct))
    return out[::-1]


def _stored_news(ticker: str, market: str, since: date) -> list[dict]:
    """since 이후 스냅샷에 박제된 뉴스(최신순, 링크 중복 제거). date는 시장 현지 날짜.

    스냅샷 날짜에 상한을 두지 않는다 — 나중에 만든 리포트에도 그 무렵 기사가 남아 있다."""
    rows = query(
        "SELECT data->'news' AS news FROM snapshots WHERE ticker = %s AND date >= %s ORDER BY date DESC",
        (ticker, since),
    )
    seen = set()
    out = []
    for item in (n for r in rows for n in r["news"] or []):
        link = item.get("link") or ""
        key = link or item["title"]
        published = _local_time(item.get("published_at"), market)
        if published is None or key in seen:
            continue
        seen.add(key)
        out.append((published, {
            "title": item["title"],
            "link": link,
            "publisher": item.get("publisher") or "",
            "date": published.date().isoformat(),
        }))
    out.sort(key=lambda x: x[0], reverse=True)
    return [n for _, n in out]


def _local_time(published_at: str | None, market: str) -> datetime | None:
    """scraper가 적은 'YYYY-MM-DD HH:MM'을 시장 현지 시각으로. KR은 KST, US는 UTC로 적혀 있다."""
    try:
        parsed = datetime.strptime(published_at or "", "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    if market == "KR":
        return parsed.replace(tzinfo=_KST)
    return parsed.replace(tzinfo=timezone.utc).astimezone(_ET)
