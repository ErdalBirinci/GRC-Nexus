"""AI governance and regulatory intelligence queries and mutations."""

import uuid
from enum import StrEnum
from typing import cast

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.governance.models import AiSystem, RegulatoryUpdate
from app.modules.governance.schemas import (
    AiLifecycleStatus,
    AiRiskClassification,
    AiScreeningOutcome,
    AiSystemCreate,
    AiSystemRead,
    AiSystemUpdate,
    MembershipRef,
    RegulatoryImpactLevel,
    RegulatoryUpdateCreate,
    RegulatoryUpdateRead,
    RegulatoryUpdateStatus,
    RegulatoryUpdateUpdate,
)
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Framework


class GovernanceAuditAction(StrEnum):
    """Audit action names for governance registers."""

    AI_SYSTEM_CREATED = "governance.ai_system_created"
    AI_SYSTEM_UPDATED = "governance.ai_system_updated"
    REGULATORY_UPDATE_CREATED = "governance.regulatory_update_created"
    REGULATORY_UPDATE_UPDATED = "governance.regulatory_update_updated"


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


async def _require_framework(
    session: AsyncSession, framework_id: uuid.UUID | None
) -> uuid.UUID | None:
    if framework_id is None:
        return None
    framework = await session.get(Framework, framework_id)
    if framework is None:
        raise AppError(422, "validation_error", "The selected framework was not found.")
    return framework_id


def _ai_system_read(system: AiSystem, refs: dict[uuid.UUID, MembershipRef]) -> AiSystemRead:
    return AiSystemRead(
        id=system.id,
        system_code=system.system_code,
        name=system.name,
        description=system.description,
        purpose=system.purpose,
        provider=system.provider,
        lifecycle_status=AiLifecycleStatus(system.lifecycle_status),
        risk_classification=AiRiskClassification(system.risk_classification),
        screening_outcome=AiScreeningOutcome(system.screening_outcome),
        human_oversight=system.human_oversight,
        data_categories=system.data_categories,
        model_reference=system.model_reference,
        owner=(
            refs[system.owner_membership_id] if system.owner_membership_id is not None else None
        ),
        next_review_at=system.next_review_at,
        created_by=refs[system.created_by_membership_id],
        created_at=system.created_at,
        updated_at=system.updated_at,
    )


async def _ai_system_reads(session: AsyncSession, systems: list[AiSystem]) -> list[AiSystemRead]:
    membership_ids: set[uuid.UUID] = set()
    for system in systems:
        membership_ids.add(system.created_by_membership_id)
        if system.owner_membership_id is not None:
            membership_ids.add(system.owner_membership_id)
    refs = await _membership_refs(session, membership_ids)
    return [_ai_system_read(system, refs) for system in systems]


async def _get_ai_system(
    session: AsyncSession, context: TenantContext, system_id: uuid.UUID
) -> AiSystem:
    system = await session.scalar(
        select(AiSystem).where(
            AiSystem.id == system_id, AiSystem.tenant_id == context.organization_id
        )
    )
    if system is None:
        raise AppError(404, "not_found", "The requested AI system was not found.")
    return system


