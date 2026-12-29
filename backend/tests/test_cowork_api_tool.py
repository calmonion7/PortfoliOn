"""분석 세션의 앱 창구(scripts/cowork-api-tool.py)의 계약 — 허용한 요청만 앱에 닿고, 응답은 필요한 자료만 남긴다.

창구를 실제 프로세스로 띄워 stdio로 말하고, 앱은 로컬 가짜 HTTP 서버다(요청을 전부 기록).
"""
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent.parent / "scripts" / "cowork-api-tool.py"
KEY = "sk-cowork-FAKE-KEY-FOR-TEST"
MEMO = "ZZ자유롭게 쓴 글"
OFFICIAL = "ZZCheck Holdings"

COMPETITORS = [
    {"ticker": "ZZCHECK", "name": OFFICIAL, "is_self": True, "per": 11.0},
    {"ticker": "ZZPEER", "name": "ZZPeer Inc", "is_self": False, "per": 9.0},
    {"ticker": MEMO, "name": MEMO, "is_self": False, "per": None},
]
RESPONSES = {
    "/api/stocks": [
        {"ticker": "ZZCHECK", "name": MEMO, "type": "holding", "market": "US",
         "enriched_at": None, "analyst_target": True},
        {"ticker": "ZZOTHER", "name": MEMO, "type": "watchlist", "market": MEMO,
         "enriched_at": "2026-01-02T00:00:00", "analyst_target": False},
    ],
    "/api/report/list": {"stocks": {
        "ZZCHECK": {"name": MEMO, "dates": ["2026-01-02", "2026-01-01"], "category": "holdings", "market": "US",
                    "exchange": MEMO, "summary": {"name": MEMO}, "pinned": True},
        "ZZOTHER": {"name": MEMO, "dates": [], "category": "watchlist", "market": "KR", "exchange": "", "summary": None},
    }, "last_scheduled_date": {"US": "2026-01-02"}},
    "/api/report/ZZCHECK/2026-01-02": {
        "ticker": "ZZCHECK", "date": "2026-01-02", "enriched_at": None,
        "summary": {"ticker": "ZZCHECK", "name": MEMO, "shared_name": MEMO, "moat": MEMO, "growth_plan": MEMO,
                    "exchange": MEMO, "market": MEMO, "price": 10.5, "risks": "환율", "competitors_data": COMPETITORS}},
    "/api/analyst-reports": {"reports": [{"ticker": "ZZCHECK", "published_date": "2026-01-02",
                                          "title": "한줄 논지", "name": MEMO, "market": MEMO, "format": 2}]},
    "/api/analyst-reports/ZZCHECK": {"ticker": "ZZCHECK", "reports": [
        {"ticker": "ZZCHECK", "published_date": "2026-01-02", "title": "한줄 논지", "name": MEMO, "market": MEMO}]},
    "/api/analyst-reports/ZZCHECK/2026-01-02": {
        "ticker": "ZZCHECK", "published_date": "2026-01-02", "title": "한줄 논지", "name": MEMO,
        "market": MEMO, "lenses": [{"id": 1, "signal": "go"}],
        "data": {"name": MEMO, "market": MEMO, "price": 10.5, "competitors": COMPETITORS}},
    "/api/tech-reports": {"reports": [{"slug": "smr", "title": "리드 문장"}], "topics": []},
    "/api/tech-reports/smr": {"slug": "smr", "reports": [{"slug": "smr", "title": "리드 문장"}]},
}
WRITES = [
    ("PUT", "/api/stocks/enrich/batch", [{"ticker": "ZZCHECK", "risks": "환율"}]),
    ("PUT", "/api/stocks/ZZCHECK/enrich", {"risks": "환율"}),
    ("POST", "/api/report/generate?tickers=ZZCHECK,ZZOTHER", None),
    ("POST", "/api/analyst-reports/ZZCHECK", {"format": 2}),
    ("POST", "/api/tech-reports/smr", {"title": "리드 문장"}),
]


