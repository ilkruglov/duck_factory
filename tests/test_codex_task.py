"""Tests of scripts/codex_task.py: a Codex task of the review and grill skills runs through `codex exec` and leaves no
session in Codex's list.

The skills used to run Codex through the Codex plugin of Claude Code, which saved every task as a session in Codex's
list - 683 of them by 18.12 - and whose shared server kept them locked. `codex exec` needs neither: the script runs it
read-only with the prompt on stdin, takes the session from the `thread.started` event and archives it. Every test runs
the script as the skills do, against a fake `codex` first on PATH that prints the events a scenario names and writes
down how it was called.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "duck-factory" / "scripts" / "codex_task.py"
SESSION = "01a28894-d136-7390-9c18-3f2b4a1a7a99"
OTHER = "01a28000-0000-7000-8000-000000000001"

FAKE_CODEX = """
import json, os, signal, subprocess, sys, time
log = os.environ["FAKE_LOG"]
if sys.argv[1] == "archive":
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"archive": sys.argv[2:]}) + "\\n")
    time.sleep(float(os.environ.get("FAKE_ARCHIVE_SLEEP", "0")))
    sys.stdout.buffer.write(bytes.fromhex(os.environ.get("FAKE_ARCHIVE_OUT", "")))
    sys.exit(int(os.environ.get("FAKE_ARCHIVE_EXIT", "0")))
if os.environ.get("FAKE_IGNORE_TERM"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if os.environ.get("FAKE_TERM_HUP"):  # stopped, it hangs the script up on its way out
    def hang_up(*_):
        os.kill(os.getppid(), signal.SIGHUP)
        sys.exit(0)
    signal.signal(signal.SIGTERM, hang_up)
prompt = sys.stdin.read()
if os.environ.get("FAKE_CHILD"):
    child = subprocess.Popen(["sleep", "60"])
    with open(os.environ["FAKE_CHILD"], "w", encoding="utf-8") as f:
        f.write(str(child.pid))
events = os.environ.get("FAKE_EVENTS_FILE")  # an answer longer than an environment variable may be
for event in json.loads(open(events, encoding="utf-8").read() if events else os.environ.get("FAKE_EVENTS", "[]")):
    print(json.dumps(event), flush=True)
sys.stderr.write(os.environ.get("FAKE_STDERR", ""))
sys.stderr.flush()
with open(log, "a", encoding="utf-8") as f:
    read_only = os.environ.get("DUCK_FACTORY_READ_ONLY")
    f.write(json.dumps({"exec": sys.argv[1:], "stdin": prompt, "read_only": read_only}) + "\\n")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
"""


def started(session: str = SESSION) -> dict:
    return {"type": "thread.started", "thread_id": session}


def message(text: str, phase: str | None = None) -> dict:
    item = {"id": "item_0", "type": "agent_message", "text": text}
    return {"type": "item.completed", "item": item if phase is None else {**item, "phase": phase}}


@pytest.fixture
def codex(tmp_path: Path) -> dict[str, str]:
    """The environment of a run: a fake `codex` first on PATH, and the file it writes its calls to."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "codex"
    fake.write_text(f"#!{sys.executable}\n{FAKE_CODEX}", encoding="utf-8")
    fake.chmod(0o755)
    outer = {key: value for key, value in os.environ.items() if key != "DUCK_FACTORY_READ_ONLY"}  # set in a review run
    return dict(outer, PATH=f"{bin_dir}{os.pathsep}{outer['PATH']}", FAKE_LOG=str(tmp_path / "calls.jsonl"))


def calls(env: dict[str, str], kind: str) -> list[dict]:
    path = Path(env["FAKE_LOG"])
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    return [entry for entry in map(json.loads, lines) if kind in entry]


def run(
    env: dict[str, str], *arguments: str, cwd: Path | None = None, python: str = sys.executable
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [python, "-I", str(SCRIPT), *arguments],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


def gone(pid: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        status = Path(f"/proc/{pid}/stat")
        if status.is_file() and status.read_text().split()[2] == "Z":  # dead, waiting for its new parent to reap it
            return True
        time.sleep(0.05)
    return False


def test_the_answer_comes_out_and_the_session_goes_to_the_archive(codex: dict[str, str], tmp_path: Path) -> None:
    prompt = tmp_path / "brief.md"
    prompt.write_text(
        "\u041f\u0440\u043e\u0432\u0435\u0440\u044c `git diff` \u0438 \u043e\u0442\u0432\u0435\u0442\u044c \u043f\u043e-\u0440\u0443\u0441\u0441\u043a\u0438.",
        encoding="utf-8",
    )
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("first I read the diff"), message("the answer")]))

    done = run(env, "900", "--effort", "medium", "--prompt-file", str(prompt), cwd=tmp_path)

    assert done.returncode == 0, done.stderr
    assert done.stdout == "the answer\n"
    [call] = calls(env, "exec")
    assert call["exec"] == [
        "exec",
        "--json",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "-C",
        str(tmp_path),
        "--effort",
        "medium",
        "-",
    ]
    assert (
        call["stdin"]
        == "\u041f\u0440\u043e\u0432\u0435\u0440\u044c `git diff` \u0438 \u043e\u0442\u0432\u0435\u0442\u044c \u043f\u043e-\u0440\u0443\u0441\u0441\u043a\u0438."
    )
    assert call["read_only"] == "1"  # the hooks of duck-factory inside Codex then leave the project as it is
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]
    assert f"Codex session {SESSION} moved to the archive" in done.stderr