async def list_ai_systems(
    session: AsyncSession,
    context: TenantContext,
    *,
    search: str | None = None,
    lifecycle_status: AiLifecycleStatus | None = None,
    risk_classification: AiRiskClassification | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AiSystemRead], int]:
    context.require(PermissionCode.GOVERNANCE_READ)
    filters = []
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                AiSystem.system_code.ilike(pattern, escape="\\"),
                AiSystem.name.ilike(pattern, escape="\\"),
                AiSystem.provider.ilike(pattern, escape="\\"),
                AiSystem.purpose.ilike(pattern, escape="\\"),
            )
        )
    if lifecycle_status is not None:
        filters.append(AiSystem.lifecycle_status == lifecycle_status.value)
    if risk_classification is not None:
        filters.append(AiSystem.risk_classification == risk_classification.value)
    total = int(
        await session.scalar(select(func.count()).select_from(AiSystem).where(*filters)) or 0
    )
    systems = list(
        await session.scalars(
            select(AiSystem)
            .where(*filters)
            .order_by(AiSystem.system_code, AiSystem.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return await _ai_system_reads(session, systems), total


async def get_ai_system(
    session: AsyncSession, context: TenantContext, system_id: uuid.UUID
) -> AiSystemRead:
    context.require(PermissionCode.GOVERNANCE_READ)
    system = await _get_ai_system(session, context, system_id)
    return (await _ai_system_reads(session, [system]))[0]


async def create_ai_system(
    session: AsyncSession, context: TenantContext, payload: AiSystemCreate
) -> AiSystemRead:
    context.require(PermissionCode.GOVERNANCE_MANAGE)
    owner_id = await _require_owner(session, context, payload.owner_membership_id)
    system = AiSystem(
        tenant_id=context.organization_id,
        system_code=payload.system_code,
        name=payload.name,
        description=payload.description,
        purpose=payload.purpose,
        provider=payload.provider,
        lifecycle_status=payload.lifecycle_status.value,
        risk_classification=payload.risk_classification.value,
        screening_outcome=payload.screening_outcome.value,
        human_oversight=payload.human_oversight,
        data_categories=payload.data_categories,
        model_reference=payload.model_reference,
        owner_membership_id=owner_id,
        next_review_at=payload.next_review_at,
        created_by_membership_id=context.membership_id,
    )
    session.add(system)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An AI system with this code already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, GovernanceAuditAction.AI_SYSTEM_CREATED),
        entity_type="ai_system",
        entity_id=system.id,
        metadata={
            "system_code": system.system_code,
            "risk_classification": system.risk_classification,
            "lifecycle_status": system.lifecycle_status,
        },
    )
    await session.refresh(system)
    result = (await _ai_system_reads(session, [system]))[0]
    await session.commit()
    return result


async def update_ai_system(
    session: AsyncSession,
    context: TenantContext,
    system_id: uuid.UUID,
    payload: AiSystemUpdate,
) -> AiSystemRead:
    context.require(PermissionCode.GOVERNANCE_MANAGE)
    system = await _get_ai_system(session, context, system_id)
    fields = payload.model_fields_set
    changed: list[str] = []
    for field_name in (
        "name",
        "description",
        "purpose",
        "provider",
        "human_oversight",
        "data_categories",
        "model_reference",
        "next_review_at",
    ):
        if field_name not in fields:
            continue
        value = getattr(payload, field_name)
        if getattr(system, field_name) != value:
            setattr(system, field_name, value)
            changed.append(field_name)
    for field_name in (
        "lifecycle_status",
        "risk_classification",
        "screening_outcome",
    ):
        if field_name not in fields:
            continue
        value = getattr(payload, field_name)
        if value is not None and getattr(system, field_name) != value.value:
            setattr(system, field_name, value.value)
            changed.append(field_name)
    if "owner_membership_id" in fields:
        owner_id = await _require_owner(session, context, payload.owner_membership_id)
        if system.owner_membership_id != owner_id:
            system.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if not changed:
        return (await _ai_system_reads(session, [system]))[0]
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, GovernanceAuditAction.AI_SYSTEM_UPDATED),
        entity_type="ai_system",
        entity_id=system.id,
        metadata={"system_code": system.system_code, "fields": sorted(changed)},
    )
    await session.refresh(system)
    result = (await _ai_system_reads(session, [system]))[0]
    await session.commit()
    return result


def _regulatory_update_read(
    update: RegulatoryUpdate,
    framework: Framework | None,
    refs: dict[uuid.UUID, MembershipRef],
) -> RegulatoryUpdateRead:
    return RegulatoryUpdateRead(
        id=update.id,
        reference_code=update.reference_code,
        title=update.title,
        regulator=update.regulator,
        jurisdiction=update.jurisdiction,
        summary=update.summary,
        source_url=update.source_url,
        published_at=update.published_at,
        effective_at=update.effective_at,
        impact_level=RegulatoryImpactLevel(update.impact_level),
        status=RegulatoryUpdateStatus(update.status),
        impact_assessment=update.impact_assessment,
        affected_framework_id=update.affected_framework_id,
        affected_framework_code=framework.code if framework else None,
        affected_framework_name=framework.name if framework else None,
        owner=(
            refs[update.owner_membership_id] if update.owner_membership_id is not None else None
        ),
        created_by=refs[update.created_by_membership_id],
        created_at=update.created_at,
        updated_at=update.updated_at,
    )


async def _regulatory_update_reads(
    session: AsyncSession, updates: list[RegulatoryUpdate]
) -> list[RegulatoryUpdateRead]:
    membership_ids: set[uuid.UUID] = set()
    framework_ids: set[uuid.UUID] = set()
    for update in updates:
        membership_ids.add(update.created_by_membership_id)
        if update.owner_membership_id is not None:
            membership_ids.add(update.owner_membership_id)
        if update.affected_framework_id is not None:
            framework_ids.add(update.affected_framework_id)
    refs = await _membership_refs(session, membership_ids)
    frameworks: dict[uuid.UUID, Framework] = {}
    if framework_ids:
        rows = (
            await session.scalars(select(Framework).where(Framework.id.in_(framework_ids)))
        ).all()
        frameworks = {framework.id: framework for framework in rows}
    return [
        _regulatory_update_read(
            update,
            frameworks.get(update.affected_framework_id)
            if update.affected_framework_id is not None
            else None,
            refs,
        )
        for update in updates
    ]


async def _get_regulatory_update(
    session: AsyncSession, context: TenantContext, update_id: uuid.UUID
) -> RegulatoryUpdate:
    update = await session.scalar(
        select(RegulatoryUpdate).where(
            RegulatoryUpdate.id == update_id,
            RegulatoryUpdate.tenant_id == context.organization_id,
        )
    )
    if update is None:
        raise AppError(404, "not_found", "The requested regulatory update was not found.")
    return update


