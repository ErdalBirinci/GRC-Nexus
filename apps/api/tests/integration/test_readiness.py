import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def make_settings(database_url: str, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "app_env": AppEnvironment.TEST,
        "auth_mode": AuthMode.DISABLED,
        "database_url": database_url,
        "cors_origins": "http://allowed.example",
        "log_level": "WARNING",
        "api_docs_enabled": False,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_readiness_returns_ready_with_a_real_database(database_url: str) -> None:
    application = create_app(make_settings(database_url))
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/api/v1/health/ready")
    finally:
        await application.state.engine.dispose()

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
    assert response.headers["X-Request-ID"]


@pytest.mark.asyncio
async def test_readiness_returns_503_for_an_unreachable_database() -> None:
    settings = make_settings(
        "postgresql+asyncpg://grc_nexus:test_only_not_a_secret@127.0.0.1:1/grc_nexus_test",
        database_health_timeout_seconds=0.25,
    )
    application = create_app(settings)
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            live_response = await client.get("/api/v1/health/live")
            ready_response = await client.get("/api/v1/health/ready")
    finally:
        await application.state.engine.dispose()

    assert live_response.status_code == 200
    assert ready_response.status_code == 503
    assert ready_response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }
    assert "test_only_not_a_secret" not in ready_response.text
