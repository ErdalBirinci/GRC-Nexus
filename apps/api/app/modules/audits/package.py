"""Audit package export: one ZIP archive with a PDF summary, CSV data and a manifest."""

import csv
import io
import json
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit import AuditAction, record_audit_event
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.audits import service
from app.modules.audits.models import Action
from app.modules.audits.schemas import ActionRead, AuditDetailRead
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import OrganizationMembership, User
from app.modules.isms.models import Control
from app.modules.reporting.pdf import SimplePdfWriter, _DashboardLayout

PACKAGE_GENERATOR = "grc-nexus-audit-package"
DATA_CLASSIFICATION = "synthetic-demo"


@dataclass(frozen=True)
class EvidenceRow:
    id: uuid.UUID
    title: str
    status: str
    control_code: str
    owner: str
    collected_on: date | None
    review_due_on: date | None
    source: str
    linked_to: tuple[str, ...]


def _csv_cell(value: object) -> str:
    text_value = "" if value is None else str(value)
    stripped = text_value.lstrip(" \t\r\n")
    if text_value.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@")):
        return f"'{text_value}"
    return text_value


def _csv_bytes(headers: list[str], rows: list[list[object]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_csv_cell(value) for value in row])
    return buffer.getvalue().encode("utf-8")


def _fmt_date(value: date | None) -> str:
    return "-" if value is None else value.isoformat()


def _fmt_datetime(value: datetime | None) -> str:
    if value is None:
        return "-"
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return aware.strftime("%Y-%m-%d %H:%M UTC")


def _enum_value(value: object) -> str:
    return str(getattr(value, "value", value))


async def _load_evidence_rows(
    session: AsyncSession,
    detail: AuditDetailRead,
    actions: list[ActionRead],
) -> list[EvidenceRow]:
    linked_to: dict[uuid.UUID, set[str]] = {}
    for test in detail.tests:
        if test.evidence is not None:
            linked_to.setdefault(test.evidence.id, set()).add(
                f"Audit test ({test.control.control_code})"
            )
    for action in actions:
        for link in action.evidence_links:
            linked_to.setdefault(link.evidence.id, set()).add(f"Action {action.action_code}")
    if not linked_to:
        return []

    membership = aliased(OrganizationMembership)
    user = aliased(User)
    rows = (
        await session.execute(
            select(EvidenceItem, Control.control_code, user.display_name)
            .outerjoin(Control, Control.id == EvidenceItem.control_id)
            .outerjoin(
                membership,
                and_(
                    membership.tenant_id == EvidenceItem.tenant_id,
                    membership.id == EvidenceItem.owner_membership_id,
                ),
            )
            .outerjoin(user, user.id == membership.user_id)
            .where(EvidenceItem.id.in_(list(linked_to)))
            .order_by(EvidenceItem.title, EvidenceItem.id)
        )
    ).all()
    return [
        EvidenceRow(
            id=evidence.id,
            title=evidence.title,
            status=evidence.status,
            control_code=control_code or "-",
            owner=owner_name or "-",
            collected_on=evidence.collected_on,
            review_due_on=evidence.review_due_on,
            source=evidence.source or "-",
            linked_to=tuple(sorted(linked_to.get(evidence.id, set()))),
        )
        for evidence, control_code, owner_name in rows
    ]


async def _load_actions(session: AsyncSession, detail: AuditDetailRead) -> list[ActionRead]:
    finding_ids = [finding.id for finding in detail.findings]
    if not finding_ids:
        return []
    actions = list(
        await session.scalars(
            select(Action)
            .where(Action.finding_id.in_(finding_ids))
            .order_by(Action.action_code, Action.id)
        )
    )
    return await service._action_reads(session, actions)


