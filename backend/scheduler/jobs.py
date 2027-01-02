from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from services import storage, report_generator, consensus_pipeline as _pipeline, job_runs
from services import batch_registry

# 최신 02:00 run을 「오늘 밤 것」으로 인정하는 최대 나이. 02:00 fire와 08:00 검증의 간극이 6시간이라
# 24h면 하루를 건너뛴 경우만 걸러낸다(정상 런을 오탐하지 않는 하한).
_VERIFY_MAX_AGE_HOURS = 24


def _as_utc(dt):
    """DB timestamptz를 aware UTC로 정규화. naive면 UTC로 간주(형제 enrich_targets와 같은 규약)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

logger = logging.getLogger(__name__)


def _in_market(stock: dict, market: str) -> bool:
    """KR = market=='KR', US = 그 외 전부(기본 'US'). 비-KR을 US로 잡아 누락 방지."""
    m = stock.get("market") or "US"
    return (m == "KR") if market == "KR" else (m != "KR")


def _holiday_skip(job_id: str, run) -> bool:
    """스펙의 `skip_holidays`가 켜져 있고 세션 판정일이 휴장일이면 `run`을 skipped로 남기고 True.

    스펙 조회 실패는 판정을 생략한다(기존대로 실행) — 스케줄 저장 조회 오류로 배치 자체가
    막히면 안 된다. `exchange`가 없는(registry 미등록) job은 `session_date_for`가 None을
    주므로 판정 자체를 하지 않는다."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from services import market_session
    try:
        spec = storage.get_batch_schedule(job_id)
    except Exception as e:
        logger.warning(f"[Scheduler] {job_id} 스케줄 스펙 조회 실패, 휴장일 판정 생략: {e}")
        return False
    if not spec or not spec.get("skip_holidays"):
        return False
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    session_date = market_session.session_date_for(job_id, now)
    if session_date is None:
        return False
    exchange = market_session.exchange_for(job_id)
    if market_session.is_session_day(exchange, session_date):
        return False
    run.set_status("skipped", f"휴장일({exchange} {session_date}) — 건너뜀")
    logger.info(f"[Scheduler] {job_id} 휴장일({exchange} {session_date}) — 건너뜀")
    return True


def _generate_all(market: str, job_id: str):
    from services.db import query
    with job_runs.record(job_id, "auto") as run:
        if _holiday_skip(job_id, run):
            return
        user_ids = list({r["user_id"] for r in query("SELECT DISTINCT user_id FROM user_stocks")})
        all_stocks: dict = {}
        for user_id in user_ids:
            stocks = storage.get_all_stocks(user_id)
            for stock in stocks:
                if not _in_market(stock, market):
                    continue
                try:
                    report_generator.generate_report_with_retry(stock)
                    logger.info(f"[Scheduler] Report generated for {stock['ticker']}")
                except Exception as e:
                    logger.warning(f"[Scheduler] Failed for {stock['ticker']}: {e}")
                all_stocks[stock["ticker"]] = stock
        try:
            _pipeline.run_daily(list(all_stocks.values()))
            logger.info(f"[Scheduler] Pipeline run_daily completed for {len(all_stocks)} stocks")
        except Exception as e:
            logger.warning(f"[Scheduler] Pipeline run_daily failed: {e}")
    # 배치 완료 → 루틴 fire (best-effort, ADR-0028) — job_runs 컨텍스트 밖(배치 성패와 무관)
    from services import cowork_trigger
    cowork_trigger.fire(cowork_trigger.daily_text(market))


def _generate_kr():
    _generate_all("KR", "daily_report_kr")


def _generate_us():
    _generate_all("US", "daily_report_us")


