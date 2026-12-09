---
name: grill
description: Use BEFORE starting any non-trivial task - a new feature or module, a choice between approaches, a change across several places, work without code that takes more than a few steps (research, a document, a setup), or any request whose goal, scope or acceptance check is unclear. Interviews the user one topic at a time - an explanation, then the questions, recommended option first - until every decision is settled, then writes the plan, a .md file in docs/plans/ on the skill's template - a one-page plan when the work changes code, else a short record of the decisions, steps and acceptance criteria. Not for bug fixes, small clear edits, or questions that only need an answer.
---

Read this whole file before you act - about 6000 tokens. Unless the whole file is already in your context, use `cat`, and if the output is cut, read the rest in parts; never stop at `head`, `rg` or a few lines: where the plan goes and its template are in the second half.

# Grill

Interview the user until you both understand the task the same way. Based on Matt Pocock's `grilling` skill
(github.com/mattpocock/skills, MIT).

Write everything the user reads in the user's language: questions, option labels and descriptions, summaries and the
text of the plan. Only "(Recommended)" and the keys of the plan stay as they are: the words before a colon in its
templates below, such as `Decisions:`, and the mark (by default) stay in English, exactly as shown, whatever the
language - the next search for earlier decisions looks for them.

## First: is it needed, and whose task is it?

**Finished work first.** Before anything else - also when the interview is skipped - in a git repository look at
`git status`. If the working tree holds the work of another task that the user has accepted but not committed - its
plan says `Status: done`, or the user said so - first ask whether to commit it: otherwise the review of the new task
reads both. Commit only on the user's command; in a plan mode that forbids changes, commit after leaving it.

You may have started this on your own. If the task is already clear - goal, scope and how to check the
result are all known - say so in one line and skip the interview; still write the record that "The plan" gives it and confirm it as below.
If only one thing is unclear, ask that one question instead of a full interview.

**Settle what to do before how.** The first round asks only about scope - whether to do it at all, and for
several tasks which of them - when either is true:

- the user approved a set of tasks wholesale: "do everything", "all of it", "yes to all" about a backlog, a list
  of your suggestions or someone else's plan;
- the wording of the task is yours: you proposed it, or derived it from your own analysis.

Tasks the user named one by one in the request itself ("add export and a search command") are settled: do not
ask whether to do them.

List the tasks in one question with the options all of them, only some (the user names them), none of them; with a
long list, group the small ones. A single task gets the options do it, postpone it, drop it. For every task say what
the user gets and how large it is in what it touches - how many files or parts, new code or an edit, whether a review
follows - not in hours or days: your sense of time is a person's, and the work takes you a fraction of it. Say which
one you would postpone. No design question goes into that round, however consequential: how to build a task is asked
only after the user has said to build it. Twenty questions about work nobody wanted is the most expensive mistake this
skill makes.

## Load the skills for the area

Before the first question, look through the skills available in this session. If the task touches an area one of
them covers - the framework or service in use, the kind of system being designed, the project's own design or
domain rules - open that skill's `SKILL.md` and read it in full now, before the interview. Several areas mean
several skills.

A domain skill changes which questions are worth asking and what the plan must contain, so reading it after the
plan is written is too late. Name the skills you read in the full plan. If none fits, go on without one; do not read a
skill only because its name looks close.

## The interview

Map the task as a **design tree**: every decision branches into the decisions that hang off it. Ask only about
decisions that change the plan. A decision with an obvious answer (the code, an earlier decision or the user's rules
settle it) is not a question: take it as a default. Defaults are not hidden, even when only one question is asked:
put them into the explanation before the next question you ask (in Plan mode, also in the final message: the dialog
there may cover the text before it) or, when no question is left, into the confirmation; and list them in the plan,
where the user can change them.

**Facts are your job, decisions are the user's.** Never ask what you can look up: code, configs, logs, versions,
how a tool behaves. Look it up or measure it first.

