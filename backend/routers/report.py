from __future__ import annotations
import json
import logging
from typing import Optional
from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends, Body
from pathlib import Path
from datetime import date as _date
from services import storage, report_generator
from services import market as market_svc
from services import consensus as consensus_svc
from services import consensus_pipeline as _pipeline
from services import cache as cache_svc
from services import job_runs
from services import price_moves as price_moves_svc
from services.utils import sanitize as _sanitize
from services.progress import ProgressTracker, ProgressRegistry
from services.parallel import parallel_map
from services.db import query, execute
from auth import get_current_user, require_admin, get_current_user_or_api_key, require_admin_or_api_key, _API_KEY_USER_ID
from services import auth_service as _auth_svc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["report"])

SNAPSHOTS_DIR = Path(__file__).parent.parent / "snapshots"
REPORTS_DIR = Path(__file__).parent.parent / "reports"

_RSI_KEYS = ("rsi", "target_20", "target_25", "target_30", "target_70", "target_75", "target_80")
_SLIM_KEYS = (
    "name", "market", "price", "sector", "industry",
    "drop_from_high_20d", "target_mean", "target_high", "target_low",
    "buy", "hold", "sell", "per", "forward_per", "pbr", "finviz_recom",
)


def _slim_summary(data: dict) -> dict:
    """list_reports용 — financials/news/competitors_data 등 무거운 필드 제외."""
    s = {k: data.get(k) for k in _SLIM_KEYS}
    for rsi_field in ("daily_rsi", "weekly_rsi", "monthly_rsi"):
        rsi = data.get(rsi_field) or {}
        s[rsi_field] = {k: rsi[k] for k in _RSI_KEYS if k in rsi} if rsi else None
    vp = data.get("volume_profile") or {}
    s["volume_profile"] = {"poc": vp["poc"]} if vp.get("poc") is not None else None
    return _sanitize(s)

# 리포트 생성 진행상태는 **호출자별**로 분리한다 — 전역 싱글턴 하나였을 때는 두 사용자의
# 생성이 서로의 진행상태를 덮었고(진행률이 남의 종목을 가리킴), 겹친 두 실행의 increment가
# 합산돼 done > total 이 됐다(B77). generate_one은 require_admin이 아니라 get_current_user
# 게이트라 일반 사용자 둘이 실제로 부딪힌다.
_progress_by_user = ProgressRegistry()
# 진행상태 인자 없이 호출되는 경로(_run_generation 직접 호출)의 폴백 트래커.
_progress = ProgressTracker()
_backfill_progress = ProgressTracker(created=0)


@router.get("/report/progress")
def get_progress(user_id: str = Depends(get_current_user)):
    return _progress_by_user.peek(user_id)


@router.get("/report/backfill/progress")
def get_backfill_progress(_: str = Depends(get_current_user)):
    return _backfill_progress.get()


@router.post("/report/backfill", status_code=202)
def backfill_all(background_tasks: BackgroundTasks, days: int = 60, force: bool = False, user_id: str = Depends(require_admin)):
    portfolio = storage.get_global_portfolio()
    stocks = portfolio.get("stocks", []) + portfolio.get("watchlist", [])
    if not stocks:
        raise HTTPException(status_code=400, detail="No stocks in portfolio or watchlist")
    background_tasks.add_task(_run_backfill, stocks, days, force)
    return {"message": f"과거 {days}일 스냅샷 백필 시작: {len(stocks)}개 종목 (force={force})"}


def _run_backfill(stocks: list, days: int, force: bool = False):
    # 그룹이 전부 KR이면 daily_report_kr, 그 외(혼합·US 포함)는 daily_report_us로 기록.
    _batch_id = "daily_report_kr" if stocks and all(s.get("market") == "KR" for s in stocks) else "daily_report_us"
    with job_runs.record(_batch_id, "manual"):
        _backfill_progress.start(len(stocks))
        _backfill_progress.set(created=0)
        total_created = 0
        for stock in stocks:
            _backfill_progress.set(current=stock["ticker"])
            try:
                n = report_generator.backfill_ticker(stock, days=days, force=force)
                total_created += n
                cache_svc.invalidate(stock["ticker"])
            except Exception as e:
                logger.warning(f"[Backfill] Failed for {stock['ticker']}: {e}")
            _backfill_progress.increment()
            _backfill_progress.set(created=total_created)
        _backfill_progress.finish()


