"""Vendor risk register queries and mutations."""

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
from app.modules.vendors.models import (
    Vendor,
    VendorAssessment,
    VendorQuestionnaire,
    VendorQuestionnaireAnswer,
)
from app.modules.vendors.questionnaire import (
    ANSWER_SCORES,
    QUESTIONNAIRE_QUESTIONS,
    QUESTIONS_BY_CODE,
    add_one_year,
    score_answers,
)
from app.modules.vendors.schemas import (
    AssessmentRiskRating,
    AssessmentStatus,
    MembershipRef,
    QuestionnaireAnswerOption,
    QuestionnaireQuestionRead,
    QuestionnaireStatus,
    VendorAssessmentCreate,
    VendorAssessmentRead,
    VendorCategory,
    VendorCreate,
    VendorCriticality,
    VendorDetailRead,
    VendorListResponse,
    VendorQuestionnaireCreate,
    VendorQuestionnaireDetailRead,
    VendorQuestionnaireRead,
    VendorQuestionnaireSubmit,
    VendorRead,
    VendorStatus,
    VendorUpdate,
)


class VendorAuditAction(StrEnum):
    """Audit action names for vendor risk events (local until core enum is extended)."""

    VENDOR_CREATED = "vendor.created"
    VENDOR_UPDATED = "vendor.updated"
    VENDOR_ASSESSMENT_CREATED = "vendor.assessment_created"
    VENDOR_QUESTIONNAIRE_CREATED = "vendor.questionnaire_created"
    VENDOR_QUESTIONNAIRE_SENT = "vendor.questionnaire_sent"
    VENDOR_QUESTIONNAIRE_COMPLETED = "vendor.questionnaire_completed"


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
    return await require_active_membership(
        session,
        membership_id,
        tenant_id=context.organization_id,
        message="Owner must be an active member of this organization.",
    )


async def _get_vendor(
    session: AsyncSession, context: TenantContext, vendor_id: uuid.UUID
) -> Vendor:
    vendor = await session.scalar(
        select(Vendor).where(
            Vendor.id == vendor_id,
            Vendor.tenant_id == context.organization_id,
        )
    )
    if vendor is None:
        raise AppError(404, "not_found", "The requested vendor was not found.")
    return vendor


async def _assessment_reads(
    session: AsyncSession, assessments: list[VendorAssessment]
) -> list[VendorAssessmentRead]:
    assessor_refs = await _membership_refs(
        session, {item.assessed_by_membership_id for item in assessments}
    )
    return [
        VendorAssessmentRead(
            id=item.id,
            vendor_id=item.vendor_id,
            assessment_date=item.assessment_date,
            risk_rating=AssessmentRiskRating(item.risk_rating),
            status=AssessmentStatus(item.status),
            summary=item.summary,
            assessed_by=assessor_refs[item.assessed_by_membership_id],
            next_review_at=item.next_review_at,
            created_at=item.created_at,
        )
        for item in assessments
    ]


async def _vendor_reads(session: AsyncSession, vendors: list[Vendor]) -> list[VendorRead]:
    owner_refs = await _membership_refs(
        session, {vendor.owner_membership_id for vendor in vendors if vendor.owner_membership_id}
    )
    vendor_ids = [vendor.id for vendor in vendors]
    assessment_counts: dict[uuid.UUID, int] = {}
    if vendor_ids:
        assessment_counts = dict(
            (
                await session.execute(
                    select(VendorAssessment.vendor_id, func.count())
                    .where(VendorAssessment.vendor_id.in_(vendor_ids))
                    .group_by(VendorAssessment.vendor_id)
                )
            ).all()
        )
    return [
        VendorRead(
            id=vendor.id,
            vendor_code=vendor.vendor_code,
            name=vendor.name,
            category=VendorCategory(vendor.category),
            description=vendor.description,
            criticality=VendorCriticality(vendor.criticality),
            status=VendorStatus(vendor.status),
            contact_name=vendor.contact_name,
            contact_email=vendor.contact_email,
            contact_phone=vendor.contact_phone,
            owner=(
                owner_refs.get(vendor.owner_membership_id)
                if vendor.owner_membership_id is not None
                else None
            ),
            next_review_at=vendor.next_review_at,
            assessment_count=assessment_counts.get(vendor.id, 0),
            created_at=vendor.created_at,
            updated_at=vendor.updated_at,
        )
        for vendor in vendors
    ]


