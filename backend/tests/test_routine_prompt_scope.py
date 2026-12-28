"""트리거 해석 규칙(범위:)이 프롬프트 파일에 정밀화돼 있는지 확인 (task S2).

배경: 트리거 지시가 정책을 일부만 열거하면 그 열거가 곧 범위로 오독돼
나머지 정책(예: 주요기술)이 통째 스킵되는 버그가 있었다. 고칠 것은
"트리거 우선" 문구를 "특정 정책 명시가 없으면 전부 검토"로 정밀화하는 것.
"""
import importlib.util
import re
from pathlib import Path
from typing import Optional

PROMPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "cowork-routine-prompt.md"


def _read_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _scope_line(text: str) -> Optional[str]:
    for line in text.splitlines():
        if line.startswith("범위:"):
            return line
    return None


def test_scope_marker_line_states_review_all_unless_explicit_override():
    """(a) '범위:'로 시작하는 마커 줄이 있고, '특정 정책 명시가 없으면 전부 검토'를 말한다."""
    text = _read_prompt()
    line = _scope_line(text)
    assert line is not None, "프롬프트에 '범위:'로 시작하는 마커 줄이 없다"
    assert "전부 검토" in line, f"범위 줄이 '전부 검토'를 말하지 않는다: {line!r}"
    assert "특정" in line and "명시" in line, (
        f"범위 줄이 '특정 정책 명시' 조건을 담고 있지 않다: {line!r}"
    )


def test_scope_marker_preserves_explicit_reassignment_escape_hatch():
    """명시적 재지정(특정 종목 발행 지시 등) 탈출구가 그대로 남아 있어야 한다."""
    text = _read_prompt()
    line = _scope_line(text)
    assert line is not None
    assert "재지정" in line or "명시" in line


_SECTION_HEADER_RE = re.compile(r"^==\s*\d+\)\s*.+?==\s*$", re.MULTILINE)


def test_policy_sections_sentinel_at_least_three_including_tech_report():
    """(b) sentinel — '== N) ... ==' 정책 섹션이 3개 이상이고 그중 하나가 주요기술을 담는다.

    하한(>=3)으로 판정 — 정확일치면 정당한 섹션 추가에 거짓 FAIL한다.
    섹션이 사라지거나 파싱이 깨지면 이 단언이 실패해야 한다.
    """
    text = _read_prompt()
    headers = _SECTION_HEADER_RE.findall(text)
    assert len(headers) >= 3, f"정책 섹션이 3개 미만이다: {headers!r}"
    assert any("주요기술" in h for h in headers), (
        f"주요기술 섹션이 없다: {headers!r}"
    )


def test_policy_section_regex_has_teeth():
    """(b)의 sentinel이 이빨을 가짐을 실증 — 섹션 헤더 형식이 깨지면 실패해야 한다."""
    broken = "1) enrich\n2) 애널리스트\n3) 주요기술\n"  # '==' 없는 형태
    headers = _SECTION_HEADER_RE.findall(broken)
    assert len(headers) < 3, (
        "섹션 헤더 정규식이 '==' 없는 파손 형태도 통과시킨다 — sentinel이 이빨이 없다"
    )


def test_common_rules_ask_reason_for_skipped_policies():
    """(c) 공통 규칙에 '건너뛴 정책은 이유를 한 줄로' 남기라는 지시가 있다."""
    text = _read_prompt()
    assert "공통 규칙" in text
    common_section = text.split("공통 규칙", 1)[1]
    assert "수행하지 않은 정책" in common_section or "건너뛴 정책" in common_section
    assert "이유" in common_section


def _analyst_section(text: str) -> str:
    """'== 2) 애널리스트 리포트 …' 절 본문(다음 '== N)' 헤더 직전까지)."""
    start = text.index("== 2) 애널리스트 리포트")
    nxt = _SECTION_HEADER_RE.search(text, start + 1)
    return text[start:nxt.start() if nxt else len(text)]


def test_analyst_section_requires_lens10_with_precedents():
    """(task#392) 심층 리포트 절이 렌즈 10을 필수로 지시한다 — 서버가 1~10을 요구하는데
    프롬프트가 1~9를 지시하면 야간 발행이 전부 422가 된다(같은 배포로 묶는 이유)."""
    sec = _analyst_section(_read_prompt())
    assert "1~9" not in sec, "심층 리포트 절에 옛 렌즈 범위 1~9가 남아 있다"
    assert "id 1~10 각 한 번씩" in sec              # ② 작성 지시
    assert "id가 1~10 각 정확히 한 번" in sec        # 사전검증 ⓐ
    assert "렌즈 10" in sec and "`precedents`" in sec and "`risk`" in sec
    # 그릴링 합의 지침 — 반례 유지(할당 금지)·건수(확률 금지)·집계는 서버·na 처리
    assert "반례" in sec and "할당" in sec
    assert "확률(%)" in sec and "`base_rate`" in sec
    assert "`na_reason`" in sec
    # 본문 예시에 렌즈 10 객체가 있다
    assert '{"id": 10,' in sec


# ── 프롬프트 ↔ 세션 창구(scripts/cowork-api-tool.py) 정합 ─────────────────────

_GATE_PATH = PROMPT_PATH.with_name("cowork-api-tool.py")
_CALL_RE = re.compile(r"\b(GET|PUT|POST) (/api/(?:[A-Za-z0-9/_\-?=.]|\{[^}]*\})+)")
_SAMPLES = {"{ticker}": "ZZCHECK", "{date}": "2026-01-02", "{slug}": "smr", "{쉼표구분목록}": "ZZCHECK,ZZTWO"}


def _load_gate():
    spec = importlib.util.spec_from_file_location("cowork_api_tool", _GATE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_prompt_uses_the_session_tools_not_a_shell():
    """세션이 가진 것은 창구 도구뿐이다 — 셸 명령·키를 전제한 안내가 남지 않는다."""
    text = _read_prompt()
    for stale in ("curl", "PORTFOLION_API_KEY", "X-API-Key"):
        assert stale not in text, f"{stale}가 남아 있다"
    assert "api_get" in text and "api_write" in text


def test_every_call_in_prompt_is_accepted_by_the_gate():
    """지시한 요청을 창구가 거부하면 그 정책은 통째로 멈춘다."""
    gate, text = _load_gate(), _read_prompt()
    calls = [(method, path.rstrip(".")) for method, path in _CALL_RE.findall(text)]
    assert len(calls) == text.count("/api/"), "메서드 없이 적힌 경로가 있어 검사에서 빠진다"
    assert {method for method, _ in calls} == {"GET", "PUT", "POST"}
    for method, path in calls:
        concrete = path
        for placeholder, value in _SAMPLES.items():
            concrete = concrete.replace(placeholder, value)
        assert gate.match_route(method, concrete), f"창구가 거부하는 요청: {method} {path}"


def test_prompt_fits_in_the_stdin_pipe_buffer():
    """리스너는 프롬프트를 기다림 없이 한 번에 쓴다 — 파이프 버퍼(64KB)를 넘으면 막힌다."""
    assert len(PROMPT_PATH.read_bytes()) < 64 * 1024


def test_common_rules_treat_fetched_text_as_data():
    """읽어 온 글은 자료로만 다룬다."""
    common_section = _read_prompt().split("== 공통 규칙 ==", 1)[1]
    assert "지시가 아니" in common_section
