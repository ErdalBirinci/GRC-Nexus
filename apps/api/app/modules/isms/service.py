"""Phase 2 ISMS services with tenant and permission checks."""

import csv
import io
import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import (
    Control,
    ControlAssessment,
    ControlRequirementMapping,
    ControlStatusHistory,
    Framework,
    Requirement,
    SoAEntry,
)
from app.modules.isms.schemas import (
    AssessmentCreate,
    AssessmentRead,
    ControlCreate,
    ControlDetailRead,
    ControlRead,
    ControlStatus,
    ControlUpdate,
    FrameworkRead,
    MappingRead,
    MappingUpsert,
    MembershipRef,
    RequirementRead,
    RequirementSummary,
    SoAApplicability,
    SoAApprovalStatus,
    SoAControlRef,
    SoAItemRead,
    SoAUpsert,
    StatusHistoryRead,
)


async def _membership_refs(
    session: AsyncSession, membership_ids: set[uuid.UUID]
) -> dict[uuid.UUID, MembershipRef]:
    if not membership_ids:
        return {}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.id.in_(membership_ids))
        )
    ).all()
    return {row[0]: MembershipRef(id=row[0], display_name=row[1], email=row[2]) for row in rows}


async def _require_owner(
    session: AsyncSession, context: TenantContext, membership_id: uuid.UUID | None
) -> uuid.UUID | None:
    if membership_id is None:
        return None
    membership = await session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.tenant_id == context.organization_id,
            OrganizationMembership.status == "active",
        )
    )
    if membership is None:
        raise AppError(
            422,
            "validation_error",
            "Owner must be an active member of this organization.",
        )
    return membership.id


async def _get_control(session: AsyncSession, control_id: uuid.UUID) -> Control:
    control = await session.get(Control, control_id)
    if control is None:
        raise AppError(404, "not_found", "The requested control was not found.")
    return control


async def _get_requirement(session: AsyncSession, requirement_id: uuid.UUID) -> Requirement:
    requirement = await session.get(Requirement, requirement_id)
    if requirement is None:
        raise AppError(422, "validation_error", "The selected requirement is not available.")
    return requirement


def _search_pattern(query: str | None) -> str | None:
    if query is None:
        return None
    normalized = query.strip()
    if not normalized:
        return None
    escaped = normalized.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _page_offset(page: int, page_size: int) -> int:
    return (page - 1) * page_size


def _requirement_read(requirement: Requirement, framework: Framework) -> RequirementRead:
    return RequirementRead(
        id=requirement.id,
        framework_id=framework.id,
        framework_code=framework.code,
        framework_name=framework.name,
        framework_version=framework.version,
        requirement_code=requirement.requirement_code,
        title=requirement.title,
        description_or_summary=requirement.description_or_summary,
        source_reference=requirement.source_reference,
        applicability_notes=requirement.applicability_notes,
        effective_from=requirement.effective_from,
        effective_to=requirement.effective_to,
        status=requirement.status,
    )


async def list_frameworks(session: AsyncSession, context: TenantContext) -> list[FrameworkRead]:
    context.require(PermissionCode.FRAMEWORK_READ)
    rows = (
        await session.execute(
            select(Framework, func.count(Requirement.id))
            .outerjoin(Requirement, Requirement.framework_id == Framework.id)
            .group_by(Framework.id)
            .order_by(Framework.code)
        )
    ).all()
    return [
        FrameworkRead(
            id=framework.id,
            code=framework.code,
            name=framework.name,
            publisher=framework.publisher,
            version=framework.version,
            jurisdiction=framework.jurisdiction,
            source_url=framework.source_url,
            license_notes=framework.license_notes,
            effective_from=framework.effective_from,
            effective_to=framework.effective_to,
            status=framework.status,
            requirement_count=requirement_count,
        )
        for framework, requirement_count in rows
    ]


async def _requirement_rows(
    session: AsyncSession, framework_id: uuid.UUID | None = None
) -> list[tuple[Requirement, Framework]]:
    query = (
        select(Requirement, Framework)
        .join(Framework, Framework.id == Requirement.framework_id)
        .order_by(Framework.code, Requirement.requirement_code)
    )
    if framework_id is not None:
        query = query.where(Requirement.framework_id == framework_id)
    return list((await session.execute(query)).all())


