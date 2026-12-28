#!/usr/bin/env python3
"""루틴 세션이 PortfoliOn 앱에 닿는 창구 — stdio MCP 서버.

도구는 `api_get`(읽기)·`api_write`(저장·발행) 둘이고, `ROUTES`에 있는 요청만 앱으로 보낸다. 그 밖은 보내지 않고 거부한다.
- 앱 키(COWORK_API_KEY)는 이 프로세스가 `--env-file`에서 직접 읽는다. 세션에는 어떤 출력으로도 건네지 않는다.
- `--tickers`를 주면 그 종목의 저장·리포트 재생성만 받는다(대상 지정 회차).
- 읽기 응답은 루틴에 필요한 자료만 남긴다(`_CLEAN`). 종목 이름은 시세 제공처의 공식 이름만 싣는다.

launchd 파이썬이 3.9라 표준 라이브러리와 3.9 문법만 쓴다.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://portfolion.taebro.com"
_TIMEOUT = 120
_PAGE = 20000  # 한 번에 돌려주는 글자 수 — MCP 도구 출력 상한(25,000토큰) 안에 한글이 들어가는 크기

_T = r"[A-Za-z0-9][A-Za-z0-9.\-]{0,14}"
_D = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_S = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_TICKER = re.compile(_T)

ENRICH_BATCH = "/api/stocks/enrich/batch"
ROUTES = [(method, re.compile(pattern)) for method, pattern in (
    ("GET", r"/api/stocks"),
    ("GET", r"/api/report/list"),
    ("GET", rf"/api/report/{_T}/{_D}"),
    ("GET", r"/api/analyst-reports"),
    ("GET", rf"/api/analyst-reports/{_T}"),
    ("GET", rf"/api/analyst-reports/{_T}/{_D}"),
    ("GET", r"/api/tech-reports"),
    ("GET", rf"/api/tech-reports/{_S}"),
    ("PUT", ENRICH_BATCH),
    ("PUT", rf"/api/stocks/(?P<tickers>{_T})/enrich"),
    ("POST", rf"/api/report/generate\?tickers=(?P<tickers>{_T}(?:,{_T})*)"),
    ("POST", rf"/api/analyst-reports/{_T}"),
    ("POST", rf"/api/tech-reports/{_S}"),
)]


class Refused(Exception):
    """앱에 보내지 않았거나 결과를 건네지 않는 까닭 — 이 글만 세션에 보인다."""


def match_route(method, path):
    """허용한 요청이면 정규식 match, 아니면 None."""
    if not isinstance(path, str) or any(s in path for s in ("%", "..", "//")):
        return None
    return next((m for allowed, rx in ROUTES if allowed == method for m in [rx.fullmatch(path)] if m), None)


def check_scope(path, match, body, scope):
    """대상 지정 회차(scope)면 그 종목의 저장·재생성만 통과시킨다. 하나라도 섞이면 통째로 거부한다."""
    if scope is None:
        return
    if path == ENRICH_BATCH:
        items = body if isinstance(body, list) else []
        tickers = [i.get("ticker") if isinstance(i, dict) else None for i in items]
    else:
        tickers = (match.groupdict().get("tickers") or "").split(",")
    if not tickers or not all(isinstance(t, str) and t.upper() in scope for t in tickers):
        raise Refused("이 회차의 대상 종목만 저장·재생성할 수 있다: " + ", ".join(sorted(scope)))


# ── 읽기 응답 정리 ──────────────────────────────────────────────────────────

def _is_ticker(value):
    return isinstance(value, str) and bool(_TICKER.fullmatch(value))


def _market(value):
    return value if value in ("US", "KR") else None


def _without(data, *keys):
    """keys를 빼고, market 칸이 있으면 US·KR만 남긴다."""
    return {k: _market(v) if k == "market" else v for k, v in data.items() if k not in keys}


def _official(data, peers_key, ticker):
    """이름을 자사 행의 시세 제공처 이름(없으면 티커)으로 바꾸고, 티커 형식이 아닌 비교 행은 버린다."""
    peers = [p for p in data.get(peers_key) or [] if _is_ticker(p.get("ticker"))]
    own = next((p.get("name") for p in peers if p.get("is_self")), None)
    return {**_without(data, "shared_name", "moat", "growth_plan", "exchange"), "name": own or ticker, peers_key: peers}


def _clean_stocks(data):
    return [{"ticker": s["ticker"], "type": s["type"], "market": _market(s["market"]),
             "enriched_at": s["enriched_at"], "analyst_target": s["analyst_target"]}
            for s in data if _is_ticker(s["ticker"])]


def _clean_report_list(data):
    return {t: {"date": s["dates"][0] if s["dates"] else None, "category": s["category"],
                "market": _market(s["market"])}
            for t, s in data["stocks"].items() if _is_ticker(t)}


def _clean_snapshot(data):
    return {**data, "summary": _official(data["summary"], "competitors_data", data["ticker"])}


def _clean_analyst_list(data):
    return {**data, "reports": [_without(r, "name") for r in data["reports"]]}


def _clean_analyst_detail(data):
    return {**_without(data, "name"), "data": _official(data["data"], "competitors", data["ticker"])}


def _clean(path, data):
    parts = path.split("/")[2:]
    if parts[0] == "stocks":
        return _clean_stocks(data)
    if parts[0] == "report":
        return _clean_report_list(data) if len(parts) == 2 else _clean_snapshot(data)
    if parts[0] == "analyst-reports":
        return _clean_analyst_detail(data) if len(parts) == 3 else _clean_analyst_list(data)
    return data  # tech-reports — 루틴이 쓴 발행물뿐이다


# ── 앱 호출 ────────────────────────────────────────────────────────────────

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


# 프록시 환경 변수도 따르지 않는다 — 키는 --base 로만 간다.
_OPENER = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


class Gate:
    def __init__(self, key, base, scope):
        self.key, self.base, self.scope = key, base.rstrip("/"), scope

    def _send(self, method, path, body=None):
        """(상태 코드, 본문 글). 오류문에는 연결 실패의 까닭만 싣는다 — 그 밖의 예외 글에는 헤더 값이 섞일 수 있다."""
        # User-Agent: Cloudflare가 파이썬 기본값을 403(1010)으로 막는다(deploy-ops 스킬).
        headers = {"X-API-Key": self.key, "Content-Type": "application/json", "User-Agent": "curl/8.7.1"}
        try:
            data = None if method == "GET" else b"" if body is None else json.dumps(body).encode()
            req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
            try:
                with _OPENER.open(req, timeout=_TIMEOUT) as r:
                    status, raw = r.status, r.read()
            except urllib.error.HTTPError as e:
                status, raw = e.code, e.read()
        except urllib.error.URLError as e:
            raise Refused(f"앱에 연결하지 못했다({e.reason})")
        except Exception as e:
            raise Refused(f"앱에 요청하지 못했다({type(e).__name__})")
        if 300 <= status < 400:
            raise Refused(f"HTTP {status} — 다른 주소로 넘기는 응답은 따라가지 않는다")
        return status, raw.decode("utf-8", "replace").replace(self.key, "[가림]")

    def api_get(self, path=None, offset=0):
        if not match_route("GET", path):
            raise Refused("허용되지 않은 읽기 요청이다")
        if not isinstance(offset, int) or offset < 0:
            raise Refused("offset은 0 이상의 정수다")
        status, text = self._send("GET", path)
        if status != 200:
            raise Refused(f"HTTP {status}")
        try:
            text = json.dumps(_clean(path, json.loads(text)), ensure_ascii=False, separators=(",", ":"))
        except Exception:
            raise Refused("응답 형식이 예상과 달라 싣지 않는다")
        end = offset + _PAGE
        note = f"\n[이어짐: 전체 {len(text)}자, 다음은 offset={end}]" if end < len(text) else ""
        return text[offset:end] + note

    def api_write(self, method=None, path=None, body=None):
        match = match_route(method, path) if method in ("PUT", "POST") else None
        if not match:
            raise Refused("허용되지 않은 저장 요청이다")
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except ValueError:
                raise Refused("body가 올바른 JSON이 아니다")
        check_scope(path, match, body, self.scope)
        status, text = self._send(method, path, body)
        return f"HTTP {status}\n{text}"


# ── MCP(stdio, 한 줄에 JSON-RPC 메시지 하나) ────────────────────────────────

TOOLS = [
    {"name": "api_get",
     "description": "PortfoliOn 앱에서 자료를 읽는다. 응답이 길면 끝에 다음 offset을 알려 준다 — 같은 path로 이어 읽는다.",
     "inputSchema": {"type": "object", "required": ["path"], "additionalProperties": False, "properties": {
         "path": {"type": "string", "description": "예: /api/stocks"},
         "offset": {"type": "integer", "minimum": 0, "default": 0}}}},
    {"name": "api_write",
     "description": "PortfoliOn 앱에 저장·발행을 요청한다. 'HTTP <상태 코드>' 다음 줄부터 응답 본문을 그대로 돌려준다.",
     "inputSchema": {"type": "object", "required": ["method", "path"], "additionalProperties": False, "properties": {
         "method": {"type": "string", "enum": ["PUT", "POST"]},
         "path": {"type": "string", "description": "예: /api/stocks/enrich/batch"},
         "body": {"type": ["object", "array"], "description": "JSON 본문. 없으면 뺀다"}}}},
]


def _call(gate, params):
    tool = {"api_get": gate.api_get, "api_write": gate.api_write}.get(params.get("name"))
    try:
        if not tool:
            raise Refused("없는 도구다")
        try:
            text, refused = tool(**(params.get("arguments") or {})), False
        except TypeError:
            raise Refused("도구 인자가 맞지 않는다")
    except Refused as e:
        text, refused = str(e), True
    return {"content": [{"type": "text", "text": text}], "isError": refused}


def _handle(gate, line):
    """응답 메시지, 답할 것이 없으면(알림) None."""
    try:
        msg = json.loads(line)
    except ValueError:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    if "id" not in msg:
        return None
    method, params = msg.get("method"), msg.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": msg["id"]}
    if method == "initialize":
        reply["result"] = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                           "capabilities": {"tools": {}},
                           "serverInfo": {"name": "portfolion", "version": "1"}}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        reply["result"] = _call(gate, params)
    elif method == "ping":
        reply["result"] = {}
    else:
        reply["error"] = {"code": -32601, "message": "Method not found"}
    return reply


def _read_key(env_file):
    for line in Path(env_file).read_text(encoding="utf-8").splitlines():
        if line.startswith("COWORK_API_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def main():
    ap = argparse.ArgumentParser(description="루틴 세션의 앱 창구(stdio MCP)")
    ap.add_argument("--env-file", required=True)
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--tickers", help="쉼표로 나눈 대상 종목 — 주면 이 종목만 저장한다")
    args = ap.parse_args()
    scope = None
    if args.tickers is not None:
        scope = {t.upper() for t in args.tickers.split(",")}
        if not all(_is_ticker(t) for t in scope):
            sys.exit("--tickers를 읽을 수 없다")
    key = _read_key(args.env_file)
    if not key:
        sys.exit("COWORK_API_KEY가 env 파일에 없다")
    gate = Gate(key, args.base, scope)
    for line in sys.stdin.buffer:
        reply = _handle(gate, line)
        if reply is not None:
            sys.stdout.buffer.write(json.dumps(reply).encode() + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
