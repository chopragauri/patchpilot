from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from patchpilot.api.main import create_app
from patchpilot.config import Settings


@pytest.fixture
async def client(tmp_path: object) -> AsyncIterator[AsyncClient]:
    from pathlib import Path

    database = Path(str(tmp_path)) / "health.db"
    settings = Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{database}",
        checkpoint_database_url="postgresql://unused",
        dev_auth_secret="test-secret",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


async def test_health_reports_database_ok(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_reports_degraded_when_database_is_down() -> None:
    settings = Settings(
        environment="test",
        database_url="postgresql+asyncpg://patchpilot:patchpilot@127.0.0.1:1/patchpilot",
        checkpoint_database_url="postgresql://unused",
        dev_auth_secret="test-secret",
    )
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"] == "unavailable"
    assert "patchpilot" not in response.text
