"""Project skills for Codex: copies in .agents/skills of the skills of .claude/skills, kept up to date by the hooks."""

import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
CODEX = ROOT / "plugins/duck-factory-codex/scripts/area_rules.py"
CLAUDE = ROOT / "plugins/duck-factory/scripts/project_skills.py"
LIGHT = "---\nname: frame-light\ndescription: Use when setting the light of a frame.\n---\n# Light\n"


class Project:
    def __init__(self, folder: Path) -> None:
        self.home = folder / "home"
        self.root = self.home / "sample app"
        self.profile = self.home / ".codex"
        self.profile.mkdir(parents=True)
        (self.root / ".git").mkdir(parents=True)
        self.trust("trusted")

    def trust(self, level: str) -> None:
        text = f'[projects.{json.dumps(str(self.root))}]\ntrust_level="{level}"\n'
        (self.profile / "config.toml").write_text(text, encoding="utf-8")

    def path(self, side: str, name: str, file: str = "SKILL.md") -> Path:
        return self.root / side / "skills" / name / file

    def write(self, side: str, name: str, text: str = LIGHT, file: str = "SKILL.md") -> Path:
        path = self.path(side, name, file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def text(self, side: str, name: str, file: str = "SKILL.md") -> str:
        return self.path(side, name, file).read_text(encoding="utf-8")

    def rule(self) -> None:
        path = self.root / ".claude/rules/all.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# All\nCheck the invoice first.\n", encoding="utf-8")

    def run(self, script: Path, event: str, cwd: Path | None = None, **more: object) -> dict:
        env = {key: str(more.pop(key)) for key in list(more) if key.isupper()}
        data = {
            "hook_event_name": event,
            "session_id": "one",
            "cwd": str(cwd or self.root),
            "source": "startup",
            **more,
        }
        outer = {k: v for k, v in os.environ.items() if k not in ("DUCK_FACTORY_READ_ONLY", "CLAUDE_PROJECT_DIR")}
        done = subprocess.run(
            [sys.executable, "-I", "-B", str(script)],
            input=json.dumps(data),
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
            env={
                **outer,
                "HOME": str(self.home),
                "USERPROFILE": str(self.home),
                "CODEX_HOME": str(self.profile),
                "XDG_CACHE_HOME": str(self.home / "cache"),
                **env,
            },
        )
        assert done.stderr == ""
        return json.loads(done.stdout) if done.stdout else {}

    def codex(self, event: str = "SessionStart", **more: object) -> dict:
        return self.run(CODEX, event, **more)

    def claude(self, event: str = "Stop", **more: object) -> dict:
        return self.run(CLAUDE, event, **more)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


@pytest.fixture
def shared(project: Project) -> Project:
    """A project whose skill frame-light is already with both agents."""
    project.write(".claude", "frame-light")
    project.codex()
    assert project.text(".agents", "frame-light") == LIGHT
    return project


def told(answer: dict) -> str:
    return answer.get("hookSpecificOutput", {}).get("additionalContext", "") or answer.get("reason", "")


def test_a_skill_of_claude_is_copied_for_codex_and_named_once(project: Project) -> None:
    # Codex looks for project skills only in .agents/skills. A copy made while a session starts is not in the skills
    # list of that session, so the hook names the skill itself.
    project.write(".claude", "frame-light")
    project.write(".claude", "frame-light", "ratios", "references/ratios.md")
    script = project.write(".claude", "frame-light", "#!/bin/sh\n", "scripts/run.sh")
    script.chmod(0o755)
    answer = project.codex()
    copy = project.path(".agents", "frame-light").parent
    assert not copy.is_symlink() and project.text(".agents", "frame-light", "references/ratios.md") == "ratios"
    assert os.access(copy / "scripts/run.sh", os.X_OK) or os.name == "nt"
    text = told(answer)
    assert (
        "frame-light: Use when setting the light of a frame." in text and ".agents/skills/frame-light/SKILL.md" in text
    )
    assert "next session" in text and "frame-light" in answer["systemMessage"]
    assert project.codex() == {} and project.codex("Stop") == {} and project.claude() == {}
    assert [path.name for path in copy.parent.iterdir()] == ["frame-light"]  # nothing of the hook's own is left there


