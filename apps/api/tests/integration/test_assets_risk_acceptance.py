"""Integration tests for the asset register and risk acceptance approval workflow."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.assets.models import Asset
from app.modules.identity.models import Permission, Role, RolePermission
from app.modules.risks.models import Risk, RiskAcceptance

pytestmark = pytest.mark.integration

GRANTS = {
    "Organization Administrator": ("asset.read", "asset.manage", "risk.accept"),
    "Auditor": ("asset.read", "risk.accept"),
    "Member": ("asset.read",),
}


def headers(subject: str, request_id: str | None = None) -> dict[str, str]:
    result = {"X-Dev-User": subject}
    if request_id:
        result["X-Request-ID"] = request_id
    return result


async def _grant_permissions(
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with owner_session_factory() as session:
        permissions = {
            permission.code: permission for permission in await session.scalars(select(Permission))
        }
        roles = list(await session.scalars(select(Role)))
        existing = {
            (row.role_id, row.permission_id)
            for row in await session.scalars(select(RolePermission))
        }
        for role in roles:
            for code in GRANTS.get(role.name, ()):
                permission = permissions[code]
                if (role.id, permission.id) in existing:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=role.tenant_id,
                        role_id=role.id,
                        permission_id=permission.id,
                    )
                )
        await session.commit()


async def _delete_test_rows(
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with owner_session_factory() as session:
        await session.execute(delete(RiskAcceptance))
        await session.execute(update(Risk).values(asset_id=None))
        await session.execute(delete(Asset))
        await session.commit()


@pytest.fixture
async def assets_context(
    app_database_url: str,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[dict[str, object]]:
    await _grant_permissions(owner_session_factory)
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
            yield {"client": client, "phase1": phase1_data}
    finally:
        await application.state.engine.dispose()
        await _delete_test_rows(owner_session_factory)


@pytest.mark.asyncio
async def test_asset_register_crud_permissions_and_tenant_isolation(
    assets_context: dict[str, object],
) -> None:
    client = assets_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = assets_context["phase1"]
    assert isinstance(phase1, dict)
    organizations = phase1["organizations"]
    memberships = phase1["memberships"]
    assert isinstance(organizations, dict) and isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    globex_member_id = memberships[("synthetic-globex", "dev-globex-member")]
    base = f"/api/v1/organizations/{org_a}/assets"
    globex_base = f"/api/v1/organizations/{org_b}/assets"
    admin = headers("dev-acme-admin", "req-asset-create-1")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    created = await client.post(
        base,
        headers=admin,
        json={
            "asset_code": " acme-pay-01 ",
            "name": " Payment gateway ",
            "description": "Synthetic externally exposed payment service.",
            "asset_type": "application",
            "criticality": "high",
            "owner_membership_id": str(member_id),
        },
    )
    assert created.status_code == 201, created.text
    asset = created.json()
    asset_id = asset["id"]
    assert asset["asset_code"] == "ACME-PAY-01"
    assert asset["name"] == "Payment gateway"
    assert asset["asset_type"] == "application"
    assert asset["criticality"] == "high"
    assert asset["status"] == "active"
    assert asset["owner"]["display_name"] == "Acme Synthetic Member"

    duplicate = await client.post(
        base,
        headers=admin,
        json={"asset_code": "ACME-PAY-01", "name": "Duplicate asset"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    invalid_owner = await client.post(
        base,
        headers=admin,
        json={
            "asset_code": "ACME-PAY-02",
            "name": "Invalid owner asset",
            "owner_membership_id": str(globex_member_id),
        },
    )
    assert invalid_owner.status_code == 422
    assert invalid_owner.json()["error"]["code"] == "validation_error"

    invalid_type = await client.post(
        base,
        headers=admin,
        json={"asset_code": "ACME-PAY-03", "name": "Bad type", "asset_type": "mainframe"},
    )
    assert invalid_type.status_code == 422

    denied_member = await client.post(
        base,
        headers=member,
        json={"asset_code": "ACME-PAY-04", "name": "Member cannot create"},
    )
    assert denied_member.status_code == 403
    assert denied_member.json()["error"]["code"] == "permission_denied"

    denied_auditor = await client.post(
        base,
        headers=auditor,
        json={"asset_code": "ACME-PAY-05", "name": "Auditor cannot create"},
    )
    assert denied_auditor.status_code == 403

    second = await client.post(
        base,
        headers=admin,
        json={
            "asset_code": "ACME-CRM-01",
            "name": "CRM platform",
            "asset_type": "service",
            "criticality": "critical",
        },
    )
    assert second.status_code == 201
    second_id = second.json()["id"]

    listed = await client.get(f"{base}?q=payment", headers=member)
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert body["items"][0]["id"] == asset_id

    filtered = await client.get(f"{base}?criticality=critical&asset_type=service", headers=member)
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [second_id]

    paged = await client.get(f"{base}?page=1&page_size=1", headers=member)
    assert paged.status_code == 200
    assert paged.json()["total"] == 2
    assert len(paged.json()["items"]) == 1

    detail = await client.get(f"{base}/{asset_id}", headers=auditor)
    assert detail.status_code == 200
    assert detail.json()["asset_code"] == "ACME-PAY-01"

    patched = await client.patch(
        f"{base}/{asset_id}",
        headers=admin,
        json={
            "name": "Payment gateway (retired)",
            "criticality": "critical",
            "status": "retired",
            "owner_membership_id": None,
        },
    )
    assert patched.status_code == 200
    patched_body = patched.json()
    assert patched_body["name"] == "Payment gateway (retired)"
    assert patched_body["criticality"] == "critical"
    assert patched_body["status"] == "retired"
    assert patched_body["owner"] is None

    retired = await client.get(f"{base}?status=retired", headers=member)
    assert retired.status_code == 200
    assert [item["id"] for item in retired.json()["items"]] == [asset_id]

    denied_patch = await client.patch(
        f"{base}/{asset_id}", headers=member, json={"name": "Member update"}
    )
    assert denied_patch.status_code == 403

    globex_list = await client.get(globex_base, headers=globex_admin)
    assert globex_list.status_code == 200
    assert globex_list.json()["items"] == []
    assert globex_list.json()["total"] == 0
    assert (await client.get(f"{base}/{asset_id}", headers=globex_admin)).status_code == 403

    audit = await client.get(f"/api/v1/organizations/{org_a}/audit-events", headers=admin)
    assert audit.status_code == 200
    events = audit.json()["items"]
    created_event = next(event for event in events if event["action"] == "asset.created")
    assert created_event["request_id"] == "req-asset-create-1"
    assert created_event["entity_type"] == "asset"
    assert any(event["action"] == "asset.updated" for event in events)


@pytest.mark.asyncio
async def test_risk_asset_linkage_and_risk_acceptance_lifecycle(
    assets_context: dict[str, object],
) -> None:
    client = assets_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = assets_context["phase1"]
    assert isinstance(phase1, dict)
    organizations = phase1["organizations"]
    memberships = phase1["memberships"]
    assert isinstance(organizations, dict) and isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    base = f"/api/v1/organizations/{org_a}"
    risk_base = f"{base}/risks"
    globex_risk_base = f"/api/v1/organizations/{org_b}/risks"

    acme_asset = await client.post(
        f"{base}/assets",
        headers=admin,
        json={
            "asset_code": "ACME-PAY-10",
            "name": "Payment gateway",
            "asset_type": "application",
            "criticality": "high",
        },
    )
    assert acme_asset.status_code == 201
    acme_asset_id = acme_asset.json()["id"]
    globex_asset = await client.post(
        f"/api/v1/organizations/{org_b}/assets",
        headers=globex_admin,
        json={"asset_code": "GLX-ASSET-01", "name": "Globex service"},
    )
    assert globex_asset.status_code == 201
    globex_asset_id = globex_asset.json()["id"]

    categories = await client.get(f"{base}/risk-categories", headers=member)
    assert categories.status_code == 200
    category_id = categories.json()["items"][0]["id"]

    invalid_asset_risk = await client.post(
        risk_base,
        headers=admin,
        json={
            "risk_code": "ACME-RSK-020",
            "title": "Cross-tenant asset risk",
            "risk_statement": "A risk cannot link to another tenant's asset.",
            "category_id": category_id,
            "asset_id": globex_asset_id,
            "inherent_likelihood": 3,
            "inherent_impact": 3,
        },
    )
    assert invalid_asset_risk.status_code == 422

    created_risk = await client.post(
        risk_base,
        headers=admin,
        json={
            "risk_code": "ACME-RSK-020",
            "title": "Payment gateway outage",
            "risk_statement": "A payment gateway outage could interrupt service.",
            "category_id": category_id,
            "asset_id": acme_asset_id,
            "owner_membership_id": str(member_id),
            "inherent_likelihood": 4,
            "inherent_impact": 4,
        },
    )
    assert created_risk.status_code == 201, created_risk.text
    risk_body = created_risk.json()
    risk_id = risk_body["id"]
    assert risk_body["asset_id"] == acme_asset_id
    assert risk_body["asset"] == {
        "id": acme_asset_id,
        "asset_code": "ACME-PAY-10",
        "name": "Payment gateway",
    }

    register = await client.get(risk_base, headers=member)
    assert register.status_code == 200
    register_items = {item["id"]: item for item in register.json()["items"]}
    assert register_items[risk_id]["asset_id"] == acme_asset_id
    assert all(
        item["asset_id"] is None
        for item in register.json()["items"]
        if item["risk_code"].startswith("ACME-RSK-00")
    )

    cleared = await client.patch(f"{risk_base}/{risk_id}", headers=admin, json={"asset_id": None})
    assert cleared.status_code == 200
    assert cleared.json()["asset_id"] is None
    assert cleared.json()["asset"] is None

    relinked = await client.patch(
        f"{risk_base}/{risk_id}", headers=admin, json={"asset_id": acme_asset_id}
    )
    assert relinked.status_code == 200
    assert relinked.json()["asset"]["asset_code"] == "ACME-PAY-10"

    today = datetime.now(UTC).date()
    acceptance_base = f"{risk_base}/{risk_id}/acceptances"

    denied_request = await client.post(
        acceptance_base,
        headers=member,
        json={
            "justification": "Member cannot request acceptance.",
            "expires_at": (today + timedelta(days=90)).isoformat(),
        },
    )
    assert denied_request.status_code == 403

    past_request = await client.post(
        acceptance_base,
        headers=admin,
        json={
            "justification": "Expired request.",
            "expires_at": (today - timedelta(days=1)).isoformat(),
        },
    )
    assert past_request.status_code == 422

    empty_list = await client.get(acceptance_base, headers=member)
    assert empty_list.status_code == 200
    assert empty_list.json() == []

    created = await client.post(
        acceptance_base,
        headers=admin,
        json={
            "justification": " Accept residual risk until the migration completes. ",
            "expires_at": (today + timedelta(days=90)).isoformat(),
        },
    )
    assert created.status_code == 201, created.text
    acceptance = created.json()
    acceptance_id = acceptance["id"]
    assert acceptance["status"] == "pending"
    assert acceptance["requested_by"]["display_name"] == "Acme Synthetic Administrator"
    assert acceptance["decided_by"] is None
    assert acceptance["decided_at"] is None
    assert acceptance["justification"] == "Accept residual risk until the migration completes."

    duplicate_pending = await client.post(
        acceptance_base,
        headers=admin,
        json={
            "justification": "Second pending request.",
            "expires_at": (today + timedelta(days=90)).isoformat(),
        },
    )
    assert duplicate_pending.status_code == 409

    listed = await client.get(acceptance_base, headers=member)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [acceptance_id]

    self_decision = await client.post(
        f"{acceptance_base}/{acceptance_id}/decision",
        headers=admin,
        json={"decision": "approved", "decision_note": "Self approval attempt."},
    )
    assert self_decision.status_code == 403
    assert self_decision.json()["error"]["code"] == "self_approval_forbidden"

    denied_decision = await client.post(
        f"{acceptance_base}/{acceptance_id}/decision",
        headers=member,
        json={"decision": "approved"},
    )
    assert denied_decision.status_code == 403

    approved = await client.post(
        f"{acceptance_base}/{acceptance_id}/decision",
        headers=auditor,
        json={"decision": "approved", "decision_note": "Accepted by the auditor."},
    )
    assert approved.status_code == 200, approved.text
    approved_body = approved.json()
    assert approved_body["status"] == "approved"
    assert approved_body["decided_by"]["display_name"] == "Acme Synthetic Auditor"
    assert approved_body["decision_note"] == "Accepted by the auditor."
    assert approved_body["decided_at"] is not None

    decided_again = await client.post(
        f"{acceptance_base}/{acceptance_id}/decision",
        headers=auditor,
        json={"decision": "rejected"},
    )
    assert decided_again.status_code == 409

    risk_detail = await client.get(f"{risk_base}/{risk_id}", headers=admin)
    assert risk_detail.status_code == 200
    detail_body = risk_detail.json()
    assert detail_body["status"] == "accepted"
    assert detail_body["status_history"][0]["to_status"] == "accepted"
    assert detail_body["status_history"][0]["note"] == "Risk acceptance approved"
    assert detail_body["acceptances"][0]["id"] == acceptance_id
    assert detail_body["acceptances"][0]["status"] == "approved"

    second_risk = await client.post(
        risk_base,
        headers=admin,
        json={
            "risk_code": "ACME-RSK-021",
            "title": "Supplier continuity gap",
            "risk_statement": "A supplier continuity gap could delay recovery.",
            "category_id": category_id,
            "inherent_likelihood": 2,
            "inherent_impact": 3,
        },
    )
    assert second_risk.status_code == 201
    second_risk_id = second_risk.json()["id"]
    second_risk_status = second_risk.json()["status"]
    second_acceptance = await client.post(
        f"{risk_base}/{second_risk_id}/acceptances",
        headers=admin,
        json={
            "justification": "Time-bound acceptance while the continuity plan is tested.",
            "expires_at": (today + timedelta(days=30)).isoformat(),
        },
    )
    assert second_acceptance.status_code == 201
    second_acceptance_id = second_acceptance.json()["id"]

    rejected = await client.post(
        f"{risk_base}/{second_risk_id}/acceptances/{second_acceptance_id}/decision",
        headers=auditor,
        json={"decision": "rejected", "decision_note": "A treatment plan is required."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["decided_by"]["display_name"] == "Acme Synthetic Auditor"

    second_detail = await client.get(f"{risk_base}/{second_risk_id}", headers=admin)
    assert second_detail.status_code == 200
    assert second_detail.json()["status"] == second_risk_status
    assert second_detail.json()["acceptances"][0]["status"] == "rejected"

    reopened = await client.post(
        f"{risk_base}/{second_risk_id}/acceptances",
        headers=admin,
        json={
            "justification": "Revised acceptance request after treatment review.",
            "expires_at": (today + timedelta(days=60)).isoformat(),
        },
    )
    assert reopened.status_code == 201

    assert (
        await client.get(f"{risk_base}/{risk_id}/acceptances", headers=globex_admin)
    ).status_code == 403
    globex_risks = await client.get(globex_risk_base, headers=globex_admin)
    assert globex_risks.status_code == 200
    globex_risk_id = globex_risks.json()["items"][0]["id"]
    cross_tenant_acceptance = await client.post(
        f"{globex_risk_base}/{globex_risk_id}/acceptances/{acceptance_id}/decision",
        headers=globex_admin,
        json={"decision": "approved"},
    )
    assert cross_tenant_acceptance.status_code == 404

    audit = await client.get(f"{base}/audit-events", headers=admin)
    assert audit.status_code == 200
    actions = [event["action"] for event in audit.json()["items"]]
    assert actions.count("risk.acceptance_requested") == 3
    assert actions.count("risk.acceptance_decided") == 2
