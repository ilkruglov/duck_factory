"""Hooks of the docs skill: a rule left untouched after its code changed, and a plan just closed.

- PreToolUse: before an edit of a plan in docs/plans, remember its Status - for a move, the Status at its old path -
  so that PostToolUse can tell a plan just closed from an edit of a plan closed long ago.
- PostToolUse: remember the files edited in this session (Edit and Write in Claude Code, apply_patch in Codex, a
  deleted file and the old path of a moved one included). When a plan has just become done, tell the agent to record
  its important decisions in docs/decisions.md; without the PreToolUse of the same call there is no transition to
  see, and nothing is said.
- PreToolUse and PostToolUse of a shell command, or PostToolUseFailure when it exits non-zero (Bash in Claude Code;
  Codex keeps its own check of git): in the git repository the command starts in - the session's folder, or the one
  of a `cd` it begins with - take what git sees of the working tree, the content of the rules and the Status of the
  plans before the command and compare after it. What the command leaves changed in the tree counts as edited in this
  session, and a plan it leaves done says the same as above; a rule or a plan git ignores counts by its content or its
  Status. What changed between the session's commands - the work of another session - does not count, nor does what
  a commit, a pull, a merge, a checkout or a rebase leaves clean.
- Stop: when code covered by the `paths:` of a rule in .claude/rules was edited in this session and the rule was
  not, continue the turn once, with every such rule in one message; each rule is asked about once per session, and
  a turn that a Stop hook already continued is not continued again. `paths:` is matched as Claude Code matches it.
  A rule over the limit of docs_check.py is named with its size, and the message then says to shorten the part first.
  Each changed file is checked against the rules of its own repository, whichever folder the session is in now. A
  file git ignores is not asked about, and the home folder has no project rules: its .claude/rules are the user's
  own, for every project.

The state of a session is a log in the user's cache folder, not in the project: one line appended per event, so that
hooks of parallel calls never overwrite each other; the tree before a shell command waits there in a file of its own.
Standard library only; on any error the hook exits 0.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
import time
import warnings
from collections.abc import Iterator
from pathlib import Path

STATUS = re.compile(r"^(?:Status:|\*\*Status:\*\*|__Status:__)\s*(?P<value>[A-Za-z]+)(?![\w-])", re.IGNORECASE)
PATCH_FILE = re.compile(r"^\*\*\* (Add File|Update File|Move to|Delete File): (.+?)\s*$", re.MULTILINE)
KEEP_SECONDS = 2 * 86400
GIT_SECONDS = 2  # one git command; the hook has 10
RULE_MAX = 16 * 1024
LINES_MAX = 200
SHORTEN = (
    "\nWhere a rule is over the limit, do not add a paragraph to it: first take the history out of the part you touch - "
    "dates, what it was before, how it was found - then write what is true now, so that the part ends no longer than it "
    "was. The docs skill says what stays and how to split the rest."
)
LEADING_CD = re.compile(r"\s*(?:cd|pushd)\s+(?:--\s+)?(\"[^\"]+\"|'[^']+'|[^\s;&|]+)")
BRACE_BUDGET = 1000  # expanded patterns per rule, as in Claude Code
PLAN_CLOSED = (
    "You closed the plan {plan} (Status: done). Record in docs/decisions.md the decisions of this plan that meet all "
    "three: hard to reverse, surprising without context, the result of a real trade-off - usually none or one; the "
    "rest stay in the plan. When a new entry replaces an old one, move the old one to docs/decisions-archive.md with "
    "the date it ended and a link to the new one. Name in your report what you recorded."
)


# --- the log of a session ------------------------------------------------------------------------------------------


class Log:
    def __init__(self, session: str, read: bool = True) -> None:
        base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
        folder = Path(base) / "duck-factory" / "docs-hooks"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            folder.chmod(0o700)  # a folder an older version made with the umask's mode
        except OSError:
            pass
        for old in itertools.chain(folder.glob("*.jsonl"), folder.glob("*.tree")):  # sessions and calls left behind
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
            lines = self.path.read_text(encoding="utf-8").splitlines() if read else []  # a shell command needs none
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

    def tree(self, call: str) -> Path:
        """The file that keeps the working tree from before a shell command until its PostToolUse."""
        return self.path.with_name(self.path.stem + "." + hashlib.sha256(call.encode()).hexdigest()[:16] + ".tree")


# --- files and plans -----------------------------------------------------------------------------------------------


def nearest_git(folder: Path) -> Path | None:
    return next((p for p in [folder, *folder.parents] if (p / ".git").exists()), None)


def repository(cwd: Path) -> Path:
    return nearest_git(cwd) or cwd


def is_home(root: Path) -> bool:
    return os.path.realpath(root) == os.path.realpath(Path.home())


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


# --- the working tree as git sees it, around a shell command -------------------------------------------------------


def git(root: Path, *args: str, stdin: bytes | None = None, ok: tuple[int, ...] = (0,)) -> bytes | None:
    """The output of a git command, or None when it fails: no repository, no git, a timeout, an exit not in `ok`."""
    try:
        done = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
            input=stdin,
            capture_output=True,
            timeout=GIT_SECONDS,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},  # a status must not take the index lock from the agent's git
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode in ok else None


def in_git(root: Path) -> bool:
    """Git works in this folder as its own repository: a stray or empty .git makes git answer for the one above."""
    top = git(root, "rev-parse", "--show-toplevel")
    return top is not None and os.path.realpath(os.fsdecode(top.strip())) == os.path.realpath(root)


def signature(path: Path) -> list[int] | None:
    try:
        st = path.lstat()
    except OSError:
        return None  # deleted
    return [st.st_mtime_ns, st.st_size, st.st_ino, st.st_mode]


def plans(root: Path, cwd: Path) -> dict[str, str | None]:
    """The Status of every plan in docs/plans from the current folder up to the repository: git often ignores them."""
    found: dict[str, str | None] = {}
    for folder in (cwd, *cwd.parents):
        for path in sorted((folder / "docs" / "plans").glob("*.md")):
            if path.is_file():
                found[str(path)] = status(path)
        if folder == root:
            break
    return found


def rules(root: Path) -> dict[str, str]:
    """The content of every rule, hashed: git may ignore the rules (Osinara does), and a touch changes no rule."""
    found: dict[str, str] = {}
    for path in sorted((root / ".claude" / "rules").rglob("*.md")):
        try:
            found[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
    return found


def snapshot(root: Path, cwd: Path) -> dict | None:
    """Each path git shows as changed, with the stat of its file, the plans and the rules; None outside git."""
    if not in_git(root):
        return None
    raw = git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")
    if raw is None:
        return None
    names = [os.fsdecode(row[3:]) for row in raw.split(b"\0") if len(row) > 3]
    dirty = {name: signature(root / name) for name in names}
    return {"root": str(root), "cwd": str(cwd), "dirty": dirty, "plans": plans(root, cwd), "rules": rules(root)}


def start_folder(command: object, cwd: Path) -> Path:
    """Where a command works: the folder of a `cd` or `pushd` it starts with (`cd ~/project && sed ...`), else the
    session's. A variable in it is read from the hook's environment; single quotes keep it as written."""
    found = LEADING_CD.match(command) if isinstance(command, str) else None
    if found:
        word = found.group(1)
        word = word if word.startswith("'") else os.path.expandvars(word)
        folder = Path(os.path.abspath(cwd / os.path.expanduser(word.strip("\"'"))))
        if folder.is_dir():
            return folder
    return cwd


def ignored(root: Path, names: list[str]) -> set[str] | None:
    """The names git ignores, or None when git could not tell. `./` keeps a name like `:!x` from reading as magic."""
    out = git(
        root, "check-ignore", "-z", "--stdin", stdin=b"".join(b"./" + os.fsencode(n) + b"\0" for n in names), ok=(0, 1)
    )
    if out is None:
        return None
    return {os.fsdecode(name).removeprefix("./") for name in out.split(b"\0") if name}


def untracked(root: Path, names: list[str]) -> set[str]:
    """The names git keeps no file of: those it ignores, and those behind a link out of the repository, which git
    cannot check (it exits 128 on them)."""
    real_root = Path(os.path.realpath(root))
    found: set[str] = set()
    checkable: dict[str, str] = {}
    for name in names:
        real = relative(Path(os.path.realpath(root / name)), real_root)
        if real is None:
            found.add(name)
        else:
            checkable[real] = name
    if checkable:
        found |= {checkable[real] for real in ignored(root, list(checkable)) or ()}
    return found


def on_shell(data: dict, event: str, cwd: Path, log: Log) -> str | None:
    """Before a shell command keep the tree; after it, record what the command left changed and the plans it closed.
    A command is given what it leaves changed in the working tree: a commit, a pull, a merge, a checkout or a rebase
    leave their files clean and count for nothing, also when they bring in a rule or a plan; an edit the same command
    commits is not seen. A rule or a plan git ignores counts by its content or its Status."""
    call = str(data.get("tool_use_id") or "")
    if not call:
        return None
    kept = log.tree(call)
    if event == "PreToolUse":
        folder = start_folder((data.get("tool_input") or {}).get("command"), cwd)
        before = snapshot(repository(folder), folder)
        if before is not None:
            fd = os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # it names the files of a project
            try:
                os.write(fd, json.dumps(before).encode("utf-8"))
            finally:
                os.close(fd)
        return None
    try:
        before = json.loads(kept.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # no PreToolUse for this call, or not in git
    try:
        root = Path(before["root"])  # the tree the command started in, wherever the command moved the shell
        after = snapshot(root, Path(before["cwd"])) or snapshot(root, Path(before["cwd"]))  # one more try: a slow git
    finally:
        kept.unlink(missing_ok=True)
    if after is None:
        return None
    was, left = before["dirty"], after["dirty"]
    names = {
        name
        for name, stat in left.items()
        if (name not in was or was[name] != stat) and not name.startswith(".claude/rules/")  # rules: by content
    }
    rules_changed = {relative(Path(rule), root) or rule for rule, _ in before["rules"].items() ^ after["rules"].items()}
    vanished = before["plans"].keys() - after["plans"].keys()
    appeared = after["plans"].keys() - before["plans"].keys()
    if len(vanished) == 1 and len(appeared) == 1:  # one plan left its path and one came: a rename keeps its Status
        before["plans"][next(iter(appeared))] = before["plans"][next(iter(vanished))]
    closed = {
        relative(Path(plan), root) or plan
        for plan, value in after["plans"].items()
        if value == "done" and before["plans"].get(plan, "new") != "done"
    }
    outside = sorted(name for name in rules_changed | closed if name not in left)
    hidden = untracked(root, outside) if outside else set()  # the rest git keeps clean: brought, not written
    names |= {name for name in rules_changed if name in left or name in hidden}
    log.append([{"edited": os.path.abspath(root / name)} for name in sorted(names)])
    notes = [PLAN_CLOSED.format(plan=plan) for plan in sorted(closed) if plan in left or plan in hidden]
    return "\n\n".join(notes) or None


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
    if data.get("tool_name") == "Bash":
        return on_shell(data, event, cwd, log)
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


def owner(path: Path, here: Path, seen: dict[Path, Path | None]) -> Path | None:
    """The repository a changed file belongs to: the nearest folder above it with .git; outside any, the folder the
    session is in, when the file lies under it."""
    folder = path.parent
    if folder not in seen:
        seen[folder] = nearest_git(folder)
    return seen[folder] or (here if relative(path, here) is not None else None)


def overgrown(rule: Path) -> str:
    """The size of a rule over the limit of docs_check.py, as a note after its name; empty for any other."""
    try:
        body = rule.read_bytes()
    except OSError:
        return ""
    lines = len(body.decode("utf-8", "replace").splitlines())
    if len(body) <= RULE_MAX and lines <= LINES_MAX:
        return ""
    return f" ({lines} lines, {-(-len(body) // 1024)} KB, over the limit)"


def on_stop(data: dict, cwd: Path, log: Log) -> str | None:
    if data.get("stop_hook_active"):
        return None
    here = repository(cwd)
    found: dict[Path, dict[str, bool]] = {}  # per repository: each changed path, and whether git can check it
    seen: dict[Path, Path | None] = {}
    for name in log.edited:
        path = Path(name)
        root = owner(path, here, seen)
        if root is None or is_home(root):
            continue  # the rules of the home folder are the user's own, for every project, and describe no code
        real = relative(Path(os.path.realpath(path)), Path(os.path.realpath(root)))  # through a link, the real file
        rel = real if real is not None else relative(path, root)
        if rel is not None:
            found.setdefault(root, {})[rel] = real is not None  # a link out of the repository is beyond git
    edited = {os.path.realpath(name) for name in log.edited}  # a rule edited through a link is touched as well
    forgotten: dict[str, tuple[Path, list[str]]] = {}
    for root, paths in sorted(found.items(), key=lambda item: (item[0] != here, str(item[0]))):
        touched = list(paths)
        checkable = [rel for rel, inside in paths.items() if inside]
        if checkable and in_git(root):
            hidden = ignored(root, checkable)
            if hidden is None:
                continue  # git could not tell what it ignores: ask at the next stop rather than spend the question
            touched = [rel for rel in touched if rel not in hidden]
        if not touched:
            continue
        for rule in sorted((root / ".claude" / "rules").rglob("*.md")):
            key = os.path.abspath(rule)
            if os.path.realpath(rule) in edited or key in log.edited or key in log.warned:
                continue
            try:
                compiled = patterns(rule)
            except OSError:
                continue  # one rule that cannot be read silences no other
            for rel in touched:
                if any(regex.match(rel) for regex in compiled):
                    forgotten.setdefault(key, (root, []))[1].append(rel)
    if not forgotten:
        return None
    log.append([{"warned": key} for key in forgotten])
    sizes = {key: overgrown(Path(key)) for key in forgotten}
    lines = [  # a rule of another repository than the session's is named in full
        f"- {relative(Path(key), here) if root == here else key}{sizes[key]}: you changed {', '.join(files)}"
        for key, (root, files) in forgotten.items()
    ]
    return (
        "These rules describe code you changed in this session, and the rules were not touched:\n"
        + "\n".join(lines)
        + "\nCheck that each rule still says what the code does now. Fix it in this change, or say in one line that "
        "it needs no change. If a file named here was changed by another session working in the same tree, not by you, "
        "say so in one line and leave its rule as it is. Each rule is asked about once per session."
        + (SHORTEN if any(sizes.values()) else "")
    )


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))  # UTF-8 whatever the console's encoding
    except ValueError:
        return 0
    if not isinstance(data, dict):
        return 0
    event = data.get("hook_event_name")
    if event not in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"):
        return 0
    if event == "PostToolUseFailure" and data.get("tool_name") != "Bash":
        return 0  # a failed edit changed nothing; a failed command may have
    cwd = Path(os.path.abspath(data.get("cwd") or os.getcwd()))
    log = Log(str(data.get("session_id") or "default"), read=data.get("tool_name") != "Bash" or event == "Stop")
    if event == "Stop":
        reason = on_stop(data, cwd, log)
        if reason:
            print(json.dumps({"decision": "block", "reason": reason}))
        return 0
    note = on_tool(data, event, cwd, log)
    if note:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - a reminder must never break an edit or the end of a turn
        sys.exit(0)
