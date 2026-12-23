---
name: review
description: Use after finishing a code change, before the report and before a commit - the one code review to run. Picks its own depth from measured size, blast radius and reversibility, runs in parallel the built-in /code-review, Codex with the skill's brief and, from the normal tier, Codex's adversarial review (in a final review, Codex and a fresh Claude subagent per group of files) plus a check against the plan, verifies each finding, fixes the confirmed bugs without asking, and reports. Also before a pull request, a merge or a release, as a final review of everything since the work started, and for "review this", "check with Codex", a second opinion on a diff. Told to change nothing, it only reports. Not for changes to docs or comments only; a data or config file that the project's code reads counts as code.
argument-hint: "[enhanced | max] [path to the plan]"
---

# Review

One review for a finished change. It finds problems, proves them, fixes the bugs it proved and asks the user only
about decisions. A plain request to review the change in this project is a request for all of it, fixes included. Only
when the user says to change nothing ("just check", "change nothing") or the change is somebody else's, such as a
colleague's pull request, fix and simplify nothing and ask about no finding, whatever a step below says: verify and
report. Write everything the user reads in the user's language, the tier names, marks and section titles below
included.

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
  base the script prints wherever a command below says `HEAD` or `<base>`, the script's own `--base` included.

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
| repeat | after the first fixes and qualifying later fixes (step 4) | - | the repeat brief, with a Claude subagent (step 4) | no |

A one-way door outweighs every other sign. In doubt between two tiers, take the higher. `max` only when the user
asks for it by name.

The tier comes from this table and from nothing else. A reason the table does not hold - the code "is the core
of the system", the change "feels risky" - does not move the tier. If you think the table is wrong for this
change, say so in one line after the tier line and let the user decide. "In doubt" is doubt about a measurement
(is this a one-way door?), not about importance.

Before starting, say the choice in one line: the numbers, then the row of the table that decided it. The same line
ends the report (step 5):
`Review: normal - 132 code lines, 3 files, 7 call sites, reversible. Decided by: over 50 code lines.`

For tier "none" say so in one line and stop; only the security pass may follow (step 2).

### Groups

At the normal and enhanced tiers, and in a final review, split the change into groups: they set the reviewers of a
final review (step 2) and those of a repeat round (step 4). Every changed file goes to a group: the code files by subsystem - the same directory or module together - and each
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

**Codex.** Every Codex task runs through `codex_task.py` in duck-factory's `scripts/`, the `<plugin root>` of step 1:
it runs `codex exec` read-only on the brief, prints Codex's answer and moves its Codex session to the archive. Its
first argument is the limit: 1800 seconds for `codex.md` and `adversarial.md` - on a large change they take longer
than 15 minutes - and 900 for the rest. A task past its limit is stopped with all it started, exit code 124: a reviewer that gave no result
("When Codex is not available" says what follows).

From the repository root, in the background (`run_in_background: true`), each brief written to its file in
`.tmp/review/<run>/` (never put it into the command line: it has backticks, and the shell would run them):

- every tier, outside a final review: the group brief below for the whole change - all its files are the reviewer's
  part - in `codex.md`:
  `python3 -I "<plugin root>/scripts/codex_task.py" 1800 --effort <codex-level> --prompt-file .tmp/review/<run>/codex.md`
- normal and enhanced, alongside it, the adversarial review - in a final review, for the whole change since the base:
  the same brief with its bracketed sentence, in `adversarial.md`:
  `python3 -I "<plugin root>/scripts/codex_task.py" 1800 --effort <codex-level> --prompt-file .tmp/review/<run>/adversarial.md`
  The focus names what this diff puts at risk, from its content: error handling and silent failures, concurrency and
  ordering, the migration and its rollback, whether the tests would fail without the change, the contracts of external
  APIs and libraries the code relies on.

