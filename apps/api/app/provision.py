"""Operator CLI for provisioning a tenant organization and its first administrator.

This command is intended for staging and production operators. It uses the separate
DATABASE_ADMIN_URL connection and does not run synthetic demo seeds.
"""

import argparse
import asyncio
import re
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditEvent, validate_audit_metadata
from app.core.config import Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    RolePermission,
    User,
)
from app.modules.identity.service import DEFAULT_ROLE_DEFINITIONS, create_default_roles
from app.modules.organizations.models import Organization

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ADMIN_ROLE_NAME = "Organization Administrator"

# Additional grants beyond the Phase 1 default role definitions. The administrator
# receives every permission in the migrated catalog. Missing codes are skipped so
# the command stays compatible with partially migrated databases only after the
# core catalog check below passes.
_ADDITIONAL_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "Auditor": (
        "framework.read",
        "control.read",
        "soa.export",
        "risk.read",
        "evidence.read",
        "evidence.review",
        "document.read",
        "document.approve",
        "audit_program.read",
        "audit_program.manage",
        "finding.close",
        "action.read",
        "action.approve",
        "report.read",
        "report.export",
        "asset.read",
        "risk.accept",
        "vendor.read",
        "quarantine.read",
        "integration.read",
        "privacy.read",
        "automation.read",
        "remediation.read",
        "governance.read",
    ),
    "Member": (
        "framework.read",
        "control.read",
        "risk.read",
        "action.read",
        "action.manage",
        "document.read",
        "asset.read",
        "vendor.read",
        "integration.read",
        "privacy.read",
        "automation.read",
        "remediation.read",
        "governance.read",
    ),
}


class ProvisioningError(RuntimeError):
    """A safe, operator-facing provisioning failure."""


@dataclass(frozen=True)
class ProvisioningSpec:
    organization_name: str
    organization_slug: str
    admin_email: str
    admin_subject: str
    admin_display_name: str


@dataclass(frozen=True)
class ProvisioningResult:
    organization_id: uuid.UUID
    organization_slug: str
    user_id: uuid.UUID
    membership_id: uuid.UUID
    admin_role_id: uuid.UUID
    roles_created: int
    permissions_granted: int


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.provision",
        description=(
            "Create an organization, its three default roles, and the first active "
            "Organization Administrator membership. Requires DATABASE_ADMIN_URL."
        ),
    )
    parser.add_argument("--organization-name", required=True, help="Organization display name.")
    parser.add_argument(
        "--organization-slug",
        required=True,
        help="Lowercase URL slug using letters, digits, and single hyphens.",
    )
    parser.add_argument("--admin-email", required=True, help="First administrator email address.")
    parser.add_argument(
        "--admin-subject",
        required=True,
        help="OIDC subject claim that identifies the first administrator.",
    )
    parser.add_argument(
        "--admin-display-name", required=True, help="First administrator display name."
    )
    return parser


def build_provisioning_spec(
    *,
    organization_name: str,
    organization_slug: str,
    admin_email: str,
    admin_subject: str,
    admin_display_name: str,
) -> ProvisioningSpec:
    name = organization_name.strip()
    if not name or len(name) > 200:
        raise ProvisioningError("Organization name must be between 1 and 200 characters.")

    slug = organization_slug.strip()
    if len(slug) > 100 or not _SLUG_PATTERN.fullmatch(slug):
        raise ProvisioningError(
            "Organization slug must use lowercase letters, digits, and single hyphens."
        )

    email = admin_email.strip().lower()
    if len(email) > 320 or not _EMAIL_PATTERN.fullmatch(email):
        raise ProvisioningError("Admin email must be a valid email address.")

    subject = admin_subject.strip()
    if not subject or len(subject) > 255:
        raise ProvisioningError("Admin subject must be between 1 and 255 characters.")

    display_name = admin_display_name.strip()
    if not display_name or len(display_name) > 200:
        raise ProvisioningError("Admin display name must be between 1 and 200 characters.")

    return ProvisioningSpec(
        organization_name=name,
        organization_slug=slug,
        admin_email=email,
        admin_subject=subject,
        admin_display_name=display_name,
    )


def _conflict_message(exc: IntegrityError) -> str:
    details = str(exc.orig).lower()
    if "organizations" in details and "slug" in details:
        return "An organization with this slug already exists."
    if "users" in details and "email" in details:
        return "A user with this admin email already exists."
    if "identity_provider_subject" in details:
        return "A user with this admin subject already exists."
    return "Provisioning conflict: the organization slug or admin user already exists."


