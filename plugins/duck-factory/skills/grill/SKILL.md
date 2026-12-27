---
name: grill
description: Use BEFORE starting any non-trivial task - a new feature or module, a choice between approaches, a change across several places, work without code that takes more than a few steps (research, a document, a setup), or any request whose goal, scope or acceptance check is unclear. Interviews the user one topic at a time - an explanation, then the AskUserQuestion dialog, recommended option first - until every decision is settled, then writes the plan, a .md file in docs/plans/ on the skill's template - a one-page plan when the work changes code, else a short record of the decisions, steps and acceptance criteria. Not for bug fixes, small clear edits, or questions that only need an answer.
argument-hint: "What are we planning?"
---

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

You may have started this on your own. If the task is already clear - goal, what not to touch and how to check
the result are all known - say so in one line and skip the interview; still write the record that "The plan" gives it and confirm it as below.
If only one thing is unclear, ask that one question instead of a full interview.

**Settle what to do before how.** What the user has plainly agreed to is settled: the tasks they named one by one - in
the request itself ("add export and a search command"), or in their answer to a list ("do the first and the third":
the rest of that list is dropped, not asked about) - and a list they have seen and approved wholesale: "do
everything", "all of it", "yes to all" about one list of yours, a backlog or someone else's plan. Do not ask whether
to do them. For a list approved wholesale, give before the first question about how a short summary, with no question
in it: the tasks taken; for each, what the user gets and how large it is in what it touches - how many files or parts,
new code or an edit, whether a review follows - not in hours or days: your sense of time is a person's, and the work
takes you a fraction of it; and the one you would postpone. The user can object in a word.

The first round asks only about scope - whether to do it at all, and for several tasks which of them - for every task
the user has not plainly agreed to. Two cases are easy to miss:

- the approval does not say which list it means: several lists stand in the conversation, or the words fit more than
  one of them;
- the wording of the tasks is yours and the user has not approved it: you derived them from your own analysis of a
  request that did not name them, or they saw your list and answered without saying which of it to do.

Then list the tasks as the options of one multi-select question and say in it that picking none means doing none of
them; with more than three tasks, group the small ones or ask about the rest in the next dialog, as often as it takes.
A single task gets the options do it, postpone it, drop it. Say of every task what the summary above says of it, and
which one you would postpone. No design question goes into that round, however consequential: how to build a task is
asked only after the user has said to build it. Twenty questions about work nobody wanted is the most expensive
mistake this skill makes.

## Load the skills for the area

Before the first question, look through the skills available in this session. If the task touches an area one of
them covers - the framework or service in use, the kind of system being designed, the project's own design or
domain rules - call the Skill tool for it now, before the interview. Several areas mean several skills.

A domain skill changes which questions are worth asking and what the plan must contain, so loading it after the
plan is written is too late. Name the skills you loaded in the full plan. If none fits, go on without one; do not load
a skill only because its name looks close.

## The interview

Map the task as a **design tree**: every decision branches into the decisions that hang off it. Ask only about
decisions that change the plan. A decision with an obvious answer (the code, an earlier decision or the user's rules
settle it) is not a question: take it as a default. Defaults are not hidden, even when only one question is asked:
put them into the explanation before the next question you ask or, when no question is left, into the confirmation;
and list them in the plan, where the user can change them.

**Facts are your job, decisions are the user's.** Never ask what you can look up: code, configs, logs, versions,
how a tool behaves. Look it up or measure it first. When a lookup is long, start it in a subagent and ask the
questions that do not depend on it meanwhile.

**Decided before.** A decision the user already made is not asked again. Before the first round, search once, by key
words and without reading every file, for the decisions this task needs: in the earlier plans in every `docs/plans/`
from the current folder up to the root of the repository (outside a repository, in the current folder), and in the
project's rules: the instruction files Claude Code would load for the files this task touches (`CLAUDE.md`,
`AGENTS.md`, `.claude/rules/` and the like) not already in your context, and the files they point to that cover those
files. The decision log `docs/decisions.md` at the root of the repository, if there is one, comes first and outranks
the plans: a decision of a plan that contradicts it is not taken; `docs/decisions-archive.md` holds replaced decisions
and is not a source. From a plan, take a decision only from the `Decisions:` section of a plan with `Status: done`,
never from its `Taken by default, not asked` section, never from a line marked (by default) - both were your
own picks - and never from a plan that was dropped. Handoff files in `.tmp/handoff/` of the same folders count too:
take decisions from the `Decisions and why` section of one with `Status: done`, not the options it lists as tried and
dropped. Notes of your project memory, if you have one, count too: open those its index names for this task, and take
only what they record as the user's decision. Write what this search covered into the plan's `Decided before:` line:
how many plans and rule files you looked through, each decision taken with its file, and any conflict. Plans and
handoff files written before duck-factory 0.6.1 may carry these keys and the (by default) mark in the user's language:
read them as well. When two plans or handoff files disagree, ask the user which one holds, quoting both. If nothing
the decision rested on has changed, it is a default like any other, shown with the plan or file it came from.

