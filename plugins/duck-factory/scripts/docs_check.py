"""The checks of the docs skill that need no understanding of the text.

Run it from the docs audit, or from a project's pre-commit with --strict:

    python3 -I docs_check.py --root <project> [--memory-dir <dir>] [--strict] [--staged]

With --staged only what the commit changes is checked - a finding stays when a file it is in or about is staged,
added, changed or deleted - so that an old problem elsewhere does not block an unrelated commit; the age of plans and
the memory index are not checked then. The length and the headings of a document and the paths of a rule are then a
warning: they are printed after `warning: ` and do not make the exit code 1, so that a small fix does not have to
clean a document that was long before it; only an AGENTS.md too long for Codex stays an error. The files are read from
the disk, not from the index, and a commit that only deletes a file can pass where the full check finds what it broke.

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
- a pattern in the `paths:` of a rule that no file of the project matches, so the rule does not load for the files it
  was meant for; not checked without git, nor for files git ignores: those may be missing on this machine only;
- a rule without `paths:`, which Claude Code loads in every session, whatever the task: always a warning, since a rule
  can be meant for every task;
- a Claude Code memory index of the project over 150 lines or 20 KB, near what is loaded at the start.

With no findings it says how many files it looked at, or that there was nothing to check. Standard library only. Exit 0,
or with --strict 1 when there are findings other than the warnings; 2 when the project folder does not exist or git
cannot list the staged files.
"""

from __future__ import annotations

import argparse
import glob
import itertools
import os
import re
import subprocess
import sys
import time
import warnings
from collections.abc import Iterator
from pathlib import Path

PLAN_LEFT_DAYS = 30
RULE_MAX = 16 * 1024
LINES_MAX = 200
FRONTMATTER = re.compile(r"\A---[ \t]*\n(?:.*\n)*?---[ \t]*(?:\n|\Z)")
PATHS_KEY = re.compile(r"""^(["']?)paths\1[ \t]*:(\s.*|)$""")
COMMENT = re.compile(r"""("[^"]*"|'[^']*')|(?:^|\s)#.*""")  # and what is in quotes, to be kept
RULE_FLAT = 4 * 1024
AGENTS_MAX = 32 * 1024
INDEX_LINES, INDEX_BYTES = 150, 20 * 1024
BRACE_BUDGET = 1000  # expanded patterns per rule, as in Claude Code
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


def scalar(value: str) -> str:
    """A YAML scalar: the text inside its quotes, or the text before a comment."""
    value = value.strip()
    if value[:1] in ("'", '"'):
        end = value.find(value[0], 1)
        inside = value[1:end] if end > 0 else value[1:]
        return inside.replace("\\\\", "\\") if value[0] == '"' else inside
    return re.split(r"\s+#", value, maxsplit=1)[0].strip()


def split(value: str) -> list[str]:
    """A comma-separated list, the commas of `{a,b}` and of an item in quotes kept."""
    parts, depth, quote = [""], 0, ""
    for char in value:
        if char == "," and depth < 1 and not quote:
            parts.append("")
            continue
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"" and not parts[-1].strip():
            quote = char
        else:
            depth += (char == "{") - (char == "}")
        parts[-1] += char
    return [part.strip() for part in parts if part.strip()]