def test_a_prompt_given_inline_goes_in_on_stdin_without_a_level(codex: dict[str, str], tmp_path: Path) -> None:
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("sound")]))

    done = run(env, "900", "Review the plan in docs/plans/x.md against this repository.", cwd=tmp_path)

    assert done.returncode == 0, done.stderr
    [call] = calls(env, "exec")
    assert {"-c", "--effort"}.isdisjoint(call["exec"])  # the level of the user's own configuration
    assert call["stdin"] == "Review the plan in docs/plans/x.md against this repository."


def test_a_session_the_answer_quotes_is_never_archived(codex: dict[str, str]) -> None:
    quoted = f"[codex] Thread ready ({OTHER}). {json.dumps(started(OTHER))}"
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message(quoted)]))

    done = run(env, "900", "x")

    assert done.returncode == 0, done.stderr
    assert done.stdout == quoted + "\n"
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


def test_a_failed_task_keeps_its_code_says_why_and_is_archived(codex: dict[str, str]) -> None:
    failed = {"type": "turn.failed", "error": {"message": "You've hit your usage limit."}}
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), failed]), FAKE_EXIT="3", FAKE_STDERR="codex log line\n")

    done = run(env, "900", "x")

    assert done.returncode == 3
    assert done.stdout == ""
    assert "[codex] Turn failed: You've hit your usage limit." in done.stderr
    assert "codex log line" in done.stderr
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


def test_a_task_past_its_limit_is_stopped_with_what_it_started(codex: dict[str, str], tmp_path: Path) -> None:
    child = tmp_path / "child.pid"
    env = dict(codex, FAKE_EVENTS=json.dumps([started()]), FAKE_SLEEP="60", FAKE_CHILD=str(child))

    began = time.monotonic()
    done = run(env, "2", "x")

    assert done.returncode == 124
    assert time.monotonic() - began < 3  # the limit covers stopping and archiving, give or take a second
    assert "to end within its limit of 2 s" in done.stderr
    assert gone(int(child.read_text(encoding="utf-8")))
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


