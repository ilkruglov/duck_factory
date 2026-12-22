---
name: docs
description: Use when a change alters behaviour, a command or a structure that a project document describes; before editing CLAUDE.md, AGENTS.md, a .claude/rules file or anything in docs/; when closing a plan; when a plan creates a new project. Also on request - "audit" checks a project's documentation and proposes fixes, "setup" creates its layers in a project with or without docs. Says which document holds which kind of fact and when to update it. Not for code comments or for text the user dictates word for word.
argument-hint: "audit | setup"
---

# Docs

Keep a project's documentation where an agent and a person will look for it, and true. The code and the tests are the
truth about what the program does; a document says what the code cannot: why, the contract between parts, how to run
and check it, what words mean. The project's own rules win over this skill, and what git tracks is the project's
choice. Never change tracking on your own and never edit `.gitignore` without approval.

On request: for an **audit** read `audit.md` next to this file and follow it; for **setup** read `setup.md`.
A new project whose plan names its documents: read `setup.md` - its part "A new project" says what to create, and what
it asks first the plan has settled.

## The project's `CLAUDE.md`

For a request about `CLAUDE.md`, read "The project's `CLAUDE.md`" in `setup.md`: follow it at the start of an approved
new project and again before its review; for a project with code, show a draft or a diff first. A request about that
file alone starts no wider setup. After a compaction read that part again when it is not in your context.

Keep the file true when a command, a limit or the map of the code changes. When the same mistake comes back and a
rule of the project would have prevented it, propose a short rule with the evidence. Ask before you add a limit or
name a critical or a security path. Personal preferences stay out of project files.

## Local records

For a public repository or one intended for publication, propose keeping plans, the decision log and its
archive local by default. Follow an explicit project choice, including when a team shares records in Git.
Keep private projects' existing policy. If visibility is unknown, keep records out of the proposed commit
until the choice is clear. Creating a record does not authorize publishing it.

With approval, add missing patterns `/docs/plans/`, `/docs/decisions.md` and `/docs/decisions-archive.md` to the
root `.gitignore` before staging. Verify each with `git check-ignore` and check the index with `git ls-files`.
Ignore patterns do not protect files already tracked. Report those paths and get explicit approval before
untracking them. Preserve local copies. Removing them from the current tree leaves history intact.

Keep writing local decisions on plan closure. In published documents and agent instructions, do not link to
local records or copy their contents. In `docs/README.md` name the optional local log as `decisions.md` in
backticks. Check links against the files in a fresh clone. Document public architecture separately, without
private rationale or references to local plans.

## Where each kind of fact lives

| Kind | What it holds | Where |
|---|---|---|
| Overview | what the project is, for whom, how to start in a minute; for a tool or library others use, also a quick start for each way of use and every public part (skill, command, option, hook) with one line each | `README.md` |
| Architecture | the parts, how data flows between them, their borders, who depends on whom | `docs/architecture.md` |
| Behaviour | what the product does as its user sees it: scenarios, rules, limits, texts | `docs/behavior/<topic>.md` |
| Contracts | APIs, data formats, the database schema, events between parts | beside the code (schemas, types), indexed in `docs/contracts.md` |
| Glossary | the project's own terms, one word for one thing, with the words to avoid | `docs/glossary.md` |
| Area rules | the invariants, traps and non-obvious "why" of one area of the code, as it is now | `.claude/rules/<area>.md` with `paths:` |
| Development | build, test and run commands, the limits of changes, a map of where things are | `CLAUDE.md`, `AGENTS.md` |
| Operations | deploy, rollback, monitoring, incident steps | `docs/runbooks/<task>.md` |
| Decisions | important decisions in force, each with its date and why | `docs/decisions.md`; replaced ones in `docs/decisions-archive.md` |
| Tasks | open work | the project's issue tracker, or its task files |
| History | plans, specs, reviews, bug reports: records of how the work went, not a description of now | `docs/plans/`, and record folders the index names |
| Personal | the user's preferences and corrections on how to work | the agent's memory |

`docs/README.md` is the index: one line per document, naming each by a link or its path in backticks and saying what
it holds and when to read it; a folder of records may be named as a whole. Create a kind only when there is something
to say: an empty architecture file is noise.

