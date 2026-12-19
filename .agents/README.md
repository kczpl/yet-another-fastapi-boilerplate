# Agent map

Start at [AGENTS.md](../AGENTS.md). Use one source for every coding tool.

- `rules/core.md` and `rules/git.md` apply to all tasks.
- `rules/backend/` holds short rules for matching files. The `paths:` list is the only map.
  Run `just rules <files>` with production files and tests before an edit.
- `references/` holds procedures. Read only the one that matches the task.
- `guidance.py` checks paths, links, recipes and the 100-line rule limit. Run `just agents-check`.
- `temp/` is for local scratch work. Keep reports and personal tool settings out of Git.

For recurring corrections use [gates](references/gates.md). Put exceptions in the rule and
cover them with a test. Keep one `AGENTS.md`. Do not add a tool-specific copy.
