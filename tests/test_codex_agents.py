"""Check Codex's project instructions across the planning, docs and review skills."""

import json
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/duck-factory-codex"


def skill(name: str, file: str = "SKILL.md") -> str:
    return (PLUGIN / "skills" / name / file).read_text(encoding="utf-8")


def test_codex_plan_separates_project_instructions_from_later_docs() -> None:
    plan = skill("grill").split("**A new project.**")[1].split("**With code**")[0]
    rule = " ".join(plan.split())
    assert rule.index("after plan approval") < rule.index("before the first test or implementation edit")
    assert "`AGENTS.md`" in rule and "before review" in rule
    assert "after review" in rule and "separate acceptance criteria" in rule
    assert "existing project" in rule and "research" in rule
    review = " ".join(skill("review").split())
    assert "Check the effective project instructions" in review
    assert "already due at review" in review
    assert "do not defer" in review


def test_codex_docs_distinguishes_setup_audit_and_updates() -> None:
    docs = " ".join(skill("docs").split())
    guide = " ".join(skill("docs", "setup.md").split())
    audit = " ".join(skill("docs", "audit.md").split())
    assert "AGENTS.md" in docs and "Project instructions for Codex" in docs
    assert "Project instructions for Codex" in audit
    assert "ready-to-use draft" in guide and "targeted diff" in guide
    assert "before approval" in guide and "`AGENTS.override.md`" in guide
    assert "personal" in guide and "secrets" in guide and "absolute paths" in guide
    assert "before review" in guide and "after review" in guide
    assert "propose" in docs and "recurring" in docs


def test_codex_agents_example_works_with_docs_and_path_checks(tmp_path: Path) -> None:
    """Exercise the example exactly as published, including its rule map and path lists."""
    examples = re.findall(r"```markdown\n(.*?)\n```", skill("docs", "setup.md"), re.DOTALL)
    assert len(examples) == 1
    example = examples[0]
    assert "make check" in example and "make run" in example
    root = tmp_path / "public"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for name, content in {
        "AGENTS.md": example,
        "src/store.py": "# Write data\n",
        "src/importer.py": "# Read external input\n",
        "docs/README.md": "- `docs/decisions.md` for decisions\n- `.claude/rules/storage.md` for storage\n",
        "docs/decisions.md": "",
        ".claude/rules/storage.md": "---\npaths: src/store.py\n---\n# Storage\n",
        "Makefile": "check:\n\tpython3 -m unittest discover\nrun:\n\tpython3 src/importer.py\n",
    }.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(content, encoding="utf-8")
    command = [
        sys.executable,
        "-I",
        str(PLUGIN / "scripts/docs_check.py"),
        "--root",
        str(root),
        "--strict",
        "--memory-dir",
        str(tmp_path / "no-memory"),
    ]
    good = subprocess.run(command, check=False, capture_output=True, text=True)
    assert good.returncode == 0, good.stdout
    args = [sys.executable, "-I", str(PLUGIN / "scripts/review_measure.py"), "--json"]
    for section, flag in (("Critical paths", "--critical"), ("Security paths", "--security")):
        matches = re.findall(
            r"^- `([^`]+)`$", example.split(f"## {section}\n", 1)[1].split("\n## ", 1)[0], re.MULTILINE
        )
        assert matches
        for pattern in matches:
            args.extend([flag, pattern])
    result = json.loads(subprocess.check_output(args, cwd=root))
    assert result["tier"] == "enhanced"
    assert result["critical"] == ["src/store.py"]
    assert result["security"] == ["src/importer.py"]
    (root / "AGENTS.md").write_text(example.replace(".claude/rules/storage.md", ""), encoding="utf-8")
    broken = subprocess.run(command, check=False, capture_output=True, text=True)
    assert broken.returncode == 1 and "no pointer to .claude/rules/storage.md" in broken.stdout


def test_every_code_reviewer_receives_the_project_check() -> None:
    review = skill("review")
    instructions, brief = review.split("> Review the changes in the repository", 1)
    handoff = " ".join(instructions.split("On every code tier,", 1)[1].split())
    assert "fill `<project context>`" in handoff
    assert "agreed and effective instructions paths (including any fallback)" in handoff
    brief = brief.split("Answer in", 1)[0]
    shared = brief.split("<At the enhanced tier:", 1)[0]
    text = " ".join(line.removeprefix("> ") for line in shared.splitlines())
    assert "<project context>" in text
    assert "Check the effective project instructions" in text
    assert "`AGENTS.md`" in text and "missing" in text and "commands" in text
    assert "sensitive" in text and "without repeating" in text


