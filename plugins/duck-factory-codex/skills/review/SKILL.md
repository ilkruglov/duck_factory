---
name: review
description: Use after finishing a code change, before the report and before a commit - the one code review to run. Also use for commit requests on already reviewed work, including in a new session. Picks its own depth from measured size, blast radius and reversibility, runs the review (one sub-agent per group of files on a large change) and a check against the plan in sub-agents with a fresh context, verifies findings by impact, fixes the confirmed bugs without asking, and reports. It is for a change you made in this session, as a final review of everything since the work started before a pull request, a merge or a release, or when the user asks to review the change in this project or names this skill. Told to change nothing, it only reports. Not for changes to docs or comments only (a data or config file that the project's code reads counts as code), and not when you were started as the reviewer of someone else's diff (a `codex review` run, a brief of another agent) - then just review.
---

Read this whole file before you act - about 11500 tokens. Unless the whole file is already in your context, use `cat`, and if the output is cut, read the rest in parts; never stop at `head`, `rg` or a few lines: the checks, the fixes and the report are in the second half.

# Review

One review for a finished change. It finds problems, proves them, fixes the bugs it proved and asks the user only about
decisions. Write everything the user reads in the user's language, the tier names, marks and section titles below
included.

For a commit request on already reviewed work, verify the reviewed scope against the intended changes.
If it matches, use only the commit checks under Rules, even in a new session. Review any new changes first.

Run it once, when the change is finished: before the report and before a commit, not after every intermediate
edit. Start the state file in step 4 as soon as the tier is known, before the first findings. On resumption
read that file and continue the unfinished step.

A plain request to review the change in this project asks for the whole skill, fixes included, also when another
session made the change. Only words that forbid changes ("just check", "change nothing") or a change of somebody else,
such as a colleague's pull request, make it report-only: then apply the exception in step 5 throughout, including to
security offers and closing the state file.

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
  it, summed. From the repo root use find-references or `git grep --untracked --no-color -nw -F -e <name>` so new files
  count too. Inspect matches for actual uses. Exclude tests, imports alone, definitions, comments and unrelated
  names. A failed search is not evidence of zero callers. New code that nothing calls yet counts as 0.
- **One-way door**: the change does something that cannot simply be reverted - a data migration, deleting
  data or files, a release or publication, an external API or webhook contract, the format of files already on
  disk. It is about what applying this change does to what already exists, not about what a new feature lets users
  do later: adding a delete command is reversible code.
- **Critical paths**: the paths the project names under a `Critical paths` heading in its effective instructions.
  For both path lists use the first file present in each directory: `AGENTS.override.md`, `AGENTS.md`,
  then names from `project_doc_fallback_filenames` in configured order. The list is
  written for people - bullets, a table, a note after a path - so you read it: pass each path or glob to the script as
  `--critical '<path>'`, in the order of the list for repository-root rules. For nested lists use the
  directory flags below. In both cases git reads them as the lines of a `.gitignore`. The script prints
  those the change touches. A change that touches one of them is reviewed at the enhanced tier. No such list: nothing is critical, and you do not make one up from how important the code looks.
- **Security paths**: the paths the project names under a `Security paths` heading in those same instructions - sign-in,
  permissions, payments, anything that takes input from outside. For root rules pass each to the script as
  `--security '<path>'`. A change that touches one makes the review offer the security pass (step 2). It does not change
  the tier. No such list: no security paths, and you do not make one up from what the code handles.

For each changed path, check the applicable instruction files from the root down, including the old path
of a rename. Pass each list once, parents before children, preserving order and negations. For a nested
list, give the directory relative to the repository root and the original pattern separately. For example
in `api/AGENTS.override.md`, use `--critical-in api '/auth.py'` for `api/auth.py` and
`--security-in api '*.sql'` for SQL at any depth inside `api/`. Use root flags for explicitly repo-relative
rules. No writable temporary directory for Git? Check the rules manually and disclose that limitation.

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

| Tier | When | Review pass | Plan check |
|---|---|---|---|
| none | no code file changed | - | - |
| light | up to 50 code lines, 1 file, up to 5 call sites, no one-way door | general | no |
| normal | everything else | general | yes |
| enhanced | a one-way door, or a critical path, or over 10 files, or over 20 call sites, or the user asked | adversarial, instead of general | yes |
| final | a final review (step 1): the tier the table gives for the whole change, at least normal | general or adversarial, per group | yes |
| repeat | after the first fixes and qualifying later fixes (step 4) | the repeat brief (step 4) | no |

A one-way door outweighs every other sign. In doubt between two tiers, take the higher.

The tier comes from this table and from nothing else. A reason the table does not hold - the code "is the core
of the system", the change "feels risky" - does not move the tier. If you think the table is wrong for this
change, say so in one line after the tier line and let the user decide. "In doubt" is doubt about a measurement
(is this a one-way door?), not about importance.

Before starting, record the tier line in the full report (step 5). Give the numbers and the row that decided it.
Keep the measurement details there. In chat lead with the result, even when review is part of a larger task.
`Review: normal - 132 code lines, 3 files, 7 call sites, reversible. Decided by: over 50 code lines.`

For tier "none" say in one line why the review was skipped and stop. At this tier only the security pass may follow (step 2).

### Groups

At the normal and enhanced tiers, and in a final review, split the change into groups and give each group its own
reviewers. Every changed file goes to a group: the code files by subsystem - the same directory or module together
- and each test with the code it tests, or with the nearest group. How many groups, counted by code lines and code
files:

| Change | Groups |
|---|---|
| under 100 code lines, or 1-2 files | 1 |
| under 500 code lines | 2 |
| larger | one per three files, rounded up, from 2 to 4 |

With more than one group, add the `Groups:` line after the tier line in the full report.

## 2. Run the checks in sub-agents

The author of a change reviews it badly: it reads what it meant to write. Every check runs in a sub-agent that has
not seen this conversation.

Spawn each one with the sub-agent tool (`collaboration.spawn_agent`) and **`fork_turns="none"`**: by default a sub-agent
inherits the whole conversation, and then it is not a fresh reader. Set its level with `reasoning_effort`, which needs
that `fork_turns="none"`: `"high"` for the checks of the first round at the enhanced tier - in a final review, when the
table puts the whole change there - and `"medium"` for every other - on the benchmark `medium` found as many important
bugs as `high` and `xhigh` for two fifths of the tokens of `high` and a third of those of `xhigh`; without it a
sub-agent takes the level Codex's configuration gives sub-agents. Give it a brief that stands alone: the absolute path
of the repository and the brief below, word for word. Start the checks of one tier together and wait for all of them; if
the tool refuses one for a limit on running sub-agents, start it when another finishes.

Do not run `codex review` from inside the session: in the session's sandbox it fails to start.

**The brief** - for the general and adversarial passes, word for word with the brackets filled. With several groups,
run one pass per group, all started together; with one group, one pass whose files are all the changed files. In every
brief below, `<path>` is the absolute path of the repository and `<base>` is the base the script printed - the hash of
`HEAD`, or of the empty tree where there is no commit yet - or in a final review the base from step 1.

On every code tier, fill `<project context>` with whether this task creates a Codex project or changes
its guidance, the agreed and effective instructions paths (including any fallback) and any explicit
exclusions. Give only the relevant project facts, even on a light pass without a plan check. Include
the plan path when known.
For both the code and plan briefs, set `<review phase>` to ordinary or final from the request, regardless
of the base commit. In `<document deadlines>` list agreed files and when they are due, or say none specified.

> Review the changes in the repository at `<path>` since `<base>` (`git diff <base>` shows them, uncommitted files
> included; new files: `git ls-files -o --exclude-standard`). Your part is these files: `<files>`; read any other
> file you need. Do not change any files. Do the review yourself: do not start a review skill or other reviewers.
> Read the project's rules first - the instruction files Codex would load for your files (`AGENTS.md`,
> `AGENTS.override.md` and the like) not already in your context, and the files they point to that cover your files -
> and report a change that breaks them as a finding. Project context: <project context>.
> Review phase: <review phase>. Document deadlines: <document deadlines>.
> Check the effective project instructions for a new Codex project or a change affecting its guidance.
> Unless excluded, initial instructions and their update against the code are already due at review
> for a new project. An active `AGENTS.override.md` or configured fallback satisfies the `AGENTS.md`
> requirement. Report a missing required file. Check commands, scope,
> success criteria, rule links, agreed path lists and personal or sensitive content without repeating secrets.
> Other documents expressly due after review can wait until then. At final review check them too.
> Read each of your files in full, not only the changed lines. For
> every new or changed type, value, message or command that crosses a function or module boundary, find the code that
> consumes it - often outside the change - and check that it handles it rather than dropping it. Check the code
> against the contracts of the external APIs, operating-system calls and libraries it relies on, from their
> documentation or source. `<At the enhanced tier: This change is reviewed at the enhanced tier because <the reason
> from the tier line>: try to prove it is broken in these directions - <focus> - and reproduce each finding with a
> script or command, without editing project files. For each finding name the test that should have caught it.>` If
> you cannot do this as written - a file is missing, a command fails, a tool you need is not there - say so in the
> first line of your answer. Report each bug separately: what breaks and on what input, file:line, and how you
> verified it. Number the findings. Answer in <the user's language>.

