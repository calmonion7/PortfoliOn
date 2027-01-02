from __future__ import annotations
import logging
import os
import time
import requests
from datetime import date, timedelta
from services.db import execute, query
from services.utils import sanitize, today_kst
from services import job_runs

logger = logging.getLogger(__name__)

_KOFIA_BASE = "https://apis.data.go.kr/1160100/service/GetKofiaStatisticsInfoService"
_INDEX_BASE  = "https://apis.data.go.kr/1160100/service/GetMarketIndexInfoService"

# ── 실제 API 필드명 상수 (프로브 결과 기준) ──
_F_DATE        = "basDt"
_F_KOSPI_CRDT  = "crdTrFingScrs"
_F_KOSDAQ_CRDT = "crdTrFingKosdaq"
_F_DEPOSIT     = "invrDpsgAmt"
_F_MISU        = "brkTrdUcolMny"
_F_LQDT        = "brkTrdUcolMnyVsOppsTrdAmt"
_F_LQDT_RTO    = "ucolMnyVsOppsTrdRlImpt"
_F_IDX_NM      = "idxNm"
_F_MKT_CAP     = "lstgMrktTotAmt"


def _kofia_get(endpoint: str, extra_params: str = "") -> list[dict]:
    """KOFIA 공공데이터포털 API 조회. 전체 페이지를 순환하여 반환."""
    key = os.environ.get("KOFIA_API_KEY", "")
    ep = endpoint.split("/")[-1]
    page_size = 1000
    all_items: list[dict] = []
    page = 1
    while True:
        url = f"{endpoint}?serviceKey={key}&resultType=json&numOfRows={page_size}&pageNo={page}{extra_params}"
        try:
            r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        except requests.RequestException as e:
            # 실패 종류만 남긴다 — 원래 예외의 글은 옮기지 않는다.
            raise Exception(f"요청 실패 [{ep}]: {type(e).__name__}") from None
        if not r.ok:
            raise Exception(f"HTTP {r.status_code} [{ep}]: {r.text[:300]}")
        body = r.json()["response"]["body"]
        items_field = body.get("items") or {}
        raw = items_field.get("item", []) if isinstance(items_field, dict) else []
        items = raw if isinstance(raw, list) else [raw]
        all_items.extend(items)
        total = int(body.get("totalCount", 0))
        if len(all_items) >= total or len(items) < page_size:
            break
        page += 1
        time.sleep(0.5)
    return all_items


def _fmt_date(yyyymmdd: str) -> str:
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


def _safe_float(val) -> float | None:
    try:
        v = str(val).replace(",", "").strip()
        return float(v) if v not in ("", "-", "N/A") else None
    except (ValueError, TypeError):
        return None


def _fetch_credit_balance(start_dt: str, end_dt: str) -> list[dict]:
    items = _kofia_get(
        f"{_KOFIA_BASE}/getGrantingOfCreditBalanceInfo",
        f"&beginBasDt={start_dt}&endBasDt={end_dt}",
    )
    result = []
    for item in items:
        d = item.get(_F_DATE, "")
        if len(d) != 8:
            continue
        result.append({
            "date": _fmt_date(d),
            "kospi_credit_balance": _safe_float(item.get(_F_KOSPI_CRDT)),
            "kosdaq_credit_balance": _safe_float(item.get(_F_KOSDAQ_CRDT)),
        })
    return result


def _fetch_market_fund(start_dt: str, end_dt: str) -> list[dict]:
    items = _kofia_get(
        f"{_KOFIA_BASE}/getSecuritiesMarketTotalCapitalInfo",
        f"&beginBasDt={start_dt}&endBasDt={end_dt}",
    )
    result = []
    for item in items:
        d = item.get(_F_DATE, "")
        if len(d) != 8:
            continue
        result.append({
            "date": _fmt_date(d),
            "customer_deposit": _safe_float(item.get(_F_DEPOSIT)),
            "total_misu_amt": _safe_float(item.get(_F_MISU)),
            "liquidated_amt": _safe_float(item.get(_F_LQDT)),
            "liquidation_ratio": _safe_float(item.get(_F_LQDT_RTO)),
        })
    return result


def _fetch_market_cap(start_dt: str, end_dt: str) -> list[dict]:
    items = _kofia_get(
        f"{_INDEX_BASE}/getStockMarketIndex",
        f"&beginBasDt={start_dt}&endBasDt={end_dt}",
    )
    by_date: dict[str, dict] = {}
    for item in items:
        d = item.get(_F_DATE, "")
        if len(d) != 8:
            continue
        fmt = _fmt_date(d)
        name = item.get(_F_IDX_NM, "")
        cap = _safe_float(item.get(_F_MKT_CAP))
        if fmt not in by_date:
            by_date[fmt] = {"date": fmt, "kospi_market_cap": None, "kosdaq_market_cap": None}
        if "코스피" in name and "200" not in name:
            by_date[fmt]["kospi_market_cap"] = cap
        elif "코스닥" in name and "150" not in name:
            by_date[fmt]["kosdaq_market_cap"] = cap
    return list(by_date.values())