Codex runs the model from its own configuration (`~/.codex/config.toml` and a trusted project's `.codex/config.toml`);
do not pass a model. The level of reasoning is set by the command: `<codex-level>` is `high` at the enhanced tier - in
a final review, when the table puts the whole change there - and `medium` at every other, in the repeat rounds and the
simplification - on the benchmark `medium` found as many important bugs as `high` and `xhigh` for two fifths of the
tokens of `high` and a third of those of `xhigh`. Outside a final review both cover every uncommitted file, those that
are not yours too: say so when `git status` has them.

**Waiting for Codex.** A Codex command is a background call of its own. Several tasks of one round may share one
background call: each is started with `&` and writes its output and then its exit code into a file of its own in
`.tmp/review/<run>/`, with a `wait` as the last command, which returns 0 whatever the tasks did - in the form shown
below. That call ends when all of them have: read each task's file, and treat one whose code is not 0 as that reviewer
not finished or, when its output says so, as Codex not available. A file that ends with code 0 and holds no result is
a reviewer that gave no result as well. The call's notice is for those Codex tasks only; a Claude subagent reports by
its own notice. Write the briefs before the call. Never wait in a loop over `pgrep`, `ps` or a file: such a loop
matches its own command line and never ends.

```bash
(python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort medium --prompt-file .tmp/review/<run>/repeat-<round>-1.md > .tmp/review/<run>/repeat-<round>-1-out.txt 2>&1; echo "exit=$?" >> .tmp/review/<run>/repeat-<round>-1-out.txt) &
(python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort medium --prompt-file .tmp/review/<run>/repeat-<round>-2.md > .tmp/review/<run>/repeat-<round>-2-out.txt 2>&1; echo "exit=$?" >> .tmp/review/<run>/repeat-<round>-2-out.txt) &
wait
```

**Reviewers per group** (a final review). For each group start two reviewers, both with the group brief below, all of
them in one message. Codex: write the brief to `.tmp/review/<run>/group-<number>.md` and run in the background, all in
parallel:

```bash
python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort <codex-level> --prompt-file .tmp/review/<run>/group-<number>.md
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
> documentation or source. `<In the adversarial review, and per group in a final review at the enhanced tier: Try to
> prove this change is broken in these directions - <focus> - and reproduce each finding with a script or command,
> without editing project files. For each finding name the test that should have caught it.>` If
> you cannot do this as written - a file is missing, a command fails, a tool you need is not there - say so in the
> first line of your answer. Report each bug separately: what breaks and on what input, file:line, and how you
> verified it. Number the findings. Answer in <the user's language>.

**Security pass - only after the user says yes.** Offer it in a final review and when the change touches a security
path (step 1), once per piece of work: not again in a repeat round, whatever the answer was. Run it without a question
when the user asked for it. Offer it right after starting the checks above, with one AskUserQuestion. Explain first,
in the reply text: what the change takes in from outside, on one real case, why it is offered (a final review, or the
security paths the change touches, by name) and that it is one more reviewer for a few minutes; the choices: run it,
skip it. If AskUserQuestion is not available (a headless run), ask it among the questions at the end of the report
(step 5). On yes, write the brief below to `.tmp/review/<run>/security.md` and run it in the background:

```bash
python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort <codex-level> --prompt-file .tmp/review/<run>/security.md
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
path into `state.md` (step 4); after a compaction or a resume take it from there, and of two plans that fit never pick
one by its date. No such plan, or several and none named: skip the check and say so.

Write this brief to `.tmp/review/<run>/plan-check.md` and run in the background:

```bash
python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort <codex-level> --prompt-file .tmp/review/<run>/plan-check.md
```

> Compare the uncommitted changes (in a final review: the changes since `<base>`) in the repository at `<path>` with
> the plan in `<plan path>`. Do not change any files. If you cannot do this as written - a file is missing, a command
> fails, a tool you need is not there - say so in the first line of your answer. Report only: (a) what the plan asks
> for that is missing or partial; (b) behaviour in the diff the plan did not ask for; (c) acceptance criteria that
> nothing in the diff or the tests checks. Outside a final review, a criterion the plan says is met after the review
> is neither missing nor unchecked: leave it out. Quote the plan line and cite file:line. If the change matches the
> plan, say so in one line. Answer in <the user's language>.

### When Codex is not available

A limit, no login, a model error or a `[codex] Turn failed` line: do not retry and never switch the model. Say it in one line with the reason as Codex gave it, and for the rest of this session review
with Claude only:

- at the light tier the built-in review goes one level up, `low` to `medium`; the other tiers keep theirs;
- outside a final review, with more than one group, also one Claude subagent with a fresh context and the group brief
  for the whole change;
- in a final review, only the Claude subagents review the groups;
- the plan check and the security pass are done by a subagent with a fresh context and the same brief;
- do not call Codex again in this session unless the user says it is back.

No `codex` command - the script says so and exits with 127 - is the same case, and so is a Codex older than 0.180,
which rejects `--effort`.

**A reviewer that gave no result** for another reason than those above - it died, or gave nothing in its time limit and
was stopped - has checked nothing: that is not a clean pass, and alone it does not make Codex unavailable. Start it once
more. If it gives no result again, go on without it and name the gap in the report, under what was not covered: the gap
is not a question to the user and does not keep the review open.

## 3. Verify the findings

Reviewers are wrong in the same confident tone they are right in. Before you fix or report anything, check
every finding that claims a bug:

- read the code at the cited lines and the code around it;
- where it is cheap, reproduce it: a short script in `.tmp/` of the project, or an existing test with changed
  input. Do not edit project files for this.

Mark each one: **confirmed** (how: the command and its result, or the lines that prove it), **not confirmed** (why),
or **not checked** (why not). Merge duplicates from different reviewers into one finding, write in `state.md` who
found it and give it its number (step 5).
Findings about style or simplification need no proof; keep them apart from bugs. For each confirmed bug, check the
places where the same logic repeats - a mirrored version, another call path - and name those places with the finding,
saying whether the bug is there too.

## 4. Fix what was confirmed

Fix every confirmed bug without asking whether to, in the first round and in each later one: the user asked for work
that is right. Only where the rules of the user or the project say to ask before fixing what a review found, the
report comes first, with that question. What the plan asks for and the change lacks is a bug here, and so is a finding
of the security pass. Start when every check of the round has finished, and let no reviewer read while you edit. Do
not stop between the rounds: say in one line what the round found and go on. The one report comes last (step 5).

**Decisions stay with the user.** Not yours to fix is a finding whose fix would change what the product does beyond the
task and the plan, take back behaviour the plan did not ask for, reach code outside this task, delete data or do what
cannot be undone. Fix the rest and ask about these after the report; ask earlier only when nothing else can be fixed
without the answer. In this order:

1. Each confirmed bug: a failing test that fails on the bug itself - on the wrong value, not on an import error or a
   typo in the test - then the fix, then that test and the tests of the module it is in. Fix it also in the places
   step 3 named that belong to this task; anywhere else it is a decision. Keep the list of the fixed places: file:line
   and what was fixed.
2. The project's full test suite once, after all the fixes of the round.
3. A **repeat** review of the fixes with the repeat brief below: one Codex task and a Claude subagent with a fresh
   context at effort `medium` (Agent tool, `effort: "medium"`) for each group where something was fixed (step 1,
   "Groups"), with that group's places - all of them when they are in one group. A fixed place outside the change goes
   with the group of the code it belongs to, or the nearest one; with no groups (the light tier) all the places are
   one group, number 1. Write each Codex brief to `.tmp/review/<run>/repeat-<round>-<group number>.md` and run it in
   the background:

   ```bash
   python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort medium --prompt-file .tmp/review/<run>/repeat-<round>-<group number>.md
   ```

   Without Codex, the subagent alone. Drop findings an earlier round settled - left as a limit or put down as a
   decision - except one the fix was meant to remove: if it is still there, it is a bug again.

**Which fixes get a repeat round.** The fixes of the first round always do. After a repeat round the next one runs only
when that round confirmed (step 3) a bug of ordinary use, a fix that did not remove its bug, or one that - however
rare - would lose data, money or access, is a security risk or breaks what the change is for; it covers the fixes of
those bugs. The fixes of rare ones, and of tests that did not fail without their fix, start no round: their own tests
(step 1) and the full suite (step 2) check them. A round that leaves nothing to fix is the last one, whatever its
number. The user can ask for one more round at any time.

**The state of the review** is kept on disk, not in your memory of the conversation. Keep
`.tmp/review/<run>/state.md`, in the review's folder from step 1: the header below - a first line `Status: active` and
six lines under it, no second `Status` line - and under it, after a blank line, in free words: the round's number, the
base and the groups, the fixed places, all the findings by their numbers, open and closed - title, place, severity,
who found it, status and the user's decision - the reviewers that did not finish, and the path of the plan the change
is checked against. Write it when a round is verified, when its bugs are fixed, and before the report - the turn ends
with the report - and after the user's answer to it. Change the line to `Status: done` when no step of the review is
left, and not before: the closing steps 4 and 5 below are part of it, and so are the user's answers. After a
compaction, and whenever you are not sure which round this is, read it first, also before you name a number: the
plugin's hook names the state files still active, and on a resume or after a compaction one that says `done` with work
left.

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
confirmed bugs not yet fixed and the required checks not yet finished, the reviewers still running included; what the
user declined or did not want fixed, or what is left as it is, leaves the counts. `Simplification` is `pending`;
`done` once the closing step 4 has run, also when it changed nothing; or `skipped` when it does not run: the user
wanted nothing changed, or the first round left nothing to fix and nothing to simplify. `Status: done` needs every
count at 0 and the simplification `done` or `skipped`. After a compaction or a resume set the header right by the
reports and the user's last answer before you go on.

In a repeat round the reviewers mark each new bug as ordinary use or a rare coincidence. A finding goes to the list of
rare ones only when every reviewer who reported it marked it rare, it is a new bug - not a fix that did not remove its
bug, not a test that does not fail without its fix - and it would not lose data, money or access, is not a security
risk and does not break what the change is for. Of that list verify (step 3) only what a few lines would remove, and fix
it once confirmed; the others are limits, given in the report as not checked, a line each - what has to coincide and
what happens then. Every other finding is verified and fixed like those of the first round.

When a round leaves nothing left to fix, or the user accepts what is left as limits, the work ends with these two
steps, once for the whole work. A decision that waits for the user does not hold them up: leave its places as they are.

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
   python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort medium --prompt-file .tmp/review/<run>/simplify-find.md
   ```

   Wait for Codex's list before you edit: your edits would move its line numbers. From Codex's list and your own drop
   taste - a rewrite with no real gain, such as savings on a path that rarely runs - and anything that changes
   behaviour or touches code this task did not change; check each remaining item against the code and apply it.
   Without Codex, the step is yours alone. Keep the list of the places this step changed, each with its text before
   and after, taken from your edits.

5. The project's tests, then one Codex task (without Codex, a Claude subagent with a fresh context) with the repeat
   brief for the places the simplification changed, with their text before and after and the bracketed check; when step
   4 changed nothing, skip this step. Write the Codex brief to `.tmp/review/<run>/simplify.md` and run it in the
   background:

   ```bash
   python3 -I "<plugin root>/scripts/codex_task.py" 900 --effort medium --prompt-file .tmp/review/<run>/simplify.md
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

After the third repeat round, when it too confirmed a bug that starts a round, stop and ask before any more fixes: go
on, simplify the approach, or accept what is left; say how many real bugs each round brought. Do not fix in circles.

## 5. Report

It comes when nothing is left that you fix yourself, or when the work cannot go on without an answer. Start with the
outcome in one line: how many bugs were fixed, how many findings are open and whether they are confirmed, or that the
review is clean. A review with a check that did not finish is not clean: that line says what is missing. Then only the
sections that have something in them, in this order:

1. **Fixed**, the most damaging first, each in a sentence or two: its number and a short title in bold, `file:line`,
   what went wrong for whoever uses it and what you changed.
2. **Findings** still open, under a heading for each severity - critical, high, medium, low, these four words in the
   user's language - the most damaging first: bugs not checked or not fixed, what the plan check found extra or
   unchecked, and findings that are a decision. A critical, high or medium finding, and one that is a decision, is a
   short paragraph: its number and a short title in bold, as in `**3. Duplicate IDs after a deletion**`, then
   `file:line` and where the same logic repeats, what breaks on what input, how it was verified (step 3); a security
   finding is marked as such. A low finding is one line - number and title in bold, its place; the rest stays in
   `state.md`, given by number on request.
3. **Left as it is**: the rare ones you did not fix, and what needs no question (below) - a line each, with the
   reason.
4. **Quality notes** the simplification did not take, briefly.
5. **Not confirmed**: one line each, with its number, so the user can disagree.

**Form.** The outcome line is in bold. No table and no labels: a finding reads as a paragraph; who found it stays in
`state.md`. The line of the checks stands under a horizontal rule after an empty line; a clean review has
no rule. An empty line also sets off the tier line. No emoji and no other decoration.

Then, with no heading, a line or two: the checks that ran and what was not covered - tests not run, platforms not
checked, Codex unavailable, a reviewer that gave no result, the plan check or the security pass skipped and why. The
report ends with the tier line of step 1, without the `Groups:` line; questions asked in text come after it. A clean
review is three lines: the outcome, the checks and what was not covered, the tier line.

**Numbers.** A finding - a bug, a plan gap, a decision, a rare case, confirmed or not - gets a number: one sequence
for the whole review, kept through every round, a compaction and a resume. Give a number in `state.md` first and copy
it from there into the report. Write it in bold, so that Markdown does not show the lines as a list and renumber them.
A new finding takes the next number; a number is never reused or changed. Quality notes have no numbers. In a second
report, after the user's answer, the first line names the closed ones by their numbers - fixed, accepted as limits -
and only what is new or still open is given in full; a fix that did not remove its bug stays under its number.

Unless such a rule holds (step 4), never ask whether to fix a confirmed bug or to simplify. A finding you would leave
as it is, or a trifle outside this task such as an old typo, needs no question either: the report names it, and the
user will say if they want it. Behaviour the plan did not ask for is always a question. A report that leaves nothing
to decide ends without a question.

End with the open questions, each under a letter - a, b, c - so that one yes cannot answer two and a letter is not
taken for the number of a finding; they name the findings by their numbers: the security pass, when it is offered in
text (step 2), and each decision of step 4 as its own question, asked as the rest of this step says. When an answer
can be read two ways, ask again before acting. What the user wants changed, and what a later security pass finds, goes
through step 4, repeat rounds included, with no second simplification.

Ask a decision, the stop after the third repeat round included, in plain words, for someone who has not read the diff
and does not know the review's terms, in full connected sentences, as long as it takes to choose without asking back:
what keeps going wrong, on one real input; when it happens to this user - on their setup today, only after a change
they may never make, or that you could not tell, and what would tell; what you propose, what it costs them, and what
you did not check when the proposal rests on it. Then play out each other option on the same input, by what the user
gets and gives up: which behaviour goes away and what stops breaking if the approach is simplified; which inputs will
keep failing, listed, if it stays as it is. The options of the question are short reminders of this text.

When the user answers any question of this skill with a question or says they do not follow, answer it or explain
again in other words and with another example, in your reply text, say whether it changes your proposal and what a
"yes" takes, and end the turn with that answer as the last thing you write: ask nothing more until their next
message - a turn that a hook or a background task starts is no message of theirs. This outranks every other rule of
this skill that would ask something in that turn or put a question or a report at its end. Their next message is the
choice; one that asks again or says they still do not follow is answered the same way, and only one meant as an answer
whose choice you cannot tell brings the question again.

When the report and the question share a turn, the explanation stands after the report, apart from it, right above the
question. Where nothing breaks, say in place of the failure what the change does differently from before. The question
on the base of a final review stays short. An AskUserQuestion holds one question, right under its explanation in the
reply text - not in your reasoning, where the user does not see it. Its last option lets the user read first: the
label says, in their language, "Wait, I will study it", the description names what the text above explains; if there
is none, write it before you call the tool. When they pick it, say in one line that you wait and end the turn, and ask
nothing until their next message. These are the `grill` skill's rules for a question to the user - its parts "The
reader", "The explanation", "The question" and "When the user answers with a question"; when that skill is in your
context, they hold in full.

## Rules

- Until the findings are verified change nothing but files in `.tmp/`; after that, only what step 4 covers.
- Start every Claude subagent of this skill without the `model` parameter: it then runs on the session's model.
- The tools you run write into the project too: `uv run` leaves `uv.lock` and `.venv`, a test run leaves caches.
  Before the report compare `git status --short --untracked-files=all --ignored=matching` with the one from step 1 -
  the saved `status-before.txt` -, remove what the review's commands left outside `.tmp/` - not the fixes and
  their tests -, and name it in the report. Leave alone what was there before and the copies of project skills in
  `.agents/skills/`: a hook makes them.
- Before a public commit, push or release, check the proposed tree against the project's sharing choice. From the root
  run `git ls-files -- docs/plans/ docs/decisions.md docs/decisions-archive.md` on the intended index.
  Check outgoing commits too. If local records would be published or their status is unclear, stop and report
  the paths. Never change tracking or rewrite history on your own.
- Commit and push only on the user's command; a clean review is not that command.
- Do not lower the tier to save time.
