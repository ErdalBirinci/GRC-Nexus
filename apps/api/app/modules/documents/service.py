"""Tenant-scoped controlled document register services."""

import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.malware import MalwareScanner, inspect_upload
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.review_state import compute_review_state
from app.core.storage import EvidenceStorage
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.core.uploads import decode_upload_bytes, validate_file_content
from app.modules.documents.models import Document, DocumentVersion
from app.modules.documents.schemas import (
    DocumentCreate,
    DocumentDecisionCreate,
    DocumentRead,
    DocumentVersionCreate,
    DocumentVersionRead,
)
from app.modules.identity.models import OrganizationMembership, User
from app.modules.quarantine.service import quarantine_infected_upload


async def _load_document(session: AsyncSession, document_id: uuid.UUID) -> DocumentRead | None:
    owner_membership = aliased(OrganizationMembership)
    owner_user = aliased(User)
    row = (
        await session.execute(
            select(Document, owner_user.display_name)
            .join(
                owner_membership,
                and_(
                    owner_membership.tenant_id == Document.tenant_id,
                    owner_membership.id == Document.owner_membership_id,
                ),
            )
            .join(owner_user, owner_user.id == owner_membership.user_id)
            .where(Document.id == document_id)
        )
    ).one_or_none()
    if row is None:
        return None
    document, owner_name = row

    uploader_membership = aliased(OrganizationMembership)
    uploader_user = aliased(User)
    approver_membership = aliased(OrganizationMembership)
    approver_user = aliased(User)
    version_rows = (
        await session.execute(
            select(
                DocumentVersion,
                uploader_user.display_name,
                approver_user.display_name,
            )
            .join(
                uploader_membership,
                and_(
                    uploader_membership.tenant_id == DocumentVersion.tenant_id,
                    uploader_membership.id == DocumentVersion.uploaded_by_membership_id,
                ),
            )
            .join(uploader_user, uploader_user.id == uploader_membership.user_id)
            .outerjoin(
                approver_membership,
                and_(
                    approver_membership.tenant_id == DocumentVersion.tenant_id,
                    approver_membership.id == DocumentVersion.approved_by_membership_id,
                ),
            )
            .outerjoin(approver_user, approver_user.id == approver_membership.user_id)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.uploaded_at.asc(), DocumentVersion.id.asc())
        )
    ).all()
    versions = [
        DocumentVersionRead(
            id=version.id,
            version_label=version.version_label,
            filename=version.filename,
            content_type=version.content_type,
            size_bytes=version.size_bytes,
            sha256=version.sha256,
            scan_status=version.scan_status,
            uploaded_by_membership_id=version.uploaded_by_membership_id,
            uploaded_by_display_name=uploader_name,
            uploaded_at=version.uploaded_at,
            approval_status=version.approval_status,
            approved_by_membership_id=version.approved_by_membership_id,
            approver_display_name=approver_name,
            approved_at=version.approved_at,
            approval_note=version.approval_note,
            change_summary=version.change_summary,
        )
        for version, uploader_name, approver_name in version_rows
    ]
    return DocumentRead(
        id=document.id,
        document_code=document.document_code,
        title=document.title,
        description=document.description,
        document_type=document.document_type,
        owner_membership_id=document.owner_membership_id,
        owner_display_name=owner_name,
        status=document.status,
        review_due_on=document.review_due_on,
        review_state=compute_review_state(
            document.review_due_on,
            document.status,
            inactive_statuses=frozenset({"retired"}),
        ),
        versions=versions,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


async def list_documents(session: AsyncSession, context: TenantContext) -> list[DocumentRead]:
    context.require(PermissionCode.DOCUMENT_READ)
    document_ids = list(
        await session.scalars(select(Document.id).order_by(Document.updated_at.desc()))
    )
    result: list[DocumentRead] = []
    for document_id in document_ids:
        document = await _load_document(session, document_id)
        if document is not None:
            result.append(document)
    return result


async def get_document(
    session: AsyncSession, context: TenantContext, document_id: uuid.UUID
) -> DocumentRead:
    context.require(PermissionCode.DOCUMENT_READ)
    document = await _load_document(session, document_id)
    if document is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    return document


async def create_document(
    session: AsyncSession, context: TenantContext, payload: DocumentCreate
) -> DocumentRead:
    context.require(PermissionCode.DOCUMENT_MANAGE)
    owner_membership_id = payload.owner_membership_id or context.membership_id
    await require_active_membership(
        session,
        owner_membership_id,
        message="The selected owner is not an active member.",
    )
    document = Document(
        tenant_id=context.organization_id,
        document_code=payload.document_code,
        title=payload.title,
        description=payload.description,
        document_type=payload.document_type,
        owner_membership_id=owner_membership_id,
        status="draft",
        review_due_on=payload.review_due_on,
    )
    session.add(document)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A document with this code already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.DOCUMENT_CREATED,
        entity_type="document",
        entity_id=document.id,
        metadata={
            "status": document.status,
            "document_type": document.document_type,
            "owner_membership_id": str(owner_membership_id),
            "review_due_on": (
                document.review_due_on.isoformat() if document.review_due_on else None
            ),
        },
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A document with this code already exists.") from None
    await restore_tenant_context(session, context)
    result = await _load_document(session, document.id)
    if result is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return result


async def add_document_version(
    session: AsyncSession,
    context: TenantContext,
    document_id: uuid.UUID,
    payload: DocumentVersionCreate,
    *,
    storage: EvidenceStorage,
    max_upload_bytes: int,
    malware_scanner: MalwareScanner,
) -> DocumentRead:
    context.require(PermissionCode.DOCUMENT_MANAGE)
    document = await session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if document.status == "retired":
        raise AppError(409, "conflict", "Retired documents cannot receive new versions.")
    data = decode_upload_bytes(payload.content_base64, max_upload_bytes)
    validate_file_content(payload.content_type, data)
    duplicate = await session.scalar(
        select(DocumentVersion.id).where(
            DocumentVersion.document_id == document.id,
            DocumentVersion.version_label == payload.version_label,
        )
    )
    if duplicate is not None:
        raise AppError(409, "conflict", "This version label already exists for the document.")
    scan = await inspect_upload(malware_scanner, data)
    if scan.status == "infected":
        await quarantine_infected_upload(
            session,
            context,
            source_type="document",
            source_id=document.id,
            filename=payload.filename,
            content_type=payload.content_type,
            data=data,
            signature=scan.signature,
            storage=storage,
        )
        raise AppError(422, "malware_detected", "The uploaded file failed malware scanning.")
    scan_status = scan.status
    version_id = uuid.uuid4()
    storage_key = f"documents/{context.organization_id}/{document.id}/{version_id}"
    await storage.put(storage_key, data)
    session.add(
        DocumentVersion(
            id=version_id,
            tenant_id=context.organization_id,
            document_id=document.id,
            version_label=payload.version_label,
            filename=payload.filename,
            content_type=payload.content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            scan_status=scan_status,
            storage_key=storage_key,
            uploaded_by_membership_id=context.membership_id,
            approval_status="pending",
            change_summary=payload.change_summary,
        )
    )
    document.status = "in_review"
    document.updated_at = datetime.now(UTC)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        await storage.delete(storage_key)
        raise AppError(
            409, "conflict", "This version label already exists for the document."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.DOCUMENT_VERSION_UPLOADED,
        entity_type="document",
        entity_id=document.id,
        metadata={
            "approval_status": "pending",
            "content_type": payload.content_type,
            "size_bytes": len(data),
            "scan_status": scan_status,
        },
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        await storage.delete(storage_key)
        raise
    await restore_tenant_context(session, context)
    result = await _load_document(session, document.id)
    if result is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return result


async def decide_document_version(
    session: AsyncSession,
    context: TenantContext,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: DocumentDecisionCreate,
) -> DocumentRead:
    context.require(PermissionCode.DOCUMENT_APPROVE)
    document = await session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    version = await session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == document.id,
        )
    )
    if version is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    latest_id = await session.scalar(
        select(DocumentVersion.id)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.uploaded_at.desc(), DocumentVersion.id.desc())
        .limit(1)
    )
    if latest_id != version.id:
        raise AppError(409, "conflict", "Only the latest document version can be reviewed.")
    if version.approval_status != "pending":
        raise AppError(409, "conflict", "Only pending document versions can be reviewed.")
    if payload.decision == "rejected" and payload.note is None:
        raise AppError(422, "validation_error", "A note is required to reject a document version.")
    version.approval_status = payload.decision
    version.approved_by_membership_id = context.membership_id
    version.approved_at = datetime.now(UTC)
    version.approval_note = payload.note
    document.status = "approved" if payload.decision == "approved" else "rejected"
    document.updated_at = datetime.now(UTC)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=(
            AuditAction.DOCUMENT_VERSION_APPROVED
            if payload.decision == "approved"
            else AuditAction.DOCUMENT_VERSION_REJECTED
        ),
        entity_type="document",
        entity_id=document.id,
        metadata={
            "decision": payload.decision,
            "document_status": document.status,
            "approval_status": version.approval_status,
        },
    )
    await session.commit()
    await restore_tenant_context(session, context)
    result = await _load_document(session, document.id)
    if result is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return result


async def download_document_version(
    session: AsyncSession,
    context: TenantContext,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    *,
    storage: EvidenceStorage,
) -> tuple[str, str, bytes]:
    context.require(PermissionCode.DOCUMENT_READ)
    document = await session.scalar(select(Document).where(Document.id == document_id))
    if document is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    version = await session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == document_id,
        )
    )
    if version is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    try:
        data = await storage.get(version.storage_key)
    except FileNotFoundError:
        raise AppError(404, "not_found", "The requested resource was not found.") from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.DOCUMENT_DOWNLOADED,
        entity_type="document",
        entity_id=document.id,
        metadata={"version_label": version.version_label},
    )
    await session.commit()
    await restore_tenant_context(session, context)
    return version.filename, version.content_type, data
