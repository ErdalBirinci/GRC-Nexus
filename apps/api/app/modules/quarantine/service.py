"""Quarantine storage and management for infected uploads."""

import hashlib
import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.storage import EvidenceStorage, StorageError
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.modules.quarantine.models import QuarantinedUpload
from app.modules.quarantine.schemas import (
    QuarantineRead,
    QuarantineStatusFilter,
)

QUARANTINE_PREFIX = "quarantine"
logger = logging.getLogger(__name__)


def quarantine_storage_key(tenant_id: uuid.UUID, quarantine_id: uuid.UUID) -> str:
    return f"{QUARANTINE_PREFIX}/{tenant_id}/{quarantine_id}"


def _quarantine_read(item: QuarantinedUpload) -> QuarantineRead:
    return QuarantineRead.model_validate(item)


async def quarantine_infected_upload(
    session: AsyncSession,
    context: TenantContext,
    *,
    source_type: str,
    source_id: uuid.UUID,
    filename: str,
    content_type: str,
    data: bytes,
    signature: str | None,
    storage: EvidenceStorage,
) -> uuid.UUID:
    """Store an infected upload outside the normal version store and audit it.

    Callers invoke this only on the rejection path before any writes. Any open request
    transaction is discarded so this helper commits only the quarantine row and audit event.
    """

    await session.rollback()
    await restore_tenant_context(session, context)
    quarantine_id = uuid.uuid4()
    storage_key = quarantine_storage_key(context.organization_id, quarantine_id)
    signature_value = (signature or "").strip()[:255] or None
    item = QuarantinedUpload(
        id=quarantine_id,
        tenant_id=context.organization_id,
        source_type=source_type,
        source_id=source_id,
        filename=filename,
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        signature=signature_value,
        storage_key=storage_key,
        status="quarantined",
        uploaded_by_membership_id=context.membership_id,
    )
    put_completed = False
    try:
        await storage.put(storage_key, data)
        put_completed = True
        session.add(item)
        await session.flush()
        await record_audit_event(
            session,
            context=context,
            action=AuditAction.UPLOAD_QUARANTINED,
            entity_type="quarantined_upload",
            entity_id=quarantine_id,
            metadata={
                "source_type": source_type,
                "source_id": str(source_id),
                "content_type": content_type,
                "size_bytes": len(data),
                "signature": signature_value,
            },
        )
        await session.commit()
    except Exception:  # noqa: BLE001 - quarantine must never leave an orphan file silently
        with suppress(Exception):
            await session.rollback()
        if put_completed:
            try:
                await storage.delete(storage_key)
            except Exception as cleanup_error:  # noqa: BLE001 - log safe failure class only
                logger.warning(
                    "Quarantine blob cleanup failed after database error (%s).",
                    type(cleanup_error).__name__,
                )
        raise AppError(
            503,
            "service_unavailable",
            "The uploaded file could not be quarantined.",
        ) from None
    await restore_tenant_context(session, context)
    return quarantine_id


async def list_quarantined_uploads(
    session: AsyncSession,
    context: TenantContext,
    *,
    status: QuarantineStatusFilter = "quarantined",
    limit: int = 50,
    offset: int = 0,
) -> list[QuarantineRead]:
    context.require(PermissionCode.QUARANTINE_READ)
    statement = select(QuarantinedUpload).where(
        QuarantinedUpload.tenant_id == context.organization_id
    )
    if status != "all":
        statement = statement.where(QuarantinedUpload.status == status)
    items = (
        await session.scalars(
            statement.order_by(QuarantinedUpload.created_at.desc(), QuarantinedUpload.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [_quarantine_read(item) for item in items]


async def purge_quarantined_upload(
    session: AsyncSession,
    context: TenantContext,
    quarantine_id: uuid.UUID,
    *,
    storage: EvidenceStorage,
) -> QuarantineRead:
    context.require(PermissionCode.QUARANTINE_MANAGE)
    item = await session.scalar(
        select(QuarantinedUpload)
        .where(
            QuarantinedUpload.tenant_id == context.organization_id,
            QuarantinedUpload.id == quarantine_id,
        )
        .with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "The requested quarantined upload was not found.")
    if item.status != "quarantined":
        raise AppError(409, "conflict", "This quarantined upload has already been purged.")
    try:
        await storage.delete(item.storage_key)
    except StorageError:
        raise AppError(
            503,
            "service_unavailable",
            "The quarantined file could not be removed from storage.",
        ) from None
    # Remove bytes before recording the purge so a database failure leaves a retryable row.
    now = datetime.now(UTC)
    item.status = "purged"
    item.purged_at = now
    item.purged_by_membership_id = context.membership_id
    item.updated_at = now
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.QUARANTINE_PURGED,
        entity_type="quarantined_upload",
        entity_id=item.id,
        metadata={
            "source_type": item.source_type,
            "source_id": str(item.source_id),
            "sha256": item.sha256,
        },
    )
    await session.commit()
    await restore_tenant_context(session, context)
    return _quarantine_read(item)
