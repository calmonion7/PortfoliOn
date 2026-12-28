"""종목 추가(POST /api/watchlist, POST /api/portfolio)의 공용 정보 규칙 — 두 라우터가 같은 규칙을 지킨다.

공용 정보(이름·시장·거래소·경쟁사·분석·ETF 구분)는 처음 나온 종목일 때만 만들고, 자동 리포트와 응답은
요청 본문이 아니라 저장된 공용 정보를 쓴다. 보통 사용자가 적은 이름은 그 사람의 이름으로만 남는다.
"""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import routers.portfolio as portfolio
import routers.watchlist as watchlist
from auth import get_current_user, is_admin
from services.utils import infer_market

ME = "test-user-id"
ANALYSIS = ("moat", "growth_plan", "risks", "recent_disclosures", "insights",
            "key_resource", "competitor_edge", "market_outlook")
SHARED = {"ticker": "ZZCHECK", "name": "공용 이름", "market": "KR", "exchange": "KQ",
          "competitors": ["ZZPEER"], **{k: {"summary": f"공용 {k}"} for k in ANALYSIS}, "is_etf": False}
# 공용 정보와 모든 값이 다른 요청
OTHER = {"ticker": "ZZCHECK", "name": "내 이름", "market": "US", "exchange": "NYSE", "security_type": "ETF",
         "competitors": ["ZZOTHER"], "moat": "다른 글", "growth_plan": "다른 글"}


@pytest.fixture(params=[watchlist, portfolio], ids=["watchlist", "portfolio"])
def add(request):
    """추가 요청 한 번. 저장 함수는 실제 저장 규칙을 흉내 내는 가짜라, 저장 뒤 다시 읽는 값도 그대로 따라온다."""
    module = request.param
    name = module.__name__
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_current_user] = lambda: ME
    client = TestClient(app)

    def run(body, shared=None, admin=False, quote=None, mine=()):
        shared = dict(shared) if shared else None
        mine = [dict(s) for s in mine]

        def save_stocks(_user, stocks):
            nonlocal shared
            for s in stocks:
                if shared is None:
                    shared = {"ticker": s["ticker"], "name": s["name"], "market": s["market"],
                              "exchange": s["exchange"], "competitors": s.get("competitors") or [],
                              **{k: s.get(k) or "" for k in ANALYSIS},
                              "is_etf": s.get("security_type") == "ETF"}
                mine.append({"ticker": s["ticker"], "name": shared["name"]})

        def update_ticker_meta(_ticker, new_name, competitors):
            shared["competitors"] = competitors
            if new_name:
                shared["name"] = new_name

        def set_custom_name(_user, _ticker, new_name):
            mine[-1]["name"] = new_name or shared["name"]

        storage = f"{name}.storage"
        with patch(f"{storage}.get_shared_stock", side_effect=lambda _t: dict(shared) if shared else None), \
             patch(f"{storage}.get_stocks", side_effect=lambda _u: [dict(s) for s in mine]), \
             patch(f"{storage}.get_holdings", return_value=[]), \
             patch(f"{storage}.get_watchlist_tickers", return_value=[]), \
             patch(f"{storage}.save_watchlist_tickers"), \
             patch(f"{storage}.save_holdings") as save_holdings, \
             patch(f"{storage}.save_stocks", side_effect=save_stocks) as save, \
             patch(f"{storage}.update_ticker_meta", side_effect=update_ticker_meta) as update_meta, \
             patch(f"{storage}.set_custom_name", side_effect=set_custom_name) as custom_name, \
             patch(f"{storage}.expected_report_date", side_effect=lambda m: f"date-{m}"), \
             patch(f"{name}.is_admin", return_value=admin), \
             patch("services.market.get_quote", return_value=quote or {}) as get_quote, \
             patch(f"{name}.cache_svc.invalidate_portfolio_caches"), \
             patch(f"{name}.db_query", return_value=[]), \
             patch(f"{name}._generate_with_consensus") as stock_report, \
             patch(f"{name}._generate_etf_report") as etf_report:
            extra = {"quantity": 1, "avg_cost": 1.0} if module is portfolio else {}
            resp = client.post(module.router.prefix, json={**body, **extra})
        return SimpleNamespace(resp=resp, save=save, save_holdings=save_holdings, update_meta=update_meta,
                               custom_name=custom_name, get_quote=get_quote,
                               stock_report=stock_report, etf_report=etf_report)

    run.module = module
    return run


def test_add_existing_stock_uses_shared_info_for_report(add):
    r = add(OTHER, shared=SHARED)
    assert r.resp.status_code == 201
    r.update_meta.assert_not_called()
    r.etf_report.assert_not_called()  # ETF 갈림도 공용 값
    r.stock_report.assert_called_once()
    stock_dict = r.stock_report.call_args[0][0]
    assert stock_dict == {**SHARED, "_target_date": "date-KR"}


