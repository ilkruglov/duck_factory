"""Codex-specific decisions. The shared reviewer briefs still have mirror tests."""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/duck-factory-codex"
SKILLS = PLUGIN / "skills"
SCRIPT = PLUGIN / "scripts/review_state.py"


def instructions(skill: str) -> str:
    return " ".join((SKILLS / skill / "SKILL.md").read_text(encoding="utf-8").split())


def test_review_command_counts_new_callers(tmp_path: Path) -> None:
    """A new file alone can cross the enhanced threshold with 21 callers."""
    section = instructions("review").split("**Call sites**")[1].split("**One-way door**")[0]
    command = re.search(r"`(git grep [^`]*<name>[^`]*)`", section)
    assert command
    argv = shlex.split(command[1].replace("<name>", "refresh"))
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "color.grep", "always"], cwd=tmp_path, check=True)
    (tmp_path / "engine.py").write_text("def refresh(): pass\n" + "refresh()\n" * 21)
    (tmp_path / ".gitignore").write_text("ignored.py\n")
    (tmp_path / "ignored.py").write_text("refresh()\n")
    result = subprocess.run(argv, check=False, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode in (0, 1), result.stderr
    assert sum(line.endswith(":refresh()") for line in result.stdout.splitlines()) == 21


def test_review_can_finish_without_a_question() -> None:
    text = instructions("review")
    assert "stop and ask in any case" not in text
    assert "A clean round never needs a closing vote" in text
    assert "only for a substantial regression" in text
    assert "Only if step 4 changed files" in text
    assert "without asking the user to accept them" in text
    assert "every pass was made by the same model" not in text
    assert "actual model and reasoning effort" in text
    assert "`AGENTS.override.md`" in text.split("**Critical paths**")[1].split("**Final review.**")[0]


def test_review_preserves_open_decisions() -> None:
    text = instructions("review")
    for key in ("Pending decisions", "Open fixes", "Pending checks", "Simplification"):
        assert f"{key}:" in text
    assert "Keep `Status: active`" in text
    assert "no step of the review is left" in text
    assert "Only run `done`" in text


def test_grill_honors_a_concrete_yes_and_keeps_approval_boundaries() -> None:
    text = instructions("grill")
    assert "accepts a concrete proposal" in text
    assert "ask only about the unresolved scope" in text
    assert "Until the user approves a full plan" in text
    assert "say once, as the interview starts" not in text
    assert "waiting for an answer" in text and "do not run `done`" in text
    assert "Elapsed time is not an answer" in text


def test_docs_reloads_only_the_active_mode() -> None:
    first = (SKILLS / "docs/SKILL.md").read_text(encoding="utf-8").split("---", 2)[2].strip().splitlines()[0]
    assert "after compaction or resume" in first
    for mode in ("audit.md", "setup.md"):
        assert f"`{mode}`" in first and (SKILLS / "docs" / mode).is_file()


HEADER = """Status: done
Review state: 1
Round: 2
Pending decisions: 0
Open fixes: 0
Pending checks: 0
Simplification: done
"""


def put_state(root: Path, name: str, content: str) -> Path:
    path = root / ".tmp" / "review" / name / "state.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def reminder(cwd: Path, source: str = "resume", event: str = "SessionStart") -> str:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT)],
        cwd=cwd,
        input=json.dumps({"hook_event_name": event, "source": source, "cwd": str(cwd)}),
        text=True,
        capture_output=True,
        check=True,
    )
    assert proc.stderr == ""
    assert len(proc.stdout.encode()) <= 4096
    return proc.stdout


def test_codex_review_state_handler_is_registered() -> None:
    hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    entries = [e for e in hooks if any("review_state.py" in h["command"] for h in e["hooks"])]
    assert len(entries) == 1
    item = entries[0]
    assert re.fullmatch(item["matcher"], "resume") and re.fullmatch(item["matcher"], "compact")
    assert not re.fullmatch(item["matcher"], "startup")
    assert item["hooks"][0]["command"] == 'python3 -I -B "${PLUGIN_ROOT}/scripts/review_state.py"'
    assert SCRIPT.is_file()


@pytest.mark.parametrize("source", ["resume", "compact"])
@pytest.mark.parametrize(
    "open_field", ["Pending decisions: 1", "Open fixes: 2", "Pending checks: 1", "Simplification: pending"]
)
def test_review_state_conflicts(tmp_path: Path, source: str, open_field: str) -> None:
    key = open_field.split(":")[0]
    content = re.sub(rf"(?m)^{key}: .*", open_field, HEADER) + "\nPRIVATE details"
    path = put_state(tmp_path, "X12", content)
    message = reminder(tmp_path, source)
    assert "X12/state.md" in message and "done" in message
    assert "PRIVATE" not in message
    assert path.read_text(encoding="utf-8") == content


