"""Run a Codex task of the review or grill skill with `codex exec`, then move its session to Codex's archive.

    python3 -I codex_task.py SECONDS [--effort LEVEL] (--prompt-file FILE | PROMPT)

Codex runs read-only in the current folder, on the model of its own configuration, at LEVEL of reasoning when one is
given; the prompt goes in on stdin, so no shell quoting or length limit of a command line touches it. The script prints
Codex's final answer on stdout, the errors Codex reports as `[codex] ...` lines and its own notes as `[duck-factory] ...`
lines on stderr, and exits with Codex's exit code: 124 when the task had to be stopped to end within SECONDS, 128 + the
signal when the script was stopped, 127 when there is no `codex` command, 2 when the arguments are wrong. A task stopped
for either reason is stopped with everything it started.

The session id comes from the `thread.started` event of `codex exec --json`, never from the text of the answer, which
may quote any id. Sessions of `codex exec` stay out of the list Codex shows by default; the script archives them all the
same, so that no list or search shows them, and `codex unarchive <id>` brings one back. A failure to archive is a
warning, never a failure of the task. The limit covers stopping the task and archiving its session too: the whole run
ends within it, but for at most a second the archiving is always given.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO

TIMED_OUT = 124
NO_CODEX = 127  # the shell's code for a missing command: `codex exec` itself exits with 1 when its turn fails
LEVEL = re.compile(r"[a-z]+")
SESSION = re.compile(r"[0-9A-Fa-f-]{36}")
GRACE = 5.0  # seconds between asking the task to stop and killing it
ARCHIVING = 15.0  # the longest `codex archive` may take
RESERVE = GRACE + ARCHIVING  # kept from the limit for stopping the task and archiving its session; a quarter at most
LEAST = 1.0  # what the archiving is given however late it starts: the run overshoots its limit by little more
POLL = 0.05  # how often the task is looked at while it runs
LOG_TAIL = 40  # lines of Codex's own log shown when the task failed


def write(stream: IO[str] | None, text: str) -> None:
    """Print without ever failing: a closed or narrow output must not lose the task's code or skip the archiving."""
    if stream is None:  # its descriptor was closed before the start
        return
    try:
        stream.write(text)
        stream.flush()
    except (OSError, ValueError):
        try:  # what is left in the buffer goes nowhere: else Python flushes it at exit, fails again and exits with 120
            os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())
        except (OSError, ValueError):
            pass


def say(text: str) -> None:
    write(sys.stderr, f"[duck-factory] {text}\n")


RECEIVED: list[int] = []  # the stopping signals that came: the wait below stops the task at the first


def remember(signum: int, _frame: object) -> None:
    RECEIVED.append(signum)


def handle_signals() -> None:
    """Remember SIGTERM, SIGINT and SIGHUP instead of dying of them: the task must be stopped and archived first. An
    ignored SIGCHLD, which a parent may hand down, is put back to its default: with it the kernel reaps the task at
    once, and its exit code is lost."""
    if hasattr(signal, "SIGCHLD"):
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    for name in ("SIGTERM", "SIGINT", "SIGHUP"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), remember)
            except (OSError, ValueError):  # not the main thread, or a signal this system does not deliver
                pass


class Events:
    """What the JSON events of `codex exec` say: the session, the final answer, the last progress message, the errors."""

    def __init__(self) -> None:
        self.session: str | None = None
        self.answer: str | None = None
        self.progress: str | None = None
        self.errors: list[str] = []

    def read(self, line: str) -> None:
        try:
            event = json.loads(line)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "thread.started":
            found = event.get("thread_id")
            if self.session is None and isinstance(found, str) and SESSION.fullmatch(found):
                self.session = found
        elif kind == "item.completed":
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                if item.get("phase") in (None, "final_answer"):  # a Codex without phases sends answers only
                    self.answer = item["text"]
                else:  # "commentary": a note on the way, never the answer
                    self.progress = item["text"]
        elif kind == "turn.failed":
            error = event.get("error")
            said = error.get("message") if isinstance(error, dict) else error
            self.errors = [each for each in self.errors if each != f"error: {said}"]  # Codex says it twice
            self.errors.append(f"Turn failed: {said}")
        elif kind == "error":
            self.errors.append(f"error: {event.get('message')}")


def drain(source: IO[str], take: object) -> None:
    """Read the stream to its end whatever happens to a line: a stuck pipe would hang the task until its limit."""
    for line in source:
        try:
            take(line)  # type: ignore[operator]
        except Exception:  # noqa: BLE001, S112 - one bad line must not stop the reading
            continue


def feed(sink: IO[str], prompt: str) -> None:
    try:
        sink.write(prompt)
        sink.close()
    except (OSError, ValueError):  # Codex exited before it read the prompt: its exit code says why
        pass


def signal_group(process: subprocess.Popen[str], kill: bool) -> None:
    """Stop the task and everything it started: its process group, or its process tree on Windows."""
    if os.name == "nt":
        if process.poll() is None:  # a tree is found through a living parent
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, timeout=GRACE, check=False
            )
        return
    try:
        os.killpg(process.pid, signal.SIGKILL if kill else signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def ended(process: subprocess.Popen[str]) -> bool:
    """Whether the task has exited. On Linux its process is left unreaped: while it is, no other process can get its
    number, so its group can still be signalled by it."""
    if not sys.platform.startswith("linux"):  # elsewhere `waitid` with WNOWAIT is not to be relied on
        return process.poll() is not None
    try:
        return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:  # reaped already
        return True


def wait(process: subprocess.Popen[str], until: float, signals: bool = True) -> bool:
    """True once the task has exited; False when the moment `until` came first, or a stopping signal with `signals`."""
    while not (signals and RECEIVED):
        if ended(process):
            return True
        left = until - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(left, POLL))
    return False


