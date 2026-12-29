"""Tests of scripts/docs_check.py: the checks of the docs skill that need no understanding of the text."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "duck-factory" / "scripts" / "docs_check.py"
sys.path.insert(0, str(SCRIPT.parent))
import docs_check


def write(path: Path, text: str = "# x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def check(root: Path, *extra: str, memory: Path | None = None) -> subprocess.CompletedProcess[str]:
    memory = memory or root.parent / "no-memory"
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root), "--memory-dir", str(memory), *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


PATHS = "---\npaths: src/**\n---\n"  # without them a rule loads in every session, which is a finding


def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    write(root / "src" / "app.py", "print(1)\n")
    write(root / "CLAUDE.md", "# Rules\n\nRun `python src/app.py`; see `docs/README.md`.\n")
    write(root / "docs" / "README.md", "# Docs\n\n- `docs/architecture.md` - how it is built.\n")
    write(root / "docs" / "architecture.md", "# Architecture\n\nThe entry point is [app](../src/app.py).\n")
    return root


def test_a_clean_project_has_no_findings(tmp_path: Path) -> None:
    done = check(project(tmp_path), "--strict")
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "No findings: 3 file(s) checked."


def test_a_check_that_looked_at_nothing_says_so(tmp_path: Path) -> None:
    # 29.12: a folder that is not there got "No findings." and the exit code 0, as a clean project does.
    for typo in (tmp_path / "typo", tmp_path / "typo" / ".."):
        missing = check(typo, "--strict")
        assert missing.returncode == 2 and "typo" in missing.stderr and not missing.stdout
    empty = tmp_path / "empty"
    empty.mkdir()
    done = check(empty, "--strict")
    assert done.returncode == 0 and done.stdout.startswith("Nothing to check: ") and str(empty) in done.stdout
    write(tmp_path / "memory" / "MEMORY.md", "- a note\n")
    assert check(empty, memory=tmp_path / "memory").stdout.strip() == "No findings: 1 file(s) checked."


def test_a_reference_to_a_missing_file(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "architecture.md", "# A\n\nSee `src/gone.py:12` and [old](../src/old.py).\n")
    out = check(root).stdout
    assert "docs/architecture.md" in out and "src/gone.py" in out and "src/old.py" in out
    # not references: URLs, globs, placeholders, home paths, commands; plans are history and are not checked
    write(
        root / "docs" / "architecture.md",
        "# A\n\nhttps://x.org/a.md `src/*.py` `<slug>.md` `~/.codex/AGENTS.md` `npm run build`\n"
        "Tools `browser_open/look/act`, repository `owner/repo`, site page `concepts/index.mdx`.\n",
    )
    write(root / "docs" / "plans" / "old.md", "# Old\n\nStatus: done\n\nWe removed `src/legacy.py`.\n")
    assert check(root).stdout.startswith("No findings: ")


def test_plans_without_a_status_and_active_plans_left_for_long(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "plans" / "no-status.md", "# A plan\n\nGoal: something\n")
    left = write(root / "docs" / "plans" / "left.md", "# Left\n\nStatus: active\n")
    old = time.time() - 31 * 86400
    os.utime(left, (old, old))
    write(root / "docs" / "plans" / "fresh.md", "# Fresh\n\nStatus: active\n")
    out = check(root).stdout
    assert "docs/plans/no-status.md" in out and "no Status line" in out
    assert "docs/plans/left.md" in out and "not changed for 31 days" in out
    assert "fresh.md" not in out


def test_big_rules_and_rules_with_almost_no_headings(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "big.md", "---\npaths:\n  - src/**\n---\n# Big\n\n" + "line\n" * 4000)
    write(root / ".claude" / "rules" / "flat.md", "# Flat\n\n" + "a long paragraph of history\n" * 180)
    headed = "".join(f"## Part {n}\n\n" + "a line of text\n" * 35 for n in range(5))
    write(root / ".claude" / "rules" / "headed.md", PATHS + "# Headed\n\n" + headed)
    out = check(root).stdout
    assert ".claude/rules/big.md: 20 KB, over 16 KB" in out  # 20 000 bytes and the frontmatter, rounded up
    assert ".claude/rules/flat.md" in out and "heading" in out
    assert "headed.md" not in out


def test_the_limit_is_also_200_lines_and_the_advice_fits_the_document(tmp_path: Path) -> None:
    # 23.12: a rule of 710 lines loaded whole on every touch of its area; the limit in KB alone let a CLAUDE.md of
    # 281 lines, loaded in every session, pass without a word.
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "long.md", PATHS + "# Long\n\n## A\n\n" + "x\n" * 194)
    write(root / ".claude" / "rules" / "fits.md", PATHS + "# Fits\n\n## A\n\n" + "x\n" * 193)
    write(root / "CLAUDE.md", "# P\n" + "x\n" * 200)
    write(root / ".claude" / "CLAUDE.md", "# P\n" + "x\n" * 199)
    write(root / "docs" / "decisions.md", "# D\n" + "x\n" * 200)
    write(root / "docs" / "README.md", "# I\n\n- `docs/architecture.md` `docs/decisions.md`\n" + "x\n" * 200)
    lines = check(root).stdout.splitlines()
    clean_then_split = "take the history out, then split it by the code it speaks about"
    assert f".claude/rules/long.md: 201 lines, over 200: {clean_then_split}" in lines
    assert f"CLAUDE.md: 201 lines, over 200: {clean_then_split}" in lines
    assert "docs/decisions.md: 201 lines, over 200: move the replaced entries to docs/decisions-archive.md" in lines
    assert "docs/README.md: 203 lines, over 200: keep one line per document" in lines
    assert len(lines) == 4  # nothing of the two at the limit
    write(root / ".claude" / "CLAUDE.md", "# P\n" + "x\n" * 200)
    assert f".claude/CLAUDE.md: 201 lines, over 200: {clean_then_split}" in check(root).stdout.splitlines()


def test_the_length_of_a_document_does_not_stop_a_commit(tmp_path: Path) -> None:
    # 23.12, the owner: a small urgent fix must not have to clean a rule that was long before it.
    root = committed(tmp_path)
    rule = write(root / ".claude" / "rules" / "long.md", PATHS + "# Long\n\n" + "a long paragraph of history\n" * 800)
    write(root / ".claude" / "rules" / "flat.md", PATHS + "# Flat\n\n" + "a long paragraph of history\n" * 180)
    git(root, "add", "-A")
    done = check(root, "--strict", "--staged")
    assert "warning: .claude/rules/long.md: 22 KB" in done.stdout and done.returncode == 0
    assert "warning: .claude/rules/flat.md" in done.stdout
    full = check(root, "--strict")
    assert full.returncode == 1 and "warning:" not in full.stdout  # the audit still counts it
    rule.write_text(rule.read_text(encoding="utf-8") + "[x](missing.md)\n", encoding="utf-8")
    git(root, "add", "-A")
    done = check(root, "--strict", "--staged")
    blocking = [line for line in done.stdout.splitlines() if not line.startswith("warning: ")]
    assert done.returncode == 1 and len(blocking) == 1  # a broken link still does, and is told from the warnings
    assert "refers to missing.md" in blocking[0]


def test_a_warning_follows_a_linked_document_to_its_file(tmp_path: Path) -> None:
    root = committed(tmp_path)  # CLAUDE.md as a link to AGENTS.md: git stages the file, not the link
    (root / "CLAUDE.md").unlink(missing_ok=True)
    agents = write(root / "AGENTS.md", "# P\n")
    (root / "CLAUDE.md").symlink_to("AGENTS.md")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "link")
    agents.write_text("# P\n" + "x\n" * 200, encoding="utf-8")
    git(root, "add", "-A")
    assert "warning: CLAUDE.md: 201 lines, over 200" in check(root, "--strict", "--staged").stdout


def test_an_error_follows_a_linked_document_to_its_file(tmp_path: Path) -> None:
    root = committed(tmp_path)  # AGENTS.md as a link to CLAUDE.md: a rule lost its pointer and the commit passed
    write(root / ".claude" / "rules" / "api.md", "# API\n")
    (root / "AGENTS.md").unlink(missing_ok=True)
    claude = write(root / "CLAUDE.md", "Rules: `.claude/rules/api.md`\n")
    (root / "AGENTS.md").symlink_to("CLAUDE.md")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "link")
    claude.write_text("Rules\n", encoding="utf-8")
    git(root, "add", "-A")
    done = check(root, "--strict", "--staged")
    assert "AGENTS.md: no pointer to .claude/rules/api.md" in done.stdout and done.returncode == 1
    notes = write(root / "notes" / "a.md", "# A\n\nStatus: active\n")  # a plan as a link
    (root / "docs" / "plans").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "plans" / "a.md").symlink_to(notes)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "plan")
    notes.write_text("# A\n", encoding="utf-8")
    git(root, "add", "-A")
    done = check(root, "--strict", "--staged")
    assert "docs/plans/a.md: no Status line" in done.stdout and done.returncode == 1


def test_codex_needs_a_pointer_to_every_rule_and_a_small_agents_md(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "api" / "db.md", PATHS + "# DB\n")
    write(root / ".claude" / "rules" / "ui.md", PATHS + "# UI\n")
    write(root / "AGENTS.md", "# Codex\n\n| `src/ui/**` | read `.claude/rules/ui.md` |\n")
    out = check(root).stdout
    assert ".claude/rules/api/db.md" in out and "AGENTS.md" in out
    assert "ui.md" not in out  # it has its pointer
    write(root / "AGENTS.md", "# Codex\n\n.claude/rules/ui.md .claude/rules/api/db.md\n" + "x" * 33 * 1024)
    out = check(root).stdout
    assert "AGENTS.md" in out and "32 KiB" in out
    assert "db.md" not in out  # both pointers are there now


def test_no_pointer_needed_without_agents_md(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "ui.md", PATHS + "# UI\n")
    assert check(root).stdout.startswith("No findings: ")  # a Claude-only project


def test_the_memory_index_near_its_load_limit(tmp_path: Path) -> None:
    root = project(tmp_path)
    memory = tmp_path / "memory"
    write(memory / "MEMORY.md", "".join(f"- [Note {n}](note-{n}.md) - a hook\n" for n in range(160)))
    out = check(root, memory=memory).stdout
    assert "MEMORY.md" in out and "160 lines" in out


def test_strict_fails_on_findings_and_the_default_never_does(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "plans" / "no-status.md", "# A plan\n")
    assert check(root).returncode == 0
    assert check(root, "--strict").returncode == 1


def test_the_memory_folder_of_a_project_is_found_by_its_path(tmp_path: Path) -> None:
    root = project(tmp_path)
    home = tmp_path / "home"
    slug = "".join(c if c.isalnum() else "-" for c in str(root))
    write(home / ".claude" / "projects" / slug / "memory" / "MEMORY.md", "- x\n" * 200)
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "HOME": str(home)},
        check=False,
    )
    assert "MEMORY.md" in done.stdout and "200 lines" in done.stdout


def test_both_plugins_carry_the_same_script() -> None:
    codex = ROOT / "plugins" / "duck-factory-codex" / "scripts" / "docs_check.py"
    assert codex.read_bytes() == SCRIPT.read_bytes()


def git(root: Path, *args: str, days_ago: float = 0) -> None:
    when = f"{int(time.time() - days_ago * 86400)} +0000"
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if days_ago else None
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
        env=env,
    )


def test_staged_checks_only_the_files_of_the_commit(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / ".git").rmdir()
    git(root, "init", "-q")
    write(root / "docs" / "plans" / "legacy.md", "# Legacy plan\n")  # an old problem, not in this commit
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    write(root / "src" / "new.py", "print(2)\n")
    git(root, "add", "src/new.py")
    done = check(root, "--strict", "--staged")
    assert done.returncode == 0, done.stdout  # the legacy plan does not block an unrelated commit
    write(root / "docs" / "guide.md", "# Guide\n\nRun `src/missing.py`.\n")
    git(root, "add", "docs/guide.md")
    done = check(root, "--strict", "--staged")
    assert done.returncode == 1 and "docs/guide.md" in done.stdout and "legacy.md" not in done.stdout


def test_a_markdown_link_is_read_from_the_folder_of_its_document(tmp_path: Path) -> None:
    # 02.12 review: the index of docs links its neighbours by bare name, and those links were never checked.
    root = project(tmp_path)
    write(root / "README.md", "# Project\n")
    write(
        root / "docs" / "README.md",
        "# Docs\n\n[g](glossary.md) [b](behavior/x.md) [r](README.md) [a](architecture.md)\n",
    )
    out = check(root).stdout
    assert "glossary.md" in out and "behavior/x.md" in out
    assert "refers to README.md" not in out  # docs/README.md itself exists
    write(root / "CONTRIBUTING.md", "# C\n")
    write(root / "docs" / "README.md", "# Docs\n\n[r](CONTRIBUTING.md)\n")
    assert "CONTRIBUTING.md" in check(root).stdout  # not in docs/, though a file of that name is in the root


def test_references_in_code_blocks_and_to_names_in_code_are_not_files(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "src" / "ids.py", "def can_persist_id(): ...\n")
    write(
        root / "CLAUDE.md",
        "# Rules\n\nCall `src/ids.can_persist_id` and `src/app.run_main`; a link is [text](url) or ![shot](image_N).\n\n"
        "```bash\npython src/example.py\n"
        "cat `src/sample.py`\n```\n",
    )
    assert check(root).stdout.startswith("No findings: ")


def test_a_status_line_is_read_as_the_hooks_read_it(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "plans" / "draft.md", "# Draft\n\nStatus: active-draft\n")
    (root / "docs" / "plans" / "bom.md").write_text("﻿# Bom\n\nStatus: active\n", encoding="utf-8")
    out = check(root).stdout
    assert "draft.md: no Status line" in out  # the hooks do not take it as active either
    assert "bom.md" not in out


def test_agents_override_is_what_codex_reads(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "ui.md", "# UI\n")
    write(root / "AGENTS.md", "# Codex\n")
    write(
        root / "AGENTS.override.md", "# Codex\n\nBefore `src/ui/**` read `.claude/rules/ui.md`; see `docs/gone.md`.\n"
    )
    out = check(root).stdout
    assert "no pointer" not in out  # the pointer is in the file Codex reads
    assert "AGENTS.override.md:3: refers to docs/gone.md" in out
    write(root / "AGENTS.override.md", ".claude/rules/ui.md\n" + "x" * 33 * 1024)
    assert "AGENTS.override.md: 34 KiB" in check(root).stdout  # 33 KiB and 20 bytes, rounded up


def test_a_memory_index_too_large_in_bytes(tmp_path: Path) -> None:
    memory = tmp_path / "memory"
    write(memory / "MEMORY.md", "".join(f"- {'x' * 200}\n" for _ in range(110)))
    out = check(project(tmp_path), memory=memory).stdout
    assert "MEMORY.md: 110 lines, 22 KB" in out  # 22 220 bytes, rounded up


def committed(tmp_path: Path) -> Path:
    root = project(tmp_path)
    (root / ".git").rmdir()
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root


def test_staged_catches_what_the_commit_breaks_elsewhere(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / "AGENTS.md", "# Codex\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "agents")
    write(root / ".claude" / "rules" / "ui.md", "# UI\n")  # a new rule, AGENTS.md not touched
    git(root, "add", "-A")
    done = check(root, "--strict", "--staged")
    assert done.returncode == 1 and "no pointer to .claude/rules/ui.md" in done.stdout
    git(root, "reset", "-q")
    (root / ".claude" / "rules" / "ui.md").unlink()
    git(root, "rm", "-q", "docs/architecture.md")  # docs/README.md, not in the commit, refers to it
    done = check(root, "--strict", "--staged")
    assert done.returncode == 1 and "docs/README.md:3: refers to docs/architecture.md" in done.stdout


def test_staged_with_a_root_below_the_repository_and_odd_names(tmp_path: Path) -> None:
    repo = tmp_path / "mono"
    git(tmp_path, "init", "-q", str(repo))
    write(repo / "pkg" / "src" / "a.py")
    write(repo / "pkg" / "docs" / "colon: name.md", "# C\n\nSee `src/gone.py`.\n")
    git(repo, "add", "-A")
    done = check(repo / "pkg", "--strict", "--staged")
    assert done.returncode == 1 and "docs/colon: name.md:3: refers to src/gone.py" in done.stdout


def test_staged_says_so_when_git_cannot_answer(tmp_path: Path) -> None:
    root = project(tmp_path)
    done = subprocess.run(  # GIT_DIR names no repository, wherever the test runs
        [sys.executable, "-I", str(SCRIPT), "--root", str(root), "--strict", "--staged"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "GIT_DIR": str(tmp_path / "nowhere")},
        check=False,
    )
    assert done.returncode == 2 and "git" in done.stderr and not done.stdout


def test_a_name_in_code_is_only_a_module_and_an_identifier_in_backticks(tmp_path: Path) -> None:
    # 02.12 second review: the first rule hid [ru](README.ru.md) whenever README.md was there.
    root = project(tmp_path)
    write(root / "README.md", "# P\n")
    write(root / "src" / "ids.py", "def can_persist_id(): ...\n")
    write(root / "CLAUDE.md", "# R\n\n[ru](README.ru.md) `src/app.ts` `src/ids.can_persist_id` `src/ids.Config.load`\n")
    out = check(root).stdout
    assert "README.ru.md" in out and "src/app.ts" in out
    assert "can_persist_id" not in out and "Config.load" not in out


def test_links_to_other_hosts_and_from_the_root_of_the_repository(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "README.md", "# D\n\n[ext](//example.org/a.md) [gone](/docs/gone.md) [ok](/src/app.py)\n")
    out = check(root).stdout
    assert "example.org" not in out and "/docs/gone.md" in out and "app.py" not in out


def test_a_code_block_ends_only_at_its_own_fence(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "CLAUDE.md", "# R\n\n~~~md\n```\n`src/example.py`\n~~~\n\nSee `src/gone.py`.\n")
    out = check(root).stdout
    assert "src/gone.py" in out and "example.py" not in out


def test_staged_sees_both_paths_of_a_rename(tmp_path: Path) -> None:
    root = committed(tmp_path)
    git(root, "mv", "docs/architecture.md", "docs/design.md")  # docs/README.md still refers to the old name
    done = check(root, "--strict", "--staged")
    assert done.returncode == 1 and "refers to docs/architecture.md" in done.stdout


def test_staged_without_git_says_so(tmp_path: Path) -> None:
    root = committed(tmp_path)
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root), "--strict", "--staged"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PATH": str(tmp_path / "no-bin")},
        check=False,
    )
    assert done.returncode == 2 and "git" in done.stderr and "Traceback" not in done.stderr


def test_a_fence_with_a_language_or_a_shorter_one_does_not_close_a_block(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "CLAUDE.md", "# R\n\n```md\n```python\n`src/example.py`\n```\n\nSee `src/gone.py`.\n")
    out = check(root).stdout
    assert "src/gone.py" in out and "example.py" not in out  # CommonMark: a closing fence has no info string
    write(root / "CLAUDE.md", "# R\n\n````\n```\n`src/example.py`\n````\n\nSee `src/gone.py`.\n")
    out = check(root).stdout
    assert "src/gone.py" in out and "example.py" not in out


def test_a_markdown_link_is_never_a_name_in_code(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "src" / "ids.py", "class Config: ...\n")
    write(root / "CLAUDE.md", "# R\n\n[config](src/ids.Config)\n")
    assert "src/ids.Config" in check(root).stdout


def test_the_usage_line_of_the_script_runs_it_isolated() -> None:
    assert "python3 -I docs_check.py --root <project>" in SCRIPT.read_text(encoding="utf-8")


def test_a_plan_left_for_more_than_thirty_days_counts_from_the_hour(tmp_path: Path) -> None:
    root = project(tmp_path)
    left = write(root / "docs" / "plans" / "left.md", "# Left\n\nStatus: active\n")
    old = time.time() - 30.5 * 86400  # more than 30 days, though not 31 whole ones
    os.utime(left, (old, old))
    assert "left.md: active and not changed for 30 days" in check(root).stdout


def test_a_status_none_of_the_three_is_a_finding(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "plans" / "wip.md", "# Wip\n\nStatus: wip\n")
    assert "docs/plans/wip.md: Status `wip` is none of active, done, dropped" in check(root).stdout


def test_a_plan_is_as_old_as_its_last_commit(tmp_path: Path) -> None:
    # 03.12: after a fresh clone every file is new on disk, and a plan left for months looked as if just written.
    root = committed(tmp_path)
    write(root / "docs" / "plans" / "left.md", "# Left\n\nStatus: active\n")
    write(root / "docs" / "plans" / "edited.md", "# Edited\n\nStatus: active\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "plans", days_ago=40)
    write(root / "docs" / "plans" / "edited.md", "# Edited\n\nStatus: active\n\nA new line.\n")  # changed now
    out = check(root).stdout
    assert "docs/plans/left.md: active and not changed for 40 days" in out
    assert "edited.md" not in out


def test_a_document_the_index_does_not_name_and_one_too_large(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "glossary.md", "# Glossary\n")
    write(root / "docs" / "behavior" / "export.md", "# Export\n")
    write(
        root / "docs" / "README.md", "# Docs\n\n- `docs/architecture.md` - how it is built.\n- `behavior/export.md`\n"
    )
    write(root / "docs" / "plans" / "p.md", "# P\n\nStatus: done\n")  # a record: no line in the index needed
    write(root / "docs" / "architecture.md", "# Architecture\n\n" + "a line of the current design\n" * 700)
    out = check(root).stdout
    assert "docs/glossary.md: not named in docs/README.md" in out
    assert "export.md: not named" not in out and "p.md: not named" not in out
    assert "docs/architecture.md: 20 KB, over 16 KB" in out  # 700 lines of 29 bytes, rounded up
    (root / "docs" / "README.md").unlink()
    assert "docs/: 3 documents and no docs/README.md to name them" in check(root).stdout


def test_the_index_names_a_document_by_its_whole_path_or_its_folder(tmp_path: Path) -> None:
    # 03.12 review: a plain substring search let `new-api.md` name `api.md` and one `export.md` name another.
    root = project(tmp_path)
    for rel in ("api.md", "new-api.md", "x.md", "behavior/export.md", "runbooks/export.md", "investigations/one.md"):
        write(root / "docs" / rel, "# D\n")
    write(
        root / "docs" / "README.md",
        "# Docs\n\n- `docs/architecture.md`\n- `new-api.md`, `x.md.bak`\n- [Export](behavior/export.md#top)\n"
        "- `investigations/` - historical records\n",
    )
    out = check(root).stdout
    for orphan in ("docs/api.md", "docs/x.md", "docs/runbooks/export.md"):
        assert f"{orphan}: not named in docs/README.md" in out, orphan
    for named in ("new-api.md:", "behavior/export.md:", "investigations/one.md:"):
        assert named not in out, named


def test_the_index_itself_has_the_size_limit_and_sizes_round_up(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / "docs" / "README.md", "# Docs\n\n- `docs/architecture.md`\n" + "x" * 16900)
    assert "docs/README.md: 17 KB, over 16 KB" in check(root).stdout  # 16 937 bytes: not "16 KB, over 16 KB"


def test_a_plan_git_no_longer_tracks_or_named_like_a_pattern_has_its_own_age(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / "docs" / "plans" / "ignored.md", "# I\n\nStatus: active\n")
    write(root / "docs" / "plans" / "[w].md", "# W\n\nStatus: active\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "old plans", days_ago=40)
    git(root, "rm", "-q", "--cached", "docs/plans/ignored.md")  # git stops tracking it, long ago too
    write(root / ".gitignore", "docs/plans/ignored.md\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "ignore it", days_ago=40)
    write(root / "docs" / "plans" / "w.md", "# New\n\nStatus: done\n")  # matches the pattern [w].md, committed now
    git(root, "add", "-A")
    git(root, "commit", "-qm", "now")
    write(root / "docs" / "plans" / "ignored.md", "# I\n\nStatus: active\n\nEdited today.\n")
    out = check(root).stdout
    assert "ignored.md" not in out  # changed today on disk; its git history is not its age any more
    assert "docs/plans/[w].md: active and not changed for 40 days" in out


def test_staged_keeps_a_document_the_index_does_not_name(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / "docs" / "notes.md", "# Notes\n")  # in the commit, not in the index
    git(root, "add", "docs/notes.md")
    done = check(root, "--strict", "--staged")
    assert done.returncode == 1 and "docs/notes.md: not named in docs/README.md" in done.stdout


def test_the_index_names_a_document_only_by_a_link_or_a_path_in_backticks(tmp_path: Path) -> None:
    # 03.12, third review: names in prose kept breaking on quotes, dashes, root links and URL fragments; a link or a
    # path in backticks is read as the references of every document are.
    root = project(tmp_path)
    for rel in ("api.md", "glossary.md", "guides/setup.md", "behavior/api.md", "behavior/README.md", "docs/inner.md"):
        write(root / "docs" / rel, "# D\n")
    write(
        root / "docs" / "README.md",
        "# Docs\n\n- [API](/docs/api.md)\n- `guides/setup.md`\n- `docs/architecture.md`\n- [inner](./docs/inner.md)\n"
        "- Terms: \u201cglossary.md\u201d\n- [External](https://x.org/a#behavior/api.md)\n- [the index](./README.md)\n",
    )
    out = check(root).stdout
    for named in ("docs/api.md:", "docs/guides/setup.md:", "docs/docs/inner.md:"):
        assert named not in out, named
    for orphan in ("docs/glossary.md", "docs/behavior/api.md", "docs/behavior/README.md"):
        assert f"{orphan}: not named in docs/README.md" in out, orphan


def test_every_size_rounds_up(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "ui.md", "# UI\n")
    write(root / "AGENTS.md", ".claude/rules/ui.md\n" + "x" * (32 * 1024 - 10))  # 32 KiB and a few bytes
    memory = tmp_path / "memory"
    write(memory / "MEMORY.md", "x" * (20 * 1024 + 1))
    out = check(root, memory=memory).stdout
    assert "AGENTS.md: 33 KiB, over the 32 KiB" in out and "MEMORY.md: 1 lines, 21 KB" in out


def rule(root: Path, name: str, *paths: str) -> Path:
    listed = "".join(f"  - '{p}'\n" for p in paths)
    return write(root / ".claude" / "rules" / name, f"---\npaths:\n{listed}---\n# R\n")


def dead(root: Path, *extra: str) -> list[str]:
    """The paths of rules the check calls dead, as `rule: path`."""
    said = [line.split(": no file matches `") for line in check(root, *extra).stdout.splitlines() if "matches" in line]
    return [f"{where.split('.claude/rules/')[1]}: {rest.split('`')[0]}" for where, rest in said]


def test_paths_of_a_rule_that_match_no_file(tmp_path: Path) -> None:
    # 23.12: the code of a rule had moved to another folder, and opening it no longer loaded the rule.
    root = committed(tmp_path)
    write(root / "lib" / "deep" / "db.py")
    rule(root, "moved.md", "src/**", "agents/parse_*.py", "src/[ab.py")
    rule(root, "live.md", "*.py", "/CLAUDE.md", "{lib,agents}/**/*.py", "docs/*.md", "src/app.py")
    write(root / ".claude" / "rules" / "always.md", "# No paths: loaded at the start\n")
    assert dead(root) == ["moved.md: agents/parse_*.py", "moved.md: src/[ab.py"]
    message = "no file matches `agents/parse_*.py` of its paths: correct it, or take it out if the code is gone"
    done = check(root, "--strict")
    assert f".claude/rules/moved.md: {message}" in done.stdout.splitlines() and done.returncode == 1


def test_a_rule_without_paths_loads_in_every_session(tmp_path: Path) -> None:
    root = committed(tmp_path)
    folder = root / ".claude" / "rules"
    rule(root, "live.md", "src/**")
    write(folder / "quoted.md", '---\n"paths" : src/**\n---\n# R\n')
    body = "# Always\n\n## Part\n\n" + "word " * 900
    write(folder / "plain.md", body)
    write(folder / "titled.md", f"---\ntitle: {'x' * 3000}\n---\n{body}")  # Claude Code loads what is below it
    # Claude Code 2.1.358, its log of loaded rules, 29.12: these load at the start too.
    write(folder / "unclosed.md", "---\npaths: src/**\n# R\n")
    voids = ("", " []", ' ""', " # todo", "\ntitle: x")
    for number, nothing in enumerate(voids):
        write(folder / f"void{number}.md", f"---\npaths:{nothing}\n---\n# R\n")
    done = check(root, "--strict")
    said = done.stdout.splitlines()
    named = ["plain", "titled", "unclosed", *(f"void{number}" for number in range(len(voids)))]
    assert [line.split(": ")[1] for line in said] == [f".claude/rules/{name}.md" for name in named]
    assert all("no `paths:`" in line for line in said) and "5 KB in every session" in said[0]
    assert "5 KB in every session" in said[1]
    # It may be meant for every task, so it never makes the check fail.
    assert all(line.startswith("warning: ") for line in said) and done.returncode == 0
    git(root, "add", str(folder / "plain.md"))
    done = check(root, "--strict", "--staged")
    assert done.stdout.splitlines() == said[:1] and done.returncode == 0


def test_a_clean_commit_says_nothing_of_the_rest_of_the_project(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / "docs" / "architecture.md", "# A\n\nSee `src/gone.py`.\n")
    write(root / "src" / "new.py", "")
    git(root, "add", "src/new.py")
    assert check(root, "--staged").stdout.strip() == "No findings in what the commit changes."


def test_a_path_that_names_a_folder_or_escapes_a_bracket(tmp_path: Path) -> None:
    # Claude Code 2.1.357, its log of loaded rules, 23.12: each of these loads the rule.
    root = committed(tmp_path)
    write(root / "src" / "ui" / "deep" / "a.ts")
    write(root / "app" / "[id]" / "page.tsx")
    rule(root, "live.md", "src/ui", "src/ui/", "ui", "/src", "src/*", r"app/\[id\]/*.tsx")
    assert dead(root) == []
    dead_ones = ["src/ui/*.ts", "app/[id]/*.tsx", "CLAUDE.md/"]  # not the folder below; one letter: i or d; a file
    rule(root, "live.md", *dead_ones)
    assert dead(root) == [f"live.md: {one}" for one in dead_ones]
    rule(root, "live.md", "src/**", "!src/gone.ts")  # what is taken out of the rule is not a path it needs
    assert dead(root) == []


def test_paths_in_a_block_are_one_string_parted_by_commas(tmp_path: Path) -> None:
    # Claude Code 2.1.357, 23.12: with a comma both paths load the rule, on two lines without one neither does.
    root = committed(tmp_path)
    head = "---\npaths: >-\n  src/**,\n\n  lost.md\ntags:\n  - gone/**\n---\n# R\n"
    write(root / ".claude" / "rules" / "commas.md", head)
    write(root / ".claude" / "rules" / "lines.md", "---\npaths: |\n  src/**\n  CLAUDE.md\n---\n# R\n")
    assert dead(root) == ["commas.md: lost.md", "lines.md: src/** CLAUDE.md"]


def test_the_forms_of_paths_claude_code_reads(tmp_path: Path) -> None:
    # Claude Code 2.1.358, its log of loaded rules, 29.12: each of these limits the rule to its paths.
    both = ["src/**", "CLAUDE.md"]
    forms = {
        "\n- \"src/**\" # don't widen\n  # it's all\n\n- CLAUDE.md\ntags:\n  - gone/**": both,
        ' ["src/**", CLAUDE.md] # don\'t widen\ntitle: [gone.md]': both,
        ' [ # the "core" code\n  "src/**", # don\'t widen\n  # it\'s all\n  CLAUDE.md\n]\ntitle: gone.md': both,
        '\n  [\n    "src/**",\n    "CLAUDE.md",\n  ]\ntitle: x': both,  # as Prettier 3 writes a long list
        "\n  src/**, CLAUDE.md # all": both,
        " src/**,\n  CLAUDE.md\ntitle: x": both,
        ' "src/**, CLAUDE.md"': both,
        " |\n  src/**,\n  CLAUDE.md\n# all\ntitle: x": both,
        "\n# all\n  - src/**\n  - CLAUDE.md": both,
        " ['app/[id]/**', \"a #b/{c,d}.ts\"]": ["app/[id]/**", "a #b/{c,d}.ts"],
        "\n# none yet\ntitle: x": [],
        "src/**": [],  # no space: not a key
    }
    for form, paths in forms.items():
        found = docs_check.frontmatter_paths(write(tmp_path / "rule.md", f"---\npaths:{form}\n---\n# R\n"))
        assert found == paths, form


def test_paths_of_files_git_ignores_may_be_missing_here(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(
        root / ".gitignore",
        "dist/\n*.local.json\n*.py[cod]\n.env*\n!.env.example\ndata/*.db\ngen/[!x].c\nlink\n/.secret\nn/??.db\n",
    )
    (root / "link").symlink_to(tmp_path)
    rule(root, "built.md", "dist/**/*.js", "dist", "config/*.local.json", "**/*.local.json", "lib/*.py[cod]")
    assert dead(root) == []
    rule(root, "built.md", "data/**/*.db", "gen/[!x].c", "link/*.csv", "**/.secret", "n/??.db")
    assert dead(root) == []
    rule(root, "built.md", "build/**", ".env.examp[l]e")
    assert dead(root) == ["built.md: build/**", "built.md: .env.examp[l]e"]


def test_a_file_git_ignores_is_not_the_code_of_a_rule(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / ".gitignore", ".venv/\n")
    write(root / ".venv" / "x" / "m.tsx")
    rule(root, "ui.md", "*.tsx")
    assert dead(root) == ["ui.md: *.tsx"]


def test_a_path_that_may_lie_where_git_does_not_look_is_not_called_dead(tmp_path: Path) -> None:
    root = committed(tmp_path)
    git(root, "init", "-q", "libs/inner")  # another repository, a submodule the same way
    write(root / "libs" / "inner" / "a.go")
    rule(root, "r.md", "**/x/*.go")
    assert dead(root) == []
    write(tmp_path / "real" / "z.go")
    (root / "link").symlink_to(tmp_path / "real")
    rule(root, "r.md", "libs/inner/*.go", "libs/*/a.go", "li[bn]*/**/*.go", "**/z.go", "*.go", "link", "link/z.go")
    assert dead(root) == []
    gone = ["libs/*.go", "libs/inn/*.go", "src/**/*.go", "/*.go"]
    rule(root, "r.md", *gone)
    assert dead(root) == [f"r.md: {one}" for one in gone]


def test_files_the_disk_does_not_have(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / "pkg" / "p.py")
    rule(root, "r.md", "pkg/**")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "more")
    git(root, "sparse-checkout", "set", "src", ".claude")
    assert not (root / "pkg").exists() and dead(root) == []
    rule(root, "r.md", "src/app.py")
    (root / "src" / "app.py").unlink()  # not staged yet: git still lists it
    assert dead(root) == ["r.md: src/app.py"]


def test_without_git_the_paths_of_rules_are_not_checked(tmp_path: Path) -> None:
    root = project(tmp_path)
    rule(root, "r.md", "gone/**")
    assert check(root).stdout.startswith("No findings: ")


def test_each_rule_has_its_own_budget_of_braces(tmp_path: Path) -> None:
    root = committed(tmp_path)
    many = "{src,x}/" + "{,y}" * 8 + "app.py"  # 512 globs, the budget is 1000
    rule(root, "a.md", many)
    rule(root, "b.md", "{q,w}" * 9, many)
    assert dead(root) == ["b.md: " + "{q,w}" * 9, f"b.md: {many}"]
    rule(root, "c.md", many)
    assert not [one for one in dead(root) if one.startswith("c.md")]  # after the 1024 of the rules before it
    rule(root, "a.md", many, many)
    assert not [one for one in dead(root) if one.startswith("a.md")]  # given twice it is one path
    rule(root, "a.md", "{a,b}" * 1100)  # too deep to expand
    assert f"a.md: {'{a,b}' * 1100}" in dead(root)


def test_staged_warns_of_the_commit_that_leaves_a_rule_without_its_files(tmp_path: Path) -> None:
    root = committed(tmp_path)
    write(root / "agents" / "parse_a.py")
    rule(root, "parse.md", "src/**", "agents/parse_*.py", "gone/**")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "rule")
    write(root / "src" / "new.py")
    git(root, "add", "-A")
    assert dead(root, "--staged") == []  # `gone/**` is an old problem elsewhere
    (root / "shared").mkdir()
    git(root, "mv", "agents/parse_a.py", "shared/parse_a.py")
    done = check(root, "--staged", "--strict")
    assert done.stdout.startswith("warning: .claude/rules/parse.md: no file matches `agents/parse_*.py`")
    assert done.returncode == 0 and "gone/**" not in done.stdout
    rule(root, "parse.md", "src/**", "shared/parse_*.py", "gone/**")
    git(root, "add", "-A")
    assert dead(root, "--staged") == ["parse.md: gone/**"]  # the rule itself is in the commit
