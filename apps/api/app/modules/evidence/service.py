"""Tenant-scoped evidence services with private storage, versioning and review."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.storage import EvidenceStorage
from app.core.tenant_context import (
    TenantContext,
    set_current_tenant_setting,
    set_current_user_setting,
)
from app.modules.evidence.models import EvidenceItem, EvidenceVersion
from app.modules.evidence.schemas import (
    EvidenceCreate,
    EvidenceRead,
    EvidenceReviewCreate,
    EvidenceVersionCreate,
    EvidenceVersionRead,
)
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control, Requirement

_ALLOWED_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
}


async def _restore_tenant_context(session: AsyncSession, context: TenantContext) -> None:
    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)


def _validate_content(content_type: str, data: bytes) -> None:
    if len(data) == 0:
        raise AppError(422, "validation_error", "The uploaded file is empty.")
    signatures = _ALLOWED_SIGNATURES.get(content_type)
    if signatures is not None:
        if not any(data.startswith(signature) for signature in signatures):
            raise AppError(
                422,
                "validation_error",
                "The file content does not match the declared file type.",
            )
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AppError(422, "validation_error", "The text file must use UTF-8 encoding.") from None
    if "\x00" in text:
        raise AppError(422, "validation_error", "The text file contains invalid characters.")
    if content_type == "application/json":
        try:
            json.loads(text)
        except json.JSONDecodeError:
            raise AppError(422, "validation_error", "The JSON file is not valid JSON.") from None


def _decode_upload(payload: EvidenceVersionCreate, max_bytes: int) -> bytes:
    if len(payload.content_base64) > max_bytes * 2:
        raise AppError(413, "payload_too_large", "The uploaded file is too large.")
    try:
        data = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise AppError(422, "validation_error", "The file content is not valid base64.") from None
    if len(data) > max_bytes:
        raise AppError(413, "payload_too_large", "The uploaded file is too large.")
    _validate_content(payload.content_type, data)
    return data


def _version_read(version: EvidenceVersion) -> EvidenceVersionRead:
    return EvidenceVersionRead(
        id=version.id,
        version_number=version.version_number,
        filename=version.filename,
        content_type=version.content_type,
        size_bytes=version.size_bytes,
        sha256=version.sha256,
        uploaded_by_membership_id=version.uploaded_by_membership_id,
        uploaded_at=version.uploaded_at,
    )


async def _load_evidence(session: AsyncSession, evidence_id: uuid.UUID) -> EvidenceRead | None:
    owner_membership = aliased(OrganizationMembership)
    reviewer_membership = aliased(OrganizationMembership)
    reviewer_user = aliased(User)
    row = (
        await session.execute(
            select(
                EvidenceItem,
                User.display_name,
                Control.control_code,
                Requirement.requirement_code,
                reviewer_user.display_name,
            )
            .join(
                owner_membership,
                and_(
                    owner_membership.tenant_id == EvidenceItem.tenant_id,
                    owner_membership.id == EvidenceItem.owner_membership_id,
                ),
            )
            .join(User, User.id == owner_membership.user_id)
            .outerjoin(
                Control,
                and_(
                    Control.tenant_id == EvidenceItem.tenant_id,
                    Control.id == EvidenceItem.control_id,
                ),
            )
            .outerjoin(Requirement, Requirement.id == EvidenceItem.requirement_id)
            .outerjoin(
                reviewer_membership,
                and_(
                    reviewer_membership.tenant_id == EvidenceItem.tenant_id,
                    reviewer_membership.id == EvidenceItem.reviewed_by_membership_id,
                ),
            )
            .outerjoin(reviewer_user, reviewer_user.id == reviewer_membership.user_id)
            .where(EvidenceItem.id == evidence_id)
        )
    ).one_or_none()
    if row is None:
        return None
    item, owner_name, control_code, requirement_code, reviewer_name = row
    versions = list(
        await session.scalars(
            select(EvidenceVersion)
            .where(EvidenceVersion.evidence_id == item.id)
            .order_by(EvidenceVersion.version_number.asc())
        )
    )
    return EvidenceRead(
        id=item.id,
        title=item.title,
        description=item.description,
        source=item.source,
        collected_on=item.collected_on,
        review_due_on=item.review_due_on,
        status=item.status,
        owner_membership_id=item.owner_membership_id,
        owner_display_name=owner_name,
        control_id=item.control_id,
        control_code=control_code,
        requirement_id=item.requirement_id,
        requirement_code=requirement_code,
        reviewed_by_membership_id=item.reviewed_by_membership_id,
        reviewer_display_name=reviewer_name,
        reviewed_at=item.reviewed_at,
        review_note=item.review_note,
        versions=[_version_read(version) for version in versions],
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def list_evidence(session: AsyncSession, context: TenantContext) -> list[EvidenceRead]:
    context.require(PermissionCode.EVIDENCE_READ)
    item_ids = list(
        await session.scalars(select(EvidenceItem.id).order_by(EvidenceItem.updated_at.desc()))
    )
    result: list[EvidenceRead] = []
    for item_id in item_ids:
        item = await _load_evidence(session, item_id)
        if item is not None:
            result.append(item)
    return result


async def get_evidence(
    session: AsyncSession, context: TenantContext, evidence_id: uuid.UUID
) -> EvidenceRead:
    context.require(PermissionCode.EVIDENCE_READ)
    item = await _load_evidence(session, evidence_id)
    if item is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    return item


async def _ensure_membership(session: AsyncSession, membership_id: uuid.UUID) -> None:
    exists = await session.scalar(
        select(OrganizationMembership.id).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.status == "active",
        )
    )
    if exists is None:
        raise AppError(422, "validation_error", "The selected owner is not an active member.")


async def create_evidence(
    session: AsyncSession, context: TenantContext, payload: EvidenceCreate
) -> EvidenceRead:
    context.require(PermissionCode.EVIDENCE_MANAGE)
    owner_membership_id = payload.owner_membership_id or context.membership_id
    await _ensure_membership(session, owner_membership_id)
    if payload.control_id is not None:
        control = await session.scalar(select(Control.id).where(Control.id == payload.control_id))
        if control is None:
            raise AppError(422, "validation_error", "The selected control is not available.")
    if payload.requirement_id is not None:
        requirement = await session.scalar(
            select(Requirement.id).where(
                Requirement.id == payload.requirement_id,
                or_(
                    Requirement.tenant_id.is_(None),
                    Requirement.tenant_id == context.organization_id,
                ),
            )
        )
        if requirement is None:
            raise AppError(422, "validation_error", "The selected requirement is not available.")

    item = EvidenceItem(
        tenant_id=context.organization_id,
        title=payload.title,
        description=payload.description,
        source=payload.source,
        collected_on=payload.collected_on,
        review_due_on=payload.review_due_on,
        status="draft",
        owner_membership_id=owner_membership_id,
        control_id=payload.control_id,
        requirement_id=payload.requirement_id,
    )
    session.add(item)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.EVIDENCE_CREATED,
        entity_type="evidence",
        entity_id=item.id,
        metadata={
            "status": item.status,
            "owner_membership_id": str(owner_membership_id),
            "control_id": str(payload.control_id) if payload.control_id else None,
            "requirement_id": str(payload.requirement_id) if payload.requirement_id else None,
        },
    )
    await session.commit()
    await _restore_tenant_context(session, context)
    result = await _load_evidence(session, item.id)
    if result is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return result


async def add_evidence_version(
    session: AsyncSession,
    context: TenantContext,
    evidence_id: uuid.UUID,
    payload: EvidenceVersionCreate,
    *,
    storage: EvidenceStorage,
    max_upload_bytes: int,
) -> EvidenceRead:
    context.require(PermissionCode.EVIDENCE_MANAGE)
    item = await session.scalar(
        select(EvidenceItem).where(EvidenceItem.id == evidence_id).with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if item.status == "archived":
        raise AppError(409, "conflict", "Archived evidence cannot receive new versions.")
    data = _decode_upload(payload, max_upload_bytes)
    latest = await session.scalar(
        select(func.coalesce(func.max(EvidenceVersion.version_number), 0)).where(
            EvidenceVersion.evidence_id == item.id
        )
    )
    version_id = uuid.uuid4()
    storage_key = f"{context.organization_id}/{item.id}/{version_id}"
    await storage.put(storage_key, data)
    session.add(
        EvidenceVersion(
            id=version_id,
            tenant_id=context.organization_id,
            evidence_id=item.id,
            version_number=int(latest or 0) + 1,
            filename=payload.filename,
            content_type=payload.content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_key=storage_key,
            uploaded_by_membership_id=context.membership_id,
        )
    )
    item.status = "submitted"
    item.reviewed_by_membership_id = None
    item.reviewed_at = None
    item.review_note = None
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.EVIDENCE_VERSION_UPLOADED,
        entity_type="evidence",
        entity_id=item.id,
        metadata={
            "version_number": int(latest or 0) + 1,
            "content_type": payload.content_type,
            "size_bytes": len(data),
        },
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        await storage.delete(storage_key)
        raise
    await _restore_tenant_context(session, context)
    result = await _load_evidence(session, item.id)
    if result is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return result


async def review_evidence(
    session: AsyncSession,
    context: TenantContext,
    evidence_id: uuid.UUID,
    payload: EvidenceReviewCreate,
) -> EvidenceRead:
    context.require(PermissionCode.EVIDENCE_REVIEW)
    item = await session.scalar(
        select(EvidenceItem).where(EvidenceItem.id == evidence_id).with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if item.status != "submitted":
        raise AppError(409, "conflict", "Only submitted evidence can be reviewed.")
    item.status = payload.decision
    item.reviewed_by_membership_id = context.membership_id
    item.reviewed_at = datetime.now(UTC)
    item.review_note = payload.note
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.EVIDENCE_REVIEWED,
        entity_type="evidence",
        entity_id=item.id,
        metadata={"decision": payload.decision},
    )
    await session.commit()
    await _restore_tenant_context(session, context)
    result = await _load_evidence(session, item.id)
    if result is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return result


async def download_evidence_version(
    session: AsyncSession,
    context: TenantContext,
    evidence_id: uuid.UUID,
    version_id: uuid.UUID,
    *,
    storage: EvidenceStorage,
) -> tuple[str, str, bytes]:
    context.require(PermissionCode.EVIDENCE_READ)
    item = await session.scalar(select(EvidenceItem).where(EvidenceItem.id == evidence_id))
    if item is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    version = await session.scalar(
        select(EvidenceVersion).where(
            EvidenceVersion.id == version_id,
            EvidenceVersion.evidence_id == evidence_id,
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
        action=AuditAction.EVIDENCE_DOWNLOADED,
        entity_type="evidence",
        entity_id=item.id,
        metadata={"version_number": version.version_number},
    )
    await session.commit()
    await _restore_tenant_context(session, context)
    return version.filename, version.content_type, data