def _run_guru_crawl():
    from services.guru_scraper import scrape_all_managers
    from services.utils import now_kst
    # 수동 경로(routers/guru._run_crawl)와 **같은 분기**다 — 한쪽만 고치면 다른 쪽이 그대로
    # 남는 게 B29의 본질이었다. 분류를 바꿀 땐 두 곳을 함께 볼 것.
    with job_runs.record("guru_crawl", "auto") as run:
        try:
            managers, roster = scrape_all_managers()
            stats = storage.save_guru_managers({
                # 컨테이너 UTC라 bare `datetime.now()`는 화면에 9시간 뒤처진 시각을 남긴다
                # (수동 레인 `routers/guru.py`와 쌍 — 한쪽만 고치면 레인마다 값이 엇갈린다).
                "last_updated": now_kst().isoformat(timespec="seconds"),
                "managers": managers,
                "roster": roster,
            })
            if not stats["saved"]:
                run.set_status("skipped")
                logger.warning("[Scheduler] Guru 빈 결과 — 저장 생략, 직전값 유지")
            else:
                if stats["held"]:
                    run.set_status("partial")
                    logger.warning(
                        f"[Scheduler] Guru 명부 축소 — 드롭 {stats['held']}건 보류, 명부 확인 필요"
                    )
                if stats["stale"]:
                    # 부분 실패는 이 크롤의 기대되는 모드다. "completed"로 뭉뚱그리면 로그만 보는
                    # 운영자가 절반 소실을 알 수 없다(BH7-H1).
                    run.set_status("partial")
                    logger.warning(
                        f"[Scheduler] Guru 부분 크롤 — 갱신 {stats['fresh']} · 직전값 유지 {stats['stale']}"
                    )
                if stats["dropped"]:
                    # 정상 은퇴 반영이라 초록을 유지한다 — 숫자만 보이게 한다(B29).
                    logger.info(f"[Scheduler] Guru 매니저 은퇴 반영 — {stats['dropped']}명 제거")
                if not (stats["held"] or stats["stale"]):
                    logger.info(f"[Scheduler] Guru crawl completed ({stats['fresh']}명)")
        except Exception as e:
            # 예외를 삼켜 정상 종료하므로 job_runs가 스스로는 failed를 알 수 없다(B31).
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Guru crawl failed: {e}")


def _run_nightly_enrich():
    """야간 사업분석(enrich) 갱신 — 갱신 대상 집합만 실어 루틴을 청크 스폰 모드로 깨운다.

    대상 = `enrich_targets.compute_enrich_target_set()`(보유 ∪ 30일 열람, ADR 260916-132605).
    2026-09-16 전에는 추적 종목 전체였다(ADR 260913-013425) — 청크·순차 스폰 설계는 그대로다.
    백엔드는 LLM을 호출하지 않는다(ADR-0028) — 여기서 하는 일은 대상 종목 목록을 실어
    fire 하나를 쏘는 것뿐이고, 청크 분할·순차 세션 스폰은 리스너의 몫이다.
    `job_runs.record`는 예외 전파를 전제하므로 fire의 False 반환은 set_status로 명시한다.
    대상 수·목록을 INFO 로그에 남긴다 — 배치현황이 못 보는 「무엇을 쐈나」의 유일한 관측선이다.

    ⚠️ **이 잡이 종료 시점에 쓰는 `success`는 「fire가 접수됐다」는 뜻이지 「대상 종목이
    갱신됐다」는 뜻이 아니다.** 실제 청크 처리는 이 함수가 끝난 뒤 **다른 프로세스**(리스너)에서
    수 시간에 걸쳐 일어나고, 그 완료를 실시간으로 보고하는 통로는 지금도 없다. 여기서
    set_status로 막을 수 있는 것은 **fire 전송 실패뿐**이다.

    다만 그 간극은 사후에 메워진다 — 08:00 `cowork_enrich_verify`가 아래에서 남기는 payload를
    근거로 `enriched_at`을 대조해 **이 run 행의 status를 실제 갱신 여부로 다시 쓴다**
    (task#357). 즉 이 행의 *최종* 상태는 대조를 거친 값이며, 그것이 배치현황 카드가 보는 값이다.
    원인 추적은 여전히 `~/runtime/portfolion/routine-runs/`의 run 로그다.
    """
    from services import cowork_trigger, enrich_targets
    with job_runs.record("cowork_enrich_nightly", "auto") as run:
        if not cowork_trigger.configured():
            run.set_status("skipped", "COWORK_ROUTINE_FIRE_* 미설정(휴면)")
            logger.warning("[Scheduler] Nightly enrich skipped: fire 미설정")
            return
        tickers = enrich_targets.compute_enrich_target_set()
        if not tickers:
            run.set_status("skipped", "대상 종목 0")
            logger.warning("[Scheduler] Nightly enrich skipped: 대상 종목 0")
            return
        ok = cowork_trigger.fire(
            cowork_trigger.nightly_text(),
            tickers=tickers, model="opus", chunk=5,
        )
        if not ok:
            run.set_status("failed", "fire 실패")
            logger.warning("[Scheduler] Nightly enrich fire 실패")
        else:
            # 검증 잡(_verify_nightly_enrich)이 다음날 대조할 유일한 근거 — 쏜 목록을 남긴다.
            run.set_payload({"tickers": tickers, "chunk": 5, "model": "opus"})
            logger.info(f"[Scheduler] Nightly enrich fired ({len(tickers)}종목): {', '.join(tickers)}")


