"""Tests of scripts/docs_hooks.py: a rule left untouched after its code changed, and a plan just closed."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "duck-factory" / "scripts" / "docs_hooks.py"


def write(path: Path, text: str = "x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


GIT_ENV = {  # tests see neither the user's git settings nor their hooks
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}


class Session:
    def __init__(self, tmp_path: Path, session: str = "s1") -> None:
        self.root = tmp_path / "proj"
        (self.root / ".git").mkdir(parents=True, exist_ok=True)
        self.cache = tmp_path / "cache"
        self.session = session
        self.env = {**os.environ, **GIT_ENV, "XDG_CACHE_HOME": str(self.cache)}
        self.calls = 0

    def run(self, event: str, **fields: object) -> dict:
        data = {"hook_event_name": event, "session_id": self.session, "cwd": str(self.root), **fields}
        done = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            input=json.dumps(data),
            capture_output=True,
            text=True,
            env=self.env,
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

    def bash(self, command: str) -> dict:
        """A Bash call of the session: its hooks around the command, run in the project. Claude Code sends
        PostToolUseFailure, not PostToolUse, after a command that exits non-zero."""
        self.calls += 1
        tool = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_use_id": f"b{self.calls}"}
        self.run("PreToolUse", **tool)
        done = subprocess.run(  # bash, as Claude Code runs its commands
            command,
            shell=True,
            executable=shutil.which("bash"),
            cwd=self.root,
            env=self.env,
            check=False,
            capture_output=True,
        )
        return self.run("PostToolUse" if done.returncode == 0 else "PostToolUseFailure", **tool)

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.root), *args], env=self.env, check=True, capture_output=True)
        return done.stdout.decode()


def repository(tmp_path: Path) -> Session:
    """A session in a real git repository with one rule for a/** and its code, all committed."""
    s = Session(tmp_path)
    (s.root / ".git").rmdir()
    s.git("init", "-q")
    write(s.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    write(s.root / "a" / "x.py", "one\n")
    write(s.root / ".gitignore", ".tmp/\ndocs/plans/\n")
    s.git("add", "-A")
    s.git("commit", "-q", "-m", "start")
    return s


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


def test_the_reminder_says_when_the_rule_is_over_the_limit(tmp_path: Path) -> None:
    # 23.12: the reminder made agents add a paragraph to a rule after every change, and nothing made them take one
    # out: in one project 13 rules of 24 were over the limit of the audit, the longest at 114 KB.
    s = Session(tmp_path)
    rule = write(s.root / ".claude" / "rules" / "telegram.md", RULE + "history\n" * 300)
    s.edit(write(s.root / "agent" / "lib" / "telegram.ts"))
    reason = " ".join(s.stop()["reason"].split())
    lines = len(rule.read_text(encoding="utf-8").splitlines())
    assert f".claude/rules/telegram.md ({lines} lines, 3 KB, over the limit)" in reason
    assert "first take the history out of the part you touch" in reason and "no longer than it was" in reason
    dense = Session(tmp_path / "dense")  # few lines, many bytes
    write(dense.root / ".claude" / "rules" / "telegram.md", RULE + "h" * 17000)
    dense.edit(write(dense.root / "agent" / "lib" / "telegram.ts"))
    assert "17 KB, over the limit)" in dense.stop()["reason"]
    other = Session(tmp_path / "other")
    write(other.root / ".claude" / "rules" / "telegram.md", RULE)
    other.edit(write(other.root / "agent" / "lib" / "telegram.ts"))
    assert "limit" not in other.stop()["reason"]  # a short rule: nothing to say about its size


def test_the_limit_is_the_one_of_the_check() -> None:
    for name in ("docs_hooks.py", "docs_check.py"):  # the copies of the Codex plugin are the same files
        text = (SCRIPT.parent / name).read_text(encoding="utf-8")
        assert "\nRULE_MAX = 16 * 1024\n" in text and "\nLINES_MAX = 200\n" in text, name


def test_the_reminder_lets_the_agent_say_a_change_was_another_sessions(tmp_path: Path) -> None:
    # 17.12: Codex saw two sessions in one tree keep rewriting the documents of each other's changes. In Claude Code
    # a change of another session counts only when it lands during a command of this one: 10 of 6,773 commands.
    s = Session(tmp_path)
    write(s.root / ".claude" / "rules" / "telegram.md", RULE)
    s.edit(write(s.root / "agent" / "lib" / "telegram.ts"))
    reason = " ".join(s.stop()["reason"].split())
    assert "If a file named here was changed by another session working in the same tree, not by you" in reason
    assert "say so in one line and leave its rule as it is" in reason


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
            edits = "Edit|Write|MultiEdit|Bash"
        events = {"PreToolUse": edits, "PostToolUse": edits, "Stop": None}
        if plugin != codex:  # a command that exits non-zero ends in PostToolUseFailure, not PostToolUse
            events["PostToolUseFailure"] = "Bash"
        for event, matcher in events.items():
            groups = [g for g in hooks[event] if command in [hook["command"] for hook in g["hooks"]]]
            assert len(groups) == 1, (plugin, event)
            assert groups[0].get("matcher") == matcher, (plugin, event)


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


def test_a_folder_an_escaped_bracket_and_a_pattern_given_twice(tmp_path: Path) -> None:
    # Claude Code 2.1.357, its log of loaded rules, 23.12: a folder covers all that is in it.
    for folder in ("src/ui", "src/ui/", "ui", "/src", "src/*"):
        assert matches(tmp_path, f'paths: "{folder}"', "src/ui/x/a.ts", "lib/b.ts") == [True, False], folder
    assert matches(tmp_path, r"paths: 'app/\[id\]/*.tsx'", "app/[id]/p.tsx", "app/i/p.tsx") == [True, False]
    twice = "a/" + "{,b}" * 9 + "x.py"  # 512 globs: the second time is over the budget of 1000, the first stays
    assert matches(tmp_path, f"paths:\n  - '{twice}'\n  - '{twice}'", "a/x.py") == [True]


def test_paths_in_every_yaml_form_and_no_other_key(tmp_path: Path) -> None:
    assert matches(tmp_path, "paths:\n- src/**", "src/a.py") == [True]  # a list without indent
    assert matches(tmp_path, 'paths:\n  - "src/**" # the sources', "src/a.py") == [True]
    assert matches(tmp_path, "paths: [src/**, lib/*.py]", "src/a.py", "lib/b.py") == [True, True]
    for first in ("[src/a.py\n  , lib/b.py]", '["src/[ab].py",\n  lib/b.py]'):  # of several lines the first is read
        assert matches(tmp_path, f"paths: {first}", "src/a.py") == [True], first
    assert matches(tmp_path, "paths: [src/**] # see [x]", "src/a.py", "]") == [True, False]
    assert matches(tmp_path, 'paths: ["src/[ab]#x.py", lib/**]', "src/a#x.py", "lib/b.py") == [True, True]
    for nested in ("'src/{a,{b,c},d}.py'", "[lib/**, 'src/{a,{b,c},d}.py']", "src/{a,{b,c},d}.py, lib/**"):
        assert matches(tmp_path, f"paths: {nested}", "src/a.py", "src/c.py", "src/d.py") == [True] * 3, nested
    # A comma inside quotes parts the paths too, and `\\` in double quotes is one backslash: Claude Code 2.1.357, 23.12.
    assert matches(tmp_path, 'paths: ["{src,x}/*.py, lib/**", app]', "src/a.py", "lib/b.py", "app/c") == [True] * 3
    assert matches(tmp_path, "paths:\n  - 'src/**, lib/**'", "src/a.py", "lib/b.py") == [True, True]
    assert matches(tmp_path, r'paths: "app/\\[id\\]/*.tsx"', "app/[id]/p.tsx") == [True]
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


# --- changes seen through git: the shell, commits, ignored files, the home folder ----------------------------------


def test_code_changed_through_the_shell_asks_about_its_rule(tmp_path: Path) -> None:
    s = repository(tmp_path)
    s.bash("sed -i 's/one/two/' a/x.py")
    out = s.stop()
    assert out["decision"] == "block"
    assert ".claude/rules/a.md" in out["reason"] and "a/x.py" in out["reason"]
    s.bash("printf 'new\\n' > a/y.py")
    assert s.stop() == {}  # once per rule per session, as before
    t = repository(tmp_path / "python")
    t.bash("python3 -c \"import pathlib; pathlib.Path('a/x.py').write_text('two\\\\n')\"")
    assert ".claude/rules/a.md" in t.stop()["reason"]


def test_a_rule_changed_through_the_shell_counts_as_touched(tmp_path: Path) -> None:
    s = repository(tmp_path)
    s.edit(s.root / "a" / "x.py", "two\n")
    s.bash(
        "python3 -c \"import pathlib; p = pathlib.Path('.claude/rules/a.md'); p.write_text(p.read_text() + 'More.\\n')\""
    )
    assert s.stop() == {}


def test_files_that_git_ignores_ask_nothing(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / ".claude" / "rules" / "py.md", '---\npaths: "**/*.py"\n---\n# Python\n')
    s.git("add", "-A")
    s.git("commit", "-q", "-m", "rule")
    s.edit(write(s.root / ".tmp" / "check" / "probe.py"))
    s.bash("mkdir -p .tmp/b && printf 'x\\n' > .tmp/b/run.py")
    assert s.stop() == {}
    s.edit(write(s.root / "lib" / "real.py"))  # a file git does not ignore still asks
    assert ".claude/rules/py.md" in s.stop()["reason"]


