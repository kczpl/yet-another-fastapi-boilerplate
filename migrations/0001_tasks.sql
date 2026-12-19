CREATE TABLE tasks (
    id TEXT PRIMARY KEY CONSTRAINT tasks_uuid7_check CHECK (
        length(id) = 36 AND id NOT GLOB '*[^0-9a-f-]*'
        AND length(replace(id, '-', '')) = 32 AND id GLOB '????????-????-7???-[89ab]???-????????????'
    ),
    title TEXT NOT NULL CONSTRAINT tasks_title_check CHECK (length(trim(title)) BETWEEN 1 AND 200),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
) STRICT;
