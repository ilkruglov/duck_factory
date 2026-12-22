"""Give Codex a copy of the project skills of Claude Code: Codex does not read .claude/skills, it looks in .agents/skills.

Runs when a session starts and when a turn ends. .claude/skills is the main folder, and the hook never writes there. It
copies a skill that Codex lacks and updates the copy after an edit of the skill. A copy that somebody edited is not
touched any more, and the agent is told once: the edit belongs in the main folder, unless Codex is to have a version of
its own. A link would not do: a session of Claude Code that is already open does not notice an edit behind it, and tools
that check where a skill comes from refuse one.

The content of each copy is remembered outside the project, so a copy nobody edited is told from any other folder. The
hook deletes no skill. Standard library only. On any error it exits 0 and prints nothing.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

CLAUDE = Path(".claude/skills")
CODEX = Path(".agents/skills")
READ_ONLY = "DUCK_FACTORY_READ_ONLY"  # set by codex_task.py: a review leaves the project as it was
# What a run of a skill's script leaves behind, a repository of the skill's own, and secrets git may not ignore there.
IGNORED = {"__pycache__", "node_modules", ".venv", "venv", ".DS_Store", ".git", ".env", ".env.local"}
PART = ".duck-factory-"  # a copy being made, beside the skills
MARK = "made by duck-factory"  # a file in it: a folder of the user may have such a name
MANY = 2000  # files and folders in one skill
LARGE = 32 * 1024 * 1024  # bytes in one skill
SECONDS = 5  # for all the skills: the project rules of Codex wait for this step, and the host stops the hook at 10
BUDGET = 8000  # bytes
SHORT = 300

Files = dict[str, tuple[bool, bytes]]  # path in the skill: may be run, content


class Unfit(Exception):
    """This folder is not copied."""


class Edited(Exception):
    """The copy is no longer what it was a moment ago."""


@dataclass
class Skill:
    folder: str
    name: str
    description: str
    by_hand: bool

    def line(self, side: Path, full: bool) -> str:
        about = f": {self.description}" if full and self.description else ""
        return f"- {self.name}{about} ({(side / self.folder / 'SKILL.md').as_posix()})"


ASKS = {
    "edited": "The copy for Codex of these project skills was edited: {names}. The main folder is .claude/skills, and "
    "an edited copy in .agents/skills is not updated any more. If the edit is meant for both agents, make it in "
    ".claude/skills/<name> as well, until the files of the two folders are the same: from then on the copy is updated "
    "again. If Codex is to have a version of its own, nothing more is needed. If you cannot tell, ask the user.",
    "deleted": "These project skills were deleted from .claude/skills, and their copies in .agents/skills are still "
    "there for Codex: {names}. If they are to go for both agents, the copies have to be deleted too. If the user has not "
    "said so, ask.",
    "by hand": "These project skills are now started only by hand in Claude Code (disable-model-invocation). Codex does "
    "not know this field and can start its copy in .agents/skills by itself: {names}. Ask the user whether to delete "
    "the copy.",
    "unfit": "The copy for Codex in .agents/skills of these project skills is not updated any more: {names}. A skill "
    "is copied only when it has a description, holds no links and at most 2000 files and folders and 32 MB, and has no file where "
    "the copy keeps a folder with files of its own, such as .env. Tell the user.",
}


@dataclass
class Report:
    new: list[Skill] = field(default_factory=list)
    unseen: list[Skill] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    asks: dict[str, list[str]] = field(default_factory=dict)

    def note(self) -> str:
        """A line for the user."""
        parts = []
        if self.new:
            parts.append("copied for Codex: " + few([skill.folder for skill in self.new]))
        if self.updated:
            parts.append("copy for Codex updated: " + few(self.updated))
        return "duck-factory: project skills " + "; ".join(parts) if parts else ""

    def questions(self) -> list[str]:
        return [ASKS[kind].format(names=few(names)) for kind, names in self.asks.items()]


def few(names: list[str]) -> str:
    return ", ".join(names[:30]) + (f" and {len(names) - 30} more" if len(names) > 30 else "")


def value(head: str, key: str) -> str:
    """The value of a top-level key of the front matter, a folded one included."""
    found = re.search(rf"^{key}:[ \t]*(.*(?:\n[ \t]+.*)*)", head, re.MULTILINE)
    text = " ".join(re.sub(r"^[>|][+-]?\s*\n", "", found[1]).split()) if found else ""
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'" else text


def read(folder: Path) -> Skill:
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    found = re.match(r"---\s*\n(.*?)\n---", text, re.DOTALL)
    head = found[1] if found else ""
    description = value(head, "description")
    if len(description) > SHORT:
        description = description[:SHORT].rstrip() + "..."
    by_hand = value(head, "disable-model-invocation").split(" #")[0].strip("\"' ").lower() in ("true", "yes", "on", "1")
    return Skill(folder.name, value(head, "name") or folder.name, description, by_hand)


def snapshot(folder: Path) -> Files:
    """The files of a skill, whole and in memory: what is compared is then what is written."""

    def fail(error: OSError) -> None:
        raise error  # a folder that cannot be read is not an empty one

    files: Files = {}
    seen = size = 0
    for base, folders, names in os.walk(folder, onerror=fail):
        folders[:] = [name for name in folders if name not in IGNORED]
        seen += len(folders) + len(names)
        for name in [*folders, *(name for name in names if name not in IGNORED)]:
            path = os.path.join(base, name)
            info = os.lstat(path)
            if stat.S_ISDIR(info.st_mode):
                continue
            size += info.st_size
            if not stat.S_ISREG(info.st_mode) or seen > MANY or size > LARGE:
                raise Unfit
            with open(path, "rb") as stream:
                files[os.path.relpath(path, folder)] = (bool(info.st_mode & 0o100), stream.read())
    return files


def digest(files: Files) -> str:
    whole = hashlib.sha256()
    for name, (run, content) in sorted(files.items()):
        whole.update(os.fsencode(name) + b"\0" + bytes([run]) + hashlib.sha256(content).digest())
    return whole.hexdigest()


def put(target: Path, files: Files, expected: str) -> None:
    """Replace the whole folder by one with these files, if it still holds what is expected.

    Until the last step nothing is lost: stopped anywhere, `restore` brings the old folder back.
    """
    part = Path(tempfile.mkdtemp(prefix=PART, dir=target.parent))
    (part / MARK).touch()
    new, old = part / "new", part / "old" / target.name
    try:
        new.mkdir()
        old.parent.mkdir()
        for name, (run, content) in files.items():
            path = new / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            if run:
                path.chmod(path.stat().st_mode | 0o111)
        if target.exists():
            os.rename(target, old)
            if digest(snapshot(old)) != expected:
                raise Edited
            try:
                keep(old, new)
            except OSError as error:
                raise Unfit from error
        os.rename(new, target)
    finally:
        restore(part)


def keep(old: Path, new: Path) -> None:
    """Move what is not compared: the environment of the copy's scripts, a secret put there by hand."""
    for base, folders, names in os.walk(old):
        for name in sorted(IGNORED.intersection([*folders, *names])):
            place = new / os.path.relpath(base, old) / name
            place.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(place):
                raise FileExistsError(place)
            os.rename(os.path.join(base, name), place)
        folders[:] = [name for name in folders if name not in IGNORED]