def test_a_command_that_moves_the_shell_is_compared_in_the_tree_it_started_in(tmp_path: Path) -> None:
    s = repository(tmp_path)
    other = tmp_path / "elsewhere"
    other.mkdir()
    tool = {"tool_name": "Bash", "tool_input": {"command": "sed -i 's/one/two/' a/x.py && cd ../elsewhere"}}
    s.run("PreToolUse", tool_use_id="m1", **tool)
    write(s.root / "a" / "x.py", "two\n")
    s.run("PostToolUse", tool_use_id="m1", cwd=str(other), **tool)  # the shell stays where the command left it
    assert str(s.root / ".claude" / "rules" / "a.md") in s.run("Stop", cwd=str(other))["reason"]


def test_stop_asks_about_every_repository_the_session_changed(tmp_path: Path) -> None:
    s = repository(tmp_path / "one")
    second = repository(tmp_path / "two")
    s.edit(s.root / "a" / "x.py", "two\n")
    s.root = second.root  # the session moves on to the second repository
    s.bash("sed -i 's/one/two/' a/x.py")
    reason = s.stop()["reason"]
    assert str(tmp_path / "one" / "proj" / ".claude" / "rules" / "a.md") in reason  # another repository: in full
    assert "- .claude/rules/a.md: you changed a/x.py" in reason  # the current one: relative, as before
    home = tmp_path / "home"  # a session in the home folder, which is no repository, edits a project under it
    project = repository(home)
    project.env["HOME"] = str(home)
    write(home / ".claude" / "rules" / "python.md", '---\npaths: "**/*.py"\n---\n# Python\n')
    project.edit(project.root / "a" / "x.py", "three\n")
    project.root = home
    reason = project.stop()["reason"]
    assert str(home / "proj" / ".claude" / "rules" / "a.md") in reason and "python.md" not in reason