def test_add_existing_etf_queues_etf_report(add):
    r = add({**OTHER, "security_type": "EQUITY"}, shared={**SHARED, "is_etf": True})
    r.stock_report.assert_not_called()
    assert r.etf_report.call_args[0][0]["ticker"] == "ZZCHECK"


def test_add_existing_stock_keeps_requested_name_as_mine(add):
    r = add(OTHER, shared=SHARED)
    assert r.resp.status_code == 201
    assert r.save.call_args[0][0] == ME
    assert r.save.call_args[0][1][0]["ticker"] == "ZZCHECK"
    r.custom_name.assert_called_once_with(ME, "ZZCHECK", "내 이름")


def test_add_response_shows_my_name_and_shared_values(add):
    body = add(OTHER, shared=SHARED).resp.json()
    assert body["name"] == "내 이름"
    for k in ("market", "exchange", "competitors", "moat", "growth_plan"):
        assert body[k] == SHARED[k], k
    assert body["report_queued"] is True
    if add.module is watchlist:
        assert body["security_type"] == "EQUITY"


@pytest.mark.parametrize("ticker,market,exchange,saved_exchange", [
    ("0ZZ999", "US", "KQ", "KQ"),
    ("0ZZ999", "US", "NYSE", "KS"),
    ("ZZNEW", "KR", "KQ", ""),
])
def test_add_new_stock_creates_shared_info_from_quote_and_ticker(add, ticker, market, exchange, saved_exchange):
    r = add({**OTHER, "ticker": ticker, "market": market, "exchange": exchange}, quote={"name": "시세 이름"})
    assert r.resp.status_code == 201
    saved = r.save.call_args[0][1][0]
    assert saved["name"] == "시세 이름"
    assert saved["market"] == infer_market(ticker)
    assert saved["exchange"] == saved_exchange
    assert not any(saved.get(k) for k in (*ANALYSIS, "competitors"))
    r.update_meta.assert_not_called()
    r.custom_name.assert_called_once_with(ME, ticker, "내 이름")
    report = (r.etf_report if saved["security_type"] == "ETF" else r.stock_report).call_args[0][0]
    assert report["name"] == "시세 이름"
    assert report["_target_date"] == f"date-{infer_market(ticker)}"


def test_add_checks_delisting_by_shared_market(add):
    r = add(OTHER, shared=SHARED, quote={"delisted": True})
    assert r.resp.status_code == 422
    r.get_quote.assert_called_once_with("ZZCHECK", "KR", "KQ")
    r.save.assert_not_called()


def test_add_existing_us_stock_needs_no_quote(add):
    r = add(OTHER, shared={**SHARED, "market": "US", "exchange": ""})
    assert r.resp.status_code == 201
    r.get_quote.assert_not_called()


def test_admin_names_new_stock(add):
    r = add({**OTHER, "ticker": "ZZNEW"}, admin=True, quote={"name": "시세 이름"})
    assert r.save.call_args[0][1][0]["name"] == "내 이름"
    r.custom_name.assert_not_called()


def test_admin_add_saves_competitors(add):
    r = add(OTHER, shared=SHARED, admin=True)
    r.update_meta.assert_called_once_with("ZZCHECK", "", ["ZZOTHER"])
    r.custom_name.assert_not_called()
    assert r.resp.json()["competitors"] == ["ZZOTHER"]
    assert r.stock_report.call_args[0][0]["competitors"] == ["ZZOTHER"]


def test_admin_add_without_competitors_keeps_existing(add):
    r = add({**OTHER, "competitors": []}, shared=SHARED, admin=True)
    r.update_meta.assert_not_called()
    assert r.resp.json()["competitors"] == ["ZZPEER"]


@pytest.mark.parametrize("add", [portfolio], indirect=True, ids=["portfolio"])
def test_add_holding_from_my_watchlist_keeps_my_name(add):
    r = add(OTHER, shared=SHARED, mine=[{"ticker": "ZZCHECK", "name": "전에 고친 이름"}])
    assert r.resp.status_code == 201
    r.save.assert_not_called()
    r.custom_name.assert_not_called()
    assert r.resp.json()["name"] == "전에 고친 이름"
    assert r.save_holdings.call_args[0][1][0]["ticker"] == "ZZCHECK"


@pytest.mark.parametrize("ticker,market", [
    ("005930", "KR"), ("0126Z0", "KR"), ("0126z0", "KR"), ("AAPL", "US"), ("BRK.B", "US"),
])
def test_infer_market(ticker, market):
    assert infer_market(ticker) == market


@pytest.mark.parametrize("user,expected", [({"role": "admin"}, True), ({"role": "user"}, False), (None, False)])
def test_is_admin(user, expected):
    with patch("auth.auth_service.get_user_by_id", return_value=user) as get_user:
        assert is_admin(ME) is expected
    get_user.assert_called_once_with(ME)