@pytest.mark.parametrize("hook", ["codex", "claude"])
def test_an_edit_reaches_the_copy_when_the_turn_ends(shared: Project, hook: str) -> None:
    run = shared.codex if hook == "codex" else shared.claude
    shared.write(".claude", "frame-light", LIGHT + "One key light.\n")
    script = shared.write(".claude", "frame-light", "#!/bin/sh\n", "scripts/run.sh")
    answer = run("Stop")
    assert shared.text(".agents", "frame-light").endswith("One key light.\n")
    assert "frame-light" in answer["systemMessage"] and "decision" not in answer  # the turn is not held up
    script.chmod(0o755)  # the right to run it alone
    assert "frame-light" in run("Stop")["systemMessage"] or os.name == "nt"
    assert os.access(shared.path(".agents", "frame-light", "scripts/run.sh"), os.X_OK)
    script.unlink()
    script.parent.rmdir()
    shared.write(".claude", "frame-light", "a file now", "scripts")
    run("Stop")
    assert shared.text(".agents", "frame-light", "scripts") == "a file now"
    shared.path(".claude", "frame-light", "scripts").unlink()
    shared.write(".claude", "frame-light", "x", "scripts/run.sh")
    run("Stop")
    assert shared.text(".agents", "frame-light", "scripts/run.sh") == "x"
    assert run("Stop") == {}
    assert [path.name for path in shared.path(".agents", "frame-light").parent.parent.iterdir()] == ["frame-light"]


def test_an_edit_made_with_no_agent_reaches_the_copy_when_a_session_starts(shared: Project) -> None:
    for start in (shared.claude, shared.codex):
        shared.write(".claude", "frame-light", LIGHT + f"By hand, {start.__name__}.\n")
        start("SessionStart")
        assert f"By hand, {start.__name__}." in shared.text(".agents", "frame-light")


@pytest.mark.parametrize("hook", ["codex", "claude"])
def test_the_hook_never_writes_to_the_main_folder(shared: Project, hook: str) -> None:
    # The review of 22.12: carrying edits both ways could overwrite or delete the skill itself, and a project may keep
    # its skills out of git. An edited copy is the agent's to carry over.
    run = shared.codex if hook == "codex" else shared.claude
    shared.write(".agents", "frame-light", LIGHT + "Of Codex.\n")
    shared.write(".agents", "frame-light", "new", "references/new.md")
    answer = run("Stop")
    assert answer["decision"] == "block" and "frame-light" in answer["reason"] and ".claude/skills" in answer["reason"]
    assert shared.text(".claude", "frame-light") == LIGHT and "systemMessage" not in answer
    shared.write(".claude", "frame-light", LIGHT + "Of Claude.\n")
    for again in (run("Stop"), run("SessionStart"), run("Stop")):  # asked once: a version of Codex's own from now on
        assert again == {}
    assert "Of Codex." in shared.text(".agents", "frame-light") and "Of Claude." in shared.text(
        ".claude", "frame-light"
    )
    for side in (".claude", ".agents"):  # the agent carried the edit over: a copy again
        shared.write(side, "frame-light", LIGHT + "Of both.\n")
        shared.write(side, "frame-light", "new", "references/new.md")
    assert run("Stop") == {}
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    run("Stop")
    assert "Later." in shared.text(".agents", "frame-light")


def test_the_question_does_not_hold_a_turn_twice(shared: Project) -> None:
    shared.write(".agents", "frame-light", LIGHT + "Of Codex.\n")
    assert shared.claude("Stop", stop_hook_active=True) == {} and shared.codex("Stop", stop_hook_active=True) == {}
    assert shared.claude("Stop")["decision"] == "block"  # and it is still asked in the next turn
    shared.write(".agents", "frame-light", LIGHT)
    assert shared.claude("Stop") == {}
    shutil.rmtree(shared.path(".claude", "frame-light").parent)
    assert shared.claude("Stop", stop_hook_active=True) == {} == shared.codex("Stop", stop_hook_active=True)
    assert "deleted" in shared.claude("Stop")["reason"]


def test_a_skill_deleted_from_the_main_folder_leaves_its_copy_and_a_word(shared: Project) -> None:
    shutil.rmtree(shared.root / ".claude/skills")  # git removes the empty parent too
    answer = shared.claude("Stop")
    assert ".agents/skills" in answer["reason"] and "frame-light" in answer["reason"] and "ask" in answer["reason"]
    for again in (shared.claude("Stop"), shared.codex(), shared.codex("Stop")):
        assert again == {}
    assert shared.path(".agents", "frame-light").is_file() and not (shared.root / ".claude/skills").exists()
    # back with another branch, and edited in the same turn: still a copy of ours
    shared.write(".claude", "frame-light", LIGHT + "Back.\n")
    shared.claude("Stop")
    assert "Back." in shared.text(".agents", "frame-light")


def test_a_deleted_copy_is_not_made_again(shared: Project) -> None:
    shutil.rmtree(shared.path(".agents", "frame-light").parent)
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    for again in (shared.claude("Stop"), shared.codex(), shared.codex("Stop")):
        assert again == {}
    assert shared.codex(DUCK_FACTORY_READ_ONLY="1") == {}  # nor offered to a reviewer
    assert not shared.path(".agents", "frame-light").exists()


def test_a_new_skill_with_the_name_of_one_deleted_on_both_sides_is_copied(shared: Project) -> None:
    for side in (".claude", ".agents"):
        shutil.rmtree(shared.path(side, "frame-light").parent)
    assert shared.claude("Stop") == {}
    shared.write(".claude", "frame-light", LIGHT + "Another one.\n")
    assert "frame-light" in shared.claude("Stop")["systemMessage"]
    assert "Another one." in shared.text(".agents", "frame-light")


