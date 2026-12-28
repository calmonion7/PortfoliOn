from unittest.mock import patch, MagicMock


def test_get_watchlist_tickers_empty():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[]):
        result = storage.get_watchlist_tickers("user-123")
    assert result == []


def test_get_watchlist_tickers_returns_list():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[{"ticker": "AAPL"}, {"ticker": "TSLA"}]):
        result = storage.get_watchlist_tickers("user-123")
    assert result == ["AAPL", "TSLA"]


def test_get_holdings_empty():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[]):
        result = storage.get_holdings("user-123")
    assert result == []


def test_enrich_stock_not_found():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[]):
        result = storage.enrich_stock("AAPL", {"moat": "wide"})
    assert result is False


def test_enrich_stock_found():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[{"ticker": "AAPL"}]), \
         patch("services.storage.portfolio.execute", return_value=1):
        result = storage.enrich_stock("AAPL", {"moat": "wide"})
    assert result is True


def test_enrich_stock_accepts_key_resource_and_json_encodes_dict():
    import json
    from services import storage
    key_resource = {"resource": "인력", "metrics": [{"label": "직원수", "unit": "명", "series": []}]}
    with patch("services.storage.portfolio.query", return_value=[{"ticker": "AAPL"}]), \
         patch("services.storage.portfolio.execute", return_value=1) as mock_execute:
        result = storage.enrich_stock("AAPL", {"key_resource": key_resource})
    assert result is True
    sql, params = mock_execute.call_args_list[0][0]
    assert "key_resource=%s" in sql
    assert params[0] == json.dumps(key_resource)


def test_enrich_stock_accepts_competitor_edge_and_market_outlook_and_json_encodes_dict():
    import json
    from services import storage
    competitor_edge = {"axis": "점유율", "one_liner": "1위 유지", "entries": [{"ticker": "AAPL", "edge": "브랜드"}]}
    market_outlook = {"market_name": "AI 반도체", "size_current": {"value": 100, "unit": "억달러", "year": 2026},
                       "cagr_pct": 20.0, "sources": [], "one_liner": "성장 지속"}
    with patch("services.storage.portfolio.query", return_value=[{"ticker": "AAPL"}]), \
         patch("services.storage.portfolio.execute", return_value=1) as mock_execute:
        result = storage.enrich_stock("AAPL", {"competitor_edge": competitor_edge, "market_outlook": market_outlook})
    assert result is True
    sql, params = mock_execute.call_args_list[0][0]
    assert "competitor_edge=%s" in sql
    assert "market_outlook=%s" in sql
    assert params[0] == json.dumps(competitor_edge)
    assert params[1] == json.dumps(market_outlook)


def test_get_schedule_default():
    from services import storage
    with patch("services.storage.schedule.query", return_value=[]):
        result = storage.get_schedule()
    assert result["enabled"] is False
    assert "time" in result


# ── batch_schedules ──────────────────────────────────────────────────────────

def test_get_batch_schedule_none_when_no_row():
    from services import storage
    with patch("services.storage.schedule.query", return_value=[]):
        result = storage.get_batch_schedule("daily_digest")
    assert result is None


def test_get_batch_schedule_returns_data():
    from services import storage
    spec = {"enabled": True, "type": "daily", "time": "08:00"}
    with patch("services.storage.schedule.query", return_value=[{"data": spec}]):
        result = storage.get_batch_schedule("daily_digest")
    assert result == spec


def test_save_batch_schedule_upsert():
    from services import storage
    spec = {"enabled": True, "type": "daily", "time": "08:00"}
    with patch("services.storage.schedule.execute") as ex:
        storage.save_batch_schedule("daily_digest", spec)
    sql = ex.call_args.args[0]
    assert "INSERT INTO batch_schedules" in sql
    assert "ON CONFLICT (job_id) DO UPDATE" in sql
    params = ex.call_args.args[1]
    assert params[0] == "daily_digest"


def test_get_all_batch_schedules_maps_job_id_to_spec():
    from services import storage
    rows = [
        {"job_id": "daily_digest", "data": {"enabled": True, "type": "daily", "time": "08:00"}},
        {"job_id": "backlog_fetch", "data": {"enabled": True, "type": "weekly", "days": ["sun"], "time": "04:00"}},
    ]
    with patch("services.storage.schedule.query", return_value=rows):
        result = storage.get_all_batch_schedules()
    assert result["daily_digest"]["time"] == "08:00"
    assert result["backlog_fetch"]["days"] == ["sun"]
    assert set(result.keys()) == {"daily_digest", "backlog_fetch"}


