"""Measure a change for the review skill: code lines, code files, groups, critical paths and the tier its size gives.

    python3 -I review_measure.py [--base COMMIT] [--critical PATH]... [--security PATH]... [--code PATH]...
                                 [--critical-in DIR PATH]... [--security-in DIR PATH]... [--not-code PATH]... [--json]

The change is everything uncommitted in the repository the script is run in (with --base, everything since that
commit), new files included. git does the counting: `git diff` with the repository's own index, read and never
written, for the files git tracks, and `git diff --no-index` for each new one. The script only sorts the files into
code, tests, documents, data and assets, as step 1 of the skill says. Where it sorts a file wrongly, name the file with
--code or --not-code and it counts again.

The project's critical and security paths are written for people, in any form, so the agent reads them and passes each
with --critical or --security; git matches them against the changed files as it matches the lines of a .gitignore. What
needs judgement stays with the agent and is named in the last line of the report: call sites, a one-way door, the
user's request, a final review.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

DOCS = {".md", ".mdx", ".rst", ".txt", ".adoc"}
DATA = {".json", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".lock", ".ini", ".cfg"}
ASSETS = {
    *(".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".heic", ".bmp", ".ico", ".svg", ".tif", ".tiff"),  # images
    *(".ttf", ".otf", ".woff", ".woff2", ".eot"),  # fonts
    *(".mp3", ".wav", ".ogg", ".flac", ".m4a", ".mp4", ".mov", ".avi", ".mkv", ".webm"),  # audio and video
    *(".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".pdf"),  # archives, PDF
}
TEST_FOLDERS = {"tests", "test", "__tests__"}
READ_ONLY = ("-c", "diff.autoRefreshIndex=false")  # else `git diff` rewrites the index, and the project's hook runs
LIGHT_LINES, LIGHT_FILES, ENHANCED_FILES = 50, 1, 10  # the rows of the tier table of the skill


@dataclass
class Entry:
    path: str
    kind: str  # code, test, doc, data, asset
    lines: int = 0  # added plus deleted, as the tier counts them
    binary: bool = False
    old: str = ""  # the name before a rename
    read_by: str = ""  # for a document or data file: a code or test file that names it
    counted: bool = False  # counted as code
    why: str = ""  # why it is counted, when it is not code by its name


@dataclass
class Measure:
    base: str
    base_is: str  # HEAD, given, or "the empty tree: no commit yet"
    code_lines: int = 0
    code_files: int = 0
    groups: int = 1
    tier: str = "none"
    decided_by: str = "no code file changed"
    critical: list[str] = field(default_factory=list)
    security: list[str] = field(default_factory=list)
    given: dict[str, int] = field(default_factory=dict)  # how many paths of each kind the agent passed
    unknown: list[str] = field(default_factory=list)  # given with --code or --not-code and not in the change
    skipped: list[str] = field(default_factory=list)  # repositories inside this one: not measured
    entries: list[Entry] = field(default_factory=list)


def run(root: Path, *args: str, env: dict[str, str] | None = None, stdin: str | None = None) -> tuple[int, str, str]:
    given = None if stdin is None else stdin.encode("utf-8", "surrogateescape")
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False, env=env, input=given)
    return done.returncode, done.stdout.decode("utf-8", "surrogateescape"), done.stderr.decode("utf-8", "replace")


def git(
    root: Path, *args: str, ok: tuple[int, ...] = (0,), env: dict[str, str] | None = None, stdin: str | None = None
) -> str:
    code, out, err = run(root, *args, env=env, stdin=stdin)
    if code not in ok:  # a git that failed is said, never read as "nothing changed"
        raise SystemExit(f"git {' '.join(args)[:200]}: exit {code}: {err.strip()}")
    return out


def kind_of(path: str) -> str:
    """What a file is, from its name alone: a folder called docs does not make a program a document."""
    pure = PurePosixPath(path)
    name, suffix = pure.name.lower(), pure.suffix.lower()
    if suffix in ASSETS:
        return "asset"
    if suffix in DOCS:
        return "doc"
    if suffix in DATA:
        return "data"
    in_tests = bool(TEST_FOLDERS.intersection(part.lower() for part in pure.parts[:-1]))
    if in_tests or name.startswith("test_") or "_test." in name or ".test." in name or ".spec." in name:
        return "test"
    return "code"


def numstat(root: Path, base: str, *flags: str) -> dict[str, tuple[int, bool, str]]:
    """path -> (added plus deleted, binary, old name) of the tracked files changed since `base`; a renamed file under
    its new name."""
    tokens = git(root, *READ_ONLY, "diff", base, "--numstat", "-M", "-z", *flags).split("\0")
    found, at = {}, 0
    while at < len(tokens) and tokens[at]:
        added, deleted, path = tokens[at].split("\t", 2)
        at += 1
        old = ""
        if not path:  # a rename: the old and the new name follow as records of their own
            old, path = tokens[at], tokens[at + 1]
            at += 2
        binary = added == "-"
        found[path] = (0 if binary else int(added) + int(deleted), binary, old)
    return found


def new_files(root: Path) -> tuple[dict[str, tuple[int, bool]], list[str]]:
    """path -> (lines, binary) of the files git does not track and does not ignore, counted by git one by one, and the
    repositories inside this one, which are not measured."""
    listed = [path for path in git(root, "ls-files", "-o", "--exclude-standard", "-z").split("\0") if path]
    found = {}
    for path in listed:
        if path.endswith("/"):  # a folder with a repository of its own
            continue
        if os.path.islink(os.path.join(root, path)):
            found[path] = (1, False)  # as git counts a link it tracks: one line, the path the link holds
            continue
        code, out, err = run(root, "diff", "--no-index", "--numstat", "-z", "--", "/dev/null", "./" + path)
        if not out:  # the exit code is 1 for a difference and for a file git could not read alike
            raise SystemExit(f"git diff --no-index {path}: exit {code}: {err.strip()}")
        added = out.split("\t", 1)[0]
        found[path] = (0, True) if added == "-" else (int(added), False)
    return found, sorted(path for path in listed if path.endswith("/"))


def reader_of(root: Path, path: str) -> str:
    """A code or test file that names this file by its whole name: what the project's code reads is code."""
    plain = PurePosixPath(path).name
    if "\n" in plain:  # git reads a pattern of two lines as two patterns, and no line of code holds such a name
        return ""
    name = "".join("\\" + char if char in r".[]{}()*+?^$|\\" else char for char in plain)
    # `ru.md` is not named by `README.ru.md`, nor a name by a longer one in any alphabet; a folder before it is fine
    wide = ("grep", "-l", "-z", "-P", "--untracked", "-e", rf"(*UTF)(*UCP)(?<![\w.-]){name}(?![\w.-])")
    code, out, _ = run(root, *wide)
    if code > 1:  # a git built without PCRE, or a name that is not UTF-8: letters of ASCII only
        edge = "[^A-Za-z0-9_.-]"
        out = git(root, "grep", "-l", "-z", "-E", "--untracked", "-e", f"(^|{edge}){name}($|{edge})", ok=(0, 1))
    for other in filter(None, out.split("\0")):
        if other != path and kind_of(other) in ("code", "test"):
            return other
    return ""


