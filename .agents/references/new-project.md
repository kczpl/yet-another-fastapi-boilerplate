# Start a standalone project

Use the user’s branch or the selection table in AGENTS.md. Obtain a project name and a
destination from the task. Use a lowercase name with digits and hyphens. Check that the
destination is empty or absent. Never replace a project or delete a deployed migration.

1. Use a clean checkout of the chosen branch or clone it in a temporary directory with `git clone --branch main --single-branch https://github.com/kczpl/yet-another-fastapi-boilerplate.git`.
   Replace `main` with the selected branch. For unpublished branches use the local repository path as the source. Check `git branch --show-current`.
2. From that clone run `just new orders /absolute/path/to/orders`. The command exports the
   committed tree with `git archive`, removes the demo, sets the name, initializes a new repo
   and runs setup and CI. Local environment files, logs, databases and Git history stay out of the export.
3. In the new project read AGENTS.md and README.md. Check `git remote -v` is empty.
   Start the server as documented, read `just urls` and check `/up` and `/ready`.
   Stop the test server. Add the first feature and run `just ci`. Commit only when requested.

If the command fails inspect the error and the new directory. Never retry into a nonempty directory.
