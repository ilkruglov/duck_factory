# Docs setup

Create the layers of `SKILL.md` in a project. Ask first, in one round: which agents work on it - Claude Code, Codex
or both - whether other people use it as a tool or library, and, in a new project, the language of its documents. The
answers decide the entry files, the overview and the language. A request about `CLAUDE.md` alone asks none of this:
go to "The project's `CLAUDE.md`" below.

For full setup, use "Local records" in `SKILL.md`. Reuse any prior choice. If publication is planned or the
repository is public, include the proposed exclusions in the same approval as the setup. Do not ask again
when the plan already covers them. Keep local records out of the entry files and check the public snapshot.

## A project with code already

1. **Inventory, read only.** The top folders and their sizes; what exists of `CLAUDE.md`, `AGENTS.md`,
   `.claude/rules/`, `docs/`, plans; the index of the project's memory; the last fifty commit subjects.
2. **Areas.** Group the code into areas by folders and imports. An area gets a rule only when there is something
   to say: an invariant, a trap, a non-obvious why. Not every folder. An area too large for one short rule gets one
   per topic, as "Keeping a document short" of `SKILL.md` says.
3. **Draft each kind from its source, never from what you assume.**
   - commands: `package.json`, `Makefile`, `pyproject.toml`, the CI workflows;
   - the map of where things are, the architecture: the code and its imports;
   - behaviour: the code, its tests, the user-facing texts;
   - contracts: schemas, types, API definitions - point to them;
   - traps: the project's memory entries of `type: project`, bug reports, commits that fix something;
   - decisions: the decisions of closed plans that meet the three tests of `SKILL.md`, and commit messages;
   - glossary: the names used in the code and the documents.

   Check every fact against the code right before writing it down.
4. **Proposal before writing.** The list of files to create or change, one line each: what it will hold, about how
   long, from which sources. The user edits the list; write nothing before their yes.
5. **Write one kind at a time** and show each. The entry files come last, pointing to what now exists, as "What
   each agent reads by itself" of `SKILL.md` says.
6. **Checks.** Offer the commit check of `audit.md`, step 5.

Old records stay where they are; the index names their folder as records.

## A new project

When the approved plan creates a code project that Claude Code works on, write its `CLAUDE.md` first, as "The
project's `CLAUDE.md`" below says. Create the other documents when the review is finished, before the final report:
`README.md` (the overview), the other entry files of the agents in use with the commands and pointers,
`docs/README.md` as the index, and `docs/decisions.md`, empty, for the decisions to come. Everything else appears
together with what it describes, by the table "When to update" of `SKILL.md`.

## The project's `CLAUDE.md`

The file Claude Code loads at the start of every session: short, true and checked. The built-in `/init` drafts one
from the code; this part holds for a file `/init` made as well.

**Which file.** `CLAUDE.md` at the root of the project, or the `.claude/CLAUDE.md` the project already keeps; a folder's
own `CLAUDE.md` holds only what is true for that folder. Where the project has only an `AGENTS.md` - Claude Code then
loads that one - do not create `CLAUDE.md` beside it without asking: once a `CLAUDE.md` is there, Claude Code stops
loading that `AGENTS.md`. Say what you found and propose a `CLAUDE.md` that keeps those instructions - a first line
`@AGENTS.md`, or their rules carried over - in every folder that has an `AGENTS.md` of its own. Do not touch the
personal `~/.claude/CLAUDE.md` or a `CLAUDE.local.md`, and do not change which files git tracks. Write in the language
of the project's documents.

**A new code project.** After the user's go-ahead for the plan, when no `CLAUDE.md` applies, write a short one at the
root before the first test or line of code - unless the plan says not to. Only what the plan has settled: what the
project is for, the stack chosen, which part is responsible for what, the limits, how to tell that it works. No
command and no link that does not exist yet. Read it back and work by it. When a file is already there, apply only
the changes agreed; on a resume never write it over. After the code, before the review, set it right by the tree as
it is and by the checks below, and again when an agreed fix changes one of these facts; a link to a later document
goes in once that document exists. A command the plan only planned and a layout you only guessed are not checked.

**A project with code already.** On a request to set up its `CLAUDE.md` or bring it up to date: read the code, the build
files, the CI, the tests and the instructions it has. With no file, show a draft ready to use and the path it will have;
with a file, a diff of only what has to change, each change with its evidence - the other rules and comments stay; with
nothing to change, say so. Write nothing before the user's yes to what you showed, and look at the file again right
before you apply it. A request about `CLAUDE.md` alone starts no other document. In a full setup this draft or diff is
part of the proposal of step 4 - a line in its list is not enough for this file - and it names the documents this setup
will create as they will be.

**What it holds, and how each part is checked.** Treat the file as public, even in a private project.

- The purpose, the stack and the architecture in a few lines; the important folders, each with what it is responsible
  for; the conventions and limits of this project, and the actions that need the user's yes first.
- The commands to set up, run, build, test and lint, checked against the project's files and its CI, each with the
  folder to run them from, what must be installed, and what success looks like. Run the safe ones here; mark a command
  the project supports but you did not run, and say why in the report. Never deploy or spend money to check a guide.
- Pointers to `docs/README.md`, shared decisions and the glossary where they exist: a short pointer with when to read it,
  not a copy of a long rule or of a config value. No list of the `.claude/rules/` files: Claude Code loads a rule by
  its `paths:`.
- `Critical paths` and `Security paths` - these exact headings, and only for lists the user confirmed: propose a risk
  you found before you add it. One pattern a line, as in a `.gitignore`, relative to the folder the file speaks for -
  the project root for a root `CLAUDE.md` and for `.claude/CLAUDE.md`; a literal path with `[`, `]`, `*` or `?` in it
  takes backslashes - `app/\[id\]/route.ts` - and a wildcard you mean stays as it is. Check that the pattern takes the
  file you mean and lets a near miss go.
- Not in it: personal preferences, user names, absolute paths of this machine, secrets and real credentials, raw logs,
  details of other projects, a copy of the personal instructions or of a private plan, empty sections and
  placeholders.

In everything you show - a draft, a diff with its removed and context lines, the evidence - put `[redacted]` in place
of a secret, a user name or an absolute path of this machine; the approved edit goes to the file itself and leaves the
other values as they are.

### An example, after its checks

A local import tool with these Make targets, files and confirmed lists of paths. Use the project's own facts, and
leave out a section there is no evidence for.

```markdown
# Offline importer

Imports a local archive into a SQLite database. Imports stay offline and can be repeated.
The entry point `src/importer.py` validates the input. Only `src/store.py` writes to the database.

## Run and check

From the repository root, with Python and Make installed: `make run` for a local import, `make check` for the tests.
A repeated import leaves the number of rows as it was.
Ask before changing the format on disk.

## Before editing

`docs/README.md` is the map of the documents.

## Critical paths

- `src/store.py`

## Security paths

- `src/importer.py`
```
