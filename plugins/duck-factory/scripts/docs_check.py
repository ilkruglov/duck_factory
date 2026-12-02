"""The checks of the docs skill that need no understanding of the text.

Run it from the docs audit, or from a project's pre-commit with --strict:

    python3 -I docs_check.py --root <project> [--memory-dir <dir>] [--strict] [--staged]

With --staged only what the commit changes is checked - a finding stays when a file it is in or about is staged,
added, changed or deleted - so that an old problem elsewhere does not block an unrelated commit; the age of plans and
the memory index are not checked then. The files are read from the disk, not from the index, and a commit that only
deletes a file can pass where the full check finds what it broke.

It reports, one line each:
- a reference to a file that does not exist, in CLAUDE.md, AGENTS.md, .claude/rules and docs/: a Markdown link from
  the folder of its document, a path in backticks from the project root; records - plans, specs, archives, dated
  reports - are history and are not checked, nor are code blocks and names in code (`src/ids.make_id`);
- a plan in docs/plans without a Status line, or active and not changed for more than 30 days;
- a rule over 16 KB, or over 4 KB with at most one heading;
- a rule that the AGENTS.md Codex reads at the root - AGENTS.override.md when there is one - has no pointer to
  (Codex loads no rule by itself);
- that file over 32 KiB, the default limit of what Codex reads (project_doc_max_bytes);
- a Claude Code memory index of the project over 150 lines or 20 KB, near what is loaded at the start.

Standard library only. Exit 0, or with --strict 1 when there are findings; 2 when git cannot list the staged files.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
import time
from pathlib import Path

PLAN_LEFT_DAYS = 30
RULE_MAX = 16 * 1024
RULE_FLAT = 4 * 1024
AGENTS_MAX = 32 * 1024
INDEX_LINES, INDEX_BYTES = 150, 20 * 1024
STATUS = re.compile(r"^(?:Status:|\*\*Status:\*\*|__Status:__)\s*(?P<value>[A-Za-z]+)(?![\w-])", re.IGNORECASE)
# A path in backticks (with a slash: a bare name may live anywhere), or the target of a Markdown link.
CODE_SPAN = re.compile(r"`([^`\s]+)`")
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")
PATH = re.compile(r"^[\w.\-/]+$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
EXTENSION = re.compile(r"[a-z0-9]{1,5}")
# Where a finding is seen, what it says, and the files whose change makes it (relative to the root, with /).
Finding = tuple[str, str, frozenset[str]]


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def relative(path: Path, root: Path) -> str | None:
    try:
        return Path(os.path.normpath(path)).relative_to(root).as_posix()
    except ValueError:
        return None


def codex_entry(root: Path) -> Path:
    """The file Codex reads at the root: AGENTS.override.md in place of AGENTS.md when there is one."""
    override = root / "AGENTS.override.md"
    return override if override.is_file() else root / "AGENTS.md"


def checked_files(root: Path) -> list[Path]:
    files = [root / "CLAUDE.md", root / "AGENTS.md", root / "AGENTS.override.md", root / ".claude" / "CLAUDE.md"]
    files += rules(root)
    docs = root / "docs"
    files += [p for p in sorted(docs.rglob("*.md")) if not is_record(p.relative_to(docs))]
    return [p for p in files if p.is_file()]


RECORD_FOLDERS = {"plans", "specs", "superpowers", "archive", "records", "reviews"}
DATED = re.compile(r"\d{4}[-_]\d{2}[-_]\d{2}")


def is_record(rel: Path) -> bool:
    """History, not a description of now: plans, specs, archives, dated reports. Its references may be dead."""
    return (
        bool(RECORD_FOLDERS & set(rel.parts[:-1])) or rel.name == "decisions-archive.md" or bool(DATED.search(rel.name))
    )


def candidates(line: str) -> list[tuple[str, bool]]:
    """The references of a line: (the path, whether it is the target of a Markdown link)."""
    spans = [(s, False) for s in CODE_SPAN.findall(line) if "/" in s]
    out = []
    for raw, link in spans + [(target, True) for target in LINK.findall(line)]:
        ref = re.sub(r":\d+(?:-\d+)?$", "", raw)  # file:line
        if not PATH.match(ref) or ref.startswith(("-", "//")) or "..." in ref:
            continue  # a URL, a home or variable path, a glob (PATH has no : ~ $ *), a flag, another host, a placeholder
        if link and "/" not in ref and "." not in ref:
            continue  # [text](url): a placeholder of an example, not a file
        out.append((ref, link))
    return out


def target(ref: str, link: bool, path: Path, root: Path) -> Path | None:
    """The file a reference made in `path` names; None for a path outside the project, which is not checked."""
    if ref.startswith("/"):
        if ref.startswith(f"{root}/"):
            return Path(ref)
        return root / ref.lstrip("/") if link else None  # a link from the root of the repository
    if link or ref.startswith(("./", "../")):
        return path.parent / ref  # a Markdown link is read from the folder of its document
    if not (root / ref.split("/")[0]).exists():
        return None  # its first folder is not in the project: a repository name, a tool, a page of another site
    return path.parent / ref if (path.parent / ref).exists() else root / ref


def name_in_code(file: Path) -> bool:
    """`src/ids.make_id` names a function of src/ids.py, not a file: what follows the module is no file extension."""
    stem, _, rest = file.name.partition(".")
    if not stem or not rest or EXTENSION.fullmatch(rest.split(".", 1)[0]):
        return False
    return any(p.is_file() for p in file.parent.glob(glob.escape(stem) + ".*"))


def dead_references(root: Path) -> list[Finding]:
    findings = []
    for path in checked_files(root):
        rel = path.relative_to(root).as_posix()
        fence = ""  # the fence of the code block the line is in
        for number, line in enumerate(text(path).splitlines(), 1):
            found = FENCE.match(line)
            if found and not fence:
                fence = found.group(1)
                continue
            closing = found and line.strip() == found.group(1)  # a closing fence has no info string
            if closing and found.group(1)[0] == fence[0] and len(found.group(1)) >= len(fence):
                fence = ""
                continue
            if fence:  # an example, not a reference
                continue
            for ref, link in candidates(line):
                file = target(ref, link, path, root)
                if file is None or file.exists() or (not link and name_in_code(file)):
                    continue
                causes = {rel, relative(file, root) or rel}
                findings.append((f"{rel}:{number}", f"refers to {ref}, which does not exist", frozenset(causes)))
    return findings


def status(path: Path) -> str | None:
    lines = [line for line in text(path).splitlines()[:40] if line.strip()]
    if lines and lines[0].lstrip().startswith("#"):
        lines = lines[1:]
    found = STATUS.match(lines[0]) if lines else None
    return found.group("value").lower() if found else None


def plans(root: Path, ages: bool = True) -> list[Finding]:
    findings = []
    for path in sorted((root / "docs" / "plans").glob("*.md")):
        rel = path.relative_to(root).as_posix()
        value = status(path)
        if value is None:
            findings.append((rel, "no Status line under the title (active, done or dropped)", frozenset({rel})))
        elif value == "active" and ages:
            age = time.time() - path.stat().st_mtime
            if age > PLAN_LEFT_DAYS * 86400:
                days = int(age // 86400)
                message = f"active and not changed for {days} days: done, dropped or still going?"
                findings.append((rel, message, frozenset({rel})))
    return findings


def rules(root: Path) -> list[Path]:
    return sorted((root / ".claude" / "rules").rglob("*.md"))


def rule_shape(root: Path) -> list[Finding]:
    findings = []
    for path in rules(root):
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        headings = sum(1 for line in text(path).splitlines() if line.startswith("#"))
        if size > RULE_MAX:
            message = f"{size // 1024} KB, over 16 KB: keep the contract, move the history out"
            findings.append((rel, message, frozenset({rel})))
        elif size > RULE_FLAT and headings <= 1:
            message = f"{size // 1024} KB with {headings} heading(s): split it under headings"
            findings.append((rel, message, frozenset({rel})))
    return findings


def agents(root: Path) -> list[Finding]:
    path = codex_entry(root)
    if not path.is_file():
        return []
    name = path.name
    findings = []
    body = text(path)
    for rule in rules(root):
        rel = rule.relative_to(root).as_posix()
        if rel not in body:
            message = f"no pointer to {rel}: Codex never loads it by itself"
            findings.append((name, message, frozenset({name, rel})))
    size = path.stat().st_size
    if size > AGENTS_MAX:
        findings.append((name, f"{size // 1024} KiB, over the 32 KiB Codex reads by default", frozenset({name})))
    return findings


def memory_index(memory: Path) -> list[Finding]:
    index = memory / "MEMORY.md"
    if not index.is_file():
        return []
    lines, size = len(text(index).splitlines()), index.stat().st_size
    if lines > INDEX_LINES or size > INDEX_BYTES:
        message = f"{lines} lines, {size // 1024} KB: near what Claude Code loads; move project facts out"
        return [(str(index), message, frozenset())]
    return []


class GitError(Exception):
    pass


def staged(root: Path) -> set[str]:
    """What the commit adds, changes or deletes, relative to the root; a rename as its two paths."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "diff", "--cached", "--name-only", "--no-renames", "--relative", "-z"],
            capture_output=True,
            check=False,
        )
    except OSError as error:  # no git on PATH
        raise GitError(str(error)) from error
    if done.returncode != 0:
        raise GitError(done.stderr.decode("utf-8", "replace").strip() or f"exit {done.returncode}")
    return {os.fsdecode(name) for name in done.stdout.split(b"\0") if name}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".")
    parser.add_argument("--memory-dir", help="the Claude Code memory folder of the project (found by default)")
    parser.add_argument("--strict", action="store_true", help="exit 1 when there are findings")
    parser.add_argument(
        "--staged", action="store_true", help="keep only the findings about what the commit adds, changes or deletes"
    )
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    memory = (
        Path(args.memory_dir)
        if args.memory_dir
        else Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root)) / "memory"
    )
    try:
        only = staged(root) if args.staged else None
    except GitError as error:
        print(f"docs_check: git could not list the staged files: {error}", file=sys.stderr)
        return 2
    findings = dead_references(root) + plans(root, ages=only is None) + rule_shape(root) + agents(root)
    if only is None:
        findings += memory_index(memory)
    else:
        findings = [finding for finding in findings if finding[2] & only]
    print("\n".join(f"{where}: {message}" for where, message, _ in findings) if findings else "No findings.")
    return 1 if findings and args.strict else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