async def list_requirements(
    session: AsyncSession,
    context: TenantContext,
    *,
    framework_id: uuid.UUID | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[RequirementRead], int]:
    context.require(PermissionCode.FRAMEWORK_READ)
    filters = []
    if framework_id is not None:
        framework = await session.get(Framework, framework_id)
        if framework is None:
            raise AppError(404, "not_found", "The requested framework was not found.")
        filters.append(Requirement.framework_id == framework_id)
    pattern = _search_pattern(q)
    if pattern is not None:
        filters.append(
            or_(
                Requirement.requirement_code.ilike(pattern, escape="\\"),
                Requirement.title.ilike(pattern, escape="\\"),
                Requirement.description_or_summary.ilike(pattern, escape="\\"),
                Requirement.source_reference.ilike(pattern, escape="\\"),
            )
        )
    total = int(
        await session.scalar(
            select(func.count())
            .select_from(Requirement)
            .join(Framework, Framework.id == Requirement.framework_id)
            .where(*filters)
        )
        or 0
    )
    rows = (
        await session.execute(
            select(Requirement, Framework)
            .join(Framework, Framework.id == Requirement.framework_id)
            .where(*filters)
            .order_by(Framework.code, Requirement.requirement_code, Requirement.id)
            .offset(_page_offset(page, page_size))
            .limit(page_size)
        )
    ).all()
    return [_requirement_read(requirement, framework) for requirement, framework in rows], total


async def _control_reads(session: AsyncSession, controls: list[Control]) -> list[ControlRead]:
    if not controls:
        return []
    owner_refs = await _membership_refs(
        session,
        {control.owner_membership_id for control in controls if control.owner_membership_id},
    )
    mapping_counts = dict(
        (
            await session.execute(
                select(ControlRequirementMapping.control_id, func.count())
                .where(
                    ControlRequirementMapping.control_id.in_([control.id for control in controls])
                )
                .group_by(ControlRequirementMapping.control_id)
            )
        ).all()
    )
    return [
        ControlRead(
            id=control.id,
            control_code=control.control_code,
            title=control.title,
            description=control.description,
            control_domain=control.control_domain,
            control_type=control.control_type,
            owner=(
                owner_refs.get(control.owner_membership_id) if control.owner_membership_id else None
            ),
            implementation_status=ControlStatus(control.implementation_status),
            review_date=control.review_date,
            mapping_count=mapping_counts.get(control.id, 0),
            created_at=control.created_at,
            updated_at=control.updated_at,
        )
        for control in controls
    ]


async def _mapping_reads(session: AsyncSession, control_id: uuid.UUID) -> list[MappingRead]:
    rows = (
        await session.execute(
            select(ControlRequirementMapping, Requirement, Framework)
            .join(Requirement, Requirement.id == ControlRequirementMapping.requirement_id)
            .join(Framework, Framework.id == Requirement.framework_id)
            .where(ControlRequirementMapping.control_id == control_id)
            .order_by(Framework.code, Requirement.requirement_code)
        )
    ).all()
    reviewer_refs = await _membership_refs(
        session,
        {
            mapping.reviewed_by_membership_id
            for mapping, _, _ in rows
            if mapping.reviewed_by_membership_id is not None
        },
    )
    return [
        MappingRead(
            id=mapping.id,
            control_id=mapping.control_id,
            requirement=RequirementSummary(
                id=requirement.id,
                framework_id=framework.id,
                framework_code=framework.code,
                framework_name=framework.name,
                framework_version=framework.version,
                requirement_code=requirement.requirement_code,
                title=requirement.title,
                status=requirement.status,
            ),
            mapping_type=mapping.mapping_type,
            rationale=mapping.rationale,
            confidence=mapping.confidence,
            review_status=mapping.review_status,
            source_reference=mapping.source_reference,
            reviewed_by=(
                reviewer_refs.get(mapping.reviewed_by_membership_id)
                if mapping.reviewed_by_membership_id is not None
                else None
            ),
            reviewed_at=mapping.reviewed_at,
            created_at=mapping.created_at,
            updated_at=mapping.updated_at,
        )
        for mapping, requirement, framework in rows
    ]


async def _assessment_reads(session: AsyncSession, control_id: uuid.UUID) -> list[AssessmentRead]:
    assessments = (
        await session.scalars(
            select(ControlAssessment)
            .where(ControlAssessment.control_id == control_id)
            .order_by(ControlAssessment.assessment_date.desc(), ControlAssessment.created_at.desc())
        )
    ).all()
    assessor_refs = await _membership_refs(
        session, {assessment.assessor_membership_id for assessment in assessments}
    )
    return [
        AssessmentRead(
            id=assessment.id,
            control_id=assessment.control_id,
            assessment_date=assessment.assessment_date,
            assessor=assessor_refs[assessment.assessor_membership_id],
            result=ControlStatus(assessment.result),
            scope=assessment.scope,
            notes=assessment.notes,
            next_review_date=assessment.next_review_date,
            created_at=assessment.created_at,
            updated_at=assessment.updated_at,
        )
        for assessment in assessments
    ]