The brief without the bracketed sentence is the general pass; with it, at the enhanced tier, the adversarial pass.

Take the focus from what this diff puts at risk: error handling and silent failures; stale or missing state;
ordering and precedence; concurrency; the migration and its rollback; places where the docs promise what the code
does not do; whether the tests would still pass if the change were wrong.

On measured diffs the adversarial pass found the same bugs as the general one and took two to two and a half
times longer; what it adds is a reproduction for every finding and the gaps in the tests. That is what a one-way
door needs, and why it is not run on everything.

**Security pass - only after the user says yes.** For report-only requests skip the offer. Include an
explicitly requested security pass even in report-only mode. Use a completed pass for this scope once.
Otherwise offer it in a final review and when the change touches a security
path (step 1), once per piece of work: not again in a repeat round, whatever the answer was. Run it without a
question when the user asked for it. Offer it at the end of the report (step 5) as a separate question. Say why (a final review,
or the security paths the change touches, by name) and that it is one more sub-agent. On yes, spawn one sub-agent
with `fork_turns="none"` and the brief below, then verify its findings (step 3), fix the confirmed ones (step 4) and include them in both outputs (step 5).

> Look for security vulnerabilities in the changes in the repository at `<path>` since `<base>` (`git diff <base>`
> shows them, uncommitted files included; new files: `git ls-files -o --exclude-standard`). Do not change any files.
> Do the review yourself: do not start a review skill, a security scan or other reviewers. Read the project's rules
> first - the instruction files Codex would load for the changed files (`AGENTS.md`, `AGENTS.override.md` and the
> like) not already in your context, and the files they point to that cover them - and its `SECURITY.md` files, if
> there are any, from the root down to the changed files, the nearest one winning: if they describe the threat model
> or what the project counts as a finding, follow them. First say who can reach the changed code and what input
> crosses a trust boundary, then check injection (SQL, command, path, template), authentication and authorization
> bypasses, data of one user or tenant reaching another, secrets in code or logs, unsafe deserialization or eval,
> cross-site scripting, server-side request forgery, and new or unpinned dependencies. If you cannot do this as
> written - a file is missing, a command fails, a tool you need is not there - say so in the first line of your
> answer. Report only what is reachable: for each finding the path from the input to the harm, file:line, how you
> verified it, and its level - critical, high, medium or low. Number the findings. Answer in <the user's language>.