def _upsert_rows(rows: list[dict]) -> None:
    sql = """
        INSERT INTO market_leverage_indicators
            (base_date, kospi_credit_balance, kosdaq_credit_balance,
             kospi_market_cap, kosdaq_market_cap,
             total_misu_amt, liquidated_amt, liquidation_ratio, customer_deposit)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (base_date) DO UPDATE SET
            kospi_credit_balance  = EXCLUDED.kospi_credit_balance,
            kosdaq_credit_balance = EXCLUDED.kosdaq_credit_balance,
            kospi_market_cap      = EXCLUDED.kospi_market_cap,
            kosdaq_market_cap     = EXCLUDED.kosdaq_market_cap,
            total_misu_amt        = EXCLUDED.total_misu_amt,
            liquidated_amt        = EXCLUDED.liquidated_amt,
            liquidation_ratio     = EXCLUDED.liquidation_ratio,
            customer_deposit      = EXCLUDED.customer_deposit
    """
    for row in rows:
        execute(sql, (
            row["date"],
            row.get("kospi_credit_balance"),
            row.get("kosdaq_credit_balance"),
            row.get("kospi_market_cap"),
            row.get("kosdaq_market_cap"),
            row.get("total_misu_amt"),
            row.get("liquidated_amt"),
            row.get("liquidation_ratio"),
            row.get("customer_deposit"),
        ))


def _query_rows() -> list[dict]:
    return query("SELECT * FROM market_leverage_indicators ORDER BY base_date ASC")


def fetch_and_store(target_date: str | None = None) -> None:
    """전일(또는 지정일) 데이터를 KOFIA API에서 가져와 DB에 저장."""
    if target_date is None:
        d = today_kst() - timedelta(days=1)
        target_date = d.strftime("%Y-%m-%d")
    dt_compact = target_date.replace("-", "")  # YYYYMMDD

    credit_rows = _fetch_credit_balance(dt_compact, dt_compact)
    fund_rows   = _fetch_market_fund(dt_compact, dt_compact)
    cap_rows    = _fetch_market_cap(dt_compact, dt_compact)

    by_date: dict[str, dict] = {}
    for row in credit_rows:
        by_date.setdefault(row["date"], {}).update(row)
    for row in fund_rows:
        by_date.setdefault(row["date"], {}).update(row)
    for row in cap_rows:
        by_date.setdefault(row["date"], {}).update(row)

    if by_date:
        _upsert_rows(list(by_date.values()))


_backfill_progress: dict = {"running": False, "done": 0, "total": 0, "current": "", "error": ""}


def get_coverage() -> dict:
    """DB에 적재된 레버리지 데이터 현황 반환."""
    rows = query("""
        SELECT
            EXTRACT(YEAR FROM base_date)::int AS yr,
            COUNT(*) AS cnt,
            MIN(base_date) AS min_dt,
            MAX(base_date) AS max_dt
        FROM market_leverage_indicators
        GROUP BY yr ORDER BY yr
    """)
    total = query("SELECT COUNT(*) AS cnt, MIN(base_date) AS min_dt, MAX(base_date) AS max_dt FROM market_leverage_indicators")
    t = total[0] if total else {}
    return {
        "total": t.get("cnt", 0),
        "min_date": str(t["min_dt"]) if t.get("min_dt") else None,
        "max_date": str(t["max_dt"]) if t.get("max_dt") else None,
        "by_year": [{"year": r["yr"], "count": r["cnt"], "min": str(r["min_dt"]), "max": str(r["max_dt"])} for r in rows],
    }


def backfill_with_progress(start_year: int, end_year: int) -> None:
    """백필 실행 (백그라운드). _backfill_progress로 진행상황 추적."""
    global _backfill_progress
    with job_runs.record("leverage_fetch", "manual"):
        _backfill_progress = {"running": True, "done": 0, "total": 0, "current": "", "error": ""}

        existing = {str(r["base_date"]) for r in query(
            "SELECT base_date FROM market_leverage_indicators"
        )}
        start = date(start_year, 1, 1)
        end = min(date(end_year, 12, 31), today_kst() - timedelta(days=1))

        chunks = []
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(date(chunk_start.year, 12, 31), end)
            chunks.append((chunk_start, chunk_end))
            chunk_start = date(chunk_start.year + 1, 1, 1)

        _backfill_progress["total"] = len(chunks)

        for i, (cs, ce) in enumerate(chunks):
            s = cs.strftime("%Y%m%d")
            e = ce.strftime("%Y%m%d")
            _backfill_progress["current"] = f"{cs.year}년"
            try:
                credit_rows = _fetch_credit_balance(s, e)
                time.sleep(2)
                fund_rows   = _fetch_market_fund(s, e)
                time.sleep(2)
                cap_rows    = _fetch_market_cap(s, e)
                time.sleep(2)
            except Exception as exc:
                _backfill_progress["error"] = f"{cs.year}: {exc}"
                _backfill_progress["done"] = i + 1
                continue

            by_date: dict[str, dict] = {}
            for row in credit_rows + fund_rows + cap_rows:
                by_date.setdefault(row["date"], {}).update(row)

            new_rows = [r for d_str, r in by_date.items() if d_str not in existing]
            if new_rows:
                _upsert_rows(new_rows)
                existing.update(r["date"] for r in new_rows)
                logger.info(f"[LeverageService] backfill {s}-{e}: {len(new_rows)} rows inserted")

            _backfill_progress["done"] = i + 1

        _backfill_progress["running"] = False
        _backfill_progress["current"] = "완료"