def decided(globs: list[str], paths: list[str], ignore_case: str = "") -> dict[str, str]:
    """path -> the line of `globs` that takes it, read as git reads a .gitignore: a scratch repository holds the lines
    as its excludes and git says which line decides each path, so a later `!line` takes a path back."""
    paths = [path for path in paths if path]
    if not globs or not paths:
        return {}
    with tempfile.TemporaryDirectory(prefix="review-measure-") as scratch:
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        # nothing of the user's template for new repositories: a link in it would lead the lines into the user's file
        git(Path(scratch), "init", "-q", "--template=", env=env)
        lines = ["/" + glob[2:] if glob.startswith("./") else glob for glob in globs]
        Path(scratch, ".git", "info").mkdir()
        Path(scratch, ".git", "info", "exclude").write_text("\n".join(lines) + "\n", encoding="utf-8")
        asked = ["-c", "core.excludesFile=/dev/null", "check-ignore", "--no-index", "-v", "-z", "--stdin"]
        feed = "".join(f"./{path}\0" for path in paths)  # `./`: a file may be called `:(glob)x`, a pathspec to git
        if ignore_case:  # letter case matters as it does in the project, not as in the folder for temporary files
            asked[:0] = ["-c", f"core.ignoreCase={ignore_case}"]
        out = git(Path(scratch), *asked, ok=(0, 1), env=env, stdin=feed).split("\0")
    taken = {}
    for source, number, pattern, path in zip(out[0::4], out[1::4], out[2::4], out[3::4]):
        if source.endswith("exclude") and not pattern.startswith("!"):
            taken[path[2:]] = globs[int(number) - 1]
    return taken


def touched(globs: list[str], paths: list[str], ignore_case: str = "") -> list[str]:
    hit = set(decided(globs, paths, ignore_case).values())
    return [glob for glob in dict.fromkeys(globs) if glob in hit]


