from collections.abc import AsyncIterator

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.organizations.models import Organization
from app.provision import (
    ProvisioningError,
    ProvisioningSpec,
    build_provisioning_spec,
    provision_tenant,
)

pytestmark = pytest.mark.integration


@pytest.fixture
async def provision_session_factory(
    clean_database: None,
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield owner_session_factory


def make_spec(**overrides: str) -> ProvisioningSpec:
    values = {
        "organization_name": "Operator Tenant",
        "organization_slug": "operator-tenant",
        "admin_email": "admin@operator.test",
        "admin_subject": "oidc|operator-admin",
        "admin_display_name": "Operator Admin",
    }
    values.update(overrides)
    return build_provisioning_spec(**values)


@pytest.mark.asyncio
async def test_provision_tenant_creates_org_roles_admin_membership_and_audit(
    provision_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    spec = make_spec()
    async with provision_session_factory() as session:
        result = await provision_tenant(session, spec)

    async with provision_session_factory() as session:
        organization = await session.get(Organization, result.organization_id)
        user = await session.get(User, result.user_id)
        membership = await session.get(OrganizationMembership, result.membership_id)
        roles = (
            await session.scalars(select(Role).where(Role.tenant_id == result.organization_id))
        ).all()
        role_by_name = {role.name: role for role in roles}
        admin_links = (
            await session.scalars(
                select(MembershipRole).where(MembershipRole.membership_id == result.membership_id)
            )
        ).all()
        admin_permissions = set(
            (
                await session.scalars(
                    select(Permission.code)
                    .join(RolePermission, RolePermission.permission_id == Permission.id)
                    .where(RolePermission.role_id == role_by_name["Organization Administrator"].id)
                )
            ).all()
        )
        auditor_permissions = set(
            (
                await session.scalars(
                    select(Permission.code)
                    .join(RolePermission, RolePermission.permission_id == Permission.id)
                    .where(RolePermission.role_id == role_by_name["Auditor"].id)
                )
            ).all()
        )
        member_permissions = set(
            (
                await session.scalars(
                    select(Permission.code)
                    .join(RolePermission, RolePermission.permission_id == Permission.id)
                    .where(RolePermission.role_id == role_by_name["Member"].id)
                )
            ).all()
        )
        catalog = set((await session.scalars(select(Permission.code))).all())
        audit_events = (
            await session.scalars(
                select(AuditEvent).where(AuditEvent.tenant_id == result.organization_id)
            )
        ).all()
        organization_count = await session.scalar(select(func.count()).select_from(Organization))

    assert organization is not None
    assert organization.slug == "operator-tenant"
    assert organization.name == "Operator Tenant"
    assert organization.status == "active"
    assert user is not None
    assert user.email == "admin@operator.test"
    assert user.identity_provider_subject == "oidc|operator-admin"
    assert membership is not None
    assert membership.status == "active"
    assert membership.user_id == user.id
    assert set(role_by_name) == {"Organization Administrator", "Auditor", "Member"}
    assert result.roles_created == 3
    assert [link.role_id for link in admin_links] == [role_by_name["Organization Administrator"].id]
    assert admin_permissions == catalog
    assert {"risk.read", "report.read", "asset.read", "vendor.read"} <= auditor_permissions
    assert {"risk.read", "action.manage", "document.read", "asset.read", "vendor.read"} <= (
        member_permissions
    )
    assert len(audit_events) == 1
    assert audit_events[0].action == "organization.provisioned"
    assert audit_events[0].entity_id == result.organization_id
    assert audit_events[0].actor_membership_id == result.membership_id
    assert audit_events[0].safe_metadata == {"source": "operator_cli"}
    assert organization_count == 1


@pytest.mark.asyncio
async def test_provision_tenant_rejects_duplicate_slug_and_user_without_partial_writes(
    provision_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with provision_session_factory() as session:
        first = await provision_tenant(session, make_spec())

    async with provision_session_factory() as session:
        with pytest.raises(ProvisioningError, match="slug already exists"):
            await provision_tenant(
                session,
                make_spec(admin_email="second@operator.test", admin_subject="oidc|second"),
            )

    async with provision_session_factory() as session:
        with pytest.raises(ProvisioningError, match="email already exists"):
            await provision_tenant(
                session,
                make_spec(organization_slug="second-tenant", organization_name="Second Tenant"),
            )

    async with provision_session_factory() as session:
        organizations = (await session.scalars(select(Organization))).all()
        users = (await session.scalars(select(User))).all()

    assert first.organization_slug == "operator-tenant"
    assert [organization.slug for organization in organizations] == ["operator-tenant"]
    assert [user.email for user in users] == ["admin@operator.test"]