# ── save_stocks: ETF 플래그(is_etf) 저장 ──────────────────────────────────────

def _capture_save_stocks(stock: dict):
    """save_stocks 실행 중 tickers INSERT의 (sql, params)를 캡처해 반환."""
    from services import storage
    mock_cur = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    with patch("services.storage.portfolio.get_connection") as gc:
        gc.return_value.__enter__.return_value = mock_conn
        storage.save_stocks("user-123", [stock])
    for call in mock_cur.execute.call_args_list:
        sql = call.args[0]
        if "INSERT INTO tickers" in sql:
            return sql, call.args[1]
    raise AssertionError("tickers INSERT not executed")


def test_save_stocks_marks_etf_true_for_etf_security_type():
    """security_type=='ETF'이면 tickers INSERT가 is_etf=True로 저장한다."""
    sql, params = _capture_save_stocks(
        {"ticker": "SPY", "name": "SPDR S&P 500", "market": "US", "security_type": "ETF"}
    )
    assert "is_etf" in sql
    assert params[-1] is True


def test_save_stocks_marks_etf_false_for_equity():
    """일반 주식(security_type 미지정/EQUITY)은 is_etf=False."""
    sql, params = _capture_save_stocks(
        {"ticker": "AAPL", "name": "Apple", "market": "US"}
    )
    assert params[-1] is False


def test_save_stocks_keeps_existing_shared_row():
    """이미 있는 종목의 공용 행(이름·시장·경쟁사·분석·ETF 구분)은 어떤 열도 갱신하지 않는다."""
    sql, _ = _capture_save_stocks(
        {"ticker": "ZZCHECK", "name": "다른 이름", "market": "KR", "security_type": "ETF"}
    )
    assert "ON CONFLICT (ticker) DO NOTHING" in sql
    assert "DO UPDATE" not in sql


<<<<<<< HEAD
def test_save_holdings_writes_only_user_stocks():
    """보유 저장은 내 목록만 바꾼다 — 추가·수정·보유 해제 어느 갈래에서도 tickers에 쓰지 않는다."""
=======
def test_save_stocks_leaves_analysis_fields_untouched():
    """종목 저장은 분석 필드를 쓰지 않는다 — 분석 작업(enrich_stock)만 쓴다."""
    sql, params = _capture_save_stocks(
        {"ticker": "AAPL", "name": "Apple", "market": "US", "moat": "해자", "growth_plan": "계획",
         "risks": "위험", "recent_disclosures": "공시"}
    )
    for col in ("moat", "growth_plan", "risks", "recent_disclosures"):
        assert col not in sql
    assert not {"해자", "계획", "위험", "공시"} & set(params)
    assert sql.count("%s") == len(params)


def test_save_stocks_keeps_stored_competitors_when_list_is_empty():
    """경쟁사 목록 없이 추가하면 저장된 공용 목록을 유지한다."""
    sql, params = _capture_save_stocks({"ticker": "AAPL", "name": "Apple", "market": "US", "competitors": []})
    assert "[]" in params
    assert ("competitors=CASE WHEN EXCLUDED.competitors = '[]'::jsonb "
            "THEN tickers.competitors ELSE EXCLUDED.competitors END") in sql


# ── save_holdings / save_stocks: 종목명 ticker 클로버 방어 (stock-name-ticker-revert-fix) ──

def _capture_save_holdings(holding: dict):
    """save_holdings 실행 중 tickers INSERT의 (sql, params)를 캡처해 반환."""
>>>>>>> refs/pipeline/main
    from services import storage
    mock_cur = MagicMock()
    mock_cur.fetchall.return_value = [("ZZOLD",)]
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    with patch("services.storage.portfolio.get_connection") as gc:
        gc.return_value.__enter__.return_value = mock_conn
        storage.save_holdings("user-123", [{"ticker": "ZZCHECK", "name": "다른 이름", "market": "KR",
                                            "exchange": "KQ", "quantity": 10, "avg_cost": 1.0}])
    sqls = [c.args[0] for c in mock_cur.execute.call_args_list]
    assert any("UPDATE user_stocks" in q for q in sqls)
    assert any("INSERT INTO user_stocks" in q for q in sqls)
    assert not any("tickers" in q for q in sqls)


# ── get_shared_stock / set_custom_name ───────────────────────────────────────

