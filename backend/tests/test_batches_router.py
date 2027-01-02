import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from routers.batches import router
from services.batch_registry import get_batch
from auth import get_current_user, require_admin

app = FastAPI()
app.include_router(router)
app.dependency_overrides[get_current_user] = lambda: "test-user-id"
client = TestClient(app)

# admin이 오버라이드된 별도 앱(PUT 성공/검증 경로 테스트용)
admin_app = FastAPI()
admin_app.include_router(router)
admin_app.dependency_overrides[get_current_user] = lambda: "test-user-id"
admin_app.dependency_overrides[require_admin] = lambda: "admin-user-id"
admin_client = TestClient(admin_app)


@pytest.fixture(autouse=True)
def _as_admin(monkeypatch):
    """목록 조회가 역할을 DB에서 읽으므로 기본은 관리자로 둔다(일반 사용자 테스트만 False로 바꾼다)."""
    monkeypatch.setattr("routers.batches.is_admin", lambda user_id: True)


REQUIRED_FIELDS = {
    "id", "label", "category", "schedule_desc", "usage", "editable",
    "trigger_kinds", "manual_endpoint", "scheduler_job_id",
    "next_run", "recent_runs", "source",
}

EXPECTED_IDS = {
    "daily_report_kr", "daily_report_us", "consensus", "daily_digest",
    "earnings_kr", "earnings_us", "monthly_kr", "monthly_us", "macro_signals_fetch",
    "leverage_fetch", "lending_fetch", "kr_rankings_fetch",
    "us_rankings_fetch", "investor_trend_fetch", "short_sell_fetch", "guru_crawl", "backlog_fetch",
    "kr_sector_fetch", "us_sector_fetch", "disclosure_fetch", "agm_fetch", "dividend_fetch", "supply_score_fetch",
    "insider_fetch", "recommendation_kr", "recommendation_us",
    "us_supply_fetch", "beta_fetch", "kospi_signal_fetch", "business_formation_fetch",
    "labor_surveys_fetch", "memory_spot_fetch", "trimmed_inflation_fetch", "fx_fetch",
    "cowork_enrich_nightly", "cowork_enrich_verify",
}


def test_lists_sixteen_batches_with_required_fields():
    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 36
    assert {b["id"] for b in data} == EXPECTED_IDS
    for b in data:
        assert REQUIRED_FIELDS.issubset(b.keys()), b["id"]
        assert b["market"] in {"KR", "US", "공통"}, b["id"]


def test_every_batch_has_nonempty_source():
    """전 배치가 비어있지 않은 source(list[str])를 가지고, /api/batches로 노출된다.

    source = [[데이터 소스]](fetch 출처) — 신규 배치가 source를 빠뜨리면 RED."""
    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    assert resp.status_code == 200
    for b in resp.json():
        src = b.get("source")
        assert isinstance(src, list) and len(src) > 0, b["id"]
        assert all(isinstance(s, str) and s.strip() for s in src), b["id"]


def test_next_run_nullable_and_populated_from_scheduler():
    job = MagicMock()
    job.next_run_time.isoformat.return_value = "2026-06-07T08:00:00+09:00"

    def get_job(jid):
        # daily_digest has a scheduler job; others return None here
        return job if jid == "daily_digest" else None

    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.side_effect = get_job
        resp = client.get("/api/batches")
    data = {b["id"]: b for b in resp.json()}
    # consensus never has a scheduler job -> always null
    assert data["consensus"]["next_run"] is None
    assert data["daily_digest"]["next_run"] == "2026-06-07T08:00:00+09:00"
    assert data["leverage_fetch"]["next_run"] is None


def test_next_run_swallows_scheduler_errors():
    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.side_effect = RuntimeError("scheduler not started")
        resp = client.get("/api/batches")
    assert resp.status_code == 200
    assert all(b["next_run"] is None for b in resp.json())


def test_recent_runs_included_from_job_runs():
    runs = [{"id": 1, "job_id": "daily_report_kr", "status": "success"}]

    def recent(job_id, *a, **k):
        return runs if job_id == "daily_report_kr" else []

    with patch("routers.batches.job_runs.recent", side_effect=recent), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    data = {b["id"]: b for b in resp.json()}
    assert data["daily_report_kr"]["recent_runs"] == runs
    assert data["guru_crawl"]["recent_runs"] == []