def test_resume_only_for_active_including_legacy(tmp_path: Path) -> None:
    put_state(tmp_path, "legacy", "# review\n\n**Status:** active\nRound: 2\n")
    put_state(tmp_path, "current", HEADER.replace("Status: done", "Status: active"))
    put_state(tmp_path, "closed", "Status: done\nRound: 3\nPending decisions: 2\n")
    put_state(tmp_path, "finished", HEADER + "\nPending checks: 1\n")
    put_state(tmp_path, "skipped", HEADER.replace("Simplification: done", "Simplification: skipped"))
    out = reminder(tmp_path)
    assert "legacy/state.md" in out and "current/state.md" in out
    assert all(key not in out for key in ("closed/", "finished/", "skipped/"))
    assert reminder(tmp_path, "compact") == ""  # active already covered by the shared hook
    assert reminder(tmp_path, "startup") == reminder(tmp_path, "resume", "Stop") == ""


def test_review_state_untrusted_body_and_paths(tmp_path: Path) -> None:
    put_state(tmp_path, "incomplete", "Status: done\nReview state: 1\nRound: 2\n")
    put_state(tmp_path, "malformed", HEADER.replace("Open fixes: 0", "Open fixes: SECRET"))
    put_state(tmp_path, "ignored", HEADER + "\nStatus: active\n")
    put_state(tmp_path, "bad\nname" if sys.platform != "win32" else "bad name", "Status: active\n")
    put_state(tmp_path, "other", "Status: dropped\n")
    out = reminder(tmp_path)
    assert "incomplete/state.md" in out and "malformed/state.md" in out
    assert all(key not in out for key in ("SECRET", "ignored/", "bad", "other/"))


def test_review_state_nearest_repo_and_limit(tmp_path: Path) -> None:
    put_state(tmp_path, "outside", "Status: active\n")
    project = tmp_path / "project with spaces"
    (project / ".git").mkdir(parents=True)
    (project / ".git/HEAD").write_text("ref: refs/heads/main\n")
    child = project / "code"
    child.mkdir()
    put_state(project, "parent", "Status: active\n")
    put_state(child, "local", "Status: active\n")
    text = reminder(child)
    assert "../.tmp/review/parent/state.md" in text and "local/state.md" in text and "outside/" not in text
    if sys.platform != "win32":
        (child / ".tmp/review/link").symlink_to(tmp_path / ".tmp/review/outside", target_is_directory=True)
        assert "link/state.md" not in reminder(child)
    for n in range(5):
        file = put_state(project, f"recent{n}", "Status: active\n")
        os.utime(file, (2_000_000_000 + n,) * 2)
    text = reminder(child)
    assert text.count("state.md") == 3
    assert all(f"recent{i}/state.md" in text for i in (4, 3, 2))


@pytest.mark.parametrize("suffix", ["", "\n", "\n\n", "\nFirst round results"])
def test_completed_review_can_end_at_header(tmp_path: Path, suffix: str) -> None:
    put_state(tmp_path, "complete", HEADER + suffix)
    assert reminder(tmp_path) == ""


def test_duplicate_pending_field_is_not_a_clean_close(tmp_path: Path) -> None:
    put_state(tmp_path, "repeated", HEADER + "Pending decisions: 1\n")
    assert "repeated/state.md" in reminder(tmp_path, "compact")


def test_review_template_round_trip(tmp_path: Path) -> None:
    skill = (SKILLS / "review/SKILL.md").read_text(encoding="utf-8")
    template = skill.split("```text\n", 1)[1].split("```", 1)[0]
    path = put_state(tmp_path, "fromSkill", template)
    assert "fromSkill/state.md" in reminder(tmp_path)
    assert reminder(tmp_path, "compact") == ""
    pending = template.replace("Status: active", "Status: done")
    path.write_text(pending, encoding="utf-8")
    assert "fromSkill/state.md" in reminder(tmp_path, "compact")
    finished = pending.replace("Pending checks: 1", "Pending checks: 0").replace(
        "Simplification: pending", "Simplification: done"
    )
    path.write_text(finished, encoding="utf-8")
    assert reminder(tmp_path) == reminder(tmp_path, "compact") == ""


@pytest.mark.parametrize("raw", [b"", b"null", b'{"hook_event_name":"SessionStart","source":"compact"}', b"\xff"])
def test_review_hook_does_not_break_on_invalid_input(raw: bytes) -> None:
    run = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT)], input=raw, capture_output=True, check=True)
    assert run.stdout == run.stderr == b""


def test_review_uses_resumed_plan_and_prioritizes_severity() -> None:
    review = instructions("review")
    plan = review.split("**Plan check** (normal and enhanced).")[1].split("> Compare")[0]
    assert "matched by `grill` on resume" in plan and "ambiguous" in plan
    assert "Record the selected plan path" in review
    assert "Never put a security risk or broken core behavior on the rare list" in review
    assert "--critical-in" in review and "--security-in" in review


@pytest.mark.parametrize("name", ["README.md", "README.ru.md"])
def test_codex_setup_names_effective_rules(name: str) -> None:
    guide = (PLUGIN.parents[1] / name).read_text(encoding="utf-8")
    line = next(
        line
        for line in guide.split("## Codex\n", 1)[1].splitlines()
        if line.startswith("- **") and "`CLAUDE.md`" in line and "`Critical paths`" in line
    )
    assert "`AGENTS.override.md`" in line
    assert "--critical-in" in guide and "--security-in" in guide