async def provision_tenant(session: AsyncSession, spec: ProvisioningSpec) -> ProvisioningResult:
    """Create the tenant records in one transaction; caller supplies a fresh session."""
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    membership_id = uuid.uuid4()

    try:
        async with session.begin():
            # Set the tenant context inside the transaction so forced RLS policies
            # also accept records created by a non-superuser migration/operator role.
            await session.execute(
                text(
                    "SELECT set_config('app.tenant_id', :tenant_id, true), "
                    "set_config('app.user_id', :user_id, true)"
                ),
                {"tenant_id": str(tenant_id), "user_id": str(user_id)},
            )

            permission_by_code = {
                permission.code: permission
                for permission in (await session.scalars(select(Permission))).all()
            }
            if not permission_by_code:
                raise ProvisioningError(
                    "Permission catalog is empty. Run database migrations before provisioning."
                )
            required_base_codes = {
                code.value for _, _, codes in DEFAULT_ROLE_DEFINITIONS for code in codes
            }
            if not required_base_codes.issubset(permission_by_code):
                raise ProvisioningError(
                    "Permission catalog is incomplete. Run database migrations before provisioning."
                )

            existing_email = await session.scalar(
                select(User.id).where(User.email == spec.admin_email)
            )
            if existing_email is not None:
                raise ProvisioningError("A user with this admin email already exists.")
            existing_subject = await session.scalar(
                select(User.id).where(User.identity_provider_subject == spec.admin_subject)
            )
            if existing_subject is not None:
                raise ProvisioningError("A user with this admin subject already exists.")

            session.add(
                Organization(
                    id=tenant_id,
                    name=spec.organization_name,
                    slug=spec.organization_slug,
                    status="active",
                    timezone="UTC",
                    default_locale="en",
                )
            )
            session.add(
                User(
                    id=user_id,
                    identity_provider_subject=spec.admin_subject,
                    email=spec.admin_email,
                    display_name=spec.admin_display_name,
                    status="active",
                )
            )
            await session.flush()

            session.add(
                OrganizationMembership(
                    id=membership_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    status="active",
                )
            )
            await session.flush()

            roles = await create_default_roles(session, tenant_id)
            base_codes = {
                name: {code.value for code in codes} for name, _, codes in DEFAULT_ROLE_DEFINITIONS
            }
            granted = 0
            for role_name, role in roles.items():
                if role_name == _ADMIN_ROLE_NAME:
                    desired_codes: set[str] = set(permission_by_code)
                else:
                    desired_codes = set(_ADDITIONAL_ROLE_PERMISSIONS.get(role_name, ()))
                for code in sorted(desired_codes - base_codes.get(role_name, set())):
                    permission = permission_by_code.get(code)
                    if permission is None:
                        continue
                    session.add(
                        RolePermission(
                            tenant_id=tenant_id,
                            role_id=role.id,
                            permission_id=permission.id,
                        )
                    )
                    granted += 1

            admin_role = roles[_ADMIN_ROLE_NAME]
            session.add(
                MembershipRole(
                    tenant_id=tenant_id,
                    membership_id=membership_id,
                    role_id=admin_role.id,
                )
            )
            await session.flush()

            session.add(
                AuditEvent(
                    tenant_id=tenant_id,
                    actor_user_id=user_id,
                    actor_membership_id=membership_id,
                    action="organization.provisioned",
                    entity_type="organization",
                    entity_id=tenant_id,
                    safe_metadata=validate_audit_metadata({"source": "operator_cli"}),
                )
            )
            await session.flush()
    except IntegrityError as exc:
        raise ProvisioningError(_conflict_message(exc)) from None

    return ProvisioningResult(
        organization_id=tenant_id,
        organization_slug=spec.organization_slug,
        user_id=user_id,
        membership_id=membership_id,
        admin_role_id=admin_role.id,
        roles_created=len(roles),
        permissions_granted=granted,
    )


async def provision_with_settings(settings: Settings, spec: ProvisioningSpec) -> ProvisioningResult:
    if settings.database_admin_url is None:
        raise ProvisioningError("DATABASE_ADMIN_URL is required for tenant provisioning.")
    engine = create_engine(settings, admin=True)
    try:
        session_factory = create_session_factory(engine)
        async with session_factory() as session:
            return await provision_tenant(session, spec)
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        spec = build_provisioning_spec(
            organization_name=args.organization_name,
            organization_slug=args.organization_slug,
            admin_email=args.admin_email,
            admin_subject=args.admin_subject,
            admin_display_name=args.admin_display_name,
        )
        settings = get_settings()
    except ProvisioningError as exc:
        print(f"Provisioning failed: {exc}", file=sys.stderr)
        return 1
    except ValidationError:
        print(
            "Provisioning failed: invalid configuration. Check the API settings.",
            file=sys.stderr,
        )
        return 1

    try:
        result = asyncio.run(provision_with_settings(settings, spec))
    except ProvisioningError as exc:
        print(f"Provisioning failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Provisioning failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and run the migrations.",
            file=sys.stderr,
        )
        return 1

    print(
        f"Provisioned organization '{result.organization_slug}' "
        f"({result.organization_id}) with admin {spec.admin_email} "
        f"(membership {result.membership_id}, roles created: {result.roles_created})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