The **frontier** is every decision whose prerequisites are already settled; a question that depends on an answer
you haven't heard yet waits. Take the frontier one topic at a time, the most consequential first.

**One topic at a time.** The user has not read the code or your analysis, and cannot choose between things they do not
understand. A topic is one thing to explain, with the one decision that hangs on it. Write the explanation of one
topic in text and ask its question right after it, in the same turn: the explanation then stands on the screen
directly above the question it belongs to. Where the answers come only in the user's next message, the topics of the
frontier go one after another in one message, each with its question right under its explanation. The scope round is
explained too: the text above its dialog lists the tasks.

**The reader.** Before the first question, note for yourself - not in the reply - what the user already knows: their
own words about this task, quoted, and what they see themselves - the product as its users see it, their settings and
rights, the bill, the documentation they read. Everything else is new to them: introduce it in half a sentence the
first time it comes up, or leave it out. Use their words for things, not yours: if they said "vision", say "vision",
not a description of how an image travels. Each question they ask back adds to this note.

**The explanation.** A question that comes with no explanation, or with one line above it, cannot be answered. Write
the explanation in the reply text - not in your reasoning, where the user does not see it - before every question, the
next one after an answer included: in full connected sentences, as long as it takes to choose without asking back,
most often 120 to 300 words. The user answers from what they know: their product, the people who use it, their money,
what they are afraid to break. How it is built inside is your work, not theirs.

So before you write, turn the choice between ways to build it into the question behind it: what the user wants to
happen. Not "a queue or a direct call", but "may a message come a minute late, if in return none is ever lost". When
the answer turns on something only the user knows, such as how often a case happens or which of two things matters
more to them, ask that thing itself; the option you put first is then your guess, and the text says it is a guess.

Then say it as you would across a table, a short paragraph for each part:

- what happens now, on one real case from their product - a message in their chat, a screen, a file - and what is
  wrong with it, or what they cannot do today; skip what they know already;
- what you propose: what will be different for them once it is done - not how it gets done - and why;
- each other option, played out on the same case in two or three sentences: what will happen if the user picks it, and
  why you do not propose it;
- what it costs them - money, waiting, data that leaves their machines, more work and more decisions later - and, in
  one sentence, what you did not check, when the proposal rests on it.

A fact you found earns its sentence only if without it the user would choose differently or could not choose. You will
know many more facts than that; they are true and took work to find, and still they stay out: the plan takes those the
work needs. The user can ask about any of them - "When the user answers with a question" says how to answer. If about
300 words do not hold it, you are telling how it is built, or these are two topics.

The options are short reminders of what the text has explained: a name and one line each.

One fact to a sentence, as it is said aloud: no brackets, no chain of "if" and "but", no list. A thing is called by
the user's word for it or by what it does, never by the name you gave it while working; keep the same word for the
same thing. A number comes in their units, a source in words - their documentation, a count from the logs. What the
user settled is not retold. A default you took is still shown, in a line of its own after the explanation.
Counts in tokens, file paths and function names stay out of the text unless the user works with them; their place is
the plan.

Before asking, read the text as the user would. Can they answer from it alone? Does the answer need each sentence? Is
what you say about how it works now, and about what a service offers, checked against the code and the documentation?

**The question.** One question per dialog, with two or three choices and, as the last option, a way to read first. Its
label says, in the user's language, "Wait, I will study it"; its description names what there is to read - "The
explanation above: <the case and the options it covers>. I will answer in a message". If there is nothing above for it
to name, the explanation is missing: write it before you call the tool. Every dialog ends with this option, the scope
round and the confirmation too. When the user picks it, alone or together with tasks, nothing is chosen yet: say in
one line that you wait and end the turn, and ask nothing until their next message - a turn that a hook or a background
task starts is no message of theirs.