@router.post("/report/generate", status_code=202)
def generate_all(background_tasks: BackgroundTasks, tickers: Optional[str] = None, date: Optional[str] = None, user_id: str = Depends(require_admin_or_api_key)):
    portfolio = storage.get_global_portfolio()
    all_stocks = portfolio.get("stocks", []) + portfolio.get("watchlist", [])
    if tickers:
        ticker_set = {t.strip().upper() for t in tickers.split(',')}
        stocks = [s for s in all_stocks if s['ticker'].upper() in ticker_set]
    else:
        stocks = all_stocks
    if not stocks:
        raise HTTPException(status_code=400, detail="No stocks in portfolio or watchlist")
    tracker = _progress_by_user.for_key(user_id)
    if not tracker.try_start(len(stocks)):
        raise HTTPException(status_code=409, detail="리포트 생성이 이미 진행 중입니다")
    if date:
        background_tasks.add_task(_run_generation, stocks, date, tracker)
    else:
        # 명시 날짜가 없으면 종목 market별 기대날짜로 분리 생성(KR/US 기준일이 다름).
        by_market: dict = {}
        for s in stocks:
            by_market.setdefault((s.get("market") or "US") == "KR" and "KR" or "US", []).append(s)
        background_tasks.add_task(_run_generation_by_market, by_market, tracker)
    return {"message": f"Generating reports for {len(stocks)} stock(s)"}


@router.post("/report/generate/{ticker}", status_code=202)
def generate_one(ticker: str, background_tasks: BackgroundTasks, user_id: str = Depends(get_current_user)):
    from services.utils import find_ticker
    stock = find_ticker(storage.get_all_stocks(user_id), ticker)
    if not stock:
        raise HTTPException(status_code=404, detail=f"{ticker} not found in portfolio or watchlist")
    tracker = _progress_by_user.for_key(user_id)
    if not tracker.try_start(1):
        raise HTTPException(status_code=409, detail="리포트 생성이 이미 진행 중입니다")
    background_tasks.add_task(_run_generation, [stock], None, tracker)
    return {"message": f"Generating report for {ticker.upper()}"}


def _run_generation_by_market(by_market: dict, progress: Optional[ProgressTracker] = None):
    """market별 기대날짜로 그룹을 나눠 생성한다.

    finish()는 마지막 그룹 뒤 한 번만 호출한다 — 그룹마다 finish하면 첫 그룹이 끝나는 순간
    running=False가 되어 그 창의 재요청이 try_start를 통과하고, 남은 그룹의 increment와
    합산돼 다시 done > total 이 된다(B77).
    """
    p = progress or _progress
    try:
        for market, group in by_market.items():
            _run_generation(group, storage.expected_report_date(market), p, finish=False)
    finally:
        p.finish()


def _run_generation(stocks: list, target_date: str = None,
                    progress: Optional[ProgressTracker] = None, finish: bool = True):
    # start()는 호출한 엔드포인트에서 이미 호출함 — 여기서 이중 호출 금지
    p = progress or _progress

    def _process_one(stock):
        p.set(current=stock["ticker"])
        try:
            report_generator.generate_report_with_retry(stock, target_date=target_date)
            cache_svc.invalidate(stock["ticker"])
            _pipeline.run_daily([stock])
        except Exception as e:
            logger.warning(f"[Report] Failed for {stock['ticker']}: {e}")
            p.add_failed(stock["ticker"], str(e))
        finally:
            p.increment()

    # 그룹이 전부 KR이면 daily_report_kr, 그 외(혼합·US 포함)는 daily_report_us로 기록.
    _batch_id = "daily_report_kr" if stocks and all(s.get("market") == "KR" for s in stocks) else "daily_report_us"
    with job_runs.record(_batch_id, "manual"):
        try:
            parallel_map(_process_one, stocks, max_workers=5)
        finally:
            # finish를 빠뜨리면 running=True가 남아 그 사용자가 영구히 409를 받는다.
            if finish:
                p.finish()