def measure(
    root: Path, base: str | None, critical: list[str], security: list[str], code: set[str], not_code: set[str]
) -> Measure:
    if base:  # a commit, or the empty tree a review before the first commit was given
        git(root, "rev-parse", "--verify", "-q", f"{base}^{{tree}}")
        result = Measure(git(root, "rev-parse", "--verify", base).strip(), "given")
    elif head := run(root, "rev-parse", "--verify", "-q", "HEAD")[1].strip():
        result = Measure(head, "HEAD")
    else:  # a new project before its first commit: every file is new, and the empty tree stands for the base
        result = Measure(git(root, "hash-object", "-t", "tree", "/dev/null").strip(), "the empty tree: no commit yet")
    plain, bare = numstat(root, result.base), numstat(root, result.base, "-w")
    new, result.skipped = new_files(root)
    entries: dict[str, Entry] = {}
    for path, (lines, binary, old) in plain.items():
        # only whitespace changed in the file: where indentation is syntax that changes behaviour, so the count stays
        entries[path] = Entry(path, kind_of(path), bare.get(path, (0, False, ""))[0] or lines, binary, old)
    for path, (lines, binary) in new.items():
        gone = entries[path].lines if path in entries else 0  # taken out of the index, left on disk: deleted and new
        entries[path] = Entry(path, kind_of(path), gone + lines, binary)
    result.unknown = sorted((code | not_code) - set(entries))
    result.given = {"critical": len(critical), "security": len(security)}
    paths = sorted(entries)
    ours = [name for path in paths if path not in not_code for name in (path, entries[path].old)]  # not another task's
    ignore_case = run(root, "config", "--type=bool", "core.ignoreCase")[1].strip()
    is_critical = decided(critical, ours, ignore_case)
    result.critical = [glob for glob in dict.fromkeys(critical) if glob in is_critical.values()]
    result.security = touched(security, ours, ignore_case)
    for entry in entries.values():
        if entry.kind in ("doc", "data") and not entry.binary:
            entry.read_by = reader_of(root, entry.path)
        if entry.path in not_code:
            entry.why = "not counted: --not-code"
        elif entry.path in code:
            entry.counted, entry.why = True, "counted: --code"
        elif entry.path in is_critical or entry.old in is_critical:
            entry.counted, entry.why = True, "a critical path"
        elif entry.read_by:
            entry.counted, entry.why = True, f"{entry.kind} that {entry.read_by} names"
        else:
            entry.counted = entry.kind == "code"
    result.entries = [entries[path] for path in paths]
    counted = [e for e in result.entries if e.counted]
    result.code_lines, result.code_files = sum(e.lines for e in counted), len(counted)
    if result.code_lines < 100 or result.code_files <= 2:
        result.groups = 1
    elif result.code_lines < 500:
        result.groups = 2
    else:
        result.groups = min(4, max(2, math.ceil(result.code_files / 3)))
    if not counted:
        return result
    if result.critical:
        result.tier, result.decided_by = "enhanced", f"a critical path: {', '.join(result.critical)}"
    elif result.code_files > ENHANCED_FILES:
        result.tier, result.decided_by = "enhanced", f"over {ENHANCED_FILES} files"
    elif result.code_lines <= LIGHT_LINES and result.code_files <= LIGHT_FILES:
        result.tier, result.decided_by = "light", f"up to {LIGHT_LINES} code lines in {LIGHT_FILES} file"
    elif result.code_lines > LIGHT_LINES:
        result.tier, result.decided_by = "normal", f"over {LIGHT_LINES} code lines"
    else:
        result.tier, result.decided_by = "normal", f"more than {LIGHT_FILES} file"
    return result


def report(result: Measure) -> str:
    lines = [f"base: {result.base} ({result.base_is})"]
    lines.append(f"code lines: {result.code_lines} in {result.code_files} files; groups: {result.groups}")
    for entry in result.entries:
        if entry.counted:
            note = "binary, no lines" if entry.binary else f"{entry.lines}"
            lines.append(f"  {entry.path}: {note}" + (f" - {entry.why}" if entry.why else ""))
    skipped = [e for e in result.entries if not e.counted]
    labels = (("test", "tests"), ("doc", "docs"), ("data", "data"), ("asset", "assets"), ("code", "by --not-code"))
    for kind, label in labels:
        names = [e.path for e in skipped if e.kind == kind]
        if names:
            lines.append(f"not counted, {label}: {', '.join(names)}")
    if result.skipped:
        lines.append(f"not measured, a repository of its own inside this one: {', '.join(result.skipped)}")
    for kind, hit in (("critical", result.critical), ("security", result.security)):
        count = result.given.get(kind, 0)
        none = f"none of the {count} given" if count else f"none given: pass the project's list with --{kind}"
        lines.append(f"{kind} paths touched: {', '.join(hit) or none}")
    if result.unknown:
        lines.append(f"not in the change, so nothing was done with them: {', '.join(result.unknown)}")
    lines.append(f"tier by size: {result.tier} - {result.decided_by}")
    lines.append(
        "still yours, and the higher tier wins: call sites (over 5 rules out light, over 20 is enhanced), a one-way"
        " door (enhanced), the user's request, a final review (at least normal)"
    )
    return "\n".join(lines)


