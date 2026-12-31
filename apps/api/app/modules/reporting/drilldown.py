"""Executive dashboard drill-down service."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.review_state import compute_review_state
from app.core.tenant_context import TenantContext
from app.modules.audits.models import Action, Audit, AuditControl, Finding
from app.modules.documents.models import Document
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control
from app.modules.reporting.schemas import DrilldownRead, ReportCategory, ReportRecord
from app.modules.reporting.shared import (
    _ACTIVE_RISK_TREATMENT_STATUSES,
    _HIGH_RESIDUAL_THRESHOLD,
    _TERMINAL_ACTION_STATUSES,
    _count,
)
from app.modules.risks.models import Risk, RiskTreatment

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
    "audits": (
        "all",
        "planned",
        "pending_approval",
        "in_progress",
        "completed",
        "cancelled",
    ),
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
    "actions": ("all", "open", "overdue", "due_soon", "pending_closure", "completed"),
}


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
    if filter_name == "pending_approval":
        filters.extend((Audit.status == "planned", Audit.approval_status == "pending"))
    elif filter_name != "all":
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
    elif filter_name == "pending_closure":
        filters.append(Action.status == "pending_approval")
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