def _read_snapshot(ticker: str, date_str: str) -> Optional[dict]:
    rows = query(
        "SELECT data FROM snapshots WHERE ticker = %s AND date = %s",
        (ticker.upper(), date_str),
    )
    if rows:
        return _sanitize(rows[0]["data"])
    # 로컬 파일 폴백
    for base in (SNAPSHOTS_DIR, REPORTS_DIR):
        path = base / ticker / f"{date_str}.json"
        if path.exists():
            return _sanitize(json.loads(path.read_text(encoding="utf-8")))
    return None


@router.get("/report/list")
def list_reports(scope: str = "mine", user_id: str = Depends(get_current_user_or_api_key)):
    all_scope = scope == "all" and user_id != _API_KEY_USER_ID
    if all_scope:
        caller = _auth_svc.get_user_by_id(user_id)
        if not caller or caller.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Admin only")

    def _build():
        if all_scope:
            portfolio = storage.get_global_portfolio()
            my_stocks = storage.get_all_stocks(user_id)
            my_tickers = {s["ticker"].upper() for s in my_stocks}
            my_pinned = {s["ticker"].upper() for s in my_stocks if s.get("pinned")}
        elif user_id == _API_KEY_USER_ID:
            portfolio = storage.get_global_portfolio()
            my_tickers = None
            my_pinned = set()
        else:
            portfolio = storage.get_full_portfolio(user_id)
            my_tickers = None
            my_pinned = None

        portfolio_stocks = {s["ticker"].upper(): s for s in portfolio.get("stocks", [])}
        portfolio_watchlist = {s["ticker"].upper(): s for s in portfolio.get("watchlist", [])}
        holding_tickers = set(portfolio_stocks.keys())
        watchlist_tickers = set(portfolio_watchlist.keys())

        user_tickers = holding_tickers | watchlist_tickers

        ticker_dates: dict = {}
        if user_tickers:
            date_rows = query(
                "SELECT ticker, date FROM snapshots WHERE ticker = ANY(%s) ORDER BY date DESC",
                (list(user_tickers),),
            )
            for r in date_rows:
                t = r["ticker"].upper()
                if t not in ticker_dates:
                    ticker_dates[t] = []
                ticker_dates[t].append(r["date"])

        # ticker별 최신 날짜 목록으로 data를 한 번에 fetch
        ticker_summary: dict = {}
        if ticker_dates:
            latest_dates = list({dates[0] for dates in ticker_dates.values()})
            summary_rows = query(
                "SELECT ticker, date, data FROM snapshots WHERE ticker = ANY(%s) AND date = ANY(%s)",
                (list(user_tickers), latest_dates),
            )
            for r in summary_rows:
                t = r["ticker"].upper()
                if t in ticker_dates and t not in ticker_summary \
                        and r["date"] == ticker_dates[t][0] and r.get("data"):
                    ticker_summary[t] = _slim_summary(r["data"])

        def _mk_entry(ticker, dates, category, stock_info, summary):
            market = stock_info.get("market") or (summary or {}).get("market", "US")
            e = {"name": stock_info.get("name") or ticker, "dates": dates, "category": category, "summary": summary, "market": market, "exchange": stock_info.get("exchange", ""), "is_etf": bool(stock_info.get("is_etf"))}
            e["pinned"] = (ticker in my_pinned) if my_pinned is not None else bool(stock_info.get("pinned"))
            if my_tickers is not None:
                e["is_mine"] = ticker in my_tickers
            return e

        # 목표가·의견수 정본 = daily_consensus_mart as-of(종목별 최신 리포트 날짜). ADR-0008.
        # N+1 방지: summary가 있는 티커만 배치 1쿼리(+폴백 1쿼리)로 일괄 조회.
        _asof_pairs = [(t, dates[0]) for t, dates in ticker_dates.items()
                       if ticker_summary.get(t) and dates]
        _asof_rows = consensus_svc.get_asof_batch(_asof_pairs) if _asof_pairs else {}

        result = {}
        for ticker, dates in ticker_dates.items():
            category = "holdings" if ticker in holding_tickers else "watchlist"
            summary = ticker_summary.get(ticker)
            if summary:
                row = _asof_rows.get(ticker)
                if row:
                    summary = dict(summary)
                    summary["buy"] = row["buy"]
                    summary["hold"] = row["hold"]
                    summary["sell"] = row["sell"]
                    for k in ("target_mean", "target_high", "target_low"):
                        if row.get(k) is not None:
                            summary[k] = row[k]
            stock_info = portfolio_stocks.get(ticker) or portfolio_watchlist.get(ticker) or {}
            # custom_name은 내 목록(get_full_portfolio)에만 있다 — scope=all·API 키는 공용 이름 그대로.
            if summary and stock_info.get("custom_name"):
                summary = {**summary, "name": stock_info["custom_name"]}
            result[ticker] = _mk_entry(ticker, dates, category, stock_info, summary)

        for ticker, stock in portfolio_stocks.items():
            if ticker not in result:
                result[ticker] = _mk_entry(ticker, [], "holdings", stock, None)
        for ticker, stock in portfolio_watchlist.items():
            if ticker not in result:
                result[ticker] = _mk_entry(ticker, [], "watchlist", stock, None)

        return {"stocks": result, "last_scheduled_date": storage.expected_report_dates()}

    if all_scope:
        return _build()
    return cache_svc.get_list(user_id, _build)


