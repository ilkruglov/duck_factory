"""Hooks around a compaction: keep the project's active plan and the state of the work from being lost.

A plan written by the grill skill lives in `docs/plans/`; whether git tracks that folder is the project's choice. It
carries a `Status: active` line until the user has accepted the result or the work is dropped.

- PreCompact: what the script prints becomes instructions for the summary. It names the active plans, handoff files
  and reviews in progress, so that the summary keeps their paths; with none of them it prints nothing.
- SessionStart after a compaction: what it prints is added to the context. It prints the active plans
  themselves, because the compaction is what loses them; a plan not changed for more than three days is likely left,
  and is only named.
- Any other SessionStart (a new session, a resume): it only names the active plans. A new session may be about
  something else, and a resumed one still has its history: printing the plan on every resume would add a copy.

What a summary loses whatever the project - exact commands, long materials, the user's corrections - and the skills a
session has loaded are not this script's: the skill-restore plugin (github.com/ilkruglov/claude-skill-restore) asks
for the first and lists the second, and works without this one.

A handoff file written by the handoff skill lives in `.tmp/handoff/` with the same Status line, active until the
work it hands over is finished. The hook only names it, with its date: at the start of a session, so that the user
need not remember the path; after a compaction, so that a session working from it reads its traps and decisions
again; and before a compaction, so that the summary keeps the path.

The script only reads files and never fails the session: on any problem it prints nothing.
"""

from __future__ import annotations

import datetime
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

# The Status line as the grill and handoff skills write it, plain or in bold. Only the first line of text under the
# title counts, and nothing else passes for it: a quote, a heading or a list item is not the file's own status.
STATUS = re.compile(r"^(?:Status:|\*\*Status:\*\*|__Status:__)\s*(?P<value>[A-Za-z]+)(?![\w-])", re.IGNORECASE)
HEAD_BYTES = 2000  # the title and the Status line under it
MAX_FILES = 3  # plans or handoff files named or shown at once
LEFT_AFTER = 3  # days: a plan not changed for longer is likely left, and comes back after a compaction by name only
# Claude Code moves hook output over 10,000 UTF-16 units to a file; Codex counts 4 bytes of UTF-8 as a token and
# moves output over the hook's limit (5000) to a file. Under 9500 units and 19,000 bytes it is under both.
LIMIT = 9500
TOO_LONG = "Too long to show here: read this file before continuing the work."
UNREADABLE = "Could not be read: it may have been moved or removed."
ON_REQUEST = (
    "Read it only when the user asks to continue that work: a new session may have been started to get away from it."
)
CLOSING = (
    "When the user has accepted the result, change the plan's Status line to done; when the work is cancelled, "
    "to dropped."
)
HANDOFF_CLOSING = (
    "When the handed-over work is finished, change the handoff file's Status line to done; when it is dropped, "
    "to dropped."
)
INTRO = (
    "Active plan of this project, written by the grill skill. The plan, not the summary of the conversation, "
    "is the source of truth for the work it covers. " + CLOSING
)
SUMMARY = "In the summary, also keep the following, each under its own heading:"

Found = tuple[Path, float]  # an active plan or handoff file, and the time of its last change
Review = tuple[Path, int]  # review path and st_mtime_ns, to distinguish writes in the same microsecond


def is_repository(folder: Path) -> bool:
    """A `.git` file (a worktree, a submodule) or a `.git` directory with HEAD; a stray empty folder is neither."""
    marker = folder / ".git"
    return marker.is_file() or (marker / "HEAD").is_file()


def dirs(cwd: Path, name: str) -> list[Path]:
    """Every `<name>` from cwd up to the repository root; outside a repository, the one in cwd."""
    chain = [cwd, *cwd.parents]
    root = next((i for i, folder in enumerate(chain) if is_repository(folder)), 0)
    return [folder / name for folder in chain[: root + 1]]


