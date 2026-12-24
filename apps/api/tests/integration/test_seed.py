from collections.abc import AsyncIterator

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.modules.identity.models import OrganizationMembership, Role, User
from app.modules.organizations.models import Organization
from app.platform.models import SeedRun
from app.seed import (
    FOUNDATION_SEED,
    PHASE1_DEMO_SEED,
    SeedConflictError,
    SeedManifest,
    run_seed,
)

pytestmark = pytest.mark.integration


@pytest.fixture
async def db_engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=database_url,
        log_level="WARNING",
    )
    engine = create_engine(settings)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session_factory(
    db_engine: AsyncEngine, clean_database: None
) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(db_engine)


@pytest.mark.asyncio
async def test_seed_is_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    first = await run_seed(session_factory)
    second = await run_seed(session_factory)

    assert first.status == "applied"
    assert first.name == FOUNDATION_SEED.name
    assert first.row_count == 0
    assert second.status == "already_applied"

    async with session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(SeedRun))
        stored = await session.scalar(select(SeedRun).where(SeedRun.name == FOUNDATION_SEED.name))

    assert count == 1
    assert stored is not None
    assert stored.seed_version == FOUNDATION_SEED.version
    assert stored.checksum == FOUNDATION_SEED.checksum
    assert len(stored.checksum) == 64


@pytest.mark.asyncio
async def test_phase1_seed_creates_two_isolated_demo_tenants(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    first = await run_seed(session_factory, PHASE1_DEMO_SEED)
    second = await run_seed(session_factory, PHASE1_DEMO_SEED)

    assert first.status == "applied"
    assert first.row_count > 0
    assert second.status == "already_applied"

    async with session_factory() as session:
        organizations = (await session.scalars(select(Organization))).all()
        users = (await session.scalars(select(User))).all()
        memberships = (await session.scalars(select(OrganizationMembership))).all()
        roles = (await session.scalars(select(Role))).all()

    assert {organization.slug for organization in organizations} == {
        "synthetic-acme",
        "synthetic-globex",
    }
    assert len(users) == 5
    assert len(memberships) == 5
    assert len(roles) == 6
    assert len({organization.id for organization in organizations}) == 2


@pytest.mark.asyncio
async def test_seed_refuses_to_overwrite_a_different_version(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await run_seed(session_factory)
    changed = SeedManifest(
        name=FOUNDATION_SEED.name,
        version="phase0.2",
        synthetic_only=True,
    )

    with pytest.raises(SeedConflictError, match="different version or checksum"):
        await run_seed(session_factory, changed)

    async with session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(SeedRun))
    assert count == 1


@pytest.mark.asyncio
async def test_seed_rejects_non_synthetic_manifests(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    manifest = SeedManifest(name="not-allowed", version="1", synthetic_only=False)

    with pytest.raises(ValueError, match="Only synthetic seed manifests"):
        await run_seed(session_factory, manifest)

    async with session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(SeedRun))
    assert count == 0
