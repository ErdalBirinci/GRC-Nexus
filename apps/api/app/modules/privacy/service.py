"""Privacy operations queries and mutations."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import cast

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.modules.identity.models import OrganizationMembership, User
from app.modules.privacy.models import DataSubjectRequest, Dpia, ProcessingActivity
from app.modules.privacy.schemas import (
    CLOSED_DSR_STATUSES,
    ControllerRole,
    DpiaCreate,
    DpiaListResponse,
    DpiaRead,
    DpiaScreening,
    DpiaStatus,
    DpiaUpdate,
    DsrCreate,
    DsrListResponse,
    DsrRead,
    DsrStatus,
    DsrType,
    DsrUpdate,
    LawfulBasis,
    MembershipRef,
    PrivacyRiskRating,
    ProcessingActivityCreate,
    ProcessingActivityListResponse,
    ProcessingActivityRead,
    ProcessingActivityStatus,
    ProcessingActivityUpdate,
    compute_dsr_due_date,
)
from app.modules.vendors.models import Vendor


class PrivacyAuditAction(StrEnum):
    """Audit action names for privacy operations."""

    ACTIVITY_CREATED = "privacy.processing_activity_created"
    ACTIVITY_UPDATED = "privacy.processing_activity_updated"
    DPIA_CREATED = "privacy.dpia_created"
    DPIA_UPDATED = "privacy.dpia_updated"
    DSR_CREATED = "privacy.data_subject_request_created"
    DSR_UPDATED = "privacy.data_subject_request_updated"


async def _membership_refs(
    session: AsyncSession, membership_ids: set[uuid.UUID]
) -> dict[uuid.UUID, MembershipRef]:
    ids = {membership_id for membership_id in membership_ids if membership_id is not None}
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.id.in_(ids))
        )
    ).all()
    return {row[0]: MembershipRef(id=row[0], display_name=row[1], email=row[2]) for row in rows}


async def _require_owner(
    session: AsyncSession, context: TenantContext, membership_id: uuid.UUID | None
) -> uuid.UUID | None:
    if membership_id is None:
        return None
    return await require_active_membership(
        session,
        membership_id,
        tenant_id=context.organization_id,
        message="Owner must be an active member of this organization.",
    )


async def _require_vendor(
    session: AsyncSession, context: TenantContext, vendor_id: uuid.UUID | None
) -> uuid.UUID | None:
    if vendor_id is None:
        return None
    found = await session.scalar(
        select(Vendor.id).where(Vendor.id == vendor_id, Vendor.tenant_id == context.organization_id)
    )
    if found is None:
        raise AppError(422, "validation_error", "The selected vendor was not found.")
    return vendor_id


async def _get_activity(
    session: AsyncSession, context: TenantContext, activity_id: uuid.UUID
) -> ProcessingActivity:
    activity = await session.scalar(
        select(ProcessingActivity).where(
            ProcessingActivity.id == activity_id,
            ProcessingActivity.tenant_id == context.organization_id,
        )
    )
    if activity is None:
        raise AppError(404, "not_found", "The requested processing activity was not found.")
    return activity


async def _get_dpia(session: AsyncSession, context: TenantContext, dpia_id: uuid.UUID) -> Dpia:
    dpia = await session.scalar(
        select(Dpia).where(Dpia.id == dpia_id, Dpia.tenant_id == context.organization_id)
    )
    if dpia is None:
        raise AppError(404, "not_found", "The requested DPIA was not found.")
    return dpia


async def _get_dsr(
    session: AsyncSession, context: TenantContext, dsr_id: uuid.UUID
) -> DataSubjectRequest:
    dsr = await session.scalar(
        select(DataSubjectRequest).where(
            DataSubjectRequest.id == dsr_id,
            DataSubjectRequest.tenant_id == context.organization_id,
        )
    )
    if dsr is None:
        raise AppError(404, "not_found", "The requested data subject request was not found.")
    return dsr


async def _activity_reads(
    session: AsyncSession, activities: list[ProcessingActivity]
) -> list[ProcessingActivityRead]:
    if not activities:
        return []
    owner_refs = await _membership_refs(
        session, {item.owner_membership_id for item in activities if item.owner_membership_id}
    )
    activity_ids = [item.id for item in activities]
    counts_rows = (
        await session.execute(
            select(Dpia.processing_activity_id, func.count(Dpia.id))
            .where(
                Dpia.tenant_id == activities[0].tenant_id,
                Dpia.processing_activity_id.in_(activity_ids),
            )
            .group_by(Dpia.processing_activity_id)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in counts_rows}
    return [
        ProcessingActivityRead(
            id=item.id,
            activity_code=item.activity_code,
            name=item.name,
            purpose=item.purpose,
            lawful_basis=LawfulBasis(item.lawful_basis),
            controller_role=ControllerRole(item.controller_role),
            special_category_data=item.special_category_data,
            data_subject_categories=item.data_subject_categories,
            personal_data_categories=item.personal_data_categories,
            systems=item.systems,
            retention_period=item.retention_period,
            transfer_mechanism=item.transfer_mechanism,
            vendor_id=item.vendor_id,
            owner=owner_refs.get(item.owner_membership_id) if item.owner_membership_id else None,
            status=ProcessingActivityStatus(item.status),
            last_reviewed_at=item.last_reviewed_at,
            next_review_at=item.next_review_at,
            dpia_count=counts.get(item.id, 0),
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in activities
    ]


async def _activity_read(
    session: AsyncSession, activity: ProcessingActivity
) -> ProcessingActivityRead:
    return (await _activity_reads(session, [activity]))[0]


async def list_processing_activities(
    session: AsyncSession,
    context: TenantContext,
    *,
    search: str | None,
    status: ProcessingActivityStatus | None,
    lawful_basis: LawfulBasis | None,
    limit: int,
    offset: int,
) -> ProcessingActivityListResponse:
    context.require(PermissionCode.PRIVACY_READ)
    filters = [ProcessingActivity.tenant_id == context.organization_id]
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                ProcessingActivity.name.ilike(pattern),
                ProcessingActivity.activity_code.ilike(pattern),
                ProcessingActivity.purpose.ilike(pattern),
            )
        )
    if status is not None:
        filters.append(ProcessingActivity.status == status.value)
    if lawful_basis is not None:
        filters.append(ProcessingActivity.lawful_basis == lawful_basis.value)
    total = int(
        await session.scalar(select(func.count()).select_from(ProcessingActivity).where(*filters))
        or 0
    )
    rows = list(
        (
            await session.scalars(
                select(ProcessingActivity)
                .where(*filters)
                .order_by(ProcessingActivity.activity_code.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return ProcessingActivityListResponse(
        items=await _activity_reads(session, rows), total=total, limit=limit, offset=offset
    )


async def get_processing_activity(
    session: AsyncSession, context: TenantContext, activity_id: uuid.UUID
) -> ProcessingActivityRead:
    context.require(PermissionCode.PRIVACY_READ)
    return await _activity_read(session, await _get_activity(session, context, activity_id))


async def create_processing_activity(
    session: AsyncSession, context: TenantContext, payload: ProcessingActivityCreate
) -> ProcessingActivityRead:
    context.require(PermissionCode.PRIVACY_MANAGE)
    owner_id = await _require_owner(session, context, payload.owner_membership_id)
    vendor_id = await _require_vendor(session, context, payload.vendor_id)
    activity = ProcessingActivity(
        tenant_id=context.organization_id,
        activity_code=payload.activity_code,
        name=payload.name,
        purpose=payload.purpose,
        lawful_basis=payload.lawful_basis.value,
        controller_role=payload.controller_role.value,
        special_category_data=payload.special_category_data,
        data_subject_categories=payload.data_subject_categories,
        personal_data_categories=payload.personal_data_categories,
        systems=payload.systems,
        retention_period=payload.retention_period,
        transfer_mechanism=payload.transfer_mechanism,
        vendor_id=vendor_id,
        owner_membership_id=owner_id,
        status=payload.status.value,
        last_reviewed_at=payload.last_reviewed_at,
        next_review_at=payload.next_review_at,
    )
    session.add(activity)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A processing activity with this code already exists."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, PrivacyAuditAction.ACTIVITY_CREATED),
        entity_type="processing_activity",
        entity_id=activity.id,
        metadata={
            "activity_code": activity.activity_code,
            "lawful_basis": activity.lawful_basis,
            "status": activity.status,
            "special_category_data": activity.special_category_data,
            "vendor_id": str(vendor_id) if vendor_id is not None else None,
        },
    )
    result = await _activity_read(session, activity)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A processing activity with this code already exists."
        ) from None
    await restore_tenant_context(session, context)
    return result


async def update_processing_activity(
    session: AsyncSession,
    context: TenantContext,
    activity_id: uuid.UUID,
    payload: ProcessingActivityUpdate,
) -> ProcessingActivityRead:
    context.require(PermissionCode.PRIVACY_MANAGE)
    activity = await _get_activity(session, context, activity_id)
    fields = payload.model_fields_set
    if "owner_membership_id" in fields:
        activity.owner_membership_id = await _require_owner(
            session, context, payload.owner_membership_id
        )
    if "vendor_id" in fields:
        activity.vendor_id = await _require_vendor(session, context, payload.vendor_id)
    simple_fields = (
        "activity_code",
        "name",
        "purpose",
        "controller_role",
        "special_category_data",
        "data_subject_categories",
        "personal_data_categories",
        "systems",
        "retention_period",
        "transfer_mechanism",
        "status",
        "last_reviewed_at",
        "next_review_at",
    )
    for field in simple_fields:
        if field not in fields:
            continue
        value = getattr(payload, field)
        if field in {"controller_role", "status"} and value is not None:
            value = value.value
        setattr(activity, field, value)
    if "lawful_basis" in fields and payload.lawful_basis is not None:
        activity.lawful_basis = payload.lawful_basis.value
    if (
        activity.next_review_at is not None
        and activity.last_reviewed_at is not None
        and activity.next_review_at < activity.last_reviewed_at
    ):
        raise AppError(
            422,
            "validation_error",
            "Next review date must not be before the last reviewed date.",
        )
    try:
        await session.flush()
        await session.refresh(activity)
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A processing activity with this code already exists."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, PrivacyAuditAction.ACTIVITY_UPDATED),
        entity_type="processing_activity",
        entity_id=activity.id,
        metadata={"activity_code": activity.activity_code, "status": activity.status},
    )
    result = await _activity_read(session, activity)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A processing activity with this code already exists."
        ) from None
    await restore_tenant_context(session, context)
    return result


async def _dpia_reads(
    session: AsyncSession,
    rows: list[tuple[Dpia, str, str]],
) -> list[DpiaRead]:
    if not rows:
        return []
    creator_refs = await _membership_refs(
        session, {item.created_by_membership_id for item, _, _ in rows}
    )
    return [
        DpiaRead(
            id=item.id,
            processing_activity_id=item.processing_activity_id,
            activity_code=activity_code,
            activity_name=activity_name,
            title=item.title,
            status=DpiaStatus(item.status),
            screening_outcome=DpiaScreening(item.screening_outcome),
            risk_rating=PrivacyRiskRating(item.risk_rating),
            necessity_assessment=item.necessity_assessment,
            risk_description=item.risk_description,
            mitigation_measures=item.mitigation_measures,
            residual_risk_rating=(
                PrivacyRiskRating(item.residual_risk_rating)
                if item.residual_risk_rating is not None
                else None
            ),
            dpo_opinion=item.dpo_opinion,
            next_review_at=item.next_review_at,
            created_by=creator_refs[item.created_by_membership_id],
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item, activity_code, activity_name in rows
    ]


async def _dpia_row(
    session: AsyncSession, context: TenantContext, dpia: Dpia
) -> tuple[Dpia, str, str]:
    row = (
        await session.execute(
            select(Dpia, ProcessingActivity.activity_code, ProcessingActivity.name)
            .join(
                ProcessingActivity,
                (ProcessingActivity.id == Dpia.processing_activity_id)
                & (ProcessingActivity.tenant_id == Dpia.tenant_id),
            )
            .where(Dpia.id == dpia.id, Dpia.tenant_id == context.organization_id)
        )
    ).one()
    return (row[0], row[1], row[2])


async def list_dpias(
    session: AsyncSession,
    context: TenantContext,
    *,
    activity_id: uuid.UUID | None,
    status: DpiaStatus | None,
    limit: int,
    offset: int,
) -> DpiaListResponse:
    context.require(PermissionCode.PRIVACY_READ)
    filters = [Dpia.tenant_id == context.organization_id]
    if activity_id is not None:
        filters.append(Dpia.processing_activity_id == activity_id)
    if status is not None:
        filters.append(Dpia.status == status.value)
    total = int(await session.scalar(select(func.count()).select_from(Dpia).where(*filters)) or 0)
    rows = (
        await session.execute(
            select(Dpia, ProcessingActivity.activity_code, ProcessingActivity.name)
            .join(
                ProcessingActivity,
                (ProcessingActivity.id == Dpia.processing_activity_id)
                & (ProcessingActivity.tenant_id == Dpia.tenant_id),
            )
            .where(*filters)
            .order_by(Dpia.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    items = await _dpia_reads(session, [(row[0], row[1], row[2]) for row in rows])
    return DpiaListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_dpia(session: AsyncSession, context: TenantContext, dpia_id: uuid.UUID) -> DpiaRead:
    context.require(PermissionCode.PRIVACY_READ)
    dpia = await _get_dpia(session, context, dpia_id)
    return (await _dpia_reads(session, [await _dpia_row(session, context, dpia)]))[0]


async def create_dpia(
    session: AsyncSession, context: TenantContext, payload: DpiaCreate
) -> DpiaRead:
    context.require(PermissionCode.PRIVACY_MANAGE)
    if payload.status in {DpiaStatus.APPROVED, DpiaStatus.REJECTED} and not payload.dpo_opinion:
        raise AppError(
            422, "validation_error", "A DPO opinion is required to approve or reject a DPIA."
        )
    await _get_activity(session, context, payload.processing_activity_id)
    dpia = Dpia(
        tenant_id=context.organization_id,
        processing_activity_id=payload.processing_activity_id,
        title=payload.title,
        status=payload.status.value,
        screening_outcome=payload.screening_outcome.value,
        risk_rating=payload.risk_rating.value,
        necessity_assessment=payload.necessity_assessment,
        risk_description=payload.risk_description,
        mitigation_measures=payload.mitigation_measures,
        residual_risk_rating=(
            payload.residual_risk_rating.value if payload.residual_risk_rating else None
        ),
        dpo_opinion=payload.dpo_opinion,
        next_review_at=payload.next_review_at,
        created_by_membership_id=context.membership_id,
    )
    session.add(dpia)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, PrivacyAuditAction.DPIA_CREATED),
        entity_type="dpia",
        entity_id=dpia.id,
        metadata={
            "processing_activity_id": str(dpia.processing_activity_id),
            "status": dpia.status,
            "risk_rating": dpia.risk_rating,
            "screening_outcome": dpia.screening_outcome,
        },
    )
    result = (await _dpia_reads(session, [await _dpia_row(session, context, dpia)]))[0]
    await session.commit()
    await restore_tenant_context(session, context)
    return result


async def update_dpia(
    session: AsyncSession, context: TenantContext, dpia_id: uuid.UUID, payload: DpiaUpdate
) -> DpiaRead:
    context.require(PermissionCode.PRIVACY_MANAGE)
    dpia = await _get_dpia(session, context, dpia_id)
    fields = payload.model_fields_set
    simple_fields = (
        "title",
        "necessity_assessment",
        "risk_description",
        "mitigation_measures",
        "dpo_opinion",
        "next_review_at",
    )
    for field in simple_fields:
        if field in fields:
            setattr(dpia, field, getattr(payload, field))
    if "screening_outcome" in fields and payload.screening_outcome is not None:
        dpia.screening_outcome = payload.screening_outcome.value
    if "risk_rating" in fields and payload.risk_rating is not None:
        dpia.risk_rating = payload.risk_rating.value
    if "residual_risk_rating" in fields:
        dpia.residual_risk_rating = (
            payload.residual_risk_rating.value if payload.residual_risk_rating else None
        )
    if "status" in fields and payload.status is not None:
        dpia.status = payload.status.value
    if dpia.status in {DpiaStatus.APPROVED.value, DpiaStatus.REJECTED.value} and not (
        dpia.dpo_opinion and dpia.dpo_opinion.strip()
    ):
        raise AppError(
            422, "validation_error", "A DPO opinion is required to approve or reject a DPIA."
        )
    await session.flush()
    await session.refresh(dpia)
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, PrivacyAuditAction.DPIA_UPDATED),
        entity_type="dpia",
        entity_id=dpia.id,
        metadata={"status": dpia.status, "risk_rating": dpia.risk_rating},
    )
    result = (await _dpia_reads(session, [await _dpia_row(session, context, dpia)]))[0]
    await session.commit()
    await restore_tenant_context(session, context)
    return result


def _dsr_overdue(dsr: DataSubjectRequest) -> bool:
    return (
        dsr.status not in {status.value for status in CLOSED_DSR_STATUSES}
        and dsr.due_at < datetime.now(UTC).date()
    )


async def _dsr_reads(
    session: AsyncSession,
    rows: list[tuple[DataSubjectRequest, str | None, str | None]],
    creator_refs: dict[uuid.UUID, MembershipRef],
) -> list[DsrRead]:
    return [
        DsrRead(
            id=item.id,
            request_code=item.request_code,
            request_type=DsrType(item.request_type),
            requester_name=item.requester_name,
            identity_verified=item.identity_verified,
            received_at=item.received_at,
            due_at=item.due_at,
            overdue=_dsr_overdue(item),
            status=DsrStatus(item.status),
            processing_activity_id=item.processing_activity_id,
            activity_code=activity_code,
            activity_name=activity_name,
            resolution_summary=item.resolution_summary,
            completed_at=item.completed_at,
            created_by=creator_refs[item.created_by_membership_id],
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item, activity_code, activity_name in rows
    ]


async def _dsr_row(
    session: AsyncSession, context: TenantContext, dsr: DataSubjectRequest
) -> tuple[DataSubjectRequest, str | None, str | None]:
    row = (
        await session.execute(
            select(
                DataSubjectRequest,
                ProcessingActivity.activity_code,
                ProcessingActivity.name,
            )
            .outerjoin(
                ProcessingActivity,
                (ProcessingActivity.id == DataSubjectRequest.processing_activity_id)
                & (ProcessingActivity.tenant_id == DataSubjectRequest.tenant_id),
            )
            .where(
                DataSubjectRequest.id == dsr.id,
                DataSubjectRequest.tenant_id == context.organization_id,
            )
        )
    ).one()
    return dsr, cast(str | None, row[1]), cast(str | None, row[2])


async def list_data_subject_requests(
    session: AsyncSession,
    context: TenantContext,
    *,
    status: DsrStatus | None,
    request_type: DsrType | None,
    limit: int,
    offset: int,
) -> DsrListResponse:
    context.require(PermissionCode.PRIVACY_READ)
    filters = [DataSubjectRequest.tenant_id == context.organization_id]
    if status is not None:
        filters.append(DataSubjectRequest.status == status.value)
    if request_type is not None:
        filters.append(DataSubjectRequest.request_type == request_type.value)
    total = int(
        await session.scalar(select(func.count()).select_from(DataSubjectRequest).where(*filters))
        or 0
    )
    rows = (
        await session.execute(
            select(
                DataSubjectRequest,
                ProcessingActivity.activity_code,
                ProcessingActivity.name,
            )
            .outerjoin(
                ProcessingActivity,
                (ProcessingActivity.id == DataSubjectRequest.processing_activity_id)
                & (ProcessingActivity.tenant_id == DataSubjectRequest.tenant_id),
            )
            .where(*filters)
            .order_by(DataSubjectRequest.due_at.asc(), DataSubjectRequest.request_code.asc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    creator_refs = await _membership_refs(
        session, {row[0].created_by_membership_id for row in rows}
    )
    items = await _dsr_reads(session, [(row[0], row[1], row[2]) for row in rows], creator_refs)
    return DsrListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_data_subject_request(
    session: AsyncSession, context: TenantContext, dsr_id: uuid.UUID
) -> DsrRead:
    context.require(PermissionCode.PRIVACY_READ)
    dsr = await _get_dsr(session, context, dsr_id)
    refs = await _membership_refs(session, {dsr.created_by_membership_id})
    return (await _dsr_reads(session, [await _dsr_row(session, context, dsr)], refs))[0]


async def create_data_subject_request(
    session: AsyncSession, context: TenantContext, payload: DsrCreate
) -> DsrRead:
    context.require(PermissionCode.PRIVACY_MANAGE)
    if payload.processing_activity_id is not None:
        await _get_activity(session, context, payload.processing_activity_id)
    dsr = DataSubjectRequest(
        tenant_id=context.organization_id,
        request_code=payload.request_code,
        request_type=payload.request_type.value,
        requester_name=payload.requester_name,
        identity_verified=payload.identity_verified,
        received_at=payload.received_at,
        due_at=compute_dsr_due_date(payload.received_at),
        status=DsrStatus.RECEIVED.value,
        processing_activity_id=payload.processing_activity_id,
        created_by_membership_id=context.membership_id,
    )
    session.add(dsr)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A data subject request with this code already exists."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, PrivacyAuditAction.DSR_CREATED),
        entity_type="data_subject_request",
        entity_id=dsr.id,
        metadata={
            "request_code": dsr.request_code,
            "request_type": dsr.request_type,
            "received_at": dsr.received_at.isoformat(),
            "due_at": dsr.due_at.isoformat(),
        },
    )
    refs = await _membership_refs(session, {dsr.created_by_membership_id})
    result = (await _dsr_reads(session, [await _dsr_row(session, context, dsr)], refs))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A data subject request with this code already exists."
        ) from None
    await restore_tenant_context(session, context)
    return result


async def update_data_subject_request(
    session: AsyncSession, context: TenantContext, dsr_id: uuid.UUID, payload: DsrUpdate
) -> DsrRead:
    context.require(PermissionCode.PRIVACY_MANAGE)
    dsr = await _get_dsr(session, context, dsr_id)
    was_closed = DsrStatus(dsr.status) in CLOSED_DSR_STATUSES
    fields = payload.model_fields_set
    if "identity_verified" in fields and payload.identity_verified is not None:
        dsr.identity_verified = payload.identity_verified
    if "resolution_summary" in fields:
        dsr.resolution_summary = payload.resolution_summary
    if "status" in fields and payload.status is not None:
        dsr.status = payload.status.value
    closed = DsrStatus(dsr.status) in CLOSED_DSR_STATUSES
    if not closed:
        dsr.completed_at = None
    elif not was_closed or dsr.completed_at is None:
        dsr.completed_at = datetime.now(UTC)
    if dsr.status == DsrStatus.COMPLETED.value and not (
        dsr.resolution_summary and dsr.resolution_summary.strip()
    ):
        raise AppError(
            422,
            "validation_error",
            "A resolution summary is required to complete a data subject request.",
        )
    await session.flush()
    await session.refresh(dsr)
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, PrivacyAuditAction.DSR_UPDATED),
        entity_type="data_subject_request",
        entity_id=dsr.id,
        metadata={
            "request_code": dsr.request_code,
            "status": dsr.status,
            "identity_verified": dsr.identity_verified,
        },
    )
    refs = await _membership_refs(session, {dsr.created_by_membership_id})
    result = (await _dsr_reads(session, [await _dsr_row(session, context, dsr)], refs))[0]
    await session.commit()
    await restore_tenant_context(session, context)
    return result
