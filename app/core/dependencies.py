from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db

# Only HTTP handlers need FastAPI. Keep the session factory usable by workers on its own.
AsyncDb = Annotated[AsyncSession, Depends(get_db)]
