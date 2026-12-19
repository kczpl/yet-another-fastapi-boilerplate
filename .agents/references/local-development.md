# Local development

Run `just setup` in a fresh checkout. It installs the lock, creates `.env` and allocates an
API port per worktree. Read `just urls`. If a port is busy stop this server and run
`just reassign-ports`. Keep JSON arrays in `.env` in single quotes.

Run `just migrate` on the local database. Use `just app` in a terminal and probe `/up` and `/ready` from another. Stop with Ctrl+C.
Use `just test tests/core -q` for a small check. Use `just ci` before delivery.
Local logs go to `.logs/api.jsonl`. Each server start resets the file.
Read [observability](observability.md) to trace an error.
