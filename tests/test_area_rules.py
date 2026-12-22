"""Codex docs hooks, invoked as independent processes like the host does."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/duck-factory-codex"
HOOK = PLUGIN / "scripts/area_rules.py"
RULE = '---\npaths:\n  - "src/**/*.py"\n---\n# Billing\nCheck the invoice first.\n'
PATCH = "*** Begin Patch\n*** Update File: src/main.py\n@@\n-old\n+new\n*** End Patch\n"


class Project:
    def __init__(self, folder: Path) -> None:
        self.root = folder / "sample app"
        self.home = folder / "profile"
        self.home.mkdir()
        self.session = "one"
        self.write("src/main.py", "old\n")
        self.write(".claude/rules/billing.md", RULE)
        self.trust("trusted")

    def write(self, name: str, text: str) -> Path:
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def trust(self, level: str) -> None:
        (self.home / "config.toml").write_text(
            f'[projects.{json.dumps(str(self.root))}]\ntrust_level="{level}"\n', encoding="utf-8"
        )

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def shell_write(self, name: str, text: str) -> Path:
        command = "printf value > " + shlex.quote(name)
        self.call("PreToolUse", command)
        path = self.write(name, text)
        self.call("PostToolUse", command)
        return path

    def commit(self, message: str) -> None:
        cmd = "git commit -m " + shlex.quote(message)
        self.call("PreToolUse", cmd)
        output = self.git("commit", "-m", message)
        self.call("PostToolUse", cmd, tool_response=output)

    def call(self, event: str, cmd: str = "", **extra: object) -> dict:
        obj = {
            "hook_event_name": event,
            "session_id": self.session,
            "cwd": str(self.root),
            "tool_use_id": "call",
            "tool_name": "apply_patch" if cmd.startswith("***") else "Bash",
            "tool_input": {"command": cmd},
        }
        obj.update(extra)
        p = subprocess.run(
            [sys.executable, "-I", "-B", str(HOOK)],
            input=json.dumps(obj),
            capture_output=True,
            text=True,
            check=True,
            cwd=self.root,
            env={**os.environ, "CODEX_HOME": str(self.home), "XDG_CACHE_HOME": str(self.home / "cache")},
        )
        assert not p.stderr
        return json.loads(p.stdout or "{}")

    def start(self, source: str = "startup") -> str:
        return self.call("SessionStart", source=source).get("hookSpecificOutput", {}).get("additionalContext", "")

    def patch(self, command: str = PATCH) -> str:
        response = self.call("PreToolUse", command)
        if not response:
            return ""
        h = response["hookSpecificOutput"]
        assert h["hookEventName"] == "PreToolUse" and h["permissionDecision"] == "deny"
        return h["permissionDecisionReason"]


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


def test_patch_stops_once_and_recovers_current_rules(project: Project) -> None:
    project.write(".claude/rules/base.md", "Always test.")
    assert "Always test." in project.start()
    assert RULE in project.patch()
    assert not project.patch()
    project.write(".claude/rules/billing.md", RULE.replace("invoice", "total"))
    assert "total first" in project.patch()
    assert not project.patch()
    for source in ("compact", "resume"):
        s = project.start(source)
        assert "Always test." in s and "total first" in s and "invoice" not in s
        assert not project.patch()
    project.session = "other"
    assert "total first" in project.patch()


def test_read_only_loads_matching_rules(project: Project) -> None:
    assert not project.start()
    assert not project.call("PostToolUse", "echo src/main.py")
    out = project.call("PostToolUse", 'cat "src/main.py"')
    assert RULE in out["hookSpecificOutput"]["additionalContext"]
    assert not project.call("PostToolUse", "cat src/main.py")
    assert not project.patch()


def test_large_rule_can_be_read_by_hand_and_does_not_loop(project: Project) -> None:
    project.write(".claude/rules/billing.md", RULE + "\u044f" * 34000)
    s = project.patch()
    assert "billing.md" in s and "invoice" not in s and len(s.encode()) <= 65536
    assert not project.patch()


def test_no_implicit_trust_or_external_links(project: Project) -> None:
    project.trust("untrusted")
    assert not project.start() and not project.patch()
    project.trust("trusted")
    assert not project.patch(PATCH.replace("src/main.py", "../src/main.py"))
    other = project.home / "private.md"
    other.write_text("PRIVATE")
    (project.root / ".claude/rules/link.md").symlink_to(other)
    assert "PRIVATE" not in project.start()
    project.write("child/.git/config", "")
    project.write("child/.claude/rules/private.md", "PRIVATE")
    assert not project.call("SessionStart", source="startup", cwd=str(project.root / "child"))


def test_moved_paths_and_stop_without_git(project: Project) -> None:
    project.write(".claude/rules/new.md", "---\npaths: new/**\n---\nDestination.")
    move = PATCH.replace("@@", "*** Move to: new/main.py\n@@")
    msg = project.patch(move)
    assert "Destination." in msg and RULE in msg
    assert not project.patch(move)
    project.call("PostToolUse", move)
    reason = project.call("Stop")["reason"]
    assert "billing.md" in reason and "new.md" in reason
    assert not project.call("Stop")


def test_the_reminder_names_a_rule_over_the_limit(project: Project) -> None:
    project.patch()
    project.call("PostToolUse", PATCH)
    assert "over the limit" not in project.call("Stop")["reason"]
    rule = project.root / ".claude/rules/billing.md"
    rule.write_text(rule.read_text(encoding="utf-8") + "history\n" * 300, encoding="utf-8")
    project.start()
    project.patch()
    project.call("PostToolUse", PATCH)
    reason = " ".join(project.call("Stop")["reason"].split())
    lines = len(rule.read_text(encoding="utf-8").splitlines())
    assert f'".claude/rules/billing.md" ({lines} lines, 3 KB, over the limit) covers' in reason
    assert "first take the history out of the part you touch" in reason


def test_a_rule_over_the_limit_is_named_before_the_rest(project: Project) -> None:
    # The message holds 24 notes: a long rule behind them was cut out, and the advice to shorten it stayed.
    scope = "---\npaths:\n  - src/**\n---\n"
    for number in range(25):
        project.write(f".claude/rules/a{number:02}.md", scope + "# Short\n")
    project.write(".claude/rules/z.md", scope + "history\n" * 300)
    project.start()
    project.patch()
    project.call("PostToolUse", PATCH)
    assert '".claude/rules/z.md" (304 lines, 3 KB, over the limit)' in project.call("Stop")["reason"]


def test_the_note_of_a_closed_plan_stands_before_the_rules(project: Project) -> None:
    project.git("init", "-q")
    project.write("docs/plans/a.md", "# A\n\nStatus: active\n")
    for number in range(24):
        project.write(f".claude/rules/a{number:02}.md", "---\npaths:\n  - src/**\n---\n" + "history\n" * 300)
    project.git("add", ".")
    project.git("commit", "-qm", "base")
    project.start()
    project.shell_write("docs/plans/a.md", "# A\n\nStatus: done\n")
    project.shell_write("src/main.py", "changed\n")
    reason = project.call("Stop")["reason"]
    assert '"docs/plans/a.md" is now done' in reason and "over the limit" in reason


def test_git_shell_dirty_commit_and_ignored_plan(project: Project) -> None:
    project.git("init", "-q")
    project.write(".gitignore", "docs/plans/\n")
    project.write("docs/plans/a.md", "# Work\nStatus: active\n")
    project.git("add", ".")
    project.git("commit", "-qm", "base")
    project.write("src/other.py", "other")
    project.start()
    assert not project.call("Stop")
    project.shell_write("src/main.py", "changed\n")
    project.shell_write("docs/plans/a.md", "# Work\nStatus: done\n")
    reason = project.call("Stop")["reason"]
    assert "billing.md" in reason and "decisions.md" in reason and "src/other.py" not in reason
    assert not project.call("Stop")
    project.write("src/next.py", "new")
    project.git("add", "src/next.py")
    project.commit("next")
    reason = project.call("Stop")["reason"]
    assert "src/next.py" in reason and "billing.md" in reason
    assert not project.call("Stop")


def test_rule_updated_through_shell_and_stop_guard(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    project.shell_write("src/main.py", "changed")
    project.shell_write(".claude/rules/billing.md", RULE + "Updated.")
    assert not project.call("Stop")
    project.shell_write("src/main.py", "changed again")
    assert not project.call("Stop", stop_hook_active=True)


def test_docs_instruction_for_corrections_and_audit() -> None:
    docs = PLUGIN / "skills/docs"
    skill = " ".join((docs / "SKILL.md").read_text().split())
    audit = " ".join((docs / "audit.md").read_text().split())
    assert "user correction" in skill and "counterexample" in skill
    assert "Size alone never justifies deletion" in audit and "Chronicles and length" in audit


@pytest.mark.parametrize("guide", ["README.md", "README.ru.md"])
def test_guides_describe_codex_rules_and_limits(guide: str) -> None:
    text = (PLUGIN.parents[1] / guide).read_text(encoding="utf-8")
    details = text.split("## Codex\n", 1)[1].split("scripts/area_rules.py", 1)
    assert len(details) == 2
    section = details[1].split("\n###", 1)[0]
    for key in ("trust_level", "paths:", "64 KiB", "apply_patch", "HEAD", "Stop", "compact", "resume"):
        assert key in section
    flat = " ".join(section.split())
    for term in ("tool_use_id", "`chmod -x`", "`sed -i -e`", "`mv`", "`git commit`", "`--amend`", "reflog"):
        assert term in flat
    assert "`.md`" in flat and "`.rst`" in flat
    if guide == "README.md":
        assert "below 9,000 bytes" in flat and "current directory up to the project root" in flat
    else:
        assert (
            "\u043c\u0435\u043d\u044c\u0448\u0435 9 000 \u0431\u0430\u0439\u0442" in flat
            and "\u043e\u0442 \u0440\u0430\u0431\u043e\u0447\u0435\u0439 \u043f\u0430\u043f\u043a\u0438 \u0434\u043e \u043a\u043e\u0440\u043d\u044f \u043f\u0440\u043e\u0435\u043a\u0442\u0430"
            in flat
        )


def test_ignored_rules_updated_outside_the_patch_tool(project: Project) -> None:
    project.git("init", "-q")
    project.write(".gitignore", ".claude/rules/\n")
    project.start()
    project.shell_write("src/main.py", "different")
    project.shell_write(".claude/rules/billing.md", RULE + "New behavior.")
    assert not project.call("Stop")


def test_manual_read_and_patch_share_one_plan_reminder(project: Project) -> None:
    project.write("docs/plans/p.md", "# P\nStatus: active\n")
    project.start()
    patch = PATCH.replace("src/main.py", "docs/plans/p.md")
    assert not project.patch(patch)
    project.write("docs/plans/p.md", "# P\nStatus: done\n")
    assert "decisions.md" in str(project.call("PostToolUse", patch))
    assert not project.call("Stop")


def test_recovery_never_reintroduces_an_unscoped_or_removed_path(project: Project) -> None:
    assert RULE in project.patch()
    project.write(".claude/rules/billing.md", RULE.replace("src/**/*.py", "other/*.js"))
    assert "invoice" not in project.start("compact")
    assert not project.patch()
    project.write("other/module.js", "")
    assert "invoice" in str(project.call("PostToolUse", "cat other/module.js"))


def test_unchanged_files_from_another_project_are_not_restored(project: Project) -> None:
    assert RULE in project.patch()
    project.root = project.root.parent / "other"
    project.write(".claude/rules/billing.md", RULE)
    project.trust("trusted")
    assert not project.start("resume")
    assert RULE in project.patch()


def test_untrusted_nested_rules_do_not_leak(project: Project) -> None:
    project.write(".claude/rules/nested/.git/config", "")
    project.write(".claude/rules/nested/code.md", "Foreign")
    path = project.write(".claude/rules/private/code.md", "Private")
    with (project.home / "config.toml").open("a", encoding="utf-8") as handle:
        handle.write(f'[projects.{json.dumps(str(path.parent))}]\ntrust_level="untrusted"\n')
    assert not project.start()
    assert "Foreign" not in project.patch()
    assert "Private" not in project.start("compact")


def test_denial_uses_a_smaller_feedback_budget(project: Project) -> None:
    project.write(".claude/rules/billing.md", RULE + "0123 " * 9000)
    msg = project.patch()
    assert len(msg.encode()) < 9500 and "billing.md" in msg and "in full" in msg
    assert not project.patch()
    assert "0123 " * 9000 in project.start("compact")
    groups = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
    assert "additionalContextLimit" not in groups["Stop"][0]["hooks"][0]


def test_stop_treats_filenames_as_data(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    project.shell_write("src/fake\nnotice.py", "")
    reason = project.call("Stop")["reason"]
    assert "fake\\nnotice.py" in reason and "fake\nnotice" not in reason


def test_old_plan_moves_and_other_sessions(project: Project) -> None:
    old = project.write("docs/plans/old.md", "Status: done")
    p = project.write("docs/plans/live.md", "Status: active")
    project.start()
    old.rename(old.with_name("new.md"))
    assert not project.call("Stop")
    p.write_text("Status: done")
    project.start("resume")
    assert not project.call("Stop")
    p.write_text("Status: active")
    assert not project.call("Stop")
    project.shell_write("docs/plans/live.md", "Status: done")
    reason = project.call("Stop")["reason"]
    assert "You closed" not in reason and "decisions.md" in reason


def test_subdirectory_plan_scope(project: Project) -> None:
    project.git("init", "-q")
    project.write("sub/docs/plans/old.md", "Status: done")
    project.write("sub/docs/plans/active.md", "Status: active")
    project.start()
    assert not project.call("Stop", cwd=str(project.root / "sub"))
    command = "sed -i 's/active/done/' docs/plans/active.md"
    project.call("PreToolUse", command, cwd=str(project.root / "sub"))
    project.write("sub/docs/plans/active.md", "Status: done")
    project.call("PostToolUse", command, cwd=str(project.root / "sub"))
    assert "active.md" in project.call("Stop", cwd=str(project.root / "sub"))["reason"]


def test_untrusted_patch_preserves_existing_plan_check(project: Project) -> None:
    project.trust("untrusted")
    p = project.write("docs/plans/live.md", "Status: active")
    patch = PATCH.replace("src/main.py", "docs/plans/live.md")
    assert not project.patch(patch)
    p.write_text("Status: done")
    assert "decisions.md" in str(project.call("PostToolUse", patch))
    assert not project.call("Stop")


def test_global_example_and_multiple_triggers(project: Project) -> None:
    project.write(".claude/rules/base.md", "---\ndescription: common\n---\nGLOBAL\n```yaml\npaths: other/**\n```")
    assert "GLOBAL" in project.start()
    project.write("src/other.py", "old")
    assert (
        RULE in project.call("PostToolUse", "cat src/main.py src/other.py")["hookSpecificOutput"]["additionalContext"]
    )
    for path in ("src/other.py", "src/main.py"):
        project.write(".claude/rules/billing.md", RULE.replace("src/**/*.py", path))
        assert "invoice" in project.start("resume")


@pytest.mark.parametrize(
    "read",
    ["rg 'old|new' src/main.py", "cat 'src/shell;file.py'", "cd src && cat main.py", "rg -n -e 'old|new' src/main.py"],
)
def test_shell_quoting(project: Project, read: str) -> None:
    project.write("src/shell;file.py", "old")
    assert RULE in project.call("PostToolUse", read).get("hookSpecificOutput", {}).get("additionalContext", "")


def test_search_pattern_is_not_a_file_read(project: Project) -> None:
    assert not project.call("PostToolUse", "rg src/main.py .claude/rules/billing.md")
    assert RULE in project.patch()


def test_shell_and_head_without_rule(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    project.shell_write("lib/change.ts", "one")
    assert "lib/change.ts" in project.call("Stop")["reason"]
    project.write("requirements.txt", "sample")
    project.git("add", "requirements.txt")
    project.commit("dependencies")
    assert "HEAD" in project.call("Stop")["reason"]
    assert not project.call("Stop")


def test_dirty_mode_move_and_commit_are_distinct(project: Project) -> None:
    project.git("init", "-q")
    p = project.write("src/main.py", "dirty")
    project.start()
    project.call("PreToolUse", "chmod +x src/main.py")
    p.chmod(0o755)
    project.call("PostToolUse", "chmod +x src/main.py")
    assert "billing.md" in project.call("Stop")["reason"]
    assert not project.call("Stop", stop_hook_active=True)
    project.git("add", "src/main.py")
    project.commit("approved")
    reason = project.call("Stop")["reason"]
    assert "HEAD" in reason and "billing.md" not in reason
    other = project.shell_write("src/temp.py", "other")
    assert "billing.md" in project.call("Stop")["reason"]
    project.call("PreToolUse", "mv src/temp.py outside.md")
    other.rename(project.root / "outside.md")
    project.call("PostToolUse", "mv src/temp.py outside.md")
    assert "src/temp.py" in project.call("Stop")["reason"]


def test_session_contention_is_local(project: Project) -> None:
    import sqlite3

    project.start()
    db = next((project.home / "cache").rglob("*.sqlite"))
    with sqlite3.connect(db) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        project.session = "parallel"
        assert RULE in project.patch()


@pytest.mark.parametrize(
    "command",
    [
        "cat -A src/main.py",
        "cat -e src/main.py",
        "rg -F '|' src/main.py",
        "rg --fixed-strings ';' src/main.py",
        "cat src/a#b.py",
        "cat src/main.py # ignored",
        "rg --color never 'old' src/main.py",
    ],
)
def test_literal_read_operands(project: Project, command: str) -> None:
    project.write("src/a#b.py", "old")
    response = project.call("PostToolUse", command)
    assert RULE in response["hookSpecificOutput"]["additionalContext"]
    assert not project.patch()


@pytest.mark.parametrize(
    "search", ["rg --color never 'src/main.py'", "rg --color=never 'src/main.py'", "grep -F 'src/main.py'"]
)
def test_expression_after_search_option_does_not_count_as_read(project: Project, search: str) -> None:
    assert not project.call("PostToolUse", search + " .claude/rules/billing.md")
    assert RULE in project.patch()


def test_resume_discards_interrupted_turn_edits_but_reloads_rules(project: Project) -> None:
    assert RULE in project.patch()
    project.call("PostToolUse", PATCH)
    assert RULE in project.start("resume")
    assert not project.call("Stop")
    project.call("PostToolUse", PATCH)
    assert "billing.md" in project.call("Stop")["reason"]


def test_recovery_includes_last_operand_of_wide_read(project: Project) -> None:
    files = [f"src/{i:03d}.py" for i in range(65)]
    for name in files:
        project.write(name, "old")
    assert project.call("PostToolUse", "cat " + " ".join(files))
    for path in (files[0], files[-1]):
        project.write(".claude/rules/billing.md", RULE.replace("src/**/*.py", path))
        assert "invoice" in project.start("compact")


def test_resume_keeps_reviewed_edits_for_later_commit(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    project.shell_write("src/main.py", "updated")
    assert "billing.md" in project.call("Stop")["reason"]
    project.start("resume")
    project.git("add", "src/main.py")
    project.commit("commit after resume")
    reason = project.call("Stop")["reason"]
    assert "HEAD" in reason and "billing.md" not in reason


def test_escaped_space_before_hash_is_part_of_the_filename(project: Project) -> None:
    project.write("src/a #b.py", "old")
    read = project.call("PostToolUse", r"cat src/a\ #b.py")
    assert RULE in read.get("hookSpecificOutput", {}).get("additionalContext", "")
    project.session = "other"
    assert not project.call("PostToolUse", "cat README.md # src/main.py")


@pytest.mark.parametrize(
    "cmd",
    ["sleep 1", "cat src/main.py", "echo 'git commit -m demo'", "python helper.py", "git pull", "git checkout other"],
)
def test_foreign_changes_do_not_block(project: Project, cmd: str) -> None:
    project.git("init", "-q")
    project.write("docs/plans/a.md", "Status: active")
    project.start()
    project.write("before.ts", "between calls")
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "other")
    project.write("docs/plans/a.md", "Status: done")
    project.git("add", ".")
    project.git("commit", "-qm", "other")
    project.write("tmp.abcd/cache/a.jsonl", "data")
    project.call("PostToolUse", cmd)
    assert not project.call("Stop")


def test_targeted_shell_ignores_other_paths_even_with_a_commit(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    cmd = "echo change > 'my file.py'"
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "foreign")
    project.git("add", "src/main.py")
    project.git("commit", "-qm", "foreign")
    project.write("my file.py", "change")
    project.write("tmp.123/cache", "other")
    project.call("PostToolUse", cmd)
    reason = project.call("Stop")["reason"]
    assert "my file.py" in reason
    assert all(x not in reason for x in ("HEAD", "billing.md", "tmp.123"))


def test_commit_requires_its_own_receipt(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    cmd = "git commit -m test"
    project.call("PreToolUse", cmd)
    project.git("add", ".")
    project.git("commit", "-qm", "someone else")
    project.call("PostToolUse", cmd, tool_response="[main 1234567] wrong commit")
    assert not project.call("Stop")


def test_unpaired_and_parallel_writes(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    cmd = "echo change > src/main.py"
    project.call("PreToolUse", cmd, tool_use_id="one")
    project.call("PreToolUse", "echo other > b.ts", tool_use_id="two")
    project.write("src/main.py", "change")
    project.write("b.ts", "other")
    project.call("PostToolUse", cmd, tool_use_id="missing")
    project.call("PostToolUse", "echo other > b.ts", tool_use_id="two")
    reason = project.call("Stop")["reason"]
    assert "b.ts" in reason and "src/main.py" not in reason
    project.call("PostToolUse", cmd, tool_use_id="one")
    assert not project.call("Stop")


def test_shell_resume_and_compact(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    cmd = "sed -i 's/old/new/' src/main.py"
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "new")
    project.start("resume")
    project.call("PostToolUse", cmd)
    assert not project.call("Stop")
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "newer")
    project.call("PostToolUse", cmd)
    project.start("compact")
    assert "billing.md" in project.call("Stop")["reason"]
    assert not project.call("Stop")


def test_only_successful_explicit_effects(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    cmd = "printf hi > src/main.py"
    project.call("PreToolUse", cmd)
    project.call("PostToolUse", cmd)
    project.write("src/main.py", "external after call")
    assert not project.call("Stop")


def test_cancelled_turn_cannot_supply_a_pending_call_or_edit(project: Project) -> None:
    project.git("init", "-q")
    cmd = "echo new > src/main.py"
    project.call("PreToolUse", cmd, turn_id="old")
    project.call("PostToolUse", PATCH, turn_id="old")
    project.write("src/main.py", "external")
    project.call("PostToolUse", cmd, turn_id="new")
    assert not project.call("Stop", turn_id="new")


def test_mismatched_command_or_session_cannot_claim_a_file(project: Project) -> None:
    project.git("init", "-q")
    cmd = "echo new > src/main.py"
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "other")
    project.call("PostToolUse", cmd, session_id="other")
    assert not project.call("Stop", session_id="other")
    project.call("PostToolUse", "cat src/main.py")
    assert not project.call("Stop")


def test_commit_skips_intervening_foreign_commit(project: Project) -> None:
    project.git("init", "-q")
    cmd = "git commit -m own"
    project.call("PreToolUse", cmd)
    project.git("add", "src/main.py")
    project.git("commit", "-qm", "external")
    project.write("README.md", "docs only")
    project.git("add", "README.md")
    output = project.git("commit", "-m", "own")
    project.call("PostToolUse", cmd, tool_response=output)
    assert not project.call("Stop")


def test_ignored_and_untrusted_shell_paths_never_notify(project: Project) -> None:
    project.git("init", "-q")
    project.write(".gitignore", "src/local.py\n")
    project.shell_write("src/local.py", "ignored")
    project.shell_write(".tmp/foo.py", "scratch")
    project.shell_write("../outside.py", "outside")
    project.write("src/sub/.git/config", "")
    project.shell_write("src/sub/app.py", "nested")
    assert not project.call("Stop")


def test_legacy_session_changes_have_no_ownership(project: Project) -> None:
    import sqlite3

    project.start()
    db = next((project.home / "cache").rglob("*.sqlite"))
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE session SET state=?", (json.dumps({"baseline": {}, "edited": ["src/main.py"]}),))
    assert not project.call("Stop")


def test_amend_does_not_claim_original_commit(project: Project) -> None:
    project.git("init", "-q")
    project.git("add", "src/main.py")
    project.git("commit", "-qm", "other")
    project.start()
    cmd = "git commit --amend -m renamed"
    project.call("PreToolUse", cmd)
    output = project.git("commit", "--amend", "-m", "renamed")
    project.call("PostToolUse", cmd, tool_response=output)
    assert not project.call("Stop")


def test_foreign_file_during_quoted_example(project: Project) -> None:
    project.git("init", "-q")
    project.start()
    cmd = "printf '%s' 'echo value > src/main.py'"
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "foreign")
    project.call("PostToolUse", cmd)
    assert not project.call("Stop")


def test_amend_during_external_commit_does_not_claim_its_code(project: Project) -> None:
    project.git("init", "-q")
    project.git("add", ".")
    project.git("commit", "-qm", "base")
    project.start()
    cmd = "git commit --amend -m renamed"
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "external")
    project.git("commit", "-qam", "external")
    output = project.git("commit", "--amend", "-m", "renamed")
    project.call("PostToolUse", cmd, tool_response=output)
    assert not project.call("Stop")
    project.write("src/main.py", "mine")
    project.git("add", "src/main.py")
    project.call("PreToolUse", cmd)
    output = project.git("commit", "--amend", "-m", "renamed")
    project.call("PostToolUse", cmd, tool_response=output)
    assert "billing.md" in project.call("Stop")["reason"]


@pytest.mark.parametrize("cmd", ['printf "a & b" > src/main.py', r'printf "%s\n" "a & b" > src/main.py'])
def test_redirect_with_quoted_punctuation(project: Project, cmd: str) -> None:
    project.git("init", "-q")
    project.start()
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "a & b")
    project.call("PostToolUse", cmd)
    assert "billing.md" in project.call("Stop")["reason"]


@pytest.mark.parametrize("message", ["fix #123 (a & b)", r"fix \"quoted\" text"])
def test_commit_with_quoted_punctuation(project: Project, message: str) -> None:
    project.git("init", "-q")
    project.start()
    project.git("add", "src/main.py")
    cmd = f'git commit -m "{message}"'
    project.call("PreToolUse", cmd)
    output = project.git(*shlex.split(cmd)[1:])
    project.call("PostToolUse", cmd, tool_response=output)
    assert "HEAD" in project.call("Stop")["reason"]


def test_move_to_directory_from_scratch(project: Project) -> None:
    project.git("init", "-q")
    src = project.write(".tmp/foo.py", "scratch")
    project.start()
    cmd = "mv .tmp/foo.py src/"
    project.call("PreToolUse", cmd)
    src.rename(project.root / "src/foo.py")
    project.call("PostToolUse", cmd)
    reason = project.call("Stop")["reason"]
    assert "src/foo.py" in reason and ".tmp/" not in reason


def test_merge_commit_compares_against_first_parent(project: Project) -> None:
    project.git("init", "-q", "-b", "primary")
    project.git("add", ".")
    project.git("commit", "-qm", "initial")
    project.git("checkout", "-qb", "second")
    project.write("src/second.py", "second")
    project.git("add", "src/second.py")
    project.git("commit", "-qm", "other")
    project.git("checkout", "-q", "primary")
    project.write("src/first.py", "first")
    project.git("add", "src/first.py")
    project.git("commit", "-qm", "first")
    project.start()
    project.git("merge", "--no-ff", "--no-commit", "second")
    project.commit("merge")
    reason = project.call("Stop")["reason"]
    assert "HEAD" in reason and "src/second.py" in reason and "src/first.py" not in reason


@pytest.mark.parametrize("prefix", ['sed -i "s/old/new/g"', 'sed -i -e "s/old/new/g"', "chmod +x", "chmod -x"])
def test_multiple_explicit_write_targets(project: Project, prefix: str) -> None:
    project.git("init", "-q")
    project.start()
    cmd = prefix + " src/main.py 'src/two words.py'"
    second = project.write("src/two words.py", "old")
    if prefix == "chmod -x":
        second.chmod(0o755)
        (project.root / "src/main.py").chmod(0o755)
    project.call("PreToolUse", cmd)
    for path in (project.root / "src/main.py", second):
        if prefix.startswith("chmod"):
            path.chmod(0o644 if prefix == "chmod -x" else 0o755)
        else:
            path.write_text("new")
    project.write("src/unrelated.py", "foreign")
    project.call("PostToolUse", cmd)
    reason = project.call("Stop")["reason"]
    assert "src/main.py" in reason and "src/two words.py" in reason and "unrelated" not in reason


def test_literal_printf_format_is_not_a_shell_expression(project: Project) -> None:
    project.git("init", "-q")
    cmd = r"""printf '%s\n' 'x > y' > src/main.py"""
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "x > y\n")
    project.call("PostToolUse", cmd)
    assert "billing.md" in project.call("Stop")["reason"]


def test_concurrent_amend_only_checks_actual_delta(project: Project) -> None:
    project.git("init", "-q")
    mine = project.write("src/mine.py", "base")
    project.git("add", ".")
    project.git("commit", "-qm", "initial")
    project.start()
    mine.write_text("new")
    cmd = "git commit --amend -a -m renamed"
    project.call("PreToolUse", cmd)
    project.write("src/main.py", "external")
    project.git("commit", "-qm", "external", "--", "src/main.py")
    output = project.git("commit", "--amend", "-a", "-m", "renamed")
    project.call("PostToolUse", cmd, tool_response=output)
    reason = project.call("Stop")["reason"]
    assert "src/mine.py" in reason and "src/main.py" not in reason
