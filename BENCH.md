# duck_factory: measurements

The measurements behind the choices in [README.md](README.md): the tiers and the reviewers of `review`, the final
review, the security plugins left out, the simplification, time and cost, the Codex version, the hooks, and the
bench in `evals/` that runs the skills on a synthetic project. The README keeps the conclusions; the numbers are
here. In Russian: [BENCH.ru.md](BENCH.ru.md).

## Review tiers

The tiers of `review` come from a measurement on three diffs with seeded bugs (9, 16 and 581 lines, one run per
cell):

| Check | 9 lines, 1 bug | 16 lines, 3 bugs | 581 lines, 3 bugs |
|---|---|---|---|
| built-in `low` | 1/1, 10 s | 3/3, 25 s | 2/3, 28 s |
| built-in `medium` | 1/1, 34 s | 3/3, 45 s | 3/3, 101 s |
| built-in `high` | 1/1, 73 s | 3/3, 114 s | 3/3, 219 s |
| Codex | 1/1, 61 s | 3/3, 79 s | 3/3, 79 s |

`medium` and Codex found everything; `high` took twice as long for the same bugs and adds extra observations
rather than missed bugs; `low` is enough for a small change and loses a bug in a large one. The call-site
thresholds are a cautious guess, not a measurement.

## Reviewers

The reviewers come from a second measurement, on two real changes from the owner's projects (a Rust desktop app,
about 2,700 changed lines, and a TypeScript service, about 700 lines and 37 new files) with their bugs known from
later fixes; every finding was then checked against the code, and the real bugs sorted into important ones (a
crash, a broken function, lost or wrong data, money, privacy) and minor ones. One run per variant, 22 important
bugs in all:

| Reviewers | Important bugs found | Claude tokens | Codex tokens |
|---|---|---|---|
| Codex with the brief + its adversarial review + built-in `high` | 19 | 12.4M | 13.7M + the adversarial review |
| Codex with the brief + a Claude subagent per group (the earlier setup) | 18 | 81.5M | 13.7M |
| Codex's own review + built-in `medium` (the earlier setup for one group) | 12 | 6.4M | 8.7M |
| Codex with the brief alone | 15 | - | 13.7M |
| Codex's own review alone | 10 | - | 8.7M |
| Codex's adversarial review alone | 8 | - | not recorded |

Tokens are counted with cache reads, for both changes together. Codex's come from its session logs
(`total_token_usage`); without cache reads its brief used 0.58M and its own review 0.37M. The plugin runs the
adversarial review as a temporary session and keeps no count of it. Codex spends its own subscription, not Claude's.

The Claude subagents per group found more minor bugs (16 against 9 of 22) at six and a half times the tokens, so
they stay for the final review only. The adversarial review alone is the weakest, but it found an ordering bug no
other reviewer did, in five minutes and without Claude tokens. With one Claude reviewer, effort `xhigh`, `high`
and `medium` found the same important bugs; `medium` used half the tokens.

The Claude reviewers were measured again on 9 and 10 December 2026, every run on Opus 5.5 (`evals/reviewers.py`;
in November the TypeScript change was reviewed mostly by another model, so the two measurements are not one series).
The reports were matched by hand against the same list of real bugs. It holds 24 important bugs now; the table above
was counted when it held 22. One run is a review of both changes.

| Claude reviewer | Runs | Important bugs found, per run | Distinct ones over its runs | Tokens per run |
|---|---|---|---|---|
| built-in `medium` | 3 | 6, 5, 4 | 8 | 4.9M |
| built-in `high` | 3 | 5, 7, 5 | 7 | 11.4M |
| the brief at effort `medium` | 1 | 3 | 3 | 15.4M |
| the brief at effort `high` | 1 | 2 | 2 | 18.8M |
| the brief at effort `low` | 1 | 0 | 0 | 1.7M |

The built-in review found about as many important bugs at `high` as at `medium` - its own runs differ by more than
the two levels do - for 2.3 times the tokens. One reviewer with the brief found fewer than the built-in review and
cost more; at `low` it read a part of the files and found no important bug: that level is cheap because it
reviews little. All the runs together found 8 of the 24. Four of them also reported a real bug the list lacks, which the
project fixed later: the list is not complete. The bench's count by cited lines saw 1 of the 6 bugs one run found,
which is why the reports were read.

The Codex brief was measured again on 14 December 2026 on `gpt-6.3-astra`, with the level of reasoning set for each
run (`codex exec -m gpt-6.3-astra -c model_reasoning_effort=<level>`, the variants `codex-brief-<level>` of
`evals/reviewers.py`), on the same two changes and against the same list of 24 important bugs, matched by hand. One
run is a review of both changes.

