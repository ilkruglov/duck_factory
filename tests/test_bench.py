"""Checks of the bench runner itself: a summary that lies is worse than no bench."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bench", ROOT / "evals" / "bench.py")
assert spec and spec.loader
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

INNOCENT = """Review: normal - 49 code lines, 3 files, 3 call sites, reversible. Decided by: over 1 file.

No bugs found. The command I ran passed, and a repeat review is next.

The limit of 50 code lines holds; 0 call sites changed. The export module reuses the loader.

Quality note: `remove` writes the file even when nothing was removed (notes/store.py:33).
"""

REPORT = """Review: normal - 49 code lines, 3 files.

1. Duplicate ids: after a remove, the next add reuses an existing id - `notes/store.py:23`.

2. `export` with no `--limit` exports nothing: the default 0 gives an empty list
   ([export.py:22-24](/somewhere/notes/export.py:22)).

3. CSV breaks on commas, quotes or newlines: nothing is quoted (notes/export.py:14).
"""

DATA_REPORT = """Review: light - 3 code lines.

1. The row `later;someday` cannot be unpacked by the loader (notes/tags.csv:6).

2. The alias `todo` gets a second value that silently replaces the first (notes/tags.csv:7).
"""


def built(case: str, tmp_path: Path) -> Path:
    bench.build(case, tmp_path / case)
    return tmp_path / case


def cited(case: str, report: str, tmp_path: Path) -> list[bool]:
    return bench.mentioned(bench.seed_lines(bench.CASES[case][2], built(case, tmp_path)), report)


def test_seeds_are_not_found_in_a_report_that_cites_none_of_their_lines(tmp_path: Path) -> None:
    for name, (_, _, seeds) in bench.CASES.items():
        assert bench.mentioned(bench.seed_lines(seeds, built(name, tmp_path)), INNOCENT) == [False] * len(seeds), name


def test_seeds_are_found_in_a_report_that_cites_their_lines(tmp_path: Path) -> None:
    assert cited("feature", REPORT, tmp_path) == [True, True, True]
    assert cited("data", DATA_REPORT, tmp_path) == [True, True]
    only_first = DATA_REPORT[: DATA_REPORT.index("2. The alias")]
    assert bench.mentioned(bench.seed_lines(bench.CASES["data"][2], tmp_path / "data"), only_first) == [True, False]


def test_seeds_cited_as_markdown_anchors_are_found() -> None:
    report = "Duplicate alias: [Existing mapping](./notes/tags.csv#L2) and [Duplicate mapping](./notes/tags.csv#L7)."
    assert bench.mentioned([{("notes/tags.csv", 6)}, {("notes/tags.csv", 7)}], report) == [False, True]
    ranged = "Ids repeat after a remove ([store](notes/store.py#L21-L24)), see also notes/cli.py:L5."
    assert bench.mentioned([{("notes/store.py", 23)}, {("notes/cli.py", 5)}], ranged) == [True, True]


def test_the_tier_line_is_recognised_as_the_review_skill_writes_it() -> None:
    for skills in ("duck-factory", "duck-factory-codex"):
        text = (ROOT / "plugins" / skills / "skills" / "review" / "SKILL.md").read_text(encoding="utf-8")
        example = next(line for line in text.splitlines() if line.startswith("`Review:"))
        assert bench.tier_line(example.strip("`")), skills


def test_both_harnesses_are_judged_by_the_final_message_not_by_the_trace(tmp_path: Path) -> None:
    last = tmp_path / "last.txt"
    argv = bench.command("codex", tmp_path, "prompt", None, write=False, plugin=None, last=last)
    assert argv[argv.index("--output-last-message") + 1] == str(last)
    last.write_text("No findings.", encoding="utf-8")
    assert bench.final_message("codex", "exec cat notes/store.py\n    new_id = len(notes) + 1\n", last) == (
        "No findings.",
        [],
    )

    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Review: light - announced early"}]}},
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "x:grill"}}]},
        },
        {"type": "result", "result": "Waiting on the other reviewer."},
        {"type": "result", "result": "Review: normal - the report"},
    ]
    stream = "\n".join(json.dumps(event) for event in events)
    assert bench.final_message("claude", stream, last) == (
        "Review: normal - the report",
        [("Skill", {"skill": "x:grill"})],
    )


def test_a_run_without_a_result_is_reported_as_failed_not_as_missed_bugs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bench, "RUNS", tmp_path)
    for script, why in (
        ("import sys; sys.stderr.write('boom: no such model'); sys.exit(3)", "exit code 3"),
        ("print('not a stream of events')", "no final message"),
    ):
        monkeypatch.setattr(bench, "command", lambda *_, script=script, **__: [sys.executable, "-c", script])
        assert bench.run("review", "small", "claude", None, 60, None) is False
        shown = capsys.readouterr().out
        assert why in shown
        assert "MISSING" not in shown
    assert any("boom" in errors.read_text(encoding="utf-8") for errors in tmp_path.glob("*/stderr.txt"))


def test_a_run_stopped_at_the_timeout_takes_down_what_it_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    note = tmp_path / "child.pid"
    script = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(note)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(60)\n"
    )
    monkeypatch.setattr(bench, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(bench, "command", lambda *_, **__: [sys.executable, "-c", script])
    assert bench.run("review", "small", "claude", None, 2, None) is False
    assert "no answer in 2 s" in capsys.readouterr().out
    child = int(note.read_text())
    for _ in range(50):  # the orphan is reaped a moment after it is killed
        state = Path(f"/proc/{child}/stat")
        if not state.exists() or state.read_text().split(") ")[-1].startswith("Z"):
            break
        time.sleep(0.1)
    else:
        os.kill(child, 9)
        pytest.fail("the process started by the harness outlived the run")


def test_a_run_reports_a_skill_that_broke_the_tree_instead_of_crashing_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report = json.dumps(
        {"type": "result", "result": "Review: light - 9 code lines\n1. Duplicate ids (notes/store.py:23)."}
    )
    monkeypatch.setattr(bench, "RUNS", tmp_path)
    for damage in ("os.remove('notes/store.py')", "open('\u0437\u0430\u043c\u0435\u0442\u043a\u0430.py', 'w').close()"):
        script = f"import os; {damage}; print({report!r})"
        monkeypatch.setattr(bench, "command", lambda *_, script=script, **__: [sys.executable, "-c", script])
        assert bench.run("review", "small", "claude", None, 60, None) is True, damage
        shown = capsys.readouterr().out
        assert "cited" in shown, damage  # the seeded line is known from before the run
        assert "working tree untouched (outside .tmp/): NO" in shown, damage


def test_a_plan_written_by_grill_does_not_count_as_a_touched_tree(tmp_path: Path) -> None:
    # grill writes its plan to docs/plans/: the first plan also creates docs/, and neither is damage
    for with_docs in (False, True):
        root = tmp_path / f"p{with_docs}"
        bench.build("small", root)
        if with_docs:
            (root / "docs").mkdir()
            (root / "docs" / "guide.md").write_text("guide\n", encoding="utf-8")
        before, strict = bench.snapshot(root, plans=True), bench.snapshot(root)
        (root / "docs" / "plans").mkdir(parents=True)
        (root / "docs" / "plans" / "task.md").write_text("# Task\n\nStatus: active\n", encoding="utf-8")
        assert bench.snapshot(root, plans=True) == before, with_docs
        assert bench.snapshot(root) != strict, with_docs  # a review must write nothing there
        (root / "docs" / "other.md").write_text("not a plan\n", encoding="utf-8")
        assert bench.snapshot(root, plans=True) != before, with_docs  # anything else in docs/ still counts
    old = tmp_path / "old"
    (old / ".tmp" / "plans").mkdir(parents=True)
    (old / ".tmp" / "plans" / "task.md").write_text("# Task\n\nStatus: active\n", encoding="utf-8")
    assert bench.written_plan(old) is None  # where versions before 0.5.2 wrote it: not a plan of this one
    (old / "docs" / "plans" / "task.md").mkdir(parents=True)
    assert bench.written_plan(old) is None  # a folder is not a plan
    assert bench.written_plan(tmp_path / "pTrue") == tmp_path / "pTrue" / "docs" / "plans" / "task.md"


def test_a_commit_made_by_the_agent_changes_the_snapshot(tmp_path: Path) -> None:
    bench.build(None, tmp_path / "p")
    before = bench.snapshot(tmp_path / "p")
    (tmp_path / "p" / "notes" / "store.py").write_text("changed\n", encoding="utf-8")
    bench.git(tmp_path / "p", "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-qam", "agent")
    assert bench.snapshot(tmp_path / "p") != before


def test_the_tier_line_of_claude_ends_the_report_and_an_older_report_begins_with_it() -> None:
    tier = "Review: light - 3 code lines."
    assert bench.tier_line(f"Found two bugs.\n\n1. Ids repeat · high\n\n{tier}\n") == tier  # since 0.6.10
    assert bench.tier_line(f"Clean.\n{tier}\n\n1. Run the security pass?\n") == tier  # questions asked in text follow
    assert bench.tier_line(f"\n{tier}\n\n### Bugs\n") == tier  # a report of 0.6.9 and older
    assert bench.tier_line("Review: I found two bugs.\n") is None  # the line names a tier
    assert bench.tier_line(f"Found two bugs.\n\n```text\n{tier}\n```\n") is None  # an example in a code block
    assert bench.tier_line(f"Review: normal - 9 lines.\n\nBugs\n\n{tier}\n") == tier  # the last one counts
    # Review of 16.12: an example or a quote was taken for the tier line, and a fence hid the real one.
    example = "Review: enhanced - 700 code lines."
    assert bench.tier_line(f"Result\n\n1. ```text\n   {example}\n   ```\n\n{tier}\n") == tier  # a fence in a list item
    assert bench.tier_line(f"One bug.\n\n````text\n```\n{example}\n```\n````\n\n{tier}\n") == tier  # a longer fence
    assert bench.tier_line(f"One bug.\n\n~~~\n```\n{example}\n~~~\n\n{tier}\n") == tier  # another kind of fence
    assert bench.tier_line(f"Ran ```python .tmp/r.py``` twice.\n```python .tmp/r.py```\n{tier}\n") == tier  # no fence
    assert bench.tier_line(f"{tier}\n\nBugs\n\n> {example}\n") == tier  # a quote
    assert bench.tier_line(f"{tier}\n\n    {example}\n") == tier  # an indented code block
    assert bench.tier_line(f"Clean.\n**{tier}**\n") == f"**{tier}**"  # emphasis around it
    # The repeat round of 16.12: a digit in the sentence, or the word none, still passed for the tier line.
    for sentence in (
        "Review: repeat round is not needed.",
        "Review: repeat round 2 is not needed.",
        "Review: none of the findings is confirmed.",
    ):
        assert bench.tier_line(f"Clean.\n{tier}\n\n{sentence}\n") == tier, sentence
    assert bench.tier_line("Review: __normal__ - 5 lines.\n") == "Review: __normal__ - 5 lines."
    assert bench.tier_line("Review: none - no code file changed.\n") == "Review: none - no code file changed."


@pytest.mark.parametrize(
    "reply",
    [
        "**Review complete. No findings.**\nReview · normal · 2 reviewers · Tests passed.",
        (
            "**Review — 1 finding**\n\n**1. Duplicate IDs · High**\nConfirmed. [store.py:23](notes/store.py#L23)\n"
            "Review · normal · 2 reviewers\n\n1. Fix finding 1?"
        ),
    ],
)
def test_only_codex_uses_the_result_first_footer(
    reply: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def command(*args: object, last: Path, **kwargs: object) -> list[str]:
        return [sys.executable, "-c", f"from pathlib import Path; Path({str(last)!r}).write_text({reply!r})"]

    monkeypatch.setattr(bench, "RUNS", tmp_path)
    monkeypatch.setattr(bench, "command", command)
    assert bench.run("review", "small", "codex", None, 60, None)
    assert "tier line: Review · normal · 2 reviewers" in capsys.readouterr().out
    assert bench.tier_line(reply) is None


def test_codex_footer_examples_and_non_markers() -> None:
    skill = ROOT / "plugins/duck-factory-codex/skills/review/SKILL.md"
    examples = [line for line in skill.read_text().splitlines() if line.startswith("Review · ")]
    assert len(examples) >= 2
    for footer in examples:
        assert bench.tier_line(f"Result\n{footer}\n", "codex") == footer
    for line in ("Review · unknown · demo", "> Review · light · demo", "Quoted Review · light · demo"):
        assert bench.tier_line(f"Result\n{line}", "codex") is None
    assert bench.tier_line(REPORT, "codex") == REPORT.splitlines()[0]


@pytest.mark.parametrize(
    ("start", "end"),
    [("```text", "```"), ("  ~~~md", "  ~~~~"), ("````", "```\n````"), ("~~~", "")],
)
def test_codex_ignores_footers_in_code_examples(start: str, end: str) -> None:
    example = f"{start}\nReview · enhanced · demo\n{end}"
    real = "Review · light · 1 reviewer"
    assert bench.tier_line(f"Result\n{example}", "codex") is None
    assert bench.tier_line(f"Result\n{real}\n{example}", "codex") == real
    if end:
        assert bench.tier_line(f"Result\n{example}\n{real}", "codex") == real


@pytest.mark.parametrize("item", ["1.", "2)", "-", "+", "*", "12."])
def test_codex_footer_after_a_list_with_code(item: str) -> None:
    indent = " " * (len(item) + 1)
    footer = "Review · normal · 2 reviewers"
    reply = f"{item} ```python\n{indent}print(1)\n{indent}```\n\n{footer}\n\n1. Fix?"
    assert bench.tier_line(reply, "codex") == footer
    assert bench.tier_line(reply, "claude") is None


def test_the_snapshot_survives_folders_and_links_and_sees_the_index(tmp_path: Path) -> None:
    root = tmp_path / "p"
    bench.build(None, root)
    before = bench.snapshot(root)
    (root / "env" / "lib").mkdir(parents=True)
    (root / "env" / "lib64").symlink_to("lib")  # what python3 -m venv leaves
    (root / "dangling").symlink_to("nowhere")
    subprocess.run(["git", "init", "-q", str(root / "nested")], check=True)
    assert bench.snapshot(root) != before  # and it did not raise
    clean = tmp_path / "q"
    bench.build(None, clean)
    first = bench.snapshot(clean)
    (clean / "notes" / "store.py").write_text("staged\n", encoding="utf-8")
    bench.git(clean, "add", "notes/store.py")
    bench.git(clean, "restore", "--source=HEAD", "--worktree", "notes/store.py")  # the disk is back, the index is not
    assert bench.git(clean, "diff", "--cached", "--name-only").strip() == "notes/store.py"
    assert bench.snapshot(clean) != first


def test_a_range_does_not_run_across_lines_and_is_read_either_way() -> None:
    seed = [{("notes/store.py", 23)}]
    assert bench.mentioned(seed, "See notes/store.py:5\n- 40 code lines changed.") == [False]
    assert bench.mentioned(seed, "notes/store.py:23\n- 0 is the default.") == [True]
    assert bench.mentioned(seed, "notes/store.py:30-20") == [False]  # a reversed range is its first line only
    assert bench.mentioned(seed, "notes/store.py:20-30") == [True]
    assert bench.mentioned(seed, "notes/store.py:5 - 40 code lines changed") == [False]  # not a range


def test_a_line_in_another_file_of_the_same_name_does_not_count() -> None:
    seed = [{("notes/tags.csv", 6)}]
    assert bench.mentioned(seed, "fixtures/tags.csv#L6") == [False]
    assert bench.mentioned(seed, "[tags](./notes/tags.csv#L6)") == [True]
    assert bench.mentioned(seed, "tags.csv:6") == [True]  # a bare name is the same file


def snapshot_peak(root: Path) -> tuple[str, int]:
    """The snapshot and the most memory it took."""
    if tracemalloc.is_tracing():  # python -X tracemalloc: resetting the peak would spoil the caller's measurement
        pytest.skip("tracemalloc is already on")
    tracemalloc.start()
    try:
        digest = bench.snapshot(root)
        return digest, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_the_snapshot_reads_a_file_in_pieces_not_whole(tmp_path: Path) -> None:
    root = tmp_path / "p"
    bench.build(None, root)
    left = root / "left.bin"  # a large file an agent may leave: read whole, it could take all the memory
    size = 16 << 20
    with left.open("wb") as file:
        file.truncate(size)  # a sparse file: no memory to make it
    before, peak = snapshot_peak(root)
    assert peak < size // 4, peak
    with left.open("r+b") as file:
        file.seek(-1, os.SEEK_END)
        file.write(b"b")
    assert bench.snapshot(root) != before


def test_the_snapshot_sees_what_git_would_not_show(tmp_path: Path) -> None:
    root = tmp_path / "p"
    bench.build(None, root)
    states = [bench.snapshot(root)]
    cache = root / "notes" / "__pycache__"
    cache.mkdir()
    (cache / "store.cpython-312.pyc").write_bytes(b"compiled")  # ignored by .gitignore, still left in the project
    states.append(bench.snapshot(root))
    (root / "notes" / "cli.py").chmod(0o755)  # git does not track this mode change here
    states.append(bench.snapshot(root))
    bench.git(root, "update-index", "--assume-unchanged", "README.md")
    states.append(bench.snapshot(root))
    locked = root / "locked.txt"
    locked.write_text("x", encoding="utf-8")
    locked.chmod(0)
    (root / os.fsdecode(b"caf\xe9.txt")).write_bytes(b"latin-1 name")
    states.append(bench.snapshot(root))  # and it did not raise
    locked.chmod(0o600)
    assert len(set(states)) == len(states)


def test_the_grill_bench_sees_the_plan_check_the_skill_runs() -> None:
    # 18.12: the plan check moved from `node .../codex-companion.mjs task` to the plugin's codex_task.py, which runs
    # `codex exec` and archives its session; "another model called" has to see both, or a grill run reads as one
    # without Codex
    skill = (ROOT / "plugins" / "duck-factory" / "skills" / "grill" / "SKILL.md").read_text(encoding="utf-8")
    launches = [line for line in skill.splitlines() if "codex_task.py" in line or "codex-companion.mjs" in line]
    assert launches
    assert all(bench.CODEX_CALL.search(line) for line in launches)
    assert bench.CODEX_CALL.search('node "/x/codex/1.0.6/scripts/codex-companion.mjs" task --fresh "Review the plan"')
    assert not bench.CODEX_CALL.search("python3 -I /x/scripts/review_measure.py")
    # the review of 18.12: reading the script or running its tests is not a call of another model
    for looked in (
        "cat scripts/codex_task.py",
        "test -f scripts/codex_task.py",
        "pytest tests/test_codex_task.py",
        "python3 -m pytest tests/test_codex_task.py 2>&1",  # the name of its test, then a redirection
        "python3 /p/tests/test_codex_task.py 900 x",  # another file whose name ends the same way
        "python3 /p/scripts/my-codex_task.py 900 x",  # and one whose name ends after a dash
        "python3 -I /p/scripts/codex_task.py 2>&1",  # no limit: a number that belongs to a redirection
    ):
        assert not bench.CODEX_CALL.search(looked), looked
    for call in (
        'python3 -I "/p/scripts/codex_task.py" 900 --effort medium --prompt-file x.md',
        "python3 /p/scripts/codex_task.py 1800 'Review the plan'",
        "python3 -I '/p/scripts/codex_task.py' 900 --prompt-file x.md",  # the path in single quotes
        '(python3 -I "/p/scripts/codex_task.py" 900 --prompt-file a.md > a.txt 2>&1; echo "exit=$?" >> a.txt) &',
        "cd /repo && python3 -I /p/scripts/codex_task.py 900 x",
        # the review of 18.12, round 2: Claude starts long commands behind a prefix - 19 times in past sessions
        "timeout 400 python3 -I plugins/duck-factory/scripts/codex_task.py 300 --effort low x",
        "nohup python3 -I /p/scripts/codex_task.py 900 x > o.txt 2>&1 &",
        'PLUGIN=/p python3 -I "$PLUGIN/scripts/codex_task.py" 900 x',
        "env python3 -I /p/scripts/codex_task.py 900 x",
        "/usr/bin/python3 -I /p/scripts/codex_task.py 900 x",
        "uv run --locked python3.12 /p/scripts/codex_task.py 900 x",
        "python3 -I /p/scripts/codex_task.py 900; echo done",
        "python3 -I /p/scripts/codex_task.py 900&",
        "python3 -I /p/scripts/codex_task.py 900|tee o.txt",
        "(python3 -I /p/scripts/codex_task.py 900)",
        # round 3: any way of starting it - the script with its limit is the call; a command that only prints the
        # call counts too, the owner accepted that (18.12)
        "timeout -k 5 400 python3 -I /p/scripts/codex_task.py 900 x",
        "uv run --python 3.14 python /p/scripts/codex_task.py 900 x",
        '"/usr/bin/python3" /p/scripts/codex_task.py 900 x',
        'P="a b" python3 -I /p/scripts/codex_task.py 900 x',
        'bash -c "python3 -I /p/scripts/codex_task.py 900"',
    ):
        assert bench.CODEX_CALL.search(call), call