def _verify_nightly_enrich():
    """02:00 fire의 갱신 대조 — 「접수됨」과 「갱신됨」의 간극을 다음날 아침 판정한다(ADR 260916-132605).

    `_run_nightly_enrich`가 남긴 payload(쏜 ticker 목록)를 그 run의 `started_at`을
    window_start로 삼아 `tickers.enriched_at`과 대조한다(`enrich_verify.judge`). payload가
    없으면(기록 이전 run·fire 실패·대상 0 skip) 대조할 것이 없어 skipped다. 판정 결과는
    ⓐ 02:00 run 행의 status/error를 직접 UPDATE하고(거짓 초록을 그 자리에서 고친다)
    ⓑ 이 잡 자신의 run에도 같은 상태를 남긴다(배치현황 응답의 recent_runs[].error — 내용은 관리자만 받는다).

    ⚠️ 알려진 한계 — 08:00은 「아직 처리 중」을 구별하지 못한다. 대상이 늘거나 청크가 느려
    02:00~08:00(5시간 반)을 넘기면 아직 처리 중인 티커가 미갱신으로 판정되고, 대조는 하루 1회라
    나중에 완료돼도 그 행은 그대로 남는다. 검증 시각은 2026-09-17 실측(4청크 24분)을 근거로
    고른 값이라(계획 결정 #6) 여유가 크지만, 소요가 늘면 판정이 아니라 **시각**을 옮겨야 한다.
    """
    from services.db import query, execute
    from services import enrich_verify
    with job_runs.record("cowork_enrich_verify", "auto") as run:
        # job_runs.recent()는 DB 예외를 삼키고 []를 준다 — 그것을 쓰면 「조회 실패」가
        # 「02:00 run 없음」(정상 skip)으로 붕괴해, 이 태스크가 없애려는 침묵이 여기서 재생산된다.
        # 그래서 직접 조회해 실패를 failed로 구별한다.
        try:
            rows = query(
                "SELECT id, started_at, payload FROM job_runs "
                "WHERE job_id = 'cowork_enrich_nightly' ORDER BY started_at DESC LIMIT 1",
            )
        except Exception as e:
            run.set_status("failed", f"02:00 run 조회 실패: {e}")
            logger.warning(f"[Scheduler] Nightly enrich verify: 02:00 run 조회 실패: {e}")
            return
        if not rows:
            run.set_status("skipped", "02:00 run 없음")
            logger.info("[Scheduler] Nightly enrich verify skipped: 02:00 run 없음")
            return
        nightly = rows[0]
        # 최신 행이 「오늘 밤」인지 확인한다. 야간 잡이 아예 안 돈 날(백엔드 다운 등) 최신 행은
        # 며칠 전 것이고, 그것을 대조하면 이미 갱신된 티커들 덕에 success가 재기록돼
        # 「오늘 밤 안 돌았다」는 사실이 사라진다 — 고치려던 거짓 초록 그대로다.
        started_at = _as_utc(nightly.get("started_at"))
        if started_at is None or datetime.now(timezone.utc) - started_at > timedelta(hours=_VERIFY_MAX_AGE_HOURS):
            run.set_status("failed", "오늘 02:00 run 없음 — 야간 갱신이 실행되지 않았다")
            logger.warning("[Scheduler] Nightly enrich verify: 최신 02:00 run이 오늘 것이 아니다")
            return
        payload = nightly.get("payload") or {}
        tickers = payload.get("tickers")
        if not tickers:
            run.set_status("skipped", "payload 없음 — 대조 대상 없음")
            logger.info("[Scheduler] Nightly enrich verify skipped: payload 없음")
            return
        window_start = started_at
        try:
            enriched_rows = query(
                "SELECT ticker, enriched_at FROM tickers WHERE ticker = ANY(%s)",
                (tickers,),
            )
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Nightly enrich verify: enriched_at 조회 실패: {e}")
            return
        # judge는 tz 정합을 호출측 책임으로 둔다 — 형제(enrich_targets·auth_service·stocks)와
        # 같은 형태로 여기서 맞춘다. 안 맞추면 naive가 섞이는 순간 전원이 미갱신으로 오판된다.
        enriched = {r["ticker"]: _as_utc(r.get("enriched_at")) for r in enriched_rows}
        status, missing = enrich_verify.judge(tickers, enriched, window_start)
        error = f"미갱신 {len(missing)}종목: {', '.join(missing)}" if missing else None
        try:
            execute(
                "UPDATE job_runs SET status = %s, error = %s WHERE id = %s",
                (status, error, nightly["id"]),
            )
        except Exception as e:
            # 02:00 행 UPDATE가 실패해도 이 잡 자신의 판정 기록은 그대로 남긴다(관측 전용 계측).
            logger.warning(f"[Scheduler] Nightly enrich verify: 02:00 run(id={nightly['id']}) UPDATE 실패: {e}")
        run.set_status(status, error)
        logger.info(
            f"[Scheduler] Nightly enrich verify: {status} "
            f"({len(tickers) - len(missing)}/{len(tickers)}종목 갱신)"
        )


