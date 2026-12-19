# Maintain the templates

Change shared code on main. Run `just ci` before each commit. Merge main into sqlite and full.
Keep storage, dependencies and migrations on their branch. Run `uv lock` after dependency changes.

- `just core-check` compares the shared paths in maintenance/check.sh with main. Pass a branch
  to check its commit. Branches may add files. Include new shared directories in the check.
- `just templates` checks ancestry and shared files, then runs setup and CI on six fresh exports.
  Fetch all branches first. Local branches take precedence over origin. Full requires Docker.
- `just bench` measures one isolated runtime install without development packages or extras.
  Startup ends at the first successful `/up`. After 100 warmup calls, it measures 2,000 serial
  ASGI calls, peak process RSS and installed packages. Repeat on the same host. This excludes
  sockets, database queries and model work. See [performance](performance.md).

## Run the example for the current branch

Examples use the same paths as the application. Apply them only to a new disposable export.
They replace router and registration files. Include tests and migrations with the example.

```bash
set -euo pipefail
mkdir ../demo
git archive HEAD | tar -x -C ../demo
git archive HEAD:examples | tar -x -C ../demo
cd ../demo
git init -b main
just setup
just ci
```

Follow the quickstart in the exported README.md to serve the example.
For a project without examples, follow [new project](new-project.md).
