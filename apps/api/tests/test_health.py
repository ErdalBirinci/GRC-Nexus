import re
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_liveness_returns_service_metadata(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "GRC Nexus API",
        "version": "0.1.0",
    }
    assert re.fullmatch(r"[a-f0-9]{32}", response.headers["X-Request-ID"])
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.asyncio
async def test_readiness_returns_ready_when_database_check_passes(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    checker = AsyncMock(return_value=True)
    app.state.database_health_checker = checker

    response = await client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
    checker.assert_awaited_once()


@pytest.mark.asyncio
async def test_readiness_returns_503_without_leaking_errors(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    app.state.database_health_checker = AsyncMock(return_value=False)

    response = await client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }
    assert "error" not in response.json()
    assert response.headers["X-Request-ID"]


@pytest.mark.asyncio
async def test_openapi_schema_lists_health_endpoints(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "GRC Nexus API"
    assert schema["info"]["version"] == "0.1.0"
    assert "/api/v1/health/live" in schema["paths"]
    assert "/api/v1/health/ready" in schema["paths"]
    assert "503" in schema["paths"]["/api/v1/health/ready"]["get"]["responses"]


@pytest.mark.asyncio
async def test_swagger_ui_is_available(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/docs")

    assert response.status_code == 200
    assert "Swagger UI" in response.text


@pytest.mark.asyncio
async def test_docs_and_openapi_can_be_disabled(test_settings: Settings) -> None:
    settings = test_settings.model_copy(update={"api_docs_enabled": False})
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            docs_response = await client.get("/api/docs")
            schema_response = await client.get("/api/v1/openapi.json")
    finally:
        await application.state.engine.dispose()

    assert docs_response.status_code == 404
    assert docs_response.json()["error"]["code"] == "not_found"
    assert schema_response.status_code == 404
