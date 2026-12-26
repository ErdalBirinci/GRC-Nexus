"""Phase 3 risk management services with tenant and permission checks."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.assets.models import Asset
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control
from app.modules.risks.models import (
    Risk,
    RiskAcceptance,
    RiskCategory,
    RiskControl,
    RiskStatusHistory,
    RiskTreatment,
)
from app.modules.risks.schemas import (
    AssetSummary,
    CategorySummary,
    ControlRef,
    MembershipRef,
    RiskAcceptanceCreate,
    RiskAcceptanceDecision,
    RiskAcceptanceDecisionRequest,
    RiskAcceptanceRead,
    RiskAcceptanceStatus,
    RiskCategoryRead,
    RiskControlLinkRead,
    RiskControlLinkUpsert,
    RiskCreate,
    RiskDetailRead,
    RiskRead,
    RiskStatus,
    RiskStatusHistoryRead,
    RiskTreatmentCreate,
    RiskTreatmentRead,
    RiskTreatmentUpdate,
    RiskUpdate,
    TreatmentOption,
    TreatmentStatus,
)

SCORING_MODEL_VERSION = "likelihood-impact-v1"


class RiskAcceptanceAuditAction(StrEnum):
    """Audit action names for risk acceptance requests and decisions."""

    RISK_ACCEPTANCE_REQUESTED = "risk.acceptance_requested"
    RISK_ACCEPTANCE_DECIDED = "risk.acceptance_decided"


def _audit_action(value: RiskAcceptanceAuditAction) -> AuditAction:
    return cast(AuditAction, value)


_TREATMENT_TRANSITIONS: dict[str, frozenset[str]] = {
    "planned": frozenset({"in_progress", "completed", "cancelled"}),
    "in_progress": frozenset({"completed", "cancelled"}),
}


def _score(likelihood: int, impact: int) -> int:
    return likelihood * impact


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


async def _require_treatment_owner(
    session: AsyncSession, context: TenantContext, membership_id: uuid.UUID
) -> uuid.UUID:
    owner_id = await _require_owner(session, context, membership_id)
    if owner_id is None:
        raise AppError(422, "validation_error", "Treatment owner is required.")
    return owner_id


async def _get_risk(session: AsyncSession, risk_id: uuid.UUID) -> Risk:
    risk = await session.get(Risk, risk_id)
    if risk is None:
        raise AppError(404, "not_found", "The requested risk was not found.")
    return risk


async def _require_asset(
    session: AsyncSession, context: TenantContext, asset_id: uuid.UUID | None
) -> uuid.UUID | None:
    if asset_id is None:
        return None
    asset = await session.scalar(
        select(Asset.id).where(
            Asset.id == asset_id,
            Asset.tenant_id == context.organization_id,
        )
    )
    if asset is None:
        raise AppError(422, "validation_error", "The selected asset is not available.")
    return asset


async def _get_acceptance(
    session: AsyncSession, risk_id: uuid.UUID, acceptance_id: uuid.UUID
) -> RiskAcceptance:
    acceptance = await session.scalar(
        select(RiskAcceptance).where(
            RiskAcceptance.id == acceptance_id,
            RiskAcceptance.risk_id == risk_id,
        )
    )
    if acceptance is None:
        raise AppError(404, "not_found", "The requested risk acceptance was not found.")
    return acceptance


async def _get_category(session: AsyncSession, category_id: uuid.UUID) -> RiskCategory:
    category = await session.get(RiskCategory, category_id)
    if category is None:
        raise AppError(422, "validation_error", "The selected risk category is not available.")
    return category


async def _get_control(session: AsyncSession, control_id: uuid.UUID) -> Control:
    control = await session.get(Control, control_id)
    if control is None:
        raise AppError(422, "validation_error", "The selected control is not available.")
    return control


async def _get_treatment(
    session: AsyncSession, risk_id: uuid.UUID, treatment_id: uuid.UUID
) -> RiskTreatment:
    treatment = await session.get(RiskTreatment, treatment_id)
    if treatment is None or treatment.risk_id != risk_id:
        raise AppError(404, "not_found", "The requested treatment plan was not found.")
    return treatment


def _control_ref(control: Control) -> ControlRef:
    return ControlRef(
        id=control.id,
        control_code=control.control_code,
        title=control.title,
        implementation_status=control.implementation_status,
        control_domain=control.control_domain,
    )


def _treatment_read(treatment: RiskTreatment, owner: MembershipRef) -> RiskTreatmentRead:
    return RiskTreatmentRead(
        id=treatment.id,
        risk_id=treatment.risk_id,
        treatment_description=treatment.treatment_description,
        owner=owner,
        target_date=treatment.target_date,
        status=TreatmentStatus(treatment.status),
        created_at=treatment.created_at,
        updated_at=treatment.updated_at,
    )


async def _risk_reads(session: AsyncSession, risks: list[Risk]) -> list[RiskRead]:
    if not risks:
        return []
    category_ids = {risk.category_id for risk in risks}
    category_rows = (
        await session.scalars(select(RiskCategory).where(RiskCategory.id.in_(category_ids)))
    ).all()
    categories = {category.id: category for category in category_rows}
    owner_refs = await _membership_refs(
        session, {risk.owner_membership_id for risk in risks if risk.owner_membership_id}
    )
    risk_ids = [risk.id for risk in risks]
    control_counts = dict(
        (
            await session.execute(
                select(RiskControl.risk_id, func.count())
                .where(RiskControl.risk_id.in_(risk_ids))
                .group_by(RiskControl.risk_id)
            )
        ).all()
    )
    treatment_counts = dict(
        (
            await session.execute(
                select(RiskTreatment.risk_id, func.count())
                .where(RiskTreatment.risk_id.in_(risk_ids))
                .group_by(RiskTreatment.risk_id)
            )
        ).all()
    )
    asset_ids = {risk.asset_id for risk in risks if risk.asset_id}
    assets: dict[uuid.UUID, AssetSummary] = {}
    if asset_ids:
        asset_rows = (await session.scalars(select(Asset).where(Asset.id.in_(asset_ids)))).all()
        assets = {
            asset.id: AssetSummary(id=asset.id, asset_code=asset.asset_code, name=asset.name)
            for asset in asset_rows
        }
    return [
        RiskRead(
            id=risk.id,
            risk_code=risk.risk_code,
            title=risk.title,
            risk_statement=risk.risk_statement,
            cause=risk.cause,
            event=risk.event,
            consequence=risk.consequence,
            category=CategorySummary(
                id=categories[risk.category_id].id,
                name=categories[risk.category_id].name,
            ),
            owner=owner_refs.get(risk.owner_membership_id) if risk.owner_membership_id else None,
            asset_id=risk.asset_id,
            asset=assets.get(risk.asset_id) if risk.asset_id else None,
            treatment_option=(
                TreatmentOption(risk.treatment_option) if risk.treatment_option else None
            ),
            status=RiskStatus(risk.status),
            inherent_likelihood=risk.inherent_likelihood,
            inherent_impact=risk.inherent_impact,
            inherent_score=risk.inherent_score,
            residual_likelihood=risk.residual_likelihood,
            residual_impact=risk.residual_impact,
            residual_score=risk.residual_score,
            scoring_model_version=risk.scoring_model_version,
            review_date=risk.review_date,
            control_count=control_counts.get(risk.id, 0),
            treatment_count=treatment_counts.get(risk.id, 0),
            created_at=risk.created_at,
            updated_at=risk.updated_at,
        )
        for risk in risks
    ]


async def _control_link_reads(
    session: AsyncSession, risk_id: uuid.UUID
) -> list[RiskControlLinkRead]:
    rows = (
        await session.execute(
            select(RiskControl, Control)
            .join(Control, Control.id == RiskControl.control_id)
            .where(RiskControl.risk_id == risk_id)
            .order_by(Control.control_code)
        )
    ).all()
    return [
        RiskControlLinkRead(
            id=link.id,
            risk_id=link.risk_id,
            control=_control_ref(control),
            relationship_type=link.relationship_type,
            created_at=link.created_at,
            updated_at=link.updated_at,
        )
        for link, control in rows
    ]


async def _treatment_reads(session: AsyncSession, risk_id: uuid.UUID) -> list[RiskTreatmentRead]:
    treatments = (
        await session.scalars(
            select(RiskTreatment)
            .where(RiskTreatment.risk_id == risk_id)
            .order_by(RiskTreatment.target_date, RiskTreatment.created_at)
        )
    ).all()
    owner_refs = await _membership_refs(
        session, {treatment.owner_membership_id for treatment in treatments}
    )
    return [
        _treatment_read(treatment, owner_refs[treatment.owner_membership_id])
        for treatment in treatments
    ]


async def _history_reads(session: AsyncSession, risk_id: uuid.UUID) -> list[RiskStatusHistoryRead]:
    history = (
        await session.scalars(
            select(RiskStatusHistory)
            .where(RiskStatusHistory.risk_id == risk_id)
            .order_by(RiskStatusHistory.changed_at.desc(), RiskStatusHistory.id.desc())
        )
    ).all()
    actor_refs = await _membership_refs(
        session, {item.changed_by_membership_id for item in history}
    )
    return [
        RiskStatusHistoryRead(
            id=item.id,
            risk_id=item.risk_id,
            from_status=RiskStatus(item.from_status) if item.from_status else None,
            to_status=RiskStatus(item.to_status),
            changed_by=actor_refs[item.changed_by_membership_id],
            changed_at=item.changed_at,
            source=item.source,
            note=item.note,
        )
        for item in history
    ]


async def _acceptance_reads(session: AsyncSession, risk_id: uuid.UUID) -> list[RiskAcceptanceRead]:
    acceptances = (
        await session.scalars(
            select(RiskAcceptance)
            .where(RiskAcceptance.risk_id == risk_id)
            .order_by(RiskAcceptance.requested_at.desc(), RiskAcceptance.id.desc())
        )
    ).all()
    membership_ids = {item.requested_by_membership_id for item in acceptances}
    membership_ids.update(
        item.decided_by_membership_id for item in acceptances if item.decided_by_membership_id
    )
    refs = await _membership_refs(session, membership_ids)
    return [_acceptance_read(item, refs) for item in acceptances]


def _acceptance_read(
    acceptance: RiskAcceptance, refs: dict[uuid.UUID, MembershipRef]
) -> RiskAcceptanceRead:
    decided_by = (
        refs.get(acceptance.decided_by_membership_id)
        if acceptance.decided_by_membership_id
        else None
    )
    return RiskAcceptanceRead(
        id=acceptance.id,
        risk_id=acceptance.risk_id,
        requested_by=refs[acceptance.requested_by_membership_id],
        justification=acceptance.justification,
        expires_at=acceptance.expires_at,
        status=RiskAcceptanceStatus(acceptance.status),
        decided_by=decided_by,
        decision_note=acceptance.decision_note,
        requested_at=acceptance.requested_at,
        decided_at=acceptance.decided_at,
    )


async def _risk_detail(session: AsyncSession, risk: Risk) -> RiskDetailRead:
    base = (await _risk_reads(session, [risk]))[0]
    return RiskDetailRead(
        **base.model_dump(),
        controls=await _control_link_reads(session, risk.id),
        treatments=await _treatment_reads(session, risk.id),
        status_history=await _history_reads(session, risk.id),
        acceptances=await _acceptance_reads(session, risk.id),
    )


async def list_risk_categories(
    session: AsyncSession, context: TenantContext
) -> list[RiskCategoryRead]:
    context.require(PermissionCode.RISK_READ)
    categories = (await session.scalars(select(RiskCategory).order_by(RiskCategory.name))).all()
    return [
        RiskCategoryRead(id=category.id, name=category.name, description=category.description)
        for category in categories
    ]


async def list_risks(session: AsyncSession, context: TenantContext) -> list[RiskRead]:
    context.require(PermissionCode.RISK_READ)
    risks = list(
        await session.scalars(select(Risk).order_by(Risk.inherent_score.desc(), Risk.risk_code))
    )
    return await _risk_reads(session, risks)


async def get_risk(
    session: AsyncSession, context: TenantContext, risk_id: uuid.UUID
) -> RiskDetailRead:
    context.require(PermissionCode.RISK_READ)
    return await _risk_detail(session, await _get_risk(session, risk_id))


async def create_risk(
    session: AsyncSession, context: TenantContext, payload: RiskCreate
) -> RiskDetailRead:
    context.require(PermissionCode.RISK_MANAGE)
    category = await _get_category(session, payload.category_id)
    owner_id = await _require_owner(session, context, payload.owner_membership_id)
    asset_id = await _require_asset(session, context, payload.asset_id)
    residual_score = (
        _score(payload.residual_likelihood, payload.residual_impact)
        if payload.residual_likelihood is not None and payload.residual_impact is not None
        else None
    )
    risk = Risk(
        tenant_id=context.organization_id,
        risk_code=payload.risk_code,
        title=payload.title,
        risk_statement=payload.risk_statement,
        cause=payload.cause,
        event=payload.event,
        consequence=payload.consequence,
        category_id=category.id,
        owner_membership_id=owner_id,
        asset_id=asset_id,
        treatment_option=(
            payload.treatment_option.value if payload.treatment_option is not None else None
        ),
        status=payload.status.value,
        inherent_likelihood=payload.inherent_likelihood,
        inherent_impact=payload.inherent_impact,
        inherent_score=_score(payload.inherent_likelihood, payload.inherent_impact),
        residual_likelihood=payload.residual_likelihood,
        residual_impact=payload.residual_impact,
        residual_score=residual_score,
        scoring_model_version=SCORING_MODEL_VERSION,
        review_date=payload.review_date,
    )
    session.add(risk)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A risk with this code already exists.") from None
    session.add(
        RiskStatusHistory(
            tenant_id=context.organization_id,
            risk_id=risk.id,
            from_status=None,
            to_status=payload.status.value,
            changed_by_membership_id=context.membership_id,
            source="manual",
            note="Risk created",
        )
    )
    await session.flush()
    metadata: dict[str, object] = {
        "risk_code": risk.risk_code,
        "initial_status": risk.status,
        "inherent_score": risk.inherent_score,
        "owner_membership_id": str(owner_id) if owner_id else None,
    }
    if asset_id is not None:
        metadata["asset_id"] = str(asset_id)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.RISK_CREATED,
        entity_type="risk",
        entity_id=risk.id,
        metadata=metadata,
    )
    await session.refresh(risk)
    result = await _risk_detail(session, risk)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A risk with this code already exists.") from None
    return result


async def update_risk(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    payload: RiskUpdate,
) -> RiskDetailRead:
    context.require(PermissionCode.RISK_MANAGE)
    risk = await _get_risk(session, risk_id)
    fields = payload.model_fields_set
    changed: list[str] = []

    if "title" in fields and payload.title is not None and payload.title != risk.title:
        risk.title = payload.title
        changed.append("title")
    if (
        "risk_statement" in fields
        and payload.risk_statement is not None
        and payload.risk_statement != risk.risk_statement
    ):
        risk.risk_statement = payload.risk_statement
        changed.append("risk_statement")
    for field_name in ("cause", "event", "consequence"):
        if field_name in fields:
            value = getattr(payload, field_name)
            if getattr(risk, field_name) != value:
                setattr(risk, field_name, value)
                changed.append(field_name)
    if "category_id" in fields and payload.category_id is not None:
        category = await _get_category(session, payload.category_id)
        if risk.category_id != category.id:
            risk.category_id = category.id
            changed.append("category_id")
    if "owner_membership_id" in fields:
        owner_id = await _require_owner(session, context, payload.owner_membership_id)
        if risk.owner_membership_id != owner_id:
            risk.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if "asset_id" in fields:
        asset_id = await _require_asset(session, context, payload.asset_id)
        if risk.asset_id != asset_id:
            risk.asset_id = asset_id
            changed.append("asset_id")
    if "treatment_option" in fields:
        value = payload.treatment_option.value if payload.treatment_option is not None else None
        if risk.treatment_option != value:
            risk.treatment_option = value
            changed.append("treatment_option")
    if "review_date" in fields and payload.review_date != risk.review_date:
        risk.review_date = payload.review_date
        changed.append("review_date")
    if "inherent_likelihood" in fields and "inherent_impact" in fields:
        inherent_likelihood = payload.inherent_likelihood
        inherent_impact = payload.inherent_impact
        if inherent_likelihood is None or inherent_impact is None:
            raise AppError(422, "validation_error", "Inherent likelihood and impact are required.")
        new_inherent_score = _score(inherent_likelihood, inherent_impact)
        if (risk.inherent_likelihood, risk.inherent_impact, risk.inherent_score) != (
            inherent_likelihood,
            inherent_impact,
            new_inherent_score,
        ):
            risk.inherent_likelihood = inherent_likelihood
            risk.inherent_impact = inherent_impact
            risk.inherent_score = new_inherent_score
            changed.extend(("inherent_likelihood", "inherent_impact"))
    if "residual_likelihood" in fields and "residual_impact" in fields:
        new_residual_score = (
            _score(payload.residual_likelihood, payload.residual_impact)
            if payload.residual_likelihood is not None and payload.residual_impact is not None
            else None
        )
        if (
            risk.residual_likelihood,
            risk.residual_impact,
            risk.residual_score,
        ) != (payload.residual_likelihood, payload.residual_impact, new_residual_score):
            risk.residual_likelihood = payload.residual_likelihood
            risk.residual_impact = payload.residual_impact
            risk.residual_score = new_residual_score
            changed.extend(("residual_likelihood", "residual_impact"))

    previous_status = risk.status
    status_changed = False
    if (
        "status" in fields
        and payload.status is not None
        and payload.status.value != previous_status
    ):
        risk.status = payload.status.value
        changed.append("status")
        status_changed = True
        session.add(
            RiskStatusHistory(
                tenant_id=context.organization_id,
                risk_id=risk.id,
                from_status=previous_status,
                to_status=risk.status,
                changed_by_membership_id=context.membership_id,
                source="manual",
                note=payload.status_note,
            )
        )
    if payload.status_note and not status_changed:
        raise AppError(422, "validation_error", "A status note requires a status change.")
    if not changed:
        return await _risk_detail(session, risk)

    await session.flush()
    metadata: dict[str, object] = {"fields": sorted(changed)}
    if status_changed:
        metadata["from_status"] = previous_status
        metadata["to_status"] = risk.status
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.RISK_UPDATED,
        entity_type="risk",
        entity_id=risk.id,
        metadata=metadata,
    )
    await session.refresh(risk)
    result = await _risk_detail(session, risk)
    await session.commit()
    return result


async def upsert_risk_control(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    control_id: uuid.UUID,
    payload: RiskControlLinkUpsert,
) -> RiskControlLinkRead:
    context.require(PermissionCode.RISK_MANAGE)
    risk = await _get_risk(session, risk_id)
    control = await _get_control(session, control_id)
    link = await session.scalar(
        select(RiskControl).where(
            RiskControl.risk_id == risk.id,
            RiskControl.control_id == control.id,
        )
    )
    created = link is None
    if link is None:
        link = RiskControl(
            tenant_id=context.organization_id,
            risk_id=risk.id,
            control_id=control.id,
        )
        session.add(link)
    link.relationship_type = payload.relationship_type.value
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "This control is already linked to the risk.") from None
    await session.refresh(link)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.RISK_CONTROL_LINK_UPDATED,
        entity_type="risk_control",
        entity_id=link.id,
        metadata={
            "risk_id": str(risk.id),
            "control_id": str(control.id),
            "relationship_type": link.relationship_type,
            "created": created,
        },
    )
    result = RiskControlLinkRead(
        id=link.id,
        risk_id=link.risk_id,
        control=_control_ref(control),
        relationship_type=link.relationship_type,
        created_at=link.created_at,
        updated_at=link.updated_at,
    )
    await session.commit()
    return result


async def remove_risk_control(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    control_id: uuid.UUID,
) -> None:
    context.require(PermissionCode.RISK_MANAGE)
    risk = await _get_risk(session, risk_id)
    link = await session.scalar(
        select(RiskControl).where(
            RiskControl.risk_id == risk.id,
            RiskControl.control_id == control_id,
        )
    )
    if link is None:
        raise AppError(404, "not_found", "The requested risk control link was not found.")
    await session.delete(link)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.RISK_CONTROL_UNLINKED,
        entity_type="risk_control",
        entity_id=link.id,
        metadata={"risk_id": str(risk.id), "control_id": str(control_id)},
    )
    await session.commit()


async def create_risk_treatment(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    payload: RiskTreatmentCreate,
) -> RiskTreatmentRead:
    context.require(PermissionCode.RISK_MANAGE)
    risk = await _get_risk(session, risk_id)
    owner_id = await _require_treatment_owner(session, context, payload.owner_membership_id)
    treatment = RiskTreatment(
        tenant_id=context.organization_id,
        risk_id=risk.id,
        treatment_description=payload.treatment_description,
        owner_membership_id=owner_id,
        target_date=payload.target_date,
        status=payload.status.value,
    )
    session.add(treatment)
    await session.flush()
    await session.refresh(treatment)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.RISK_TREATMENT_CREATED,
        entity_type="risk_treatment",
        entity_id=treatment.id,
        metadata={
            "risk_id": str(risk.id),
            "status": treatment.status,
            "owner_membership_id": str(owner_id),
            "target_date": treatment.target_date.isoformat(),
        },
    )
    owner_refs = await _membership_refs(session, {owner_id})
    result = _treatment_read(treatment, owner_refs[owner_id])
    await session.commit()
    return result


async def update_risk_treatment(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    treatment_id: uuid.UUID,
    payload: RiskTreatmentUpdate,
) -> RiskTreatmentRead:
    context.require(PermissionCode.RISK_MANAGE)
    risk = await _get_risk(session, risk_id)
    treatment = await _get_treatment(session, risk.id, treatment_id)
    fields = payload.model_fields_set
    changed: list[str] = []

    if (
        "treatment_description" in fields
        and payload.treatment_description is not None
        and payload.treatment_description != treatment.treatment_description
    ):
        treatment.treatment_description = payload.treatment_description
        changed.append("treatment_description")
    if "owner_membership_id" in fields and payload.owner_membership_id is not None:
        owner_id = await _require_treatment_owner(session, context, payload.owner_membership_id)
        if treatment.owner_membership_id != owner_id:
            treatment.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if (
        "target_date" in fields
        and payload.target_date is not None
        and payload.target_date != treatment.target_date
    ):
        treatment.target_date = payload.target_date
        changed.append("target_date")

    previous_status = treatment.status
    status_changed = False
    if "status" in fields and payload.status is not None:
        new_status = payload.status.value
        if new_status != previous_status:
            if previous_status in {"completed", "cancelled"}:
                raise AppError(
                    409,
                    "conflict",
                    "Completed or cancelled treatment plans cannot change status.",
                )
            if new_status not in _TREATMENT_TRANSITIONS.get(previous_status, frozenset()):
                raise AppError(
                    409,
                    "conflict",
                    "The treatment status transition is not allowed.",
                )
            treatment.status = new_status
            changed.append("status")
            status_changed = True

    if not changed:
        owner_refs = await _membership_refs(session, {treatment.owner_membership_id})
        return _treatment_read(treatment, owner_refs[treatment.owner_membership_id])

    await session.flush()
    metadata: dict[str, object] = {"fields": sorted(changed), "risk_id": str(risk.id)}
    if status_changed:
        metadata["from_status"] = previous_status
        metadata["to_status"] = treatment.status
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.RISK_TREATMENT_UPDATED,
        entity_type="risk_treatment",
        entity_id=treatment.id,
        metadata=metadata,
    )
    await session.refresh(treatment)
    owner_refs = await _membership_refs(session, {treatment.owner_membership_id})
    result = _treatment_read(treatment, owner_refs[treatment.owner_membership_id])
    await session.commit()
    return result


async def list_risk_acceptances(
    session: AsyncSession, context: TenantContext, risk_id: uuid.UUID
) -> list[RiskAcceptanceRead]:
    context.require(PermissionCode.RISK_READ)
    risk = await _get_risk(session, risk_id)
    return await _acceptance_reads(session, risk.id)


async def create_risk_acceptance(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    payload: RiskAcceptanceCreate,
) -> RiskAcceptanceRead:
    context.require(PermissionCode.RISK_MANAGE)
    risk = await _get_risk(session, risk_id)
    if payload.expires_at < datetime.now(UTC).date():
        raise AppError(422, "validation_error", "Expiry date must be today or later.")
    pending = await session.scalar(
        select(RiskAcceptance.id).where(
            RiskAcceptance.risk_id == risk.id,
            RiskAcceptance.status == "pending",
        )
    )
    if pending is not None:
        raise AppError(
            409,
            "conflict",
            "A pending risk acceptance already exists for this risk.",
        )
    acceptance = RiskAcceptance(
        tenant_id=context.organization_id,
        risk_id=risk.id,
        requested_by_membership_id=context.membership_id,
        justification=payload.justification,
        expires_at=payload.expires_at,
        status="pending",
    )
    session.add(acceptance)
    await session.flush()
    await session.refresh(acceptance)
    await record_audit_event(
        session,
        context=context,
        action=_audit_action(RiskAcceptanceAuditAction.RISK_ACCEPTANCE_REQUESTED),
        entity_type="risk_acceptance",
        entity_id=acceptance.id,
        metadata={
            "risk_id": str(risk.id),
            "expires_at": acceptance.expires_at.isoformat(),
            "status": acceptance.status,
        },
    )
    refs = await _membership_refs(session, {acceptance.requested_by_membership_id})
    result = _acceptance_read(acceptance, refs)
    await session.commit()
    return result


async def decide_risk_acceptance(
    session: AsyncSession,
    context: TenantContext,
    risk_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    payload: RiskAcceptanceDecisionRequest,
) -> RiskAcceptanceRead:
    context.require(PermissionCode.RISK_ACCEPT)
    risk = await _get_risk(session, risk_id)
    acceptance = await _get_acceptance(session, risk.id, acceptance_id)
    if acceptance.status != "pending":
        raise AppError(409, "conflict", "Only pending risk acceptances can be decided.")
    if acceptance.requested_by_membership_id == context.membership_id:
        raise AppError(
            403,
            "self_approval_forbidden",
            "Requesters cannot approve or reject their own risk acceptance.",
        )
    now = datetime.now(UTC)
    acceptance.status = payload.decision.value
    acceptance.decided_by_membership_id = context.membership_id
    acceptance.decided_at = now
    acceptance.decision_note = payload.decision_note

    risk_status_changed = False
    previous_status = risk.status
    if payload.decision is RiskAcceptanceDecision.APPROVED and risk.status not in {
        "accepted",
        "closed",
    }:
        risk.status = "accepted"
        risk_status_changed = True
        session.add(
            RiskStatusHistory(
                tenant_id=context.organization_id,
                risk_id=risk.id,
                from_status=previous_status,
                to_status=risk.status,
                changed_by_membership_id=context.membership_id,
                source="manual",
                note="Risk acceptance approved",
            )
        )
    await session.flush()
    await session.refresh(acceptance)
    metadata: dict[str, object] = {
        "risk_id": str(risk.id),
        "decision": acceptance.status,
        "expires_at": acceptance.expires_at.isoformat(),
    }
    if risk_status_changed:
        metadata["previous_risk_status"] = previous_status
        metadata["risk_status"] = risk.status
    await record_audit_event(
        session,
        context=context,
        action=_audit_action(RiskAcceptanceAuditAction.RISK_ACCEPTANCE_DECIDED),
        entity_type="risk_acceptance",
        entity_id=acceptance.id,
        metadata=metadata,
    )
    refs = await _membership_refs(
        session,
        {acceptance.requested_by_membership_id, context.membership_id},
    )
    result = _acceptance_read(acceptance, refs)
    await session.commit()
    return result
