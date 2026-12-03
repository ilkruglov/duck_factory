# Docs setup

Create the layers of `SKILL.md` in a project. Ask first, in one round: which agents work on it - Claude Code, Codex
or both - whether other people use it as a tool or library, and, in a new project, the language of its documents. The
answers decide the entry files, the overview and the language.

## A project with code already

1. **Inventory, read only.** The top folders and their sizes; what exists of `CLAUDE.md`, `AGENTS.md`,
   `.claude/rules/`, `docs/`, plans; the index of the project's memory; the last fifty commit subjects.
2. **Areas.** Group the code into areas by folders and imports. An area gets a rule only when there is something
   to say: an invariant, a trap, a non-obvious why. Not every folder.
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

Create `README.md` (the overview), the entry files of the agents in use with the commands and pointers,
`docs/README.md` as the index, and `docs/decisions.md`, empty, for the decisions to come. Everything else appears
together with what it describes, by the table "When to update" of `SKILL.md`.
