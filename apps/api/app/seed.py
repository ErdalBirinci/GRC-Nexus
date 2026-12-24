"""Idempotent synthetic seed mechanism.

Phase 0 records a foundation seed. Phase 1 adds two synthetic organizations with
synthetic users, memberships and default roles.
"""

import asyncio
import hashlib
import json
import sys
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Role,
    User,
)
from app.modules.identity.service import DEFAULT_ROLE_DEFINITIONS, create_default_roles
from app.modules.organizations.models import Organization
from app.platform.models import SeedRun

ORGANIZATION_SPECS = (
    ("acme", "Synthetic Acme", "synthetic-acme"),
    ("globex", "Synthetic Globex", "synthetic-globex"),
)

USER_SPECS = (
    ("dev-acme-admin", "admin@synthetic-acme.test", "Acme Synthetic Administrator"),
    ("dev-acme-member", "member@synthetic-acme.test", "Acme Synthetic Member"),
    ("dev-acme-auditor", "auditor@synthetic-acme.test", "Acme Synthetic Auditor"),
    ("dev-globex-admin", "admin@synthetic-globex.test", "Globex Synthetic Administrator"),
    ("dev-globex-member", "member@synthetic-globex.test", "Globex Synthetic Member"),
)

MEMBERSHIP_SPECS = (
    ("acme", "dev-acme-admin", "Organization Administrator"),
    ("acme", "dev-acme-member", "Member"),
    ("acme", "dev-acme-auditor", "Auditor"),
    ("globex", "dev-globex-admin", "Organization Administrator"),
    ("globex", "dev-globex-member", "Member"),
)


def _phase1_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for key, name, slug in ORGANIZATION_SPECS:
        records.append({"kind": "organization", "key": key, "name": name, "slug": slug})
    for subject, email, display_name in USER_SPECS:
        records.append(
            {
                "kind": "user",
                "subject": subject,
                "email": email,
                "display_name": display_name,
            }
        )
    for name, description, codes in DEFAULT_ROLE_DEFINITIONS:
        records.append(
            {
                "kind": "default_role",
                "name": name,
                "description": description,
                "permissions": [code.value for code in codes],
            }
        )
    for org_key, subject, role_name in MEMBERSHIP_SPECS:
        records.append(
            {
                "kind": "membership",
                "organization": org_key,
                "subject": subject,
                "role": role_name,
            }
        )
    return tuple(records)


