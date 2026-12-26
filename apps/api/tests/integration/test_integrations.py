"""PostgreSQL integration tests for the Integration Hub."""

import base64
import secrets
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app
from app.modules.integrations import connectors
from app.modules.integrations.connectors import RestResponse, RestTarget
from app.modules.integrations.models import Integration

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def integration_context(
    database_url: str,
    app_database_url: str,
    phase1_data: dict[str, object],
    tmp_path: Path,
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        integration_encryption_key=base64.b64encode(secrets.token_bytes(32)).decode(),
        integration_allowed_hosts="api.synthetic.test,data.synthetic.test",
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    owner_engine = create_engine(
        Settings(
            _env_file=None,
            app_env=AppEnvironment.TEST,
            auth_mode=AuthMode.DISABLED,
            database_url=database_url,
            log_level="WARNING",
        )
    )
    owner_sessions = create_session_factory(owner_engine)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "application": application,
            "phase1": phase1_data,
            "owner_sessions": owner_sessions,
        }
    await owner_engine.dispose()
    await application.state.engine.dispose()


async def _integration_row(
    owner_sessions: async_sessionmaker[AsyncSession], integration_id: str
) -> Integration:
    async with owner_sessions() as session:
        row = await session.scalar(
            select(Integration).where(Integration.id == uuid.UUID(integration_id))
        )
        assert row is not None
        return row


async def test_catalog_demo_data_permissions_and_tenant_scope(
    integration_context: dict[str, object],
) -> None:
    client = integration_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = integration_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    missing_org = await client.get("/api/v1/integrations/catalog", headers=admin)
    assert missing_org.status_code == 422
    forbidden_org = await client.get(
        "/api/v1/integrations/catalog", headers=admin, params=globex_params
    )
    assert forbidden_org.status_code == 403

    catalog = await client.get("/api/v1/integrations/catalog", headers=member, params=acme_params)
    assert catalog.status_code == 200, catalog.text
    body = catalog.json()
    by_key = {item["key"]: item for item in body["items"]}
    assert by_key["generic-rest"]["simulated"] is False
    assert by_key["generic-rest"]["implementation"] == "rest"
    assert by_key["entra-id"]["simulated"] is True
    assert by_key["entra-id"]["implementation"] == "simulated"
    assert "User.Read.All" in by_key["entra-id"]["scopes"]
    assert "identity" in body["categories"]
    assert {field["key"] for field in by_key["generic-rest"]["config_fields"]} == {
        "base_url",
        "path",
    }

    acme_list = await client.get("/api/v1/integrations", headers=auditor, params=acme_params)
    assert acme_list.status_code == 200, acme_list.text
    acme_items = {item["name"]: item for item in acme_list.json()["items"]}
    assert acme_items["Synthetic Entra ID directory"]["simulated"] is True
    assert acme_items["Synthetic Entra ID directory"]["last_test_status"] == "simulated"
    assert acme_items["Synthetic Entra ID directory"]["last_sync_status"] == "completed"
    assert acme_items["Synthetic Entra ID directory"]["sync_count"] == 1
    assert acme_items["Synthetic Entra ID directory"]["has_credentials"] is False
    assert "Synthetic GitHub organization" in acme_items
    assert "Synthetic Okta tenant" not in acme_items

    globex_list = await client.get(
        "/api/v1/integrations", headers=globex_admin, params=globex_params
    )
    assert globex_list.status_code == 200
    assert [item["name"] for item in globex_list.json()["items"]] == ["Synthetic Okta tenant"]

    acme_integration_id = acme_items["Synthetic Entra ID directory"]["id"]
    hidden = await client.get(
        f"/api/v1/integrations/{acme_integration_id}", headers=globex_admin, params=globex_params
    )
    assert hidden.status_code == 404
    hidden_syncs = await client.get(
        f"/api/v1/integrations/{acme_integration_id}/syncs",
        headers=globex_admin,
        params=globex_params,
    )
    assert hidden_syncs.status_code == 404
    hidden_test = await client.post(
        f"/api/v1/integrations/{acme_integration_id}/test",
        headers=globex_admin,
        params=globex_params,
    )
    assert hidden_test.status_code == 404

    seeded_syncs = await client.get(
        f"/api/v1/integrations/{acme_integration_id}/syncs", headers=member, params=acme_params
    )
    assert seeded_syncs.status_code == 200
    seeded_run = seeded_syncs.json()["items"][0]
    assert seeded_run["mode"] == "simulated"
    assert seeded_run["summary"]["simulated"] is True
    assert seeded_run["records_fetched"] == 24


