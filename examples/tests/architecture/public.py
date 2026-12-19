FEATURE_ROUTES = {
    ("POST", "/api/v1/items"): "Example CRUD. Add authentication for your product.",
    ("GET", "/api/v1/items"): "Example CRUD. Add authentication for your product.",
    ("GET", "/api/v1/items/cursor"): "Cursor pagination example. Add authentication for your product.",
    ("GET", "/api/v1/items/{item_id}"): "Example CRUD. Add authentication for your product.",
    ("PATCH", "/api/v1/items/{item_id}"): "Example CRUD. Add authentication for your product.",
    ("DELETE", "/api/v1/items/{item_id}"): "Example CRUD. Add authentication for your product.",
    ("POST", "/api/v1/items/{item_id}/summarize"): "Example AI route. Add authentication for your product.",
}
# Routes that exist only with an optional extra.
AI_ROUTES = {("POST", "/api/v1/items/{item_id}/summarize")}
