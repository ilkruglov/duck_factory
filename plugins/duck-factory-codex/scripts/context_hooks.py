"""Hooks around a compaction: keep the project's active plan and the state of the work from being lost.

A plan written by the grill skill lives in `docs/plans/`; whether git tracks that folder is the project's choice. It
carries a `Status: active` line until the user has accepted the result or the work is dropped.

- PreCompact: what the script prints becomes instructions for the summary. It asks to keep what real sessions
  went back to the transcript for after a compaction, and names the active plans.
- SessionStart after a compaction: what it prints is added to the context. It prints the active plans
  themselves, because the compaction is what loses them; a plan not changed for more than three days is likely left,
  and is only named.
- Any other SessionStart (a new session, a resume): it only names the active plans. A new session may be about
  something else, and a resumed one still has its history: printing the plan on every resume would add a copy.

After a compaction Claude Code brings back the text of a skill cut at about 19,900 characters, from the folder it was
loaded from - which may hold an older version of its plugin - or not at all, and which of these it does cannot be told
from the session's log. The hook reads the log and lists the skills loaded last with their current files, to read in full the
one the work goes on with.

A handoff file written by the handoff skill lives in `.tmp/handoff/` with the same Status line, active until the
work it hands over is finished. The hook only names it, with its date: at the start of a session, so that the user
need not remember the path; after a compaction, so that a session working from it reads its traps and decisions
again; and before a compaction, so that the summary keeps the path.

The script only reads files and never fails the session: on any problem it prints nothing.
"""

from __future__ import annotations

import datetime
import json
import os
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
MAX_SKILLS = 5  # the skills loaded last, newest first: older ones are likely done with
LOADED = "Base directory for this skill: "  # the first line of a skill's text in a session log of Claude Code
TOO_LONG = "Too long to show here: read this file before continuing the work."
UNREADABLE = "Could not be read: it may have been moved or removed."
SKILLS_INTRO = (
    "Skills loaded in this session, newest first. After the compaction their text in your context may be missing, cut "
    "short or from an older version than the file below. Before you go on with work that follows one of them, read its "
    "file in full with Read; skip a skill this work no longer uses. Reading is not a new run of the skill: go on from "
    "where the work stands, and take paths inside the file as relative to its folder. Do not call the Skill tool for "
    "this: it may answer that the skill is already loaded and give no text."
)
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
SUMMARY = """In the summary, also keep the following, each under its own heading; write "none" where there is nothing:
- Exact commands: the full command lines that produced results still in use (builds, renders, exports, deploys) \
and that started what is still running, with ids and paths - word for word, not described.
- Long materials: texts the user pasted, reports of sub-agents and long tool outputs the work still needs - \
for each, the file it is saved in, or a phrase that finds it in the transcript.
- Done, not checked: what was changed or claimed with no test, command or measurement behind it, and how far \
any long pass (a reading, a migration, a batch) has got.
- Waiting on the user: open questions, and what the user has and has not agreed to so far.
- Standing corrections: what the user said about how to work, as rules still in force, in the user's words, \
with how many times each had to be repeated."""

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
            return out
        largest = max(shown, key=lambda n: (weight(bodies[n]), n))  # of two equal plans the older, later in the list
        bodies[largest], whole[largest] = TOO_LONG, False


def age(changed: float) -> tuple[datetime.date, int]:
    """The day of the last change and how many calendar days ago it was."""
    today = datetime.date.today()
    day = min(datetime.date.fromtimestamp(changed), today)  # a clock ahead of this one is not the future
    return day, (today - day).days