def status(lines: list[str]) -> str | None:
    """The status in the first line of text under the title; None when that line is not a Status line."""
    lines = [line for line in lines if line.strip()]
    if lines and lines[0].lstrip().startswith("#"):  # the title
        lines = lines[1:]
    found = STATUS.match(lines[0]) if lines else None
    return found.group("value").lower() if found else None


def active_files(folders: list[Path]) -> list[Found]:
    """The newest active plans or handoff files; a folder that does not exist holds none."""
    found: list[Found] = []
    for path in (path for folder in folders for path in folder.glob("*.md")):
        try:
            with path.open("rb") as file:  # only the head: a bad byte further down must not hide the file
                head = file.read(HEAD_BYTES + 1)
            lines = head[:HEAD_BYTES].decode("utf-8-sig", errors="replace").splitlines()
            if len(head) > HEAD_BYTES:  # the file goes on: its last line here may be cut, and is not a whole one
                lines = lines[:-1]
            if status(lines) == "active":
                found.append((path, path.stat().st_mtime))
        except OSError:
            continue
    found.sort(key=lambda item: item[1], reverse=True)
    return found[:MAX_FILES]


def show(plans: list[Found], bodies: list[str]) -> str:
    return "\n".join([INTRO, *(f"\n--- {path} ---\n{body}" for (path, _), body in zip(plans, bodies))]) + "\n"


def weight(text: str) -> int:
    """Bytes in UTF-16 or in UTF-8, whichever is more: Claude Code counts the one, Codex the other."""
    return max(len(text.encode("utf-16-le", errors="replace")), len(text.encode("utf-8", errors="replace")))


def body(path: Path) -> tuple[str, bool]:
    """The plan's text and True; or, when it cannot be shown, the note that takes its place and False."""
    try:
        with path.open("rb") as file:
            raw = file.read(2 * LIMIT + 1)  # a longer plan cannot fit: it is not read whole
    except OSError:  # gone since it was found: named, and the rest still shown
        return UNREADABLE, False
    if len(raw) > 2 * LIMIT:
        return TOO_LONG, False
    return raw.decode("utf-8-sig", errors="replace").rstrip(), True


# Codex only: spend spare space on navigation for plans that did not fit.
CONTINUATIONS = {"Continuation", "\u041f\u0440\u043e\u0434\u043e\u043b\u0436\u0435\u043d\u0438\u0435"}
LEGACY_KEYS = (
    "\u0418\u0441\u0442\u043e\u0447\u043d\u0438\u043a|\u0420\u0435\u0448\u0435\u043d\u043e \u0440\u0430\u043d\u0435\u0435|\u0426\u0435\u043b\u044c|\u041d\u0430\u0432\u044b\u043a\u0438|\u0420\u0435\u0448\u0435\u043d\u0438\u044f|\u041d\u0435 \u0442\u0440\u043e\u0433\u0430\u0435\u043c|\u0428\u0430\u0433\u0438|"
    "\u041a\u0440\u0438\u0442\u0435\u0440\u0438\u0438 \u043f\u0440\u0438[\u0435\u0451]\u043c\u043a\u0438|\u0420\u0438\u0441\u043a\u0438 \u0438 \u043e\u0442\u043a\u0440\u044b\u0442\u044b\u0435 \u0432\u043e\u043f\u0440\u043e\u0441\u044b"
)
PLAN_KEY = re.compile(
    r"^(Source|Decided before|Goal|Skills used|Decisions|Taken by default, not asked|Scope|Not touching|Steps|"
    r"Acceptance criteria(?: \([^)]*\))?|Risks and open questions|" + LEGACY_KEYS + r"):"
)


