import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, HTTPException, Request

from app.core.logger import log
from app.core.responses import APIResponse, ErrorResponse
from app.features.inference.model import load_model
from app.features.inference.schemas import PredictInput
from app.features.inference.services.predict import BusyError, Predictor


@asynccontextmanager
async def lifespan(app: FastAPI):
    device = os.getenv("INFERENCE_DEVICE", "cpu")
    model = await asyncio.to_thread(load_model, device)
    await asyncio.to_thread(model, (0.0, 0.0))
    log.info("inference_ready", model_version="linear-v1", device=device)
    predictor = app.state.predictor = Predictor(model)
    try:
        yield
    finally:
        await predictor.close()
        del app.state.predictor


router = APIRouter(lifespan=lifespan)


@router.post("/predict", status_code=200, response_model=APIResponse[float], responses={503: {"model": ErrorResponse}})
async def predict(body: PredictInput, request: Request) -> APIResponse[float]:
    predictor: Predictor = request.app.state.predictor
    try:
        return APIResponse(data=await predictor.predict(body.features))
    except (BusyError, TimeoutError) as error:
        log.warning("inference_rejected", reason=type(error).__name__)
        raise HTTPException(503, headers={"Retry-After": "1"}) from error
