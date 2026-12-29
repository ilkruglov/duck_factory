# Docs audit

Check a project's documentation against `SKILL.md` and propose fixes, file by file. Read only until the user says
yes; then fix what they accepted.

For Codex, also check the effective file against "Project instructions for Codex" in `setup.md`.
For an instructions-only audit, limit the inventory and findings to that file and the evidence it needs.
Skip unrelated memory, repository-wide checks and hook installation. Report a missing file with a proposed
draft, or stale instructions with a focused diff. Make no edits until approved.
Redact secrets throughout the report, including removed lines and context lines in any diff.

In a full audit, check whether each rule still describes the code. Preserve constraints, exceptions and
links. Size alone never justifies deletion.
Verify each reported missing pointer against the area map, including folder names followed by short
file names. Check the root README and relevant nested instructions manually too.

## 1. Run the script

The script lies two folders above this file, in the plugin's `scripts/`:

```bash
python3 -I "<plugin root>/scripts/docs_check.py" --root "<project root>"
```

It lists what needs no understanding of the text: references to missing files, plans without a Status line, with
one that is none of active, done and dropped, or left active for more than 30 days, documents of `docs/` that
`docs/README.md` does not name by a link or a path in backticks, documents and no `docs/README.md`, documents there
over 200 lines or 16 KB, rules and a `CLAUDE.md` over the same limit, rules with almost no headings, rules that the
`AGENTS.md` Codex reads (`AGENTS.override.md` when there is one) has no pointer to, that file over 32 KiB, paths of a
rule that no file matches, so that it does not load for them, rules without `paths:`, which load in every session, a
Claude Code memory index near its load limit. The records - plans, specs, reviews, archives, dated reports - are
history and are not checked for names or size. Without findings it says how many files it checked: compare that with
what the project has.

## 2. Read the project's documents

`CLAUDE.md`, `AGENTS.md` (and `AGENTS.override.md`), the list of `.claude/rules/` with sizes, `docs/README.md`,
`docs/decisions.md`, the names of everything in `docs/`, the plans in `docs/plans/` with their Status lines, and the
index of the project's Claude Code memory (`~/.claude/projects/<the project path, every non-alphanumeric character
as "-">/memory/MEMORY.md`). Sample long files by their headings, except a document you are going to propose to clean or
split: read that one whole. Do not read every record.

## 3. Find what the script cannot

- **Local records**: compare the publication choice in "Local records" of `SKILL.md` with the Git index and
  ignore rules. Flag exposed records and links that only work in the owner's copy. Report paths without excerpts.
- **Copied values**: versions, models, hardware, ports, counts written in a document. Compare each with its source
  in the code or config; two different values of one fact are a finding, and the fix is a pointer to the source.
- **Contradictions** between documents, and between a document and the code it describes.
- **Chronicles and length**: in rules, behaviour documents and entry files, what "Keeping a document short" of
  `SKILL.md` says goes, statements about code that is gone first; and how a document over the limit splits by the code.
- **Kinds**: a kind from the table of `SKILL.md` in two places, a kind missing where the project needs it (a
  deploy without a runbook), records mixed with current documents and not named as records in the index.
- **Entry points**: what each agent the project uses reads by itself (`SKILL.md`), and whether it points to what
  exists.
- **Project skills**: where the project uses both agents, a skill of `.claude/skills/` that `.agents/skills/` lacks,
  and one that differs between the two. Compare the two: an old copy with nothing meant for Codex in it is replaced by
  the current skill, a Codex version stays; name what differs before you propose either. Not a finding: a skill with
  `disable-model-invocation: true`, one Codex already lists under the same name from elsewhere, and one whose copy the
  user did not want.
- **Plans**: an active plan whose work is already in the code.
- **Memory**: count the entries by `type:` (`user`, `feedback`, `project`, `reference`); name the stale ones - task
  lists (`todo_*`) and session logs (`session_*`) older than a month, entries that contradict the code. Propose to
  close only those; do not read or judge every entry.

## 4. Report

One section per file: what is wrong, the evidence (`file:line`, the source it contradicts), the proposed fix -
correct, move, point to the source, delete. Most damaging first. For a document to clean or split, show a list before
any edit: what goes, what moves where, what you doubt - and for each new rule its `paths:`. Then numbered questions, so
that one yes cannot answer two. Change nothing yet.

## 5. After the user's yes

Fix one file at a time, checking each fact against the code before writing it; run the script again at the end. After
cleaning or splitting a document go through its old text once more: every prohibition, trap and accepted limit in it is
in the new text or on the list the user approved, and the rule that holds it loads with every file it is about.

Then offer, once, a check on every commit: copy `docs_check.py` into the project at a path the user approves (for
example `tools/docs_check.py`) and run `python3 -I tools/docs_check.py --root . --strict --staged` before each commit,
the way the project already runs its hooks; a non-zero exit must stop the commit. Show the change before writing it,
and check it after: stage a link to a missing file in `CLAUDE.md`, such as `[test](missing.md)`, and run the hook -
it must stop with `refers to missing.md`, and without it a commit must pass. Remove the test link. `--staged` keeps only the findings about
what the commit adds, changes or deletes, so an old problem elsewhere does not block it. Its limits: it reads the
files on disk, not what is staged, and a commit that only deletes a file can pass where the full audit finds what it
broke. The length of a document and too few headings are a warning there: it is printed as a `warning:` and does not stop
the commit; an `AGENTS.md` over 32 KiB does. Check that the project's runner shows the output of a check that passed -
the pre-commit framework does so only with `verbose: true` - or nobody sees the warning.