async def list_regulatory_updates(
    session: AsyncSession,
    context: TenantContext,
    *,
    search: str | None = None,
    status: RegulatoryUpdateStatus | None = None,
    impact_level: RegulatoryImpactLevel | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RegulatoryUpdateRead], int]:
    context.require(PermissionCode.GOVERNANCE_READ)
    filters = []
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                RegulatoryUpdate.reference_code.ilike(pattern, escape="\\"),
                RegulatoryUpdate.title.ilike(pattern, escape="\\"),
                RegulatoryUpdate.regulator.ilike(pattern, escape="\\"),
                RegulatoryUpdate.jurisdiction.ilike(pattern, escape="\\"),
                RegulatoryUpdate.summary.ilike(pattern, escape="\\"),
            )
        )
    if status is not None:
        filters.append(RegulatoryUpdate.status == status.value)
    if impact_level is not None:
        filters.append(RegulatoryUpdate.impact_level == impact_level.value)
    total = int(
        await session.scalar(select(func.count()).select_from(RegulatoryUpdate).where(*filters))
        or 0
    )
    updates = list(
        await session.scalars(
            select(RegulatoryUpdate)
            .where(*filters)
            .order_by(RegulatoryUpdate.reference_code, RegulatoryUpdate.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return await _regulatory_update_reads(session, updates), total


async def get_regulatory_update(
    session: AsyncSession, context: TenantContext, update_id: uuid.UUID
) -> RegulatoryUpdateRead:
    context.require(PermissionCode.GOVERNANCE_READ)
    update = await _get_regulatory_update(session, context, update_id)
    return (await _regulatory_update_reads(session, [update]))[0]


async def create_regulatory_update(
    session: AsyncSession, context: TenantContext, payload: RegulatoryUpdateCreate
) -> RegulatoryUpdateRead:
    context.require(PermissionCode.GOVERNANCE_MANAGE)
    owner_id = await _require_owner(session, context, payload.owner_membership_id)
    framework_id = await _require_framework(session, payload.affected_framework_id)
    update = RegulatoryUpdate(
        tenant_id=context.organization_id,
        reference_code=payload.reference_code,
        title=payload.title,
        regulator=payload.regulator,
        jurisdiction=payload.jurisdiction,
        summary=payload.summary,
        source_url=payload.source_url,
        published_at=payload.published_at,
        effective_at=payload.effective_at,
        impact_level=payload.impact_level.value,
        status=payload.status.value,
        impact_assessment=payload.impact_assessment,
        affected_framework_id=framework_id,
        owner_membership_id=owner_id,
        created_by_membership_id=context.membership_id,
    )
    session.add(update)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A regulatory update with this reference code already exists."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, GovernanceAuditAction.REGULATORY_UPDATE_CREATED),
        entity_type="regulatory_update",
        entity_id=update.id,
        metadata={
            "reference_code": update.reference_code,
            "impact_level": update.impact_level,
            "status": update.status,
        },
    )
    await session.refresh(update)
    result = (await _regulatory_update_reads(session, [update]))[0]
    await session.commit()
    return result


async def update_regulatory_update(
    session: AsyncSession,
    context: TenantContext,
    update_id: uuid.UUID,
    payload: RegulatoryUpdateUpdate,
) -> RegulatoryUpdateRead:
    context.require(PermissionCode.GOVERNANCE_MANAGE)
    update = await _get_regulatory_update(session, context, update_id)
    fields = payload.model_fields_set
    changed: list[str] = []
    for field_name in (
        "title",
        "regulator",
        "jurisdiction",
        "summary",
        "source_url",
        "published_at",
        "effective_at",
        "impact_assessment",
    ):
        if field_name not in fields:
            continue
        value = getattr(payload, field_name)
        if getattr(update, field_name) != value:
            setattr(update, field_name, value)
            changed.append(field_name)
    for field_name in ("impact_level", "status"):
        if field_name not in fields:
            continue
        value = getattr(payload, field_name)
        if value is not None and getattr(update, field_name) != value.value:
            setattr(update, field_name, value.value)
            changed.append(field_name)
    if "owner_membership_id" in fields:
        owner_id = await _require_owner(session, context, payload.owner_membership_id)
        if update.owner_membership_id != owner_id:
            update.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if "affected_framework_id" in fields:
        framework_id = await _require_framework(session, payload.affected_framework_id)
        if update.affected_framework_id != framework_id:
            update.affected_framework_id = framework_id
            changed.append("affected_framework_id")
    if (
        update.published_at is not None
        and update.effective_at is not None
        and update.effective_at < update.published_at
    ):
        raise AppError(
            422, "validation_error", "Effective date must not be before the publication date."
        )
    if not changed:
        return (await _regulatory_update_reads(session, [update]))[0]
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, GovernanceAuditAction.REGULATORY_UPDATE_UPDATED),
        entity_type="regulatory_update",
        entity_id=update.id,
        metadata={"reference_code": update.reference_code, "fields": sorted(changed)},
    )
    await session.refresh(update)
    result = (await _regulatory_update_reads(session, [update]))[0]
    await session.commit()
    return result
