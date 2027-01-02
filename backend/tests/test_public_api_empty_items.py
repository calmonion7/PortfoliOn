"""S3 — 공공데이터포털 빈응답 AttributeError 가드 (bug-report #24·#25)"""
import traceback
from unittest.mock import patch, MagicMock

import pytest
import requests


def _make_response(body: dict) -> MagicMock:
    m = MagicMock()
    m.ok = True
    m.json.return_value = {"response": {"body": body}}
    return m


# ── lending_service._api_get ──────────────────────────────────────────────────

class TestLendingApiGet:
    def _call(self, body):
        from services import lending_service
        with patch("services.lending_service.requests.get", return_value=_make_response(body)):
            return lending_service._api_get()

    def test_empty_items_string_returns_empty_list(self):
        # 공공데이터포털 무결과: {"items": ""}
        result = self._call({"items": ""})
        assert result == []

    def test_normal_items_list(self):
        item = {"basDt": "20240101", "foo": "bar"}
        result = self._call({"items": {"item": [item]}})
        assert result == [item]

    def test_normal_items_single_dict(self):
        # API가 단건일 때 list가 아닌 dict를 반환하는 경우
        item = {"basDt": "20240101"}
        result = self._call({"items": {"item": item}})
        assert result == [item]


# ── leverage_service._kofia_get ───────────────────────────────────────────────

class TestKofiaGet:
    def _call(self, body):
        from services import leverage_service
        with patch("services.leverage_service.requests.get", return_value=_make_response(body)):
            return leverage_service._kofia_get("http://fake/endpoint")

    def test_empty_items_string_returns_empty_list(self):
        # 공공데이터포털 무결과: {"items": "", "totalCount": 0, ...}
        result = self._call({"items": "", "totalCount": 0, "pageNo": 1, "numOfRows": 1000})
        assert result == []

    def test_normal_items_list(self):
        item = {"basDt": "20240101", "val": "1"}
        result = self._call({"items": {"item": [item]}, "totalCount": 1, "pageNo": 1, "numOfRows": 1000})
        assert result == [item]

    def test_normal_items_single_dict(self):
        item = {"basDt": "20240101"}
        result = self._call({"items": {"item": item}, "totalCount": 1, "pageNo": 1, "numOfRows": 1000})
        assert result == [item]


# ── 요청 실패 글 ──────────────────────────────────────────────────────────────

_FAKE_KEY = "ZZCHECK-FAKE-VALUE"


def _fail_with(exc_type):
    """실제 requests처럼 요청 주소가 든 예외를 던지는 가짜 get."""
    def _get(url, **_kwargs):
        raise exc_type(f"HTTPSConnectionPool(host='fake', port=443): Max retries exceeded with url: {url}")
    return _get


def _call_lending():
    from services import lending_service
    return lending_service._api_get()


def _call_kofia():
    from services import leverage_service
    return leverage_service._kofia_get("http://fake/someEndpoint")


@pytest.fixture
def fake_key(monkeypatch):
    monkeypatch.setenv("KOFIA_API_KEY", _FAKE_KEY)
    return _FAKE_KEY


@pytest.mark.parametrize("call", [_call_lending, _call_kofia])
@pytest.mark.parametrize("exc_type", [requests.ConnectionError, requests.ConnectTimeout])
def test_request_failure_message_is_short(call, exc_type, fake_key, monkeypatch):
    monkeypatch.setattr(requests, "get", _fail_with(exc_type))
    with pytest.raises(Exception) as ei:
        call()
    message = str(ei.value)
    full = "".join(traceback.format_exception(type(ei.value), ei.value, ei.value.__traceback__))
    assert exc_type.__name__ in message
    for text in (message, full):
        assert fake_key not in text
        assert "serviceKey" not in text


def test_request_failure_message_names_endpoint(fake_key, monkeypatch):
    monkeypatch.setattr(requests, "get", _fail_with(requests.ConnectionError))
    with pytest.raises(Exception, match=r"\[someEndpoint\]"):
        _call_kofia()


@pytest.mark.parametrize("call", [_call_lending, _call_kofia])
def test_request_recovers_after_failure(call, fake_key, monkeypatch):
    item = {"basDt": "20240101"}
    monkeypatch.setattr(requests, "get", _fail_with(requests.ConnectionError))
    with pytest.raises(Exception):
        call()
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: _make_response({"items": {"item": [item]}, "totalCount": 1}))
    assert call() == [item]


def test_lending_sync_failure_message_is_short(fake_key, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from auth import require_admin
    from routers.market_indicators import router
    from services import job_runs, lending_service

    run_execute = MagicMock()
    monkeypatch.setattr(job_runs, "query", lambda *a, **k: [{"id": 1}])
    monkeypatch.setattr(job_runs, "execute", run_execute)
    monkeypatch.setattr(lending_service, "execute", lambda *a, **k: None)
    monkeypatch.setattr(requests, "get", _fail_with(requests.ConnectionError))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_admin] = lambda: "admin-id"

    resp = TestClient(app).post("/api/market/lending/sync")

    assert resp.status_code == 500
    updates = [c.args[1] for c in run_execute.call_args_list if c.args[0].startswith("UPDATE job_runs")]
    assert len(updates) == 1
    status, error, run_id = updates[0]
    assert (status, run_id) == ("failed", 1)
    for text in (resp.json()["detail"], error):
        assert "ConnectionError" in text
        assert fake_key not in text


def test_backfill_failure_message_is_short(fake_key, monkeypatch):
    from services import job_runs, leverage_service as svc

    # backfill_with_progress가 전역을 새 dict로 갈아끼우므로 먼저 등록해 테스트 뒤 되돌린다.
    monkeypatch.setattr(svc, "_backfill_progress", svc._backfill_progress)
    monkeypatch.setattr(job_runs, "query", lambda *a, **k: [{"id": 1}])
    monkeypatch.setattr(job_runs, "execute", lambda *a, **k: None)
    monkeypatch.setattr(svc, "query", lambda *a, **k: [])
    monkeypatch.setattr(svc.time, "sleep", lambda *a, **k: None)
    monkeypatch.setattr(requests, "get", _fail_with(requests.ConnectionError))

    svc.backfill_with_progress(2021, 2021)

    progress = svc._backfill_progress
    assert progress["error"].startswith("2021: ")
    assert "ConnectionError" in progress["error"]
    assert fake_key not in progress["error"]
    assert progress["running"] is False


# ── 백필 진행 상황 조회 ───────────────────────────────────────────────────────

def test_backfill_progress_error_is_admin_only(monkeypatch):
    """일반 사용자는 error만 빈 문자열이고 진행률은 그대로, 관리자는 저장된 그대로 받는다."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from auth import get_current_user
    from routers.market_indicators import router
    from services import leverage_service as svc

    stored = {"running": True, "done": 2, "total": 6, "current": "2023년", "error": "2022: ZZCHECK 실패 이유"}
    monkeypatch.setattr(svc, "_backfill_progress", dict(stored))
    monkeypatch.setattr("routers.market_indicators.is_admin", lambda user_id: user_id == "admin-id")
    app = FastAPI()
    app.include_router(router)

    def _get(user_id):
        app.dependency_overrides[get_current_user] = lambda: user_id
        resp = TestClient(app).get("/api/market/leverage/backfill/progress")
        assert resp.status_code == 200
        return resp.json()

    assert _get("user-id") == {**stored, "error": ""}
    # 일반 사용자가 먼저 불러도 원본은 그대로 남아 관리자에게 보인다.
    assert _get("admin-id") == stored