def backfill(years: int = 5) -> None:
    """과거 데이터 적재. 이미 DB에 있는 날짜는 건너뜀."""
    today = today_kst()
    backfill_with_progress(today.year - years, today.year)


def _compute_signals(df) -> dict:
    import pandas as pd

    total_credit = df["kospi_credit_balance"].fillna(0) + df["kosdaq_credit_balance"].fillna(0)
    total_cap    = df["kospi_market_cap"].fillna(0) + df["kosdaq_market_cap"].fillna(0)
    lqdt_ratio   = df["liquidation_ratio"].fillna(0)

    # ① 신용잔고 시총 비율 + 90백분위수 과열 시그널
    credit_ratio = (total_credit / total_cap.replace(0, float("nan")) * 100).fillna(0)
    p90 = float(credit_ratio.quantile(0.90)) if len(credit_ratio) >= 20 else None
    latest_ratio = float(credit_ratio.iloc[-1]) if len(credit_ratio) else None
    credit_ratio_alert = bool(latest_ratio > p90) if (latest_ratio is not None and p90 is not None) else False

    # ② 반대매매 급증 시그널 (rolling 20일 mean + 2σ)
    mean20 = lqdt_ratio.rolling(20, min_periods=10).mean()
    std20  = lqdt_ratio.rolling(20, min_periods=10).std()
    threshold = mean20.iloc[-1] + 2 * std20.iloc[-1] if len(lqdt_ratio) >= 10 else None
    margin_call_signal = "ALERT" if (threshold is not None and not pd.isna(threshold) and lqdt_ratio.iloc[-1] > threshold) else None

    # ③ 신용잔고 모멘텀 (5일 MA vs 20일 MA)
    ma5  = total_credit.rolling(5, min_periods=3).mean()
    ma20 = total_credit.rolling(20, min_periods=10).mean()
    if len(total_credit) >= 10:
        r5, r20 = float(ma5.iloc[-1]), float(ma20.iloc[-1])
        if r20 > 0 and r5 > r20 * 1.01:
            credit_momentum = "ACCELERATING"
        elif r20 > 0 and r5 < r20 * 0.99:
            credit_momentum = "DECELERATING"
        else:
            credit_momentum = "NEUTRAL"
    else:
        credit_momentum = "NEUTRAL"

    return {
        "credit_ratio_alert": credit_ratio_alert,
        "credit_ratio_p90": round(p90, 4) if p90 is not None else None,
        "margin_call_signal": margin_call_signal,
        "credit_momentum": credit_momentum,
    }


def get_leverage_data(days: int = 90) -> dict:
    """DB에서 데이터를 읽어 시그널 계산 후 JSON 반환.
    시그널은 전체 기간 기준, history는 최근 days일만 반환."""
    import pandas as pd

    all_rows = _query_rows()
    if not all_rows:
        return {"history": [], "signals": {
            "credit_ratio_alert": False, "credit_ratio_p90": None,
            "margin_call_signal": None, "credit_momentum": "NEUTRAL",
        }, "latest": None}

    df = pd.DataFrame(all_rows)
    df["base_date"] = pd.to_datetime(df["base_date"])
    df = df.sort_values("base_date").reset_index(drop=True)

    for col in ["kospi_credit_balance", "kosdaq_credit_balance", "kospi_market_cap",
                "kosdaq_market_cap", "total_misu_amt", "liquidated_amt",
                "liquidation_ratio", "customer_deposit"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    signals = _compute_signals(df)

    total_credit = df["kospi_credit_balance"].fillna(0) + df["kosdaq_credit_balance"].fillna(0)
    total_cap    = df["kospi_market_cap"].fillna(0) + df["kosdaq_market_cap"].fillna(0)
    df["credit_ratio"] = (total_credit / total_cap.replace(0, float("nan")) * 100).round(4)

    recent = df.tail(days)
    history = []
    for _, row in recent.iterrows():
        history.append({
            "date": row["base_date"].strftime("%Y-%m-%d"),
            "kospi_credit": round(float(row["kospi_credit_balance"] or 0) / 1e12, 2),
            "kosdaq_credit": round(float(row["kosdaq_credit_balance"] or 0) / 1e12, 2),
            "total_credit": round(float((row["kospi_credit_balance"] or 0) + (row["kosdaq_credit_balance"] or 0)) / 1e12, 2),
            "credit_ratio": round(float(row["credit_ratio"] or 0), 4),
            "liquidation_ratio": float(row["liquidation_ratio"] or 0),
            "misu_amt": round(float(row["total_misu_amt"] or 0) / 1e4, 1),
            "customer_deposit": round(float(row["customer_deposit"] or 0) / 1e4, 0),
        })

    latest = history[-1] if history else None
    return sanitize({"history": history, "signals": signals, "latest": latest})
