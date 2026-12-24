import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.core.tenant_context import set_current_tenant_setting, set_current_user_setting
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Role,
    RolePermission,
)
from app.modules.organizations.models import Organization

pytestmark = pytest.mark.integration


@pytest.fixture
async def app_session_factory(
    app_database_url: str,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=app_database_url,
        log_level="WARNING",
        database_pool_size=1,
        database_max_overflow=0,
    )
    engine = create_engine(settings)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_rls_requires_context_and_resets_between_transactions(
    app_session_factory: async_sessionmaker[AsyncSession], phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]

    async with app_session_factory() as session:
        for model in (Organization, OrganizationMembership, Role, AuditEvent):
            assert (await session.scalars(select(model))).all() == []

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        assert [row.id for row in (await session.scalars(select(Organization))).all()] == [org_a]
        assert set(await session.scalars(select(OrganizationMembership.tenant_id))) == {org_a}
        assert set(await session.scalars(select(Role.tenant_id))) == {org_a}
        await session.commit()

    async with app_session_factory() as session:
        assert (await session.scalars(select(Organization))).all() == []
        assert (await session.scalars(select(OrganizationMembership))).all() == []

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_b)
        assert [row.id for row in (await session.scalars(select(Organization))).all()] == [org_b]
        assert set(await session.scalars(select(OrganizationMembership.tenant_id))) == {org_b}
        await session.commit()


@pytest.mark.asyncio
async def test_own_membership_policy_only_exposes_own_organizations(
    app_session_factory: async_sessionmaker[AsyncSession], phase1_data: dict[str, object]
) -> None:
    users = phase1_data["users"]
    organizations = phase1_data["organizations"]
    assert isinstance(users, dict)
    assert isinstance(organizations, dict)
    user_id = users["dev-acme-admin"]

    async with app_session_factory() as session:
        await set_current_user_setting(session, user_id)
        organizations_seen = (await session.scalars(select(Organization))).all()
        memberships_seen = (await session.scalars(select(OrganizationMembership))).all()
        roles_seen = (await session.scalars(select(Role))).all()

    assert {organization.slug for organization in organizations_seen} == {"synthetic-acme"}
    assert {membership.user_id for membership in memberships_seen} == {user_id}
    assert roles_seen == []