def test_a_change_by_another_process_between_the_commands_is_not_the_sessions(tmp_path: Path) -> None:
    s = repository(tmp_path)
    s.bash("true")
    write(s.root / "a" / "x.py", "changed by another session\n")
    s.bash("true")
    assert s.stop() == {}


def test_a_file_dirty_before_the_command_and_left_alone_is_not_the_sessions(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / "a" / "x.py", "dirty before the session\n")
    s.bash("printf 'note\\n' > notes.txt")
    assert s.stop() == {}
    s.bash("printf 'more\\n' >> a/x.py")  # the same dirty file, now changed by the command
    assert ".claude/rules/a.md" in s.stop()["reason"]


def foreign(s: Session, rel: str, text: str) -> Path:
    """A clone of the session's repository with one commit made by someone else before the command: what a pull
    brings in."""
    clone = s.root.parent / "clone"
    subprocess.run(["git", "clone", "-q", str(s.root), str(clone)], env=s.env, check=True, capture_output=True)
    write(clone / rel, text)
    old = {**s.env, "GIT_COMMITTER_DATE": "2020-01-01T00:00:00"}
    subprocess.run(["git", "-C", str(clone), "add", "-A"], env=old, check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "-m", "theirs"], env=old, check=True)
    return clone


def head(s: Session) -> str:
    return s.git("rev-parse", "HEAD").strip()