def test_get_shared_stock_has_same_shared_fields_as_full_portfolio():
    from services import storage
    row = {"ticker": "ZZCHECK", "name": "공용 이름", "market": "KR", "exchange": "KQ", "is_etf": True,
           "competitors": ["ZZPEER"], "moat": '{"summary": "x"}', "growth_plan": "글", "risks": "",
           "recent_disclosures": None, "insights": None, "key_resource": None,
           "competitor_edge": None, "market_outlook": None}
    with patch("services.storage.portfolio.query", return_value=[row]) as mock_query:
        shared = storage.get_shared_stock("zzcheck")
    assert mock_query.call_args[0][1] == ("ZZCHECK",)
    with patch("services.storage.portfolio.query", return_value=[{**row, "type": "watchlist"}]):
        entry = storage.get_full_portfolio("user-123")["watchlist"][0]
    assert shared == {k: v for k, v in entry.items() if k not in ("custom_name", "shared_name", "pinned")}
    assert shared["moat"] == {"summary": "x"}


def test_get_shared_stock_none_when_missing():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[]):
        assert storage.get_shared_stock("ZZCHECK") is None


def _capture_set_custom_name(name):
    from services import storage
    with patch("services.storage.portfolio.execute", return_value=1) as mock_execute, \
         patch("services.storage.names.execute") as mock_names_execute:
        storage.set_custom_name("user-123", "zzcheck", name)
    mock_names_execute.assert_not_called()
    mock_execute.assert_called_once()
    return mock_execute.call_args[0]


def test_set_custom_name_updates_only_own_row():
    sql, params = _capture_set_custom_name("  내 이름 ")
    assert sql.split()[:2] == ["UPDATE", "user_stocks"]
    assert "user_id=%s AND ticker=%s" in sql
    assert "snapshots" not in sql
    assert params == ("내 이름", "ZZCHECK", "user-123", "ZZCHECK")


def test_set_custom_name_clears_when_blank_or_ticker():
    for name in ("", "   ", "ZZCHECK", " zzCheck "):
        _, params = _capture_set_custom_name(name)
        assert params[0] is None, name


def test_set_custom_name_clears_when_same_as_shared_name():
    """공용 이름과의 비교는 SQL(NULLIF)이 한다."""
    sql, _ = _capture_set_custom_name("공용 이름")
    assert "NULLIF(%s, (SELECT btrim(name) FROM tickers WHERE ticker=%s))" in sql


# ── update_ticker_meta 빈 이름 가드 ─────────────────────────────────────────

def test_update_ticker_meta_skips_name_update_on_empty_name():
    """빈 이름("")으로 호출하면 tickers.name UPDATE가 나가지 않고 competitors만 갱신된다."""
    from services.storage.names import update_ticker_meta
    calls = []
    def fake_execute(sql, params):
        calls.append((sql, params))
    with patch("services.storage.names.execute", side_effect=fake_execute), \
         patch("services.storage.names.refresh_snapshot_names") as mock_refresh:
        update_ticker_meta("NVDA", "", ["AMD"])
    assert mock_refresh.call_count == 0, "빈 이름이면 refresh_snapshot_names를 호출하면 안 됨"
    assert len(calls) == 1
    assert "name" not in calls[0][0].split("SET")[1].split("WHERE")[0]
    # competitors는 갱신됐는지 확인
    assert calls[0][1][0] == '["AMD"]'


def test_update_ticker_meta_skips_name_update_on_whitespace_name():
    """공백만인 이름으로 호출해도 name UPDATE를 생략한다."""
    from services.storage.names import update_ticker_meta
    with patch("services.storage.names.execute") as mock_exec, \
         patch("services.storage.names.refresh_snapshot_names") as mock_refresh:
        update_ticker_meta("NVDA", "   ", [])
    mock_refresh.assert_not_called()
    # execute는 1번(competitors만) 호출
    assert mock_exec.call_count == 1
    sql = mock_exec.call_args[0][0]
    assert "name" not in sql.split("SET")[1].split("WHERE")[0]


def test_update_ticker_meta_skips_name_update_when_name_equals_ticker():
    """이름이 티커와 동일(대소문자 무시)이면 name UPDATE를 생략한다."""
    from services.storage.names import update_ticker_meta
    with patch("services.storage.names.execute") as mock_exec, \
         patch("services.storage.names.refresh_snapshot_names") as mock_refresh:
        update_ticker_meta("NVDA", "nvda", [])
    mock_refresh.assert_not_called()
    assert mock_exec.call_count == 1


