# Changelog

What changed for the user in each version of duck-factory. Both plugins - Claude Code (`plugins/duck-factory`) and
Codex (`plugins/duck-factory-codex`) - carry the same version since 0.2.0, except 0.2.1, which changed the Claude
Code plugin only. The commit messages hold the measurements and the reasons in full. Russian:
[CHANGELOG.ru.md](CHANGELOG.ru.md).

## 0.6.23 - 2026-12-29

- `docs_check.py` names a rule without `paths:` and its size: Claude Code loads such a rule in every session, also in one
  that never opens the code the rule speaks about. It is a warning and never makes `--strict` fail, since a rule can be
  meant for every task. The `docs` skill says so too.
- `docs_check.py` no longer passes a project it has not seen: a folder that does not exist gives an error and the exit
  code 2, a project without documents "Nothing to check", and a clean one the number of files checked. Until now all
  three gave "No findings." With `--staged` it says that it found nothing in what the commit changes.
- The forms of `paths:` that Claude Code reads are now read alike: a list in brackets over several lines or below the
  key, as Prettier writes a long one, a key in quotes, a comment inside the list. The reminders of the hooks about a rule
  use the same reading, and so does the Codex plugin when it loads a rule for a file.
- A copy of `docs_check.py` in a project does not update with the plugin: copy it again.

## 0.6.22 - 2026-12-28

- In Codex the sub-agent that checks a large plan in `grill` runs at `xhigh`, whatever the level of your session. Until
  now it took the level of the session or of your settings for sub-agents, so the depth of the check depended on them.
- The Claude Code plugin does not change; its version keeps in step.

## 0.6.21 - 2026-12-27

- `grill` looks for your earlier decisions in the memory of the project too, where Claude Code or Codex keeps one: it
  opens the notes that the index names for the task and takes only what they record as your decision. Until now it
  searched the plans, the rules, the decision log and the handoff files, and a decision kept only in memory could stay
  out of the plan.

## 0.6.20 - 2026-12-24

- The Codex plugin can ask Claude for a second look, if you want it to. It is off by default; one line in
  `~/.codex/AGENTS.md` or in the `AGENTS.md` of a project turns it on: "Ask Claude in reviews of code and plans as the
  skills `review` and `grill` describe."
- `review` then also runs Claude Code's `/code-review` on Opus in the first round, `medium` at the normal tier and `high`
  at the enhanced one, checks its findings like all others and gives one report. `grill` gives a large plan to Claude
  Fable, to Opus when Fable gives no answer, and to a sub-agent of Codex when neither does.
- On the bench Codex with Claude found about half as many important bugs again as Codex alone.
- It needs Claude Code on PATH, logged in, and a Codex sandbox with network access, and spends the limits of your Claude
  plan, or money with an API key or usage credits. Where Claude gives no answer, Codex goes on without it and says why.
- The Claude Code plugin does not change; its version keeps in step.

## 0.6.19 - 2026-12-23

- `docs_check.py` names a path in the `paths:` of a rule that no file of the project matches. Claude Code loads such a
  rule when a file of its paths is read, so once the code has moved the rule goes silent and nothing says so. In four
  projects the check found 48 such paths, and four rules with no live path left. In the commit check it is a warning.
- Nothing is reported without git, for files git ignores (they may be missing on this machine only), and for a path that
  could lie in a submodule, in a repository inside the project or behind a link to a folder.
- The reminder about an untouched rule and the loading of rules in Codex read `paths:` as Claude Code does in more cases:
  a folder covers all that is in it, with a slash at its end or without (`src/ui`), and so does `name*` for the folders
  it matches; `\[id\]` is an escaped bracket; a comma inside quotes and nested braces are read. A rule may now be named
  for files it was not named for before.
- If your project has a copy of `docs_check.py`, take the new one.

## 0.6.18 - 2026-12-23

- The Claude Code plugin needs the Codex CLI 0.180 or later for its Codex reviewers. `review` sets their level with
  `--effort`, the flag `codex exec` got in 0.180; the old way, `-c model_reasoning_effort=...`, still works there but is
  deprecated and warns on every run. Update Codex before the plugin: there is no fallback.
- With an older Codex `review` says so in one line and gives its work to Claude, as it does without Codex, instead of
  starting each task a second time.
- The Codex plugin does not change; its version keeps in step.

## 0.6.17 - 2026-12-23

- `docs` keeps project documents short. A rule is loaded whole on every touch of its code, and the skill made it grow:
  one file per area, an update with every change, and a size limit only in the audit. In one project a rule had reached
  710 lines, a part of them about code that was gone, and 13 rules of 24 were over the limit.
- A document holds what is true now and matters: what must not be done and why, traps, agreements between parts, limits
  accepted on purpose. Dates, review rounds, measurements, what it was before and features that are gone leave it. An
  edit rewrites the statement it is about and cleans the part it touches instead of adding a paragraph.
- What is still over 200 lines or 16 KB is split by the code it speaks about, `.claude/rules/<area>/<topic>.md`, each
  with `paths:` for its own files. A rule whose statements are all about the same files stays whole, up to 40,000
  characters.
