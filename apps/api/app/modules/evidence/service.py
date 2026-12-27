"""Tenant-scoped evidence services with private storage, versioning and review."""

import hashlib
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast

from sqlalchemy import and_, func, or_, select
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
from app.modules.audits.models import Audit
from app.modules.evidence.models import EvidenceItem, EvidenceLink, EvidenceVersion
from app.modules.evidence.schemas import (
    EvidenceCreate,
    EvidenceLinkCreate,
    EvidenceLinkListResponse,
    EvidenceLinkMembershipRef,
    EvidenceLinkRead,
    EvidenceRead,
    EvidenceReviewCreate,
    EvidenceVersionCreate,
    EvidenceVersionRead,
)
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control, Requirement
from app.modules.privacy.models import ProcessingActivity
from app.modules.quarantine.service import quarantine_infected_upload
from app.modules.risks.models import Risk
from app.modules.vendors.models import Vendor


class EvidenceLinkAuditAction(StrEnum):
    LINK_ADDED = "evidence.link_added"
    LINK_REMOVED = "evidence.link_removed"


def _version_read(version: EvidenceVersion) -> EvidenceVersionRead:
    return EvidenceVersionRead(
        id=version.id,
        version_number=version.version_number,
        filename=version.filename,
        content_type=version.content_type,
        size_bytes=version.size_bytes,
        sha256=version.sha256,
        scan_status=version.scan_status,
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
        review_state=compute_review_state(
            item.review_due_on, item.status, inactive_statuses=frozenset({"archived"})
        ),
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


async def create_evidence(
    session: AsyncSession, context: TenantContext, payload: EvidenceCreate
) -> EvidenceRead:
    context.require(PermissionCode.EVIDENCE_MANAGE)
    owner_membership_id = payload.owner_membership_id or context.membership_id
    await require_active_membership(
        session,
        owner_membership_id,
        message="The selected owner is not an active member.",
    )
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
    await restore_tenant_context(session, context)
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
    malware_scanner: MalwareScanner,
) -> EvidenceRead:
    context.require(PermissionCode.EVIDENCE_MANAGE)
    item = await session.scalar(
        select(EvidenceItem).where(EvidenceItem.id == evidence_id).with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if item.status == "archived":
        raise AppError(409, "conflict", "Archived evidence cannot receive new versions.")
    data = decode_upload_bytes(payload.content_base64, max_upload_bytes)
    validate_file_content(payload.content_type, data)
    scan = await inspect_upload(malware_scanner, data)
    if scan.status == "infected":
        await quarantine_infected_upload(
            session,
            context,
            source_type="evidence",
            source_id=item.id,
            filename=payload.filename,
            content_type=payload.content_type,
            data=data,
            signature=scan.signature,
            storage=storage,
        )
        raise AppError(422, "malware_detected", "The uploaded file failed malware scanning.")
    scan_status = scan.status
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
            scan_status=scan_status,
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
    await restore_tenant_context(session, context)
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
    await restore_tenant_context(session, context)
    return version.filename, version.content_type, data


_TARGET_MODELS: dict[str, tuple[type[Any], str]] = {
    "risk": (Risk, "The selected risk was not found in this organization."),
    "vendor": (Vendor, "The selected vendor was not found in this organization."),
    "processing_activity": (
        ProcessingActivity,
        "The selected processing activity was not found in this organization.",
    ),
    "audit": (Audit, "The selected audit was not found in this organization."),
    "control": (Control, "The selected control was not found in this organization."),
    "requirement": (Requirement, "The selected requirement was not found."),
}

# Framework requirements are shared catalog rows and have no tenant owner.
_SHARED_CATALOG_TYPES = frozenset({"requirement"})


async def _require_evidence(
    session: AsyncSession, context: TenantContext, evidence_id: uuid.UUID
) -> None:
    found = await session.scalar(
        select(EvidenceItem.id).where(
            EvidenceItem.id == evidence_id,
            EvidenceItem.tenant_id == context.organization_id,
        )
    )
    if found is None:
        raise AppError(404, "not_found", "The requested evidence item was not found.")


async def _link_reads(session: AsyncSession, links: list[EvidenceLink]) -> list[EvidenceLinkRead]:
    if not links:
        return []
    membership_ids = {link.linked_by_membership_id for link in links}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.tenant_id == links[0].tenant_id,
                OrganizationMembership.id.in_(membership_ids),
            )
        )
    ).all()
    refs = {
        row[0]: EvidenceLinkMembershipRef(id=row[0], display_name=row[1], email=row[2])
        for row in rows
    }
    result: list[EvidenceLinkRead] = []
    for link in links:
        ref = refs.get(link.linked_by_membership_id)
        if ref is None:
            raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
        result.append(
            EvidenceLinkRead(
                id=link.id,
                evidence_id=link.evidence_id,
                entity_type=link.entity_type,
                entity_id=link.entity_id,
                linked_by=ref,
                created_at=link.created_at,
            )
        )
    return result