def test_update_ticker_meta_updates_name_when_valid():
    """유효한 이름이면 기존과 동일하게 name + refresh_snapshot_names 모두 실행된다."""
    from services.storage.names import update_ticker_meta
    with patch("services.storage.names.execute") as mock_exec, \
         patch("services.storage.names.refresh_snapshot_names") as mock_refresh:
        update_ticker_meta("NVDA", "NVIDIA Corp", ["AMD"])
    mock_exec.assert_called_once()
    sql = mock_exec.call_args[0][0]
    assert "name" in sql
    mock_refresh.assert_called_once_with("NVDA", "NVIDIA Corp")


# ── target_weight (리밸런싱, task#146) ──────────────────────────────────────

def test_get_holdings_selects_target_weight():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[]) as mock_query:
        storage.get_holdings("user-123")
    assert "target_weight" in mock_query.call_args[0][0]


def test_get_full_portfolio_includes_target_weight_for_holdings():
    from services import storage
    row = {"ticker": "AAPL", "type": "holding", "quantity": 10, "avg_cost": 150.0,
           "target_price": None, "stop_price": None, "target_weight": 40.0,
           "name": "Apple", "market": "US", "exchange": "", "is_etf": False,
           "competitors": [], "moat": None, "growth_plan": None, "risks": None,
           "recent_disclosures": None, "insights": None}
    with patch("services.storage.portfolio.query", return_value=[row]):
        result = storage.get_full_portfolio("user-123")
    assert result["stocks"][0]["target_weight"] == 40.0


def test_save_holdings_upsert_preserves_target_weight_when_not_provided():
    """save_holdings는 target_weight를 넘기지 않아도(일반 수정 폼) 기존 값을 덮어쓰지 않는다(COALESCE)."""
    from services import storage
    mock_cur = MagicMock()
    mock_cur.fetchall.return_value = []
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    with patch("services.storage.portfolio.get_connection") as gc:
        gc.return_value.__enter__.return_value = mock_conn
        storage.save_holdings("user-123", [{"ticker": "AAPL", "quantity": 10, "avg_cost": 150.0}])
    sql, params = next(
        (c.args[0], c.args[1]) for c in mock_cur.execute.call_args_list
        if "INSERT INTO user_stocks" in c.args[0]
    )
    assert "COALESCE(EXCLUDED.target_weight, user_stocks.target_weight)" in sql
    assert params[-1] is None  # h.get("target_weight") → None


def test_set_target_weights_updates_each_ticker():
    from services import storage
    mock_cur = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    with patch("services.storage.portfolio.get_connection") as gc:
        gc.return_value.__enter__.return_value = mock_conn
        storage.set_target_weights("user-123", {"aapl": 40, "TSLA": 60})
    calls = mock_cur.execute.call_args_list
    assert len(calls) == 2
    tickers_updated = {c.args[1][2] for c in calls}
    assert tickers_updated == {"AAPL", "TSLA"}


def test_get_full_portfolio_includes_pinned():
    from services import storage
    row = {"ticker": "AAPL", "type": "holding", "quantity": 10, "avg_cost": 150.0,
           "target_price": None, "stop_price": None, "target_weight": None, "pinned": True,
           "name": "Apple", "market": "US", "exchange": "", "is_etf": False,
           "competitors": [], "moat": None, "growth_plan": None, "risks": None,
           "recent_disclosures": None, "insights": None}
    with patch("services.storage.portfolio.query", return_value=[row]):
        result = storage.get_full_portfolio("user-123")
    assert result["stocks"][0]["pinned"] is True


def test_get_full_portfolio_parses_key_resource_json_text():
    import json
    from services import storage
    key_resource = {"resource": "인력", "one_liner": "1인당 생산성 상승세"}
    row = {"ticker": "AAPL", "type": "holding", "quantity": 10, "avg_cost": 150.0,
           "target_price": None, "stop_price": None, "target_weight": None, "pinned": False,
           "name": "Apple", "market": "US", "exchange": "", "is_etf": False,
           "competitors": [], "moat": None, "growth_plan": None, "risks": None,
           "recent_disclosures": None, "insights": None, "key_resource": json.dumps(key_resource)}
    with patch("services.storage.portfolio.query", return_value=[row]):
        result = storage.get_full_portfolio("user-123")
    assert result["stocks"][0]["key_resource"] == key_resource


