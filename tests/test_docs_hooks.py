"""Tests of scripts/docs_hooks.py: a rule left untouched after its code changed, and a plan just closed."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "duck-factory" / "scripts" / "docs_hooks.py"


def write(path: Path, text: str = "x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Session:
    def __init__(self, tmp_path: Path, session: str = "s1") -> None:
        self.root = tmp_path / "proj"
        (self.root / ".git").mkdir(parents=True, exist_ok=True)
        self.cache = tmp_path / "cache"
        self.session = session

    def run(self, event: str, **fields: object) -> dict:
        data = {"hook_event_name": event, "session_id": self.session, "cwd": str(self.root), **fields}
        done = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            input=json.dumps(data),
            capture_output=True,
            text=True,
            env={**os.environ, "XDG_CACHE_HOME": str(self.cache)},
            check=False,
        )
        assert done.returncode == 0 and done.stderr == "", done.stderr
        return json.loads(done.stdout) if done.stdout.strip() else {}

    def edit(self, path: Path, text: str | None = None) -> dict:
        tool = {"tool_name": "Edit", "tool_input": {"file_path": str(path)}}
        self.run("PreToolUse", **tool)
        if text is not None:
            write(path, text)
        return self.run("PostToolUse", **tool)

    def patch(self, *rel: str) -> dict:
        body = "".join(f"*** Update File: {r}\n@@\n-a\n+b\n" for r in rel)
        tool = {"tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n{body}*** End Patch\n"}}
        self.run("PreToolUse", **tool)
        return self.run("PostToolUse", **tool)

    def stop(self, active: bool = False) -> dict:
        return self.run("Stop", stop_hook_active=active)


RULE = '---\npaths:\n  - "agent/lib/telegram*"\n  - "agent/lib/telegram-{webhook,widgets}/**"\n---\n# Telegram\n'


def test_a_rule_left_untouched_after_its_code_changed_continues_the_turn_once(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "telegram.md", RULE)
    code = write(s.root / "agent" / "lib" / "telegram-webhook" / "handler.ts")
    s.edit(code)
    out = s.stop()
    assert out["decision"] == "block"
    assert ".claude/rules/telegram.md" in out["reason"] and "agent/lib/telegram-webhook/handler.ts" in out["reason"]
    assert s.stop(active=True) == {}  # the turn it continued does not continue again
    s.edit(code)
    assert s.stop() == {}  # once per rule per session


def test_silent_when_the_rule_was_edited_too_or_the_code_is_not_covered(tmp_path: Path) -> None:
    s = Session(tmp_path)
    rule = write(s.root / ".claude" / "rules" / "telegram.md", RULE)
    s.edit(write(s.root / "agent" / "lib" / "telegram.ts"))
    s.edit(rule)
    assert s.stop() == {}
    other = Session(tmp_path, "s2")
    other.edit(write(other.root / "agent" / "lib" / "memory.ts"))  # no rule covers it
    assert other.stop() == {}


def test_paths_as_a_comma_list_and_a_codex_patch(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "ui.md", "---\npaths: src/ui/**/*.{ts,tsx}, web/*.css\n---\n# UI\n")
    write(s.root / "src" / "ui" / "deep" / "button.tsx")
    s.patch("src/ui/deep/button.tsx")
    out = s.stop()
    assert out["decision"] == "block" and ".claude/rules/ui.md" in out["reason"]


def test_every_forgotten_rule_of_the_turn_in_one_message(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths:\n  - a/**\n---\n# A\n")
    write(s.root / ".claude" / "rules" / "b.md", "---\npaths:\n  - b/**\n---\n# B\n")
    s.edit(write(s.root / "a" / "x.py"))
    s.edit(write(s.root / "b" / "y.py"))
    out = s.stop()
    assert "rules/a.md" in out["reason"] and "rules/b.md" in out["reason"]


def test_a_plan_just_closed_asks_for_its_important_decisions(tmp_path: Path) -> None:
    s = Session(tmp_path)
    plan = write(s.root / "docs" / "plans" / "export.md", "# Export\n\nStatus: active\n")
    out = s.edit(plan, "# Export\n\nStatus: done\n")
    note = out["hookSpecificOutput"]["additionalContext"]
    assert "docs/decisions.md" in note and "decisions-archive.md" in note
    assert "hard to reverse" in note and "surprising" in note and "trade-off" in note
    assert s.edit(plan, "# Export\n\nStatus: done\n\nA typo fixed.\n") == {}  # already closed: no transition
    write(plan, "# Export\n\nStatus: active\n")
    assert (
        "docs/decisions.md" in s.edit(plan, "# Export\n\n**Status:** done\n")["hookSpecificOutput"]["additionalContext"]
    )


def test_a_plan_written_closed_at_once_and_other_files_say_nothing(tmp_path: Path) -> None:
    s = Session(tmp_path)
    new = s.root / "docs" / "plans" / "short.md"
    assert "docs/decisions.md" in s.edit(new, "# Short\n\nStatus: done\n")["hookSpecificOutput"]["additionalContext"]
    assert s.edit(write(s.root / "notes.md"), "Status: done\n") == {}


def test_bad_input_is_silent(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT)],
        input="not json",
        capture_output=True,
        text=True,
        env={**os.environ, "XDG_CACHE_HOME": str(tmp_path)},
        check=False,
    )
    assert done.returncode == 0 and done.stdout == "" and done.stderr == ""


def test_both_plugins_carry_the_same_script_on_its_events() -> None:
    codex = ROOT / "plugins" / "duck-factory-codex"
    assert (codex / "scripts" / "docs_hooks.py").read_bytes() == SCRIPT.read_bytes()
    for plugin, root_var in ((ROOT / "plugins" / "duck-factory", "CLAUDE_PLUGIN_ROOT"), (codex, "PLUGIN_ROOT")):
        hooks = json.loads((plugin / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        if plugin == codex:
            command = 'python3 -I -B "${PLUGIN_ROOT}/scripts/area_rules.py"'
            edits = "^(apply_patch|Edit|Write|Bash)$"
            assert len(hooks["Stop"]) == len(hooks["Stop"][0]["hooks"]) == 1
        else:
            command = 'python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/docs_hooks.py"'
            edits = "Edit|Write|MultiEdit"
        for event in ("PreToolUse", "PostToolUse", "Stop"):
            groups = [g for g in hooks[event] if command in [hook["command"] for hook in g["hooks"]]]
            assert len(groups) == 1, (plugin, event)
            assert groups[0].get("matcher") == (None if event == "Stop" else edits), (plugin, event)


def matches(tmp_path: Path, paths: str, *files: str) -> list[bool]:
    sys.path.insert(0, str(SCRIPT.parent))
    import docs_hooks

    rule = write(tmp_path / "rule.md", f"---\n{paths}\n---\n# Rule\n")
    compiled = docs_hooks.patterns(rule)
    return [any(regex.match(f) for regex in compiled) for f in files]


def test_paths_match_as_claude_code_matches_them(tmp_path: Path) -> None:
    # The table of code.claude.com/docs/en/memory, "Path-specific rules", read 02.12.
    assert matches(tmp_path, 'paths: "**/*.ts"', "a.ts", "src/deep/b.ts", "a.tsx") == [True, True, False]
    assert matches(tmp_path, 'paths: "src/**/*"', "src/a.py", "src/x/b.py", "lib/a.py") == [True, True, False]
    assert matches(tmp_path, 'paths: "*.md"', "README.md", "docs/README.md", "a.py") == [True, True, False]
    assert matches(tmp_path, 'paths: "/*.md"', "README.md", "docs/README.md") == [True, False]
    assert matches(tmp_path, 'paths: "src/components/*.tsx"', "src/components/a.tsx", "src/components/x/b.tsx") == [
        True,
        False,
    ]
    assert matches(tmp_path, 'paths: "src/[ab].py"', "src/a.py", "src/c.py") == [True, False]


def test_paths_in_every_yaml_form_and_no_other_key(tmp_path: Path) -> None:
    assert matches(tmp_path, "paths:\n- src/**", "src/a.py") == [True]  # a list without indent
    assert matches(tmp_path, 'paths:\n  - "src/**" # the sources', "src/a.py") == [True]
    assert matches(tmp_path, "paths: [src/**, lib/*.py]", "src/a.py", "lib/b.py") == [True, True]
    assert matches(tmp_path, "globs: src/**", "src/a.py") == [False]  # Claude Code reads only `paths`
    many = "paths: " + "{a,b}" * 11 + "/x.py"  # 2048 patterns, over the budget of 1000: used as written
    assert matches(tmp_path, many, "a" * 11 + "/x.py") == [False]


def test_a_deleted_or_moved_file_counts_for_its_rule(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    tool = {
        "tool_name": "apply_patch",
        "tool_input": {"command": "*** Begin Patch\n*** Delete File: a/one.py\n*** End Patch\n"},
    }
    s.run("PreToolUse", **tool)
    s.run("PostToolUse", **tool)
    assert ".claude/rules/a.md" in s.stop()["reason"]
    t = Session(tmp_path, "s2")
    move = "*** Begin Patch\n*** Update File: a/two.py\n*** Move to: c/two.py\n@@\n-a\n+b\n*** End Patch\n"
    t.run("PreToolUse", tool_name="apply_patch", tool_input={"command": move})
    t.run("PostToolUse", tool_name="apply_patch", tool_input={"command": move})
    assert ".claude/rules/a.md" in t.stop()["reason"]


def test_a_continued_turn_with_a_new_rule_does_not_continue_again(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    write(s.root / ".claude" / "rules" / "b.md", "---\npaths: b/**\n---\n# B\n")
    s.edit(write(s.root / "a" / "x.py"))
    assert s.stop()["decision"] == "block"
    s.edit(write(s.root / "b" / "y.py"))  # during the continued turn
    assert s.stop(active=True) == {}


def test_one_unreadable_rule_or_a_second_repository_silences_nothing(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    (s.root / ".claude" / "rules" / "00-gone.md").symlink_to(s.root / "nowhere.md")
    s.edit(write(s.root / "a" / "x.py"))
    assert ".claude/rules/a.md" in s.stop()["reason"]
    other = tmp_path / "other"  # the same session moves to another repository with a rule of the same name
    (other / ".git").mkdir(parents=True)
    write(other / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    s.root = other
    s.edit(write(other / "a" / "x.py"))
    assert ".claude/rules/a.md" in s.stop()["reason"]


def test_edits_of_parallel_calls_are_all_kept(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    s = Session(tmp_path)
    for n in range(12):
        write(s.root / ".claude" / "rules" / f"r{n}.md", f"---\npaths: m{n}/**\n---\n# R\n")
    files = [write(s.root / f"m{n}" / "x.py") for n in range(12)]
    tool = [{"tool_name": "Edit", "tool_input": {"file_path": str(f)}} for f in files]
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda t: s.run("PostToolUse", **t), tool))
    reason = s.stop()["reason"]
    assert all(f"rules/r{n}.md" in reason for n in range(12)), reason


def test_a_plan_renamed_or_edited_without_its_snapshot_was_not_just_closed(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / "docs" / "plans" / "old.md", "# P\n\nStatus: done\n")
    move = "*** Begin Patch\n*** Update File: docs/plans/old.md\n*** Move to: docs/plans/new.md\n@@\n-# P\n+# P2\n*** End Patch\n"
    s.run("PreToolUse", tool_name="apply_patch", tool_input={"command": move}, tool_use_id="t1")
    (s.root / "docs" / "plans" / "old.md").rename(s.root / "docs" / "plans" / "new.md")
    assert s.run("PostToolUse", tool_name="apply_patch", tool_input={"command": move}, tool_use_id="t1") == {}
    plan = s.root / "docs" / "plans" / "new.md"
    # In Codex each hook is trusted on its own: PostToolUse may run without the PreToolUse that saw the plan done.
    assert s.run("PostToolUse", tool_name="Edit", tool_input={"file_path": str(plan)}, tool_use_id="t2") == {}


def test_a_plan_closed_outside_the_repository_or_with_a_bom(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    elsewhere = write(tmp_path / "b" / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    code = write(s.root / "a" / "x.py")
    patch = f"*** Begin Patch\n*** Update File: {elsewhere}\n@@\n-a\n+b\n*** Update File: a/x.py\n@@\n-a\n+b\n*** End Patch\n"
    s.run("PreToolUse", tool_name="apply_patch", tool_input={"command": patch})
    write(elsewhere, "# P\n\nStatus: done\n")
    out = s.run("PostToolUse", tool_name="apply_patch", tool_input={"command": patch})
    assert str(elsewhere) in out["hookSpecificOutput"]["additionalContext"]
    assert "a/x.py" in s.stop()["reason"] and code.exists()  # the other file of the patch was recorded
    bom = write(s.root / "docs" / "plans" / "bom.md", "﻿# Bom\n\nStatus: active\n")
    assert "decisions.md" in s.edit(bom, "﻿# Bom\n\nStatus: done\n")["hookSpecificOutput"]["additionalContext"]


def test_the_hook_reads_its_input_as_utf_8_whatever_the_console(tmp_path: Path) -> None:
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "a.md", '---\npaths: "*.py"\n---\n# A\n')
    code = write(s.root / "\u043f\u0440\u0438\u0432\u0435\u0442.py")  # a Cyrillic name
    event = json.dumps(
        {
            "hook_event_name": "PostToolUse",
            "session_id": "s1",
            "cwd": str(s.root),
            "tool_name": "Edit",
            "tool_input": {"file_path": str(code)},
        },
        ensure_ascii=False,
    )
    console = (  # a Windows console: stdin in cp1252, which has no Cyrillic
        "import io, runpy, sys; "
        "sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding='cp1252', errors='replace'); "
        f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')"
    )
    env = {**os.environ, "XDG_CACHE_HOME": str(s.cache)}
    subprocess.run([sys.executable, "-I", "-c", console], input=event.encode(), env=env, check=True)
    assert "\u043f\u0440\u0438\u0432\u0435\u0442.py" in s.stop()["reason"]


def test_a_bad_bracket_matches_nothing_and_silences_nothing(tmp_path: Path) -> None:
    # The Claude Code docs: an invalid pattern matches nothing, and the rule's other patterns keep working.
    assert matches(tmp_path, 'paths: ["src/[z-a].py", "lib/**"]', "src/a.py", "lib/b.py") == [False, True]
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "00-bad.md", '---\npaths: "[z-a].py"\n---\n# Bad\n')
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    s.edit(write(s.root / "a" / "x.py"))
    assert ".claude/rules/a.md" in s.stop()["reason"]


def test_a_comment_without_quotes_and_one_budget_for_the_whole_rule(tmp_path: Path) -> None:
    assert matches(tmp_path, "paths: src/** # the sources", "src/a.py") == [True]
    nine = "{a,b}" * 9  # 512 patterns each: the second goes over the budget of 1000 and is used as written
    out = matches(tmp_path, f'paths: ["{nine}/x.py", "{nine}/y.py"]', "a" * 9 + "/x.py", "a" * 9 + "/y.py")
    assert out == [True, False]


def test_the_snapshot_of_a_plan_belongs_to_its_own_call(tmp_path: Path) -> None:
    s = Session(tmp_path)
    plan = write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    edit = {"tool_name": "Edit", "tool_input": {"file_path": str(plan)}}
    s.run("PreToolUse", tool_use_id="t1", **edit)
    write(plan, "# P\n\nStatus: done\n")
    s.run("PreToolUse", tool_use_id="t2", **edit)  # a second call starts before the first one ends
    assert "decisions.md" in s.run("PostToolUse", tool_use_id="t1", **edit)["hookSpecificOutput"]["additionalContext"]
    assert s.run("PostToolUse", tool_use_id="t2", **edit) == {}


def test_a_pattern_over_the_budget_or_unreadable_matches_nothing_and_says_nothing(tmp_path: Path) -> None:
    nine = "{a,b}" * 9
    assert matches(tmp_path, f'paths: ["{nine}/x.py", "{nine}/y.py"]', f"{nine}/y.py") == [False]  # not literally
    assert matches(tmp_path, 'paths: "src/[z-a].py"', "src/[z-a].py") == [False]
    s = Session(tmp_path)  # Session.run asserts an empty stderr
    write(s.root / ".claude" / "rules" / "odd.md", '---\npaths: ["[a--b].py", "a/**"]\n---\n# Odd\n')
    s.edit(write(s.root / "a" / "x.py"))
    assert ".claude/rules/odd.md" in s.stop()["reason"]


def test_a_call_without_its_own_snapshot_takes_no_other(tmp_path: Path) -> None:
    s = Session(tmp_path)
    plan = write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    edit = {"tool_name": "Edit", "tool_input": {"file_path": str(plan)}}
    s.run("PreToolUse", tool_use_id="t1", **edit)
    write(plan, "# P\n\nStatus: done\n")
    assert s.run("PostToolUse", tool_use_id="t2", **edit) == {}  # t2 had no PreToolUse: no transition seen


def test_a_plan_whose_status_was_the_word_unseen_still_closes(tmp_path: Path) -> None:
    s = Session(tmp_path)
    plan = write(s.root / "docs" / "plans" / "odd.md", "# Odd\n\nStatus: unseen\n")
    assert "decisions.md" in s.edit(plan, "# Odd\n\nStatus: done\n")["hookSpecificOutput"]["additionalContext"]