def measure_scoped(root: Path, *args: str) -> dict:
    command = [sys.executable, "-I", str(PLUGIN / "scripts/review_measure.py"), "--json", *args]
    return json.loads(subprocess.check_output(command, cwd=root, stderr=subprocess.PIPE))


def test_nested_lists_do_not_match_siblings(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in ("auth.py", "api/auth.py", "api/sub/auth.py", "api/sub/report.sql", "web/auth.py", "web/report.sql"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x=1\n")
    result = measure_scoped(tmp_path / "api", "--critical-in", "api", "/auth.py", "--security-in", "api", "*.sql")
    assert result["tier"] == "enhanced" and len(result["security"]) == 1
    assert [e["path"] for e in result["entries"] if e["why"] == "a critical path"] == ["api/auth.py"]
    (tmp_path / "api/sub/report.sql").rename(tmp_path / "api/sub/report.txt")
    assert not measure_scoped(tmp_path, "--security-in", "api", "*.sql")["security"]
    only_other = measure_scoped(tmp_path, "--security-in", "api", "/report.sql", "--critical-in", "api", "web/auth.py")
    assert not only_other["security"] and not only_other["critical"]


def test_scoped_globs_keep_negations_and_literal_directory_names(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in ("ui[v1]/auth.py", "ui[v1]/sub/ok.py", "uiv/sub/ok.py", "outside.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x=1\n")
    result = measure_scoped(
        tmp_path,
        "--critical",
        "*.py",
        "--critical-in",
        "ui[v1]",
        "!*.py",
        "--critical-in",
        "ui[v1]",
        "./auth.py",
        "--security-in",
        "ui[v1]",
        "sub/",
    )
    assert {e["path"] for e in result["entries"] if e["why"] == "a critical path"} == {
        "ui[v1]/auth.py",
        "uiv/sub/ok.py",
        "outside.py",
    }
    assert result["security"]


@pytest.mark.parametrize("folder", ["/outside", "../outside", "a/../b"])
def test_scoped_paths_must_be_repo_relative(tmp_path: Path, folder: str) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    with pytest.raises(subprocess.CalledProcessError) as err:
        measure_scoped(tmp_path, "--critical-in", folder, "*.py")
    assert err.value.returncode == 2
    assert b"relative to the repository root" in err.value.stderr


@pytest.mark.parametrize(
    ("folder", "patterns", "expected"),
    [
        ("api", ["dir/ "], {"api/dir/x.py", "api/sub/dir/x.py"}),
        ("api", ["*.py", "!#generated.py"], {"api/dir/x.py", "api/sub/dir/x.py", "api/sub/-secret.py"}),
        ("api", ["-secret.py"], {"api/sub/-secret.py"}),
        ("-api", ["*.py"], {"-api/auth.py"}),
    ],
)
def test_nested_patterns_match_git(tmp_path: Path, folder: str, patterns: list[str], expected: set[str]) -> None:
    """Use a real nested .gitignore as the oracle without hiding files from the measurement."""
    names = ["api/dir/x.py", "api/sub/dir/x.py", "api/sub/#generated.py", "api/sub/-secret.py", "-api/auth.py"]
    reference = tmp_path / "oracle"
    repo = tmp_path / "change"
    for root in (reference, repo):
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        for name in names:
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("pass\n", encoding="utf-8")
    (reference / folder / ".gitignore").write_text("\n".join(patterns) + "\n", encoding="utf-8")
    git = subprocess.check_output(
        ["git", "-c", "core.excludesFile=/dev/null", "check-ignore", "--no-index", "--stdin"],
        cwd=reference,
        input="\n".join(names) + "\n",
        text=True,
    )
    assert set(git.splitlines()) == expected
    flags = [
        arg for pattern in patterns for key in ("--critical-in", "--security-in") for arg in (key, folder, pattern)
    ]
    result = measure_scoped(repo, *flags)
    assert {e["path"] for e in result["entries"] if e["why"] == "a critical path"} == expected
    assert result["security"] == result["critical"]


@pytest.mark.parametrize("name", ["README.md", "README.ru.md"])
def test_sync_section_covers_personal_override(name: str) -> None:
    guide = (PLUGIN.parents[1] / name).read_text(encoding="utf-8")
    if name == "README.md":
        heading = "### Instructions of the other agent"
        stale_claim = "It reads no file"
    else:
        # Match the same heading and obsolete claim in the Russian translation.
        heading = "### \u0418\u043d\u0441\u0442\u0440\u0443\u043a\u0446\u0438\u0438 \u0432\u0442\u043e\u0440\u043e\u0433\u043e \u0430\u0433\u0435\u043d\u0442\u0430"
        stale_claim = "\u0424\u0430\u0439\u043b\u044b \u043e\u043d \u043d\u0435 \u0447\u0438\u0442\u0430\u0435\u0442"
    section = " ".join(guide.split(heading)[1].split("###", 1)[0].split())
    assert "`$CODEX_HOME/AGENTS.override.md`" in section
    assert stale_claim not in section
