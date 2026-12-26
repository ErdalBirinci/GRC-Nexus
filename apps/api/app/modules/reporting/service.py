"""Phase 6 executive dashboard, drill-down and reporting services.

All values are calculated from persisted tenant records. Callers need ``report.read``
for dashboard data and ``report.export`` for CSV files. Tenant rows are filtered by both
PostgreSQL row-level security and explicit tenant predicates.
"""

import csv
import io
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit import AuditAction, AuditEvent, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.review_state import compute_review_state
from app.core.tenant_context import TenantContext
from app.modules.audits.models import Action, Audit, AuditControl, AuditTest, Finding
from app.modules.documents.models import Document
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control
from app.modules.reporting.schemas import (
    AuditSummary,
    ControlSummary,
    DashboardRead,
    DocumentSummary,
    DrilldownRead,
    EvidenceSummary,
    MetricDefinition,
    RecentActivityItem,
    ReportCategory,
    ReportExportName,
    ReportItem,
    ReportItemKind,
    ReportRecord,
    RiskSummary,
)
from app.modules.risks.models import Risk, RiskCategory, RiskTreatment

CONTROL_STATUSES = (
    "not_assessed",
    "planned",
    "in_progress",
    "implemented",
    "not_applicable",
    "needs_improvement",
)
RISK_STATUSES = (
    "identified",
    "assessing",
    "treatment_planned",
    "in_treatment",
    "accepted",
    "closed",
)
EVIDENCE_STATUSES = ("draft", "submitted", "reviewed", "rejected", "expired", "archived")
DOCUMENT_STATUSES = ("draft", "in_review", "approved", "rejected", "retired")
AUDIT_STATUSES = ("planned", "in_progress", "completed", "cancelled")
AUDIT_CONTROL_STATUSES = ("not_tested", "in_progress", "passed", "failed", "not_applicable")
FINDING_SEVERITIES = ("low", "medium", "high", "critical")
ACTION_STATUSES = ("open", "in_progress", "blocked", "completed", "cancelled")

_TERMINAL_ACTION_STATUSES = ("completed", "cancelled")
_ACTIVE_RISK_TREATMENT_STATUSES = ("planned", "in_progress")
_HIGH_RESIDUAL_THRESHOLD = 15
_OVERDUE_ITEM_LIMIT = 25
_RECENT_ACTIVITY_LIMIT = 10
_DRILLDOWN_LIMIT = 100

_DRILLDOWN_FILTERS: dict[str, tuple[str, ...]] = {
    "controls": (
        "all",
        "implemented",
        "not_assessed",
        "needs_improvement",
        "overdue_review",
        "upcoming_review",
    ),
    "risks": (
        "all",
        "open",
        "high_residual",
        "unscored_residual",
        "overdue_treatments",
    ),
    "evidence": ("all", "overdue_review", "upcoming_review"),
    "documents": ("all", "overdue_review", "upcoming_review"),
    "audits": ("all", "planned", "in_progress", "completed", "cancelled"),
    "audit_controls": (
        "all",
        "tested",
        "passed",
        "failed",
        "not_tested",
        "in_progress",
        "not_applicable",
    ),
    "findings": ("all", "open", "overdue", "open_high_critical"),
    "actions": ("all", "open", "overdue", "due_soon", "completed"),
}


def _percent(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator * 100, 1)


async def _status_counts(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    model: Any,
    status_column: Any,
    statuses: tuple[str, ...],
) -> dict[str, int]:
    rows = await session.execute(
        select(status_column, func.count())
        .where(model.tenant_id == tenant_id)
        .group_by(status_column)
    )
    counts = {status: 0 for status in statuses}
    for value, count in rows.all():
        if value in counts and isinstance(count, (int, float)):
            counts[value] = int(count)
    return counts


async def _count(session: AsyncSession, statement: Any) -> int:
    value = await session.scalar(statement)
    if isinstance(value, (int, float)):
        return int(value)
    return 0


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
        overdue_items=overdue_items,
        upcoming_items=upcoming_items,
        recent_activity=recent_activity,
    )