def test_what_a_command_leaves_changed_counts_and_what_git_brings_does_not(tmp_path: Path) -> None:
    s = repository(tmp_path)
    s.bash("sed -i 's/one/two/' a/x.py")
    s.bash("git commit -q -am edit")  # the commit of an edit counted before adds nothing and takes nothing away
    assert ".claude/rules/a.md" in s.stop()["reason"]
    u = repository(tmp_path / "same")
    u.bash("sed -i 's/one/two/' a/x.py && git commit -q -am edit")
    assert u.stop() == {}  # a limit: an edit the same command commits is not seen
    t = repository(tmp_path / "second")
    clone = foreign(t, "a/x.py", "their change\n")
    before = head(t)
    t.bash(f"git pull -q {clone} HEAD")
    assert head(t) != before  # the pull did run
    subprocess.run(["git", "-C", str(clone), "checkout", "-q", "-b", "ahead"], env=t.env, check=True)
    write(clone / "a" / "z.py", "theirs too\n")
    old = {**t.env, "GIT_COMMITTER_DATE": "2020-01-02T00:00:00"}
    subprocess.run(["git", "-C", str(clone), "add", "-A"], env=old, check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "-m", "ahead"], env=old, check=True)
    t.git("fetch", "-q", str(clone), "ahead:ahead")
    before = head(t)
    t.bash("git checkout -q ahead")  # a branch with new commits of someone else
    assert head(t) != before
    t.git("checkout", "-q", "-b", "mine", before)
    write(t.root / "notes.txt", "mine\n")
    t.git("add", "-A")
    t.git("commit", "-q", "-m", "mine")
    before = head(t)
    t.bash("git rebase -q ahead")  # replays the session's commit on top of someone else's, with a new time
    assert head(t) != before
    assert t.stop() == {}
    assert not list(t.cache.rglob("*.tree"))  # the tree before each command is gone after it


def test_a_rule_or_a_plan_git_brings_is_not_the_sessions_and_an_edit_beside_a_pull_is(tmp_path: Path) -> None:
    s = repository(tmp_path)  # docs/plans is ignored here, the rule is in git
    write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    clone = foreign(s, ".claude/rules/a.md", "---\npaths: a/**\n---\n# A, changed elsewhere\n")
    out = s.bash(f"git pull -q {clone} HEAD && sed -i 's/one/two/' a/x.py && sed -i 's/active/done/' docs/plans/p.md")
    assert "docs/plans/p.md" in out["hookSpecificOutput"]["additionalContext"]  # closed by the session itself
    assert ".claude/rules/a.md" in s.stop()["reason"]  # the pulled rule is not the session's update of it


def test_a_commit_of_another_sessions_edits_is_not_the_sessions(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / "a" / "x.py", "another session's edit\n")
    before = head(s)
    s.bash("printf 'notes\\n' > notes.txt && git add -A && git commit -q -m both")
    assert head(s) != before  # the commit did run
    assert s.stop() == {}


def test_a_command_that_starts_with_cd_is_compared_in_that_repository(tmp_path: Path) -> None:
    for n, start in enumerate(("cd {root}", "cd -- {root}", 'cd "$THERE"', "pushd {root} >/dev/null")):
        s = repository(tmp_path / f"here{n}")
        there = repository(tmp_path / f"there{n}")
        s.env["THERE"] = str(there.root)
        s.bash(start.format(root=there.root) + " && sed -i 's/one/two/' a/x.py")
        assert str(there.root / ".claude" / "rules" / "a.md") in s.stop().get("reason", ""), start


def test_rules_and_plans_in_folders_linked_out_of_the_repository_count_by_their_content(tmp_path: Path) -> None:
    s = repository(tmp_path)
    outside = tmp_path / "rules-elsewhere"
    outside.mkdir()
    (s.root / ".claude" / "rules" / "a.md").rename(outside / "a.md")
    (s.root / ".claude" / "rules").rmdir()
    (s.root / ".claude" / "rules").symlink_to(outside, target_is_directory=True)  # git keeps no file behind a link
    write(s.root / ".gitignore", ".tmp/\n.claude/rules\n")
    write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    s.git("add", "-A")
    s.git("commit", "-q", "-m", "rules linked")
    out = s.bash(
        "sed -i 's/one/two/' a/x.py && printf 'More.\\n' >> .claude/rules/a.md"
        " && sed -i 's/active/done/' docs/plans/p.md"
    )
    assert "docs/plans/p.md" in out["hookSpecificOutput"]["additionalContext"]
    assert s.stop() == {}  # the rule was changed by the same command