def frontmatter_paths(rule: Path) -> list[str]:
    """`paths:` of a rule - Claude Code reads no other key: a YAML list, an inline list or a comma-separated string."""
    head = FRONTMATTER.match(text(rule))
    value: list[str] = []
    for line in head[0].splitlines()[1:-1] if head else []:
        key = PATHS_KEY.match(line)
        if key and not value:
            value = [key[2]]
        elif value and line[:1] in ("", " ", "\t", "-", "#", "]"):
            value.append(line)
        elif value:
            break  # the next key
    bare = [COMMENT.sub(lambda found: found[1] or "", line).strip() for line in value]
    first = next(filter(None, bare), "")
    if first.startswith(("|", ">")):
        block = itertools.takewhile(lambda line: line[:1] in ("", " ", "\t"), value[1:])
        found = [" ".join(line.strip() for line in block)]  # one string: only commas part it
    elif first.startswith("["):
        found = [scalar(part) for part in split(" ".join(bare).strip()[1:].removesuffix("]"))]
    elif first.startswith("- "):
        found = [scalar(line[1:]) for line in bare if line.startswith("- ")]
    else:
        found = [scalar(" ".join(bare))]
    return list(dict.fromkeys(part for item in found for part in split(item)))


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
    """A glob as Claude Code reads it: like a line of .gitignore. With no slash it matches at any depth, `/x` only at
    the base, and a folder covers all that is in it."""
    anchored = "/" in pattern.rstrip("/")
    body = pattern.strip("/")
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
        elif body[i] == "\\" and i + 1 < len(body):
            out, i = out + re.escape(body[i + 1]), i + 2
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
            return re.compile(out + ("/.*$" if pattern.endswith("/") else "(?:/.*)?$"))
    except re.error:
        return None  # a bracket Python cannot read, such as [z-a]: the pattern matches nothing


def globs(rule: Path) -> list[tuple[str, list[str]]]:
    """The paths of a rule as written, each with the globs its braces stand for."""
    found = []
    budget = BRACE_BUDGET
    for pattern in frontmatter_paths(rule):
        expanded = [pattern]
        if "{" in pattern:
            many = pattern.count("{") > BRACE_BUDGET // 2  # too deep to expand one by one
            expanded = [] if many else list(itertools.islice(expansions(pattern), budget + 1))
            if len(expanded) > budget:
                expanded = []  # over the budget: Claude Code uses it as written, its literal braces match no file
            budget -= len(expanded)
        found.append((pattern, expanded))
    return found


def compiled(found: list[str]) -> list[re.Pattern[str]]:
    return [regex for regex in map(to_regex, found) if regex is not None]


def patterns(rule: Path) -> list[re.Pattern[str]]:
    return [regex for _, found in globs(rule) for regex in compiled(found)]


class GitError(Exception):
    pass


def git_names(root: Path, command: str, *args: str) -> list[str]:
    """The names a git command prints."""
    try:
        done = subprocess.run(["git", "-C", str(root), command, "-z", *args], capture_output=True, check=False)
    except OSError as error:  # no git on PATH
        raise GitError(str(error)) from error
    if done.returncode != 0:
        raise GitError(done.stderr.decode("utf-8", "replace").strip() or f"exit {done.returncode}")
    return [os.fsdecode(name) for name in done.stdout.split(b"\0") if name]


def project_files(root: Path) -> list[str]:
    """The files of the project as git knows them: tracked and new ones, none that it ignores."""
    try:
        gone = set(git_names(root, "ls-files", "--deleted"))
        listed = git_names(root, "ls-files", "--cached", "--others", "--exclude-standard")
    except GitError:
        return []
    return [name.rstrip("/") for name in listed if name not in gone]


def may_lie_in(folder: str, path: str) -> bool:
    """Whether a glob could stand for a file in a folder."""
    if "/" not in path.rstrip("/"):
        return True  # it matches at any depth
    for name, part in zip(folder.split("/"), path.strip("/").split("/"), strict=False):
        if part == "**":
            return True
        regex = to_regex(f"/{part}")
        if regex is None or not regex.match(name):
            return False
    return True


def ignored(root: Path, path: str) -> bool:
    """Whether the files of a glob are ones git ignores, a build or local settings, which may be missing on this machine
    only. Git is asked about one name the glob could stand for."""

    def sample(part: re.Match[str]) -> str:
        if part[0] == "**/":
            return ""
        return part[1] or ("~" if part[2] else part[3] or "x")  # `\[`, `[!a]`, `[ab]`, else a `*` or a `?`

    name = re.sub(r"\*\*/|\\(.)|\[([!^])?(.)[^\]]*\]|\*+|\?", sample, path.strip("/"))
    inside = f"{name}/x"  # what is in an ignored folder or file is ignored
    asked = subprocess.run(["git", "-C", str(root), "check-ignore", "--", inside], capture_output=True, check=False)
    return asked.returncode != 1  # 1 is a plain no; an error is a name git does not look at, such as one behind a link


