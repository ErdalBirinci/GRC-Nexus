"""PostgreSQL integration tests for tenant-scoped user invitations."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.identity.invitations import hash_invitation_token
from app.modules.identity.models import (
    MembershipRole,
    OrganizationInvitation,
    Permission,
    Role,
    RolePermission,
)

pytestmark = pytest.mark.integration


def headers(subject: str, request_id: str | None = None) -> dict[str, str]:
    result = {"X-Dev-User": subject}
    if request_id:
        result["X-Request-ID"] = request_id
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


async def _give_inviter_role(
    owner_session_factory: async_sessionmaker[AsyncSession],
    tenant_id: object,
    membership_id: object,
) -> object:
    async with owner_session_factory() as session:
        permissions = {
            permission.code: permission for permission in await session.scalars(select(Permission))
        }
        role = Role(
            tenant_id=tenant_id,
            name="Inviter",
            description="Can invite users with limited permissions.",
            scope_type="organization",
        )
        session.add(role)
        await session.flush()
        for code in ("organization.read", "user.read", "user.manage"):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role.id,
                    permission_id=permissions[code].id,
                )
            )
        session.add(
            MembershipRole(
                tenant_id=tenant_id,
                membership_id=membership_id,
                role_id=role.id,
            )
        )
        await session.commit()
        return role.id


@pytest.mark.asyncio
async def test_invitation_lifecycle_rbac_privilege_checks_and_audit(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    globex_admin_role_id = roles[("synthetic-globex", "Organization Administrator")]
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    inviter_role_id = await _give_inviter_role(owner_session_factory, org_a, member_id)

    base = f"/api/v1/organizations/{org_a}/invitations"
    member_headers = headers("dev-acme-member")
    admin_headers = headers("dev-acme-admin")

    denied_create = await rls_client.post(
        base,
        headers=member_headers,
        json={"email": "denied@example.test", "role_id": str(auditor_role_id)},
    )
    assert denied_create.status_code == 403, denied_create.text
    assert denied_create.json()["error"]["code"] == "permission_denied"

    listing = await rls_client.get(base, headers=member_headers)
    assert listing.status_code == 200
    assert listing.json() == {"items": []}

    cross_tenant_role = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "new.person@example.test", "role_id": str(globex_admin_role_id)},
    )
    assert cross_tenant_role.status_code == 422

    escalated = await rls_client.post(
        base,
        headers=member_headers,
        json={"email": "escalated@example.test", "role_id": str(auditor_role_id)},
    )
    assert escalated.status_code == 403
    assert "cannot invite users" in escalated.json()["error"]["message"]

    created = await rls_client.post(
        base,
        headers=headers("dev-acme-admin", "req-invite-create-1"),
        json={"email": " New.Person@Example.Test ", "role_id": str(auditor_role_id)},
    )
    assert created.status_code == 201
    created_body = created.json()
    invitation_id = created_body["id"]
    token = created_body["token"]
    assert created_body["email"] == "new.person@example.test"
    assert created_body["status"] == "pending"
    assert created_body["role"] == {"id": str(auditor_role_id), "name": "Auditor"}
    assert created_body["invited_by_membership_id"] == str(
        memberships[("synthetic-acme", "dev-acme-admin")]
    )
    assert token
    assert token not in created.text.replace(f'"token":"{token}"', "")

    async with owner_session_factory() as session:
        stored = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.id == invitation_id)
        )
        assert stored is not None
        assert stored.token_hash == hash_invitation_token(token)
        assert stored.token_hash != token
        assert stored.tenant_id == org_a
        assert stored.email == "new.person@example.test"
        assert stored.role_id == auditor_role_id
        assert stored.accepted_at is None
        assert stored.revoked_at is None

    duplicate = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "NEW.PERSON@example.test", "role_id": str(auditor_role_id)},
    )
    assert duplicate.status_code == 409

    limited_create = await rls_client.post(
        base,
        headers=member_headers,
        json={"email": "allowed@example.test", "role_id": str(inviter_role_id)},
    )
    assert limited_create.status_code == 201
    allowed_id = limited_create.json()["id"]
    revoked_allowed = await rls_client.post(f"{base}/{allowed_id}/revoke", headers=member_headers)
    assert revoked_allowed.status_code == 200

    listed = await rls_client.get(base, headers=admin_headers)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 2
    assert all("token" not in item and "token_hash" not in item for item in items)
    pending_item = next(item for item in items if item["id"] == invitation_id)
    assert pending_item["status"] == "pending"

    resend = await rls_client.post(
        f"{base}/{invitation_id}/resend",
        headers=headers("dev-acme-admin", "req-invite-resend-1"),
    )
    assert resend.status_code == 200
    resent_body = resend.json()
    new_token = resent_body["token"]
    assert new_token != token
    assert resent_body["status"] == "pending"
    assert resent_body["accepted_at"] is None
    async with owner_session_factory() as session:
        stored_after_resend = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.id == invitation_id)
        )
        assert stored_after_resend is not None
        assert stored_after_resend.token_hash == hash_invitation_token(new_token)
        assert stored_after_resend.token_hash != hash_invitation_token(token)

    revoked = await rls_client.post(
        f"{base}/{invitation_id}/revoke",
        headers=headers("dev-acme-admin", "req-invite-revoke-1"),
    )
    assert revoked.status_code == 200
    revoked_body = revoked.json()
    assert revoked_body["status"] == "revoked"
    assert revoked_body["revoked_at"] is not None
    assert "token" not in revoked_body

    second_revoke = await rls_client.post(f"{base}/{invitation_id}/revoke", headers=admin_headers)
    assert second_revoke.status_code == 409
    resend_revoked = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert resend_revoked.status_code == 409

    globex_list = await rls_client.get(
        f"/api/v1/organizations/{org_b}/invitations", headers=headers("dev-globex-admin")
    )
    assert globex_list.status_code == 200
    assert globex_list.json() == {"items": []}

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    assert audit.status_code == 200
    events = audit.json()["items"]
    actions = [event["action"] for event in events]
    assert "invitation.created" in actions
    assert "invitation.resent" in actions
    assert "invitation.revoked" in actions
    created_event = next(event for event in events if event["request_id"] == "req-invite-create-1")
    assert created_event["action"] == "invitation.created"
    assert created_event["entity_type"] == "organization_invitation"
    assert created_event["entity_id"] == invitation_id
    assert created_event["safe_metadata"] == {
        "email": "new.person@example.test",
        "role_id": str(auditor_role_id),
    }
    assert token not in str(events)
    assert new_token not in str(events)


@pytest.mark.asyncio
async def test_expired_invitation_is_audited_and_can_be_resent(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    users = phase1_data["users"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(users, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "expired.person@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    old_token = created.json()["token"]

    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        await session.execute(
            update(OrganizationInvitation)
            .where(OrganizationInvitation.id == invitation_id)
            .values(
                created_at=now - timedelta(hours=2),
                expires_at=now - timedelta(hours=1),
            )
        )
        await session.commit()

    listing = await rls_client.get(base, headers=headers("dev-acme-auditor"))
    assert listing.status_code == 200
    item = next(entry for entry in listing.json()["items"] if entry["id"] == invitation_id)
    assert item["status"] == "expired"
    async with owner_session_factory() as session:
        expired_row = await session.get(OrganizationInvitation, invitation_id)
        assert expired_row is not None
        assert expired_row.status == "expired"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    assert {event.action for event in events} == {
        "invitation.expired",
        "invitation.created",
    }
    expired_event = next(event for event in events if event.action == "invitation.expired")
    assert expired_event.actor_user_id == users["dev-acme-admin"]
    assert expired_event.actor_membership_id == memberships[("synthetic-acme", "dev-acme-admin")]

    expired_revoke = await rls_client.post(f"{base}/{invitation_id}/revoke", headers=admin_headers)
    assert expired_revoke.status_code == 409

    resent = await rls_client.post(
        f"{base}/{invitation_id}/resend",
        headers=headers("dev-acme-admin", "req-invite-resend-expired"),
    )
    assert resent.status_code == 200
    resent_body = resent.json()
    assert resent_body["status"] == "pending"
    assert resent_body["token"] != old_token
    assert datetime.fromisoformat(resent_body["expires_at"]) > now
    async with owner_session_factory() as session:
        stored = await session.get(OrganizationInvitation, invitation_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.token_hash == hash_invitation_token(resent_body["token"])
        events = list(
            await session.scalars(
                select(AuditEvent)
                .where(AuditEvent.entity_id == invitation_id)
                .order_by(AuditEvent.occurred_at.asc())
            )
        )
    assert "invitation.expired" in {event.action for event in events}
    assert "invitation.resent" in {event.action for event in events}
