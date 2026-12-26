from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.exc import OperationalError

from app.api.v1.health import render_prometheus_metrics
from app.core.database import get_session


def _snapshot() -> dict[str, dict[str, int]]:
    return {
        "invitation_email": {
            "send_total": 6,
            "sent_total": 6,
            "resend_total": 1,
            "cancelled_total": 0,
            "failed_total": 0,
            "retry_total": 0,
            "bounced_total": 2,
        }
    }


@pytest.mark.asyncio
async def test_prometheus_metrics_endpoint_exposes_aggregate_counters(
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_session() -> AsyncMock:
        yield AsyncMock()

    snapshot = _snapshot()
    app.state.database_health_checker = AsyncMock(return_value=True)
    app.dependency_overrides[get_session] = fake_session
    monkeypatch.setattr("app.api.v1.health.read_metrics", AsyncMock(return_value=snapshot))
    try:
        response = await client.get("/api/v1/health/metrics/prometheus")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; version=0.0.4"
    text = response.text
    assert 'grc_nexus_build_info{service="GRC Nexus API",version="0.7.0-rc.1"} 1' in text
    assert "grc_nexus_database_ready 1" in text
    assert "grc_nexus_invitation_email_sent_total 6" in text
    assert "grc_nexus_invitation_email_bounced_total 2" in text
    assert 'grc_nexus_operational_alert{alert="high_bounce_rate"} 1' in text
    assert "tenant" not in text.lower()


@pytest.mark.asyncio
async def test_prometheus_metrics_endpoint_reports_zeroes_when_database_is_not_ready(
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_session() -> AsyncMock:
        yield AsyncMock()

    read_metrics = AsyncMock(return_value=_snapshot())
    app.state.database_health_checker = AsyncMock(return_value=False)
    app.dependency_overrides[get_session] = fake_session
    monkeypatch.setattr("app.api.v1.health.read_metrics", read_metrics)
    try:
        response = await client.get("/api/v1/health/metrics/prometheus")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    assert "grc_nexus_database_ready 0" in response.text
    assert "grc_nexus_invitation_email_sent_total 0" in response.text
    assert "grc_nexus_operational_alert" not in response.text
    read_metrics.assert_not_awaited()


@pytest.mark.asyncio
async def test_prometheus_metrics_endpoint_handles_metrics_query_failure(
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_session() -> AsyncMock:
        yield AsyncMock()

    async def failing_read_metrics(_: AsyncMock) -> dict[str, dict[str, int]]:
        raise OperationalError("SELECT 1", {}, Exception("database unavailable"))

    app.state.database_health_checker = AsyncMock(return_value=True)
    app.dependency_overrides[get_session] = fake_session
    monkeypatch.setattr("app.api.v1.health.read_metrics", failing_read_metrics)
    try:
        response = await client.get("/api/v1/health/metrics/prometheus")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    assert "grc_nexus_database_ready 0" in response.text
    assert "grc_nexus_invitation_email_send_total 0" in response.text


def test_render_prometheus_metrics_escapes_label_values() -> None:
    payload = render_prometheus_metrics(
        snapshot={"invitation_email": {}},
        alerts=['quote"newline\nslash\\'],
        service='svc"name\nline',
        version="1\\2",
        database_ready=True,
    )

    assert 'service="svc\\"name\\nline"' in payload
    assert 'version="1\\\\2"' in payload
    assert 'grc_nexus_operational_alert{alert="quote\\"newline\\nslash\\\\"} 1' in payload
    assert payload.endswith("\n")
