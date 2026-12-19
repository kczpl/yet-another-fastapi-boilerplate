from typing import Annotated

from pydantic import Field

from app.core.requests import RequestSchema

type Feature = Annotated[float, Field(strict=True, ge=-1, le=1)]


class PredictInput(RequestSchema):
    features: tuple[Feature, Feature]