def _refresh_monthly_us():
    from services.market_indicators import _fetch_and_save_econ_indicators
    with job_runs.record("monthly_us", "auto") as run:
        try:
            # `or {}` — 이 잡을 스텁하는 기존 테스트가 None을 반환한다(반환 검사 도입 전 형태).
            data = _fetch_and_save_econ_indicators() or {}
            if "error" in data:
                run.set_status("skipped", data["error"])
                logger.warning(f"[Scheduler] Econ indicators skipped: {data['error']}")
            elif data.get("_status"):
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] Econ indicators {data['_status']} — 직전값 유지")
            else:
                logger.info("[Scheduler] Econ indicators refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Econ indicators refresh failed: {e}")


def _refresh_fx():
    from services.market_indicators import fx
    with job_runs.record("fx_fetch", "auto") as run:
        try:
            data = fx._fetch_and_save_fx() or {}
            if data.get("_status"):
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] FX {data['_status']} — 직전 저장값 유지")
            else:
                logger.info("[Scheduler] FX refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] FX refresh failed: {e}")


def _refresh_macro_signals():
    from services.market_indicators import _fetch_and_save_macro_signals
    with job_runs.record("macro_signals_fetch", "auto") as run:
        try:
            # `or {}` — 이 잡을 스텁하는 기존 테스트가 None을 반환한다(반환 검사 도입 전 형태).
            data = _fetch_and_save_macro_signals() or {}
            if "error" in data:
                run.set_status("skipped", data["error"])
                logger.warning(f"[Scheduler] Macro signals skipped: {data['error']}")
            elif data.get("_status"):
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] Macro signals {data['_status']} — 직전값 유지")
            else:
                logger.info("[Scheduler] Macro signals refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Macro signals refresh failed: {e}")


def _refresh_business_formation():
    from services.market_indicators import _fetch_and_save_business_formation
    with job_runs.record("business_formation_fetch", "auto") as run:
        try:
            data = _fetch_and_save_business_formation()
            if "error" in data:
                run.set_status("skipped", data["error"])
                logger.warning(f"[Scheduler] Business formation skipped: {data['error']}")
            elif data.get("_status"):
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] Business formation {data['_status']}")
            else:
                logger.info("[Scheduler] Business formation refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Business formation refresh failed: {e}")


def _refresh_labor_surveys():
    from services.market_indicators import _fetch_and_save_labor_surveys
    with job_runs.record("labor_surveys_fetch", "auto") as run:
        try:
            data = _fetch_and_save_labor_surveys()
            if "error" in data:
                run.set_status("skipped", data["error"])
                logger.warning(f"[Scheduler] Labor surveys skipped: {data['error']}")
            elif data.get("_status"):
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] Labor surveys {data['_status']}")
            else:
                logger.info("[Scheduler] Labor surveys refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Labor surveys refresh failed: {e}")


def _refresh_memory_spot():
    from services.market_indicators import semiconductor
    with job_runs.record("memory_spot_fetch", "auto") as run:
        try:
            data = semiconductor.fetch_and_save_memory_spot()
            if data.get("_status") and data["_status"] != "success":
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] Memory spot {data['_status']}")
            else:
                logger.info("[Scheduler] Memory spot refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Memory spot refresh failed: {e}")


def _refresh_trimmed_inflation():
    from services.market_indicators import _fetch_and_save_trimmed_inflation
    with job_runs.record("trimmed_inflation_fetch", "auto") as run:
        try:
            data = _fetch_and_save_trimmed_inflation()
            if "error" in data:
                run.set_status("skipped", data["error"])
                logger.warning(f"[Scheduler] Trimmed inflation skipped: {data['error']}")
            elif data.get("_status"):
                run.set_status(data["_status"])
                logger.warning(f"[Scheduler] Trimmed inflation {data['_status']}")
            else:
                logger.info("[Scheduler] Trimmed inflation refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] Trimmed inflation refresh failed: {e}")


def _refresh_kospi_signal():
    """누적 series 저장 경로 — `_mc_load_strict`가 조회 실패를 전파해 이력을 보존한다.
    그 예외를 삼키면 「보존이 발동했다」가 무음이 되므로 failed로 기록한다."""
    from services.market_indicators import kospi_signal
    with job_runs.record("kospi_signal_fetch", "auto") as run:
        try:
            kospi_signal.refresh_kospi_signal()
            logger.info("[Scheduler] KOSPI signal refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] KOSPI signal refresh failed: {e}")


def _refresh_monthly_kr():
    from services.market_indicators import _fetch_and_save_kr_exports
    with job_runs.record("monthly_kr", "auto"):
        try:
            _fetch_and_save_kr_exports()
            logger.info("[Scheduler] KR exports refreshed")
        except Exception as e:
            logger.warning(f"[Scheduler] KR exports refresh failed: {e}")