@pytest.fixture
def app():
    """가짜 앱 — `requests`에 받은 것을 전부 적고, `override`에 든 (상태, 헤더, 본문)을 먼저 돌려준다."""
    class Handler(BaseHTTPRequestHandler):
        def _serve(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            srv = self.server
            srv.requests.append({"method": self.command, "path": self.path, "headers": self.headers,
                                 "body": json.loads(raw) if raw else None})
            if self.path in srv.override:
                status, headers, payload = srv.override[self.path]
            elif self.command == "GET":
                status, headers = (200, {}) if self.path in RESPONSES else (404, {})
                payload = RESPONSES.get(self.path, {"detail": MEMO})
            else:
                status, headers, payload = 200, {}, {"ok": True}
            data = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_PUT = do_POST = _serve

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.requests, srv.override = [], {}
    srv.base = f"http://127.0.0.1:{srv.server_port}"
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def env_file(tmp_path):
    f = tmp_path / "fake.env"
    f.write_text(f"OTHER=1\nCOWORK_API_KEY={KEY}\n")
    return f


def _talk(messages, app, env_file, *extra, python=sys.executable):
    """창구를 띄워 메시지를 순서대로 넣고 (응답 목록, 프로세스 결과)를 돌려준다. 키는 어떤 출력에도 없어야 한다."""
    lines = "".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages)
    r = subprocess.run(
        [python, str(TOOL), "--env-file", str(env_file), "--base", app.base, *extra],
        input=lines.encode(), capture_output=True, timeout=30,
        env={"PATH": os.environ.get("PATH", "")})   # 로케일이 없어도 한글이 온전해야 한다
    assert KEY.encode() not in r.stdout + r.stderr
    return [json.loads(line) for line in r.stdout.splitlines()], r


def _calls(app, env_file, calls, *extra):
    """도구 호출 여러 건 → [(거부 여부, 글)]"""
    out, r = _talk([{"jsonrpc": "2.0", "id": i, "method": "tools/call",
                     "params": {"name": name, "arguments": args}}
                    for i, (name, args) in enumerate(calls)], app, env_file, *extra)
    assert r.returncode == 0, r.stderr.decode()
    assert [m["id"] for m in out] == list(range(len(calls)))
    return [(m["result"]["isError"], m["result"]["content"][0]["text"]) for m in out]


def _get(path, **kw):
    return "api_get", {"path": path, **kw}


def _write(method, path, body=None):
    return "api_write", {"method": method, "path": path, "body": body}


def test_allowed_requests_reach_app_with_key_header(app, env_file):
    results = _calls(app, env_file, [_get(p) for p in RESPONSES] + [_write(*w) for w in WRITES])
    assert [err for err, _ in results] == [False] * len(results)
    got = [(q["method"], q["path"], q["body"]) for q in app.requests]
    assert got == [("GET", p, None) for p in RESPONSES] + WRITES
    assert {q["headers"]["X-API-Key"] for q in app.requests} == {KEY}
    # python 기본 UA는 앱 앞단이 막는다(deploy-ops 스킬)
    assert not any("python" in q["headers"]["User-Agent"].lower() for q in app.requests)