def test_a_branch_with_no_skills_at_all_forgets_the_refusals(shared: Project) -> None:
    shutil.rmtree(shared.path(".agents", "frame-light").parent)
    assert shared.claude("Stop") == {}  # the user does not want this copy
    for side in (".claude", ".agents"):
        shutil.rmtree(shared.root / side)
    assert shared.codex("Stop") == {} and shared.claude("Stop") == {}
    shared.write(".agents", "of-codex")
    shared.write(".claude", "frame-light", LIGHT + "Another one.\n")
    assert "frame-light" in shared.claude("Stop")["systemMessage"]


def test_a_checkout_made_anew_at_the_same_path_gets_its_copies(shared: Project) -> None:
    shutil.rmtree(shared.root / ".agents")
    assert shared.claude("Stop") == {}
    assert "frame-light" in shared.codex()["systemMessage"]
    assert shared.text(".agents", "frame-light") == LIGHT


def test_a_skill_of_codex_stays_its_own(project: Project) -> None:
    project.write(".claude", "review")
    project.write(".agents", "review", "---\nname: review\ndescription: The Codex version.\n---\n")
    project.write(".agents", "only-codex")
    for answer in (project.codex(), project.codex("Stop"), project.claude("Stop")):
        assert answer == {}
    assert "Codex version" in project.text(".agents", "review") and project.text(".claude", "review") == LIGHT
    assert not project.path(".claude", "only-codex").exists()


def test_links_are_left_alone(project: Project) -> None:
    project.write(".agents", "real")
    (project.root / ".claude/skills").mkdir(parents=True)
    os.symlink("../../.agents/skills/real", project.root / ".claude/skills/real")
    project.write(".claude", "tool")
    os.symlink("../../vendor/gone", project.root / ".agents/skills/tool")
    other = project.root / "vendor/linked"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text(LIGHT, encoding="utf-8")
    os.symlink("../../vendor/linked", project.root / ".claude/skills/linked")  # the user's own arrangement
    assert project.codex() == {} and project.claude("Stop") == {}
    assert not project.path(".agents", "linked").parent.exists()
    assert os.readlink(project.root / ".claude/skills/real") == "../../.agents/skills/real"
    assert os.readlink(project.root / ".agents/skills/tool") == "../../vendor/gone"


@pytest.mark.parametrize("folder", [".agents", ".agents/skills", ".claude", ".claude/skills"])
def test_a_folder_that_is_a_link_itself_is_not_written_through(project: Project, folder: str) -> None:
    other = project.root / "elsewhere"
    text = project.write(".claude", "frame-light")
    if folder.startswith(".claude"):
        os.rename(project.root / folder, other)
    else:
        other.mkdir()
        (project.root / folder).parent.mkdir(exist_ok=True)
    os.symlink(other, project.root / folder)
    before = sorted(other.rglob("*"))
    answer = project.codex()
    assert sorted(other.rglob("*")) == before and text.read_text(encoding="utf-8") == LIGHT
    assert "frame-light" in told(answer) and "not copied" in told(answer)


def test_one_folder_for_both_agents_needs_nothing(project: Project) -> None:
    project.write(".claude", "frame-light")
    (project.root / ".agents").mkdir()
    os.symlink("../.claude/skills", project.root / ".agents/skills")
    assert project.codex() == {} and project.claude("Stop") == {}


@pytest.mark.parametrize("folder", ["frame-light", "another"])
@pytest.mark.parametrize(
    "place", [".agents/skills", ".codex/skills", ".codex/skills/.system", "sample app/.codex/skills"]
)
def test_a_skill_codex_lists_from_elsewhere_is_not_copied(project: Project, place: str, folder: str) -> None:
    # Two skills of one name in the list of Codex: a tool that looks a skill up by its name refuses both.
    own = project.home / place / folder / "SKILL.md"
    own.parent.mkdir(parents=True)
    own.write_text(LIGHT, encoding="utf-8")
    project.write(".claude", "frame-light")
    assert project.codex() == {} and not project.path(".agents", "frame-light").exists()


def test_the_personal_skills_of_the_user_are_not_a_project(project: Project) -> None:
    # A home folder may be a repository of its own, and it holds the personal skills of both agents.
    (project.home / ".git").mkdir()
    for side, name in ((".claude", "mine"), (".agents", "other")):
        path = project.home / side / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(LIGHT.replace("frame-light", name), encoding="utf-8")  # one name would stop the copy by itself
    (project.home / "notes").mkdir()
    (project.profile / "config.toml").write_text(f'[projects.{json.dumps(str(project.home))}]\ntrust_level="trusted"\n')
    for cwd in (project.home, project.home / "notes"):
        assert project.claude("Stop", cwd=cwd) == {} and project.codex("Stop", cwd=cwd) == {}
    assert not (project.home / ".agents/skills/mine").exists()


