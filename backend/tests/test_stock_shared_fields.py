"""종목 추가·수정 요청에서 공용 종목 자료(tickers)로 가는 값의 계약.

공용 이름은 처음 나온 종목일 때 시세 제공처의 공식 이름으로 정하고, 분석 글은 분석 작업만 쓴다.
보통 사용자가 적은 이름은 그 사람의 이름으로만 남는다."""
import json
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth import get_current_user
from routers import portfolio, watchlist

app = FastAPI()
app.include_router(portfolio.router)
app.include_router(watchlist.router)
app.dependency_overrides[get_current_user] = lambda: "test-user-id"
client = TestClient(app)

FREE_TEXT = "ZZ자유롭게 쓴 글"
OFFICIAL = "ZZCheck Holdings"
STORED = {"ticker": "ZZCHECK", "name": OFFICIAL, "competitors": [], "market": "US", "exchange": "",
          "moat": None, "growth_plan": None, "is_etf": False}
ANALYSIS = {k: f"저장된 {k}" for k in ("moat", "growth_plan", "risks", "recent_disclosures", "insights",
                                     "key_resource", "competitor_edge", "market_outlook")}
both = pytest.mark.parametrize("path", ["portfolio", "watchlist"])


def _body(**over):
    return {"ticker": "ZZCHECK", "name": FREE_TEXT, "quantity": 5, "avg_cost": 200.0,
            "target_price": 250.0, "stop_price": 150.0, "competitors": ["ZZPEER"],
            "moat": FREE_TEXT, "growth_plan": FREE_TEXT, "market": "US", "exchange": "", **over}


def _request(method, path, body, *, tracked=False, quote=None, stored=None, snapshot=False, admin=False):
    """바깥(시세·DB·리포트 생성)만 막고 실제 라우터를 태운다. resolve_name은 진짜를 쓴다.

    stored를 주면 공용 자료에 이미 있던 종목이다. tracked=True면 내 목록에도 있다.
    snapshot=True면 그날 리포트가 이미 있다."""
    mod = f"routers.{path}"
    holdings = [{"ticker": "ZZCHECK", "quantity": 1, "avg_cost": 1.0, "market": "US", "exchange": ""}] \
        if tracked and path == "portfolio" else []
    watch = ["ZZCHECK"] if tracked and path == "watchlist" else []
    shared = dict(stored or STORED) if stored or tracked else {}   # 공용 행(tickers)
    mine = {} if not tracked else {"name": ""}                     # 내 행(user_stocks) — name은 개인 이름

    def save_stocks(_user, stocks):
        if not shared:
            s = stocks[0]
            shared.update({**STORED, **{k: s[k] for k in ("ticker", "name", "market", "exchange")},
                           "competitors": s.get("competitors") or [], "is_etf": s["security_type"] == "ETF"})
        mine["name"] = ""

    def update_meta(_ticker, name, competitors):
        shared.update({"competitors": competitors, **({"name": name} if name else {})})

    m = SimpleNamespace()
    with ExitStack() as st:
        def p(target, **kw):
            return st.enter_context(patch(target, **kw))
        p(f"{mod}.is_admin", return_value=admin)
        p(f"{mod}.storage.get_holdings", return_value=holdings)
        p(f"{mod}.storage.get_watchlist_tickers", return_value=watch)
        p(f"{mod}.storage.get_shared_stock", side_effect=lambda _: dict(shared) or None)
        p(f"{mod}.storage.get_stocks",
          side_effect=lambda _: [{**shared, "name": mine["name"] or shared["name"]}] if mine else [])
        p(f"{mod}.storage.expected_report_date", return_value="2026-01-02")
        p(f"{mod}.storage.save_watchlist_tickers")
        p(f"{mod}.cache_svc.invalidate_portfolio_caches")
        p(f"{mod}.db_query", return_value=[{"?column?": 1}] if snapshot else [])
        m.save_stocks = p(f"{mod}.storage.save_stocks", side_effect=save_stocks)
        m.save_holdings = p(f"{mod}.storage.save_holdings")
        m.update_meta = p(f"{mod}.storage.update_ticker_meta", side_effect=update_meta)
        m.custom_name = p(f"{mod}.storage.set_custom_name", side_effect=lambda _u, _t, name: mine.update(name=name))
        m.generate = p(f"{mod}._generate_with_consensus")
        m.generate_etf = p(f"{mod}._generate_etf_report")
        m.get_quote = p("services.market.get_quote",
                        return_value={"name": OFFICIAL} if quote is None else quote)
        url = f"/api/{path}" + ("" if method == "post" else "/ZZCHECK")
        m.resp = getattr(client, method)(url, json=body)
    return m


@both
def test_add_uses_official_name_and_no_request_text(path):
    m = _request("post", path, _body())
    assert m.resp.status_code == 201
    saved = m.save_stocks.call_args[0][1][0]
    report_arg = m.generate.call_args[0][0]
    assert saved["name"] == report_arg["name"] == OFFICIAL
    assert not {"moat", "growth_plan"} & saved.keys()
    resp = m.resp.json()
    assert resp.pop("name") == FREE_TEXT   # 내가 적은 이름은 나에게만 보인다
    for sent in (saved, report_arg, resp):
        assert FREE_TEXT not in json.dumps(sent, ensure_ascii=False)


