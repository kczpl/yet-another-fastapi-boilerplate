from typing import Any

from pydantic import BaseModel


class APIResponse[T](BaseModel):
    message: str | None = None
    data: T | None = None


class ErrorResponse(BaseModel):
    error: str
    data: dict[str, object]


class FieldError(BaseModel):
    field: str
    message: str
    type: str


class ValidationData(BaseModel):
    details: list[FieldError]


class ValidationResponse(BaseModel):
    error: str
    data: ValidationData


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    **{code: {"model": ErrorResponse} for code in (400, 403, 404, 405, 413, 429, 500)},
    422: {"model": ValidationResponse},
}


# Map short keys → i18n message keys. Routes own the API envelope and reference
# MESSAGES["..."] so the wire format stays consistent and translatable.
MESSAGES = {
    "success": "api.general.success",
    "created": "api.general.created",
    "deleted": "api.general.deleted",
}