def test_claude_works_from_a_folder_inside_the_project(shared: Project) -> None:
    (shared.root / "src").mkdir()
    shared.write(".claude", "frame-light", LIGHT + "From inside.\n")
    shared.claude("Stop", cwd=shared.root / "src")
    assert "From inside." in shared.text(".agents", "frame-light")
    inner = shared.root / "vendor/other"  # the working directory follows `cd`, into another repository too
    (inner / ".git").mkdir(parents=True)
    shared.write(".claude", "frame-light", LIGHT + "Then cd.\n")
    answer = shared.claude("Stop", cwd=inner, CLAUDE_PROJECT_DIR=shared.root)
    assert "Then cd." in shared.text(".agents", "frame-light") and str(shared.root) in answer["systemMessage"]


def test_a_project_without_codex_gets_no_folder_from_claude(project: Project) -> None:
    project.write(".claude", "frame-light")
    assert project.claude("SessionStart") == {} and project.claude("Stop") == {}
    assert not (project.root / ".agents").exists()
    (project.root / ".agents/skills").mkdir(parents=True)  # Codex works here: a new skill is carried at once
    assert "frame-light" in project.claude("Stop")["systemMessage"]
    assert project.text(".agents", "frame-light") == LIGHT


@pytest.mark.parametrize("level", ["untrusted", ""])
def test_a_project_codex_does_not_trust_is_not_touched(project: Project, level: str) -> None:
    # A skill is an instruction to the agent: a cloned repository must not hand its own to Codex this way.
    project.trust(level)
    project.write(".claude", "frame-light")
    assert project.codex() == {} and not (project.root / ".agents").exists()


BY_HAND = "---\nname: deploy\ndescription: Deploys.\ndisable-model-invocation: {}\n---\n"


@pytest.mark.parametrize("value", ["true", "True", "yes", "on", "1", "true  # only by hand"])
def test_a_skill_claude_starts_only_by_hand_is_not_copied(project: Project, value: str) -> None:
    # Codex does not read this field and could start the skill on its own.
    project.write(".claude", "deploy", BY_HAND.format(value))
    assert project.codex() == {} and not project.path(".agents", "deploy").exists()


def test_a_copied_skill_made_manual_later_is_named_once(project: Project) -> None:
    project.write(".claude", "deploy", BY_HAND.format("false"))
    project.codex()
    assert project.path(".agents", "deploy").is_file()
    project.write(".claude", "deploy", BY_HAND.format("true"))
    reason = project.claude("Stop")["reason"]
    assert "deploy" in reason and "by hand" in reason and "Ask the user" in reason
    assert project.claude("Stop") == {} and project.codex() == {}
    assert "true" not in project.text(".agents", "deploy")
    project.write(".claude", "deploy", BY_HAND.format("no"))
    project.claude("Stop")
    project.write(".claude", "deploy", "---\nname: deploy\ndisable-model-invocation: true\n---\n")  # and no description
    assert "by hand" in project.claude("Stop")["reason"]
    project.write(".claude", "deploy", BY_HAND.format("no"))
    project.claude("Stop")
    assert "invocation: no" in project.text(".agents", "deploy")


def test_a_copy_that_cannot_be_made_leaves_the_skill_named_and_the_session_starts(project: Project) -> None:
    project.write(".claude", "frame-light")
    (project.root / ".agents").write_text("a file in the way", encoding="utf-8")
    for source in ("startup", "resume"):  # every time: without the copy the list never shows it
        text = told(project.run(CODEX, "SessionStart", source=source))
        assert "frame-light: Use when setting the light of a frame." in text and "not copied" in text
        assert ".claude/skills/frame-light/SKILL.md" in text


def test_a_read_only_task_names_the_skills_and_writes_nothing(project: Project) -> None:
    # The hooks run inside the review runs of codex_task.py too, and a review leaves the project as it was. That the
    # variable reaches Codex: tests/test_codex_task.py.
    project.write(".claude", "frame-light")
    text = told(project.codex(DUCK_FACTORY_READ_ONLY="1"))
    assert "frame-light" in text and not (project.root / ".agents").exists()
    project.codex()
    project.write(".claude", "frame-light", LIGHT + "Later.\n")
    for run in (project.codex, project.claude):
        assert run("Stop", DUCK_FACTORY_READ_ONLY="1") == {}
    assert project.text(".agents", "frame-light") == LIGHT


def test_a_review_leaves_the_question_to_the_working_agent(project: Project) -> None:
    # A review may start in the turn of the edit: the question is asked once, and a reviewer must change nothing. On
    # Stop it would also put another answer in place of the findings.
    for name in ("edited", "deleted", "deploy"):
        project.write(".claude", name, LIGHT.replace("frame-light", name))
    project.codex()
    project.write(".agents", "edited", LIGHT + "Of Codex.\n")
    shutil.rmtree(project.path(".claude", "deleted").parent)
    project.write(".claude", "deploy", BY_HAND.format("true"))
    for event in ("SessionStart", "Stop"):
        assert project.codex(event, DUCK_FACTORY_READ_ONLY="1") == {}
    reason = project.claude("Stop")["reason"]
    assert "was edited: edited." in reason and "Codex: deleted." in reason and "by itself: deploy." in reason