def test_get_full_portfolio_parses_competitor_edge_and_market_outlook_json_text():
    import json
    from services import storage
    competitor_edge = {"axis": "점유율", "one_liner": "1위 유지", "entries": [{"ticker": "AAPL", "edge": "브랜드"}]}
    market_outlook = {"market_name": "AI 반도체", "size_current": {"value": 100, "unit": "억달러", "year": 2026},
                       "cagr_pct": 20.0, "sources": [], "one_liner": "성장 지속"}
    row = {"ticker": "AAPL", "type": "holding", "quantity": 10, "avg_cost": 150.0,
           "target_price": None, "stop_price": None, "target_weight": None, "pinned": False,
           "name": "Apple", "market": "US", "exchange": "", "is_etf": False,
           "competitors": [], "moat": None, "growth_plan": None, "risks": None,
           "recent_disclosures": None, "insights": None, "key_resource": None,
           "competitor_edge": json.dumps(competitor_edge), "market_outlook": json.dumps(market_outlook)}
    with patch("services.storage.portfolio.query", return_value=[row]):
        result = storage.get_full_portfolio("user-123")
    assert result["stocks"][0]["competitor_edge"] == competitor_edge
    assert result["stocks"][0]["market_outlook"] == market_outlook


# ── 개인 종목명(user_stocks.custom_name) ─────────────────────────────────────

def _name_row(**extra):
    return {"ticker": "ZZCHECK", "type": "holding", "quantity": 1, "avg_cost": 1.0,
            "name": "공용 이름", "market": "US", "exchange": "", **extra}


def test_user_reads_return_custom_name_when_set():
    from services import storage
    with patch("services.storage.portfolio.query", return_value=[_name_row(custom_name="내 이름")]) as mock_query:
        portfolio = storage.get_full_portfolio("user-123")
        holdings = storage.get_holdings("user-123")
        stocks = storage.get_stocks("user-123")
    assert portfolio["stocks"][0]["name"] == "내 이름"
    assert portfolio["stocks"][0]["custom_name"] == "내 이름"
    assert holdings[0]["name"] == "내 이름"
    assert stocks[0]["name"] == "내 이름"
    assert mock_query.call_count == 3
    assert all("us.custom_name" in c.args[0] for c in mock_query.call_args_list)


def test_full_portfolio_always_carries_shared_name():
    """name은 부르는 사람에 따라 달라지므로, 모두가 같은 이름을 보는 화면이 쓸 공용 이름을 함께 싣는다."""
    from services import storage
    for custom_name in ("내 이름", None):
        rows = [_name_row(custom_name=custom_name), _name_row(ticker="ZZWATCH", type="watchlist", custom_name=custom_name)]
        with patch("services.storage.portfolio.query", return_value=rows):
            portfolio = storage.get_full_portfolio("user-123")
        assert [s["shared_name"] for s in portfolio["stocks"] + portfolio["watchlist"]] == ["공용 이름", "공용 이름"]


def test_get_all_stocks_returns_shared_name_even_when_custom_name_set():
    """get_all_stocks는 모두가 보는 리포트를 만드는 데 쓰이므로 보유·관심 모두 공용 이름이다."""
    from services import storage
    rows = [_name_row(custom_name="내 이름"),
            _name_row(ticker="ZZWATCH", type="watchlist", custom_name="내 관심 이름")]
    with patch("services.storage.portfolio.query", return_value=rows):
        result = storage.get_all_stocks("user-123")
    assert [(s["ticker"], s["name"]) for s in result] == [("ZZCHECK", "공용 이름"), ("ZZWATCH", "공용 이름")]


def test_reads_return_shared_name_when_no_custom_name():
    from services import storage
    for row in (_name_row(), _name_row(custom_name=None)):
        with patch("services.storage.portfolio.query", return_value=[row]):
            assert storage.get_full_portfolio("user-123")["stocks"][0]["name"] == "공용 이름"
            assert storage.get_full_portfolio("user-123")["stocks"][0]["custom_name"] is None
            assert storage.get_holdings("user-123")[0]["name"] == "공용 이름"
            assert storage.get_stocks("user-123")[0]["name"] == "공용 이름"
            assert storage.get_all_stocks("user-123")[0]["name"] == "공용 이름"


