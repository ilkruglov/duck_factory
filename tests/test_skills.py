"""Checks that keep the two skill sets in step: Claude Code in plugins/duck-factory, Codex in duck-factory-codex."""

from __future__ import annotations

import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / "plugins" / "duck-factory" / "skills"
CODEX = ROOT / "plugins" / "duck-factory-codex" / "skills"


def body(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text[text.index("---", 3) + 3 :]


def test_handoff_is_the_same_skill_in_both_harnesses() -> None:
    claude = body(CLAUDE / "handoff" / "SKILL.md").replace("CLAUDE.md", "AGENTS.md")
    codex = body(CODEX / "handoff" / "SKILL.md")
    first = codex.lstrip("\n").split("\n", 1)[0]
    assert first.startswith("Read this whole file before you act")  # the Codex copy only: see the test below
    assert codex.replace(first + "\n\n", "", 1) == claude


def test_docs_shared_instructions_stay_in_sync() -> None:
    claude, codex = body(CLAUDE / "docs" / "SKILL.md"), body(CODEX / "docs" / "SKILL.md")
    first = codex.lstrip("\n").split("\n", 1)[0]
    start = codex.index("## Project instructions for Codex")
    shared = codex[:start] + codex[codex.index("## Where each kind", start) :]
    shared = shared.replace("**Codex** by default loads", "**Codex** loads", 1)
    shared = shared.replace(
        "every rule.\n  Keep this manual fallback when the Codex rules hook is unavailable.",
        "every rule;\n  without it Codex never sees the rules.",
        1,
    )
    own = claude.index("## The project's `CLAUDE.md`")  # the part of each version on its own entry file
    claude = claude[:own] + claude[claude.index("## Where each kind", own) :]
    assert shared.replace(first + "\n\n", "", 1) == claude

    audit = (CODEX / "docs/audit.md").read_text(encoding="utf-8")
    start = audit.index("For Codex, also check")
    shared_audit = audit[:start] + audit[audit.index("## 1. Run the script", start) :]
    ours = (CLAUDE / "docs/audit.md").read_text(encoding="utf-8")
    start = ours.index("For Claude Code, also check")
    assert shared_audit == ours[:start] + ours[ours.index("## 1. Run the script", start) :]

    def inventory(folder: Path) -> str:
        text = (folder / "docs/setup.md").read_text(encoding="utf-8")
        return text[text.index("## A project with code already") : text.index("Old records stay where they are")]

    assert inventory(CODEX) == inventory(CLAUDE)
    assert "argument-hint" not in (CODEX / "docs" / "SKILL.md").read_text(encoding="utf-8")
    extra = " Create, update or audit project AGENTS.md instructions for Codex."
    codex_description = description(CODEX / "docs" / "SKILL.md")
    assert extra in codex_description and codex_description.replace(extra, "") == description(
        CLAUDE / "docs" / "SKILL.md"
    )


def test_public_project_records_stay_local_unless_the_project_chooses_to_share_them() -> None:
    for skills in (CLAUDE, CODEX):
        docs = words(skills / "docs" / "SKILL.md")
        policy = between(docs, "## Local records", "## Where each kind")
        for path in ("docs/plans/", "docs/decisions.md", "docs/decisions-archive.md"):
            assert f"`/{path}`" in policy, (skills, path)
        assert "never edit `.gitignore` without approval" in docs
        assert "already tracked" in policy and "git ls-files" in policy and "git check-ignore" in policy
        assert "do not link to local records" in policy and "`decisions.md`" in policy
        assert "public architecture" in policy
        setup = words(skills / "docs" / "setup.md")
        assert "Local records" in setup.split("## A project with code already")[0]
        grill = words(skills / "grill" / "SKILL.md")
        assert "ask once" in grill and "public repository" in grill and "Local records" in grill
        review = words(skills / "review" / "SKILL.md")
        assert "git ls-files -- docs/plans/ docs/decisions.md docs/decisions-archive.md" in review
    for name in ("README.md", "README.ru.md"):
        text = words(ROOT / name)
        assert "`/docs/decisions.md`" in text and "`/docs/decisions-archive.md`" in text
        assert "`git ls-files`" in text and "`git check-ignore`" in text


def test_docs_says_where_each_kind_lives_and_when_to_update_it() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "docs" / "SKILL.md")
        kinds = between(text, "## Where each kind of fact lives", "## What each agent reads")
        for where in (
            "`README.md`",
            "`docs/architecture.md`",
            "`docs/behavior/<topic>.md`",
            "`docs/contracts.md`",
            "`docs/glossary.md`",
            "`.claude/rules/<area>.md` with `paths:`",
            "`CLAUDE.md`, `AGENTS.md`",
            "`docs/runbooks/<task>.md`",
            "`docs/decisions.md`; replaced ones in `docs/decisions-archive.md`",
            "issue tracker",
            "`docs/plans/`",
            "the agent's memory",
        ):
            assert where in kinds, (skills, where)
        raw = between((skills / "docs" / "SKILL.md").read_text(encoding="utf-8"), "## Where", "## What")
        assert len([line for line in raw.splitlines() if line.startswith("| ")]) == 1 + 12, skills  # twelve kinds
        reads = between(text, "## What each agent reads", "## When to update")
        assert "a rule from `.claude/rules/` when it touches a file its `paths:` cover" in reads, skills
        assert "`AGENTS.override.md` in place of it" in reads and "32 KiB" in reads, skills
        if skills == CODEX:
            assert "Keep this manual fallback when the Codex rules hook is unavailable." in reads
        else:
            assert "without it Codex never sees the rules" in reads
        assert "carry a change into the other in its own style, do not copy" in reads, skills
        update = between(text, "## When to update", "## Rules for every document")
        for event in ("a plan closed", "a deploy, a version, hardware, a config value", "code removed or moved"):
            assert event in update, (skills, event)
        assert "name the file and the key where it lives" in text, skills  # one fact, one home
        decisions = between(text, "## Decisions", "## Memory")
        assert "hard to reverse, surprising without context, the result of a real trade-off" in decisions, skills
        assert "the user does not decide each one" in decisions, skills
        assert "nothing is deleted" in decisions, skills
        memory = text[text.index("## Memory") :]
        assert "after the user's yes" in memory and "never touch the memory of another agent" in memory, skills
        assert "Open work goes to the project's tasks, not to memory" in memory, skills
        assert "never edit `.gitignore`" in text, skills  # what git tracks is the project's choice
        assert "memory" not in description(skills / "docs" / "SKILL.md"), skills  # 03.12: not loaded on every note
        assert "**Language.** Write in the language the project's documents already use" in text, skills
        assert "the whole `Status:` line and the keys of plans and handoff files stay in English" in text, skills
        assert "naming each by a link or its path in backticks" in text, skills  # what docs_check reads
        assert "the text of plans and handoff files is in the user's language" in text, skills  # as grill says
        assert "read `audit.md` next to this file" in text and "for **setup** read `setup.md`" in text, skills


def test_docs_keeps_what_is_true_now_and_splits_by_the_code() -> None:
    # 23.12, the owner: "a document must hold what is current and important, not a chronology of edits". The skill said
    # one file per area and an update with every change; the limit stood in the audit alone, and a rule had grown to
    # 710 lines, a part of them about code that was gone.
    for skills in (CLAUDE, CODEX):
        text = words(skills / "docs" / "SKILL.md")
        short = between(text, "## Keeping a document short", "## Decisions")
        assert "200 lines or 16 KB" in short, skills
        assert "would somebody who changes this code tomorrow get it wrong without it?" in short, skills
        for goes in (
            "dates",
            "review rounds",
            "who decided",
            "measurements",
            "what it was before",
            "features that are",
        ):
            assert goes in short[short.index("The rest goes") :], (skills, goes)
        assert "Before:" in short and "After:" in short, skills  # a sample says it better than a rule
        # an edit replaces: without this every change added a paragraph after the old one
        assert "Rewrite the statement your change is about" in short and "it ends no longer than it was" in short
        assert short.index("Clean first") < short.index("`.claude/rules/<area>/<topic>.md`"), skills
        assert "Never split by date or by size" in short, skills
        assert "stays whole over the limit" in short, skills  # its parts would load together
        # what Claude Code loads of one rule on a 200K window: two halves load in full, one whole does not
        assert "Only over 40,000 characters" in short and "under the same `paths:`" in short, skills
        assert "splits by the same border" in short, skills  # docs/ too: by the code, not by who reads it
        # 23.12, the review: moved to a rule with `paths:`, the lists are no longer read by `review`, and a ban that has to
        # be known before a shell edit loads after it.
        moves = short[short.index("What `CLAUDE.md` or `AGENTS.md` says about one area") :][:420]
        for kept in ("`Critical paths`", "`Security paths`", "need the user's yes"):
            assert kept in moves and "stay" in moves, (skills, kept)
        assert "asked only about this document" in short, skills  # then the split is a proposal
        assert "a folder git ignores" in short, skills  # the copy must not reach a commit
        assert "matches the `paths:` of the rule that now holds it" in short, skills  # a rule nobody loads is lost
        assert "A prohibition goes only when the code it guards is gone" in short, skills
        assert "`docs/decisions.md` keeps its dates and reasons" in short, skills
        update = between(text, "## When to update", "## Rules for every document")
        assert "what must not be done and why" in update, skills  # the trap, not its story
        audit = words(skills / "docs" / "audit.md")
        report = between(audit, "## 4. Report", "## 5.")
        assert "what goes, what moves where, what you doubt" in report, skills
        assert "Most damaging first" in report and "longest first" not in report, skills
        assert "every prohibition" in audit[audit.index("## 5.") :], skills
        assert "is printed as a `warning:` and does not stop the commit" in audit, skills
        assert "`AGENTS.md` over 32 KiB does" in audit, skills
        assert "shows the output of a check that passed" in audit, skills  # the pre-commit framework hides it
        assert "Keeping a document short" in words(skills / "docs" / "setup.md"), skills
    for name in ("README.md", "README.ru.md"):
        guide = words(ROOT / name)
        assert "`.claude/rules/<area>/<topic>.md`" in guide and "40,000" in guide.replace("40 000", "40,000"), name
        kept = guide[guide.index("`.claude/rules/<area>/<topic>.md`") :][:700]
        assert "`Critical paths`" in kept and "`Security paths`" in kept and "`CLAUDE.md`" in kept, name
        staged = guide[: guide.index("python3 -I tools/docs_check.py --root . --strict --staged")][-400:]
        assert "`warning:`" in staged and "`AGENTS.md`" in staged and "32 KiB" in staged, name


def test_docs_audit_runs_the_script_of_its_plugin_and_setup_asks_about_the_agents_first() -> None:
    for skills in (CLAUDE, CODEX):
        audit = words(skills / "docs" / "audit.md")
        assert '"<plugin root>/scripts/docs_check.py"' in audit, skills
        assert "two folders above this file" in audit, skills
        assert (skills / "docs").parent.parent.joinpath("scripts", "docs_check.py").is_file(), skills
        assert "python3 -I tools/docs_check.py --root . --strict --staged" in audit, skills
        assert 'python3 -I "<plugin root>/scripts/docs_check.py"' in audit, skills
        assert "(`AGENTS.override.md` when there is one)" in audit, skills
        # 02.12: every rule of how to edit a hook broke on another hook manager (husky, the pre-commit framework, a
        # hook in Python); the project knows how it runs its hooks, the skill says only what must hold.
        assert "the way the project already runs its hooks" in audit, skills
        assert "a non-zero exit must stop the commit" in audit and "Show the change before writing it" in audit, skills
        # The check after: a link the script reads, a stop for that reason, a clean commit passing, no test left.
        assert "stage a link to a missing file in `CLAUDE.md`, such as `[test](missing.md)`" in audit, skills
        assert "it must stop with `refers to missing.md`" in audit and "without it a commit must pass" in audit, skills
        assert "Remove the test link" in audit and ".git/hooks" not in audit, skills
        assert "it reads the files on disk, not what is staged" in audit, skills  # limits the user accepted 02.12
        assert "a commit that only deletes a file can pass" in audit, skills
        assert "Change nothing yet" in audit, skills
        assert "documents of `docs/` that `docs/README.md` does not name by a link or a path in backticks" in audit
        assert (
            "one that is none of active, done and dropped" in audit
            and "documents there over 200 lines or 16 KB" in audit
        )
        assert "documents and no `docs/README.md`" in audit and "records" in between(audit, "## 1.", "## 2."), skills
        setup = words(skills / "docs" / "setup.md")
        assert setup.index("which agents work on it") < setup.index("## A project with code already"), skills
        assert "in a new project, the language of its documents" in setup, skills
        assert "write nothing before their yes" in setup, skills
        assert "Check every fact against the code right before writing it down" in setup, skills
    readme = words(ROOT / "README.md")
    for fact in ("not changed for more than 30 days", "`$XDG_CACHE_HOME", "not `NotebookEdit`", "`src/ids.make_id`"):
        assert fact in readme, fact
    assert "nor the age of plans and the memory index" in readme
    # Codex trusts each hook command on its own, and the quick start now installs two plugins: all of each.
    ru = "\u0440\u0430\u0437\u0440\u0435\u0448\u0438 \u0432\u0441\u0435 \u0445\u0443\u043a\u0438 \u043a\u0430\u0436\u0434\u043e\u0433\u043e \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d\u043d\u043e\u0433\u043e \u043f\u043b\u0430\u0433\u0438\u043d\u0430"
    assert "trust every hook of each plugin you installed" in readme and ru in words(ROOT / "README.ru.md")


def test_codex_skills_say_on_their_first_line_to_be_read_whole() -> None:
    # 01.12: Codex read grill with `head -44`, `head -110` or `rg`, never reached where the plan goes and wrote seven
    # plans as .txt of its own form; review it read in pieces with `sed -n`. Only a skill the user picks is inserted
    # whole, so the skill says it on the line a read of the file's start still shows (a read with `rg` may not).
    for skill in ("grill", "review", "handoff", "docs"):
        path = CODEX / skill / "SKILL.md"
        first = body(path).lstrip("\n").split("\n", 1)[0]
        found = re.match(r"Read this whole file before you act - about (\d+) tokens\. ", first)
        assert found, (skill, first)
        size = len(path.read_bytes()) // 4
        assert size <= int(found.group(1)) <= size + 1000, (skill, found.group(1), size)  # kept in step with the file
        assert "if the output is cut, read the rest in parts" in first, skill
        assert "never stop at `head`, `rg` or a few lines" in first, skill
        assert first.startswith(found.group(0) + "Unless the whole file is already in your context, use `cat`"), (
            skill
        )  # a skill the user picked is inserted whole: no second read
        assert "Read this whole file" not in (CLAUDE / skill / "SKILL.md").read_text(encoding="utf-8"), skill
    for skills in (CLAUDE, CODEX):  # what the skill leaves behind is named where Codex always sees it
        for skill, folder in (("grill", "a .md file in docs/plans/"), ("handoff", "a .md file in .tmp/handoff/")):
            description = (skills / skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
            assert folder in description, (skills, skill)
            assert "<" not in description and ">" not in description, (skills, skill)  # the validators refuse them
    for path in [*CLAUDE.glob("*/SKILL.md"), *CODEX.glob("*/SKILL.md")]:
        description = next(
            line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("description:")
        )
        assert ": " not in description.removeprefix("description: "), path  # strict YAML reads it as a new key
    for readme in ("README.md", "README.ru.md"):
        row = next(line for line in (ROOT / readme).read_text(encoding="utf-8").splitlines() if "| `SKILL.md`" in line)
        assert "`$duck-factory:grill`" in row and "Skill" in row, readme


def test_codex_skills_call_claude_only_where_the_user_asked_for_it() -> None:
    asked = "Only when the instructions in your context (`AGENTS.md`) or the user ask for Claude in reviews"
    # Claude's own duck-factory writes nothing then, no session is left in the user's list, what is not allowed is refused
    quiet = '--disallowedTools "Edit,Write,NotebookEdit" --permission-prompts none --no-session-persistence'
    for skill, start, end, command, said in (
        (
            "review",
            "### Claude as a second reviewer",
            "### When sub-agents are not available",
            # without the scope /code-review takes every unpushed commit; single quotes: the shell expands nothing
            (
                "DUCK_FACTORY_READ_ONLY=1 claude -p '/code-review <level> Review the changes since <base> (git diff <base>, "
                "uncommitted ones included) and the new files (git ls-files -o --exclude-standard), nothing older. Do not "
                'change any files.\' --model opus --allowedTools "Bash,Read,Grep,Glob,Skill,Agent" '
                f"{quiet} < /dev/null > .tmp/review/<run>/claude.txt 2>&1"
            ),
            (
                "At the normal and enhanced tiers, in the first round only",
                "`medium` at the normal tier and `high` at the enhanced one",
                "Code is read by Opus: ask for no other model",
                "count it in `Pending checks` while it runs and stop it only after 30",
                "an error, stopped - the review is complete without it: take it out of `Pending checks`, do not retry and name the reason",
            ),
        ),
        (
            "grill",
            "**Claude as the reader.**",
            "Report its findings as it gave them",
            (
                "DUCK_FACTORY_READ_ONLY=1 claude -p --model fable --fallback-model opus --effort high "
                f"--allowedTools \"Bash,Read,Grep,Glob\" {quiet} --output-format json <<'BRIEF'"
            ),
            (
                "<<'BRIEF' <the brief> BRIEF",
                "With `is_error` true there is no answer, whatever `result` says",  # a used up limit is "success" there
                "`earlier_results`",
                "`modelUsage` lists the models that gave it: name them in your report",
                "once more with `--model opus`; when that gives none either, use the sub-agent and say why",
            ),
        ),
    ):
        text = (CODEX / skill / "SKILL.md").read_text(encoding="utf-8")
        part = between(text, start, end)
        assert re.findall(r"^.*\bclaude -p .*$", part, re.MULTILINE) == [command], skill
        flat = " ".join(part.split())
        for words in (asked, *said):
            assert words in flat, (skill, words)
        assert "claude" not in text.replace(part, "").lower(), skill
        if skill == "review":  # the code is read by Opus, the plan by Fable, and by Opus when there is no Fable
            assert "fable" not in part.lower()
            assert "A failed sub-agent or a missing required check is not a clean pass" in " ".join(text.split())
    for path in CODEX.rglob("*"):
        if path.is_file() and path.parent.name not in ("review", "grill"):
            text = path.read_text(encoding="utf-8")
            if path.is_relative_to(CODEX / "docs"):  # it says what each agent reads, Claude Code too
                for name in ("CLAUDE.local.md", "CLAUDE.md", ".claude/", "Claude Code"):
                    text = text.replace(name, "")
            assert "claude" not in text.lower(), path


def test_every_codex_skill_has_ui_metadata_and_handoff_is_manual() -> None:
    for skill in ("grill", "review", "handoff", "docs"):
        assert (CODEX / skill / "SKILL.md").is_file()
        assert "display_name" in (CODEX / skill / "agents" / "openai.yaml").read_text(encoding="utf-8")
    assert "allow_implicit_invocation: false" in (CODEX / "handoff" / "agents" / "openai.yaml").read_text()
    assert "disable-model-invocation: true" in (CLAUDE / "handoff" / "SKILL.md").read_text()


def test_repository_is_english_only_except_the_russian_texts() -> None:
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    russian = ("README.ru.md", "CHANGELOG.ru.md", "BENCH.ru.md")
    for name in files:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert name in russian or not re.search("[\u0400-\u04ff]", text), name


SEPARATOR = "[.,\u00a0\u202f ]"  # 12.4M and 12,4M, 10,000 and 10 000 are the same number


def number(token: str) -> str:
    """12.4 and 12,4 are one number, 10,000, 10 000 and 10000 another: a group of three digits is thousands."""
    head, *rest = re.split(SEPARATOR, token)
    return head + "".join(part if len(part) == 3 else "." + part for part in rest)


def facts(text: str) -> dict[str, object]:
    """What a translation must keep: headings, numbers, tables, the files and URLs it links to, the commands."""
    sizes, rows = [], 0
    for line in [*text.splitlines(), ""]:
        if line.startswith("|"):
            rows += 1
        elif rows:
            sizes.append(rows)
            rows = 0
    targets = [target.split("#")[0].replace(".ru.md", ".md") for target in re.findall(r"\]\(([^)\s]+)\)", text)]
    targets += re.findall(r"https?://[^\s)>\]]+", text)  # a URL outside a link too
    commands = ("claude plugin", "codex plugin", "python3 ", "uv run")
    return {
        "headings": [sum(line.startswith(level) for line in text.splitlines()) for level in ("## ", "### ")],
        "numbers": sorted(number(n) for n in re.findall(rf"\d+(?:{SEPARATOR}\d+)*", text)),
        "tables": sizes,
        "links": sorted(target for target in targets if target),  # an anchor is a heading, in its own language
        "commands": sorted(line.split("  #")[0].rstrip() for line in text.splitlines() if line.startswith(commands)),
    }


def test_the_russian_texts_keep_the_facts_of_the_english_ones() -> None:
    for english in ("README.md", "BENCH.md"):
        russian = english.replace(".md", ".ru.md")
        en, ru = (facts((ROOT / name).read_text(encoding="utf-8")) for name in (english, russian))
        for kind in en:
            assert en[kind] == ru[kind], (english, kind)


def slugs(text: str) -> set[str]:
    """The anchors GitHub gives the headings of a Markdown text."""
    out: set[str] = set()
    for heading in re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", text, flags=re.DOTALL), flags=re.MULTILINE):
        slug = candidate = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        n = 0
        while candidate in out:  # GitHub numbers a repeated heading: name, name-1, name-2
            n += 1
            candidate = f"{slug}-{n}"
        out.add(candidate)
    return out


def test_every_link_to_a_section_finds_its_heading() -> None:
    texts = {
        name: (ROOT / name).read_text(encoding="utf-8")
        for name in ("README.md", "README.ru.md", "BENCH.md", "BENCH.ru.md")
    }
    anchors = {name: slugs(text) for name, text in texts.items()}
    for name, text in texts.items():
        for target, anchor in re.findall(r"\]\(([\w./]*)#([^)\s]+)\)", text):
            target = target.removeprefix("./")
            if target and target not in texts:
                assert not target.endswith(".md") or (ROOT / target).is_file(), (name, target)  # a typo in the name
                continue  # a line in a code file, as file#L12
            assert anchor in anchors[target or name], (name, target, anchor)


def test_the_translation_check_catches_a_lost_number_row_link_or_command() -> None:
    english = "## Run\n\nIt took 12.4M tokens, see [bench](BENCH.md#tiers).\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nclaude plugin list\n"
    russian = "## \u0417\u0430\u043f\u0443\u0441\u043a\n\n\u0423\u0448\u043b\u043e 12,4M \u0442\u043e\u043a\u0435\u043d\u043e\u0432, \u0441\u043c. [\u0437\u0430\u043c\u0435\u0440](BENCH.ru.md#\u0441\u0442\u0443\u043f\u0435\u043d\u0438).\n\n| \u0430 | \u0431 |\n|---|---|\n| 1 | 2 |\n\nclaude plugin list\n"
    assert facts(english) == facts(russian)  # another anchor, the other language's file, a decimal comma
    assert facts(english) != facts(russian.replace("12,4M", "124M"))  # ten times more is another number
    for lost in (
        "12,4M",
        "| 1 | 2 |\n",
        "[\u0437\u0430\u043c\u0435\u0440](BENCH.ru.md#\u0441\u0442\u0443\u043f\u0435\u043d\u0438)",
        "claude plugin list\n",
    ):
        assert facts(english) != facts(russian.replace(lost, "")), lost


# --- the hooks around a compaction ---------------------------------------------------------------

HOOK = ROOT / "plugins" / "duck-factory" / "scripts" / "context_hooks.py"


RECENT = time.time() - 3600  # an hour ago: plans left for days come back by name only


def run_hook(cwd: Path, raw: str | None = None, **fields: object) -> subprocess.CompletedProcess[str]:
    """The hook on an event: by default the start of a session after a compaction, in `cwd`."""
    event = {"cwd": str(cwd), "hook_event_name": "SessionStart", "source": "compact", **fields}
    stdin = json.dumps(event) if raw is None else raw
    return subprocess.run(
        [sys.executable, "-I", str(HOOK)], input=stdin, capture_output=True, text=True, encoding="utf-8", check=False
    )


def plan(
    root: Path, name: str, status: str | None, tail: str = "", text: str | None = None, where: str = "docs"
) -> Path:
    path = root / where / "plans" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    head = f"# {name}\n\n" + (f"Status: {status}\n\n" if status else "") + "Goal: something\n"
    path.write_text(head + tail if text is None else text, encoding="utf-8")
    return path


def git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def codex_context(root: Path, source: str = "compact") -> str:
    hook = ROOT / "plugins/duck-factory-codex/scripts/context_hooks.py"
    event = {"cwd": str(root), "hook_event_name": "SessionStart", "source": source}
    result = subprocess.check_output([sys.executable, "-I", str(hook)], input=json.dumps(event).encode())
    text = result.decode()
    assert max(len(result), len(text.encode("utf-16-le"))) <= 19000
    return text


@pytest.mark.parametrize(
    "heading", ["Continuation", "\u041f\u0440\u043e\u0434\u043e\u043b\u0436\u0435\u043d\u0438\u0435"]
)
def test_codex_long_plan_shows_only_the_continuation_and_outline(tmp_path: Path, heading: str) -> None:
    git_init(tmp_path)
    current = "Decision A\n\nWait for B\nSee checks.md"
    tail = f"## {heading}\n{current}\n\n## History\n" + "old decision\n" * 2500
    tail += "\n~~~md\n## Continuation\nexample\n~~~\n## Verification\n"
    path = plan(tmp_path, "long.md", "active", tail=tail)
    shown = codex_context(tmp_path)
    assert str(path) in shown and current in shown and "old decision" not in shown
    assert "L12" in shown and "History" in shown and "Verification" in shown
    assert "example" not in shown and "Check the original" in shown
    for source in ("resume", "startup"):
        assert current not in codex_context(tmp_path, source)
    assert current not in run_hook(tmp_path).stdout  # Claude keeps the original policy


@pytest.mark.parametrize("second", ["## Continuation", "##\tContinuation ##"])
def test_codex_legacy_and_ambiguous_plans_do_not_guess_a_decision(tmp_path: Path, second: str) -> None:
    git_init(tmp_path)
    filler = "x" * 22000
    plan(tmp_path, "old.md", "active", tail=f"```md\n## Continuation\nwrong\n```\n{filler}\n## Evidence\n")
    plan(tmp_path, "dupe.md", "active", tail=f"## Continuation\nyes!\n## Details\n{filler}\n{second}\nno!\n")
    s = codex_context(tmp_path)
    assert "wrong" not in s and "yes!" not in s and "no!" not in s
    assert "L11" in s and "Evidence" in s and "Multiple" in s
    assert "L6" in s and "L10" in s and "open" in s.lower()


@pytest.mark.parametrize(
    "sample",
    [
        "~~~md\n    ~~~\n## Continuation\nBAD\n~~~",
        "<!--\n## Continuation\nBAD\n-->",
    ],
)
def test_codex_ignores_sample_continuations(tmp_path: Path, sample: str) -> None:
    git_init(tmp_path)
    plan(tmp_path, "example.md", "active", tail="x" * 22000 + f"\n{sample}\n## Continuation\nCURRENT")
    shown = codex_context(tmp_path)
    assert "CURRENT" in shown and "BAD" not in shown and "Multiple" not in shown


@pytest.mark.parametrize("heading", ["##", "Archive\n-------", "Archive\n======="])
def test_codex_continuation_stops_before_archive(tmp_path: Path, heading: str) -> None:
    git_init(tmp_path)
    plan(tmp_path, "huge.md", "active", tail="x" * 22000 + f"\n## Continuation\nCURRENT\n\n{heading}\nOLD")
    shown = codex_context(tmp_path)
    assert "CURRENT" in shown and "OLD" not in shown


def test_codex_checks_the_whole_plan_for_duplicates(tmp_path: Path) -> None:
    git_init(tmp_path)
    path = plan(tmp_path, "huge.md", "active", tail="## Continuation\nCURRENT\n## History\n" + "row\n" * 270000)
    assert "CURRENT" in codex_context(tmp_path)
    with path.open("a", encoding="utf-8") as file:
        file.write("```inline```\n## Continuation\nOLD\n")
    shown = codex_context(tmp_path)
    assert "Multiple" in shown and "OLD" not in shown and "CURRENT" not in shown


def test_codex_inline_code_does_not_hide_a_duplicate(tmp_path: Path) -> None:
    git_init(tmp_path)
    tail = "x" * 22000 + "\n## Continuation\nYES\n```inline```\n## Continuation\nNO"
    plan(tmp_path, "inline.md", "active", tail=tail)
    shown = codex_context(tmp_path)
    assert "Multiple" in shown and "YES" not in shown and "NO" not in shown


@pytest.mark.parametrize("first", ["## Continuation", "Continuation\n------------"])
def test_codex_underlined_continuation_counts_as_a_section(tmp_path: Path, first: str) -> None:
    git_init(tmp_path)
    path = plan(tmp_path, "dupe.md", "active", tail="x" * 22000 + f"\n\n{first}\nYES\n")
    assert "YES" in codex_context(tmp_path)
    with path.open("a", encoding="utf-8") as file:
        file.write("\nContinuation\n------------\nNO\n")
    shown = codex_context(tmp_path)
    assert "Multiple" in shown and "YES" not in shown and "NO" not in shown


def test_codex_indented_comment_example_cannot_hide_a_duplicate(tmp_path: Path) -> None:
    git_init(tmp_path)
    tail = "x" * 22000 + "\n## Continuation\nOLD\n\n    <!--\n\n## Continuation\nNEW\n"
    plan(tmp_path, "inline.md", "active", tail=tail)
    shown = codex_context(tmp_path)
    assert "Multiple" in shown and "OLD" not in shown and "NEW" not in shown


def test_codex_multiline_archive_title_belongs_to_the_outline(tmp_path: Path) -> None:
    git_init(tmp_path)
    tail = "x" * 22000 + "\n## Continuation\nCURRENT\n\nArchive first line\nsecond\n---\nOLD"
    plan(tmp_path, "inline.md", "active", tail=tail)
    shown = codex_context(tmp_path)
    section, _, outline = shown.partition("Outline (selected lines)")
    assert "CURRENT" in section and "Archive" not in section and "OLD" not in shown
    assert "L10 Archive first line second" in outline


@pytest.mark.parametrize("start,end", [("- ~~~md", "  ~~~"), ("1. ```md", "   ```")])
def test_codex_list_fence_keeps_wait_and_duplicate(tmp_path: Path, start: str, end: str) -> None:
    git_init(tmp_path)
    sample = f"{start}\n  ## Sample\n{end}"
    path = plan(
        tmp_path, "list.md", "active", tail=f"## Continuation\n- CURRENT\n{sample}\n- WAIT\nSource: " + "x" * 22000
    )
    assert "- WAIT" in codex_context(tmp_path)
    with path.open("a", encoding="utf-8") as f:
        f.write("\n## Continuation\n- NEW")
    assert "Multiple" in codex_context(tmp_path)


def test_codex_rule_and_pre_do_not_change_heading_identity(tmp_path: Path) -> None:
    git_init(tmp_path)
    path = plan(
        tmp_path, "hidden.md", "active", tail="<pre>\n## Continuation\nEXAMPLE\n</pre>\n\n## History\n" + "x" * 22000
    )
    assert "EXAMPLE" not in codex_context(tmp_path)
    with path.open("a", encoding="utf-8") as f:
        f.write("\n## Continuation\nOLD\nSource: a\n\n---\nContinuation\n---\nNEW")
    out = codex_context(tmp_path)
    assert "Multiple" in out and "OLD" not in out and "NEW" not in out


@pytest.mark.parametrize(
    "key",
    [
        "Not touching",
        "\u0420\u0435\u0448\u0435\u043d\u0438\u044f",
        "\u0426\u0435\u043b\u044c",
        "\u041a\u0440\u0438\u0442\u0435\u0440\u0438\u0438 \u043f\u0440\u0438\u0451\u043c\u043a\u0438",
    ],
)
def test_codex_prior_template_keys_end_the_section(tmp_path: Path, key: str) -> None:
    git_init(tmp_path)
    plan(tmp_path, "old.md", "active", tail=f"## Continuation\nKEEP\n{key}: " + "x" * 22000)
    shown = codex_context(tmp_path)
    assert "KEEP" in shown and f"L8 {key}" in shown


def test_codex_preview_deadline_and_space_preserve_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location("codex_context_hook", CODEX.parent / "scripts/context_hooks.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    a = plan(tmp_path, "old.md", "active", tail="x" * 21000)
    b = plan(tmp_path, "next.md", "active", tail="## Continuation\nWAIT\n## History\n" + "x" * 21000)
    paths = [(a, 2.0), (b, 1.0)]
    single = m.in_full(paths[::-1], "")
    reserve = 9500 - len(single.split(f"--- {a}")[0]) - len(f"--- {a} ---\n{m.TOO_LONG}\n\n")
    assert "WAIT" in m.in_full(paths, "t" * reserve)
    tiny = plan(tmp_path, "tiny.md", "active", tail="KEEP")
    ticks = iter([0, 60])
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks, 60))
    out = m.in_full([(tiny, 3.0), *paths], "REVIEW")
    assert "KEEP" in out and "REVIEW" in out and str(b) in out and "WAIT" not in out