async def _drilldown_controls(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    filter_name: str,
    today: date,
    window_end: date,
) -> tuple[list[ReportRecord], int]:
    filters = [Control.tenant_id == tenant_id]
    if filter_name in ("implemented", "not_assessed", "needs_improvement"):
        filters.append(Control.implementation_status == filter_name)
    elif filter_name == "overdue_review":
        filters.extend(
            (
                Control.implementation_status != "not_applicable",
                Control.review_date.is_not(None),
                Control.review_date < today,
            )
        )
    elif filter_name == "upcoming_review":
        filters.extend(
            (
                Control.implementation_status != "not_applicable",
                Control.review_date >= today,
                Control.review_date <= window_end,
            )
        )
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Control, user.display_name)
            .outerjoin(
                membership,
                and_(
                    membership.tenant_id == Control.tenant_id,
                    membership.id == Control.owner_membership_id,
                ),
            )
            .outerjoin(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(Control.control_code, Control.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(Control).where(*filters))
    records = [
        ReportRecord(
            id=control.id,
            code=control.control_code,
            title=control.title,
            status=control.implementation_status,
            owner=owner_name,
            due_date=control.review_date,
            detail=control.control_domain,
            href="/controls",
        )
        for control, owner_name in rows
    ]
    return records, total


async def _drilldown_risks(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    filter_name: str,
) -> tuple[list[ReportRecord], int]:
    filters = [Risk.tenant_id == tenant_id]
    if filter_name == "open":
        filters.append(Risk.status != "closed")
    elif filter_name == "high_residual":
        filters.extend(
            (
                Risk.residual_score.is_not(None),
                Risk.residual_score >= _HIGH_RESIDUAL_THRESHOLD,
            )
        )
    elif filter_name == "unscored_residual":
        filters.append(Risk.residual_score.is_(None))
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Risk, user.display_name)
            .outerjoin(
                membership,
                and_(
                    membership.tenant_id == Risk.tenant_id,
                    membership.id == Risk.owner_membership_id,
                ),
            )
            .outerjoin(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(Risk.risk_code, Risk.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(Risk).where(*filters))
    records = [
        ReportRecord(
            id=risk.id,
            code=risk.risk_code,
            title=risk.title,
            status=risk.status,
            owner=owner_name,
            due_date=risk.review_date,
            detail=(
                f"Inherent {risk.inherent_score} · Residual "
                f"{risk.residual_score if risk.residual_score is not None else 'not scored'}"
            ),
            href="/risks",
        )
        for risk, owner_name in rows
    ]
    return records, total


async def _drilldown_risk_treatments(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    today: date,
) -> tuple[list[ReportRecord], int]:
    filters = (
        RiskTreatment.tenant_id == tenant_id,
        RiskTreatment.status.in_(_ACTIVE_RISK_TREATMENT_STATUSES),
        RiskTreatment.target_date < today,
    )
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(RiskTreatment, Risk, user.display_name)
            .join(
                Risk,
                and_(
                    Risk.tenant_id == RiskTreatment.tenant_id,
                    Risk.id == RiskTreatment.risk_id,
                ),
            )
            .outerjoin(
                membership,
                and_(
                    membership.tenant_id == RiskTreatment.tenant_id,
                    membership.id == RiskTreatment.owner_membership_id,
                ),
            )
            .outerjoin(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(Risk.risk_code, RiskTreatment.target_date, RiskTreatment.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(RiskTreatment).where(*filters))
    records = [
        ReportRecord(
            id=treatment.id,
            code=f"{risk.risk_code} / {treatment.id.hex[:8].upper()}",
            title=treatment.treatment_description,
            status=treatment.status,
            owner=owner_name,
            due_date=treatment.target_date,
            detail=f"Risk: {risk.title}",
            href="/risks",
        )
        for treatment, risk, owner_name in rows
    ]
    return records, total


async def _drilldown_evidence(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    filter_name: str,
    today: date,
    window_end: date,
) -> tuple[list[ReportRecord], int]:
    filters = [EvidenceItem.tenant_id == tenant_id]
    if filter_name in ("overdue_review", "upcoming_review"):
        filters.extend(
            (
                EvidenceItem.status != "archived",
                EvidenceItem.review_due_on.is_not(None),
            )
        )
        if filter_name == "overdue_review":
            filters.append(EvidenceItem.review_due_on < today)
        else:
            filters.extend(
                (
                    EvidenceItem.review_due_on >= today,
                    EvidenceItem.review_due_on <= window_end,
                )
            )
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(EvidenceItem, user.display_name)
            .join(
                membership,
                and_(
                    membership.tenant_id == EvidenceItem.tenant_id,
                    membership.id == EvidenceItem.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(EvidenceItem.title, EvidenceItem.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(EvidenceItem).where(*filters))
    records = [
        ReportRecord(
            id=item.id,
            code=f"EVD-{item.id.hex[:8].upper()}",
            title=item.title,
            status=item.status,
            owner=owner_name,
            due_date=item.review_due_on,
            detail=(
                "Review: "
                + compute_review_state(
                    item.review_due_on, item.status, inactive_statuses=frozenset({"archived"})
                )
            ),
            href="/evidence",
        )
        for item, owner_name in rows
    ]
    return records, total


async def _drilldown_documents(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    filter_name: str,
    today: date,
    window_end: date,
) -> tuple[list[ReportRecord], int]:
    filters = [Document.tenant_id == tenant_id]
    if filter_name in ("overdue_review", "upcoming_review"):
        filters.extend(
            (
                Document.status != "retired",
                Document.review_due_on.is_not(None),
            )
        )
        if filter_name == "overdue_review":
            filters.append(Document.review_due_on < today)
        else:
            filters.extend(
                (
                    Document.review_due_on >= today,
                    Document.review_due_on <= window_end,
                )
            )
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Document, user.display_name)
            .join(
                membership,
                and_(
                    membership.tenant_id == Document.tenant_id,
                    membership.id == Document.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(Document.document_code, Document.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(Document).where(*filters))
    records = [
        ReportRecord(
            id=document.id,
            code=document.document_code,
            title=document.title,
            status=document.status,
            owner=owner_name,
            due_date=document.review_due_on,
            detail=document.document_type,
            href="/documents",
        )
        for document, owner_name in rows
    ]
    return records, total


async def _drilldown_audits(
    session: AsyncSession, tenant_id: uuid.UUID, filter_name: str
) -> tuple[list[ReportRecord], int]:
    filters = [Audit.tenant_id == tenant_id]
    if filter_name != "all":
        filters.append(Audit.status == filter_name)
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Audit, user.display_name)
            .join(
                membership,
                and_(
                    membership.tenant_id == Audit.tenant_id,
                    membership.id == Audit.lead_auditor_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(Audit.audit_code, Audit.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(Audit).where(*filters))
    records = [
        ReportRecord(
            id=audit.id,
            code=audit.audit_code,
            title=audit.title,
            status=audit.status,
            owner=owner_name,
            due_date=audit.planned_end,
            detail=(
                f"{audit.audit_type} · {audit.planned_start.isoformat()} to "
                f"{audit.planned_end.isoformat()}"
            ),
            href="/audits",
        )
        for audit, owner_name in rows
    ]
    return records, total


async def _drilldown_audit_controls(
    session: AsyncSession, tenant_id: uuid.UUID, filter_name: str
) -> tuple[list[ReportRecord], int]:
    filters = [AuditControl.tenant_id == tenant_id]
    if filter_name == "tested":
        filters.append(AuditControl.test_status.in_(("passed", "failed")))
    elif filter_name != "all":
        filters.append(AuditControl.test_status == filter_name)
    rows = (
        await session.execute(
            select(AuditControl, Audit, Control)
            .join(
                Audit,
                and_(Audit.tenant_id == AuditControl.tenant_id, Audit.id == AuditControl.audit_id),
            )
            .join(
                Control,
                and_(
                    Control.tenant_id == AuditControl.tenant_id,
                    Control.id == AuditControl.control_id,
                ),
            )
            .where(*filters)
            .order_by(Audit.audit_code, Control.control_code, AuditControl.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(AuditControl).where(*filters))
    records = [
        ReportRecord(
            id=audit_control.id,
            code=f"{audit.audit_code} / {control.control_code}",
            title=control.title,
            status=audit_control.test_status,
            owner=None,
            due_date=audit.planned_end,
            detail=audit.title,
            href="/audits",
        )
        for audit_control, audit, control in rows
    ]
    return records, total


async def _drilldown_findings(
    session: AsyncSession, tenant_id: uuid.UUID, filter_name: str, today: date
) -> tuple[list[ReportRecord], int]:
    filters = [Finding.tenant_id == tenant_id]
    if filter_name == "open":
        filters.append(Finding.status != "closed")
    elif filter_name == "overdue":
        filters.extend((Finding.status != "closed", Finding.due_date < today))
    elif filter_name == "open_high_critical":
        filters.extend((Finding.status != "closed", Finding.severity.in_(("high", "critical"))))
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Finding, user.display_name, Audit.audit_code)
            .join(
                membership,
                and_(
                    membership.tenant_id == Finding.tenant_id,
                    membership.id == Finding.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .join(
                Audit,
                and_(Audit.tenant_id == Finding.tenant_id, Audit.id == Finding.audit_id),
            )
            .where(*filters)
            .order_by(Finding.finding_code, Finding.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(Finding).where(*filters))
    records = [
        ReportRecord(
            id=finding.id,
            code=finding.finding_code,
            title=finding.title,
            status=finding.status,
            owner=owner_name,
            due_date=finding.due_date,
            detail=f"Severity: {finding.severity} · Audit: {audit_code}",
            href="/audits",
        )
        for finding, owner_name, audit_code in rows
    ]
    return records, total


async def _drilldown_actions(
    session: AsyncSession, tenant_id: uuid.UUID, filter_name: str, today: date, window_end: date
) -> tuple[list[ReportRecord], int]:
    filters = [Action.tenant_id == tenant_id]
    if filter_name == "open":
        filters.append(Action.status.notin_(_TERMINAL_ACTION_STATUSES))
    elif filter_name == "overdue":
        filters.extend((Action.status.notin_(_TERMINAL_ACTION_STATUSES), Action.due_date < today))
    elif filter_name == "due_soon":
        filters.extend(
            (
                Action.status.notin_(_TERMINAL_ACTION_STATUSES),
                Action.due_date >= today,
                Action.due_date <= window_end,
            )
        )
    elif filter_name == "completed":
        filters.append(Action.status == "completed")
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Action, user.display_name)
            .join(
                membership,
                and_(
                    membership.tenant_id == Action.tenant_id,
                    membership.id == Action.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .where(*filters)
            .order_by(Action.due_date, Action.action_code, Action.id)
            .limit(_DRILLDOWN_LIMIT)
        )
    ).all()
    total = await _count(session, select(func.count()).select_from(Action).where(*filters))
    records = [
        ReportRecord(
            id=action.id,
            code=action.action_code,
            title=action.title,
            status=action.status,
            owner=owner_name,
            due_date=action.due_date,
            detail=f"{action.priority} · {action.progress_percent}%",
            href="/actions",
        )
        for action, owner_name in rows
    ]
    return records, total


async def get_drilldown(
    session: AsyncSession,
    context: TenantContext,
    *,
    category: ReportCategory,
    filter_name: str,
    window_days: int = 30,
) -> DrilldownRead:
    context.require(PermissionCode.REPORT_READ)
    category_value = category.value if isinstance(category, ReportCategory) else str(category)
    allowed = _DRILLDOWN_FILTERS.get(category_value)
    if allowed is None or filter_name not in allowed:
        raise AppError(422, "validation_error", "The selected report filter is not available.")
    tenant_id = context.organization_id
    now = datetime.now(UTC)
    today = now.date()
    window_end = today + timedelta(days=window_days)

    if category_value == "controls":
        records, total = await _drilldown_controls(
            session, tenant_id, filter_name, today, window_end
        )
    elif category_value == "risks":
        if filter_name == "overdue_treatments":
            records, total = await _drilldown_risk_treatments(session, tenant_id, today)
        else:
            records, total = await _drilldown_risks(session, tenant_id, filter_name)
    elif category_value == "evidence":
        records, total = await _drilldown_evidence(
            session, tenant_id, filter_name, today, window_end
        )
    elif category_value == "documents":
        records, total = await _drilldown_documents(
            session, tenant_id, filter_name, today, window_end
        )
    elif category_value == "audits":
        records, total = await _drilldown_audits(session, tenant_id, filter_name)
    elif category_value == "audit_controls":
        records, total = await _drilldown_audit_controls(session, tenant_id, filter_name)
    elif category_value == "findings":
        records, total = await _drilldown_findings(session, tenant_id, filter_name, today)
    else:
        records, total = await _drilldown_actions(
            session, tenant_id, filter_name, today, window_end
        )
    return DrilldownRead(
        category=ReportCategory(category_value),
        filter=filter_name,
        generated_at=now,
        total=total,
        items=records,
    )


def _metric_definition(
    key: str, label: str, category: str, formula: str, notes: str, source: str
) -> MetricDefinition:
    return MetricDefinition(
        key=key, label=label, category=category, formula=formula, notes=notes, source=source
    )


async def get_metric_definitions(context: TenantContext) -> list[MetricDefinition]:
    context.require(PermissionCode.REPORT_READ)
    control_source = "Controls register"
    risk_source = "Risk register and risk treatments"
    evidence_source = "Evidence register"
    document_source = "Controlled document register"
    audit_source = "Audits, audit controls, findings and corrective actions"
    return [
        _metric_definition(
            "controls_total",
            "Total controls",
            "controls",
            "Count of all controls in the organization.",
            "Empty register shows 0.",
            control_source,
        ),
        _metric_definition(
            "controls_implemented",
            "Implemented controls",
            "controls",
            "Count of controls with implementation status implemented.",
            "Unknown and Not Assessed controls are never counted as compliant.",
            control_source,
        ),
        _metric_definition(
            "controls_not_assessed",
            "Not assessed controls",
            "controls",
            "Count of controls with implementation status not_assessed.",
            "Shown separately and never counted as compliant or implemented.",
            control_source,
        ),
        _metric_definition(
            "controls_needs_improvement",
            "Controls needing improvement",
            "controls",
            "Count of controls with implementation status needs_improvement.",
            "These controls are not counted as compliant.",
            control_source,
        ),
        _metric_definition(
            "control_implementation_rate",
            "Control implementation rate",
            "controls",
            "Implemented controls ÷ total controls × 100.",
            "Not assessed and not applicable controls stay in the denominator and are never "
            "counted as compliant. Shows no rate when there are no controls.",
            control_source,
        ),
        _metric_definition(
            "control_assessment_coverage",
            "Control assessment coverage",
            "controls",
            "Controls that are not not_assessed ÷ total controls × 100.",
            "Measures how many controls have any assessed status.",
            control_source,
        ),
        _metric_definition(
            "controls_overdue_reviews",
            "Overdue control reviews",
            "controls",
            "Controls with review date before today, excluding not_applicable controls.",
            "Not applicable controls are not scheduled for review.",
            control_source,
        ),
        _metric_definition(
            "controls_upcoming_reviews",
            "Upcoming control reviews",
            "controls",
            "Controls with review date from today through the end of the selected window, "
            "excluding not_applicable controls.",
            "Uses the selected 7 to 90 day window.",
            control_source,
        ),
        _metric_definition(
            "risks_total",
            "Total risks",
            "risks",
            "Count of all risks in the organization.",
            "Empty register shows 0.",
            risk_source,
        ),
        _metric_definition(
            "risks_open",
            "Open risks",
            "risks",
            "Risks whose status is not closed.",
            "Accepted risks stay open until they are closed.",
            risk_source,
        ),
        _metric_definition(
            "risks_high_residual",
            "High residual risks",
            "risks",
            "Risks with residual score of 15 or more on the 1-25 likelihood × impact scale.",
            "Unscored residual risks are not counted here; they are reported separately.",
            risk_source,
        ),
        _metric_definition(
            "risks_unscored_residual",
            "Unscored residual risks",
            "risks",
            "Risks with no residual likelihood and impact score.",
            "Unknown residual scores are never counted as low risk.",
            risk_source,
        ),
        _metric_definition(
            "risk_treatments_overdue",
            "Overdue risk treatments",
            "risks",
            "Planned or in-progress treatments with target date before today.",
            "Completed and cancelled treatments are excluded.",
            risk_source,
        ),
        _metric_definition(
            "evidence_total",
            "Evidence items",
            "evidence",
            "Count of all evidence items.",
            "Empty register shows 0.",
            evidence_source,
        ),
        _metric_definition(
            "evidence_overdue_reviews",
            "Overdue evidence reviews",
            "evidence",
            "Evidence with review due date before today, excluding archived items.",
            "Archived evidence is not scheduled for review.",
            evidence_source,
        ),
        _metric_definition(
            "evidence_upcoming_reviews",
            "Upcoming evidence reviews",
            "evidence",
            "Evidence with review due date from today through the selected window, excluding "
            "archived items.",
            "Uses the selected 7 to 90 day window.",
            evidence_source,
        ),
        _metric_definition(
            "documents_total",
            "Controlled documents",
            "documents",
            "Count of all controlled documents.",
            "Empty register shows 0.",
            document_source,
        ),
        _metric_definition(
            "documents_overdue_reviews",
            "Overdue document reviews",
            "documents",
            "Documents with review due date before today, excluding retired documents.",
            "Retired documents are not scheduled for review.",
            document_source,
        ),
        _metric_definition(
            "documents_upcoming_reviews",
            "Upcoming document reviews",
            "documents",
            "Documents with review due date from today through the selected window, excluding "
            "retired documents.",
            "Uses the selected 7 to 90 day window.",
            document_source,
        ),
        _metric_definition(
            "audits_total",
            "Audits",
            "audits",
            "Count of all audit plans.",
            "Empty register shows 0.",
            audit_source,
        ),
        _metric_definition(
            "audit_controls_total",
            "Audit controls",
            "audits",
            "Count of controls in audit scope across all audits.",
            "Each audit-control link is counted once.",
            audit_source,
        ),
        _metric_definition(
            "audit_controls_passed",
            "Passed audit controls",
            "audits",
            "Audit-control links whose derived test status is passed.",
            "Not tested controls are never counted as passed or compliant.",
            audit_source,
        ),
        _metric_definition(
            "audit_controls_failed",
            "Failed audit controls",
            "audits",
            "Audit-control links whose derived test status is failed.",
            "Failed controls drive follow-up findings and actions.",
            audit_source,
        ),
        _metric_definition(
            "audit_controls_not_tested",
            "Not tested audit controls",
            "audits",
            "Audit-control links whose derived test status is not_tested.",
            "Not tested controls are never counted as compliant.",
            audit_source,
        ),
        _metric_definition(
            "audit_test_pass_rate",
            "Audit test pass rate",
            "audits",
            "Passed audit controls ÷ (passed + failed audit controls) × 100.",
            "Not tested, in-progress and not-applicable controls are excluded from the "
            "denominator. Shows no rate when no control has passed or failed.",
            audit_source,
        ),
        _metric_definition(
            "findings_total",
            "Total findings",
            "audits",
            "Count of all findings.",
            "Closed findings remain in the total.",
            audit_source,
        ),
        _metric_definition(
            "findings_open",
            "Open findings",
            "audits",
            "Findings whose status is not closed.",
            "Open includes open, in_progress and ready_for_closure.",
            audit_source,
        ),
        _metric_definition(
            "findings_overdue",
            "Overdue findings",
            "audits",
            "Open findings with due date before today.",
            "Closed findings are excluded.",
            audit_source,
        ),
        _metric_definition(
            "findings_open_high_critical",
            "High or critical open findings",
            "audits",
            "Open findings with severity high or critical.",
            "Use the findings drill-down for the list behind this value.",
            audit_source,
        ),
        _metric_definition(
            "actions_total",
            "Total corrective actions",
            "audits",
            "Count of all corrective actions.",
            "Completed and cancelled actions remain in the total.",
            audit_source,
        ),
        _metric_definition(
            "actions_open",
            "Open corrective actions",
            "audits",
            "Actions whose status is not completed or cancelled.",
            "Open includes open, in_progress and blocked.",
            audit_source,
        ),
        _metric_definition(
            "actions_overdue",
            "Overdue corrective actions",
            "audits",
            "Open actions with due date before today.",
            "Completed and cancelled actions are excluded.",
            audit_source,
        ),
        _metric_definition(
            "actions_due_soon",
            "Corrective actions due soon",
            "audits",
            "Open actions with due date from today through the selected window.",
            "Uses the selected 7 to 90 day window.",
            audit_source,
        ),
    ]


def _csv_cell(value: object) -> str:
    text_value = "" if value is None else str(value)
    stripped = text_value.lstrip(" \t\r\n")
    if text_value.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@")):
        return f"'{text_value}"
    return text_value


async def _export_controls(
    session: AsyncSession, writer: Any, tenant_id: uuid.UUID, today: date
) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Control, user.display_name)
            .outerjoin(
                membership,
                and_(
                    membership.tenant_id == Control.tenant_id,
                    membership.id == Control.owner_membership_id,
                ),
            )
            .outerjoin(user, user.id == membership.user_id)
            .where(Control.tenant_id == tenant_id)
            .order_by(Control.control_code, Control.id)
        )
    ).all()
    writer.writerow(
        [
            "Control code",
            "Title",
            "Implementation status",
            "Domain",
            "Owner",
            "Review date",
            "Review overdue",
        ]
    )
    for control, owner_name in rows:
        overdue = (
            "yes"
            if control.review_date is not None
            and control.review_date < today
            and control.implementation_status != "not_applicable"
            else "no"
        )
        writer.writerow(
            [
                _csv_cell(control.control_code),
                _csv_cell(control.title),
                _csv_cell(control.implementation_status),
                _csv_cell(control.control_domain),
                _csv_cell(owner_name),
                _csv_cell(control.review_date.isoformat() if control.review_date else ""),
                overdue,
            ]
        )
    return len(rows)


async def _export_risks(session: AsyncSession, writer: Any, tenant_id: uuid.UUID) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Risk, RiskCategory.name, user.display_name)
            .join(
                RiskCategory,
                and_(RiskCategory.tenant_id == Risk.tenant_id, RiskCategory.id == Risk.category_id),
            )
            .outerjoin(
                membership,
                and_(
                    membership.tenant_id == Risk.tenant_id,
                    membership.id == Risk.owner_membership_id,
                ),
            )
            .outerjoin(user, user.id == membership.user_id)
            .where(Risk.tenant_id == tenant_id)
            .order_by(Risk.risk_code, Risk.id)
        )
    ).all()
    writer.writerow(
        [
            "Risk code",
            "Title",
            "Status",
            "Category",
            "Owner",
            "Inherent score",
            "Residual score",
            "Treatment option",
            "Next review date",
        ]
    )
    for risk, category_name, owner_name in rows:
        writer.writerow(
            [
                _csv_cell(risk.risk_code),
                _csv_cell(risk.title),
                _csv_cell(risk.status),
                _csv_cell(category_name),
                _csv_cell(owner_name),
                risk.inherent_score,
                risk.residual_score if risk.residual_score is not None else "",
                _csv_cell(risk.treatment_option),
                _csv_cell(risk.review_date.isoformat() if risk.review_date else ""),
            ]
        )
    return len(rows)


async def _export_evidence(session: AsyncSession, writer: Any, tenant_id: uuid.UUID) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(EvidenceItem, user.display_name, Control.control_code)
            .join(
                membership,
                and_(
                    membership.tenant_id == EvidenceItem.tenant_id,
                    membership.id == EvidenceItem.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .outerjoin(
                Control,
                and_(
                    Control.tenant_id == EvidenceItem.tenant_id,
                    Control.id == EvidenceItem.control_id,
                ),
            )
            .where(EvidenceItem.tenant_id == tenant_id)
            .order_by(EvidenceItem.title, EvidenceItem.id)
        )
    ).all()
    writer.writerow(
        [
            "Reference",
            "Title",
            "Status",
            "Owner",
            "Control",
            "Review due date",
            "Review state",
            "Updated at",
        ]
    )
    for item, owner_name, control_code in rows:
        review_state = compute_review_state(
            item.review_due_on, item.status, inactive_statuses=frozenset({"archived"})
        )
        writer.writerow(
            [
                f"EVD-{item.id.hex[:8].upper()}",
                _csv_cell(item.title),
                _csv_cell(item.status),
                _csv_cell(owner_name),
                _csv_cell(control_code),
                _csv_cell(item.review_due_on.isoformat() if item.review_due_on else ""),
                review_state,
                item.updated_at.isoformat(),
            ]
        )
    return len(rows)


async def _export_documents(session: AsyncSession, writer: Any, tenant_id: uuid.UUID) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Document, user.display_name)
            .join(
                membership,
                and_(
                    membership.tenant_id == Document.tenant_id,
                    membership.id == Document.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .where(Document.tenant_id == tenant_id)
            .order_by(Document.document_code, Document.id)
        )
    ).all()
    writer.writerow(
        [
            "Document code",
            "Title",
            "Type",
            "Status",
            "Owner",
            "Review due date",
            "Review state",
            "Updated at",
        ]
    )
    for document, owner_name in rows:
        review_state = compute_review_state(
            document.review_due_on, document.status, inactive_statuses=frozenset({"retired"})
        )
        writer.writerow(
            [
                _csv_cell(document.document_code),
                _csv_cell(document.title),
                _csv_cell(document.document_type),
                _csv_cell(document.status),
                _csv_cell(owner_name),
                _csv_cell(document.review_due_on.isoformat() if document.review_due_on else ""),
                review_state,
                document.updated_at.isoformat(),
            ]
        )
    return len(rows)


async def _export_audits(session: AsyncSession, writer: Any, tenant_id: uuid.UUID) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Audit, user.display_name)
            .join(
                membership,
                and_(
                    membership.tenant_id == Audit.tenant_id,
                    membership.id == Audit.lead_auditor_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .where(Audit.tenant_id == tenant_id)
            .order_by(Audit.audit_code, Audit.id)
        )
    ).all()
    audit_control_counts = dict(
        (
            await session.execute(
                select(AuditControl.audit_id, func.count())
                .where(AuditControl.tenant_id == tenant_id)
                .group_by(AuditControl.audit_id)
            )
        ).all()
    )
    test_counts = dict(
        (
            await session.execute(
                select(AuditTest.audit_id, func.count())
                .where(AuditTest.tenant_id == tenant_id)
                .group_by(AuditTest.audit_id)
            )
        ).all()
    )
    finding_counts = dict(
        (
            await session.execute(
                select(Finding.audit_id, func.count())
                .where(Finding.tenant_id == tenant_id)
                .group_by(Finding.audit_id)
            )
        ).all()
    )
    open_finding_counts = dict(
        (
            await session.execute(
                select(Finding.audit_id, func.count())
                .where(Finding.tenant_id == tenant_id, Finding.status != "closed")
                .group_by(Finding.audit_id)
            )
        ).all()
    )
    writer.writerow(
        [
            "Audit code",
            "Title",
            "Type",
            "Status",
            "Lead auditor",
            "Planned start",
            "Planned end",
            "Control count",
            "Test count",
            "Finding count",
            "Open finding count",
        ]
    )
    for audit, owner_name in rows:
        writer.writerow(
            [
                _csv_cell(audit.audit_code),
                _csv_cell(audit.title),
                _csv_cell(audit.audit_type),
                _csv_cell(audit.status),
                _csv_cell(owner_name),
                audit.planned_start.isoformat(),
                audit.planned_end.isoformat(),
                int(audit_control_counts.get(audit.id, 0)),
                int(test_counts.get(audit.id, 0)),
                int(finding_counts.get(audit.id, 0)),
                int(open_finding_counts.get(audit.id, 0)),
            ]
        )
    return len(rows)


