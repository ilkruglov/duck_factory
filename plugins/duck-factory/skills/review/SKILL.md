---
name: review
description: Use after finishing a code change, before the report and before a commit - the one code review to run. Picks its own depth from measured size, blast radius and reversibility, runs in parallel the built-in /code-review, Codex with the skill's brief and, from the normal tier, Codex's adversarial review (in a final review, Codex and a fresh Claude subagent per group of files) plus a check against the plan, verifies each finding, and reports. Also before a pull request, a merge or a release, as a final review of everything since the work started, and for "review this", "check with Codex", a second opinion on a diff. It only finds - fixes come after the user agrees. Not for changes to docs or comments only; a data or config file that the project's code reads counts as code.
argument-hint: "[enhanced | max] [path to the plan]"
---

# Review

One review for a finished change. It finds problems and proves them; it changes no files. Write everything the
user reads in the user's language, the tier names, marks and section titles below included.

Run it once, when the change is finished: before the report and before a commit, not after every intermediate
edit.

## 1. Measure the change and pick the tier

The change is everything uncommitted: modified, staged and new files. Measure, do not estimate; what is arithmetic the
plugin's script counts. It lies two folders above this file, in the plugin's `scripts/`:

```bash
mkdir -p .tmp/review && mktemp -d .tmp/review/XXXXXX
git status --short --untracked-files=all --ignored=matching | tee .tmp/review/<run>/status-before.txt
python3 -I "<plugin root>/scripts/review_measure.py" --critical '<path>' --security '<path>'
```

Run them from the repository root, one after another. The first makes this review's folder and prints its path: put it
in place of `.tmp/review/<run>` in the second command and below - two reviews in one worktree must not overwrite each
other's files. The second shows the tree as it is before the review and saves it as `status-before.txt` in the review's
folder: the last rule of this skill compares the tree with it, and a compaction loses what is only kept in the
conversation. The script takes the project's critical and security paths from you, as "Critical paths" below says: one
`--critical` for each path of the one list, one `--security` for each of the other, none where the project has no such
list. It prints the base, the code lines of each code file, the number of groups, the critical and security paths the
change touches, and the tier the size gives. git counts the lines and the script sorts the files by their names, so its
list is yours to check: where it took a file wrongly - a new file of another task, a document the program loads by a
path it builds, a file named only by chance - run it again with `--not-code <path>` or `--code <path>`, and it counts
again; a file you take out neither counts nor touches a critical path. It counts as follows:

- **Code lines**: added plus deleted, without the lines whose only change is whitespace - unless nothing else changed in
  the file: where indentation is syntax (Python, YAML) a shifted line changes behaviour. A renamed file counts by its
  edits when git sees the rename: it knows the new name (`git mv`, `git add`) and most of the content stayed; else it is
  a deleted file and a new one. Tests, documents (`*.md`, `*.rst`, `*.txt`), data and config files and assets are not
  code, whatever folder they lie in; an asset is not code even when the program loads it. Any other binary file is a
  code file with no lines.
- **Text data the code reads is code.** A text data or config file, or a document, that a code or test file names by
  its whole name - a table the pipeline reads, a fixture, a schema, a prompt - counts line for line, and its bugs are
  bugs: a wrong value there breaks the program like a wrong line of code.
- **No commit yet.** In a repository before its first commit every file is new and the base is the empty tree: use the
  base the script prints wherever a command below says `HEAD` or `<base>`, the script's own `--base` included. Codex's
  adversarial review needs a commit: there it runs with `--scope working-tree` in a final review too.

The rest needs judgement and stays with you; the higher tier wins:

- **Call sites**: for each function, method or class whose behaviour or signature changed, the places that use
  it (LSP find-references; else, from the repository root, `git grep --untracked --no-color -nw -F -e <name>`, which
  reads new files too), summed. Count uses in code only, not in tests, and not the definition itself, an import alone,
  a comment or another thing of the same name. A search that failed - an error, not the exit code 1 of no match - is
  not zero call sites. New code that nothing calls yet counts as 0.