async def _vendor_detail(session: AsyncSession, vendor: Vendor) -> VendorDetailRead:
    base = (await _vendor_reads(session, [vendor]))[0]
    assessments = list(
        await session.scalars(
            select(VendorAssessment)
            .where(
                VendorAssessment.tenant_id == vendor.tenant_id,
                VendorAssessment.vendor_id == vendor.id,
            )
            .order_by(VendorAssessment.assessment_date.desc(), VendorAssessment.created_at.desc())
        )
    )
    return VendorDetailRead(
        **base.model_dump(),
        assessments=await _assessment_reads(session, assessments),
    )


async def list_vendors(
    session: AsyncSession,
    context: TenantContext,
    *,
    search: str | None = None,
    status: VendorStatus | None = None,
    criticality: VendorCriticality | None = None,
    limit: int = 50,
    offset: int = 0,
) -> VendorListResponse:
    context.require(PermissionCode.VENDOR_READ)
    conditions = [Vendor.tenant_id == context.organization_id]
    if search is not None and search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                Vendor.vendor_code.ilike(pattern, escape="\\"),
                Vendor.name.ilike(pattern, escape="\\"),
                Vendor.description.ilike(pattern, escape="\\"),
            )
        )
    if status is not None:
        conditions.append(Vendor.status == status.value)
    if criticality is not None:
        conditions.append(Vendor.criticality == criticality.value)

    total = await session.scalar(select(func.count()).select_from(Vendor).where(*conditions)) or 0
    vendors = list(
        await session.scalars(
            select(Vendor)
            .where(*conditions)
            .order_by(Vendor.name, Vendor.vendor_code)
            .limit(limit)
            .offset(offset)
        )
    )
    return VendorListResponse(
        items=await _vendor_reads(session, vendors),
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_vendor(
    session: AsyncSession, context: TenantContext, vendor_id: uuid.UUID
) -> VendorDetailRead:
    context.require(PermissionCode.VENDOR_READ)
    return await _vendor_detail(session, await _get_vendor(session, context, vendor_id))


async def create_vendor(
    session: AsyncSession, context: TenantContext, payload: VendorCreate
) -> VendorDetailRead:
    context.require(PermissionCode.VENDOR_MANAGE)
    owner_id = await _require_owner(session, context, payload.owner_membership_id)
    vendor = Vendor(
        tenant_id=context.organization_id,
        vendor_code=payload.vendor_code,
        name=payload.name,
        category=payload.category.value,
        description=payload.description,
        criticality=payload.criticality.value,
        status=payload.status.value,
        contact_name=payload.contact_name,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        owner_membership_id=owner_id,
        next_review_at=payload.next_review_at,
    )
    session.add(vendor)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A vendor with this code already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, VendorAuditAction.VENDOR_CREATED),
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={
            "vendor_code": vendor.vendor_code,
            "criticality": vendor.criticality,
            "status": vendor.status,
            "owner_membership_id": str(owner_id) if owner_id is not None else None,
        },
    )
    result = await _vendor_detail(session, vendor)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A vendor with this code already exists.") from None
    await restore_tenant_context(session, context)
    return result