@pytest.mark.asyncio
async def test_tenant_context_hides_other_orgs_for_a_multi_org_user(
    app_session_factory: async_sessionmaker[AsyncSession],
    owner_session_factory: async_sessionmaker[AsyncSession],
    phase1_data: dict[str, object],
) -> None:
    organizations = phase1_data["organizations"]
    users = phase1_data["users"]
    assert isinstance(organizations, dict)
    assert isinstance(users, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    user_id = users["dev-acme-admin"]

    async with owner_session_factory() as session:
        session.add(
            OrganizationMembership(
                id=uuid.uuid4(),
                tenant_id=org_b,
                user_id=user_id,
                status="active",
            )
        )
        await session.commit()

    async with app_session_factory() as session:
        await set_current_user_setting(session, user_id)
        organizations_seen = (await session.scalars(select(Organization))).all()
        memberships_seen = (await session.scalars(select(OrganizationMembership))).all()
        await session.commit()

    assert {organization.id for organization in organizations_seen} == {org_a, org_b}
    assert {membership.tenant_id for membership in memberships_seen} == {org_a, org_b}

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        await set_current_user_setting(session, user_id)
        organizations_seen = (await session.scalars(select(Organization))).all()
        memberships_seen = (await session.scalars(select(OrganizationMembership))).all()
        await session.commit()

    assert [organization.id for organization in organizations_seen] == [org_a]
    assert {membership.tenant_id for membership in memberships_seen} == {org_a}


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_reads_writes_and_links(
    app_session_factory: async_sessionmaker[AsyncSession], phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    role_b = roles[("synthetic-globex", "Organization Administrator")]

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        assert await session.get(Organization, org_b) is None
        updated_org = await session.execute(
            update(Organization).where(Organization.id == org_b).values(name="Tampered")
        )
        updated_role = await session.execute(
            update(Role).where(Role.id == role_b).values(name="Tampered Role")
        )
        deleted_permissions = await session.execute(
            delete(RolePermission).where(RolePermission.tenant_id == org_b)
        )
        deleted_membership_roles = await session.execute(
            delete(MembershipRole).where(MembershipRole.tenant_id == org_b)
        )
        await session.commit()
    assert updated_org.rowcount == 0
    assert updated_role.rowcount == 0
    assert deleted_permissions.rowcount == 0
    assert deleted_membership_roles.rowcount == 0

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        with pytest.raises(DBAPIError):
            await session.execute(delete(Organization).where(Organization.id == org_b))

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        session.add(Role(tenant_id=org_b, name="Blocked Role"))
        with pytest.raises(DBAPIError):
            await session.flush()

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        session.add(
            MembershipRole(
                tenant_id=org_a,
                membership_id=memberships[("synthetic-acme", "dev-acme-member")],
                role_id=role_b,
            )
        )
        with pytest.raises(DBAPIError):
            await session.flush()


@pytest.mark.asyncio
async def test_audit_events_are_tenant_scoped_and_append_only(
    app_session_factory: async_sessionmaker[AsyncSession], phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    users = phase1_data["users"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(users, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    user_a = users["dev-acme-admin"]
    membership_a = memberships[("synthetic-acme", "dev-acme-admin")]
    membership_a_member = memberships[("synthetic-acme", "dev-acme-member")]

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        await set_current_user_setting(session, user_a)
        event = AuditEvent(
            tenant_id=org_a,
            actor_user_id=user_a,
            actor_membership_id=membership_a,
            action="test.created",
            entity_type="test_entity",
            entity_id=None,
            safe_metadata={"note": "ok"},
        )
        session.add(event)
        await session.commit()
        event_id = event.id

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        events = (await session.scalars(select(AuditEvent))).all()
        assert [stored.id for stored in events] == [event_id]

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_b)
        assert (await session.scalars(select(AuditEvent))).all() == []

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        with pytest.raises(DBAPIError):
            await session.execute(
                update(AuditEvent).where(AuditEvent.id == event_id).values(action="tampered")
            )

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        with pytest.raises(DBAPIError):
            await session.execute(delete(AuditEvent).where(AuditEvent.id == event_id))

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        await set_current_user_setting(session, user_a)
        session.add(
            AuditEvent(
                tenant_id=org_b,
                actor_user_id=user_a,
                actor_membership_id=membership_a,
                action="test.blocked",
                entity_type="test_entity",
                entity_id=None,
            )
        )
        with pytest.raises(DBAPIError):
            await session.flush()

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        await set_current_user_setting(session, user_a)
        session.add(
            AuditEvent(
                tenant_id=org_a,
                actor_user_id=users["dev-globex-admin"],
                actor_membership_id=memberships[("synthetic-globex", "dev-globex-admin")],
                action="test.cross_tenant_actor",
                entity_type="test_entity",
                entity_id=None,
            )
        )
        with pytest.raises(DBAPIError):
            await session.flush()

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        await set_current_user_setting(session, user_a)
        session.add(
            AuditEvent(
                tenant_id=org_a,
                actor_user_id=user_a,
                actor_membership_id=membership_a_member,
                action="test.mismatched_actor",
                entity_type="test_entity",
                entity_id=None,
            )
        )
        with pytest.raises(DBAPIError):
            await session.flush()

    async with app_session_factory() as session:
        await set_current_tenant_setting(session, org_a)
        await set_current_user_setting(session, user_a)
        session.add(
            AuditEvent(
                tenant_id=org_a,
                actor_user_id=None,
                actor_membership_id=None,
                action="test.missing_actor",
                entity_type="test_entity",
                entity_id=None,
            )
        )
        with pytest.raises(DBAPIError):
            await session.flush()
