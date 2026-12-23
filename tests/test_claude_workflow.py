"""What the Claude Code plugin took from the Codex one on 15.12: the scripts as byte copies, the reminder of a review
on resume, the rules of the review and grill skills that stop needless rounds and questions."""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/duck-factory"
CODEX = ROOT / "plugins/duck-factory-codex"


def test_the_two_plugins_carry_the_same_shared_scripts() -> None:
    # One script, two copies: a fix in one plugin that does not reach the other is a bug waiting.
    names = {path.name for path in (PLUGIN / "scripts").glob("*.py")}
    codex = {path.name for path in (CODEX / "scripts").glob("*.py")}
    assert codex - names == {"area_rules.py", "docs_changes.py"}
    assert names - codex == {"codex_task.py"}  # the Codex task of Claude Code's skills; Codex runs sub-agents
    # The long-plan extension and equality of the rest of context_hooks.py are tested in test_skills.
    for name in (names & codex) - {"context_hooks.py"}:
        assert (PLUGIN / "scripts" / name).read_bytes() == (CODEX / "scripts" / name).read_bytes(), name


def test_the_review_state_reminder_is_registered_for_a_resume_and_a_compaction(tmp_path: Path) -> None:
    hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    (entry,) = [e for e in hooks if any("review_state.py" in h["command"] for h in e["hooks"])]
    assert re.fullmatch(entry["matcher"], "resume") and re.fullmatch(entry["matcher"], "compact")
    assert not re.fullmatch(entry["matcher"], "startup")  # a new session may be about something else
    assert entry["hooks"][0]["command"] == 'python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/review_state.py"'
    state = tmp_path / ".tmp" / "review" / "r1" / "state.md"
    state.parent.mkdir(parents=True)
    state.write_text("Status: active\nReview state: 1\nRound: 2\n", encoding="utf-8")
    event = {"hook_event_name": "SessionStart", "source": "resume", "cwd": str(tmp_path)}
    done = subprocess.run(
        [sys.executable, "-I", "-B", str(PLUGIN / "scripts/review_state.py")],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Review in progress" in done.stdout and ".tmp/review/r1/state.md" in done.stdout


def words(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def between(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


RULE = (
    "a `CLAUDE.md` with whatever it takes in with `@`, or an `AGENTS.md` where no `CLAUDE.md` and no `CLAUDE.local.md` "
    "lies in its folder or above it"
)
REVIEW = PLUGIN / "skills/review/SKILL.md"
GRILL = PLUGIN / "skills/grill/SKILL.md"


def test_a_repeat_round_runs_only_after_a_confirmed_bug_and_a_clean_round_ends_the_review() -> None:
    # 15.12, the review of 0.6.7: four repeat rounds, none found a bug of ordinary use in the hook, and the question
    # after the third came with nothing to decide. The owner: "rounds while bugs are found".
    text = words(REVIEW)
    rounds = between(text, "**Which fixes get a repeat round.**", "**The state of the review**")
    for part in (
        "The fixes of the first round always do",
        "only when that round confirmed (step 3) a bug of ordinary use, a fix that did not remove its bug, or one that",
        "would lose data, money or access, is a security risk or breaks what the change is for",
        "The fixes of rare ones, and of tests that did not fail without their fix, start no round",
        "their own tests (step 1) and the full suite (step 2) check them",
        "A round that leaves nothing to fix is the last one, whatever its number",
        "The user can ask for one more round at any time",
    ):
        assert part in rounds, part
    stop = between(text, "After the third repeat round", "Do not fix in circles.")
    assert "when it too confirmed a bug that starts a round, stop and ask before any more fixes" in stop
    assert "stop and ask in any case" not in text  # a clean third round has nothing to ask
    row = next(line for line in REVIEW.read_text(encoding="utf-8").splitlines() if line.startswith("| repeat |"))
    assert "after the first fixes and qualifying later fixes (step 4)" in row  # the conditions stand in one place
    rare = between(text, "In a repeat round the reviewers mark", "When a round leaves")
    assert "is not a security risk and does not break what the change is for" in rare  # never on the rare list


def test_a_reviewer_with_no_result_is_started_once_more_and_a_report_only_review_has_no_rule() -> None:
    # 15.12: the adversarial reviewer died with exit 0 and no result; the owner: "one retry, then into the report".
    text = words(REVIEW)
    gap = between(text, "**A reviewer that gave no result**", "## 3.")
    for part in (
        "for another reason than those above - it died, or gave nothing in its time limit and was stopped",
        "has checked nothing: that is not a clean pass",
        "alone it does not make Codex unavailable",
        "Start it once more",
        "name the gap in the report, under what was not covered",
        "is not a question to the user and does not keep the review open",
    ):
        assert part in gap, part
    wait = between(text, "**Waiting for Codex.**", "**Reviewers per group**")
    assert "A file that ends with code 0 and holds no result is a reviewer that gave no result as well" in wait
    assert "The call's notice is for those Codex tasks only" in wait and "Its notice" not in wait
    report = between(text, "## 5. Report", "## Rules")
    assert "a reviewer that gave no result" in report
    assert "A report that leaves nothing to decide ends without a question" in report
    # A rule for a report-only review stood here for three review rounds and each found a new neighbour case, while
    # without it the agent already gave a report with no question 3 of 3 times: the owner took the rule out (16.12).
    # 22.12: the review now fixes by itself, so one sentence at the top says when it must not.
    assert "report only" not in text and "report-only" not in text
    assert "when step 4 changed nothing, skip this step" in between(text, "5. The project's tests", "The repeat brief")


def test_the_review_state_has_the_header_the_hook_reads_and_names_the_plan() -> None:
    raw = REVIEW.read_text(encoding="utf-8")
    header = raw.split("```text\nStatus: active\n", 1)[1].split("```", 1)[0]
    header = "Status: active\n" + header
    assert header.splitlines() == [
        "Status: active",
        "Review state: 1",
        "Round: 1",
        "Pending decisions: 0",
        "Open fixes: 0",
        "Pending checks: 1",
        "Simplification: pending",
    ]
    path, modules = list(sys.path), set(sys.modules)
    sys.path.insert(0, str(PLUGIN / "scripts"))
    try:
        import review_state  # the script that reads the header: a closed one must pass it, with the plan below
    finally:  # the script adds its folder to the path itself: later tests must not import this copy by name
        sys.path[:] = path
        for name in set(sys.modules) - modules:
            del sys.modules[name]
    closed = header.replace("Pending checks: 1", "Pending checks: 0").replace("pending", "done")
    assert review_state.CLOSED.fullmatch(closed.split("\n", 1)[1].rstrip("\n"))
    text = " ".join(raw.split())
    state = between(text, "**The state of the review**", "In a repeat round the reviewers mark")
    for part in (
        "the header below - a first line `Status: active` and six lines under it, no second `Status` line",
        "and under it, after a blank line, in free words",
        "the path of the plan the change is checked against",
        "on a resume or after a compaction one that says `done` with work left",
        "`Status: done` needs every count at 0 and the simplification `done` or `skipped`",
        "`done` once the closing step 4 has run, also when it changed nothing",
        "or `skipped` when it does not run: the user wanted nothing changed, or the first round left nothing to fix",
        "the confirmed bugs not yet fixed",
        "set the header right by the reports and the user's last answer before you go on",
    ):
        assert part in state, part
    check = between(text, "**Plan check**", "Write this brief to")
    assert "or in the review's `state.md`" in check and "of two plans that fit never pick one by its date" in check


def test_call_sites_count_new_files_and_nested_lists_have_their_flags(tmp_path: Path) -> None:
    text = words(REVIEW)
    sites = between(text, "**Call sites**", "**One-way door**")
    command = re.search(r"`(git grep [^`]*<name>[^`]*)`", sites)
    assert (
        command and "A search that failed - an error, not the exit code 1 of no match - is not zero call sites" in sites
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "color.grep", "always"], cwd=tmp_path, check=True)
    (tmp_path / "engine.py").write_text("def refresh(): pass\n" + "refresh()\n" * 21, encoding="utf-8")
    found = subprocess.run(
        command[1].replace("<name>", "refresh").split(), cwd=tmp_path, capture_output=True, text=True, check=True
    )
    assert len(found.stdout.splitlines()) == 22  # the definition and 21 uses, in a file git does not track yet
    nested = between(text, "**A list in a `CLAUDE.md` or an `AGENTS.md` below the root**", "**Final review.**")
    assert "`--critical-in api '/auth.py'`" in nested and "`--security-in` the same way" in nested
    assert "a parent's before its children's" in nested and "a line with `!` takes a path out again" in nested
    assert "not a file under a folder that a parent's list names whole" in nested  # git cannot take it out
    assert "`.claude/CLAUDE.md` is the root's own file: its lists go with `--critical` and `--security`" in nested
    assert "takes a path out again where a `.gitignore` would" in nested
    paths = between(text, "**Critical paths**", "**Security paths**")
    # One rule for where the lists are read from, in place of a case for each file: four rounds found a new pair.
    assert "in its instruction files, the ones Claude Code loads: " + RULE in paths
    assert "under a `Security paths` heading in the same files" in text
    assert "holds for that file's folder" in nested
    assert "a list in a file taken in with `@` belongs to the file that takes it in" in nested
    assert "and with it there the root has a `CLAUDE.md`" in nested


def test_grill_takes_a_list_approved_wholesale_and_shows_its_size_without_a_question() -> None:
    # 15.12: after "work on the proposals" grill asked which of the four tasks to do; the owner chose all four. The
    # owner: "a summary without a question". The case of usage-fixes.md - twenty questions about work nobody wanted -
    # keeps its guard: the sizes stand before the first question.
    scope = between(words(GRILL), "**Settle what to do before how.**", "## Load the skills")
    for part in (
        "a list they have seen and approved wholesale",
        "Do not ask whether to do them",
        "For a list approved wholesale, give before the first question about how a short summary, with no question",
        "what the user gets and how large it is in what it touches",
        "and the one you would postpone. The user can object in a word",
        "for every task the user has not plainly agreed to",
        "the approval does not say which list it means",
        "the wording of the tasks is yours and the user has not approved it",
        "they saw your list and answered without saying which of it to do",
        "the rest of that list is dropped, not asked about",
        "picking none means doing none of them",
        "Twenty questions about work nobody wanted",
    ):
        assert part in scope, part
    assert scope.index("a short summary") < scope.index("The first round asks only about scope")


def test_the_readmes_describe_the_new_rules_in_both_languages() -> None:
    # The review of 15.12: the README promised Claude Code the old pair of instruction files, and nothing pinned its
    # words on the rounds, the summary of grill and the state of a review.
    english = words(ROOT / "README.md")
    russian = words(ROOT / "README.ru.md")
    for part in (
        "after a third repeat round that confirmed a bug which calls for one more",
        "The next repeat round runs only when the last one confirmed a bug of ordinary use, a fix that did not remove",
        "a round that leaves nothing to fix is the last one, whatever its number",
        "what it took, the size of each task and the one it would postpone",
        "For whatever you have not plainly agreed to, the first round asks which of it to do at all",
        "In both hosts the pair of `CLAUDE.md`",
        "After you approved a list wholesale, sums up what it took and how large each task is, with no question",
        "in the request, or in your answer to a list",
        "A reviewer that gave no result for another reason - it died",
        "the Codex CLI 0.180 or later, `codex` on PATH",
        "a model error, a Codex older than 0.180 or a failed turn (`[codex] Turn failed.`): the skill does not retry",
        "skipped when the simplification changed nothing",
        "is started once more; if it gives nothing again, the gap is named in the report",
        "the newest three reviews in progress or marked done with work left",
        "`AGENTS.override.md` when it exists - edits to the ordinary `AGENTS.md` then trigger no reminder",
        "A list in a `CLAUDE.md` or an `AGENTS.md` below the root holds for that file's folder",
        "and one in a file taken in with `@` belongs to the file that takes it in",
        "(a `CLAUDE.md`, or the `AGENTS.md` Claude Code loads in its place)",
    ):
        assert part in english, part
    for part in (
        "\u0421\u043b\u0435\u0434\u0443\u044e\u0449\u0438\u0439 \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u044b\u0439 \u043a\u0440\u0443\u0433 \u0438\u0434\u0451\u0442, \u0442\u043e\u043b\u044c\u043a\u043e \u0435\u0441\u043b\u0438 \u043f\u0440\u043e\u0448\u043b\u044b\u0439 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u043b \u043e\u0448\u0438\u0431\u043a\u0443 \u043e\u0431\u044b\u0447\u043d\u043e\u0439 \u0440\u0430\u0431\u043e\u0442\u044b, \u0438\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0438\u0435, \u043d\u0435 \u0443\u0431\u0440\u0430\u0432\u0448\u0435\u0435",
        "\u0430 \u043a\u0440\u0443\u0433, \u043f\u043e\u0441\u043b\u0435 \u043a\u043e\u0442\u043e\u0440\u043e\u0433\u043e \u043d\u0435\u0447\u0435\u0433\u043e \u0447\u0438\u043d\u0438\u0442\u044c, \u2014 \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0439, \u043a\u0430\u043a\u043e\u0439 \u0431\u044b \u043e\u043d \u043d\u0438 \u0431\u044b\u043b \u043f\u043e \u0441\u0447\u0451\u0442\u0443",
        "\u0447\u0442\u043e \u0432\u0437\u044f\u043b, \u0440\u0430\u0437\u043c\u0435\u0440 \u043a\u0430\u0436\u0434\u043e\u0439 \u0437\u0430\u0434\u0430\u0447\u0438 \u0438 \u043a\u0430\u043a\u0443\u044e \u043e\u0442\u043b\u043e\u0436\u0438\u043b \u0431\u044b",
        "\u041e \u0442\u043e\u043c, \u043d\u0430 \u0447\u0442\u043e \u0442\u044b \u044f\u0432\u043d\u043e \u043d\u0435 \u0441\u043e\u0433\u043b\u0430\u0441\u0438\u043b\u0441\u044f, \u043f\u0435\u0440\u0432\u044b\u0439 \u0440\u0430\u0443\u043d\u0434 \u0441\u043f\u0440\u0430\u0448\u0438\u0432\u0430\u0435\u0442",
        "\u0412 \u043e\u0431\u0435\u0438\u0445 \u043f\u0440\u043e\u0433\u0440\u0430\u043c\u043c\u0430\u0445 \u043f\u0430\u0440\u0430 \u0434\u043b\u044f `CLAUDE.md`",
        "\u0415\u0441\u043b\u0438 \u0442\u044b \u043e\u0434\u043e\u0431\u0440\u0438\u043b \u0441\u043f\u0438\u0441\u043e\u043a \u043e\u043f\u0442\u043e\u043c \u2014 \u0431\u0435\u0437 \u0432\u043e\u043f\u0440\u043e\u0441\u0430 \u043f\u043e\u0434\u0432\u043e\u0434\u0438\u0442 \u0438\u0442\u043e\u0433",
        "\u0432 \u0437\u0430\u043f\u0440\u043e\u0441\u0435 \u0438\u043b\u0438 \u0432 \u043e\u0442\u0432\u0435\u0442\u0435 \u043d\u0430 \u0441\u043f\u0438\u0441\u043e\u043a",
        "\u041f\u0440\u043e\u0432\u0435\u0440\u044f\u044e\u0449\u0438\u0439 \u0431\u0435\u0437 \u0440\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442\u0430 \u043f\u043e \u0434\u0440\u0443\u0433\u043e\u0439 \u043f\u0440\u0438\u0447\u0438\u043d\u0435 \u2014 \u0443\u043c\u0435\u0440",
        "Codex CLI 0.180 \u0438\u043b\u0438 \u043d\u043e\u0432\u0435\u0435",
        "\u043e\u0448\u0438\u0431\u043a\u0430 \u043c\u043e\u0434\u0435\u043b\u0438, Codex \u0441\u0442\u0430\u0440\u0448\u0435 0.180 \u0438\u043b\u0438 \u0441\u043e\u0440\u0432\u0430\u043d\u043d\u044b\u0439 \u0445\u043e\u0434 (`[codex] Turn failed.`): \u043d\u0430\u0432\u044b\u043a",
        "\u043f\u0440\u043e\u043f\u0443\u0441\u043a\u0430\u0435\u0442\u0441\u044f, \u0435\u0441\u043b\u0438 \u0443\u043f\u0440\u043e\u0449\u0435\u043d\u0438\u0435 \u043d\u0438\u0447\u0435\u0433\u043e \u043d\u0435 \u0438\u0437\u043c\u0435\u043d\u0438\u043b\u043e",
        "\u0437\u0430\u043f\u0443\u0441\u043a\u0430\u0435\u0442\u0441\u044f \u0435\u0449\u0451 \u0440\u0430\u0437; \u0435\u0441\u043b\u0438 \u0440\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442\u0430 \u0441\u043d\u043e\u0432\u0430 \u043d\u0435\u0442, \u043f\u0440\u043e\u0431\u0435\u043b \u043d\u0430\u0437\u0432\u0430\u043d \u0432 \u043e\u0442\u0447\u0451\u0442\u0435",
        "\u0442\u0440\u0438 \u043d\u043e\u0432\u0435\u0439\u0448\u0438\u0445 \u0440\u0435\u0432\u044c\u044e, \u0438\u0434\u0443\u0449\u0438\u0445 \u0438\u043b\u0438 \u043f\u043e\u043c\u0435\u0447\u0435\u043d\u043d\u044b\u0445 \u0437\u0430\u043a\u043e\u043d\u0447\u0435\u043d\u043d\u044b\u043c\u0438 \u043f\u0440\u0438 \u043e\u0441\u0442\u0430\u0432\u0448\u0435\u0439\u0441\u044f \u0440\u0430\u0431\u043e\u0442\u0435",
        "`AGENTS.override.md`, \u0435\u0441\u043b\u0438 \u043e\u043d \u0435\u0441\u0442\u044c, \u2014 \u0442\u043e\u0433\u0434\u0430 \u043f\u0440\u0430\u0432\u043a\u0430 \u043e\u0431\u044b\u0447\u043d\u043e\u0433\u043e `AGENTS.md` \u043d\u0430\u043f\u043e\u043c\u0438\u043d\u0430\u043d\u0438\u044f \u043d\u0435 \u0432\u044b\u0437\u044b\u0432\u0430\u0435\u0442",
    ):
        assert part in russian, part


DOCS = PLUGIN / "skills/docs"


def test_the_docs_skill_says_what_the_projects_claude_md_holds_and_when_it_is_written() -> None:
    # 16.12, the owner: "we have no setup of a new CLAUDE.md yet - look how Codex did it". The Codex plugin got a part
    # on AGENTS.md on 15.12; the Claude Code one said of a new project only "the entry files with the commands and
    # pointers", written after the review.
    guide = words(DOCS / "setup.md")
    part = between(guide, "## The project's `CLAUDE.md`", "### An example, after its checks")
    for text in (
        "The built-in `/init` drafts one from the code",
        "Where the project has only an `AGENTS.md` - Claude Code then loads that one - do not create `CLAUDE.md` beside it without asking",
        "write a short one at the root before the first test or line of code",
        "Only what the plan has settled",
        "No command and no link that does not exist yet",
        "on a resume never write it over",
        "After the code, before the review, set it right by the tree as it is and by the checks below",
        "With no file, show a draft ready to use and the path it will have",
        "a diff of only what has to change, each change with its evidence",
        "Write nothing before the user's yes to what you showed",
        "A request about `CLAUDE.md` alone starts no other document",
        "checked against the project's files and its CI",
        "the folder to run them from, what must be installed, and what success looks like",
        "Never deploy or spend money to check a guide",
        "No list of the `.claude/rules/` files: Claude Code loads a rule by its `paths:`",
        "these exact headings, and only for lists the user confirmed",
        "`app/\\[id\\]/route.ts`",
        "put `[redacted]` in place of a secret, a user name or an absolute path of this machine",
        "once a `CLAUDE.md` is there, Claude Code stops loading that `AGENTS.md`",
        "propose a `CLAUDE.md` that keeps those instructions - a first line `@AGENTS.md`, or their rules carried over",
        "do not change which files git tracks",
        "or the `.claude/CLAUDE.md` the project already keeps",
        "in every folder that has an `AGENTS.md` of its own",
        "and it names the documents this setup will create as they will be",
        "unless the plan says not to",
        "and again when an agreed fix changes one of these facts",
        "In a full setup this draft or diff is part of the proposal of step 4",
        "the project root for a root `CLAUDE.md` and for `.claude/CLAUDE.md`",
        "Not in it: personal preferences, user names, absolute paths of this machine, secrets and real credentials",
    ):
        assert text in part, text
    example = (DOCS / "setup.md").read_text(encoding="utf-8").split("### An example, after its checks")[1]
    assert "## Critical paths" in example and "## Security paths" in example and "| Area |" not in example
    new = between(guide, "## A new project", "## The project's `CLAUDE.md`")
    assert "write its `CLAUDE.md` first" in new
    assert "Create the other documents when the review is finished, before the final report" in new
    skill = words(DOCS / "SKILL.md")
    own = between(skill, "## The project's `CLAUDE.md`", "## Where each kind of fact lives")
    for text in (
        'read "The project\'s `CLAUDE.md`" in `setup.md`',
        "at the start of an approved new project and again before its review",
        "A request about that file alone starts no wider setup",
        "propose a short rule with the evidence",
        "Ask before you add a limit or name a critical or a security path",
    ):
        assert text in own, text
    audit = words(DOCS / "audit.md")
    assert "For an audit of `CLAUDE.md` alone, keep the inventory and the findings to that file" in audit
    assert "of the steps below do only what concerns it - not the script, the memory or the commit check" in audit
    grill = between(words(GRILL), "**A new project.**", "**With code**")
    assert (
        "The entry file of Claude Code is the exception: the `docs` skill writes a short one before the first test"
        in grill
    )
    assert "Give it a criterion of its own: the file is there and true to the code." in grill
    assert "checked in the review" not in grill  # the light tier has no plan check
    english, russian = words(ROOT / "README.md"), words(ROOT / "README.ru.md")
    notes = between(words(ROOT / "CHANGELOG.md"), "## 0.6.8", "## 0.6.7")
    assert RULE in notes and "`Critical paths` and `Security paths` lists are read from" in notes
    assert "a list in a `CLAUDE.md` or an `AGENTS.md` below the root holding for that file's folder" in notes
    assert "one in a file taken in with `@` belonging to the file that takes it in" in notes
    notes = between(words(ROOT / "CHANGELOG.ru.md"), "## 0.6.8", "## 0.6.7")
    assert (
        "`CLAUDE.md` \u0432\u043c\u0435\u0441\u0442\u0435 \u0441 \u0442\u0435\u043c, \u0447\u0442\u043e \u043e\u043d \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442 \u0447\u0435\u0440\u0435\u0437 `@`, \u043b\u0438\u0431\u043e `AGENTS.md` \u0442\u0430\u043c, \u0433\u0434\u0435 \u043d\u0438 \u0432 \u0435\u0433\u043e \u043f\u0430\u043f\u043a\u0435, \u043d\u0438 \u0432\u044b\u0448\u0435 \u043d\u0435\u0442 `CLAUDE.md` \u0438 `CLAUDE.local.md`"
        in notes
    )
    assert (
        "\u0441\u043f\u0438\u0441\u043e\u043a \u0432 `CLAUDE.md` \u0438\u043b\u0438 `AGENTS.md` \u043d\u0438\u0436\u0435 \u043a\u043e\u0440\u043d\u044f \u0434\u0435\u0439\u0441\u0442\u0432\u0443\u0435\u0442 \u0432 \u043f\u0430\u043f\u043a\u0435 \u044d\u0442\u043e\u0433\u043e \u0444\u0430\u0439\u043b\u0430"
        in notes
    )
    assert (
        "\u0430 \u0441\u043f\u0438\u0441\u043e\u043a \u0432 \u0444\u0430\u0439\u043b\u0435, \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0451\u043d\u043d\u043e\u043c \u0447\u0435\u0440\u0435\u0437 `@`, \u043e\u0442\u043d\u043e\u0441\u0438\u0442\u0441\u044f \u043a \u0442\u043e\u043c\u0443 \u0444\u0430\u0439\u043b\u0443, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u0435\u0433\u043e \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442"
        in notes
    )
    assert (
        "\u0441\u043f\u0438\u0441\u043a\u0438 `Critical paths` \u0438 `Security paths` \u0447\u0438\u0442\u0430\u044e\u0442\u0441\u044f \u0438\u0437"
        in notes
    )
    for text in (
        "writes a short `CLAUDE.md` before the first test or line of code",
        "shows a draft or a diff of only what has to change, and writes nothing before your yes",
        "A request about `CLAUDE.md` alone starts no other document",
        "gets its `CLAUDE.md` before the code and the other documents when the review is finished",
        "the other documents are written when the review is finished, before the final report",
        "proposes a `CLAUDE.md` that keeps those instructions",
        "secrets, user names and local paths are redacted in what it shows",
        "has a criterion of its own",
        "Claude Code would stop reading that `AGENTS.md`",
        "for `CLAUDE.md` the draft or the diff itself",
        "the ones Claude Code loads: " + RULE,
        "in the same files as the critical paths below",
    ):
        assert text in english, text
    for text in (
        "\u043f\u0438\u0448\u0435\u0442 \u043a\u043e\u0440\u043e\u0442\u043a\u0438\u0439 `CLAUDE.md` \u0434\u043e \u043f\u0435\u0440\u0432\u043e\u0433\u043e \u0442\u0435\u0441\u0442\u0430 \u0438 \u043f\u0435\u0440\u0432\u043e\u0439 \u0441\u0442\u0440\u043e\u043a\u0438 \u043a\u043e\u0434\u0430",
        "\u043f\u043e\u043a\u0430\u0437\u044b\u0432\u0430\u0435\u0442 \u0447\u0435\u0440\u043d\u043e\u0432\u0438\u043a \u0438\u043b\u0438 \u0434\u0438\u0444\u0444 \u0442\u043e\u043b\u044c\u043a\u043e \u0442\u043e\u0433\u043e, \u0447\u0442\u043e \u043d\u0430\u0434\u043e \u043f\u043e\u043c\u0435\u043d\u044f\u0442\u044c, \u0438 \u043d\u0438\u0447\u0435\u0433\u043e \u043d\u0435 \u043f\u0438\u0448\u0435\u0442 \u0434\u043e \u0442\u0432\u043e\u0435\u0433\u043e \xab\u0434\u0430\xbb",
        "\u041f\u0440\u043e\u0441\u044c\u0431\u0430 \u0442\u043e\u043b\u044c\u043a\u043e \u043e `CLAUDE.md` \u043d\u0435 \u0437\u0430\u0432\u043e\u0434\u0438\u0442 \u0434\u0440\u0443\u0433\u0438\u0445 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u043e\u0432",
        "\u043f\u043e\u043b\u0443\u0447\u0430\u0435\u0442 `CLAUDE.md` \u0434\u043e \u043a\u043e\u0434\u0430, \u0430 \u043e\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0435 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u044b \u2014 \u043a\u043e\u0433\u0434\u0430 \u0440\u0435\u0432\u044c\u044e \u0437\u0430\u043a\u043e\u043d\u0447\u0435\u043d\u043e",
        "\u043e\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0435 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u044b \u043f\u0438\u0448\u0443\u0442\u0441\u044f, \u043a\u043e\u0433\u0434\u0430 \u0440\u0435\u0432\u044c\u044e \u0437\u0430\u043a\u043e\u043d\u0447\u0435\u043d\u043e, \u043f\u0435\u0440\u0435\u0434 \u0438\u0442\u043e\u0433\u043e\u0432\u044b\u043c \u043e\u0442\u0447\u0451\u0442\u043e\u043c",
        "\u043f\u0440\u0435\u0434\u043b\u0430\u0433\u0430\u0435\u0442 `CLAUDE.md`, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u0441\u043e\u0445\u0440\u0430\u043d\u044f\u0435\u0442 \u044d\u0442\u0438 \u0438\u043d\u0441\u0442\u0440\u0443\u043a\u0446\u0438\u0438",
        "\u0441\u0435\u043a\u0440\u0435\u0442\u044b, \u0438\u043c\u0435\u043d\u0430 \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u0435\u0439 \u0438 \u043b\u043e\u043a\u0430\u043b\u044c\u043d\u044b\u0435 \u043f\u0443\u0442\u0438 \u0432 \u043f\u043e\u043a\u0430\u0437\u0430\u043d\u043d\u043e\u043c \u0432\u044b\u043c\u0430\u0440\u0430\u043d\u044b",
        "\u043f\u043e\u043b\u0443\u0447\u0430\u0435\u0442 \u0441\u0432\u043e\u0439 \u043a\u0440\u0438\u0442\u0435\u0440\u0438\u0439",
        "\u0438\u043d\u0430\u0447\u0435 Claude Code \u043f\u0435\u0440\u0435\u0441\u0442\u0430\u043b \u0431\u044b \u0447\u0438\u0442\u0430\u0442\u044c \u044d\u0442\u043e\u0442 `AGENTS.md`",
        "\u0430 \u0434\u043b\u044f `CLAUDE.md` \u0441\u0430\u043c \u0447\u0435\u0440\u043d\u043e\u0432\u0438\u043a \u0438\u043b\u0438 \u0434\u0438\u0444\u0444",
        "\u0442\u0435, \u0447\u0442\u043e \u0437\u0430\u0433\u0440\u0443\u0436\u0430\u0435\u0442 Claude Code: `CLAUDE.md` \u0432\u043c\u0435\u0441\u0442\u0435 \u0441 \u0442\u0435\u043c, \u0447\u0442\u043e \u043e\u043d \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442 \u0447\u0435\u0440\u0435\u0437 `@`, \u043b\u0438\u0431\u043e `AGENTS.md` \u0442\u0430\u043c, \u0433\u0434\u0435 \u043d\u0438 \u0432 \u0435\u0433\u043e \u043f\u0430\u043f\u043a\u0435, \u043d\u0438 \u0432\u044b\u0448\u0435 \u043d\u0435\u0442 `CLAUDE.md` \u0438 `CLAUDE.local.md`",
        "\u0421\u043f\u0438\u0441\u043e\u043a \u0432 `CLAUDE.md` \u0438\u043b\u0438 `AGENTS.md` \u043d\u0438\u0436\u0435 \u043a\u043e\u0440\u043d\u044f \u0434\u0435\u0439\u0441\u0442\u0432\u0443\u0435\u0442 \u0432 \u043f\u0430\u043f\u043a\u0435 \u044d\u0442\u043e\u0433\u043e \u0444\u0430\u0439\u043b\u0430",
        "\u0430 \u0441\u043f\u0438\u0441\u043e\u043a \u0432 \u0444\u0430\u0439\u043b\u0435, \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0451\u043d\u043d\u043e\u043c \u0447\u0435\u0440\u0435\u0437 `@`, \u043e\u0442\u043d\u043e\u0441\u0438\u0442\u0441\u044f \u043a \u0442\u043e\u043c\u0443 \u0444\u0430\u0439\u043b\u0443, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u0435\u0433\u043e \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442",
        "(`CLAUDE.md` \u043b\u0438\u0431\u043e `AGENTS.md`, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 Claude Code \u0437\u0430\u0433\u0440\u0443\u0436\u0430\u0435\u0442 \u0432\u043c\u0435\u0441\u0442\u043e \u043d\u0435\u0433\u043e)",
        "\u0432 \u0442\u0435\u0445 \u0436\u0435 \u0444\u0430\u0439\u043b\u0430\u0445, \u0447\u0442\u043e \u0438 \u043a\u0440\u0438\u0442\u0438\u0447\u043d\u044b\u0435 \u043f\u0443\u0442\u0438 \u043d\u0438\u0436\u0435",
    ):
        assert text in russian, text
