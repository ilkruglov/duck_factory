"""The checks of the docs skill that need no understanding of the text.

Run it from the docs audit, or from a project's pre-commit with --strict:

    python3 -I docs_check.py --root <project> [--memory-dir <dir>] [--strict] [--staged]

With --staged only what the commit changes is checked - a finding stays when a file it is in or about is staged,
added, changed or deleted - so that an old problem elsewhere does not block an unrelated commit; the age of plans and
the memory index are not checked then. The length and the headings of a document are then a warning: they are printed
after `warning: ` and do not make the exit code 1, so that a small fix does not have to clean a document that was long
before it. The files are read from the disk, not from the index, and a commit that only deletes a file can pass where
the full check finds what it broke.

It reports, one line each:
- a reference to a file that does not exist, in CLAUDE.md, AGENTS.md, .claude/rules and docs/: a Markdown link from
  the folder of its document, a path in backticks from the project root; records - plans, specs, archives, dated
  reports - are history and are not checked, nor are code blocks and names in code (`src/ids.make_id`);
- a plan in docs/plans without a Status line, with a Status none of active, done and dropped, or active and not
  changed for more than 30 days - by its last commit when git tracks it unchanged, else by the file's time (in a
  shallow clone the last commit may be the edge of the history, which makes a plan look newer than it is);
- a document in docs/ (not a record) that docs/README.md does not name by a Markdown link or a path in backticks -
  to the document or to a folder of it (`investigations/`); names in prose are not read - or docs/ with documents
  and no docs/README.md;
- a rule, a CLAUDE.md of the root or of .claude/, or a document in docs/ (not a record) over 200 lines or 16 KB; a
  rule over 4 KB with at most one heading;
- a rule that the AGENTS.md Codex reads at the root - AGENTS.override.md when there is one - has no pointer to
  (Codex loads no rule by itself);
- that file over 32 KiB, the default limit of what Codex reads (project_doc_max_bytes);
- a Claude Code memory index of the project over 150 lines or 20 KB, near what is loaded at the start.

Standard library only. Exit 0, or with --strict 1 when there are findings (with --staged, other than the warnings); 2
when git cannot list the staged files.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

PLAN_LEFT_DAYS = 30
RULE_MAX = 16 * 1024
LINES_MAX = 200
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


def documents(root: Path) -> list[Path]:
    """The documents of docs/ that describe now: not the records."""
    docs = root / "docs"
    return [p for p in sorted(docs.rglob("*.md")) if p.is_file() and not is_record(p.relative_to(docs))]


def checked_files(root: Path) -> list[Path]:
    files = [root / "CLAUDE.md", root / "AGENTS.md", root / "AGENTS.override.md", root / ".claude" / "CLAUDE.md"]
    files += rules(root) + documents(root)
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


def prose(path: Path) -> Iterator[tuple[int, str]]:
    """The numbered lines of a document outside its code blocks: a path in an example is not a reference."""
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
        if not fence:
            yield number, line


def dead_references(root: Path) -> list[Finding]:
    findings = []
    for path in checked_files(root):
        rel = path.relative_to(root).as_posix()
        for number, line in prose(path):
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


def changed_at(path: Path, root: Path) -> float:
    """When a file last changed: its last commit when git tracks it unchanged - a fresh clone makes every file new
    on disk - else the time of the file."""
    rel = path.relative_to(root).as_posix()
    git = ["git", "--literal-pathspecs", "-C", str(root)]  # `[w].md` is a name, not a pattern
    try:
        # Empty only for a file git tracks unchanged: an ignored or untracked one is listed too, history or not.
        local = subprocess.run(
            [*git, "status", "--porcelain", "--ignored", "--untracked-files=all", "--", rel],
            capture_output=True,
            text=True,
            check=False,
        )
        if local.returncode != 0 or local.stdout.strip():
            return path.stat().st_mtime
        last = subprocess.run(
            [*git, "log", "-1", "--format=%ct", "--", rel], capture_output=True, text=True, check=False
        )
    except OSError:
        return path.stat().st_mtime
    return float(last.stdout.strip()) if last.stdout.strip().isdigit() else path.stat().st_mtime


def plans(root: Path, ages: bool = True) -> list[Finding]:
    findings = []
    for path in sorted((root / "docs" / "plans").glob("*.md")):
        rel = path.relative_to(root).as_posix()
        value = status(path)
        if value is None:
            findings.append((rel, "no Status line under the title (active, done or dropped)", frozenset({rel})))
        elif value not in ("active", "done", "dropped"):
            findings.append((rel, f"Status `{value}` is none of active, done, dropped", frozenset({rel})))
        elif value == "active" and ages:
            age = time.time() - changed_at(path, root)
            if age > PLAN_LEFT_DAYS * 86400:
                days = int(age // 86400)
                message = f"active and not changed for {days} days: done, dropped or still going?"
                findings.append((rel, message, frozenset({rel})))
    return findings


def kb(size: int) -> int:
    return -(-size // 1024)  # rounded up: 16 900 bytes is 17 KB, over 16 KB, not "16 KB, over 16 KB"


def index_targets(readme: Path, root: Path) -> set[Path]:
    """What docs/README.md names: the targets of its Markdown links, read from its folder (or from the root for
    `/docs/...`), and its paths in backticks, read from docs/ or from the root."""
    docs = readme.parent
    found: set[Path] = set()
    for _, line in prose(readme):
        refs = [(ref, False) for ref in CODE_SPAN.findall(line)] + [(ref, True) for ref in LINK.findall(line)]
        for raw, link in refs:
            ref = re.sub(r":\d+(?:-\d+)?$", "", raw).split("#")[0]
            if not ref or "://" in ref or ref.startswith(("//", "mailto:")):
                continue
            if ref.startswith("/"):
                found.add(Path(os.path.normpath(root / ref.lstrip("/"))))
            else:
                found |= {Path(os.path.normpath(base / ref)) for base in ([docs] if link else [docs, root])}
    return found


def docs_index(root: Path) -> list[Finding]:
    """docs/README.md names every document of docs/."""
    docs = root / "docs"
    readme = docs / "README.md"
    found = [p for p in documents(root) if p != readme]
    if not found:
        return []
    if not readme.is_file():
        causes = frozenset({"docs/README.md", *(p.relative_to(root).as_posix() for p in found)})
        return [("docs/", f"{len(found)} documents and no docs/README.md to name them", causes)]
    findings = []
    targets = index_targets(readme, root)
    for path in found:
        folders = [p for p in path.parents if docs in p.parents]  # its folders inside docs/, not docs/ itself
        if path not in targets and not any(folder in targets for folder in folders):
            rel = path.relative_to(root).as_posix()
            findings.append((rel, "not named in docs/README.md", frozenset({rel, "docs/README.md"})))
    return findings


def rules(root: Path) -> list[Path]:
    return sorted((root / ".claude" / "rules").rglob("*.md"))


# What to do with a document over the limit, where it is not the common advice.
SHORTEN = {
    "docs/decisions.md": "move the replaced entries to docs/decisions-archive.md",
    "docs/README.md": "keep one line per document",
}


def shape(root: Path) -> list[Finding]:
    """No document of now grows into a chronicle: each is read whole, a rule on every touch of its code."""
    findings = []
    entries = [p for p in (root / "CLAUDE.md", root / ".claude" / "CLAUDE.md") if p.is_file()]
    for path in [*entries, *rules(root), *documents(root)]:
        rel = path.relative_to(root).as_posix()
        lines, size = text(path).splitlines(), path.stat().st_size
        headings = sum(1 for line in lines if line.startswith("#"))
        if size > RULE_MAX or len(lines) > LINES_MAX:
            over = f"{kb(size)} KB, over 16 KB" if size > RULE_MAX else f"{len(lines)} lines, over {LINES_MAX}"
            advice = SHORTEN.get(rel, "take the history out, then split it by the code it speaks about")
            findings.append((rel, f"{over}: {advice}", frozenset({rel})))
        elif rel.startswith(".claude/rules/") and size > RULE_FLAT and headings <= 1:
            message = f"{kb(size)} KB with {headings} heading(s): split it under headings"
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
        findings.append((name, f"{kb(size)} KiB, over the 32 KiB Codex reads by default", frozenset({name})))
    return findings


def memory_index(memory: Path) -> list[Finding]:
    index = memory / "MEMORY.md"
    if not index.is_file():
        return []
    lines, size = len(text(index).splitlines()), index.stat().st_size
    if lines > INDEX_LINES or size > INDEX_BYTES:
        message = f"{lines} lines, {kb(size)} KB: near what Claude Code loads; move project facts out"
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
    errors = dead_references(root) + plans(root, ages=only is None) + docs_index(root) + agents(root)
    warnings = shape(root)
    if only is None:
        errors += warnings + memory_index(memory)
        warnings = []
    else:  # git stages the file behind a link, a finding names the link: CLAUDE.md -> AGENTS.md
        named = [*checked_files(root), *(root / "docs" / "plans").glob("*.md")]
        only |= {p.relative_to(root).as_posix() for p in named if relative(p.resolve(), root) in only}
        errors, warnings = ([f for f in found if f[2] & only] for found in (errors, warnings))
    lines = [f"{where}: {message}" for where, message, _ in errors]
    lines += [f"warning: {where}: {message}" for where, message, _ in warnings]
    print("\n".join(lines) if lines else "No findings.")
    return 1 if errors and args.strict else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
