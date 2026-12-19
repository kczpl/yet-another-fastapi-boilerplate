# Git workflow

- In a new project start from the project's default branch.
- In the template change shared files on `main`. Merge `main` into `sqlite` and `full` only.
  Keep storage changes on their own branch. See the maintenance guide in the template.
- Use short branches for feature work. Never rename a branch, commit or push without a request.
- Do not rewrite shared history. Check the target branch before opening a PR.
- Run `just ci` before a commit or PR. Update the documentation with the change.
- Never commit secrets, local databases, model weights, logs or `.env`.

## Commits

Use conventional commits: `<type>(<scope>): <subject>`. The types are `feat`, `fix`, `docs`,
`style`, `refactor`, `test`, `chore` (routine work and dependencies) and `ci`. The scope is
optional, for example `api`, `db`, `workers` or `ai`.

- The subject uses the imperative mood, lowercase, no period and at most 50 characters.
- Add a body only when the subject cannot carry the context. Separate it with one blank line.
- Wrap body lines at 72 characters. The body explains what changed and why.
- Bullet points use a hyphen and one space. Wrapped lines use a hanging indent.
- Write the body in ASD-STE100 (`core.md` §6).
- Commit messages carry no tool attribution or co-author trailers.