| Codex level | Runs | Important bugs found, per run | Distinct ones over its runs | Codex tokens per run | Minutes, the longer change |
|---|---|---|---|---|---|
| `low` | 1 | 9 | 9 | 5.3M | 3.6 |
| `medium` | 3 | 10, 13, 8 | 14 | 10.1M | 5.4 |
| `high` | 3 | 10, 9, 10 | 11 | 25.1M | 9.5 |
| `xhigh` | 1 | 10 | 10 | 29.8M | 13.3 |

Tokens are counted with cache reads, from Codex's session logs; without them a run took 0.30M at `low`, 0.40M at
`medium`, 0.63M at `high` and 0.68M at `xhigh`. `medium`, `high` and `xhigh` found as many important bugs in a run, and
`medium` used two fifths of the tokens of `high`, a third of those of `xhigh`, and about half the time; `low` is one run
and one bug behind. All 8 runs together - 16 reviews of one change each - found 15 of the 24. A run of the Codex brief
found about twice as many important bugs as a run of the built-in review of Claude in the table above. In November the
same brief on `gpt-6.2-astra` found 16 of the 24 in its one run, but the list was built from the November reports: a new
run is matched against bugs the old runs named, and the new runs named more outside the list.

The adversarial review was measured apart on 18 December 2026, on the same two changes and against the same list,
matched by hand, two runs of each variant of `evals/reviewers.py`: the Codex plugin's own (`codex-adversarial`, at the
level of the settings, `high`); its prompt and output schema, built by the plugin's code, through `codex exec` at
`medium` (`codex-exec-adv-medium`); and the group brief with the sentence of the adversarial review
(`codex-brief-adv-medium`; on the bench the sentence named the enhanced tier as its reason). The last one replaced the
plugin's: the skills no longer need the plugin.

| Adversarial review | Runs | Important bugs found, per run | Distinct ones over its runs | Beyond the brief at `medium` | Codex tokens per run | Minutes, the longer change |
|---|---|---|---|---|---|---|
| the plugin's, `high` | 2 | 9, 6 | 9 | 0 | not recorded | 4.8, 3.9 |
| its prompt through `codex exec`, `medium` | 2 | 6, 5 | 6 | 0 | 1.4M | 1.9, 1.6 |
| the brief with the sentence, `medium` | 2 | 9, 7 | 10 | 2 | 7.1M | 5.0, 4.5 |

"Beyond the brief" counts the important bugs that none of the three runs of the brief at `medium` above found. The
plugin does not record the tokens of its review. Tokens are counted with cache reads; without them a run took 0.19M and
0.32M. The brief with the sentence found as many important bugs as the plugin's review, and two that the three runs of
the brief at `medium` above had not: MPRIS commands that can run in reverse order, and an endless stream that retries
forever; no run of the Codex brief had found the second. The plugin's prompt through `codex exec` read less - under two
minutes a change - and found fewer; it ran at `medium` and the plugin at `high`, so the level and the way of running are
not told apart. Two runs a variant: the two runs of the plugin's review differ by three bugs.

The built-in review of Claude Code was measured once more on 24 December 2026, on Opus 5.6 and started from inside Codex
(`codex exec` running `claude -p "/code-review <level>"`), as the Codex version runs it when the user asks for Claude. The
same two changes, the same list of 24, matched by hand, two runs of each level:

| Claude reviewer, Opus 5.6 | Runs | Important bugs found, per run | Distinct ones over its runs | Tokens per run | Minutes, the longer change |
|---|---|---|---|---|---|
| built-in `medium` | 2 | 8, 8 | 9 | 3.2M | 4.9, 6.2 |
| built-in `high` | 2 | 12, 11 | 13 | 7.3M | 10.7, 9.8 |

Together with the three runs of the Codex brief at `medium` above, as the mean over all pairs of runs:

| Reviewers | Important bugs of 24, per run |
|---|---|
| the Codex brief at `medium` alone | 10.3 |
| two runs of the Codex brief at `medium` | 12.7 |
| the Codex brief at `medium` + built-in `medium` on Opus 5.6 | 15.2 |
| the Codex brief at `medium` + built-in `high` on Opus 5.6 | 16.7 |

Four of the bugs Claude found in the Rust change no run of the Codex brief at `medium` had found. Codex waited for the
end of all eight reviews.

These runs named only the folder. The skill's request also names the scope - the changes since a base and the new files,
nothing older - because by itself `/code-review` takes every commit not pushed yet too. With that request `medium` found
10 in its one run and `high` 11.2 on average (three runs on one change, two on the other): 15.7 and 16.7 together with the
Codex brief, so no worse. In a small repository with bugs planted in an unpushed commit, in an edit and in a new file, it
reported all of those inside the scope and none outside it.

## Final review

