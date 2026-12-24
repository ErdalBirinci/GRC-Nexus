import asyncio

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command

pytestmark = pytest.mark.integration

TENANT_TABLES = (
    "organizations",
    "organization_memberships",
    "roles",
    "role_permissions",
    "membership_roles",
    "audit_events",
    "organization_invitations",
)


def _run_sql(database_url: str, *statements: str) -> None:
    async def run() -> None:
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as connection:
                for statement in statements:
                    await connection.execute(text(statement))
        finally:
            await engine.dispose()

    asyncio.run(run())


def _fetch_all(database_url: str, statement: str) -> list[tuple[object, ...]]:
    async def run() -> list[tuple[object, ...]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                result = await connection.execute(text(statement))
                return [tuple(row) for row in result.all()]
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _table_exists(database_url: str, table_name: str) -> bool:
    rows = _fetch_all(database_url, f"SELECT to_regclass('public.{table_name}')")
    return rows[0][0] is not None


def test_there_is_one_migration_head(alembic_config: Config) -> None:
    heads = ScriptDirectory.from_config(alembic_config).get_heads()

    assert heads == ["0005_organization_invitations"]


def test_clean_install_downgrade_and_reinstall(alembic_config: Config, database_url: str) -> None:
    _run_sql(
        database_url,
        "DROP SCHEMA public CASCADE",
        "CREATE SCHEMA public",
    )

    command.upgrade(alembic_config, "head")
    for table in (
        *TENANT_TABLES,
        "users",
        "permissions",
        "seed_runs",
        "alembic_version",
        "oidc_login_transactions",
        "user_sessions",
    ):
        assert _table_exists(database_url, table) is True

    rls_rows = _fetch_all(
        database_url,
        """
        SELECT relname, relrowsecurity, relforcerowsecurity
        FROM pg_class
        WHERE relname IN (
            'organizations',
            'organization_memberships',
            'roles',
            'role_permissions',
            'membership_roles',
            'audit_events',
            'organization_invitations'
        )
        """,
    )
    assert len(rls_rows) == len(TENANT_TABLES)
    assert all(row[1] is True and row[2] is True for row in rls_rows)

    permission_count = _fetch_all(database_url, "SELECT count(*) FROM permissions")[0][0]
    assert permission_count == 7

    hardening_constraints = {
        row[0]
        for row in _fetch_all(
            database_url,
            """
            SELECT conname FROM pg_constraint
            WHERE conname IN (
                'uq_organization_memberships_tenant_id_user',
                'ck_audit_events_actor_pair_valid',
                'fk_audit_events_tenant_actor_membership_user'
            )
            """,
        )
    }
    assert len(hardening_constraints) == 3

    auth_policies = _fetch_all(
        database_url,
        """
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'audit_events'
          AND policyname = 'auth_event_insert'
        """,
    )
    assert auth_policies == [("auth_event_insert",)]

    invitation_policies = _fetch_all(
        database_url,
        """
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'organization_invitations'
        ORDER BY policyname
        """,
    )
    assert invitation_policies == [
        ("invitation_token_accept",),
        ("tenant_isolation",),
    ]

    command.downgrade(alembic_config, "base")
    assert _table_exists(database_url, "organizations") is False
    assert _table_exists(database_url, "organization_invitations") is False
    assert _table_exists(database_url, "audit_events") is False
    assert _table_exists(database_url, "seed_runs") is False
    assert _table_exists(database_url, "oidc_login_transactions") is False
    assert _table_exists(database_url, "user_sessions") is False

    command.upgrade(alembic_config, "head")
    assert _table_exists(database_url, "organizations") is True
    assert _table_exists(database_url, "audit_events") is True