def _render_pdf(
    detail: AuditDetailRead,
    actions: list[ActionRead],
    evidence_rows: list[EvidenceRow],
    *,
    organization_name: str,
    generated_by: str,
    generated_at: datetime,
) -> bytes:
    writer = SimplePdfWriter(title="GRC Nexus Audit Package")
    layout = _DashboardLayout(writer)

    result_counts: dict[str, int] = {}
    for test in detail.tests:
        key = _enum_value(test.result)
        result_counts[key] = result_counts.get(key, 0) + 1
    open_findings = len([item for item in detail.findings if _enum_value(item.status) != "closed"])
    open_actions = len(
        [
            action
            for action in actions
            if _enum_value(action.status) not in {"completed", "cancelled"}
        ]
    )

    layout.title("GRC Nexus Audit Package")
    layout.meta("Organization", organization_name)
    layout.meta("Audit", f"{detail.audit_code} - {detail.title}")
    layout.meta("Audit type", _enum_value(detail.audit_type))
    layout.meta("Status", _enum_value(detail.status))
    layout.meta("Approval status", _enum_value(detail.approval_status))
    layout.meta("Lead auditor", detail.lead_auditor.display_name)
    layout.meta(
        "Planned window",
        f"{detail.planned_start.isoformat()} to {detail.planned_end.isoformat()}",
    )
    layout.meta("Generated at", _fmt_datetime(generated_at))
    layout.meta("Generated by", generated_by)
    layout.note("Synthetic demo data only. Not approved for production use.")

    layout.heading("Scope and criteria")
    layout.note(f"Scope: {detail.scope}")
    layout.note(f"Criteria: {detail.criteria}")

    layout.heading("Summary")
    layout.table(
        ["Area", "Count"],
        [
            ["Controls in scope", str(len(detail.controls))],
            ["Control tests", str(len(detail.tests))],
            ["Passed tests", str(result_counts.get("pass", 0))],
            ["Failed tests", str(result_counts.get("fail", 0))],
            ["Partial tests", str(result_counts.get("partial", 0))],
            ["Findings", str(len(detail.findings))],
            ["Open findings", str(open_findings)],
            ["Corrective actions", str(len(actions))],
            ["Open actions", str(open_actions)],
            ["Linked evidence", str(len(evidence_rows))],
        ],
        [3.0, 1.0],
    )

    layout.heading("Controls in scope")
    layout.table(
        ["Control", "Title", "Domain", "Implementation status", "Test status"],
        [
            [
                item.control.control_code,
                item.control.title,
                item.control.control_domain or "-",
                item.control.implementation_status,
                _enum_value(item.test_status),
            ]
            for item in detail.controls
        ]
        or [["-", "No controls in scope", "-", "-", "-"]],
        [1.0, 2.6, 1.2, 1.3, 1.0],
    )

    layout.heading("Control tests")
    layout.table(
        ["Control", "Objective", "Procedure", "Result", "Tested by", "Tested at", "Evidence"],
        [
            [
                test.control.control_code,
                test.test_objective,
                test.test_procedure,
                _enum_value(test.result),
                test.tested_by.display_name if test.tested_by is not None else "-",
                _fmt_datetime(test.tested_at),
                test.evidence.title if test.evidence is not None else "-",
            ]
            for test in detail.tests
        ]
        or [["-", "No control tests recorded", "-", "-", "-", "-", "-"]],
        [1.0, 1.7, 1.9, 0.8, 1.2, 1.1, 1.1],
    )

    layout.heading("Findings")
    layout.table(
        ["Code", "Title", "Severity", "Status", "Owner", "Due date", "Control"],
        [
            [
                finding.finding_code,
                finding.title,
                _enum_value(finding.severity),
                _enum_value(finding.status),
                finding.owner.display_name,
                _fmt_date(finding.due_date),
                finding.control.control_code if finding.control is not None else "-",
            ]
            for finding in detail.findings
        ]
        or [["-", "No findings recorded", "-", "-", "-", "-", "-"]],
        [1.1, 2.2, 0.9, 1.0, 1.2, 0.9, 0.9],
    )

    layout.heading("Corrective actions")
    layout.table(
        ["Code", "Title", "Finding", "Status", "Priority", "Progress", "Owner", "Due date"],
        [
            [
                action.action_code,
                action.title,
                action.finding.finding_code if action.finding is not None else "-",
                _enum_value(action.status),
                _enum_value(action.priority),
                f"{action.progress_percent}%",
                action.owner.display_name,
                _fmt_date(action.due_date),
            ]
            for action in actions
        ]
        or [["-", "No corrective actions recorded", "-", "-", "-", "-", "-", "-"]],
        [1.1, 2.0, 0.9, 1.0, 0.8, 0.7, 1.1, 0.9],
    )

    layout.heading("Linked evidence")
    layout.table(
        ["Title", "Status", "Control", "Owner", "Collected on", "Review due", "Linked to"],
        [
            [
                row.title,
                row.status,
                row.control_code,
                row.owner,
                _fmt_date(row.collected_on),
                _fmt_date(row.review_due_on),
                ", ".join(row.linked_to),
            ]
            for row in evidence_rows
        ]
        or [["-", "No linked evidence", "-", "-", "-", "-", "-"]],
        [1.9, 0.8, 0.9, 1.2, 0.9, 0.9, 1.6],
    )

    return writer.to_bytes()


def _render_findings_csv(detail: AuditDetailRead) -> bytes:
    headers = [
        "Finding code",
        "Title",
        "Severity",
        "Status",
        "Control code",
        "Owner",
        "Owner email",
        "Due date",
        "Description",
        "Root cause",
        "Closure notes",
        "Closed by",
        "Closed at",
        "Created at",
    ]
    rows: list[list[object]] = [
        [
            finding.finding_code,
            finding.title,
            _enum_value(finding.severity),
            _enum_value(finding.status),
            finding.control.control_code if finding.control is not None else "",
            finding.owner.display_name,
            finding.owner.email,
            _fmt_date(finding.due_date),
            finding.description,
            finding.root_cause or "",
            finding.closure_notes or "",
            finding.closed_by.display_name if finding.closed_by is not None else "",
            _fmt_datetime(finding.closed_at),
            _fmt_datetime(finding.created_at),
        ]
        for finding in detail.findings
    ]
    return _csv_bytes(headers, rows)