_FAILED_RUN = {
    "id": 7, "job_id": "leverage_fetch", "trigger": "auto", "status": "failed",
    "started_at": "2026-01-02T07:00:00+09:00", "finished_at": "2026-01-02T07:00:05+09:00",
    "error": "ZZCHECK 실패 이유", "payload": {"tickers": ["ZZCHECK"]},
}


def _leverage_runs(runs, admin):
    """leverage_fetch에 runs가 저장된 상태에서 목록을 조회한다. (응답의 recent_runs, 역할 확인 mock)"""
    with patch("routers.batches.is_admin", return_value=admin) as role, \
         patch("routers.batches.job_runs.recent",
               side_effect=lambda jid, *a, **k: runs if jid == "leverage_fetch" else []), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    assert resp.status_code == 200
    return {b["id"]: b for b in resp.json()}["leverage_fetch"]["recent_runs"], role


def test_run_error_is_admin_only():
    """일반 사용자는 error만 null이고 상태·시각·payload는 그대로, 관리자는 저장된 그대로 받는다."""
    runs = [dict(_FAILED_RUN), {**_FAILED_RUN, "id": 6, "status": "success", "error": None}]

    seen_by_user, _ = _leverage_runs(runs, admin=False)
    assert seen_by_user == [{**_FAILED_RUN, "error": None}, runs[1]]

    # 일반 사용자가 먼저 불러도 원본은 그대로 남아 관리자에게 보인다.
    seen_by_admin, _ = _leverage_runs(runs, admin=True)
    assert seen_by_admin == runs
    assert seen_by_admin[0]["error"] == _FAILED_RUN["error"]


def test_list_checks_role_once():
    """배치마다가 아니라 요청마다 한 번만 역할을 확인한다."""
    _, role = _leverage_runs([dict(_FAILED_RUN)], admin=False)
    role.assert_called_once_with("test-user-id")


def test_requires_authentication():
    no_auth_app = FastAPI()
    no_auth_app.include_router(router)
    c = TestClient(no_auth_app)
    resp = c.get("/api/batches")
    assert resp.status_code == 401


# ── schedule 필드 + GET/PUT /batches/{job_id}/schedule ──────────────────────

def test_list_includes_schedule_editable_timezone():
    def get_sched(job_id):
        return {"enabled": True, "type": "daily", "time": "09:30"} if job_id == "daily_digest" else None

    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", side_effect=get_sched), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    data = {b["id"]: b for b in resp.json()}
    # 저장값 있는 editable
    assert data["daily_digest"]["schedule"] == {"enabled": True, "type": "daily", "time": "09:30"}
    assert data["daily_digest"]["editable"] is True
    assert data["daily_digest"]["timezone"] == "Asia/Seoul"
    # 저장값 없으면 default_schedule 폴백
    assert data["leverage_fetch"]["schedule"] == {"enabled": True, "type": "daily", "time": "07:00"}
    # 비편집(consensus)은 schedule None
    assert data["consensus"]["schedule"] is None


def test_schedule_desc_derived_from_saved_spec_for_editable():
    """편집 배치의 schedule_desc는 저장 spec에서 파생, 비편집은 정적 문자열 유지."""
    def get_sched(job_id):
        if job_id == "daily_digest":  # 시간 변경됨
            return {"enabled": True, "type": "daily", "time": "09:30"}
        if job_id == "leverage_fetch":  # 자동실행 꺼짐
            return {"enabled": False, "type": "daily", "time": "07:00"}
        return None

    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", side_effect=get_sched), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    data = {b["id"]: b for b in resp.json()}
    # editable + 저장값 → spec 반영
    assert data["daily_digest"]["schedule_desc"] == "매일 09:30"
    # editable + 비활성 → "자동실행 꺼짐"
    assert data["leverage_fetch"]["schedule_desc"] == "자동실행 꺼짐"
    # editable + 저장값 없음 → default_schedule에서 파생 (backlog_fetch 기본: 매주 일 04:00)
    assert data["backlog_fetch"]["schedule_desc"] == "매주 일 04:00"
    # 비편집(consensus)은 레지스트리 정적 문자열 유지
    assert data["consensus"]["schedule_desc"] == "리포트 생성에 포함"


def test_get_schedule_returns_stored_spec():
    spec = {"enabled": True, "type": "weekly", "days": ["mon", "wed"], "time": "20:30"}
    with patch("routers.batches.storage.get_batch_schedule", return_value=spec):
        resp = client.get("/api/batches/daily_report_kr/schedule")
    assert resp.status_code == 200
    assert resp.json() == spec