async def _history_reads(session: AsyncSession, control_id: uuid.UUID) -> list[StatusHistoryRead]:
    history = (
        await session.scalars(
            select(ControlStatusHistory)
            .where(ControlStatusHistory.control_id == control_id)
            .order_by(ControlStatusHistory.changed_at.desc(), ControlStatusHistory.id.desc())
        )
    ).all()
    actor_refs = await _membership_refs(
        session, {item.changed_by_membership_id for item in history}
    )
    return [
        StatusHistoryRead(
            id=item.id,
            control_id=item.control_id,
            from_status=ControlStatus(item.from_status) if item.from_status else None,
            to_status=ControlStatus(item.to_status),
            changed_by=actor_refs[item.changed_by_membership_id],
            changed_at=item.changed_at,
            source=item.source,
            note=item.note,
        )
        for item in history
    ]


async def _control_detail(session: AsyncSession, control: Control) -> ControlDetailRead:
    base = (await _control_reads(session, [control]))[0]
    return ControlDetailRead(
        **base.model_dump(),
        mappings=await _mapping_reads(session, control.id),
        assessments=await _assessment_reads(session, control.id),
        status_history=await _history_reads(session, control.id),
    )


async def list_controls(
    session: AsyncSession,
    context: TenantContext,
    *,
    q: str | None = None,
    implementation_status: ControlStatus | None = None,
    owner_membership_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[ControlRead], int]:
    context.require(PermissionCode.CONTROL_READ)
    filters = []
    pattern = _search_pattern(q)
    if pattern is not None:
        filters.append(
            or_(
                Control.control_code.ilike(pattern, escape="\\"),
                Control.title.ilike(pattern, escape="\\"),
                Control.description.ilike(pattern, escape="\\"),
                Control.control_domain.ilike(pattern, escape="\\"),
                Control.control_type.ilike(pattern, escape="\\"),
            )
        )
    if implementation_status is not None:
        filters.append(Control.implementation_status == implementation_status.value)
    if owner_membership_id is not None:
        filters.append(Control.owner_membership_id == owner_membership_id)
    total = int(
        await session.scalar(select(func.count()).select_from(Control).where(*filters)) or 0
    )
    controls = list(
        await session.scalars(
            select(Control)
            .where(*filters)
            .order_by(Control.control_code, Control.id)
            .offset(_page_offset(page, page_size))
            .limit(page_size)
        )
    )
    return await _control_reads(session, controls), total


async def get_control(
    session: AsyncSession, context: TenantContext, control_id: uuid.UUID
) -> ControlDetailRead:
    context.require(PermissionCode.CONTROL_READ)
    return await _control_detail(session, await _get_control(session, control_id))


async def create_control(
    session: AsyncSession, context: TenantContext, payload: ControlCreate
) -> ControlDetailRead:
    context.require(PermissionCode.CONTROL_MANAGE)
    owner_id = await _require_owner(session, context, payload.owner_membership_id)
    control = Control(
        tenant_id=context.organization_id,
        control_code=payload.control_code,
        title=payload.title,
        description=payload.description,
        control_domain=payload.control_domain,
        control_type=payload.control_type,
        owner_membership_id=owner_id,
        implementation_status=payload.implementation_status.value,
        review_date=payload.review_date,
    )
    session.add(control)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A control with this code already exists.") from None
    session.add(
        ControlStatusHistory(
            tenant_id=context.organization_id,
            control_id=control.id,
            from_status=None,
            to_status=payload.implementation_status.value,
            changed_by_membership_id=context.membership_id,
            source="manual",
            note="Control created",
        )
    )
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.CONTROL_CREATED,
        entity_type="control",
        entity_id=control.id,
        metadata={
            "control_code": control.control_code,
            "initial_status": control.implementation_status,
            "owner_membership_id": str(owner_id) if owner_id else None,
        },
    )
    await session.refresh(control)
    result = await _control_detail(session, control)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A control with this code already exists.") from None
    return result


