from fastapi import APIRouter

from app.features.example import routes
from app.features.inference import routes as inference

API_V1_PREFIX = "/api/v1"
api_v1_router = APIRouter()
api_v1_router.include_router(routes.router)
api_v1_router.include_router(inference.router)