## What each agent reads by itself

- **Claude Code** loads `CLAUDE.md` (also `.claude/CLAUDE.md` and the personal one) and the memory index at the start,
  and a rule from `.claude/rules/` when it touches a file its `paths:` cover. `CLAUDE.md` points to `docs/README.md`,
  shared decisions and the glossary; it needs no list of rules. With no `CLAUDE.md` and no `CLAUDE.local.md` in the
  working folder or above it, Claude Code by default loads the project's `AGENTS.md` in their place.
- **Codex** loads `AGENTS.md` from the repository root down to its working folder (`AGENTS.override.md` in place of
  it where there is one) and the personal one, at most 32 KiB by default, and nothing else. `AGENTS.md` points to
  the same documents and has a table "area of the code -> rule to read before working there" covering every rule;
  without it Codex never sees the rules.
- **Project skills.** Claude Code reads `.claude/skills/`. Codex does not: it looks in `.agents/skills/`. A skill for
  both lives in `.claude/skills/<name>/`, the main folder, and the duck-factory plugins keep a copy of it for Codex in
  `.agents/skills/<name>/`, updated when a turn ends. Edit the main folder, not the copy; where git tracks both, make
  the same edit in both before a commit, since the hook runs after the turn. Never a link: a session that is already
  open does not notice an edit behind one. A skill for Codex alone lives only in `.agents/skills/`; its own version of
  a shared skill is a copy edited there. The plugins leave both alone.
- People keep `CLAUDE.md` and `AGENTS.md` differently: carry a change into the other in its own style, do not copy.

## When to update

In the same change as the code, after checking the document against the code:

| What changed | What to update |
|---|---|
| behaviour or contract of a part | its area rule or behaviour document, its contract |
| a build, test, run or deploy command | `CLAUDE.md` and `AGENTS.md`; the runbook |
| a new area of the code with something to say about it | a new rule with `paths:`, a row in the `AGENTS.md` table, a line in `docs/README.md` |
| a plan closed | important decisions into `docs/decisions.md` (below) |
| a deploy, a version, hardware, a config value | nothing: documents name where the value lives, not the value |
| a trap found (a bug, an incident) | the traps of the area rule; the story into the plan or the decision |
| code removed or moved | references to it |
| a new term, or one used in two senses | the glossary |

## Rules for every document

- **One fact, one home.** Every other place links there, saying what the target holds and when to read it. A value
  the code, a config or `--help` holds - a version, a model, a port, a list, a count - is not copied or retold: name
  the file and the key where it lives (`WEIGHTS_PATH` in `Dockerfile`).
- **Now, not a chronicle.** A rule or a behaviour document says how things are, under headings; dates and "it was,
  then it became" go to the decision or the plan.
- **Stale is fixed or deleted**, never marked "outdated".
- **Language.** Write in the language the project's documents already use; file names, the whole `Status:` line and
  the keys of plans and handoff files stay in English, and the text of plans and handoff files is in the user's
  language.
- **A document found wrong during other work**: in the report say what is wrong and the fix, with the source; edit
  it after the user's yes.

## Decisions

A decision goes into `docs/decisions.md` only when it meets all three: hard to reverse, surprising without context,
the result of a real trade-off. Usually a plan has none or one. Yes: "the only image provider is fal", "a person's
own words outrank what others say about them". No: "1.5K images at $0.03" (one config line), "drafts in 480p" (no
real choice), "the test must fail on the bug itself" (a rule of work, for a skill or the rules).

When a plan is closed, decide which of its decisions qualify, add them - date, decision, why, link to the plan - and
name in your report what you added; the user does not decide each one. When a new decision replaces one in force,
write the new entry with what was before and why it changed, and move the old entry to `docs/decisions-archive.md`
with the date it ended and a link to the new one: nothing is deleted.

## Memory

A fact about the project goes to the project's documents, where every agent and person sees it; memory keeps only
the user's preferences and corrections, and at most a pointer to the document. When you open a memory entry about
the project during your work, check it against the code and propose to move it into its document or delete it if it
is stale; do it after the user's yes. Leave entries about the user and their feedback alone, and never touch the
memory of another agent.

Open work goes to the project's tasks, not to memory.