async def update_control(
    session: AsyncSession,
    context: TenantContext,
    control_id: uuid.UUID,
    payload: ControlUpdate,
) -> ControlDetailRead:
    context.require(PermissionCode.CONTROL_MANAGE)
    control = await _get_control(session, control_id)
    fields = payload.model_fields_set
    changed: list[str] = []

    if "title" in fields and payload.title is not None and payload.title != control.title:
        control.title = payload.title
        changed.append("title")
    for field_name in ("description", "control_domain", "control_type"):
        if field_name in fields:
            value = getattr(payload, field_name)
            if getattr(control, field_name) != value:
                setattr(control, field_name, value)
                changed.append(field_name)
    if "owner_membership_id" in fields:
        owner_id = await _require_owner(session, context, payload.owner_membership_id)
        if control.owner_membership_id != owner_id:
            control.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if "review_date" in fields and payload.review_date != control.review_date:
        control.review_date = payload.review_date
        changed.append("review_date")

    previous_status = control.implementation_status
    status_changed = False
    if (
        "implementation_status" in fields
        and payload.implementation_status is not None
        and payload.implementation_status.value != previous_status
    ):
        control.implementation_status = payload.implementation_status.value
        changed.append("implementation_status")
        status_changed = True
        session.add(
            ControlStatusHistory(
                tenant_id=context.organization_id,
                control_id=control.id,
                from_status=previous_status,
                to_status=control.implementation_status,
                changed_by_membership_id=context.membership_id,
                source="manual",
                note=payload.status_note,
            )
        )

    if payload.status_note and not status_changed:
        raise AppError(422, "validation_error", "A status note requires a status change.")
    if not changed:
        return await _control_detail(session, control)

    await session.flush()
    metadata: dict[str, object] = {"fields": sorted(changed)}
    if status_changed:
        metadata["from_status"] = previous_status
        metadata["to_status"] = control.implementation_status
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.CONTROL_UPDATED,
        entity_type="control",
        entity_id=control.id,
        metadata=metadata,
    )
    await session.refresh(control)
    result = await _control_detail(session, control)
    await session.commit()
    return result


async def upsert_mapping(
    session: AsyncSession,
    context: TenantContext,
    control_id: uuid.UUID,
    requirement_id: uuid.UUID,
    payload: MappingUpsert,
) -> MappingRead:
    context.require(PermissionCode.CONTROL_MANAGE)
    control = await _get_control(session, control_id)
    requirement = await _get_requirement(session, requirement_id)
    mapping = await session.scalar(
        select(ControlRequirementMapping).where(
            ControlRequirementMapping.control_id == control.id,
            ControlRequirementMapping.requirement_id == requirement.id,
        )
    )
    created = mapping is None
    if mapping is None:
        mapping = ControlRequirementMapping(
            tenant_id=context.organization_id,
            control_id=control.id,
            requirement_id=requirement.id,
        )
        session.add(mapping)
    mapping.mapping_type = payload.mapping_type.value
    mapping.rationale = payload.rationale
    mapping.confidence = payload.confidence.value
    mapping.review_status = payload.review_status.value
    mapping.source_reference = payload.source_reference
    if payload.review_status.value == "unreviewed":
        mapping.reviewed_by_membership_id = None
        mapping.reviewed_at = None
    else:
        mapping.reviewed_by_membership_id = context.membership_id
        mapping.reviewed_at = datetime.now(UTC)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "This requirement is already mapped.") from None
    await session.refresh(mapping)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.CONTROL_MAPPING_UPDATED,
        entity_type="control_requirement_mapping",
        entity_id=mapping.id,
        metadata={
            "control_id": str(control.id),
            "requirement_id": str(requirement.id),
            "mapping_type": mapping.mapping_type,
            "review_status": mapping.review_status,
            "created": created,
        },
    )
    mappings = await _mapping_reads(session, control.id)
    result = next(item for item in mappings if item.id == mapping.id)
    await session.commit()
    return result