def when(changed: float, what: str = "changed") -> str:
    day, days = age(changed)
    return f"last {what} {day.isoformat()}, " + (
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
    return "\n".join(out) + "\n"


def moment(stamp: object) -> float:
    """The time of a log line, or 0 when it has none Python can read or turn into a day."""
    try:
        at = datetime.datetime.fromisoformat(stamp).timestamp() if isinstance(stamp, str) and stamp else 0.0
        datetime.date.fromtimestamp(at)  # a time at the edge of the range has no day here; before 1970 on Windows
    except (ValueError, OverflowError, OSError):
        return 0.0
    return at


def in_cache(folder: Path, cache: Path) -> tuple[str, str, Path] | None:
    """For a skill of a plugin in Claude Code's cache: the market, the plugin and the skill's place inside the version."""
    try:
        parts = folder.relative_to(cache).parts
    except ValueError:
        return None
    return (parts[0], parts[1], Path(*parts[3:])) if len(parts) >= 3 else None


def skill_calls(log: Path, cache: Path) -> list[tuple[str, Path, float]]:
    """The skills loaded in a session of Claude Code, the newest first, one per skill: its name, the folder it was
    loaded from and when. A skill's text is a line of Claude Code's own (isMeta) that starts with LOADED: after a Skill
    call or a slash command; a message that only quotes such a text is not one."""
    names: dict[str, str] = {}
    found: dict[str, tuple[str, Path, float]] = {}
    loaded = LOADED.encode()
    with log.open("rb") as file:
        for raw in file:
            if b'"Skill"' not in raw and loaded not in raw:
                continue  # most lines of a long session: skipped without being parsed
            try:
                line = json.loads(raw)
                content = line["message"]["content"]
                parts = content if isinstance(content, list) else [{"type": "text", "text": content}]
                for part in parts:
                    if not isinstance(part, dict):
                        continue
                    if (
                        part.get("type") == "tool_use"
                        and part.get("name") == "Skill"
                        and isinstance(part.get("id"), str)
                    ):
                        names[part["id"]] = str(part["input"]["skill"])
                    text = part.get("text")
                    if line.get("type") != "user" or line.get("isMeta") is not True or not isinstance(text, str):
                        continue
                    if not text.startswith(LOADED):
                        continue
                    folder = Path(text[len(LOADED) :].split("\n", 1)[0].strip())
                    plugin = in_cache(folder, cache)
                    named = f"{plugin[1]}:{plugin[2].name or plugin[1]}" if plugin else folder.name
                    key = f"{plugin[0]}/{plugin[1]}/{plugin[2].as_posix()}" if plugin else str(folder)  # any version
                    found.pop(key, None)  # a later load of the same skill moves it to the end
                    call = line.get("sourceToolUseID")
                    name = names.get(call, "") if isinstance(call, str) else ""
                    found[key] = (name or named, folder, moment(line.get("timestamp")))
            except (ValueError, LookupError, TypeError, AttributeError):
                continue  # a line of another shape: not a call or a skill's text this hook knows
    return list(reversed(found.values()))


def install_for(installs: object, cwd: Path) -> Path | None:
    """The folder of the plugin this project uses: its own install (local or project scope) before the user's."""
    best, depth = None, -1
    for entry in installs if isinstance(installs, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("installPath"), str):
            continue
        project = entry.get("projectPath")
        if project and not (isinstance(project, str) and cwd.is_relative_to(project)):
            continue  # another project's install
        rank = len(Path(project).parts) if project else 0
        if rank > depth:
            best, depth = Path(entry["installPath"]), rank
    return best


def current_folder(folder: Path, cache: Path, plugins: dict, cwd: Path) -> Path:
    """Where the skill lives now: a plugin's skill in the version of its plugin this project uses, any other where it
    was."""
    found = in_cache(folder, cache)
    install = install_for(plugins.get(f"{found[1]}@{found[0]}"), cwd) if found else None
    return install / found[2] if found and install else folder


def skills_to_reread(log: Path, cwd: Path, room: int) -> str:
    """The skills loaded last, up to MAX_SKILLS that still have a file, each with its current file; with the intro they
    take at most `room` by `weight()`, the newest first."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    cache = home / "plugins" / "cache"
    try:
        plugins = json.loads((home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8")).get(
            "plugins", {}
        )
    except (OSError, ValueError, AttributeError):
        plugins = {}
    if not isinstance(plugins, dict):
        plugins = {}
    out = [SKILLS_INTRO]
    for name, folder, at in skill_calls(log, cache):
        path = current_folder(folder, cache, plugins, cwd) / "SKILL.md"
        try:
            size = len(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):  # removed, never on this disk, or no path a file can have: nothing to read
            continue
        line = f"- {name}: {path} ({size} characters" + (f", {when(at, 'loaded')})" if at else ")")
        if weight("\n".join([*out, line]) + "\n") > room:
            break  # very long paths: an older skill gives way, and the plans keep their room
        out.append(line)
        if len(out) > MAX_SKILLS:
            break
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
        out = in_full(recent, tail) if recent else tail
        # The skills come last, in the room the rest leaves: a plan never gives way to them. 2: the line break before.
        room = min(2 * LIMIT // 4, 2 * LIMIT - weight(out) - (2 if out else 0))
        log = event.get("transcript_path")
        try:
            transcript = Path(log) if log else None
            skills = skills_to_reread(transcript, cwd, room) if transcript and transcript.is_file() else ""
        except Exception:  # noqa: BLE001 - a log the hook cannot read must not take the plans with it
            skills = ""
        emit("\n".join(part for part in (out, skills) if part))
    except Exception:  # noqa: BLE001 - a reminder must never break a compaction or the start of a session
        return


if __name__ == "__main__":
    main()
