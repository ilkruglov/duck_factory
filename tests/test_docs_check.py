"""Tests of scripts/docs_check.py: the checks of the docs skill that need no understanding of the text."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "duck-factory" / "scripts" / "docs_check.py"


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
    assert done.stdout.strip() == "No findings."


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
    assert check(root).stdout.strip() == "No findings."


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
    write(root / ".claude" / "rules" / "flat.md", "# Flat\n\n" + "a long paragraph of history\n" * 200)
    headed = "".join(f"## Part {n}\n\n" + "text\n" * 40 for n in range(5))
    write(root / ".claude" / "rules" / "headed.md", "# Headed\n\n" + headed)
    out = check(root).stdout
    assert ".claude/rules/big.md" in out and "16 KB" in out
    assert ".claude/rules/flat.md" in out and "heading" in out
    assert "headed.md" not in out


def test_codex_needs_a_pointer_to_every_rule_and_a_small_agents_md(tmp_path: Path) -> None:
    root = project(tmp_path)
    write(root / ".claude" / "rules" / "api" / "db.md", "# DB\n")
    write(root / ".claude" / "rules" / "ui.md", "# UI\n")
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
    write(root / ".claude" / "rules" / "ui.md", "# UI\n")
    assert check(root).stdout.strip() == "No findings."  # a Claude-only project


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


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True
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
    assert check(root).stdout.strip() == "No findings."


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
    assert "AGENTS.override.md: 33 KiB" in check(root).stdout


def test_a_memory_index_too_large_in_bytes(tmp_path: Path) -> None:
    memory = tmp_path / "memory"
    write(memory / "MEMORY.md", "".join(f"- {'x' * 200}\n" for _ in range(110)))
    out = check(project(tmp_path), memory=memory).stdout
    assert "MEMORY.md: 110 lines, 21 KB" in out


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
    assert done.returncode == 2 and "git" in done.stderr and "No findings." not in done.stdout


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