def scoped_pattern(directory: str, pattern: str) -> str:
    """Anchor a nested instruction file's gitignore rule without broadening it to sibling directories."""
    folder = PurePosixPath(directory)
    if folder.is_absolute() or ".." in folder.parts or not folder.parts or "\n" in directory or "\r" in directory:
        raise ValueError("use a nested directory relative to the repository root")
    negate = pattern.startswith("!")
    body = pattern.removeprefix("!")
    if not body or pattern.startswith("#") or "\n" in body or "\r" in body:
        raise ValueError("expected a single path or glob")
    # A basename (including a directory name ending in /) matches at any depth below the declaring file.
    # Git ignores unescaped trailing spaces before interpreting a directory-only pattern.
    if "/" not in body.rstrip(" ").rstrip("/"):
        body = "**/" + body
    else:
        body = body.removeprefix("./").removeprefix("/")
    # Directory names are literal even if the repository uses names such as routes/[id].
    prefix = "".join("\\" + c if c in "\\*?[]" else c for c in folder.as_posix())
    return ("!" if negate else "") + f"/{prefix}/{body}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="a folder of the repository; default: this one")
    parser.add_argument("--base", help="the commit a final review starts from; default: the uncommitted change")
    listed = "a path or glob the project lists under"
    parser.add_argument("--critical", action="append", default=[], metavar="PATH", help=f"{listed} Critical paths")
    parser.add_argument("--security", action="append", default=[], metavar="PATH", help=f"{listed} Security paths")
    for name in ("critical", "security"):
        parser.add_argument(
            f"--{name}-in",
            action="append",
            dest=name,
            nargs=2,
            metavar=("DIR", "GLOB"),
            help=f"{name} rule from DIR, relative to the repository root",
        )
    parser.add_argument("--code", action="append", default=[], metavar="PATH", help="count this file as code")
    parser.add_argument("--not-code", action="append", default=[], metavar="PATH", help="do not count this file")
    parser.add_argument("--json", action="store_true")

    # Python versions disagree about option-like operands of nargs=2. Protect literal
    # names without consuming a real option when a directory or pattern was omitted.
    def is_option(token: str) -> bool:
        if token == "--":
            return True
        if not token.startswith("--"):
            return False
        name, equals, _ = token.partition("=")
        # Keep argparse's exact names and unique long-option abbreviations. A flag
        # without an operand cannot take "=value", so --json=old.txt is a filename.
        options = parser._option_string_actions
        matches = [name] if name in options else [key for key in options if key.startswith(name)]
        return len(matches) == 1 and (not equals or options[matches[0]].nargs != 0)

    tokens = list(sys.argv[1:] if argv is None else argv)
    for i, option in enumerate(tokens):
        if option not in ("--critical-in", "--security-in"):
            continue
        operands = tokens[i + 1 : i + 3]
        if len(operands) != 2 or any(is_option(arg) for arg in operands):
            parser.error(f"argument {option}: expected 2 arguments")
        directory, pattern = operands
        if directory.startswith("-"):
            tokens[i + 1] = "./" + directory
        if pattern.startswith("-"):
            tokens[i + 2] = "\\" + pattern
    args = parser.parse_args(tokens)
    code, top, _ = run(args.root, "rev-parse", "--show-toplevel") if args.root.is_dir() else (1, "", "")
    if code:
        print(f"{args.root} is not a git repository", file=sys.stderr)
        return 2
    root = Path(os.path.realpath(top.strip()))  # the whole change, wherever in the repository the agent stands
    here = os.path.realpath(args.root)  # a folder reached through a link is the folder itself

    def from_top(given: str) -> str:
        """A path as the agent wrote it - from where it stands, with `./`, or absolute - as git names the file. Only
        the folder is followed through links: a link named here is the link, not the file it points to."""
        joined = os.path.normpath(os.path.join(here, given))
        path = Path(os.path.realpath(os.path.dirname(joined)), os.path.basename(joined))
        return path.relative_to(root).as_posix() if path.is_relative_to(root) else given

    def patterns(items: list[str | list[str]]) -> list[str]:
        try:
            return [item if isinstance(item, str) else scoped_pattern(*item) for item in items]
        except ValueError as exc:
            parser.error(str(exc))

    given = (
        patterns(args.critical),
        patterns(args.security),
        {from_top(p) for p in args.code},
        {from_top(p) for p in args.not_code},
    )
    result = measure(root, args.base, *given)
    text = json.dumps(asdict(result), indent=1) if args.json else report(result)
    sys.stdout.buffer.write((text + "\n").encode("utf-8", "backslashreplace"))  # a name may hold any bytes
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