def test_codex_pre_keeps_the_whole_instruction(tmp_path: Path) -> None:
    git_init(tmp_path)
    block = "<pre>\nWAIT\n## Example\n</pre>"
    plan(tmp_path, "pre.md", "active", tail=f"## Continuation\n{block}\n## History\n" + "x" * 22000)
    assert block in codex_context(tmp_path)


@pytest.mark.parametrize("sample", ["- ~~~\n  code\n", "- ~~~\n  code\n\t~~~", "<pre>\n<!--\n</pre>"])
def test_codex_example_end_cannot_hide_a_duplicate(tmp_path: Path, sample: str) -> None:
    git_init(tmp_path)
    tail = f"## Continuation\nOLD\nSource: x\n\n{sample}\n\n## Continuation\nNEW\nScope: " + "x" * 22000
    plan(tmp_path, "two.md", "active", tail=tail)
    shown = codex_context(tmp_path)
    assert "Multiple" in shown and "OLD" not in shown and "NEW" not in shown


def test_codex_deadline_during_short_scan_keeps_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location("codex_context_hook", CODEX.parent / "scripts/context_hooks.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    p = plan(tmp_path, "big.md", "active", tail="## Continuation\nWAIT\n## History\n" + "x" * 22000)
    ticks = iter([0, 0, 0, 11])
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks, 11))
    result = m.in_full([(p, 1.0)], "REVIEW")
    assert "REVIEW" in result and str(p) in result and "WAIT" not in result


def test_both_context_notes_preserve_the_age_condition() -> None:
    for filename, recent, older in (
        ("README.md", "recent plan", "names older plans by path"),
        (
            "README.ru.md",
            "\u043d\u0435\u0434\u0430\u0432\u043d\u0438\u0439 \u043f\u043b\u0430\u043d",
            "\u0441\u0442\u0430\u0440\u044b\u0439 \u043d\u0430\u0437\u044b\u0432\u0430\u0435\u0442 \u043f\u043e \u043f\u0443\u0442\u0438",
        ),
    ):
        note = (
            words(ROOT / filename)
            .split("skill-restore](https://github.com/ilkruglov/claude-skill-restore)")[-1]
            .split("PreCompact", 1)[-1]
        )
        assert recent in note.split("docs/plans/")[0] and older in note.split("docs/plans/")[0]


def test_codex_large_plan_preserves_other_context_and_never_slices_a_section(tmp_path: Path) -> None:
    git_init(tmp_path)
    brief = "token-" + "\u044f" * 1300 + "-end"
    plan(tmp_path, "all.md", "active", tail=f"## Continuation\n{brief}\nDecisions:\n" + "archive\n" * 3000)
    plan(tmp_path, "big.md", "active", tail="## Continuation\nNEVER-SLICE" + "a" * 24000)
    short = plan(tmp_path, "tiny.md", "active", tail="preserve this")
    review = tmp_path / ".tmp/review/one/state.md"
    review.parent.mkdir(parents=True)
    review.write_text("Status: active\n")
    text = codex_context(tmp_path)
    assert brief in text and "archive" not in text and "NEVER-SLICE" not in text
    assert short.read_text() in text and str(review) in text and "big.md" in text


def test_hook_prints_only_active_plans(tmp_path: Path) -> None:
    active = plan(tmp_path, "export.md", "active")
    plan(tmp_path, "old.md", "done")
    plan(tmp_path, "gone.md", "dropped")
    plan(tmp_path, "legacy.md", None)
    done = run_hook(tmp_path)
    assert done.returncode == 0
    assert str(active) in done.stdout
    for other in ("old.md", "gone.md", "legacy.md"):
        assert other not in done.stdout
    assert "Goal: something" in done.stdout  # the plan itself, so that nothing depends on a later Read


def test_hook_names_a_plan_too_long_to_print_and_asks_to_read_it(tmp_path: Path) -> None:
    long = plan(tmp_path, "long.md", "active", tail="detail\n" * 3000)
    done = run_hook(tmp_path)
    assert str(long) in done.stdout
    assert "detail" not in done.stdout
    assert "read" in done.stdout.lower()
    assert len(done.stdout) < 10_000  # over that, Claude Code moves a hook's output to a file


def test_hook_finds_plans_from_a_subdirectory_of_the_repository(tmp_path: Path) -> None:
    git_init(tmp_path)
    active = plan(tmp_path, "export.md", "active")
    (tmp_path / "src").mkdir()
    assert str(active) in run_hook(tmp_path / "src").stdout


def test_hook_finds_the_root_plan_past_a_nearer_folder_without_active_plans(tmp_path: Path) -> None:
    git_init(tmp_path)
    active = plan(tmp_path, "export.md", "active")
    plan(tmp_path / "src", "old.md", "done")
    assert str(active) in run_hook(tmp_path / "src").stdout


def test_hook_finds_plans_in_docs_plans_only(tmp_path: Path) -> None:
    # 01.12: plans went to a folder git ignores, so the other participants of a private repository never saw them;
    # the plans written there before were moved to docs/plans/ the same day, and the old folder is not read any more
    git_init(tmp_path)
    shared = plan(tmp_path, "shared.md", "active")
    old = plan(tmp_path, "old.md", "active", where=".tmp")
    plan(tmp_path, "closed.md", "done")
    (tmp_path / "docs" / "plans" / "notes.md").write_text(
        "# Notes\n\nNot a plan of the grill skill.\n", encoding="utf-8"
    )
    (tmp_path / "src").mkdir()
    for out in (
        run_hook(tmp_path / "src").stdout,
        before_compaction(tmp_path / "src"),
        run_hook(tmp_path / "src", source="startup").stdout,
    ):
        assert str(shared) in out, out
        assert str(old) not in out and "closed.md" not in out and "notes.md" not in out
    assert run_hook(tmp_path / "src").stdout.count("Goal: something") == 1  # the plan itself, not its path


def test_hook_reads_the_status_from_the_first_status_line_however_it_is_dressed(tmp_path: Path) -> None:
    closed = plan(tmp_path, "closed.md", "done", tail="A new plan starts with:\n\nStatus: active\n")
    bold = plan(tmp_path, "bold.md", None, text="# bold\n\n**Status:** active\n\nGoal: something\n")
    noted = plan(tmp_path, "noted.md", "active (waiting for the review)")
    shown = run_hook(tmp_path).stdout
    assert str(bold) in shown
    assert str(noted) in shown
    assert str(closed) not in shown


def test_hook_closes_a_plan_only_after_the_user_accepted_the_result(tmp_path: Path) -> None:
    plan(tmp_path, "export.md", "active")
    shown = " ".join(run_hook(tmp_path).stdout.split())
    assert "the user has accepted the result" in shown
    assert "finished" not in shown


def test_in_a_new_session_the_hook_only_names_the_active_plan(tmp_path: Path) -> None:
    active = plan(tmp_path, "export.md", "active")
    plan(tmp_path, "old.md", "done")
    # A resumed session still has its history, so the plan is not printed again: only a compaction loses it.
    for source in ("startup", "resume"):  # not `clear`: the user clears to start from an empty context
        shown = run_hook(tmp_path, source=source).stdout
        assert str(active) in shown
        assert "old.md" not in shown
        assert "Goal: something" not in shown
        assert "today" in shown  # when it was last changed
        # The user may have started a new session to get away from that work.
        assert "only when the user asks to continue that work" in " ".join(shown.split()), source
        assert len(shown) < 700


def test_hook_says_nothing_on_an_event_it_was_not_written_for(tmp_path: Path) -> None:
    plan(tmp_path, "export.md", "active")
    assert run_hook(tmp_path, hook_event_name="Stop").stdout == ""
    assert run_hook(tmp_path, json.dumps({"cwd": str(tmp_path)})).stdout == ""


def test_hook_does_not_look_above_the_repository_root(tmp_path: Path) -> None:
    plan(tmp_path, "export.md", "active")
    repo = tmp_path / "repo"
    git_init(repo)
    (repo / "src").mkdir()
    assert run_hook(repo / "src").stdout == ""


def test_hook_does_not_look_above_a_directory_that_is_not_a_repository(tmp_path: Path) -> None:
    if any((folder / ".git").is_file() or (folder / ".git" / "HEAD").is_file() for folder in tmp_path.parents):
        pytest.skip("the temporary directory is inside a repository on this machine")
    plan(tmp_path, "export.md", "active")
    (tmp_path / ".git").mkdir()  # a stray empty folder is not a repository
    (tmp_path / "other").mkdir()
    assert run_hook(tmp_path / "other").stdout == ""


def test_hook_is_silent_without_active_plans_and_survives_bad_input(tmp_path: Path) -> None:
    plan(tmp_path, "old.md", "done")
    assert run_hook(tmp_path).stdout == ""
    for bad in ("", "not json", "[]", '{"cwd": 5}'):
        done = run_hook(tmp_path, bad)
        assert (done.returncode, done.stdout) == (0, ""), bad


def before_compaction(cwd: Path, instructions: str | None = None) -> str:
    # Claude Code passes the user's own instructions only with a manual /compact
    trigger = "manual" if instructions else "auto"
    return run_hook(cwd, hook_event_name="PreCompact", trigger=trigger, custom_instructions=instructions).stdout


def test_before_a_compaction_the_hook_asks_the_summary_to_keep_the_paths_of_the_work(tmp_path: Path) -> None:
    active = plan(tmp_path, "export.md", "active")
    plan(tmp_path, "old.md", "done")
    asked = before_compaction(tmp_path)
    assert asked.startswith("In the summary, also keep the following, each under its own heading:\n- Active plan: ")
    assert str(active) in asked
    assert "old.md" not in asked
    assert "Goal: something" not in asked  # the plan comes back in full after the compaction, not through the summary
    assert len(asked) < 10_000


def test_before_a_compaction_the_hook_is_silent_without_work_and_yields_to_the_users_own_instructions(
    tmp_path: Path,
) -> None:
    git_init(tmp_path)  # its own root: an active review above the temporary folder is not this project's
    assert before_compaction(tmp_path) == ""  # no plan, handoff file or review: nothing of this plugin's to keep
    plan(tmp_path, "export.md", "active")
    assert "export.md" in before_compaction(tmp_path)
    assert before_compaction(tmp_path, "keep only the test results") == ""


