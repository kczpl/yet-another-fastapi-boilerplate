import asyncio
from threading import Event

import pytest
from httpx import AsyncClient

from app.features.inference.model import Features
from app.features.inference.routes import router
from app.features.inference.services.predict import BusyError, Predictor
from app.main import api

PATH = "/api/v1/predict"


async def test_warm_model_validates_and_scores_two_features(client: AsyncClient):
    async with router.lifespan_context(api):
        invalid = await client.post(PATH, json={"features": [0.0, 2.0]})
        assert invalid.status_code == 422
        result = await client.post(PATH, json={"features": [1.0, 0.0]})
        assert result.status_code == 200
        assert result.json()["data"] == pytest.approx(0.88079708)
        predictor = api.state.predictor
    with pytest.raises(BusyError):
        await predictor.predict((0.0, 0.0))


async def test_cancelled_request_keeps_its_slot_and_waiters_can_leave(client: AsyncClient, monkeypatch):
    started = asyncio.Event()
    release = Event()
    loop = asyncio.get_running_loop()
    calls = []

    def blocked(features: Features) -> float:
        calls.append(features)
        loop.call_soon_threadsafe(started.set)
        assert release.wait(timeout=5)
        return features[0]

    predictor = Predictor(blocked)
    monkeypatch.setattr(api.state, "predictor", predictor, raising=False)
    running = asyncio.create_task(predictor.predict((1.0, 0.0)))
    try:
        await asyncio.wait_for(started.wait(), timeout=3)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        waiting = asyncio.create_task(predictor.predict((0.2, 0.0)), eager_start=True)
        leaving = asyncio.create_task(predictor.predict((0.3, 0.0)), eager_start=True)
        rejected = await client.post(PATH, json={"features": [0.4, 0.0]})
        assert rejected.status_code == 503
        assert rejected.json()["error"] == "api.general.service_unavailable"
        assert rejected.headers["Retry-After"] == "1"
        leaving.cancel()
        with pytest.raises(asyncio.CancelledError):
            await leaving
        replacement = asyncio.create_task(predictor.predict((0.5, 0.0)), eager_start=True)
    finally:
        release.set()
    assert await waiting == 0.2
    assert await replacement == 0.5
    assert calls == [(1.0, 0.0), (0.2, 0.0), (0.5, 0.0)]


async def test_deadlines_do_not_release_the_device_before_shutdown():
    release = Event()
    calls = []

    def blocked(features: Features) -> float:
        calls.append(features)
        assert release.wait(timeout=5)
        return 0.0

    predictor = Predictor(blocked, compute_timeout=0, queue_timeout=0)
    try:
        with pytest.raises(TimeoutError):
            await predictor.predict((0.0, 0.0))
        with pytest.raises(TimeoutError):
            await predictor.predict((1.0, 0.0))
        closing = asyncio.create_task(predictor.close(), eager_start=True)
        assert not closing.done()
    finally:
        release.set()
    await closing
    assert calls == [(0.0, 0.0)]


async def test_model_failure_releases_the_slot():
    def model(features: Features) -> float:
        if features[0] == 0:
            raise RuntimeError("model failed")
        return 0.5

    predictor = Predictor(model)
    with pytest.raises(RuntimeError, match="model failed"):
        await predictor.predict((0.0, 0.0))
    assert await predictor.predict((1.0, 0.0)) == 0.5