def test_literal_route_in_project_guide_matches_only_the_named_path(tmp_path: Path) -> None:
    guide = skill("docs", "setup.md")
    pattern = re.search(r"`(app/[^/]+/route\.ts)`", guide)
    assert pattern
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    script = PLUGIN / "scripts/review_measure.py"
    cmd = [sys.executable, "-I", str(script), "--json", "--critical", pattern[1], "--security", pattern[1]]
    for folder in ("i", "d", "[id]"):
        path = tmp_path / "app" / folder / "route.ts"
        path.parent.mkdir(parents=True)
        path.write_text("export const test = true;\n", encoding="utf-8")
        result = json.loads(subprocess.check_output(cmd, cwd=tmp_path))
        expect = folder == "[id]"
        assert bool(result["security"]) == expect
        assert bool(result["critical"]) == expect
    assert [entry["path"] for entry in result["entries"] if entry["why"] == "a critical path"] == ["app/[id]/route.ts"]


def test_both_review_briefs_receive_phase_and_document_deadlines() -> None:
    review = skill("review")
    for start in ("> Review the changes in the repository", "> Compare the uncommitted changes"):
        brief = review[review.index(start) :].split("\n\n", 1)[0]
        common = brief.split("<At the enhanced tier:", 1)[0]
        for field in ("<review phase>", "<document deadlines>"):
            assert field in common, start
    assert "ordinary or final" in " ".join(review.split())


def test_project_instruction_selection_respects_configured_fallbacks() -> None:
    guide = " ".join(skill("docs", "setup.md").split())
    choose = guide.split("**Choose the file.**")[1].split("**New code project.**")[0]
    names = ("`AGENTS.override.md`", "`AGENTS.md`", "`project_doc_fallback_filenames`")
    assert "Never shadow an active fallback" in choose
    docs = skill("docs")
    assert names[2] in docs and "**Codex** by default loads" in docs
    create = guide.split("**New code project.**")[1].split("**Existing code project.**")[0]
    assert "if no root instructions apply" in create
    assert "neither root file" not in create
    plan = " ".join(skill("grill").split("**A new project.**")[1].split("**With code**")[0].split())
    assert "including a configured fallback" in plan
    review = skill("review")
    paths = review.split("**Critical paths**")[1].split("**Final review.**")[0]
    for selection in (choose, " ".join(paths.split())):
        assert "use the first file present" in selection.lower()
        assert "in configured order" in selection
        assert selection.index(names[0]) < selection.index(names[1]) < selection.index(names[2])
    brief = review.split("> Review the changes in the repository")[1].split("<At the enhanced tier:")[0]
    assert "configured fallback satisfies the `AGENTS.md`" in brief
    plan_brief = review.split("> Compare the uncommitted changes")[1].split("\n\n")[0]
    assert "Accept the effective override or configured fallback" in plan_brief


def test_setup_and_audit_redact_secrets_in_proposed_edits() -> None:
    guide = skill("docs", "setup.md").split("**Content and verification.**")[0]
    audit = skill("docs", "audit.md").split("## 1. Run the script")[0]
    assert "`[redacted]` for display only" in guide
    for mode, scope in ((guide, "in all proposals and evidence"), (audit, "throughout the report")):
        rule = rf"Redact secrets {scope}, including removed lines and context lines in (?:a|any) diff\."
        assert re.search(rule, " ".join(mode.split()))


def test_both_readmes_cover_fallback_files_for_setup_and_path_lists() -> None:
    for name in ("README.md", "README.ru.md"):
        text = (PLUGIN.parents[1] / name).read_text(encoding="utf-8").split("## Codex\n", 1)[1]
        setup = next(p for p in text.split("\n\n") if "`$duck-factory:docs setup`" in p)
        assert "`TEAM_GUIDE.md`" in setup and "`$duck-factory:docs audit`" in setup, name
        for prefix in ("|", "- **"):
            row = next(line for line in text.splitlines() if line.startswith(prefix) and "`Critical paths`" in line)
            assert "`project_doc_fallback_filenames`" in row, (name, row)