@pytest.mark.parametrize("call", [
    _get("/api/admin/users"),
    _get("/api/portfolio"),
    _get("/health"),
    _get("api/stocks"),
    _get("/api/stocks?x=1"),
    _get("/api/stocks\n"),
    _get("/api/stocks/"),
    _get("/api/report/list?scope=all"),
    _get("/api/report/ZZCHECK/latest"),
    _get("/api/report/ZZCHECK/2026-01-02/x"),
    _get("/api/report/../2026-01-02"),
    _get("/api/report/ZZ..CHECK/2026-01-02"),
    _get("/api/report/%5A%5ACHECK/2026-01-02"),
    _get("/api/report/ZZCHECK%2F2026-01-02"),
    _get("/api//stocks"),
    _get("//example.invalid/api/stocks"),
    _get("http://example.invalid/api/stocks"),
    _get("@example.invalid/api/stocks"),
    _get("/api/report/ZZCHECK/２０２６-01-02"),
    _get("/api/stocks/enrich/batch"),
    _get(None),
    _write("GET", "/api/stocks"),
    _write("DELETE", "/api/analyst-reports/ZZCHECK"),
    _write("PATCH", "/api/stocks/ZZCHECK/enrich", {}),
    _write("POST", "/api/stocks/ZZCHECK/enrich", {}),
    _write("PUT", "/api/report/generate?tickers=ZZCHECK"),
    _write("POST", "/api/report/generate"),
    _write("POST", "/api/report/generate?tickers="),
    _write("POST", "/api/report/generate?tickers=ZZCHECK&date=2026-01-01"),
    _write("POST", "/api/report/generate/ZZCHECK"),
    _write("POST", "/api/admin/cowork/fire", {}),
    _write(None, "/api/stocks/enrich/batch", []),
    ("api_delete", {"path": "/api/stocks"}),
], ids=lambda c: f"{c[0]} {c[1].get('method', '')} {c[1]['path']!r}")
def test_requests_outside_the_list_are_not_sent(app, env_file, call):
    [(refused, _)] = _calls(app, env_file, [call])
    assert refused
    assert app.requests == []


@pytest.mark.parametrize("call", [_get("/api/stocks"), _write("PUT", "/api/stocks/ZZCHECK/enrich", {"risks": "환율"})],
                         ids=["get", "write"])
def test_redirect_is_not_followed(app, env_file, call):
    app.override[call[1]["path"]] = (307, {"Location": app.base + "/api/tech-reports"}, {})
    [(refused, _)] = _calls(app, env_file, [call])
    assert refused
    assert len(app.requests) == 1   # 가리킨 곳으로는 아무것도 가지 않는다


def test_scoped_run_writes_only_its_tickers(app, env_file):
    ok = [
        _write("PUT", "/api/stocks/enrich/batch", [{"ticker": "ZZCHECK"}, {"ticker": "zzsecond"}]),
        _write("PUT", "/api/stocks/zzcheck/enrich", {"risks": "환율"}),
        _write("POST", "/api/report/generate?tickers=ZZCHECK,ZZSECOND"),
        _get("/api/stocks"),
    ]
    refused = [
        _write("PUT", "/api/stocks/enrich/batch", [{"ticker": "ZZCHECK"}, {"ticker": "ZZOTHER"}]),
        _write("PUT", "/api/stocks/enrich/batch", [{"ticker": "ZZCHECK"}, {"risks": "환율"}]),
        _write("PUT", "/api/stocks/enrich/batch", {"ticker": "ZZCHECK"}),
        _write("PUT", "/api/stocks/enrich/batch", ["ZZCHECK"]),
        _write("PUT", "/api/stocks/enrich/batch", []),
        _write("PUT", "/api/stocks/enrich/batch"),
        _write("PUT", "/api/stocks/ZZOTHER/enrich", {"risks": "환율"}),
        _write("POST", "/api/report/generate?tickers=ZZCHECK,ZZOTHER"),
        _write("POST", "/api/analyst-reports/ZZCHECK", {}),
        _write("POST", "/api/tech-reports/smr", {}),
    ]
    results = _calls(app, env_file, ok + refused, "--tickers", "ZZCHECK,ZZSECOND")
    assert [err for err, _ in results] == [False] * len(ok) + [True] * len(refused)
    assert len(app.requests) == len(ok)


@pytest.mark.parametrize("tickers", ["", " ", "ZZCHECK,", f"ZZCHECK,{MEMO}"])
def test_unusable_ticker_scope_does_not_start(app, env_file, tickers):
    """범위를 읽지 못하면 범위 없는 회차로 넓어지지 않고 뜨지 않는다."""
    out, r = _talk([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], app, env_file, "--tickers", tickers)
    assert r.returncode != 0 and out == [] and "--tickers" in r.stderr.decode()


