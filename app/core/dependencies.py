from typing import Annotated

from fastapi import Depends
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ApiConfig
from app.core.db import get_db


class WebConfig(ApiConfig):
    READY_TIMEOUT: float = Field(default=1, gt=0)


api_config = WebConfig()

# Only HTTP handlers need FastAPI. Keep the session factory usable by workers on its own.
AsyncDb = Annotated[AsyncSession, Depends(get_db, scope="function")]
