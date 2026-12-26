"""PostgreSQL integration tests for notifications and approvals.

These tests target /api/v1/notifications and /api/v1/approvals. The coordinator
must include app.modules.notifications.router.router in the central API router.
"""

import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.identity.models import Permission, Role, RolePermission

pytestmark = pytest.mark.integration


def headers(subject: str, *, organization_id: object | None = None) -> dict[str, str]:
    result = {"X-Dev-User": subject}
    if organization_id is not None:
        result["X-Organization-ID"] = str(organization_id)
    return result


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


@pytest.fixture
async def approval_permission(
    owner_session_factory: async_sessionmaker[AsyncSession],
    phase1_data: dict[str, object],
) -> None:
    """Grant approval.decide on acme's admin role for a clean seeded database."""

    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    async with owner_session_factory() as session:
        permission = await session.scalar(
            select(Permission).where(Permission.code == "approval.decide")
        )
        role = await session.scalar(
            select(Role).where(
                Role.tenant_id == org_a,
                Role.name == "Organization Administrator",
            )
        )
        assert permission is not None
        assert role is not None
        existing = await session.scalar(
            select(RolePermission.role_id).where(
                RolePermission.role_id == role.id,
                RolePermission.permission_id == permission.id,
            )
        )
        if existing is None:
            session.add(
                RolePermission(
                    tenant_id=org_a,
                    role_id=role.id,
                    permission_id=permission.id,
                )
            )
            await session.commit()


async def _create_document(
    client: httpx.AsyncClient, *, org_id: object, admin_headers: dict[str, str], code: str
) -> str:
    response = await client.post(
        f"/api/v1/organizations/{org_id}/documents",
        headers=admin_headers,
        json={
            "document_code": code,
            "title": f"Synthetic notification policy {code}",
            "description": "Synthetic document for the approval workflow.",
            "document_type": "policy",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


@pytest.mark.asyncio
async def test_notification_and_approval_workflow_tenant_scope_and_audit(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    approval_permission: None,
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    member_membership_id = memberships[("synthetic-acme", "dev-acme-member")]
    globex_admin_headers = headers("dev-globex-admin", organization_id=org_b)
    admin_headers = headers("dev-acme-admin", organization_id=org_a)
    member_headers = headers("dev-acme-member", organization_id=org_a)

    document_id = await _create_document(
        rls_client, org_id=org_a, admin_headers=admin_headers, code="ACME-APR-001"
    )

    created = await rls_client.post(
        "/api/v1/approvals",
        headers=member_headers,
        json={
            "resource_type": "document",
            "resource_id": document_id,
            "title": "Approve synthetic policy",
            "reason": "Required for the synthetic release gate.",
        },
    )
    assert created.status_code == 201, created.text
    approval = created.json()
    approval_id = approval["id"]
    assert approval["status"] == "pending"
    assert approval["requested_by"]["id"] == str(member_membership_id)
    assert approval["decided_by"] is None
    assert approval["decision_note"] is None
    assert approval["decided_at"] is None

    admin_notifications = await rls_client.get(
        "/api/v1/notifications?unread_only=true", headers=admin_headers
    )
    assert admin_notifications.status_code == 200, admin_notifications.text
    admin_body = admin_notifications.json()
    assert admin_body["unread_count"] == 1
    assert len(admin_body["items"]) == 1
    notification = admin_body["items"][0]
    notification_id = notification["id"]
    assert notification["category"] == "approval"
    assert notification["link_path"] == "/approvals"
    assert notification["read_at"] is None

    member_notifications = await rls_client.get("/api/v1/notifications", headers=member_headers)
    assert member_notifications.status_code == 200
    assert member_notifications.json() == {"items": [], "unread_count": 0}

    denied_list = await rls_client.get("/api/v1/approvals", headers=member_headers)
    assert denied_list.status_code == 403
    assert denied_list.json()["error"]["code"] == "permission_denied"

    listing = await rls_client.get("/api/v1/approvals", headers=admin_headers)
    assert listing.status_code == 200, listing.text
    items = listing.json()["items"]
    assert [item["id"] for item in items] == [approval_id]
    assert items[0]["requested_by"]["id"] == str(member_membership_id)

    approved = await rls_client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=admin_headers,
        json={"decision": "approved", "note": "Approved synthetic request."},
    )
    assert approved.status_code == 200, approved.text
    decided = approved.json()
    assert decided["status"] == "approved"
    assert decided["decided_by"]["id"] == str(admin_membership_id)
    assert decided["decision_note"] == "Approved synthetic request."
    assert decided["decided_at"] is not None

    repeat = await rls_client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=admin_headers,
        json={"decision": "rejected", "note": "Second synthetic decision."},
    )
    assert repeat.status_code == 409
    assert repeat.json()["error"]["code"] == "conflict"

    member_notifications = await rls_client.get("/api/v1/notifications", headers=member_headers)
    assert member_notifications.status_code == 200
    member_body = member_notifications.json()
    assert member_body["unread_count"] == 1
    decision_notification = member_body["items"][0]
    assert decision_notification["title"].startswith("Approval approved:")
    assert decision_notification["read_at"] is None

    read_one = await rls_client.post(
        f"/api/v1/notifications/{decision_notification['id']}/read",
        headers=member_headers,
    )
    assert read_one.status_code == 200
    assert read_one.json()["read_at"] is not None
    read_again = await rls_client.post(
        f"/api/v1/notifications/{decision_notification['id']}/read",
        headers=member_headers,
    )
    assert read_again.status_code == 200
    assert read_again.json()["read_at"] == read_one.json()["read_at"]

    read_all = await rls_client.post("/api/v1/notifications/read-all", headers=admin_headers)
    assert read_all.status_code == 200
    assert read_all.json()["marked_read"] == 1
    after_read_all = await rls_client.get("/api/v1/notifications", headers=admin_headers)
    assert after_read_all.status_code == 200
    assert after_read_all.json()["unread_count"] == 0

    cross_read = await rls_client.post(
        f"/api/v1/notifications/{notification_id}/read",
        headers=globex_admin_headers,
    )
    assert cross_read.status_code == 404
    cross_notifications = await rls_client.get(
        "/api/v1/notifications", headers=headers("dev-globex-admin", organization_id=org_a)
    )
    assert cross_notifications.status_code == 403
    assert cross_notifications.json()["error"]["code"] == "tenant_access_denied"
    cross_approvals = await rls_client.get(
        "/api/v1/approvals", headers=headers("dev-globex-admin", organization_id=org_a)
    )
    assert cross_approvals.status_code == 403
    assert cross_approvals.json()["error"]["code"] == "tenant_access_denied"

    async with owner_session_factory() as session:
        events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == uuid.UUID(approval_id),
                    AuditEvent.entity_type == "approval_request",
                )
            )
        )
        assert sorted(event.action for event in events) == [
            "approval.decided",
            "approval.requested",
        ]