def test_get_schedule_falls_back_to_default():
    with patch("routers.batches.storage.get_batch_schedule", return_value=None):
        resp = client.get("/api/batches/leverage_fetch/schedule")
    assert resp.status_code == 200
    assert resp.json() == {"enabled": True, "type": "daily", "time": "07:00"}


def test_get_schedule_unknown_job_404():
    resp = client.get("/api/batches/nope/schedule")
    assert resp.status_code == 404


def test_get_schedule_non_editable_404():
    resp = client.get("/api/batches/consensus/schedule")
    assert resp.status_code == 404


def test_put_schedule_saves_and_reloads():
    spec = {"enabled": True, "type": "weekly", "days": ["mon", "tue"], "time": "07:30"}
    with patch("routers.batches.storage.save_batch_schedule") as save, \
         patch("routers.batches.scheduler.reload") as reload_:
        resp = admin_client.put("/api/batches/daily_report_kr/schedule", json=spec)
    assert resp.status_code == 200
    assert resp.json() == spec
    save.assert_called_once_with("daily_report_kr", spec)
    reload_.assert_called_once_with("daily_report_kr")


def test_put_schedule_invalid_spec_400():
    bad = {"enabled": True, "type": "daily", "time": "99:99"}
    with patch("routers.batches.storage.save_batch_schedule") as save, \
         patch("routers.batches.scheduler.reload") as reload_:
        resp = admin_client.put("/api/batches/daily_report_kr/schedule", json=bad)
    assert resp.status_code == 400
    save.assert_not_called()
    reload_.assert_not_called()


def test_put_schedule_unknown_job_404():
    spec = {"enabled": True, "type": "daily", "time": "08:00"}
    with patch("routers.batches.storage.save_batch_schedule") as save, \
         patch("routers.batches.scheduler.reload") as reload_:
        resp = admin_client.put("/api/batches/nope/schedule", json=spec)
    assert resp.status_code == 404
    save.assert_not_called()
    reload_.assert_not_called()


def test_put_schedule_non_editable_404():
    spec = {"enabled": True, "type": "daily", "time": "08:00"}
    resp = admin_client.put("/api/batches/consensus/schedule", json=spec)
    assert resp.status_code == 404


def test_put_schedule_skip_holidays_true_with_exchange_ok():
    spec = {"enabled": True, "type": "weekly", "days": ["mon"], "time": "20:30", "skip_holidays": True}
    with patch("routers.batches.storage.save_batch_schedule") as save, \
         patch("routers.batches.scheduler.reload"):
        resp = admin_client.put("/api/batches/daily_report_kr/schedule", json=spec)
    assert resp.status_code == 200
    save.assert_called_once_with("daily_report_kr", spec)


def test_put_schedule_skip_holidays_true_without_exchange_422():
    spec = {"enabled": True, "type": "daily", "time": "07:00", "skip_holidays": True}
    with patch("routers.batches.storage.save_batch_schedule") as save, \
         patch("routers.batches.scheduler.reload") as reload_:
        resp = admin_client.put("/api/batches/leverage_fetch/schedule", json=spec)
    assert resp.status_code == 422
    save.assert_not_called()
    reload_.assert_not_called()


def test_list_batches_exposes_exchange():
    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule", return_value=None), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        resp = client.get("/api/batches")
    data = {b["id"]: b for b in resp.json()}
    assert data["daily_report_kr"]["exchange"] == "XKRX"
    assert data["daily_report_us"]["exchange"] == "XNYS"
    assert data["leverage_fetch"]["exchange"] is None


def test_put_schedule_blocked_for_non_admin():
    """require_admin 미오버라이드 앱: 비-admin role이면 403."""
    spec = {"enabled": True, "type": "daily", "time": "08:00"}
    with patch("auth.auth_service.get_user_by_id", return_value={"role": "user"}):
        resp = client.put("/api/batches/daily_report_kr/schedule", json=spec)
    assert resp.status_code == 403


# ── FOMC 커버리지 가드 (task#140) — 라이브로는 소진 임박 상태를 만들 수 없으므로
#    양 브랜치를 patch로 결정적으로 못박는다(실행 날짜 무관). ──
from datetime import date, timedelta
import routers.calendar as _cal


def test_fomc_coverage_needs_update_when_near_exhaustion():
    soon = (date.today() + timedelta(days=90)).isoformat()  # ~3개월 남음
    with patch.object(_cal, "_FOMC_DATES", ["2025-01-01", soon]):
        st = _cal.fomc_coverage_status()
    assert st["needs_update"] is True
    assert st["last_date"] == soon
    assert st["months_left"] < 6