async def test_encrypted_credentials_simulated_lifecycle_and_permissions(
    integration_context: dict[str, object],
) -> None:
    client = integration_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    owner_sessions = integration_context["owner_sessions"]
    assert callable(owner_sessions)
    phase1 = integration_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    base = "/api/v1/integrations"
    secret_value = "synthetic-okta-token-value-123"
    create_payload = {
        "connector_key": "okta",
        "name": "Synthetic Okta production tenant",
        "description": "Synthetic Okta simulation connection.",
        "config": {"instance_url": "https://synthetic-okta.example.test"},
        "credentials": {"api_key": secret_value},
    }

    for denied in (member, auditor):
        response = await client.post(base, headers=denied, params=acme_params, json=create_payload)
        assert response.status_code == 403

    created = await client.post(base, headers=admin, params=acme_params, json=create_payload)
    assert created.status_code == 201, created.text
    assert secret_value not in created.text
    assert "ciphertext" not in created.text
    assert "nonce" not in created.text
    integration = created.json()
    integration_id = integration["id"]
    assert integration["connector_key"] == "okta"
    assert integration["connector_name"] == "Okta"
    assert integration["simulated"] is True
    assert integration["implementation"] == "simulated"
    assert integration["has_credentials"] is True
    assert integration["configured_credential_fields"] == ["api_key"]
    assert integration["status"] == "active"
    assert integration["last_test_status"] == "never"

    row = await _integration_row(owner_sessions, integration_id)
    assert row.credentials_ciphertext is not None
    assert row.credentials_nonce is not None
    assert secret_value.encode() not in row.credentials_ciphertext
    assert b"api_key" not in row.credentials_ciphertext

    duplicate = await client.post(base, headers=admin, params=acme_params, json=create_payload)
    assert duplicate.status_code == 409
    unknown = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={"connector_key": "unknown-vendor", "name": "Unknown"},
    )
    assert unknown.status_code == 422
    bad_credentials = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "entra-id",
            "name": "Incomplete OAuth",
            "credentials": {"client_id": "synthetic-client"},
        },
    )
    assert bad_credentials.status_code == 422

    # Same name is allowed in a different organization.
    globex_created = await client.post(
        base, headers=globex_admin, params=globex_params, json=create_payload
    )
    assert globex_created.status_code == 201, globex_created.text

    for denied in (member, auditor):
        assert (
            await client.post(f"{base}/{integration_id}/test", headers=denied, params=acme_params)
        ).status_code == 403
        assert (
            await client.post(f"{base}/{integration_id}/syncs", headers=denied, params=acme_params)
        ).status_code == 403
        assert (
            await client.patch(
                f"{base}/{integration_id}",
                headers=denied,
                params=acme_params,
                json={"name": "Denied"},
            )
        ).status_code == 403

    tested = await client.post(f"{base}/{integration_id}/test", headers=admin, params=acme_params)
    assert tested.status_code == 200, tested.text
    test_body = tested.json()
    assert test_body["mode"] == "simulated"
    assert test_body["outcome"] == "simulated"
    assert test_body["verified"] is False
    assert test_body["http_status"] is None
    assert "Simulation only" in test_body["message"]
    assert secret_value not in tested.text

    synced = await client.post(f"{base}/{integration_id}/syncs", headers=admin, params=acme_params)
    assert synced.status_code == 201, synced.text
    run = synced.json()
    assert run["mode"] == "simulated"
    assert run["status"] == "completed"
    assert run["trigger"] == "manual"
    assert run["records_fetched"] == 21
    assert run["error_message"] is None
    assert run["summary"]["simulated"] is True
    assert run["summary"]["entity"] == "identities"
    assert secret_value not in synced.text

    refreshed = await client.get(f"{base}/{integration_id}", headers=member, params=acme_params)
    assert refreshed.status_code == 200
    refreshed_body = refreshed.json()
    assert refreshed_body["last_test_status"] == "simulated"
    assert refreshed_body["last_test_message"]
    assert refreshed_body["last_sync_status"] == "completed"
    assert refreshed_body["last_sync_at"] is not None
    assert refreshed_body["sync_count"] == 1

    runs = await client.get(f"{base}/{integration_id}/syncs", headers=member, params=acme_params)
    assert runs.status_code == 200
    assert runs.json()["total"] == 1
    assert runs.json()["items"][0]["id"] == run["id"]

    updated = await client.patch(
        f"{base}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={
            "name": "Synthetic Okta renamed",
            "description": None,
            "status": "inactive",
            "credentials": {"api_key": "synthetic-rotated-token-456"},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Synthetic Okta renamed"
    assert updated.json()["description"] is None
    assert updated.json()["status"] == "inactive"
    assert updated.json()["has_credentials"] is True
    assert "synthetic-rotated-token-456" not in updated.text
    rotated_row = await _integration_row(owner_sessions, integration_id)
    assert rotated_row.credentials_ciphertext is not None
    assert rotated_row.credentials_ciphertext != row.credentials_ciphertext
    assert b"synthetic-rotated-token-456" not in rotated_row.credentials_ciphertext

    inactive_sync = await client.post(
        f"{base}/{integration_id}/syncs", headers=admin, params=acme_params
    )
    assert inactive_sync.status_code == 409
    assert inactive_sync.json()["error"]["code"] == "integration_inactive"

    cleared = await client.patch(
        f"{base}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"status": "active", "credentials": {}},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["has_credentials"] is False
    assert cleared.json()["configured_credential_fields"] == []
    cleared_row = await _integration_row(owner_sessions, integration_id)
    assert cleared_row.credentials_ciphertext is None

    no_fields_update = await client.patch(
        f"{base}/{integration_id}", headers=admin, params=acme_params, json={}
    )
    assert no_fields_update.status_code == 422

    audit_list = await client.get(
        f"/api/v1/organizations/{org_a}/audit-events",
        headers=admin,
        params={"limit": 50},
    )
    if audit_list.status_code == 200:
        actions = {
            str(item.get("action"))
            for item in audit_list.json().get("items", [])
            if isinstance(item, dict)
        }
        assert "integration.created" in actions
        assert "integration.tested" in actions
        assert "integration.sync_completed" in actions
        assert "integration.updated" in actions
        assert secret_value not in audit_list.text


async def test_live_rest_flow_respects_allowlist_and_records_verified_results(
    integration_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = integration_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    owner_sessions = integration_context["owner_sessions"]
    assert callable(owner_sessions)
    phase1 = integration_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    base = "/api/v1/integrations"

    bad_url = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "generic-rest",
            "name": "Invalid REST",
            "config": {"base_url": "http://api.synthetic.test"},
        },
    )
    assert bad_url.status_code == 422

    created = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "generic-rest",
            "name": "Synthetic REST inventory",
            "config": {
                "base_url": "https://api.synthetic.test",
                "path": "/v1/records",
            },
            "credentials": {"bearer_token": "synthetic-rest-bearer-value"},
        },
    )
    assert created.status_code == 201, created.text
    integration_id = created.json()["id"]
    assert created.json()["simulated"] is False
    assert created.json()["implementation"] == "rest"
    assert "synthetic-rest-bearer-value" not in created.text

    blocked = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "generic-rest",
            "name": "Synthetic REST blocked host",
            "config": {"base_url": "https://blocked.synthetic.test"},
        },
    )
    assert blocked.status_code == 201, blocked.text
    blocked_id = blocked.json()["id"]
    for path in ("test", "syncs"):
        denied = await client.post(f"{base}/{blocked_id}/{path}", headers=admin, params=acme_params)
        assert denied.status_code == 422
        assert denied.json()["error"]["code"] == "integration_blocked"
        assert "INTEGRATION_ALLOWED_HOSTS" in denied.json()["error"]["message"]

    seen: dict[str, object] = {}

    async def fake_resolve(host: str, port: int) -> list[str]:
        assert host == "api.synthetic.test"
        assert port == 443
        return ["93.184.216.34"]

    async def fake_request(
        target: RestTarget,
        credentials: dict[str, str],
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> RestResponse:
        del settings, transport
        seen["url"] = target.url
        seen["address"] = target.address
        seen["host_header"] = target.host_header
        seen["credentials"] = dict(credentials)
        return RestResponse(
            status_code=200,
            json_body={"items": [{"id": "synthetic-1"}, {"id": "synthetic-2"}]},
            byte_count=58,
            content_type="application/json",
        )

    monkeypatch.setattr(connectors, "_resolve_hosts", fake_resolve)
    monkeypatch.setattr(connectors, "perform_rest_request", fake_request)

    tested = await client.post(f"{base}/{integration_id}/test", headers=admin, params=acme_params)
    assert tested.status_code == 200, tested.text
    assert tested.json()["mode"] == "live"
    assert tested.json()["outcome"] == "passed"
    assert tested.json()["verified"] is True
    assert tested.json()["http_status"] == 200

    synced = await client.post(f"{base}/{integration_id}/syncs", headers=admin, params=acme_params)
    assert synced.status_code == 201, synced.text
    run = synced.json()
    assert run["mode"] == "live"
    assert run["status"] == "completed"
    assert run["records_fetched"] == 2
    assert run["summary"]["record_count"] == 2
    assert run["summary"]["list_key"] == "items"
    assert "simulated" not in run["summary"]
    assert "synthetic-rest-bearer-value" not in synced.text
    assert seen["url"] == "https://api.synthetic.test/v1/records"
    assert seen["address"] == "93.184.216.34"
    assert seen["host_header"] == "api.synthetic.test"
    assert seen["credentials"] == {"bearer_token": "synthetic-rest-bearer-value"}

    detail = await client.get(f"{base}/{integration_id}", headers=admin, params=acme_params)
    assert detail.json()["last_test_status"] == "passed"
    assert detail.json()["last_sync_status"] == "completed"
    assert detail.json()["has_credentials"] is True

    moved_host = await client.patch(
        f"{base}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"config": {"base_url": "https://data.synthetic.test", "path": "/v1/records"}},
    )
    assert moved_host.status_code == 200, moved_host.text
    assert moved_host.json()["has_credentials"] is False
    assert moved_host.json()["configured_credential_fields"] == []
    assert "synthetic-rest-bearer-value" not in moved_host.text
    moved_row = await _integration_row(owner_sessions, integration_id)
    assert moved_row.credentials_ciphertext is None
    assert moved_row.credentials_nonce is None


async def test_oauth_authorization_code_flow_stores_tokens_and_refreshes(
    integration_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = integration_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    owner_sessions = integration_context["owner_sessions"]
    assert callable(owner_sessions)
    phase1 = integration_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    base = "/api/v1/integrations"
    callback_path = f"{base}/oauth/callback"
    redirect_uri = "http://127.0.0.1:8080/api/v1/integrations/oauth/callback"

    async def fake_resolve(host: str, port: int) -> list[str]:
        assert host == "api.synthetic.test"
        assert port == 443
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", fake_resolve)

    exchange_calls: list[dict[str, object]] = []
    exchange_expiry = {"seconds": 3600}

    async def fake_exchange(**kwargs: object) -> connectors.OAuthTokenResult:
        exchange_calls.append(kwargs)
        return connectors.OAuthTokenResult(
            access_token=f"synthetic-oauth-access-{len(exchange_calls)}",
            refresh_token=f"synthetic-oauth-refresh-{len(exchange_calls)}",
            expires_in=exchange_expiry["seconds"],
        )

    monkeypatch.setattr(connectors, "exchange_authorization_code", fake_exchange)

    oauth_credentials = {
        "oauth_client_id": "synthetic-client",
        "oauth_client_secret": "synthetic-oauth-secret",
        "oauth_authorization_url": "https://api.synthetic.test/oauth2/authorize",
        "oauth_token_url": "https://api.synthetic.test/oauth2/token",
        "oauth_scope": "records.read",
    }
    created = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "generic-rest",
            "name": "Synthetic REST OAuth",
            "config": {"base_url": "https://api.synthetic.test", "path": "/v1/records"},
            "credentials": oauth_credentials,
        },
    )
    assert created.status_code == 201, created.text
    created_body = created.json()
    integration_id = created_body["id"]
    assert created_body["oauth_authorized"] is False
    assert created_body["oauth_authorized_at"] is None
    assert created_body["configured_credential_fields"] == sorted(oauth_credentials)

    missing_state = await client.get(
        callback_path, params={"code": "synthetic-code", "state": "unknown-state"}
    )
    assert missing_state.status_code == 303
    assert "oauth=error" in missing_state.headers["location"]
    assert "reason=invalid_state" in missing_state.headers["location"]

    unauthorized_test = await client.post(
        f"{base}/{integration_id}/test", headers=admin, params=acme_params
    )
    assert unauthorized_test.status_code == 409
    assert unauthorized_test.json()["error"]["code"] == "integration_oauth_required"

    denied_start = await client.post(
        f"{base}/{integration_id}/oauth/authorize", headers=member, params=acme_params
    )
    assert denied_start.status_code == 403

    started = await client.post(
        f"{base}/{integration_id}/oauth/authorize", headers=admin, params=acme_params
    )
    assert started.status_code == 200, started.text
    authorization_url = started.json()["authorization_url"]
    parsed = urlsplit(authorization_url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "api.synthetic.test"
    assert parsed.path == "/oauth2/authorize"
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["synthetic-client"]
    assert query["redirect_uri"] == [redirect_uri]
    assert query["code_challenge_method"] == ["S256"]
    assert len(query["code_challenge"][0]) >= 40
    assert query["scope"] == ["records.read"]
    assert "grc_integration_oauth_tx=" in started.headers.get("set-cookie", "")
    state = query["state"][0]

    # A callback without the browser-bound transaction cookie does not consume the state.
    client.cookies.clear()
    missing_cookie = await client.get(
        callback_path, params={"code": "synthetic-code", "state": state}
    )
    assert missing_cookie.status_code == 303
    assert "reason=invalid_state" in missing_cookie.headers["location"]
    assert len(exchange_calls) == 0
    client.cookies.set("grc_integration_oauth_tx", state)

    callback = await client.get(callback_path, params={"code": "synthetic-code", "state": state})
    assert callback.status_code == 303, callback.text
    assert callback.headers["cache-control"] == "no-store"
    assert callback.headers["location"] == (
        f"http://127.0.0.1:8080/integrations?oauth=success&integration_id={integration_id}"
    )
    assert len(exchange_calls) == 1
    assert exchange_calls[0]["code"] == "synthetic-code"
    assert exchange_calls[0]["redirect_uri"] == redirect_uri
    assert exchange_calls[0]["client_secret"] == "synthetic-oauth-secret"
    verifier = exchange_calls[0]["code_verifier"]
    assert isinstance(verifier, str) and len(verifier) >= 40

    detail = await client.get(f"{base}/{integration_id}", headers=admin, params=acme_params)
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["oauth_authorized"] is True
    assert detail_body["oauth_authorized_at"] is not None
    assert detail_body["configured_credential_fields"] == sorted(oauth_credentials)
    assert "synthetic-oauth-access-1" not in detail.text
    assert "synthetic-oauth-refresh-1" not in detail.text
    row = await _integration_row(owner_sessions, integration_id)
    assert row.oauth_authorized_at is not None
    assert row.credentials_ciphertext is not None
    assert b"synthetic-oauth-access-1" not in row.credentials_ciphertext

    client.cookies.set("grc_integration_oauth_tx", state)
    replay = await client.get(callback_path, params={"code": "synthetic-code", "state": state})
    client.cookies.clear()
    assert replay.status_code == 303
    assert "oauth=error" in replay.headers["location"]
    assert "reason=invalid_state" in replay.headers["location"]
    assert len(exchange_calls) == 1

    seen: dict[str, str] = {}

    async def fake_request(
        target: RestTarget,
        credentials: dict[str, str],
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> RestResponse:
        del target, settings, transport
        seen.update(credentials)
        return RestResponse(
            status_code=200,
            json_body={"items": [{"id": "synthetic-1"}]},
            byte_count=24,
            content_type="application/json",
        )

    monkeypatch.setattr(connectors, "perform_rest_request", fake_request)
    tested = await client.post(f"{base}/{integration_id}/test", headers=admin, params=acme_params)
    assert tested.status_code == 200, tested.text
    assert tested.json()["outcome"] == "passed"
    assert seen == {"bearer_token": "synthetic-oauth-access-1"}
    assert len(exchange_calls) == 1

    # Re-authorize with a near-expiry token, then verify test refreshes and persists it.
    exchange_expiry["seconds"] = 30
    restarted = await client.post(
        f"{base}/{integration_id}/oauth/authorize", headers=admin, params=acme_params
    )
    assert restarted.status_code == 200, restarted.text
    state_2 = parse_qs(urlsplit(restarted.json()["authorization_url"]).query)["state"][0]
    callback_2 = await client.get(
        callback_path, params={"code": "synthetic-code-2", "state": state_2}
    )
    assert callback_2.status_code == 303
    assert "oauth=success" in callback_2.headers["location"]
    assert len(exchange_calls) == 2
    assert exchange_calls[1]["code"] == "synthetic-code-2"
    assert exchange_calls[1]["code_verifier"] != verifier

    refresh_calls: list[dict[str, str]] = []

    async def fake_refresh(
        credentials: dict[str, str],
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> connectors.OAuthTokenResult:
        del settings, transport
        refresh_calls.append(dict(credentials))
        return connectors.OAuthTokenResult(
            access_token="synthetic-oauth-refreshed",
            refresh_token="synthetic-oauth-refresh-3",
            expires_in=3600,
        )

    monkeypatch.setattr(connectors, "refresh_oauth_token", fake_refresh)
    seen.clear()
    refreshed_test = await client.post(
        f"{base}/{integration_id}/test", headers=admin, params=acme_params
    )
    assert refreshed_test.status_code == 200, refreshed_test.text
    assert seen == {"bearer_token": "synthetic-oauth-refreshed"}
    assert len(refresh_calls) == 1
    assert refresh_calls[0]["oauth_refresh_token"] == "synthetic-oauth-refresh-2"
    assert refresh_calls[0]["oauth_client_id"] == "synthetic-client"

    seen.clear()
    second_test = await client.post(
        f"{base}/{integration_id}/test", headers=admin, params=acme_params
    )
    assert second_test.status_code == 200, second_test.text
    assert seen == {"bearer_token": "synthetic-oauth-refreshed"}
    assert len(refresh_calls) == 1
    assert len(exchange_calls) == 2
    refreshed_detail = await client.get(
        f"{base}/{integration_id}", headers=admin, params=acme_params
    )
    assert "synthetic-oauth-refreshed" not in refreshed_detail.text
    assert refreshed_detail.json()["oauth_authorized"] is True

    # A failed refresh returns a safe error, and a pending consent is cancelled by rotation.
    exchange_expiry["seconds"] = 30
    restarted_3 = await client.post(
        f"{base}/{integration_id}/oauth/authorize", headers=admin, params=acme_params
    )
    assert restarted_3.status_code == 200, restarted_3.text
    state_3 = parse_qs(urlsplit(restarted_3.json()["authorization_url"]).query)["state"][0]
    callback_3 = await client.get(
        callback_path, params={"code": "synthetic-code-3", "state": state_3}
    )
    assert "oauth=success" in callback_3.headers["location"]
    assert len(exchange_calls) == 3

    async def failing_refresh(
        credentials: dict[str, str],
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> connectors.OAuthTokenResult:
        del credentials, settings, transport
        raise connectors.ConnectorRequestError("OAuth token endpoint rejected the refresh.")

    monkeypatch.setattr(connectors, "refresh_oauth_token", failing_refresh)
    failed_refresh = await client.post(
        f"{base}/{integration_id}/test", headers=admin, params=acme_params
    )
    assert failed_refresh.status_code == 502
    assert failed_refresh.json()["error"]["code"] == "integration_oauth_refresh_failed"

    pending = await client.post(
        f"{base}/{integration_id}/oauth/authorize", headers=admin, params=acme_params
    )
    assert pending.status_code == 200, pending.text
    pending_state = parse_qs(urlsplit(pending.json()["authorization_url"]).query)["state"][0]

    # Updating credentials clears authorization and cancels pending consent.
    updated_credentials = await client.patch(
        f"{base}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"credentials": {**oauth_credentials, "oauth_client_secret": "rotated-secret"}},
    )
    assert updated_credentials.status_code == 200, updated_credentials.text
    assert updated_credentials.json()["oauth_authorized"] is False
    assert updated_credentials.json()["oauth_authorized_at"] is None
    late_callback = await client.get(
        callback_path, params={"code": "late-code", "state": pending_state}
    )
    assert late_callback.status_code == 303
    assert "reason=invalid_state" in late_callback.headers["location"]
    assert len(exchange_calls) == 3
    after_update = await client.post(
        f"{base}/{integration_id}/test", headers=admin, params=acme_params
    )
    assert after_update.status_code == 409
    assert after_update.json()["error"]["code"] == "integration_oauth_required"
