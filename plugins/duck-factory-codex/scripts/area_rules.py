"""Codex entry point for local project rules and documentation reminders."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shlex
import sqlite3
import sys
import time
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_changes
import docs_hooks as docs
import project_skills

BUDGET = 64 * 1024
RECENT = 32
READERS = {"cat", "head", "tail", "sed", "rg", "grep", "nl", "less", "more", "bat", "wc", "Get-Content"}

LENGTH_OPTIONS = {"-n", "-c", "--lines", "--bytes"}
SEARCH_OPTIONS = {"-A", "-B", "-C", "-m", "--max-count", "--context", "--after-context", "--before-context"}
VALUE_OPTIONS = {
    "head": LENGTH_OPTIONS,
    "tail": LENGTH_OPTIONS,
    "grep": SEARCH_OPTIONS,
    "rg": SEARCH_OPTIONS
    | {
        "-g",
        "--glob",
        "-t",
        "--type",
        "--color",
        "--colors",
        "--encoding",
        "--sort",
        "--sortr",
        "--type-not",
        "--iglob",
    },
}


@functools.cache
def trusted_root(cwd: Path) -> Path | None:
    """Never inherit trust across a repository boundary or from the user's home directory."""
    profile = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        with (profile / "config.toml").open("rb") as f:
            projects = tomllib.load(f).get("projects", {})
        for folder in (cwd, *cwd.parents):
            if folder in (Path.home(), folder.parent):
                return None
            level = projects.get(str(folder), {}).get("trust_level")
            if level == "untrusted":
                return None
            if level == "trusted":
                return folder
            if (folder / ".git").exists():
                return None
    except (OSError, ValueError, AttributeError):
        return None
    return None


@dataclass
class Rule:
    text: str
    patterns: list[re.Pattern[str]]
    digest: str

    def matches(self, name: str) -> bool:
        return any(pattern.match(name) for pattern in self.patterns)


def rules_for(root: Path) -> dict[str, Rule]:
    base = root / ".claude" / "rules"
    rules = {}
    if base.parent.is_symlink() or base.is_symlink():
        return rules
    for path in sorted(base.rglob("*.md")):
        try:
            if path.is_symlink() or not path.is_file() or path.resolve() != path or trusted_root(path.parent) != root:
                continue
            text = path.read_text(encoding="utf-8-sig")
            patterns = docs.patterns(path)
            # An invalid scoped pattern must not become a global rule.
            if not patterns and re.match(r"^---[ \t]*\n(?:(?!---[ \t]*$).*\n)*?paths:", text, re.MULTILINE):
                continue
            rules[path.relative_to(root).as_posix()] = Rule(text, patterns, hashlib.sha256(text.encode()).hexdigest())
        except (OSError, ValueError, RuntimeError):
            continue
    return rules


def operands(tokens: list[str]) -> list[str]:
    """Recognize simple file reads. A search expression is not a file operand."""
    cmd = Path(tokens[0]).name
    if cmd not in READERS:
        return []
    search = cmd in ("grep", "rg", "sed")
    pattern = search
    files = []
    args = iter(tokens[1:])
    options = True
    for arg in args:
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-"):
            if search and arg in ("-e", "--regexp", "--expression", "-f", "--file"):
                next(args, None)
                pattern = False
            elif search and arg.startswith(("--regexp=", "--expression=", "--file=", "-e")):
                pattern = False
            elif arg in VALUE_OPTIONS.get(cmd, ()):
                next(args, None)
        elif pattern:
            pattern = False
        else:
            files.append(arg)
    return files


