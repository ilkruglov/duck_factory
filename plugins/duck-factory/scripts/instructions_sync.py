"""After an edit of one agent's instructions, remind the agent of the other one's.

Claude Code reads `CLAUDE.md`, Codex reads `AGENTS.md`. People keep the two differently, so one cannot be copied into
the other, but a rule added to one should not be lost for the other agent. After an edit (PostToolUse) the hook tells
the agent: carry the meaning into the other file in its own style, or say why it is not needed there. The hook edits
nothing and blocks nothing.

Pairs, by names and paths only - the hook reads no file:
- `CLAUDE.md` and `AGENTS.md` in one folder;
- the personal pair `~/.claude/CLAUDE.md` and `AGENTS.md` of the Codex profile (`$CODEX_HOME`, `~/.codex` by default).
A `CLAUDE.md` in a project's `.claude/` folder is not paired.
Silent when the other file is missing or both names are one file (a link). Whether `CLAUDE.md` includes the edited
`AGENTS.md` with an `@` line is left to the agent, and the note says so: parsing `@` in the hook kept producing new
edge cases in review.

Codex never loads Claude Code rules (`.claude/rules/**/*.md`) by itself: for an edited rule the hook asks for a pointer
in the nearest `AGENTS.override.md` or `AGENTS.md` up to the repository root (for personal `~/.claude/rules/`, in the
Codex profile's `AGENTS.md`). The rule's text is not copied.

Edited files: `file_path` from Claude Code (Edit, Write), the patch text from Codex (`apply_patch`).
Standard library only. On any error it exits 0 and prints nothing.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PATCH_FILE = re.compile(r"^\*\*\* (Add File|Update File|Move to|Delete File): (.+?)\s*$", re.MULTILINE)


def patch_paths(command: str) -> list[str]:
    """Files a Codex apply_patch leaves added or changed: a move counts at its new path, a deleted file not at all."""
    if "*** Begin Patch" not in command:
        return []
    paths: list[str] = []
    last = ""
    for kind, path in PATCH_FILE.findall(command):
        if kind == "Move to":
            if last == "Update File" and paths:  # in the patch grammar a move belongs to the update before it
                paths[-1] = path
        elif kind == "Delete File":
            paths = [p for p in paths if p != path]  # moved or added earlier in the same patch, then deleted
        else:
            paths.append(path)
        last = kind
    return list(dict.fromkeys(paths))


def edited_files(data: dict) -> list[str]:
    tool_input = data.get("tool_input") or {}
    file_path = tool_input.get("file_path")
    if isinstance(file_path, str) and file_path:
        return [file_path]
    command = tool_input.get("command")
    if data.get("tool_name") == "apply_patch" and isinstance(command, str):
        return patch_paths(command)
    return []


def same(a: Path, b: Path) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)


def counterpart(path: Path, home: Path, codex_home: Path) -> Path | None:
    """The other file of the pair: in the same folder, or for the personal pair in the Codex profile folder."""
    personal_claude, personal_agents = home / ".claude" / "CLAUDE.md", codex_home / "AGENTS.md"
    if same(path, personal_claude):
        return personal_agents
    if same(path, personal_agents):
        return personal_claude
    if path.parent.name == ".claude":  # .claude/CLAUDE.md of a project is not paired
        return None
    if path.name == "CLAUDE.md":
        return path.with_name("AGENTS.md")
    if path.name == "AGENTS.md":
        return path.with_name("CLAUDE.md")
    return None


def pair_note(path: Path, home: Path, codex_home: Path) -> str | None:
    other = counterpart(path, home, codex_home)
    if other is None or not path.is_file() or not other.is_file() or same(path, other):
        return None
    # The role comes from the other file: the personal CLAUDE.md may link to a file of another name.
    codex_side = other.name == "CLAUDE.md"
    this, that = ("Codex", "Claude Code") if codex_side else ("Claude Code", "Codex")
    enough = [f"this change itself carries over a change you just made to {other}"]
    if codex_side:  # Claude Code reads an AGENTS.md that CLAUDE.md includes; a pointer to a rule lives here only
        enough = [
            f"{other} already includes {path} with an @ line",
            *enough,
            "it only points Codex to a .claude/rules file",
        ]
    return (
        f"You changed {path}, which {this} reads. {other} holds the instructions for {that}, kept in its own "
        f"style: carry the meaning of this change into it now, or say in your reply why {that} does not need it; "
        f"nothing more is needed if " + ", or if ".join(enough) + "."
    )


def nearest_agents(start: Path) -> Path | None:
    """The nearest file Codex reads from `start` up to the repository root, outside a repository only in `start`:
    `AGENTS.override.md` where there is one, since Codex then reads it in place of `AGENTS.md`."""
    in_repository = any((folder / ".git").exists() for folder in [start, *start.parents])
    for folder in [start, *start.parents]:
        for name in ("AGENTS.override.md", "AGENTS.md"):
            if (folder / name).is_file():
                return folder / name
        if not in_repository or (folder / ".git").exists():
            return None
    return None


def rules_dir(path: Path) -> Path | None:
    """The `.claude/rules` folder the file is in, or None."""
    return next((p for p in path.parents if p.name == "rules" and p.parent.name == ".claude"), None)


def rule_note(path: Path, rules: Path, home: Path, codex_home: Path) -> str | None:
    if path.suffix != ".md":
        return None
    claude_dir = rules.parent
    if same(claude_dir, home / ".claude"):
        agents: Path | None = codex_home / "AGENTS.md"
        shown = "~/.claude/" + path.relative_to(claude_dir).as_posix()
    else:
        agents = nearest_agents(claude_dir.parent)
        shown = os.path.relpath(path, agents.parent) if agents else ""
    if agents is None or not agents.is_file():
        return None
    return (
        f"You changed {shown}, a Claude Code rule that Codex never loads by itself. Check that {agents} has a pointer "
        f"telling Codex when to read {shown} (for example: before working in <the folder it covers>, read {shown}); "
        f"add or fix it now. Do not copy the rule's text: Codex reads 32 KiB of project instructions by default "
        f"(project_doc_max_bytes)."
    )


def main() -> int:
    try:
        data = json.loads(sys.stdin.read())
    except ValueError:
        return 0
    if not isinstance(data, dict) or data.get("hook_event_name") != "PostToolUse":
        return 0
    cwd = Path(data.get("cwd") or os.getcwd())
    home = Path.home()
    codex_home = Path(os.environ.get("CODEX_HOME") or home / ".codex")  # the profile Codex reads its AGENTS.md from
    notes: list[str] = []
    for file_path in dict.fromkeys(edited_files(data)):
        path = Path(os.path.abspath(cwd / file_path))  # links not resolved: the name and folder as edited
        try:  # a failure on one file must not silence the notes on the other files of the patch
            rules = rules_dir(path)  # a CLAUDE.md inside .claude/rules is a rule, not one half of a pair
            note = rule_note(path, rules, home, codex_home) if rules else pair_note(path, home, codex_home)
        except Exception:  # noqa: BLE001, S112 - the hook stays silent: a log on stderr would read as a hook error
            continue
        if note and note not in notes:
            notes.append(note)
    if notes:
        context = "\n\n".join(notes)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - a reminder must never break an edit
        sys.exit(0)
