"""Reporting CSV export services."""

import csv
import io
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.review_state import compute_review_state
from app.core.tenant_context import TenantContext
from app.modules.audits.models import Action, Audit, AuditControl, AuditTest, Finding
from app.modules.documents.models import Document
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control
from app.modules.reporting.schemas import DashboardRead, ReportExportName
from app.modules.reporting.shared import _TERMINAL_ACTION_STATUSES
from app.modules.risks.models import Risk, RiskCategory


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


def export_dashboard_summary_csv(dashboard: DashboardRead) -> str:
    """Render the dashboard summary as a flat CSV for scheduled exports."""

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Section", "Metric", "Value"])

    def percent(value: float | None) -> str:
        return "n/a" if value is None else f"{value:g}%"

    def add_row(section: str, metric: str, value: object) -> None:
        writer.writerow([_csv_cell(section), _csv_cell(metric), _csv_cell(value)])

    controls = dashboard.controls
    risks = dashboard.risks
    evidence = dashboard.evidence
    documents = dashboard.documents
    audits = dashboard.audits
    approvals = dashboard.approvals
    soa = dashboard.soa
    remediation = dashboard.remediation
    add_row("Summary", "Controls total", controls.total)
    add_row("Summary", "Controls implemented", controls.implemented)
    add_row("Summary", "Controls not assessed", controls.not_assessed)
    add_row("Summary", "Control implementation rate", percent(controls.implementation_rate_percent))
    add_row("Summary", "Control assessment coverage", percent(controls.assessment_coverage_percent))
    add_row("Summary", "Controls overdue reviews", controls.overdue_reviews)
    add_row("Summary", "Risks total", risks.total)
    add_row("Summary", "Risks open", risks.open)
    add_row("Summary", "Risks high residual", risks.high_residual)
    add_row("Summary", "Risks unscored residual", risks.unscored_residual)
    add_row("Summary", "Risk treatments overdue", risks.overdue_treatments)
    add_row("Summary", "Evidence total", evidence.total)
    add_row("Summary", "Evidence overdue reviews", evidence.overdue_reviews)
    add_row("Summary", "Documents total", documents.total)
    add_row("Summary", "Documents overdue reviews", documents.overdue_reviews)
    add_row("Summary", "Audits total", audits.total)
    add_row("Summary", "Audit test pass rate", percent(audits.test_pass_rate_percent))
    add_row("Summary", "Findings open", audits.open_findings)
    add_row("Summary", "Findings overdue", audits.overdue_findings)
    add_row("Summary", "Actions total", audits.actions_total)
    add_row("Summary", "Actions open", audits.open_actions)
    add_row("Summary", "Actions overdue", audits.overdue_actions)
    add_row("Summary", "Actions due soon", audits.due_soon_actions)
    add_row("Summary", "Approvals pending", approvals.total_pending)
    add_row("Summary", "Audit plans awaiting approval", approvals.audit_plans_pending)
    add_row("Summary", "Action closures awaiting approval", approvals.action_closures_pending)
    add_row("Summary", "Risk acceptances pending", approvals.risk_acceptances_pending)
    add_row("Summary", "SoA entries total", soa.total)
    add_row("Summary", "SoA applicable", soa.applicable)
    add_row("Summary", "SoA not applicable", soa.not_applicable)
    add_row("Summary", "SoA not assessed", soa.not_assessed)
    add_row("Summary", "SoA approved", soa.approved)
    add_row("Summary", "SoA approval rate", percent(soa.approval_rate_percent))
    add_row("Summary", "Remediation escalations total", remediation.total)
    add_row("Summary", "Remediation escalations open", remediation.open)
    add_row("Summary", "Remediation escalations overdue", remediation.overdue_open)
    add_row("Summary", "Remediation escalations resolved", remediation.resolved)

    for area, counts in (
        ("Controls", controls.by_status),
        ("Risks", risks.by_status),
        ("Evidence", evidence.by_status),
        ("Documents", documents.by_status),
        ("Audits", audits.by_status),
        ("Actions", audits.actions_by_status),
        ("Open findings", audits.open_findings_by_severity),
    ):
        for status, count in counts.items():
            add_row(f"{area} status", status, count)

    for list_name, items in (
        ("Overdue item", dashboard.overdue_items),
        ("Upcoming item", dashboard.upcoming_items),
    ):
        for item in items:
            add_row(
                list_name,
                f"{item.kind}:{item.code}",
                f"{item.title} ({item.status}, due {item.due_date or 'n/a'})",
            )
    return output.getvalue()


async def export_report_csv(
    session: AsyncSession,
    context: TenantContext,
    *,
    report_name: ReportExportName,
    commit: bool = True,
    record_audit: bool = True,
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

    if record_audit:
        await record_audit_event(
            session,
            context=context,
            action=AuditAction.REPORT_EXPORTED,
            entity_type="report",
            entity_id=None,
            metadata={"report": name, "row_count": row_count},
        )
    if commit:
        await session.commit()
    return output.getvalue()