@pytest.mark.asyncio
async def test_approval_validation_self_approval_and_org_resolution(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    approval_permission: None,
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    admin_headers = headers("dev-acme-admin", organization_id=org_a)
    member_headers = headers("dev-acme-member", organization_id=org_a)

    document_id = await _create_document(
        rls_client, org_id=org_a, admin_headers=admin_headers, code="ACME-APR-002"
    )
    missing_resource = await rls_client.post(
        "/api/v1/approvals",
        headers=member_headers,
        json={
            "resource_type": "document",
            "resource_id": str(uuid.uuid4()),
            "title": "Approve missing document",
            "reason": "Synthetic validation check.",
        },
    )
    assert missing_resource.status_code == 422
    assert missing_resource.json()["error"]["code"] == "validation_error"

    unknown_type = await rls_client.post(
        "/api/v1/approvals",
        headers=member_headers,
        json={
            "resource_type": "unknown",
            "resource_id": document_id,
            "title": "Approve unknown resource",
            "reason": "Synthetic validation check.",
        },
    )
    assert unknown_type.status_code == 422
    assert unknown_type.json()["error"]["code"] == "validation_error"

    invalid_org = await rls_client.get(
        "/api/v1/approvals",
        headers=headers("dev-acme-admin", organization_id="not-a-uuid"),
    )
    assert invalid_org.status_code == 400
    assert invalid_org.json()["error"]["code"] == "invalid_organization"

    # Single-membership users can omit organization selection.
    own_request = await rls_client.post(
        "/api/v1/approvals",
        headers=headers("dev-acme-admin"),
        json={
            "resource_type": "document",
            "resource_id": document_id,
            "title": "Approve own synthetic policy",
            "reason": "Synthetic self-approval check.",
        },
    )
    assert own_request.status_code == 201, own_request.text
    own_id = own_request.json()["id"]

    self_decision = await rls_client.post(
        f"/api/v1/approvals/{own_id}/decision",
        headers=admin_headers,
        json={"decision": "approved", "note": "Synthetic self-approval attempt."},
    )
    assert self_decision.status_code == 403
    assert self_decision.json()["error"]["code"] == "self_approval_forbidden"

    own_notifications = await rls_client.get("/api/v1/notifications", headers=admin_headers)
    assert own_notifications.status_code == 200
    assert own_notifications.json()["unread_count"] == 1
    limited = await rls_client.get(
        "/api/v1/notifications?limit=1&unread_only=true", headers=admin_headers
    )
    assert limited.status_code == 200
    assert limited.json()["unread_count"] == 1
    assert len(limited.json()["items"]) == 1
