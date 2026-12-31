"""Audit event queries."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditEvent
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.audit.schemas import AuditEventRead

AUDIT_EXPORT_ROW_LIMIT = 5000


def _to_read(event: AuditEvent) -> AuditEventRead:
    return AuditEventRead(
        id=event.id,
        action=event.action,
        entity_type=event.entity_type,
        entity_id=event.entity_id,
        actor_user_id=event.actor_user_id,
        actor_membership_id=event.actor_membership_id,
        occurred_at=event.occurred_at,
        request_id=event.request_id,
        safe_metadata=event.safe_metadata,
    )


async def list_audit_events(
    session: AsyncSession,
    context: TenantContext,
    *,
    limit: int,
    offset: int,
) -> list[AuditEventRead]:
    context.require(PermissionCode.AUDIT_READ)
    events = (
        await session.scalars(
            select(AuditEvent)
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return [_to_read(event) for event in events]


async def export_audit_events(
    session: AsyncSession,
    context: TenantContext,
) -> list[AuditEventRead]:
    """Return the most recent tenant audit events for an export, capped and newest first."""

    context.require(PermissionCode.AUDIT_READ)
    events = (
        await session.scalars(
            select(AuditEvent)
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(AUDIT_EXPORT_ROW_LIMIT)
        )
    ).all()
    return [_to_read(event) for event in events]