**Plan check** (normal and enhanced). Use the plan the user identified for this task. Otherwise use its
plan from the current session, handoff, review state, or the active plan matched by `grill` on resume.
Check its goal and source against the latest request. Record the selected plan path in `state.md` and
reopen it after compaction or resume. Other active plans do not invalidate a clear match. If no plan
matches or the choice stays ambiguous, skip the check and explain why.

> Compare the uncommitted changes (in a final review: the changes since `<base>`) in the repository at `<path>` with
> the plan in `<plan path>`. Review phase: <review phase>. Document deadlines: <document deadlines>.
> Do not change any files. If you cannot do this as written - a file is missing, a command
> fails, a tool you need is not there - say so in the first line of your answer. Report only: (a) what the plan asks
> for that is missing or partial; (b) behaviour in the diff the plan did not ask for; (c) acceptance criteria that
> nothing in the diff or the tests checks. Outside a final review, a criterion the plan says is met after the review
> is neither missing nor unchecked: leave it out. For a new Codex project, do not defer the approved
> `AGENTS.md` check. Accept the effective override or configured fallback in its place.
> Quote the plan line and cite file:line. If the change matches the
> plan, say so in one line. Answer in <the user's language>.

### Claude as a second reviewer

Only when the instructions in your context (`AGENTS.md`) or the user ask for Claude in reviews; never offer it yourself.
At the normal and enhanced tiers, in the first round only, start it together with the sub-agents, from the repository
root:

```bash
DUCK_FACTORY_READ_ONLY=1 claude -p '/code-review <level> Review the changes since <base> (git diff <base>, uncommitted ones included) and the new files (git ls-files -o --exclude-standard), nothing older. Do not change any files.' --model opus --allowedTools "Bash,Read,Grep,Glob,Skill,Agent" --disallowedTools "Edit,Write,NotebookEdit" --permission-prompts none --no-session-persistence < /dev/null > .tmp/review/<run>/claude.txt 2>&1
```

`<level>` is `medium` at the normal tier and `high` at the enhanced one, in a final review by the tier the table gives
for the whole change. Code is read by Opus: ask for no other model. It is one long command, 5 to 15 minutes: wait for it
as for the sub-agents, count it in `Pending checks` while it runs and stop it only after 30.

Its findings go through step 3 like all others. Where it gives no answer - no `claude` command, no login, a limit, no
network in the sandbox, an error, stopped - the review is complete without it: take it out of `Pending checks`, do not
retry and name the reason among the limits in the report.

### When sub-agents are not available

No sub-agent tool in this session, or it fails: say so in one line, do the pass yourself by the same brief, and
put in the report that the review was not independent. Do not retry in a loop.

## 3. Verify the findings

Reviewers are wrong in the same confident tone they are right in. Before you fix or report anything, check
every finding that claims a bug:

- read the code at the cited lines and the code around it;
- where it is cheap, reproduce it: run the sub-agent's reproduction, or a short script of your own - in memory
  or in `.tmp/` of the project. Do not edit project files for this.

Mark each one: **confirmed** (how: the command and its result, or the lines that prove it), **not confirmed** (why),
or **not checked** (why not). Findings about style or simplification need no proof; keep them apart from bugs. For
each confirmed bug, check the places where the same logic repeats - a mirrored version, another call path - and name
those places with the finding, saying whether the bug is there too.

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
3. A **repeat** review of the fixes with the repeat brief below, for the first set of fixes and later as below:
   one sub-agent with `fork_turns="none"` and `reasoning_effort="medium"` for each group where something was fixed
   (step 1, "Groups"), with that group's places - all of them when they are in one group. A fixed place outside the
   change goes with the group of the code it belongs to, or the nearest one; with no groups (the light tier) all the
   places are one group, number 1. Drop findings an earlier round settled - left as a limit or put down as a
   decision - except one the fix was meant to remove: if it is still there, it is a bug again.

**When to stop.** A clean round never needs a closing vote, regardless of its number. After each
repeat, another independent pass follows repairs of a confirmed bug of ordinary use,
a failed fix, a security risk, broken core behavior or a risk to data, money or access.
Repeat only for those fixes and affected groups, even in a mixed round. Never restart the whole review.
Rare cases and test-only gaps do not trigger another round. Check their fixes with steps 1 and 2.
When no work remains, finish the closing steps once and report.

After the third repeat round, when it too confirmed a bug that starts a round, stop and ask before any more fixes: go
on, simplify the approach, or accept what is left; say how many real bugs each round brought. Do not fix in circles.

A failed fix or ineffective regression test is still open: fix it again. Check the original reproducer, the
regression test and the project suite directly after the fix.
Record any unresolved substantial defect until verified fixed or explicitly accepted. A failed sub-agent or a
missing required check is not a clean pass. Retry the missing check if possible or report the gap.

**The state of the review** is kept on disk, not in your memory of the conversation. Keep
`.tmp/review/<run>/state.md`, in the review's folder from step 1: a first line `Status: active`, then the header
below. Include the round's number, the base and the groups, the fixed places, the reviewers that did not finish. In
the narrative after the blank line keep the highest number assigned and a list of all finding numbers, short titles,
locations, statuses and user decisions, including closed findings. When continuing after compaction or resume,
reconcile this list with `report.md` and the latest replies before referring to a number. Write it when a round is
verified, when its bugs are fixed, and before the report. Record each pending question before asking and update the
file after each reply. After compaction or resume, match the latest user messages to these questions before continuing
or asking again. If you cannot update `state.md`, say so and repeat the affected numbers, decisions and pending
questions in chat without asking twice. Preserve them in `report.md` if writable. On recovery, check the original
replies and never infer approval from stale state. If a choice is unclear, pause the work that needs it. Change the
line to `Status: done` when no step of the review is left, and not before: the closing steps 4 and 5 below are part of
it, and so are the user's answers. After a compaction, and whenever you are not sure which round this is, read it
first: the plugin's hook names the state files still active.

