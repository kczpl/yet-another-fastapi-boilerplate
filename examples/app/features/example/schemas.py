from typing import Annotated

from pydantic import Field, StringConstraints

from app.core.requests import RequestSchema


class TaskInput(RequestSchema):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TaskListParams(RequestSchema):
    limit: int = Field(default=10, ge=1, le=100)