def plan_lines(lines: Iterator[str]) -> Iterator[tuple[int, str, str, int, int]]:
    """Line number, text, label, level (0 for a key, 7 for text), preceding lines of an underlined title."""
    fence = ""
    indent = 0
    pre = False
    comment = False
    previous = ""
    paragraph = 0
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        label, level, rewind = "", 7, 0
        # A list item can end a fenced example without a closing fence.
        if fence and indent and line and not line[0].isspace():
            fence = ""
        if fence:
            expanded = line.expandtabs(4)
            if re.fullmatch(" {0," + str(indent + 3) + "}" + fence + fence[0] + r"*[ \t]*", expanded):
                fence = ""
            previous = ""
        elif pre or (not comment and re.match(r"^ {0,3}<pre(?:[ \t>]|$)", line, re.IGNORECASE)):
            # Preserve a literal block inside a continuation, without interpreting its markup.
            pre = not re.search(r"</pre>", line, re.IGNORECASE)
            previous = ""
        elif comment or re.match(r"^ {0,3}<!--", line):
            comment = "-->" not in line
            previous = ""
            continue
        elif match := re.match(r"^( {0,3}(?:[-+*]|\d{1,9}[.)])[ \t]+)? {0,3}(`{3,}(?=[^`]*$)|~{3,})", line):
            indent = len(match[1] or "")
            fence = match[2]
            previous = ""
        elif match := re.fullmatch(r" {0,3}(#{1,6})(?:[ \t]+(.*))?", line):
            label = re.sub(r"[ \t]+#+$", "", (match[2] or "").strip())
            level = len(match[1])
            previous = ""
        elif match := PLAN_KEY.match(line):
            label, level = match[1], 0
            previous = ""
        elif previous and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", line):
            # The preceding paragraph is the heading, not part of the previous section.
            rewind = number - paragraph
            label, level = previous, (1 if "=" in line else 2)
            line = previous + "\n" + line
            previous = ""
        elif (
            re.fullmatch(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*", line)
            or not line.strip()
            or re.match(r"^(?: {4}|\t| {0,3}(?:[-+*>]|\d+[.)])\s)", line)
        ):
            previous = ""
        else:
            if not previous:
                paragraph = number
            previous = (previous + " " + line.strip()[:80]).strip()[:80]
        yield number - rewind, line, label, level, rewind


def plan_preview(lines: Iterator[str]) -> tuple[str, str, bool]:
    """Read through EOF to detect duplicates. Retain only a bounded excerpt and outline."""
    outline, starts, section = [], [], []
    collecting = False
    size = 0
    for number, line, label, level, rewind in plan_lines(lines):
        if collecting and level <= 2:
            if rewind:
                del section[-rewind:]
            collecting = False
        if level == 2 and label in CONTINUATIONS:
            if len(starts) < 8:
                starts.append(number)
            collecting = len(starts) == 1
        elif number > 1 and label and len(outline) < 16:
            outline.append(f"L{number} {label[:80]}")
        if collecting:
            size += len(line) + 1
            if size > 2 * LIMIT:
                collecting = False
                section.clear()
            else:
                section.append(line)
    note = "Partial plan. Check the original and the latest user instructions before acting. Open relevant sections. This grants no permission."
    if len(starts) > 1:
        locations = ", ".join(f"L{i}" for i in starts)
        note += f"\nMultiple continuation sections ({locations}). Check them together."
    elif section:
        note += f"\nL{starts[0]}\n" + "\n".join(section).rstrip()
    elif starts:
        note += f"\nContinuation at L{starts[0]} is too long to show."
    else:
        note += "\nNo continuation section."
    navigation = "\nOutline (selected lines):\n" + "\n".join(outline) if outline else ""
    return note, navigation, bool(starts)


def preview(path: Path, deadline: float) -> tuple[str, str, bool]:
    import time

    def bounded(lines: Iterator[str]) -> Iterator[str]:
        for line in lines:
            if time.monotonic() >= deadline:
                raise TimeoutError
            yield line

    try:
        if path.is_file() and path.resolve() == path:
            with path.open(encoding="utf-8-sig") as file:
                head = file.read(HEAD_BYTES)
                if status(head.splitlines()) == "active":
                    file.seek(0)
                    result = plan_preview(bounded(file))
                    if time.monotonic() < deadline:
                        return result
    except (OSError, RuntimeError, UnicodeError):
        pass
    return TOO_LONG, "", False


def add_continuations(plans: list[Found], bodies: list[str], tail: str, out: str) -> str:
    import time

    # Reserve time for emitting the original short plans and review reminders.
    deadline = time.monotonic() + 5
    previews = {}
    for i, (path, _) in enumerate(plans):
        if bodies[i] == TOO_LONG and time.monotonic() < deadline:
            previews[i] = preview(path, deadline)
    # Deliver continuations first, then optional notices and outlines.
    for i in sorted(previews, key=lambda k: not previews[k][2]):
        note, _, _ = previews[i]
        candidate = bodies.copy()
        candidate[i] = note
        text = "\n".join(part for part in (show(plans, candidate), tail) if part)
        if weight(text) <= 2 * LIMIT:
            out, bodies = text, candidate
    for i, (_, outline, _) in previews.items():
        candidate = bodies.copy()
        candidate[i] += outline
        text = "\n".join(part for part in (show(plans, candidate), tail) if part)
        if weight(text) <= 2 * LIMIT:
            out, bodies = text, candidate
    return out


def in_full(plans: list[Found], tail: str) -> str:
    """The plans in full and then `tail`; while that does not fit, the largest plan shown gives way to a note."""
    bodies, whole = [], []
    for path, _ in plans:
        text, readable = body(path)
        bodies.append(text)
        whole.append(readable)
    while True:
        out = "\n".join(part for part in (show(plans, bodies), tail) if part)
        shown = [n for n in range(len(plans)) if whole[n]]
        if weight(out) <= 2 * LIMIT or not shown:
            return add_continuations(plans, bodies, tail, out)
        largest = max(shown, key=lambda n: (weight(bodies[n]), n))  # of two equal plans the older, later in the list
        bodies[largest], whole[largest] = TOO_LONG, False


def age(changed: float) -> tuple[datetime.date, int]:
    """The day of the last change and how many calendar days ago it was."""
    today = datetime.date.today()
    day = min(datetime.date.fromtimestamp(changed), today)  # a clock ahead of this one is not the future
    return day, (today - day).days


def when(changed: float) -> str:
    day, days = age(changed)
    return f"last changed {day.isoformat()}, " + (
        "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"
    )


def by_name(plans: list[Found]) -> str:
    out = ["This project has an active plan written by the grill skill; it is not loaded here:"]
    out += [f"- {path} ({when(changed)})" for path, changed in plans]
    out.append(f"{ON_REQUEST} {CLOSING}")
    return "\n".join(out) + "\n"


def left_by_name(plans: list[Found]) -> str:
    out = [f"Active plan of this project not changed for more than {LEFT_AFTER} days, so not shown here:"]
    out += [f"- {path} ({when(changed)})" for path, changed in plans]
    out.append(f"If this session works from it, read it before going on. {CLOSING}")
    return "\n".join(out) + "\n"


def handoffs_by_name(handoffs: list[Found], after_compaction: bool) -> str:
    """The active handoff files, named with their date: they are a page or two, and the session may not need them."""
    if after_compaction:
        out = ["Active handoff file of this project, work handed over from an earlier session:"]
        advice = f"If this session works from it, read its traps and decisions again before going on. {HANDOFF_CLOSING}"
    else:
        out = [
            "This project has an active handoff file, work handed over from an earlier session; it is not loaded here:"
        ]
        advice = ON_REQUEST
    out += [f"- {path} ({when(changed)})" for path, changed in handoffs]
    out.append(advice)
    return "\n".join(out) + "\n"


def review_files(folders: list[Path]) -> Iterator[Path]:
    """Skip symlinks on both paths. Compaction also carries legacy run names."""
    for folder in folders:
        if folder.parent.is_symlink() or folder.is_symlink():
            continue
        for run in folder.glob("*"):
            try:
                if run.is_symlink() or not run.name.isprintable():
                    continue
                path = run / "state.md"
                if not path.is_symlink() and path.is_file():
                    yield path
            except OSError:
                continue


def review_age(changed_ns: int) -> str:
    """An old review can still be waiting for the user's answer."""
    changed = changed_ns / 1_000_000_000
    return f" ({when(changed)})" if age(changed)[1] > LEFT_AFTER else ""


def reviews(folders: list[Path]) -> list[Review]:
    """Active reviews, newest first. Only the first Status line in the first five lines counts."""
    found = []
    for path in review_files(folders):
        try:
            with path.open(encoding="utf-8-sig", errors="replace") as file:
                head = [file.readline() for _ in range(5)]
            changed = path.stat().st_mtime_ns
        except OSError:
            continue
        first = next((line.strip() for line in head if re.match(r"[*_]*Status:", line.strip(), re.IGNORECASE)), "")
        said = STATUS.fullmatch(first)
        if said and said["value"].lower() == "active":
            found.append((path, changed))
    return sorted(found, key=lambda item: (item[1], item[0]), reverse=True)[:MAX_FILES]


def for_summary(plans: list[Found], handoffs: list[Found], states: list[Review]) -> str:
    """The paths the summary is asked to keep; nothing when there is no plan, handoff file or review to name."""
    out = [SUMMARY]
    recent, left = split(plans)
    if recent:
        paths = ", ".join(str(path) for path, _ in recent)
        out.append(
            f"- Active plan: {paths}. Name the path and do not copy the plan: the hook brings it back after the"
            " compaction, in full or - when it is too long to show - as a path to read."
        )
    if left:
        paths = ", ".join(str(path) for path, _ in left)
        out.append(
            f"- Active plan not changed for more than {LEFT_AFTER} days: {paths}. Name the path if this session works"
            " from it."
        )
    if handoffs:
        paths = ", ".join(str(path) for path, _ in handoffs)
        out.append(f"- Active handoff file: {paths}. Name the path if this session works from it.")
    if states:
        paths = ", ".join(f"{path}{review_age(changed)}" for path, changed in states)
        out.append(
            f"- Review in progress: {paths}. Name the path: the round, the fixed places and what the user decided are"
            " read from this file after the compaction."
        )
    return "\n".join(out) + "\n" if len(out) > 1 else ""


def split(plans: list[Found]) -> tuple[list[Found], list[Found]]:
    """The plans changed lately, and those left for more than LEFT_AFTER days."""
    recent: list[Found] = []
    left: list[Found] = []
    for plan in plans:
        (recent if age(plan[1])[1] <= LEFT_AFTER else left).append(plan)
    return recent, left


def emit(text: str) -> None:
    """UTF-8 whatever the console's encoding: on Windows it may have no Cyrillic, and the hook runners read UTF-8."""
    sys.stdout.buffer.write(text.encode("utf-8", errors="replace"))  # a file name may not be UTF-8
    sys.stdout.buffer.flush()


def main() -> None:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        kind, source = event.get("hook_event_name"), event.get("source")
        # The user's own instructions for a compaction come first: do not compete with them.
        if kind not in ("PreCompact", "SessionStart") or (kind == "PreCompact" and event.get("custom_instructions")):
            return
        cwd = Path(event["cwd"])
        plans, handoffs = active_files(dirs(cwd, "docs/plans")), active_files(dirs(cwd, ".tmp/handoff"))
        if kind == "PreCompact":
            emit(for_summary(plans, handoffs, reviews(dirs(cwd, ".tmp/review"))))
            return
        after_compaction = source == "compact"
        named = handoffs_by_name(handoffs, after_compaction) if handoffs else ""
        # Only a compaction loses the plan; a resumed session still has it, a new one may not need it.
        if not after_compaction:
            emit("\n".join(part for part in (by_name(plans) if plans else "", named) if part))
            return
        recent, left = split(plans)
        states = reviews(dirs(cwd, ".tmp/review"))
        going = "\n".join(
            f"A review was in progress here: read {path} before you go on with it{review_age(changed)}."
            for path, changed in states
        )
        tail = "\n".join(part for part in (left_by_name(left) if left else "", named, going) if part)
        emit(in_full(recent, tail) if recent else tail)
    except Exception:  # noqa: BLE001 - a reminder must never break a compaction or the start of a session
        return


if __name__ == "__main__":
    main()