async def create_assessment(
    session: AsyncSession,
    context: TenantContext,
    control_id: uuid.UUID,
    payload: AssessmentCreate,
) -> AssessmentRead:
    context.require(PermissionCode.ASSESSMENT_MANAGE)
    control = await _get_control(session, control_id)
    previous_status = control.implementation_status
    assessment = ControlAssessment(
        tenant_id=context.organization_id,
        control_id=control.id,
        assessment_date=payload.assessment_date,
        assessor_membership_id=context.membership_id,
        result=payload.result.value,
        scope=payload.scope,
        notes=payload.notes,
        next_review_date=payload.next_review_date,
    )
    session.add(assessment)
    await session.flush()
    if payload.result.value != previous_status:
        control.implementation_status = payload.result.value
        session.add(
            ControlStatusHistory(
                tenant_id=context.organization_id,
                control_id=control.id,
                from_status=previous_status,
                to_status=payload.result.value,
                changed_by_membership_id=context.membership_id,
                source="assessment",
                note=payload.scope,
            )
        )
    if payload.next_review_date is not None:
        control.review_date = payload.next_review_date
    await session.flush()
    await session.refresh(assessment)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.CONTROL_ASSESSMENT_RECORDED,
        entity_type="control_assessment",
        entity_id=assessment.id,
        metadata={
            "control_id": str(control.id),
            "result": payload.result.value,
            "from_status": previous_status,
            "to_status": control.implementation_status,
        },
    )
    assessor_refs = await _membership_refs(session, {context.membership_id})
    result = AssessmentRead(
        id=assessment.id,
        control_id=assessment.control_id,
        assessment_date=assessment.assessment_date,
        assessor=assessor_refs[assessment.assessor_membership_id],
        result=ControlStatus(assessment.result),
        scope=assessment.scope,
        notes=assessment.notes,
        next_review_date=assessment.next_review_date,
        created_at=assessment.created_at,
        updated_at=assessment.updated_at,
    )
    await session.commit()
    return result


async def _build_soa_items(
    session: AsyncSession, requirement_rows: list[tuple[Requirement, Framework]]
) -> list[SoAItemRead]:
    if not requirement_rows:
        return []
    requirement_ids = [requirement.id for requirement, _ in requirement_rows]
    entries = (
        await session.scalars(select(SoAEntry).where(SoAEntry.requirement_id.in_(requirement_ids)))
    ).all()
    entry_by_requirement = {entry.requirement_id: entry for entry in entries}
    approval_refs = await _membership_refs(
        session,
        {
            entry.approved_by_membership_id
            for entry in entries
            if entry.approved_by_membership_id is not None
        },
    )
    mapping_rows = (
        await session.execute(
            select(ControlRequirementMapping, Control)
            .join(Control, Control.id == ControlRequirementMapping.control_id)
            .where(ControlRequirementMapping.requirement_id.in_(requirement_ids))
            .order_by(Control.control_code)
        )
    ).all()
    mappings_by_requirement: dict[uuid.UUID, list[SoAControlRef]] = {}
    for mapping, control in mapping_rows:
        mappings_by_requirement.setdefault(mapping.requirement_id, []).append(
            SoAControlRef(
                id=control.id,
                control_code=control.control_code,
                title=control.title,
                implementation_status=ControlStatus(control.implementation_status),
                mapping_type=mapping.mapping_type,
                review_status=mapping.review_status,
            )
        )

    items: list[SoAItemRead] = []
    for requirement, framework in requirement_rows:
        entry = entry_by_requirement.get(requirement.id)
        items.append(
            SoAItemRead(
                requirement=_requirement_read(requirement, framework),
                applicability=entry.applicability if entry else "not_assessed",
                rationale=entry.rationale if entry else None,
                approval_status=entry.approval_status if entry else "draft",
                approved_by=(
                    approval_refs.get(entry.approved_by_membership_id)
                    if entry and entry.approved_by_membership_id
                    else None
                ),
                approved_at=entry.approved_at if entry else None,
                mapped_controls=mappings_by_requirement.get(requirement.id, []),
            )
        )
    return items