def _render_actions_csv(actions: list[ActionRead]) -> bytes:
    headers = [
        "Action code",
        "Title",
        "Finding code",
        "Status",
        "Priority",
        "Progress percent",
        "Owner",
        "Owner email",
        "Due date",
        "Completed at",
        "Closure requested by",
        "Closure decided by",
        "Closure decided at",
        "Description",
    ]
    rows: list[list[object]] = [
        [
            action.action_code,
            action.title,
            action.finding.finding_code if action.finding is not None else "",
            _enum_value(action.status),
            _enum_value(action.priority),
            action.progress_percent,
            action.owner.display_name,
            action.owner.email,
            _fmt_date(action.due_date),
            _fmt_datetime(action.completed_at),
            (
                action.closure_requested_by.display_name
                if action.closure_requested_by is not None
                else ""
            ),
            (
                action.closure_decided_by.display_name
                if action.closure_decided_by is not None
                else ""
            ),
            _fmt_datetime(action.closure_decided_at),
            action.description,
        ]
        for action in actions
    ]
    return _csv_bytes(headers, rows)


def _render_evidence_csv(evidence_rows: list[EvidenceRow]) -> bytes:
    headers = [
        "Evidence ID",
        "Title",
        "Status",
        "Control code",
        "Owner",
        "Collected on",
        "Review due on",
        "Source",
        "Linked to",
    ]
    rows: list[list[object]] = [
        [
            str(row.id),
            row.title,
            row.status,
            row.control_code,
            row.owner,
            _fmt_date(row.collected_on),
            _fmt_date(row.review_due_on),
            row.source,
            "; ".join(row.linked_to),
        ]
        for row in evidence_rows
    ]
    return _csv_bytes(headers, rows)


def build_package_archive(
    detail: AuditDetailRead,
    actions: list[ActionRead],
    evidence_rows: list[EvidenceRow],
    *,
    organization_id: uuid.UUID,
    organization_name: str,
    generated_by: str,
    generated_at: datetime,
) -> tuple[bytes, dict[str, int]]:
    counts = {
        "controls": len(detail.controls),
        "tests": len(detail.tests),
        "findings": len(detail.findings),
        "actions": len(actions),
        "evidence": len(evidence_rows),
    }
    files = [
        "audit-summary.pdf",
        "findings.csv",
        "actions.csv",
        "evidence.csv",
        "manifest.json",
    ]
    manifest = {
        "schema_version": 1,
        "generator": PACKAGE_GENERATOR,
        "data_classification": DATA_CLASSIFICATION,
        "generated_at": generated_at.astimezone(UTC).isoformat(timespec="seconds"),
        "generated_by": generated_by,
        "organization_id": str(organization_id),
        "organization_name": organization_name,
        "audit": {
            "id": str(detail.id),
            "audit_code": detail.audit_code,
            "title": detail.title,
            "audit_type": _enum_value(detail.audit_type),
            "status": _enum_value(detail.status),
            "approval_status": _enum_value(detail.approval_status),
        },
        "counts": counts,
        "files": files,
    }
    pdf_bytes = _render_pdf(
        detail,
        actions,
        evidence_rows,
        organization_name=organization_name,
        generated_by=generated_by,
        generated_at=generated_at,
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("audit-summary.pdf", pdf_bytes)
        archive.writestr("findings.csv", _render_findings_csv(detail))
        archive.writestr("actions.csv", _render_actions_csv(actions))
        archive.writestr("evidence.csv", _render_evidence_csv(evidence_rows))
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"),
        )
    return buffer.getvalue(), counts


async def export_audit_package(
    session: AsyncSession, context: TenantContext, audit_id: uuid.UUID
) -> tuple[str, bytes]:
    """Build the audit package for one audit and record the export."""

    context.require(PermissionCode.AUDIT_PROGRAM_READ)
    context.require(PermissionCode.REPORT_EXPORT)
    audit = await service._get_audit(session, audit_id)
    detail = await service._audit_detail(session, audit)
    actions = await _load_actions(session, detail)
    evidence_rows = await _load_evidence_rows(session, detail, actions)
    generated_at = datetime.now(UTC)
    content, counts = build_package_archive(
        detail,
        actions,
        evidence_rows,
        organization_id=context.organization_id,
        organization_name=context.organization_name,
        generated_by=context.user.display_name,
        generated_at=generated_at,
    )
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.REPORT_EXPORTED,
        entity_type="audit",
        entity_id=audit.id,
        metadata={
            "report": "audit_package",
            "report_format": "zip",
            "audit_code": audit.audit_code,
            **counts,
        },
    )
    await session.commit()
    filename = f"grc-nexus-audit-{audit.audit_code}-package-synthetic-demo.zip"
    return filename, content