- **One-way door**: the change does something that cannot simply be reverted - a data migration, deleting
  data or files, a release or publication, an external API or webhook contract, the format of files already on
  disk. It is about what applying this change does to what already exists, not about what a new feature lets users
  do later: adding a delete command is reversible code.
- **Critical paths**: the paths the project names under a `Critical paths` heading in its instruction files, the ones
  Claude Code loads: a `CLAUDE.md` with whatever it takes in with `@`, or an `AGENTS.md` where no `CLAUDE.md` and no
  `CLAUDE.local.md` lies in its folder or above it. The list is written for people - bullets, a table, a note after a
  path - so you read it: pass each path or glob to the script as `--critical '<path>'`, in the order of the
  list and as the project wrote it; git reads them as the lines of a `.gitignore`, and the script prints those the
  change touches. A change that touches one of them is reviewed at the enhanced tier. No such list: nothing is critical,
  and you do not make one up from how important the code looks.
- **Security paths**: the paths the project names under a `Security paths` heading in the same files - sign-in,
  permissions, payments, anything that takes input from outside; pass each to the script as `--security '<path>'` the
  same way. A change that touches one makes the review offer the security pass (step 2). It does not change the tier. No
  such list: no security paths, and you do not make one up from what the code handles.
- **A list in a `CLAUDE.md` or an `AGENTS.md` below the root** holds for that file's folder; a list in a file taken in
  with `@` belongs to the file that takes it in. Pass the folder, relative to the repository root, and the path as the
  project wrote it: `--critical-in api '/auth.py'` for `/auth.py` under `Critical paths` in `api/CLAUDE.md` - it touches
  `api/auth.py`, not `web/auth.py` - and `--security-in` the same way. Pass each list once, a parent's before its
  children's, in its own order: a line with `!` takes a path out again where a `.gitignore` would - not a file under a
  folder that a parent's list names whole. `.claude/CLAUDE.md` is the root's own file: its lists go with `--critical`
  and `--security`, and with it there the root has a `CLAUDE.md`.

**Final review.** Before a pull request, a merge - a branch or a worktree merged back included - or a release, and
when the user asks to review all of the work, the change is everything since the commit the work started from,
committed or not. Run it in the worktree of the branch being merged, not in the receiving branch. The base is the
commit named in the plan or the handoff file; else `git merge-base HEAD <the branch the work will be merged into>` -
for a local merge, that local branch; for a pull request, its target as `origin/<target>` after `git fetch` - and
never the branch's own upstream, which after a push is the last pushed commit. If the base comes out as `HEAD` while
the work has commits, ask the user for it. In a repository with no commit yet there is nothing to compare branches by:
the base is the empty tree the script prints. Write the base as the commit hash, not the word `HEAD`, so that a commit
between rounds does not move it. Measure it with the script's `--base <base>`. Reviews of single steps do not replace
it: a bug where two paths written in different steps meet shows only when both are in view.

| Tier | When | Built-in | Codex | Plan check |
|---|---|---|---|---|
| none | no code file changed | - | - | - |
| light | up to 50 code lines, 1 file, up to 5 call sites, no one-way door | `low` | the group brief | no |
| normal | everything else | `medium` | the group brief and adversarial, with a focus | yes |
| enhanced | a one-way door, or a critical path, or over 10 files, or over 20 call sites, or the user asked | `high` | the group brief and adversarial, with a focus | yes |
| final | a final review (step 1): the tier the table gives for the whole change, at least normal | - (step 2) | per group (step 2), and adversarial since the base | yes |
| repeat | after the fixes of the first round, and of a repeat round that confirmed a bug (step 5) | - | the repeat brief, with a Claude subagent (step 5) | no |

A one-way door outweighs every other sign. In doubt between two tiers, take the higher. `max` only when the user
asks for it by name.

The tier comes from this table and from nothing else. A reason the table does not hold - the code "is the core
of the system", the change "feels risky" - does not move the tier. If you think the table is wrong for this
change, say so in one line after the tier line and let the user decide. "In doubt" is doubt about a measurement
(is this a one-way door?), not about importance.

Before starting, say the choice in one line: the numbers, then the row of the table that decided it. The same line
ends the report (step 4):
`Review: normal - 132 code lines, 3 files, 7 call sites, reversible. Decided by: over 50 code lines.`