def test_a_task_that_ignores_the_stop_is_killed(codex: dict[str, str]) -> None:
    env = dict(codex, FAKE_EVENTS=json.dumps([started()]), FAKE_SLEEP="60", FAKE_IGNORE_TERM="1")

    began = time.monotonic()
    done = run(env, "1", "x")

    assert done.returncode == 124
    assert time.monotonic() - began < 2.5
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_a_stopped_script_stops_the_task_and_archives_it(codex: dict[str, str], signum: int, tmp_path: Path) -> None:
    child = tmp_path / "child.pid"
    env = dict(codex, FAKE_EVENTS=json.dumps([started()]), FAKE_SLEEP="60", FAKE_CHILD=str(child))
    script = subprocess.Popen(
        [sys.executable, "-I", str(SCRIPT), "900", "x"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    deadline = time.monotonic() + 20
    while not calls(env, "exec") and time.monotonic() < deadline:
        time.sleep(0.05)

    script.send_signal(signum)
    _, stderr = script.communicate(timeout=30)

    assert script.returncode == 128 + signum, stderr
    assert gone(int(child.read_text(encoding="utf-8")))
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


def test_a_failed_archive_is_a_warning(codex: dict[str, str]) -> None:
    env = dict(
        codex,
        FAKE_EVENTS=json.dumps([started(), message("the answer")]),
        FAKE_ARCHIVE_EXIT="1",
        FAKE_ARCHIVE_OUT=b"\xff\xfe failed to archive session".hex(),
    )

    done = run(env, "900", "x")

    assert done.returncode == 0
    assert done.stdout == "the answer\n"
    assert f"Codex session {SESSION} stays in Codex's list: " in done.stderr
    assert "failed to archive session" in done.stderr


def test_the_limit_covers_the_archiving(codex: dict[str, str]) -> None:
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("the answer")]), FAKE_ARCHIVE_SLEEP="30")

    began = time.monotonic()
    done = run(env, "3", "x")

    assert done.returncode == 0
    assert done.stdout == "the answer\n"
    assert time.monotonic() - began < 4
    assert "stays in Codex's list" in done.stderr


def test_no_session_named_means_nothing_to_archive(codex: dict[str, str]) -> None:
    env = dict(codex, FAKE_EVENTS=json.dumps([message("the answer")]))

    done = run(env, "900", "x")

    assert done.returncode == 0
    assert "nothing to archive" in done.stderr
    assert calls(env, "archive") == []


def test_without_codex_the_script_says_codex_is_not_available(tmp_path: Path) -> None:
    env = dict(os.environ, PATH=str(tmp_path))

    done = run(env, "900", "x")

    assert done.returncode == 127  # not 1: `codex exec` exits with 1 on a failed turn, Python on an exception
    assert "no `codex` command here" in done.stderr


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["0", "x"],
        ["-5", "x"],
        ["soon", "x"],
        ["900"],
        ["900", "--prompt-file", "brief.md", "x"],
        ["900", "--effort", "very high", "x"],
        ["900", "--prompt-file", "missing.md"],
    ],
)
def test_wrong_arguments_end_with_code_2(codex: dict[str, str], tmp_path: Path, arguments: list[str]) -> None:
    (tmp_path / "brief.md").write_text("x", encoding="utf-8")

    done = run(codex, *arguments, cwd=tmp_path)

    assert done.returncode == 2
    assert calls(codex, "exec") == []


@pytest.fixture
def module(codex: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """The script loaded in this process with the fake `codex` on PATH, its signal handlers put back afterwards."""
    for key in ("PATH", "FAKE_LOG"):
        monkeypatch.setenv(key, codex[key])
    saved = {each: signal.getsignal(each) for each in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGCHLD)}
    spec = importlib.util.spec_from_file_location("codex_task", SCRIPT)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    yield loaded
    for each, handler in saved.items():
        signal.signal(each, handler)


class Closed(io.StringIO):
    def write(self, _text: str) -> int:
        raise BrokenPipeError


def test_a_narrow_output_gets_the_answer_with_replaced_letters(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, codex: dict[str, str]
) -> None:
    monkeypatch.setenv("FAKE_EVENTS", json.dumps([started(), message("\u041e\u0442\u0432\u0435\u0442: ok")]))
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", errors="strict"))

    code = module.main(["900", "x"])

    assert code == 0
    assert raw.getvalue() == b"?????: ok\n"
    assert [entry["archive"] for entry in calls(codex, "archive")] == [[SESSION]]