@dataclass(frozen=True)
class SeedManifest:
    name: str
    version: str
    synthetic_only: bool
    records: tuple[dict[str, object], ...] = ()

    @property
    def checksum(self) -> str:
        canonical = json.dumps(
            {
                "name": self.name,
                "version": self.version,
                "synthetic_only": self.synthetic_only,
                "records": list(self.records),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


FOUNDATION_SEED = SeedManifest(
    name="foundation-scaffold",
    version="phase0.1",
    synthetic_only=True,
)
PHASE1_DEMO_SEED = SeedManifest(
    name="phase1-demo-tenants",
    version="phase1.2",
    synthetic_only=True,
    records=_phase1_records(),
)
SEED_MANIFESTS = (FOUNDATION_SEED, PHASE1_DEMO_SEED)


@dataclass(frozen=True)
class SeedOutcome:
    status: Literal["applied", "already_applied"]
    name: str
    row_count: int


class SeedConflictError(RuntimeError):
    """Raised when an applied seed differs or the environment is not allowed."""


def _seed_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"grc-nexus:phase1:{key}")


async def _apply_foundation(_: AsyncSession) -> int:
    return 0


async def _apply_phase1_demo(session: AsyncSession) -> int:
    created = 0

    organizations: dict[str, Organization] = {}
    for key, name, slug in ORGANIZATION_SPECS:
        organization = Organization(
            id=_seed_uuid(f"organization:{slug}"),
            name=name,
            slug=slug,
            status="active",
            timezone="UTC",
            default_locale="en",
        )
        session.add(organization)
        organizations[key] = organization
        created += 1

    users: dict[str, User] = {}
    for subject, email, display_name in USER_SPECS:
        user = User(
            id=_seed_uuid(f"user:{subject}"),
            identity_provider_subject=subject,
            email=email,
            display_name=display_name,
            status="active",
        )
        session.add(user)
        users[subject] = user
        created += 1
    await session.flush()

    roles_by_org: dict[str, dict[str, Role]] = {}
    for key, organization in organizations.items():
        roles = await create_default_roles(session, organization.id)
        roles_by_org[key] = roles
        created += len(DEFAULT_ROLE_DEFINITIONS)
        created += sum(len(codes) for _, _, codes in DEFAULT_ROLE_DEFINITIONS)

    memberships: list[tuple[str, str, OrganizationMembership]] = []
    for org_key, subject, role_name in MEMBERSHIP_SPECS:
        membership = OrganizationMembership(
            id=_seed_uuid(f"membership:{org_key}:{subject}"),
            tenant_id=organizations[org_key].id,
            user_id=users[subject].id,
            status="active",
        )
        session.add(membership)
        memberships.append((org_key, role_name, membership))
        created += 1
    await session.flush()

    for org_key, role_name, membership in memberships:
        session.add(
            MembershipRole(
                tenant_id=membership.tenant_id,
                membership_id=membership.id,
                role_id=roles_by_org[org_key][role_name].id,
            )
        )
        created += 1
    await session.flush()
    return created


SeedApplier = Callable[[AsyncSession], Awaitable[int]]
_SEED_APPLIERS: dict[str, SeedApplier] = {
    FOUNDATION_SEED.name: _apply_foundation,
    PHASE1_DEMO_SEED.name: _apply_phase1_demo,
}


async def run_seed(
    session_factory: async_sessionmaker[AsyncSession],
    manifest: SeedManifest = FOUNDATION_SEED,
) -> SeedOutcome:
    if not manifest.synthetic_only:
        raise ValueError("Only synthetic seed manifests are allowed.")
    applier = _SEED_APPLIERS.get(manifest.name)
    if applier is None:
        raise SeedConflictError(f"Seed {manifest.name!r} has no applier.")

    checksum = manifest.checksum
    async with session_factory() as session:
        existing = await session.scalar(select(SeedRun).where(SeedRun.name == manifest.name))
        if existing is not None:
            return _outcome_for_existing(existing, manifest, checksum)

        row_count = await applier(session)

        session.add(
            SeedRun(
                name=manifest.name,
                seed_version=manifest.version,
                checksum=checksum,
                row_count=row_count,
            )
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            existing = await session.scalar(select(SeedRun).where(SeedRun.name == manifest.name))
            if existing is not None:
                return _outcome_for_existing(existing, manifest, checksum)
            raise SeedConflictError(
                f"Seed {manifest.name!r} could not be recorded because of a conflict."
            ) from exc

        return SeedOutcome(
            status="applied",
            name=manifest.name,
            row_count=row_count,
        )


def _outcome_for_existing(
    existing: SeedRun,
    manifest: SeedManifest,
    checksum: str,
) -> SeedOutcome:
    if existing.seed_version != manifest.version or existing.checksum != checksum:
        raise SeedConflictError(
            f"Seed {manifest.name!r} already exists with a different version or checksum."
        )
    return SeedOutcome(
        status="already_applied",
        name=existing.name,
        row_count=existing.row_count,
    )


async def run_all_seeds(
    session_factory: async_sessionmaker[AsyncSession],
) -> list[SeedOutcome]:
    return [await run_seed(session_factory, manifest) for manifest in SEED_MANIFESTS]


async def _run_all(settings: Settings) -> list[SeedOutcome]:
    if settings.app_env not in {AppEnvironment.LOCAL, AppEnvironment.TEST}:
        raise SeedConflictError(
            "Synthetic demo seeding is disabled outside local and test environments."
        )

    engine = create_engine(settings, admin=True)
    try:
        return await run_all_seeds(create_session_factory(engine))
    finally:
        await engine.dispose()


def main() -> int:
    try:
        settings = get_settings()
        outcomes = asyncio.run(_run_all(settings))
    except ValidationError:
        print("Seed failed: invalid configuration. Check the API settings.", file=sys.stderr)
        return 1
    except SeedConflictError as exc:
        print(f"Seed failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Seed failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and run the migrations.",
            file=sys.stderr,
        )
        return 1

    for outcome in outcomes:
        if outcome.status == "applied":
            print(f"Applied synthetic seed {outcome.name} with {outcome.row_count} records.")
        else:
            print(f"Seed {outcome.name} is already applied. No changes made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
