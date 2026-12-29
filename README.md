# duck_factory

A plugin for Claude Code and for Codex CLI (`duck-factory`). The sections below describe the Claude Code
version; [Codex](#codex) lists what differs. In Russian: [README.ru.md](README.ru.md). Changes by version:
[CHANGELOG.md](CHANGELOG.md). The measurements behind its choices: [BENCH.md](BENCH.md).

Four skills that make a small development pipeline for Claude Code: agree on the task before starting, keep the
project's documentation where it belongs and true, review the result once with a depth that fits the change, and
hand the work over to a fresh session. Two [hooks](#hooks) keep the plan and the state of the work through a context
compaction; others remind the agent of the documents a change leaves behind.

| Skill | When it runs | What it does |
|---|---|---|
| `grill` | by itself, before a non-trivial task, with or without code; or `/duck-factory:grill` | After you approved a list wholesale, sums up what it took and how large each task is, with no question; asks which of it to do at all about whatever you have not plainly agreed to; then interviews you one topic at a time - an explanation, then the question dialog under it, recommended option first - and writes to `docs/plans/` a one-page plan when the work changes code, else a short record of the decisions, steps and acceptance criteria. A large plan that changes code is checked by Codex before any code. |
| `review` | by itself, after a finished code change; or `/duck-factory:review` | Measures the change (code lines, files, call sites, reversibility), picks a tier, runs in parallel the built-in `/code-review`, Codex with the skill's brief and, from the normal tier, Codex's adversarial review (in a final review, a Codex and a Claude reviewer per group of files) plus a check against the plan, verifies every finding, fixes the confirmed bugs, checks the fixes again and reports once, at the end. It asks you only about decisions; asked just to check, it changes nothing. Also as a final review of all the work before a pull request, a merge or a release; a security pass when you say yes. |
| `docs` | by itself, when a change touches what a project document describes, before an edit of `CLAUDE.md`, `AGENTS.md`, a rule or `docs/`, when a plan closes, when a plan creates a new project; or `/duck-factory:docs audit`, `/duck-factory:docs setup` | Says which document holds which kind of fact - twelve kinds, each with its path - and what to update when something changes. `audit` runs a check script and proposes fixes file by file; `setup` creates the layers of documentation from the code, in a project with or without docs. Fixes after you agree. |
| `handoff` | only on `/duck-factory:handoff` | Writes `.tmp/handoff/<slug>.md` so a fresh session can continue: goal, constraints, decisions, what is done and how it was checked, what is in flight, the next step, rollback. The file starts by telling the next session to check it against reality. |

## Quick start

In Claude Code:

```bash
claude plugin marketplace add ilkruglov/duck_factory
claude plugin install duck-factory@duck-factory
```

Install `skill-restore` from [claude-skill-restore](https://github.com/ilkruglov/claude-skill-restore) next to it. Without
it, after a context compaction the `review` and `grill` skills go on from a cut text: Claude Code brings a skill back
cut at about 19,900 characters, and `review` is twice that long - its last steps, the fixes and the report, are past
the cut (see [Hooks](#hooks)).

```bash
claude plugin marketplace add ilkruglov/claude-skill-restore
claude plugin install skill-restore@claude-skill-restore
```

Skills that should run by themselves are picked far more reliably when your `CLAUDE.md` names them. Add lines
like these:

```markdown
- A non-trivial task (a new feature or module, a choice between approaches, a change in several places, an
  unclear goal): first the `duck-factory:grill` skill, then code.
- Review: the `duck-factory:review` skill, once after a finished code change, before the report and a commit.
- A change that touches what a project document describes, or an edit of `CLAUDE.md`, `AGENTS.md`, a rule or
  `docs/`: the `duck-factory:docs` skill, in the same change.
```

In Codex CLI:

```bash
codex plugin marketplace add ilkruglov/duck_factory
codex plugin add duck-factory@duck-factory
```

For long sessions add [codex-skill-restore](https://github.com/ilkruglov/codex-skill-restore): it delivers a skill in
full when it is chosen and restores the active skills after a compaction.

```bash
codex plugin marketplace add ilkruglov/codex-skill-restore
codex plugin add codex-skill-restore@codex-skill-restore
```

Open `/hooks` in Codex and review the installed code. For full functionality,
trust every hook of each plugin you installed after verifying it.
Codex can ask again when the package changes, even if the commands stay the same.
See [Updating Duck Factory in Codex](#updating-duck-factory-in-codex).

When Codex can receive a reply during a turn, `grill` and `review` wait for it and continue in that turn; only a reply
to the pending question that asks about it or says you do not follow ends the turn, with the answer. While you decide,
the agent can do only authorized work independent of the answer. If the session cannot wait, the final message lists the
questions still open, except after a question you asked back or an "I do not follow". A timeout never grants approval.
After compaction or resume, the agent checks pending decisions against your latest replies.

Lines for your `AGENTS.override.md` or `AGENTS.md`, so the skills run by themselves:

```markdown
- A non-trivial task (a new feature or module, a choice between approaches, a change in several places, an
  unclear goal): first the `grill` skill, then code.
- After your own finished code change, before the report and a commit: the `review` skill, once. When you were
  started as the reviewer of someone else's diff, the skill is not needed: just review.
- When asked to commit work already reviewed, use the `review` commit checks even in a new session.
  Do not repeat the review of unchanged work.
- A change that touches what a project document describes, or an edit of `AGENTS.md`, a rule or `docs/`: the
  `docs` skill, in the same change.
- Before any task, a short text answer included, compare it with the names in your skills list. If one fits, read
  its SKILL.md in full first, then answer.
- A new project skill for both agents goes to `.claude/skills/<name>/`, a skill for Codex alone to `.agents/skills/<name>/`.
```

The second sentence matters when another tool calls Codex as a reviewer: without it a plain review request could
start the whole skill.

In Claude Code, for a project with documents, run `/duck-factory:docs audit` once; on a new one, `/duck-factory:docs
setup`. A project that `grill` plans from scratch has its documents in the plan: it gets its `CLAUDE.md` before the code
and the other documents when the review is finished; the command is not needed.

In Codex, once you approve the plan for a new project, `grill` and `docs` use the project's existing
instructions or create `AGENTS.md` before the first code edit. See [Project instructions in Codex](#project-instructions-in-codex).

What else the plugin needs is under [Requirements](#requirements).

## The pipeline

1. `grill` loads the skills for the area, settles the decisions and writes the plan with acceptance criteria: a full
   one for code, a short record otherwise.
2. You approve the plan or the record; the work goes test first, and the documents it touches are updated in the
   same change (`docs`; a hook asks about a rule whose code changed while the rule did not).
3. `review` runs once, before the report or a commit: a failing test and a fix for each confirmed bug, the tests, and
   a short repeat review of the fixes only, round after round without a question; simplification once, at the end, by
   Codex and the agent.
4. One report: what was broken and fixed, and what is yours to decide.
5. When you accept the result, the plan is closed and its important decisions go to `docs/decisions.md`.
6. `handoff` when the work continues in another session.

Your approval stands where a choice is made: `grill` changes nothing until you confirm, a full plan is not consent to
start the work, and `review` fixes only confirmed bugs of the change it reviews. A fix that would change what was
agreed, reach other code, delete data or cannot be undone goes to you first, and a commit waits for your word.

## grill

Runs before a task that is not trivial: a new feature or module, a choice between approaches, a change in several
places, work without code that takes more than a few steps (research, a document, a setup), an unclear goal. For a
bug fix or a small clear edit it says the task is clear and steps aside. Either way, in a git repository it first
looks at `git status`: if accepted work of another task is not committed yet, it asks whether to commit it, so that
the ordinary review of the new task reads only the new change (in a plan mode the commit waits until the mode ends).

How a session goes:

0. **What to do, before how.** Tasks you named yourself - in the request, or in your answer to a list ("do the first
   and the third") - are taken as they are, and so is a list you approved wholesale ("do everything" about a backlog,
   a list of suggestions, someone else's plan): for such a list the agent sums up, before the first design question,
   what it took, the size of each task and the one it would postpone, and you can object in a word. For whatever you
   have not plainly agreed to, the first round asks which of it to do at all: when it is unclear which list your
   approval meant, or when the tasks are the agent's own and you have not approved them. Design questions come after
   that.
1. **Skills for the area.** If the task touches something another installed skill covers (a framework, a kind
   of system, the project's design rules), that skill is loaded first: it changes which questions are worth
   asking.
2. **Facts first.** Anything that can be looked up in the code, configs or logs is looked up, not asked. A
   decision already made - in the decisions of an earlier accepted plan, or in the project's rules - is taken from
   there, with its source, not asked again; when two plans disagree, you are asked.
3. **One topic at a time**, the most consequential first. First an explanation in text, in full sentences and plain
   words, usually 120 to 300 of them: what happens now, on a real case from your product, and what is wrong with it or
   what you cannot do today; what the agent proposes, what will be different for you once it is done, and why; what
   each other option would lead to in the same case; what it costs you and what the agent did not check. Before
   writing, the agent turns a choice between ways to build something into the question behind it - what you want to
   happen - and leaves out every fact that would not change your answer; you can ask about any of it. Right under it
   the question dialog: one short question, two or three choices, the recommended one first, each a reminder of what
   the text explained. The last option is "Wait, I will study it": it closes the dialog, the agent says in one line that it waits, and you read the explanation and answer in a message whenever you like. A choice about how something looks or reads
   comes with a sample of each option, not a description. If you answer with a question or say you do not follow, the
   agent answers it in text, says whether that changes its recommendation and what a "yes" takes, and ends the turn
   with that answer: until your next message it asks nothing, and a turn that a hook or a finished background task
   starts does not count as your message. Your next message is the choice: another question or "I still do not follow"
   is answered the same way, and the question comes again only when your answer to it leaves the choice unclear. After
   your answer the next explanation starts with one line - which topic is settled and roughly how many decisions are
   left; the word "enough" settles the rest by the agent's recommendations, and the answers you gave stand. A decision
   that comes up during the work, or a finding of a review that is a decision, is asked by the same rules; when the
   same turn also reports work done, the report comes first and the explanation stands apart from it, right above the
   question. With text-only delivery, the topics that do not hang on your answers come in one message, each question
   under its explanation, numbered and worded so that "yes" accepts the recommendation.
4. **Confirmation**: the decisions and the defaults taken without asking, in text above one short question; for work
   without code it shows the short record itself, and your yes starts the work.
5. **The plan** in `docs/plans/<slug>.md`. Whether that folder is in git is your project's choice: leave it tracked
   and the other participants get the plans with the work, or add `docs/plans/` to `.gitignore` before the first plan
   is committed and they stay local (in a public repository, say). When work that changes program code creates a
   project, the plan takes the project's documents as a default and names them in an acceptance criterion; a short
   `CLAUDE.md` is written before the code and has a criterion of its own, the other documents are written when the
   review is finished, before the final report. When the work changes program code - a hook, a
   service, a script in the repository, CI, a config, prompt or data file the code reads - a full plan of one page:

```markdown
# Export notes

Status: active

Source: "add export of the notes to CSV and JSON, the format chosen on the command line"

Decided before: searched 6 plans and 1 rule file; taken: no new dependencies (docs/plans/list-command.md);
conflicts: none

Goal: `notes export --format csv|json` prints all notes to stdout.

Skills used: none

Decisions:
- CSV through the standard csv module, fields id,title,text - no new dependency.
- An empty store exports an empty set, not an error - same as `list`.

Taken by default, not asked:
- `--format` is required - no obvious default between the two.

Not touching: the storage format, the add and list commands.

Acceptance criteria (each checked by a test, by a command, or by the user looking at a named result):
- `notes export --format csv` prints a header and one row per note - tests/test_cli.py::test_export_csv
- An unknown format exits with an argparse error - tests/test_cli.py::test_export_bad_format

Risks and open questions: none
```

For a skill, a prompt the project's code does not read, a document, slides, research or a setup - also with tests or checks next
to them - the agent writes a short record instead, the plan it works by: the decisions (a default marked as such),
the steps and the acceptance criteria, each with its check. It comes back after a compaction like a full plan, and
the report at the end goes through its criteria.

```markdown
# Review composition from the bench

Status: active

Source: "let's do as you propose"

Decided before: searched 12 plans and 2 rule files; none found

Decisions:
- Codex always gets the brief, one for the whole change.
- The adversarial review from the normal tier; the agent writes the focus (by default).

Steps:
1. The tier table and step 2 of the review skill.
2. Both READMEs and changelogs.

Acceptance criteria:
- The tests pass - `uv run pytest -q`.
- You accept the list of behaviour changes - you look at it.
```

`Status` is `active` until you accept the result (`done`) or cancel the work (`dropped`). The keys of the plan -
`Status`, `Source`, `Decisions` and the rest - stay in English whatever the language of the plan: the
[hooks](#hooks) read `Status`, and `grill` itself looks for the `Decisions` of earlier plans. `Source` quotes your
words that ask for the task; `Decided before` says where the skill looked for earlier decisions and what it took. A criterion only a person can judge - how a text reads, whether a setup is convenient - is
checked by showing you a named result.

For a large task that changes code (a new module, an approach that is costly to reverse, more than a session of
work) the plan is then checked by Codex against the repository, read-only. Its findings that are decisions come
back to you as questions. If Codex cannot run, fails or gives no result, the skill says so in one line, writes
`Not reviewed: <the reason>` into the plan and goes on. A plan with no code in it is not sent to Codex.

While working by the plan, the skill does not change a decision silently, redoes without asking what plainly
does not do what the agreed plan says, and ends the report by going through the acceptance criteria one by one.

## review

Runs once after a finished code change. It answers three questions: is there a bug, does the change match the
plan, and can each finding be proved.

### How the tier is picked

The skill measures everything uncommitted (modified, staged and new files) and prints the result in one line:

`Review: normal - 132 code lines, 3 files, 7 call sites, reversible. Decided by: over 50 code lines.`

The counting is done by the plugin's script `scripts/review_measure.py`: code lines, files, groups, the critical and
security paths the change touches and the tier its size gives. The script takes the lines and the files from git and
reads no file itself - a new symbolic link alone it counts itself, as one line, the way git counts a link it tracks;
the lists of critical and security paths are written for people, so the agent reads both lists and passes the paths to
the script. Call sites, a one-way door and your request stay with the agent, and the higher tier wins. In a repository
with no commit yet the base is the empty tree, so a new project can be reviewed before its first commit.

- **Code lines**: added plus deleted, without tests, docs and data or config files. Lines whose only
  change is whitespace are not counted (`git diff -w`): wrapping a block in an `if` in Python is one line, not the
  block. A file whose whole change is whitespace is counted in full: in Python or YAML a shifted line changes
  behaviour. A renamed file counts by its edits when git sees the rename: it knows the new name (`git mv`,
  `git add`) and most of the content stayed.
- **Assets are not code**, even when the program loads them: images (SVG too), fonts, audio and video, archives,
  PDF. Any other binary file - a `.wasm`, a script saved in UTF-16 - counts as a code file.
- **Text data the code reads is code**: a table, fixture, schema or prompt that the project's code, tests or checks
  load counts line for line. A wrong value there breaks the program like a wrong line of code.
- **Files**: code files changed.
- **Call sites**: places in code (not tests) that use a function, method or class whose behaviour or signature
  changed. Files git does not track yet are searched too.
- **One-way door**: something that cannot simply be reverted - a data migration, deleting data or files, a
  release, an external API contract, the format of files already on disk. It is about what applying the change does
  to what already exists, not what a new feature lets users do later: adding a delete command is reversible code.
- **Security paths**: the paths you list under a `Security paths` heading in the same files as the critical paths below
  (a `CLAUDE.md`, or the `AGENTS.md` Claude Code loads in its place) - sign-in, permissions, payments, input from outside. They do not change
  the tier; the review offers a security pass for them (see "Security" below). Without the list there are none.
- **Critical paths**: the paths you list under a `Critical paths` heading in the project's instruction files, the
  ones Claude Code loads: a `CLAUDE.md` with whatever it takes in with `@`, or an `AGENTS.md` where no `CLAUDE.md` and
  no `CLAUDE.local.md` lies in its folder or above it. Each is a path or a glob as in a `.gitignore`: `billing/`,
  `*.sql`, `src/**/auth.py`. A change that touches one goes to the enhanced tier. Without the list nothing is
  critical. A list in a `CLAUDE.md` or an `AGENTS.md` below the root holds for that file's folder - `/auth.py` in
  `api/CLAUDE.md` means `api/auth.py` - and one in a file taken in with `@` belongs to the file that takes it in.

| Tier | When | Built-in review | Codex | Plan check |
|---|---|---|---|---|
| none | no code file changed | - | - | - |
| light | up to 50 code lines, 1 file, up to 5 call sites, reversible | `low` | the brief | no |
| normal | everything else | `medium` | the brief and adversarial, with a focus | yes |
| enhanced | a one-way door, a critical path, over 10 files, over 20 call sites, or you asked | `high` | the brief and adversarial, with a focus | yes |
| final | a final review (below): the tier of the whole change, at least normal | - | per group, and adversarial since the base | yes |
| repeat | after fixes | - | a short brief on the fixes only, Codex and a Claude subagent at `medium` (below) | no |

A one-way door outweighs the other signs; `max` only when you ask for it by name. The tier comes from the table
and nothing else: "this is the core of the system" does not raise it - that is what the list of critical paths
is for. When a measurement is in doubt (is this a one-way door?), the higher tier wins.

The tiers follow a measurement on seeded bugs - `medium` and Codex found them all, `high` the same in twice the
time, `low` lost one in a large change - and the call-site thresholds are a cautious guess
([Review tiers](BENCH.md#review-tiers)).

The reviewers follow a bench on two real changes: Codex with the brief, its adversarial review and the built-in
`high` found the most important bugs, while Claude subagents per group found more minor ones for many times the
tokens and so stay for the final review only ([Reviewers](BENCH.md#reviewers)).

### What the checks are

- **Built-in review**: Claude Code's `/code-review` at the tier's level. It also checks the diff against your
  `CLAUDE.md`.
- **Codex**: a second opinion from another model, through `codex exec`, as a task with the brief below for the whole
  change. From the normal tier an adversarial review runs alongside: the same brief, which then asks Codex to prove
  the change broken in the directions of a focus taken from the diff - silent failures, ordering and concurrency, the
  migration and its rollback, whether the tests would fail without the change - and to reproduce each finding.
  `scripts/codex_task.py` runs every task read-only, stops it at its limit with all it started, and moves its session
  to Codex's archive when it ends, so reviews and plan checks leave no sessions in Codex's list (`codex unarchive
  <id>` brings one back).
- **Plan check**: what the plan asked for and is missing, what was done beyond the plan, which acceptance
  criteria nothing checks. It uses the plan `grill` wrote in this session, or one named in the handoff file or
  passed as an argument; with no plan it is skipped, and the report says so.

All of them run in parallel. Claude subagents start without a `model`, so they run on the session's model; a
default model for subagents set in Claude Code's settings would replace it.

### Final review and groups

Reviews of single steps miss what only shows when the whole work is in view, most often two code paths, written in
different steps, that disagree ([Final review](BENCH.md#final-review)).

- **Final review.** Before a pull request, a merge (a branch or a worktree merged back included) or a release, and
  when you ask to review all of the work, the change is everything since the commit the work started from,
  committed or not: the base named in the plan or the handoff file, else the merge-base with the branch the work
  will be merged into (never the branch's own upstream: after a push that is the last pushed commit). It is a row of
  the tier table, at least normal, and always runs in groups.
- **Groups.** At the normal and enhanced tiers every changed file goes to a group: code by subsystem, each test with
  the code it tests. One group under 100 code lines or for 1-2 files, two under 500 lines, then one per three files
  rounded up, from two to four. Outside a final review the groups set the pairs of a repeat round and,
  without Codex, one more reviewer; Codex gets the brief for the whole change. In a
  final review each group gets Codex (a task with the brief below) and a fresh Claude subagent with the same brief,
  all in parallel, plus Codex's adversarial review of the whole change since the base; the built-in
  `/code-review` does not run then: it takes the whole uncommitted diff, not a group and not the commits since a base
  (with `max` it still runs, on the whole change). Briefs go to Codex as files (`--prompt-file`), never on the command
  line, where the shell would run their backticks. Each review keeps its briefs in a folder of its own, so that two
  reviews in one worktree do not overwrite each other's.
- **The brief** asks each reviewer to read the project's rules (the instruction files Claude Code or Codex would load
  for its files: `CLAUDE.md`, `AGENTS.md`, `.claude/rules/` and the like) and report a change that breaks them; to
  read its files in full, not only the changed lines; to follow every new type, value, message or command across a
  function or module boundary to the code that consumes it, often outside the change; and to check the code against
  the contracts of the external APIs, operating-system calls and libraries it relies on. The last three come from the
  reviewer of [oh-my-pi](https://github.com/can1357/oh-my-pi).

### Verified findings

Reviewers are wrong in the same confident tone they are right in. Every finding that claims a bug is checked
before the report: the code is read at the cited lines and, where it is cheap, the bug is reproduced with a short
script in `.tmp/`. Each finding gets a mark:

- **confirmed** - with the command and its result, or the lines that prove it;
- **not confirmed** - with the reason; listed at the end so you can disagree;
- **not checked** - with the reason.

Duplicates from different reviewers are merged, with the names of who found them.

### The report

This example shows Claude Code. [Codex](#review-and-resumption) summarizes the result in chat.

```text
**1 bug fixed, 1 finding open: a decision for you.**

**Fixed**

**1. Watching switched off for no reason** - watcher.py:474-477. The file limit counted names that are not watched, so
four files switched watching off. The limit now counts only the watched ones.

**Medium**

**2. Nothing says that watching is off** - watcher.py:481. Over the limit the program goes on without watching and
prints nothing. Verified with .tmp/repro_limit.py on 600 files. The task did not ask for a message.

---
Checks: the built-in review, Codex and one repeat round on the fix; all tests pass. Not covered: the real server was
not started; case-insensitive file systems were not checked.

Review: light - 9 code lines, 1 file, 1 call site, reversible. Decided by: up to 50 code lines, 1 file.

a. Finding 2: print one line when watching switches off, or leave it silent?
```

The report starts with the outcome; the line with the tier and its measurements, said before the checks start, ends it.
Only the sections that have something in them are printed: a clean review is three lines. What was fixed comes first,
each in a sentence or two: what went wrong and what was changed. A finding has a number, a short title and a severity,
and keeps the number through every round, a compaction and a resume - you can say "leave 2, tell me more about 5". In a
second report, after your answer, the first line names the closed ones by their numbers, and only what is new or
still open is given in full. What the review did not confirm is listed with its numbers, so you can disagree.
Questions asked in text come after the tier line, each under a letter, so that a letter is not taken for the number
of a finding. The form is plain: the outcome in bold, the open findings under a heading for each severity - a
critical, high or medium one as a short paragraph with its place and how it was verified, a low one in a line - and a
rule before the line of the checks. No table and no emoji; who found a finding stays in the review's `state.md`.

A finding that is a decision rather than a bug is not fixed: it goes to you as its own question.

Until the findings are verified the review changes nothing but files in `.tmp/`; after that, only what it fixes and
simplifies. The tools it runs can still leave files behind (`uv run` writes `uv.lock`), so before the report it compares
`git status` with the one it started from, removes what its commands left and says so.

### Security

The reviewers above look for where the code does not do what was meant, not for how it can be made to do what was
not meant. A separate security pass looks for that, and it runs only after you say yes. The review offers it in a
final review and when the change touches a security path (see above), even when the change there has no code lines;
you can also ask for it at any review, and then it runs without a question. It is offered once per piece of work, not
again in a repeat round. In Claude Code the question comes right after the other checks start, so the pass runs
alongside them. In Codex and in headless Claude Code, the agent offers the pass at the end of the report.
What the pass finds is verified and fixed like the rest.
For a report-only request in Codex, the agent skips the offer and includes a security pass only if requested.

The pass is one more reviewer - a Codex task, or a fresh Claude subagent without Codex - with its own brief. It
reads the project's rules and its `SECURITY.md` files, if any (the nearest to the changed file wins), and follows
them where they describe the threat model or what counts as a finding. It says who
can reach the changed code and what input crosses a trust boundary; then checks injection, broken authentication
or authorization, data of one user reaching another, secrets in code or logs, unsafe deserialization, XSS, SSRF,
new or unpinned dependencies. Only reachable findings, each with the path from the input to the harm and a level:
critical, high, medium or low. They go among the findings of the report, marked as security.

The security plugins of OpenAI and Anthropic are not part of the review ([why](BENCH.md#security-plugins)).

### Fixes without a question

The agent fixes a confirmed bug itself, in every round, and reports once, at the end. It asks when a fix would change
what the product does beyond the task and the plan, take back behaviour the plan did not ask for, reach code outside
the task, delete data or do what cannot be undone - and after a third repeat round that confirmed a bug which calls for
one more. These questions come together after the report, unless nothing else can be fixed without the answer. What the
agent would leave as it is, and a trifle outside the task such as an old typo, is a line in the report, not a question.

If you only want to know what is wrong, say so: "just check, change nothing". The review then verifies, reports and
stops, as it does with somebody else's pull request. To be asked before every fix, as before, put it into your
`CLAUDE.md` or `AGENTS.md`: "Ask me before you fix what a review found."

Each round goes like this. For each confirmed bug: a failing test that fails on the bug itself (not on an import error
or a typo), the fix and the tests of that place, and the same in the places of this task where the same logic repeats,
such as the other version of a mirrored file; the same bug in other code is a question to you. Then the project's full
test suite once; then a repeat review of the fixes only. The agent keeps the list of fixed places, and the repeat has
its own short brief: those places, the code that calls them, the code they call and their tests - not the whole change
again. In Claude Code it is one Codex task and one Claude subagent at effort `medium` for all the fixes (without
Codex, the subagent alone); when the fixes are in several groups, that pair goes to every group where something was
fixed. In Codex it is one sub-agent the same way.

After each round the review writes its state - the round, the fixed places, the findings still open with your
decisions, the reviewers that did not finish - to `.tmp/review/<run>/state.md`, and reads it after a compaction: a
long review no longer depends on what the summary kept. The file starts with a short header - the round, and how many
decisions, fixes and checks are still open - and names the plan the change is checked against; on a resume and after a
compaction a hook names a review marked done with work left, and on a resume a review in progress.

When a round leaves nothing to fix, or you accept what is left, the work ends once with a simplification, also without
a question: Codex lists simplifications without changing anything while the agent goes through the diff itself -
reuse, duplication and dead code, repeated work, special cases where a general rule should change, and in the text of
skills and docs rules repeated or contradicting each other (also between the two versions and the README), rules
longer than an agent needs and needless calls. The agent drops from Codex's list what is only taste and what changes
behaviour or touches code outside the change, and applies the rest with its own; then the tests and one repeat review
of what the simplification changed, checking that the behaviour stayed the same - skipped when the simplification
changed nothing. In Codex the list comes from a fresh sub-agent. This pair and not `/simplify`: on a bench the pair
found more real simplifications, Codex without Claude tokens, while `/simplify` took more Claude tokens than the agent
and once changed behaviour ([Simplification](BENCH.md#simplification)).

Findings an earlier round settled are dropped, except one a fix was meant to remove and that is still there. In a
repeat round the reviewers mark each new bug - it happens in ordinary use, or only in a rare coincidence; the first
kind is verified and fixed as usual. A rare one is verified and fixed only when a few lines remove it; the others
stand in the report as limits, a line each and not verified. A finding that would lose data, money or access, is a
security risk or breaks what the change is for is verified whatever its mark. The next repeat round runs only when the
last one confirmed a bug of ordinary use, a fix that did not remove its bug, or one of that serious kind: the fixes of
rare cases and of tests are checked by the tests alone, and a round that leaves nothing to fix is the last one,
whatever its number. When a third repeat round still confirms such a bug, the skill stops and asks: go on, simplify
the approach or accept what is left, with how many real bugs each round brought. It asks in plain words: what keeps
going wrong, with an example, whether it happens on your setup today, what it proposes and what that costs you, and
for each other option what you get and what you give up. A finding that is a decision, not a bug, is asked the same
way; if it could not tell whether the problem happens on your setup, it says so.

### Without Codex

A limit, no login, a model error, a Codex older than 0.180 or a failed turn (`[codex] Turn failed.`): the skill does not retry and does not switch the model. (A reviewer that gave no result for another reason - it died, or gave nothing in its time limit, 15 minutes, 30 for the
brief on the whole change - is started once more; if it gives nothing again, the gap is named in the report and the review goes on.) It says so in one line, raises the built-in review of the light tier one level (`low` to `medium`),
outside a final review adds one Claude subagent with the brief for the whole change when it has more than one group, gives the plan check
to a subagent with a fresh context, and does not call Codex again in that session unless
you say it is back.

### Time and cost

A review takes minutes, most of them spent reproducing the findings, and a review in groups takes longer
([Time and cost](BENCH.md#time-and-cost)).

## handoff

Runs only when you type `/duck-factory:handoff`, optionally with what the next session is for. It writes
`.tmp/handoff/<slug>.md`, or updates the file this work already has:

```markdown
# Empty-file crash in load - handoff, 2026-11-11

Status: active

When the work this file hands over is finished, change the Status line to `done`; when it is dropped, to
`dropped`.

First, check this file against reality: `git status` and `git log -3`, whether the processes under "In flight"
still run, whether the files named here exist. Tell the user what differs before doing anything else.

Goal: `store.load` crashed on an empty file; it must return [].

Constraints: do not touch cli.py without a separate go-ahead.

Read first: store.py:6-10 (the fix), tests/test_store.py:12-24 (two new tests).

Decisions and why: a whitespace-only file counts as empty; broken non-empty JSON still raises.

Done and checked:
- the fix is in the working tree - `git status --short` shows store.py and tests/test_store.py

Done, not checked: the new tests were never run - the test command needed a permission.

In flight: uncommitted changes in two files, branch main; no background processes.

Left to do: run the tests without and with the fix; review; commit.

Next step: run the tests without the fix and see the two new ones fail.

Traps: compound shell commands need a separate approval here; run them one at a time.

Waiting on the user: cli.py:21 crashes without notes.json - a separate bug, not touched.

Rollback: the work started from commit adb43c6; `git checkout -- store.py tests/test_store.py`.
```

`Traps` and `Waiting on the user` hold up to five items each, the costliest trap and the most blocking question
first. When the file you name for it to update does not exist, the skill stops and asks whether the path is right,
naming the active handoff files.

The paragraph that checks the file against reality matters most: the file goes stale as soon as anything changes between sessions, and it can
be wrong itself. In a test where the fix was reverted behind its back, the next session opened with "the
handoff differs from the repository" and asked before doing anything.

The `Status` line works as in a plan: `active` until the work the file hands over is finished (`done`) or dropped
(`dropped`); the sentence under it tells the session that finishes the work to change it. The [hooks](#hooks) name
an active handoff file with its date when a session starts, and the agent reads it only when you ask to continue
that work - "let's continue" is enough; after a compaction they name it again, so that a session working from it
reads its traps and decisions again. A file without a `Status` line, written by an earlier version, is not named.
The decisions of a handoff file marked `done` count for `grill` as earlier decisions, like those of an accepted
plan.

## docs

`docs` says where each kind of fact about a project lives and when to update it, so that an agent and a person look
in the same place and find the truth. The code and the tests stay the truth about what the program does; a document
holds what the code cannot say: why, the contracts between parts, how to run and check it, what words mean.

It runs by itself when a change touches what a project document describes, before an edit of `CLAUDE.md`, `AGENTS.md`,
a rule or `docs/`, when a plan is closed, and when a plan creates a new project. On request it has two modes:
`/duck-factory:docs audit` checks the documentation of a project and proposes fixes, `/duck-factory:docs setup`
creates it in a project with code or in a new one. The project's own rules win. The agent needs your approval
to edit `.gitignore` or change which files Git tracks.

**Public projects.** During setup the agent asks once whether to keep plans, decisions and their archive local.
It recommends `/docs/plans/`, `/docs/decisions.md` and `/docs/decisions-archive.md` in the root `.gitignore`.
It respects earlier choices, including shared records in a private project. After approval it checks the exclusions
with `git check-ignore` and the index with `git ls-files`. Already tracked files need a separate decision.
Removing them from the latest version leaves older commits intact.

The agent still records decisions locally when you close a plan. The public index can name the optional
`decisions.md` in backticks. Public instructions should work in a fresh clone without links to local files.
Describe architecture for readers separately. Before publication the review skill checks the index and outgoing
commits for local records. This is an instruction to the agent, not an automatic Git hook.

### Where each kind of fact lives

| Kind | What it holds | Where |
|---|---|---|
| Overview | what the project is, for whom, how to start; for a tool others use, a quick start for each way of use and every public part | `README.md` |
| Architecture | the parts, how data flows between them, who depends on whom | `docs/architecture.md` |
| Behaviour | what the product does as its user sees it: scenarios, rules, limits, texts | `docs/behavior/<topic>.md` |
| Contracts | APIs, data formats, the database schema, events between parts | beside the code (schemas, types), indexed in `docs/contracts.md` |
| Glossary | the project's own terms, one word for one thing | `docs/glossary.md` |
| Area rules | the invariants, traps and non-obvious "why" of one area of the code, as it is now | `.claude/rules/<area>.md` with `paths:` |
| Development | build, test and run commands, the limits of changes, a map of where things are | `CLAUDE.md`, `AGENTS.md` |
| Operations | deploy, rollback, monitoring, incident steps | `docs/runbooks/<task>.md` |
| Decisions | important decisions in force, each with its date and why | `docs/decisions.md`; replaced ones in `docs/decisions-archive.md` |
| Tasks | open work | the issue tracker, or the project's task files |
| History | plans, specs, reviews: how the work went, not how things are now | `docs/plans/` and the record folders the index names |
| Personal | your preferences and corrections on how to work | the agent's memory |

A kind is created only when there is something to say: an empty `docs/architecture.md` is noise. `docs/README.md` is
the index: one line per document, naming it by a link or its path in backticks and saying what it holds and when to
read it; a folder of records may be named as a whole.

### What each agent reads

Claude Code loads `CLAUDE.md` and the memory index at the start of a session, and a rule from `.claude/rules/` when
it touches a file the rule's `paths:` cover. From the repository root down to its working directory, Codex
loads up to one instructions file per directory, up to 32 KiB in total by default. The Duck Factory hooks can supply
area rules. Keep a short map in project instructions as a fallback.

```markdown
| Before working in | Read |
|---|---|
| `src/store/**` | `.claude/rules/store.md` |
| `web/**` | `.claude/rules/ui.md` |
```

Both entry files point to `docs/README.md`, the decisions and the glossary. People keep `CLAUDE.md` and `AGENTS.md`
differently, so a change is carried into the other file in its own style, not copied; a
[hook](#instructions-of-the-other-agent) reminds of it.

### When to update

In the same change as the code, after checking the document against the code:

| What changed | What to update |
|---|---|
| behaviour or contract of a part | its area rule or behaviour document, its contract |
| a build, test, run or deploy command | `CLAUDE.md` and `AGENTS.md`; the runbook |
| a new area of the code with something to say about it | a new rule with `paths:`, a row in the `AGENTS.md` table, a line in `docs/README.md` |
| a plan closed | its important decisions into `docs/decisions.md` |
| a deploy, a version, hardware, a config value | nothing: documents name where the value lives, not the value |
| a trap found: a bug, an incident | the area rule: what must not be done and why; the story stays in the plan or the commit |
| code removed or moved | the references to it |
| a new term, or one used in two senses | the glossary |

### Rules for every document

- **One fact, one home.** Every other place links there. A value the code or a config holds - a version, a model, a
  port, a count - is not copied: the document names the file and the key, such as `WEIGHTS_PATH` in `Dockerfile`.
- **Now, not a chronicle.** A document says how things are; what stays in it and what goes is
  [below](#keeping-a-document-short).
- **Stale is fixed or deleted**, never marked "outdated".
- **Language.** Documents are written in the language the project's documents already use; file names, the whole
  `Status:` line and the keys of plans and handoff files stay in English.
- **A document found wrong during other work** goes into the report with the fix and its source, and is edited after
  your yes.

### Keeping a document short

A rule is loaded whole every time the agent touches its code, and `CLAUDE.md` in every session, so a document holds what
is true now and matters. The limit is 200 lines or 16 KB.

- **What stays**: what somebody who changes this code tomorrow would get wrong without it - what must not be done, with
  the reason in a clause, a trap, an agreement between parts, a limit accepted on purpose.
- **What goes**: dates, versions, review rounds, measurements, what it was before, features that are gone, what the code
  already says.
- **An edit replaces.** The agent rewrites the statement its change is about and cleans the part it touches, so that the
  part ends no longer than it was. The rest of a document that was too long before the change it proposes in the report.
- **Clean first, then split** what is still over the limit, by the code: `.claude/rules/<area>/<topic>.md`, each with
  `paths:` for its own files. Not by date, not "part 2", not a rule per module. A rule whose statements are all about the
  same files stays whole, up to the 40,000 characters Claude Code is sure to load. `Critical paths`, `Security paths` and
  the actions that need your yes stay in `CLAUDE.md` or `AGENTS.md`.

Before and after, on an invented worker:

```markdown
**Retries (12 March, 1.4.2).** The worker used to retry 3 times. On 10 March a customer was charged twice, and the
second review found that the payment call ran before the lock. Since 1.4.2 the lock comes first and the limit is 5
(was 3; measured on 400 jobs). The owner decided: no retry after the payment call.

**Retries.** Take the lock before the payment call and never retry after it: the customer would be charged twice.
The limit is `MAX_RETRIES` in `src/worker.py`.
```

`docs/decisions.md` keeps its dates and reasons; its replaced entries move to the archive.

To put the documents of a project in order, ask for an [audit](#audit).

### Decisions

A decision goes into `docs/decisions.md` only when it meets all three tests: hard to reverse, surprising without
context, the result of a real trade-off. Usually a plan has none or one. Yes: "the only image provider is fal".
No: "drafts in 480p" (no real choice), "1.5K images at $0.03" (one line of a config).

When a plan is closed, the agent picks the decisions that pass, adds them and names them in its report; you do not
decide each one. An entry:

```markdown
## 2026-12-02 - The only image provider is fal

Why: the other two drew one character with different faces from frame to frame.
Plan: docs/plans/image-provider.md
```

A decision that replaces one in force says what was before, and the old entry moves to `docs/decisions-archive.md`
with the date it ended: nothing is deleted. `grill` reads this log first when it looks for earlier decisions.

### Memory

A fact about the project goes to its documents, where every agent and person sees it; memory keeps only your
preferences and corrections. When the agent opens a memory entry about the project, it checks it against the code
and offers to move it into its document, or to delete it when it is stale; it does so after your yes. Entries about
you and the memory of another agent it leaves alone. Open work goes to the tasks, not to memory.

### audit

`/duck-factory:docs audit` changes nothing until you say yes:

1. It runs the plugin's check script, `scripts/docs_check.py`, on the project.
2. It reads the entry files, the rules, the index, the decisions, the plans and the memory index, sampling long
   files by their headings.
3. It looks for what a script cannot see: values copied from the code that no longer match their source, documents
   that contradict each other or the code, chronicles inside rules, a kind in two places or missing where it is
   needed, active plans whose work is already done, stale memory entries.
4. It reports file by file - what is wrong, the source, the fix; for a document to clean or split, what goes,
   what moves where and what it doubts - and ends with numbered questions.
5. After your yes it fixes one file at a time and runs the script again; then it offers, once, to run the script
   before each commit.

The script needs no understanding of the text. Its output on a small test project:

```text
.claude/rules/store.md:6: refers to src/legacy_store.py, which does not exist
docs/plans/search.md: Status `wip` is none of active, done, dropped
docs/glossary.md: not named in docs/README.md
AGENTS.md: no pointer to .claude/rules/store.md: Codex never loads it by itself
```

What it reports:

- a reference to a missing file in `CLAUDE.md`, `AGENTS.md`, the rules and `docs/`: a Markdown link is read from the
  folder of its document, a path in backticks from the project root; code blocks, names in code (`src/ids.make_id`)
  and records are skipped;
- a plan without a `Status:` line, with a value none of `active`, `done` and `dropped`, or active and not changed for
  more than 30 days - by its last commit when git tracks it unchanged, else by the time of the file;
- a document of `docs/` that `docs/README.md` does not name by a link or a path in backticks, or documents and no
  `docs/README.md`;
- a rule, a `CLAUDE.md`, a document of `docs/` or the index itself over 200 lines or 16 KB; a rule over 4 KB with almost
  no headings;
- a rule that the `AGENTS.md` Codex reads has no pointer to, and that file over 32 KiB;
- a pattern in the `paths:` of a rule that no file of the project matches, as after the code has moved: the rule does
  not load for it. It is not checked without git, nor for files git ignores: those may be missing on this machine only;
- a rule without `paths:`, with its size: Claude Code loads it in every session, whatever the task. This is always a
  `warning:`, since a rule can be meant for every task;
- a Claude Code memory index of the project over 150 lines or 20 KB.

With no findings it says how many files it checked, or that there was nothing to check. It exits with 0; with
`--strict`, with 1 when there are findings other than warnings; with 2 when the project folder does not exist or git
cannot list the staged files. With `--staged` it keeps only the findings about what the commit adds, changes or
deletes, so an old problem elsewhere does not block an unrelated commit. The length and the headings of a document and
the paths of a rule are then printed as a `warning:` too and do not stop the commit. The exception is an `AGENTS.md`
over 32 KiB, which Codex would cut:

```bash
python3 -I tools/docs_check.py --root . --strict --staged
```

To run it on every commit, the audit copies the script into the project at a path you approve and adds this line to
the project's pre-commit, the way the project already runs its hooks; then it checks that a staged link to a missing
file stops a commit and that a clean commit passes. What this check does not see is under [Limits](#limits).

### setup

`/duck-factory:docs setup` first asks, in one round, which agents work on the project, whether other people use it as
a tool or library, and, in a new project, the language of its documents.

In a project with code:

1. It takes an inventory, reading only: the top folders, the documents, rules and plans that exist, the memory index,
   the last fifty commit subjects.
2. It groups the code into areas; an area gets a rule only when there is something to say about it - an invariant, a
   trap, a non-obvious why.
3. It drafts each kind from its source: commands from `package.json`, `Makefile`, `pyproject.toml` and the CI
   workflows; the architecture from the code and its imports; behaviour from the code, the tests and the texts the
   user sees; traps from memory entries about the project and from commits that fix something; decisions from closed
   plans and commit messages. Each fact is checked against the code right before it is written down.
4. It shows the list of files to create or change, one line each - for `CLAUDE.md` the draft or the diff itself - and
   writes nothing before your yes.
5. It writes one kind at a time and shows each; the entry files come last, pointing to what now exists.

In a new project it creates only `README.md`, the entry files of the agents in use, `docs/README.md` and an empty
`docs/decisions.md`; everything else appears together with what it describes.

**The project's `CLAUDE.md`.** In a new project, once you approve the plan, the agent writes a short `CLAUDE.md` before
the first test or line of code - only what the plan has settled: the purpose, the stack, which part is responsible for
what, the limits, how to tell that it works - works by it, and before the review sets it right by the tree and the
commands as they are. In a project with code, asked to set up `CLAUDE.md` or bring it up to date, it reads the code,
the build files, the CI and the tests, shows a draft or a diff of only what has to change, and writes nothing before
your yes. A request about `CLAUDE.md` alone starts no other document. Commands are checked against the project's
files and CI and come with the folder to run them from and what success looks like; `Critical paths` and `Security
paths` hold only lists you confirmed; secrets, user names and local paths are redacted in what it shows. Where the
project has only an `AGENTS.md`, which Claude Code then reads, it asks before creating `CLAUDE.md` beside it - Claude
Code would stop reading that `AGENTS.md` - and proposes a `CLAUDE.md` that keeps those instructions. The built-in `/init` drafts
a `CLAUDE.md` from the code; this part says what the file holds, when it is written and how it is checked.

The hooks that remind of a rule left behind and of the decisions of a closed plan are described under
[Documents a change leaves behind](#documents-a-change-leaves-behind).

## Hooks

Both plugins include a context hook (`scripts/context_hooks.py`, Python standard library only, reads files
and writes none). The Claude Code plugin runs it on two events:

| Event | What the script prints | Where it goes |
|---|---|---|
| `PreCompact` | a request to keep, each under its own heading, the paths of the active plans and handoff files and the state files of the newest three reviews in progress; a plan not changed for more than three days is named apart, without the promise that it comes back in full; with none of these, nothing | into the instructions for the compaction summary |
| `SessionStart` after a compaction | the newest three plans in `docs/plans/` with `Status: active`: those changed in the last three days in full, as long as the whole output fits both hosts' limits (9500 UTF-16 units for Claude Code, 19,000 bytes of UTF-8 for Codex) - while it does not, the largest gives way to its path with a request to read it; an older one - by the calendar, "4 days ago" or older: likely left - by path, with its date and a request to read it if the session works from it; the newest three active handoff files in `.tmp/handoff/` by path, with a request to read its traps and decisions again if the session works from it. A review in progress - the newest three; its `.tmp/review/<run>/state.md` says `Status: active` at its top - is named with a request to read that file first. | into the context of the session |
| `SessionStart` of a new or resumed session | one line per active plan and per active handoff file, the newest three of each: its path and when it was last changed, and that the agent reads it only when you ask to continue that work; on a resume, also the newest three reviews in progress or marked done with work left, active first and newest within each group (those marked done after a compaction too) | into the context of the session |

Codex runs this script only on `SessionStart`. It ignores printed `PreCompact` output (see [Codex](#codex)).
After compaction, when a recent plan does not fit, Codex uses spare room for its complete `## Continuation`
section and then a short outline with line numbers. The agent keeps the current decisions, limits, progress,
pending questions, next step and links just below the status. It updates this section when decisions change,
at stage boundaries and before a pause. A top-level plan key or a level-one or level-two heading ends it.
The Russian heading works too. With no section or several, open the original using the outline. If the file cannot be read,
time runs out or there is no room for a preview, follow the path. Check the original and current approval before acting.

What a summary loses whatever the project - exact commands, long materials, what was done and not checked, what
waits on you, your standing corrections - and the skills a session has loaded are not this plugin's to keep. Up to
0.6.8 its hook asked for the first and listed the second, in Claude Code only; now a plugin of its own does, and
each agent has a companion that works without duck-factory:

- **Claude Code**: `skill-restore` from [claude-skill-restore](https://github.com/ilkruglov/claude-skill-restore).
  Before a compaction it asks the summary for those things; after it, it lists the skills loaded last with their
  current files, to read in full the one the work goes on with. Without it this plugin's own long skills go on from a
  cut text after a compaction: `review` loses its last steps, the fixes and the report.
- **Codex**: [codex-skill-restore](https://github.com/ilkruglov/codex-skill-restore). It delivers a skill in full when
  it is chosen and restores the active skills after a compaction.

In Claude Code the hooks of several plugins on one event add up: with `skill-restore` the summary gets its request and
this plugin's. In Codex neither plugin changes the summary: Codex ignores what a `PreCompact` hook prints.

Not asked for, on purpose: the text of the plan (the hook returns a recent plan in full if it fits and names older plans by path) and project rules
(reloaded by Claude Code).

- The plans are looked for in every `docs/plans/` from the session directory up to the repository root.
- Only the first line of text under the title counts as the `Status:` line, written plainly or in bold; a quote,
  a heading, a list item or a line further down is not the file's own status.
- With your own instructions in `/compact <instructions>` the `PreCompact` hook prints nothing.
- A plan left `active` comes back after every compaction and is named at every start: it is closed when you
  accept the result.

- A resumed session gets only the line, not the plan: its history is intact, and printing the plan on every
  resume would add a copy each time. The hook's output goes to the end of the conversation, so the prompt cache
  is not broken: a resume read as much from the cache with it as without it ([Hooks](BENCH.md#hooks)).
- If the project has compaction hooks of its own, these run next to them, not instead.
- Checked in a live session: after `/compact` the model named the plan's path and a marker word from it without
  reading any file. In a live Codex session
  the model named the active plan and handoff file with their dates, and what it was told to do with each, without
  running a command or reading a file.

### Instructions of the other agent

After an edit, `scripts/instructions_sync.py` reminds the agent about the paired instructions. This
`PostToolUse` hook runs on `Edit` and `Write` in Claude Code and `apply_patch` in Codex. Enable it in
`/hooks` in Codex.

- In both hosts the pair of `CLAUDE.md` is, in the same folder, `AGENTS.override.md` when it exists - edits to the
  ordinary `AGENTS.md` then trigger no reminder - and `AGENTS.md` otherwise. A project's `.claude/CLAUDE.md` is outside
  the pair.
- For personal `~/.claude/CLAUDE.md` the pair lies in the Codex profile (`$CODEX_HOME`, normally `~/.codex`):
  `$CODEX_HOME/AGENTS.override.md` if it is present and nonblank, otherwise `AGENTS.md`.
- For an edited rule under `.claude/rules/` at any depth, check the pointer in the nearest
  `AGENTS.override.md` or `AGENTS.md` up to the repository root. For `~/.claude/rules/` the same
  personal file selection applies as for the pair. The pointer tells Codex when to read the rule.
  Leave the rule itself in its original file.

The script edits nothing and blocks nothing. It stays silent if the other file is missing or the two paths
lead to the same file. The agent checks whether the change has already been carried over or included by
`CLAUDE.md` via `@`. When needed, the agent carries the meaning across in the other file's style or explains
why that agent does not need the change.

### Documents a change leaves behind

Claude Code runs `scripts/docs_hooks.py` on `PreToolUse`, `PostToolUse`, `PostToolUseFailure` (a shell command that
fails) and `Stop`. After a change to
code covered by a rule's `paths:` - by `Edit`, `Write`, `MultiEdit` or a shell command, not `NotebookEdit` - it
asks once per session about each untouched rule. Check whether the rule is still accurate. Fix it within scope or say
why it needs no change. A rule over 200 lines or 16 KB is named with its size, and the agent is told to take the
history out of the part it touches before it writes there. When a plan becomes `Status: done`, record important
decisions in `docs/decisions.md`.

A shell command is checked in the git repository it starts in - the session's folder, or the folder of a `cd` or
`pushd` it begins with (a variable in it is read from the hook's environment; `cd -` is not followed). The hook
compares what `git status` shows before and after it and counts what the command leaves changed in the working tree:
what a commit, a pull or a checkout leaves clean, a rule or a plan it brings in included, is not the session's, and an
edit the same command commits is not seen. A rule changed through the shell counts as touched - where git
ignores the rules, by its content - and a plan left closed, with `sed` say, is noticed. Changes made between the
session's commands - another session's work - do not count. At the end of a turn the hook asks about the rules of
every repository where the session changed a file; a rule of another repository than the current one is named by
its full path. A file git ignores asks nothing, and the rules of the home folder are your own, not a project's. The
hook takes about 0.05 s before and after a shell command in a tree of 9,500 files.

The tracker logs paths and plan status in `$XDG_CACHE_HOME/duck-factory/docs-hooks/` (default cache root
`~/.cache`). A later run removes logs older than two days. Codex adds the checks below.

## Codex

The same pipeline for Codex CLI lives in `plugins/duck-factory-codex` and works inside Codex alone,
unless you [ask for Claude](#claude-as-a-second-reviewer-in-codex). To install
it, see [Quick start](#quick-start).

What differs from the Claude Code version:

| | Claude Code | Codex |
|---|---|---|
| Who reviews | the built-in `/code-review` and Codex, two models | sub-agents with a fresh context (`fork_turns="none"`), reporting the actual model and effort when known; also [Claude](#claude-as-a-second-reviewer-in-codex) if you asked for it |
| light | `low` + Codex with the brief | one general pass |
| normal | `medium` + Codex with the brief + adversarial Codex + plan check | one general pass + plan check |
| enhanced | `high` + Codex with the brief + adversarial Codex + plan check | one adversarial pass instead of the general one + plan check |
| Large change | the reviewers of its tier, each on the whole change | one sub-agent per group of files |
| Final review | Codex and a fresh Claude subagent per group of files, same brief, + adversarial Codex | one sub-agent per group of files |
| Simplification at the end | Codex lists, the agent filters the list and adds its own | once if useful, with a separate check only if files changed |
| `SKILL.md` of a skill | the Skill tool loads it whole | the model reads it itself, often only its start: the first line of each skill asks to read it whole; `$duck-factory:grill` (or the name of another skill) in your request makes Codex insert the whole file |
| Questions in `grill` | the question dialog, one question per call under its explanation, with a last option to read first | Use a permitted tool in the current mode. Prefer `request_user_input` in Plan mode. Other modes may also offer it. If unavailable, use `request_user_input_async` when permitted, then `send_message_to_user_async` only if it allows questions. Use an interruptible wait such as `clock.sleep` or text if waiting is unavailable. Up to two questions on one topic, and no option to read first |
| The boundary of the work in the plan | a `Not touching` section | the `Scope` section lists planned changes, deliverables and explicit exclusions from the user |
| Domain skills in `grill` | loaded with the Skill tool | their `SKILL.md` is read |
| Plan check in `grill` | Codex, read-only | a sub-agent with a fresh context, at `xhigh`; [Claude](#claude-as-a-second-reviewer-in-codex) in its place if you asked for it |
| The security pass, after your yes | a Codex task (without Codex, a subagent), asked about with AskUserQuestion while the other checks run; in a headless run, at the end of the report | a sub-agent, offered at the end of the report unless you asked for a report only |
| `handoff` is manual through | `disable-model-invocation` | `agents/openai.yaml`, `allow_implicit_invocation: false` |
| `Critical paths` and `Security paths` are listed in | the project's `CLAUDE.md` | the active file in each directory, chosen from `AGENTS.override.md`, `AGENTS.md` and `project_doc_fallback_filenames` in that order |
| Hooks | `PreCompact` asks the summary to keep the paths of the plans, handoff files and reviews; `SessionStart` names plans and handoff files and brings the plan back after a compaction; `PreToolUse`, `PostToolUse` and `Stop` - the instructions of the other agent and the documents a change leaves behind; `SessionStart` and `Stop` - the [copies for Codex of the project skills](#project-skills-in-codex) | `SessionStart`, `PreToolUse`, `PostToolUse` and `Stop` (plans, the instructions of the other agent, the documents a change leaves behind, the copies of the project skills), once you trust them in `/hooks`: Codex ignores what `PreCompact` prints; `additionalContextLimit` 5000, as Codex counts a token as 4 bytes of UTF-8 and the default 2500 is too few for a plan in full |

When you approve a whole list, `grill` summarizes the tasks, their size and what it would postpone before
asking about the design. It keeps the agreed scope without another vote. Code changes still require your
approval of the full plan.

Before asking for approval, `grill` summarizes the plan in chat. It explains what will change and why,
what will stay the same, how it will check the result and any significant risks or costs. It includes
a link only if the current plan is saved, then asks one short approval question. In Plan mode the full
plan appears in the final answer.

### Project rules in Codex

Check the Duck Factory hooks in `/hooks` after installation or manual updates. `scripts/area_rules.py`
uses the project's explicit `trust_level = "trusted"` in the user profile. It skips symlinks and does
not inherit trust across repositories. Keep private data out of rules. They enter the model context.

- At startup, rules under `.claude/rules/` without `paths:` apply generally. After a simple read such as
  `cat src/store.py`, Codex receives matching rules. Only simple commands with literal file operands are supported.
  Check the relevant rules yourself before shell writes or when hooks are unavailable.
- If `apply_patch` hits a new or changed rule first, the hook pauses it once. Reconsider the change and retry.
  Normal context messages carry up to 64 KiB of whole rules. Patch feedback stays below 9,000 bytes.
  For longer rules the agent gets a path and must finish reading before retrying.
  After `compact` or `resume` it reloads general rules and up to 32 recent scoped rules from disk.
- At `Stop`, check rules and related documents for this session's patches and confirmed changes.
  For Bash, the hook pairs events by `tool_use_id`. It recognizes a simple redirect, one or more literal
  file paths in `sed -i` or `sed -i -e` with one expression, simple mode changes such as `chmod +x` and
  `chmod -x`, and a single file moved with `mv` to a file or directory.
  A standalone `git commit` counts when its output identifies the new `HEAD`. Merges are compared
  with the first parent. For `--amend`, the two latest HEAD reflog entries must identify
  the new commit and the revision it replaced.
  Commits limited to `.md` and `.rst` files need no generic code reminder. The hook checks explicit
  plan edits from the current directory up to the project root, including ignored plans.
  A resume discards unfinished calls. Scripts, compound commands, missing events and quiet commits
  can go unnoticed. Two processes writing the same path during one command can still be confused.
  This check never edits files or commits.
- The local cache under `$XDG_CACHE_HOME/duck-factory/area-rules/` stores rule hashes, paths, file metadata,
  Git revisions and plan statuses per project and session. Startup expires entries idle for two days.

### Project skills in Codex

Codex does not read `.claude/skills/`: it looks for project skills in `.agents/skills/`. Both plugins carry
`scripts/project_skills.py`: when a session starts or resumes and when a turn ends, it copies the skills of
`.claude/skills/` in the root of the project to `.agents/skills/` and updates the copies after an edit.

- `.claude/skills/<name>/` is the main folder: a new skill and an edit go there. The script never writes to it.
- A copy somebody edited is not touched any more, and the agent is told once: an edit meant for both agents goes to the
  main folder too, and once the two folders are the same again the copy is updated again. Otherwise it stays Codex's own
  version. A skill for Codex alone is a folder only in `.agents/skills/`; the script leaves it alone, as it does links.
- The script deletes no skill. When a skill is gone from the main folder, the agent is told that its copy is still
  there. A copy you delete is not made again, unless somebody had edited it or the whole folder `.agents/skills/` is
  gone.
- A line in the session tells you what was copied or updated. Codex reads its skills list before the copy is made, so
  in that first session the hook names the new skills, with their descriptions while these fit into 8000 bytes; of a
  list that is longer without them too, it gives the first names and the number of the rest.
- The folder `.agents/skills/` is made only by the Codex plugin, in a trusted project. In Claude Code the script works
  where the folder exists: a project without Codex gets nothing new. Your personal skills are never touched.
- Not copied: a skill with `disable-model-invocation: true`, since Codex does not know this field and could start it
  itself, and one Codex lists already under the same name - from your personal skills or `.codex/skills/` of the project -
  since two of one name confuse tools that look a skill up by its name.
- Not copied but named when a Codex session starts: a skill with no description, which Codex would not list, one with
  links inside, and one of over 2000 files and folders or 32 MB. The same goes for every skill where a copy cannot be made, for
  example when `.agents` is a link or a file, and in the Codex runs that the Claude Code plugin starts for `review` and
  `grill`: there the script writes nothing to the project.
- Left out of a copy: `.env`, `.env.local`, `.git`, `node_modules`, `venv` and what a run leaves behind. What the copy
  holds under these names of its own stays.
- What was copied is remembered in `$XDG_CACHE_HOME/duck-factory/project-skills/`. Whether git tracks
  `.agents/skills/` is your choice: the script changes neither the index nor `.gitignore`. Where git tracks both
  folders, a commit made in the same turn as the edit comes before the update of the copy. A copy that is behind in a
  fresh clone passes for Codex's own version and is not updated: the audit of `docs` finds such a pair.
- Limits: skills in subfolders of the project (`api/.claude/skills/`) are not copied. When a turn of Claude Code ends
  in another repository after `cd`, the copies there are updated too, if it has `.agents/skills/`. When over 30 copies
  are edited or skills deleted at once, the agent is told 30 names and the number of the rest. The step stops after 5
  seconds between two skills; a single one that takes over 10 seconds to read makes Codex stop the hook, and the
  project rules do not come in that start. After `/clear` and a fork Codex runs this step only at the end of the first
  turn.

Why not links: a session of Claude Code that is already open does not notice an edit behind one, and
`codex-skill-restore` refuses to load a skill through one.

Since 0.176 Codex shows the model only the names of skills, without descriptions, and on short requests it often
answers without opening one. The line on the skills list in [Quick start](#quick-start) is the remedy.

### Project instructions in Codex

In each directory the skills look for `AGENTS.override.md`, then `AGENTS.md`, then the names in
`project_doc_fallback_filenames` in order. If a fallback file is active, the agent keeps it and checks it
manually. The docs checker and sync hook recognize only the two standard names.

**New project.** Once you approve the plan, `docs` uses the active root file. If none exists, it creates
`AGENTS.md` with the purpose, stack, constraints and acceptance checks. The agent reads it before writing tests or code and checks
commands and paths against the implementation before review. `review` verifies the instructions. The
remaining documents are completed after review. No separate skill invocation is needed.

**Existing codebase.** Ask `$duck-factory:docs setup` for just the Codex project instructions. You get
a draft `AGENTS.md` only if no instructions file is active. If Codex already uses a file such as
`TEAM_GUIDE.md`, both `setup` and `$duck-factory:docs audit` propose edits to that file.
Files stay untouched until you agree. Both modes redact secrets in the proposed edits, including removed and unchanged lines.

The [Codex example](plugins/duck-factory-codex/skills/docs/setup.md) shows verifiable commands, an area
map and approved `Critical paths` and `Security paths`. Personal settings, secrets and local paths stay out
of project files. Recurring mistakes can prompt a proposed rule.

### Review and resumption

Codex starts with the result. A clean review takes two lines. If a required check could not finish,
the first line says what is missing. Each finding has a number, title, severity, consequence, verification
status and a link to the code. Checks and limitations come last. Codex asks for decisions separately.

Finding numbers stay the same across rounds and after compaction. You can say “leave 2, tell me more about 5”.
In a second report, after your answer, Codex summarizes closed items and details only new or unresolved findings.
The full report for all rounds is in `.tmp/review/<run>/report.md`. The numbers and your decisions
stay in `state.md`. If Codex cannot save the report or has to ask in text, it gives the full report in chat.
If saving the state fails, Codex warns you and repeats the affected numbers, decisions and open questions in chat.

On resume, `review` checks the change against the plan that `grill` matched to the task. It records the
path in `state.md` and reports a skipped check if the choice remains ambiguous.

In each project directory the Codex sync hook pairs `CLAUDE.md` with `AGENTS.override.md` when present,
otherwise with `AGENTS.md`. In the personal profile, blank overrides are skipped.

Both plugins count callers in untracked files. For nested lists pass the directory relative to the repository
root and the original pattern. `--critical-in api '/auth.py'` matches `api/auth.py`. `--security-in api '*.sql'`
matches SQL files at any depth under `api/`. Use `--critical` and `--security` at the root. A nested pattern
like `--secret.py` keeps its scope. If a name looks like an option or an abbreviation, use `./` before a directory or
escape the first dash in a pattern, as in `--critical-in api '\--json'`.

**Report only.** Asked just to check, Codex lists findings and open choices without asking questions or queuing repairs.
Once required checks finish it closes the review. A later request to fix selected findings reopens it
for those items.

**Before an authorized commit**, the agent checks the exact staged tree, including new files. For partial
commits or parallel work it uses an isolated checkout with a matching index. It preserves other changes
and verifies the final commit against the tested tree before sharing the hash.

On resume both plugins prioritize active reviews over incomplete closures. Each handler returns at most
three paths, newest first within each group. After compaction separate handlers list active and incorrectly
closed reviews. They show the age of older records without closing them and skip symlinks in the review
path. A blank line before `Review state: 1` does not hide unfinished work under `Status: done`.
The hooks leave `.tmp/review/<run>/state.md` untouched and never include report text.

With `codex-skill-restore` installed, waiting for an answer keeps the skill active. After compaction
`docs` reopens the guide for the current mode if its text is missing from context.

The enhanced tier gets one adversarial pass instead of the general one, not both: on a bench a second pass by the
same model found no bug the first had missed, and the adversarial one adds what a change that cannot be reverted
needs - a reproduction for each finding and the gaps in the tests ([Codex](BENCH.md#codex)).

Reviewers using one model can share blind spots. On our benchmark both Codex briefs missed problems
another model found ([Codex](BENCH.md#codex)).

On the bench a review here took no longer than in Claude Code and found every seeded bug without changing the tree
([Time and cost](BENCH.md#time-and-cost)).

### Claude as a second reviewer in Codex

Off by default: it spends the limits of your Claude plan - or money, with an API key (`ANTHROPIC_API_KEY` set) or with
usage credits past the limit - and Claude reads your code under your account. To turn it on, add a line to
`~/.codex/AGENTS.md`, or to the `AGENTS.md` of one project:

```text
Ask Claude in reviews of code and plans as the skills `review` and `grill` describe.
```

- **Code**: at the normal and enhanced tiers, in the first round, `review` also runs Claude Code's `/code-review` on
  Opus, `medium` at the normal tier and `high` at the enhanced one, on the same changes as its own reviewers. Codex checks
  the findings like all others and gives one report.
- **Plans**: `grill` gives a large plan to Claude Fable, to Opus when Fable gives no answer, and to a sub-agent of Codex
  when neither does.

It needs `claude` on PATH, logged in, and a Codex session whose sandbox lets commands use the network. Where Claude gives
no answer - one of these is missing, a limit, an error - Codex goes on without it and says why. Claude is told to change
nothing and has no tools that edit files, but it can run commands, as the sub-agents can. Its sessions are not saved.

On the bench Codex with Claude found about half as many important bugs again as Codex alone
([Reviewers](BENCH.md#reviewers)). Anthropic may treat calls from other tools differently one day
([its terms](https://code.claude.com/docs/en/legal-and-compliance)).

### Updating Duck Factory in Codex

For a manual update, refresh your marketplace, run `codex plugin add duck-factory@duck-factory` again
and review the hooks in `/hooks`. This skips the checks below.

From a trusted Git checkout of this repository, check the current user's installation with
`python3 -I scripts/update_codex.py`. This checks trust on disk only and exits with a nonzero status
if it cannot confirm it.
To update an enabled installation, first review the entire target package in `plugins/duck-factory-codex`,
including the scripts. Replace `FULL_ID` with the full ID of that local commit.

```bash
uv run --isolated --no-config --no-project --with websockets==15.0.1 python -I scripts/update_codex.py --approve-commit FULL_ID
```

This authorizes the reviewed code to run. For this update, all Duck Factory hooks must already be enabled and approved
for the previous package. Only unchanged commands qualify. The installer runs in an isolated profile.
The command backs up the package and user config only before making changes, under `$CODEX_HOME/backups`
(default `~/.codex/backups`). Keep the backup private. The command swaps in the verified directory if needed
and checks trust in a fresh Codex process. The plugin can be briefly unavailable during the swap.

When the local Codex control socket is present, the command asks that server to reload user settings for
loaded chats, even if the package is already current. `uv` supplies the WebSocket client in an isolated environment.
From a Codex chat, run the update asynchronously. Once it says `Waiting for a shell tool`, have the agent run
`git status --short` separately in the same chat within 45 seconds. The check requires successful
`PreToolUse` and `PostToolUse` events. A timeout or a failed hook returns a nonzero status.
The two events must belong to the same completed shell command. Without `CODEX_THREAD_ID` the command
reports that live execution was not checked. In a chat a missing socket is an error. If a server disappears
during the update, retry once it is available.

Codex can migrate old approvals even when reading hook status. If a plugin approval lacks a package
hash, the command stops before contacting Codex, even if the plugin entry is gone from the settings.
This check skips explicitly disabled plugins. Storing both hashes in one field stops the command
even for disabled plugins. Review those permissions in `/hooks` first.
If a check fails, inspect the installed version and `/hooks` before proceeding. The package may already have changed.

## Requirements

- Claude Code with the built-in `/code-review`.
- For the second opinion and the plan check: the Codex CLI 0.180 or later, `codex` on PATH, logged in; an older one
  does not know the `--effort` that `review` passes. The Codex plugin of Claude Code is not needed. Without `codex`
  `review` works with Claude only. Codex runs the model from its own configuration: `~/.codex/config.toml` and a
  trusted project's `.codex/config.toml`; the skill sets the level of reasoning of each Codex reviewer, the
  adversarial review included: `high` at the enhanced tier, `medium` elsewhere and in the repeat rounds and the
  simplification ([BENCH.md](BENCH.md#reviewers)).
- Optional, for [Claude in the Codex version](#claude-as-a-second-reviewer-in-codex): Claude Code on PATH, logged in.
- `python3` 3.12 or later on PATH: it runs the hooks.
- On native Windows, Git for Windows: Claude Code then runs its commands in Git Bash; without it Claude Code uses
  PowerShell, where the Codex commands of `review` do not run ([setup](https://code.claude.com/docs/en/setup)).
  The hooks need `python3` on PATH there too. In WSL everything works as on Linux. Not checked on Windows.
- Projects keep `.tmp/` in `.gitignore`: handoff files and reproduction scripts go there.

## Adjusting

The skills are plain Markdown; after an edit bump the version and reinstall, or keep your own fork.

- **Tier thresholds**: the table in `skills/review/SKILL.md`, step 1, and the same numbers in
  `scripts/review_measure.py`: `LIGHT_LINES`, `LIGHT_FILES`, `ENHANCED_FILES`; the limits on call sites stand in
  that table and in the last line the script prints.
- **Codex model**: `model` in `~/.codex/config.toml`; the skills pass none. The level of the Codex reviewers:
  `--effort` in the `codex_task.py` commands of `skills/review/SKILL.md` and `reasoning_effort` in the Codex version;
  `grill`'s plan check takes the level of the configuration in Claude Code, and in Codex the one in its
  `skills/grill/SKILL.md`, `xhigh`.
- **Where plans and handoff files go**: `docs/plans/` and `.tmp/handoff/` in the same two skills, in
  `skills/handoff/SKILL.md` and in `scripts/context_hooks.py`.
- **Critical paths** go under `Critical paths` in `CLAUDE.md` for Claude Code. For Codex use the active `AGENTS.override.md`, `AGENTS.md` or a file selected through `project_doc_fallback_filenames`.
- **Security paths** of a project: a `Security paths` heading in the same file; what counts as a security
  finding there: its `SECURITY.md`.

## Development

The tests check the skills, the hooks and the texts of this repository; run them from its root:

```bash
uv run pytest -q
```

`pyproject.toml` pins pytest and ruff, and `uv.lock` locks them. GitHub Actions
(`.github/workflows/tests.yml`) run `uv run --locked pytest -q`, `ruff check` and `ruff format --check` on Python
3.12 and 3.14 on every push to main and every pull request.

`evals/bench.py` runs the skills on a small synthetic project in either harness; how to run it and how it judges a
run: [Evals](BENCH.md#evals).

## Update and remove

```bash
claude plugin marketplace update duck-factory
claude plugin update duck-factory@duck-factory
claude plugin uninstall duck-factory@duck-factory
```

A new version loads in the next Claude Code session.

## Limits

- Tested on Linux with Claude Code and Opus-class models; what the measurements cover and what not:
  [BENCH.md](BENCH.md#limits).
- The Codex hook is not checked on native Windows: Codex may run its command through `cmd.exe`, which does not
  expand `${PLUGIN_ROOT}`.
- The hooks need the plan to carry `Status: active`; a plan written by a version before 0.2.0 has no such line
  and is not brought back until you add it.
- In a headless run (`claude -p`) the question dialog is not available, and `grill` asks in text instead.
- In Claude Code the hook sees the shell through git: outside a repository only `Edit`, `Write` and `MultiEdit`
  count, a command is seen only in the repository it starts in, and one before which git did not answer within 2 s is
  not seen. What a background command writes after it started is missed, and what another session writes during a
  long command counts as the command's - the reminder asks the agent to say so when a file is not its own. What git
  itself leaves changed counts too - a merge or a rebase stopped on a conflict, a `reset` of a commit, a `checkout`
  of one file, a `stash pop` - and so does any rewrite of a file that already has changes, a `touch` or a `sed -i`
  that replaced nothing; a change of the index alone, in a file already changed, is not seen. Two commands at once
  may both report a plan closed; two done plans renamed by one command are reported closed, and a done plan deleted
  by the command that writes a new one done loses its note; a plan in a `docs/plans` outside the current folder and
  its parents, closed through the shell, is not noticed. An edit through a link inside a folder git ignores is asked
  about. A turn the hook has continued is not checked again at its end. Codex checks explicit shell changes per call.
  Both versions, and `docs_check.py`, read the forms of `paths:` the Claude Code docs show - a YAML list, a
  comma-separated string - and not every form of YAML; a path after `!` takes nothing out of a rule. A rule can also
  load in every session because its path is `**` or `/**` or its frontmatter is not valid YAML: `docs_check.py` does
  not notice that. On native Windows two hooks writing at once may lose an edit.
- A copy of `docs_check.py` placed in a project for its commits does not update with the plugin. It reads the files
  on disk, not what is staged: after a partial `git add -p` it checks the working copy. A commit that only deletes a
  file - `AGENTS.override.md`, the last file of a folder, a module named in a rule - can pass where the full audit
  finds what it broke; nor the age of plans and the memory index are checked on a commit.
- A path such as `src/ids.make_id` is read as a name in code, not a file, when `src/ids.*` exists and what follows
  the module is no file extension. So a missing `android/build.gradle` next to `build.gradle.kts` is not reported,
  and a short name such as `src/app.main` is.
- Whether the files of a rule's path are ones git ignores, `docs_check.py` judges by one name the path could stand for:
  where `.gitignore` names only some of them, it may report the path or miss it. A path that could lie in a submodule,
  in a repository inside the project or behind a link to a folder is not reported: git does not list what is there.
- `review` verifies findings by reproducing them, so even a light review takes minutes
  ([Time and cost](BENCH.md#time-and-cost)).
- `review` counts lines without indentation changes, so a change that mixes re-indented lines with real edits can
  be counted smaller than it is and get the lighter tier. The reviewers still read the whole diff; only the depth
  is chosen from the count.
- The tests of the skills check that each rule is in the text, not that it is worded right; what a rule makes an
  agent do is checked by the reviews and the bench.

## Credits

`grill` and `handoff` are based on the `grilling` and `handoff` skills by Matt Pocock
(https://github.com/mattpocock/skills, MIT).

## License

MIT, see [LICENSE](LICENSE).
