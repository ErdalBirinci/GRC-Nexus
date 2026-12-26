"""Authenticated user and tenant context resolution.

The tenant ID always comes from an active membership. The request path only names the
organization; membership is checked in PostgreSQL before tenant data is queried.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import AuthMode, Settings
from app.core.database import get_session
from app.core.errors import AppError, request_id_from
from app.core.permissions import PermissionCode
from app.modules.identity.auth import authentication_required, get_identity_provider
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.organizations.models import Organization


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    subject: str
    email: str
    display_name: str


@dataclass(frozen=True)
class TenantContext:
    organization_id: uuid.UUID
    organization_name: str
    user: CurrentUser
    membership_id: uuid.UUID
    role_ids: frozenset[uuid.UUID]
    role_names: tuple[str, ...]
    permissions: frozenset[str]
    request_id: str

    def require(self, permission: PermissionCode) -> None:
        if permission.value not in self.permissions:
            raise AppError(
                403,
                "permission_denied",
                "You do not have permission to perform this action.",
            )


async def set_current_user_setting(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(select(func.set_config("app.user_id", str(user_id), True)))


async def set_current_tenant_setting(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    await session.execute(select(func.set_config("app.tenant_id", str(tenant_id), True)))


async def restore_tenant_context(session: AsyncSession, context: TenantContext) -> None:
    """Restore transaction-local tenant settings after a service commit."""

    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CurrentUser:
    settings = cast(Settings, request.app.state.settings)
    if settings.auth_mode is AuthMode.OIDC:
        from app.modules.identity.session import resolve_oidc_session

        auth_session = await resolve_oidc_session(request, session, settings)
        await set_current_user_setting(session, auth_session.user_id)
        return CurrentUser(
            id=auth_session.user_id,
            subject=auth_session.subject,
            email=auth_session.email,
            display_name=auth_session.display_name,
        )

    subject = get_identity_provider(settings).subject_from_request(request)
    user = await session.scalar(select(User).where(User.identity_provider_subject == subject))
    if user is None or user.status != "active":
        raise authentication_required()

    await set_current_user_setting(session, user.id)
    return CurrentUser(
        id=user.id,
        subject=user.identity_provider_subject,
        email=user.email,
        display_name=user.display_name,
    )


async def get_tenant_context(
    request: Request,
    organization_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TenantContext:
    membership = await session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.tenant_id == organization_id,
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.status == "active",
        )
    )
    if membership is None:
        raise AppError(
            403,
            "tenant_access_denied",
            "You do not have access to this organization.",
        )

    await set_current_tenant_setting(session, organization_id)
    organization = await session.get(Organization, organization_id)
    if organization is None or organization.status != "active":
        raise AppError(
            403,
            "tenant_access_denied",
            "You do not have access to this organization.",
        )

    return await load_role_grant_context(
        session,
        organization=organization,
        user=current_user,
        membership_id=membership.id,
        request_id=request_id_from(request),
    )


async def load_role_grant_context(
    session: AsyncSession,
    *,
    organization: Organization,
    user: CurrentUser,
    membership_id: uuid.UUID,
    request_id: str,
) -> TenantContext:
    """Build a tenant context with the role and permission grants of a membership."""

    role_rows = (
        await session.execute(
            select(Role.id, Role.name)
            .join(MembershipRole, MembershipRole.role_id == Role.id)
            .where(MembershipRole.membership_id == membership_id)
            .order_by(Role.name)
        )
    ).all()
    permission_codes = (
        await session.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(MembershipRole, MembershipRole.role_id == RolePermission.role_id)
            .where(MembershipRole.membership_id == membership_id)
        )
    ).all()
    return TenantContext(
        organization_id=organization.id,
        organization_name=organization.name,
        user=user,
        membership_id=membership_id,
        role_ids=frozenset(row[0] for row in role_rows),
        role_names=tuple(row[1] for row in role_rows),
        permissions=frozenset(permission_codes),
        request_id=request_id,
    )
