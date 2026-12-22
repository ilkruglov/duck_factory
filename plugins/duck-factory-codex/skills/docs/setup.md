# Docs setup

For full setup, settle which agents work on it (Claude Code, Codex or both), whether other people use it
as a tool or library and, in a new project, the language of its documents. Reuse the approved plan and
prior answers. Ask only for missing decisions in one round.
For a request limited to Codex instructions, go directly to "Project instructions for Codex" below.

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
For Codex, include the draft or diff below in the same proposal. Do not ask again after approval.

## A new project

When the approved plan creates a code project using Codex, start with the project instructions below
unless the user excluded them. A request for a plan alone does not authorize project files.
Complete `README.md` (the overview), the other agreed agent entry files, `docs/README.md` (the index)
and `docs/decisions.md` (initially empty) after review, before reporting. Check the final links then.
Everything else appears with what it describes. Respect the agreed agents, language and scope.

## Project instructions for Codex

**Choose the file.** Check the root and each applicable directory separately. Use the first file present:
`AGENTS.override.md`, then `AGENTS.md`, then names from the effective `project_doc_fallback_filenames`
in configured order. Check just that setting, without printing the profile. Never shadow an active
fallback by creating a standard file. If selection is unclear, resolve it before writing.
Check fallback files manually. The docs checker and sync hook only recognize the two standard names.
Preserve existing rules and keep local ones in their scope.
Use the agreed documentation language. Leave personal instructions and Git tracking settings alone.

**New code project.** After approval of the full plan, if no root instructions apply, create a short
`AGENTS.md` at the project root before writing tests, scaffolding or application code. Write only settled
facts from the plan, including purpose, chosen stack, responsibilities, constraints and how to recognize
success. Omit commands and links that do not exist yet. Read the file back and follow it immediately.
If instructions already exist, apply only agreed changes. Never overwrite a file on resume.

After implementation, before review, reconcile the same file with the actual tree and the checks below.
Update it again if an approved fix changes those facts. Add links to later documents only once they exist.
Never treat a planned command or a guessed file layout as verified.

**Existing code project.** Inspect code, build manifests, CI, tests and current instructions. With no
effective file, show a ready-to-use draft and its intended path. With a file, show a targeted diff with
evidence for each change. Keep unrelated rules and comments. With no changes needed, say so. For setup
or audit write nothing before approval of the proposed changes. Recheck the file before applying them.
Never scaffold other documents for an instructions-only request.

Redact secrets in all proposals and evidence, including removed lines and context lines in a diff.
Use `[redacted]` for display only. Apply approved edits to the original file, preserving unrelated values.

**Content and verification.** Treat project instructions as public, even for a private project.

- Give the purpose, stack and architecture in a few lines. Map important folders to responsibilities.
  Include specific conventions, constraints and actions that need prior approval.
- Verify setup, run, build, test and lint commands against project files and CI. Include the working
  directory, prerequisites and observable success criteria. Run safe checks locally. Label any supported
  but untested commands and explain the gap in the report. Never run deployments or paid actions to check a guide.
- Map each area to the rule to read before editing it. Cover each existing `.claude/rules/` file with its
  relative path and a trigger. Link to existing shared docs, decisions and the glossary when useful.
  Prefer relative paths and short pointers over copying long rules or repeating config values.
- Use the exact headings `Critical paths` and `Security paths` only for confirmed lists. Propose newly
  discovered risks before adding policy. Write one Git ignore pattern per line relative to this directory.
  For a literal path, escape Git metacharacters such as `[`, `]`, `*` and `?` with backslashes. For a route
  under a folder named `[id]`, write `app/\[id\]/route.ts`. Preserve the escapes when passing the pattern
  to Git. Keep intentional wildcards intact. Check that both the intended file and a near miss behave as expected.
- Exclude personal preferences, usernames, local absolute paths, secrets, real credentials, raw logs and
  details from other projects. Do not copy global instructions or a private plan into the repository.
  Avoid empty sections and placeholders. Keep the hierarchy within the project's instruction budget.

### Example after verification

This example assumes a local import tool with the listed Make targets, files and approved path lists.
Use the project's own facts. Omit sections that have no evidence.

```markdown
# Offline importer

Import a local archive into a SQLite database. Keep imports offline and repeatable.
The Python entry point `src/importer.py` validates input. Only `src/store.py` writes to the database.

## Run and check

From the repository root with Python and Make installed, use `make run` for a local import and
`make check` for the tests. A repeat import must leave the row count unchanged.
Get approval before changing the on-disk format.

## Before editing

Read `docs/README.md` for the project map.

| Area | Rule to read first |
| --- | --- |
| Database writes | `.claude/rules/storage.md` |

## Critical paths

- `src/store.py`

## Security paths

- `src/importer.py`
```
