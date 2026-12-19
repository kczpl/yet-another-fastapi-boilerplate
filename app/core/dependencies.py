from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ApiConfig
from app.core.db import get_db

api_config = ApiConfig()

# Only HTTP handlers need FastAPI. Keep the session factory usable by workers on its own.
AsyncDb = Annotated[AsyncSession, Depends(get_db, scope="function")]