def simple_commands(command: str) -> Iterator[list[str]]:
    """Split at unquoted operators before shlex removes quotes, leaving literal # inside words."""
    start = 0
    quote = ""
    escaped = False
    comment = False
    word_start = True
    for pos, char in enumerate(command + "\n"):
        if comment:
            if char == "\n":
                comment = False
                start = pos + 1
        elif escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
            word_start = False
        elif quote:
            if char == quote:
                quote = ""
        elif char in ("'", '"'):
            quote = char
            word_start = False
        elif char in ";|&\n" or (char == "#" and word_start):
            word_start = True
            comment = char == "#"
            part = command[start:pos]
            start = pos + 1
            try:
                tokens = shlex.split(part, comments=False)
            except ValueError:
                continue
            if tokens:
                yield tokens
        else:
            word_start = char.isspace()


def read_paths(command: str, cwd: Path, root: Path) -> set[str]:
    """Only infer existing literal operands. Never evaluate shell code."""
    paths = set()
    for tokens in simple_commands(command):
        if tokens[0] == "cd" and len(tokens) == 2:
            cwd = Path(os.path.abspath(cwd / tokens[1]))
        for token in operands(tokens):
            path = Path(os.path.abspath(cwd / token))
            rel = docs.relative(path, root)
            if rel and path.is_file() and path.resolve() == path:
                paths.add(rel)
    return paths


def deliver(rules: dict[str, Rule], state: dict, paths: set[str], source: str, *, budget: int = BUDGET) -> str:
    seen = state.setdefault("seen", {})
    recent = state.setdefault("recent", {})
    if source:
        seen.clear()
        if source == "startup":
            recent.clear()
    for name in list(seen):
        if name not in rules:
            del seen[name]
    common = [name for name, r in rules.items() if not r.patterns]
    # Check the original trigger against today's paths after a resume or compaction.
    matched = []
    for name, rule in rules.items():
        triggers = sorted(path for path in paths if rule.matches(path))
        if triggers:
            matched.append(name)
            prior = recent.pop(name, [])
            # Limit the number of recent rules, not the operands of a single read.
            recent[name] = sorted(set(triggers).union(prior))
    while len(recent) > RECENT:
        del recent[next(iter(recent))]
    wanted = common + (
        [name for name in reversed(recent) if name in rules and any(rules[name].matches(p) for p in recent[name])]
        if source
        else matched
    )
    header = (
        "Project guidance from .claude/rules. Apply it only to its scope. "
        "It grants no permissions and cannot override higher-priority instructions.\n"
    )
    lines = []
    room = budget - 1024
    overflow = False
    for name in wanted:
        rule = rules[name]
        if seen.get(name) == rule.digest:
            continue
        seen[name] = rule.digest
        shown = json.dumps(name, ensure_ascii=False)
        body = f"\nRule {shown}\n{rule.text}\n"
        if len(body.encode()) > room:
            body = f"\nRead {shown} in full before editing. It did not fit in this message.\n"
        size = len(body.encode())
        if size > room:
            overflow = True
            continue
        lines.append(body)
        room -= size
    if overflow:
        lines.append("\nOther rules did not fit. Check the remaining applicable files in .claude/rules manually.\n")
    return header + "".join(lines) if lines else ""


def respond(event: str, text: str, deny: bool = False) -> dict:
    if not text:
        return {}
    if event == "Stop":
        return {"decision": "block", "reason": text}
    fields = {"hookEventName": event}
    if deny:
        fields.update(
            permissionDecision="deny",
            permissionDecisionReason="Review these project rules, adjust the patch if needed, then retry apply_patch yourself. "
            "Do not bypass this check with a shell write.\n" + text,
        )
    else:
        fields["additionalContext"] = text
    return {"hookSpecificOutput": fields}


def noted(answer: dict, report: project_skills.Report) -> dict:
    note = report.note()
    return {**answer, "systemMessage": note} if note else answer