@router.get("/report/{ticker}/history")
def get_history(ticker: str, _: str = Depends(get_current_user)):
    upper = ticker.upper()
    # 목표가·의견 시계열은 지표 차트와 동일 정본(mart-first → consensus_history 폴백)에서 받는다. ADR-0008.
    series = consensus_svc.get_history(upper)
    srows = query("SELECT date, data FROM snapshots WHERE ticker = %s", (upper,))
    snap_by_date = {}
    for r in srows:
        raw = r["data"] or {}
        snap_by_date[str(r["date"])] = {
            "price": raw.get("price"),
            "target_high": raw.get("target_high"),
            "target_mean": raw.get("target_mean"),
            "target_low": raw.get("target_low"),
            "buy": raw.get("buy"),
            "hold": raw.get("hold"),
            "sell": raw.get("sell"),
            "rsi_daily": (raw.get("daily_rsi") or {}).get("rsi"),
            "rsi_weekly": (raw.get("weekly_rsi") or {}).get("rsi"),
            "rsi_monthly": (raw.get("monthly_rsi") or {}).get("rsi"),
        }

    if series:
        cons_by_date = {str(s["date"]): s for s in series}
        # mart∪snapshot 날짜 합집합으로 dense하게 구성(비교 드롭다운의 snapshot 날짜가 비지 않도록)
        result = []
        for d in sorted(set(cons_by_date) | set(snap_by_date)):
            snap = snap_by_date.get(d, {})
            # 목표가·의견은 정본 시계열 우선, 그 날짜가 없으면 snapshot 동결값 폴백
            src = cons_by_date.get(d) or snap
            result.append({
                "date": d,
                "price": snap.get("price"),
                "target_high": src.get("target_high"),
                "target_mean": src.get("target_mean"),
                "target_low": src.get("target_low"),
                "buy": src.get("buy"),
                "hold": src.get("hold"),
                "sell": src.get("sell"),
                "rsi_daily": snap.get("rsi_daily"),
                "rsi_weekly": snap.get("rsi_weekly"),
                "rsi_monthly": snap.get("rsi_monthly"),
                "has_snapshot": d in snap_by_date,
            })
        return result

    # 정본 데이터 없으면 snapshots fallback
    result = []
    for r in sorted(srows, key=lambda x: x["date"]):
        raw = r["data"] or {}
        result.append({
            "date": str(r["date"]),
            "price": raw.get("price"),
            "target_high": raw.get("target_high"),
            "target_mean": raw.get("target_mean"),
            "target_low": raw.get("target_low"),
            "buy": raw.get("buy"),
            "hold": raw.get("hold"),
            "sell": raw.get("sell"),
            "rsi_daily": (raw.get("daily_rsi") or {}).get("rsi"),
            "rsi_weekly": (raw.get("weekly_rsi") or {}).get("rsi"),
            "rsi_monthly": (raw.get("monthly_rsi") or {}).get("rsi"),
            "has_snapshot": True,
        })
    return result


