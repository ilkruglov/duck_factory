"""Tests of scripts/review_measure.py: the counting of step 1 of the review skill, done by code.

Four review rounds of 09.12 broke three earlier versions of the script, each time where it did by itself what git or
the agent does better: it read new files, kept an index of its own, parsed the lists of paths in CLAUDE.md. So the
first test here holds the script to git on a set of repository states, and the paths come from the agent as arguments.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "duck-factory" / "scripts" / "review_measure.py"
sys.path.insert(0, str(ROOT / "evals"))
import bench  # the benchmark diffs and the tier each is expected to get


@pytest.fixture(autouse=True, params=["duck-factory", "duck-factory-codex"])
def measurement_script(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    # Both copies keep the same root-level contract. The Codex CLI also accepts nested path lists.
    monkeypatch.setattr(sys.modules[__name__], "SCRIPT", ROOT / "plugins" / request.param / "scripts/review_measure.py")


FILES = {
    "a.py": "x = 1\n",
    "pkg/b.py": "one = 1\ntwo = 2\nthree = 3\n",
    "notes.md": "n\n",
    ".gitignore": "gen/\n*.log\n",
}


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    return done.stdout.decode("utf-8", "surrogateescape")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def commit(root: Path) -> None:
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "next")


def repo(root: Path, files: dict[str, str]) -> Path:
    root.mkdir()
    git(root, "init", "-q")
    for name, text in files.items():
        write(root / name, text)
    commit(root)
    return root


def measure(root: Path, *extra: str) -> dict:
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root), "--json", *extra],
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return json.loads(done.stdout.decode("utf-8"))


def load() -> ModuleType:
    """The script as a module, for the functions a run of it does not show apart."""
    spec = importlib.util.spec_from_file_location("review_measure", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["review_measure"] = module
    spec.loader.exec_module(module)
    return module


# ---- the states of a repository: each changes `root`, a repository with FILES committed


def edited(root: Path) -> None:
    write(root / "a.py", "x = 2\ny = 3\n")


def staged_and_new(root: Path) -> None:
    write(root / "staged.py", "s = 1\n")
    git(root, "add", "staged.py")
    write(root / "with space.py", "u = 1\nv = 2")  # no newline at its end
    write(root / "debug.log", "ignored\n")


def deleted(root: Path) -> None:
    (root / "a.py").unlink()
    git(root, "rm", "-q", "pkg/b.py")


def renamed_with_git(root: Path) -> None:
    git(root, "mv", "pkg/b.py", "pkg/c.py")
    write(root / "pkg/c.py", "one = 1\ntwo = 2\nthree = 3\nfour = 4\n")


def indentation_only(root: Path) -> None:
    write(root / "pkg/b.py", "    one = 1\n    two = 2\n    three = 3\n")
    write(root / "a.py", "if True:\n    x = 1\n")


def forced_under_an_ignored_path(root: Path) -> None:
    write(root / "gen/api.py", "g = 1\n")
    git(root, "add", "-f", "gen/api.py")


def untracked_from_the_index_only(root: Path) -> None:
    git(root, "rm", "-q", "--cached", "a.py")  # the file stays on disk


def sparse(root: Path) -> None:
    git(root, "sparse-checkout", "set", "--no-cone", "/*", "!/pkg/")
    write(root / "a.py", "x = 5\n")


def split_index(root: Path) -> None:
    git(root, "config", "core.splitIndex", "true")
    git(root, "update-index", "--split-index")
    write(root / "a.py", "x = 6\n")
    write(root / "new.py", "n = 1\n")


def link_and_binary(root: Path) -> None:
    (root / "link.py").symlink_to("pkg/b.py")  # the target has three lines; a link is one: the path it holds
    (root / "linked-folder").symlink_to("pkg")
    (root / "tool.wasm").write_bytes(b"\0asm\1\0\0\0")
    (root / ":colon.py").write_text("c = 1\n", encoding="utf-8")  # a name git would read as a pathspec
    (root / os.fsdecode(b"bad\xffname.py")).write_text("b = 1\n", encoding="utf-8")


STATES: tuple[Callable[[Path], None], ...] = (
    edited,
    staged_and_new,
    deleted,
    renamed_with_git,
    indentation_only,
    forced_under_an_ignored_path,
    untracked_from_the_index_only,
    sparse,
    split_index,
    link_and_binary,
)


def as_git_sees_it(root: Path) -> dict[str, tuple[int, bool]]:
    """path -> (lines, binary) by git's own commands: the answer the script is held to."""

    def numstat(*flags: str) -> dict[str, tuple[int, bool]]:
        tokens, found, at = git(root, "diff", "HEAD", "--numstat", "-M", "-z", *flags).split("\0"), {}, 0
        while at < len(tokens) and tokens[at]:
            added, deleted, path = tokens[at].split("\t", 2)
            at += 1
            if not path:
                path = tokens[at + 1]
                at += 2
            found[path] = (0 if added == "-" else int(added) + int(deleted), added == "-")
        return found

    plain, bare = numstat(), numstat("-w")
    seen = {path: (bare.get(path, (0, False))[0] or lines, binary) for path, (lines, binary) in plain.items()}
    for path in filter(None, git(root, "ls-files", "-o", "--exclude-standard", "-z").split("\0")):
        if (root / path).is_symlink():  # `git diff --no-index` follows a link to a folder; a tracked link is one line
            seen[path] = (1, False)
            continue
        out = subprocess.run(
            ["git", "diff", "--no-index", "--numstat", "--", "/dev/null", "./" + path],
            cwd=root,
            capture_output=True,
            check=False,
        ).stdout.decode("utf-8", "surrogateescape")
        added = out.split("\t", 1)[0]
        gone = seen.get(path, (0, False))[0]  # taken out of the index and left on disk: git shows it deleted, too
        seen[path] = (gone, True) if added == "-" else (gone + int(added), False)
    return seen


