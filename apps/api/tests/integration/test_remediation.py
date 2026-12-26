"""PostgreSQL integration tests for remediation SLA escalations."""

from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.notifications.models import Notification

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def remediation_context(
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


async def test_remediation_scan_notifies_idempotently_and_resolves(
    remediation_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = remediation_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = remediation_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = str(phase1["organizations"]["synthetic-acme"])
    globex_id = str(phase1["organizations"]["synthetic-globex"])
    member_membership_id = str(phase1["memberships"][("synthetic-acme", "dev-acme-member")])
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")

    action = await client.post(
        f"/api/v1/organizations/{org_id}/actions",
        headers=admin,
        json={
            "action_code": "SLA-ACT-001",
            "title": "Synthetic overdue corrective action",
            "description": "Synthetic remediation item for SLA testing.",
            "owner_membership_id": member_membership_id,
            "priority": "high",
            "due_date": "2026-12-01",
        },
    )
    assert action.status_code == 201, action.text
    vendor = await client.post(
        f"/api/v1/vendors?organization_id={org_id}",
        headers=admin,
        json={
            "vendor_code": "SLA-VEND-001",
            "name": "Synthetic overdue vendor",
            "criticality": "critical",
            "owner_membership_id": member_membership_id,
            "next_review_at": "2026-12-01",
        },
    )
    assert vendor.status_code == 201, vendor.text

    scan_params = {"organization_id": org_id, "as_of": "2027-01-15"}
    member_scan = await client.post(
        "/api/v1/remediation/escalations/scan", headers=member, params=scan_params
    )
    assert member_scan.status_code == 403
    forbidden_org = await client.post(
        "/api/v1/remediation/escalations/scan",
        headers=admin,
        params={"organization_id": globex_id, "as_of": "2027-01-15"},
    )
    assert forbidden_org.status_code == 403

    scanned = await client.post(
        "/api/v1/remediation/escalations/scan", headers=admin, params=scan_params
    )
    assert scanned.status_code == 200, scanned.text
    body = scanned.json()
    assert body["total"] >= 3
    by_source = {(item["source_type"], item["source_reference"]): item for item in body["items"]}
    assert ("action", "SLA-ACT-001") in by_source
    assert ("dsr", "DSR-2026-001") in by_source
    assert ("vendor_review", "SLA-VEND-001") in by_source
    action_item = by_source[("action", "SLA-ACT-001")]
    assert action_item["severity"] == "high"
    assert action_item["status"] == "notified"
    assert action_item["notified_at"] is not None
    assert action_item["owner_display_name"] == "Acme Synthetic Member"
    assert action_item["days_overdue"] == 45
    assert by_source[("vendor_review", "SLA-VEND-001")]["severity"] == "critical"
    assert by_source[("dsr", "DSR-2026-001")]["severity"] == "high"

    async with owner_session_factory() as session:
        first_count = await session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.tenant_id == org_id, Notification.category == "remediation")
        )
    assert first_count is not None and first_count >= 3

    rescanned = await client.post(
        "/api/v1/remediation/escalations/scan", headers=admin, params=scan_params
    )
    assert rescanned.status_code == 200, rescanned.text
    assert rescanned.json()["total"] == body["total"]
    async with owner_session_factory() as session:
        second_count = await session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.tenant_id == org_id, Notification.category == "remediation")
        )
    assert second_count == first_count

    listed = await client.get(
        "/api/v1/remediation/escalations",
        headers=auditor,
        params={"organization_id": org_id},
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == body["total"]
    member_listed = await client.get(
        "/api/v1/remediation/escalations",
        headers=member,
        params={"organization_id": org_id},
    )
    assert member_listed.status_code == 200, member_listed.text

    escalation_id = action_item["id"]
    member_resolve = await client.patch(
        f"/api/v1/remediation/escalations/{escalation_id}",
        headers=member,
        params={"organization_id": org_id},
        json={"status": "resolved"},
    )
    assert member_resolve.status_code == 403
    resolved = await client.patch(
        f"/api/v1/remediation/escalations/{escalation_id}",
        headers=admin,
        params={"organization_id": org_id},
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"] is not None

    rescanned_after_resolve = await client.post(
        "/api/v1/remediation/escalations/scan", headers=admin, params=scan_params
    )
    assert rescanned_after_resolve.status_code == 200, rescanned_after_resolve.text
    resolved_item = next(
        item for item in rescanned_after_resolve.json()["items"] if item["id"] == escalation_id
    )
    assert resolved_item["status"] == "resolved"
    assert resolved_item["resolved_at"] is not None

    filtered = await client.get(
        "/api/v1/remediation/escalations",
        headers=admin,
        params={"organization_id": org_id, "status": "resolved"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    missing = await client.patch(
        "/api/v1/remediation/escalations/00000000-0000-4000-8000-000000000000",
        headers=admin,
        params={"organization_id": org_id},
        json={"status": "resolved"},
    )
    assert missing.status_code == 404
