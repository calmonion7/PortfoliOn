from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
<<<<<<< HEAD
from typing import List, Optional
from services import storage, errors, cache as cache_svc, report_generator, consensus_pipeline as _pipeline
from services import market as market_svc
from services.utils import ticker_exists_in, find_ticker, infer_market, is_valid_ticker
=======
from typing import List, Literal
from services import storage, errors, cache as cache_svc, report_generator, consensus_pipeline as _pipeline
from services import market as market_svc
from services.utils import ticker_exists_in, find_ticker, is_valid_ticker, clean_tickers, clean_exchange
>>>>>>> refs/pipeline/main
from services.db import query as db_query
from auth import get_current_user, is_admin
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


def _generate_with_consensus(stock_dict: dict):
    report_generator.generate_report(stock_dict, target_date=stock_dict.get("_target_date"))
    ticker = stock_dict["ticker"]
    cache_svc.invalidate(ticker)
    try:
        # 정본 = daily_consensus_mart (ADR-0008). consensus_history 직접 적재(legacy) 대신 파이프라인 경유.
        _pipeline.backfill([stock_dict], days=180)
    except Exception as e:
        logger.warning(f"[AutoReport] consensus backfill failed for {ticker}: {e}")


def _generate_etf_report(stock_dict: dict):
    report_generator.generate_report(stock_dict, target_date=stock_dict.get("_target_date"))
    cache_svc.invalidate(stock_dict["ticker"])


class WatchlistStock(BaseModel):
    ticker: str
    name: str = ""  # 받기만 하고 저장하지 않는다 — 이름은 시세 제공처의 공식 이름을 쓴다
    competitors: List[str] = []
<<<<<<< HEAD
    market: str = "US"
=======
    market: Literal["US", "KR"] = "US"
>>>>>>> refs/pipeline/main
    exchange: str = ""
    security_type: str = "EQUITY"

    @field_validator("ticker")
    @classmethod
    def _validate_ticker(cls, v: str) -> str:
        v = v.strip().upper()
        if not is_valid_ticker(v):
            raise ValueError("ticker must be 1-15 chars of letters, digits, '.' or '-'")
        return v

    @field_validator("competitors")
    @classmethod
    def _clean_competitors(cls, v: List[str]) -> List[str]:
        return clean_tickers(v)

    @field_validator("exchange")
    @classmethod
    def _clean_exchange(cls, v: str) -> str:
        return clean_exchange(v)


class WatchlistStockUpdate(WatchlistStock):
    name: Optional[str] = None  # 없으면 이름을 고치지 않은 것이다