# /report/{ticker}/moves 도 catch-all /report/{ticker}/{date_str} 보다 먼저 등록해야 한다.
@router.get("/report/{ticker}/moves")
def get_moves(ticker: str, _: str = Depends(get_current_user)):
    try:
        result = price_moves_svc.get_price_moves(ticker)
    except price_moves_svc.DailyBarsUnavailable as e:
        logger.warning("price moves unavailable: %s", e)
        raise HTTPException(status_code=502, detail="Daily price data unavailable")
    if result is None:
        raise HTTPException(status_code=404, detail="Ticker not found")
    return _sanitize(result)


@router.get("/report/backlog/pending")
def get_pending_backlog(user_id: str = Depends(get_current_user_or_api_key)):
    from services.backlog import get_pending_backlog as _get_pending, BACKLOG_EXTRACTION_PROMPT
    return {"prompt": BACKLOG_EXTRACTION_PROMPT, "items": _get_pending()}


@router.post("/report/backlog/refresh-all", status_code=202)
def refresh_all_backlog(background_tasks: BackgroundTasks, user_id: str = Depends(require_admin)):
    background_tasks.add_task(_run_backlog_all)
    return {"message": "수주잔고 전 종목 수집 시작"}


def _run_backlog_all():
    from services.backlog import fetch_all_backlog
    with job_runs.record("backlog_fetch", "manual"):
        fetch_all_backlog()


@router.post("/report/disclosures/refresh", status_code=202)
def refresh_all_disclosures(background_tasks: BackgroundTasks, user_id: str = Depends(require_admin)):
    background_tasks.add_task(_run_disclosures_all)
    return {"message": "공시 피드 전 종목 수집 시작"}


def _run_disclosures_all():
    from services.disclosures import fetch_all_disclosures
    with job_runs.record("disclosure_fetch", "manual"):
        fetch_all_disclosures()


@router.post("/report/us-supply/refresh", status_code=202)
def refresh_all_us_supply(background_tasks: BackgroundTasks, user_id: str = Depends(require_admin)):
    background_tasks.add_task(_run_us_supply_all)
    return {"message": "US 공매도·기관 보유 전 종목 수집 시작"}


def _run_us_supply_all():
    from services.us_supply import fetch_all_us_supply
    with job_runs.record("us_supply_fetch", "manual"):
        fetch_all_us_supply()


@router.post("/report/insider-trades/refresh", status_code=202)
def refresh_all_insider_trades(background_tasks: BackgroundTasks, user_id: str = Depends(require_admin)):
    background_tasks.add_task(_run_insider_trades_all)
    return {"message": "내부자 지분공시 전 종목 수집 시작"}


def _run_insider_trades_all():
    from services.insider_trades import fetch_all_insider_trades
    with job_runs.record("insider_fetch", "manual"):
        fetch_all_insider_trades()


@router.post("/report/agm/refresh", status_code=202)
def refresh_all_agm(background_tasks: BackgroundTasks, user_id: str = Depends(require_admin)):
    background_tasks.add_task(_run_agm_all)
    return {"message": "주총 일시 전 종목 수집 시작"}


def _run_agm_all():
    from services.agm import fetch_agm_meeting_dates
    with job_runs.record("agm_fetch", "manual"):
        fetch_agm_meeting_dates()