Use this exact English header once at the top, updated in place. Leave a blank line before the narrative.
Use a positive round number and non-negative integer counts. The example shows one check in progress.

```text
Status: active
Review state: 1
Round: 1
Pending decisions: 0
Open fixes: 0
Pending checks: 1
Simplification: pending
```

Count unanswered required questions, unresolved fixes and unfinished required checks (including reviewers).
For report only, record no pending decisions or fixes for the findings. Set `Simplification: skipped`.
Keep incomplete required checks pending. Otherwise write `Status: done` before returning the report.
A later request to fix them means reopen the review as active only for the authorized findings and
resume step 4. Keep the previous scope and check results unless the change invalidated them.

Record declined work and accepted risks
in the narrative and remove them from the counts. Keep `Status: active` while any count is positive
or simplification is pending. Use `skipped` when declined
or unnecessary and `done` once completed. Reconcile the header with evidence and the latest user response
on resume and before closing. If a file says done with outstanding work, correct it before continuing.
If skill recovery is enabled, follow its instructions.
Only run `done` for skill recovery once the review ends. Never mark a skill finished while awaiting an answer.

In a repeat round the reviewers mark each new bug. A finding goes to the list of rare ones only when every
reviewer who reported it marked it rare, it is a new bug - not a fix that did not remove its bug, not a test
that does not fail without its fix - and it would not lose data, money or access.
Never put a security risk or broken core behavior on the rare list, even if all reviewers marked it rare.
Of that list verify (step 3) only what a few lines would remove, and fix it once confirmed; the others are limits,
given in the report as not checked, a line each - what has to coincide and what happens then. Do not reopen settled
choices. Every other finding is verified and fixed like those of the first round.

When a round leaves nothing left to fix, or the user accepts what is left as limits, the work ends with these two
steps, once for the whole work. A decision that waits for the user does not hold them up: leave its places as they are.

4. Simplify the change when there is a concrete opportunity. Otherwise record `skipped` and finish. A sub-agent lists
   simplifications, and you go through the diff yourself meanwhile. The directions, for both: reuse - code that
   re-implements a helper the codebase already has; simplification - duplication, state that can be derived,
   abstractions with one user, dead code and leftovers of the fixes; efficiency - repeated reads and computation;
   altitude - a special case where the general rule should change; in the text of skills, prompts and docs, rules
   repeated or contradicting each other within the text, between mirrored versions and with the README, rules longer
   than an agent needs, and instructions that make an agent do needless calls and reads. Spawn one sub-agent with
   `fork_turns="none"` and `reasoning_effort="medium"` and this brief: "Find simplifications in the change in the
   repository at `<path>` since `<base>` (`git diff <base>`, uncommitted files included; new files:
   `git ls-files -o --exclude-standard`). Do not change any files. Do it yourself: do not start a skill or other
   agents. Read the project's rules first - the instruction files for the changed files (`AGENTS.md`,
   `AGENTS.override.md` and the like) not already in your context - and keep to them. Look for:
   `<the directions above>`. If you cannot do this as written - a file is missing, a command fails, a tool you need is
   not there - say so in the first line of your answer. Report only changes that keep behaviour and stay inside the
   change, each separately: file:line, what to change, why the behaviour stays the same. Number them. Answer in <the
   user's language>." Wait for the sub-agent's list before you edit: your edits would move its line numbers. From the
   sub-agent's list and your own drop taste - a rewrite with no real gain, such as savings on a path that rarely runs
   - and anything that changes behaviour or touches code this task did not change; check each remaining item against
   the code and apply it. Without sub-agents, the step is yours alone. Keep the list of the places this step changed,
   each with its text before and after, taken from your edits.