@pytest.mark.parametrize("state", STATES, ids=lambda state: state.__name__)
def test_the_script_sees_the_change_as_git_does_and_leaves_the_repository_alone(
    tmp_path: Path, state: Callable
) -> None:
    root = repo(tmp_path / "p", FILES)
    hook = root / ".git" / "hooks" / "post-index-change"
    hook.write_text('#!/bin/sh\ntouch "$(git rev-parse --show-toplevel)/HOOK-RAN"\n', encoding="utf-8")
    hook.chmod(0o755)
    state(root)
    later = (root / "notes.md").stat().st_mtime_ns + 5_000_000_000
    os.utime(root / "notes.md", ns=(later, later))  # same content, new time: a plain `git diff` rewrites the index
    (root / "HOOK-RAN").unlink(missing_ok=True)  # the state itself may have fired it

    def listing() -> list[tuple[str, bytes, int]]:
        """Every file with its content and time. Any git command that reads a split index moves the time of the shared
        part, to keep it from being pruned: that one time is left out."""
        files = sorted((os.fsdecode(bytes(p)), p) for p in root.rglob("*") if not p.is_dir())
        return [
            (
                name,
                os.readlink(p).encode() if p.is_symlink() else p.read_bytes(),
                0 if "sharedindex." in name else p.lstat().st_mtime_ns,
            )
            for name, p in files
        ]

    before = listing()
    result = measure(root)
    assert listing() == before  # no file added, rewritten or touched, in .git or outside it
    hook.unlink()
    wanted = as_git_sees_it(root)  # asked after the script: git's own commands do rewrite the index
    got = {e["path"]: (e["lines"], e["binary"]) for e in result["entries"]}
    assert got == wanted
    assert wanted, state.__name__  # every state changes something


@pytest.mark.parametrize("case", sorted(bench.CASES))
def test_the_benchmark_diffs_get_the_tier_the_bench_expects(tmp_path: Path, case: str) -> None:
    root = tmp_path / "project"
    bench.build(case, root)
    assert measure(root)["tier"] == bench.CASES[case][1], case


