"""Phase 7 security regression tests.

These tests exercise the high-risk release boundaries against a real PostgreSQL
database: unauthenticated access, privilege escalation, cross-tenant access,
download headers and CSV formula injection.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def security_context(
    app_database_url: str, phase1_data: dict[str, object], tmp_path: Path
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {"client": client, "phase1": phase1_data}
    await application.state.engine.dispose()


@pytest.mark.asyncio
async def test_unauthenticated_and_cross_tenant_access_is_denied(
    security_context: dict[str, object],
) -> None:
    client = security_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = security_context["phase1"]
    assert isinstance(phase1, dict)
    organizations = phase1["organizations"]
    assert isinstance(organizations, dict)
    acme_id = organizations["synthetic-acme"]
    base = f"/api/v1/organizations/{acme_id}"
    globex_admin = headers("dev-globex-admin")
    unknown = headers("dev-not-a-user")

    protected_paths = [
        "/api/v1/organizations",
        f"{base}/memberships",
        f"{base}/roles",
        f"{base}/audit-events",
        f"{base}/controls",
        f"{base}/risks",
        f"{base}/evidence",
        f"{base}/documents",
        f"{base}/quarantine",
        f"{base}/audits",
        f"{base}/actions",
        f"{base}/reports/dashboard",
        f"{base}/reports/exports/controls.csv",
    ]
    for path in protected_paths:
        anonymous = await client.get(path)
        assert anonymous.status_code == 401, path
        assert anonymous.json()["error"]["code"] == "authentication_required"
        unknown_user = await client.get(path, headers=unknown)
        assert unknown_user.status_code in {401, 403}, path

    # An administrator of another tenant cannot read or act on this tenant.
    for path in protected_paths[1:]:
        cross_tenant = await client.get(path, headers=globex_admin)
        assert cross_tenant.status_code == 403, path
        assert cross_tenant.json()["error"]["code"] == "tenant_access_denied"


@pytest.mark.asyncio
async def test_member_cannot_escalate_roles_or_read_sensitive_data(
    security_context: dict[str, object],
) -> None:
    client = security_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = security_context["phase1"]
    assert isinstance(phase1, dict)
    organizations = phase1["organizations"]
    memberships = phase1["memberships"]
    roles = phase1["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    assert isinstance(roles, dict)
    acme_id = organizations["synthetic-acme"]
    base = f"/api/v1/organizations/{acme_id}"
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    member = headers("dev-acme-member")
    admin_role_id = roles[("synthetic-acme", "Organization Administrator")]

    # Baseline role and membership read access is read-only and grants no mutation.
    assert (await client.get(f"{base}/roles", headers=member)).status_code == 200
    assert (await client.get(f"{base}/memberships", headers=member)).status_code == 200
    assert (await client.get(f"{base}/audit-events", headers=member)).status_code == 403
    assert (await client.get(f"{base}/reports/dashboard", headers=member)).status_code == 403
    assert (
        await client.get(f"{base}/reports/exports/controls.csv", headers=member)
    ).status_code == 403

    create_role = await client.post(
        f"{base}/roles",
        headers=member,
        json={
            "name": "Synthetic escalation attempt",
            "permission_codes": ["user.manage", "report.read", "report.export"],
        },
    )
    assert create_role.status_code == 403

    assign_admin = await client.put(
        f"{base}/memberships/{member_id}/roles",
        headers=member,
        json={"role_ids": [str(admin_role_id)]},
    )
    assert assign_admin.status_code == 403

    suspend_admin = await client.patch(
        f"{base}/memberships/{member_id}",
        headers=member,
        json={"status": "suspended"},
    )
    assert suspend_admin.status_code == 403

    # The member still retains access and nothing changed after the failed attempts.
    own_roles = await client.get(f"{base}/roles", headers=headers("dev-acme-admin"))
    assert own_roles.status_code == 200
    assert all(item["name"] != "Synthetic escalation attempt" for item in own_roles.json()["items"])


@pytest.mark.asyncio
async def test_security_and_export_headers_and_csv_formula_neutralization(
    security_context: dict[str, object],
) -> None:
    client = security_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = security_context["phase1"]
    assert isinstance(phase1, dict)
    organizations = phase1["organizations"]
    memberships = phase1["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    acme_id = organizations["synthetic-acme"]
    base = f"/api/v1/organizations/{acme_id}"
    admin = headers("dev-acme-admin")
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]

    live = await client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.headers["x-content-type-options"] == "nosniff"
    assert live.headers["x-frame-options"] == "DENY"
    assert live.headers["referrer-policy"] == "no-referrer"
    assert live.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"

    code = f"SEC-{uuid.uuid4().hex[:8].upper()}"
    control = await client.post(
        f"{base}/controls",
        headers=admin,
        json={
            "control_code": code,
            "title": '=HYPERLINK("https://synthetic.invalid","Synthetic")',
            "description": "Synthetic control for security regression coverage.",
            "control_domain": "Security regression",
            "control_type": "Preventive",
            "owner_membership_id": str(admin_membership_id),
            "implementation_status": "planned",
            "review_date": (datetime.now(UTC).date() + timedelta(days=30)).isoformat(),
        },
    )
    assert control.status_code == 201, control.text

    export = await client.get(f"{base}/reports/exports/controls.csv", headers=admin)
    assert export.status_code == 200, export.text
    assert export.headers["content-disposition"] == (
        'attachment; filename="grc-nexus-controls-synthetic-demo.csv"'
    )
    assert export.headers["cache-control"] == "private, no-store"
    assert export.headers["x-content-type-options"] == "nosniff"
    assert export.headers["x-data-classification"] == "synthetic-demo"
    assert "'=HYPERLINK(" in export.text
    assert "\n=HYPERLINK(" not in export.text
