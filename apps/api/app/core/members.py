"""Shared validation for active organization memberships."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.identity.models import OrganizationMembership


async def require_active_membership(
    session: AsyncSession,
    membership_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
    message: str = "The selected member must be an active member of this organization.",
) -> uuid.UUID:
    """Return the membership ID when it is active and optionally in the tenant."""

    statement = select(OrganizationMembership.id).where(
        OrganizationMembership.id == membership_id,
        OrganizationMembership.status == "active",
    )
    if tenant_id is not None:
        statement = statement.where(OrganizationMembership.tenant_id == tenant_id)
    if await session.scalar(statement) is None:
        raise AppError(422, "validation_error", message)
    return membership_id