def test_a_command_that_fails_keeps_its_changes_and_a_failed_edit_changes_nothing(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    out = s.bash("sed -i 's/one/two/' a/x.py && sed -i 's/active/done/' docs/plans/p.md && false")
    assert out["hookSpecificOutput"]["hookEventName"] == "PostToolUseFailure"  # the answer names its own event
    assert ".claude/rules/a.md" in s.stop()["reason"]
    assert not list(s.cache.rglob("*.tree"))
    t = repository(tmp_path / "edit")
    edit = {"tool_name": "Edit", "tool_input": {"file_path": str(t.root / "a" / "x.py")}}
    assert t.run("PostToolUseFailure", **edit) == {}
    assert t.stop() == {}  # an edit that failed changed nothing


def test_rules_git_ignores_count_when_the_shell_changes_them_and_a_touch_does_not(tmp_path: Path) -> None:
    for kind in ("write", "touch"):
        s = repository(tmp_path / kind)
        write(s.root / ".gitignore", ".tmp/\ndocs/plans/\n.claude/\n")  # Osinara keeps its rules out of git
        s.git("rm", "-r", "-q", "--cached", ".claude")
        s.git("commit", "-q", "-am", "rules out of git")
        change = "printf 'More.\\n' >> .claude/rules/a.md" if kind == "write" else "touch .claude/rules/a.md"
        s.bash(f"sed -i 's/one/two/' a/x.py && {change}")
        assert (s.stop() == {}) == (kind == "write"), kind


def test_a_plan_brought_by_git_or_renamed_was_not_just_closed(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / ".gitignore", ".tmp/\n")  # here the plans are in git
    write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")
    write(s.root / "docs" / "plans" / "old.md", "# Old\n\nStatus: done\n")
    write(s.root / "docs" / "plans" / "act.md", "# Act\n\nStatus: active\n")
    s.git("add", "-A")
    s.git("commit", "-q", "-m", "plans")
    clone = foreign(s, "docs/plans/p.md", "# P\n\nStatus: done\n")  # closed by someone else
    assert s.bash(f"git pull -q {clone} HEAD") == {}
    assert s.bash("git mv docs/plans/old.md docs/plans/renamed.md") == {}
    moved = s.bash("git mv docs/plans/act.md docs/plans/moved.md && sed -i 's/active/done/' docs/plans/moved.md")
    assert "docs/plans/moved.md" in moved["hookSpecificOutput"]["additionalContext"]  # renamed and closed at once
    assert s.bash("mkdir -p docs/plans && printf '# New\\n\\nStatus: done\\n' > docs/plans/new.md") != {}


def test_a_folder_with_an_empty_git_inside_a_repository_is_not_compared_in_the_wrong_tree(tmp_path: Path) -> None:
    outer = repository(tmp_path / "outer")
    inner = outer.root / "fixture"
    (inner / ".git").mkdir(parents=True)
    write(inner / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    outer.root = inner
    outer.bash("mkdir -p a && printf 'x\\n' > a/y.py")
    logged = "".join(p.read_text() for p in outer.cache.rglob("*.jsonl"))
    assert "fixture/fixture" not in logged


def flaky_git(s: Session, folder: Path, fail: str) -> Path:
    """A git first on the session's PATH that fails once on a command line with `fail` while the marker exists."""
    real = shutil.which("git")
    (folder / "bin").mkdir(parents=True)
    marker = folder / "fail-once"
    script = folder / "bin" / "git"
    script.write_text(
        f'#!/bin/sh\ncase "$*" in *"{fail}"*) if [ -e "{marker}" ]; then rm -f "{marker}"; exit 128; fi;; esac\n'
        f'exec "{real}" "$@"\n'
    )
    script.chmod(0o755)
    s.env["PATH"] = f"{folder / 'bin'}{os.pathsep}{s.env['PATH']}"
    return marker


def test_a_failed_check_of_ignored_files_spends_no_reminder_and_odd_paths_do_not_break_it(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / ".claude" / "rules" / "py.md", '---\npaths: "**/*.py"\n---\n# Python\n')
    s.git("add", "-A")
    s.git("commit", "-q", "-m", "rule")
    marker = flaky_git(s, tmp_path, "check-ignore")
    s.edit(write(s.root / ".tmp" / "probe.py"))
    marker.touch()
    assert s.stop() == {}  # git could not say what it ignores: nothing asked, nothing spent
    (s.root / "link").symlink_to(s.root / "lib", target_is_directory=True)
    outside = tmp_path / "outside"
    (s.root / "ext").symlink_to(outside, target_is_directory=True)
    s.edit(write(s.root / "lib" / "real.py"))
    s.edit(s.root / "link" / "real.py", "through the link\n")
    write(outside / "far.py")
    s.edit(s.root / "ext" / "far.py", "through a link out of the repository: git cannot check it\n")
    s.edit(write(s.root / ":!magic.py"))  # read as pathspec magic without ./ in front
    reason = s.stop()["reason"]
    assert "lib/real.py" in reason and ":!magic.py" in reason and ".tmp/probe.py" not in reason


def test_a_rule_edited_through_a_link_counts_as_touched(tmp_path: Path) -> None:
    s = repository(tmp_path)
    (s.root / "rules").symlink_to(s.root / ".claude" / "rules", target_is_directory=True)
    s.edit(s.root / "a" / "x.py", "two\n")
    s.edit(s.root / "rules" / "a.md", "---\npaths: a/**\n---\n# A, now with two\n")
    assert s.stop() == {}


def test_a_git_status_that_fails_once_after_the_command_is_tried_again(tmp_path: Path) -> None:
    s = repository(tmp_path)
    marker = flaky_git(s, tmp_path, "status")
    tool = {"tool_name": "Bash", "tool_input": {"command": "sed"}, "tool_use_id": "f1"}
    s.run("PreToolUse", **tool)
    write(s.root / "a" / "x.py", "two\n")
    marker.touch()
    s.run("PostToolUse", **tool)
    assert ".claude/rules/a.md" in s.stop()["reason"]


def test_the_tree_before_a_command_is_private_and_belongs_to_its_call(tmp_path: Path) -> None:
    s = repository(tmp_path)
    a = {"tool_name": "Bash", "tool_input": {"command": "a"}, "tool_use_id": "A"}
    b = {"tool_name": "Bash", "tool_input": {"command": "b"}, "tool_use_id": "B"}
    (s.cache / "duck-factory" / "docs-hooks").mkdir(parents=True)  # a folder of an older version
    (s.cache / "duck-factory" / "docs-hooks").chmod(0o755)  # whatever the umask of the test
    s.run("PreToolUse", **a)
    assert {oct(p.stat().st_mode & 0o777) for p in s.cache.rglob("*.tree")} == {"0o600"}
    assert oct((s.cache / "duck-factory" / "docs-hooks").stat().st_mode & 0o777) == "0o700"
    write(s.root / "a" / "x.py", "changed by A\n")
    s.run("PreToolUse", **b)  # B starts while A still runs
    s.run("PostToolUse", **a)
    s.run("PostToolUse", **b)
    assert ".claude/rules/a.md" in s.stop()["reason"]


def test_a_plan_closed_through_the_shell_asks_for_its_decisions_once(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / "docs" / "plans" / "p.md", "# P\n\nStatus: active\n")  # docs/plans is ignored here
    s.bash("true")
    out = s.bash("sed -i 's/Status: active/Status: done/' docs/plans/p.md")
    note = out["hookSpecificOutput"]["additionalContext"]
    assert "docs/decisions.md" in note and "docs/plans/p.md" in note
    assert s.bash("printf 'A typo fixed.\\n' >> docs/plans/p.md") == {}


def test_the_users_own_rules_in_the_home_folder_are_not_a_projects(tmp_path: Path) -> None:
    for kind, dotfiles in (("plain", False), ("dotfiles", True)):
        s = Session(tmp_path / kind)
        home = tmp_path / kind / "home"
        (s.root / ".git").rmdir()
        if dotfiles:  # a home kept in git; without it the walk up may stop at a stray .git above the test folder
            (home / ".git").mkdir(parents=True)
        s.root = home  # a session started in the home folder
        s.env["HOME"] = str(home)
        write(home / ".claude" / "rules" / "python.md", '---\npaths: "**/*.py"\n---\n# Python\n')
        s.edit(write(home / "salon" / "build_pdf.py"))
        s.bash("printf 'x\\n' > tool.py")
        assert s.stop() == {}, kind


def test_a_shell_call_without_its_own_snapshot_or_outside_git_says_nothing(tmp_path: Path) -> None:
    s = repository(tmp_path)
    write(s.root / "a" / "x.py", "changed\n")
    tool = {"tool_name": "Bash", "tool_input": {"command": "true"}, "tool_use_id": "lone"}
    assert s.run("PostToolUse", **tool) == {}  # no PreToolUse: nothing to compare with
    assert s.stop() == {}
    plain = Session(tmp_path / "plain")
    write(plain.root / ".claude" / "rules" / "a.md", "---\npaths: a/**\n---\n# A\n")
    assert plain.bash("mkdir -p a && printf 'x\\n' > a/x.py") == {}
    assert plain.stop() == {}  # a fake .git: no git to ask, the shell stays unseen as before