async def list_evidence_links(
    session: AsyncSession, context: TenantContext, evidence_id: uuid.UUID
) -> EvidenceLinkListResponse:
    context.require(PermissionCode.EVIDENCE_READ)
    await _require_evidence(session, context, evidence_id)
    links = list(
        await session.scalars(
            select(EvidenceLink)
            .where(
                EvidenceLink.tenant_id == context.organization_id,
                EvidenceLink.evidence_id == evidence_id,
            )
            .order_by(EvidenceLink.created_at.desc(), EvidenceLink.id.desc())
        )
    )
    return EvidenceLinkListResponse(items=await _link_reads(session, links))


async def add_evidence_link(
    session: AsyncSession,
    context: TenantContext,
    evidence_id: uuid.UUID,
    payload: EvidenceLinkCreate,
) -> EvidenceLinkRead:
    context.require(PermissionCode.EVIDENCE_MANAGE)
    await _require_evidence(session, context, evidence_id)
    model, error_message = _TARGET_MODELS[payload.entity_type]
    owner_filter = (
        or_(model.tenant_id.is_(None), model.tenant_id == context.organization_id)
        if payload.entity_type in _SHARED_CATALOG_TYPES
        else model.tenant_id == context.organization_id
    )
    target_id = await session.scalar(
        select(model.id).where(
            model.id == payload.entity_id,
            owner_filter,
        )
    )
    if target_id is None:
        raise AppError(422, "validation_error", error_message)
    existing = await session.scalar(
        select(EvidenceLink.id).where(
            EvidenceLink.tenant_id == context.organization_id,
            EvidenceLink.evidence_id == evidence_id,
            EvidenceLink.entity_type == payload.entity_type,
            EvidenceLink.entity_id == payload.entity_id,
        )
    )
    if existing is not None:
        raise AppError(409, "conflict", "This record is already linked to the evidence item.")
    link = EvidenceLink(
        tenant_id=context.organization_id,
        evidence_id=evidence_id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        linked_by_membership_id=context.membership_id,
    )
    session.add(link)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        await restore_tenant_context(session, context)
        raise AppError(
            409, "conflict", "This record is already linked to the evidence item."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, EvidenceLinkAuditAction.LINK_ADDED),
        entity_type="evidence",
        entity_id=evidence_id,
        metadata={
            "link_id": str(link.id),
            "entity_type": payload.entity_type,
            "entity_id": str(payload.entity_id),
        },
    )
    link_id = link.id
    await session.commit()
    await restore_tenant_context(session, context)
    stored = await session.scalar(
        select(EvidenceLink).where(
            EvidenceLink.id == link_id,
            EvidenceLink.tenant_id == context.organization_id,
        )
    )
    if stored is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return (await _link_reads(session, [stored]))[0]


async def remove_evidence_link(
    session: AsyncSession,
    context: TenantContext,
    evidence_id: uuid.UUID,
    link_id: uuid.UUID,
) -> None:
    context.require(PermissionCode.EVIDENCE_MANAGE)
    await _require_evidence(session, context, evidence_id)
    link = await session.scalar(
        select(EvidenceLink).where(
            EvidenceLink.id == link_id,
            EvidenceLink.evidence_id == evidence_id,
            EvidenceLink.tenant_id == context.organization_id,
        )
    )
    if link is None:
        raise AppError(404, "not_found", "The requested evidence link was not found.")
    entity_type = link.entity_type
    entity_id = link.entity_id
    await session.delete(link)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, EvidenceLinkAuditAction.LINK_REMOVED),
        entity_type="evidence",
        entity_id=evidence_id,
        metadata={
            "link_id": str(link_id),
            "entity_type": entity_type,
            "entity_id": str(entity_id),
        },
    )
    await session.commit()
    await restore_tenant_context(session, context)
