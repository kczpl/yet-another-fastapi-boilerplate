FEATURE_ROUTES: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/tasks"): "Local SQLite write example.",
    ("GET", "/api/v1/tasks"): "Local SQLite list example.",
    ("GET", "/api/v1/tasks/{task_id}"): "Local SQLite read example.",
}
AI_ROUTES: set[tuple[str, str]] = set()