def test_reads_keep_only_needed_fields(app, env_file):
    texts = [t for _, t in _calls(app, env_file, [_get(p) for p in RESPONSES])]
    for path, text in zip(RESPONSES, texts):
        assert "ZZ자유" not in text, path
    got = dict(zip(RESPONSES, map(json.loads, texts)))
    assert got["/api/stocks"] == [
        {"ticker": "ZZCHECK", "type": "holding", "market": "US", "enriched_at": None, "analyst_target": True},
        {"ticker": "ZZOTHER", "type": "watchlist", "market": None,
         "enriched_at": "2026-01-02T00:00:00", "analyst_target": False}]
    assert got["/api/report/list"] == {
        "ZZCHECK": {"date": "2026-01-02", "category": "holdings", "market": "US"},
        "ZZOTHER": {"date": None, "category": "watchlist", "market": "KR"}}
    summary = got["/api/report/ZZCHECK/2026-01-02"]["summary"]
    assert summary == {"ticker": "ZZCHECK", "name": OFFICIAL, "market": None, "price": 10.5, "risks": "환율",
                       "competitors_data": COMPETITORS[:2]}
    for path in ("/api/analyst-reports", "/api/analyst-reports/ZZCHECK"):
        assert got[path]["reports"][0]["market"] is None
    detail = got["/api/analyst-reports/ZZCHECK/2026-01-02"]
    assert detail["market"] is None
    assert detail["title"] == "한줄 논지" and detail["lenses"] == [{"id": 1, "signal": "go"}]
    assert detail["data"] == {"name": OFFICIAL, "market": None, "price": 10.5, "competitors": COMPETITORS[:2]}


@pytest.mark.parametrize("market", ["US", "KR"])
def test_reads_keep_known_market(app, env_file, market):
    snapshot, detail = "/api/report/ZZCHECK/2026-01-02", "/api/analyst-reports/ZZCHECK/2026-01-02"
    lists = ["/api/analyst-reports", "/api/analyst-reports/ZZCHECK"]
    app.override[snapshot] = (200, {}, {"ticker": "ZZCHECK", "summary": {"market": market}})
    app.override[detail] = (200, {}, {"ticker": "ZZCHECK", "market": market, "data": {"market": market}})
    for path in lists:
        app.override[path] = (200, {}, {"reports": [{"ticker": "ZZCHECK", "market": market}]})
    got = [json.loads(t) for _, t in _calls(app, env_file, [_get(p) for p in (snapshot, detail, *lists)])]
    assert [got[0]["summary"]["market"], got[1]["market"], got[1]["data"]["market"],
            *(g["reports"][0]["market"] for g in got[2:])] == [market] * 5


def test_snapshot_without_own_row_uses_ticker_as_name(app, env_file):
    path = "/api/report/ZZCHECK/2026-01-02"
    app.override[path] = (200, {}, {"ticker": "ZZCHECK", "summary": {"name": MEMO, "competitors_data": []}})
    [(_, text)] = _calls(app, env_file, [_get(path)])
    assert json.loads(text)["summary"] == {"name": "ZZCHECK", "competitors_data": []}


def test_failed_or_unexpected_read_gives_no_body(app, env_file):
    app.override["/api/stocks"] = (200, {}, {"detail": MEMO})
    results = _calls(app, env_file, [_get("/api/report/ZZGONE/2026-01-02"), _get("/api/stocks")])
    assert all(refused for refused, _ in results)
    assert "404" in results[0][1]
    assert not any("ZZ자유" in text for _, text in results)


def test_write_returns_status_and_body_for_recovery(app, env_file):
    detail = {"detail": [{"loc": ["body", 1, "market_outlook"], "msg": "형식이 다릅니다"}]}
    app.override["/api/stocks/enrich/batch"] = (422, {}, detail)
    [(_, text)] = _calls(app, env_file, [_write("PUT", "/api/stocks/enrich/batch", [{"ticker": "ZZCHECK"}])])
    status, body = text.split("\n", 1)
    assert status == "HTTP 422" and json.loads(body) == detail