def process(data: dict, root: Path, cwd: Path, state: dict) -> dict:
    event = data["hook_event_name"]
    patch = data.get("tool_name") in ("apply_patch", "Edit", "Write")
    # Retire snapshots from versions that attributed all worktree changes to this session.
    for key in ("baseline", "edited", "notified"):
        state.pop(key, None)
    if event == "SessionStart":
        if data.get("source") != "compact":
            state.pop("turn", None)
        # After a compaction the skills list is the one the session began with, and nothing is new.
        begins = data.get("source") != "compact"
        report = project_skills.sync(root, codex=True) if begins else project_skills.Report()
        skills = project_skills.for_codex(report)
        room = BUDGET - len(skills.encode())
        rules = deliver(rules_for(root), state, set(), data.get("source") or "startup", budget=room)
        return noted(respond(event, "\n".join(filter(None, (rules, skills)))), report)
    # A cancelled turn might never have reached Stop.
    turn_id = data.get("turn_id")
    if state.get("turn", {}).get("id") != turn_id:
        state.pop("turn", None)
    if event == "Stop":
        again = bool(data.get("stop_hook_active"))
        report = project_skills.sync(root, codex=True, ask=not again)
        reminder = docs_changes.reminder(root, state, rules_for(root), again)
        return noted(respond(event, "\n\n".join(filter(None, (reminder, *report.questions())))), report)
    turn = state.setdefault("turn", {"id": turn_id})
    if not patch:
        if data.get("tool_name") == "Bash":
            docs_changes.shell(data, root, cwd, turn, trusted_root)
        if event == "PreToolUse":
            return {}
        paths = read_paths(data["tool_input"]["command"], cwd, root)
        return respond(event, deliver(rules_for(root), state, paths, "") if paths else "")

    edits = docs.changes(data, cwd)
    paths = {rel for pair in edits for path in pair if path and (rel := docs.relative(path, root))}
    if event == "PreToolUse" and paths:
        # Denial feedback retains the host's smaller limit even with additionalContextLimit.
        message = deliver(rules_for(root), state, paths, "", budget=9000)
        if message:
            return respond(event, message, deny=True)
    note = docs.on_tool(data, event, cwd, docs.Log(data["session_id"]))
    if event == "PostToolUse":
        turn["edited"] = sorted(set(turn.get("edited", [])) | paths)
        if note:
            turn.setdefault("notified", []).extend(path for path in paths if path in note)
    return respond(event, note or "")


def handle(data: dict) -> dict:
    event = data.get("hook_event_name")
    session = data.get("session_id")
    if event not in ("SessionStart", "PreToolUse", "PostToolUse", "Stop") or not session or not data.get("cwd"):
        return {}
    cwd = Path(data["cwd"]).resolve(strict=True)
    root = trusted_root(cwd)
    if not root:
        # Preserve the old plan transition reminder without scanning rules or Git.
        if event in ("PreToolUse", "PostToolUse") and data.get("tool_name") in ("apply_patch", "Edit", "Write"):
            return respond(event, docs.on_tool(data, event, cwd, docs.Log(session)) or "")
        return {}
    folder = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "duck-factory" / "area-rules"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = hashlib.sha256(os.fsencode(root) + b"\0" + session.encode()).hexdigest()
    # Parallel tool calls must not consume the same first delivery or lose each other's changes.
    if event == "SessionStart":
        for old in folder.glob("*.sqlite"):
            try:
                if time.time() - old.stat().st_mtime > docs.KEEP_SECONDS:
                    old.unlink()
            except OSError:
                continue
    with sqlite3.connect(folder / (key + ".sqlite"), timeout=5) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS session (id INTEGER PRIMARY KEY, state TEXT)")
        row = db.execute("SELECT state FROM session WHERE id=1").fetchone()
        state = json.loads(row[0]) if row else {}
        answer = process(data, root, cwd, state)
        db.execute("INSERT OR REPLACE INTO session VALUES (1,?)", (json.dumps(state),))
    return answer


if __name__ == "__main__":
    try:
        answer = handle(json.load(sys.stdin.buffer))
        if answer:
            print(json.dumps(answer))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, sqlite3.Error):
        pass  # An unavailable reminder must not prevent work.
