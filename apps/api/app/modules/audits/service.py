"""Phase 5 audit, finding and corrective action services with tenant checks."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.review_state import compute_review_state
from app.core.tenant_context import TenantContext
from app.modules.audits.models import (
    Action,
    ActionComment,
    ActionEvidenceLink,
    Audit,
    AuditControl,
    AuditTest,
    Finding,
)
from app.modules.audits.schemas import (
    ActionClosureApprovalCreate,
    ActionClosureDecision,
    ActionCommentCreate,
    ActionCommentRead,
    ActionCreate,
    ActionEvidenceLinkCreate,
    ActionEvidenceLinkRead,
    ActionRead,
    ActionStatus,
    ActionUpdate,
    AuditApprovalCreate,
    AuditApprovalStatus,
    AuditControlRead,
    AuditControlTestStatus,
    AuditControlUpsert,
    AuditCreate,
    AuditDetailRead,
    AuditRead,
    AuditRef,
    AuditStatus,
    AuditTestCreate,
    AuditTestRead,
    AuditTestResult,
    AuditTestUpdate,
    AuditType,
    AuditUpdate,
    ControlRef,
    EvidenceRef,
    FindingCreate,
    FindingRead,
    FindingRef,
    FindingSeverity,
    FindingStatus,
    FindingUpdate,
    MembershipRef,
)
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control

_AUDIT_TRANSITIONS: dict[str, frozenset[str]] = {
    "planned": frozenset({"in_progress", "cancelled"}),
    "in_progress": frozenset({"completed", "cancelled"}),
}

_FINDING_TRANSITIONS: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress", "ready_for_closure"}),
    "in_progress": frozenset({"ready_for_closure"}),
    "ready_for_closure": frozenset({"in_progress", "closed"}),
}

_ACTION_TRANSITIONS: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress", "blocked", "cancelled", "pending_approval"}),
    "in_progress": frozenset({"blocked", "cancelled", "pending_approval"}),
    "blocked": frozenset({"in_progress", "cancelled"}),
}

_ACTION_TERMINAL = frozenset({"completed", "cancelled"})

_TEST_TO_CONTROL_STATUS: dict[str, str] = {
    AuditTestResult.NOT_TESTED.value: "not_tested",
    AuditTestResult.PASSED.value: "passed",
    AuditTestResult.FAIL.value: "failed",
    AuditTestResult.PARTIAL.value: "in_progress",
}


def _has_permission(context: TenantContext, permission: PermissionCode) -> bool:
    return permission.value in context.permissions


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


async def _membership_ref(session: AsyncSession, membership_id: uuid.UUID) -> MembershipRef:
    refs = await _membership_refs(session, {membership_id})
    ref = refs.get(membership_id)
    if ref is None:
        raise AppError(422, "validation_error", "The selected member is not available.")
    return ref


async def _require_active_member(
    session: AsyncSession, context: TenantContext, membership_id: uuid.UUID
) -> uuid.UUID:
    return await require_active_membership(
        session, membership_id, tenant_id=context.organization_id
    )


def _reset_approval(audit: Audit) -> None:
    audit.approval_status = "pending"
    audit.approval_note = None
    audit.approved_by_membership_id = None
    audit.approved_at = None


async def _get_audit(
    session: AsyncSession, audit_id: uuid.UUID, *, for_update: bool = False
) -> Audit:
    if for_update:
        audit = await session.scalar(select(Audit).where(Audit.id == audit_id).with_for_update())
    else:
        audit = await session.get(Audit, audit_id)
    if audit is None:
        raise AppError(404, "not_found", "The requested audit was not found.")
    return audit


async def _get_finding(
    session: AsyncSession, finding_id: uuid.UUID, *, for_update: bool = False
) -> Finding:
    if for_update:
        finding = await session.scalar(
            select(Finding).where(Finding.id == finding_id).with_for_update()
        )
    else:
        finding = await session.get(Finding, finding_id)
    if finding is None:
        raise AppError(404, "not_found", "The requested finding was not found.")
    return finding


async def _get_action(
    session: AsyncSession, action_id: uuid.UUID, *, for_update: bool = False
) -> Action:
    if for_update:
        action = await session.scalar(
            select(Action).where(Action.id == action_id).with_for_update()
        )
    else:
        action = await session.get(Action, action_id)
    if action is None:
        raise AppError(404, "not_found", "The requested action was not found.")
    return action


async def _get_control(session: AsyncSession, control_id: uuid.UUID) -> Control:
    control = await session.get(Control, control_id)
    if control is None:
        raise AppError(422, "validation_error", "The selected control is not available.")
    return control


def _control_ref(control: Control) -> ControlRef:
    return ControlRef(
        id=control.id,
        control_code=control.control_code,
        title=control.title,
        implementation_status=control.implementation_status,
        control_domain=control.control_domain,
    )


async def _evidence_refs(
    session: AsyncSession, evidence_ids: set[uuid.UUID]
) -> dict[uuid.UUID, EvidenceRef]:
    if not evidence_ids:
        return {}
    rows = (
        await session.execute(
            select(EvidenceItem.id, EvidenceItem.title, EvidenceItem.status).where(
                EvidenceItem.id.in_(evidence_ids)
            )
        )
    ).all()
    return {row[0]: EvidenceRef(id=row[0], title=row[1], status=row[2]) for row in rows}


async def _visible_evidence(
    session: AsyncSession, context: TenantContext, evidence_id: uuid.UUID
) -> EvidenceItem:
    """Return evidence the caller may reference in audit and action workflows."""

    evidence = await session.get(EvidenceItem, evidence_id)
    if evidence is None or (
        not _has_permission(context, PermissionCode.EVIDENCE_READ)
        and evidence.owner_membership_id != context.membership_id
    ):
        raise AppError(422, "validation_error", "The selected evidence is not available.")
    return evidence


async def _require_test_evidence(
    session: AsyncSession,
    context: TenantContext,
    evidence_id: uuid.UUID | None,
    control_id: uuid.UUID,
) -> uuid.UUID | None:
    if evidence_id is None:
        return None
    evidence = await _visible_evidence(session, context, evidence_id)
    if evidence.control_id is not None and evidence.control_id != control_id:
        raise AppError(
            422,
            "validation_error",
            "The selected evidence is linked to a different control.",
        )
    return evidence.id


async def _audit_reads(session: AsyncSession, audits: list[Audit]) -> list[AuditRead]:
    if not audits:
        return []
    audit_ids = [audit.id for audit in audits]
    lead_refs = await _membership_refs(
        session, {audit.lead_auditor_membership_id for audit in audits}
    )
    approver_refs = await _membership_refs(
        session,
        {
            audit.approved_by_membership_id
            for audit in audits
            if audit.approved_by_membership_id is not None
        },
    )
    control_counts = dict(
        (
            await session.execute(
                select(AuditControl.audit_id, func.count())
                .where(AuditControl.audit_id.in_(audit_ids))
                .group_by(AuditControl.audit_id)
            )
        ).all()
    )
    test_counts = dict(
        (
            await session.execute(
                select(AuditTest.audit_id, func.count())
                .where(AuditTest.audit_id.in_(audit_ids))
                .group_by(AuditTest.audit_id)
            )
        ).all()
    )
    finding_counts = dict(
        (
            await session.execute(
                select(Finding.audit_id, func.count())
                .where(Finding.audit_id.in_(audit_ids))
                .group_by(Finding.audit_id)
            )
        ).all()
    )
    open_finding_counts = dict(
        (
            await session.execute(
                select(Finding.audit_id, func.count())
                .where(Finding.audit_id.in_(audit_ids), Finding.status != "closed")
                .group_by(Finding.audit_id)
            )
        ).all()
    )
    return [
        AuditRead(
            id=audit.id,
            audit_code=audit.audit_code,
            title=audit.title,
            audit_type=AuditType(audit.audit_type),
            scope=audit.scope,
            criteria=audit.criteria,
            lead_auditor=lead_refs[audit.lead_auditor_membership_id],
            planned_start=audit.planned_start,
            planned_end=audit.planned_end,
            status=AuditStatus(audit.status),
            approval_status=AuditApprovalStatus(audit.approval_status),
            approval_note=audit.approval_note,
            approved_by=(
                approver_refs[audit.approved_by_membership_id]
                if audit.approved_by_membership_id is not None
                else None
            ),
            approved_at=audit.approved_at,
            control_count=control_counts.get(audit.id, 0),
            test_count=test_counts.get(audit.id, 0),
            finding_count=finding_counts.get(audit.id, 0),
            open_finding_count=open_finding_counts.get(audit.id, 0),
            created_at=audit.created_at,
            updated_at=audit.updated_at,
        )
        for audit in audits
    ]


async def _audit_control_reads(
    session: AsyncSession, audit_id: uuid.UUID
) -> list[AuditControlRead]:
    rows = (
        await session.execute(
            select(AuditControl, Control)
            .join(Control, Control.id == AuditControl.control_id)
            .where(AuditControl.audit_id == audit_id)
            .order_by(Control.control_code)
        )
    ).all()
    return [
        AuditControlRead(
            id=link.id,
            audit_id=link.audit_id,
            control=_control_ref(control),
            test_status=AuditControlTestStatus(link.test_status),
            notes=link.notes,
            created_at=link.created_at,
            updated_at=link.updated_at,
        )
        for link, control in rows
    ]


async def _audit_test_reads(session: AsyncSession, audit_id: uuid.UUID) -> list[AuditTestRead]:
    rows = (
        await session.execute(
            select(AuditTest, Control)
            .join(Control, Control.id == AuditTest.control_id)
            .where(AuditTest.audit_id == audit_id)
            .order_by(AuditTest.created_at, AuditTest.id)
        )
    ).all()
    tester_refs = await _membership_refs(
        session, {test.tested_by_membership_id for test, _ in rows if test.tested_by_membership_id}
    )
    evidence_refs = await _evidence_refs(
        session, {test.evidence_id for test, _ in rows if test.evidence_id}
    )
    return [
        AuditTestRead(
            id=test.id,
            audit_id=test.audit_id,
            control=_control_ref(control),
            test_objective=test.test_objective,
            test_procedure=test.test_procedure,
            result=AuditTestResult(test.result),
            tested_by=(
                tester_refs.get(test.tested_by_membership_id)
                if test.tested_by_membership_id
                else None
            ),
            tested_at=test.tested_at,
            notes=test.notes,
            evidence=evidence_refs.get(test.evidence_id) if test.evidence_id else None,
            created_at=test.created_at,
            updated_at=test.updated_at,
        )
        for test, control in rows
    ]


async def _finding_reads(session: AsyncSession, findings: list[Finding]) -> list[FindingRead]:
    if not findings:
        return []
    audit_ids = {finding.audit_id for finding in findings}
    audits = {
        audit.id: audit
        for audit in (await session.scalars(select(Audit).where(Audit.id.in_(audit_ids)))).all()
    }
    control_ids = {finding.control_id for finding in findings if finding.control_id}
    controls = (
        {
            control.id: control
            for control in (
                await session.scalars(select(Control).where(Control.id.in_(control_ids)))
            ).all()
        }
        if control_ids
        else {}
    )
    owner_refs = await _membership_refs(
        session,
        {finding.owner_membership_id for finding in findings}
        | {
            finding.closed_by_membership_id
            for finding in findings
            if finding.closed_by_membership_id
        },
    )
    finding_ids = [finding.id for finding in findings]
    action_counts = dict(
        (
            await session.execute(
                select(Action.finding_id, func.count())
                .where(Action.finding_id.in_(finding_ids))
                .group_by(Action.finding_id)
            )
        ).all()
    )
    open_action_counts = dict(
        (
            await session.execute(
                select(Action.finding_id, func.count())
                .where(
                    Action.finding_id.in_(finding_ids),
                    Action.status.notin_(("completed", "cancelled")),
                )
                .group_by(Action.finding_id)
            )
        ).all()
    )
    return [
        FindingRead(
            id=finding.id,
            finding_code=finding.finding_code,
            audit=AuditRef(
                id=audits[finding.audit_id].id,
                audit_code=audits[finding.audit_id].audit_code,
                title=audits[finding.audit_id].title,
            ),
            control=(
                _control_ref(controls[finding.control_id])
                if finding.control_id is not None
                else None
            ),
            title=finding.title,
            description=finding.description,
            severity=FindingSeverity(finding.severity),
            root_cause=finding.root_cause,
            owner=owner_refs[finding.owner_membership_id],
            due_date=finding.due_date,
            status=FindingStatus(finding.status),
            closure_notes=finding.closure_notes,
            closed_by=(
                owner_refs.get(finding.closed_by_membership_id)
                if finding.closed_by_membership_id
                else None
            ),
            closed_at=finding.closed_at,
            action_count=action_counts.get(finding.id, 0),
            open_action_count=open_action_counts.get(finding.id, 0),
            created_at=finding.created_at,
            updated_at=finding.updated_at,
        )
        for finding in findings
    ]


async def _audit_detail(session: AsyncSession, audit: Audit) -> AuditDetailRead:
    base = (await _audit_reads(session, [audit]))[0]
    findings = list(
        await session.scalars(
            select(Finding)
            .where(Finding.audit_id == audit.id)
            .order_by(Finding.due_date, Finding.finding_code)
        )
    )
    return AuditDetailRead(
        **base.model_dump(),
        controls=await _audit_control_reads(session, audit.id),
        tests=await _audit_test_reads(session, audit.id),
        findings=await _finding_reads(session, findings),
    )


async def _action_reads(session: AsyncSession, actions: list[Action]) -> list[ActionRead]:
    if not actions:
        return []
    action_ids = [action.id for action in actions]
    finding_ids = {action.finding_id for action in actions if action.finding_id}
    findings = (
        {
            finding.id: finding
            for finding in (
                await session.scalars(select(Finding).where(Finding.id.in_(finding_ids)))
            ).all()
        }
        if finding_ids
        else {}
    )
    comments = list(
        await session.scalars(
            select(ActionComment)
            .where(ActionComment.action_id.in_(action_ids))
            .order_by(ActionComment.created_at, ActionComment.id)
        )
    )
    link_rows = (
        await session.execute(
            select(ActionEvidenceLink, EvidenceItem)
            .join(EvidenceItem, EvidenceItem.id == ActionEvidenceLink.evidence_id)
            .where(ActionEvidenceLink.action_id.in_(action_ids))
            .order_by(ActionEvidenceLink.created_at, ActionEvidenceLink.id)
        )
    ).all()
    membership_ids = {action.owner_membership_id for action in actions}
    membership_ids.update(
        action.closure_requested_by_membership_id
        for action in actions
        if action.closure_requested_by_membership_id
    )
    membership_ids.update(
        action.closure_decided_by_membership_id
        for action in actions
        if action.closure_decided_by_membership_id
    )
    membership_ids.update(comment.author_membership_id for comment in comments)
    membership_ids.update(link.linked_by_membership_id for link, _ in link_rows)
    member_refs = await _membership_refs(session, membership_ids)

    comments_by_action: dict[uuid.UUID, list[ActionCommentRead]] = {}
    for comment in comments:
        comments_by_action.setdefault(comment.action_id, []).append(
            ActionCommentRead(
                id=comment.id,
                action_id=comment.action_id,
                author=member_refs[comment.author_membership_id],
                comment=comment.comment,
                created_at=comment.created_at,
            )
        )
    links_by_action: dict[uuid.UUID, list[ActionEvidenceLinkRead]] = {}
    for link, evidence in link_rows:
        links_by_action.setdefault(link.action_id, []).append(
            ActionEvidenceLinkRead(
                id=link.id,
                action_id=link.action_id,
                evidence=EvidenceRef(id=evidence.id, title=evidence.title, status=evidence.status),
                linked_by=member_refs[link.linked_by_membership_id],
                created_at=link.created_at,
            )
        )
    return [
        ActionRead(
            id=action.id,
            action_code=action.action_code,
            title=action.title,
            description=action.description,
            source_type=action.source_type,
            finding=(
                FindingRef(
                    id=findings[action.finding_id].id,
                    finding_code=findings[action.finding_id].finding_code,
                    title=findings[action.finding_id].title,
                )
                if action.finding_id and action.finding_id in findings
                else None
            ),
            owner=member_refs[action.owner_membership_id],
            priority=action.priority,
            status=ActionStatus(action.status),
            progress_percent=action.progress_percent,
            due_date=action.due_date,
            due_state=compute_review_state(
                action.due_date,
                action.status,
                inactive_statuses=_ACTION_TERMINAL,
            ),
            completed_at=action.completed_at,
            closure_requested_by=(
                member_refs[action.closure_requested_by_membership_id]
                if action.closure_requested_by_membership_id
                else None
            ),
            closure_requested_at=action.closure_requested_at,
            closure_decided_by=(
                member_refs[action.closure_decided_by_membership_id]
                if action.closure_decided_by_membership_id
                else None
            ),
            closure_decided_at=action.closure_decided_at,
            closure_note=action.closure_note,
            comments=comments_by_action.get(action.id, []),
            evidence_links=links_by_action.get(action.id, []),
            created_at=action.created_at,
            updated_at=action.updated_at,
        )
        for action in actions
    ]


async def _action_detail(session: AsyncSession, action: Action) -> ActionRead:
    return (await _action_reads(session, [action]))[0]


async def list_audits(session: AsyncSession, context: TenantContext) -> list[AuditRead]:
    context.require(PermissionCode.AUDIT_PROGRAM_READ)
    audits = list(
        await session.scalars(select(Audit).order_by(Audit.planned_start.desc(), Audit.audit_code))
    )
    return await _audit_reads(session, audits)


async def get_audit(
    session: AsyncSession, context: TenantContext, audit_id: uuid.UUID
) -> AuditDetailRead:
    context.require(PermissionCode.AUDIT_PROGRAM_READ)
    return await _audit_detail(session, await _get_audit(session, audit_id))


async def create_audit(
    session: AsyncSession, context: TenantContext, payload: AuditCreate
) -> AuditDetailRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    lead_id = await _require_active_member(session, context, payload.lead_auditor_membership_id)
    audit = Audit(
        tenant_id=context.organization_id,
        audit_code=payload.audit_code,
        title=payload.title,
        audit_type=payload.audit_type.value,
        scope=payload.scope,
        criteria=payload.criteria,
        lead_auditor_membership_id=lead_id,
        planned_start=payload.planned_start,
        planned_end=payload.planned_end,
        status="planned",
        approval_status="pending",
    )
    session.add(audit)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An audit with this code already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_CREATED,
        entity_type="audit",
        entity_id=audit.id,
        metadata={
            "audit_code": audit.audit_code,
            "audit_type": audit.audit_type,
            "status": audit.status,
            "approval_status": audit.approval_status,
            "lead_auditor_membership_id": str(lead_id),
        },
    )
    await session.refresh(audit)
    result = await _audit_detail(session, audit)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An audit with this code already exists.") from None
    return result


async def update_audit(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    payload: AuditUpdate,
) -> AuditDetailRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id, for_update=True)
    fields = payload.model_fields_set
    changed: list[str] = []

    if "title" in fields and payload.title is not None and payload.title != audit.title:
        audit.title = payload.title
        changed.append("title")
    if (
        "audit_type" in fields
        and payload.audit_type is not None
        and payload.audit_type.value != audit.audit_type
    ):
        audit.audit_type = payload.audit_type.value
        changed.append("audit_type")
    for field_name in ("scope", "criteria"):
        if field_name in fields:
            value = getattr(payload, field_name)
            if value is not None and getattr(audit, field_name) != value:
                setattr(audit, field_name, value)
                changed.append(field_name)
    if "lead_auditor_membership_id" in fields and payload.lead_auditor_membership_id is not None:
        lead_id = await _require_active_member(session, context, payload.lead_auditor_membership_id)
        if audit.lead_auditor_membership_id != lead_id:
            audit.lead_auditor_membership_id = lead_id
            changed.append("lead_auditor_membership_id")
    if (
        "planned_start" in fields
        and payload.planned_start is not None
        and audit.planned_start != payload.planned_start
    ):
        audit.planned_start = payload.planned_start
        changed.append("planned_start")
    if (
        "planned_end" in fields
        and payload.planned_end is not None
        and audit.planned_end != payload.planned_end
    ):
        audit.planned_end = payload.planned_end
        changed.append("planned_end")
    if ("planned_start" in fields or "planned_end" in fields) and (
        audit.planned_end < audit.planned_start
    ):
        raise AppError(
            422, "validation_error", "Planned end date must not be before the planned start date."
        )

    previous_status = audit.status
    status_changed = False
    plan_fields = (
        "title",
        "audit_type",
        "scope",
        "criteria",
        "lead_auditor_membership_id",
        "planned_start",
        "planned_end",
    )
    if "resubmit_plan" in fields and payload.resubmit_plan:
        if audit.status != "planned":
            raise AppError(409, "conflict", "Only a planned audit can be resubmitted for approval.")
        if audit.approval_status != "rejected":
            raise AppError(409, "conflict", "Only a rejected audit plan can be resubmitted.")
        _reset_approval(audit)
        changed.append("approval_reset")
    elif (
        audit.status == "planned"
        and audit.approval_status != "pending"
        and any(field in changed for field in plan_fields)
    ):
        # Any change to a decided plan needs a new approval decision.
        _reset_approval(audit)
        changed.append("approval_reset")
    if "status" in fields and payload.status is not None:
        new_status = payload.status.value
        if new_status != previous_status:
            if new_status not in _AUDIT_TRANSITIONS.get(previous_status, frozenset()):
                raise AppError(409, "conflict", "The audit status transition is not allowed.")
            if new_status == "in_progress" and audit.approval_status != "approved":
                raise AppError(
                    409,
                    "audit_approval_required",
                    "Approve the audit plan before starting the audit.",
                )
            audit.status = new_status
            changed.append("status")
            status_changed = True
    if not changed:
        return await _audit_detail(session, audit)

    await session.flush()
    metadata: dict[str, object] = {
        "fields": sorted(changed),
        "approval_status": audit.approval_status,
    }
    if status_changed:
        metadata["from_status"] = previous_status
        metadata["to_status"] = audit.status
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_UPDATED,
        entity_type="audit",
        entity_id=audit.id,
        metadata=metadata,
    )
    await session.refresh(audit)
    result = await _audit_detail(session, audit)
    await session.commit()
    return result


async def decide_audit_approval(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    payload: AuditApprovalCreate,
) -> AuditDetailRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id, for_update=True)
    if audit.status != "planned":
        raise AppError(409, "conflict", "Only a planned audit can be approved or rejected.")
    if audit.approval_status != "pending":
        raise AppError(409, "conflict", "This audit plan has already been decided.")
    if audit.lead_auditor_membership_id == context.membership_id:
        raise AppError(
            403,
            "self_approval_forbidden",
            "The lead auditor cannot approve or reject this audit plan.",
        )
    audit.approval_status = payload.decision.value
    audit.approval_note = payload.note
    audit.approved_by_membership_id = context.membership_id
    audit.approved_at = datetime.now(UTC)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_APPROVAL_DECIDED,
        entity_type="audit",
        entity_id=audit.id,
        metadata={
            "audit_code": audit.audit_code,
            "approval_status": audit.approval_status,
            "decision": payload.decision.value,
            "has_note": audit.approval_note is not None,
        },
    )
    await session.refresh(audit)
    result = await _audit_detail(session, audit)
    await session.commit()
    return result


async def add_audit_control(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    control_id: uuid.UUID,
    payload: AuditControlUpsert,
) -> AuditControlRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id)
    if audit.status not in {"planned", "in_progress"}:
        raise AppError(409, "conflict", "Controls cannot be added to a closed audit.")
    control = await _get_control(session, control_id)
    link = await session.scalar(
        select(AuditControl).where(
            AuditControl.audit_id == audit.id,
            AuditControl.control_id == control.id,
        )
    )
    created = link is None
    if link is None:
        link = AuditControl(
            tenant_id=context.organization_id,
            audit_id=audit.id,
            control_id=control.id,
        )
        session.add(link)
    link.notes = payload.notes
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "This control is already in the audit scope.") from None
    await session.refresh(link)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_CONTROL_LINKED,
        entity_type="audit_control",
        entity_id=link.id,
        metadata={
            "audit_id": str(audit.id),
            "control_id": str(control.id),
            "control_code": control.control_code,
            "created": created,
        },
    )
    result = AuditControlRead(
        id=link.id,
        audit_id=link.audit_id,
        control=_control_ref(control),
        test_status=AuditControlTestStatus(link.test_status),
        notes=link.notes,
        created_at=link.created_at,
        updated_at=link.updated_at,
    )
    await session.commit()
    return result


async def remove_audit_control(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    control_id: uuid.UUID,
) -> None:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id)
    if audit.status != "planned":
        raise AppError(409, "conflict", "Only controls in a planned audit can be removed.")
    link = await session.scalar(
        select(AuditControl).where(
            AuditControl.audit_id == audit.id,
            AuditControl.control_id == control_id,
        )
    )
    if link is None:
        raise AppError(404, "not_found", "The requested audit control link was not found.")
    test_exists = await session.scalar(
        select(AuditTest.id)
        .where(AuditTest.audit_id == audit.id, AuditTest.control_id == control_id)
        .limit(1)
    )
    if test_exists is not None:
        raise AppError(409, "conflict", "Controls with test records cannot be removed.")
    await session.delete(link)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_CONTROL_UNLINKED,
        entity_type="audit_control",
        entity_id=link.id,
        metadata={"audit_id": str(audit.id), "control_id": str(control_id)},
    )
    await session.commit()


async def _load_audit_test(
    session: AsyncSession, audit_id: uuid.UUID, test_id: uuid.UUID
) -> AuditTest:
    test = await session.get(AuditTest, test_id)
    if test is None or test.audit_id != audit_id:
        raise AppError(404, "not_found", "The requested audit test was not found.")
    return test


async def _test_read(session: AsyncSession, test: AuditTest) -> AuditTestRead:
    control = await _get_control(session, test.control_id)
    tester = (
        await _membership_refs(session, {test.tested_by_membership_id})
        if test.tested_by_membership_id
        else {}
    )
    evidence_refs = await _evidence_refs(session, {test.evidence_id} if test.evidence_id else set())
    return AuditTestRead(
        id=test.id,
        audit_id=test.audit_id,
        control=_control_ref(control),
        test_objective=test.test_objective,
        test_procedure=test.test_procedure,
        result=AuditTestResult(test.result),
        tested_by=(
            tester.get(test.tested_by_membership_id) if test.tested_by_membership_id else None
        ),
        tested_at=test.tested_at,
        notes=test.notes,
        evidence=evidence_refs.get(test.evidence_id) if test.evidence_id else None,
        created_at=test.created_at,
        updated_at=test.updated_at,
    )


async def _sync_audit_control_status(
    session: AsyncSession, audit_id: uuid.UUID, control_id: uuid.UUID
) -> None:
    """Derive one control status from the latest test that has a recorded result.

    Tests without a result (``not_tested``) do not change the derived status.
    """

    link = await session.scalar(
        select(AuditControl).where(
            AuditControl.audit_id == audit_id,
            AuditControl.control_id == control_id,
        )
    )
    if link is None:
        return
    latest_result = await session.scalar(
        select(AuditTest.result)
        .where(
            AuditTest.audit_id == audit_id,
            AuditTest.control_id == control_id,
            AuditTest.result != AuditTestResult.NOT_TESTED.value,
        )
        .order_by(AuditTest.created_at.desc(), AuditTest.id.desc())
        .limit(1)
    )
    link.test_status = (
        _TEST_TO_CONTROL_STATUS[latest_result] if latest_result is not None else "not_tested"
    )
    await session.flush()


async def create_audit_test(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    payload: AuditTestCreate,
) -> AuditTestRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id)
    if audit.status != "in_progress":
        raise AppError(409, "conflict", "Tests can only be recorded for an audit in progress.")
    link = await session.scalar(
        select(AuditControl).where(
            AuditControl.audit_id == audit.id,
            AuditControl.control_id == payload.control_id,
        )
    )
    if link is None:
        raise AppError(
            409,
            "conflict",
            "Add the control to the audit scope before recording a test.",
        )
    control = await _get_control(session, payload.control_id)
    evidence_id = await _require_test_evidence(session, context, payload.evidence_id, control.id)
    now = datetime.now(UTC)
    tested = payload.result != AuditTestResult.NOT_TESTED
    test = AuditTest(
        tenant_id=context.organization_id,
        audit_id=audit.id,
        control_id=control.id,
        test_objective=payload.test_objective,
        test_procedure=payload.test_procedure,
        result=payload.result.value,
        tested_by_membership_id=context.membership_id if tested else None,
        tested_at=now if tested else None,
        notes=payload.notes,
        evidence_id=evidence_id,
    )
    session.add(test)
    await session.flush()
    await _sync_audit_control_status(session, audit.id, control.id)
    await session.refresh(test)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_TEST_RECORDED,
        entity_type="audit_test",
        entity_id=test.id,
        metadata={
            "audit_id": str(audit.id),
            "control_code": control.control_code,
            "result": test.result,
            "evidence_id": str(evidence_id) if evidence_id else None,
        },
    )
    result = await _test_read(session, test)
    await session.commit()
    return result


async def update_audit_test(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    test_id: uuid.UUID,
    payload: AuditTestUpdate,
) -> AuditTestRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id)
    if audit.status != "in_progress":
        raise AppError(409, "conflict", "Only tests of an audit in progress can be changed.")
    test = await _load_audit_test(session, audit.id, test_id)
    fields = payload.model_fields_set
    changed: list[str] = []

    if (
        "test_objective" in fields
        and payload.test_objective is not None
        and payload.test_objective != test.test_objective
    ):
        test.test_objective = payload.test_objective
        changed.append("test_objective")
    if (
        "test_procedure" in fields
        and payload.test_procedure is not None
        and payload.test_procedure != test.test_procedure
    ):
        test.test_procedure = payload.test_procedure
        changed.append("test_procedure")
    if "notes" in fields and payload.notes != test.notes:
        test.notes = payload.notes
        changed.append("notes")
    if "evidence_id" in fields:
        evidence_id = await _require_test_evidence(
            session, context, payload.evidence_id, test.control_id
        )
        if test.evidence_id != evidence_id:
            test.evidence_id = evidence_id
            changed.append("evidence_id")
    if "result" in fields and payload.result is not None and payload.result.value != test.result:
        test.result = payload.result.value
        if payload.result == AuditTestResult.NOT_TESTED:
            test.tested_by_membership_id = None
            test.tested_at = None
        else:
            test.tested_by_membership_id = context.membership_id
            test.tested_at = datetime.now(UTC)
        changed.append("result")

    if not changed:
        return await _test_read(session, test)

    await session.flush()
    await _sync_audit_control_status(session, audit.id, test.control_id)
    await session.refresh(test)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.AUDIT_TEST_UPDATED,
        entity_type="audit_test",
        entity_id=test.id,
        metadata={
            "audit_id": str(audit.id),
            "fields": sorted(changed),
            "result": test.result,
        },
    )
    result = await _test_read(session, test)
    await session.commit()
    return result


async def create_finding(
    session: AsyncSession,
    context: TenantContext,
    audit_id: uuid.UUID,
    payload: FindingCreate,
) -> FindingRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    audit = await _get_audit(session, audit_id)
    if audit.status not in {"planned", "in_progress"}:
        raise AppError(409, "conflict", "Findings cannot be added to a closed audit.")
    control_id = payload.control_id
    if control_id is not None:
        link = await session.scalar(
            select(AuditControl.id).where(
                AuditControl.audit_id == audit.id,
                AuditControl.control_id == control_id,
            )
        )
        if link is None:
            raise AppError(
                422,
                "validation_error",
                "The selected control is not part of this audit scope.",
            )
    owner_id = await _require_active_member(session, context, payload.owner_membership_id)
    finding = Finding(
        tenant_id=context.organization_id,
        finding_code=payload.finding_code,
        audit_id=audit.id,
        control_id=control_id,
        title=payload.title,
        description=payload.description,
        severity=payload.severity.value,
        root_cause=payload.root_cause,
        owner_membership_id=owner_id,
        due_date=payload.due_date,
        status="open",
    )
    session.add(finding)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A finding with this code already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.FINDING_CREATED,
        entity_type="finding",
        entity_id=finding.id,
        metadata={
            "finding_code": finding.finding_code,
            "audit_id": str(audit.id),
            "severity": finding.severity,
            "due_date": finding.due_date.isoformat(),
            "owner_membership_id": str(owner_id),
        },
    )
    await session.refresh(finding)
    result = (await _finding_reads(session, [finding]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A finding with this code already exists.") from None
    return result


async def update_finding(
    session: AsyncSession,
    context: TenantContext,
    finding_id: uuid.UUID,
    payload: FindingUpdate,
) -> FindingRead:
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    finding = await _get_finding(session, finding_id, for_update=True)
    fields = payload.model_fields_set
    changed: list[str] = []

    if "title" in fields and payload.title is not None and payload.title != finding.title:
        finding.title = payload.title
        changed.append("title")
    if (
        "description" in fields
        and payload.description is not None
        and payload.description != finding.description
    ):
        finding.description = payload.description
        changed.append("description")
    if (
        "severity" in fields
        and payload.severity is not None
        and payload.severity.value != finding.severity
    ):
        finding.severity = payload.severity.value
        changed.append("severity")
    if "root_cause" in fields and payload.root_cause != finding.root_cause:
        finding.root_cause = payload.root_cause
        changed.append("root_cause")
    if "owner_membership_id" in fields and payload.owner_membership_id is not None:
        owner_id = await _require_active_member(session, context, payload.owner_membership_id)
        if finding.owner_membership_id != owner_id:
            finding.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if (
        "due_date" in fields
        and payload.due_date is not None
        and payload.due_date != finding.due_date
    ):
        finding.due_date = payload.due_date
        changed.append("due_date")

    previous_status = finding.status
    status_changed = False
    closing = False
    reopening = False
    if (
        "status" in fields
        and payload.status is not None
        and payload.status.value != previous_status
    ):
        new_status = payload.status.value
        if previous_status == "closed":
            if new_status != "open":
                raise AppError(409, "conflict", "A closed finding can only be reopened.")
            context.require(PermissionCode.FINDING_CLOSE)
            finding.status = "open"
            finding.closure_notes = None
            finding.closed_by_membership_id = None
            finding.closed_at = None
            reopening = True
        else:
            if new_status not in _FINDING_TRANSITIONS.get(previous_status, frozenset()):
                raise AppError(409, "conflict", "The finding status transition is not allowed.")
            if new_status == "closed":
                context.require(PermissionCode.FINDING_CLOSE)
                closure_notes = payload.closure_notes or ""
                if not closure_notes.strip():
                    raise AppError(
                        422,
                        "validation_error",
                        "Closure notes are required to close a finding.",
                    )
                pending_action = await session.scalar(
                    select(Action.id)
                    .where(
                        Action.finding_id == finding.id,
                        Action.status.notin_(("completed", "cancelled")),
                    )
                    .limit(1)
                )
                if pending_action is not None:
                    raise AppError(
                        409,
                        "conflict",
                        "All corrective actions must be completed or cancelled before the "
                        "finding is closed.",
                    )
                finding.status = "closed"
                finding.closure_notes = closure_notes.strip()
                finding.closed_by_membership_id = context.membership_id
                finding.closed_at = datetime.now(UTC)
                closing = True
            else:
                finding.status = new_status
        changed.append("status")
        status_changed = True

    if "closure_notes" in fields and not closing:
        raise AppError(
            422,
            "validation_error",
            "Closure notes require closing the finding in the same request.",
        )
    if not changed:
        return (await _finding_reads(session, [finding]))[0]

    await session.flush()
    await session.refresh(finding)
    metadata: dict[str, object] = {"fields": sorted(changed), "finding_code": finding.finding_code}
    if status_changed:
        metadata["from_status"] = previous_status
        metadata["to_status"] = finding.status
    if closing:
        action = AuditAction.FINDING_CLOSED
    elif reopening:
        action = AuditAction.FINDING_REOPENED
    else:
        action = AuditAction.FINDING_UPDATED
    await record_audit_event(
        session,
        context=context,
        action=action,
        entity_type="finding",
        entity_id=finding.id,
        metadata=metadata,
    )
    result = (await _finding_reads(session, [finding]))[0]
    await session.commit()
    return result


async def _create_action_record(
    session: AsyncSession,
    context: TenantContext,
    payload: ActionCreate,
    *,
    finding: Finding | None,
) -> ActionRead:
    owner_id = await _require_active_member(session, context, payload.owner_membership_id)
    if (
        not _has_permission(context, PermissionCode.AUDIT_PROGRAM_MANAGE)
        and owner_id != context.membership_id
    ):
        raise AppError(
            403,
            "permission_denied",
            "You can only create actions for yourself.",
        )
    action_code = payload.action_code or f"ACT-{uuid.uuid4().hex[:8].upper()}"
    action = Action(
        tenant_id=context.organization_id,
        action_code=action_code,
        title=payload.title,
        description=payload.description,
        source_type="finding" if finding is not None else "manual",
        finding_id=finding.id if finding is not None else None,
        owner_membership_id=owner_id,
        priority=payload.priority.value,
        status="open",
        progress_percent=0,
        due_date=payload.due_date,
    )
    session.add(action)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An action with this code already exists.") from None
    await session.refresh(action)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ACTION_CREATED,
        entity_type="action",
        entity_id=action.id,
        metadata={
            "action_code": action.action_code,
            "source_type": action.source_type,
            "finding_id": str(finding.id) if finding is not None else None,
            "owner_membership_id": str(owner_id),
            "priority": action.priority,
            "due_date": action.due_date.isoformat(),
        },
    )
    result = await _action_detail(session, action)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An action with this code already exists.") from None
    return result


async def create_action(
    session: AsyncSession, context: TenantContext, payload: ActionCreate
) -> ActionRead:
    context.require(PermissionCode.ACTION_MANAGE)
    return await _create_action_record(session, context, payload, finding=None)


async def create_finding_action(
    session: AsyncSession,
    context: TenantContext,
    finding_id: uuid.UUID,
    payload: ActionCreate,
) -> ActionRead:
    context.require(PermissionCode.ACTION_MANAGE)
    context.require(PermissionCode.AUDIT_PROGRAM_MANAGE)
    finding = await _get_finding(session, finding_id, for_update=True)
    if finding.status == "closed":
        raise AppError(409, "conflict", "Corrective actions cannot be added to a closed finding.")
    return await _create_action_record(session, context, payload, finding=finding)


async def list_action_evidence_options(
    session: AsyncSession, context: TenantContext
) -> list[EvidenceRef]:
    if not (
        _has_permission(context, PermissionCode.ACTION_READ)
        or _has_permission(context, PermissionCode.AUDIT_PROGRAM_READ)
    ):
        context.require(PermissionCode.ACTION_READ)
    statement = select(EvidenceItem.id, EvidenceItem.title, EvidenceItem.status)
    if not _has_permission(context, PermissionCode.EVIDENCE_READ):
        statement = statement.where(EvidenceItem.owner_membership_id == context.membership_id)
    rows = (await session.execute(statement.order_by(EvidenceItem.title, EvidenceItem.id))).all()
    return [EvidenceRef(id=row[0], title=row[1], status=row[2]) for row in rows]


async def list_actions(session: AsyncSession, context: TenantContext) -> list[ActionRead]:
    context.require(PermissionCode.ACTION_READ)
    actions = list(
        await session.scalars(select(Action).order_by(Action.due_date, Action.action_code))
    )
    return await _action_reads(session, actions)


def _require_owner_or_manager(context: TenantContext, action: Action) -> None:
    context.require(PermissionCode.ACTION_MANAGE)
    is_manager = _has_permission(context, PermissionCode.AUDIT_PROGRAM_MANAGE)
    if not is_manager and action.owner_membership_id != context.membership_id:
        raise AppError(403, "permission_denied", "Only the action owner or a manager can do this.")


async def update_action(
    session: AsyncSession,
    context: TenantContext,
    action_id: uuid.UUID,
    payload: ActionUpdate,
) -> ActionRead:
    context.require(PermissionCode.ACTION_MANAGE)
    action = await _get_action(session, action_id, for_update=True)
    fields = payload.model_fields_set
    is_manager = _has_permission(context, PermissionCode.AUDIT_PROGRAM_MANAGE)
    if not is_manager and action.owner_membership_id != context.membership_id:
        raise AppError(
            403,
            "permission_denied",
            "Only the action owner or an audit manager can change this action.",
        )
    if not is_manager and any(
        field_name in fields
        for field_name in (
            "title",
            "description",
            "owner_membership_id",
            "priority",
            "due_date",
        )
    ):
        raise AppError(
            403,
            "permission_denied",
            "Only audit managers can change action details.",
        )
    if action.status in _ACTION_TERMINAL and fields:
        raise AppError(409, "conflict", "Completed or cancelled actions cannot be changed.")
    if action.status == "pending_approval" and fields:
        raise AppError(
            409,
            "conflict",
            "This action is waiting for closure approval. An approver must decide it first.",
        )

    changed: list[str] = []
    if "title" in fields and payload.title is not None and payload.title != action.title:
        action.title = payload.title
        changed.append("title")
    if (
        "description" in fields
        and payload.description is not None
        and payload.description != action.description
    ):
        action.description = payload.description
        changed.append("description")
    if "owner_membership_id" in fields and payload.owner_membership_id is not None:
        owner_id = await _require_active_member(session, context, payload.owner_membership_id)
        if action.owner_membership_id != owner_id:
            action.owner_membership_id = owner_id
            changed.append("owner_membership_id")
    if (
        "priority" in fields
        and payload.priority is not None
        and payload.priority.value != action.priority
    ):
        action.priority = payload.priority.value
        changed.append("priority")
    if (
        "due_date" in fields
        and payload.due_date is not None
        and payload.due_date != action.due_date
    ):
        action.due_date = payload.due_date
        changed.append("due_date")

    previous_status = action.status
    previous_progress = action.progress_percent
    status_changed = False
    if "status" in fields and payload.status is not None and payload.status.value != action.status:
        new_status = payload.status.value
        if new_status not in _ACTION_TRANSITIONS.get(action.status, frozenset()):
            if new_status == "completed":
                raise AppError(
                    409,
                    "conflict",
                    "A completed action needs a second person to approve its closure.",
                )
            raise AppError(409, "conflict", "The action status transition is not allowed.")
        action.status = new_status
        status_changed = True
        changed.append("status")
    if (
        "progress_percent" in fields
        and payload.progress_percent is not None
        and payload.progress_percent != action.progress_percent
    ):
        action.progress_percent = payload.progress_percent
        changed.append("progress_percent")
    if status_changed and action.status == "pending_approval":
        if (
            "progress_percent" in fields
            and payload.progress_percent is not None
            and payload.progress_percent != 100
        ):
            raise AppError(
                422,
                "validation_error",
                "An action submitted for closure approval must have 100% progress.",
            )
        action.progress_percent = 100
        action.closure_requested_by_membership_id = context.membership_id
        action.closure_requested_at = datetime.now(UTC)
        action.closure_decided_by_membership_id = None
        action.closure_decided_at = None
        action.closure_note = None
    elif (
        "progress_percent" in fields
        and payload.progress_percent == 100
        and previous_progress != 100
        and action.status != "completed"
    ):
        raise AppError(
            422,
            "validation_error",
            "Set the action status to pending approval when progress reaches 100%.",
        )
    if not changed:
        return await _action_detail(session, action)

    await session.flush()
    await session.refresh(action)
    metadata: dict[str, object] = {
        "action_code": action.action_code,
        "fields": sorted(changed),
        "progress_percent": action.progress_percent,
    }
    if status_changed:
        metadata["from_status"] = previous_status
        metadata["to_status"] = action.status
    if action.progress_percent != previous_progress:
        metadata["from_progress"] = previous_progress
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ACTION_UPDATED,
        entity_type="action",
        entity_id=action.id,
        metadata=metadata,
    )
    result = await _action_detail(session, action)
    await session.commit()
    return result


async def decide_action_closure(
    session: AsyncSession,
    context: TenantContext,
    action_id: uuid.UUID,
    payload: ActionClosureApprovalCreate,
) -> ActionRead:
    context.require(PermissionCode.ACTION_APPROVE)
    action = await _get_action(session, action_id, for_update=True)
    if action.status != "pending_approval":
        raise AppError(
            409, "conflict", "Only an action waiting for closure approval can be decided."
        )
    if action.closure_requested_by_membership_id == context.membership_id:
        raise AppError(
            403,
            "self_approval_forbidden",
            "The person who submitted this action for closure cannot approve or reject it.",
        )
    now = datetime.now(UTC)
    action.closure_decided_by_membership_id = context.membership_id
    action.closure_decided_at = now
    action.closure_note = payload.note
    if payload.decision is ActionClosureDecision.APPROVED:
        action.status = "completed"
        action.completed_at = now
    else:
        action.status = "in_progress"
        action.completed_at = None
    await session.flush()
    await session.refresh(action)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ACTION_CLOSURE_DECIDED,
        entity_type="action",
        entity_id=action.id,
        metadata={
            "action_code": action.action_code,
            "decision": payload.decision.value,
            "has_note": action.closure_note is not None,
        },
    )
    result = await _action_detail(session, action)
    await session.commit()
    return result


async def add_action_comment(
    session: AsyncSession,
    context: TenantContext,
    action_id: uuid.UUID,
    payload: ActionCommentCreate,
) -> ActionCommentRead:
    action = await _get_action(session, action_id)
    _require_owner_or_manager(context, action)
    comment = ActionComment(
        tenant_id=context.organization_id,
        action_id=action.id,
        author_membership_id=context.membership_id,
        comment=payload.comment,
    )
    session.add(comment)
    await session.flush()
    await session.refresh(comment)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ACTION_COMMENT_ADDED,
        entity_type="action",
        entity_id=action.id,
        metadata={"action_code": action.action_code},
    )
    author = await _membership_ref(session, comment.author_membership_id)
    result = ActionCommentRead(
        id=comment.id,
        action_id=comment.action_id,
        author=author,
        comment=comment.comment,
        created_at=comment.created_at,
    )
    await session.commit()
    return result


async def link_action_evidence(
    session: AsyncSession,
    context: TenantContext,
    action_id: uuid.UUID,
    payload: ActionEvidenceLinkCreate,
) -> ActionEvidenceLinkRead:
    action = await _get_action(session, action_id, for_update=True)
    _require_owner_or_manager(context, action)
    if action.status in _ACTION_TERMINAL:
        raise AppError(409, "conflict", "Closed actions cannot accept new evidence.")
    evidence = await _visible_evidence(session, context, payload.evidence_id)
    existing = await session.scalar(
        select(ActionEvidenceLink.id).where(
            ActionEvidenceLink.action_id == action.id,
            ActionEvidenceLink.evidence_id == evidence.id,
        )
    )
    if existing is not None:
        raise AppError(409, "conflict", "This evidence is already linked to the action.")
    link = ActionEvidenceLink(
        tenant_id=context.organization_id,
        action_id=action.id,
        evidence_id=evidence.id,
        linked_by_membership_id=context.membership_id,
    )
    session.add(link)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "This evidence is already linked to the action.") from None
    await session.refresh(link)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ACTION_EVIDENCE_LINKED,
        entity_type="action",
        entity_id=action.id,
        metadata={"action_code": action.action_code, "evidence_id": str(evidence.id)},
    )
    linked_by = await _membership_ref(session, context.membership_id)
    result = ActionEvidenceLinkRead(
        id=link.id,
        action_id=link.action_id,
        evidence=EvidenceRef(id=evidence.id, title=evidence.title, status=evidence.status),
        linked_by=linked_by,
        created_at=link.created_at,
    )
    await session.commit()
    return result


async def unlink_action_evidence(
    session: AsyncSession,
    context: TenantContext,
    action_id: uuid.UUID,
    evidence_id: uuid.UUID,
) -> None:
    action = await _get_action(session, action_id, for_update=True)
    _require_owner_or_manager(context, action)
    if action.status in _ACTION_TERMINAL:
        raise AppError(409, "conflict", "Closed actions cannot change their evidence.")
    link = await session.scalar(
        select(ActionEvidenceLink).where(
            ActionEvidenceLink.action_id == action.id,
            ActionEvidenceLink.evidence_id == evidence_id,
        )
    )
    if link is None:
        raise AppError(404, "not_found", "The requested action evidence link was not found.")
    await session.delete(link)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ACTION_EVIDENCE_UNLINKED,
        entity_type="action",
        entity_id=action.id,
        metadata={"action_code": action.action_code, "evidence_id": str(evidence_id)},
    )
    await session.commit()