def _refresh_earnings_us():
    # ⚠️ 예외만 기록한다 — 본문의 **저장 생략 4경로**(M7 불완전·rest 유니버스 공백·rest 커버리지
    # 미달·마감분기 없음)는 직전 저장값을 그대로 반환하므로 반환값으로 구별할 수 없다. 그 절반은
    # 선재 부채로 남는다(`services/job_runs.py` docstring의 예외 목록 참조).
    from services.market_indicators import _fetch_and_save_m7_earnings
    with job_runs.record("earnings_us", "auto") as run:
        try:
            _fetch_and_save_m7_earnings()
            logger.info("[Scheduler] M7 earnings refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] M7 earnings refresh failed: {e}")


def _refresh_earnings_kr():
    # `_refresh_earnings_us`와 동일 — 예외는 기록하고, 저장 생략 4경로는 선재 부채다.
    from services.market_indicators import _fetch_and_save_kr_top2_earnings
    with job_runs.record("earnings_kr", "auto") as run:
        try:
            _fetch_and_save_kr_top2_earnings()
            logger.info("[Scheduler] KR Top2 earnings refreshed")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] KR Top2 earnings refresh failed: {e}")


def _run_digest():
    from services import digest_service
    from services.db import query
    with job_runs.record("daily_digest", "auto"):
        try:
            user_ids = list({r["user_id"] for r in query("SELECT DISTINCT user_id FROM user_stocks WHERE type = 'holding'")})
        except Exception as e:
            logger.warning(f"[Scheduler] Digest: failed to fetch user list: {e}")
            return
        for user_id in user_ids:
            try:
                d = digest_service.generate(user_id)
                digest_service.send_telegram(d)
                logger.info(f"[Scheduler] Daily digest generated for {user_id}")
            except Exception as e:
                logger.warning(f"[Scheduler] Daily digest failed for {user_id}: {e}")


def _fetch_leverage():
    from services.leverage_service import fetch_and_store
    with job_runs.record("leverage_fetch", "auto"):
        try:
            fetch_and_store()
            logger.info("[Scheduler] Leverage indicators fetched")
        except Exception as e:
            logger.warning(f"[Scheduler] Leverage fetch failed: {e}")


def _fetch_lending():
    from services.lending_service import fetch_and_store
    with job_runs.record("lending_fetch", "auto"):
        try:
            n = fetch_and_store()
            logger.info(f"[Scheduler] Lending balance fetched: {n} rows")
        except Exception as e:
            logger.warning(f"[Scheduler] Lending fetch failed: {e}")


def _fetch_backlog():
    from services.backlog import fetch_all_backlog
    with job_runs.record("backlog_fetch", "auto"):
        try:
            r = fetch_all_backlog()
            logger.info(f"[Scheduler] Backlog fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] Backlog fetch failed: {e}")


def _fetch_disclosures():
    from services.disclosures import fetch_all_disclosures
    with job_runs.record("disclosure_fetch", "auto"):
        try:
            r = fetch_all_disclosures()
            logger.info(f"[Scheduler] Disclosures fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] Disclosure fetch failed: {e}")


def _fetch_agm():
    from services.agm import fetch_agm_meeting_dates
    with job_runs.record("agm_fetch", "auto"):
        try:
            r = fetch_agm_meeting_dates()
            logger.info(f"[Scheduler] AGM meeting dates fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] AGM fetch failed: {e}")


def _fetch_insider():
    from services.insider_trades import fetch_all_insider_trades
    with job_runs.record("insider_fetch", "auto"):
        try:
            r = fetch_all_insider_trades()
            logger.info(f"[Scheduler] Insider trades fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] Insider fetch failed: {e}")


def _fetch_dividends():
    from services.dividends import fetch_all_dividends
    with job_runs.record("dividend_fetch", "auto"):
        try:
            r = fetch_all_dividends()
            logger.info(f"[Scheduler] Dividends fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] Dividend fetch failed: {e}")


def _fetch_betas():
    from services.beta import fetch_all_betas
    with job_runs.record("beta_fetch", "auto"):
        try:
            r = fetch_all_betas()
            logger.info(f"[Scheduler] Betas fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] Beta fetch failed: {e}")


