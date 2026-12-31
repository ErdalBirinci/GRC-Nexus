"""Executive dashboard aggregation service."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit import AuditEvent
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.audits.models import Action, Audit, AuditControl, Finding
from app.modules.documents.models import Document
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control, SoAEntry
from app.modules.remediation.models import RemediationEscalation
from app.modules.reporting.schemas import (
    ApprovalQueueSummary,
    AuditSummary,
    ControlSummary,
    DashboardRead,
    DocumentSummary,
    EvidenceSummary,
    RecentActivityItem,
    RemediationSummary,
    ReportItem,
    ReportItemKind,
    RiskSummary,
    SoASummary,
)
from app.modules.reporting.shared import (
    _ACTIVE_RISK_TREATMENT_STATUSES,
    _HIGH_RESIDUAL_THRESHOLD,
    _OVERDUE_ITEM_LIMIT,
    _RECENT_ACTIVITY_LIMIT,
    _TERMINAL_ACTION_STATUSES,
    ACTION_STATUSES,
    AUDIT_CONTROL_STATUSES,
    AUDIT_STATUSES,
    CONTROL_STATUSES,
    DOCUMENT_STATUSES,
    EVIDENCE_STATUSES,
    FINDING_SEVERITIES,
    RISK_STATUSES,
    _count,
    _percent,
    _status_counts,
)
from app.modules.risks.models import Risk, RiskAcceptance, RiskTreatment


def _due_item(
    *,
    kind: ReportItemKind,
    item_id: uuid.UUID,
    code: str,
    title: str,
    status: str,
    due_date: date,
    owner: str | None,
    detail: str | None,
    href: str,
    today: date,
) -> ReportItem:
    return ReportItem(
        kind=kind,
        id=item_id,
        code=code,
        title=title,
        status=status,
        due_date=due_date,
        owner=owner,
        detail=detail,
        href=href,
        days_until_due=(due_date - today).days,
    )


async def _due_items(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    today: date,
    window_end: date,
) -> tuple[list[ReportItem], list[ReportItem]]:
    items: list[ReportItem] = []

    action_membership = aliased(OrganizationMembership)
    action_user = aliased(User)
    action_rows = await session.execute(
        select(Action, action_user.display_name)
        .join(
            action_membership,
            and_(
                action_membership.tenant_id == Action.tenant_id,
                action_membership.id == Action.owner_membership_id,
            ),
        )
        .join(action_user, action_user.id == action_membership.user_id)
        .where(
            Action.tenant_id == tenant_id,
            Action.status.notin_(_TERMINAL_ACTION_STATUSES),
            Action.due_date <= window_end,
        )
    )
    for action, owner_name in action_rows.all():
        items.append(
            _due_item(
                kind="action",
                item_id=action.id,
                code=action.action_code,
                title=action.title,
                status=action.status,
                due_date=action.due_date,
                owner=owner_name,
                detail=f"{action.priority} · {action.progress_percent}%",
                href="/actions",
                today=today,
            )
        )

    finding_membership = aliased(OrganizationMembership)
    finding_user = aliased(User)
    finding_rows = await session.execute(
        select(Finding, finding_user.display_name)
        .join(
            finding_membership,
            and_(
                finding_membership.tenant_id == Finding.tenant_id,
                finding_membership.id == Finding.owner_membership_id,
            ),
        )
        .join(finding_user, finding_user.id == finding_membership.user_id)
        .where(
            Finding.tenant_id == tenant_id,
            Finding.status != "closed",
            Finding.due_date <= window_end,
        )
    )
    for finding, owner_name in finding_rows.all():
        items.append(
            _due_item(
                kind="finding",
                item_id=finding.id,
                code=finding.finding_code,
                title=finding.title,
                status=finding.status,
                due_date=finding.due_date,
                owner=owner_name,
                detail=f"Severity: {finding.severity}",
                href="/audits",
                today=today,
            )
        )

    evidence_membership = aliased(OrganizationMembership)
    evidence_user = aliased(User)
    evidence_rows = await session.execute(
        select(EvidenceItem, evidence_user.display_name)
        .join(
            evidence_membership,
            and_(
                evidence_membership.tenant_id == EvidenceItem.tenant_id,
                evidence_membership.id == EvidenceItem.owner_membership_id,
            ),
        )
        .join(evidence_user, evidence_user.id == evidence_membership.user_id)
        .where(
            EvidenceItem.tenant_id == tenant_id,
            EvidenceItem.status != "archived",
            EvidenceItem.review_due_on.is_not(None),
            EvidenceItem.review_due_on <= window_end,
        )
    )
    for evidence, owner_name in evidence_rows.all():
        if evidence.review_due_on is None:
            continue
        items.append(
            _due_item(
                kind="evidence",
                item_id=evidence.id,
                code=f"EVD-{evidence.id.hex[:8].upper()}",
                title=evidence.title,
                status=evidence.status,
                due_date=evidence.review_due_on,
                owner=owner_name,
                detail=evidence.source,
                href="/evidence",
                today=today,
            )
        )

    document_membership = aliased(OrganizationMembership)
    document_user = aliased(User)
    document_rows = await session.execute(
        select(Document, document_user.display_name)
        .join(
            document_membership,
            and_(
                document_membership.tenant_id == Document.tenant_id,
                document_membership.id == Document.owner_membership_id,
            ),
        )
        .join(document_user, document_user.id == document_membership.user_id)
        .where(
            Document.tenant_id == tenant_id,
            Document.status != "retired",
            Document.review_due_on.is_not(None),
            Document.review_due_on <= window_end,
        )
    )
    for document, owner_name in document_rows.all():
        if document.review_due_on is None:
            continue
        items.append(
            _due_item(
                kind="document",
                item_id=document.id,
                code=document.document_code,
                title=document.title,
                status=document.status,
                due_date=document.review_due_on,
                owner=owner_name,
                detail=document.document_type,
                href="/documents",
                today=today,
            )
        )

    treatment_membership = aliased(OrganizationMembership)
    treatment_user = aliased(User)
    treatment_rows = await session.execute(
        select(RiskTreatment, Risk, treatment_user.display_name)
        .join(
            Risk,
            and_(Risk.tenant_id == RiskTreatment.tenant_id, Risk.id == RiskTreatment.risk_id),
        )
        .join(
            treatment_membership,
            and_(
                treatment_membership.tenant_id == RiskTreatment.tenant_id,
                treatment_membership.id == RiskTreatment.owner_membership_id,
            ),
        )
        .join(treatment_user, treatment_user.id == treatment_membership.user_id)
        .where(
            RiskTreatment.tenant_id == tenant_id,
            RiskTreatment.status.in_(_ACTIVE_RISK_TREATMENT_STATUSES),
            RiskTreatment.target_date <= window_end,
        )
    )
    for treatment, risk, owner_name in treatment_rows.all():
        items.append(
            _due_item(
                kind="risk_treatment",
                item_id=treatment.id,
                code=risk.risk_code,
                title=treatment.treatment_description,
                status=treatment.status,
                due_date=treatment.target_date,
                owner=owner_name,
                detail=f"Risk: {risk.title}",
                href="/risks",
                today=today,
            )
        )

    control_membership = aliased(OrganizationMembership)
    control_user = aliased(User)
    control_rows = await session.execute(
        select(Control, control_user.display_name)
        .outerjoin(
            control_membership,
            and_(
                control_membership.tenant_id == Control.tenant_id,
                control_membership.id == Control.owner_membership_id,
            ),
        )
        .outerjoin(control_user, control_user.id == control_membership.user_id)
        .where(
            Control.tenant_id == tenant_id,
            Control.implementation_status != "not_applicable",
            Control.review_date.is_not(None),
            Control.review_date <= window_end,
        )
    )
    for control, owner_name in control_rows.all():
        if control.review_date is None:
            continue
        items.append(
            _due_item(
                kind="control_review",
                item_id=control.id,
                code=control.control_code,
                title=control.title,
                status=control.implementation_status,
                due_date=control.review_date,
                owner=owner_name,
                detail=control.control_domain,
                href="/controls",
                today=today,
            )
        )

    overdue = sorted(
        (item for item in items if item.due_date is not None and item.due_date < today),
        key=lambda item: (item.due_date or date.max, item.kind, item.code, str(item.id)),
    )[:_OVERDUE_ITEM_LIMIT]
    upcoming = sorted(
        (
            item
            for item in items
            if item.due_date is not None and today <= item.due_date <= window_end
        ),
        key=lambda item: (item.due_date or date.max, item.kind, item.code, str(item.id)),
    )[:_OVERDUE_ITEM_LIMIT]
    return overdue, upcoming


async def get_dashboard(
    session: AsyncSession, context: TenantContext, *, window_days: int = 30
) -> DashboardRead:
    context.require(PermissionCode.REPORT_READ)
    tenant_id = context.organization_id
    now = datetime.now(UTC)
    today = now.date()
    window_end = today + timedelta(days=window_days)

    control_counts = await _status_counts(
        session, tenant_id, Control, Control.implementation_status, CONTROL_STATUSES
    )
    control_total = sum(control_counts.values())
    control_review_filters = (
        Control.tenant_id == tenant_id,
        Control.implementation_status != "not_applicable",
        Control.review_date.is_not(None),
    )
    controls = ControlSummary(
        total=control_total,
        by_status=control_counts,
        implemented=control_counts["implemented"],
        not_assessed=control_counts["not_assessed"],
        needs_improvement=control_counts["needs_improvement"],
        assessment_coverage_percent=_percent(
            control_total - control_counts["not_assessed"], control_total
        ),
        implementation_rate_percent=_percent(control_counts["implemented"], control_total),
        overdue_reviews=await _count(
            session,
            select(func.count())
            .select_from(Control)
            .where(*control_review_filters, Control.review_date < today),
        ),
        upcoming_reviews=await _count(
            session,
            select(func.count())
            .select_from(Control)
            .where(
                *control_review_filters,
                Control.review_date >= today,
                Control.review_date <= window_end,
            ),
        ),
    )

    risk_counts = await _status_counts(session, tenant_id, Risk, Risk.status, RISK_STATUSES)
    risk_total = sum(risk_counts.values())
    risks = RiskSummary(
        total=risk_total,
        open=risk_total - risk_counts["closed"],
        by_status=risk_counts,
        high_residual=await _count(
            session,
            select(func.count())
            .select_from(Risk)
            .where(
                Risk.tenant_id == tenant_id,
                Risk.residual_score.is_not(None),
                Risk.residual_score >= _HIGH_RESIDUAL_THRESHOLD,
            ),
        ),
        unscored_residual=await _count(
            session,
            select(func.count())
            .select_from(Risk)
            .where(Risk.tenant_id == tenant_id, Risk.residual_score.is_(None)),
        ),
        overdue_treatments=await _count(
            session,
            select(func.count())
            .select_from(RiskTreatment)
            .where(
                RiskTreatment.tenant_id == tenant_id,
                RiskTreatment.status.in_(_ACTIVE_RISK_TREATMENT_STATUSES),
                RiskTreatment.target_date < today,
            ),
        ),
    )

    evidence_counts = await _status_counts(
        session, tenant_id, EvidenceItem, EvidenceItem.status, EVIDENCE_STATUSES
    )
    evidence_review_filters = (
        EvidenceItem.tenant_id == tenant_id,
        EvidenceItem.status != "archived",
        EvidenceItem.review_due_on.is_not(None),
    )
    evidence = EvidenceSummary(
        total=sum(evidence_counts.values()),
        by_status=evidence_counts,
        overdue_reviews=await _count(
            session,
            select(func.count())
            .select_from(EvidenceItem)
            .where(*evidence_review_filters, EvidenceItem.review_due_on < today),
        ),
        upcoming_reviews=await _count(
            session,
            select(func.count())
            .select_from(EvidenceItem)
            .where(
                *evidence_review_filters,
                EvidenceItem.review_due_on >= today,
                EvidenceItem.review_due_on <= window_end,
            ),
        ),
    )

    document_counts = await _status_counts(
        session, tenant_id, Document, Document.status, DOCUMENT_STATUSES
    )
    document_review_filters = (
        Document.tenant_id == tenant_id,
        Document.status != "retired",
        Document.review_due_on.is_not(None),
    )
    documents = DocumentSummary(
        total=sum(document_counts.values()),
        by_status=document_counts,
        overdue_reviews=await _count(
            session,
            select(func.count())
            .select_from(Document)
            .where(*document_review_filters, Document.review_due_on < today),
        ),
        upcoming_reviews=await _count(
            session,
            select(func.count())
            .select_from(Document)
            .where(
                *document_review_filters,
                Document.review_due_on >= today,
                Document.review_due_on <= window_end,
            ),
        ),
    )

    audit_counts = await _status_counts(session, tenant_id, Audit, Audit.status, AUDIT_STATUSES)
    audit_control_counts = await _status_counts(
        session,
        tenant_id,
        AuditControl,
        AuditControl.test_status,
        AUDIT_CONTROL_STATUSES,
    )
    findings_total = await _count(
        session, select(func.count()).select_from(Finding).where(Finding.tenant_id == tenant_id)
    )
    open_finding_filters = (Finding.tenant_id == tenant_id, Finding.status != "closed")
    open_findings = await _count(
        session, select(func.count()).select_from(Finding).where(*open_finding_filters)
    )
    severity_counts = {severity: 0 for severity in FINDING_SEVERITIES}
    severity_rows = await session.execute(
        select(Finding.severity, func.count())
        .where(*open_finding_filters)
        .group_by(Finding.severity)
    )
    for severity, count in severity_rows.all():
        if severity in severity_counts:
            severity_counts[severity] = int(count)
    action_counts = await _status_counts(session, tenant_id, Action, Action.status, ACTION_STATUSES)
    action_total = sum(action_counts.values())
    open_action_filters = (
        Action.tenant_id == tenant_id,
        Action.status.notin_(_TERMINAL_ACTION_STATUSES),
    )
    open_actions = action_total - action_counts["completed"] - action_counts["cancelled"]
    passed = audit_control_counts["passed"]
    failed = audit_control_counts["failed"]
    audits = AuditSummary(
        total=sum(audit_counts.values()),
        by_status=audit_counts,
        audit_controls_total=sum(audit_control_counts.values()),
        controls_passed=passed,
        controls_failed=failed,
        controls_not_tested=audit_control_counts["not_tested"],
        test_pass_rate_percent=_percent(passed, passed + failed),
        findings_total=findings_total,
        open_findings=open_findings,
        overdue_findings=await _count(
            session,
            select(func.count())
            .select_from(Finding)
            .where(*open_finding_filters, Finding.due_date < today),
        ),
        open_findings_by_severity=severity_counts,
        actions_total=action_total,
        open_actions=open_actions,
        overdue_actions=await _count(
            session,
            select(func.count())
            .select_from(Action)
            .where(*open_action_filters, Action.due_date < today),
        ),
        due_soon_actions=await _count(
            session,
            select(func.count())
            .select_from(Action)
            .where(
                *open_action_filters,
                Action.due_date >= today,
                Action.due_date <= window_end,
            ),
        ),
        actions_by_status=action_counts,
    )

    audit_plans_pending = await _count(
        session,
        select(func.count())
        .select_from(Audit)
        .where(
            Audit.tenant_id == tenant_id,
            Audit.status == "planned",
            Audit.approval_status == "pending",
        ),
    )
    risk_acceptances_pending = await _count(
        session,
        select(func.count())
        .select_from(RiskAcceptance)
        .where(
            RiskAcceptance.tenant_id == tenant_id,
            RiskAcceptance.status == "pending",
        ),
    )
    action_closures_pending = action_counts["pending_approval"]
    approvals = ApprovalQueueSummary(
        audit_plans_pending=audit_plans_pending,
        action_closures_pending=action_closures_pending,
        risk_acceptances_pending=risk_acceptances_pending,
        total_pending=audit_plans_pending + action_closures_pending + risk_acceptances_pending,
    )

    soa_counts = await _status_counts(
        session,
        tenant_id,
        SoAEntry,
        SoAEntry.applicability,
        ("not_assessed", "applicable", "not_applicable"),
    )
    soa_total = sum(soa_counts.values())
    soa_approved = await _count(
        session,
        select(func.count())
        .select_from(SoAEntry)
        .where(SoAEntry.tenant_id == tenant_id, SoAEntry.approval_status == "approved"),
    )
    soa = SoASummary(
        total=soa_total,
        applicable=soa_counts["applicable"],
        not_applicable=soa_counts["not_applicable"],
        not_assessed=soa_counts["not_assessed"],
        approved=soa_approved,
        approval_rate_percent=_percent(soa_approved, soa_total),
    )

    escalation_counts = await _status_counts(
        session,
        tenant_id,
        RemediationEscalation,
        RemediationEscalation.status,
        ("open", "notified", "resolved"),
    )
    escalation_open_statuses = ("open", "notified")
    remediation = RemediationSummary(
        total=sum(escalation_counts.values()),
        open=sum(escalation_counts[status] for status in escalation_open_statuses),
        overdue_open=await _count(
            session,
            select(func.count())
            .select_from(RemediationEscalation)
            .where(
                RemediationEscalation.tenant_id == tenant_id,
                RemediationEscalation.status.in_(escalation_open_statuses),
                RemediationEscalation.due_on < today,
            ),
        ),
        resolved=escalation_counts["resolved"],
    )

    overdue_items, upcoming_items = await _due_items(session, tenant_id, today, window_end)

    recent_activity: list[RecentActivityItem] = []
    if PermissionCode.AUDIT_READ.value in context.permissions:
        activity_rows = await session.execute(
            select(AuditEvent, User.display_name)
            .outerjoin(
                OrganizationMembership,
                and_(
                    OrganizationMembership.tenant_id == AuditEvent.tenant_id,
                    OrganizationMembership.id == AuditEvent.actor_membership_id,
                ),
            )
            .outerjoin(User, User.id == OrganizationMembership.user_id)
            .where(AuditEvent.tenant_id == tenant_id)
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(_RECENT_ACTIVITY_LIMIT)
        )
        recent_activity = [
            RecentActivityItem(
                id=event.id,
                action=event.action,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                actor_display_name=actor_name,
                occurred_at=event.occurred_at,
            )
            for event, actor_name in activity_rows.all()
        ]

    return DashboardRead(
        generated_at=now,
        as_of_date=today,
        window_days=window_days,
        controls=controls,
        risks=risks,
        evidence=evidence,
        documents=documents,
        audits=audits,
        approvals=approvals,
        soa=soa,
        remediation=remediation,
        overdue_items=overdue_items,
        upcoming_items=upcoming_items,
        recent_activity=recent_activity,
    )