async def update_vendor(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    payload: VendorUpdate,
) -> VendorDetailRead:
    context.require(PermissionCode.VENDOR_MANAGE)
    vendor = await _get_vendor(session, context, vendor_id)
    fields = payload.model_fields_set
    changed: list[str] = []

    for field_name in ("vendor_code", "name"):
        if field_name in fields:
            value = getattr(payload, field_name)
            if value is not None and getattr(vendor, field_name) != value:
                setattr(vendor, field_name, value)
                changed.append(field_name)
    for field_name in ("category", "criticality", "status"):
        if field_name in fields:
            enum_value = getattr(payload, field_name)
            if enum_value is not None:
                raw_value = cast(StrEnum, enum_value).value
                if getattr(vendor, field_name) != raw_value:
                    setattr(vendor, field_name, raw_value)
                    changed.append(field_name)
    for field_name in (
        "description",
        "contact_name",
        "contact_email",
        "contact_phone",
        "next_review_at",
    ):
        if field_name in fields:
            value = getattr(payload, field_name)
            if getattr(vendor, field_name) != value:
                setattr(vendor, field_name, value)
                changed.append(field_name)
    if "owner_membership_id" in fields:
        owner_id = await _require_owner(session, context, payload.owner_membership_id)
        if vendor.owner_membership_id != owner_id:
            vendor.owner_membership_id = owner_id
            changed.append("owner_membership_id")

    if not changed:
        return await _vendor_detail(session, vendor)

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A vendor with this code already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, VendorAuditAction.VENDOR_UPDATED),
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={"fields": changed, "vendor_code": vendor.vendor_code},
    )
    await session.refresh(vendor)
    result = await _vendor_detail(session, vendor)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A vendor with this code already exists.") from None
    await restore_tenant_context(session, context)
    return result


async def list_vendor_assessments(
    session: AsyncSession, context: TenantContext, vendor_id: uuid.UUID
) -> list[VendorAssessmentRead]:
    context.require(PermissionCode.VENDOR_READ)
    vendor = await _get_vendor(session, context, vendor_id)
    assessments = list(
        await session.scalars(
            select(VendorAssessment)
            .where(
                VendorAssessment.tenant_id == vendor.tenant_id,
                VendorAssessment.vendor_id == vendor.id,
            )
            .order_by(VendorAssessment.assessment_date.desc(), VendorAssessment.created_at.desc())
        )
    )
    return await _assessment_reads(session, assessments)


async def create_vendor_assessment(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    payload: VendorAssessmentCreate,
) -> VendorAssessmentRead:
    context.require(PermissionCode.VENDOR_MANAGE)
    vendor = await _get_vendor(session, context, vendor_id)
    assessor_id = (
        context.membership_id
        if payload.assessed_by_membership_id is None
        else await require_active_membership(
            session,
            payload.assessed_by_membership_id,
            tenant_id=context.organization_id,
            message="Assessor must be an active member of this organization.",
        )
    )
    assessment = VendorAssessment(
        tenant_id=context.organization_id,
        vendor_id=vendor.id,
        assessment_date=payload.assessment_date,
        risk_rating=payload.risk_rating.value,
        status=payload.status.value,
        summary=payload.summary,
        assessed_by_membership_id=assessor_id,
        next_review_at=payload.next_review_at,
    )
    session.add(assessment)
    await session.flush()
    await session.refresh(assessment)
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, VendorAuditAction.VENDOR_ASSESSMENT_CREATED),
        entity_type="vendor_assessment",
        entity_id=assessment.id,
        metadata={
            "vendor_id": str(vendor.id),
            "risk_rating": assessment.risk_rating,
            "status": assessment.status,
        },
    )
    assessor_refs = await _membership_refs(session, {assessor_id})
    result = VendorAssessmentRead(
        id=assessment.id,
        vendor_id=assessment.vendor_id,
        assessment_date=assessment.assessment_date,
        risk_rating=AssessmentRiskRating(assessment.risk_rating),
        status=AssessmentStatus(assessment.status),
        summary=assessment.summary,
        assessed_by=assessor_refs[assessor_id],
        next_review_at=assessment.next_review_at,
        created_at=assessment.created_at,
    )
    await session.commit()
    await restore_tenant_context(session, context)
    return result


async def _get_questionnaire(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
) -> VendorQuestionnaire:
    vendor = await _get_vendor(session, context, vendor_id)
    questionnaire = await session.scalar(
        select(VendorQuestionnaire).where(
            VendorQuestionnaire.id == questionnaire_id,
            VendorQuestionnaire.vendor_id == vendor.id,
            VendorQuestionnaire.tenant_id == context.organization_id,
        )
    )
    if questionnaire is None:
        raise AppError(404, "not_found", "The requested vendor questionnaire was not found.")
    return questionnaire