class PromotePayload(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    quantity: float = Field(..., gt=0)
    avg_cost: float = Field(..., gt=0)


@router.get("")
def get_watchlist(user_id: str = Depends(get_current_user)):
    tickers = storage.get_watchlist_tickers(user_id)
    stocks_by_ticker = {s["ticker"]: s for s in storage.get_stocks(user_id)}
    return [
        stocks_by_ticker.get(t, {"ticker": t, "name": t, "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""})
        for t in tickers
    ]


@router.post("", status_code=201)
def add_watchlist_stock(stock: WatchlistStock, background_tasks: BackgroundTasks, user_id: str = Depends(get_current_user)):
    # 공용 정보(tickers)가 있으면 그 값을, 처음 나온 종목이면 종목코드로 시장을 정한다 — 요청의 market은 쓰지 않는다
    shared = storage.get_shared_stock(stock.ticker)
    if shared:
        market, exchange = shared["market"], shared["exchange"]
    else:
        market = infer_market(stock.ticker)
        exchange = "" if market == "US" else (stock.exchange if stock.exchange in ("KS", "KQ") else "KS")

    quote = None
    if market == "KR":
        quote = market_svc.get_quote(stock.ticker, "KR", exchange)
        if quote.get("delisted"):
            raise HTTPException(status_code=422, detail="상장폐지 종목입니다. 등록할 수 없습니다.")

    holdings = storage.get_holdings(user_id)
    watchlist = storage.get_watchlist_tickers(user_id)
    all_tickers = [h["ticker"].upper() for h in holdings] + [t.upper() for t in watchlist]
    if stock.ticker.upper() in all_tickers:
        raise errors.already_exists(stock.ticker)

    # 공용 이름이라 요청의 name은 쓰지 않고 시세 제공처 이름만 쓴다(없으면 저장된 이름, 그것도 없으면 티커)
    name = market_svc.resolve_name(stock.ticker, stock.market, stock.exchange, "", quote=quote)

    stocks = storage.get_stocks(user_id)
    if not ticker_exists_in(stocks, stock.ticker):
        admin = is_admin(user_id)
        # 처음 나온 종목의 공용 이름: 관리자가 적은 이름, 그 밖에는 시세의 실명
        name = shared["name"] if shared else market_svc.resolve_name(
            stock.ticker, market, exchange, stock.name if admin else "", quote=quote)
        storage.save_stocks(user_id, [{
<<<<<<< HEAD
            "ticker": stock.ticker, "name": name, "market": market, "exchange": exchange,
=======
            "ticker": stock.ticker.upper(), "name": name,
            "competitors": stock.competitors,
            "market": stock.market, "exchange": stock.exchange,
>>>>>>> refs/pipeline/main
            "security_type": stock.security_type,
        }])
        if not admin:
            storage.set_custom_name(user_id, stock.ticker, stock.name)
        elif stock.competitors:
            storage.update_ticker_meta(stock.ticker, "", stock.competitors)

    watchlist.append(stock.ticker.upper())
    storage.save_watchlist_tickers(user_id, watchlist)
    cache_svc.invalidate_portfolio_caches(user_id)

<<<<<<< HEAD
    # 리포트와 응답은 저장된 공용 정보로 만든다 — 요청 본문 값을 넘기지 않는다
    shared = storage.get_shared_stock(stock.ticker)
    target_date = storage.expected_report_date(shared["market"])
=======
    # 스냅샷은 모두가 함께 본다 — 요청이 아니라 저장된 공용 행(분석·경쟁사)으로 만든다
    stored = find_ticker(storage.get_stocks(user_id), stock.ticker) or {"competitors": stock.competitors}
    if name == stock.ticker:  # 이번 조회가 이름을 못 찾았다
        name = stored.get("name") or name

    target_date = storage.expected_report_date(stock.market)
>>>>>>> refs/pipeline/main
    existing = db_query(
        "SELECT 1 FROM snapshots WHERE ticker = %s AND date = %s LIMIT 1",
        (stock.ticker.upper(), target_date),
    )
    if not existing:
<<<<<<< HEAD
        stock_dict = {**shared, "_target_date": target_date}
        if shared["is_etf"]:
=======
        stock_dict = {
            **stored,
            "ticker": stock.ticker.upper(),
            "name": name,
            "market": stock.market,
            "exchange": stock.exchange,
            "security_type": stock.security_type,
            "_target_date": target_date,
        }
        if stock.security_type == "ETF":
>>>>>>> refs/pipeline/main
            background_tasks.add_task(_generate_etf_report, stock_dict)
        else:
            background_tasks.add_task(_generate_with_consensus, stock_dict)

<<<<<<< HEAD
    my_name = (find_ticker(storage.get_stocks(user_id), stock.ticker) or shared)["name"]
    return {"ticker": stock.ticker.upper(), "name": my_name,
            "competitors": shared["competitors"], "moat": shared["moat"], "growth_plan": shared["growth_plan"],
            "market": shared["market"], "exchange": shared["exchange"],
            "security_type": "ETF" if shared["is_etf"] else "EQUITY",
=======
    return {"ticker": stock.ticker.upper(), "name": name,
            "competitors": stock.competitors,
            "market": stock.market, "exchange": stock.exchange, "security_type": stock.security_type,
>>>>>>> refs/pipeline/main
            "report_queued": not bool(existing)}


@router.put("/{ticker}")
def update_watchlist_stock(ticker: str, stock: WatchlistStockUpdate, user_id: str = Depends(get_current_user)):
    watchlist = storage.get_watchlist_tickers(user_id)
    if ticker.upper() not in [t.upper() for t in watchlist]:
        raise errors.not_found(ticker, "watchlist")

<<<<<<< HEAD
    if is_admin(user_id):
        # 편집 가능 필드(name, competitors)만 갱신 — 구조화 분석(moat/growth_plan 등)은 보존
        storage.update_ticker_meta(ticker, stock.name or "", stock.competitors)
        storage.set_custom_name(user_id, ticker, "")
    elif stock.name is not None:
        # 보통 사용자는 내 이름만 바꾼다 — 공용 정보(competitors·market·exchange)는 저장된 값 그대로
        storage.set_custom_name(user_id, ticker, stock.name)

    cache_svc.invalidate_portfolio_caches(user_id)
    saved = find_ticker(storage.get_stocks(user_id), ticker)
    return {"ticker": ticker.upper(), "name": saved["name"],
            "competitors": saved["competitors"],
            "market": saved["market"], "exchange": saved["exchange"]}
=======
    stocks = storage.get_stocks(user_id)
    if ticker_exists_in(stocks, ticker):
        # competitors만 갱신 — 이름(빈 값이면 유지)과 구조화 분석(moat/growth_plan 등)은 보존
        storage.update_ticker_meta(ticker, "", stock.competitors)

    cache_svc.invalidate_portfolio_caches(user_id)
    return {"ticker": ticker.upper(), "name": (find_ticker(stocks, ticker) or {}).get("name") or ticker.upper(),
            "competitors": stock.competitors,
            "market": stock.market, "exchange": stock.exchange}
>>>>>>> refs/pipeline/main


@router.delete("/{ticker}")
def delete_watchlist_stock(ticker: str, user_id: str = Depends(get_current_user)):
    upper = ticker.upper()
    watchlist = storage.get_watchlist_tickers(user_id)
    if upper not in [t.upper() for t in watchlist]:
        raise errors.not_found(ticker, "watchlist")

    storage.save_watchlist_tickers(user_id, [t for t in watchlist if t.upper() != upper])
    cache_svc.invalidate_portfolio_caches(user_id)

    return {"deleted": upper}


@router.post("/{ticker}/promote")
def promote_to_holdings(ticker: str, payload: PromotePayload, user_id: str = Depends(get_current_user)):
    upper = ticker.upper()
    watchlist = storage.get_watchlist_tickers(user_id)
    if upper not in [t.upper() for t in watchlist]:
        raise errors.not_found(ticker, "watchlist")

    holdings = storage.get_holdings(user_id)
    if ticker_exists_in(holdings, upper):
        raise errors.already_exists(ticker, "holdings")

    stocks = storage.get_stocks(user_id)
    stock_data = find_ticker(stocks, upper) or \
        {"ticker": upper, "name": upper, "competitors": [], "moat": "", "growth_plan": "", "market": "US", "exchange": ""}

    # eco: save_watchlist_tickers의 하드 DELETE를 거치지 않는다 — 아래 save_holdings의
    # ON CONFLICT(user_id, ticker) UPDATE가 기존 watchlist 행을 type='holding'으로 그대로
    # 전환해 pinned 등 미언급 컬럼을 보존한다. DELETE+INSERT면 pinned가 유실됨(task#182).
    new_holding = {
        "ticker": upper,
        "quantity": payload.quantity,
        "avg_cost": payload.avg_cost,
        "market": stock_data.get("market", "US"),
        "exchange": stock_data.get("exchange", ""),
    }
    holdings.append(new_holding)
    storage.save_holdings(user_id, holdings)
    cache_svc.invalidate_portfolio_caches(user_id)

    return {**stock_data, "quantity": payload.quantity, "avg_cost": payload.avg_cost}