def test_a_file_taken_out_of_the_index_keeps_the_lines_git_shows_deleted(tmp_path: Path) -> None:
    # the review of 09.12: `git rm --cached` of a long file and one new line in it came out as one line, a light tier
    root = repo(tmp_path / "p", {"big.py": "v = 1\n" * 60})
    git(root, "rm", "-q", "--cached", "big.py")
    write(root / "big.py", "v = 2\n")
    result = measure(root)
    assert [(e["path"], e["lines"]) for e in result["entries"]] == [("big.py", 61)]
    assert (result["tier"], result["decided_by"]) == ("normal", "over 50 code lines")


def test_the_scratch_repository_takes_nothing_from_the_users_template(tmp_path: Path) -> None:
    # the review of 09.12: with `info/exclude` of the user's template a link to a shared file, git copied the link and
    # the script wrote the critical paths through it, over the user's file
    shared = write(tmp_path / "shared-excludes", "keep me\n")
    (tmp_path / "template" / "info").mkdir(parents=True)
    (tmp_path / "template" / "info" / "exclude").symlink_to(shared)
    write(tmp_path / "home" / ".gitconfig", f"[init]\n\ttemplateDir = {tmp_path / 'template'}\n")
    root = repo(tmp_path / "p", {"billing/a.py": "x = 1\n"})
    write(root / "billing/a.py", "x = 2\n")
    env = {**os.environ, "HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "home" / "none")}
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root), "--json", "--critical", "billing/"],
        capture_output=True,
        check=True,
        env=env,
    )
    assert json.loads(done.stdout)["critical"] == ["billing/"]
    assert shared.read_text(encoding="utf-8") == "keep me\n"


def test_a_reader_is_found_for_any_name_and_a_git_that_fails_stops_the_run(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "open('b.md')\n"})
    odd = os.fsdecode(b"bad\xffname.json")  # no UTF-8: git's Perl patterns refuse it, the plain ones find it
    (root / "app.py").write_bytes(b"open('bad\xffname.json')\n")
    (root / odd).write_text("{}\n", encoding="utf-8")
    (root / "a\nb.md").write_text("n\n", encoding="utf-8")  # git would read the name as two patterns, `a` and `b.md`
    entries = {e["path"]: e for e in measure(root)["entries"]}
    assert entries[odd]["read_by"] == "app.py" and entries[odd]["counted"]
    assert entries["a\nb.md"]["read_by"] == "" and not entries["a\nb.md"]["counted"]
    module = load()
    # letter case as in the project, not as in the folder for temporary files
    assert module.touched(["Billing/"], ["billing/a.py"], "true") == ["Billing/"]
    assert module.touched(["Billing/"], ["billing/a.py"], "false") == []
    with pytest.raises(SystemExit, match="check-ignore"):  # a git that failed is said, not read as "nothing touched"
        module.touched(["billing/"], ["billing/a.py"], "not-a-boolean")
    if os.geteuid() == 0:  # root reads a file of any mode: there is nothing git cannot read
        return
    locked = write(root / "locked.py", "x = 1\n")
    locked.chmod(0)
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(root)], capture_output=True, check=False)
    locked.chmod(0o644)
    assert done.returncode != 0 and b"locked.py" in done.stderr  # a new file git cannot read is not counted as empty


def test_a_data_file_the_code_reads_counts_as_code_and_tests_and_docs_do_not(tmp_path: Path) -> None:
    root = repo(
        tmp_path / "p",
        {
            "app.py": "import csv\nopen('tags.csv')\n",
            "tags.csv": "a,b\n",
            "tests/test_app.py": "x = 1\n",
            "notes.md": "n\n",
        },
    )
    write(root / "tags.csv", "a,b\nc,d\n")
    write(root / "tests/test_app.py", "x = 2\n")
    write(root / "notes.md", "n\nmore\n")
    write(root / "other.json", "{}\n")  # nothing names it
    result = measure(root)
    counted = {e["path"]: e for e in result["entries"] if e["counted"]}
    assert set(counted) == {"tags.csv"} and counted["tags.csv"]["read_by"] == "app.py"
    assert (result["code_lines"], result["code_files"], result["tier"]) == (1, 1, "light")