# /report/{ticker}/us-supply 도 catch-all /report/{ticker}/{date_str} 보다 먼저
# 등록해야 한다(backlog/disclosures/insider-trades와 동일 라우트 순서 함정 — 5번째 재발 방지).
# 저장값만 읽음(요청경로 라이브 yfinance 0). KR·무데이터는 {short:null, institutional:[]} graceful.
@router.get("/report/{ticker}/us-supply")
def get_us_supply_route(ticker: str, user_id: str = Depends(get_current_user_or_api_key)):
    from services.us_supply import get_us_supply
    stored = get_us_supply(ticker)
    if stored is None:
        return {"short": None, "institutional": []}
    return {
        "short": {
            "short_pct_float": stored.get("short_pct_float"),
            "short_ratio": stored.get("short_ratio"),
            "shares_short": stored.get("shares_short"),
            "date_short_interest": stored.get("date_short_interest"),
        },
        "institutional": stored.get("institutional_holders") or [],
        "fetched_at": stored.get("fetched_at"),
    }


# /report/{ticker}/backlog 은 catch-all /report/{ticker}/{date_str} 보다 먼저
# 등록해야 한다. 아니면 "backlog"가 date_str로 매칭돼 snapshots를 date='backlog'로
# 조회하다 500이 난다 (enrich/batch와 동일 클래스의 라우트 순서 함정).
@router.get("/report/{ticker}/backlog")
def get_backlog(ticker: str, _: str = Depends(get_current_user)):
    from services.backlog import get_backlog as _get_backlog
    return _get_backlog(ticker)


# /report/{ticker}/disclosures 도 catch-all /report/{ticker}/{date_str} 보다 먼저
# 등록해야 한다(backlog와 동일 라우트 순서 함정).
@router.get("/report/{ticker}/disclosures")
def get_disclosures(ticker: str, _: str = Depends(get_current_user)):
    from services.disclosures import get_disclosures as _get_disclosures
    return _get_disclosures(ticker)


# /report/{ticker}/insider-trades 도 catch-all /report/{ticker}/{date_str} 보다 먼저
# 등록해야 한다(backlog/disclosures와 동일 라우트 순서 함정 — 4번째 재발 방지).
# 저장값만 읽음(요청경로 라이브 DART 0). US·corp_code 미매핑·무데이터는 빈 결과 graceful.
@router.get("/report/{ticker}/insider-trades")
def get_insider_trades_route(ticker: str, _: str = Depends(get_current_user)):
    from services.insider_trades import get_insider_trades, compute_net_signal
    return {"trades": get_insider_trades(ticker), "signal": compute_net_signal(ticker)}


# /report/{ticker}/us-insider 도 catch-all /report/{ticker}/{date_str} 보다 먼저
# 등록해야 한다(5번째 재발 방지). 저장값만 읽음(요청경로 라이브 yfinance 0).
# KR·무데이터는 {transactions:[], net:{}} graceful.
@router.get("/report/{ticker}/us-insider")
def get_us_insider_route(ticker: str, user_id: str = Depends(get_current_user_or_api_key)):
    from services.us_supply import get_us_insider
    stored = get_us_insider(ticker)
    if stored is None:
        return {"transactions": [], "net": {}}
    return {
        "transactions": stored.get("insider_transactions") or [],
        "net": stored.get("insider_net") or {},
        "fetched_at": stored.get("fetched_at"),
    }


# /report/{ticker}/earnings-comparison 도 catch-all /report/{ticker}/{date_str} 보다 먼저
# 등록해야 한다(동일 라우트 순서 함정). 저장된 스냅샷만 읽음(요청경로 라이브 호출 0).
@router.get("/report/{ticker}/earnings-comparison")
def get_earnings_comparison_route(ticker: str, _: str = Depends(get_current_user)):
    from services.earnings_comparison import get_earnings_comparison
    return get_earnings_comparison(ticker)