LEFT = ("scripts/__pycache__/run.pyc", "node_modules/pad/index.js", ".DS_Store", ".git/index", ".env", "venv/bin/x")


def test_what_a_run_leaves_behind_is_not_an_edit(shared: Project) -> None:
    for side in (".claude", ".agents"):
        for name in LEFT:
            shared.write(side, "frame-light", side, name)
    assert shared.claude("Stop") == {}
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    shared.claude("Stop")
    assert "Later." in shared.text(".agents", "frame-light")
    for name in LEFT:  # and what the copy holds of its own stays, a secret put there by hand too
        assert shared.text(".agents", "frame-light", name) == ".agents", name


def test_secrets_and_leftovers_are_not_copied(project: Project) -> None:
    # .gitignore may name .claude/skills/<name>/.env alone: the copy would then be offered to the next commit.
    project.write(".claude", "frame-light")
    for name in LEFT:
        project.write(".claude", "frame-light", "x", name)
    project.codex()
    copy = project.path(".agents", "frame-light").parent
    assert [path.name for path in copy.rglob("*") if path.is_file()] == ["SKILL.md"]


def many(folder: Path) -> None:
    for i in range(2100):
        (folder / f"{i}.txt").write_text("x", encoding="utf-8")


UNFIT = {
    "link": lambda folder: os.symlink("../../../docs", folder / "refs"),
    "pipe": lambda folder: os.mkfifo(folder / "pipe"),
    "many": many,
    "large": lambda folder: (folder / "film.mp4").write_bytes(b"x" * (33 * 1024 * 1024)),
}


@pytest.mark.skipif(os.name == "nt", reason="links and pipes")
@pytest.mark.parametrize("kind", UNFIT)
def test_only_plain_files_of_a_sane_size_are_copied(project: Project, kind: str) -> None:
    # Through a link inside a skill the copy could be written over a document of the project.
    (project.root / "docs").mkdir()
    (project.root / "docs/guide.md").write_text("the project's own", encoding="utf-8")
    project.write(".claude", "frame-light")
    UNFIT[kind](project.path(".claude", "frame-light").parent)
    project.write(".claude", "second", LIGHT.replace("frame-light", "second"))
    for _ in range(2):  # named every time: the list never shows it
        assert "frame-light: Use when" in told(project.codex())
    assert project.path(".agents", "second").is_file() and not project.path(".agents", "frame-light").exists()


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_a_link_put_in_later_stops_the_updates_with_a_word(shared: Project) -> None:
    (shared.root / "docs").mkdir()
    (shared.root / "docs/guide.md").write_text("the project's own", encoding="utf-8")
    link = shared.path(".claude", "frame-light").parent / "refs"
    os.symlink("../../../docs", link)
    assert "frame-light" in shared.claude("Stop")["reason"] and shared.claude("Stop") == {}
    link.unlink()
    shared.write(".claude", "frame-light", "the skill's", "refs/guide.md")
    shared.claude("Stop")
    assert shared.text(".agents", "frame-light", "refs/guide.md") == "the skill's"
    assert (shared.root / "docs/guide.md").read_text(encoding="utf-8") == "the project's own"
    copied = shared.path(".agents", "frame-light").parent / "docs"  # and a link in the copy is an edit of it
    os.symlink("../../../docs", copied)
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    assert "edited" in shared.claude("Stop")["reason"]
    assert copied.is_symlink() and "Later." not in shared.text(".agents", "frame-light")


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="rights")
@pytest.mark.parametrize("side", [".claude", ".agents"])
def test_a_folder_that_cannot_be_read_is_not_an_empty_one(shared: Project, side: str) -> None:
    shared.write(".claude", "frame-light", "a", "refs/a.md")
    shared.claude("Stop")
    closed = shared.path(side, "frame-light", "refs")
    closed.chmod(0)
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    assert shared.claude("Stop") == {}
    closed.chmod(0o755)
    assert (
        shared.text(".claude", "frame-light", "refs/a.md") == "a" == shared.text(".agents", "frame-light", "refs/a.md")
    )
    shared.claude("Stop")
    assert "Later." in shared.text(".agents", "frame-light")


def module(shared: Project, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    for key, value in (
        ("HOME", shared.home),
        ("XDG_CACHE_HOME", shared.home / "cache"),
        ("CODEX_HOME", shared.profile),
    ):
        monkeypatch.setenv(key, str(value))
    monkeypatch.delenv("DUCK_FACTORY_READ_ONLY", raising=False)
    spec = importlib.util.spec_from_file_location("project_skills_under_test", CLAUDE)
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, loaded)
    spec.loader.exec_module(loaded)
    return loaded