def _fetch_kr_rankings():
    """랭킹 스냅샷 전량 교체. fetch 가드가 **예외로** DELETE를 막으므로 그 예외를 삼키면
    「replace를 통째로 건너뜀」이 배치현황에서 초록이 된다 — skipped로 기록한다.
    (랭킹 크론은 잦아서 장애가 계속되면 `market_rankings`가 무기한 stale해지는데, 나이 신호는
    `GET /api/rankings`의 `base_ts`뿐이고 현황 대시보드엔 없다.)"""
    from services import ranking_service
    with job_runs.record("kr_rankings_fetch", "auto") as run:
        try:
            ranking_service.replace_market_rankings("KR", ranking_service.get_kr_rankings())
            logger.info("[Scheduler] KR rankings refreshed")
        except Exception as e:
            run.set_status("skipped", str(e))
            logger.warning(f"[Scheduler] KR rankings refresh failed: {e}")


def _fetch_us_rankings():
    """`_fetch_kr_rankings`와 동일 — fetch 가드의 예외를 skipped로 기록한다."""
    from services import ranking_service
    with job_runs.record("us_rankings_fetch", "auto") as run:
        try:
            ranking_service.replace_market_rankings("US", ranking_service.get_us_rankings())
            logger.info("[Scheduler] US rankings refreshed")
        except Exception as e:
            run.set_status("skipped", str(e))
            logger.warning(f"[Scheduler] US rankings refresh failed: {e}")


def _fetch_investor_trend():
    with job_runs.record("investor_trend_fetch", "auto"):
        _investor_trend_work()