def dead_paths(root: Path, changed: set[str]) -> list[Finding]:
    """A rule loads when a file of its `paths:` is read: once the file has moved, nothing says that it no longer does."""
    files = project_files(root)
    if not files:  # without git the project's own files are not told from builds and packages
        return []
    # A submodule, another repository or a link to a folder: git names it and not what is in it.
    closed = [name for name in files if (root / name).is_dir()]
    findings = []
    for path in rules(root):
        rel = path.relative_to(root).as_posix()
        for pattern, found in globs(path):
            if pattern.startswith("!"):  # takes files out of the paths above it
                continue
            regexes = compiled(found)
            if (
                any(regex.match(name) for regex in regexes for name in files)
                or any(may_lie_in(folder, one) for folder in closed for one in found)
                or any(ignored(root, one) for one in found)
            ):
                continue
            message = f"no file matches `{pattern}` of its paths: correct it, or take it out if the code is gone"
            causes = {name for name in changed if any(regex.match(name) for regex in regexes)}
            findings.append((rel, message, frozenset({rel, *causes})))
    return findings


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


def always_loaded(root: Path) -> list[Finding]:
    """Every session pays for such a rule, also one that never opens the code it speaks about."""
    findings = []
    for rule in rules(root):
        if frontmatter_paths(rule):
            continue
        size = kb(len(FRONTMATTER.sub("", text(rule)).encode()))
        rel = rule.relative_to(root).as_posix()
        message = f"no `paths:`, so Claude Code loads its {size} KB in every session"
        findings.append((rel, f"{message}: add them, unless every task needs the rule", frozenset({rel})))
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


def staged(root: Path) -> set[str]:
    """What the commit adds, changes or deletes, relative to the root; a rename as its two paths."""
    return set(git_names(root, "diff", "--cached", "--name-only", "--no-renames", "--relative"))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".")
    parser.add_argument("--memory-dir", help="the Claude Code memory folder of the project (found by default)")
    parser.add_argument("--strict", action="store_true", help="exit 1 when there are findings")
    parser.add_argument(
        "--staged", action="store_true", help="keep only the findings about what the commit adds, changes or deletes"
    )
    args = parser.parse_args(argv)
    root = Path(args.root)
    if not root.is_dir():  # before resolve(), which takes `typo/..` for the folder above
        print(f"docs_check: no such folder: {root}", file=sys.stderr)
        return 2
    root = root.resolve()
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
    softer = shape(root) + dead_paths(root, only or set())
    warnings = always_loaded(root)
    looked_at = [*checked_files(root), *(root / "docs" / "plans").glob("*.md")]
    if only is None:
        errors += softer + memory_index(memory)
        if (memory / "MEMORY.md").is_file():
            looked_at.append(memory / "MEMORY.md")
    else:  # git stages the file behind a link, a finding names the link: CLAUDE.md -> AGENTS.md
        only |= {p.relative_to(root).as_posix() for p in looked_at if relative(p.resolve(), root) in only}
        errors, warnings = ([f for f in found if f[2] & only] for found in (errors, softer + warnings))
    lines = [f"{where}: {message}" for where, message, _ in errors]
    lines += [f"warning: {where}: {message}" for where, message, _ in warnings]
    if lines:
        print("\n".join(lines))
    elif not looked_at:
        print(f"Nothing to check: no CLAUDE.md, AGENTS.md, rules or docs/ in {root}")
    elif only is None:
        print(f"No findings: {len(looked_at)} file(s) checked.")
    else:
        print("No findings in what the commit changes.")
    return 1 if errors and args.strict else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
