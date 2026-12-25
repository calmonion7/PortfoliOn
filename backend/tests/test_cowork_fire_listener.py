"""fire 리스너의 run 격리·키 은닉 회귀 가드 (task#254 — 버그리포트 5차 M2·L2).

리스너는 launchd로 뜬 장수 단일 프로세스라 PID가 모든 fire에서 동일하다 → PID 접미사로는
같은 초 2회 fire의 workdir 충돌을 막을 수 없다. 여기서 잠그는 건 그 원자성과 키 은닉이다.

실 키·홈 디렉터리는 건드리지 않는다(`_env_value`·`RUN_DIR`·`Popen` 전부 monkeypatch).
"""
import importlib.util
import json
import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

_REAL_POPEN = subprocess.Popen  # fixture가 갈아끼우기 전 원본 — 사전 점검 테스트가 되돌린다

REPO = Path(__file__).resolve().parent.parent.parent
LISTENER = REPO / "scripts" / "cowork-fire-listener.py"
FAKE_KEY = "sk-cowork-FAKE-KEY-FOR-TEST"

pytestmark = pytest.mark.skipif(not LISTENER.exists(), reason="리스너 스크립트 부재")


def _load():
    # 하이픈 파일명은 import 문으로 못 불러온다.
    spec = importlib.util.spec_from_file_location("cowork_fire_listener", LISTENER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeStdin:
    def __init__(self):
        self.written = b""
        self.closed = False

    def write(self, b):
        self.written += b

    def close(self):
        self.closed = True


class _FakeProc:
    rc = 0          # 클래스 속성 — 테스트가 갈아끼워 종료 코드를 흉내낸다
    hang = False    # True면 wait가 TimeoutExpired를 던진다
    pid = 4242
    wait_hook = None  # wait 시점의 상태를 엿보는 테스트용

    def __init__(self, args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.stdin = _FakeStdin()
        self.waited = False
        self.killed = False

    def wait(self, timeout=None):
        self.waited = True
        _EVENTS.append(("wait", self))
        if type(self).wait_hook:
            type(self).wait_hook()
        if type(self).hang:
            import subprocess as _sp
            raise _sp.TimeoutExpired(self.args, timeout)
        return type(self).rc

    def kill(self):
        self.killed = True


_EVENTS = []  # (종류, proc) — 스폰/대기의 **순서**를 재기 위한 것


@pytest.fixture
def listener(monkeypatch, tmp_path):
    mod = _load()
    calls = []

    _EVENTS.clear()
    _FakeProc.rc = 0
    _FakeProc.hang = False
    _FakeProc.wait_hook = None

    def fake_popen(args, **kwargs):
        p = _FakeProc(args, **kwargs)
        calls.append(p)
        _EVENTS.append(("spawn", p))
        return p

    monkeypatch.setattr(mod.subprocess, "Popen", fake_popen)
    # 가짜 proc 의 pid 는 4242 고정이다 — 종료 코드가 진짜 `os.killpg(4242, …)` 를 부르면 이 머신의 실제 그룹에 신호가 간다.
    # 기록만 하고 보내지 않는다(진짜 프로세스 트리를 쓰는 시험은 이 fixture 를 쓰지 않는다).
    killpgs = []
    monkeypatch.setattr(mod.os, "killpg", lambda pgid, sig: killpgs.append((pgid, sig)))
    mod._killpgs = killpgs
    monkeypatch.setattr(mod, "RUN_DIR", tmp_path / "runs")
    monkeypatch.setattr(mod, "_env_value", lambda key: FAKE_KEY if key == "COWORK_API_KEY" else "tok")
    # 같은 초 2회 fire를 재현 — ts가 초 단위인 한 이름 충돌은 실재한다.
    monkeypatch.setattr(mod.time, "strftime", lambda *a: "20260731-190000")
    mod._calls = calls
    return mod


def test_same_second_fires_get_distinct_workdirs(listener):
    """① 같은 초 2회 fire의 workdir이 서로 다르다 (PID 접미사로는 통과 불가 — 단일 프로세스)."""
    first = listener._spawn_claude("a")
    second = listener._spawn_claude("b")
    assert first != second, f"같은 초 두 fire가 workdir을 공유한다: {first}"
    assert Path(first).is_dir() and Path(second).is_dir()


def test_running_run_log_is_not_truncated_by_next_fire(listener):
    """② 앞 fire의 run.log가 뒤 fire로 truncate되지 않는다 (실행 중 프로세스의 출력 보존)."""
    first = Path(listener._spawn_claude("a"))
    # 첫 fire의 자식이 아직 이 cwd에서 돌며 로그를 쓰고 있는 상황을 재현.
    (first / "run.log").write_text("FIRST RUN OUTPUT")
    listener._spawn_claude("b")
    assert (first / "run.log").read_text() == "FIRST RUN OUTPUT"


def test_api_key_never_in_argv_or_prompt(listener):
    """③ API 키 **값**이 argv에도 stdin 프롬프트에도 없고, env로만 자식에게 간다 (task#349).

    task#254는 argv 노출(L2)만 닫고 키를 stdin 프롬프트에 실었다. 그 판은 `claude -p`가
    명령을 에코하지 않아 무해했지만, OpenCode `run`은 실행한 bash 명령을 run.log(0644)에
    에코하므로 프롬프트의 키가 **평문 로그로 샌다**(task#348 실측 — 26청크 로그 전부).
    그래서 전달 매체를 env로 옮긴다.

    ⚠️ 옛 단언 `FAKE_KEY in stdin`을 뒤집으면서 그것이 증명하던 성질(「키가 실제로 자식에게
    전달된다」)이 사라지지 않도록 **env 단언을 대체로** 둔다 — 없으면 키를 통째로 빠뜨려도
    이 테스트가 초록이 된다.
    """
    listener._spawn_claude("trigger")
    proc = listener._calls[-1]
    assert not any(FAKE_KEY in str(a) for a in proc.args), f"argv에 키 노출: {proc.args}"
    assert FAKE_KEY not in proc.stdin.written.decode(), "프롬프트에 키 값이 남아 있다"
    assert proc.kwargs["env"]["PORTFOLION_API_KEY"] == FAKE_KEY, "키가 자식 env로 전달되지 않았다"
    assert proc.stdin.closed, "stdin을 닫지 않으면 claude가 프롬프트 끝을 못 본다"


# ── 시크릿 env 주입 (task#349) ────────────────────────────────────────

def test_env_injection_preserves_parent_environment(listener, monkeypatch):
    """ⓐ 자식 env는 부모 환경 **위에** 키를 얹은 것이다.

    `env={"PORTFOLION_API_KEY": ...}` 처럼 통째로 갈아끼우면 PATH가 사라져 실행기 자체가
    뜨지 않는다(무음 고장). 부모 env 보존이 이 축의 본체다.
    """
    monkeypatch.setenv("FORGE_PROBE_VAR", "kept")
    listener._spawn_claude("trigger")
    env = listener._calls[-1].kwargs["env"]
    assert env["FORGE_PROBE_VAR"] == "kept", "부모 환경을 갈아끼웠다 — PATH도 함께 사라진다"
    assert env["PORTFOLION_API_KEY"] == FAKE_KEY


def test_prompt_references_env_var_not_literal(listener):
    """ⓑ 프롬프트의 `{{COWORK_API_KEY}}` 자리는 **값이 아니라 변수 참조**로 남는다.

    치환을 그냥 지우면 자리표시자가 그대로 남아 세션이 literal `{{COWORK_API_KEY}}`를
    헤더로 보내 401이 된다 — 「키가 없다」와 「키를 못 읽는다」를 가르는 축이다.
    """
    listener._spawn_claude("trigger")
    prompt = listener._calls[-1].stdin.written.decode()
    assert "{{COWORK_API_KEY}}" not in prompt, "자리표시자가 치환되지 않은 채 남았다"
    assert "$PORTFOLION_API_KEY" in prompt, "프롬프트가 env 변수를 참조하지 않는다"


def test_run_log_is_owner_only(listener):
    """ⓒ run.log는 0600으로 생성된다 — 실행기가 명령을 에코해도 타 사용자가 못 읽는다."""
    import stat as _stat
    workdir = Path(listener._spawn_claude("trigger"))
    mode = _stat.S_IMODE((workdir / "run.log").stat().st_mode)
    assert mode == 0o600, f"run.log 모드가 {oct(mode)} — 0600이어야 한다"


def test_secret_handling_identical_for_both_runners(listener):
    """ⓓ 키 은닉은 실행기 분기와 **독립**이다 — OpenCode 경로에서도 동일하다.

    원 결함이 OpenCode에서만 드러났기 때문에 claude 경로만 고치고 끝낼 위험이 있다.
    """
    for model in ("opus", "opencode/muse-spark-1.3-contributor-free"):
        proc, workdir = listener._spawn_proc("트리거", model)
        assert FAKE_KEY not in proc.stdin.written.decode(), f"{model}: 프롬프트에 키 값"
        assert proc.kwargs["env"]["PORTFOLION_API_KEY"] == FAKE_KEY, f"{model}: env 미주입"
        assert not any(FAKE_KEY in str(a) for a in proc.args), f"{model}: argv에 키"


# ── 실행기 분기: claude -p vs OpenCode (task#348) ──────────────────────

def test_runner_argv_claude_is_native_absolute_path(listener, monkeypatch):
    """ⓑ `/` 없는 model(예: opus)의 argv[0]은 네이티브 `~/.local/bin/claude` **절대경로**다 (task#389).

    옛 단언은 bare `"claude"`(PATH 해석)였다. 리스너 plist PATH 맨 앞이 fnm npm 전역이라,
    npm `claude-code` 업그레이드가 postinstall을 건너뛰자 shebang 없는 스크립트가 실행돼
    이틀간 전 회차가 `Exec format error`로 죽었다 — PATH 의존 자체가 결함이었다.

    공용 래퍼(taebro-infra bin/claude-p)가 **없는** 조건의 단언이다 — 래퍼가 깔린 호스트에서도 흔들리지 않게 경로를 없는 곳으로 고정한다.
    래퍼가 있을 때(argv[0]=래퍼, 진짜 실행 파일은 환경 CLAUDE_BIN 의 같은 절대경로)는 아래 wrapper 테스트가 잰다.
    """
    monkeypatch.setenv("CLAUDE_P_WRAPPER", "/nonexistent/claude-p")
    assert listener._runner_argv("opus") == [
        str(Path.home() / ".local" / "bin" / "claude"), "-p", "--model", "opus",
        "--allowedTools", "Bash,WebSearch,WebFetch,Read,Write",
    ]


def _wrapper_file(tmp_path):
    p = tmp_path / "claude-p"
    p.write_text("#!/bin/sh\nexit 0\n")
    p.chmod(0o755)
    return p


NATIVE = str(Path.home() / ".local" / "bin" / "claude")
CLAUDE_TOOLS = ["--allowedTools", "Bash,WebSearch,WebFetch,Read,Write"]


def test_wrapper_runner_argv_is_the_wrapper_when_executable(listener, monkeypatch, tmp_path):
    """공용 래퍼(taebro-infra bin/claude-p)가 실행 가능하면 argv[0] 만 래퍼 — 나머지 인자는 그대로다."""
    w = _wrapper_file(tmp_path)
    monkeypatch.setenv("CLAUDE_P_WRAPPER", str(w))
    assert listener._runner_argv("opus") == [str(w), "-p", "--model", "opus"] + CLAUDE_TOOLS


def test_wrapper_absent_runner_argv_stays_the_native_absolute_path(listener, monkeypatch, tmp_path):
    """래퍼가 없거나 실행 불가이면 지금과 같다 — 기록 때문에 루틴이 멈추지 않게."""
    monkeypatch.setenv("CLAUDE_P_WRAPPER", str(tmp_path / "없음"))
    assert listener._runner_argv("opus") == [NATIVE, "-p", "--model", "opus"] + CLAUDE_TOOLS
    w = _wrapper_file(tmp_path)
    w.chmod(0o644)
    monkeypatch.setenv("CLAUDE_P_WRAPPER", str(w))
    assert listener._runner_argv("opus")[0] == NATIVE


def test_wrapper_spawn_env_carries_native_bin_and_tag_for_claude_only(listener, monkeypatch, tmp_path):
    """래퍼는 진짜 claude 를 환경 CLAUDE_BIN 으로 찾는다 — PATH 의 깨진 npm claude 를 집지 않게 네이티브 절대경로를 건넨다(task#389)."""
    w = _wrapper_file(tmp_path)
    monkeypatch.setenv("CLAUDE_P_WRAPPER", str(w))
    proc, _ = listener._spawn_proc("트리거", "opus")
    assert proc.args[0] == str(w)
    assert proc.kwargs["env"]["CLAUDE_BIN"] == NATIVE
    assert proc.kwargs["env"]["CLAUDE_P_TAG"] == "portfolion/cowork-fire"
    assert proc.kwargs["env"]["PORTFOLION_API_KEY"] == FAKE_KEY  # 기존 키 주입은 그대로
    proc, _ = listener._spawn_proc("트리거", "opencode/x")
    assert proc.args[0].endswith("opencode")
    assert "CLAUDE_P_TAG" not in proc.kwargs["env"]
    assert "CLAUDE_BIN" not in proc.kwargs["env"]


def test_wrapper_preflight_probes_the_native_claude_not_the_wrapper(listener, monkeypatch, tmp_path):
    """`--version` 사전 점검 대상은 래퍼가 아니라 진짜 실행 파일이다 — 래퍼로 하면 점검마다 빈 기록 줄이 남고 네이티브 고장을 못 잡을 수 있다."""
    w = _wrapper_file(tmp_path)
    monkeypatch.setenv("CLAUDE_P_WRAPPER", str(w))
    assert listener._runner_exe("opus") == NATIVE
    assert listener._runner_exe("opencode/muse-spark-1.3-contributor-free").endswith("opencode")


def test_wrapper_fire_preflight_ignores_argv0_even_when_it_is_the_wrapper(real_exec, monkeypatch, tmp_path):
    """fire 핸들러는 `_runner_argv(...)[0]`이 아니라 `_runner_exe` 로 점검한다 — argv[0] 이 깨져 있어도(래퍼 자리) 점검은 정상 실행기를 본다."""
    monkeypatch.setattr(real_exec, "_runner_argv", lambda model: [str(_broken_runner(tmp_path)), "-p", "--model", model])
    monkeypatch.setattr(real_exec, "_runner_exe", lambda model: str(_healthy_runner(tmp_path)))
    # 전량 모드는 큐 적재만 하고(fixture 가 `_enqueue_chunks` 를 바꿔치기) 스폰하지 않는다 — argv[0] 이 깨져 있어도 점검 결과만 본다.
    code, body = _post_fire(real_exec, {"text": "야간", "tickers": ["A"], "model": "sonnet"})
    assert code == 200 and body == {"ok": True, "run": "queued", "chunks": 1}, body
    assert len(real_exec._enqueued) == 1


def test_wrapper_never_leaves_a_path_based_claude_in_argv(listener, monkeypatch, tmp_path):
    """어느 조건에서도 argv[0] 은 래퍼 또는 네이티브 절대경로다 — PATH 기반 `claude` 문자열은 없다(task#389 규칙)."""
    for wrapper in (str(_wrapper_file(tmp_path)), "/nonexistent/claude-p"):
        monkeypatch.setenv("CLAUDE_P_WRAPPER", wrapper)
        argv0 = listener._runner_argv("opus")[0]
        assert argv0 in (wrapper, NATIVE) and argv0 != "claude"


def test_runner_argv_opencode_branch(listener):
    """ⓐ `/` 포함 model은 `opencode run -m <model> --auto`로 분기한다."""
    argv = listener._runner_argv("opencode/muse-spark-1.3-contributor-free")
    assert argv[0].endswith("opencode")
    assert argv[1:] == ["run", "-m", "opencode/muse-spark-1.3-contributor-free", "--auto"]


def test_spawn_proc_stdin_prompt_same_for_both_runners(listener):
    """ⓒ 두 실행기 모두 프롬프트가 같은 방식(stdin, 닫힘)으로 전달된다."""
    proc1, _ = listener._spawn_proc("트리거텍스트", "opus")
    proc2, _ = listener._spawn_proc("트리거텍스트", "opencode/x")
    for proc in (proc1, proc2):
        assert proc.stdin.closed
        assert "트리거텍스트" in proc.stdin.written.decode()


def test_no_payment_method_is_treated_as_limit(listener, tmp_path):
    """ⓓ OpenCode 무료 모델이 결제수단 부재로 즉사하면 한도 취급한다."""
    workdir = tmp_path / "oc-limit-run"
    workdir.mkdir()
    (workdir / "run.log").write_text("Error: No payment method on file\n")
    assert listener._hit_limit(workdir) is True


# ── 전량 모드: 청크 순차 스폰 (task#344) ──────────────────────────────

def _tickers(n):
    return [f"T{i:02d}" for i in range(n)]


def test_chunks_are_split_and_each_session_sees_only_its_own(listener):
    """ⓐ 12종목·chunk 5 → 세션 3개, 각 stdin에 5·5·2 종목만 실린다."""
    listener._run_chunks("야간", _tickers(12), "sonnet", 5)
    assert len(listener._calls) == 3
    groups = [_tickers(12)[0:5], _tickers(12)[5:10], _tickers(12)[10:12]]
    for proc, group in zip(listener._calls, groups):
        body = proc.stdin.written.decode()
        assert "[대상 종목]" in body
        for t in group:
            assert t in body
        # 남의 청크 종목이 새어들면 같은 종목을 두 세션이 동시에 건드린다
        for other in set(_tickers(12)) - set(group):
            assert f"\n{other}\n" not in body, f"{other}가 남의 청크에 있다"
    assert all("sonnet" in p.args for p in listener._calls)


def test_chunks_run_sequentially_not_in_parallel(listener):
    """ⓑ 다음 세션은 앞 세션의 wait 뒤에 뜬다 — 동시 세션 0이 이 배치의 존재 이유다."""
    listener._run_chunks("야간", _tickers(6), "sonnet", 2)
    kinds = [k for k, _ in _EVENTS]
    assert kinds == ["spawn", "wait", "spawn", "wait", "spawn", "wait"], kinds


def test_limit_hit_abandons_remaining_chunks(listener, capsys):
    """한도 즉사 시 남은 청크를 포기한다 — 계속 띄우면 같은 실패를 K번 반복한다."""
    real = listener._spawn_proc

    def spawn_then_limit(text, model=listener.DEFAULT_MODEL, tickers=None):
        proc, workdir = real(text, model, tickers)
        (workdir / "run.log").write_text("You've hit your weekly limit\n")
        return proc, workdir

    listener._spawn_proc = spawn_then_limit
    listener._run_chunks("야간", _tickers(12), "sonnet", 5)
    assert len(listener._calls) == 1, "한도 뒤에도 스폰이 계속됐다"
    assert "잔여 2청크" in capsys.readouterr().out


def test_normal_log_does_not_abort(listener):
    """대조군 — 평범한 로그는 중단시키지 않는다(한도 판정이 아무거나 잡으면 무용지물)."""
    real = listener._spawn_proc

    def spawn_then_normal(text, model=listener.DEFAULT_MODEL, tickers=None):
        proc, workdir = real(text, model, tickers)
        (workdir / "run.log").write_text("Starting analysis of T00\n")
        return proc, workdir

    listener._spawn_proc = spawn_then_normal
    listener._run_chunks("야간", _tickers(4), "sonnet", 2)
    assert len(listener._calls) == 2


def test_enqueue_returns_chunk_count(listener, monkeypatch):
    """청크 수는 올림이다(12/5 → 3) — 응답의 chunks가 이 값이다."""
    monkeypatch.setattr(listener, "_QUEUE", __import__("queue").Queue())
    monkeypatch.setattr(listener.threading, "Thread", lambda **kw: type(
        "T", (), {"start": lambda self: None, "is_alive": lambda self: True, "daemon": True})())
    assert listener._enqueue_chunks("t", _tickers(12), "sonnet", 5) == 3
    assert listener._enqueue_chunks("t", _tickers(10), "sonnet", 5) == 2
    assert listener._enqueue_chunks("t", _tickers(1), "sonnet", 5) == 1


def test_plain_fire_unchanged_single_opus_session(listener):
    """ⓒ `tickers` 없는 기존 요청은 경로·모델·논블로킹 전부 무변경이다."""
    workdir = listener._spawn_claude("평범한 트리거")
    assert isinstance(workdir, str)
    assert len(listener._calls) == 1
    proc = listener._calls[0]
    assert "opus" in proc.args and "sonnet" not in proc.args
    assert proc.waited is False, "기존 경로가 wait하면 fire 응답이 세션 내내 막힌다"
    # ⚠️ "[대상 종목]" 부재로 재면 안 된다 — 프롬프트 파일 자체가 그 마커를 **설명하느라**
    # 포함하므로 그 축은 원리적으로 통과 불가다. 등가로 좁힌다: 대상 블록이 *덧붙지* 않았다
    # = 본문이 트리거 지시로 끝난다(느슨화가 아니라 강화 — 뒤에 무엇이 붙어도 잡는다).
    assert proc.stdin.written.decode().rstrip().endswith("평범한 트리거")


def test_nonzero_exit_is_reported_not_silently_completed(listener, capsys):
    """한도 아닌 실패(인증 오류·바이너리 부재 등)를 「완료」로 찍으면 계측 실패를 성공으로 읽는다."""
    _FakeProc.rc = 127
    listener._run_chunks("야간", _tickers(4), "sonnet", 2)
    out = capsys.readouterr().out
    assert "실패 (exit 127" in out
    assert "완료" not in out
    assert len(listener._calls) == 2, "한 청크 실패로 나머지를 버리지는 않는다"


def test_hung_session_is_killed_and_run_continues(listener, capsys):
    """세션이 안 끝나면 죽이고 다음 청크로 간다 — 무한 대기는 워커를 영구 정지시킨다."""
    _FakeProc.hang = True
    listener._run_chunks("야간", _tickers(4), "sonnet", 2)
    # 래퍼가 직접 자식이라 proc.kill()(래퍼만 SIGKILL)로는 진짜 claude 가 고아로 남는다 — 그룹에 TERM → KILL 을 보낸다.
    assert not any(p.killed for p in listener._calls), "proc.kill() 로 래퍼만 죽이면 진짜 claude 가 고아로 남는다"
    assert listener._killpgs == [(4242, signal.SIGTERM), (4242, signal.SIGKILL)] * 2, listener._killpgs
    assert "타임아웃" in capsys.readouterr().out
    assert len(listener._calls) == 2


def test_limit_marker_beyond_first_line_is_still_caught(listener):
    """배너·로딩 로그가 앞서면 한도 문구가 첫 줄에 없다 — 그때도 잡아야 한다."""
    real = listener._spawn_proc

    def spawn_then_banner_limit(text, model=listener.DEFAULT_MODEL, tickers=None):
        proc, workdir = real(text, model, tickers)
        (workdir / "run.log").write_text("Loading MCP servers...\nbanner\nYou've hit your weekly limit\n")
        return proc, workdir

    listener._spawn_proc = spawn_then_banner_limit
    listener._run_chunks("야간", _tickers(12), "sonnet", 5)
    assert len(listener._calls) == 1


def test_chunk_is_clamped_to_max(listener):
    """chunk 상한이 없으면 ADR이 버린 「단일 세션 전량」으로 퇴행한다."""
    assert listener._MAX_CHUNK == 50
    listener._run_chunks("야간", _tickers(120), "sonnet", listener._MAX_CHUNK)
    assert len(listener._calls) == 3  # 120/50 → 3청크


def test_worker_survives_a_failing_job(listener):
    """워커가 예외로 죽으면 이후 모든 전량 회차가 큐에 쌓이기만 한다 — 실스레드로 확인."""
    import queue as _q, threading, time
    done = threading.Event()
    seen = []

    def boom(*a):
        seen.append("boom")
        raise RuntimeError("청크 처리 실패")

    def fine(*a):
        seen.append("fine")
        done.set()

    listener._QUEUE = _q.Queue()
    calls = iter([boom, fine])
    listener._run_chunks = lambda *a: next(calls)(*a)
    listener._WORKER = None
    listener._enqueue_chunks("t", _tickers(1), "sonnet", 5)
    listener._enqueue_chunks("t", _tickers(1), "sonnet", 5)
    assert done.wait(5), f"첫 작업의 예외가 워커를 죽였다 (처리된 것: {seen})"
    assert seen == ["boom", "fine"]


# ── 재기동 이어받기: 상태 파일 (task#390) ──────────────────────────────

def _write_state(listener, done, pid=None, n=6, chunk=2):
    """리스너가 쓰는 것과 같은 형태의 상태 파일을 직접 심는다(재기동 직후 상태 흉내)."""
    listener._save_state("야간", _tickers(n), "sonnet", chunk, done, pid)


def test_state_file_tracks_done_chunks_and_child_pid(listener):
    """ⓐ 청크가 끝날 때마다 done이 갱신되고, 실행 중엔 자식 pid가 기록된다."""
    seen_at_spawn, seen_at_wait = [], []
    real = listener._spawn_proc

    def spy_spawn(text, model=listener.DEFAULT_MODEL, tickers=None):
        seen_at_spawn.append(listener._load_state()["done"])
        return real(text, model, tickers)

    listener._spawn_proc = spy_spawn
    _FakeProc.wait_hook = lambda: seen_at_wait.append(listener._load_state()["pid"])
    listener._run_chunks("야간", _tickers(6), "sonnet", 2)
    assert seen_at_spawn == [0, 1, 2], seen_at_spawn
    assert seen_at_wait == [4242, 4242, 4242], "spawn 직후 pid가 기록되지 않았다"


def test_restart_resumes_only_remaining_chunks(listener):
    """ⓑ 상태 파일(done=1)을 둔 채 새 프로세스로 기동하면 남은 2청크만 돈다."""
    _write_state(listener, done=1)
    job = listener._load_resume_job()
    assert job is not None
    listener._run_chunks(*job)
    assert len(listener._calls) == 2
    body0 = listener._calls[0].stdin.written.decode()
    assert "T02" in body0 and "T00" not in body0, "이미 끝난 청크를 다시 돌렸다"


def test_no_state_file_means_nothing_to_resume(listener):
    """ⓑ 대조군 — 상태 파일이 없으면 이어받을 것이 없다(상태 파일을 쓴 쪽만 이어진다)."""
    assert listener._load_resume_job() is None


def test_resume_waits_for_live_child_before_rerunning_chunk(listener, monkeypatch):
    """ⓒ 기록된 pid가 살아 있으면 끝날 때까지 기다린 뒤에야 끊긴 청크를 다시 띄운다."""
    _write_state(listener, done=2, pid=9999)
    alive = iter([True, True, False])
    monkeypatch.setattr(listener, "_pid_alive", lambda pid: (_EVENTS.append(("alive?", pid)), next(alive))[1])
    monkeypatch.setattr(listener.time, "sleep", lambda s: _EVENTS.append(("sleep", s)))
    listener._run_chunks(*listener._load_resume_job())
    kinds = [k for k, _ in _EVENTS]
    assert kinds.index("spawn") > max(i for i, k in enumerate(kinds) if k == "sleep"), kinds
    assert kinds.count("sleep") == 2, "살아 있는 동안만 기다려야 한다"
    assert len(listener._calls) == 1  # 6종목·chunk 2·done 2 → 마지막 청크 하나


def test_resume_does_not_wait_when_child_is_dead(listener, monkeypatch):
    """ⓒ 대조군 — pid가 이미 죽었으면 기다리지 않는다."""
    _write_state(listener, done=2, pid=9999)
    monkeypatch.setattr(listener, "_pid_alive", lambda pid: False)
    monkeypatch.setattr(listener.time, "sleep", lambda s: _EVENTS.append(("sleep", s)))
    listener._run_chunks(*listener._load_resume_job())
    assert "sleep" not in [k for k, _ in _EVENTS]


def test_pid_alive_detects_self_and_none(listener):
    import os
    assert listener._pid_alive(os.getpid()) is True
    assert listener._pid_alive(None) is False


def test_state_file_removed_on_completion_and_on_limit(listener):
    """ⓓ 회차가 끝나도, 한도로 중단돼도 상태 파일이 남지 않는다 — 남으면 다음 기동이 유령 회차를 이어받는다."""
    listener._run_chunks("야간", _tickers(4), "sonnet", 2)
    assert listener._load_state() is None
    real = listener._spawn_proc

    def spawn_then_limit(text, model=listener.DEFAULT_MODEL, tickers=None):
        proc, workdir = real(text, model, tickers)
        (workdir / "run.log").write_text("You've hit your weekly limit\n")
        return proc, workdir

    listener._spawn_proc = spawn_then_limit
    listener._run_chunks("야간", _tickers(12), "sonnet", 5)
    assert listener._load_state() is None


def test_plain_fire_writes_no_state_file(listener):
    """단일 모드는 이어받기 대상이 아니다 — 상태 파일을 만들지 않는다."""
    listener._spawn_claude("평범한 트리거")
    assert listener._load_state() is None


# ── fire마다 실행기 사전 점검 (task#389) ─────────────────────────────
# 실제 고장 모양 그대로: npm postinstall이 안 돌아 `bin/claude.exe`가 **shebang 없는 셸 스크립트**로
# 남았고, 이를 exec하면 `OSError errno 8 (Exec format error)`. 전량 모드는 큐에 넣고 `200 queued`를
# 먼저 응답해 backend가 성공으로 기록했다(거짓 200). 점검은 실제로 exec해야 의미가 있으므로
# 이 절의 테스트는 fixture가 갈아끼운 Popen을 **진짜로 되돌린다**(대상은 tmp 스크립트뿐).

def _broken_runner(tmp_path):
    p = tmp_path / "claude-broken"
    p.write_text("echo 'Error: claude native binary not installed.'\nexit 1\n")  # shebang 없음
    p.chmod(0o755)
    return p


def _healthy_runner(tmp_path):
    p = tmp_path / "claude-ok"
    p.write_text("#!/bin/sh\nexit 0\n")
    p.chmod(0o755)
    return p


def _post_fire(listener, body):
    import json as _json
    import threading as _th
    import urllib.error
    import urllib.request
    from http.server import HTTPServer
    srv = HTTPServer(("127.0.0.1", 0), listener.Handler)
    t = _th.Thread(target=srv.handle_request, daemon=True)
    t.start()
    req = urllib.request.Request(
        f"http://127.0.0.1:{srv.server_address[1]}/fire",
        data=_json.dumps(body).encode(),
        headers={"Authorization": "Bearer tok", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    t.join(5)
    srv.server_close()
    return code, _json.loads(raw)


@pytest.fixture
def real_exec(listener, monkeypatch):
    """사전 점검이 실제로 exec하도록 Popen을 되돌리고, 전량 큐 적재를 기록한다."""
    monkeypatch.setattr(listener.subprocess, "Popen", _REAL_POPEN)
    enqueued = []
    monkeypatch.setattr(listener, "_enqueue_chunks", lambda *a: enqueued.append(a) or 1)
    listener._enqueued = enqueued
    return listener


def _point_runner_at(listener, monkeypatch, path):
    # 사전 점검은 `_runner_exe`(진짜 실행 파일)를 본다 — argv[0] 이 래퍼여도 점검 대상은 래퍼가 아니다(아래 wrapper 테스트).
    monkeypatch.setattr(listener, "_runner_argv", lambda model: [str(path), "-p", "--model", model])
    monkeypatch.setattr(listener, "_runner_exe", lambda model: str(path))


def test_broken_runner_fails_bulk_fire_with_500_and_empty_queue(real_exec, monkeypatch, tmp_path):
    """ⓐ 전량 모드 — 깨진 실행기면 fire 시점에 500 + 실행기 경로·사유, 큐는 비어 있다."""
    broken = _broken_runner(tmp_path)
    _point_runner_at(real_exec, monkeypatch, broken)
    code, body = _post_fire(real_exec, {"text": "야간", "tickers": ["A", "B"], "model": "sonnet"})
    assert code == 500, f"깨진 실행기인데 {code} {body} — 거짓 200 queued"
    assert body["ok"] is False
    assert str(broken) in body["error"], body
    assert "Exec format error" in body["error"] or "errno 8" in body["error"].lower(), body
    assert real_exec._enqueued == [], "점검 실패인데 큐에 적재됐다"


def test_broken_runner_fails_single_fire_with_500_before_workdir(real_exec, monkeypatch, tmp_path):
    """ⓑ 단일 모드 — 같은 조건에서 500이고, 점검이 스폰 **전**이라 run workdir도 생기지 않는다."""
    broken = _broken_runner(tmp_path)
    _point_runner_at(real_exec, monkeypatch, broken)
    code, body = _post_fire(real_exec, {"text": "ASML 발행"})
    assert code == 500, body
    assert str(broken) in body["error"], body
    runs = real_exec.RUN_DIR
    assert not runs.exists() or not any(runs.iterdir()), "점검 전에 workdir을 만들었다"


def test_healthy_runner_keeps_200_paths(real_exec, monkeypatch, tmp_path):
    """ⓓ 정상 실행기(`--version` exit 0)면 기존 200 경로 그대로 — 단일·전량 모두."""
    _point_runner_at(real_exec, monkeypatch, _healthy_runner(tmp_path))
    code, body = _post_fire(real_exec, {"text": "평범한 트리거"})
    assert code == 200 and body["ok"] is True, body
    code, body = _post_fire(real_exec, {"text": "야간", "tickers": ["A"], "model": "sonnet"})
    assert code == 200 and body == {"ok": True, "run": "queued", "chunks": 1}, body
    assert len(real_exec._enqueued) == 1


def test_paths_live_under_the_runtime_place():
    """리스너는 작업 폴더가 아니라 실행 자리(`~/runtime/portfolion/prod/scripts/`)에서 돈다 —
    `REPO/backend/.env.docker` 는 거기 없으므로 실행 자리 `.env` 를 직접 읽고, 실행 기록은
    홈 최상단이 아니라 프로젝트 산출물 자리에 쌓는다(taebro-infra 계약 v9)."""
    mod = _load()
    assert mod.ENV_FILE == Path.home() / "runtime" / "portfolion" / "prod" / ".env"
    assert mod.RUN_DIR == Path.home() / "runtime" / "portfolion" / "routine-runs"


# ── 시간 초과 종료는 프로세스 그룹 단위다(래퍼가 직접 자식 — 래퍼만 SIGKILL 하면 진짜 claude 가 고아로 남는다) ──
# 아래 시험은 **진짜 프로세스 트리**를 쓴다 — `listener` fixture(Popen·os.killpg 를 가짜로 바꿈)를 쓰지 않는다.

def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def _read_pid(path):
    assert _wait_for(lambda: path.exists() and path.read_text().strip()), f"{path} 가 안 생겼다"
    return int(path.read_text().strip())


def _spawn_tree(tmp_path, ignore_term=False):
    """래퍼 역할의 부모(bash)가 `start_new_session=True` 로 뜨고, 그 아래 오래 자는 자식이 하나 있다 — 리스너가 만드는 모양."""
    pidfile = tmp_path / "child.pid"
    script = tmp_path / "parent.sh"
    script.write_text("#!/bin/bash\n" + ("trap '' TERM\n" if ignore_term else "")
                      + f"sleep 300 &\necho $! > {pidfile}\nwait\n")
    script.chmod(0o755)
    proc = _REAL_POPEN([str(script)], start_new_session=True, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return proc, _read_pid(pidfile)


def _reap(proc, child):
    """시험이 새는 것을 막는다 — 남은 그룹을 정리하고 부모를 회수한다."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # macOS 는 좀비만 남은 그룹에 EPERM 을 돌려준다
        pass
    proc.wait(timeout=5)
    _wait_for(lambda: not _alive(child))


def test_control_plain_kill_leaves_the_child_orphaned(tmp_path):
    """대조군: 지금까지의 `proc.kill()` 은 부모(래퍼)만 죽이고 자식(진짜 claude)을 남긴다 — 이 하네스가 고아를 볼 수 있다는 증거."""
    proc, child = _spawn_tree(tmp_path)
    try:
        proc.kill()
        proc.wait(timeout=5)
        time.sleep(0.2)
        assert _alive(child), "proc.kill() 이 자식까지 죽였다 — 고아 재현이 안 된다"
    finally:
        _reap(proc, child)


def test_stop_group_kills_parent_and_child(tmp_path):
    """그룹 TERM 으로 부모(래퍼)·자식(claude)이 모두 끝난다."""
    listener = _load()
    proc, child = _spawn_tree(tmp_path)
    try:
        listener._stop_group(proc, grace=5)
        assert proc.poll() is not None, "부모가 안 끝났다"
        assert _wait_for(lambda: not _alive(child)), "자식이 고아로 남았다"
    finally:
        _reap(proc, child)


def test_stop_group_escalates_to_kill_after_grace(tmp_path):
    """TERM 을 무시하는 부모·자식은 유예 뒤 그룹 KILL 로 끝난다."""
    listener = _load()
    proc, child = _spawn_tree(tmp_path, ignore_term=True)
    try:
        t0 = time.monotonic()
        listener._stop_group(proc, grace=0.5)
        assert time.monotonic() - t0 < 5, "유예가 끝나도 KILL 이 안 나갔다"
        assert proc.poll() is not None, "TERM 무시 부모가 KILL 로도 안 끝났다"
        assert _wait_for(lambda: not _alive(child)), "TERM 무시 자식이 남았다"
    finally:
        _reap(proc, child)


def test_stop_group_tolerates_an_already_gone_group(tmp_path):
    """이미 끝난 세션(그룹 없음)에 불러도 예외가 없다 — 시간 초과 직전에 막 끝난 경우."""
    listener = _load()
    proc = _REAL_POPEN(["/usr/bin/true"], start_new_session=True)
    proc.wait(timeout=5)
    listener._stop_group(proc, grace=1)  # ProcessLookupError 를 삼켜야 한다


WRAPPER_REAL = Path.home() / "runtime" / "taebro-infra" / "bin" / "claude-p"


@pytest.mark.skipif(not os.access(WRAPPER_REAL, os.X_OK), reason="공용 래퍼 미설치 호스트")
def test_stop_group_lets_the_real_wrapper_record_one_usage_line(tmp_path):
    """진짜 래퍼(claude-p)와 오래 자는 가짜 claude 로: 그룹 TERM 이면 래퍼가 호출 줄을 **한 줄** 남기고 자식도 죽는다.

    SIGKILL 이었다면 래퍼가 신호를 못 받아 줄이 안 남고(사용량 누락) 자식은 고아가 된다.
    """
    listener = _load()
    pidfile = tmp_path / "claude.pid"
    fake = tmp_path / "fake-claude"
    fake.write_text(f"#!/bin/bash\necho $$ > {pidfile}\nsleep 300\n")
    fake.chmod(0o755)
    usage = tmp_path / "usage"
    env = {**os.environ, "CLAUDE_BIN": str(fake), "CLAUDE_P_TAG": "test/stop-group", "CLAUDE_USAGE_DIR": str(usage)}
    proc = _REAL_POPEN([str(WRAPPER_REAL), "-p", "--model", "x"], env=env, start_new_session=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    child = _read_pid(pidfile)
    try:
        listener._stop_group(proc, grace=10)
        assert proc.poll() is not None, "래퍼가 안 끝났다"
        assert _wait_for(lambda: not _alive(child)), "가짜 claude 가 고아로 남았다"
        files = list(usage.glob("calls-*.jsonl"))
        assert len(files) == 1, files
        lines = files[0].read_text().splitlines()
        assert len(lines) == 1, lines
        rec = json.loads(lines[0])
        assert rec["tag"] == "test/stop-group" and rec["exit"] != 0, rec
    finally:
        _reap(proc, child)