def _investor_trend_work():
    """KR 랭킹 종목 일일 수급 배치: 전진 적립 + 종목당 1청크 후진 백필.

    전진: 최신 /trend → upsert (빈 테이블이면 ~10일 시드).
    후진: oldest_date가 ~1년(약 365일) 이내면 그 날짜 이전 10일을 1청크 fetch.
    종목당 ~2 호출/회, ThreadPoolExecutor 병렬(정중한 동시성)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from datetime import timedelta
    from services import investor_service as svc
    from services.db import query as db_query
    from services.utils import today_kst

    try:
        # 랭킹 KR ∪ 보유/관심 KR (랭킹 밖 보유/관심 종목도 커버)
        tickers = [r["ticker"] for r in db_query(
            "SELECT DISTINCT ticker FROM market_rankings WHERE market = 'KR' "
            "UNION "
            "SELECT DISTINCT t.ticker FROM tickers t "
            "JOIN user_stocks us ON us.ticker = t.ticker WHERE t.market = 'KR'")]
    except Exception as e:
        logger.warning(f"[Scheduler] Investor trend: failed to fetch KR universe: {e}")
        return

    backfill_floor = today_kst() - timedelta(days=365)

    def _fetch_one(ticker):
        # 전진
        try:
            svc.upsert_trend(ticker, svc.fetch_trend(ticker))
        except Exception as e:
            logger.warning(f"[Scheduler] Investor trend forward failed for {ticker}: {e}")
        # 후진 (1청크) — oldest가 1년 캡 이내일 때만
        try:
            oldest = svc.oldest_date(ticker)
            if oldest is not None and oldest > backfill_floor:
                older = svc.fetch_trend(ticker, bizdate=oldest.strftime("%Y%m%d"))
                if older:
                    svc.upsert_trend(ticker, older)
        except Exception as e:
            logger.warning(f"[Scheduler] Investor trend backfill failed for {ticker}: {e}")

    if not tickers:
        logger.warning("[Scheduler] Investor trend: no KR tickers")
        return
    # max_workers ≤ 8: 워커가 DB 풀(maxconn=10)에서 커넥션을 점유하므로 풀 초과(PoolError) 방지
    with ThreadPoolExecutor(max_workers=max(1, min(len(tickers), 8))) as executor:
        futures = [executor.submit(_fetch_one, t) for t in tickers]
        for future in as_completed(futures):
            future.result()
    logger.info(f"[Scheduler] Investor trend fetched for {len(tickers)} KR tickers")


def _fetch_short_sell():
    with job_runs.record("short_sell_fetch", "auto"):
        _short_sell_work()


def _fetch_supply_score():
    with job_runs.record("supply_score_fetch", "auto"):
        _supply_score_work()


def _supply_score_work():
    """보유/관심 KR 종목 수급 종합 스코어 산출 배치(.forge/adr/0014).

    저장된 공매도(market_short_sell)+외인/기관(market_investor_trend) 시계열에서
    파생 산출 — 요청·기동 경로 라이브 외부 호출 0(short_sell_fetch 18:30·
    investor_trend_fetch 18:00 이후 19:00 실행). 산출 불가(None)면 save 생략+로깅
    (silent except 금지, 직전 양호값 유지)."""
    from services import short_sell_service, investor_service, supply_score
    from services.db import query as db_query

    try:
        tickers = [r["ticker"] for r in db_query(
            "SELECT DISTINCT t.ticker FROM tickers t "
            "JOIN user_stocks us ON us.ticker = t.ticker WHERE t.market = 'KR'")]
    except Exception as e:
        logger.warning(f"[Scheduler] Supply score: failed to fetch KR universe: {e}")
        return

    if not tickers:
        logger.warning("[Scheduler] Supply score: no KR tickers")
        return

    saved = 0
    for ticker in tickers:
        try:
            short_series = short_sell_service.read_series(ticker)
            investor_series = investor_service.read_series(ticker)
            result = supply_score.compute_band(short_series, investor_series)
            if result is None:
                # 양쪽 시계열 모두 결측 — 직전 양호값 유지(빈/None 박제 금지)
                logger.warning(f"[Scheduler] Supply score: no data for {ticker}, skipping save")
                continue
            supply_score.upsert_score(
                ticker, result["band"], result["flags"], result["as_of"])
            saved += 1
        except Exception as e:
            logger.warning(f"[Scheduler] Supply score failed for {ticker}: {e}")
    logger.info(f"[Scheduler] Supply score computed for {saved}/{len(tickers)} KR tickers")


def _fetch_recommendation_kr():
    with job_runs.record("recommendation_kr", "auto") as run:
        _recommendation_work("KR", run)


def _fetch_recommendation_us():
    with job_runs.record("recommendation_us", "auto") as run:
        _recommendation_work("US", run)


def _recommendation_work(market: str, run=None):
    """발굴 유니버스 추천 점수 사전계산 배치(.forge/adr/0015).

    2단 깔때기로 점수를 계산해 stock_recommendations에 통째 교체 저장 —
    요청·기동 경로 라이브 호출 0(이 함수만 외부 fetch). 산출 불가(전부 None)면
    save 생략+로깅(silent except 금지, all-None 박제 금지).

    `run`(job_runs 핸들)을 받으면 배치 결과를 실행이력에 반영한다 — 이 함수는 예외를 삼키고
    정상 종료하므로 **배선하지 않으면 partial·skipped·실패가 전부 success로 기록**되고,
    커버리지 가드가 전량 교체를 생략해도 배치 현황이 계속 초록이다(가드가 데이터는 지켜도
    발동 사실이 무음이 된다). auto·manual 두 레인이 모두 이 함수를 지나므로 매핑을 여기 한 곳에
    둔다. 반환은 stats(실패 시 None)."""
    from services import recommendation
    try:
        stats = recommendation.run_recommendation_batch(market)
        logger.info(f"[Scheduler] Recommendation {market} computed: {stats}")
        status = (stats or {}).get("status")
        if run is not None and status and status != "success":
            run.set_status(status)
        return stats
    except Exception as e:
        logger.warning(f"[Scheduler] Recommendation {market} failed: {e}")
        if run is not None:
            run.set_status("failed", str(e))
        return None


def _fetch_us_supply():
    from services.us_supply import fetch_all_us_supply
    with job_runs.record("us_supply_fetch", "auto"):
        try:
            r = fetch_all_us_supply()
            logger.info(f"[Scheduler] US supply fetched: {r}")
        except Exception as e:
            logger.warning(f"[Scheduler] US supply fetch failed: {e}")


def _fetch_kr_sector():
    from services import kr_sector_service
    with job_runs.record("kr_sector_fetch", "auto"):
        try:
            sectors = kr_sector_service.refresh()
            logger.info(f"[Scheduler] KR sector momentum refreshed: {len(sectors)} sectors")
        except Exception as e:
            logger.warning(f"[Scheduler] KR sector momentum refresh failed: {e}")


def _short_sell_work():
    """보유/관심 KR 종목 일일 공매도 추이 배치(키움 ka10014). 종목당 1콜로 252일 멱등 적립.

    ka10014가 날짜범위로 전 구간을 한 번에 주므로 후진 백필 불필요(전진 upsert만)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from services import short_sell_service as svc
    from services.db import query as db_query

    try:
        tickers = [r["ticker"] for r in db_query(
            "SELECT DISTINCT t.ticker FROM tickers t "
            "JOIN user_stocks us ON us.ticker = t.ticker WHERE t.market = 'KR'")]
    except Exception as e:
        logger.warning(f"[Scheduler] Short-sell: failed to fetch KR universe: {e}")
        return

    if not tickers:
        logger.warning("[Scheduler] Short-sell: no KR tickers")
        return

    def _fetch_one(ticker):
        try:
            svc.upsert_trend(ticker, svc.fetch_trend(ticker))
        except Exception as e:
            logger.warning(f"[Scheduler] Short-sell failed for {ticker}: {e}")

    # max_workers ≤ 8: DB 풀(maxconn=10) 초과(PoolError) 방지 (investor_trend와 동일 가드)
    with ThreadPoolExecutor(max_workers=max(1, min(len(tickers), 8))) as executor:
        futures = [executor.submit(_fetch_one, t) for t in tickers]
        for future in as_completed(futures):
            future.result()
    logger.info(f"[Scheduler] Short-sell fetched for {len(tickers)} KR tickers")


