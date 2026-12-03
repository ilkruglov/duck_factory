"""Hooks of the docs skill: a rule left untouched after its code changed, and a plan just closed.

- PreToolUse: before an edit of a plan in docs/plans, remember its Status - for a move, the Status at its old path -
  so that PostToolUse can tell a plan just closed from an edit of a plan closed long ago.
- PostToolUse: remember the files edited in this session (Edit and Write in Claude Code, apply_patch in Codex, a
  deleted file and the old path of a moved one included; an edit through the shell is not seen). When a plan has just
  become done, tell the agent to record its important decisions in docs/decisions.md; without the PreToolUse of the
  same call there is no transition to see, and nothing is said.
- Stop: when code covered by the `paths:` of a rule in .claude/rules was edited in this session and the rule was
  not, continue the turn once, with every such rule in one message; each rule is asked about once per session, and
  a turn that a Stop hook already continued is not continued again. `paths:` is matched as Claude Code matches it.

The state of a session is a log in the user's cache folder, not in the project: one line appended per event, so that
hooks of parallel calls never overwrite each other. Standard library only; on any error the hook exits 0.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import sys
import time
import warnings
from collections.abc import Iterator
from pathlib import Path

STATUS = re.compile(r"^(?:Status:|\*\*Status:\*\*|__Status:__)\s*(?P<value>[A-Za-z]+)(?![\w-])", re.IGNORECASE)
PATCH_FILE = re.compile(r"^\*\*\* (Add File|Update File|Move to|Delete File): (.+?)\s*$", re.MULTILINE)
KEEP_SECONDS = 2 * 86400
BRACE_BUDGET = 1000  # expanded patterns per rule, as in Claude Code
PLAN_CLOSED = (
    "You closed the plan {plan} (Status: done). Record in docs/decisions.md the decisions of this plan that meet all "
    "three: hard to reverse, surprising without context, the result of a real trade-off - usually none or one; the "
    "rest stay in the plan. When a new entry replaces an old one, move the old one to docs/decisions-archive.md with "
    "the date it ended and a link to the new one. Name in your report what you recorded."
)


# --- the log of a session ------------------------------------------------------------------------------------------


class Log:
    def __init__(self, session: str) -> None:
        base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
        folder = Path(base) / "duck-factory" / "docs-hooks"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.jsonl"):  # sessions left behind
            try:
                if time.time() - old.stat().st_mtime > KEEP_SECONDS:
                    old.unlink()
            except OSError:
                pass  # another hook removed it first
        self.path = folder / (re.sub(r"[^\w.-]", "_", session) + ".jsonl")
        self.edited: dict[str, None] = {}
        self.warned: set[str] = set()
        self.before: dict[str, str | None] = {}  # None: a plan without a Status line
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # a line another hook is still writing
            if "edited" in entry:
                self.edited[entry["edited"]] = None
            elif "warned" in entry:
                self.warned.add(entry["warned"])
            elif "before" in entry:
                self.before[entry["before"]] = entry["status"]

    def append(self, entries: list[dict]) -> None:
        if entries:  # one write with O_APPEND: lines of parallel hooks do not interleave
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, "".join(json.dumps(e) + "\n" for e in entries).encode("utf-8"))
            finally:
                os.close(fd)


# --- files and plans -----------------------------------------------------------------------------------------------


def repository(cwd: Path) -> Path:
    return next((p for p in [cwd, *cwd.parents] if (p / ".git").exists()), cwd)


def relative(path: Path, root: Path) -> str | None:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return None


def status(path: Path) -> str | None:
    try:
        lines = [
            line for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:40] if line.strip()
        ]
    except OSError:
        return None
    if lines and lines[0].lstrip().startswith("#"):
        lines = lines[1:]
    found = STATUS.match(lines[0]) if lines else None
    return found.group("value").lower() if found else None


def is_plan(path: Path) -> bool:
    return path.suffix == ".md" and path.parent.name == "plans" and path.parent.parent.name == "docs"


def changes(data: dict, cwd: Path) -> list[tuple[Path | None, Path | None]]:
    """The files of an edit as (path after, path before): (new, None) added, (None, old) deleted, (new, old) moved."""
    tool_input = data.get("tool_input") or {}
    file_path = tool_input.get("file_path")
    if isinstance(file_path, str) and file_path:
        path = Path(os.path.abspath(cwd / file_path))
        return [(path, path)]
    command = tool_input.get("command")
    if data.get("tool_name") != "apply_patch" or not isinstance(command, str) or "*** Begin Patch" not in command:
        return []
    out: list[tuple[Path | None, Path | None]] = []
    last = ""
    for kind, name in PATCH_FILE.findall(command):
        path = Path(os.path.abspath(cwd / name))
        if kind == "Move to":
            if last == "Update File" and out:  # in the patch grammar a move belongs to the update before it
                out[-1] = (path, out[-1][1])
        elif kind == "Delete File":
            out.append((None, path))
        else:
            out.append((path, path if kind == "Update File" else None))
        last = kind
    return out


# --- the paths of a rule, as Claude Code reads them ----------------------------------------------------------------


def scalar(value: str) -> str:
    """A YAML scalar: the text inside its quotes, or the text before a comment."""
    value = value.strip()
    if value[:1] in ("'", '"'):
        end = value.find(value[0], 1)
        return value[1:end] if end > 0 else value[1:]
    return re.split(r"\s+#", value, maxsplit=1)[0].strip()


def split(value: str) -> list[str]:
    """A comma-separated list, the commas of `{a,b}` kept."""
    return [part for part in re.split(r",\s*(?![^{]*})", value) if part.strip()]


def frontmatter_paths(rule: Path) -> list[str]:
    """`paths:` of a rule - Claude Code reads no other key: a YAML list, an inline list or a comma-separated string."""
    lines = rule.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    found: list[str] = []
    listing = False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key = re.match(r"^paths:(.*)$", line)
        if key:
            value = key.group(1).strip()
            listing = not value or value.startswith("#")
            if value.startswith("["):
                found += [scalar(p) for p in split(value[1 : value.rfind("]")])]
            elif not listing:
                found += [p.strip() for p in split(scalar(value))]
            continue
        item = re.match(r"^\s*-\s+(.*)$", line)
        if listing and item:
            found.append(scalar(item.group(1)))
        elif listing and line.strip() and not line.lstrip().startswith("#"):
            listing = line.startswith((" ", "\t"))  # a key at the top level ends the list
    return [p for p in found if p]


def expansions(pattern: str) -> Iterator[str]:
    """`a/{b,c}/*.{ts,tsx}` -> every combination."""
    found = re.search(r"\{([^{}]*)\}", pattern)
    if not found:
        yield pattern
        return
    head, tail = pattern[: found.start()], pattern[found.end() :]
    for part in found.group(1).split(","):
        yield from expansions(head + part + tail)


def to_regex(pattern: str) -> re.Pattern[str] | None:
    """A glob as the table of Claude Code reads it: with no slash it matches at any depth, `/x` only at the base."""
    anchored = pattern.startswith("/") or "/" in pattern.rstrip("/")
    body = pattern.lstrip("/")
    out, i = ("" if anchored else "(?:.*/)?"), 0
    while i < len(body):
        if body.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif body.startswith("**", i):
            out, i = out + ".*", i + 2
        elif body[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif body[i] == "?":
            out, i = out + "[^/]", i + 1
        elif body[i] == "[":
            end = body.find("]", i + 2)
            if end < 0:
                return None  # not a bracket expression: the pattern matches nothing
            inner = body[i + 1 : end]
            negated = inner[:1] in ("!", "^")
            inner = (inner[1:] if negated else inner).replace("\\", "\\\\").replace("[", "\\[")
            out, i = out + "[" + ("^" if negated else "") + inner + "]", end + 1
        else:
            out, i = out + re.escape(body[i]), i + 1
    try:
        with warnings.catch_warnings():  # [a--b] warns of a future set syntax; a hook prints nothing to stderr
            warnings.simplefilter("ignore")
            return re.compile(out + "$")
    except re.error:
        return None  # a bracket Python cannot read, such as [z-a]: the pattern matches nothing


def patterns(rule: Path) -> list[re.Pattern[str]]:
    globs: list[str] = []
    budget = BRACE_BUDGET
    for pattern in frontmatter_paths(rule):
        if "{" not in pattern:
            globs.append(pattern)
            continue
        expanded = list(itertools.islice(expansions(pattern), budget + 1))
        if len(expanded) > budget:
            continue  # over the budget: Claude Code uses it as written, and its literal braces match no file
        budget -= len(expanded)
        globs += expanded
    return [regex for regex in map(to_regex, globs) if regex is not None]


# --- events -------------------------------------------------------------------------------------------------------


def on_tool(data: dict, event: str, cwd: Path, log: Log) -> str | None:
    call = str(data.get("tool_use_id") or "")
    entries: list[dict] = []
    notes = []
    for after, before in changes(data, cwd):
        if event == "PreToolUse":
            if after is not None and is_plan(after):
                was = status(before) if before is not None and before.is_file() else "new"
                entries.append({"before": f"{call}\0{after}", "status": was})
            continue
        entries += [{"edited": p} for p in dict.fromkeys(str(p) for p in (after, before) if p is not None)]
        if after is None or not is_plan(after):
            continue
        # A missing snapshot of this call counts as done: no transition to see. None and "unseen" are real statuses.
        if log.before.get(f"{call}\0{after}", "done") != "done" and status(after) == "done":
            notes.append(PLAN_CLOSED.format(plan=relative(after, repository(cwd)) or after))
    log.append(entries)
    return "\n\n".join(notes) or None


def on_stop(data: dict, cwd: Path, log: Log) -> str | None:
    if data.get("stop_hook_active"):
        return None
    root = repository(cwd)
    touched = [rel for rel in (relative(Path(name), root) for name in log.edited) if rel is not None]
    if not touched:
        return None
    forgotten: dict[str, list[str]] = {}
    for rule in sorted((root / ".claude" / "rules").rglob("*.md")):
        key = os.path.abspath(rule)
        if key in log.edited or key in log.warned:
            continue
        try:
            compiled = patterns(rule)
        except OSError:
            continue  # one rule that cannot be read silences no other
        for rel in touched:
            if any(regex.match(rel) for regex in compiled):
                forgotten.setdefault(key, []).append(rel)
    if not forgotten:
        return None
    log.append([{"warned": key} for key in forgotten])
    lines = [f"- {relative(Path(key), root)}: you changed {', '.join(files)}" for key, files in forgotten.items()]
    return (
        "These rules describe code you changed in this session, and the rules were not touched:\n"
        + "\n".join(lines)
        + "\nCheck that each rule still says what the code does now. Fix it in this change, or say in one line that "
        "it needs no change. Each rule is asked about once per session."
    )


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))  # UTF-8 whatever the console's encoding
    except ValueError:
        return 0
    if not isinstance(data, dict):
        return 0
    event = data.get("hook_event_name")
    if event not in ("PreToolUse", "PostToolUse", "Stop"):
        return 0
    cwd = Path(os.path.abspath(data.get("cwd") or os.getcwd()))
    log = Log(str(data.get("session_id") or "default"))
    if event == "Stop":
        reason = on_stop(data, cwd, log)
        if reason:
            print(json.dumps({"decision": "block", "reason": reason}))
        return 0
    note = on_tool(data, event, cwd, log)
    if note:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - a reminder must never break an edit or the end of a turn
        sys.exit(0)