async def _export_audit_controls(session: AsyncSession, writer: Any, tenant_id: uuid.UUID) -> int:
    rows = (
        await session.execute(
            select(AuditControl, Audit.audit_code, Control.control_code, Control.title)
            .join(
                Audit,
                and_(Audit.tenant_id == AuditControl.tenant_id, Audit.id == AuditControl.audit_id),
            )
            .join(
                Control,
                and_(
                    Control.tenant_id == AuditControl.tenant_id,
                    Control.id == AuditControl.control_id,
                ),
            )
            .where(AuditControl.tenant_id == tenant_id)
            .order_by(Audit.audit_code, Control.control_code, AuditControl.id)
        )
    ).all()
    writer.writerow(
        ["Audit code", "Control code", "Control title", "Test status", "Notes", "Updated at"]
    )
    for audit_control, audit_code, control_code, control_title in rows:
        writer.writerow(
            [
                _csv_cell(audit_code),
                _csv_cell(control_code),
                _csv_cell(control_title),
                _csv_cell(audit_control.test_status),
                _csv_cell(audit_control.notes),
                audit_control.updated_at.isoformat(),
            ]
        )
    return len(rows)


async def _export_findings(
    session: AsyncSession, writer: Any, tenant_id: uuid.UUID, today: date
) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Finding, user.display_name, Audit.audit_code, Control.control_code)
            .join(
                membership,
                and_(
                    membership.tenant_id == Finding.tenant_id,
                    membership.id == Finding.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .join(
                Audit,
                and_(Audit.tenant_id == Finding.tenant_id, Audit.id == Finding.audit_id),
            )
            .outerjoin(
                Control,
                and_(Control.tenant_id == Finding.tenant_id, Control.id == Finding.control_id),
            )
            .where(Finding.tenant_id == tenant_id)
            .order_by(Finding.finding_code, Finding.id)
        )
    ).all()
    open_action_counts = dict(
        (
            await session.execute(
                select(Action.finding_id, func.count())
                .where(
                    Action.tenant_id == tenant_id,
                    Action.finding_id.is_not(None),
                    Action.status.notin_(_TERMINAL_ACTION_STATUSES),
                )
                .group_by(Action.finding_id)
            )
        ).all()
    )
    writer.writerow(
        [
            "Finding code",
            "Audit code",
            "Control code",
            "Title",
            "Severity",
            "Status",
            "Owner",
            "Due date",
            "Overdue",
            "Open actions",
        ]
    )
    for finding, owner_name, audit_code, control_code in rows:
        overdue = "yes" if finding.status != "closed" and finding.due_date < today else "no"
        writer.writerow(
            [
                _csv_cell(finding.finding_code),
                _csv_cell(audit_code),
                _csv_cell(control_code),
                _csv_cell(finding.title),
                _csv_cell(finding.severity),
                _csv_cell(finding.status),
                _csv_cell(owner_name),
                finding.due_date.isoformat(),
                overdue,
                int(open_action_counts.get(finding.id, 0)),
            ]
        )
    return len(rows)