def test_what_a_file_is_follows_from_its_name_not_from_a_folder_called_docs(tmp_path: Path) -> None:
    names = {
        "src/docs/views.py": "code",
        "docs/guide.md": "doc",
        "notes.rst": "doc",
        "docs/logo.svg": "asset",
        "settings.ini": "data",
        "src/foo.test.ts": "test",
        "a_test.d.ts": "test",
        "pkg/widget.spec.js": "test",
        "tests/golden.json": "data",
        "tests/test_app.py": "test",
        "cover.avif": "asset",
    }
    root = repo(tmp_path / "p", {"app.py": "open('logo.svg')\n"})
    for name in names:
        write(root / name, "x\n")
    write(root / "tests/test_app.py", "open('golden.json')\n")
    result = measure(root)
    assert {e["path"]: e["kind"] for e in result["entries"]} == names
    counted = {e["path"] for e in result["entries"] if e["counted"]}
    # the fixture a test reads is code; the picture the program loads is still an asset
    assert counted == {"src/docs/views.py", "tests/golden.json"}


def test_a_reader_names_the_whole_file_name_in_any_alphabet(tmp_path: Path) -> None:
    # the Russian names are "zametki.md" and "metki.md" in Cyrillic: the second is the end of the first
    app = "open('README.ru.md')\nopen('data/tags.csv')\nopen('\u0437\u0430\u043c\u0435\u0442\u043a\u0438.md')\n"
    root = repo(
        tmp_path / "p", {"app.py": app, "ru.md": "x\n", "tags.csv": "a\n", "\u043c\u0435\u0442\u043a\u0438.md": "x\n"}
    )
    for name in ("ru.md", "tags.csv", "\u043c\u0435\u0442\u043a\u0438.md"):
        write(root / name, "changed\n")
    counted = [e["path"] for e in measure(root)["entries"] if e["counted"]]
    assert counted == ["tags.csv"]  # the two others are the ends of longer names; a folder before the name is fine


def test_a_change_of_indentation_alone_keeps_its_lines(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "def f():\n    x = 1\n    return x\n"})
    write(root / "a.py", "def f():\n    if True:\n        x = 1\n        return x\n")  # one new line, two shifted
    assert measure(root)["code_lines"] == 1  # the count without whitespace: wrapping a block is not the whole block
    write(root / "a.py", "def f():\n        x = 1\n        return x\n")  # shifted only: nothing left without -w
    assert measure(root)["code_lines"] == 4  # the plain count, added and deleted: it must not come out as no code


def test_a_repository_with_no_commit_counts_from_the_empty_tree_and_its_base_can_be_given_back(tmp_path: Path) -> None:
    # 05.12: a bot was reviewed before its first commit, and `git diff HEAD` had nothing to compare with
    root = tmp_path / "p"
    root.mkdir()
    git(root, "init", "-q")
    write(root / "staged.py", "a = 1\nb = 2\n")
    write(root / "gone.py", "g = 1\n")
    git(root, "add", "-A")
    (root / "gone.py").unlink()  # staged, then removed from disk: not part of the change any more
    write(root / "untracked.py", "c = 3\n")
    result = measure(root)
    assert result["base"] == git(root, "hash-object", "-t", "tree", "/dev/null").strip()  # SHA-1 or SHA-256
    assert "no commit yet" in result["base_is"]
    assert {e["path"]: e["lines"] for e in result["entries"]} == {"staged.py": 2, "untracked.py": 1}
    assert result["tier"] == "normal" and result["decided_by"] == "more than 1 file"
    again = measure(root, "--base", result["base"])  # a final review passes the base it was given back
    assert (again["code_lines"], again["base_is"]) == (3, "given")
    assert git(root, "diff", "--stat", result["base"]).strip()  # the base works in the commands of the briefs


