import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, verify_runtime_database_role
from app.db_bootstrap import TABLE_GRANTS, ensure_app_role
from app.main import create_app

pytestmark = pytest.mark.integration

APP_TEST_ROLE = "grc_nexus_app_test"


@pytest.mark.asyncio
async def test_app_role_has_least_privilege_grants(
    database_url: str,
    app_database_url: str,
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with owner_session_factory() as session:
        attributes = (
            await session.execute(
                text(
                    "SELECT rolsuper, rolbypassrls, rolcanlogin, rolinherit "
                    "FROM pg_roles WHERE rolname = :role"
                ),
                {"role": APP_TEST_ROLE},
            )
        ).one()
        assert tuple(attributes) == (False, False, True, False)

        tables = [
            row[0]
            for row in (
                await session.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            ).all()
        ]
        for table in tables:
            expected = {
                privilege.strip()
                for privilege in TABLE_GRANTS.get(table, "").split(",")
                if privilege.strip()
            }
            for privilege in (
                "SELECT",
                "INSERT",
                "UPDATE",
                "DELETE",
                "TRUNCATE",
                "REFERENCES",
                "TRIGGER",
            ):
                allowed = await session.scalar(
                    text("SELECT has_table_privilege(:role, :table, :privilege)"),
                    {"role": APP_TEST_ROLE, "table": table, "privilege": privilege},
                )
                assert allowed is (privilege in expected), (table, privilege)

        await session.execute(text("GRANT DELETE ON TABLE organizations TO grc_nexus_app_test"))
        await session.commit()

    await ensure_app_role(database_url, app_database_url)

    async with owner_session_factory() as session:
        stale_grant = await session.scalar(
            text("SELECT has_table_privilege('grc_nexus_app_test', 'organizations', 'DELETE')")
        )
    assert stale_grant is False


@pytest.mark.asyncio
async def test_runtime_role_check_rejects_owner_and_accepts_app_role(
    database_url: str, app_database_url: str
) -> None:
    app_settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=app_database_url,
        log_level="WARNING",
        api_docs_enabled=False,
    )
    app_engine = create_engine(app_settings)
    try:
        await verify_runtime_database_role(app_engine)
    finally:
        await app_engine.dispose()

    application = create_app(app_settings)
    async with application.router.lifespan_context(application):
        pass

    owner_settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=database_url,
        log_level="WARNING",
        api_docs_enabled=False,
    )
    owner_engine = create_engine(owner_settings)
    try:
        with pytest.raises(RuntimeError, match="runtime database role"):
            await verify_runtime_database_role(owner_engine)
    finally:
        await owner_engine.dispose()

    owner_application = create_app(owner_settings)
    with pytest.raises(RuntimeError, match="runtime database role"):
        async with owner_application.router.lifespan_context(owner_application):
            pass