def run(command: list[str], prompt: str, deadline: float, reserve: float) -> tuple[int, Events, list[str]]:
    """Codex's exit code, its events and the end of its own log; the task is stopped `reserve` before the deadline."""
    events = Events()
    log: collections.deque[str] = collections.deque(maxlen=LOG_TAIL)
    detached = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    )
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "DUCK_FACTORY_READ_ONLY": "1"},  # the hooks of duck-factory in Codex write nothing then
        **detached,  # type: ignore[arg-type]
    )
    assert process.stdin is not None and process.stdout is not None and process.stderr is not None
    workers = [
        threading.Thread(target=drain, args=(process.stdout, events.read), daemon=True),
        threading.Thread(target=drain, args=(process.stderr, log.append), daemon=True),
        threading.Thread(target=feed, args=(process.stdin, prompt), daemon=True),
    ]
    for each in workers:
        each.start()
    exited = wait(process, deadline - reserve)
    # taken now: a signal that comes while a timed-out task is being stopped does not make it a stop by that signal
    stopped_by = None if exited or not RECEIVED else RECEIVED[0]
    if not exited:
        signal_group(process, kill=False)
        wait(process, time.monotonic() + reserve * GRACE / RESERVE, signals=False)
    signal_group(process, kill=True)  # what the task started may outlive it; its process is not reaped yet
    try:
        status = process.wait(timeout=max(deadline - time.monotonic(), 0))  # an exited task is reaped at once
    except subprocess.TimeoutExpired:  # not even a kill ends it: what it said so far is all there is
        status = None
    if not exited:
        code = TIMED_OUT if stopped_by is None else 128 + stopped_by
    else:
        code = 128 - status if status is not None and status < 0 else status or 0
    for each in workers[:2]:
        each.join(timeout=max(min(GRACE, deadline - time.monotonic()), POLL))
    return code, events, list(log)


def archive(codex: str, session: str, limit: float) -> str | None:
    """None when `codex archive` moved the session, else why it did not."""
    try:
        done = subprocess.run(
            [codex, "archive", session],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=limit,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return str(error) or type(error).__name__
    if done.returncode == 0:
        return None
    lines = (done.stderr or done.stdout or "").strip().splitlines()
    return lines[-1] if lines else f"`codex archive` exited with {done.returncode}"


def positive(text: str) -> float:
    value = float(text)
    if not value > 0:
        raise ValueError(text)
    return value


def arguments(argv: list[str]) -> tuple[float, str | None, str]:
    """The limit, the level and the prompt; a wrong argument ends the script with code 2."""
    parser = argparse.ArgumentParser(prog="codex_task.py", description=(__doc__ or "").split("\n")[0])
    parser.add_argument("seconds", type=positive, help="the limit of the whole run, archiving included")
    parser.add_argument("--effort", help="Codex's level of reasoning: low, medium, high, xhigh")
    parser.add_argument("--prompt-file", type=Path, help="a UTF-8 file with the prompt")
    parser.add_argument("prompt", nargs="?", help="the prompt itself, when there is no --prompt-file")
    given = parser.parse_intermixed_args(argv)  # Python 3.12 takes a prompt after --effort for an extra argument
    if (given.prompt_file is None) == (given.prompt is None):
        parser.error("give either --prompt-file or a prompt")
    if given.effort is not None and not LEVEL.fullmatch(given.effort):
        parser.error(f"--effort takes a level such as medium, not {given.effort!r}")
    if given.prompt is not None:
        return given.seconds, given.effort, given.prompt
    try:
        return given.seconds, given.effort, given.prompt_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        parser.error(f"cannot read {given.prompt_file}: {error}")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    started = time.monotonic()
    limit, level, prompt = arguments(sys.argv[1:] if argv is None else argv)
    codex = shutil.which("codex")  # on Windows the codex.cmd of npm, which a bare "codex" would not start
    if codex is None:
        write(sys.stderr, "no `codex` command here: Codex is not available\n")
        return NO_CODEX
    command = [codex, "exec", "--json", "--sandbox", "read-only", "--skip-git-repo-check", "-C", os.getcwd()]
    if level:
        command += ["-c", f'model_reasoning_effort="{level}"']
    handle_signals()
    deadline = started + limit
    try:
        code, events, log = run([*command, "-"], prompt, deadline, min(RESERVE, limit / 4))
    except OSError as error:
        write(sys.stderr, f"cannot start `codex exec`: {error}\n")
        return NO_CODEX
    # archived before anything is printed: an output nobody reads must not keep the session in the list
    archiving = max(min(ARCHIVING, deadline - time.monotonic()), LEAST)
    reason = None if events.session is None else archive(codex, events.session, archiving)
    if events.answer is not None:
        write(sys.stdout, events.answer if events.answer.endswith("\n") else events.answer + "\n")
    for error in events.errors:
        write(sys.stderr, f"[codex] {error}\n")
    if events.answer is None and events.progress is not None:
        write(sys.stderr, f"[codex] last progress message: {events.progress}\n")
    if code != 0 or events.answer is None:
        write(sys.stderr, "".join(log))
    if code == TIMED_OUT:
        say(f"the Codex task was stopped with everything it started, to end within its limit of {limit:g} s")
    if events.session is None:
        say("Codex named no session: there is nothing to archive")
    elif reason is None:
        say(f"Codex session {events.session} moved to the archive; `codex unarchive {events.session}` brings it back")
    else:
        say(f"Codex session {events.session} stays in Codex's list: {reason}")
    return code


if __name__ == "__main__":
    sys.exit(main())