For tier "none" say so in one line and stop; only the security pass may follow (step 2).

### Groups

At the normal and enhanced tiers, and in a final review, split the change into groups: they set the reviewers of a
final review (step 2) and those of a repeat round (step 5). Every changed file goes to a group: the code files by subsystem - the same directory or module together - and each
test with the code it tests, or with the nearest group. How many groups, counted by code lines and code
files:

| Change | Groups |
|---|---|
| under 100 code lines, or 1-2 files | 1 |
| under 500 code lines | 2 |
| larger | one per three files, rounded up, from 2 to 4 |

With more than one group, the line after the tier line names them: `Groups: audio (player.rs, asio.rs), ui (gui.rs)`.

## 2. Run the checks, in parallel

Start all of them in one message and wait for the completion notices; do not poll. The briefs go to this review's folder
from step 1, `.tmp/review/<run>`. In every brief below, `<path>` is the absolute path of the repository and `<base>` is
the base the script printed - the hash of `HEAD`, or of the empty tree where there is no commit yet - or in a final
review the base from step 1.

**Outside a final review** run the built-in review and Codex as below, each on the whole change; **in a final review**,
the reviewers in "Reviewers per group" and Codex's adversarial review.

**Built-in review.** Skill tool, skill `code-review`, args `<level> <absolute path of the repository root>`, the level
from the tier table, or `max` when the user asked for it. Never with `--fix`.

**Codex.** Find the plugin (the path changes with its version):

```bash
claude plugin list --json | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{const p=JSON.parse(s).find(x=>x.id==="codex@openai-codex"&&x.enabled);if(!p){console.error("codex@openai-codex is not enabled here");process.exit(1)}process.stdout.write(p.installPath)})'
```

It prints the plugin's path. Shell variables do not survive between Bash calls: put that path in place of
`<CODEX_ROOT>` into every command below. Every Codex command runs under `timeout 900` (15 minutes; `gtimeout` from
coreutils on macOS), and the task with the brief for the whole change under `timeout 1800`: on a large change it
takes longer than 15 minutes. When it ends by the timeout, the Codex job may still run behind the helper: find it with
`codex-companion.mjs status` and stop it with `codex-companion.mjs cancel <job-id>`: it is then a reviewer that gave
no result ("When Codex is not available" says what follows).

From the repository root, in the background (`run_in_background: true`):

- every tier, outside a final review: the group brief below for the whole change - all its files are the reviewer's
  part - written to `.tmp/review/<run>/codex.md` (never put it into the command line: it has backticks, and the shell
  would run them):
  `timeout 1800 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort <codex-level> --prompt-file .tmp/review/<run>/codex.md`
- normal and enhanced, and alongside it: `timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" adversarial-review --wait --scope working-tree '<focus>'`;
  in a final review `adversarial-review --wait --base <base> '<focus>'`, which sees only the commits since the base:
  say so when the change has uncommitted files. With no commit yet it stays `--scope working-tree`.
  The focus names what this diff puts at risk, from its content: error handling and silent failures, concurrency
  and ordering, the migration and its rollback, whether the tests would fail without the change, the contracts of
  external APIs and libraries the code relies on.
  The focus goes in single quotes, with no single quote, backtick or `$` inside it.