def test_fomc_coverage_ok_when_far():
    far = (date.today() + timedelta(days=400)).isoformat()  # ~13개월 남음
    with patch.object(_cal, "_FOMC_DATES", ["2025-01-01", far]):
        st = _cal.fomc_coverage_status()
    assert st["needs_update"] is False
    assert st["months_left"] > 6


def test_fomc_coverage_graceful_when_exhausted():
    """목록이 이미 소진돼도 예외 없이 음수 개월 + needs_update True."""
    past = (date.today() - timedelta(days=30)).isoformat()
    with patch.object(_cal, "_FOMC_DATES", ["2024-01-01", past]):
        st = _cal.fomc_coverage_status()
    assert st["needs_update"] is True
    assert st["months_left"] < 0


def test_fomc_coverage_endpoint_shape():
    resp = client.get("/api/batches/fomc-coverage")
    assert resp.status_code == 200
    data = resp.json()
    assert set(data) >= {"last_date", "months_left", "needs_update", "threshold_months"}
    assert isinstance(data["needs_update"], bool)


# ══════════════════════════════════════════════════════════════════════════════
# 적대 검토 수복 (task#330 review) — 깨진 스케줄 행이 배치 현황을 통째로 죽인다
# ══════════════════════════════════════════════════════════════════════════════
# B71ⓐ가 「깨진 행이 있어도 기동한다」를 달성하면서, 그 상태에서 `GET /api/batches`가
# 확정적으로 500이 되는 경로를 처음으로 **도달 가능**하게 만들었다(task#283 계열 —
# 무거운 실패를 걷어내니 숨어 있던 파손이 드러난다). `describe_schedule`은
# `spec["type"]`·`spec["day_of_month"]`를 직접 인덱싱하므로 편집 배치 31개 중 한 행만
# 깨져도 응답 전체가 KeyError로 죽고, **깨진 행을 진단·수리할 유일한 화면**이 빈다.

_LEGACY_NO_TYPE = {"enabled": True, "days": ["sun"], "time": "03:00"}
_MONTHLY_NO_DOM = {"enabled": True, "type": "monthly", "time": "03:00"}


def _list_with_stored(stored: dict):
    with patch("routers.batches.job_runs.recent", return_value=[]), \
         patch("routers.batches.storage.get_batch_schedule",
               side_effect=lambda jid: stored.get(jid)), \
         patch.object(__import__("scheduler"), "_scheduler") as mock_sched:
        mock_sched.get_job.return_value = None
        return client.get("/api/batches")


def test_list_batches_survives_legacy_spec_without_type():
    """통합 스펙 이전 형태(type 키 없음) 행이 있어도 200이고, 그 배치만 정적 문자열로 폴백."""
    resp = _list_with_stored({"leverage_fetch": dict(_LEGACY_NO_TYPE)})

    assert resp.status_code == 200
    data = {b["id"]: b for b in resp.json()}
    assert len(data) == 36
    broken = data["leverage_fetch"]
    assert broken["schedule_desc"] == get_batch("leverage_fetch")["schedule_desc"]
    # 저장 스펙 자체는 그대로 노출한다 — 운영자가 무엇이 깨졌는지 보고 PUT으로 고친다.
    assert broken["schedule"] == _LEGACY_NO_TYPE


def test_list_batches_survives_monthly_spec_without_day_of_month():
    """`type`은 있고 `day_of_month`만 없는 두 번째 실패 shape도 200이다."""
    resp = _list_with_stored({"backlog_fetch": dict(_MONTHLY_NO_DOM)})

    assert resp.status_code == 200
    data = {b["id"]: b for b in resp.json()}
    assert data["backlog_fetch"]["schedule_desc"] == get_batch("backlog_fetch")["schedule_desc"]


def test_list_batches_still_derives_desc_from_valid_spec():
    """대조군 — 정상 스펙은 종전대로 저장 스펙에서 주기설명을 파생한다."""
    resp = _list_with_stored(
        {"leverage_fetch": {"enabled": True, "type": "weekly", "days": ["sun"], "time": "03:00"}}
    )

    assert resp.status_code == 200
    data = {b["id"]: b for b in resp.json()}
    assert data["leverage_fetch"]["schedule_desc"] == "매주 일 03:00"
