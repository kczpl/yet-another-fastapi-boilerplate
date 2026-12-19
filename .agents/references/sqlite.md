# SQLite operations

Keep SQLITE_PATH on a local disk. The default is data/app.sqlite3. One process is enough
for small services. WAL allows readers during writes. SQLite serializes writers.
SQLITE_BUSY_MS sets the wait per connection. Move to PostgreSQL for concurrent writers
across hosts. SQL metrics exclude connection, BEGIN and COMMIT times.

- Add sequential files under `migrations/`. Start at 0001_name.sql and increment by one.
  Keep transaction control out of SQL files. The runner takes BEGIN IMMEDIATE and applies
  all pending files and the checksum records atomically. Never edit an applied file.
- Run `just migrate` before starting the service. Missing files leave /ready unavailable.
  Tests use a fresh path under pytest temporary storage.
- Run `just backup backups/snapshot.sqlite3` to make a new snapshot including WAL changes.
  Protect backups like application data. Copy completed snapshots off the host.
- Run `just restore backups/snapshot.sqlite3 data/recovery.sqlite3` to verify a snapshot
  and restore to a fresh file. The optional target defaults to SQLITE_PATH. An existing
  target or sidecar stops the operation. Stop the service before switching the path.
  Keep the old file. Check migrations and application reads before redirecting traffic.

Reference [Python sqlite3](https://docs.python.org/3.14/library/sqlite3.html).
