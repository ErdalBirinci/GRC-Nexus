import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.identity.models import MembershipRole, Permission, Role, RolePermission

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


@pytest.mark.asyncio
async def test_authentication_and_two_tenant_organization_scope(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]

    unauthenticated = await rls_client.get("/api/v1/organizations")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "authentication_required"

    acme_list = await rls_client.get("/api/v1/organizations", headers=headers("dev-acme-admin"))
    globex_list = await rls_client.get("/api/v1/organizations", headers=headers("dev-globex-admin"))
    assert acme_list.status_code == 200
    assert globex_list.status_code == 200
    assert [item["slug"] for item in acme_list.json()["items"]] == ["synthetic-acme"]
    assert [item["slug"] for item in globex_list.json()["items"]] == ["synthetic-globex"]

    detail = await rls_client.get(
        f"/api/v1/organizations/{org_a}", headers=headers("dev-acme-admin")
    )
    assert detail.status_code == 200
    assert detail.json()["name"] == "Synthetic Acme"

    for path in (
        f"/api/v1/organizations/{org_b}",
        f"/api/v1/organizations/{org_b}/memberships",
        f"/api/v1/organizations/{org_b}/roles",
        f"/api/v1/organizations/{org_b}/audit-events",
    ):
        response = await rls_client.get(path, headers=headers("dev-acme-admin"))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "tenant_access_denied"

    unknown = await rls_client.get(
        f"/api/v1/organizations/{uuid.uuid4()}", headers=headers("dev-acme-admin")
    )
    assert unknown.status_code == 403


@pytest.mark.asyncio
async def test_disabled_auth_rejects_dev_header(
    app_database_url: str, phase1_data: dict[str, object]
) -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=app_database_url,
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/api/v1/organizations", headers=headers("dev-acme-admin"))
    finally:
        await application.state.engine.dispose()

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_required"


@pytest.mark.asyncio
async def test_permissions_enforced_for_member_and_auditor(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]

    member_headers = headers("dev-acme-member")
    auditor_headers = headers("dev-acme-auditor")
    admin_headers = headers("dev-acme-admin")

    assert (
        await rls_client.get(f"/api/v1/organizations/{org_a}", headers=member_headers)
    ).status_code == 200
    memberships = await rls_client.get(
        f"/api/v1/organizations/{org_a}/memberships", headers=member_headers
    )
    assert memberships.status_code == 200
    emails = {item["email"] for item in memberships.json()["items"]}
    assert emails == {
        "admin@synthetic-acme.test",
        "member@synthetic-acme.test",
        "auditor@synthetic-acme.test",
    }
    assert (
        await rls_client.get(f"/api/v1/organizations/{org_a}/audit-events", headers=member_headers)
    ).status_code == 403
    assert (
        await rls_client.patch(
            f"/api/v1/organizations/{org_a}", headers=member_headers, json={"name": "Denied"}
        )
    ).status_code == 403
    assert (
        await rls_client.post(
            f"/api/v1/organizations/{org_a}/roles",
            headers=member_headers,
            json={"name": "Denied Role", "permission_codes": ["organization.read"]},
        )
    ).status_code == 403

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=auditor_headers
    )
    assert audit.status_code == 200
    assert audit.json()["items"] == []
    assert (
        await rls_client.patch(
            f"/api/v1/organizations/{org_a}", headers=auditor_headers, json={"name": "Denied"}
        )
    ).status_code == 403

    admin_memberships = await rls_client.get(
        f"/api/v1/organizations/{org_a}/memberships", headers=admin_headers
    )
    assert admin_memberships.status_code == 200
    assert len(admin_memberships.json()["items"]) == 3


