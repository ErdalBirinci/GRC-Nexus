"""Reporting metric definitions service."""

from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.reporting.schemas import MetricDefinition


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
            "Open includes open, in_progress, blocked and pending_approval.",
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
        _metric_definition(
            "approvals_pending",
            "Pending approvals",
            "approvals",
            "Planned audits with pending approval + actions pending closure approval + pending "
            "risk acceptance requests.",
            "Each item is a waiting decision; nothing is counted as approved before a decision.",
            "Audits, corrective actions and risk acceptances",
        ),
        _metric_definition(
            "action_closures_pending",
            "Action closures awaiting approval",
            "approvals",
            "Actions with status pending_approval.",
            "A completed action needs a second person with action.approve to approve or reject "
            "its closure.",
            audit_source,
        ),
        _metric_definition(
            "soa_entries_total",
            "Statement of Applicability entries",
            "soa",
            "Count of SoA entries in the organization.",
            "Entries without an applicability decision stay not_assessed.",
            "Statement of Applicability",
        ),
        _metric_definition(
            "soa_approval_rate",
            "SoA approval rate",
            "soa",
            "Approved SoA entries ÷ total SoA entries × 100.",
            "Draft and rejected entries are not counted as approved. Shows no rate when there "
            "are no entries.",
            "Statement of Applicability",
        ),
        _metric_definition(
            "remediation_escalations_open",
            "Open remediation escalations",
            "remediation",
            "Escalations with status open or notified.",
            "Resolved escalations are excluded.",
            "Remediation escalation scan",
        ),
        _metric_definition(
            "remediation_escalations_overdue",
            "Overdue remediation escalations",
            "remediation",
            "Open or notified escalations with due date before today.",
            "Resolved escalations are excluded.",
            "Remediation escalation scan",
        ),
    ]
