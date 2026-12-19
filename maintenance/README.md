# Maintain the three templates

Change shared files on main first. Commit after `just ci`. Merge main into sqlite and full.
Keep each application lock, dependencies, storage and bootstrap on that branch. Resolve
pyproject changes first. Regenerate the lock with `uv lock`. Never merge storage into main.

- `just core-check` compares this checkout with main. `just core-check sqlite` checks a named
  branch. New files on main are shared unless listed in `maintenance/check.sh`.
- `just templates` uses committed local branches, then origin as a fallback. Fetch all three
  refs in a shallow or single-branch clone first. It verifies ancestry and shared files,
  runs setup and CI in temporary repos and checks a new project from each. Full needs Docker. The source and export use separate temporary stacks in sequence.
- `just new orders ../orders` uses git archive HEAD. The templates keep runnable examples.
  The command removes them from the export. Keep the explicit demo bounds in full.
  Test the command after changing an example, migration or template documentation.
- `just bench --image --check` measures a fresh runtime install without extras, then the
  development test suite and the runtime image. Omit --image to skip Docker on main or sqlite.
  Set limits in `maintenance/limits.toml` from repeated local runs. They apply only with --check.
  Use these checks on a comparable host. CI covers correctness independently of machine speed.

Import and startup times start just before importing the application. Startup ends at the
first successful /up after lifespan startup. Three fresh processes each warm up 100 requests
and measure 2,000 sequential ASGI calls to /up. Report medians and peak process RSS.
This excludes sockets, clients, SQL and model work. Test time includes the just recipe.
The image size comes from Docker. Use actual endpoints to size a deployment.
