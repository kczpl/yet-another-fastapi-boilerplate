# Start a standalone project

Choose the branch from AGENTS.md. Use a clean clone of that branch. Replace `main`, `orders`
and the destination with the values for this task. Run in Bash and stop on the first failure.

```bash
set -euo pipefail
git clone --branch main --single-branch https://github.com/kczpl/yet-another-fastapi-boilerplate.git template
mkdir orders
git -C template archive HEAD | tar -x -C orders
cd orders
# Keep the default branch updates for the standalone project.
sed '/^  # Template branches only/,$d' .github/dependabot.yml > .github/project.yml
mv .github/project.yml .github/dependabot.yml
git init -b main
just setup
```

Use a new directory outside the clone. Never extract into an existing project. Git exports
committed files and omits the examples, maintenance tools and template history.

Read the new AGENTS.md. Run `just rules` with the target files. Set the project name in
`pyproject.toml`, the API title in `app/core/http.py` and the headings in README.md and
AGENTS.md. Remove the template selection instructions. Run `uv lock`, `just setup` and `just ci`.

On `full`, select the Compose packages with `APP_EXTRA` in `.env.example` and `.env`. The default
is `ai`. Use `APP_EXTRA=workers` for Celery without AI. Use an empty `APP_EXTRA=` for an API with
PostgreSQL only: this image cannot queue tasks or start the workers profile. A production build does
not read this value. Pass `--build-arg APP_EXTRA=ai` or `workers` to `docker build`.

Follow the branch quickstart and check `/up` and `/ready`. Stop the test server.
Add the first feature. Keep the new repository without a remote until the user specifies one.