5. The project's tests and check of simplifications are conditional. Only if step 4 changed files,
   run the tests and start one sub-agent with `fork_turns="none"` and `reasoning_effort="medium"` and the repeat brief
   for the places the simplification changed, with their text before and after and the bracketed check.

The repeat brief:

> Check the fixes just made in the repository at `<path>`. The fixed places: `<file:line - what was fixed, one per
> line>`. Do not change any files. Do the review yourself: do not start a review skill or other reviewers. Read the
> project's rules first - the instruction files Codex would load for the fixed files (`AGENTS.md`,
> `AGENTS.override.md` and the like) not already in your context, and the files they point to that cover them - and
> report a fix that breaks them. For each fixed place read the fix, the code that calls it, the code it calls and its
> tests: check that the fix removes the bug, that nothing that uses it breaks, and that its test would fail without
> it. `<After a simplification: check instead that the behaviour stayed the same and nothing that uses it breaks.>` Do
> not review the rest of the change again. If you cannot do this as written - a file is missing, a command fails, a
> tool you need is not there - say so in the first line of your answer. Report each bug separately: what breaks and on
> what input, file:line, and how you verified it. Mark each new bug: it happens in ordinary use, or only in a rare
> coincidence - then say what has to coincide. Number the findings. Answer in <the user's language>.

## 5. Report

It comes when nothing is left that you fix yourself, or when the work cannot go on without an answer.

**In chat.** Start with the outcome: how many bugs were fixed and how many findings are open. Use no emoji,
decoration or empty sections. Never call an incomplete review clean. Lead with the missing check or failure and its
effect on the verdict.
Distinguish a skipped review, accepted risks and unresolved questions from a pass.

- Merge duplicates across reviewers. Give each distinct finding a number for this review, in order of impact.
  Keep it across rounds, compaction and resume. Give new findings the next number and never renumber or reuse
  a number, even when severity, order, location or status changes.
- First what was fixed, each in a sentence or two: its number and short title, `file:line`, what went wrong for
  whoever uses it and what you changed.