@router.get("/report/{ticker}/{date_str}")
def get_report(ticker: str, date_str: str, user_id: str = Depends(get_current_user_or_api_key)):
    # 경로 조각을 검증 없이 넘기면 `snapshots.date`(date 컬럼) 캐스트에서 InvalidDatetimeFormat이
    # 미포착 예외로 올라가 500이 된다(B80, 라이브 실측). 형제 analyst_reports.get_detail과 같은 가드이며,
    # 반드시 cache_svc.get_snapshot **앞**에 있어야 한다 — 뒤에 두면 로더가 이미 DB에 닿는다.
    try:
        _date.fromisoformat(date_str)
    except ValueError:
        raise HTTPException(status_code=404, detail="Report not found")
    upper = ticker.upper()
    summary = cache_svc.get_snapshot(upper, date_str, lambda: _read_snapshot(upper, date_str))
    if summary is None:
        raise HTTPException(status_code=404, detail="Report not found")
    # 목표가·의견수 정본 = daily_consensus_mart (base_date<=리포트날짜 최신 = as-of-date). ADR-0008.
    # 목록·대시보드와 동일 헬퍼를 호출해 세 화면의 값 정합을 코드 구조로 보장한다.
    summary = consensus_svc.apply_asof(summary, upper, date_str)
    enriched_at = None
    ea_rows = query(
        """
        SELECT t.enriched_at, t.is_etf, t.analyst_target, us.custom_name
        FROM tickers t
        LEFT JOIN user_stocks us ON us.ticker = t.ticker AND us.user_id = %s
        WHERE t.ticker = %s
        """,
        (None if user_id == _API_KEY_USER_ID else user_id, upper),  # API 키 표식은 uuid가 아니다
    )
    summary = dict(summary)  # 모두가 함께 쓰는 스냅샷 캐시의 dict는 고치지 않는다
    summary["shared_name"] = summary.get("name") or upper  # 랭킹의 리포트 창은 공용 이름을 보인다
    if ea_rows and ea_rows[0].get("custom_name"):
        summary["name"] = ea_rows[0]["custom_name"]
    summary["is_etf"] = bool(ea_rows[0].get("is_etf")) if ea_rows else False
    summary["analyst_target"] = bool(ea_rows[0].get("analyst_target")) if ea_rows else False
    if ea_rows and ea_rows[0].get("enriched_at"):
        enriched_at = ea_rows[0]["enriched_at"].isoformat()
    return {"ticker": upper, "date": date_str, "summary": summary, "enriched_at": enriched_at}


_consensus_progress = ProgressTracker()


@router.get("/consensus/batch/progress")
def get_consensus_batch_progress(_: str = Depends(get_current_user)):
    return _consensus_progress.get()


@router.post("/consensus/batch", status_code=202)
def batch_consensus(background_tasks: BackgroundTasks, days: int = 180, force: bool = False, user_id: str = Depends(require_admin)):
    portfolio = storage.get_global_portfolio()
    stocks = portfolio.get("stocks", []) + portfolio.get("watchlist", [])
    if not stocks:
        raise HTTPException(status_code=400, detail="No stocks in portfolio or watchlist")
    background_tasks.add_task(_run_consensus_batch, stocks, days, force)
    return {"message": f"컨센서스 수집/백필 시작: {len(stocks)}개 종목"}


def _run_consensus_batch(stocks: list, days: int = 180, force: bool = False):
    with job_runs.record("consensus", "manual"):
        _consensus_progress.start(len(stocks))
        for stock in stocks:
            _consensus_progress.set(current=stock["ticker"])
            try:
                _pipeline.backfill([stock], days, force)
            except Exception as e:
                logger.warning(f"[Consensus] backfill failed for {stock['ticker']}: {e}")
            _consensus_progress.increment()
        _consensus_progress.finish()


@router.get("/consensus/{ticker}")
def get_consensus(ticker: str, _: str = Depends(get_current_user)):
    return consensus_svc.get_history(ticker)


def _require_owner_or_admin(user_id: str, upper: str) -> None:
    """호출자의 보유·관심 목록에 없고 admin도 아니면 403 (B50, task#291).

    전역 공유 snapshots·daily_consensus_mart를 바꾸는 엔드포인트의 공통 가드.
    admin은 리포트 목록 scope=all("그외" 탭)로 남의 종목 상세를 열 수 있으므로
    소유권만으로 게이트하면 그 경로가 깨진다(list_reports의 role 판정과 같은 패턴).
    caller 조회 실패는 fail-closed. 호출부는 스냅샷 query보다 먼저 부를 것 —
    거부가 DB에 닿지 않아야 무쓰기 게이트가 성립한다.
    """
    from services.utils import find_ticker
    if find_ticker(storage.get_all_stocks(user_id), upper):
        return
    caller = _auth_svc.get_user_by_id(user_id)
    if not caller or caller.get("role") != "admin":
        raise HTTPException(status_code=403, detail="권한이 없습니다")