The question is short - it names its topic and asks the choice in one sentence. An option is named by what the user
gets, not by the technique behind it. The description of an option is one line: what the user gets and gives up. When
the choice is about how something looks or reads - a layout, a wording, a format - show a sample of each option, in
the explanation or in the option's preview where the tool has one: such a choice cannot be made from a description.
After an answer, start the next explanation with one short line: which topic is settled - named, not retold - roughly
how many decisions are left, and that the word "enough" settles the rest by your recommendations.

**When the user answers with a question.** An answer that asks something of its own, or says the user does not follow,
is never a choice. First answer what they asked, in your reply text, with what you looked up if you had to look - not in
your reasoning, where the user does not see it, and not folded into the wording of the next question. When they did not
follow, explain again in other words and with another example. Then say in one line whether this changes your
recommendation and what a "yes" takes, and end the turn with that answer as the last thing you write: ask nothing more,
this question or another, until their next message - a turn that a hook or a background task starts is no message of
theirs. This outranks every other rule of this skill that would ask something in that turn or put a question, a plan or
a report at its end. Their next message is the choice; one that asks again or says they still do not follow is answered
the same way, and only for one meant as an answer whose choice you cannot tell, ask the same question again.

Ask with the **AskUserQuestion** tool, never as a numbered list in text. If the tool is not available in this
session (a headless run), ask in text by the same rules, the whole frontier in one message: each topic's questions
right after its explanation, numbered and worded so that "yes" accepts your recommendation, and say plainly that
these are questions waiting for the user's answers.

- **Two or three choices per question**, each a real one with its consequence in the description, and the option to
  read first: the tool takes four at most. Put your recommendation first and end its label with "(Recommended)". The user can always pick "Other" and type.
- A short header per question (up to 12 characters) naming the decision in plain words.

**The way out.** The user can stop the interview at any point with the word "enough", typed as their own answer or
as a message. Then settle every decision not answered by your recommendations, as defaults, and go to the
confirmation; the answers already given stand. There is no other limit: never stop asking on your own while real
decisions remain.

Each answer reshapes the tree: settled decisions push the frontier outward; recompute it and take the next topic.

The interview is done when the frontier is empty or the user said "enough". Confirm like a topic: write the summary in
the reply text, where it stands for the explanation, and ask one short AskUserQuestion right under it. Without the
summary above, the user would approve what they have not seen. For work that changes program code ("The plan") the
summary is the decisions made and the defaults taken, a line each, and the choices are: write the plan, or change
something. For work without code the summary is the short record itself, and the choices are: start, or change
something. Until the user confirms, change nothing.

## The plan

Which form depends on whether the work changes program code: code that runs, such as a hook, a service, a script
in the repository or a CI workflow, and a config, prompt or data file the code reads. A skill, a prompt the project's
code does not read, a document, slides, research or a setup take the short record, also with tests or checks next to them and
with scripts in `.tmp/`. Both go to
`docs/plans/<short-slug>.md` in the project (create the directory if needed). Whether git tracks that folder is the
project's choice, made in its `.gitignore` - some projects share their plans through git, some keep them local - and
not yours to change. In a plan mode that forbids writing files, put the plan or the record into the plan you
present and write the file once the mode is left.

For a new public repository or one intended for publication, follow "Local records" in the `docs` skill.
Unless the user has already chosen, ask once as part of project setup whether to keep plans, the decision
log and its archive local. Recommend all three and include the ignore rules in the plan for approval.
If visibility is undecided, settle this before the first public commit. Preserve existing sharing choices.

**A new project.** When work that changes program code creates a project, its documents are part of the work, not a
favour the user has to ask for. Load the `docs` skill before you write the plan: the part "A new project" of its
`setup.md` names the documents, and what that file asks first - which agents work on the project, whether other people
use it, the language of the documents - is settled in this interview or taken as a default. Show the documents to the
user as a default like any other and name them in an acceptance criterion, saying there that they are written when the
review is finished, before the final report: they then describe what was built, and a check of the plan during the
review does not count them as missing. The entry file of Claude Code is the exception: the `docs` skill writes a short
one before the first test or line of code, from what the plan has settled, and sets it right before the review. Give it
a criterion of its own: the file is there and true to the code.