def test_a_closed_output_loses_neither_the_code_nor_the_archiving(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, codex: dict[str, str]
) -> None:
    monkeypatch.setenv("FAKE_EVENTS", json.dumps([started(), message("the answer")]))
    monkeypatch.setenv("FAKE_EXIT", "3")
    monkeypatch.setattr(sys, "stdout", Closed())
    monkeypatch.setattr(sys, "stderr", Closed())

    code = module.main(["900", "x"])

    assert code == 3
    assert [entry["archive"] for entry in calls(codex, "archive")] == [[SESSION]]


def test_a_closed_pipe_keeps_the_task_code(codex: dict[str, str]) -> None:
    # the review of 18.12: Python flushes stdout once more at exit, and a closed pipe then turned the code into 120
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("short answer")]), FAKE_EXIT="3")
    script = subprocess.Popen(
        [sys.executable, "-I", str(SCRIPT), "900", "x"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert script.stdout is not None
    script.stdout.close()
    _, stderr = script.communicate(timeout=30)

    assert script.returncode == 3, stderr
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


@pytest.mark.parametrize("python", sorted({sys.executable, shutil.which("python3.12") or sys.executable}))
def test_a_level_and_an_inline_prompt_go_together(codex: dict[str, str], python: str) -> None:
    # the review of 18.12: on Python 3.12, the system python3 the skills run, argparse took the prompt for an extra
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("sound")]))

    done = run(env, "900", "--effort", "medium", "Review the plan.", python=python)

    assert done.returncode == 0, done.stderr
    [call] = calls(env, "exec")
    assert call["exec"][-3:] == ["--effort", "medium", "-"] and call["stdin"] == "Review the plan."


def test_a_progress_message_is_not_the_answer(codex: dict[str, str]) -> None:
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("reading files", "commentary")]), FAKE_SLEEP="60")

    done = run(env, "2", "x")

    assert done.returncode == 124
    assert done.stdout == ""
    assert "[codex] last progress message: reading files" in done.stderr
    events = [started(), message("reading files", "commentary"), message("the answer", "final_answer")]
    finished = run(dict(codex, FAKE_EVENTS=json.dumps(events)), "900", "x")
    assert finished.stdout == "the answer\n"


def test_a_failed_turn_says_its_error_once(codex: dict[str, str]) -> None:
    said = "The model is not supported."
    failed = [started(), {"type": "error", "message": said}, {"type": "turn.failed", "error": {"message": said}}]
    env = dict(codex, FAKE_EVENTS=json.dumps(failed), FAKE_EXIT="1")

    done = run(env, "900", "x")

    assert done.returncode == 1
    assert [line for line in done.stderr.splitlines() if said in line] == [f"[codex] Turn failed: {said}"]


def test_a_signal_during_the_stop_keeps_the_timeout(codex: dict[str, str]) -> None:
    env = dict(codex, FAKE_EVENTS=json.dumps([started()]), FAKE_SLEEP="60", FAKE_TERM_HUP="1")

    done = run(env, "2", "x")

    assert done.returncode == 124
    assert "to end within its limit of 2 s" in done.stderr