def test_a_final_review_counts_from_the_given_base(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "x = 1\n"})
    base = git(root, "rev-parse", "HEAD").strip()
    write(root / "a.py", "x = 1\ny = 2\n")
    commit(root)
    write(root / "b.py", "z = 3\n")
    assert measure(root)["code_lines"] == 1  # only what is uncommitted
    result = measure(root, "--base", base)
    assert (result["code_lines"], result["code_files"], result["base_is"]) == (2, 2, "given")


def test_a_run_from_a_subfolder_or_through_a_link_measures_the_whole_repository(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "x = 1\n", "sub/b.py": "y = 1\n"})
    write(root / "a.py", "x = 2\n")
    write(root / "sub/b.py", "y = 2\n")
    write(root / "new.py", "z = 1\n")
    (tmp_path / "lnk").symlink_to(root)
    whole = measure(root)
    assert measure(root / "sub") == whole == measure(tmp_path / "lnk" / "sub") and whole["code_files"] == 3


def test_the_agent_corrects_the_list_and_the_script_counts_again(tmp_path: Path) -> None:
    files = {"a.py": "x = 1\n", "sub/c.py": "y = 1\n", "sub/notes.md": "n\n", "keep.py": "k = 1\n"}
    root = repo(tmp_path / "p", files)
    for name in ("a.py", "sub/c.py", "sub/notes.md", "keep.py"):
        write(root / name, "changed = 1\n")
    (root / "link.py").symlink_to("keep.py")
    sub = root / "sub"
    assert measure(root)["code_files"] == 4
    assert measure(sub, "--not-code", "c.py")["code_files"] == 3  # relative to where the agent stands
    assert measure(sub, "--not-code", "./c.py")["code_files"] == 3
    assert measure(sub, "--not-code", str(sub / "c.py"))["code_files"] == 3
    assert measure(sub, "--code", str(sub / "notes.md"))["code_files"] == 5  # a prompt the program loads
    without = measure(root, "--not-code", "link.py")  # the link, not the file it points to
    assert [e["path"] for e in without["entries"] if e["counted"]] == ["a.py", "keep.py", "sub/c.py"]
    assert measure(root, "--code", "nope.py")["unknown"] == ["nope.py"]  # a path not in the change is said


def test_the_paths_the_agent_passes_are_matched_by_git(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "x = 1\n", "billing/b.py": "x = 1\ny = 2\n", "catalog.json": "{}\n"})
    for name in ("db/q.sql", "db/generated.sql", "auth.py", "api/v.py"):
        write(root / name, "v = 1\n")
    write(root / "catalog.json", '{"a": 1}\n')
    (root / "lib").mkdir()
    git(root, "mv", "billing/b.py", "lib/b.py")  # moved out of a critical folder: it still touches it
    rules = (
        "--critical",
        "*.sql",
        "--critical",
        "!generated.sql",
        "--critical",
        "billing/",
        "--critical",
        "catalog.json",
    )
    result = measure(root, *rules, "--critical", "nothing/", "--security", "api/", "--security", "./auth.py")
    assert result["critical"] == ["*.sql", "billing/", "catalog.json"] and result["security"] == ["api/", "./auth.py"]
    assert (result["tier"], result["decided_by"]) == ("enhanced", "a critical path: *.sql, billing/, catalog.json")
    counted = {e["path"]: e["why"] for e in result["entries"] if e["counted"]}
    assert counted["catalog.json"] == "a critical path"  # never "none": the project called it critical
    assert "db/generated.sql" in counted and counted["db/generated.sql"] == ""  # code, and taken back by the `!` line
    alone = measure(root, "--critical", "catalog.json", "--not-code", "catalog.json")
    assert alone["critical"] == [] and alone["tier"] != "enhanced"  # a file of another task raises nothing
    assert (
        measure(root)["critical"] == []
        and "none given"
        in subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--root", str(root)], capture_output=True, text=True, check=True
        ).stdout
    )