async def _export_actions(
    session: AsyncSession, writer: Any, tenant_id: uuid.UUID, today: date
) -> int:
    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(Action, user.display_name, Finding.finding_code)
            .join(
                membership,
                and_(
                    membership.tenant_id == Action.tenant_id,
                    membership.id == Action.owner_membership_id,
                ),
            )
            .join(user, user.id == membership.user_id)
            .outerjoin(
                Finding,
                and_(Finding.tenant_id == Action.tenant_id, Finding.id == Action.finding_id),
            )
            .where(Action.tenant_id == tenant_id)
            .order_by(Action.due_date, Action.action_code, Action.id)
        )
    ).all()
    writer.writerow(
        [
            "Action code",
            "Title",
            "Source",
            "Source finding",
            "Owner",
            "Priority",
            "Status",
            "Progress %",
            "Due date",
            "Due state",
        ]
    )
    for action, owner_name, finding_code in rows:
        writer.writerow(
            [
                _csv_cell(action.action_code),
                _csv_cell(action.title),
                _csv_cell(action.source_type),
                _csv_cell(finding_code),
                _csv_cell(owner_name),
                _csv_cell(action.priority),
                _csv_cell(action.status),
                action.progress_percent,
                action.due_date.isoformat(),
                compute_review_state(
                    action.due_date,
                    action.status,
                    inactive_statuses=frozenset(_TERMINAL_ACTION_STATUSES),
                    today=today,
                ),
            ]
        )
    return len(rows)