def test_the_hook_leaves_the_skills_and_what_a_summary_loses_to_skill_restore(tmp_path: Path) -> None:
    # 16.12: the list of skills loaded last and the five headings of the summary (exact commands, long materials, ...)
    # moved to the skill-restore plugin, which works without this one. Both printing them would say it all twice.
    git_init(tmp_path)  # its own root: an active review above the temporary folder is not this project's
    folder = tmp_path / "skills" / "notes"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("The rules.", encoding="utf-8")
    text = f"Base directory for this skill: {folder}\n\nThe rules."
    line = {"type": "user", "isMeta": True, "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    session = tmp_path / "session.jsonl"
    session.write_text(json.dumps(line) + "\n", encoding="utf-8")
    active = plan(tmp_path, "now.md", "active")
    shown = run_hook(tmp_path, transcript_path=str(session)).stdout
    assert str(active) in shown and "Skills loaded in this session" not in shown and str(folder) not in shown
    asked = before_compaction(tmp_path)
    assert [line.split(":")[0] for line in asked.splitlines()[1:]] == ["- Active plan"]  # one line under the header
    for script in (HOOK, ROOT / "plugins" / "duck-factory-codex" / "scripts" / "context_hooks.py"):
        code = script.read_text(encoding="utf-8")
        assert "Base directory for this skill" not in code and "installed_plugins" not in code, script


def handoff(root: Path, name: str, status: str | None) -> Path:
    path = root / ".tmp" / "handoff" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    head = f"# {name} - handoff\n\n" + (f"Status: {status}\n\n" if status else "")
    path.write_text(head + "Traps: the render farm drops jobs over 20 minutes\n", encoding="utf-8")
    return path


def test_the_hook_finds_a_handoff_from_a_subfolder_of_the_repository(tmp_path: Path) -> None:
    git_init(tmp_path)
    active = handoff(tmp_path, "ep20.md", "active")
    (tmp_path / "src").mkdir()
    assert str(active) in run_hook(tmp_path / "src", source="startup").stdout
    assert str(active) in run_hook(tmp_path / "src").stdout


def test_at_the_start_of_a_session_the_hook_names_an_active_handoff_with_its_date(tmp_path: Path) -> None:
    active = handoff(tmp_path, "ep20.md", "active")
    handoff(tmp_path, "ep19.md", "done")
    handoff(tmp_path, "legacy.md", None)  # written before handoff files had a Status line
    for source in ("startup", "resume"):  # not `clear`: the user clears to start from an empty context
        shown = run_hook(tmp_path, source=source).stdout
        assert f"{active} (last changed {datetime.date.today().isoformat()}, today)" in shown, source
        assert "ep19.md" not in shown and "legacy.md" not in shown, source
        assert "render farm" not in shown, source  # named, not loaded: the session may be about something else
        flat = " ".join(shown.split())
        assert "only when the user asks to continue that work" in flat, source
        # The user may have started a new session to get away from that work: no question about it, no closing rule.
        assert "ask the user" not in flat and "Status line" not in flat, source
        assert len(shown) < 600


def test_after_a_compaction_the_hook_names_the_active_handoff_and_asks_to_reread_it(tmp_path: Path) -> None:
    active = handoff(tmp_path, "ep20.md", "active")
    plan(tmp_path, "export.md", "active")
    shown = run_hook(tmp_path).stdout
    assert "Goal: something" in shown  # the plan still comes back in full
    assert str(active) in shown and "render farm" not in shown
    assert shown.index("Goal: something") < shown.index(str(active))  # the plan first: it is the source of truth
    flat = " ".join(shown.split())
    assert "read its traps and decisions again" in flat and "handoff file's Status line to done" in flat


def test_after_a_compaction_a_plan_left_for_days_comes_back_by_name(tmp_path: Path) -> None:
    today = datetime.date.today()
    recent = plan(tmp_path, "recent.md", "active", tail="Recent body\n")
    left = plan(tmp_path, "left.md", "active", tail="Left body\n")
    for path, days in ((recent, 3), (left, 4)):  # by the calendar, as the date the agent sees
        # A minute past midnight: three calendar days ago is more than 72 hours ago, and still comes back in full.
        early = datetime.datetime.combine(today - datetime.timedelta(days=days), datetime.time(0, 1)).timestamp()
        os.utime(path, (early, early))
    shown = run_hook(tmp_path).stdout
    assert "Recent body" in shown and "Left body" not in shown
    assert f"{left} (last changed {(today - datetime.timedelta(days=4)).isoformat()}, 4 days ago)" in shown
    assert "works from it" in " ".join(shown.split())
    asked = before_compaction(tmp_path)  # the summary is not promised a plan that will not come back
    line = next(line for line in asked.splitlines() if str(left) in line)
    assert "shown again in full" not in line and str(recent) not in line


def test_a_review_in_progress_is_named_before_and_after_a_compaction(tmp_path: Path) -> None:
    # 05.12: the round of a review, the places already fixed and "Codex is not available" lived only in a context that
    # grew to 890K tokens of a million. The review writes them to a file, and the hook carries its path over.
    folder = tmp_path / ".tmp" / "review"
    files = {
        "going": "Status: active\nRound: 2\n",
        "ended": "Status: done\nRound: 3\n",
        "waits": "# Review\n\nStatus: active\n",
    }
    for name, text in files.items():
        (folder / name).mkdir(parents=True)
        (folder / name / "state.md").write_text(text, encoding="utf-8")
    going, ended, waits = (folder / name / "state.md" for name in files)
    days_ago = time.time() - 5 * 86400  # the user answered after a weekend: a review is going on until it says done
    os.utime(waits, (days_ago, days_ago))
    asked = before_compaction(tmp_path)
    line = next(line for line in asked.splitlines() if "Review in progress" in line)
    assert f"{going}, {waits}" in line and str(ended) not in asked  # by the Status line, the newest first
    assert "the round, the fixed places and what the user decided" in line
    shown = " ".join(run_hook(tmp_path).stdout.split())
    for path in (going, waits):
        assert f"A review was in progress here: read {path} before you go on with it" in shown
    assert str(ended) not in shown
    assert str(going) not in run_hook(tmp_path, source="startup").stdout  # only a compaction loses the round
    assert "Review in progress" not in before_compaction(tmp_path / ".tmp")  # nothing to name: no line
    # the first Status line decides: a review that ended keeps "active" lower down, in what it wrote before
    ended.write_text("Status: done\nRound: 3\n\nStatus: active\n", encoding="utf-8")
    assert str(ended) not in before_compaction(tmp_path)
    late = folder / "late" / "state.md"  # the line has to stand at the top: the sixth line is the text of the file
    late.parent.mkdir()
    late.write_text("1\n2\n3\n4\n5\nStatus: active\n", encoding="utf-8")
    assert str(late) not in before_compaction(tmp_path)
    bom = folder / "bom" / "state.md"  # an editor that writes a byte order mark must not hide the review
    bom.parent.mkdir()
    bom.write_bytes(b"\xef\xbb\xbfStatus: active\n")
    for name in ("x1", "x2"):
        (folder / name).mkdir()
        (folder / name / "state.md").write_text("Status: active\n", encoding="utf-8")
    named = next(line for line in before_compaction(tmp_path).splitlines() if "Review in progress" in line)
    assert named.count("state.md") == 3 and str(waits) not in named  # three at most, the oldest gives way
    alone = tmp_path / "other"  # on its own: among five files the mark could not be told from the limit of three
    held = alone / ".tmp" / "review" / "r1" / "state.md"
    held.parent.mkdir(parents=True)
    held.write_bytes(b"\xef\xbb\xbfStatus: active\n")
    assert str(held) in before_compaction(alone)
    held.write_text("Status: on-hold\nStatus: active\n", encoding="utf-8")
    assert "Review in progress" not in before_compaction(alone)  # the first Status line decides, whatever it says
    for value, going_on in (
        ("active/paused", False),
        ("active, round 2", False),
        ("**active**", False),
        ("active  ", True),
    ):
        held.write_text(f"Status: {value}\nStatus: done\n", encoding="utf-8")
        assert (str(held) in before_compaction(alone)) is going_on, value  # the whole value, not its first word
    held.write_text("**Status:** active\n", encoding="utf-8")
    assert str(held) in before_compaction(alone)
    plan(tmp_path, "now.md", "active")
    assert "shown again in full" not in before_compaction(tmp_path)  # a long plan comes back as a path
    assert "in full or - when it is too long to show - as a path to read" in before_compaction(tmp_path)


def test_the_claude_review_reports_the_outcome_first_and_keeps_the_numbers_of_its_findings() -> None:
    # 16.12: of 44 reports in the session logs 41 began with the tier line, and a report with no numbered bug still
    # took 2,942 characters; a repeat round numbered its findings from 1 again. The owner took three things of the
    # format Codex has since 9fd8460: the outcome first, a short clean review, numbers that stay.
    text = words(CLAUDE / "review" / "SKILL.md")
    assert "first line of the final report" not in text  # the tier line is said before the checks and ends the report
    tier = between(text, "Before starting, say the choice in one line", 'For tier "none"')
    assert "The same line ends the report" in tier
    report = between(text, "## 5. Report", "## Rules")
    for rule in (
        "Start with the outcome in one line",
        "is not clean",
        "only the sections that have something in them",
        "under a heading for each severity - critical, high, medium, low",
        "**Not confirmed**: one line each, with its number, so the user can disagree",
        "The report ends with the tier line of step 1",
        "questions asked in text come after it",
        "these four words in the user's language",
        "as in `**3. Duplicate IDs after a deletion**`",  # in bold: a plain "3." is a list item
        "Give a number in `state.md` first and copy it from there into the report",
        "in bold, so that Markdown does not show the lines as a list and renumber them",
        "Quality notes have no numbers",
        "When an answer can be read two ways, ask again before acting",
        # 17.12, the owner: "a little formatting and beauty in the reports" - and, about Codex, "not gaudy as a circus"
        "The outcome line is in bold",
        "a horizontal rule after an empty line",
        "a clean review has no rule",
        "An empty line also sets off the tier line",
        # 17.12, later: a first round with 19 findings took 9,199 characters, each one twice - "the table is the
        # superfluous part", and "why write who found it? what difference does it make to us?"
        "No table and no labels: a finding reads as a paragraph; who found it stays in `state.md`",
        "A critical, high or medium finding, and one that is a decision, is a short paragraph",
        "A low finding is one line",
        "No emoji and no other decoration",
        "A clean review is three lines",
        "one sequence for the whole review",
        "through every round, a compaction and a resume",
        "never reused or changed",
        "In a second report, after the user's answer, the first line names the closed ones by their numbers",
        # 22.12: the fixes are made before the report, so what was fixed is told, not only counted
        "**Fixed**, the most damaging first, each in a sentence or two",
        "what went wrong for whoever uses it and what you changed",
        "**Left as it is**: the rare ones you did not fix, and what needs no question",
        "stays under its number",
    ):
        assert rule in report, rule
    assert "nothing before it but the tier line" not in report
    state = between(text, "**The state of the review**", "The header, in English")
    assert (
        "all the findings by their numbers, open and closed - title, place, severity, who found it, status and the user's decision"
        in state
    )
    assert "a table comes" not in report and "found by" not in report
    assert "before you name a number" in state
    assert len((CLAUDE / "review" / "SKILL.md").read_text(encoding="utf-8")) < 42_100  # already past Claude Code's cut
    codex = words(CODEX / "review" / "SKILL.md")
    assert "(critical, high, medium or low - these four words, in the user's language)" in codex
    for readme in ("README.md", "README.ru.md"):
        sample = between(
            (ROOT / readme).read_text(encoding="utf-8"),
            "### The report" if readme == "README.md" else "### \u041e\u0442\u0447\u0451\u0442",
            "\n### ",
        )
        block = sample.split("```text\n", 1)[1].split("\n```", 1)[0].strip().splitlines()
        english = readme == "README.md"
        tier = next(
            n
            for n, line in enumerate(block)
            if line.startswith(
                "Review: light - 9"
                if english
                else "\u0420\u0435\u0432\u044c\u044e: \u043b\u0451\u0433\u043a\u0430\u044f"
            )
        )
        finding = next(n for n, line in enumerate(block) if line.startswith("**1. "))
        assert block[finding - 2] == (
            "**Fixed**" if english else "**\u0418\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u043e**"
        ), readme
        still_open = next(n for n, line in enumerate(block) if line.startswith("**2. "))
        assert block[still_open - 2] == (
            "**Medium**" if english else "**\u0421\u0440\u0435\u0434\u043d\u0438\u0435**"
        ), readme
        assert "watcher.py:474" in block[finding], readme  # a paragraph: the place in it, no labels under it
        assert 0 < finding < tier == len(block) - 3 and block[-1].startswith("a. "), (readme, finding, tier)
        assert not block[0].startswith(("Review", "\u0420\u0435\u0432\u044c\u044e:")) and "1" in block[0], (
            readme
        )  # the outcome
        assert block[0].startswith("**") and block[0].endswith("**") and "---" in block, readme  # bold outcome, a rule
        assert block[tier - 1] == "" and block[block.index("---") - 1] == "", readme  # an empty line sets each off
        assert not block[finding + 1].startswith("- "), readme  # no list of labels under the finding
        letter = (
            "each under a letter"
            if english
            else "\u043a\u0430\u0436\u0434\u044b\u0439 \u043f\u043e\u0434 \u0431\u0443\u043a\u0432\u043e\u0439"
        )
        assert letter in " ".join(sample.split("```")[2].split()), readme  # the text under the example
        checks = next(
            line for line in block if line.startswith(("Checks:", "\u041f\u0440\u043e\u0432\u0435\u0440\u043a\u0438:"))
        )
        assert "plan" not in checks and "\u043f\u043b\u0430\u043d" not in checks, (
            readme
        )  # a light review has no plan check
        assert letter in between(words(ROOT / readme.replace("README", "CHANGELOG")), "## 0.6.10 ", "## 0.6.9 "), readme
        security = between(
            (ROOT / readme).read_text(encoding="utf-8"),
            "\n### Security\n"
            if english
            else "\n### \u0411\u0435\u0437\u043e\u043f\u0430\u0441\u043d\u043e\u0441\u0442\u044c\n",
            "\n## ",
        )
        assert (
            "among the findings of the report"
            if english
            else "\u0441\u0440\u0435\u0434\u0438 \u043d\u0430\u0445\u043e\u0434\u043e\u043a \u043e\u0442\u0447\u0451\u0442\u0430"
        ) in " ".join(security.split()), readme


def test_the_readmes_and_the_changelog_send_the_skills_and_the_summary_to_the_companion_plugins() -> None:
    # 16.12: the list of skills and the five headings of the summary left this plugin for skill-restore; the user said
    # the README has to name the companion for Claude Code and the one for Codex.
    for readme in ("README.md", "README.ru.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        hooks = between(text, "\n## Hooks\n" if readme == "README.md" else "\n## \u0425\u0443\u043a\u0438\n", "\n### ")
        english = readme == "README.md"
        rows = [line for line in hooks.splitlines() if line.startswith("| `")]
        assert len(rows) == 3, readme
        for gone in (
            ("five things", "skills loaded last")
            if english
            else ("\u043f\u044f\u0442\u044c \u0432\u0435\u0449\u0435\u0439", "\u0434\u043e \u043f\u044f\u0442\u0438")
        ):
            assert not any(gone in row.lower() for row in rows), (readme, gone)  # each language by its own words
        assert (
            "with none of these, nothing"
            if english
            else "\u043a\u043e\u0433\u0434\u0430 \u043d\u0438\u0447\u0435\u0433\u043e \u044d\u0442\u043e\u0433\u043e \u043d\u0435\u0442 \u2014 \u043d\u0438\u0447\u0435\u0433\u043e"
        ) in rows[0], readme
        # Review of 16.12: only Claude Code adds the two requests up; neither Codex plugin hooks PreCompact.
        flat = " ".join(hooks.split())
        assert (
            "In Codex neither plugin changes the summary"
            if english
            else "\u0412 Codex \u043d\u0438 \u043e\u0434\u0438\u043d \u0438\u0437 \u043f\u043b\u0430\u0433\u0438\u043d\u043e\u0432 \u0441\u0432\u043e\u0434\u043a\u0443 \u043d\u0435 \u043c\u0435\u043d\u044f\u0435\u0442"
        ) in flat, readme
        # The owner's choice of 16.12: say it plainly - without the companion this plugin's own long skills come back cut.
        said = (
            "go on from a cut text"
            if english
            else "\u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0430\u044e\u0442\u0441\u044f \u043f\u043e \u043e\u0431\u0440\u0435\u0437\u0430\u043d\u043d\u043e\u043c\u0443 \u0442\u0435\u043a\u0441\u0442\u0443"
        )
        assert said in " ".join(text.split("\n## ")[1].split()) and said in flat, readme
        bench = (ROOT / readme.replace("README", "BENCH")).read_text(encoding="utf-8")
        assert "`skill-restore`" in between(
            bench, "\n## Hooks\n" if english else "\n## \u0425\u0443\u043a\u0438\n", "\n## "
        ), readme
        for link in (
            "[claude-skill-restore](https://github.com/ilkruglov/claude-skill-restore)",
            "[codex-skill-restore](https://github.com/ilkruglov/codex-skill-restore)",
        ):
            assert link in hooks, (readme, link)  # where the hooks are described
        for command in (
            "claude plugin marketplace add ilkruglov/claude-skill-restore\nclaude plugin install skill-restore@claude-skill-restore\n",
            "codex plugin marketplace add ilkruglov/codex-skill-restore\ncodex plugin add codex-skill-restore@codex-skill-restore\n",
        ):
            assert command in text.split("\n## ")[1], (readme, command)  # in the quick start, next to the install
        log = words(ROOT / readme.replace("README", "CHANGELOG"))
        entry = between(log, "## 0.6.9 ", "## 0.6.8 ")
        assert "`skill-restore`" in entry and "claude-skill-restore" in entry and "codex-skill-restore" in entry, readme
        entry = between(log, "## 0.6.7 ", "## 0.6.6 ")  # what 0.6.7 did stays in its own entry
        assert (
            "The hook lists up to five skills loaded last that still have a file"
            if readme == "README.md"
            else "\u0425\u0443\u043a \u043f\u0435\u0440\u0435\u0447\u0438\u0441\u043b\u044f\u0435\u0442 \u0434\u043e \u043f\u044f\u0442\u0438 \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0445 \u0437\u0430\u0433\u0440\u0443\u0436\u0435\u043d\u043d\u044b\u0445 \u043d\u0430\u0432\u044b\u043a\u043e\u0432, \u0443 \u043a\u043e\u0442\u043e\u0440\u044b\u0445 \u0435\u0441\u0442\u044c \u0444\u0430\u0439\u043b"
        ) in entry, readme
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "Up to 0.6.8 its hook asked for the first and listed the second" in readme


def test_after_a_compaction_plans_and_handoffs_together_stay_under_the_limit(tmp_path: Path) -> None:
    deep = tmp_path / ("a" * 80) / ("b" * 80) / ("c" * 80)  # long paths are part of the output too
    plans = [plan(deep, f"plan{n}-{'x' * 40}.md", "active", tail=str(n) * 2560) for n in range(3)]
    handoffs = [handoff(deep, f"handoff{n}-{'z' * 40}.md", "active") for n in range(3)]
    for n, path in enumerate(plans):
        os.utime(path, (RECENT + n, RECENT + n))
    shown = run_hook(deep).stdout
    assert len(shown) < 10_000  # over that, Claude Code moves a hook's output to a file
    assert all(str(path) in shown for path in plans + handoffs)
    assert "2" * 2560 in shown  # the newest plan still comes back in full


def test_only_the_first_line_under_the_title_is_the_files_status(tmp_path: Path) -> None:
    active = handoff(tmp_path, "ep20.md", "active")
    quoted = handoff(tmp_path, "quoted.md", None)  # an old file quoting the Status line of a plan
    quoted.write_text(
        "# old - handoff\n\nGoal: x\n\nDecisions and why:\n> Status: active was its line\n", encoding="utf-8"
    )
    plan(tmp_path, "fenced.md", None, tail="```markdown\n# a plan\n\nStatus: active\n```\n")
    shown = run_hook(tmp_path, source="startup").stdout
    assert str(active) in shown
    assert "quoted.md" not in shown and "fenced.md" not in shown


def test_the_title_and_headings_under_it_are_not_the_status(tmp_path: Path) -> None:
    bom = plan(tmp_path, "bom.md", None, text="\ufeff# bom\n\nStatus: active\n\nGoal: bom\n")  # an editor on Windows
    plan(tmp_path, "title.md", None, text="# Status: active\n\nStatus: done\n")
    handoff(tmp_path, "nested.md", None).write_text("# Old\n\n## Example\n\n> Status: active\n", encoding="utf-8")
    # Only a plain or bold Status line counts: a quote, a heading or a list item right under the title is not one.
    odd = {
        "quote": "> Status: active was its line",
        "heading": "## Status: active",
        "item": "- Status: active",
        "italic": "*Status:* active",
        "code": "    Status: active",  # indented: a code block
        "longer": "Status: active2",
        "dashed": "Status: active-old",
        "unclosed": "**Status: active",
        "mismatched": "**Status:__ active",
    }
    for name, line in odd.items():
        handoff(tmp_path, f"{name}.md", None).write_text(f"# Old\n\n{line}\n\nStatus: done\n", encoding="utf-8")
    underscored = plan(tmp_path, "underscored.md", None, text="# u\n\n__Status:__ active\n")  # bold too
    shown = run_hook(tmp_path, source="startup").stdout
    assert str(bom) in shown and str(underscored) in shown
    for name in ("title", "nested", *odd):
        assert f"{name}.md" not in shown, name
    # A line cut where the hook stops reading is not read as a whole one: `active2` is not `active`.
    cut = "# " + "x" * 1982 + "\n\nStatus: active2\n"
    assert len(cut.encode("utf-8")[: cut.index("2\n")]) == 2000
    plan(tmp_path, "cut.md", None, text=cut)
    # But a file that ends right where the reading stops is read whole, and any line break counts.
    ends = "# " + "x" * 1982 + "\n\nStatus: active"
    assert len(ends.encode("utf-8")) == 2000
    plan(tmp_path / "whole", "ends.md", None, text=ends)  # apart: only the newest three plans come back
    plan(tmp_path / "whole", "mac.md", None, text="# mac\rStatus: active\r" + "x" * 3000 + "\r")
    assert "cut.md" not in run_hook(tmp_path, source="startup").stdout
    whole = run_hook(tmp_path / "whole", source="startup").stdout
    assert "ends.md" in whole and "mac.md" in whole
    after = run_hook(tmp_path).stdout  # after a compaction the plan itself is read, BOM and all
    assert "# bom\n\nStatus: active\n\nGoal: bom" in after and "\ufeff" not in after


def test_a_plan_gone_before_it_is_printed_is_named_and_the_rest_still_shown(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("context_hooks", HOOK)
    assert spec and spec.loader
    hooks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hooks)
    kept = plan(tmp_path, "kept.md", "active")
    gone = kept.parent / "gone.md"  # found active, then removed before the hook read it in full
    shown = hooks.in_full([(gone, 2.0), (kept, 1.0)], "")
    assert f"{gone} ---\nCould not be read: it may have been moved or removed." in shown  # not "too long, read it"
    assert "Goal: something" in shown


def fits_both_hosts(text: str) -> bool:
    """Claude Code counts UTF-16 units up to 10,000; Codex counts 4 bytes of UTF-8 as a token, up to 5000."""
    return len(text.encode("utf-16-le")) // 2 < 10_000 and len(text.encode("utf-8")) / 4 <= 5000


def test_after_a_compaction_a_plan_in_any_script_stays_under_both_limits(tmp_path: Path) -> None:
    mixed = "a" * 5000 + "\U0001f986" * 2900  # Latin letters count once in UTF-16, emoji twice
    for name, body in (("chinese", "\u754c" * 8000), ("emoji", "\U0001f986" * 6000), ("mixed", mixed)):
        export = plan(tmp_path / name, "export.md", "active", tail=body)
        handoff(tmp_path / name, "\u4ea4\u63a5.md", "active")  # a handoff file with a Chinese name, named after it
        shown = run_hook(tmp_path / name).stdout
        assert str(export) in shown and "\u4ea4\u63a5.md" in shown, name
        assert fits_both_hosts(shown), name


def test_after_a_compaction_the_limit_of_codex_counts_too(tmp_path: Path) -> None:
    # A Chinese plan of 18,900 bytes fits Claude Code's 10,000 UTF-16 units easily; with the names of three handoff
    # files around it, it would not fit Codex's 5000 tokens of 4 bytes.
    text = "\u754c" * 6300
    export = plan(tmp_path, "export.md", "active", tail=text)
    for n in range(3):
        handoff(tmp_path, "\u4ea4" * 60 + f"{n}.md", "active")
    shown = run_hook(tmp_path).stdout
    assert str(export) in shown and text not in shown and fits_both_hosts(shown)
    whole = len(shown.encode("utf-8")) + len(export.read_text(encoding="utf-8").encode("utf-8"))
    assert whole > 20_000  # shown in full, it would have been over Codex's limit


def test_after_a_compaction_the_plan_that_gives_way_is_the_largest_as_measured(tmp_path: Path) -> None:
    # Emoji take 4 bytes of UTF-8 each: the emoji plan is the largest, though it has fewer characters.
    emoji = plan(tmp_path, "emoji.md", "active", tail="\U0001f986" * 4150)
    latin = [plan(tmp_path, f"latin{n}.md", "active", tail=str(n) * 4200) for n in range(2)]
    for n, path in enumerate([*latin, emoji]):
        os.utime(path, (RECENT + n, RECENT + n))  # the emoji plan is the newest
    shown = run_hook(tmp_path).stdout
    assert "0" * 4200 in shown and "1" * 4200 in shown and "\U0001f986" * 100 not in shown
    assert fits_both_hosts(shown) and str(emoji) in shown


def test_after_a_compaction_plans_that_fit_are_shown_in_full(tmp_path: Path) -> None:
    # Chinese takes 3 bytes of UTF-8 a character: a plan just under Codex's limit still comes back whole.
    export = plan(tmp_path / "chinese", "export.md", "active")
    room = 19_000 - len(run_hook(tmp_path / "chinese").stdout.encode("utf-8"))
    body = "\u754c" * ((room - 30) // 3)
    plan(tmp_path / "chinese", "export.md", "active", tail=body)
    shown = run_hook(tmp_path / "chinese").stdout
    assert body in shown and fits_both_hosts(shown) and str(export) in shown
    # A tiny old plan does not push out a big new one when both fit.
    big = plan(tmp_path / "pair", "big.md", "active")
    tiny = plan(tmp_path / "pair", "tiny.md", None, text="Status: active\n")
    os.utime(tiny, (RECENT, RECENT))
    room = 9500 - len(run_hook(tmp_path / "pair").stdout)
    body = "b" * (room - 30)
    plan(tmp_path / "pair", "big.md", "active", tail=body)
    shown = run_hook(tmp_path / "pair").stdout
    assert body in shown and f"{tiny} ---\nStatus: active" in shown and str(big) in shown


def test_a_file_name_that_is_not_utf_8_does_not_silence_the_hook(tmp_path: Path) -> None:
    export = plan(tmp_path, "export.md", "active")
    try:
        (export.parent / os.fsdecode(b"bad-\xff.md")).write_bytes(b"# bad\n\nStatus: active\n")
    except (OSError, UnicodeError):  # Windows decodes file names strictly
        pytest.skip("this file system takes only UTF-8 names")
    assert str(export) in run_hook(tmp_path, source="startup").stdout


def test_the_hook_speaks_utf_8_whatever_the_console_encoding(tmp_path: Path) -> None:
    cwd = tmp_path / "\u043f\u0440\u043e\u0435\u043a\u0442"  # a Cyrillic folder name
    plan(cwd, "export.md", "active", tail="Goal: \u044d\u043a\u0441\u043f\u043e\u0440\u0442\n")
    event = json.dumps({"cwd": str(cwd), "hook_event_name": "SessionStart", "source": "compact"}, ensure_ascii=False)
    # A Windows console: stdin and stdout in cp1252, which has no Cyrillic.
    console = (
        "import io, runpy, sys; "
        "sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding='cp1252', errors='replace'); "
        "sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='cp1252'); "
        f"runpy.run_path({str(HOOK)!r}, run_name='__main__')"
    )
    done = subprocess.run([sys.executable, "-I", "-c", console], input=event.encode(), capture_output=True, check=False)
    assert "Goal: \u044d\u043a\u0441\u043f\u043e\u0440\u0442" in done.stdout.decode("utf-8")


def test_the_date_and_the_age_of_a_handoff_agree(tmp_path: Path) -> None:
    path = handoff(tmp_path, "ep20.md", "active")
    today = datetime.date.today()
    midnight = datetime.datetime.combine(today, datetime.time()).timestamp()
    for changed, day, age in (
        (midnight - 60, today - datetime.timedelta(days=1), "yesterday"),  # late last night is not "today"
        (midnight - 3 * 86400 + 3600, today - datetime.timedelta(days=3), "3 days ago"),
        (time.time() + 2 * 86400, today, "today"),  # a clock ahead of this one is not "-2 days ago"
    ):
        os.utime(path, (changed, changed))
        assert f"(last changed {day.isoformat()}, {age})" in run_hook(tmp_path, source="startup").stdout, age


def test_a_bad_byte_far_down_does_not_hide_an_active_file(tmp_path: Path) -> None:
    active = handoff(tmp_path, "ep20.md", "active")
    active.write_bytes(active.read_bytes() + b"x" * 3000 + b"\xff\n")
    export = plan(tmp_path, "export.md", "active")
    export.write_bytes(export.read_bytes() + b"\xff\n")
    shown = run_hook(tmp_path).stdout
    assert str(active) in shown and "Goal: something" in shown


def test_before_a_compaction_the_summary_keeps_the_path_of_the_active_handoff(tmp_path: Path) -> None:
    active = handoff(tmp_path, "ep20.md", "active")
    handoff(tmp_path, "ep19.md", "done")
    asked = before_compaction(tmp_path)
    assert str(active) in asked and "ep19.md" not in asked


def test_the_hook_names_at_most_three_handoffs_the_newest_first(tmp_path: Path) -> None:
    paths = [handoff(tmp_path, f"work{n}.md", "active") for n in range(5)]
    for n, path in enumerate(paths):
        os.utime(path, (RECENT + n, RECENT + n))
    shown = run_hook(tmp_path, source="startup").stdout
    assert [p.name for p in paths if str(p) in shown] == ["work2.md", "work3.md", "work4.md"]
    assert shown.index("work4.md") < shown.index("work3.md")


def test_handoff_files_carry_a_status_and_grill_reads_the_decisions_of_closed_ones() -> None:
    for skills in (CLAUDE, CODEX):
        text = (skills / "handoff" / "SKILL.md").read_text(encoding="utf-8")
        template = between(text, "```markdown", "```")
        assert "Status: active" in template, skills
        # The session that finishes the work reads the file, not this skill: the closing rule goes into the file.
        assert "change the Status line to `done`; when it is dropped, to `dropped`" in " ".join(template.split())
        assert "Keep the sentence under the Status line" in " ".join(text.split()), skills
        grill = words(skills / "grill" / "SKILL.md")
        assert "the `Decisions and why` section of one with `Status: done`" in grill, skills
        assert "not the options it lists as tried and dropped" in grill, skills
        assert "exactly as shown, right under the title" in grill, skills  # the hook looks for it only there
        # The decision log of the docs skill is where decisions in force live; a plan is only how the work went.
        assert "The decision log `docs/decisions.md`" in grill and "comes first and outranks the plans" in grill, skills
        assert "`docs/decisions-archive.md` holds replaced decisions and is not a source" in grill, skills


def test_hooks_are_registered() -> None:
    hooks = json.loads((ROOT / "plugins" / "duck-factory" / "hooks" / "hooks.json").read_text(encoding="utf-8"))[
        "hooks"
    ]
    starting, _review_state, _skills = hooks["SessionStart"]  # tests/test_claude_workflow.py, test_project_skills.py
    assert set(starting["matcher"].split("|")) == {"compact", "resume", "startup"}
    assert [group.get("matcher") for group in hooks["PreCompact"]] == [None]  # manual and automatic alike
    for group in (starting, *hooks["PreCompact"]):
        assert all("scripts/context_hooks.py" in hook["command"] for hook in group["hooks"])
    # PreToolUse, PostToolUse, PostToolUseFailure and Stop: instructions_sync.py, docs_hooks.py and project_skills.py
    assert set(hooks) == {"SessionStart", "PreCompact", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"}


def test_the_codex_plugin_carries_the_shared_context_logic_and_no_pre_compact() -> None:
    codex = ROOT / "plugins" / "duck-factory-codex"
    script = (codex / "scripts" / "context_hooks.py").read_text(encoding="utf-8")
    extra = script[script.index("# Codex only:") : script.index("def in_full(")]
    shared = script.replace(extra, "").replace("return add_continuations(plans, bodies, tail, out)", "return out")
    assert shared == HOOK.read_text(encoding="utf-8")
    hooks = json.loads((codex / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    assert "PreCompact" not in hooks  # Codex ignores what a PreCompact hook prints
    assert set(hooks) == {"SessionStart", "PreToolUse", "PostToolUse", "Stop"}  # the other scripts, tested with them
    starting, review_state, area = hooks["SessionStart"]
    assert area["hooks"][0]["command"] == 'python3 -I -B "${PLUGIN_ROOT}/scripts/area_rules.py"'
    assert set(area["matcher"].split("|")) == {"startup", "compact", "resume"}
    assert area["hooks"][0]["additionalContextLimit"] * 4 >= 65536
    assert "review_state.py" in review_state["hooks"][0]["command"]
    assert set(starting["matcher"].split("|")) == {"compact", "resume", "startup"}
    (hook,) = starting["hooks"]
    assert hook["type"] == "command"  # Codex skips any other kind of handler here
    assert hook["command"] == 'python3 -I "${PLUGIN_ROOT}/scripts/context_hooks.py"'
    # Codex counts a token as 4 bytes of UTF-8 and moves output over 2500 of them to a file; 9500 characters of
    # Cyrillic after a compaction are 19,000 bytes, 4750 such tokens.
    assert hook["additionalContextLimit"] == 5000 and hook["timeout"] == 10


# --- what both versions of the skills must say -----------------------------------------


def words(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def description(path: Path) -> str:
    return next(line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("description:"))


def tool_rows(path: Path) -> dict[str, str]:
    """The rows of the question-tool table in a grill skill, by tool name."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return {line.split("|")[1].strip(): line for line in lines if line.startswith("| `")}


def between(text: str, start: str, end: str) -> str:
    """The part of a text from `start` up to the next `end` after it."""
    part = text[text.index(start) :]
    return part[: part.index(end, len(start))]


def quoted(brief: str) -> str:
    """A quoted brief as one text: the quote markers of its wrapped lines dropped."""
    return brief.replace(" > ", " ")


def review_brief(skills: Path) -> str:
    """The reviewer brief of a review skill, up to its last sentence."""
    return quoted(between(words(skills / "review" / "SKILL.md"), "> Review the changes in the repository", "Answer in"))


def test_the_hook_finds_a_plan_written_from_the_template_of_either_grill(tmp_path: Path) -> None:
    for skills in (CLAUDE, CODEX):
        text = (skills / "grill" / "SKILL.md").read_text(encoding="utf-8")
        templates = [part.split("```")[0] for part in text.split("```markdown\n")[1:]]
        assert len(templates) == 2, skills  # the full plan and the short record
        for number, template in enumerate(templates):
            written = plan(tmp_path / f"{skills.parent.name}-{number}", "plan.md", None, text=template)
            assert str(written) in run_hook(written.parents[2]).stdout, (skills, number)


def test_grill_writes_a_short_record_for_work_without_code() -> None:
    """The owner objected three times to a full plan for slides and skills (22-24.11); a record for the agent
    itself, with steps and checked criteria, still comes back after a compaction and is what the review checks."""
    for skills in (CLAUDE, CODEX):
        text = words(skills / "grill" / "SKILL.md")
        assert "changes program code" in text, skills
        short = text[text.index("**Without code**") :]
        template = short[short.index("```markdown") : short.index("```", short.index("```markdown") + 3)]
        for heading in ("Status: active", "Source:", "Decisions:", "Steps:", "Acceptance criteria:"):
            assert heading in template, (skills, heading)
        assert "how it is checked" in template and "(by default)" in template, skills
        for absent in ("Goal:", "Skills used:", "Not touching:", "Scope:", "Risks"):
            assert absent not in template, (skills, absent)
        assert "start, or change something" in text, skills  # one question holds the record; yes is the go-ahead
        assert "never from a line marked (by default)" in text, skills  # the agent's own picks are not decisions
        assert "Decided before:" in template, skills  # where the search for earlier decisions looked
        assert "drop its (by default) mark" in text, skills  # a default the user changed is a decision now
        assert "still write the record" in text and "for large work" not in text, skills  # skipped interview too
        assert "a prompt the project's code does not read" in text and "no program loads" not in text, skills
        plan_part = between(text, "## The plan", "### Review of the plan")
        assert "Plan mode" in plan_part or "plan mode" in plan_part, skills  # not inside the full-plan-only review
        assert "in the full plan" in text, skills  # a short record has no Skills used line
        assert "a config, prompt or data file the code reads" in text, skills  # the review counts those as code
        assert "approved with the confirmation" not in text and text.count("go-ahead") <= 2, skills  # said once
    assert "In a plan mode that forbids writing files" in words(CLAUDE / "grill" / "SKILL.md")
    # nobody has checked that the text before a Plan-mode dialog stays on the screen
    assert "the summary or the record also goes into the final message" in words(CODEX / "grill" / "SKILL.md")
    for name in ("README.md", "README.ru.md", "CHANGELOG.md", "CHANGELOG.ru.md"):
        text = words(ROOT / name)
        assert (
            "checks the change against it" not in text
            and "\u0441\u0432\u0435\u0440\u044f\u0435\u0442 \u0441 \u043d\u0435\u0439 \u043f\u0440\u0430\u0432\u043a\u0443"
            not in text
        ), name  # no review of .md
    readme = words(ROOT / "README.md")
    assert "You objected" not in readme and "a script in the repository" in readme
    for name in ("README.md", "CHANGELOG.md"):
        assert "a config, prompt or data file the code reads" in words(ROOT / name), name


def test_grill_asks_whether_to_do_an_inferred_task_and_tracks_the_plan() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "grill" / "SKILL.md")
        assert "Source:" in text, skills
        assert "whether to do it at all" in text, skills
        assert "only to a full plan" in text, skills  # a short record has no code to check against the repository
        assert "wholesale" in text, skills  # "do everything" about a list, not every request with two tasks
        assert "named one by one" in text, skills
    assert "more than three tasks" in words(CLAUDE / "grill" / "SKILL.md")  # four options, one of them to read first
    assert "picking none" in words(CLAUDE / "grill" / "SKILL.md")


def test_review_measures_without_whitespace_and_knows_critical_paths() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        assert "scripts/review_measure.py" in text, skills  # the counting is the script's since 0.6.4
        assert "unless nothing else changed in the file" in text, skills  # indentation is syntax in Python and YAML
        assert "Critical paths" in text, skills
        assert "each other option on the same input, by what the user gets and gives up" in text, skills
        assert "remove what the review's commands left outside `.tmp/`" in text, (
            skills
        )  # uv.lock, caches: removed before the report
        # a hook makes these while the reviewers run: taken for the review's own litter, they would never be made again
        kept = (
            "Leave alone what was there before and the copies of project skills in `.agents/skills/`: a hook makes them."
            if skills == CLAUDE
            else "but not the copies of project skills in `.agents/skills/` that a hook makes"
        )
        assert kept in between(text, "`status-before.txt` -", "public"), skills
    assert "counts as code), and not when you were started as the reviewer" in description(
        CODEX / "review" / "SKILL.md"
    )


# --- the Codex model ------------------------------------------------------------------------


def test_claude_skills_use_the_model_from_the_codex_config() -> None:
    launches = [
        line
        for path in CLAUDE.rglob("SKILL.md")
        for line in path.read_text(encoding="utf-8").splitlines()
        if "codex-companion.mjs" in line or "codex_task.py" in line
    ]
    assert launches
    for line in launches:  # the model comes from ~/.codex/config.toml
        assert not re.search(r"(--model|\s-m)\b", line), line
    # 14.12, Codex on gpt-6.3-astra: `medium` found as many important bugs as `high` and `xhigh` for two fifths and a
    # third of their tokens; the owner kept `high` for the enhanced tier. The level of the settings was `xhigh`, and of a user who set
    # none, the catalogue's default: the skill names it. Only `review` sets it; grill's plan check is out of scope.
    review = (CLAUDE / "review" / "SKILL.md").read_text(encoding="utf-8")
    tasks = [line for line in review.splitlines() if "codex_task.py" in line and "--prompt-file" in line]
    first = ("codex.md", "adversarial.md", "group-<number>.md", "security.md", "plan-check.md")
    later = (
        "repeat-<round>-1.md",
        "repeat-<round>-2.md",
        "repeat-<round>-<group number>.md",
        "simplify-find.md",
        "simplify.md",
    )
    names = set()
    for line in tasks:
        name = line.split(".tmp/review/<run>/")[1].split(".md")[0] + ".md"
        names.add(name)
        level = "--effort <codex-level>" if name in first else "--effort medium" if name in later else None
        assert level and re.search(rf'codex_task\.py" (900|1800) {level} --prompt-file', line), line
        assert line.count("--effort") == 1, line  # a second one would override the first
    assert names == set(first) | set(later)
    # 18.12: the adversarial review is the group brief with its sentence through codex_task.py, at the tier's level;
    # the Codex plugin's own, which took no level, is gone with the plugin
    assert "adversarial-review" not in review
    assert "for a third of the tokens" not in review
    assert "for a third of the tokens" not in words(CODEX / "review" / "SKILL.md")
    rule = " ".join(review.split())
    assert "for two fifths of the tokens of `high` and a third of those of `xhigh`" in rule
    assert (
        "`<codex-level>` is `high` at the enhanced tier - in a final review, when the table puts the whole change there - and `medium` at every other"
        in rule
    )
    assert "takes no level" not in rule
    assert "reasoning_effort" not in words(CODEX / "grill" / "SKILL.md")  # its plan check takes the configured level
    grill = [
        line
        for line in (CLAUDE / "grill" / "SKILL.md").read_text(encoding="utf-8").splitlines()
        if "codex_task.py" in line
    ]
    assert grill and not any("--effort" in line for line in grill)
    codex = words(CODEX / "review" / "SKILL.md")
    # the level, next to the fork it needs: Codex takes `reasoning_effort` only with `fork_turns="none"`
    assert (
        'Set its level with `reasoning_effort`, which needs that `fork_turns="none"`: `"high"` for the checks of the first'
        ' round at the enhanced tier - in a final review, when the table puts the whole change there - and `"medium"` for'
        " every other" in codex
    )
    assert "for two fifths of the tokens of `high` and a third of those of `xhigh`" in codex
    # the review of 15.12, two rounds: Codex picks the level of a sub-agent with no level from several settings (a default
    # level, a default model, a role); the skill names the source and does not retell the rule
    assert "without it a sub-agent takes the level Codex's configuration gives sub-agents" in codex
    assert "default_subagent" not in codex
    assert (
        'Spawn each one with the sub-agent tool (`collaboration.spawn_agent`) and **`fork_turns="none"`**: by default'
        in codex
    )
    assert 'fork_turns="all"' not in codex
    for part in ("3. A **repeat** review", "4. Simplify the change", "5. The project's tests"):
        window = codex[codex.index(part) : codex.index(part) + 1200]  # the sub-agent the step spawns
        assert 'fork_turns="none"` and `reasoning_effort="medium"`' in window, part
    for readme in ("README.md", "README.ru.md"):
        flat = words(ROOT / readme)
        english = readme == "README.md"
        assert (
            "the skill sets the level of reasoning of each Codex reviewer, the adversarial review included: `high` at the"
            " enhanced tier, `medium` elsewhere"
            if english
            else "\u043d\u0430\u0432\u044b\u043a \u0441\u0430\u043c \u0437\u0430\u0434\u0430\u0451\u0442 \u0443\u0440\u043e\u0432\u0435\u043d\u044c \u0440\u0430\u0441\u0441\u0443\u0436\u0434\u0435\u043d\u0438\u044f \u043a\u0430\u0436\u0434\u043e\u043c\u0443 \u043f\u0440\u043e\u0432\u0435\u0440\u044f\u044e\u0449\u0435\u043c\u0443 Codex, \xab\u0430\u0434\u0432\u043e\u043a\u0430\u0442\u0443 \u0434\u044c\u044f\u0432\u043e\u043b\u0430\xbb \u0442\u043e\u0436\u0435: `high` \u043d\u0430 \u0443\u0441\u0438\u043b\u0435\u043d\u043d\u043e\u0439 \u0441\u0442\u0443\u043f\u0435\u043d\u0438, `medium` \u043d\u0430 \u043e\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0445"
        ) in flat, readme


def test_codex_grill_has_a_rule_for_each_question_tool() -> None:
    rows = tool_rows(CODEX / "grill" / "SKILL.md")
    assert {"`request_user_input`", "`request_user_input_async`", "`send_message_to_user_async`"} <= set(rows)
    assert "returns at once" in rows["`request_user_input_async`"]
    flat = words(CODEX / "grill" / "SKILL.md")
    assert "elapsed time is not an answer" in flat.lower()
    assert "Not touching" not in flat  # Codex records exclusions under Scope.
    assert "Scope:" in flat


# --- review of the whole change, in groups ----------------------------------------------------


def test_review_has_a_final_review_of_everything_since_the_work_started() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        assert "Final review" in text, skills
        for moment in ("pull request", "worktree", "release", "merge-base"):
            assert moment in text, (skills, moment)


def test_review_splits_a_large_change_into_groups_with_one_brief() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        assert "from 2 to 4" in text and "100 code lines" in text and "500" in text, skills
        brief = review_brief(skills)
        assert "in full" in brief, skills
        assert "consumes it" in brief, skills  # the other side of a boundary, often outside the change
        assert "external APIs" in brief, skills  # the contracts the code relies on
    claude = words(CLAUDE / "review" / "SKILL.md")
    assert "a Claude subagent" in claude and 'codex_task.py" 900 --effort' in claude


def test_review_runs_codex_with_the_brief_the_adversarial_review_and_the_built_in_on_the_whole_change() -> None:
    """The reviewer set the review bench of 23.11 chose: Codex with the group brief always, its adversarial review from
    the normal tier, the built-in review on the whole change - not Codex's own review, not Claude subagents per group
    outside a final review."""
    text = words(CLAUDE / "review" / "SKILL.md")
    rows = {
        row.split("|")[1].strip(): [cell.strip() for cell in row.split("|")[3:-1]]
        for row in (CLAUDE / "review" / "SKILL.md").read_text(encoding="utf-8").splitlines()
        if row.startswith("| ") and row.split("|")[1].strip() in ("light", "normal", "enhanced", "final", "repeat")
    }
    assert rows["light"][:2] == ["`low`", "the group brief"]
    # 10.12, three runs of each on Opus 5.5: `high` found 5, 7 and 5 important bugs of 24, `medium` 6, 5 and 4, for
    # 2.3 times the tokens; the owner kept `high` for the enhanced tier only
    assert rows["normal"][:2] == ["`medium`", "the group brief and adversarial, with a focus"]
    groups = between(text, "### Groups", "| Change | Groups |")
    assert "they set the reviewers of a final review (step 2) and those of a repeat round (step 4)" in groups
    assert "the level of the built-in review" not in text
    assert rows["enhanced"][:2] == ["`high`", "the group brief and adversarial, with a focus"]
    assert "adversarial since the base" in rows["final"][1]
    assert 'codex-companion.mjs" review' not in text  # Codex's own review found 10 of 22 important bugs, our brief 15
    # 18.12: the adversarial review is our brief with its sentence; on the bench it found as many important bugs as the
    # Codex plugin's (9 and 7 a run against 9 and 6) and two the brief alone had not
    assert "adversarial-review" not in text and "sees only the commits" not in text
    adversarial = between(text, "normal and enhanced, alongside it, the adversarial review", "Codex runs the model")
    assert "the same brief with its bracketed sentence, in `adversarial.md`" in adversarial
    assert "for the whole change since the base" in adversarial  # a final review: the brief takes uncommitted files too
    assert (
        'python3 -I "<plugin root>/scripts/codex_task.py" 1800 --effort <codex-level> --prompt-file'
        " .tmp/review/<run>/adversarial.md" in adversarial
    )
    assert "<In the adversarial review, and per group in a final review at the enhanced tier: Try to" in text
    per_group = between(text, "**Reviewers per group**", "> Review the changes")
    assert "final review" in per_group
    without = between(text, "### When Codex is not available", "## 3.")
    assert "one Claude subagent with a fresh context and the group brief for the whole change" in without
    # 18.12: `codex exec` exits with 1 when its turn fails, so 1 cannot mean that there is no `codex`
    assert "the script says so and exits with 127" in without
    # 23.12: taken for a reviewer that gave no result, an old Codex was started twice and nobody did its work
    assert "a Codex older than 0.180, which rejects `--effort`" in without
    repeat = between(text, "3. A **repeat**", "When a round leaves")
    assert 'effort `medium` (Agent tool, `effort: "medium"`)' in repeat
    # the brief for a whole large change took 11.8 and 15.1 minutes on the bench and was cut at 15 in a live run
    assert (
        'python3 -I "<plugin root>/scripts/codex_task.py" 1800 --effort <codex-level> --prompt-file .tmp/review/<run>/codex.md'
        in text
    )
    assert "its own brief" not in description(CLAUDE / "review" / "SKILL.md")  # read as Codex's own review
    assert "every tier, outside a final review" in text  # a final review gives Codex a brief per group instead
    assert "Outside a final review both cover every uncommitted file" in text  # --base sees the commits only
    # 10.12, the owner: without Codex the normal tier stays at `medium` too; only the light tier goes up
    assert (
        "at the light tier the built-in review goes one level up, `low` to `medium`; the other tiers keep theirs"
        in without
    )
    assert "`medium` to `high`" not in text
    assert "outside a final review, with more than one group, also one Claude subagent" in without
    assert "With more than one group the built-in review runs at `high`" not in text  # said once, in the table
    for readme in ("README.md", "README.ru.md"):
        flat = words(ROOT / readme)
        assert "review_model" not in flat, readme  # no native review runs
        assert (
            "with more than one group)" not in flat
            and "\u043f\u0440\u0438 \u043d\u0435\u0441\u043a\u043e\u043b\u044c\u043a\u0438\u0445 \u0433\u0440\u0443\u043f\u043f\u0430\u0445)"
            not in flat
        ), readme
        row = (
            "| normal | everything else | `medium` |"
            if readme == "README.md"
            else "| \u043e\u0431\u044b\u0447\u043d\u0430\u044f | \u0432\u0441\u0451 \u043e\u0441\u0442\u0430\u043b\u044c\u043d\u043e\u0435 | `medium` |"
        )
        assert row in flat, readme
        english = readme == "README.md"

        def says(en: str, ru: str, where: str = flat, english: bool = english) -> bool:
            return (en if english else ru) in where

        # the table of differences from the Codex version names the levels once more
        assert says(
            "| Large change | the reviewers of its tier, each on the whole change |",
            "| \u0411\u043e\u043b\u044c\u0448\u043e\u0435 \u0438\u0437\u043c\u0435\u043d\u0435\u043d\u0438\u0435 | \u0440\u0435\u0432\u044c\u044e\u0435\u0440\u044b \u0441\u0432\u043e\u0435\u0439 \u0441\u0442\u0443\u043f\u0435\u043d\u0438, \u043a\u0430\u0436\u0434\u044b\u0439 \u043d\u0430 \u0432\u0441\u0451 \u0438\u0437\u043c\u0435\u043d\u0435\u043d\u0438\u0435 |",
        ), readme
        # that row sends the reader to the two rows above it: they hold the reviewers
        assert says(
            "| normal | `medium` + Codex with the brief + adversarial Codex + plan check |",
            "| \u043e\u0431\u044b\u0447\u043d\u0430\u044f | `medium` + Codex \u0441 \u0437\u0430\u0434\u0430\u043d\u0438\u0435\u043c + Codex \u00ab\u0430\u0434\u0432\u043e\u043a\u0430\u0442\u043e\u043c\u00bb + \u0441\u0432\u0435\u0440\u043a\u0430 \u0441 \u043f\u043b\u0430\u043d\u043e\u043c |",
        ), readme
        assert says(
            "| enhanced | `high` + Codex with the brief + adversarial Codex + plan check |",
            "| \u0443\u0441\u0438\u043b\u0435\u043d\u043d\u0430\u044f | `high` + Codex \u0441 \u0437\u0430\u0434\u0430\u043d\u0438\u0435\u043c + Codex \u00ab\u0430\u0434\u0432\u043e\u043a\u0430\u0442\u043e\u043c\u00bb + \u0441\u0432\u0435\u0440\u043a\u0430 \u0441 \u043f\u043b\u0430\u043d\u043e\u043c |",
        ), readme
        assert "`medium` to `high`" not in flat and "`medium` \u0434\u043e `high`" not in flat, readme
        assert says(
            "raises the built-in review of the light tier one level (`low` to `medium`)",
            "\u043f\u043e\u0434\u043d\u0438\u043c\u0430\u0435\u0442 \u0432\u0441\u0442\u0440\u043e\u0435\u043d\u043d\u043e\u0435 \u0440\u0435\u0432\u044c\u044e \u043b\u0451\u0433\u043a\u043e\u0439 \u0441\u0442\u0443\u043f\u0435\u043d\u0438 \u043d\u0430 \u0443\u0440\u043e\u0432\u0435\u043d\u044c (`low` \u0434\u043e `medium`)",
        ), readme
        # without Codex a change in several groups also gets a Claude subagent in the first round
        # the review of 15.12: the simplification is `medium` too, and only the helper's adversarial review takes no level
        assert says(
            "`high` at the enhanced tier, `medium` elsewhere and in the repeat rounds and the simplification",
            "`high` \u043d\u0430 \u0443\u0441\u0438\u043b\u0435\u043d\u043d\u043e\u0439 \u0441\u0442\u0443\u043f\u0435\u043d\u0438, `medium` \u043d\u0430 \u043e\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0445, \u0432 \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u044b\u0445 \u043a\u0440\u0443\u0433\u0430\u0445 \u0438 \u0432 \u0443\u043f\u0440\u043e\u0449\u0435\u043d\u0438\u0438",
        ), readme
        # 18.12: the helper is gone; its adversarial review, which took no level, with it
        assert "the helper" not in flat and "\u043f\u043e\u0441\u0440\u0435\u0434\u043d\u0438\u043a" not in flat, readme
        assert says(
            "`grill`'s plan check takes the level of the configuration in Claude Code, and in Codex the level Codex's"
            " configuration gives sub-agents",
            "\u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u043f\u043b\u0430\u043d\u0430 \u0432 `grill` \u0431\u0435\u0440\u0451\u0442 \u0443\u0440\u043e\u0432\u0435\u043d\u044c \u0438\u0437 \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u0432 Claude Code, \u0430 \u0432 Codex \u2014 \u0443\u0440\u043e\u0432\u0435\u043d\u044c, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 Codex \u0434\u0430\u044e\u0442 \u0441\u0443\u0431\u0430\u0433\u0435\u043d\u0442\u0430\u043c",
        ), readme
        assert "default_subagent" not in flat, readme
        adjusting = between(
            flat, "**Codex model**" if english else "**\u041c\u043e\u0434\u0435\u043b\u044c Codex**", "**"
        )
        assert "`codex_task.py`" in adjusting and "model_reasoning_effort" not in adjusting, readme
        log = words(ROOT / readme.replace("README", "CHANGELOG"))
        entry = between(log, "## 0.6.6 ", "## 0.6.5 ")
        assert says(
            "The helper's adversarial review of the Claude Code version takes no level and runs at the configured one;"
            " in the Codex version the adversarial pass gets its level like the other sub-agents",
            "\u00ab\u0410\u0434\u0432\u043e\u043a\u0430\u0442 \u0434\u044c\u044f\u0432\u043e\u043b\u0430\u00bb \u0447\u0435\u0440\u0435\u0437 \u043f\u043e\u0441\u0440\u0435\u0434\u043d\u0438\u043a \u0432 \u0432\u0435\u0440\u0441\u0438\u0438 \u0434\u043b\u044f Claude Code \u0443\u0440\u043e\u0432\u043d\u044f \u043d\u0435 \u043f\u0440\u0438\u043d\u0438\u043c\u0430\u0435\u0442 \u0438 \u0438\u0434\u0451\u0442 \u043d\u0430 \u043d\u0430\u0441\u0442\u0440\u043e\u0435\u043d\u043d\u043e\u043c; \u0432 \u0432\u0435\u0440\u0441\u0438\u0438 \u0434\u043b\u044f Codex \u00ab\u0430\u0434\u0432\u043e\u043a\u0430\u0442\u00bb \u043f\u043e\u043b\u0443\u0447\u0430\u0435\u0442 \u0443\u0440\u043e\u0432\u0435\u043d\u044c, \u043a\u0430\u043a \u043e\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0435 \u0441\u0443\u0431\u0430\u0433\u0435\u043d\u0442\u044b",
            entry,
        ), readme
        bench_text = words(ROOT / readme.replace("README", "BENCH"))
        assert says(
            "All 8 runs together - 16 reviews of one change each - found 15 of the 24",
            "\u0412\u0441\u0435 8 \u043f\u0440\u043e\u0433\u043e\u043d\u043e\u0432 \u0432\u043c\u0435\u0441\u0442\u0435 \u2014 16 \u0440\u0435\u0432\u044c\u044e \u043f\u043e \u043e\u0434\u043d\u043e\u0439 \u043f\u0440\u0430\u0432\u043a\u0435 \u2014 \u043d\u0430\u0448\u043b\u0438 15 \u0438\u0437 24",
            bench_text,
        ), readme
        assert says(
            "the groups set the pairs of a repeat round and, without Codex, one more reviewer",
            "\u0433\u0440\u0443\u043f\u043f\u044b \u0437\u0430\u0434\u0430\u044e\u0442 \u043f\u0430\u0440\u044b \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u043e\u0433\u043e \u043a\u0440\u0443\u0433\u0430 \u0438, \u0431\u0435\u0437 Codex, \u0435\u0449\u0451 \u043e\u0434\u043d\u043e\u0433\u043e \u0440\u0435\u0432\u044c\u044e\u0435\u0440\u0430",
        ), readme
        log = words(ROOT / readme.replace("README", "CHANGELOG"))
        assert says(
            "`high`, at 2.3 times the tokens of `medium`, found",
            "`high`, \u043f\u043e\u0442\u0440\u0430\u0442\u0438\u0432 \u0432 2,3 \u0440\u0430\u0437\u0430 \u0431\u043e\u043b\u044c\u0448\u0435 \u0442\u043e\u043a\u0435\u043d\u043e\u0432, \u0447\u0435\u043c `medium`, \u043d\u0430\u0448\u0451\u043b",
            log,
        ), readme
        assert says(
            "Without Codex the normal tier stays at `medium` too",
            "\u0411\u0435\u0437 Codex \u043e\u0431\u044b\u0447\u043d\u0430\u044f \u0441\u0442\u0443\u043f\u0435\u043d\u044c \u0442\u043e\u0436\u0435 \u043e\u0441\u0442\u0430\u0451\u0442\u0441\u044f \u043d\u0430 `medium`",
            log,
        ), readme
        bench = words(ROOT / readme.replace("README", "BENCH"))
        assert (
            "not a cheaper reviewer" not in bench
            and "\u043d\u0435 \u0431\u043e\u043b\u0435\u0435 \u0434\u0435\u0448\u0451\u0432\u044b\u0439 \u0440\u0435\u0432\u044c\u044e\u0435\u0440"
            not in bench
        ), readme
    rules = between(text, "## Rules", "Do not lower the tier")
    assert "without the `model` parameter" in rules  # a subagent then runs on the session's model


def test_codex_review_leads_with_the_result_and_keeps_the_evidence() -> None:
    text = words(CODEX / "review" / "SKILL.md")
    assert "first line of the final report" not in text
    report = between(text, "## 5. Report", "## Rules")
    assert "keep every heading" not in report
    chat = between(report, "**In chat.**", "**Full report.**")
    for rule in (
        "Start with the outcome",
        "no emoji, decoration or empty sections",
        "two lines",
        "Never call an incomplete review clean",
        "title and severity",
        "clickable `file:line`",
        "only new and unresolved findings",
        "First what was fixed, each in a sentence or two",
        "separately through the question tool",
    ):
        assert rule in chat
    evidence = report.split("**Full report.**")[1]
    assert "`.tmp/review/<run>/report.md`" in evidence
    assert "append each round with its number, including clean and report-only rounds" in evidence
    assert "cannot write the report, say so, give the full report in chat" in evidence
    positions = [
        evidence.index(heading) for heading in ["**Bugs**", "**Plan check**", "**Quality notes**", "**Not confirmed**"]
    ]
    assert positions == sorted(positions)


def test_codex_review_numbers_survive_reordering_and_resumption() -> None:
    text = words(CODEX / "review" / "SKILL.md")
    report = between(text, "## 5. Report", "## Rules")
    assert "Merge duplicates" in report and "never renumber or reuse" in report
    assert "only the selected finding numbers" in report
    state = between(text, "**The state of the review**", "Use this exact English header")
    assert "after the blank line" in state and "highest number" in state
    assert "after compaction or resume" in state and "report.md" in state
    assert "cannot update `state.md`, say so and repeat" in state
    assert "repeat the affected numbers, decisions and pending questions in chat" in state
    assert "never infer approval from stale state" in state
    for guide in ("README.md", "README.ru.md"):
        codex = (ROOT / guide).read_text(encoding="utf-8").split("\n## Codex\n")[1]
        assert "`.tmp/review/<run>/report.md`" in codex and "`state.md`" in codex
        # Both translations must warn when decisions cannot be saved.
        warning = (
            "If saving the state fails, Codex warns"
            if guide == "README.md"
            else "\u0415\u0441\u043b\u0438 \u043d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c \u0441\u043e\u0441\u0442\u043e\u044f\u043d\u0438\u0435, Codex \u043f\u0440\u0435\u0434\u0443\u043f\u0440\u0435\u0434\u0438\u0442"
        )
        assert warning in " ".join(codex.split()), guide


def test_review_fixes_from_the_first_review_in_groups() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        assert "| final |" in text, skills  # the final review is a row of the tier table, not a rule beside it
        assert "the branch the work will be merged into" in text, skills  # not the branch's own upstream
        assert "Every changed file" in text, skills  # tests included
        assert "cannot simply be reverted" not in review_brief(skills), skills  # the brief states the tier's reason
        assert "Do the review yourself" in text, skills  # a reviewer does not start the review skill again
        assert "the `Groups:` line" in text, skills  # allowed by the report format
    claude = words(CLAUDE / "review" / "SKILL.md")
    assert "--prompt-file" in claude  # a brief inside "..." would be run by the shell: it has backticks
    assert "15 minutes" in claude
    assert "<CODEX_ROOT>" not in claude  # no plugin path to find: codex_task.py runs `codex exec`
    assert "at `max` on the whole change" in claude


def test_codex_waits_for_a_decision_in_the_active_turn_when_possible() -> None:
    grill = words(CODEX / "grill" / "SKILL.md")
    review = words(CODEX / "review" / "SKILL.md")
    for text, start, end in (
        (grill, "**How to ask.**", "**The way out.**"),
        (review, "## 5. Report", "## Rules"),
    ):
        ask = between(text, start, end)
        assert "if the session supports mid-turn replies, wait in this turn" in ask
        assert "use an interruptible wait such as `clock.sleep`" in ask
        assert "only authorized independent work" in ask
        assert "A receipt or timeout is not an answer" in ask
        assert "continue in the same turn" in ask and "do not resend" in ask
        assert "wait again if still pending" in ask
        fallback = ask.split("If waiting is unavailable or delivery fails,", 1)[1]
        assert "only unresolved questions" in fallback and "stop dependent work" in fallback
        if text == review:
            assert "keep the full report in the final message" in fallback
            assert "append only unresolved questions" in fallback
        else:
            assert "include only unresolved questions in the final message" in fallback
    assert "whatever tool you use, end the turn" not in grill
    assert "the turn ends with the report" not in review
    state = between(review, "**The state of the review**", "Use this exact English header")
    assert "before asking" in state and "after each reply" in state
    assert "After compaction or resume, match the latest user messages to these questions" in state
    assert "After a compaction or resume, reconcile the latest answer with the pending questions" in grill
    assert "continue from the first unresolved decision" in grill


def test_codex_readmes_describe_waiting_and_the_text_fallback() -> None:
    for readme in ("README.md", "README.ru.md"):
        lines = (ROOT / readme).read_text(encoding="utf-8").splitlines()
        row = next(line for line in lines if "`grill`" in line and "request_user_input" in line)
        assert "`request_user_input_async`" in row and "Plan mode" in row, readme
        assert "`clock.sleep`" in row, readme
        intro = between(" ".join(lines), "codex plugin add duck-factory@duck-factory", "`AGENTS.override.md`")
        assert "`grill`" in intro and "`review`" in intro, readme
        if readme == "README.md":
            assert "the final message lists the questions still open" in intro
            assert "text if waiting is unavailable" in row
        else:
            # Russian equivalents of "in the final message" and "questions arrive as text".
            assert (
                "\u0432 \u0438\u0442\u043e\u0433\u043e\u0432\u043e\u043c \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0438"
                in intro
            )
            assert (
                "\u0432\u043e\u043f\u0440\u043e\u0441\u044b \u043f\u0440\u0438\u0445\u043e\u0434\u044f\u0442 \u0442\u0435\u043a\u0441\u0442\u043e\u043c"
                in row
            )


def test_second_round_fixes_in_the_skills() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        assert "rounded up" in text, skills
        assert "in the worktree of the branch being merged" in text, skills
        assert "adding a delete command is reversible" in text, skills  # what a one-way door is not
        assert "the commit hash, not the word `HEAD`" in text, skills
    claude = words(CLAUDE / "review" / "SKILL.md")
    # 18.12: the Codex plugin saved the session of every task, and 683 of them stood in Codex's list next to the user's
    # own; the skills now run every Codex task through codex_task.py, which runs `codex exec` and archives the session,
    # with the limit as its first argument
    task = 'python3 -I "<plugin root>/scripts/codex_task.py" '
    for skill in CLAUDE.rglob("SKILL.md"):
        text = words(skill)
        assert "codex-companion" not in text and "claude plugin list" not in text, skill
        assert "--fresh" not in text and "timeout 900" not in text, skill  # the script keeps the limit
        assert all(re.match(r"(900|1800) ", rest) for rest in text.split(task)[1:]), skill
    assert claude.count(task) == 10 and words(CLAUDE / "grill" / "SKILL.md").count(task) == 1
    assert "in single quotes" not in claude  # the focus goes into the brief's file, not onto a command line
    assert "$CODEX_ROOT" not in words(CLAUDE / "grill" / "SKILL.md")
    assert "all the changed files" in words(CODEX / "review" / "SKILL.md")


def test_codex_grill_uses_permitted_question_tools() -> None:
    path = CODEX / "grill" / "SKILL.md"
    rows = tool_rows(path)
    # The first usable row wins unless the session specifies another route.
    assert list(rows) == ["`request_user_input`", "`request_user_input_async`", "`send_message_to_user_async`"]
    sync = rows["`request_user_input`"]
    deferred = rows["`request_user_input_async`"]
    message = rows["`send_message_to_user_async`"]
    assert "the only mode" not in sync and "current mode" in sync
    assert "the call waits for the answers" in sync
    assert "outside Plan mode" not in deferred + message
    assert "current schema" in deferred and "Wait for the user's message" in deferred
    assert "explicitly allows questions" in message
    text = words(path)
    hint = between(text, "**How to ask.**", "| Tool |")
    assert "first permitted" in hint and "session specifies another route" in hint
    assert "Never change settings to enable a tool" in hint
    assert "default_mode_request_user_input" not in text
    assert "Explain Plan mode only if" in hint and "as the interview starts" not in hint
    assert "in Plan mode, give the plan or the record in your final answer" in text


def test_codex_grill_does_not_restore_the_short_question_exception() -> None:
    # The paired trial found no benefit. Check the exception separately from the positive explanation rule.
    text = words(CODEX / "grill" / "SKILL.md")
    assert "Write the explanation in the reply text - not in your reasoning" in text
    assert "without a preamble or a progress recap" not in text
    assert "For a simple preference the user already understands" not in text
    for guide, exception in (
        ("README.md", "asks about a simple preference directly"),
        (
            "README.ru.md",
            "\u0441\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0442 \u043e \u043f\u0440\u043e\u0441\u0442\u043e\u043c \u043f\u0440\u0435\u0434\u043f\u043e\u0447\u0442\u0435\u043d\u0438\u0438 \u0441\u0440\u0430\u0437\u0443",
        ),
    ):
        assert exception not in words(ROOT / guide), guide


def test_codex_grill_keeps_explicit_limits_in_the_plan() -> None:
    text = words(CODEX / "grill" / "SKILL.md")
    scope = between(text, "Scope: <", ">")
    assert "deliverables" in scope
    assert "explicit exclusions the user gave" in scope and "Do not invent exclusions" in scope


def test_codex_guides_describe_the_current_mode_and_scope() -> None:
    for guide, modes, limits in (
        ("README.md", "current mode", "explicit exclusions"),
        (
            "README.ru.md",
            "\u0442\u0435\u043a\u0443\u0449\u0435\u043c \u0440\u0435\u0436\u0438\u043c\u0435",
            "\u044f\u0432\u043d\u044b\u0435 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0435\u043d\u0438\u044f",
        ),
    ):
        rows = (ROOT / guide).read_text(encoding="utf-8").splitlines()
        questions = next(row for row in rows if row.startswith("|") and "`request_user_input_async`" in row)
        scope = next(row for row in rows if row.startswith("|") and "`Not touching`" in row)
        assert modes in questions.split("|")[3] and "Plan mode" in questions
        assert limits in scope.split("|")[3] and "`Scope`" in scope


def test_readmes_show_the_final_row_and_the_bench_the_anchor_links() -> None:
    final_ru = "\u0444\u0438\u043d\u0430\u043b\u044c\u043d\u0430\u044f"  # the Russian name of the tier
    for readme, final in (("README.md", "| final |"), ("README.ru.md", "| " + final_ru + " |")):
        assert final in (ROOT / readme).read_text(encoding="utf-8"), readme
    for bench in ("BENCH.md", "BENCH.ru.md"):  # the measurements, the bench in evals/ among them, moved there
        assert "#L" in (ROOT / bench).read_text(encoding="utf-8"), bench  # the bench reads file#Lline links too


def test_reviewers_read_the_project_rules_and_tests_fail_for_the_right_reason() -> None:
    for skills in (CLAUDE, CODEX):
        brief = review_brief(skills)
        assert "the project's rules" in brief and "report a change that breaks them as a finding" in brief, skills
        assert "fails on the bug itself" in words(skills / "review" / "SKILL.md"), skills
        # one general rule instead of a list of file kinds that each review round found incomplete
        assert "would load for your files" in brief, skills


# Paragraphs both versions must say alike: the Claude text becomes the Codex text after these replacements.
MIRRORED = (
    # The Codex-only project check sits between these shared parts of the review brief.
    ("review", "> Review the changes in the repository", "report a change that breaks them as a finding."),
    ("review", "Read each of your files in full", "Answer in"),
    ("review", "> Look for security vulnerabilities", "language>."),
    ("review", "Fix every confirmed bug without asking", "In this order:"),
    ("review", "After the third repeat round", "Do not fix in circles."),
    ("review", "Of that list verify", "what happens then."),
    ("review", "> Check the fixes just made", "Answer in"),
    ("review", "1. Each confirmed bug", "3. A **repeat**"),
    # Codex stops on evidence. Both versions keep the same safeguards on rare findings.
    ("review", "A finding goes to the list of rare ones", "and it would not lose data, money or access"),
    ("grill", "**A new project.**", "as a default like any other"),
    ("review", "For each confirmed bug, check the places", "whether the bug is there too."),
    ("review", "When a round leaves nothing left to fix", "leave its places as they are."),
    ("grill", "**Finished work first.**", "commit after leaving it."),
    ("grill", "**Decided before.**", "came from."),
    ("grill", "Defaults are not hidden", "**"),
    ("grill", "The **frontier** is every decision", "the most consequential first."),
    ("grill", "**One topic at a time.**", "**When the user answers with a question.**"),
    ("grill", "**When the user answers with a question.**", "the same question again."),
    ("grill", "**The way out.**", "take the next topic."),
    ("grill", "When the user changes a decision during the work", "- A defect"),
    ("grill", "- A question to the user during the work", "than they were in the interview."),
    ("review", "Ask a decision, the stop after the third", "they hold in full."),
)
# Claude Code only, 22.12: the last option of a dialog closes it, so that the user can read first. Claude Code 2.1.339
# removed the row "Chat about this" that did it. The option has to name what there is to read, and that brought the
# explanation back: with the rule alone 14 dialogs of 15 in test interviews had under 40 words above them, with the option
# 0 of 16. In real sessions since 5 December 85 dialogs of 313 had none at all.
READ_FIRST = {
    "grill": 'One question per dialog, with two or three choices and, as the last option, a way to read first. Its label says, in the user\'s language, "Wait, I will study it"; its description names what there is to read - "The explanation above: <the case and the options it covers>. I will answer in a message". If there is nothing above for it to name, the explanation is missing: write it before you call the tool. Every dialog ends with this option, the scope round and the confirmation too. When the user picks it, alone or together with tasks, nothing is chosen yet: say in one line that you wait and end the turn, and ask nothing until their next message - a turn that a hook or a background task starts is no message of theirs. ',
    "review": 'An AskUserQuestion holds one question, right under its explanation in the reply text - not in your reasoning, where the user does not see it. Its last option lets the user read first: the label says, in their language, "Wait, I will study it", the description names what the text above explains; if there is none, write it before you call the tool. When they pick it, say in one line that you wait and end the turn, and ask nothing until their next message. ',
}
TO_CODEX = (
    *((text, "") for text in READ_FIRST.values()),
    (
        "The question on the base of a final review stays short.",
        "The questions on the base of a final review and on the security pass stay short.",
    ),
    (
        "with the one decision that hangs on it.",
        "with the decision that hangs on it - or the two, when both follow from the same explanation.",
    ),
    (
        "ask its question right after it, in the same turn: the",
        "ask right after it, in the same turn, the questions of that topic only: the",
    ),
    ("each with its question right under its explanation.", "each with its questions right under its explanation."),
    ("the text above its dialog lists the tasks.", "the text above its questions lists the tasks."),
    ("Where the answers come only in the user's next message", "For text-only delivery"),
    ("Claude Code would load", "Codex would load"),
    ("(`CLAUDE.md`, `AGENTS.md`, `.claude/rules/` and the like)", "(`AGENTS.md`, `AGENTS.override.md` and the like)"),
    (
        "the next question you ask or",
        (
            "the next question you ask (in Plan mode, also in the final message: the dialog there may cover the text"
            " before it) or"
        ),
    ),
    ("`Not touching:` section", "`Scope:` section"),
    (  # Claude Code runs the adversarial review beside the brief from the normal tier; Codex, at the enhanced, instead
        (
            "<In the adversarial review, and per group in a final review at the enhanced tier: Try to prove this change"
            " is broken in these directions"
        ),
        (
            "<At the enhanced tier: This change is reviewed at the enhanced tier because <the reason from the tier"
            " line>: try to prove it is broken in these directions"
        ),
    ),
)


def mirrored(skills: Path, skill: str, start: str, end: str) -> str:
    return quoted(between(words(skills / skill / "SKILL.md"), start, end))


def test_mirrored_paragraphs_say_the_same_in_both_versions() -> None:
    claude = [mirrored(CLAUDE, *block) for block in MIRRORED]
    for old, _ in TO_CODEX:
        assert any(old in text for text in claude), old  # a replacement that matches nothing hides a drift
    for text, block in zip(claude, MIRRORED):
        for old, new in TO_CODEX:
            text = text.replace(old, new)
        assert text == mirrored(CODEX, *block), block[1]


def test_readmes_cover_the_whole_review() -> None:
    for readme in ("README.md", "README.ru.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        assert "Security paths" in text and "SECURITY.md" in text, readme
        assert "gtimeout" not in text, readme  # 18.12: codex_task.py keeps the limit, no `timeout` command is needed
        assert "codex@openai-codex" not in text, readme  # the Codex plugin of Claude Code is no longer needed
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    review_row = tool_rows(ROOT / "README.md")["`review`"]
    assert "final review" in review_row and "group" in review_row
    assert "adding a delete command" in english
    assert "These three habits" not in english  # the list has four now, and oh-my-pi gave three of them
    assert "Findings an earlier round settled are dropped" in words(ROOT / "README.md")


def test_plan_and_handoff_keys_stay_in_english() -> None:
    # 03.12: the headings were translated, so the search for earlier decisions had to guess `Decisions:` in every
    # language (33 plans had it in Russian). The keys stay in English, the text under them is in the user's language.
    for skills in (CLAUDE, CODEX):
        grill = words(skills / "grill" / "SKILL.md")
        assert "headings included" not in grill and "in translation" not in grill, skills
        assert "the keys of the plan" in grill and "stay in English, exactly as shown" in grill, skills
        raw = (skills / "grill" / "SKILL.md").read_text(encoding="utf-8")
        for template in raw.split("```markdown")[1:]:
            lines = [line for line in template.split("```")[0].splitlines() if line.strip()]
            assert lines[2].startswith("Source:") and lines[3].startswith("Decided before:"), (skills, lines[:4])
            assert "how many plans and rule files" in lines[3] and "any conflict" in lines[3], (skills, lines[3])
            assert '"none found" after the counts' in lines[3], (skills, lines[3])  # a bare "none" says nothing
        handoff = words(skills / "handoff" / "SKILL.md")
        assert "its keys" in handoff and "stay in English, exactly as shown" in handoff, skills
        assert "from `Goal:` to `Rollback:`" in handoff, skills  # not the paragraph under Status, which is translated
    review = between(words(CLAUDE / "grill" / "SKILL.md"), "### Review of the plan by Codex", "## Working by the plan")
    assert "If Codex cannot run, fails or gives no result" in review and "`Not reviewed: <the reason>`" in review
    assert "say so in one line with the reason as Codex gave it" in review
    review = between(words(CODEX / "grill" / "SKILL.md"), "### Review of the plan", "## Working by the plan")
    assert "If the sub-agent cannot be started, ends with an error or gives nothing" in review
    assert "say so in one line with the reason" in review
    assert "`Not reviewed: <the reason>`" in review
    ru = (ROOT / "README.ru.md").read_text(encoding="utf-8")
    key = "Acceptance criteria (each checked by a test, by a command, or by the user looking at a named result):"
    assert key in ru  # the whole key, in the Russian example too
    assert (
        "`Traps` \u0438 `Waiting on the user`" in ru
        and "`Not touching` | \u0440\u0430\u0437\u0434\u0435\u043b `Scope`" in ru
    )
    for name, text in (
        ("CHANGELOG.md", "still read with their translated keys"),
        (
            "CHANGELOG.ru.md",
            "\u0447\u0438\u0442\u0430\u044e\u0442\u0441\u044f \u0441 \u043f\u0435\u0440\u0435\u0432\u0435\u0434\u0451\u043d\u043d\u044b\u043c\u0438 \u043a\u043b\u044e\u0447\u0430\u043c\u0438",
        ),
    ):
        assert text in between(words(ROOT / name), "## 0.6.1 ", "## 0.6.0 "), name
    record = between((ROOT / "README.md").read_text(encoding="utf-8"), "# Review composition from the bench", "```")
    assert "Decided before: searched 12 plans and 2 rule files; none found" in record  # as the template asks
    assert (
        "2 \u0444\u0430\u0439\u043b\u0430 \u043f\u0440\u0430\u0432\u0438\u043b; \u043d\u0438\u0447\u0435\u0433\u043e"
        in ru
    )  # the Russian one too
    handoff = between(ru, "Status: active\n\n\u041a\u043e\u0433\u0434\u0430", "```")
    for key in ("Goal:", "Decisions and why:", "Traps:", "Waiting on the user:", "Rollback:"):
        assert f"\n{key}" in handoff, key  # the keys of the Russian handoff example, not only the text about it
    for gone in ("\u041b\u043e\u0432\u0443\u0448\u043a\u0438\u00bb", "\u00ab\u041e\u0445\u0432\u0430\u0442\u00bb"):
        assert gone not in ru, gone  # the Russian names of the Traps section and of Scope


def test_grill_takes_only_the_users_decisions_from_accepted_plans() -> None:
    text = words(CLAUDE / "grill" / "SKILL.md")  # the Codex text is the same: see the mirror test
    rule = between(text, "**Decided before.**", "came from.")
    for phrase in (
        "`Decisions:`",
        "`Status: done`",
        "never from its `Taken by default, not asked` section",  # those were the agent's picks
        "never from a plan that was dropped",
        "the plan's `Decided before:` line",  # a search that leaves no trace cannot be checked
        "written before duck-factory 0.6.1 may carry these keys and the (by default) mark",  # other users' plans
        "from the current folder up to the root of the repository",  # as the hook looks
        "would load for the files",  # nested rules load only when their files are read
        "Before the first round, search once",  # not again before every question
        "two plans or handoff files disagree, ask",  # neither carries a date to tell which is newer
        "Notes of your project memory, if you have one, count too",  # a decision kept only there was missed
    ):
        assert phrase in rule, phrase
    defaults = between(text, "Defaults are not hidden", "**")
    assert "even when only one question is asked" in defaults and "into the explanation before the next" in defaults
    change = between(text, "When the user changes a decision during the work", "- A defect")
    assert "`Decisions:`" in change and "acceptance criteria" in change and "Taken by default" in change
    check = between(text, "### Review of the plan by Codex", "Show the path")
    assert 'python3 -I "<plugin root>/scripts/codex_task.py" 900 "Review the plan in' in check
    assert "runs `codex exec` read-only" in check and "--write" not in check
    assert "timeout" not in check.replace("900", "")  # the script keeps the limit: no `timeout` or `gtimeout` needed


def test_the_reader_of_a_plan_in_codex_has_its_own_level() -> None:
    # Without it the sub-agent takes the level of the session: so it was in all 11 cases the logs could match.
    text = words(CODEX / "grill" / "SKILL.md")
    part = between(text, "### Review of the plan by a fresh reader", "**Claude as the reader.**")
    assert '**`fork_turns="none"`**, so that it has not seen the interview' in part
    assert '`reasoning_effort="xhigh"`, whatever the level of this session' in part


def test_review_runs_the_security_pass_only_after_the_user_says_yes() -> None:
    for skills, own in (
        # Claude asks while the other checks run; headless, at the end of the report
        (
            CLAUDE,
            (
                "AskUserQuestion",
                "is not available",
                "900 --effort <codex-level> --prompt-file .tmp/review/<run>/security.md",
            ),
        ),
        (CODEX, ('fork_turns="none"', "end of the report")),  # Offer it with the findings, before any repair.
    ):
        text = words(skills / "review" / "SKILL.md")
        part = between(text, "**Security pass - only after the user says yes.**", "**Plan check**")
        rule, brief = part.split("> Look for security vulnerabilities")
        assert rule.index("Offer it") < rule.index("On yes,"), skills  # asked first, run after the answer
        assert "once per piece of work" in rule and "not again in a repeat round" in rule, skills
        assert "Run it without a question when the user asked for it" in rule, skills
        first = "Explain first, in the reply text: what the change takes in from outside, on one real case, why it is offered"
        assert (first in rule) == (skills == CLAUDE), skills
        assert all(phrase in rule for phrase in own), skills
        brief = quoted(brief)
        assert "crosses a trust boundary" in brief and "`SECURITY.md`" in brief and "if they describe" in brief
        assert "critical, high, medium or low" in brief and "since `<base>`" in brief and "Answer in" in brief, skills
        assert "No such list: no security paths" in between(text, "- **Security paths**", "**Final review.**"), skills
        none = between(text, 'For tier "none"', "###")
        assert "only the security pass may follow" in none and "step 2" in none, skills
        questions = between(text, "End with the open questions", "## Rules")
        # one yes cannot answer two; in Claude Code a letter, so that it is not taken for the number of a finding
        assert ("each under a letter" if skills == CLAUDE else "numbered") in questions, skills
        assert "the pass runs first" not in text, skills  # the bugs are fixed by then: only the pass is asked about
        assert "the security pass, when it is offered" in questions, skills  # also when it was not asked before
    review = words(CLAUDE / "review" / "SKILL.md")
    assert "the security pass are done by a subagent" in between(review, "### When Codex is not available", "## 3.")


def test_review_fixes_confirmed_bugs_without_asking_and_asks_only_about_decisions() -> None:
    # 22.12, the owner: "why do I write 'yes, fix the bugs' on every round of a review?" In four days of two projects
    # there were 26 stops with that question: 12 needed nothing but a yes, leaving a confirmed bug was never the
    # answer, and four waited from two and a half to twenty hours. The step that fixes stands before the report, so
    # that the turn does not end on a report in between.
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        assert "without asking, and reports. " in description(skills / "review" / "SKILL.md"), skills
        assert "Told to change nothing, it only reports." in description(skills / "review" / "SKILL.md"), skills
        entry = between(text, "# Review", "## 1.")
        assert '("just check", "change nothing")' in entry and "a colleague's pull request" in entry, skills
        # 22.12, a live run: "the change is finished, review it" was read as "change nothing"
        assert "A plain request to review the change in this project" in entry and "fixes included" in entry, skills
        fixes = between(text, "## 4. Fix what was confirmed", "## 5. Report")
        for part in (
            "Fix every confirmed bug without asking whether to, in the first round and in each later one",
            "Do not stop between the rounds: say in one line what the round found and go on",
            "and so is a finding of the security pass",
            # what is still the user's
            "rules of the user or the project say to ask before fixing what a review found, the report comes first",
            "the report comes first, with that question",
            "Start when every check of the round has finished, and let no reviewer read while you edit",
            "**Decisions stay with the user.** Not yours to fix is a finding whose fix would",  # with the "not"
            "change what the product does beyond the task and the plan",
            "take back behaviour the plan did not ask for",
            "reach code outside this task, delete data or do what cannot be undone",
            "ask about these after the report; ask earlier only when nothing else can be fixed without the answer",
            "A decision that waits for the user does not hold them up",
            "After the third repeat round, when it too confirmed a bug that starts a round, stop and ask",
        ):
            assert part in fixes, (skills, part)
        report = between(text, "## 5. Report", "## Rules")
        assert "It comes when nothing is left that you fix yourself" in report, skills
        assert "Unless such a rule holds (step 4), never ask whether to fix a confirmed bug" in report, skills
        assert "What the user wants changed, and what a later security pass finds, goes through step 4" in report, (
            skills
        )
        assert "repeat rounds included, with no second simplification" in report, skills
        # the simplification needs no yes any more, and the tree can hold work of the user beside the change
        assert "touches code this task did not change" in fixes, skills
        # 22.12, live runs: with the fixes made, the agent asked about an old typo and about what it would leave itself
        assert "A finding you would leave as it is, or a trifle outside this task such as an old typo" in report, skills
        assert "Behaviour the plan did not ask for is always a question" in report, skills
        assert "needs no question either: the report names it" in report, skills
        rules = text[text.index("## Rules") :]
        assert "Until the findings are verified change nothing but files in `.tmp/`" in rules, skills
        assert "not the fixes and their tests" in rules, skills  # the clean-up before the report
        assert "Commit and push only on the user's command" in rules, skills
        for old in (
            "After the user agrees",
            "after the user's yes",
            "it changes no files",
            "It only finds",
            "A yes covers",
        ):
            assert old not in text, (skills, old)
    claude, codex = words(CLAUDE / "review" / "SKILL.md"), words(CODEX / "review" / "SKILL.md")
    # the report step says "always a question" of what the plan did not ask for: here it is none
    nothing = "fix and simplify nothing and ask about no finding, whatever a step below says: verify and report"
    assert nothing in between(claude, "# Review", "## 1.")
    assert "Skip offers, repairs and simplification. Leave reviewed files untouched." in codex
    # a review that only reports is closed with its bugs unfixed: the hook reads a count above 0 as work left
    assert "what the user declined or did not want fixed, or what is left as it is, leaves the counts" in claude
    manifest = (CODEX.parent / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
    assert "without editing" not in manifest and "fixes the confirmed bugs" in manifest
    assert "If no issue and no question remains after the closing check" in codex  # the security pass is offered last
    for readme, part, how, third, rare, cut, promise, new, extra, still in (
        (
            "README.md",
            "### Fixes without a question",
            '"Ask me before you fix what a review found."',
            "third repeat round that confirmed a bug which calls for one more",
            "A rare one is verified and fixed only when a few lines remove it",
            "its last steps, the fixes and the report, are past the cut",
            "The agent fixes a confirmed bug itself, in every round, and reports once, at the end. It asks when a fix would",
            "`review` fixes confirmed bugs without asking, in every round, and reports once, at the end",
            "take back behaviour the plan did not ask for",
            "It still asks when a fix would change",
        ),
        (
            "README.ru.md",
            "### \u0418\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0438\u044f \u0431\u0435\u0437 \u0432\u043e\u043f\u0440\u043e\u0441\u0430",
            "\u00ab\u0421\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0439 \u043c\u0435\u043d\u044f, \u043f\u0440\u0435\u0436\u0434\u0435 \u0447\u0435\u043c \u0447\u0438\u043d\u0438\u0442\u044c \u043d\u0430\u0439\u0434\u0435\u043d\u043d\u043e\u0435 \u0440\u0435\u0432\u044c\u044e\u00bb",
            "\u0442\u0440\u0435\u0442\u044c\u0435\u0433\u043e \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u043e\u0433\u043e \u043a\u0440\u0443\u0433\u0430, \u0435\u0441\u043b\u0438 \u043e\u043d \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u043b \u043e\u0448\u0438\u0431\u043a\u0443, \u0440\u0430\u0434\u0438 \u043a\u043e\u0442\u043e\u0440\u043e\u0439 \u043d\u0443\u0436\u0435\u043d \u0435\u0449\u0451 \u043e\u0434\u0438\u043d",
            "\u043f\u0435\u0440\u0435\u043f\u0440\u043e\u0432\u0435\u0440\u044f\u0435\u0442 \u0438 \u0447\u0438\u043d\u0438\u0442, \u0442\u043e\u043b\u044c\u043a\u043e \u0435\u0441\u043b\u0438 \u0445\u0432\u0430\u0442\u0430\u0435\u0442 \u043d\u0435\u0441\u043a\u043e\u043b\u044c\u043a\u0438\u0445 \u0441\u0442\u0440\u043e\u043a",
            "\u0435\u0433\u043e \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435 \u0448\u0430\u0433\u0438, \u0438\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0438\u044f \u0438 \u043e\u0442\u0447\u0451\u0442, \u043e\u0441\u0442\u0430\u044e\u0442\u0441\u044f \u0437\u0430 \u0441\u0440\u0435\u0437\u043e\u043c",
            "\u041f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0451\u043d\u043d\u0443\u044e \u043e\u0448\u0438\u0431\u043a\u0443 \u0430\u0433\u0435\u043d\u0442 \u0447\u0438\u043d\u0438\u0442 \u0441\u0430\u043c, \u0432 \u043a\u0430\u0436\u0434\u043e\u043c \u043a\u0440\u0443\u0433\u0435, \u0438 \u043e\u0442\u0447\u0438\u0442\u044b\u0432\u0430\u0435\u0442\u0441\u044f \u043e\u0434\u0438\u043d \u0440\u0430\u0437, \u0432 \u043a\u043e\u043d\u0446\u0435. \u0421\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0442 \u043e\u043d, \u0435\u0441\u043b\u0438",
            "`review` \u0447\u0438\u043d\u0438\u0442 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0451\u043d\u043d\u044b\u0435 \u043e\u0448\u0438\u0431\u043a\u0438 \u0431\u0435\u0437 \u0432\u043e\u043f\u0440\u043e\u0441\u0430, \u0432 \u043a\u0430\u0436\u0434\u043e\u043c \u043a\u0440\u0443\u0433\u0435, \u0438 \u043e\u0442\u0447\u0438\u0442\u044b\u0432\u0430\u0435\u0442\u0441\u044f \u043e\u0434\u0438\u043d \u0440\u0430\u0437, \u0432 \u043a\u043e\u043d\u0446\u0435",
            "\u0443\u0431\u0440\u0430\u043b\u043e \u0431\u044b \u0442\u043e, \u0447\u0435\u0433\u043e \u043f\u043b\u0430\u043d \u043d\u0435 \u043f\u0440\u043e\u0441\u0438\u043b",
            "\u041e\u043d \u043f\u043e-\u043f\u0440\u0435\u0436\u043d\u0435\u043c\u0443 \u0441\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0442, \u0435\u0441\u043b\u0438 \u0438\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0438\u0435",
        ),
    ):
        text = words(ROOT / readme)
        assert part in text and how in text, readme  # the way back for those who want to be asked
        for claim in (third, rare, cut, promise, extra):
            assert claim in text, (readme, claim)
        log = words(ROOT / readme.replace("README", "CHANGELOG"))
        for claim in (third, how, new, extra, still):
            assert claim in log, (readme, claim)
        for old in (
            "`review` never edits files",
            "After you agree",
            "\u043d\u0438\u043a\u043e\u0433\u0434\u0430 \u043d\u0435 \u043f\u0440\u0430\u0432\u0438\u0442 \u0444\u0430\u0439\u043b\u044b",
            "\u041f\u043e\u0441\u043b\u0435 \u0442\u0432\u043e\u0435\u0433\u043e \u0441\u043e\u0433\u043b\u0430\u0441\u0438\u044f:",
        ):
            assert old not in text, (readme, old)


def test_no_command_of_a_skill_is_split_by_a_line_break() -> None:
    # 22.12: a re-wrapped paragraph split `git ls-files -o --exclude-standard`; copied as it stood, the first half ran
    # alone and listed every ignored file. words() joins the lines, so the other tests do not see it.
    for skills in (CLAUDE, CODEX):
        for path in sorted(skills.glob("*/SKILL.md")):
            text = path.read_text(encoding="utf-8")
            assert not re.findall(r"`(?:git|python3|codex|uv) [^`\n]*\n[^`\n]*`", text), path


def test_claude_review_briefs_live_in_a_folder_of_their_own_run() -> None:
    text = words(CLAUDE / "review" / "SKILL.md")
    # one folder per review, made in step 1: the briefs of step 2 and the state of the review go to it
    assert text.count("mktemp -d") == 1 and text.index("mktemp -d") < text.index("## 2.")
    assert "The briefs go to this review's folder from step 1" in between(text, "## 2.", "**Built-in review.**")
    files = re.findall(r"--prompt-file (\S+)", text)
    assert all(f.startswith(".tmp/review/<run>/") for f in files), files
    assert ".tmp/review/<run>/group-<number>.md" in files  # a name with a space or a name like "security" is safe


def test_simplification_joins_a_fresh_list_with_the_agents_own_pass() -> None:
    # On two reviewed changes /simplify found 17 real simplifications for 65M Claude tokens and applied a change of
    # behaviour; Codex found 23 without Claude tokens, a fresh Claude agent 14, the two together 31 of 37.
    for skills, start in ((CLAUDE, "4. Simplify the change"), (CODEX, "4. Simplify the change")):
        text = words(skills / "review" / "SKILL.md")
        step = between(text, start, "5. The project's tests")
        assert "`/simplify`" not in text, skills  # not the built-in skill
        for angle in ("reuse", "simplification", "efficiency", "altitude", "rules repeated or contradicting"):
            assert angle in step, (skills, angle)
    codex = between(words(CODEX / "review" / "SKILL.md"), "4. Simplify the change", "5. The project's tests")
    assert 'fork_turns="none"' in codex and "Do not change any files" in codex  # a fresh reader lists, edits nothing
    assert "go through the diff yourself" in codex and "Without sub-agents, the step is yours alone" in codex
    for dropped in ("taste", "changes behaviour", "code this task did not change"):
        assert dropped in codex, dropped  # what the agent drops from the sub-agent's list
    claude = between(words(CLAUDE / "review" / "SKILL.md"), "4. Simplify the change", "5. The project's tests")
    assert (
        "900 --effort medium --prompt-file .tmp/review/<run>/simplify-find.md" in claude
    )  # Codex lists, changes nothing
    assert "Do not change any files" in claude and "go through the diff yourself" in claude
    for dropped in ("taste", "changes behaviour", "code this task did not change"):
        assert dropped in claude, dropped  # what the agent drops from Codex's list
    assert "Without Codex, the step is yours alone" in claude
    for skills in (CLAUDE, CODEX):
        step = between(words(skills / "review" / "SKILL.md"), "4. Simplify the change", "5. The project's tests")
        assert "before you edit" in step, skills  # its file:line numbers would move under your edits
        assert "list and your own drop taste" in step, skills  # one set of limits for both lists
        assert (
            "Do it yourself: do not start a skill or other agents" in step and "Read the project's rules first" in step
        )
    assert "without a fresh look" not in words(ROOT / "CHANGELOG.md")  # the bench's 14 was a fresh Claude agent
    simplification = between(  # up to the link to the measurement, which lives in BENCH.md
        words(ROOT / "README.md"), "the work ends once with a simplification", "(BENCH.md#simplification)"
    )
    assert (
        "instead of Codex" not in simplification and "In Codex the list comes from a fresh sub-agent" in simplification
    )


def test_readmes_name_agents_md_for_codex_and_the_project_rules() -> None:
    for readme in ("README.md", "README.ru.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        rows = [line for line in text.splitlines() if line.startswith("|")]  # the table, not a paragraph
        row = next(line for line in rows if "`Security paths`" in line and "`AGENTS.md`" in line)
        cells = row.split("|")
        assert "`CLAUDE.md`" in cells[2] and "`AGENTS.md`" in cells[3], readme  # Claude Code, then Codex
    english = words(ROOT / "README.md")
    assert "reviewer to read the project's rules" in english
    assert "as a task with the brief below for the whole change" in english  # Codex gets the brief at every tier
    assert "and the brief reaches no one" not in english
    for readme in ("README.md", "README.ru.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        security = next(line for line in text.splitlines() if line.startswith("|") and "AskUserQuestion" in line)
        headless = (
            "headless"
            if readme == "README.md"
            else "\u0431\u0435\u0437 \u0438\u043d\u0442\u0435\u0440\u0444\u0435\u0439\u0441\u0430"
        )  # the Russian words for it
        assert headless in security, readme  # then the question ends the report
        paths = between(" ".join(text.split()), "`Security paths`", ". ")
        assert "`AGENTS.md`" in paths, readme  # read from AGENTS.md when the project has no CLAUDE.md


def test_a_new_project_gets_its_documents_with_the_plan() -> None:
    # 05.12: a new bot was built in two and a half hours and no document was written until the owner asked twice
    # ("should the docs documentation not be created?"). The plan said "no README: new .md files only on request" - the
    # owner's own rule - and the docs skill had no trigger for a project that has no documents to keep true.
    for skills in (CLAUDE, CODEX):
        grill = words(skills / "grill" / "SKILL.md")
        rule = between(grill, "**A new project.**", "**With code**")
        for part in (
            # only a project the work creates, and only work with code: research in an empty folder has no review to
            # wait for, and a project that has code and no documents takes the inventory and consent of the docs setup
            "When work that changes program code creates a project, its documents are part of the work",
            "Load the `docs` skill before you write the plan",  # the plan names them: it needs the list
            'the part "A new project" of its `setup.md` names the documents',
            # setup asks these first; here the interview has settled them
            "which agents work on the project, whether other people use it, the language of the documents",
            "is settled in this interview or taken as a default",
            "Show the documents to the user as a default like any other",
        ):
            assert part in rule, (skills, part)
        if skills == CLAUDE:
            assert (
                "name them in an acceptance criterion, saying there that they are written when the review is finished"
                in rule
            )
            assert "a check of the plan during the review does not count them as missing" in rule
        else:
            assert "initial root `AGENTS.md`" in rule
            assert "remaining planned documents after review" in rule
        assert "`CLAUDE.md`" not in rule and "has no `README.md`" not in rule, skills  # no guessing from file names
        check = between(
            words(skills / "review" / "SKILL.md"), "> Compare the uncommitted changes", "say so in one line"
        )
        late = "Outside a final review, a criterion the plan says is met after the review is neither missing nor"
        assert late in quoted(check), skills  # in a final review the documents have to be there
        lines = (skills / "review" / "SKILL.md").read_text(encoding="utf-8").splitlines()
        assert all(line.startswith("> ") for line in lines if "Outside a final review, a criterion" in line), skills
        docs = skills / "docs" / "SKILL.md"
        assert "when a plan creates a new project." in description(docs) and "Also on request" in description(docs), (
            skills
        )
        assert "no documents yet" not in words(docs), skills
        assert "A new project whose plan names its documents: read `setup.md`" in words(docs), skills
        setup = (skills / "docs" / "setup.md").read_text(encoding="utf-8")
        assert "## A new project" in setup, skills  # the part the rule names
    for name in ("README.md", "README.ru.md", "CHANGELOG.md", "CHANGELOG.ru.md"):
        text = words(ROOT / name)
        assert "no documents yet" not in text and "with the plan, without" not in text, name
    readme = words(ROOT / "README.md")
    assert "has its documents in the plan" in readme and "the other documents when the review is finished" in readme
    assert "When work that changes program code creates a project, the plan takes the project's documents" in readme
    assert (
        "\u043a\u043e\u0433\u0434\u0430 \u0440\u0435\u0432\u044c\u044e \u0437\u0430\u043a\u043e\u043d\u0447\u0435\u043d\u043e"
        in words(ROOT / "README.ru.md")
    )  # "when the review is finished"
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.6.3 ", "## 0.6.2 ")
    assert "when work that changes program code creates a project" in notes


def test_review_waits_for_codex_by_the_completion_notice_and_lists_rare_cases() -> None:
    # 05.12: in one round of six the agent started three Codex tasks with "&" and "echo started" in place of "wait",
    # then waited in a loop over `pgrep -f` that matched its own command line: the reports were ready in three
    # minutes, the work went on after fourteen more, when the owner asked "what is there?".
    raw = (CLAUDE / "review" / "SKILL.md").read_text(encoding="utf-8")
    sample = raw[raw.index("**Waiting for Codex.**") : raw.index("**Reviewers per group**")]
    wait = " ".join(sample.split())
    for part in (
        "a `wait` as the last command",
        "Write the briefs before the call",
        # `timeout 0.03 sleep 3 & true & wait; echo $?` prints 0: the code of a task is kept in its own file
        "its output and then its exit code into a file of its own",
        "returns 0 whatever the tasks did",
        "treat one whose code is not 0 as that reviewer not finished",
        "when its output says so, as Codex not available",  # a limit or no login ends with a code too
        "a Claude subagent reports by its own notice",  # the call's notice is not the end of the round
        "Never wait in a loop over `pgrep`, `ps` or a file",
        "matches its own command line",
    ):
        assert part in wait, part
    assert sample.count('; echo "exit=$?" >> ') == 2 and "&\nwait\n```" in sample, sample[-300:]  # the form, verbatim
    for number in ("1", "2"):  # each task has its own brief and its own file
        out, brief = f"repeat-<round>-{number}-out.txt", f"repeat-<round>-{number}.md"
        assert sample.count(out) == 2 and sample.count(brief) == 1, number
    # the same session: 187 findings in the repeat rounds, 37 real; the agent verified every one between the rounds
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        brief = mirrored(skills, "review", "> Check the fixes just made", "Answer in")
        assert "Mark each new bug: it happens in ordinary use, or only in a rare coincidence" in brief, skills
        rare = between(text, "In a repeat round the reviewers mark", "When a round leaves")
        if skills == CLAUDE:
            assert "If two rounds in a row" not in text  # a round runs on a confirmed bug: test_claude_workflow.py
        assert "then say what has to coincide" in brief, skills
        for part in (
            # one definition of the list: with "rare ones are not verified, except..." next to a list of what is
            # verified, three review rounds in a row found a finding that fell under both
            "A finding goes to the list of rare ones only when every reviewer who reported it marked it rare",
            "it is a new bug - not a fix that did not remove its bug, not a test that does not fail without its fix",
            "and it would not lose data, money or access",
            # 22.12: the list no longer waits for the user; a cheap fix is made, the rest stands in the report
            "Of that list verify (step 3) only what a few lines would remove, and fix it once confirmed",
            "the others are limits, given in the report as not checked, a line each",
            "Every other finding is verified and fixed like those of the first round",
            "the list of rare ones",  # "this list" stood after another list
        ):
            assert part in rare, (skills, part)
        assert "Those marked rare" not in rare and "Everything else" not in rare, skills
        assert "anything you see" not in rare and "the user picks" not in rare, skills
        for dropped in ("how long each took", "leave out"):  # two extras of the first draft, dropped by the review
            assert dropped not in between(text, "## 4.", "## Rules"), (skills, dropped)
    readme = words(ROOT / "README.md")
    assert (
        "the reviewers mark each new bug" in readme
        and "is verified and fixed only when a few lines remove it" in readme
    )
    assert (
        "A finding that would lose data, money or access, is a security risk or breaks what the change is for" in readme
    )
    assert (
        "\u043f\u043e\u043c\u0435\u0447\u0430\u044e\u0442 \u043a\u0430\u0436\u0434\u0443\u044e \u043d\u043e\u0432\u0443\u044e \u043e\u0448\u0438\u0431\u043a\u0443"
        in words(ROOT / "README.ru.md")
    )  # "mark each new bug"
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.6.3 ", "## 0.6.2 ")
    for claim in (
        "not verified, for you to pick what to fix",
        "is verified whatever its mark",
        "each writing its output and exit code to its own file",
    ):
        assert claim in notes, claim


def test_the_script_counts_the_change_and_the_review_keeps_its_state_on_disk() -> None:
    # 09.12, two audits by Anthropic's prompt-audit and harness-audit: the tier was arithmetic done by the model; step 1
    # failed in a repository with no commit, which grill now starts itself; the round of a review lived in the context.
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        first = between(text, "## 1. Measure the change", "**Final review.**")
        # 09.12, four review rounds: a script that parsed the project's lists itself broke on every new way to write
        # one. The lists are written for people, so the agent reads them and passes the paths; git matches them.
        command = "python3 -I \"<plugin root>/scripts/review_measure.py\" --critical '<path>' --security '<path>'"
        assert command in first and "--agent" not in text, skills
        assert "pass each path or glob to the script as `--critical '<path>'`, in the order of the list" in first
        assert "git reads them as the lines of a `.gitignore`" in first, skills
        assert "pass each to the script as `--security '<path>'`" in first, skills
        assert "none where the project has no such list" in first, skills
        assert "two folders above this file" in first, skills
        assert "its list is yours to check" in first, skills  # a file named by chance, a new file of another task
        assert "unless nothing else changed in the file" in first, skills  # the indentation rule, in words
        assert "without the lines whose only change is whitespace" in first, skills  # what `git diff -w` leaves out
        # the last rule of the skill compares the tree with it; a new folder must not fold into one line
        snapshot = "git status --short --untracked-files=all --ignored=matching"  # new folders in full, caches too
        raw = (skills / "review" / "SKILL.md").read_text(encoding="utf-8")
        # the folder is made first: the snapshot is saved into it, and step 2 writes its briefs there
        folder = "mkdir -p .tmp/review && mktemp -d .tmp/review/XXXXXX"
        # commands of the block, in this order, and the snapshot saved by the command itself, not by a later step
        assert f"\n{folder}\n{snapshot} | tee .tmp/review/<run>/status-before.txt\n{command}\n" in raw, skills
        # step 2 runs its commands from the root, so the folder must be made there
        assert "Run them from the repository root, one after another" in first, skills
        assert text.count("mktemp -d") == 1, skills  # one folder per review, whatever step looks for it
        assert f"compare `{snapshot}` with the one from step 1" in text, skills
        assert "as `status-before.txt` in the review's folder" in first, skills  # a compaction loses what is only kept
        assert "the saved `status-before.txt`" in text[text.index("## Rules") :], skills
        assert "a file you take out neither counts nor touches a critical path" in first, skills
        final = between(text, "**Final review.**", "| Tier |")
        assert "In a repository with no commit yet there is nothing to compare branches by" in final, skills
        assert "the base is the empty tree the script prints" in final, skills
        simplify = between(text, "4. Simplify the change", "5. The project's tests")
        assert "say so in the first line of your answer. Report only changes that keep behaviour" in simplify, skills
        assert "`--not-code <path>` or `--code <path>`, and it counts again" in first, skills
        # `git diff -M` pairs the two names only when most of the content stayed
        renamed = "A renamed file counts by its edits when git sees the rename: it knows the new name (`git mv`, `git add`) and most of the content stayed"
        assert renamed in first and "else it is a deleted file and a new one" in first, skills
        assert "whatever folder they lie in" in first, skills
        assert "a code or test file names by its whole name" in first, skills
        assert "use the base the script prints wherever a command below says `HEAD` or `<base>`" in first, skills
        assert "The rest needs judgement and stays with you" in first and "**Call sites**" in first, skills
        for gone in ("git diff HEAD --numstat", "git ls-files -o --exclude-standard # new files"):
            assert gone not in first, (skills, gone)
        assert "with the script's `--base <base>`" in between(text, "**Final review.**", "| Tier |"), skills
        assert "the base the script printed" in between(text, "## 2.", "## 3."), skills
        state = between(text, "**The state of the review**", "names the state files still active")
        for part in (
            "`.tmp/review/<run>/state.md`",
            # 09.12, a replay after a compaction: the agent went to look for the groups and the base, which the file lacked
            "the round's number, the base and the groups, the fixed places",
            # in Claude Code one list by number holds the open and the closed ones, each with the user's decision
            "all the findings by their numbers, open and closed"
            if skills == CLAUDE
            else "a list of all finding numbers, short titles, locations, statuses and user decisions, including closed",
            "the reviewers that did not finish",
            "After a compaction, and whenever you are not sure which round this is, read it first",
            # the review of 09.12: by the file's age a finished review came back for a day and a waiting one was lost
            "a first line `Status: active`",
            # the review of 09.12: a clean repeat round is not the end, the two closing steps follow it
            "Change the line to `Status: done` when no step of the review is left, and not before",
            "the closing steps 4 and 5 below are part of it",
            "and so are the user's answers",
            "Write it when a round is verified, when its bugs are fixed, and before the report",
            "the turn ends with the report - and after the user's answer" if skills == CLAUDE else "after each reply",
            "in the review's folder from step 1",
        ):
            assert part in state, (skills, part)
        # a reviewer that could not do the task says so first: a missing file or a failed command read as "no findings"
        broken = "If you cannot do this as written - a file is missing, a command fails, a tool you need is not there"
        briefs = quoted(text)
        # the group, security, plan check and repeat briefs, and the brief that lists simplifications
        assert briefs.count(broken + " - say so in the first line of your answer.") == 5, (skills, briefs.count(broken))
        assert "What the plan asks for and the change lacks is a bug here" in text, skills
        check = between(text, "> Compare the uncommitted changes", "## 3." if skills == CODEX else "### When Codex")
        assert "Answer in <the user's language>" in check, skills
    claude = words(CLAUDE / "review" / "SKILL.md")
    assert "repeat-<round>-<group number>.md" in claude and "repeat-<group number>.md" not in claude
    # 18.12: the adversarial review is a brief that reads `git diff <base>`, the empty tree before the first commit
    assert "--scope working-tree" not in claude
    for name in ("README.md", "README.ru.md"):
        adjusting = (ROOT / name).read_text(encoding="utf-8")
        assert "`LIGHT_LINES`, `LIGHT_FILES`, `ENHANCED_FILES`" in adjusting, name  # the thresholds live in the script
        row = next(
            line for line in adjusting.splitlines() if line.startswith("| `SessionStart`") and "state.md" in line
        )
        assert (
            "`Status: active` at its top" in row
            or "`Status: active` \u0432 \u043d\u0430\u0447\u0430\u043b\u0435" in row
        ), name  # how the hook finds a review
        assert "within a day" not in adjusting, name
        english = name == "README.md"
        flat = " ".join(adjusting.split())
        before = next(line for line in adjusting.splitlines() if line.startswith("| `PreCompact`"))
        assert (
            "the newest three reviews in progress"
            if english
            else "\u0442\u0440\u0451\u0445 \u043d\u043e\u0432\u0435\u0439\u0448\u0438\u0445 \u0438\u0434\u0443\u0449\u0438\u0445 \u0440\u0435\u0432\u044c\u044e"
        ) in before, name
        assert (
            "when git sees the rename: it knows the new name (`git mv`, `git add`) and most of the content stayed"
            if english
            else "\u043a\u043e\u0433\u0434\u0430 git \u0432\u0438\u0434\u0438\u0442 \u043f\u0435\u0440\u0435\u0438\u043c\u0435\u043d\u043e\u0432\u0430\u043d\u0438\u0435: \u0437\u043d\u0430\u0435\u0442 \u043d\u043e\u0432\u043e\u0435 \u0438\u043c\u044f (`git mv`, `git add`), \u0438 \u0431\u043e\u043b\u044c\u0448\u0430\u044f \u0447\u0430\u0441\u0442\u044c \u0441\u043e\u0434\u0435\u0440\u0436\u0438\u043c\u043e\u0433\u043e \u043e\u0441\u0442\u0430\u043b\u0430\u0441\u044c"
        ) in flat, name
        assert "`billing/`, `*.sql`, `src/**/auth.py`" in flat, name  # a path or a glob, in any form of list
        assert (
            "one path or glob per line" not in flat
            and "\u043f\u043e \u043e\u0434\u043d\u043e\u043c\u0443 \u043f\u0443\u0442\u0438 \u0438\u043b\u0438 \u0448\u0430\u0431\u043b\u043e\u043d\u0443 \u043d\u0430 \u0441\u0442\u0440\u043e\u043a\u0443"
            not in flat
        ), name
        # the groups and the tier are the script's own arithmetic
        assert (
            "takes the lines and the files from git and reads no file itself"
            if english
            else "\u0421\u0442\u0440\u043e\u043a\u0438 \u0438 \u0444\u0430\u0439\u043b\u044b \u0441\u043a\u0440\u0438\u043f\u0442 \u0431\u0435\u0440\u0451\u0442 \u0443 git \u0438 \u0441\u0430\u043c \u0444\u0430\u0439\u043b\u043e\u0432 \u043d\u0435 \u0447\u0438\u0442\u0430\u0435\u0442"
        ) in flat, name
        log = " ".join((ROOT / name.replace("README", "CHANGELOG")).read_text(encoding="utf-8").split())
        assert (
            "takes the lines and the files from git (a new symbolic link it counts itself, as one line); the agent reads"
            if english
            else "\u0421\u0442\u0440\u043e\u043a\u0438 \u0438 \u0444\u0430\u0439\u043b\u044b \u0441\u043a\u0440\u0438\u043f\u0442 \u0431\u0435\u0440\u0451\u0442 \u0443 git (\u043d\u043e\u0432\u0443\u044e \u0441\u0438\u043c\u0432\u043e\u043b\u0438\u0447\u0435\u0441\u043a\u0443\u044e \u0441\u0441\u044b\u043b\u043a\u0443 \u0441\u0447\u0438\u0442\u0430\u0435\u0442 \u0441\u0430\u043c, \u043e\u0434\u043d\u043e\u0439 \u0441\u0442\u0440\u043e\u043a\u043e\u0439); \u0441\u043f\u0438\u0441\u043a\u0438"
        ) in log, name
        # git is not asked about a new link: `git diff --no-index` follows a link to a folder
        assert (
            "a new symbolic link alone it counts itself, as one line, the way git counts a link it tracks"
            if english
            else "\u0442\u043e\u043b\u044c\u043a\u043e \u043d\u043e\u0432\u0443\u044e \u0441\u0438\u043c\u0432\u043e\u043b\u0438\u0447\u0435\u0441\u043a\u0443\u044e \u0441\u0441\u044b\u043b\u043a\u0443 \u043e\u043d \u0441\u0447\u0438\u0442\u0430\u0435\u0442 \u0441\u0430\u043c, \u043e\u0434\u043d\u043e\u0439 \u0441\u0442\u0440\u043e\u043a\u043e\u0439, \u043a\u0430\u043a git \u0441\u0447\u0438\u0442\u0430\u0435\u0442 \u043e\u0442\u0441\u043b\u0435\u0436\u0438\u0432\u0430\u0435\u043c\u0443\u044e"
        ) in flat, name
        assert (
            "passes the paths to the script"
            if english
            else "\u043f\u0435\u0440\u0435\u0434\u0430\u0451\u0442 \u043f\u0443\u0442\u0438 \u0441\u043a\u0440\u0438\u043f\u0442\u0443"
        ) in log, name
        # the sentence before it ends with a full stop in both languages, and the hook names three reviews at most
        starts = (
            "it. A review in progress - the newest three"
            if name == "README.md"
            else "\u043f\u043e \u043d\u0435\u043c\u0443. \u0418\u0434\u0443\u0449\u0435\u0435 \u0440\u0435\u0432\u044c\u044e \u2014 \u0442\u0440\u0438 \u043d\u043e\u0432\u0435\u0439\u0448\u0438\u0445"
        )
        assert starts in row, name
        told = (
            "the agent reads both lists and passes the paths to the script"
            if name == "README.md"
            else "\u0430\u0433\u0435\u043d\u0442 \u0447\u0438\u0442\u0430\u0435\u0442 \u043e\u0431\u0430 \u0441\u043f\u0438\u0441\u043a\u0430 \u0438 \u043f\u0435\u0440\u0435\u0434\u0430\u0451\u0442 \u043f\u0443\u0442\u0438 \u0441\u043a\u0440\u0438\u043f\u0442\u0443"
        )
        assert told in " ".join(adjusting.split()), name  # the lists are written for people, in any form
        assert "--scope working-tree" not in adjusting, name  # 18.12: the adversarial review reads `git diff <base>`
    assert "whose whole change is whitespace is counted in full" in words(ROOT / "README.md")
    assert "the last line the script prints" in words(ROOT / "README.md")
    # `git diff -w` counts the `if`, and in a language with braces the closing line too
    assert "wrapping a block in an `if` in Python is one line" in words(ROOT / "README.md")
    assert (
        "\u043e\u0431\u0451\u0440\u0442\u043a\u0430 \u0431\u043b\u043e\u043a\u0430 \u0432 `if` \u0432 Python \u2014 \u044d\u0442\u043e \u043e\u0434\u043d\u0430 \u0441\u0442\u0440\u043e\u043a\u0430"
        in words(ROOT / "README.ru.md")
    )
    russian = (ROOT / "README.ru.md").read_text(encoding="utf-8")
    for kept in (
        "\u043f\u0440\u043e\u0431\u0435\u043b\u044b, \u0441\u0447\u0438\u0442\u0430\u0435\u0442\u0441\u044f \u0446\u0435\u043b\u0438\u043a\u043e\u043c",
        "\u0432 \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0435\u0439 \u0441\u0442\u0440\u043e\u043a\u0435 \u0432\u044b\u0432\u043e\u0434\u0430 \u0441\u043a\u0440\u0438\u043f\u0442\u0430",
        "\u044d\u0442\u043e \u043e\u0434\u043d\u0430 \u0441\u0442\u0440\u043e\u043a\u0430",
    ):  # counted in full; the last line the script prints; one line for an `if`
        assert kept in " ".join(russian.split()), kept
    assert (
        "\u0432 \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435 \u0441\u0443\u0442\u043a\u0438" not in russian
    )  # "changed within the last day"


def test_the_skills_say_what_the_hooks_and_claude_code_do() -> None:
    script = importlib.util.spec_from_file_location("context_hooks", HOOK)
    assert script and script.loader
    hooks = importlib.util.module_from_spec(script)
    script.loader.exec_module(hooks)
    grill = words(CLAUDE / "grill" / "SKILL.md")
    back = between(grill, "The plugin's hook names the active plans", "keeps coming back")
    assert "every active plan" not in grill  # the hook never did that
    assert f"up to {('zero', 'one', 'two', 'three')[hooks.MAX_FILES]}, the newest first" in back
    assert (
        f"changed in the last {('zero', 'one', 'two', 'three')[hooks.LEFT_AFTER]} days comes back in full when it fits"
        in back
    )
    assert "an older or a longer one by its path" in back and "when a session starts, by their paths" in back
    assert hooks.LIMIT < 10000  # "when it fits": the limit of a hook's output
    for skills in (CLAUDE, CODEX):
        docs = words(skills / "docs" / "SKILL.md")
        # code.claude.com/docs/en/memory, 09.12: AGENTS.md loads only with no CLAUDE.md or CLAUDE.local.md around
        assert "With no `CLAUDE.md` and no `CLAUDE.local.md` in the working folder or above it" in docs, skills
        assert "Claude Code by default loads the project's `AGENTS.md` in their place" in docs, skills
        grill = words(skills / "grill" / "SKILL.md")
        # 09.12, the owner: "the agent gives figures as if it were a person - three days, and it is done in an hour"
        scope = between(grill, "**Settle what to do before how.**", "## Load the skills")
        assert "an hour, a day" not in scope, skills
        assert "how large it is in what it touches" in scope and "not in hours or days" in scope, skills
        work = grill[grill.index("## Working by the plan") :]
        way = "What a reviewer reports, the check against the plan included, goes the way of the `review` skill: "
        assert way + "verified first, then fixed without asking or, when it is a decision, put to the user." in work
        assert "A finding that is a fact you got wrong, correct in the plan and say so" in grill, skills
    codex = words(CODEX / "grill" / "SKILL.md")
    assert "Answer in <the user's language>" in quoted(between(codex, "> Review the plan in", "Report its findings"))


def test_a_repeat_checks_only_the_fixes_and_simplify_runs_once() -> None:
    for skills in (CLAUDE, CODEX):  # what differs between the versions; the shared paragraphs: the mirror test
        text = words(skills / "review" / "SKILL.md")
        fixes = between(text, "## 4.", "## 5.")
        assert "in one group" in fixes and "where something was fixed" in fixes, skills
        assert "outside the change" in fixes and "number 1" in fixes, skills  # every fixed place has a reviewer
        assert "its text before and after" in fixes, skills  # what a check of a simplification needs
        rows = (skills / "review" / "SKILL.md").read_text(encoding="utf-8").splitlines()
        assert "repeat brief" in next(line for line in rows if line.startswith("| repeat |")), skills
    text = words(CLAUDE / "review" / "SKILL.md")
    fixes = between(text, "## 4.", "## 5.")
    for phrase in (
        "list of the fixed places",  # the agent knows them; a git snapshot missed new files
        "the places step 3 named that belong to this task; anywhere else it is a decision",
        "tests of the module",
        "full test suite once",  # one full run per round
        "once for the whole work",  # simplify at the end only
        "nothing left to fix",
        "After the third repeat round",
        "real bugs each round brought",
    ):
        assert phrase in fixes, phrase
    verify = between(text, "## 3.", "## 4.")
    assert "where the same logic repeats" in verify and "name those places with the finding" in verify
    brief = mirrored(CLAUDE, "review", "> Check the fixes just made", "Answer in")
    assert "Do not review the rest of the change again" in brief and "the code that calls it" in brief
    assert "would fail without it" in brief and "the files they point to" in brief
    assert "behaviour stayed the same" in brief  # a simplification has no bug to remove
    repeat = between(fixes, "3. A **repeat**", "When a round leaves")
    assert "repeat-<round>-<group number>.md" in repeat and "in the background" in repeat  # one file per group
    assert (
        "900 --effort medium --prompt-file .tmp/review/<run>/simplify.md" in fixes
    )  # never the brief on the command line
    assert "a Claude subagent with a fresh context" in between(fixes, "5. The project's tests", "The repeat brief")
    assert "same reviewers per group" not in text  # no full review of every group after a fix
    codex = between(words(CODEX / "review" / "SKILL.md"), "## 4.", "## 5.")
    assert codex.count('fork_turns="none"') >= 2  # every sub-agent of the step reads without the conversation


def test_grill_asks_to_commit_finished_work_before_a_new_task() -> None:
    rule = mirrored(CLAUDE, "grill", "**Finished work first.**", "commit after leaving it.")  # Codex: the mirror test
    assert "`git status`" in rule and "`Status: done`" in rule and "only on the user's command" in rule
    assert "also when the interview is skipped" in rule and "in a git repository" in rule and "plan mode" in rule


def changelog_entries(text: str) -> list[tuple[str, str]]:
    """Each entry of a changelog as (heading, body)."""
    parts = re.split(r"^## ", text, flags=re.MULTILINE)[1:]
    return [(part.split("\n", 1)[0], part.split("\n", 1)[1]) for part in parts]


def changelog_check(english: str, russian: str, versions: list[str], marketplace: str) -> None:
    entries = changelog_entries(english)
    assert [h for h, _ in entries] == [h for h, _ in changelog_entries(russian)]  # same versions and dates
    for heading, body in entries + changelog_entries(russian):
        assert re.fullmatch(r"\d+\.\d+\.\d+ - \d{4}-\d{2}-\d{2}", heading), heading
        assert "\n- " in "\n" + body, heading  # an entry says what changed
    listed = [h.split(" ")[0] for h, _ in entries]
    assert all(version in listed for version in versions), versions  # each plugin's version has its entry
    newest = max(versions, key=lambda v: tuple(int(n) for n in v.split(".")))
    assert listed[0] == newest, listed[0]  # on top; one plugin may stay behind, as in 0.2.1
    assert marketplace == versions[0], marketplace  # the Claude Code marketplace lists the Claude Code plugin


def test_the_changelog_has_the_version_of_both_plugins_in_both_languages() -> None:
    manifests = (CLAUDE.parent / ".claude-plugin" / "plugin.json", CODEX.parent / ".codex-plugin" / "plugin.json")
    versions = [json.loads(m.read_text(encoding="utf-8"))["version"] for m in manifests]
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    english, russian = ((ROOT / n).read_text(encoding="utf-8") for n in ("CHANGELOG.md", "CHANGELOG.ru.md"))
    changelog_check(english, russian, versions, market["plugins"][0]["version"])


def test_review_counts_no_asset_as_code() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "review" / "SKILL.md")
        lines = between(text, "- **Code lines**", "- **Text data the code reads is code.**")
        assert "an asset is not code even when the program loads it" in lines, skills
        # A binary that runs is code: a `.wasm`, or a script git shows as binary because it is saved in UTF-16.
        assert "Any other binary file is a code file with no lines" in lines, skills
        # A binary code file alone has no lines, and must not stop the review at "none".
        assert "| none | no code file changed |" in text, skills
    measure = (CLAUDE.parent / "scripts" / "review_measure.py").read_text(encoding="utf-8")
    for suffix in (".svg", ".png", ".woff2", ".mp4", ".zip", ".pdf"):  # the kinds the skill used to list in words
        assert f'"{suffix}"' in measure, suffix


def test_grill_answers_a_question_of_the_user_before_asking_again() -> None:
    # 03.12, 4 times of 4: the user answered the dialog with a question and got the same dialog back, the answer packed
    # into the question or left in the agent's reasoning after a git log. On short replays the rule held 20 of 20; in
    # the long session it was lost: the rule stands on its own, under its own name, and says where the answer goes.
    for skills in (CLAUDE, CODEX):
        raw = (skills / "grill" / "SKILL.md").read_text(encoding="utf-8")
        text = words(skills / "grill" / "SKILL.md")
        for part in ("**One topic at a time.**", "**The explanation.**", "**The question.**"):
            assert part in text, (skills, part)
        rule = between(text, "**When the user answers with a question.**", "**")
        assert "is never a choice" in rule, skills
        assert "First answer what they asked, in your reply text" in rule, skills
        assert "with what you looked up if you had to look" in rule, skills
        assert "not in your reasoning" in rule and "not folded into the wording of the next question" in rule, skills
        assert "whether this changes your recommendation" in rule, skills
        order = ("First answer", "whether this changes your recommendation", "ask the same question again")
        assert [rule.index(step) for step in order] == sorted(rule.index(step) for step in order), skills
        # the interview rules come in short parts: a paragraph of 23 lines buried this one
        section = raw[raw.index("**One topic at a time.**") : raw.index("**The way out.**")]
        longest = max(len(part.strip().splitlines()) for part in section.split("\n\n"))
        assert longest <= 12, (skills, longest)


def test_grill_ends_the_turn_after_answering_a_question_of_the_user() -> None:
    # 21.12, a long session: the user typed "I do not follow" into the dialog twice; the agent explained once, then
    # opened the same dialog twice with no text at all, the explanation moved into the question. The rule above was in
    # the context, brought back after each of 8 compactions. In real sessions since 6 December, after a question typed
    # into a dialog the next dialog came with no text in 8 cases of 22. The reviews of 21 and 22 December found the
    # rule "end the turn" in conflict, place by place, with every rule that puts a question, a plan or a report at the
    # end of a turn, and with a choice made together with a question: one rule that outranks them replaced the
    # exceptions, and the texts are pinned whole, since a check of single phrases let reworded rules through.
    rule = '**When the user answers with a question.** An answer that asks something of its own, or says the user does not follow, is never a choice. First answer what they asked, in your reply text, with what you looked up if you had to look - not in your reasoning, where the user does not see it, and not folded into the wording of the next question. When they did not follow, explain again in other words and with another example. Then say in one line whether this changes your recommendation and what a "yes" takes, and end the turn with that answer as the last thing you write: ask nothing more, this question or another, until their next message - a turn that a hook or a background task starts is no message of theirs. This outranks every other rule of this skill that would ask something in that turn or put a question, a plan or a report at its end. Their next message is the choice; one that asks again or says they still do not follow is answered the same way, and only for one meant as an answer whose choice you cannot tell, ask the same question again.'
    work = "When the same turn also reports work done, the report comes first, as its own rules have it, and the explanation follows apart from it, right above the question: inside a report it is read as more of the report."
    review = 'When the user answers any question of this skill with a question or says they do not follow, answer it or explain again in other words and with another example, in your reply text, say whether it changes your proposal and what a "yes" takes, and end the turn with that answer as the last thing you write: ask nothing more until their next message - a turn that a hook or a background task starts is no message of theirs. This outranks every other rule of this skill that would ask something in that turn or put a question or a report at its end. Their next message is the choice; one that asks again or says they still do not follow is answered the same way, and only one meant as an answer whose choice you cannot tell brings the question again. When the report and the question share a turn, the explanation stands after the report, apart from it, right above the question.'
    wait = "Apply the user's reply and continue in the same turn; only a reply to the pending question that asks about it or says they do not follow ends it, as {how} says."
    gone = (
        "except in a turn that answers a question the user asked back",
        "none in a turn that answers a question the user asked back",
        "meanwhile - except",
        "with no choice in it",
        "asks something besides",
        "asks besides",
        "A hook that continues the turn",
        "each question by name",
    )
    for skills in (CLAUDE, CODEX):
        grill = words(skills / "grill" / "SKILL.md")
        end = "the same question again."
        assert between(grill, "**When the user answers with a question.**", end) + end == rule, skills
        assert work in grill, skills
        assert review in words(skills / "review" / "SKILL.md"), skills
        for skill in ("grill", "review"):
            text = words(skills / skill / "SKILL.md")
            for phrase in gone:
                assert phrase not in text, (skills, skill, phrase)
    ask = between(words(CODEX / "grill" / "SKILL.md"), "**How to ask.**", "**The way out.**")
    assert wait.format(how='"When the user answers with a question"') in ask
    waiting = between(
        words(CODEX / "review" / "SKILL.md"), "After a successful asynchronous send", "Never infer approval"
    )
    assert wait.format(how="the end of this step") in waiting
    readme, readme_ru = words(ROOT / "README.md"), words(ROOT / "README.ru.md")
    for phrase in (
        'If you answer with a question or say you do not follow, the agent answers it in text, says whether that changes its recommendation and what a "yes" takes, and ends the turn with that answer: until your next message it asks nothing, and a turn that a hook or a finished background task starts does not count as your message. Your next message is the choice: another question or "I still do not follow" is answered the same way, and the question comes again only when your answer to it leaves the choice unclear.',
        "When Codex can receive a reply during a turn, `grill` and `review` wait for it and continue in that turn; only a reply to the pending question that asks about it or says you do not follow ends the turn, with the answer.",
        'If the session cannot wait, the final message lists the questions still open, except after a question you asked back or an "I do not follow".',
        "the report comes first and the explanation stands apart from it, right above the question.",
    ):
        assert phrase in readme, phrase
    for phrase in (
        "\u0415\u0441\u043b\u0438 \u0442\u044b \u043e\u0442\u0432\u0435\u0442\u0438\u043b \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u043c \u0438\u043b\u0438 \u043d\u0430\u043f\u0438\u0441\u0430\u043b, \u0447\u0442\u043e \u043d\u0435 \u043f\u043e\u043d\u044f\u043b, \u0430\u0433\u0435\u043d\u0442 \u043e\u0442\u0432\u0435\u0447\u0430\u0435\u0442 \u0442\u0435\u043a\u0441\u0442\u043e\u043c, \u0433\u043e\u0432\u043e\u0440\u0438\u0442, \u043c\u0435\u043d\u044f\u0435\u0442 \u043b\u0438 \u044d\u0442\u043e \u0435\u0433\u043e \u0440\u0435\u043a\u043e\u043c\u0435\u043d\u0434\u0430\u0446\u0438\u044e \u0438 \u0447\u0442\u043e \u043f\u0440\u0438\u043c\u0435\u0442 «\u0434\u0430», \u0438 \u0437\u0430\u043a\u0430\u043d\u0447\u0438\u0432\u0430\u0435\u0442 \u0445\u043e\u0434 \u044d\u0442\u0438\u043c \u043e\u0442\u0432\u0435\u0442\u043e\u043c: \u0434\u043e \u0442\u0432\u043e\u0435\u0433\u043e \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0435\u0433\u043e \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u044f \u043e\u043d \u043d\u0438 \u043e \u0447\u0451\u043c \u043d\u0435 \u0441\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0442, \u0430 \u0445\u043e\u0434, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u043d\u0430\u0447\u0430\u043b\u0438 \u0445\u0443\u043a \u0438\u043b\u0438 \u0437\u0430\u043a\u043e\u043d\u0447\u0438\u0432\u0448\u0430\u044f\u0441\u044f \u0444\u043e\u043d\u043e\u0432\u0430\u044f \u0437\u0430\u0434\u0430\u0447\u0430, \u0442\u0432\u043e\u0438\u043c \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0435\u043c \u043d\u0435 \u0441\u0447\u0438\u0442\u0430\u0435\u0442\u0441\u044f. \u0412\u044b\u0431\u043e\u0440 — \u0442\u0432\u043e\u0451 \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0435\u0435 \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0435: \u043d\u0430 \u043d\u043e\u0432\u044b\u0439 \u0432\u043e\u043f\u0440\u043e\u0441 \u0438\u043b\u0438 «\u0432\u0441\u0451 \u0440\u0430\u0432\u043d\u043e \u043d\u0435 \u043f\u043e\u043d\u044f\u043b» \u0430\u0433\u0435\u043d\u0442 \u043e\u0442\u0432\u0435\u0447\u0430\u0435\u0442 \u0442\u0430\u043a \u0436\u0435, \u0430 \u0442\u043e\u0442 \u0436\u0435 \u0432\u043e\u043f\u0440\u043e\u0441 \u0437\u0430\u0434\u0430\u0451\u0442 \u0441\u043d\u043e\u0432\u0430, \u0442\u043e\u043b\u044c\u043a\u043e \u0435\u0441\u043b\u0438 \u0438\u0437 \u043e\u0442\u0432\u0435\u0442\u0430 \u043d\u0430 \u043d\u0435\u0433\u043e \u043d\u0435 \u044f\u0441\u043d\u043e, \u043a\u0430\u043a\u043e\u0439 \u0432\u044b\u0431\u043e\u0440 \u0441\u0434\u0435\u043b\u0430\u043d.",
        "\u0415\u0441\u043b\u0438 Codex \u043c\u043e\u0436\u0435\u0442 \u043f\u0440\u0438\u043d\u044f\u0442\u044c \u043e\u0442\u0432\u0435\u0442 \u0432\u043e \u0432\u0440\u0435\u043c\u044f \u0440\u0430\u0431\u043e\u0442\u044b, `grill` \u0438 `review` \u0434\u043e\u0436\u0438\u0434\u0430\u044e\u0442\u0441\u044f \u0435\u0433\u043e \u0438 \u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0430\u044e\u0442 \u0432 \u0442\u043e\u043c \u0436\u0435 \u0445\u043e\u0434\u0435; \u0445\u043e\u0434 \u0437\u0430\u043a\u0430\u043d\u0447\u0438\u0432\u0430\u0435\u0442\u0441\u044f \u0442\u043e\u043b\u044c\u043a\u043e \u043d\u0430 \u043e\u0442\u0432\u0435\u0442\u0435 \u043d\u0430 \u043e\u0436\u0438\u0434\u0430\u0435\u043c\u044b\u0439 \u0432\u043e\u043f\u0440\u043e\u0441, \u0433\u0434\u0435 \u0442\u044b \u0441\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0448\u044c \u043e \u043d\u0451\u043c \u0438\u043b\u0438 \u043f\u0438\u0448\u0435\u0448\u044c «\u043d\u0435 \u043f\u043e\u043d\u044f\u043b», — \u0430\u0433\u0435\u043d\u0442 \u043e\u0442\u0432\u0435\u0447\u0430\u0435\u0442 \u0442\u0435\u043a\u0441\u0442\u043e\u043c.",
        "\u0415\u0441\u043b\u0438 \u0436\u0434\u0430\u0442\u044c \u0432 \u0442\u0435\u043a\u0443\u0449\u0435\u043c \u0445\u043e\u0434\u0435 \u043d\u0435\u043b\u044c\u0437\u044f, \u0430\u0433\u0435\u043d\u0442 \u043e\u0441\u0442\u0430\u0432\u043b\u044f\u0435\u0442 \u043e\u0442\u043a\u0440\u044b\u0442\u044b\u0435 \u0432\u043e\u043f\u0440\u043e\u0441\u044b \u0432 \u0438\u0442\u043e\u0433\u043e\u0432\u043e\u043c \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0438, \u043a\u0440\u043e\u043c\u0435 \u0445\u043e\u0434\u0430 \u0441 \u043e\u0442\u0432\u0435\u0442\u043e\u043c \u043d\u0430 \u0442\u0432\u043e\u0439 \u0432\u0441\u0442\u0440\u0435\u0447\u043d\u044b\u0439 \u0432\u043e\u043f\u0440\u043e\u0441 \u0438\u043b\u0438 «\u043d\u0435 \u043f\u043e\u043d\u044f\u043b».",
        "\u0441\u043d\u0430\u0447\u0430\u043b\u0430 \u0438\u0434\u0451\u0442 \u043e\u0442\u0447\u0451\u0442, \u0430 \u043e\u0431\u044a\u044f\u0441\u043d\u0435\u043d\u0438\u0435 — \u043e\u0442\u0434\u0435\u043b\u044c\u043d\u043e \u043e\u0442 \u043d\u0435\u0433\u043e, \u043f\u0440\u044f\u043c\u043e \u043d\u0430\u0434 \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u043c.",
    ):
        assert phrase in readme_ru, phrase
    for text in (readme, readme_ru):
        for phrase in gone + (
            "only a message that is neither",
            "\u043d\u0438 \u0442\u043e \u043d\u0438 \u0434\u0440\u0443\u0433\u043e\u0435",
        ):
            assert phrase not in text, phrase
    for name, entry in (
        (
            "CHANGELOG.md",
            '- `grill` and `review`: when you answer a question with a question of your own or say you do not follow, the agent answers in text, says whether its recommendation changes and what a "yes" takes, and ends the turn with that answer. Until your next message it asks nothing, and a turn that a hook or a background task starts does not count as your message; this rule outranks the ones that put a question, a plan or a report at the end of a turn. It no longer asks the same question again in that turn; another question or "I still do not follow" is answered the same way. In Codex, of the replies that come during a turn, only such a reply to the pending question ends it. In real sessions since 6 December, after a question typed into the dialog the next dialog came with no text in 8 cases of 22. - `grill` and `review`: a question asked during the work no longer hides inside a report of the work: the report comes first, the explanation apart from it, right above the question.',
        ),
        (
            "CHANGELOG.ru.md",
            "- `grill` \u0438 `review`: \u0435\u0441\u043b\u0438 \u0442\u044b \u043e\u0442\u0432\u0435\u0442\u0438\u043b \u043d\u0430 \u0432\u043e\u043f\u0440\u043e\u0441 \u0441\u0432\u043e\u0438\u043c \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u043c \u0438\u043b\u0438 \u043d\u0430\u043f\u0438\u0441\u0430\u043b, \u0447\u0442\u043e \u043d\u0435 \u043f\u043e\u043d\u044f\u043b, \u0430\u0433\u0435\u043d\u0442 \u043e\u0442\u0432\u0435\u0447\u0430\u0435\u0442 \u0442\u0435\u043a\u0441\u0442\u043e\u043c, \u0433\u043e\u0432\u043e\u0440\u0438\u0442, \u043c\u0435\u043d\u044f\u0435\u0442\u0441\u044f \u043b\u0438 \u0440\u0435\u043a\u043e\u043c\u0435\u043d\u0434\u0430\u0446\u0438\u044f \u0438 \u0447\u0442\u043e \u043f\u0440\u0438\u043c\u0435\u0442 «\u0434\u0430», \u0438 \u0437\u0430\u043a\u0430\u043d\u0447\u0438\u0432\u0430\u0435\u0442 \u0445\u043e\u0434 \u044d\u0442\u0438\u043c \u043e\u0442\u0432\u0435\u0442\u043e\u043c. \u0414\u043e \u0442\u0432\u043e\u0435\u0433\u043e \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0435\u0433\u043e \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u044f \u043e\u043d \u043d\u0438 \u043e \u0447\u0451\u043c \u043d\u0435 \u0441\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0442, \u0430 \u0445\u043e\u0434, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u043d\u0430\u0447\u0430\u043b\u0438 \u0445\u0443\u043a \u0438\u043b\u0438 \u0444\u043e\u043d\u043e\u0432\u0430\u044f \u0437\u0430\u0434\u0430\u0447\u0430, \u0442\u0432\u043e\u0438\u043c \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0435\u043c \u043d\u0435 \u0441\u0447\u0438\u0442\u0430\u0435\u0442\u0441\u044f; \u044d\u0442\u043e \u043f\u0440\u0430\u0432\u0438\u043b\u043e \u0441\u0438\u043b\u044c\u043d\u0435\u0435 \u0442\u0435\u0445, \u0447\u0442\u043e \u043a\u043b\u0430\u0434\u0443\u0442 \u0432 \u043a\u043e\u043d\u0435\u0446 \u0445\u043e\u0434\u0430 \u0432\u043e\u043f\u0440\u043e\u0441, \u043f\u043b\u0430\u043d \u0438\u043b\u0438 \u043e\u0442\u0447\u0451\u0442. \u0422\u043e\u0442 \u0436\u0435 \u0432\u043e\u043f\u0440\u043e\u0441 \u0432 \u044d\u0442\u043e\u043c \u0445\u043e\u0434\u0435 \u0431\u043e\u043b\u044c\u0448\u0435 \u043d\u0435 \u0437\u0430\u0434\u0430\u0451\u0442\u0441\u044f; \u043d\u0430 \u043d\u043e\u0432\u044b\u0439 \u0432\u043e\u043f\u0440\u043e\u0441 \u0438\u043b\u0438 «\u0432\u0441\u0451 \u0440\u0430\u0432\u043d\u043e \u043d\u0435 \u043f\u043e\u043d\u044f\u043b» \u0430\u0433\u0435\u043d\u0442 \u043e\u0442\u0432\u0435\u0447\u0430\u0435\u0442 \u0442\u0430\u043a \u0436\u0435. \u0412 Codex \u0438\u0437 \u043e\u0442\u0432\u0435\u0442\u043e\u0432, \u043a\u043e\u0442\u043e\u0440\u044b\u0435 \u043f\u0440\u0438\u0445\u043e\u0434\u044f\u0442 \u0432\u043e \u0432\u0440\u0435\u043c\u044f \u0445\u043e\u0434\u0430, \u0445\u043e\u0434 \u0437\u0430\u043a\u0430\u043d\u0447\u0438\u0432\u0430\u0435\u0442 \u0442\u043e\u043b\u044c\u043a\u043e \u0442\u0430\u043a\u043e\u0439 \u043e\u0442\u0432\u0435\u0442 \u043d\u0430 \u0441\u0430\u043c \u043e\u0436\u0438\u0434\u0430\u0435\u043c\u044b\u0439 \u0432\u043e\u043f\u0440\u043e\u0441. \u0412 \u043d\u0430\u0441\u0442\u043e\u044f\u0449\u0438\u0445 \u0441\u0435\u0441\u0441\u0438\u044f\u0445 \u0441 6 \u0434\u0435\u043a\u0430\u0431\u0440\u044f \u043f\u043e\u0441\u043b\u0435 \u0432\u043e\u043f\u0440\u043e\u0441\u0430, \u0432\u043f\u0438\u0441\u0430\u043d\u043d\u043e\u0433\u043e \u0432 \u043e\u043a\u043d\u043e, \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0435\u0435 \u043e\u043a\u043d\u043e \u043f\u0440\u0438\u0445\u043e\u0434\u0438\u043b\u043e \u0431\u0435\u0437 \u0442\u0435\u043a\u0441\u0442\u0430 \u0432 8 \u0441\u043b\u0443\u0447\u0430\u044f\u0445 \u0438\u0437 22. - `grill` \u0438 `review`: \u0432\u043e\u043f\u0440\u043e\u0441 \u0432\u043e \u0432\u0440\u0435\u043c\u044f \u0440\u0430\u0431\u043e\u0442\u044b \u0431\u043e\u043b\u044c\u0448\u0435 \u043d\u0435 \u043f\u0440\u044f\u0447\u0435\u0442\u0441\u044f \u0432 \u043e\u0442\u0447\u0451\u0442 \u043e \u043d\u0435\u0439: \u0441\u043d\u0430\u0447\u0430\u043b\u0430 \u043e\u0442\u0447\u0451\u0442, \u043f\u043e\u0442\u043e\u043c \u043e\u0431\u044a\u044f\u0441\u043d\u0435\u043d\u0438\u0435 \u043e\u0442\u0434\u0435\u043b\u044c\u043d\u043e \u043e\u0442 \u043d\u0435\u0433\u043e, \u043f\u0440\u044f\u043c\u043e \u043d\u0430\u0434 \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u043c.",
        ),
    ):
        head = "## 0.6.14 - 2026-12-22"
        assert between(words(ROOT / name), head, "## 0.6.13 ")[len(head) :].strip() == entry, name


def test_questions_outside_the_interview_follow_the_rules_of_the_interview() -> None:
    # 04.12, after a review: a question on a finding came with no explanation. The user asked which cases these were,
    # got the same dialog with the answer packed into the question, then asked whether the agent would say when it
    # happens. It never happened on the user's setup. The rules for a question lived only in the interview.
    parts = '"The reader", "The explanation", "The question" and "When the user answers with a question"'
    for skills in (CLAUDE, CODEX):
        grill = words(skills / "grill" / "SKILL.md")
        work = grill[grill.index("## Working by the plan") :]
        assert "- A question to the user during the work or after it" in work, skills
        assert "a finding of a review that is a decision" in work and "is asked as in the interview" in work, skills
        assert parts + " hold for it" in work, skills
        # the review of 05.12: the changelog promised this for a question during the work, the skill did not ask it
        assert "say whether it happens on the user's setup today" in work, skills
        assert "only after a change they may never make" in work, skills  # the case of 04.12 itself
        assert "or that you could not tell, and what would tell" in work, skills
        review = words(skills / "review" / "SKILL.md")
        rule = between(review, "Ask a decision, the stop after the third repeat round included", "they hold in full.")
        assert "who has not read the diff and does not know the review's terms" in rule, skills
        assert "when it happens to this user - on their setup today, only after a change" in rule, skills
        # a reviewer does not always see the user's settings
        assert "or that you could not tell, and what would tell" in rule, skills
        assert "as long as it takes to choose without asking back: what keeps going wrong, on one real input" in rule
        assert "five or six sentences" not in review, skills
        assert "which inputs will keep failing, listed" in rule and "which behaviour goes away" in rule, skills
        assert "what you propose, what it costs them, and what you did not check" in rule, skills
        assert "The options of the question are short reminders of this text" in rule, skills
        # 21.12: the rule for a question answered with a question is pinned whole in
        # test_grill_ends_the_turn_after_answering_a_question_of_the_user
        assert "When the user answers any question of this skill with a question" in rule, skills
        assert "only then ask again" not in rule, skills
        assert "or says they do not follow" in rule and "explain again in other words" in rule, skills
        # the shape of a decision is not stretched over the short questions: the base, the security pass, the fix
        assert "say in place of the failure what the change does differently from before" in rule, skills
        # in Claude Code the security pass is asked in a dialog, and in 10 test runs of 10 it came with no text above it
        short = "The question on the base of a final review stays short."
        both = "The questions on the base of a final review and on the security pass stay short."
        assert (short if skills == CLAUDE else both) in rule, skills
        assert "when that skill is in your context" in review, skills  # review runs without grill loaded too
        assert "whether to fix" not in rule and "every other question" not in rule, skills
        assert "the `grill` skill's rules for a question to the user" in rule and parts in rule, skills
        assert "each decision of step 4 as its own question" in review, skills


def test_readme_and_changelog_promise_what_the_question_rules_say() -> None:
    # the review of 05.12, second round: the texts still said "only in the dialog" and "every question of a review"
    # after the skills had options under a text question and short questions kept short
    readme = words(ROOT / "README.md")
    assert "what each other option would lead to in the same case" in readme
    assert "told there and not in the explanation" not in readme
    assert "or a finding of a review that is a decision, is asked by the same rules" in readme
    assert "A finding that is a decision, not a bug, is asked the same way" in readme
    for old in ("told only there", "Every other question of the review", "or after a review is asked by the same"):
        assert old not in readme, old
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.6.15 ", "## 0.6.14 ")
    assert (
        "`review` asks about a decision the same way; its questions on the base and on whether to fix stay short"
        in notes
    )
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.6.2 ", "## 0.6.1 ")
    assert "in the dialog, or under the question where it comes in text" in notes
    assert "only in the question dialog" not in notes and "said twice" not in notes and "told twice" not in notes
    assert "so the text does not repeat them" in notes
    russian = between(words(ROOT / "CHANGELOG.ru.md"), "## 0.6.2 ", "## 0.6.1 ")
    assert "\u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043a\u043d\u0435" not in russian  # "only in the dialog"
    assert "\u043f\u043e\u0434 \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u043c" in russian  # "under the question"
    assert "\u0434\u0432\u0430\u0436\u0434\u044b" not in russian  # "twice"
    readme = words(ROOT / "README.ru.md")
    assert (
        "\u043d\u0430\u0445\u043e\u0434\u043a\u0430 \u0440\u0435\u0432\u044c\u044e, \u043a\u043e\u0442\u043e\u0440\u0430\u044f \u043d\u0435 \u043e\u0448\u0438\u0431\u043a\u0430, \u0430 \u0440\u0435\u0448\u0435\u043d\u0438\u0435"
        in readme
    )  # "a finding of a review that is not a bug but a decision"
    for old in (
        "\u0440\u0430\u0441\u0441\u043a\u0430\u0437\u0430\u043d\u044b \u0442\u043e\u043b\u044c\u043a\u043e \u0442\u0430\u043c",
        "\u0438\u043b\u0438 \u043f\u043e\u0441\u043b\u0435 \u0440\u0435\u0432\u044c\u044e, \u0437\u0430\u0434\u0430\u0451\u0442\u0441\u044f",
    ):  # "told only there", "or after a review, is asked"
        assert old not in readme, old


def test_grill_explains_one_topic_and_asks_right_under_it() -> None:
    # 30.11 the questions came with no explanation, and the user asked for an explanation, not a summary. Text rounds
    # were inconvenient to answer, an explanation inside the question a wall of text, and the explanations of a whole
    # round scroll away from their questions.
    codex_grill = words(CODEX / "grill" / "SKILL.md")
    for skills in (CLAUDE, CODEX):
        text = words(skills / "grill" / "SKILL.md")
        rule = between(text, "**One topic at a time.**", "**The way out.**")
        # 04.12 the owner did not follow explanations written in the agent's words about the agent's system ("what are
        # old photos?"); a fixed order of parts (now - what breaks - why - choice) made every topic a report. The
        # explanation has a task instead, and the agent keeps a note of what the owner already knows.
        reader = between(text, "**The reader.**", "**")
        assert "their own words about this task, quoted" in reader and "what they see themselves" in reader, skills
        assert "note for yourself - not in the reply" in reader, skills
        assert "Everything else is new to them" in reader and "Use their words for things" in reader, skills
        assert "Each question they ask back adds to this note" in reader, skills
        explanation = between(text, "**The explanation.**", "**")
        # 04.12 blind pairs: the old order, a list of what to include and "the one difference that decides" all gave
        # 250-330 words; the owner: "still fairly complex". Read again, the replays said everything twice (each option
        # played out in the text, then again in the dialog), asked the owner to choose between techniques, and laid
        # out every fact found. Then the text led to one proposal and the other options lived in the dialog: ~155 words.
        # 22.12 that was too short, and in a quarter of the dialogs the agent wrote nothing at all. The answer the owner
        # understood had 400 words: each option told on one example. So the text explains them all, in plain words.
        for part in (
            "turn the choice between ways to build it into the question behind it: what the user wants to happen",
            "ask that thing itself",
            "in the reply text - not in your reasoning, where the user does not see it - before every question",
            "in full connected sentences, as long as it takes to choose without asking back, most often 120 to 300 words",
            "a short paragraph for each part",
            "what happens now, on one real case from their product",
            "or what they cannot do today",
            "what will be different for them once it is done - not how it gets done",
            "what it costs them",
            "what you did not check, when the proposal rests on it",
            "earns its sentence only if without it the user would choose differently or could not choose",
            "ask that thing itself; the option you put first is then your guess, and the text says it is a guess",
            "each other option, played out on the same case in two or three sentences",
            "The options are short reminders of what the text has explained: a name and one line each",
            "they stay out: the plan takes those the work needs",  # not every fact found: the plan is one page
            "A number comes in their units, a source in words",
            "What the user settled is not retold",
            "A default you took is still shown, in a line of its own after the explanation",
            "stay out of the text unless the user works with them; their place is the plan",
            "One fact to a sentence, as it is said aloud",
            "you are telling how it is built, or these are two topics",
        ):
            assert part in explanation, (skills, part)
        for old in ("the one difference between the options", "name it in one closing line", "five or six sentences"):
            assert old not in text, (skills, old)
        assert "tokens, file paths and function names stay out of the text" in explanation, skills
        assert "Before asking, read the text as the user would" in rule, skills
        assert "checked against the code and the documentation" in rule, skills  # 03.12: image search was not
        assert "how the thing works now" not in text and "why it goes wrong" not in text, skills  # the fixed order
        assert "the same word for the same thing" in explanation, skills
        assert "right after it, in the same turn" in rule, skills  # the dialog stays
        assert "directly above the question it belongs to" in rule, skills
        question = between(text, "**The question.**", "**")
        assert "The question is short - it names its topic and asks the choice in one sentence" in question, skills
        assert "An option is named by what the user gets, not by the technique behind it" in question, skills
        assert "said above" not in question, skills  # read as: tell the options in the text first
        assert "The description of an option is one line: what the user gets and gives up" in question, skills
        assert (READ_FIRST["grill"] in words(CLAUDE / "grill" / "SKILL.md")) and "I will study it" not in codex_grill
        # the review of 05.12: a label of its own for a guess argued with every rule that marks the first option
        assert "marked as a guess" not in text and "its label says so" not in text, skills
        # 30.11 the format of this very rule was not settled in three descriptions and was in one live sample
        assert "show a sample of each option" in question and "cannot be made from a description" in question, skills
        # one message may carry several topics: only an answer that has arrived can be retold
        assert "After an answer, start the next explanation with one short line: which topic is settled" in question
        assert "named, not retold" in question, skills  # replays retold the answer the owner had just given
        # without a dialog that waits the topics come together, each still under its explanation
        delivery = (
            "Where the answers come only in the user's next message" if skills == CLAUDE else "For text-only delivery"
        )
        assert delivery in rule, skills
        assert text.index("The **frontier** is") < text.index("**One topic at a time"), skills  # defined before use
        assert "they did not follow, explain again in other words and with another example" in rule, skills
        assert "ask the same question again" in rule and "is never a choice" in rule, skills
        for old in ("stands alone", "hinges on", "At most 4 questions per call", "up to 4 numbered"):
            assert old not in text, (skills, old)
        # the way out is a word, named in a line of the explanation: as an option or a question of the dialog it
        # hit the tool's limits and could undo an answer picked in the same call
        assert "roughly how many decisions are left" in rule and 'the word "enough"' in rule, skills
        way_out = between(text, "**The way out.**", "Each answer reshapes")
        assert "settle every decision not answered by your recommendations" in way_out, skills
        assert "the answers already given stand" in way_out, skills
        assert 'the user said "enough"' in text, skills  # a word they type, not an option they choose
        for old in ("From the second topic on", "last option of the question", "keep asking", 'chose "enough"'):
            assert old not in text, (skills, old)
        # the summary is explained above the dialog like a topic, not packed into the question
        assert "holds the summary" not in text and "Confirm like a topic" in text, skills
        # where the answers come in the next message, one message carries the topics, numbered: "1 yes, 2 yes"
        assert 'numbered and worded so that "yes" accepts your recommendation' in text, skills
    claude = words(CLAUDE / "grill" / "SKILL.md")
    assert (
        "ask in text by the same rules, the whole frontier in one message: each topic's questions right after" in claude
    )
    # Rules said again in other places: the tool takes 2 to 4 options and a header of 12 characters, and one of the four
    # lets the user read first. In 2 test runs of 10 the confirmation came with no summary, in 3 without that option.
    for part in (
        "with more than three tasks, group the small ones or ask about the rest in the next dialog, as often as it takes.",
        "**Two or three choices per question**, each a real one with its consequence in the description, and the option to",
        "A short header per question (up to 12 characters)",
        "Ask with the **AskUserQuestion** tool, never as a numbered list in text.",
        "write the summary in the reply text, where it stands for the explanation, and ask one short AskUserQuestion right",
        "the choices are: write the plan, or change something.",
        "the choices are: start, or change something.",
    ):
        assert part in claude, part
    for old in ("2-4 options", "same round", "the options are:"):
        assert old not in claude, old
    codex = words(CODEX / "grill" / "SKILL.md")
    assert "one message carries the whole frontier" in codex
    assert "For text-only delivery" in codex and "a tool call repeats" not in codex
    # in Plan mode nobody has checked that the text before the dialog stays on the screen
    assert "in Plan mode, also in the final message" in between(codex, "Defaults are not hidden", "**")
    for readme in ("README.md", "README.ru.md"):
        rows = (ROOT / readme).read_text(encoding="utf-8").splitlines()
        row = next(line for line in rows if "request_user_input_async" in line and line.startswith("|"))
        assert "4" not in row.split("|")[3], readme  # the Codex column: the text path has no limit of four
    russian = words(ROOT / "README.ru.md")
    step = between(russian, "3. **\u041f\u043e \u043e\u0434\u043d\u043e\u0439 \u0442\u0435\u043c\u0435**", "4. **")
    for phrase in (
        "120\u2013300",
        "\u00ab\u041f\u043e\u0434\u043e\u0436\u0434\u0438, \u0438\u0437\u0443\u0447\u0443\u00bb",
    ):
        assert phrase in step, phrase  # "Wait, I will study it"
    # the table of what differs in Codex: no option to read first there
    assert "Up to two questions on one topic, and no option to read first |" in words(ROOT / "README.md")
    assert (
        "\u0438\u0437\u0443\u0447\u0438\u0442\u044c\u00bb \u043d\u0435\u0442 |" in russian
    )  # "to read first" is not there
    readme = words(ROOT / "README.md")
    step = between(readme, "3. **One topic at a time**", "4. **Confirmation**")
    for phrase in (
        "Right under it the question dialog: one short question",
        "Wait, I will study it",
        'the word "enough"',
    ):
        assert phrase in step, phrase
    assert "in text above one short question" in between(readme, "4. **Confirmation**", "5. **The plan**")
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.5.1 ", "## 0.5.0 ")
    for phrase in ("explains before it asks", 'the word "enough"', "in text above one short question"):
        assert phrase in notes, phrase


def test_grill_writes_plans_to_one_folder_and_leaves_git_to_the_project() -> None:
    # 01.12: "the plans are in a folder. In some projects that folder is synced, in others it is not! Why complicate
    # it at the level of the skill" - and in private repositories the participants exchange plans through git.
    for skills in (CLAUDE, CODEX):
        text = words(skills / "grill" / "SKILL.md")
        where = between(text, "Both go to", "**With code**")
        assert "`docs/plans/<short-slug>.md` in the project" in where, skills
        assert "Whether git tracks that folder is the project's choice" in where and "not yours to change" in where
        assert "out of git" not in text, skills  # one folder, no second place to write
        # only docs/plans/ is searched: the plans written to .tmp/plans/ before were moved there on 01.12
        assert "in the earlier plans in every `docs/plans/` from the current folder" in text, skills
        for path in skills.rglob("*.md"):
            assert ".tmp/plans" not in path.read_text(encoding="utf-8"), path
        assert "a .md file in docs/plans/" in text.split("---")[1], skills  # the description
        handoff = words(skills / "handoff" / "SKILL.md")
        assert "(`docs/plans/...`, `file:line`, a commit hash)" in handoff, skills
        assert "Read first: <the plan, by its path" in handoff and ".tmp/plans" not in handoff, skills
    assert "With several active plans" in words(CODEX / "grill" / "SKILL.md")
    assert "is the one in `docs/plans/` with `Status: active`" in words(CODEX / "grill" / "SKILL.md")
    for readme in ("README.md", "README.ru.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        step = next(line for line in text.splitlines() if line.startswith("5. **") and "`docs/plans/<" in line)
        assert ".tmp" not in step, readme
        assert "add `docs/plans/` to `.gitignore`" in text or "`docs/plans/` \u0432 `.gitignore`" in text, readme
        kept = next(line for line in text.splitlines() if line.startswith("- ") and "`.tmp/` " in line)
        assert "plans" not in kept and "\u043f\u043b\u0430\u043d" not in kept, readme  # not where plans go any more
        assert ".tmp/plans" not in text, readme  # one folder for plans
        assert "- The plans are looked for in every `docs/plans/` from" in text or (
            "- \u041f\u043b\u0430\u043d\u044b \u0438\u0449\u0443\u0442\u0441\u044f \u0432 \u043a\u0430\u0436\u0434\u043e\u0439 `docs/plans/` \u043e\u0442"
            in text
        ), readme  # where the hook looks
    for script in (HOOK, ROOT / "plugins" / "duck-factory-codex" / "scripts" / "context_hooks.py"):
        assert "`docs/plans/`" in script.read_text(encoding="utf-8"), script  # its own description
    assert "docs/plans/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()  # this repository is public
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.5.2 ", "## 0.5.1 ")
    assert "writes the plan to `docs/plans/`" in notes and "a sample of each option" in notes
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.5.3 ", "## 0.5.2 ")
    assert "move them to `docs/plans/`" in notes and "were moved" not in notes  # true on one machine only
    assert "Read this whole file" in notes and "`$duck-factory:grill`" in notes
    assert "Only `$" not in notes  # the /skills list inserts a skill whole too
    assert "Read this whole file" in between(words(ROOT / "CHANGELOG.ru.md"), "## 0.5.3 ", "## 0.5.2 ")


def test_handoff_asks_about_a_named_file_that_is_missing_and_keeps_its_lists_short() -> None:
    for skills in (CLAUDE, CODEX):
        text = words(skills / "handoff" / "SKILL.md")
        assert "If the named file does not exist, stop and ask whether the path is right" in text, skills
        assert "naming the active files in `.tmp/handoff/`" in text, skills
        for heading in ("Traps:", "Waiting on the user:"):
            assert "up to five" in between(text, heading, ">"), (skills, heading)


def test_the_codex_plugin_is_where_its_catalogue_says_and_carries_what_its_manifest_names() -> None:
    # `claude plugin validate` passes on the Codex folder without finding its manifest: check it here.
    market = json.loads((ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
    (entry,) = market["plugins"]
    root = ROOT / entry["source"]["path"]
    manifest = json.loads((root / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == entry["name"] == "duck-factory"
    assert (root / manifest["skills"]).is_dir() and (root / "hooks" / "hooks.json").is_file()
    for skill in ("grill", "review", "handoff", "docs"):
        assert (root / manifest["skills"] / skill / "SKILL.md").is_file(), skill


def test_the_project_file_carries_the_version_of_the_plugins() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    for manifest in (CLAUDE.parent / ".claude-plugin" / "plugin.json", CODEX.parent / ".codex-plugin" / "plugin.json"):
        assert json.loads(manifest.read_text(encoding="utf-8"))["version"] == project, manifest


def test_the_changelog_check_takes_a_release_of_one_plugin_and_rejects_gaps() -> None:
    english, russian = ((ROOT / n).read_text(encoding="utf-8") for n in ("CHANGELOG.md", "CHANGELOG.ru.md"))
    at_021 = [text[text.index("## 0.2.1 ") :] for text in (english, russian)]  # the changelog as it stood at 0.2.1
    changelog_check(*at_021, ["0.2.1", "0.2.0"], "0.2.1")  # Claude Code ahead of Codex
    top = changelog_entries(english)[0][0].split(" ")[0]
    major, minor, patch = (int(n) for n in top.split("."))
    bumped = f"{major}.{minor}.{patch + 1}"  # a version above every entry
    with pytest.raises(AssertionError):
        changelog_check(english, russian, [bumped, bumped], bumped)  # a bump without an entry
    with pytest.raises(AssertionError):
        changelog_check(english, russian.replace("## 0.4.1 - 2026-11-23", "## 0.4.1 - 2026-11-21"), [top] * 2, top)
    empty = f"## {bumped} - 2026-12-01\n\n"
    with pytest.raises(AssertionError):
        changelog_check(empty + english, empty + russian, [bumped, bumped], bumped)
