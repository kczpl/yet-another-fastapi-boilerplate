from fastapi import APIRouter

from app.features.example import routes

API_V1_PREFIX = "/api/v1"
api_v1_router = APIRouter()
api_v1_router.include_router(routes.router)
