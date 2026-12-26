import re
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_valid_incoming_request_id_is_preserved(client: httpx.AsyncClient) -> None:
    response = await client.get(
        "/api/v1/health/live",
        headers={"X-Request-ID": "req-abc.123_XYZ"},
    )

    assert response.headers["X-Request-ID"] == "req-abc.123_XYZ"


@pytest.mark.asyncio
@pytest.mark.parametrize("incoming", ["short", "bad value!", "a" * 65])
async def test_invalid_incoming_request_id_is_replaced(
    client: httpx.AsyncClient, incoming: str
) -> None:
    response = await client.get("/api/v1/health/live", headers={"X-Request-ID": incoming})

    generated = response.headers["X-Request-ID"]
    assert generated != incoming
    assert re.fullmatch(r"[a-f0-9]{32}", generated)


@pytest.mark.asyncio
async def test_cors_allows_only_configured_origin(client: httpx.AsyncClient) -> None:
    allowed = await client.get(
        "/api/v1/health/live",
        headers={"Origin": "http://allowed.example"},
    )
    blocked = await client.get(
        "/api/v1/health/live",
        headers={"Origin": "http://evil.example"},
    )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://allowed.example"
    assert "access-control-allow-origin" not in blocked.headers


@pytest.mark.asyncio
async def test_cors_preflight_uses_explicit_allowlist(client: httpx.AsyncClient) -> None:
    response = await client.options(
        "/api/v1/health/live",
        headers={
            "Origin": "http://allowed.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Request-ID",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://allowed.example"
    assert "X-Request-ID" in response.headers["access-control-allow-headers"]


@pytest.mark.asyncio
async def test_hsts_header_is_added_in_production() -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.PRODUCTION,
        auth_mode=AuthMode.DISABLED,
        database_url="postgresql+asyncpg://grc_nexus:test_only_not_a_secret@db.internal:5432/grc_nexus",
        cors_origins="https://grc.example.test",
        app_public_url="https://grc.example.test",
        smtp_security="starttls",
        malware_scanner_backend="clamav",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/api/v1/health/live")
    finally:
        await application.state.engine.dispose()

    assert response.status_code == 200
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


@pytest.mark.asyncio
async def test_hsts_header_is_absent_locally(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")

    assert "Strict-Transport-Security" not in response.headers
