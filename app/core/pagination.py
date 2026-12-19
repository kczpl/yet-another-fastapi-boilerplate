from datetime import UTC, datetime
from typing import Self
from uuid import UUID

from pydantic import Field, PrivateAttr, model_validator

from app.core.requests import RequestSchema


class Pagination(RequestSchema):
    # Use as `Annotated[Pagination, Query()]`. For another default page_size, subclass it:
    # a changed default changes the API for clients that omit the parameter.
    page: int = Field(1, ge=1)
    page_size: int = Field(10, ge=1, le=100)


def encode_cursor(created_at: datetime, row_id: UUID) -> str:
    stamp = created_at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    return f"{stamp}_{row_id}"


class CursorPagination(RequestSchema):
    page_size: int = Field(10, ge=1, le=100)
    after: str | None = Field(None, max_length=64, description="Pass next_cursor from the preceding response.")
    _position: tuple[datetime, UUID] | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def parse_cursor(self) -> Self:
        if self.after is not None:
            stamp, _, key = self.after.partition("_")
            if not stamp.endswith("Z"):
                raise ValueError("Expected a UTC cursor")
            self._position = datetime.fromisoformat(stamp), UUID(key)
            if encode_cursor(*self._position) != self.after:
                raise ValueError("Invalid cursor")
        return self

    @property
    def position(self) -> tuple[datetime, UUID] | None:
        return self._position