def test_an_edit_of_the_copy_made_meanwhile_is_not_lost(shared: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    skills = module(shared, monkeypatch)
    rename = os.rename

    def edited_first(source: Path, target: Path) -> None:
        if Path(source).name == "frame-light" and Path(source).parent.name == "skills":
            shared.write(".agents", "frame-light", LIGHT + "Of Codex, just now.\n")
        rename(source, target)

    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    monkeypatch.setattr(os, "rename", edited_first)
    assert skills.sync(shared.root, codex=False).updated == []
    monkeypatch.setattr(os, "rename", rename)
    assert "just now" in shared.text(".agents", "frame-light")
    assert "edited" in skills.sync(shared.root, codex=False).asks and "just now" in shared.text(
        ".agents", "frame-light"
    )


@pytest.mark.parametrize("stop_at", [1, 2, 3, 4, 5])
def test_a_copy_cut_short_loses_nothing_and_is_finished_the_next_time(
    shared: Project, monkeypatch: pytest.MonkeyPatch, stop_at: int
) -> None:
    # The host stops a hook at its time limit: nothing after that point runs, the clearing up included. The renames: the
    # old copy aside, its two secrets to the new one, the new one in place; the fifth does not come.
    skills = module(shared, monkeypatch)
    rename, calls = os.rename, []

    def stopped(source: Path, target: Path) -> None:
        calls.append(source)
        if len(calls) == stop_at:
            raise KeyboardInterrupt
        rename(source, target)

    secrets = ("one/.env", "two/.env")
    for name in secrets:
        shared.write(".claude", "frame-light", "x", name.replace(".env", "a.md"))
    shared.claude("Stop")
    for name in secrets:
        shared.write(".agents", "frame-light", name, name)
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    monkeypatch.setattr(os, "rename", stopped)
    monkeypatch.setattr(skills, "restore", lambda part: None)
    if stop_at < 5:
        with pytest.raises(KeyboardInterrupt):
            skills.sync(shared.root, codex=False)
    else:
        skills.sync(shared.root, codex=False)
        assert len(calls) == 4
    monkeypatch.setattr(os, "rename", rename)
    answer = shared.claude("Stop")
    assert "decision" not in answer and "Later." in shared.text(".agents", "frame-light")
    assert [shared.text(".agents", "frame-light", name) for name in secrets] == list(secrets)
    assert [path.name for path in (shared.root / ".agents/skills").iterdir()] == ["frame-light"]


@pytest.mark.parametrize("theirs", [False, True])
def test_a_secret_is_not_lost_when_the_folder_came_back_by_itself(
    shared: Project, monkeypatch: pytest.MonkeyPatch, theirs: bool
) -> None:
    # Stopped with the old folder aside; before the next run `git checkout` puts the folder of the skill back.
    skills = module(shared, monkeypatch)
    rename = os.rename

    def stopped(source: Path, target: Path) -> None:
        if Path(source).name == ".env":
            raise KeyboardInterrupt
        rename(source, target)

    shared.write(".agents", "frame-light", "the old secret", ".env")
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    monkeypatch.setattr(os, "rename", stopped)
    monkeypatch.setattr(skills, "restore", lambda part: None)
    with pytest.raises(KeyboardInterrupt):
        skills.sync(shared.root, codex=False)
    monkeypatch.setattr(os, "rename", rename)
    shared.write(".agents", "frame-light")
    if theirs:
        shared.write(".agents", "frame-light", "a new secret", ".env")
    shared.claude("Stop")
    found = sorted(path.read_text(encoding="utf-8") for path in (shared.root / ".agents").rglob(".env"))
    assert found == (["a new secret", "the old secret"] if theirs else ["the old secret"])
    assert shared.text(".agents", "frame-light", ".env") == found[0] and "Later." in shared.text(
        ".agents", "frame-light"
    )


def test_a_file_where_the_copy_has_a_secret_stops_the_update_with_a_word(shared: Project) -> None:
    for name in ("one/a.md", "scripts/a.md"):
        shared.write(".claude", "frame-light", "x", name)
    shared.claude("Stop")
    for name in ("one/.env", "scripts/.env"):
        shared.write(".agents", "frame-light", name, name)
    shutil.rmtree(shared.path(".claude", "frame-light", "scripts"))
    shared.write(".claude", "frame-light", "a file now", "scripts")
    assert "frame-light" in shared.claude("Stop")["reason"] and shared.claude("Stop") == {}
    for name in ("one/.env", "scripts/.env"):
        assert shared.text(".agents", "frame-light", name) == name
    shared.path(".agents", "frame-light", "scripts/.env").unlink()
    shared.claude("Stop")
    assert shared.text(".agents", "frame-light", "scripts") == "a file now"
    assert shared.text(".agents", "frame-light", "one/.env") == "one/.env"


def test_a_folder_of_the_user_with_our_prefix_is_not_cleared_away(shared: Project) -> None:
    mine = shared.write(".agents", ".duck-factory-notes", "mine", "old/frame-light/mine.md")
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    shared.claude("Stop")
    assert mine.read_text(encoding="utf-8") == "mine" and "Later." in shared.text(".agents", "frame-light")


def test_a_skill_that_fails_in_any_way_does_not_stop_the_others(
    shared: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    skills = module(shared, monkeypatch)
    shared.write(".claude", "aaa")
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    read = skills.read

    def broken(folder: Path) -> object:
        if folder.name == "aaa":
            raise ValueError
        return read(folder)

    monkeypatch.setattr(skills, "read", broken)
    assert skills.sync(shared.root, codex=False).updated == ["frame-light"]


def test_the_step_has_a_time_limit(shared: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    # The project rules of Codex wait for this step, and the host stops the whole hook at 10 seconds.
    skills = module(shared, monkeypatch)
    assert skills.SECONDS <= 5
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    monkeypatch.setattr(skills, "SECONDS", -1)
    assert skills.sync(shared.root, codex=False).updated == []


@pytest.mark.skipif(sys.platform != "linux", reason="names that are not UTF-8")
def test_one_bad_skill_takes_nothing_from_the_others_and_from_the_rules(project: Project) -> None:
    project.rule()
    for name in ("aaa", "zzz", os.fsdecode(b"\xff-name")):
        project.write(".claude", name, LIGHT.replace("frame-light", "light"))
    project.write(".claude", "aaa", "x", os.fsdecode(b"\xff.md"))
    assert "Check the invoice first." in told(project.codex())
    for name in ("aaa", "zzz"):
        project.write(".claude", name, LIGHT + "Later.\n")
    project.claude("Stop")
    assert "Later." in project.text(".agents", "aaa") and "Later." in project.text(".agents", "zzz")


def test_a_skill_codex_would_not_list_is_named_every_time(project: Project) -> None:
    # Codex drops a skill with no front matter or no description from its list and says nothing of it.
    project.write(".claude", "bare", "# No front matter\n")
    project.write(".claude", "silent", "---\nname: silent\n---\n")
    for _ in range(2):
        text = told(project.codex())
        assert "bare (.claude/skills/bare/SKILL.md)" in text and "silent (.claude" in text
    assert not project.path(".agents", "bare").exists()
    project.write(".claude", "frame-light")
    project.codex()
    project.write(".claude", "frame-light", "---\nname: frame-light\n---\n")  # taken out of a skill already copied
    reason = project.claude("Stop")["reason"]
    assert "frame-light" in reason and "description" in reason and project.claude("Stop") == {}
    assert project.text(".agents", "frame-light") == LIGHT  # and Codex still lists the copy
    for side in (".claude", ".agents"):  # the same on both sides before the hook ever ran: a copy all the same
        project.write(side, "silent", "---\nname: silent\n---\n")
    project.claude("Stop")
    project.write(".claude", "silent", LIGHT)
    project.claude("Stop")
    assert project.text(".agents", "silent") == LIGHT


def test_a_lost_memory_of_the_copies_harms_nothing(shared: Project) -> None:
    shutil.rmtree(shared.home / "cache")
    assert shared.claude("Stop") == {}  # the same on both sides: known again
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    shared.claude("Stop")
    assert "Later." in shared.text(".agents", "frame-light")


@pytest.mark.parametrize(
    "broken", ["not a database", "[]", '{"frame-light": null}', '{"frame-light": "ab"}', "{bad", b"{\xff}"]
)
def test_a_broken_memory_takes_no_reminder_and_begins_again(shared: Project, broken: str | bytes) -> None:
    shared.rule()
    (store,) = [path for path in (shared.home / "cache").rglob("*.sqlite") if "skills" in str(path.parent)]
    if broken == "not a database":
        store.write_text(broken * 100, encoding="utf-8")
    else:
        with sqlite3.connect(store) as db:
            db.execute("UPDATE copies SET state=CAST(? AS TEXT)", (broken,))
    assert "Check the invoice first." in told(shared.codex())
    shared.claude("Stop")
    if broken == '{"frame-light": "ab"}':  # not taken for a copy the user deleted
        shutil.rmtree(shared.path(".agents", "frame-light").parent)
        shared.write(".agents", "of-codex")
        with sqlite3.connect(store) as db:
            db.execute("UPDATE copies SET state=?", (broken,))
        assert "copied for Codex: frame-light" in shared.claude("Stop")["systemMessage"]
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    shared.claude("Stop")
    assert "Later." in shared.text(".agents", "frame-light")


def test_two_agents_at_once_do_not_tear_a_skill(shared: Project) -> None:
    stores = [path for path in (shared.home / "cache").rglob("*.sqlite") if "skills" in str(path.parent)]
    assert len(stores) == 1
    shared.write(".claude", "frame-light", LIGHT + "Later.\n")
    with sqlite3.connect(stores[0]) as other:  # the other agent is copying now
        other.execute("BEGIN IMMEDIATE")
        assert shared.claude("Stop") == {} and shared.text(".agents", "frame-light") == LIGHT
        other.rollback()
    shared.claude("Stop")
    assert "Later." in shared.text(".agents", "frame-light")


def test_nothing_is_said_after_a_compaction_and_with_no_skills(project: Project) -> None:
    assert project.codex() == {} and project.claude("Stop") == {} and not (project.root / ".agents").exists()
    project.write(".claude", "frame-light")
    assert project.run(CODEX, "SessionStart", source="compact") == {}


def test_descriptions_are_read_in_each_form_and_the_text_stays_short(project: Project) -> None:
    project.write(
        ".claude", "folded", "---\nname: folded\ndescription: >-\n  Use when the text\n  is folded.\nother: x\n---\n"
    )
    project.write(".claude", "quoted", '---\nname: quoted\ndescription: "Use: with a colon."\n---\n')
    text = told(project.codex())
    assert "folded: Use when the text is folded. (" in text
    assert "quoted: Use: with a colon. (" in text
    for i in range(80):
        name = f"skill-{i:02d}"
        project.write(".claude", name, f"---\nname: {name}\ndescription: {'long words ' * 60}\n---\n")
    text = told(project.codex())
    assert len(text.encode("utf-8")) <= 9000
    assert all(f"skill-{i:02d}" in text for i in range(80))


def test_very_many_skills_do_not_push_out_the_rules(project: Project) -> None:
    project.rule()
    for i in range(450):
        name = f"skill-{i:03d}-" + "x" * 50
        project.write(".claude", name, f"---\nname: {name}\ndescription: Use it.\n---\n")
    text = told(project.codex())
    assert "Check the invoice first." in text and "more: look in .agents/skills" in text
    assert len(text.encode("utf-8")) <= 10_000
    shutil.rmtree(project.root / ".claude/skills")
    reason = project.claude("Stop")["reason"]
    assert "skill-029" in reason and "420 more" in reason and len(reason) < 4000


def test_the_rules_of_the_project_still_come_with_the_skills(project: Project) -> None:
    project.write(".claude", "frame-light")
    project.rule()
    text = told(project.codex())
    assert "Check the invoice first." in text and "frame-light" in text


def test_long_rules_leave_room_for_the_skills(project: Project) -> None:
    # The host cuts the message at 64 KiB; what is cut would be the skills at its end.
    for i in range(22):
        name = f"skill-{i:02d}"
        project.write(".claude", name, f"---\nname: {name}\ndescription: {'long words ' * 26}\n---\n")
    for i in range(9):
        rule = project.root / f".claude/rules/long-{i}.md"
        rule.parent.mkdir(exist_ok=True)
        rule.write_text("# Long\n" + "Check the invoice first.\n" * 330, encoding="utf-8")
    text = told(project.codex())
    assert "skill-21" in text and "Rule " in text and len(text.encode("utf-8")) <= 64 * 1024


def flat(path: str) -> str:
    return " ".join((ROOT / path).read_text(encoding="utf-8").split())


def test_claude_code_runs_the_hook_at_the_start_and_at_the_end_of_a_turn() -> None:
    hooks = json.loads((ROOT / "plugins/duck-factory/hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
    command = 'python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/project_skills.py"'
    for event, matcher in (("SessionStart", "startup|resume|clear|fork"), ("Stop", "")):
        runs = [(group.get("matcher", ""), hook["command"]) for group in hooks[event] for hook in group["hooks"]]
        assert (matcher, command) in runs, event


def test_the_documents_say_where_a_project_skill_lives() -> None:
    for plugin in ("duck-factory", "duck-factory-codex"):
        skill = flat(f"plugins/{plugin}/skills/docs/SKILL.md")
        assert (
            "**Project skills.** Claude Code reads `.claude/skills/`. Codex does not: it looks in `.agents/skills/`."
            in skill
        ), plugin
        assert "`.claude/skills/<name>/`, the main folder" in skill and "Never a link" in skill, plugin
        audit = flat(f"plugins/{plugin}/skills/docs/audit.md")
        assert (
            "**Project skills**" in audit and "Not a finding: a skill with `disable-model-invocation: true`" in audit
        ), plugin
    for guide in ("README.md", "README.ru.md"):
        text = flat(guide)
        for key in (
            ".codex/skills/",
            "2000",
            "8000",
            "disable-model-invocation",
            "scripts/project_skills.py",
            "/clear",
        ):
            assert key in text, (guide, key)
    assert "compare it with the names in your skills list" in flat("README.md")
    assert "A copy you delete is not made again, unless somebody had edited it or the whole folder" in flat("README.md")
    assert "2000 files and folders" in flat("README.md")
