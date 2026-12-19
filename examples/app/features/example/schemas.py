from typing import Annotated

from pydantic import StringConstraints

from app.core.requests import RequestSchema


class TaskInput(RequestSchema):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
