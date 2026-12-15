"""Tests of the instructions_sync hook: run it the way Claude Code and Codex do, with JSON on stdin.

HOME is replaced to check the personal pair ~/.claude/CLAUDE.md and ~/.codex/AGENTS.md. Temporary folders are removed
after each test.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "plugins" / "duck-factory" / "scripts" / "instructions_sync.py"


class InstructionsSync(unittest.TestCase):
    hook = HOOK

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.project = self.home / "proj"
        self.project.mkdir(parents=True)

    def run_hook(self, data: dict | str, hook: Path | None = None, env: dict[str, str] | None = None) -> str:
        payload = data if isinstance(data, str) else json.dumps(data)
        done = subprocess.run(
            [sys.executable, "-I", str(hook or self.hook)],
            input=payload,
            capture_output=True,
            text=True,
            env={**{k: v for k, v in os.environ.items() if k != "CODEX_HOME"}, "HOME": str(self.home), **(env or {})},
            cwd=str(self.project),
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr, "")
        if not done.stdout.strip():
            return ""
        out = json.loads(done.stdout)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        return out["hookSpecificOutput"]["additionalContext"]

    def claude_edit(self, path: Path, tool: str = "Edit", env: dict[str, str] | None = None) -> str:
        return self.run_hook(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": tool,
                "cwd": str(self.project),
                "tool_input": {"file_path": str(path)},
            },
            env=env,
        )

    def patch(self, body: str) -> str:
        return self.run_hook(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "apply_patch",
                "cwd": str(self.project),
                "tool_input": {"command": f"*** Begin Patch\n{body}*** End Patch\n"},
            }
        )

    def codex_patch(self, *rel: str) -> str:
        body = "".join(f"*** Update File: {r}\n@@\n-a\n+b\n" for r in rel)
        return self.run_hook(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "apply_patch",
                "cwd": str(self.project),
                "tool_input": {"command": f"*** Begin Patch\n{body}*** End Patch\n"},
            }
        )

    def write(self, path: Path, text: str = "# rules\n") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    # --- the pair ---------------------------------------------------------------------------------------------

    def test_an_edit_of_claude_md_names_agents_md_beside_it(self) -> None:
        claude = self.write(self.project / "CLAUDE.md")
        agents = self.write(self.project / "AGENTS.md")
        note = self.claude_edit(claude)
        self.assertIn(str(agents), note)
        self.assertIn("Codex", note)
        note = self.claude_edit(agents, tool="Write")  # and back
        self.assertIn(str(claude), note)

    def test_the_note_says_when_nothing_more_is_needed(self) -> None:
        # 02.12, live Codex run: after carrying a rule into CLAUDE.md the hook asked to carry it back into AGENTS.md
        claude = self.write(self.project / "CLAUDE.md")
        agents = self.write(self.project / "AGENTS.md")
        note = self.codex_patch("AGENTS.md")
        self.assertIn(f"carries over a change you just made to {claude}", note)
        self.assertIn("only points Codex to a .claude/rules file", note)
        self.assertIn("nothing more is needed", note)
        # whether CLAUDE.md includes the paired instructions with @ is the agent's call
        self.assertIn(f"{claude} already includes {agents} with an @ line", note)
        claude_note = self.claude_edit(claude)
        self.assertNotIn("@ line", claude_note)  # Codex has no imports: never a reason to skip
        # a pointer for Codex lives in AGENTS.md only: never a reason to skip carrying a CLAUDE.md change
        self.assertNotIn(".claude/rules", claude_note)
        self.assertIn("which Claude Code reads", claude_note)
        self.assertIn("instructions for Codex", claude_note)

    def test_a_codex_patch_of_agents_md_names_claude_md(self) -> None:
        claude = self.write(self.project / "CLAUDE.md")
        self.write(self.project / "AGENTS.md")
        note = self.codex_patch("AGENTS.md")
        self.assertIn(str(claude), note)
        self.assertIn("Claude Code", note)

    def test_a_nested_pair_is_matched_in_its_own_folder(self) -> None:
        self.write(self.project / "AGENTS.md")
        nested = self.write(self.project / "web" / "CLAUDE.md")
        nested_agents = self.write(self.project / "web" / "AGENTS.md")
        note = self.claude_edit(nested)
        self.assertIn(str(nested_agents), note)
        self.assertNotIn(str(self.project / "AGENTS.md"), note)

    def test_the_personal_pair_in_the_home_folder(self) -> None:
        claude = self.write(self.home / ".claude" / "CLAUDE.md")
        agents = self.write(self.home / ".codex" / "AGENTS.md")
        self.assertIn(str(agents), self.claude_edit(claude))
        self.assertIn(str(claude), self.claude_edit(agents))

    def test_dot_claude_holds_no_pair_of_a_project(self) -> None:
        self.write(self.project / ".claude" / "CLAUDE.md")
        agents = self.write(self.project / ".claude" / "AGENTS.md")
        self.assertEqual(self.claude_edit(self.project / ".claude" / "CLAUDE.md"), "")
        self.assertEqual(self.claude_edit(agents), "")

    def test_agents_md_in_the_home_folder_is_not_paired_with_the_personal_claude_md(
        self,
    ) -> None:
        # 02.12 review: pairing .claude/CLAUDE.md with AGENTS.md of its project made ~/AGENTS.md pair with the
        # personal ~/.claude/CLAUDE.md; .claude/CLAUDE.md is not paired any more
        self.write(self.home / ".claude" / "CLAUDE.md")
        self.assertEqual(self.claude_edit(self.write(self.home / "AGENTS.md")), "")
        self.write(self.project / "AGENTS.md")
        self.assertEqual(self.claude_edit(self.write(self.project / ".claude" / "CLAUDE.md")), "")

    def test_a_personal_claude_md_linked_to_another_name_keeps_the_patch_working(
        self,
    ) -> None:
        real = self.write(self.tmp / "dotfiles" / "claude-global.md")
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "CLAUDE.md").symlink_to(real)
        personal = self.write(self.home / ".codex" / "AGENTS.md")
        note = self.claude_edit(real)
        self.assertIn(str(personal), note)
        self.assertIn("which Claude Code reads", note)
        self.write(self.project / "CLAUDE.md")
        self.write(self.project / "AGENTS.md")
        note = self.codex_patch(str(real), "AGENTS.md")
        self.assertIn(str(self.project / "CLAUDE.md"), note)  # the other file still gets its note

    def test_the_personal_pair_when_dot_claude_is_a_link(self) -> None:
        real = self.write(self.tmp / "dotfiles" / "claude" / "CLAUDE.md")
        (self.home / ".claude").symlink_to(real.parent)
        agents = self.write(self.home / ".codex" / "AGENTS.md")
        self.assertIn(str(agents), self.claude_edit(real))
        self.assertIn(str(agents), self.claude_edit(self.home / ".claude" / "CLAUDE.md"))

    def test_silent_when_both_names_are_one_file(self) -> None:
        agents = self.write(self.project / "AGENTS.md")
        (self.project / "CLAUDE.md").symlink_to("AGENTS.md")
        self.assertEqual(self.claude_edit(self.project / "CLAUDE.md"), "")
        self.assertEqual(self.claude_edit(agents), "")
        self.assertEqual(self.codex_patch("AGENTS.md"), "")
        personal = self.write(self.home / ".claude" / "CLAUDE.md")
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "AGENTS.md").symlink_to(personal)
        self.assertEqual(self.claude_edit(personal), "")

    # --- rules -------------------------------------------------------------------------------------------------

    def test_an_edited_rule_asks_for_a_pointer_in_agents_md(self) -> None:
        agents = self.write(self.project / "AGENTS.md")
        rule = self.write(self.project / ".claude" / "rules" / "memory.md")
        note = self.claude_edit(rule)
        self.assertIn(str(agents), note)
        self.assertIn(".claude/rules/memory.md", note)
        self.assertIn("pointer", note.lower())
        self.assertIn("32 KiB of project instructions by default", note)  # project_doc_max_bytes
        self.assertIn(".claude/rules/memory.md", self.codex_patch(".claude/rules/memory.md"))

    def test_a_rule_in_a_subfolder_of_rules_even_one_named_like_the_pair(self) -> None:
        self.write(self.project / "AGENTS.md")
        rule = self.write(self.project / ".claude" / "rules" / "frontend" / "react.md")
        self.assertIn(".claude/rules/frontend/react.md", self.claude_edit(rule))
        self.write(self.project / ".claude" / "rules" / "frontend" / "AGENTS.md")
        rule = self.write(self.project / ".claude" / "rules" / "frontend" / "CLAUDE.md")
        note = self.claude_edit(rule)
        self.assertIn("pointer", note)  # a rule file, not one half of a pair
        self.assertNotIn("frontend/AGENTS.md", note)

    def test_a_rule_named_like_the_pair_is_never_a_pair(self) -> None:
        (self.project / ".git").mkdir()
        self.write(self.project / ".claude" / "rules" / "fe" / "AGENTS.md")
        rule = self.write(self.project / ".claude" / "rules" / "fe" / "CLAUDE.md")
        self.assertEqual(self.claude_edit(rule), "")  # no AGENTS.md of the project to point from

    def test_a_nested_rules_folder_points_from_the_nearest_agents_md_up_to_the_repository(
        self,
    ) -> None:
        (self.project / ".git").mkdir()
        agents = self.write(self.project / "AGENTS.md")
        rule = self.write(self.project / "service" / "api" / ".claude" / "rules" / "db.md")
        note = self.claude_edit(rule)
        self.assertIn(str(agents), note)
        self.assertIn("service/api/.claude/rules/db.md", note)
        nearer = self.write(self.project / "service" / "AGENTS.md")
        note = self.claude_edit(rule)
        self.assertIn(str(nearer), note)
        self.assertIn("api/.claude/rules/db.md", note)
        self.write(self.home / "AGENTS.md")  # above the repository: never used
        agents.unlink()
        nearer.unlink()
        self.assertEqual(self.claude_edit(rule), "")

    def test_personal_rules_point_from_the_personal_agents_md(self) -> None:
        agents = self.write(self.home / ".codex" / "AGENTS.md")
        rule = self.write(self.home / ".claude" / "rules" / "python.md")
        note = self.claude_edit(rule)
        self.assertIn(str(agents), note)
        self.assertIn("~/.claude/rules/python.md", note)

    def test_personal_rules_through_a_linked_dot_claude(self) -> None:
        # the path is not resolved before it is read as a rule: dotfiles/claude/rules has no .claude in it
        real = self.write(self.tmp / "dotfiles" / "claude" / "rules" / "python.md")
        (self.home / ".claude").symlink_to(real.parent.parent)
        agents = self.write(self.home / ".codex" / "AGENTS.md")
        note = self.claude_edit(self.home / ".claude" / "rules" / "python.md")
        self.assertIn(str(agents), note)
        self.assertIn("~/.claude/rules/python.md", note)

    # --- silence -----------------------------------------------------------------------------------------------

    def test_silent_without_the_other_file(self) -> None:
        self.assertEqual(self.claude_edit(self.write(self.project / "CLAUDE.md")), "")
        self.assertEqual(
            self.claude_edit(self.write(self.project / ".claude" / "rules" / "x.md")),
            "",
        )

    def test_silent_on_other_files_events_and_bad_input(self) -> None:
        self.write(self.project / "CLAUDE.md")
        self.write(self.project / "AGENTS.md")
        self.assertEqual(self.claude_edit(self.write(self.project / "README.md")), "")
        self.assertEqual(self.claude_edit(self.write(self.project / "docs" / "rules" / "x.md")), "")
        pre = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Edit",
            "cwd": str(self.project),
            "tool_input": {"file_path": str(self.project / "CLAUDE.md")},
        }
        self.assertEqual(self.run_hook(pre), "")
        self.assertEqual(self.run_hook("not json"), "")
        self.assertEqual(self.run_hook("[]"), "")

    def test_a_codex_patch_adds_a_file(self) -> None:
        agents = self.write(self.project / "web" / "AGENTS.md")
        self.write(self.project / "web" / "CLAUDE.md")
        self.assertIn(str(agents), self.patch("*** Add File: web/CLAUDE.md\n+x\n"))

    def test_a_codex_patch_moves_a_file_and_only_the_new_place_counts(self) -> None:
        self.write(self.project / "old" / "CLAUDE.md")
        claude = self.write(self.project / "api" / "CLAUDE.md")
        self.write(self.project / "api" / "AGENTS.md")
        note = self.patch("*** Update File: old/AGENTS.md\n*** Move to: api/AGENTS.md\n@@\n-a\n+b\n")
        self.assertIn(str(claude), note)
        self.assertNotIn("old/", note)

    def test_a_codex_patch_deletes_a_file(self) -> None:
        self.write(self.project / "lib" / "CLAUDE.md")
        self.write(self.project / "lib" / "AGENTS.md")
        self.assertEqual(self.patch("*** Delete File: lib/AGENTS.md\n"), "")
        # moved there earlier in the same patch, then deleted: nothing to point to
        self.write(self.project / "AGENTS.md")
        self.write(self.project / ".claude" / "rules" / "src.md")
        body = (
            "*** Update File: .claude/rules/src.md\n*** Move to: .claude/rules/gone.md\n@@\n-a\n+b\n"
            "*** Delete File: .claude/rules/gone.md\n"
        )
        self.assertEqual(self.patch(body), "")

    def test_move_to_follows_only_an_update(self) -> None:
        agents = self.write(self.project / "web" / "AGENTS.md")
        self.write(self.project / "web" / "CLAUDE.md")
        self.assertIn(str(agents), self.patch("*** Add File: web/CLAUDE.md\n+x\n*** Move to: elsewhere/AGENTS.md\n"))
        not_a_patch = {
            "hook_event_name": "PostToolUse",
            "tool_name": "apply_patch",
            "cwd": str(self.project),
            "tool_input": {"command": "*** Update File: AGENTS.md"},
        }
        self.assertEqual(self.run_hook(not_a_patch), "")  # no Begin Patch: not a patch

    def test_codex_home_is_where_the_personal_agents_md_lives(self) -> None:
        claude = self.write(self.home / ".claude" / "CLAUDE.md")
        self.write(self.home / ".codex" / "AGENTS.md")
        profile = self.write(self.tmp / "profile" / "AGENTS.md")
        env = {"CODEX_HOME": str(profile.parent)}
        note = self.claude_edit(claude, env=env)
        self.assertIn(str(profile), note)
        self.assertNotIn(str(self.home / ".codex"), note)
        self.assertIn(str(claude), self.claude_edit(profile, env=env))
        rule = self.write(self.home / ".claude" / "rules" / "python.md")
        self.assertIn(str(profile), self.claude_edit(rule, env=env))

    def test_the_pointer_goes_to_agents_override_md_when_codex_reads_that(self) -> None:
        self.write(self.project / "AGENTS.md")
        override = self.write(self.project / "AGENTS.override.md")
        note = self.claude_edit(self.write(self.project / ".claude" / "rules" / "src.md"))
        self.assertIn(str(override), note)

    def test_a_patch_of_two_files_gives_one_note_each(self) -> None:
        self.write(self.project / "CLAUDE.md")
        self.write(self.project / "AGENTS.md")
        self.write(self.project / ".claude" / "rules" / "a.md")
        # Codex refuses a patch that names one file twice, so each file comes once
        notes = self.codex_patch("AGENTS.md", ".claude/rules/a.md").split("\n\n")
        self.assertEqual(len(notes), 2)
        self.assertEqual(sum(".claude/rules/a.md" in n for n in notes), 1)
        self.assertEqual(sum(str(self.project / "CLAUDE.md") in n for n in notes), 1)


class CodexInstructionsSync(InstructionsSync):
    """Run the common contract on both copies, plus Codex-specific override cases."""

    hook = ROOT / "plugins/duck-factory-codex/scripts/instructions_sync.py"

    def test_override_is_the_project_pair_in_both_directions(self) -> None:
        base = self.write(self.project / "web/AGENTS.md")
        override = self.write(self.project / "web/AGENTS.override.md")
        claude = self.write(self.project / "web/CLAUDE.md")
        self.assertIn(str(override), self.codex_patch("web/CLAUDE.md"))
        self.assertIn(str(claude), self.codex_patch("web/AGENTS.override.md"))
        self.assertEqual(self.codex_patch("web/AGENTS.md"), "")
        self.assertNotIn(str(base), self.codex_patch("web/CLAUDE.md"))
        override.write_text("", encoding="utf-8")
        self.assertIn(str(override), self.codex_patch("web/CLAUDE.md"))

    def test_personal_override_applies_to_pair_and_rule(self) -> None:
        claude = self.write(self.home / ".claude/CLAUDE.md")
        rule = self.write(self.home / ".claude/rules/docs.md")
        base = self.write(self.tmp / "custom profile/AGENTS.md")
        override = self.write(base.with_name("AGENTS.override.md"))
        env = {"CODEX_HOME": str(base.parent)}
        self.assertIn(str(override), self.claude_edit(claude, env=env))
        self.assertIn(str(override), self.claude_edit(rule, env=env))
        self.assertIn(str(claude), self.claude_edit(override, env=env))
        self.assertEqual(self.claude_edit(base, env=env), "")
        override.write_text("  \n")
        self.assertIn(str(base), self.claude_edit(claude, env=env))
        self.assertIn(str(base), self.claude_edit(rule, env=env))
        self.assertEqual(self.claude_edit(override, env=env), "")


def test_both_plugins_run_their_sync_script_on_post_tool_use() -> None:
    codex = ROOT / "plugins" / "duck-factory-codex"
    for plugin, root_var, tools in (
        (ROOT / "plugins" / "duck-factory", "CLAUDE_PLUGIN_ROOT", {"Edit", "Write", "MultiEdit"}),
        (codex, "PLUGIN_ROOT", {"apply_patch", "Edit", "Write"}),
    ):
        hooks = json.loads((plugin / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        (group,) = [g for g in hooks["PostToolUse"] if "instructions_sync" in json.dumps(g)]
        assert set(group["matcher"].split("|")) == tools, plugin
        (hook,) = group["hooks"]
        assert hook["type"] == "command" and hook["timeout"] == 10, plugin
        assert hook["command"] == f'python3 -I "${{{root_var}}}/scripts/instructions_sync.py"', plugin