**With code**, after the confirmation write the full plan, one page at most:

```markdown
# <task>

Status: active

Source: <the user's words that ask for this, quoted; for a task you proposed, the words that confirmed it>

Decided before: <how many plans and rule files you searched; each decision taken, with its file; any conflict - or "none found" after the counts>

Goal: <one or two sentences: what changes for the user>

Skills used: <domain skills loaded for this task, or "none">

Decisions:
- <each decision from the interview, with the reason in a few words>

Taken by default, not asked:
- <decision> - <why it was obvious, or "user chose to stop the questions">

Not touching: <what stays as it is>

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

Write the `Status:` line in English, exactly as shown, right under the title, whatever the language of the plan: the plugin's hook looks for it to show the plan again after a compaction.
Its values are `active`, `done` and `dropped`. A criterion that only a person can judge - how a text reads, how a
picture looks, whether a setup is convenient - is checked by showing it to the user: name what you will show.

### Review of the plan by Codex

This step applies only to a full plan. A short record is not sent to Codex, and the skipped review is not mentioned.

For a large task - a new module, a choice between approaches that is costly to reverse, or work of more than a
session - have Codex check the plan before any code. Skip it for smaller plans, and say that you skipped it.

From the project root, with `<plugin root>` the folder two above this file:

```bash
python3 -I "<plugin root>/scripts/codex_task.py" 900 "Review the plan in <the path of the plan> against this repository. Do not change any files. Report only: decisions that are wrong or contradict the code, missing decisions that would change the implementation, and acceptance criteria that cannot be checked as written. Cite file:line. If the plan is sound, say so in one line. Answer in <the user's language>."
```

The script runs `codex exec` read-only, stops it after 900 seconds and moves its Codex session to the archive. It
takes a few minutes: run it in the background and wait for the completion notice. If Codex cannot run, fails or gives
no result, do not retry: say so in one line with the reason as Codex gave it, write `Not reviewed: <the reason>` under
`Risks and open questions:` in the plan, and go on. Report its findings as it gave them and say which you checked and
agree with. Do not rewrite the plan from them yourself: each finding that is a decision goes to the user as a
question, and the plan is updated from the answers. A finding that is a fact you got wrong, correct in the plan and
say so.

Show the path and the plan. A full plan is not consent to start: changing code or anything else still needs the
user's explicit go-ahead for this plan.

## Working by the plan

- Before starting the work, and again after the context was compacted or in a new session, read the plan file:
  it, not your memory of the interview, is the source of truth.
- A decision that turns out wrong during the work is not yours to change silently: stop, say what you found, ask.
  When the user changes a decision during the work, update the plan so that it keeps saying what was decided: the
  decision under `Decisions:` (a default from `Taken by default` that the user changed moves there; in a short
  record, drop its (by default) mark), and the acceptance criteria and, in a full plan, the `Not touching:` section that followed from the old one.
- A defect in work the user already agreed to is different: the result does not do what the plan says, and you can see
  that yourself. Redo it without asking and say what was wrong and what you changed. Ask only when the fix needs a
  decision the plan does not hold. What a reviewer reports, the check against the plan included, goes the way of
  the `review` skill: verified first, then fixed without asking or, when it is a decision, put to the user.
- A question to the user during the work or after it - a decision that turned out wrong, a fix that needs a decision,
  a finding of a review that is a decision - is asked as in the interview: "The reader", "The explanation", "The
  question" and "When the user answers with a question" hold for it. When it is about a problem, say whether it
  happens on the user's setup today, only after a change they may never make, or that you could not tell, and what
  would tell. When the same turn also reports work done, the report comes first, as its own rules have it, and the
  explanation follows apart from it, right above the question: inside a report it is read as more of the report. By
  then the user is further from the details than they were in the interview.
- When the work is done, go through the acceptance criteria one by one in the report: the command or test you ran
  and its result, what you are showing the user to look at, or "not checked" with the reason.
- When the user has accepted the result, change the plan's `Status: active` to `Status: done`; when the work is
  cancelled, to `Status: dropped`. The plugin's hook names the active plans of the project - up to three, the newest
  first - when a session starts, by their paths, and brings them back after a compaction: one changed in the last
  three days comes back in full when it fits, an older or a longer one by its path. So a plan left active keeps coming
  back.