Reviews of single steps miss what only shows when the whole work is in view. In one real session about twenty
step-by-step reviews passed eight bugs that a single review of the whole 35-file change then found, all confirmed
against the code: half of them were two code paths, written in different steps, that disagree.

## Security plugins

Why the security plugins are not part of the review. In our runs (November 2026) the scan of changes in OpenAI's
Codex Security plugin refused to start three times out of three, a headless `codex exec` run included; Claude
Security from Anthropic scans only committed changes and asks its own question about the cost. In the last failed
run Codex reviewed the 12 changed files itself instead: 77 seconds in all, two findings (medium and low).

## Simplification

Why Codex and the agent simplify, not `/simplify`. On two finished, reviewed changes Codex found 23 real
simplifications without Claude tokens (4.4M of its own, 0.26M without cache reads), a Claude agent with the same
directions 14, the two together 31 of 37; `/simplify` found 17 for four times the Claude tokens of the agent (65M
against 14M, cache reads included) and in one of the two changed behaviour.

## Time and cost

From runs on the three benchmark diffs with an Opus-class model: a light review took 2 to 2.5 minutes and about
$0.70 to $1.00, a normal one about 5 minutes and $1.40. The checks themselves take 1.5 to 2 minutes; the rest is
reproducing the findings. A review in groups takes longer: on a 190-line change in two groups the Codex reviewers
took 4.5 to 5 minutes and the Claude subagents 9 to 14 (one run).

In Codex, from runs on the same three benchmark diffs: a light review took about 2 minutes, a normal one about 2.5,
and every seeded bug was found without changing the tree.

## Codex

Why one pass and not two in the enhanced tier. On two benchmarks (three seeded bugs in a 581-line diff, four
seeded bugs of other kinds in a 4-line diff) the adversarial brief found exactly the bugs the general brief
found, in every run, and took 2 to 2.5 times longer. What it adds is a reproduction for each finding and the
gaps in the tests, which is what a change that cannot be reverted needs. A second pass by the same model did
not find bugs the first one missed.

The Codex version has a second model only when the user asks for Claude: on the larger benchmark both Codex briefs missed
two real problems that the `high` level of the other model had found, and with Claude next to it Codex found half as many
important bugs again ([Reviewers](#reviewers)).

## Hooks

In 24 compactions of one real project the agent went back to the session transcript 33 times afterwards; the
request to the summary covers what it went for, most often the exact commands, plus what a summary blurs. A
repeated correction is not cured by keeping its text: in the same project one was in the summary 8 times out of 9
and had to be said again anyway. Since 0.6.9 that request is made by `skill-restore`
([claude-skill-restore](https://github.com/ilkruglov/claude-skill-restore)); this plugin's hook asks the summary only
for the paths of the plans, handoff files and reviews.

The hook's output goes to the end of the conversation, so the prompt cache is not broken: with and without it a
resume read the same 15,080 tokens from the cache.

## Evals

`evals/bench.py` builds a small synthetic project (a notes keeper) and runs the skills on it in either harness
(Linux or macOS: a run that times out is stopped as a process group):

```bash
python3 evals/bench.py list
python3 evals/bench.py review feature --harness claude                       # the installed plugin
python3 evals/bench.py review data --harness claude --plugin-dir plugins/duck-factory   # a working copy
python3 evals/bench.py grill inferred --harness codex
```

- **Review cases** are a repository with an uncommitted change that holds seeded bugs no test of the project
  catches: `small` (one file, one bug, the light tier), `feature` (three code files, one of them new, three
  bugs, the normal tier), `data` (only a CSV table that the code reads, two bugs). The summary prints the tier
  line, which seeded lines the report cites, the time, and whether the working tree stayed untouched.
- **Grill requests** are the ones that should start an interview, the ones that should not (a bug, a typo, a
  question), a list with "do everything" (the first round must ask which of it to do at all), two tasks named
  in the request (no such question) and a task with no code (a plan, but no review of it by another model).

A seeded bug counts as found when the final message cites its line as `file:line` or `file#Lline`, which the
skill's report has to do anyway; both harnesses are judged by the final message alone, not by the trace of
commands and sources. It is still a hint: read the report. A run without a final message (the harness failed,
timed out or answered nothing) is reported as failed, with the end of its error output, not as missed bugs. One
run is one sample; repeat it before comparing two versions of a skill. Runs are kept in `.tmp/evals/`.

The runs are not isolated from your own settings: a global `CLAUDE.md` or `AGENTS.md` that names the skills
makes them start more readily than their descriptions alone would.

## Limits

Tested on Linux with Claude Code and Opus-class models; the tier measurement used one repository and bugs of one
kind (path and environment selection logic). The numbers in this file come from those earlier benches, not from
the synthetic project in `evals/`.