@router.post("/report/{ticker}/refresh-analyst")
def refresh_analyst(ticker: str, user_id: str = Depends(get_current_user)):
    import yfinance as yf
    upper = ticker.upper()
    _require_owner_or_admin(user_id, upper)
    rows = query(
        "SELECT date, data FROM snapshots WHERE ticker = %s ORDER BY date DESC LIMIT 1",
        (upper,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="리포트를 먼저 생성하세요")
    row = rows[0]
    snap_date = row["date"]
    summary = row["data"] or {}
    market = summary.get("market", "US")
    exchange = summary.get("exchange")

    analyst = market_svc.get_analyst_data(upper, market, exchange)
    # 스냅샷에 price를 박제(아래 UPDATE)하므로 리포트 기준=KRX 정규장 종가(regular=True, .forge/adr/0020).
    quote = market_svc.get_quote(upper, market, exchange or "", regular=True)
    price = quote.get("price") or None

    patched: dict = {}
    for k in ("target_mean", "target_high", "target_low", "buy", "hold", "sell"):
        if analyst.get(k) is not None:
            summary[k] = analyst[k]
            patched[k] = analyst[k]
    if price:
        summary["price"] = price
        patched["price"] = price
        try:
            from services import market as _mkt
            yf_sym = _mkt._yf_sym(upper, market, exchange or "")
            hist = yf.Ticker(yf_sym).history(period="1mo")
            if not hist.empty:
                high_20d = round(float(hist["High"].tail(20).max()), 2)
                drop = round((price - high_20d) / high_20d * 100, 2)
                summary["drop_from_high_20d"] = drop
                patched["drop_from_high_20d"] = drop
        except Exception as e:
            logger.warning("[Report] refresh_analyst drop_from_high_20d 계산 실패: %s", e)
            pass

    if not patched:
        raise HTTPException(status_code=502, detail="데이터를 가져올 수 없습니다")
    execute(
        "UPDATE snapshots SET data = %s WHERE ticker = %s AND date = %s",
        (json.dumps(summary), upper, snap_date),
    )
    cache_svc.invalidate(upper)
    return patched


@router.post("/consensus/{ticker}/backfill")
def backfill_consensus(ticker: str, days: int = 180, force: bool = False, user_id: str = Depends(get_current_user)):
    upper = ticker.upper()
    _require_owner_or_admin(user_id, upper)
    rows = query(
        "SELECT date, data FROM snapshots WHERE ticker = %s ORDER BY date DESC LIMIT 1",
        (upper,),
    )
    if not rows:
        raise HTTPException(status_code=400, detail="리포트를 먼저 생성하세요")
    summary = rows[0]["data"] or {}
    market = summary.get("market", "US")
    # 정본 = daily_consensus_mart. _pipeline.backfill이 raw_reports upsert 후 마트 재계산 (ADR-0008).
    added = _pipeline.backfill([{"ticker": upper, "market": market}], days, force)
    return {"added": added}


@router.put("/report/{ticker}/backlog")
def put_backlog(ticker: str, entries: list = Body(...), user_id: str = Depends(require_admin_or_api_key)):
    from services.backlog import save_llm_backlog
    save_llm_backlog(ticker, entries)
    return {"ticker": ticker.upper(), "saved": len(entries)}


@router.post("/report/{ticker}/backlog/refresh", status_code=202)
def refresh_backlog(ticker: str, user_id: str = Depends(require_admin)):
    from services.backlog import fetch_and_save_backlog
    result = fetch_and_save_backlog(ticker)
    return {"ticker": ticker.upper(), "count": len(result), "entries": result}