@pytest.mark.asyncio
async def test_organization_update_is_audited_and_validated(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    users = phase1_data["users"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(users, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]

    updated = await rls_client.patch(
        f"/api/v1/organizations/{org_a}",
        headers=headers("dev-acme-admin", "req-org-update-1"),
        json={"name": "Synthetic Acme Renamed"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Synthetic Acme Renamed"

    invalid = await rls_client.patch(
        f"/api/v1/organizations/{org_a}",
        headers=headers("dev-acme-admin"),
        json={"timezone": "Mars/Olympus"},
    )
    assert invalid.status_code == 422
    assert "Mars/Olympus" not in invalid.text

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=headers("dev-acme-admin")
    )
    assert audit.status_code == 200
    items = audit.json()["items"]
    assert len(items) == 1
    event = items[0]
    assert event["action"] == "organization.updated"
    assert event["entity_type"] == "organization"
    assert event["entity_id"] == str(org_a)
    assert event["actor_user_id"] == str(users["dev-acme-admin"])
    assert event["actor_membership_id"] == str(memberships[("synthetic-acme", "dev-acme-admin")])
    assert event["request_id"] == "req-org-update-1"
    assert event["safe_metadata"] == {"fields": ["name"]}


@pytest.mark.asyncio
async def test_role_changes_are_audited_and_tenant_scoped(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    admin_headers = headers("dev-acme-admin")
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    member_role_id = roles[("synthetic-acme", "Member")]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    globex_admin_role_id = roles[("synthetic-globex", "Organization Administrator")]

    assigned = await rls_client.put(
        f"/api/v1/organizations/{org_a}/memberships/{member_id}/roles",
        headers=headers("dev-acme-admin", "req-role-assign-1"),
        json={"role_ids": [str(auditor_role_id)]},
    )
    assert assigned.status_code == 200
    assert [role["name"] for role in assigned.json()["roles"]] == ["Auditor"]

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    items = audit.json()["items"]
    assert len(items) == 1
    event = items[0]
    assert event["action"] == "membership.roles_changed"
    assert event["entity_id"] == str(member_id)
    assert event["request_id"] == "req-role-assign-1"
    assert event["safe_metadata"] == {
        "added_role_ids": [str(auditor_role_id)],
        "removed_role_ids": [str(member_role_id)],
    }

    member_audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=headers("dev-acme-member")
    )
    assert member_audit.status_code == 200
    assert len(member_audit.json()["items"]) == 1

    globex_audit = await rls_client.get(
        f"/api/v1/organizations/{org_b}/audit-events", headers=headers("dev-globex-admin")
    )
    assert globex_audit.status_code == 200
    assert globex_audit.json()["items"] == []

    cross_tenant_role = await rls_client.put(
        f"/api/v1/organizations/{org_a}/memberships/{member_id}/roles",
        headers=admin_headers,
        json={"role_ids": [str(globex_admin_role_id)]},
    )
    assert cross_tenant_role.status_code == 422
    assert cross_tenant_role.json()["error"]["code"] == "validation_error"

    suspended = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/memberships/{member_id}",
        headers=headers("dev-acme-admin", "req-suspend-1"),
        json={"status": "suspended"},
    )
    assert suspended.status_code == 200
    assert suspended.json()["status"] == "suspended"
    denied = await rls_client.get(
        f"/api/v1/organizations/{org_a}", headers=headers("dev-acme-member")
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "tenant_access_denied"

    suspension_audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    assert [item["action"] for item in suspension_audit.json()["items"]] == [
        "membership.status_changed",
        "membership.roles_changed",
    ]
    assert suspension_audit.json()["items"][0]["safe_metadata"] == {
        "from": "active",
        "to": "suspended",
    }


@pytest.mark.asyncio
async def test_role_crud_and_privilege_escalation_are_blocked(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    memberships = phase1_data["memberships"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    admin_headers = headers("dev-acme-admin")

    created = await rls_client.post(
        f"/api/v1/organizations/{org_a}/roles",
        headers=admin_headers,
        json={
            "name": "Evidence Reviewer",
            "description": "Review role",
            "permission_codes": ["organization.read", "user.read"],
        },
    )
    assert created.status_code == 201
    role_id = created.json()["id"]
    assert created.json()["permissions"] == ["organization.read", "user.read"]

    updated = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/roles/{role_id}",
        headers=admin_headers,
        json={
            "description": "Updated review role",
            "permission_codes": ["organization.read", "user.read", "audit.read"],
        },
    )
    assert updated.status_code == 200
    assert "audit.read" in updated.json()["permissions"]

    duplicate = await rls_client.post(
        f"/api/v1/organizations/{org_a}/roles",
        headers=admin_headers,
        json={"name": "Evidence Reviewer", "permission_codes": ["organization.read"]},
    )
    assert duplicate.status_code == 409

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    assert [item["action"] for item in audit.json()["items"]] == [
        "role.updated",
        "role.created",
    ]

    permissions = {
        permission.code: permission for permission in await _all_permissions(owner_session_factory)
    }
    async with owner_session_factory() as session:
        custom_role = Role(
            tenant_id=org_a,
            name="Role Manager",
            description="Limited role manager for escalation tests.",
            scope_type="organization",
        )
        session.add(custom_role)
        await session.flush()
        for code in ("organization.read", "user.read", "role.read", "role.manage"):
            session.add(
                RolePermission(
                    tenant_id=org_a,
                    role_id=custom_role.id,
                    permission_id=permissions[code].id,
                )
            )
        member_id = memberships[("synthetic-acme", "dev-acme-member")]
        session.add(
            MembershipRole(
                tenant_id=org_a,
                membership_id=member_id,
                role_id=custom_role.id,
            )
        )
        await session.commit()

    limited_headers = headers("dev-acme-member")
    escalated = await rls_client.post(
        f"/api/v1/organizations/{org_a}/roles",
        headers=limited_headers,
        json={
            "name": "Escalated Role",
            "permission_codes": ["role.read", "audit.read"],
        },
    )
    assert escalated.status_code == 403
    assert "cannot grant permissions" in escalated.json()["error"]["message"]

    safe = await rls_client.post(
        f"/api/v1/organizations/{org_a}/roles",
        headers=limited_headers,
        json={"name": "Safe Custom Role", "permission_codes": ["role.read"]},
    )
    assert safe.status_code == 201
    safe_role_id = safe.json()["id"]

    safe_update = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/roles/{safe_role_id}",
        headers=limited_headers,
        json={"permission_codes": ["role.read", "audit.read"]},
    )
    assert safe_update.status_code == 403

    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    escalated_assignment = await rls_client.put(
        f"/api/v1/organizations/{org_a}/memberships/{member_id}/roles",
        headers=limited_headers,
        json={"role_ids": [str(auditor_role_id)]},
    )
    assert escalated_assignment.status_code == 403
    assert "cannot assign roles" in escalated_assignment.json()["error"]["message"]

    member_list = await rls_client.get(
        f"/api/v1/organizations/{org_a}/memberships", headers=admin_headers
    )
    member_item = next(
        item
        for item in member_list.json()["items"]
        if item["email"] == "member@synthetic-acme.test"
    )
    assert {role["name"] for role in member_item["roles"]} == {"Member", "Role Manager"}


@pytest.mark.asyncio
async def test_role_lockout_guards(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    memberships = phase1_data["memberships"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    admin_role_id = roles[("synthetic-acme", "Organization Administrator")]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    limited_headers = headers("dev-acme-member")
    admin_headers = headers("dev-acme-admin")

    await _assign_role(
        owner_session_factory,
        org_a,
        member_id,
        role_name="Limited Role Manager",
        codes=("organization.read", "user.read", "role.read", "role.manage"),
    )

    protected_edit = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/roles/{auditor_role_id}",
        headers=limited_headers,
        json={"description": "Denied edit"},
    )
    assert protected_edit.status_code == 403
    assert "cannot modify roles" in protected_edit.json()["error"]["message"]

    protected_member = await rls_client.put(
        f"/api/v1/organizations/{org_a}/memberships/{admin_membership_id}/roles",
        headers=limited_headers,
        json={"role_ids": [str(admin_role_id)]},
    )
    assert protected_member.status_code == 403
    assert "cannot change roles" in protected_member.json()["error"]["message"]

    self_roles = await rls_client.put(
        f"/api/v1/organizations/{org_a}/memberships/{admin_membership_id}/roles",
        headers=admin_headers,
        json={"role_ids": [str(auditor_role_id)]},
    )
    assert self_roles.status_code == 409
    assert "cannot change your own role assignments" in self_roles.json()["error"]["message"]

    self_suspend = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/memberships/{admin_membership_id}",
        headers=admin_headers,
        json={"status": "suspended"},
    )
    assert self_suspend.status_code == 409

    admin_role_edit = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/roles/{admin_role_id}",
        headers=admin_headers,
        json={"permission_codes": ["organization.read"]},
    )
    assert admin_role_edit.status_code == 409
    assert "assigned to your own membership" in admin_role_edit.json()["error"]["message"]

    role_list = await rls_client.get(f"/api/v1/organizations/{org_a}/roles", headers=admin_headers)
    admin_role = next(
        item for item in role_list.json()["items"] if item["name"] == "Organization Administrator"
    )
    assert len(admin_role["permissions"]) == 49
    assert {
        "remediation.read",
        "remediation.manage",
        "framework.manage",
        "governance.read",
        "governance.manage",
        "privacy.read",
        "privacy.manage",
        "integration.read",
        "integration.manage",
        "automation.read",
        "automation.manage",
        "report.read",
        "report.export",
        "audit_program.read",
        "audit_program.manage",
        "finding.close",
        "action.read",
        "action.manage",
        "action.approve",
        "framework.read",
        "control.read",
        "control.manage",
        "assessment.manage",
        "soa.export",
        "risk.read",
        "risk.manage",
        "evidence.read",
        "evidence.manage",
        "evidence.review",
        "document.read",
        "document.manage",
        "document.approve",
    } <= set(admin_role["permissions"])
    await _assign_role(
        owner_session_factory,
        org_a,
        member_id,
        role_name="User Manager",
        codes=("organization.read", "user.read", "user.manage"),
    )
    limited_suspend = await rls_client.patch(
        f"/api/v1/organizations/{org_a}/memberships/{admin_membership_id}",
        headers=limited_headers,
        json={"status": "suspended"},
    )
    assert limited_suspend.status_code == 403
    assert "cannot change the status" in limited_suspend.json()["error"]["message"]

    member_list = await rls_client.get(
        f"/api/v1/organizations/{org_a}/memberships", headers=admin_headers
    )
    admin_item = next(
        item for item in member_list.json()["items"] if item["id"] == str(admin_membership_id)
    )
    assert admin_item["status"] == "active"
    assert [role["name"] for role in admin_item["roles"]] == ["Organization Administrator"]


async def _assign_role(
    session_factory: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    *,
    role_name: str,
    codes: tuple[str, ...],
) -> uuid.UUID:
    permissions = {
        permission.code: permission for permission in await _all_permissions(session_factory)
    }
    async with session_factory() as session:
        role = Role(tenant_id=org_id, name=role_name, description=role_name)
        session.add(role)
        await session.flush()
        for code in codes:
            session.add(
                RolePermission(
                    tenant_id=org_id,
                    role_id=role.id,
                    permission_id=permissions[code].id,
                )
            )
        session.add(
            MembershipRole(
                tenant_id=org_id,
                membership_id=membership_id,
                role_id=role.id,
            )
        )
        await session.commit()
        return role.id


async def _all_permissions(
    session_factory: async_sessionmaker[AsyncSession],
) -> list[Permission]:
    async with session_factory() as session:
        return list(await session.scalars(select(Permission)))
