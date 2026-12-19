from httpx import AsyncClient

from app.main import api


async def test_probes_are_outside_openapi_and_available(client: AsyncClient):
    for path in ("/up", "/ready"):
        assert (await client.get(path)).text == "OK"
        assert path not in api.openapi()["paths"]