Codex runs the model from its own configuration (`~/.codex/config.toml` and a trusted project's `.codex/config.toml`);
do not pass a model. The level of reasoning is set by the command: `<codex-level>` is `high` at the enhanced tier - in a final
review, when the table puts the whole change there - and `medium` at every other, and the repeat rounds and the
simplification run at `medium` - on the benchmark `medium` found as many important bugs as `high` and `xhigh` for two
fifths of the tokens of `high` and a third of those of `xhigh`, while the level of the configuration may be any. The
adversarial review takes no level: it runs at the level of Codex's configuration. Its output ends with a `# Codex
Adversarial Review` block. Outside a final review both cover every uncommitted file, including changes that are not
yours: say so when such files are in `git status`.

**Waiting for Codex.** A Codex command is a background call of its own. Several tasks of one round may share one
background call: each is started with `&` and writes its output and then its exit code into a file of its own in
`.tmp/review/<run>/`, with a `wait` as the last command, which returns 0 whatever the tasks did - in the form shown
below. That call ends when all of them have: read each task's file, and treat one whose code is not 0 as that reviewer
not finished or, when its output says so, as Codex not available. A file that ends with code 0 and holds no result is a
reviewer that gave no result as well. The call's notice is for those Codex tasks only; a Claude subagent reports by its
own notice. Write the briefs before the call. Never wait in a loop over `pgrep`, `ps` or a file: such a loop matches its
own command line and never ends, and nobody learns that the reviewers are done.

```bash
(timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort medium --prompt-file .tmp/review/<run>/repeat-<round>-1.md > .tmp/review/<run>/repeat-<round>-1-out.txt 2>&1; echo "exit=$?" >> .tmp/review/<run>/repeat-<round>-1-out.txt) &
(timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort medium --prompt-file .tmp/review/<run>/repeat-<round>-2.md > .tmp/review/<run>/repeat-<round>-2-out.txt 2>&1; echo "exit=$?" >> .tmp/review/<run>/repeat-<round>-2-out.txt) &
wait
```

**Reviewers per group** (a final review). For each group start two reviewers, both with the group brief below, all of
them in one message. Codex: write the brief to `.tmp/review/<run>/group-<number>.md` - never put it into the command line: it has
backticks, and the shell would run them - and run in the background (several such tasks run in parallel):

```bash
timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort <codex-level> --prompt-file .tmp/review/<run>/group-<number>.md
```

Claude: a Claude subagent with a fresh context (Agent tool, `general-purpose`) with the same brief. The built-in
review does not run then: it takes the whole uncommitted diff, not a group and not the commits since a base. If the
user asked for `max`, also run the built-in review at `max` on the whole change; it takes the commits since the
upstream, not since the base, so say in the report when the two differ.

> Review the changes in the repository at `<path>` since `<base>` (`git diff <base>` shows them, uncommitted files
> included; new files: `git ls-files -o --exclude-standard`). Your part is these files: `<files>`; read any other file
> you need. Do not change any files. Do the review yourself: do not start a review skill or other reviewers. Read the
> project's rules first - the instruction files Claude Code would load for your files (`CLAUDE.md`, `AGENTS.md`,
> `.claude/rules/` and the like) not already in your context, and the files they point to that cover your files - and
> report a change that breaks them as a finding. Read each of your files in full, not only the changed lines. For
> every new or changed type, value, message or command that crosses a function or module boundary, find the code that
> consumes it - often outside the change - and check that it handles it rather than dropping it. Check the code
> against the contracts of the external APIs, operating-system calls and libraries it relies on, from their
> documentation or source. `<At the enhanced tier: This change is reviewed at the enhanced tier because <the reason
> from the tier line>: try to prove it is broken in these directions - <focus> - and reproduce each finding with a
> script or command, without editing project files. For each finding name the test that should have caught it.>` If
> you cannot do this as written - a file is missing, a command fails, a tool you need is not there - say so in the
> first line of your answer. Report each bug separately: what breaks and on what input, file:line, and how you
> verified it. Number the findings. Answer in <the user's language>.

**Security pass - only after the user says yes.** Offer it in a final review and when the change touches a security
path (step 1), once per piece of work: not again in a repeat round, whatever the answer was. Run it without a
question when the user asked for it. Offer it right after starting the checks above, with one AskUserQuestion: why it
is offered (a final review, or the security paths the change touches, by name) and that it is one more reviewer for a
few minutes; the options: run it, skip it. If AskUserQuestion is not available (a headless run), ask it among the
questions at the end of the report (step 4). On yes, write the brief below to `.tmp/review/<run>/security.md` and run
it in the background:

```bash
timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort <codex-level> --prompt-file .tmp/review/<run>/security.md
```

> Look for security vulnerabilities in the changes in the repository at `<path>` since `<base>` (`git diff <base>`
> shows them, uncommitted files included; new files: `git ls-files -o --exclude-standard`). Do not change any files.
> Do the review yourself: do not start a review skill, a security scan or other reviewers. Read the project's rules
> first - the instruction files Claude Code would load for the changed files (`CLAUDE.md`, `AGENTS.md`,
> `.claude/rules/` and the like) not already in your context, and the files they point to that cover them - and its
> `SECURITY.md` files, if there are any, from the root down to the changed files, the nearest one winning: if they
> describe the threat model or what the project counts as a finding, follow them. First say who can reach the changed
> code and what input crosses a trust boundary, then check injection (SQL, command, path, template), authentication
> and authorization bypasses, data of one user or tenant reaching another, secrets in code or logs, unsafe
> deserialization or eval, cross-site scripting, server-side request forgery, and new or unpinned dependencies. If you
> cannot do this as written - a file is missing, a command fails, a tool you need is not there - say so in the first
> line of your answer. Report only what is reachable: for each finding the path from the input to the harm, file:line,
> how you verified it, and its level - critical, high, medium or low. Number the findings. Answer in <the user's
> language>.

**Plan check** (normal and enhanced). The plan is the one the user named for this task; else the one written in this
session by `grill`, or named in the handoff file or in the review's `state.md`, or passed as an argument. Write its
path into `state.md` (step 5); after a compaction or a resume take it from there, and of two plans that fit never pick
one by its date. No such plan, or several and none named: skip the check and say so.

Write this brief to `.tmp/review/<run>/plan-check.md` and run in the background:

```bash
timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort <codex-level> --prompt-file .tmp/review/<run>/plan-check.md
```

> Compare the uncommitted changes (in a final review: the changes since `<base>`) in the repository at `<path>` with
> the plan in `<plan path>`. Do not change any files. If you cannot do this as written - a file is missing, a command
> fails, a tool you need is not there - say so in the first line of your answer. Report only: (a) what the plan asks
> for that is missing or partial; (b) behaviour in the diff the plan did not ask for; (c) acceptance criteria that
> nothing in the diff or the tests checks. Outside a final review, a criterion the plan says is met after the review
> is neither missing nor unchecked: leave it out. Quote the plan line and cite file:line. If the change matches the
> plan, say so in one line. Answer in <the user's language>.

### When Codex is not available

A limit, no login, a model error or `[codex] Turn failed.`: do not retry and never switch the model. Say it in one line with the reason as Codex gave it, and for the rest of this session review
with Claude only:

- at the light tier the built-in review goes one level up, `low` to `medium`; the other tiers keep theirs;
- outside a final review, with more than one group, also one Claude subagent with a fresh context and the group brief
  for the whole change;
- in a final review, only the Claude subagents review the groups;
- the plan check and the security pass are done by a subagent with a fresh context and the same brief;
- do not call Codex again in this session unless the user says it is back.

If the Codex plugin is not enabled in this project, that is the same case.

**A reviewer that gave no result** for another reason than those above - it died, or gave nothing in its time limit and
was stopped - has checked nothing: that is not a clean pass, and alone it does not make Codex unavailable. Start it once
more. If it gives no result again, go on without it and name the gap in the report, under what was not covered: the gap
is not a question to the user and does not keep the review open.

## 3. Verify the findings

Reviewers are wrong in the same confident tone they are right in. Before the report, check every finding that
claims a bug:

- read the code at the cited lines and the code around it;
- where it is cheap, reproduce it: a short script in `.tmp/` of the project, or an existing test with changed
  input. Do not edit project files for this.

Mark each one: **confirmed** (how: the command and its result, or the lines that prove it), **not confirmed** (why),
or **not checked** (why not). Merge duplicates from different reviewers into one finding, write in `state.md` who
found it and give it its number (step 4).
Findings about style or simplification need no proof; keep them apart from bugs. For each confirmed bug, check the
places where the same logic repeats - a mirrored version, another call path - and name those places with the finding,
saying whether the bug is there too.

## 4. Report

Start with the outcome in one line: how many findings are open and whether they are confirmed, or that the review is
clean. A review with a check that did not finish is not clean: that line says what is missing. Then only the sections
that have something in them, in this order:

1. **Findings**, under a heading for each severity - critical, high, medium, low, these four words in the user's
   language - the most damaging first: confirmed and unchecked bugs, what the plan check found missing, extra or
   unchecked, and findings that are a decision. A part of the plan it found missing is a finding like the others:
   fixed after the user's yes. A critical, high or medium finding, and one that is a decision, is a short paragraph:
   its number and a short title in bold, as in `**3. Duplicate IDs after a deletion**`, then `file:line` and where
   the same logic repeats, what breaks on what input, how it was verified (step 3); a security finding is marked as
   such. A low finding is one line - number and title in bold, its place; the rest stays in `state.md`, given by number
   on request.
2. **Quality notes**: briefly; the simplification step will take most of them.
3. **Not confirmed**: one line each, with its number, so the user can disagree.

**Form.** The outcome line is in bold. No table and no labels: a finding reads as a paragraph; who found it stays in
`state.md`. The line of the checks stands under a horizontal rule after an empty line; a clean review has
no rule. An empty line also sets off the tier line. No emoji and no other decoration.

Then, with no heading, a line or two: the checks that ran and what was not covered - tests not run, platforms not
checked, Codex unavailable, a reviewer that gave no result, the plan check or the security pass skipped and why. The
report ends with the tier line of step 1, without the `Groups:` line; questions asked in text come after it. A clean
review is three lines: the outcome, the checks and what was not covered, the tier line.

**Numbers.** A finding - a bug, a plan gap, a decision, a rare case, confirmed or not - gets a number when it first
goes into a report: one sequence for the whole review, kept through every round, a compaction and a resume. Give a
number in `state.md` first and copy it from there into the report. Write it in bold, so that Markdown does not show
the lines as a list and renumber them. A new finding takes the next number; a number is never reused or changed, also
when the order, the severity or the status of the finding changes. Quality notes have no numbers. In a repeat round
the first line names the closed ones by their numbers - fixed, accepted as limits - and only what is new or still open
is given in full; a fix that did not remove its bug stays under its number.

Ask only where the user has something to decide: a report that leaves nothing to fix, to simplify or to ask ends
without a question.

End with the open questions, each under a letter - a, b, c - so that one yes cannot answer two and a letter is not
taken for the number of a finding; they name the findings by their numbers: the security pass, when it is offered in
text (step 2); fix the confirmed bugs and simplify, when there is anything to fix or simplify; each finding that is a
decision rather than a bug (a trade-off, a change of behaviour), as its own question, asked in plain words as the end
of step 5 says. A yes to some numbers covers only those; when an answer can be read two ways, ask again before acting.
With a yes to the security pass and to the fixes, the pass runs first.

## 5. After the user agrees

A yes covers the findings the user has seen and the steps below; findings that come later, such as those of the
security pass, are fixed after the user has seen them and said yes. In this order:

1. Each confirmed bug: a failing test that fails on the bug itself - on the wrong value, not on an import error or a
   typo in the test - then the fix, then that test and the tests of the module it is in. The same yes covers the
   places the report named for it; the same bug anywhere else goes to the user first. Keep the list of the fixed
   places: file:line and what was fixed.
2. The project's full test suite once, after all the fixes of the round.
3. A **repeat** review of the fixes with the repeat brief below: one Codex task and a Claude subagent with a fresh
   context at effort `medium` (Agent tool, `effort: "medium"`) for each group where something was fixed (step 1,
   "Groups"), with that group's places - all of them when
   they are in one group. A fixed place outside the change goes with the group of the code it belongs to, or the
   nearest one; with no groups (the light tier) all the places are one group, number 1. Write each Codex brief to
   `.tmp/review/<run>/repeat-<round>-<group number>.md` and run it in the background:

   ```bash
   timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort medium --prompt-file .tmp/review/<run>/repeat-<round>-<group number>.md
   ```

   Without Codex, the subagent alone. Drop findings the previous round already reported and the user already decided
   on - except one the fix was meant to remove: if it is still there, it is a bug again.

**Which fixes get a repeat round.** The fixes of the first round always do. After a repeat round the next one runs only
when that round confirmed (step 3) a bug of ordinary use, a fix that did not remove its bug, or one that - however
rare - would lose data, money or access, is a security risk or breaks what the change is for; it covers the fixes of
those bugs. The fixes of rare ones the user picked, and of tests that did not fail without their fix, start no round:
their own tests (step 1) and the full suite (step 2) check them. A round that leaves no finding, no decision and no work
ends the review without a question, whatever its number; the closing steps 4 and 5 below still run. The user can ask for
one more round at any time.

**The state of the review** is kept on disk, not in your memory of the conversation. Keep
`.tmp/review/<run>/state.md`, in the review's folder from step 1: the header below - a first line `Status: active` and
six lines under it, no second `Status` line - and under it, after a blank line, in free words: the round's number, the
base and the groups, the fixed places, all the findings by their numbers, open and closed - title, place,
severity, who found it, status and the user's decision - the reviewers that did not finish, and the path of the plan
the change is checked against. Write it before you send the report of each round - the turn ends with the report - and again after the user's answer to it.
Change the line to `Status: done` when no step of the review is left, and not before: the closing steps 4 and 5 below
are part of it; a report that leaves nothing to fix, to simplify or to ask ends it at once. After a compaction, and
whenever you are not sure which round this is, read it first, also before you name a number: the plugin's hook names
the state files still active, and on a resume or after a compaction one that says `done` with work left.

The header, in English and in exactly this form, changed in place:

```text
Status: active
Review state: 1
Round: 1
Pending decisions: 0
Open fixes: 0
Pending checks: 1
Simplification: pending
```

`Round` counts from 1, the first review included. The three counts are the questions to the user not yet answered, the
agreed fixes not yet made and the required checks not yet finished, the reviewers still running included; what the user
declined or accepted as a limit leaves the counts. `Simplification` is `pending`; `done` once step 4 has run, also when
it changed nothing; or `skipped` when it does not run: the user declined it or wanted only the report, or the first
report left nothing to fix and nothing to simplify. `Status: done` needs every count at 0 and the simplification `done`
or `skipped`. After a compaction or a resume set the header right by the reports and the user's last answer before you
go on.

In a repeat round the reviewers mark each new bug as ordinary use or a rare coincidence. A finding goes to the list of
rare ones only when every reviewer who reported it marked it rare, it is a new bug - not a fix that did not remove its
bug, not a test that does not fail without its fix - and it would not lose data, money or access, is not a security
risk and does not break what the change is for. That list is not verified: the report gives it apart from the bugs, a
line each - what has to coincide and what happens then - as not checked, under its number, and the user picks which
to fix; one the user
picks is verified (step 3) before it is fixed, the others are named as accepted limits. Every other finding is
verified and reported as steps 3 and 4 say and fixed after the user's yes.

When a round leaves nothing left to fix, or the user accepts what is left as limits, the work ends with these two
steps, once for the whole work:

4. Simplify the change: Codex lists simplifications, and you go through the diff yourself meanwhile. The directions,
   for both: reuse - code that re-implements a helper the codebase already has; simplification - duplication, state
   that can be derived, abstractions with one user, dead code and leftovers of the fixes; efficiency - repeated reads
   and computation; altitude - a special case where the general rule should change; in the text of skills, prompts and
   docs, rules repeated or contradicting each other within the text, between mirrored versions and with the README,
   rules longer than an agent needs, and instructions that make an agent do needless calls and reads. Write to
   `.tmp/review/<run>/simplify-find.md`: "Find simplifications in the change in the repository at `<path>` since
   `<base>` (`git diff <base>`, uncommitted files included; new files: `git ls-files -o --exclude-standard`). Do not
   change any files. Do it yourself: do not start a skill or other agents. Read the project's rules first - the
   instruction files for the changed files (`CLAUDE.md`, `AGENTS.md`, `.claude/rules/` and the like) not already in
   your context - and keep to them. Look for: `<the directions above>`. If you cannot do this as written - a file is
   missing, a command fails, a tool you need is not there - say so in the first line of your answer. Report only
   changes that keep behaviour and stay inside the change, each separately: file:line, what to change, why the
   behaviour stays the same. Number them. Answer in <the user's language>." Run it in the background:

   ```bash
   timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort medium --prompt-file .tmp/review/<run>/simplify-find.md
   ```

   Wait for Codex's list before you edit: your edits would move its line numbers. From Codex's list drop taste - a
   rewrite with no real gain, such as savings on a path that rarely runs - and anything that changes behaviour or
   touches code the change did not touch; check each remaining item against the code. Apply those and your own, your
   own under the same limits: what keeps behaviour and stays inside the change. Without Codex, the step is yours
   alone. Keep the list of the places this step changed, each with its text before and after, taken from your edits.

5. The project's tests, then one Codex task (without Codex, a Claude subagent with a fresh context) with the repeat
   brief for the places the simplification changed, with their text before and after and the bracketed check; when step
   4 changed nothing, skip this step. Write the Codex brief to `.tmp/review/<run>/simplify.md` and run it in the
   background:

   ```bash
   timeout 900 node "<CODEX_ROOT>/scripts/codex-companion.mjs" task --fresh --effort medium --prompt-file .tmp/review/<run>/simplify.md
   ```

The repeat brief:

> Check the fixes just made in the repository at `<path>`. The fixed places: `<file:line - what was fixed, one per
> line>`. Do not change any files. Do the review yourself: do not start a review skill or other reviewers. Read the
> project's rules first - the instruction files Claude Code would load for the fixed files (`CLAUDE.md`, `AGENTS.md`,
> `.claude/rules/` and the like) not already in your context, and the files they point to that cover them - and report
> a fix that breaks them. For each fixed place read the fix, the code that calls it, the code it calls and its tests:
> check that the fix removes the bug, that nothing that uses it breaks, and that its test would fail without it.
> `<After a simplification: check instead that the behaviour stayed the same and nothing that uses it breaks.>` Do not
> review the rest of the change again. If you cannot do this as written - a file is missing, a command fails, a tool
> you need is not there - say so in the first line of your answer. Report each bug separately: what breaks and on what
> input, file:line, and how you verified it. Mark each new bug: it happens in ordinary use, or only in a rare
> coincidence - then say what has to coincide. Number the findings. Answer in <the user's language>.

After the third repeat round, when it too confirmed a bug, stop and ask before any more fixes: go on, simplify the
approach, or accept what is left; say how many real bugs each round brought. Do not fix in circles.

Ask it in plain words, for someone who has not read the diff and does not know the review's terms, in five or six
sentences: what keeps going wrong, on one real input; when it happens to this user - on their setup today, only after
a change they may never make, or that you could not tell, and what would tell; what you propose, what it costs them,
and what you did not check when the proposal rests on it. The other options go into the options - where the question
is asked in text, under the question - each by what the user gets and gives up: which behaviour goes away and what
stops breaking if the approach is simplified; which inputs will keep failing, listed, if it stays as it is. When the
user answers with a question or says they do not follow, answer it or explain again in other words, in your reply
text, say whether it changes your proposal, and only then ask again. A finding that is a decision is asked the same
way; where nothing breaks, say in place of the failure what the change does differently from before. The other
questions of this skill - the base of a final review, the security pass, whether to fix - stay as short as they are,
in the same plain words. These are the `grill` skill's rules for a question to the user - its parts "The reader", "The
explanation", "The question" and "When the user answers with a question"; when that skill is in your context, they
hold in full.

## Rules

- During the review change nothing but files in `.tmp/`.
- Start every Claude subagent of this skill without the `model` parameter: it then runs on the session's model.
- The tools you run write into the project too: `uv run` leaves `uv.lock` and `.venv`, a test run leaves caches.
  Before the report compare `git status --short --untracked-files=all --ignored=matching` with the one from step 1 -
  the saved `status-before.txt` -, remove what the review itself created outside `.tmp/`, and name it in the report.
  Leave alone everything that was there before.
- Before a public commit, push or release, check the proposed tree against the project's sharing choice. From the root
  run `git ls-files -- docs/plans/ docs/decisions.md docs/decisions-archive.md` on the intended index.
  Check outgoing commits too. If local records would be published or their status is unclear, stop and report
  the paths. Never change tracking or rewrite history on your own.
- Commit and push only on the user's command; a clean review is not that command.
- Do not lower the tier to save time, do not raise it for a reason the table does not hold, and never go to
  `max` on your own.