def _questionnaire_read(
    questionnaire: VendorQuestionnaire, creator: MembershipRef
) -> VendorQuestionnaireRead:
    return VendorQuestionnaireRead(
        id=questionnaire.id,
        vendor_id=questionnaire.vendor_id,
        title=questionnaire.title,
        status=QuestionnaireStatus(questionnaire.status),
        due_date=questionnaire.due_date,
        sent_at=questionnaire.sent_at,
        completed_at=questionnaire.completed_at,
        score=questionnaire.score,
        risk_rating=(
            AssessmentRiskRating(questionnaire.risk_rating)
            if questionnaire.risk_rating is not None
            else None
        ),
        created_by=creator,
        created_at=questionnaire.created_at,
        updated_at=questionnaire.updated_at,
    )


async def _questionnaire_reads(
    session: AsyncSession, questionnaires: list[VendorQuestionnaire]
) -> list[VendorQuestionnaireRead]:
    creator_refs = await _membership_refs(
        session, {item.created_by_membership_id for item in questionnaires}
    )
    return [
        _questionnaire_read(item, creator_refs[item.created_by_membership_id])
        for item in questionnaires
    ]


async def _questionnaire_detail(
    session: AsyncSession, questionnaire: VendorQuestionnaire
) -> VendorQuestionnaireDetailRead:
    creator_refs = await _membership_refs(session, {questionnaire.created_by_membership_id})
    base = _questionnaire_read(questionnaire, creator_refs[questionnaire.created_by_membership_id])
    stored_answers = {
        answer.question_code: answer
        for answer in await session.scalars(
            select(VendorQuestionnaireAnswer).where(
                VendorQuestionnaireAnswer.tenant_id == questionnaire.tenant_id,
                VendorQuestionnaireAnswer.questionnaire_id == questionnaire.id,
            )
        )
    }
    questions: list[QuestionnaireQuestionRead] = []
    for question in QUESTIONNAIRE_QUESTIONS:
        stored = stored_answers.get(question.code)
        questions.append(
            QuestionnaireQuestionRead(
                code=question.code,
                text=question.text,
                answer=(
                    QuestionnaireAnswerOption(stored.answer) if stored is not None else None
                ),
                score=stored.score if stored is not None else None,
            )
        )
    return VendorQuestionnaireDetailRead(**base.model_dump(), questions=questions)


async def list_vendor_questionnaires(
    session: AsyncSession, context: TenantContext, vendor_id: uuid.UUID
) -> list[VendorQuestionnaireRead]:
    context.require(PermissionCode.VENDOR_READ)
    vendor = await _get_vendor(session, context, vendor_id)
    questionnaires = list(
        await session.scalars(
            select(VendorQuestionnaire)
            .where(
                VendorQuestionnaire.tenant_id == vendor.tenant_id,
                VendorQuestionnaire.vendor_id == vendor.id,
            )
            .order_by(VendorQuestionnaire.created_at.desc(), VendorQuestionnaire.id)
        )
    )
    return await _questionnaire_reads(session, questionnaires)


async def create_vendor_questionnaire(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    payload: VendorQuestionnaireCreate,
) -> VendorQuestionnaireDetailRead:
    context.require(PermissionCode.VENDOR_MANAGE)
    vendor = await _get_vendor(session, context, vendor_id)
    questionnaire = VendorQuestionnaire(
        tenant_id=context.organization_id,
        vendor_id=vendor.id,
        title=payload.title,
        status=QuestionnaireStatus.DRAFT.value,
        due_date=payload.due_date,
        created_by_membership_id=context.membership_id,
    )
    session.add(questionnaire)
    await session.flush()
    await session.refresh(questionnaire)
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, VendorAuditAction.VENDOR_QUESTIONNAIRE_CREATED),
        entity_type="vendor_questionnaire",
        entity_id=questionnaire.id,
        metadata={
            "vendor_id": str(vendor.id),
            "vendor_code": vendor.vendor_code,
            "title": questionnaire.title,
        },
    )
    result = await _questionnaire_detail(session, questionnaire)
    await session.commit()
    await restore_tenant_context(session, context)
    return result