- For each open finding show **number, short title and severity** (critical, high, medium or low - these four words,
  in the user's language). In one sentence give the trigger and consequence. Add the verification mark, brief
  evidence or reason, and a clickable `file:line` for each affected place. Label security issues. Keep unchecked or disputed claims distinct
  from confirmed bugs. Include plan gaps and quality notes only when present.
- In a second report, after the user's answer, summarize which numbers were fixed or accepted. Detail only new and
  unresolved findings, including failed fixes under their original numbers. Do not repeat closed descriptions.
- End with checks, material limits, tier, actual reviewer count and a link to the full report. Include model
  and effort when known. A clean review takes two lines including this summary. Never claim an unrun check
  passed. Ask for decisions separately through the question tool after showing the results (fallback below).

Examples in English. Translate naturally in other languages. In English keep the footer on its own line
starting with `Review · <tier> ·`. Replace the sample paths and counts with actual ones.

```markdown
**Review complete. No findings.**\
Review · normal · 2 reviewers · Plan checked. Tests 12/12. [Full report](.tmp/review/example/report.md)
```

```markdown
**Review complete. 1 bug fixed, 1 decision for you.**

**1. Duplicate IDs after deletion** [store.py:23](notes/store.py#L23)\
A note added after the first one was removed took the ID of an existing note. The next ID is now one above the highest.

**2. Notes with an empty title · Medium** [store.py:41](notes/store.py#L41)\
An empty title is saved and shows as a blank line. The plan does not say whether to refuse it.

Review · normal · 2 reviewers · Plan checked. Tests 13/13. [Full report](.tmp/review/example/report.md)
```

**Full report.** In `.tmp/review/<run>/report.md` keep the tier line and any groups from step 1.
Before the next round and before reporting in chat, append each round with its number, including clean and
report-only rounds. Preserve earlier rounds. Use the same finding numbers as in chat. Include only populated sections:

1. **Bugs**: confirmed and unchecked ones, the most damaging first; a security finding is marked as such, with its
   level. Each: what breaks and on what input, `file:line` and the places where the same logic repeats, the mark from
   step 3.
2. **Plan check**: missing, extra, unchecked criteria - or that it was skipped and why.
3. **Quality notes** the simplification did not take, briefly.
4. **Not confirmed**: one line each, so the user can disagree.

Record commands, results, evidence, fixes and remaining risks. State what was not covered, including tests and platforms.
Give the actual model and reasoning effort for each pass when visible.
Label requested settings separately when execution details are unknown. Mention
shared blind spots if all passes used one model. Respect the user's model restrictions in every pass.
Keep secrets out of both outputs. If you cannot write the report, say so, give the full report in chat
and omit the file link. A user request for the full report also takes precedence over brevity.

**Report only.** Report the findings, risks and unresolved choices as observations and ask no questions.
Skip offers, repairs and simplification. Leave reviewed files untouched. Include requested checks and
disclose gaps. Update the state and finish as soon as the required checks are complete (step 4).
This overrides step 4 and the normal questions below. If necessary input is missing, describe the blocker and keep
the check open.

End with the open questions only when a decision is needed. Keep questions numbered separately from findings so one
yes cannot answer two. Unless such a rule holds (step 4), never ask whether to fix a confirmed bug or to simplify. A
finding you would leave as it is, or a trifle outside this task such as an old typo, needs no question either: the
report names it in a line with the reason, and the user will say if they want it. Behaviour the plan did not ask for
is always a question. Ask about the security pass, when it is offered (step 2), and each decision of step 4 as its own
question, asked as the end of this step says. When the user picks some, act on only the selected finding numbers.
Clarify ambiguous references before acting. What the user wants changed, and what a later security pass finds, goes
through step 4, repeat rounds included, with no second simplification. Do not reopen settled choices.

For any required decision, including the base, use the session's question tool when available. Give the
user the relevant findings before asking. Save the pending decision first (step 4).
After a successful asynchronous send, if the session supports mid-turn replies, wait in this turn.
Do only authorized independent work. When idle, use an interruptible wait such as `clock.sleep`.
A receipt or timeout is not an answer. Check for new input on wake and wait again if still pending.
Respect stops and changes of scope. Apply the user's reply and continue in the same turn; only a reply to the
pending question that asks about it or says they do not follow ends it, as the end of this step says. Keep unanswered
items pending and do not resend a question still awaiting a reply.
If waiting is unavailable or delivery fails, stop dependent work. When a question must go in text, keep the full
report in the final message and append only unresolved questions. If a decision blocks the review itself, ask for it without inventing a report.
Never infer approval from silence.

For trade-offs, ask a decision question only when the user must choose between materially different outcomes. If no
issue and no question remains after the closing check, mark the review done immediately. A new minor observation
belongs in the report. Do not start another simplification or request another round by default.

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
question. Where nothing breaks, say in place of the failure what the change does differently from before. The
questions on the base of a final review and on the security pass stay short. These are the `grill` skill's rules for a
question to the user - its parts "The reader", "The explanation", "The question" and "When the user answers with a
question"; when that skill is in your context, they hold in full.

## Rules

- Until the findings are verified change nothing but files in `.tmp/`; after that, only what step 4 covers.
- The tools you run write into the project too: `uv run` leaves `uv.lock` and `.venv`, a test run leaves caches.
  Before the report compare `git status --short --untracked-files=all --ignored=matching` with the one from step 1 -
  the saved `status-before.txt` -, remove what the review's commands left outside `.tmp/` - not the fixes and
  their tests -, but not the copies of project skills in `.agents/skills/` that a hook makes, and name it in the
  report. Leave alone everything that was there before.
- Before a public commit, push or release, check the proposed tree against the project's sharing choice. From the root
  run `git ls-files -- docs/plans/ docs/decisions.md docs/decisions-archive.md` on the intended index.
  Check outgoing commits too. If local records would be published or their status is unclear, stop and report
  the paths. Never change tracking or rewrite history on your own.
- Commit and push only on the user's command. Before an authorized commit, stage only its intended
  changes and preserve unrelated staged and unstaged changes. Use a separate index if needed.
  Inspect the staged diff, run `git diff --cached --check` and pin the exact staged tree with
  `git write-tree`. Run the project checks on that tree with a matching index, including new files.
  With partial staging or concurrent work, use an isolated checkout of that tree so uncommitted
  edits cannot mask a failure. Recheck the tree and base before committing. If either changed,
  reconcile and retest the new snapshot. Verify the resulting commit's tree against the tested tree.
  Treat a hash as provisional while an amend is pending. Share the verified final hash.
- Do not lower the tier to save time, and do not raise it for a reason the table does not hold.
