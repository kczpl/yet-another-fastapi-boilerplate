from pydantic import Field

from app.core.requests import RequestSchema


class TextInput(RequestSchema):
    text: str = Field(min_length=1, max_length=10_000)