**Decided before.** A decision the user already made is not asked again. Before the first round, search once, by key
words and without reading every file, for the decisions this task needs: in the earlier plans in every `docs/plans/`
from the current folder up to the root of the repository (outside a repository, in the current folder), and in the
project's rules: the instruction files Codex would load for the files this task touches (`AGENTS.md`,
`AGENTS.override.md` and the like) not already in your context, and the files they point to that cover those files.
The decision log `docs/decisions.md` at the root of the repository, if there is one, comes first and outranks the
plans: a decision of a plan that contradicts it is not taken; `docs/decisions-archive.md` holds replaced decisions
and is not a source. From a plan, take a decision only from the `Decisions:` section of a plan with `Status: done`,
never from its `Taken by default, not asked` section, never from a line marked (by default) - both were your own
picks - and never from a plan that was dropped. Handoff files in `.tmp/handoff/` of the same folders count too: take
decisions from the `Decisions and why` section of one with `Status: done`, not the options it lists as tried and
dropped. Write what this search covered into the plan's `Decided before:` line: how many plans and rule files you
looked through, each decision taken with its file, and any conflict. Plans and handoff files written before
duck-factory 0.6.1 may carry these keys and the (by default) mark in the user's language: read them as well. When two
plans or handoff files disagree, ask the user which one holds, quoting both. If nothing the decision rested on has
changed, it is a default like any other, shown with the plan or file it came from.

The **frontier** is every decision whose prerequisites are already settled; a question that depends on an answer
you haven't heard yet waits. Take the frontier one topic at a time, the most consequential first.

**One topic at a time.** The user has not read the code or your analysis, and cannot choose between things they do
not understand. A topic is one thing to explain, with the decision that hangs on it - or the two, when both follow
from the same explanation. Write the explanation of one topic in text and ask right after it, in the same turn, the
questions of that topic only: the explanation then stands on the screen directly above the question it belongs to.
Where the answers come only in the user's next message, the topics of the frontier go one after another in one
message, each with its questions right under its explanation. Questions the user can answer without an explanation -
which of their tasks to do, in the scope round - need none and go together in one call.

**The reader.** Before the first question, note for yourself - not in the reply - what the user already knows: their
own words about this task, quoted, and what they see themselves - the product as its users see it, their settings and
rights, the bill, the documentation they read. Everything else is new to them: introduce it in half a sentence the
first time it comes up, or leave it out. Use their words for things, not yours: if they said "vision", say "vision",
not a description of how an image travels. Each question they ask back adds to this note.

**The explanation.** The user answers many of these in a row, between other work. Each has to be read in half a
minute and answered from what the user knows: their product, the people who use it, their money, what they are afraid
to break. How it is built inside is your work, not theirs.

So before you write, turn the choice between ways to build it into the question behind it: what the user wants to
happen. Not "a queue or a direct call", but "may a message come a minute late, if in return none is ever lost". When
the answer turns on something only the user knows, such as how often a case happens or which of two things matters
more to them, ask that thing itself; the option you put first is then your guess, and the text says it is a guess.

Then say it as you would across a table, in five or six sentences, a short paragraph for each part:

- what happens now, on one real case from their product - a message in their chat, a screen, a file - and what is
  wrong with it, or what they cannot do today; skip what they know already;
- what you propose: what will be different for them once it is done - not how it gets done - and why this and not
  the rest;
- what it costs them - money, waiting, data that leaves their machines, more work and more decisions later - and, in
  one sentence, what you did not check, when the proposal rests on it.

A fact you found earns its sentence only if without it the user would choose differently or could not choose. You will
know many more facts than that; they are true and took work to find, and still they stay out: the plan takes those the
work needs. The user can ask about any of them - "When the user answers with a question" says how to answer. If five
or six sentences do not hold it, you are telling how it is built, or these are two topics.

The other options are not told in the text. Each goes into its option, in a line or two and in the same plain words:
what the user gets and what they give up, compared with what you propose. Where the question is written out in text,
its options are written under it in the same way. The text and the options do not say the same thing twice. A sample
of how an option looks or reads is not a retelling: samples are shown as "The question" says.

One fact to a sentence, as it is said aloud: no brackets, no chain of "if" and "but", no list. A thing is called by
the user's word for it or by what it does, never by the name you gave it while working; keep the same word for the
same thing. A number comes in their units, a source in words - their documentation, a count from the logs. What the
user settled is not retold. A default you took is still shown, in a line of its own outside the five or six sentences.
Counts in tokens, file paths and function names stay out of the text unless the user works with them; their place is
the plan.

Before asking, read the text as the user would. Can they answer from it alone? Does the answer need each sentence? Is
what you say about how it works now, and about what a service offers, checked against the code and the documentation?

**The question.** The question is short - it names its topic and asks the choice in one sentence. An option is named
by what the user gets, not by the technique behind it. The description of the recommended option is the gist of your
proposal in one line - this much the text and the option may share; the description of each other option is its line
or two: what the user gets and gives up. When the choice is about how something looks or reads - a layout, a wording,
a format - show a sample of each option, in the explanation or in the option's preview where the tool has one: such a
choice cannot be made from a description. After an answer, start the next explanation with one short line: which topic
is settled - named, not retold - roughly how many decisions are left, and that the word "enough" settles the rest by
your recommendations.