async def export_report_csv(
    session: AsyncSession,
    context: TenantContext,
    *,
    report_name: ReportExportName,
) -> str:
    context.require(PermissionCode.REPORT_READ)
    context.require(PermissionCode.REPORT_EXPORT)
    name = report_name.value if isinstance(report_name, ReportExportName) else str(report_name)
    tenant_id = context.organization_id
    today = datetime.now(UTC).date()
    output = io.StringIO()
    writer = csv.writer(output)

    if name == "controls":
        row_count = await _export_controls(session, writer, tenant_id, today)
    elif name == "risks":
        row_count = await _export_risks(session, writer, tenant_id)
    elif name == "evidence":
        row_count = await _export_evidence(session, writer, tenant_id)
    elif name == "documents":
        row_count = await _export_documents(session, writer, tenant_id)
    elif name == "audits":
        row_count = await _export_audits(session, writer, tenant_id)
    elif name == "audit_controls":
        row_count = await _export_audit_controls(session, writer, tenant_id)
    elif name == "findings":
        row_count = await _export_findings(session, writer, tenant_id, today)
    elif name == "actions":
        row_count = await _export_actions(session, writer, tenant_id, today)
    else:
        raise AppError(422, "validation_error", "The selected report is not available.")

    await record_audit_event(
        session,
        context=context,
        action=AuditAction.REPORT_EXPORTED,
        entity_type="report",
        entity_id=None,
        metadata={"report": name, "row_count": row_count},
    )
    await session.commit()
    return output.getvalue()