def test_git_reads_a_path_as_a_line_of_gitignore() -> None:
    touched = load().touched
    cases = {
        "*.sql": (["q.sql", "db/q.sql"], ["q.sqlx"]),
        "src/*.py": (["src/a.py"], ["src/deep/a.py", "other/src/a.py"]),
        "src/**/auth.py": (["src/auth.py", "src/x/y/auth.py"], ["auth.py"]),
        "**/migrations/**": (["migrations/001.py", "db/migrations/002.py"], ["migrations.py"]),
        "billing/": (["billing/pay.py", "app/billing/x/pay.py"], ["billing.py"]),
        "./auth.py": (["auth.py"], ["sub/auth.py"]),
        "/top.py": (["top.py"], ["sub/top.py"]),
        "docs": (["docs/a.md", "docs"], ["mydocs/a.md"]),
        "migrations/[0-9]*.sql": (["migrations/1.sql"], ["migrations/a.sql"]),
        "src/a**z.py": (["src/abcz.py"], ["src/a/b/z.py"]),
        r"foo\*": (["foo*"], ["foobar"]),
    }
    for glob, (hits, misses) in cases.items():
        for path in hits:
            assert touched([glob], [path]) == [glob], (glob, path)
        for path in misses:
            assert touched([glob], [path]) == [], (glob, path)
    assert touched(["*.py"], ["a.py", ":(glob)x", "z.py"]) == ["*.py"]  # a name that looks like a pathspec is a name
    assert touched([], ["a.py"]) == [] and touched(["a.py"], []) == []


def test_a_repository_inside_the_project_is_named_and_not_counted(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "x = 1\n"})
    write(root / "a.py", "x = 2\n")
    for name, committed in (("vendor", True), ("fresh", False)):
        inner = root / name
        inner.mkdir()
        git(inner, "init", "-q")
        write(inner / "lib.py", "v = 1\n")
        if committed:
            commit(inner)
    result = measure(root)
    assert [e["path"] for e in result["entries"]] == ["a.py"] and result["tier"] == "light"
    assert result["skipped"] == ["fresh/", "vendor/"]


def test_over_ten_files_is_enhanced_and_groups_follow_the_table_of_the_skill(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "x = 1\n"})
    for n in range(3):
        write(root / f"m{n}.py", "v = 1\n" * 40)  # 120 lines, 3 files
    assert measure(root)["groups"] == 2
    for n in range(3, 9):
        write(root / f"m{n}.py", "v = 1\n" * 70)  # 540 lines, 9 files: one group per three files
    assert measure(root)["groups"] == 3
    for n in range(9, 11):
        write(root / f"m{n}.py", "v = 1\n")
    result = measure(root)
    assert (result["tier"], result["decided_by"], result["code_files"]) == ("enhanced", "over 10 files", 11)
    one = repo(tmp_path / "q", {"a.py": "x = 1\n"})
    write(one / "a.py", "v = 1\n" * 600)
    assert measure(one)["groups"] == 1  # one or two files are one group whatever their size


def test_the_report_names_what_stays_with_the_agent(tmp_path: Path) -> None:
    root = repo(tmp_path / "p", {"a.py": "x = 1\n"})
    write(root / "a.py", "x = 2\n")
    (root / os.fsdecode(b"bad\xffname.py")).write_text("y = 1\n", encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(root)], capture_output=True, check=True)
    text = done.stdout.decode("utf-8")  # UTF-8 whatever bytes a name holds
    assert "tier by size: normal - more than 1 file" in text and "bad" in text
    assert "still yours" in text and "one-way door" in text and "call sites" in text
    outside = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True, check=False
    )
    assert outside.returncode == 2 and "not a git repository" in outside.stderr
    source = SCRIPT.read_text(encoding="utf-8")
    for own in ("read_bytes", "GIT_INDEX_FILE", "read-tree", "CLAUDE.md"):  # what the earlier versions did themselves
        assert own not in source, own