- `audit` shows for a long document what goes, what moves where and what it doubts, before it edits anything.
- `docs_check.py` counts lines too (over 200) and checks `CLAUDE.md`. In the commit check the length and the headings of a
  document are now a warning: they used to stop a commit that changed one line of a rule that had been long before it. If
  your project has a copy of the script, take the new one.
- The reminder about an untouched rule names a rule over the limit with its size and asks to take the history out of the
  part first, in Codex too.

## 0.6.16 - 2026-12-22

- `review` fixes confirmed bugs without asking, in every round, and reports once, at the end: what was broken and what
  was changed, then what is yours to decide. It used to stop after each round and ask whether to fix. In four days of
  real work there were 26 such stops: 12 needed nothing but a yes, the answer was never to leave a confirmed bug, and
  four of them waited from two and a half to twenty hours.
- It still asks when a fix would change what the product does beyond the task and the plan, take back behaviour the
  plan did not ask for, reach code outside the task, delete data or do what cannot be undone, and after a third repeat
  round that confirmed a bug which calls for one more - now in Codex too. The questions come together, after the
  report; what the agent would leave as it is, and a trifle outside the task, is a line there and no question. The
  security pass still needs your yes, and a commit your word.
- What the plan asks for and the change lacks is fixed like a bug, and so is what the security pass finds. A rare case
  that a repeat round brings is fixed when a few lines remove it; the others stand in the report as limits. The
  simplification at the end needs no yes.
- Asked just to check, or given somebody else's change, `review` changes nothing. To be asked before every fix, as
  before, put it into your `CLAUDE.md` or `AGENTS.md`: "Ask me before you fix what a review found."
- `grill` sends the findings of a review the same way.

## 0.6.15 - 2026-12-22

- Codex gets the project skills of Claude Code. It does not read `.claude/skills/`, so in a trusted project the Codex
  plugin copies the skills to `.agents/skills/`, and both plugins update the copies when a turn ends and when a
  session starts. The README says which skills are not copied. `.claude/skills/` is the main folder, and the script
  never writes there. A copy somebody edited is left alone, and the agent is told once to carry the edit over; a skill
  for Codex alone, or its own version of a shared one, stays as it is.
- `README.md` has two lines for your Codex instructions: compare a task with the skills list first, and where a new
  project skill goes. On five everyday requests that name no skill Codex opened a fitting one in 8 runs of 20 before,
  in 9 of 25 with the skills in its list, and in 15 of 15 with the line as well.
- `docs` says where a project skill lives, and its audit reports a skill Codex lacks and two versions that differ.
- The Codex tasks of `review` and `grill` in Claude Code tell the hooks of the Codex plugin to write nothing to the project skills.
- `grill`: every question comes under an explanation in full sentences, usually 120 to 300 words, and each option is
  played out there on the same case; the limit of five or six sentences is gone. `review` asks about a decision the
  same way; its questions on the base and on whether to fix stay short. In Claude Code a dialog holds one question,
  two or three choices and a last option, "Wait, I will study it": it closes the dialog, and the agent waits for your
  message. The description of that option names what there is to read, so the agent has to write it first: in test
  interviews 14 dialogs of 15 had under 40 words above them before, and 0 of 16 after. In real sessions since 5
  December 85 dialogs of 313 came with no text at all.

## 0.6.14 - 2026-12-22

- `grill` and `review`: when you answer a question with a question of your own or say you do not follow, the agent
  answers in text, says whether its recommendation changes and what a "yes" takes, and ends the turn with that answer.
  Until your next message it asks nothing, and a turn that a hook or a background task starts does not count as your
  message; this rule outranks the ones that put a question, a plan or a report at the end of a turn. It no longer asks
  the same question again in that turn; another question or "I still do not follow" is answered the same way. In Codex,
  of the replies that come during a turn, only such a reply to the pending question ends it. In real sessions since 6
  December, after a question typed into the dialog the next dialog came with no text in 8 cases of 22.
- `grill` and `review`: a question asked during the work no longer hides inside a report of the work: the report comes
  first, the explanation apart from it, right above the question.

## 0.6.13 - 2026-12-19

- In Codex, `grill` keeps the next step, decisions and open questions near the top of a long plan.
  After compaction the hook uses spare space for the complete `## Continuation` section and a short
  outline with line numbers. If several sections conflict, the agent is asked to check the original.
- The Claude Code plugin changed only its version number.

## 0.6.12 - 2026-12-18

- `review` and `grill` call Codex through `codex exec` with duck-factory's `scripts/codex_task.py`, no longer through
  the Codex plugin of Claude Code: the plugin is not needed, and neither is `timeout` or `gtimeout`. The script runs
  each task read-only, stops it at its limit with all it started (exit code 124; 127 when there is no `codex`), and
  moves its session to Codex's archive as soon as it ends, so reviews and plan checks no longer pile up in Codex's
  list - the plugin had left 683 sessions there by 18 December. `codex unarchive <id>` brings one back.
- The adversarial review of the normal and enhanced tiers is now the review's own brief with one more sentence: prove
  the change broken in the directions of the focus and reproduce each finding. It runs at the tier's level and, in a
  final review, over the whole change since the base, uncommitted files included. On the bench of 18 December it
  found 9 and 7 important bugs a run against 9 and 6 of the plugin's adversarial review, 10 distinct against 9, two
  of them found by no run of the brief alone.
