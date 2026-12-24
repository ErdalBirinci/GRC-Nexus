import logging

import httpx
import pytest
from fastapi import FastAPI, Query

from app.core.errors import AppError


def add_failing_routes(application: FastAPI) -> None:
    @application.get("/_test/boom")
    async def boom() -> dict[str, str]:
        raise RuntimeError("topsecret database password")

    @application.get("/_test/conflict")
    async def conflict() -> dict[str, str]:
        raise AppError(409, "conflict", "The record changed. Reload and try again.")

    @application.get("/_test/validate")
    async def validate(limit: int = Query(ge=1, le=10)) -> dict[str, int]:
        return {"limit": limit}


@pytest.mark.asyncio
async def test_unknown_route_returns_consistent_error_envelope(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-12345678"})

    assert response.status_code == 404
    assert response.headers["X-Request-ID"] == "req-12345678"
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "The requested resource was not found.",
            "request_id": "req-12345678",
        }
    }


@pytest.mark.asyncio
async def test_wrong_method_returns_consistent_error_envelope(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post("/api/v1/health/live")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


@pytest.mark.asyncio
async def test_validation_errors_do_not_echo_input_values(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    add_failing_routes(app)

    response = await client.get(
        "/_test/validate",
        params={"limit": "not-a-number", "tenant_id": "tenant-secret-value"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    details = body["error"]["details"]
    assert len(details) == 1
    assert details[0]["loc"] == "query.limit"
    assert details[0]["type"] == "int_parsing"
    assert "not-a-number" not in response.text
    assert "tenant-secret-value" not in response.text


@pytest.mark.asyncio
async def test_app_error_returns_safe_structured_error(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    add_failing_routes(app)

    response = await client.get("/_test/conflict", headers={"X-Request-ID": "req-conflict-1"})

    assert response.status_code == 409
    assert response.headers["X-Request-ID"] == "req-conflict-1"
    assert response.json() == {
        "error": {
            "code": "conflict",
            "message": "The record changed. Reload and try again.",
            "request_id": "req-conflict-1",
        }
    }


@pytest.mark.asyncio
async def test_unhandled_error_returns_generic_500_and_hides_internals(
    app: FastAPI,
    client: httpx.AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_failing_routes(app)
    caplog.set_level(logging.ERROR)

    response = await client.get(
        "/_test/boom",
        headers={
            "X-Request-ID": "req-boom-0001",
            "Origin": "http://allowed.example",
        },
    )

    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "req-boom-0001"
    assert response.headers["access-control-allow-origin"] == "http://allowed.example"
    assert "X-Request-ID" in response.headers["access-control-expose-headers"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "An unexpected error occurred.",
            "request_id": "req-boom-0001",
        }
    }
    assert "topsecret" not in response.text
    assert "topsecret" not in caplog.text
    error_records = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].error_type == "RuntimeError"  # type: ignore[attr-defined]
    assert "topsecret" not in error_records[0].traceback  # type: ignore[attr-defined]