def test_migrate_and_schema_both_declare_custom_name(monkeypatch):
    """신규 컬럼은 app_schema.sql(신규 설치)과 main._migrate(기존 DB) 양쪽에 있어야 한다."""
    import pathlib
    import main
    import services.db as db

    ddl = []
    monkeypatch.setattr(db, "execute", lambda sql, *a, **k: ddl.append(sql))
    main._migrate()
    assert "ALTER TABLE user_stocks ADD COLUMN IF NOT EXISTS custom_name text" in ddl

    schema = pathlib.Path(main.__file__).parent.joinpath("app_schema.sql").read_text()
    block = schema.split("CREATE TABLE user_stocks (")[1].split("\n);")[0]
    assert any(line.split() == ["custom_name", "text,"] for line in block.splitlines())


def test_set_pinned_returns_true_when_row_updated():
    from services import storage
    with patch("services.storage.portfolio.execute", return_value=1) as mock_execute:
        result = storage.set_pinned("user-123", "aapl", True)
    assert result is True
    args = mock_execute.call_args[0]
    assert args[1] == (True, "user-123", "AAPL")


def test_set_pinned_returns_false_when_not_owned():
    from services import storage
    with patch("services.storage.portfolio.execute", return_value=0):
        result = storage.set_pinned("user-123", "AAPL", True)
    assert result is False


# ── enrich 이력 (task#345) ──────────────────────────────────────────────────
# 왜 필요한가: tickers의 enrich 필드는 UPDATE로 덮어써 종목당 최신 1판만 남는다.
# 야간 전량 갱신이 직전 판을 지우면 모델·프롬프트 세대를 대조할 방법이 사라진다.

def test_history_fields_match_json_text_fields():
    """순서 고정 튜플과 파싱용 frozenset이 드리프트하면 이력 판이 불완전해진다."""
    from services.storage import portfolio
    assert set(portfolio._HISTORY_FIELDS) == set(portfolio._JSON_TEXT_FIELDS)
    assert len(portfolio._HISTORY_FIELDS) == len(set(portfolio._HISTORY_FIELDS))


def _post_write_row():
    """row_to_json이 돌려줄 쓰기 직후 8필드 — 일부만 보낸 PUT이어도 전체가 담긴다."""
    from services.storage import portfolio
    return {f: f"<{f}>" for f in portfolio._HISTORY_FIELDS}


def test_enrich_stock_records_full_post_write_history():
    import json
    from services import storage
    post = _post_write_row()
    with patch("services.storage.portfolio.query",
               side_effect=[[{"ticker": "AAPL"}], [{"f": post}]]), \
         patch("services.storage.portfolio.execute", return_value=1) as mock_execute:
        assert storage.enrich_stock("AAPL", {"moat": "wide"}) is True

    # 2호출: [0] UPDATE tickers, [1] INSERT enrich_history
    assert mock_execute.call_count == 2, "이력 INSERT가 발행되지 않았다"
    sql, params = mock_execute.call_args_list[1][0]
    assert "INSERT INTO enrich_history" in sql
    assert params[0] == "AAPL"
    # 보낸 필드는 moat 하나뿐이지만 이력에는 8필드 전체가 담겨야 복원이 가능하다.
    assert json.loads(params[1]) == post
    assert json.loads(params[2]) == ["moat"]


def test_enrich_stock_history_records_only_changed_keys_sent():
    import json
    from services import storage
    with patch("services.storage.portfolio.query",
               side_effect=[[{"ticker": "AAPL"}], [{"f": _post_write_row()}]]), \
         patch("services.storage.portfolio.execute", return_value=1) as mock_execute:
        storage.enrich_stock("AAPL", {"risks": "r", "moat": "m"})
    _, params = mock_execute.call_args_list[1][0]
    assert json.loads(params[2]) == ["moat", "risks"]  # 정렬돼 결정적


def test_enrich_stock_survives_history_failure():
    """이력 부재보다 enrich 저장 실패가 나쁘다 — 이력 INSERT가 터져도 True."""
    from services import storage

    def _exec(sql, params=None):
        if "enrich_history" in sql:
            raise RuntimeError("relation does not exist")
        return 1

    with patch("services.storage.portfolio.query",
               side_effect=[[{"ticker": "AAPL"}], [{"f": _post_write_row()}]]), \
         patch("services.storage.portfolio.execute", side_effect=_exec) as mock_execute:
        assert storage.enrich_stock("AAPL", {"moat": "wide"}) is True
    # 이빨 — 이력 경로가 아예 호출되지 않아도 위 단언은 참이므로, 시도했음을 못박는다.
    assert any("enrich_history" in c[0][0] for c in mock_execute.call_args_list)
