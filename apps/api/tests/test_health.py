import re
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings
from app.core.database import get_session
from app.main import create_app


@pytest.mark.asyncio
async def test_liveness_returns_service_metadata(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "GRC Nexus API",
        "version": "0.7.0-rc.1",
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
async def test_metrics_endpoint_reports_invitation_email_counters(
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_session() -> AsyncMock:
        yield AsyncMock()

    snapshot = {
        "invitation_email": {
            "send_total": 2,
            "sent_total": 2,
            "resend_total": 0,
            "cancelled_total": 0,
            "failed_total": 1,
            "retry_total": 0,
            "bounced_total": 0,
        },
        "operations": {
            "integration_sync_failures_total": 0,
            "automation_run_failures_total": 0,
            "job_failures_total": 0,
            "audit_shipper_failures_total": 0,
            "remediation_escalations_total": 0,
        },
    }
    app.dependency_overrides[get_session] = fake_session
    monkeypatch.setattr("app.api.v1.health.read_metrics", AsyncMock(return_value=snapshot))
    try:
        response = await client.get("/api/v1/health/metrics")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    assert response.json() == {**snapshot, "alerts": []}


@pytest.mark.asyncio
async def test_bounce_webhook_is_not_found_when_not_configured(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/email/bounces",
        json={
            "organization_id": "11111111-1111-4111-8111-111111111111",
            "invitation_id": "22222222-2222-4222-8222-222222222222",
            "recipient": "bounce@example.test",
            "bounce_type": "hard",
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.asyncio
async def test_openapi_schema_lists_health_endpoints(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "GRC Nexus API"
    assert schema["info"]["version"] == "0.7.0-rc.1"
    assert "/api/v1/health/live" in schema["paths"]
    assert "/api/v1/health/ready" in schema["paths"]
    assert "/api/v1/health/metrics" in schema["paths"]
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