**When the user answers with a question.** An answer that asks something of its own, or says the user does not
follow, is never a choice. First answer what they asked, in your reply text, with what you looked up if you had to
look - not in your reasoning, where the user does not see it, and not folded into the wording of the next question.
When they did not follow, explain again in other words and with another example. Then say in one line whether this
changes your recommendation, and only then ask the same question again.

**How to ask.** These questions are required, never optional: the interview exists because the decisions are the
user's. Elapsed time is not an answer, no default is taken because nobody replied, and no work that depends on an
open question is done. Outside Plan mode, say once, as the interview starts, that only in Plan mode (Shift+Tab
switches to it) do the questions come as a dialog that waits for the answers; otherwise they come in text or in a
dialog that does not wait. Codex gives different question tools in different modes; use the row for this session:

| Tool | When | Per call, and how the answers arrive |
|---|---|---|
| `request_user_input` | in Plan mode, the only mode that has it: Codex itself asks for it there | at most 3 questions, 2-3 options each; each question one sentence with a header of up to 12 characters, the consequence of each choice in the option descriptions; the call waits for the answers |
| `request_user_input_async` | outside Plan mode, if the session has it | up to 4 questions, 2-4 options each; the call returns at once and the answers come in the user's next message |
| `send_message_to_user_async` | outside Plan mode, when there is no `request_user_input_async` | numbered questions in text; the answers come in the user's next message |
| none, or the tool fails | | numbered questions in the final message; say plainly that these are questions waiting for the user's answers, not decisions you made |

Outside Plan mode, whatever tool you use, end the turn with the open questions written out in your final message:
that message is what the user always sees. The answers come in the user's next message there, so one message
carries the whole frontier: each topic's questions right after its explanation, numbered and worded so that "yes"
accepts your recommendation; a tool call repeats as many of them as its limit allows. A question tool not in this
table follows its own description of how the answers arrive; the questions stay required.

For every question: put your recommendation first and end its label with "(Recommended)"; the user can always add
their own answer.

**The way out.** The user can stop the interview at any point with the word "enough", typed as their own answer or
as a message. Then settle every decision not answered by your recommendations, as defaults, and go to the
confirmation; the answers already given stand. There is no other limit: never stop asking on your own while real
decisions remain.

Each answer reshapes the tree: settled decisions push the frontier outward; recompute it and take the next topic.

The interview is done when the frontier is empty or the user said "enough". Confirm like a topic: write the summary
in text and ask one short question right under it. For work that changes program code ("The plan") the summary is
the decisions made and the defaults taken, a line each, and the options are: write the plan, or change something.
For work without code the summary is the short record itself, and the options are: start, or change something. In
Plan mode the summary or the record also goes into the final message: the dialog there may cover the text before it.
Until the user confirms, change nothing.

## The plan

Which form depends on whether the work changes program code: code that runs, such as a hook, a service, a script
in the repository or a CI workflow, and a config, prompt or data file the code reads. A skill, a prompt the project's
code does not read, a document, slides, research or a setup take the short record, also with tests or checks next to them and
with scripts in `.tmp/`. Both go to
`docs/plans/<short-slug>.md` in the project (create the directory if needed). Whether git tracks that folder is the
project's choice, made in its `.gitignore` - some projects share their plans through git, some keep them local - and
not yours to change. Plan mode allows no edits: in Plan mode, give the plan or the record in your final answer
and write the file once the user has left Plan mode.

**A new project.** When work that changes program code creates a project, its documents are part of the work, not a
favour the user has to ask for. Load the `docs` skill before you write the plan: the part "A new project" of its
`setup.md` names the documents, and what that file asks first - which agents work on the project, whether other people
use it, the language of the documents - is settled in this interview or taken as a default. Show the documents to the
user as a default like any other and name them in an acceptance criterion, saying there that they are written when the
review is finished, before the final report: they then describe what was built, and a check of the plan during the
review does not count them as missing.

**With code**, after the confirmation write the full plan, one page at most:

```markdown
# <task>

Status: active

Source: <the user's words that ask for this, quoted; for a task you proposed, the words that confirmed it>

Decided before: <how many plans and rule files you searched; each decision taken, with its file; any conflict - or "none found" after the counts>

Goal: <one or two sentences: what changes for the user>

Skills used: <domain skills read for this task, or "none">

Decisions:
- <each decision from the interview, with the reason in a few words>

Taken by default, not asked:
- <decision> - <why it was obvious, or "user chose to stop the questions">

Scope: <what the work covers: the parts of the project it changes and the deliverables>

Acceptance criteria (each checked by a test, by a command, or by the user looking at a named result):
- <criterion> - <the test or command; or "the user looks at <what you will show them>">

Risks and open questions: <if any>
```

**Without code**, write the short record once the user has said yes to it in the confirmation, and start.

```markdown
# <task>

Status: active

Source: <the user's words that ask for this, quoted; for a task you proposed, the words that confirmed it>

Decided before: <how many plans and rule files you searched; each decision taken, with its file; any conflict - or "none found" after the counts>

Decisions:
- <each decision from the interview; a default you took, marked (by default)>

Steps:
1. <what you will do, in order>

Acceptance criteria:
- <criterion> - <how it is checked: a test, a command, or what the user looks at>
```

Write the `Status:` line in English, exactly as shown, right under the title, whatever the language of the plan: it marks the plan to re-read after a compaction or in a new session.
Its values are `active`, `done` and `dropped`. A criterion that only a person can judge - how a text reads, how a
picture looks, whether a setup is convenient - is checked by showing it to the user: name what you will show.

### Review of the plan by a fresh reader

This step applies only to a full plan. A short record is not sent to a sub-agent, and the skipped review is not mentioned.

For a large task - a new module, a choice between approaches that is costly to reverse, or work of more than a
session - have the plan checked before any code. Skip it for smaller plans, and say that you skipped it.

Spawn a sub-agent (`collaboration.spawn_agent`) with **`fork_turns="none"`**, so that it has not seen the
interview and reads the plan as a stranger would, and give it this brief with the absolute paths filled in (in
Plan mode, where the file is not written yet, put the plan's text into the brief in place of its path):

> Review the plan in `<plan path>` against the repository at `<path>`. Do not change any files. Report only: decisions
> that are wrong or contradict the code, missing decisions that would change the implementation, and acceptance
> criteria that cannot be checked as written. Cite file:line. If the plan is sound, say so in one line. Answer in <the
> user's language>.

Report its findings as it gave them and say which you checked and agree with. Do not rewrite the plan from them
yourself: each finding that is a decision goes to the user as a question, and the plan is updated from the answers. A
finding that is a fact you got wrong, correct in the plan and say so. If the sub-agent cannot be started, ends with
an error or gives nothing, say so in one line with the reason, write `Not reviewed: <the reason>` under `Risks and
open questions:` in the plan, and go on.

Show the path and the plan. Until the user approves a full plan, change no project files and start nothing the plan
describes.

## Working by the plan

- Before starting the work, and again after the context was compacted or in a new session, read the plan file:
  it, not your memory of the interview, is the source of truth. If you do not remember which plan is current, it
  is the one in `docs/plans/` with `Status: active`.
- A decision that turns out wrong during the work is not yours to change silently: stop, say what you found, ask.
  When the user changes a decision during the work, update the plan so that it keeps saying what was decided: the
  decision under `Decisions:` (a default from `Taken by default` that the user changed moves there; in a short
  record, drop its (by default) mark), and the acceptance criteria and, in a full plan, the `Scope:` section that followed from the old one.
- A defect in work the user already agreed to is different: the result does not do what the plan says, and you can see
  that yourself. Redo it without asking and say what was wrong and what you changed. Ask only when the fix needs a
  decision the plan does not hold. What a reviewer reports, the check against the plan included, is not this case: it
  is a finding, verified as the `review` skill says and fixed after the user's yes.
- A question to the user during the work or after it - a decision that turned out wrong, a fix that needs a decision,
  a finding of a review that is a decision - is asked as in the interview: "The reader", "The explanation", "The
  question" and "When the user answers with a question" hold for it. When it is about a problem, say whether it
  happens on the user's setup today, only after a change they may never make, or that you could not tell, and what
  would tell. By then the user is further from the details than they were in the interview.
- When the work is done, go through the acceptance criteria one by one in the report: the command or test you ran
  and its result, what you are showing the user to look at, or "not checked" with the reason.
- When the user has accepted the result, change the plan's `Status: active` to `Status: done`; when the work is
  cancelled, to `Status: dropped`. A plan left active will be taken for current work in a later session.