def _seed_rankings_if_empty():
    """기동 시 market_rankings가 비어 있으면(예: 장외 시간 배포) 즉시 1회 적재.
    장중 cron이 돌기 전까지 랭킹 탭이 빈 상태로 남는 것을 방지(_check_missed_report와 동일 취지)."""
    from services.db import query as db_query
    try:
        rows = db_query("SELECT 1 FROM market_rankings LIMIT 1")
    except Exception as e:
        logger.warning(f"[Scheduler] Rankings seed check failed: {e}")
        return
    if rows:
        return
    logger.info("[Scheduler] market_rankings empty, seeding now...")
    _fetch_kr_rankings()
    _fetch_us_rankings()


def _fetch_us_sector():
    """전 ETF all-None이면 `refresh()`가 저장을 생략하고 그 결과를 그대로 돌려준다 — 반환값을
    보지 않으면 그 스킵이 success로 기록된다. 직전값 조회 실패(백필 불가)는 예외로 전파된다."""
    from services import us_sector_service
    with job_runs.record("us_sector_fetch", "auto") as run:
        try:
            sectors = us_sector_service.refresh()
            if us_sector_service.save_was_skipped(sectors):
                run.set_status("skipped", "all-None momentum")
                logger.warning("[Scheduler] US sector momentum all-None — 저장 생략, 직전값 유지")
            else:
                logger.info(f"[Scheduler] US sector momentum refreshed: {len(sectors)} sectors")
        except Exception as e:
            run.set_status("failed", str(e))
            logger.warning(f"[Scheduler] US sector momentum refresh failed: {e}")


def _seed_us_sector_if_empty():
    """기동 시 us_sector_momentum 캐시가 비어 있으면 즉시 1회 적재."""
    from services import us_sector_service
    try:
        if us_sector_service.load_momentum():
            return
        logger.info("[Scheduler] us_sector_momentum empty, seeding now...")
        us_sector_service.refresh()
    except Exception as e:
        logger.warning(f"[Scheduler] US sector seed failed: {e}")


def _seed_kr_sector_if_empty():
    """기동 시 kr_sector_momentum 캐시가 비어 있으면(신규 배포·16:00 cron 전) 즉시 1회 적재.
    분석탭 섹터 모멘텀 KR 토글이 첫 배치 전까지 빈 표로 남는 것을 방지(_seed_rankings_if_empty와 동일 취지)."""
    from services import kr_sector_service
    try:
        if kr_sector_service.load_momentum():
            return
        logger.info("[Scheduler] kr_sector_momentum empty, seeding now...")
        kr_sector_service.refresh()
    except Exception as e:
        logger.warning(f"[Scheduler] KR sector seed failed: {e}")


_JOB_FUNCS = {
    "daily_report_kr": _generate_kr,
    "daily_report_us": _generate_us,
    "guru_crawl": _run_guru_crawl,
    "cowork_enrich_nightly": _run_nightly_enrich,
    "cowork_enrich_verify": _verify_nightly_enrich,
    "daily_digest": _run_digest,
    "earnings_kr": _refresh_earnings_kr,
    "earnings_us": _refresh_earnings_us,
    "monthly_kr": _refresh_monthly_kr,
    "monthly_us": _refresh_monthly_us,
    "fx_fetch": _refresh_fx,
    "macro_signals_fetch": _refresh_macro_signals,
    "business_formation_fetch": _refresh_business_formation,
    "labor_surveys_fetch": _refresh_labor_surveys,
    "memory_spot_fetch": _refresh_memory_spot,
    "trimmed_inflation_fetch": _refresh_trimmed_inflation,
    "kospi_signal_fetch": _refresh_kospi_signal,
    "leverage_fetch": _fetch_leverage,
    "lending_fetch": _fetch_lending,
    "kr_rankings_fetch": _fetch_kr_rankings,
    "us_rankings_fetch": _fetch_us_rankings,
    "investor_trend_fetch": _fetch_investor_trend,
    "short_sell_fetch": _fetch_short_sell,
    "supply_score_fetch": _fetch_supply_score,
    "backlog_fetch": _fetch_backlog,
    "kr_sector_fetch": _fetch_kr_sector,
    "disclosure_fetch": _fetch_disclosures,
    "agm_fetch": _fetch_agm,
    "dividend_fetch": _fetch_dividends,
    "beta_fetch": _fetch_betas,
    "insider_fetch": _fetch_insider,
    "recommendation_kr": _fetch_recommendation_kr,
    "recommendation_us": _fetch_recommendation_us,
    "us_supply_fetch": _fetch_us_supply,
    "us_sector_fetch": _fetch_us_sector,
}