def test_body_given_as_json_text_is_checked_and_sent_the_same(app, env_file):
    path = "/api/stocks/enrich/batch"
    results = _calls(app, env_file, [
        _write("PUT", path, '[{"ticker": "ZZCHECK"}]'),
        _write("PUT", path, '[{"ticker": "ZZOTHER"}]'),
        _write("PUT", path, "[{"),
    ], "--tickers", "ZZCHECK")
    assert [err for err, _ in results] == [False, True, True]
    assert [q["body"] for q in app.requests] == [[{"ticker": "ZZCHECK"}]]


def test_long_read_is_paged_without_loss(app, env_file):
    path = "/api/tech-reports/smr"
    payload = {"slug": "smr", "text": "가나다라" * 12000}
    app.override[path] = (200, {}, payload)
    joined, offset = "", 0
    for _ in range(10):
        [(refused, text)] = _calls(app, env_file, [_get(path, offset=offset)])
        assert not refused
        chunk, sep, note = text.partition("\n[이어짐")
        joined += chunk
        if not sep:
            break
        offset = int(note.split("offset=")[1].rstrip("]"))
        assert offset == len(joined)
    assert json.loads(joined) == payload


def test_key_is_masked_in_echoed_body_and_connection_errors(app, env_file):
    app.override["/api/stocks/ZZCHECK/enrich"] = (400, {}, {"detail": KEY})
    app.override["/api/tech-reports"] = (200, {}, {"reports": KEY})
    _calls(app, env_file, [_write("PUT", "/api/stocks/ZZCHECK/enrich", {}), _get("/api/tech-reports")])
    env_file.write_text(f"COWORK_API_KEY={KEY}가\n", encoding="utf-8")   # 헤더에 못 싣는 값
    [(refused, _)] = _calls(app, env_file, [_get("/api/stocks")])
    assert refused
    env_file.write_text(f"COWORK_API_KEY={KEY}\n")
    app.shutdown()
    app.server_close()
    [(refused, _)] = _calls(app, env_file, [_get("/api/stocks")])
    assert refused


def test_missing_key_does_not_start(app, env_file):
    env_file.write_text("OTHER=1\nCOWORK_API_KEY=\n")
    out, r = _talk([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], app, env_file)
    assert r.returncode != 0 and out == [] and "COWORK_API_KEY" in r.stderr.decode()


def _python39():
    for exe in filter(None, (shutil.which("python3.9"), "/usr/bin/python3")):
        try:
            v = subprocess.run([exe, "-c", "import sys; print(sys.version_info[:2] == (3, 9))"],
                               capture_output=True, text=True)
        except OSError:
            continue
        if v.stdout.strip() == "True":
            return exe
    return None


@pytest.mark.parametrize("old", [False, True], ids=["current", "python3.9"])
def test_protocol_round_trip(app, env_file, old):
    python = _python39() if old else sys.executable
    assert python, "python3.9를 찾지 못했다 — 창구는 3.9로도 떠야 한다"
    out, r = _talk([
        {"jsonrpc": "2.0", "id": 0, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        "이건 JSON이 아니다",
        {"jsonrpc": "2.0", "id": 2, "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "ping"},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "api_get", "arguments": {"path": "/api/report/ZZCHECK/2026-01-02"}}},
    ], app, env_file, python=python)
    assert r.returncode == 0, r.stderr.decode()
    assert [m["id"] for m in out] == [0, 1, None, 2, 3, 4]
    assert out[0]["result"]["protocolVersion"] == "2025-06-18" and "tools" in out[0]["result"]["capabilities"]
    tools = {t["name"]: t["inputSchema"] for t in out[1]["result"]["tools"]}
    assert set(tools) == {"api_get", "api_write"}
    assert tools["api_get"]["required"] == ["path"]
    assert out[2]["error"]["code"] == -32700 and out[3]["error"]["code"] == -32601
    assert out[4]["result"] == {}
    assert OFFICIAL in out[5]["result"]["content"][0]["text"]
