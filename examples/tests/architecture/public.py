FEATURE_ROUTES: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/words"): "Public word counter example.",
    ("POST", "/api/v1/predict"): "Local inference demo with fixed weights and bounded input.",
}
AI_ROUTES: set[tuple[str, str]] = set()