@both
@pytest.mark.parametrize("security_type,generator", [("EQUITY", "generate"), ("ETF", "generate_etf")])
def test_add_builds_report_from_stored_analysis_and_competitors(path, security_type, generator):
    stored = {**STORED, **ANALYSIS, "name": "ZZ저장된 이름", "competitors": ["ZZPEER"], "is_etf": security_type == "ETF"}
    m = _request("post", path, _body(competitors=[]), stored=stored)
    assert m.resp.status_code == 201
    report_arg = getattr(m, generator).call_args[0][0]
    assert {k: report_arg.get(k) for k in ANALYSIS} == ANALYSIS
    assert report_arg["competitors"] == ["ZZPEER"]
    assert report_arg["name"] == "ZZ저장된 이름"   # 추가는 공용 이름을 바꾸지 않는다
    assert report_arg["_target_date"] == "2026-01-02"


@both
def test_add_falls_back_to_ticker_when_official_name_missing(path):
    m = _request("post", path, _body(), quote={"name": None})
    assert m.resp.status_code == 201
    assert m.save_stocks.call_args[0][1][0]["name"] == "ZZCHECK"


@both
@pytest.mark.parametrize("security_type,generator", [("EQUITY", "generate"), ("ETF", "generate_etf")])
@pytest.mark.parametrize("found", [None, "", "ZZCHECK"])
def test_add_keeps_stored_name_when_lookup_finds_none(path, found, security_type, generator):
    m = _request("post", path, _body(name=""), quote={"name": found},
                 stored={**STORED, "is_etf": security_type == "ETF"})
    assert m.resp.status_code == 201
    assert getattr(m, generator).call_args[0][0]["name"] == OFFICIAL
    assert m.resp.json()["name"] == OFFICIAL


@both
def test_add_returns_stored_name_when_report_exists(path):
    m = _request("post", path, _body(name=""), quote={"name": None}, stored=STORED, snapshot=True)
    assert m.resp.status_code == 201
    m.generate.assert_not_called()
    assert (m.resp.json()["name"], m.resp.json()["report_queued"]) == (OFFICIAL, False)


@both
def test_add_without_name_is_accepted(path):
    body = _body()
    del body["name"]
    m = _request("post", path, body)
    assert m.resp.status_code == 201
    assert m.resp.json()["name"] == OFFICIAL


@both
def test_add_duplicate_is_rejected_before_quote_lookup(path):
    m = _request("post", path, _body(), tracked=True)
    assert m.resp.status_code == 400
    m.get_quote.assert_not_called()


@both
def test_add_rejects_delisted_kr_stock(path):
    m = _request("post", path, _body(ticker="0ZZ999", market="KR", exchange="KS"), quote={"delisted": True})
    assert m.resp.status_code == 422
    m.save_stocks.assert_not_called()


@both
@pytest.mark.parametrize("market", ["ZZ시장", "kr", ""])
def test_market_accepts_only_known_values(path, market):
    m = _request("post", path, _body(market=market))
    assert m.resp.status_code == 422
    m.save_stocks.assert_not_called()


@both
def test_admin_add_keeps_only_well_formed_competitors(path):
    m = _request("post", path, _body(competitors=["ZZPEER", " brk.b ", FREE_TEXT, "", "A" * 16, "A B"]), admin=True)
    assert m.resp.status_code == 201
    m.update_meta.assert_called_once_with("ZZCHECK", "", ["ZZPEER", "BRK.B"])
    assert m.generate.call_args[0][0]["competitors"] == ["ZZPEER", "BRK.B"]


@both
@pytest.mark.parametrize("ticker,sent,kept", [
    ("0ZZ999", "KS", "KS"), ("0ZZ999", "KQ", "KQ"), ("0ZZ999", "", "KS"), ("0ZZ999", "KOSPI", "KS"),
    ("0ZZ999", "KQ\n", "KS"), ("0ZZ999", FREE_TEXT, "KS"), ("ZZCHECK", "KQ", ""), ("ZZCHECK", FREE_TEXT, ""),
])
def test_exchange_of_new_stock(path, ticker, sent, kept):
    """거래소는 국내 종목일 때만 KS·KQ 가운데 하나로 남는다."""
    m = _request("post", path, _body(ticker=ticker, exchange=sent))
    assert m.resp.status_code == 201
    assert m.save_stocks.call_args[0][1][0]["exchange"] == kept


@both
def test_admin_update_without_name_keeps_stored_name(path):
    body = _body(competitors=["ZZPEER", FREE_TEXT], exchange=FREE_TEXT)
    del body["name"]
    m = _request("put", path, body, tracked=True, admin=True)
    assert m.resp.status_code == 200
    m.update_meta.assert_called_once_with("ZZCHECK", "", ["ZZPEER"])
    assert m.resp.json()["name"] == OFFICIAL
    assert FREE_TEXT not in m.resp.text


@both
def test_user_update_changes_only_own_name(path):
    m = _request("put", path, _body(exchange=FREE_TEXT), tracked=True)
    assert m.resp.status_code == 200
    m.update_meta.assert_not_called()
    m.custom_name.assert_called_once_with("test-user-id", "ZZCHECK", FREE_TEXT)
    resp = m.resp.json()
    assert (resp["name"], resp["competitors"], resp["exchange"]) == (FREE_TEXT, [], "")


def test_update_saves_quantity_and_prices():
    m = _request("put", "portfolio", _body(exchange=FREE_TEXT), tracked=True)
    assert m.resp.status_code == 200
    saved = m.save_holdings.call_args[0][1][0]
    assert (saved["quantity"], saved["avg_cost"], saved["target_price"], saved["stop_price"]) == (5, 200.0, 250.0, 150.0)
    assert saved["exchange"] == ""
    assert FREE_TEXT not in json.dumps(saved, ensure_ascii=False)
