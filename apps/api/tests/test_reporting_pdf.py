"""Unit tests for the dependency-free reporting PDF writer and PDF export."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.modules.reporting.exports import export_dashboard_summary_csv
from app.modules.reporting.pdf import (
    SimplePdfWriter,
    dashboard_row_count,
    escape_pdf_text,
    render_dashboard_pdf,
)
from app.modules.reporting.schedules import count_csv_rows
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
    ReportScheduleCreate,
    ReportScheduleUpdate,
    RiskSummary,
    SoASummary,
)


def sample_dashboard(*, overdue_count: int = 1) -> DashboardRead:
    today = date(2026, 12, 26)
    overdue = [
        ReportItem(
            kind="action",
            id=uuid.uuid4(),
            code=f"ACT-{index:03d}",
            title=f"Overdue action {index} (owner)",
            status="open",
            due_date=today - timedelta(days=index + 1),
            owner="Synthetic Owner",
            detail="high · 0%",
            href="/actions",
            days_until_due=-(index + 1),
        )
        for index in range(overdue_count)
    ]
    return DashboardRead(
        generated_at=datetime(2026, 12, 26, 12, 0, tzinfo=UTC),
        as_of_date=today,
        window_days=30,
        controls=ControlSummary(
            total=4,
            by_status={
                "not_assessed": 1,
                "planned": 0,
                "in_progress": 1,
                "implemented": 2,
                "not_applicable": 0,
                "needs_improvement": 0,
            },
            implemented=2,
            not_assessed=1,
            needs_improvement=0,
            assessment_coverage_percent=75.0,
            implementation_rate_percent=50.0,
            overdue_reviews=1,
            upcoming_reviews=2,
        ),
        risks=RiskSummary(
            total=3,
            open=2,
            by_status={
                "identified": 1,
                "assessing": 0,
                "treatment_planned": 1,
                "in_treatment": 0,
                "accepted": 0,
                "closed": 1,
            },
            high_residual=1,
            unscored_residual=1,
            overdue_treatments=1,
        ),
        evidence=EvidenceSummary(
            total=2,
            by_status={
                "draft": 1,
                "submitted": 0,
                "reviewed": 1,
                "rejected": 0,
                "expired": 0,
                "archived": 0,
            },
            overdue_reviews=1,
            upcoming_reviews=0,
        ),
        documents=DocumentSummary(
            total=2,
            by_status={
                "draft": 0,
                "in_review": 1,
                "approved": 1,
                "rejected": 0,
                "retired": 0,
            },
            overdue_reviews=0,
            upcoming_reviews=1,
        ),
        audits=AuditSummary(
            total=1,
            by_status={
                "planned": 0,
                "in_progress": 1,
                "completed": 0,
                "cancelled": 0,
            },
            audit_controls_total=2,
            controls_passed=1,
            controls_failed=1,
            controls_not_tested=0,
            test_pass_rate_percent=50.0,
            findings_total=2,
            open_findings=1,
            overdue_findings=0,
            open_findings_by_severity={"low": 0, "medium": 1, "high": 0, "critical": 0},
            actions_total=3,
            open_actions=2,
            overdue_actions=1,
            due_soon_actions=1,
            actions_by_status={
                "open": 1,
                "in_progress": 1,
                "blocked": 0,
                "pending_approval": 0,
                "completed": 1,
                "cancelled": 0,
            },
        ),
        approvals=ApprovalQueueSummary(
            audit_plans_pending=1,
            action_closures_pending=0,
            risk_acceptances_pending=1,
            total_pending=2,
        ),
        soa=SoASummary(
            total=120,
            applicable=80,
            not_applicable=30,
            not_assessed=10,
            approved=60,
            approval_rate_percent=50.0,
        ),
        remediation=RemediationSummary(total=3, open=2, overdue_open=1, resolved=1),
        overdue_items=overdue,
        upcoming_items=[
            ReportItem(
                kind="evidence",
                id=uuid.uuid4(),
                code="EVD-001",
                title="Upcoming evidence review",
                status="reviewed",
                due_date=today + timedelta(days=3),
                owner=None,
                detail=None,
                href="/evidence",
                days_until_due=3,
            )
        ],
        recent_activity=[
            RecentActivityItem(
                id=uuid.uuid4(),
                action="report.exported",
                entity_type="report",
                entity_id=None,
                actor_display_name="Synthetic Admin",
                occurred_at=datetime(2026, 12, 26, 11, 30, tzinfo=UTC),
            )
        ],
    )


def test_pdf_text_escape_handles_delimiters_and_controls() -> None:
    assert escape_pdf_text("Risk (A) \\ B") == "Risk \\(A\\) \\\\ B"
    assert escape_pdf_text("line one\nline two\tvalue") == "line one line two value"
    assert escape_pdf_text("en dash \u2013") == "en dash ?"


def test_simple_pdf_writer_creates_valid_multipage_document() -> None:
    writer = SimplePdfWriter(title="Synthetic (PDF)", footer="GRC Nexus")
    first = writer.add_page()
    first.text(36, 800, "Synthetic (A) \\ B", size=10, bold=True)
    writer.add_page().text(36, 800, "Second page", size=10)
    data = writer.to_bytes()

    assert data.startswith(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    assert data.endswith(b"%%EOF\n")
    assert b"/MediaBox [0 0 595.28 841.89]" in data
    assert b"/Count 2" in data
    assert b"(Synthetic \\(A\\) \\\\ B) Tj" in data
    assert b"GRC Nexus - Page 1 of 2" in data
    assert b"GRC Nexus - Page 2 of 2" in data
    assert b"startxref\n" in data
    assert b"xref\n0 " in data
    xref_position = int(data.rsplit(b"startxref\n", 1)[1].split(b"\n", 1)[0])
    assert data[xref_position : xref_position + 4] == b"xref"


def test_render_dashboard_pdf_contains_summary_and_escapes_organization_name() -> None:
    dashboard = sample_dashboard(overdue_count=2)
    data = render_dashboard_pdf(
        dashboard,
        organization_name="Synthetic (Acme) \\ Holdings",
        generated_by="Synthetic Admin",
    )
    assert data.startswith(b"%PDF-1.4")
    assert data.endswith(b"%%EOF\n")
    assert b"GRC Nexus Executive Dashboard" in data
    assert b"Synthetic \\(Acme\\) \\\\ Holdings" in data
    assert b"ACT-000" in data
    assert b"No recent activity" not in data
    assert re.search(rb"/Count [1-9]\d*", data) is not None
    assert dashboard_row_count(dashboard) == 46


def test_render_dashboard_pdf_paginates_large_item_lists() -> None:
    dashboard = sample_dashboard(overdue_count=80)
    data = render_dashboard_pdf(dashboard, organization_name="Synthetic Acme")
    page_count_match = re.search(rb"/Count (\d+)", data)
    assert page_count_match is not None
    assert int(page_count_match.group(1)) >= 3
    assert data.count(b"/Type /Page ") >= 3
    assert b"Page 1 of " in data
    assert b"Page 3 of " in data


def test_render_dashboard_pdf_without_recent_activity_states_scope_limit() -> None:
    dashboard = sample_dashboard().model_copy(update={"recent_activity": []})
    data = render_dashboard_pdf(dashboard, organization_name="Synthetic Acme")
    assert b"No recent activity is available in this export scope." in data


def test_dashboard_summary_csv_is_flat_and_row_counted() -> None:
    dashboard = sample_dashboard(overdue_count=2)
    csv_text = export_dashboard_summary_csv(dashboard)
    assert csv_text.splitlines()[0] == "Section,Metric,Value"
    assert "Summary,Controls total,4" in csv_text
    assert "Overdue item,action:ACT-000," in csv_text
    assert count_csv_rows(csv_text) == len(csv_text.splitlines()) - 1
    assert count_csv_rows("") == 0


def test_schedule_schema_validates_names_and_format_combinations() -> None:
    payload = ReportScheduleCreate(name="  Monthly Board  ")
    assert payload.name == "Monthly Board"
    assert payload.report_type.value == "dashboard"
    assert payload.format.value == "pdf"

    csv_schedule = ReportScheduleCreate(
        name="Controls CSV", report_type="controls", format="csv", cadence="daily", hour_utc=7
    )
    assert csv_schedule.report_type.value == "controls"

    for bad_payload in (
        {"name": "   "},
        {"name": "x", "report_type": "controls", "format": "pdf"},
        {"name": "x", "hour_utc": 24},
        {"name": "x", "cadence": "hourly"},
        {"name": "x", "format": "xlsx"},
        {"name": "x", "report_type": "unknown"},
    ):
        with pytest.raises(ValidationError):
            ReportScheduleCreate(**bad_payload)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        ReportScheduleUpdate(name="  ")