- The bench gained the two adversarial variants and scores the JSON report of the plugin's output schema; the grill
  bench counts a plan check run through the script, however it is started.
- The Codex plugin did not change apart from its version.

## 0.6.11 - 2026-12-17

- In Claude Code the hook that asks about a rule left untouched after its code changed now sees code changed by a
  shell command, not only by `Edit` and `Write`: in the git repository the command starts in it compares `git status`
  before and after it, a command that fails included, and counts what the command leaves changed in the working tree.
  In the session logs of 5-16 December between 83% and 95% of the edits in a project went through the shell, by a
  rough count of the commands.
- A rule changed through the shell counts as touched, also where git ignores the rules, as Osinara does: 4 of the 22
  reminders in those logs asked about such a rule. A plan closed with `sed` brings the reminder about its decisions.
  Changes made between the session's commands - the work of another session in the same tree - do not count, nor does
  what a commit, a pull, a merge, a checkout or a rebase leaves clean; an edit the same command commits is not seen.
- At the end of a turn the hook asks about the rules of every repository where the session changed a file, not only
  of the one it is in: a session started in the home folder goes from project to project.
- A file git ignores no longer brings the reminder, and the rules of the home folder - the user's own, for every
  project - are no longer taken for a project's: 5 of the 22 reminders came from these.
- The report of `review` in Claude Code has no table and does not say who found a finding - that stays in the
  review's `state.md`. The findings go under a heading for each severity: a critical, high or medium one as a short
  paragraph with its place and how it was verified, a low one in a line. A first round with 19 findings had taken
  9,199 characters, each finding twice: in the table and in full.
- Codex loads the project's rules from `.claude/rules/` while it works - the general ones at the start, a scoped one
  when it patches a file the rule covers or reads it with a simple command - brings back the general ones and up to
  32 recent scoped ones after a compaction, and at the end of a turn checks the rules and documents of its own
  patches and of the shell writes it can see in a command - a redirect, `sed -i`, a `mv` of one file, a standalone
  `git commit`; a change of another session in the same tree is not taken for its own, and a script's writes go
  unnoticed.

## 0.6.10 - 2026-12-17

- The report of `review` in Claude Code starts with the outcome: how many findings are open, or that the review is
  clean. The line with the tier and its measurements is still said before the checks start, and now ends the report.
  Of 44 reports in the session logs 41 began with the tier line.
- Only the sections that have something in them are printed: a clean review is the outcome, the checks and what was
  not covered, and the tier line. A report with no numbered bug used to take about 2,900 characters.
- A finding has a number, a short title and a severity - critical, high, medium or low - and keeps the number through
  every round, a compaction and a resume: "fix 1 and 3, leave 2" works in any round. A new finding takes the next
  number. In a repeat round the first line names the closed ones by their numbers, and only what is new or still open
  is given in full. What the review did not confirm stays in the report, with its numbers. The numbers and titles are
  kept in the review's `state.md`. Questions asked in text come after the tier line, each under a letter, so that a
  letter is not taken for the number of a finding.
- The report has a plain form: the outcome in bold, bold labels inside a finding, a rule before the line of the
  checks, and with three findings or more a table of them right after the outcome. No emoji.
- In both plugins the four severity words are written in the user's language.
- `grill` in Codex sums up the plan in chat before it asks for approval - the scope, the checks, the material
  risks - and links only to a plan that is saved and current.

## 0.6.9 - 2026-12-16