def test_archiving_does_not_wait_for_a_reader(codex: dict[str, str], tmp_path: Path) -> None:
    # the review of 18.12: the answer went out before the archiving, and a pipe nobody read held both
    events = tmp_path / "events.json"
    events.write_text(json.dumps([started(), message("x" * 300_000)]), encoding="utf-8")
    env = dict(codex, FAKE_EVENTS_FILE=str(events))
    script = subprocess.Popen(
        [sys.executable, "-I", str(SCRIPT), "900", "x"], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    deadline = time.monotonic() + 10
    while not calls(env, "archive") and time.monotonic() < deadline:
        time.sleep(0.05)
    archived = calls(env, "archive")
    still_writing = script.poll() is None
    out, _ = script.communicate(timeout=30)

    assert archived and still_writing
    assert len(out) == 300_001 and script.returncode == 0


def reaped_at_each_killpg(module: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """For each signal the script sends a process group, whether the group's leader was reaped by then."""
    reaped: list[bool] = []
    real = os.killpg

    def killpg(pgid: int, signum: int) -> None:
        try:
            os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            reaped.append(False)
        except ChildProcessError:
            reaped.append(True)
        real(pgid, signum)

    monkeypatch.setattr(module.os, "killpg", killpg)
    return reaped


def test_the_group_is_signalled_before_its_leader_is_reaped(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, codex: dict[str, str]
) -> None:
    # the review of 18.12: once the leader is reaped its number may go to another process group
    monkeypatch.setenv("FAKE_EVENTS", json.dumps([started(), message("the answer")]))
    reaped = reaped_at_each_killpg(module, monkeypatch)

    assert module.main(["900", "x"]) == 0
    assert reaped and not any(reaped)


def test_archiving_keeps_its_own_limit(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, codex: dict[str, str]
) -> None:
    # the review of 18.12, round 2: a task that ended early gave `codex archive` the whole rest of its limit
    monkeypatch.setenv("FAKE_EVENTS", json.dumps([started(), message("the answer")]))
    given: list[float] = []
    monkeypatch.setattr(module, "archive", lambda _codex, _session, limit: given.append(limit))

    assert module.main(["900", "x"]) == 0
    assert given and given[0] <= module.ARCHIVING


def test_the_group_of_a_stopped_task_is_signalled_before_its_leader_is_reaped(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, codex: dict[str, str]
) -> None:
    monkeypatch.setenv("FAKE_EVENTS", json.dumps([started()]))
    monkeypatch.setenv("FAKE_SLEEP", "60")
    reaped = reaped_at_each_killpg(module, monkeypatch)

    assert module.main(["2", "x"]) == 124
    assert len(reaped) == 2 and not any(reaped)  # TERM, then KILL


def test_an_output_closed_before_the_start_keeps_the_task_code(codex: dict[str, str]) -> None:
    # with its descriptor 1 closed, Python starts with sys.stdout set to None
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("the answer")]), FAKE_EXIT="3")

    done = subprocess.run(
        ["sh", "-c", 'exec "$0" -I "$1" 900 x >&-', sys.executable, str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert done.returncode == 3, done.stderr
    assert [entry["archive"] for entry in calls(env, "archive")] == [[SESSION]]


def test_an_ignored_sigchld_does_not_lose_the_task_code(codex: dict[str, str]) -> None:
    # an ignored SIGCHLD is inherited, and then the kernel reaps the task itself and its code is lost
    env = dict(codex, FAKE_EVENTS=json.dumps([started(), message("the answer")]), FAKE_EXIT="3")

    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "900", "x"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        preexec_fn=lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN),
    )

    assert done.returncode == 3, done.stderr


def test_a_task_that_outlives_its_kill_overshoots_by_a_second_at_most(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, codex: dict[str, str]
) -> None:
    # a process in uninterruptible sleep outlives SIGKILL; here the signals are simply not sent
    monkeypatch.setenv("FAKE_EVENTS", json.dumps([started()]))
    monkeypatch.setenv("FAKE_SLEEP", "60")
    monkeypatch.setenv("FAKE_ARCHIVE_SLEEP", "30")
    tasks: list[subprocess.Popen[str]] = []
    monkeypatch.setattr(module, "signal_group", lambda process, kill: tasks.append(process))

    began = time.monotonic()
    try:
        assert module.main(["1", "x"]) == 124
        took = time.monotonic() - began
    finally:
        for task in tasks[:1]:
            os.killpg(task.pid, signal.SIGKILL)
            task.wait()

    assert took < 1 + module.LEAST + 0.3
