"""PostgreSQL integration tests for audit event CSV and JSON exports."""

import csv
import io
import json
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def rls_client(app_database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        cors_origins="http://allowed.example",
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        await application.state.engine.dispose()


@pytest.mark.asyncio
async def test_audit_event_exports_respect_permissions_and_tenant_scope(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    acme_id = organizations["synthetic-acme"]
    globex_id = organizations["synthetic-globex"]
    acme_base = f"/api/v1/organizations/{acme_id}"
    globex_base = f"/api/v1/organizations/{globex_id}"

    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    # Members without audit.read are denied for both formats.
    for suffix in ("csv", "json"):
        denied = await rls_client.get(f"{acme_base}/audit-events/export.{suffix}", headers=member)
        assert denied.status_code == 403

    # Record one tenant audit event per organization through an ordinary write.
    acme_update = await rls_client.patch(
        acme_base, headers=admin, json={"name": "Synthetic Acme Export"}
    )
    assert acme_update.status_code == 200, acme_update.text
    globex_update = await rls_client.patch(
        globex_base, headers=globex_admin, json={"name": "Synthetic Globex Export"}
    )
    assert globex_update.status_code == 200, globex_update.text

    csv_response = await rls_client.get(f"{acme_base}/audit-events/export.csv", headers=admin)
    assert csv_response.status_code == 200, csv_response.text
    assert csv_response.headers["content-type"] == "text/csv; charset=utf-8"
    assert (
        'filename="grc-nexus-audit-events-synthetic-demo.csv"'
        in csv_response.headers["content-disposition"]
    )
    assert csv_response.headers["cache-control"] == "private, no-store"
    assert csv_response.headers["x-content-type-options"] == "nosniff"
    assert csv_response.headers["x-data-classification"] == "synthetic-demo"

    rows = list(csv.reader(io.StringIO(csv_response.text)))
    assert rows[0] == [
        "occurred_at",
        "action",
        "entity_type",
        "entity_id",
        "actor_user_id",
        "actor_membership_id",
        "request_id",
        "safe_metadata",
    ]
    assert len(rows) > 1
    timestamps = [row[0] for row in rows[1:]]
    assert timestamps == sorted(timestamps, reverse=True)

    json_response = await rls_client.get(f"{acme_base}/audit-events/export.json", headers=admin)
    assert json_response.status_code == 200, json_response.text
    assert json_response.headers["content-type"] == "application/json"
    assert (
        'filename="grc-nexus-audit-events-synthetic-demo.json"'
        in json_response.headers["content-disposition"]
    )
    payload = json_response.json()
    assert payload["organization_id"] == str(acme_id)
    assert payload["data_classification"] == "synthetic-demo"
    assert payload["count"] == len(payload["items"]) == len(rows) - 1
    assert payload["items"][0]["action"] == rows[1][1]
    assert "token" not in json.dumps(payload).lower()

    # Exporting a read-only view does not add a new audit event.
    listing = await rls_client.get(f"{acme_base}/audit-events", headers=admin)
    assert listing.status_code == 200
    latest = listing.json()["items"][0]
    assert latest["action"] != "report.exported"

    # A second tenant cannot read the first tenant's audit export.
    cross = await rls_client.get(f"{acme_base}/audit-events/export.csv", headers=globex_admin)
    assert cross.status_code == 403
    assert cross.json()["error"]["code"] == "tenant_access_denied"

    globex_csv = await rls_client.get(
        f"{globex_base}/audit-events/export.csv", headers=globex_admin
    )
    assert globex_csv.status_code == 200, globex_csv.text
    globex_rows = list(csv.reader(io.StringIO(globex_csv.text)))
    acme_actors = {row[4] for row in rows[1:] if row[4]}
    globex_actors = {row[4] for row in globex_rows[1:] if row[4]}
    assert globex_rows[1:]
    assert acme_actors.isdisjoint(globex_actors)