async def get_vendor_questionnaire(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
) -> VendorQuestionnaireDetailRead:
    context.require(PermissionCode.VENDOR_READ)
    questionnaire = await _get_questionnaire(session, context, vendor_id, questionnaire_id)
    return await _questionnaire_detail(session, questionnaire)


async def send_vendor_questionnaire(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
) -> VendorQuestionnaireDetailRead:
    context.require(PermissionCode.VENDOR_MANAGE)
    questionnaire = await _get_questionnaire(session, context, vendor_id, questionnaire_id)
    if questionnaire.status != QuestionnaireStatus.DRAFT.value:
        raise AppError(409, "conflict", "Only a draft questionnaire can be sent.")
    questionnaire.status = QuestionnaireStatus.SENT.value
    questionnaire.sent_at = datetime.now(UTC)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, VendorAuditAction.VENDOR_QUESTIONNAIRE_SENT),
        entity_type="vendor_questionnaire",
        entity_id=questionnaire.id,
        metadata={"vendor_id": str(questionnaire.vendor_id), "title": questionnaire.title},
    )
    await session.refresh(questionnaire)
    result = await _questionnaire_detail(session, questionnaire)
    await session.commit()
    await restore_tenant_context(session, context)
    return result


async def submit_vendor_questionnaire(
    session: AsyncSession,
    context: TenantContext,
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
    payload: VendorQuestionnaireSubmit,
) -> VendorQuestionnaireDetailRead:
    context.require(PermissionCode.VENDOR_MANAGE)
    questionnaire = await _get_questionnaire(session, context, vendor_id, questionnaire_id)
    if questionnaire.status != QuestionnaireStatus.SENT.value:
        raise AppError(409, "conflict", "Only a sent questionnaire can be completed.")
    provided = {item.question_code: item.answer for item in payload.answers}
    unknown = sorted(set(provided) - set(QUESTIONS_BY_CODE))
    if unknown:
        raise AppError(
            422,
            "validation_error",
            f"Unknown questionnaire question code: {unknown[0]}.",
        )
    missing = [code for code in QUESTIONS_BY_CODE if code not in provided]
    if missing:
        raise AppError(
            422,
            "validation_error",
            "All questionnaire questions must be answered.",
        )
    score, rating = score_answers(provided)
    completed_at = datetime.now(UTC)
    completed_date = completed_at.date()
    next_review_at = add_one_year(completed_date)
    for question in QUESTIONNAIRE_QUESTIONS:
        option = provided[question.code]
        session.add(
            VendorQuestionnaireAnswer(
                tenant_id=questionnaire.tenant_id,
                questionnaire_id=questionnaire.id,
                question_code=question.code,
                question_text=question.text,
                answer=option.value,
                score=ANSWER_SCORES[option],
            )
        )
    questionnaire.status = QuestionnaireStatus.COMPLETED.value
    questionnaire.completed_at = completed_at
    questionnaire.score = score
    questionnaire.risk_rating = rating
    vendor = await _get_vendor(session, context, vendor_id)
    assessment = VendorAssessment(
        tenant_id=context.organization_id,
        vendor_id=vendor.id,
        assessment_date=completed_date,
        risk_rating=rating,
        status=AssessmentStatus.COMPLETED.value,
        summary=(
            f"Synthetic vendor questionnaire '{questionnaire.title}' completed with score "
            f"{score}/100 (risk rating: {rating})."
        ),
        assessed_by_membership_id=context.membership_id,
        next_review_at=next_review_at,
    )
    session.add(assessment)
    vendor.next_review_at = next_review_at
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, VendorAuditAction.VENDOR_QUESTIONNAIRE_COMPLETED),
        entity_type="vendor_questionnaire",
        entity_id=questionnaire.id,
        metadata={
            "vendor_id": str(vendor.id),
            "score": score,
            "risk_rating": rating,
            "assessment_id": str(assessment.id),
            "next_review_at": next_review_at.isoformat(),
        },
    )
    await session.refresh(questionnaire)
    result = await _questionnaire_detail(session, questionnaire)
    await session.commit()
    await restore_tenant_context(session, context)
    return result
