"""Organization services."""

from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import CurrentUser, TenantContext
from app.modules.identity.models import OrganizationMembership
from app.modules.organizations.models import Organization
from app.modules.organizations.schemas import (
    OrganizationListItem,
    OrganizationRead,
    OrganizationUpdate,
)


def _read_organization(organization: Organization) -> OrganizationRead:
    return OrganizationRead(
        id=organization.id,
        name=organization.name,
        slug=organization.slug,
        status=organization.status,
        timezone=organization.timezone,
        default_locale=organization.default_locale,
        created_at=organization.created_at,
        updated_at=organization.updated_at,
    )


async def list_user_organizations(
    session: AsyncSession, current_user: CurrentUser
) -> list[OrganizationListItem]:
    rows = (
        await session.execute(
            select(Organization, OrganizationMembership.id)
            .join(OrganizationMembership, OrganizationMembership.tenant_id == Organization.id)
            .where(
                OrganizationMembership.user_id == current_user.id,
                OrganizationMembership.status == "active",
                Organization.status == "active",
            )
            .order_by(Organization.name)
        )
    ).all()
    items: list[OrganizationListItem] = []
    for organization, membership_id in rows:
        base = _read_organization(organization)
        items.append(OrganizationListItem(**base.model_dump(), membership_id=membership_id))
    return items


async def get_current_organization(
    session: AsyncSession, context: TenantContext
) -> OrganizationRead:
    context.require(PermissionCode.ORGANIZATION_READ)
    organization = await session.get(Organization, context.organization_id)
    if organization is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    return _read_organization(organization)


async def update_current_organization(
    session: AsyncSession, context: TenantContext, payload: OrganizationUpdate
) -> OrganizationRead:
    context.require(PermissionCode.ORGANIZATION_UPDATE)
    organization = await session.get(Organization, context.organization_id)
    if organization is None:
        raise AppError(404, "not_found", "The requested resource was not found.")

    updates = payload.model_dump(exclude_unset=True)
    changed: list[str] = []
    for field in ("name", "timezone", "default_locale"):
        if field in updates and getattr(organization, field) != updates[field]:
            setattr(organization, field, updates[field])
            changed.append(field)

    if not changed:
        return _read_organization(organization)

    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ORGANIZATION_UPDATED,
        entity_type="organization",
        entity_id=organization.id,
        metadata={"fields": cast(list[object], sorted(changed))},
    )
    await session.refresh(organization)
    result = _read_organization(organization)
    await session.commit()
    return result