def restore(part: Path) -> None:
    """Clear what a copy left, one cut short included: the folder it moved aside goes back to its place, whole."""
    if not (part / MARK).is_file():
        return
    try:
        for old in (part / "old").glob("*"):
            place = part.parent / old.name
            if not os.path.lexists(place):
                keep(part / "new", old)
                os.rename(old, place)
            else:  # in place already: by the last step of `put`, or put back meanwhile, by git for example
                keep(part / "new", place)
                keep(old, place)
    except OSError:
        return  # nothing is thrown away that could not be put back
    shutil.rmtree(part, ignore_errors=True)


@functools.cache
def taken(root: Path) -> set[str]:
    """Names Codex lists already from elsewhere: two skills of one name confuse the tools that look one up by it."""
    profile = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    found = set()
    for folder in (Path.home() / CODEX, profile / "skills", profile / "skills/.system", root / ".codex/skills"):
        for path in folder.glob("*/SKILL.md"):
            found.add(path.parent.name)
            with contextlib.suppress(OSError):
                found.add(read(path.parent).name)
    return found


def memory_file(root: Path) -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "duck-factory/project-skills" / (hashlib.sha256(os.fsencode(root.resolve())).hexdigest() + ".sqlite")


@contextlib.contextmanager
def memory(root: Path) -> Iterator[dict[str, list[str]]]:
    """{skill: [hash of its last copy, what the agent was told]}. Locked: the agents may end a turn together."""
    file = memory_file(root)
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with contextlib.closing(sqlite3.connect(file, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS copies (id INTEGER PRIMARY KEY, state TEXT)")
            row = db.execute("SELECT CAST(state AS BLOB) FROM copies WHERE id=1").fetchone()
            state = {}
            with contextlib.suppress(ValueError, AttributeError, TypeError):  # broken: what is the same is known again
                found = json.loads(row[0]) if row else {}
                state = {name: pair for name, pair in found.items() if isinstance(pair, list) and len(pair) == 2}
            yield state
            db.execute("INSERT OR REPLACE INTO copies VALUES (1,?)", (json.dumps(state),))
    except sqlite3.OperationalError:
        raise  # the other agent holds it
    except sqlite3.DatabaseError:
        file.unlink(missing_ok=True)  # broken: begin again the next time
        raise


def one(root: Path, name: str, state: dict[str, list[str]], write: bool, ask: bool, report: Report) -> None:
    main, copy = root / CLAUDE / name, root / CODEX / name
    if main.is_symlink() or copy.is_symlink():
        return
    last, told = state.get(name, ["", ""])

    def tell(kind: str) -> None:
        if ask and told != kind:
            state[name] = [last, kind]
            report.asks.setdefault(kind, []).append(name)

    here, there = (main / "SKILL.md").is_file(), (copy / "SKILL.md").is_file()
    if not here:
        if not there:
            state.pop(name, None)
        elif last:
            tell("deleted")  # and remembered: the skill may come back with another branch
        return
    skill = read(main)
    if not there:
        if last or skill.by_hand or taken(root) & {skill.folder, skill.name}:  # `last`: the user deleted the copy
            return
        if write and skill.description:  # Codex lists no skill without one
            with contextlib.suppress(OSError, Unfit, Edited):
                files = snapshot(main)
                put(copy, files, digest({}))
                state[name] = [digest(files), ""]
                report.new.append(skill)
                return
        report.unseen.append(skill)
        return
    try:
        files = snapshot(main)
    except Unfit:
        if last:
            tell("unfit")
        return
    wanted = digest(files)
    try:
        now = digest(snapshot(copy))
    except Unfit:
        now = "unfit"
    if now == wanted:
        state[name] = [now, told if skill.by_hand else ""]
        last = now
    elif not last:
        return  # a version of Codex's own
    elif now != last:
        if ask:
            state.pop(name)  # left alone from now on, until the two are the same again
            report.asks.setdefault("edited", []).append(name)
        return
    if skill.by_hand:
        tell("by hand")
    elif now != wanted and write:
        try:
            if not skill.description:
                raise Unfit
            put(copy, files, now)
        except Unfit:
            tell("unfit")
        except Edited:
            pass  # the next turn sees it
        else:
            state[name] = [wanted, ""]
            report.updated.append(name)


def names(root: Path) -> set[str]:
    found = {path.parent.name for side in (CLAUDE, CODEX) for path in (root / side).glob("[!.]*/SKILL.md")}
    return {name for name in found if name == os.fsencode(name).decode("utf-8", "replace")}


def sync(root: Path, *, codex: bool, ask: bool = True) -> Report:
    """Bring the copies up to date. `codex`: called by Codex, which may make its folder. `ask`: the agent can be told."""
    report = Report()
    ours, theirs = root / CLAUDE, root / CODEX
    until = time.monotonic() + SECONDS
    try:
        if root.resolve() == Path.home().resolve() or (theirs.exists() and ours.exists() and theirs.samefile(ours)):
            return report
        if not ours.is_dir() and not theirs.is_dir():
            memory_file(root).unlink(missing_ok=True)  # a branch with no skills: nothing is refused after it
            return report
        if not codex and not theirs.is_dir():
            return report
        # A link in place of a folder may lead out of the project.
        linked = any(path.is_symlink() for path in (ours, ours.parent, theirs, theirs.parent))
        reviewer = bool(os.environ.get(READ_ONLY))
        write = not linked and not reviewer
        ask = ask and not reviewer  # asked once, and a reviewer must change nothing: the working agent is asked
        with memory(root) as state:
            if not theirs.is_dir():
                state.clear()  # a new worktree, a clean checkout: nothing was refused here
            if write and names(root):
                with contextlib.suppress(OSError):
                    theirs.mkdir(parents=True, exist_ok=True)
                    for part in theirs.glob(PART + "*"):
                        restore(part)
            for name in sorted(names(root) | state.keys()):
                if time.monotonic() > until:
                    break
                with contextlib.suppress(Exception):  # one bad skill must not stop the others
                    one(root, name, state, write, ask, report)
    except Exception:  # noqa: BLE001 - this step must not take the project rules and the reminders with it
        report.asks.clear()  # not remembered as told
    return report


def listed(header: str, side: Path, skills: list[Skill]) -> str:
    for full in (True, False):
        lines = [header, *(skill.line(side, full) for skill in skills)]
        text = "\n".join(lines)
        if len(text.encode()) <= BUDGET:
            return text
    room = BUDGET - 100
    kept = []
    for line in lines:
        room -= len(line.encode()) + 1
        if room < 0:
            break
        kept.append(line)
    return "\n".join([*kept, f"- and {len(lines) - len(kept)} more: look in {side.as_posix()}"])


def for_codex(report: Report) -> str:
    """What Codex is told when a session starts: its skills list was made before the hook ran."""
    parts = report.questions()
    if report.new:
        header = (
            "New project skills, now copied into .agents/skills. Your skills list shows them from the next session; "
            "in this one, when a task fits one, read its SKILL.md in full first."
        )
        parts.append(listed(header, CODEX, report.new))
    if report.unseen:
        header = (
            "Project skills your skills list does not show: they are not copied into .agents/skills. "
            "When a task fits one, read its SKILL.md in full first."
        )
        parts.append(listed(header, CLAUDE, report.unseen))
    return "\n\n".join(parts)


def project_root(cwd: Path) -> Path:
    """The nearest repository, or the folder itself."""
    home = Path.home().resolve()
    for folder in (cwd, *cwd.parents):
        if folder == home:
            break
        if (folder / ".git").exists():
            return folder
    return cwd


def main() -> None:
    data = json.load(sys.stdin.buffer)
    event = data.get("hook_event_name")
    if event not in ("SessionStart", "Stop"):
        return
    # The working directory follows `cd`, into another repository too.
    starts = (os.environ.get("CLAUDE_PROJECT_DIR"), data.get("cwd"))
    roots = list(dict.fromkeys(project_root(Path(start).resolve()) for start in starts if start))
    ask = event == "SessionStart" or not data.get("stop_hook_active")
    notes, texts = [], []
    for root in roots:
        report = sync(root, codex=False, ask=ask)
        where = f" ({root})" if len(roots) > 1 else ""
        if note := report.note():
            notes.append(note + where)
        texts += [text + where for text in report.questions()]
    answer: dict = {"systemMessage": "\n".join(notes)} if notes else {}
    if texts and event == "SessionStart":
        answer["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": "\n\n".join(texts)}
    elif texts:
        answer |= {"decision": "block", "reason": "\n\n".join(texts)}
    if answer:
        print(json.dumps(answer))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        pass  # the copies must never stop the agent