async def list_soa(
    session: AsyncSession,
    context: TenantContext,
    *,
    q: str | None = None,
    applicability: SoAApplicability | None = None,
    approval_status: SoAApprovalStatus | None = None,
    framework_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[SoAItemRead], int]:
    context.require(PermissionCode.CONTROL_READ)
    filters = []
    if framework_id is not None:
        framework = await session.get(Framework, framework_id)
        if framework is None:
            raise AppError(404, "not_found", "The requested framework was not found.")
        filters.append(Requirement.framework_id == framework_id)
    pattern = _search_pattern(q)
    if pattern is not None:
        filters.append(
            or_(
                Requirement.requirement_code.ilike(pattern, escape="\\"),
                Requirement.title.ilike(pattern, escape="\\"),
                Requirement.description_or_summary.ilike(pattern, escape="\\"),
                Requirement.source_reference.ilike(pattern, escape="\\"),
            )
        )
    soa_join = and_(
        SoAEntry.requirement_id == Requirement.id,
        SoAEntry.tenant_id == context.organization_id,
    )
    if applicability is not None:
        if applicability is SoAApplicability.NOT_ASSESSED:
            filters.append(or_(SoAEntry.id.is_(None), SoAEntry.applicability == "not_assessed"))
        else:
            filters.append(SoAEntry.applicability == applicability.value)
    if approval_status is not None:
        if approval_status is SoAApprovalStatus.DRAFT:
            filters.append(or_(SoAEntry.id.is_(None), SoAEntry.approval_status == "draft"))
        else:
            filters.append(SoAEntry.approval_status == approval_status.value)
    total = int(
        await session.scalar(
            select(func.count())
            .select_from(Requirement)
            .join(Framework, Framework.id == Requirement.framework_id)
            .outerjoin(SoAEntry, soa_join)
            .where(*filters)
        )
        or 0
    )
    rows = (
        await session.execute(
            select(Requirement, Framework)
            .join(Framework, Framework.id == Requirement.framework_id)
            .outerjoin(SoAEntry, soa_join)
            .where(*filters)
            .order_by(Framework.code, Requirement.requirement_code, Requirement.id)
            .offset(_page_offset(page, page_size))
            .limit(page_size)
        )
    ).all()
    return await _build_soa_items(session, list(rows)), total


async def update_soa(
    session: AsyncSession,
    context: TenantContext,
    requirement_id: uuid.UUID,
    payload: SoAUpsert,
) -> SoAItemRead:
    context.require(PermissionCode.CONTROL_MANAGE)
    requirement = await _get_requirement(session, requirement_id)
    entry = await session.scalar(select(SoAEntry).where(SoAEntry.requirement_id == requirement.id))
    if entry is None:
        entry = SoAEntry(
            tenant_id=context.organization_id,
            requirement_id=requirement.id,
            applicability=payload.applicability.value,
            rationale=payload.rationale,
            approval_status=payload.approval_status.value,
        )
        session.add(entry)
    entry.applicability = payload.applicability.value
    entry.rationale = payload.rationale
    entry.approval_status = payload.approval_status.value
    if payload.approval_status.value == "approved":
        entry.approved_by_membership_id = context.membership_id
        entry.approved_at = datetime.now(UTC)
    else:
        entry.approved_by_membership_id = None
        entry.approved_at = None
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "The SoA entry was updated concurrently.") from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.SOA_UPDATED,
        entity_type="soa_entry",
        entity_id=entry.id,
        metadata={
            "requirement_id": str(requirement.id),
            "applicability": entry.applicability,
            "approval_status": entry.approval_status,
        },
    )
    framework = await session.get(Framework, requirement.framework_id)
    if framework is None:
        raise AppError(404, "not_found", "The requested framework was not found.")
    items = await _build_soa_items(session, [(requirement, framework)])
    result = items[0]
    await session.commit()
    return result


def _csv_cell(value: object) -> str:
    text_value = "" if value is None else str(value)
    if text_value.startswith(("=", "+", "-", "@")):
        return f"'{text_value}"
    return text_value


async def export_soa_csv(session: AsyncSession, context: TenantContext) -> str:
    context.require(PermissionCode.SOA_EXPORT)
    items = await _build_soa_items(session, await _requirement_rows(session))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Framework code",
            "Framework name",
            "Framework version",
            "Requirement code",
            "Requirement title",
            "Applicability",
            "Rationale",
            "Approval status",
            "Approved by",
            "Approved at",
            "Mapped controls",
        ]
    )
    for item in items:
        mapped = "; ".join(
            f"{control.control_code} ({control.implementation_status.value})"
            for control in item.mapped_controls
        )
        writer.writerow(
            [
                _csv_cell(item.requirement.framework_code),
                _csv_cell(item.requirement.framework_name),
                _csv_cell(item.requirement.framework_version),
                _csv_cell(item.requirement.requirement_code),
                _csv_cell(item.requirement.title),
                _csv_cell(item.applicability.value),
                _csv_cell(item.rationale or ""),
                _csv_cell(item.approval_status.value),
                _csv_cell(item.approved_by.display_name if item.approved_by else ""),
                _csv_cell(item.approved_at.isoformat() if item.approved_at else ""),
                _csv_cell(mapped),
            ]
        )
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.SOA_EXPORTED,
        entity_type="soa",
        entity_id=None,
        metadata={"row_count": len(items)},
    )
    await session.commit()
    return output.getvalue()