- The list of skills after a compaction and the request to keep five things in the summary - exact commands, long
  materials, what was done and not checked, what waits on the user, the user's standing corrections - moved to a plugin
  of their own, `skill-restore` from [claude-skill-restore](https://github.com/ilkruglov/claude-skill-restore): it
  works without duck-factory and has its own releases. Install it next to duck-factory: without it, after a compaction
  the `review` and `grill` skills go on from a text Claude Code cut at about 19,900 characters, and `review` loses its
  last steps. The README names it for Claude Code and
  [codex-skill-restore](https://github.com/ilkruglov/codex-skill-restore) for Codex.
- The hook of duck-factory keeps what belongs to its skills: before a compaction it asks the summary to keep the paths
  of the active plans, handoff files and reviews in progress, and prints nothing when there are none; after it, it
  brings the plan back and names the handoff file and the review, as before. Hooks of several plugins on one event add
  up (checked on Claude Code 2.1.348), so with `skill-restore` installed the summary gets both requests. In Codex
  nothing changes: it ignores what a `PreCompact` hook prints.
- `review` in Codex leads with the result. A clean review takes two lines; each finding has a number, a title, its
  severity, the consequence, how it was verified and a link to the code, and the numbers stay the same across rounds
  and after a compaction. The full report of all rounds is kept in `.tmp/review/<run>/report.md`.
- `grill` in Codex asks with whichever question tool the current session and mode permit, in a fixed order of
  preference, and writes the exclusions you named into the plan's `Scope` section, where a later review can check them.

## 0.6.8 - 2026-12-16

- `review` in Claude Code runs a repeat round only while the rounds find bugs. The fixes of the first round are always
  reviewed again; after a repeat round the next one runs only when that round confirmed a bug of ordinary use, a fix
  that did not remove its bug, or one that would lose data, money or access, is a security risk or breaks what the
  change is for - such a finding no longer goes to the list of rare ones. The fixes of rare cases and of tests are
  checked by the tests alone, and a round that leaves nothing to fix or to decide ends the review without a question,
  whatever its number: the question after the third repeat round is asked only when that round too confirmed a bug, and
  the rule of two rounds with edge cases is gone. In the review of 0.6.7 four repeat rounds found no bug of ordinary
  use, and the question after the third had nothing to decide. The list of rare cases is still shown for you to pick
  from.
- A reviewer that gave no result - it died, or ran out of its time - is started once more, unless Codex itself is
  unavailable (a limit, no login, a failed turn); if it gives nothing again, the gap is named in the report and the
  review goes on. When the simplification changed nothing, its check is skipped.
- `grill` in Claude Code no longer asks which tasks to do after you approved one list wholesale: it sums up what it
  took, the size of each task and the one it would postpone, and goes on to the questions about how. It still asks about
  whatever you have not plainly agreed to: when it is unclear which list you meant, or when the tasks are the agent's
  own and you have not approved them.
- The review's `state.md` starts with a header - the round, the counts of decisions, fixes and checks still open, the
  state of the simplification - and names the plan the change is checked against. A new hook script, `review_state.py`,
  names on a resume a review in progress, and on a resume and after a compaction a review marked done with work left.
- In Claude Code call sites are searched in files git does not track yet (`git grep --untracked`), and the `Critical
  paths` and `Security paths` lists are read from the instruction files Claude Code loads - a `CLAUDE.md` with whatever
  it takes in with `@`, or an `AGENTS.md` where no `CLAUDE.md` and no `CLAUDE.local.md` lies in its folder or above it -
  a list in a `CLAUDE.md` or an `AGENTS.md` below the root holding for that file's folder, and one in a file taken in
  with `@` belonging to the file that takes it in (`--critical-in`, `--security-in` of `review_measure.py`).
  `review_measure.py`, `instructions_sync.py` and `review_state.py` of the two plugins are byte copies again.
- The `docs` skill of Claude Code got a part on the project's `CLAUDE.md`, after the part on `AGENTS.md` the Codex
  plugin has. In a new project, once you approve the plan, the agent writes a short `CLAUDE.md` before the first test or
  line of code - only what the plan has settled - works by it, and sets it right by the tree and the commands before the
  review; the other documents are still written after the review. In a project with code, asked to set up `CLAUDE.md` or
  bring it up to date, it shows a draft or a diff of only what has to change and writes nothing before your yes; a
  request about `CLAUDE.md` alone starts no other document. The part says what the file holds and how it is checked:
  commands checked against the project's files and CI, `Critical paths` and `Security paths` only for lists you
  confirmed, no secrets, personal preferences or local paths.
- `review` in Codex got the same rule of rounds, and more: after the first fixes another round runs only for the fixes
  of a confirmed bug of ordinary use, a failed fix, a security risk, broken core behaviour or a risk to data, money or
  access, and only for those fixes and their groups; a clean round closes the review without a vote. The list of rare
  cases is one numbered question - which to verify and fix: all, some or none. A request for a report only gets the
  report with no question, offer, fix or simplification, and the simplification and its check run only when there is
  something to simplify. Pending questions are written to `state.md` before they are asked and matched with your latest
  messages after a compaction or a resume.
- In Codex, outside Plan mode, `grill` and `review` wait for your answer in the same turn where the session takes
  replies mid-turn: a receipt or a timeout is not an answer, a question still waiting is not sent again, and where
  waiting is not possible the full report stays in the final message with only the unresolved questions under it.
  `grill` no longer opens with a note about Plan mode, keeps the whole scope of a proposal you accepted, sums up a list
  approved wholesale without a question, and never asks twice for the same approval.
- The `docs` skill of Codex got a part on the project's instructions. The file is the first present of
  `AGENTS.override.md`, `AGENTS.md` and the names in `project_doc_fallback_filenames`, and a standard file is never
  created over an active fallback. In a new code project a short `AGENTS.md` is written after the plan is approved and
  before the first test, from what the plan settled, and set right by the code before the review; in a project with code
  the agent shows a draft or a diff and writes nothing before your approval. In a new project the review checks these
  instructions too, and the lists of critical and security paths are read from the same files, nested ones with
  `--critical-in` and `--security-in`.
- Before a commit you ordered, Codex stages only the intended changes, pins the staged tree with `git write-tree`, runs
  the project's checks on that tree - in a separate checkout when other work lies in the working tree - and checks the
  commit's tree against the tested one. The reminder of `review_state.py` names at most three reviews of each kind, the
  newest first, shows the age of old records without closing them and skips a review folder reached through a symlink.
- The new rules were checked on Opus with short scenarios on a prepared review state, three fresh sessions on the old
  and on the new text each. A clean third repeat round: 1 of 3 stopped and asked before, none after. A fixed rare case:
  3 of 3 started a new round before, none after. A fixed bug of ordinary use starts a new round, and a fix that did not
  remove its bug keeps the review open, 3 of 3 before and after. A reviewer with no result was started again by 0 of 3
  before and 3 of 3 after. `grill` after "do everything" about one list asked about scope 3 of 3 times before and gave
  the summary 3 of 3 times after; with two lists, and with tasks of its own, it asked 3 of 3 times before and after.

## 0.6.7 - 2026-12-15

- After a compaction the hook lists the skills loaded last. Claude Code brings back the text of a skill from the folder
  it was loaded from and cut at about 19,900 characters, or not at all: `review` (34,068) lost its last steps and its
  rules, a long session followed `review` of 0.6.3 after 0.6.5 was installed, and of 219 compactions in 34 session logs
  which skills came back could not be told from the log. The hook lists up to five skills loaded last that still have a
  file, each with the path of its current file - the installed version for this project - its size and the day it was
  loaded, and asks to read in full the one the work goes on with, without running the skill again.

## 0.6.6 - 2026-12-14

- `review` sets the level of reasoning of each Codex reviewer instead of leaving it to `~/.codex/config.toml`:
  `high` at the enhanced tier, `medium` everywhere else and in the repeat rounds and the simplification, in both
  versions. Measured on `gpt-6.3-astra` on two real changes: `medium` found as many important bugs as `high` and
  `xhigh` (10, 13 and 8 of 24 per run, against 10, 9, 10 and 10) for two fifths and a third of their tokens
  ([BENCH.md](BENCH.md#reviewers)). The helper's adversarial review of the Claude Code version takes no level and runs
  at the configured one; in the Codex version the adversarial pass gets its level like the other sub-agents.

## 0.6.5 - 2026-12-10

- `review`, the normal tier: the built-in review runs at `medium` whatever the number of groups; `high` stays for the
  enhanced tier. Without Codex the normal tier stays at `medium` too: only the light tier goes one level up. Measured
  again on Opus 5.5, three runs of each on two real changes: `high`, at 2.3 times the tokens of `medium`, found 5, 7
  and 5 of 24 important bugs, and `medium` found 6, 5 and 4 ([BENCH.md](BENCH.md#reviewers)).

## 0.6.4 - 2026-12-09

- `review` measures a change with a script, `scripts/review_measure.py`: code lines, files, groups, the critical and
  security paths it touches and the tier its size gives. The script takes the lines and the files from git (a new
  symbolic link it counts itself, as one line); the agent reads the project's lists of critical and security paths,
  written in any form, and passes the paths to the script. Call sites, a one-way door and your request stay with the
  agent. A project with no commit yet can be reviewed: the base is the empty tree.
- A review keeps its state on disk - the round, the fixed places, the open findings with your decisions - in
  `.tmp/review/<run>/state.md`; the hook carries the path of that file through a compaction, and the agent reads it
  before going on.
- A reviewer that cannot do its task - a missing file, a failed command - says so in the first line of its report. A
  part of the plan the plan check found missing is a finding like the others: fixed after your yes. What the agent
  itself sees it did not do as the accepted plan says, it redoes without asking.
- `grill` names the size of a task in what it touches - files, parts, new code - not in hours or days.
- The skills say what the hook and Claude Code do: the hook brings back up to three active plans, a fresh one in full
  when it fits; Claude Code reads `AGENTS.md` only with no `CLAUDE.md` or `CLAUDE.local.md` around.

## 0.6.3 - 2026-12-06

- A project `grill` plans from scratch gets its documents without being asked: when work that changes program code
  creates a project, the plan takes the documents the `docs` skill gives a new project as a default and names them in
  an acceptance criterion; they are written when the review is finished, before the final report. `docs` now also runs
  when a plan creates a new project.
- `review`, repeat rounds: the reviewers mark each new bug - it happens in ordinary use, or only in a rare
  coincidence. The first kind is verified and reported as before; the rare ones come to you as a list, a line each and
  not verified, for you to pick what to fix, and one you pick is verified before it is fixed. A finding that would lose
  data, money or access is verified whatever its mark.
- `review` waits for Codex by the completion notice of the call that started it - several tasks of one round may share
  one background call that ends with `wait`, each writing its output and exit code to its own file - and never in a
  loop over `pgrep` or a file: such a loop matched itself and held a session for fourteen minutes after the reports
  were ready.

## 0.6.2 - 2026-12-05

- `grill` explains a topic in five or six plain sentences instead of a report. It first turns a choice between ways to
  build something into the question behind it - what you want to happen; the text then leads to one proposal: what
  happens now on a real case from your product, what the agent proposes and what will be different for you, what it
  costs and what was not checked. The other options are told with the question - in the dialog, or under the question
  where it comes in text - each named by what you get, so the text does not repeat them; a fact that would not change
  your answer is left out, and you can ask about it. On six replayed topics the text above the question went from
  about 300 words to about 165.
- When you answer a question with a question, `grill` first answers it in its reply, with what it looked up, says
  whether that changes its recommendation, and only then asks again.
- A question that comes up during the work by a plan or at the end of a `review` - a finding that is a decision - is
  asked by the same rules, and says whether the problem happens on your setup today.

## 0.6.1 - 2026-12-03

- The keys of a plan and of a handoff file - `Status`, `Source`, `Decisions`, `Taken by default, not asked`,
  `Decisions and why` and the rest - stay in English whatever the language of the text under them, so `grill` finds
  the decisions of earlier plans without guessing a translation. Plans and handoff files written before 0.6.1 are
  still read with their translated keys.
- `grill` writes into the plan a `Decided before:` line - how many plans and rule files it searched and which
  decisions it took from where. When the Codex check of a plan cannot run or fails, it says so in one line, writes
  `Not reviewed: <the reason>` into the plan and goes on.
- `docs` is no longer loaded before every note to memory. `docs_check.py` also reports a plan whose Status is none of
  active, done and dropped, a document of `docs/` that `docs/README.md` does not name, and a document there over
  16 KB; an active plan git tracks unchanged is as old as its last commit, so a fresh clone no longer makes every plan look new. The
  skill writes in the language the project's documents already use.

## 0.6.0 - 2026-12-02

- New skill `docs` in both plugins. It says which document holds which kind of fact about a project - twelve kinds,
  each with its path, from `README.md` to `docs/decisions.md` - and what to update when something changes, in the
  same change as the code. A value the code or a config holds is not copied into a document. When a plan is closed,
  the agent records its important decisions - hard to reverse, surprising without context, the result of a real
  trade-off - in `docs/decisions.md` and names them in its report; a replaced one moves to
  `docs/decisions-archive.md`. A fact about the project goes to its documents, not to memory.
- `/duck-factory:docs audit` runs the new `scripts/docs_check.py` and reads the documents for what a script cannot
  see, then proposes fixes file by file; after your yes it can put the script into the project's pre-commit.
  `/duck-factory:docs setup` asks which agents work on the project and creates its layers of documentation from the
  code, the list of files first.
- New hook in both plugins, `scripts/docs_hooks.py`: when the agent ends its turn after editing code covered by the
  `paths:` of a rule in `.claude/rules/` and left the rule untouched, the turn continues once to check the rule; when
  a plan turns `Status: done`, the agent is told to record its decisions. In Codex it runs once approved in `/hooks`.
- `grill` looks for earlier decisions in `docs/decisions.md` first: the log outranks the plans, the archive is not a
  source.

## 0.5.4 - 2026-12-02

- New hook in both plugins, `scripts/instructions_sync.py`: after an edit of `CLAUDE.md` or `AGENTS.md` it reminds the
  agent to carry the change into the other agent's file in that file's own style, or say why it is not needed; after
  an edit of a `.claude/rules/` rule it asks for a pointer in the nearest `AGENTS.md`, since Codex never loads those
  rules. The personal pair is `~/.claude/CLAUDE.md` and `AGENTS.md` of the Codex profile
  (`$CODEX_HOME`). The hook edits nothing, blocks
  nothing and reads no file. In Codex it runs once approved in `/hooks`.

## 0.5.3 - 2026-12-01

- Plans live in `docs/plans/` only. The hook, the search of `grill` for earlier decisions and the bench no longer read
  `.tmp/plans/`. Plans that 0.5.1 and earlier wrote to `.tmp/plans/` are not found any more: move them to
  `docs/plans/` of their project, and fix the paths to them in handoff files and notes.
- In Codex the model reads a skill's `SKILL.md` itself, and it often read only the start - `head -44`, `rg` for a few
  words - so `grill` wrote plans as `.txt` of its own form and `review` skipped steps. The first line of each Codex
  skill now reads "Read this whole file before you act - about N tokens", with how to finish a cut output and not to
  read again a file already in the context, and the descriptions of `grill` and `handoff` name the folder and the kind
  of file they leave. A skill picked in the request - `$duck-factory:grill` - is inserted whole by Codex itself; a `$`
  in `AGENTS.md` is not.
- The descriptions of `grill` and of the Codex `review` no longer hold a colon followed by a space: a strict YAML parser
  read it as a new key, and the skill validator of Codex refused both skills.

## 0.5.2 - 2026-12-01

- `grill` writes the plan to `docs/plans/`. Whether that folder is in git is the project's choice: tracked, the
  other participants get the plans with the work; added to `.gitignore` before the first plan is committed, they stay local - in a public repository,
  say. Before, every plan went to `.tmp/plans/`, which git ignores, so nobody else saw it. The hook and the search
  for earlier decisions still read `.tmp/plans/`, so the plans written so far stay where they are.
- In `grill`, a choice about how something looks or reads - a layout, a wording, a format - comes with a sample of
  each option, not a description of it.

## 0.5.1 - 2026-11-30

- `grill` explains before it asks. It takes one topic at a time: first an explanation in text - how the thing works
  now, what goes wrong on a real case from the task (for something new, what the user cannot do now), why, what the
  decision is about, what each choice would change, and which one it recommends and why - in plain words, with one
  word for one thing, about fifteen lines; right under it the question dialog with the questions of that topic only,
  one sentence each. Before, up to four questions on different topics came in one dialog, each carrying one fact,
  and the user had to choose between things nobody had explained.
- When the user answers with a question or says they do not follow, `grill` explains again in other words and asks
  the same question again.
- The way out of the interview is the word "enough", not one more question in every dialog: after each answer the
  next explanation starts with what the answer settled and roughly how many decisions are left. The answers already
  given stand.
- The confirmation at the end shows the decisions in text above one short question, not inside the question.
- Without a dialog that waits (a headless run, Codex outside Plan mode) the topics that do not hang on the user's
  answers come in one message, however many: each question under its explanation, numbered and worded so that "yes"
  accepts the recommendation.

## 0.5.0 - 2026-11-26

- `review` counts no asset as code: images (SVG too), fonts, media, archives and PDF no longer raise the tier, even
  when the program loads them. Any other binary file - a `.wasm`, a script saved in UTF-16 - counts as a code file.
- After a compaction the hook names a plan not changed for more than three days with its date instead of showing it
  in full: it is likely left, and would take the context of every compaction.
- `handoff` stops and asks when the file it was told to update does not exist, and keeps traps and open questions
  to five each.
- `grill` in Codex says once, as the interview starts outside Plan mode, that only in Plan mode (Shift+Tab switches
  to it) do its questions come as a dialog that waits for the answers; outside it, in Codex 0.172, they come in text
  or in a dialog that does not wait.
- The repository checks itself: `pyproject.toml` pins pytest and ruff, `uv.lock` locks them, and GitHub Actions run
  the tests, `ruff check` and `ruff format --check` on Python 3.12 and 3.14. The plugin needs Python 3.12 or later.
  The requirements say how it runs on Windows. The measurements moved from the README to BENCH.md, and a test keeps
  the numbers, tables, links and commands of the Russian texts in step with the English ones.

## 0.4.4 - 2026-11-25

- In Codex, the simplification step at the end of `review` no longer rests on the author alone: a fresh sub-agent
  lists simplifications without changing anything while the agent goes through the diff itself, then the agent drops
  what is only taste, changes behaviour or touches code outside the change, and applies the rest with its own - the
  same step as in Claude Code, with a sub-agent in place of Codex. On two finished changes a fresh Codex found 23
  real simplifications, more than a Claude agent with the same directions (14); the author alone was not measured.
- `handoff` files get a `Status` line, as plans do: `active` until the work they hand over is finished or dropped;
  the sentence under it tells the session that finishes the work to change it. The hooks name an active handoff file
  with its date when a session starts - the agent reads it only when you ask to continue that work, so "let's
  continue" is enough - and after a compaction, so that a session working from it reads its traps and decisions
  again; the summary keeps its path. Files without a `Status` line are not named. `grill` takes earlier decisions
  from handoff files marked `done` too.
- The hook takes the `Status` of a plan or handoff file only from the first line of text under the title, written
  plainly or in bold, so a quoted `Status: active` - under the title or further down - no longer marks a file
  active, and it reads only the head of each file, so a bad byte further down no longer hides it; it writes UTF-8
  whatever the console's encoding, so a Windows console no longer garbles or drops Cyrillic. After a compaction the
  hook builds the whole output and measures it as each host does - 9500 UTF-16 units for Claude Code, 19,000 bytes
  of UTF-8 for Codex - and while it does not fit, the largest plan gives way to its path, so the output stays under
  both limits in any script. Dates read "today", "yesterday" or "N days ago" by the calendar. When a session starts,
  the agent reads a named plan, like a handoff file, only when you ask to continue that work.
- The Codex plugin gets the same hook on `SessionStart`: it names the active plans and handoff files when a session
  starts or resumes and brings the plan back in full after a compaction, with `additionalContextLimit` 5000 (Codex
  counts a token as 4 bytes of UTF-8). Codex runs it once you trust it in `/hooks`. Codex ignores what a
  `PreCompact` hook prints, so the request to the summary stays in Claude Code. Checked in a live Codex session.
- A `ruff.toml` keeps the line length at 120, so `ruff format` without flags leaves the code as it is.

## 0.4.3 - 2026-11-24

- `grill` writes the full one-page plan only when the work changes program code: a hook, a service, a script in
  the repository, CI, a config, prompt or data file the code reads. For a skill, a prompt the project's code does
  not read, a document, slides, research or a setup - also with tests next to them -
  it writes a short record instead: the decisions, a default marked as such, the steps and the acceptance criteria,
  each with its check. The confirmation shows the record itself and the user's yes starts the work. The owner
  objected three times to a full plan for slides and skills; the short record still comes back after a compaction,
  and the final report goes through its criteria. Defaults marked in a record are never taken as earlier decisions.

## 0.4.2 - 2026-11-24

- In Claude Code, `review` runs a new set of reviewers, chosen on a measurement on two real changes with 22 important
  bugs known from later fixes, every finding checked against the code. Codex always gets the skill's brief, for the
  whole change, instead of running its own review; from the normal tier Codex's adversarial review runs alongside,
  with a focus the agent writes from the diff; Claude's side is the built-in `/code-review` on the whole change -
  `low` for a light change, `medium` for a normal one, `high` for an enhanced one or one in several groups. Claude
  subagents per group of files run only in a final review now. Together the three found 19 of the 22 important bugs
  with 12.4M Claude tokens; the previous setup for a large change found 18 with 81.5M. The Codex task with the
  brief for the whole change has 30 minutes instead of 15: on a large change it takes longer.
- In a repeat round the Claude subagent runs at effort `medium`. Claude subagents start without a model, so
  they run on the session's model. Without Codex the built-in review goes one level up
  (`high` stays `high`), and outside a final review a change in several groups also gets one Claude subagent with
  the brief for the whole change.
- The simplification step at the end of `review` no longer starts `/simplify`. In Claude Code, Codex lists
  simplifications without changing anything while the agent goes through the diff itself; the agent drops what is
  only taste, changes behaviour or touches code outside the change, and applies the rest with its own. In Codex the
  agent does it alone. The directions are those of `/simplify` - reuse, duplication and dead code, repeated work,
  special cases where a general rule should change - and, in the text of skills and docs, rules repeated or
  contradicting each other. On two finished changes Codex and the agent together found 31 of 37 real
  simplifications; `/simplify` found 17 for four times the Claude tokens and changed behaviour in one of the two changes.

## 0.4.1 - 2026-11-23

Shorter repeat rounds in `review`. In one project two tasks went through 18 review rounds in two days, 30 to 60
minutes each, because every small fix was followed by a full review of the whole change.

- A repeat round after fixes checks only the fixed places: the fix, the code that calls it, the code it calls and its
  tests. The agent keeps the list of fixed places itself.
- Its reviewers go by where the fixes are: in Claude Code one Codex task and one Claude subagent for each group where
  something was fixed (the subagent alone without Codex), in Codex one sub-agent per group.
- The report names, next to each confirmed bug, the places where the same logic repeats; a yes covers those, and the
  same bug found anywhere else is shown to the user first.
- While fixing, only the tests of the fixed place run; the full suite runs once per round.
- The simplification step (`/simplify` in Claude Code, the agent itself in Codex; one subagent for the text of skills
  and docs) runs once, at the end, followed by the tests and one check that the behaviour stayed the same.
- After the third repeat round the skill stops and asks whether to go on, simplify the approach or accept what is
  left, with how many real bugs each round brought.
- `grill` first asks whether to commit accepted work of another task that is still uncommitted, so the review of the
  new task reads only the new change.

## 0.4.0 - 2026-11-23

- The briefs of the group reviewers and of the security pass tell them to read the project's rules (in Claude Code
  `CLAUDE.md`, `.claude/rules/` and the like; in Codex `AGENTS.md`) and to report a change that breaks them.
- A security pass, only after the user says yes, or at once when the user asked for it: offered once per piece of
  work in a final review and when the change touches a path listed under `Security paths`; it looks only for
  reachable vulnerabilities and marks each critical, high, medium or low. Security scanners are not part of it: the
  Codex Security plugin did not start a scan of changes in three runs out of three, and Claude Security scans
  committed changes only.
- A yes covers only the findings the user has seen; the questions at the end of a report are numbered.
- The failing test of a fix must fail on the bug itself, not on an import error or a typo.
- The simplification step for the text of skills, prompts and docs is one subagent (instead of `/simplify` in Claude
  Code).
- `grill` takes a decision already made from the decisions of an accepted earlier plan or the project's rules, with
  its source, instead of asking again; when two plans disagree, it asks.
- The bench reads files in pieces: a large file an agent left no longer takes all the memory.

## 0.3.0 - 2026-11-20

- A final review of everything since the work started, before a pull request, a merge or a release: on a real fork
  one review of the whole change found eight bugs that the step-by-step reviews had missed.
- At the normal and enhanced tiers a large change is split by subsystem into up to four groups; in Claude Code each
  group gets a Codex task and a fresh Claude subagent, in Codex one sub-agent. A change that fits one group keeps the
  built-in review and Codex.
- Codex runs the model from its own configuration instead of a pinned one; `review` gives its briefs to Codex as
  files.
- "One-way door" is about what the change does to what already exists, not what a new feature lets users do later.
- `grill` for Codex asks by mode: `request_user_input` in Plan mode, else the async tools, always repeated in the
  final message.

## 0.2.1 - 2026-11-18

- A resumed session gets the active plan's name instead of its full text: the full text came back on every resume
  and cost two to three thousand tokens each time. After a compaction the plan still comes back in full, if it fits
  in 8000 characters.
- README in Russian next to the English one.

## 0.2.0 - 2026-11-18

- `grill` asks first which tasks to do at all when a set of tasks was approved wholesale or proposed by the agent;
  plans carry `Status` and `Source`; it works for tasks without code too.
- `review` counts lines without indentation-only changes (a file whose whole change is indentation still counts),
  counts a data file the code reads as code, takes the tier from the table only, and before the report removes what
  it created outside `.tmp/`.
- Hooks for Claude Code: before a compaction the summary is asked to keep exact commands, unchecked work, the user's
  consents and corrections; after a compaction or a resume the active plan comes back in full (a plan longer than
  8000 characters is named instead).
- `evals/bench.py`: a synthetic project with seeded bugs to run the skills on, in Claude Code or Codex.

## 0.1.1 - 2026-11-11

- `grill` loads the skills that cover the task's area before the first question, and the plan names them.
- A detailed README: how a session goes, how the tier is picked, a sample report, time and cost.
- The same day: the Codex version of the plugin (its own 0.1.0) - the three skills inside Codex, each check in a
  sub-agent with a fresh context (in the session itself when sub-agents are not available, and the report says so).

## 0.1.0 - 2026-11-11

- Three skills: `grill` (agree on a non-trivial task before code, with a one-page plan), `review` (one code review
  with a tier measured from the change, the built-in review and Codex in parallel, every finding checked before the
  report and marked confirmed, not confirmed or not checked) and
  `handoff` (a file a fresh session checks against reality before it continues).
