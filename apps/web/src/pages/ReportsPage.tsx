import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { fetchMyPermissions } from "../api/administration";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import { fetchOrganizations } from "../api/organizations";
import {
  createReportSchedule,
  deleteReportSchedule,
  exportDashboardPdf,
  exportReportCsv,
  fetchDashboard,
  fetchDrilldown,
  fetchMetricDefinitions,
  fetchReportSchedules,
  reportExportOptions,
  reportScheduleCadences,
  reportScheduleFormats,
  reportScheduleReportTypes,
  type DashboardData,
  type ReportCategory,
  type ReportExportName,
  type ReportItem,
  type ReportScheduleCadence,
  type ReportScheduleFormat,
  type ReportScheduleReportType,
  type RecentActivityItem,
} from "../api/reports";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";
type DomainFilter = "all" | "controls" | "risks" | "evidence" | "documents" | "audits";

interface DrilldownTarget {
  category: ReportCategory;
  filter: string;
  label: string;
}

const domainFilters: { value: DomainFilter; label: string }[] = [
  { value: "all", label: "All domains" },
  { value: "controls", label: "Controls" },
  { value: "risks", label: "Risks" },
  { value: "evidence", label: "Evidence" },
  { value: "documents", label: "Documents" },
  { value: "audits", label: "Audits" },
];

const kindLabels: Record<ReportItem["kind"], string> = {
  action: "Action",
  finding: "Finding",
  evidence: "Evidence",
  document: "Document",
  risk_treatment: "Risk treatment",
  control_review: "Control review",
};

function formatDate(value: string | null): string {
  if (!value) {
    return "No date";
  }
  const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatPercent(value: number | null): string {
  if (value === null) {
    return "—";
  }
  const rounded = Number.isInteger(value) ? String(value) : value.toFixed(1);
  return `${rounded}%`;
}

function formatStatus(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function dueText(item: ReportItem): string {
  if (item.days_until_due === null) {
    return "No due date";
  }
  if (item.days_until_due < 0) {
    const days = Math.abs(item.days_until_due);
    return `${days} ${days === 1 ? "day" : "days"} overdue`;
  }
  if (item.days_until_due === 0) {
    return "Due today";
  }
  return `Due in ${item.days_until_due} ${item.days_until_due === 1 ? "day" : "days"}`;
}

function statusTone(status: string): BadgeTone {
  if (
    ["implemented", "closed", "completed", "approved", "reviewed", "passed", "accepted"].includes(
      status,
    )
  ) {
    return "success";
  }
  if (["failed", "rejected", "needs_improvement", "overdue"].includes(status)) {
    return "warning";
  }
  if (["in_progress", "in_treatment", "in_review", "submitted"].includes(status)) {
    return "info";
  }
  return "neutral";
}

function activityLabel(activity: RecentActivityItem): string {
  const parts = activity.action.split(".");
  const verb = (parts.slice(1).join(" ") || activity.action).replaceAll("_", " ");
  const entity = activity.entity_type.replaceAll("_", " ");
  const text = `${entity} ${verb}`;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function downloadBlob(blob: Blob, filename: string) {
  if (typeof URL.createObjectURL !== "function") {
    return;
  }
  try {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  } catch {
    // Download is unavailable in some embedded and test environments.
  }
}

interface MetricProps {
  label: string;
  value: string | number;
  onDrilldown?: () => void;
}

function Metric({ label, value, onDrilldown }: MetricProps) {
  return (
    <div className="report-metric">
      <p className="report-metric-label">{label}</p>
      <p className="report-metric-value">{value}</p>
      {onDrilldown ? (
        <Button
          size="sm"
          variant="secondary"
          aria-label={`View records for ${label}`}
          onClick={onDrilldown}
        >
          View records
        </Button>
      ) : null}
    </div>
  );
}

interface SummarySectionProps {
  id: string;
  title: string;
  description: string;
  children: ReactNode;
}

function SummarySection({ id, title, description, children }: SummarySectionProps) {
  return (
    <Card aria-labelledby={id}>
      <div className="card-header">
        <div>
          <h2 id={id} className="card-title">
            {title}
          </h2>
          <p className="card-description">{description}</p>
        </div>
      </div>
      <div className="card-body">
        <div className="report-metric-grid">{children}</div>
      </div>
    </Card>
  );
}

interface DueItemsCardProps {
  title: string;
  items: ReportItem[];
  emptyText: string;
}

function DueItemsCard({ title, items, emptyText }: DueItemsCardProps) {
  return (
    <Card aria-labelledby={`${title.toLowerCase().replaceAll(" ", "-")}-heading`}>
      <div className="card-header">
        <div>
          <h2 id={`${title.toLowerCase().replaceAll(" ", "-")}-heading`} className="card-title">
            {title}
          </h2>
        </div>
      </div>
      <div className="card-body">
        {items.length === 0 ? (
          <p className="empty-state">{emptyText}</p>
        ) : (
          <ul className="report-item-list">
            {items.map((item) => (
              <li key={`${item.kind}-${item.id}`} className="report-item-row">
                <div>
                  <p className="cell-subtle">
                    {kindLabels[item.kind]} · {item.code}
                  </p>
                  <p className="cell-primary">
                    <Link className="text-link" to={item.href}>
                      {item.title}
                    </Link>
                  </p>
                  <p className="cell-subtle">
                    {item.due_date ? formatDate(item.due_date) : "No due date"}
                    {item.owner ? ` · ${item.owner}` : ""}
                    {item.detail ? ` · ${item.detail}` : ""}
                  </p>
                </div>
                <div className="report-item-meta">
                  <StatusBadge tone={statusTone(item.status)}>
                    {formatStatus(item.status)}
                  </StatusBadge>
                  <span className="cell-subtle">{dueText(item)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

function DashboardContent({
  data,
  windowDays,
  domainFilter,
  onDomainFilterChange,
  onDrilldown,
}: {
  data: DashboardData;
  windowDays: number;
  domainFilter: DomainFilter;
  onDomainFilterChange: (value: DomainFilter) => void;
  onDrilldown: (target: DrilldownTarget) => void;
}) {
  const { controls, risks, evidence, documents, audits, approvals, soa, remediation } = data;
  const show = (domain: Exclude<DomainFilter, "all">) =>
    domainFilter === "all" || domainFilter === domain;

  return (
    <div className="report-grid">
      <section className="admin-section" aria-labelledby="report-filters-heading">
        <div className="admin-section-header">
          <div>
            <h2 id="report-filters-heading">Dashboard filters</h2>
            <p>Focus the dashboard on one domain or change the upcoming window.</p>
          </div>
          <div role="group" aria-label="Domain filters">
            {domainFilters.map((option) => (
              <Button
                key={option.value}
                size="sm"
                variant={domainFilter === option.value ? "primary" : "secondary"}
                aria-pressed={domainFilter === option.value}
                onClick={() => onDomainFilterChange(option.value)}
              >
                {option.label}
              </Button>
            ))}
          </div>
        </div>
      </section>

      {show("controls") ? (
        <SummarySection
          id="controls-summary-heading"
          title="Controls summary"
          description="Implemented controls only count as compliant. Not assessed controls stay unknown and are shown separately."
        >
          <Metric
            label="Total controls"
            value={controls.total}
            onDrilldown={() =>
              onDrilldown({ category: "controls", filter: "all", label: "All controls" })
            }
          />
          <Metric
            label="Implemented controls"
            value={controls.implemented}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "implemented",
                label: "Implemented controls",
              })
            }
          />
          <Metric
            label="Not assessed"
            value={controls.not_assessed}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "not_assessed",
                label: "Not assessed controls",
              })
            }
          />
          <Metric
            label="Needs improvement"
            value={controls.needs_improvement}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "needs_improvement",
                label: "Controls needing improvement",
              })
            }
          />
          <Metric
            label="Implementation rate"
            value={formatPercent(controls.implementation_rate_percent)}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "implemented",
                label: "Implemented controls behind the implementation rate",
              })
            }
          />
          <Metric
            label="Assessment coverage"
            value={formatPercent(controls.assessment_coverage_percent)}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "all",
                label: "All controls behind assessment coverage",
              })
            }
          />
          <Metric
            label="Overdue control reviews"
            value={controls.overdue_reviews}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "overdue_review",
                label: "Controls with overdue reviews",
              })
            }
          />
          <Metric
            label="Upcoming control reviews"
            value={controls.upcoming_reviews}
            onDrilldown={() =>
              onDrilldown({
                category: "controls",
                filter: "upcoming_review",
                label: "Controls with upcoming reviews",
              })
            }
          />
        </SummarySection>
      ) : null}

      {show("risks") ? (
        <SummarySection
          id="risks-summary-heading"
          title="Risk summary"
          description="Open risks exclude closed risks. High residual risks have a residual score of 15 or more."
        >
          <Metric
            label="Total risks"
            value={risks.total}
            onDrilldown={() =>
              onDrilldown({ category: "risks", filter: "all", label: "All risks" })
            }
          />
          <Metric
            label="Open risks"
            value={risks.open}
            onDrilldown={() =>
              onDrilldown({ category: "risks", filter: "open", label: "Open risks" })
            }
          />
          <Metric
            label="High residual risks"
            value={risks.high_residual}
            onDrilldown={() =>
              onDrilldown({
                category: "risks",
                filter: "high_residual",
                label: "High residual risks",
              })
            }
          />
          <Metric
            label="Unscored residual risks"
            value={risks.unscored_residual}
            onDrilldown={() =>
              onDrilldown({
                category: "risks",
                filter: "unscored_residual",
                label: "Unscored residual risks",
              })
            }
          />
          <Metric
            label="Overdue treatments"
            value={risks.overdue_treatments}
            onDrilldown={() =>
              onDrilldown({
                category: "risks",
                filter: "overdue_treatments",
                label: "Overdue risk treatments",
              })
            }
          />
        </SummarySection>
      ) : null}

      {show("evidence") ? (
        <SummarySection
          id="evidence-summary-heading"
          title="Evidence summary"
          description="Review indicators are computed from persisted evidence records and review due dates."
        >
          <Metric
            label="Total evidence"
            value={evidence.total}
            onDrilldown={() =>
              onDrilldown({ category: "evidence", filter: "all", label: "All evidence" })
            }
          />
          <Metric
            label="Overdue evidence reviews"
            value={evidence.overdue_reviews}
            onDrilldown={() =>
              onDrilldown({
                category: "evidence",
                filter: "overdue_review",
                label: "Evidence with overdue reviews",
              })
            }
          />
          <Metric
            label="Upcoming evidence reviews"
            value={evidence.upcoming_reviews}
            onDrilldown={() =>
              onDrilldown({
                category: "evidence",
                filter: "upcoming_review",
                label: "Evidence with upcoming reviews",
              })
            }
          />
        </SummarySection>
      ) : null}

      {show("documents") ? (
        <SummarySection
          id="documents-summary-heading"
          title="Document summary"
          description="Controlled document review indicators use the document status and review due date."
        >
          <Metric
            label="Total documents"
            value={documents.total}
            onDrilldown={() =>
              onDrilldown({ category: "documents", filter: "all", label: "All documents" })
            }
          />
          <Metric
            label="Overdue document reviews"
            value={documents.overdue_reviews}
            onDrilldown={() =>
              onDrilldown({
                category: "documents",
                filter: "overdue_review",
                label: "Documents with overdue reviews",
              })
            }
          />
          <Metric
            label="Upcoming document reviews"
            value={documents.upcoming_reviews}
            onDrilldown={() =>
              onDrilldown({
                category: "documents",
                filter: "upcoming_review",
                label: "Documents with upcoming reviews",
              })
            }
          />
        </SummarySection>
      ) : null}

      {show("controls") ? (
        <SummarySection
          id="soa-summary-heading"
          title="Statement of Applicability summary"
          description="SoA entries come from the tenant Statement of Applicability. Entries without a decision stay not assessed, and only approved entries count in the approval rate."
        >
          <Metric label="Total SoA entries" value={soa.total} />
          <Metric label="SoA applicable" value={soa.applicable} />
          <Metric label="SoA not applicable" value={soa.not_applicable} />
          <Metric label="SoA not assessed" value={soa.not_assessed} />
          <Metric label="SoA approved" value={soa.approved} />
          <Metric label="SoA approval rate" value={formatPercent(soa.approval_rate_percent)} />
        </SummarySection>
      ) : null}

      {show("audits") ? (
        <SummarySection
          id="audits-summary-heading"
          title="Audit, finding and action summary"
          description="Audit test pass rate uses passed tests divided by passed and failed tests. Not tested controls are excluded."
        >
          <Metric
            label="Total audits"
            value={audits.total}
            onDrilldown={() =>
              onDrilldown({ category: "audits", filter: "all", label: "All audits" })
            }
          />
          <Metric
            label="Audits planned"
            value={audits.by_status.planned}
            onDrilldown={() =>
              onDrilldown({ category: "audits", filter: "planned", label: "Planned audits" })
            }
          />
          <Metric
            label="Audits in progress"
            value={audits.by_status.in_progress}
            onDrilldown={() =>
              onDrilldown({
                category: "audits",
                filter: "in_progress",
                label: "Audits in progress",
              })
            }
          />
          <Metric
            label="Audits completed"
            value={audits.by_status.completed}
            onDrilldown={() =>
              onDrilldown({ category: "audits", filter: "completed", label: "Completed audits" })
            }
          />
          <Metric
            label="Audit controls in scope"
            value={audits.audit_controls_total}
            onDrilldown={() =>
              onDrilldown({
                category: "audit_controls",
                filter: "all",
                label: "All audit controls in scope",
              })
            }
          />
          <Metric
            label="Tests passed"
            value={audits.controls_passed}
            onDrilldown={() =>
              onDrilldown({
                category: "audit_controls",
                filter: "passed",
                label: "Passed audit controls",
              })
            }
          />
          <Metric
            label="Tests failed"
            value={audits.controls_failed}
            onDrilldown={() =>
              onDrilldown({
                category: "audit_controls",
                filter: "failed",
                label: "Failed audit controls",
              })
            }
          />
          <Metric
            label="Tests not tested"
            value={audits.controls_not_tested}
            onDrilldown={() =>
              onDrilldown({
                category: "audit_controls",
                filter: "not_tested",
                label: "Not tested audit controls",
              })
            }
          />
          <Metric
            label="Audit test pass rate"
            value={formatPercent(audits.test_pass_rate_percent)}
            onDrilldown={() =>
              onDrilldown({
                category: "audit_controls",
                filter: "tested",
                label: "Tested audit controls behind the pass rate",
              })
            }
          />
          <Metric
            label="Open findings"
            value={audits.open_findings}
            onDrilldown={() =>
              onDrilldown({ category: "findings", filter: "open", label: "Open findings" })
            }
          />
          <Metric
            label="Overdue findings"
            value={audits.overdue_findings}
            onDrilldown={() =>
              onDrilldown({ category: "findings", filter: "overdue", label: "Overdue findings" })
            }
          />
          <Metric
            label="High or critical open findings"
            value={
              audits.open_findings_by_severity.high + audits.open_findings_by_severity.critical
            }
            onDrilldown={() =>
              onDrilldown({
                category: "findings",
                filter: "open_high_critical",
                label: "High or critical open findings",
              })
            }
          />
          <Metric
            label="Open actions"
            value={audits.open_actions}
            onDrilldown={() =>
              onDrilldown({ category: "actions", filter: "open", label: "Open actions" })
            }
          />
          <Metric
            label="Overdue actions"
            value={audits.overdue_actions}
            onDrilldown={() =>
              onDrilldown({ category: "actions", filter: "overdue", label: "Overdue actions" })
            }
          />
          <Metric
            label="Actions due soon"
            value={audits.due_soon_actions}
            onDrilldown={() =>
              onDrilldown({ category: "actions", filter: "due_soon", label: "Actions due soon" })
            }
          />
        </SummarySection>
      ) : null}

      <SummarySection
        id="approvals-summary-heading"
        title="Approvals queue"
        description="Items that wait for a decision from another person. Nothing counts as approved before that decision is recorded."
      >
        <Metric label="Pending approvals" value={approvals.total_pending} />
        <Metric
          label="Audit plans awaiting approval"
          value={approvals.audit_plans_pending}
          onDrilldown={() =>
            onDrilldown({
              category: "audits",
              filter: "pending_approval",
              label: "Audit plans awaiting approval",
            })
          }
        />
        <Metric
          label="Action closures awaiting approval"
          value={approvals.action_closures_pending}
          onDrilldown={() =>
            onDrilldown({
              category: "actions",
              filter: "pending_closure",
              label: "Action closures awaiting approval",
            })
          }
        />
        <Metric label="Risk acceptances pending" value={approvals.risk_acceptances_pending} />
      </SummarySection>

      <SummarySection
        id="remediation-summary-heading"
        title="Remediation escalations"
        description="Escalations raised by the remediation SLA scan across actions, privacy records and vendor reviews."
      >
        <Metric label="Total escalations" value={remediation.total} />
        <Metric label="Open escalations" value={remediation.open} />
        <Metric label="Overdue open escalations" value={remediation.overdue_open} />
        <Metric label="Resolved escalations" value={remediation.resolved} />
      </SummarySection>

      <div className="report-two-column">
        <DueItemsCard
          title="Overdue items"
          items={data.overdue_items}
          emptyText="No overdue items."
        />
        <DueItemsCard
          title={`Upcoming items (next ${windowDays} days)`}
          items={data.upcoming_items}
          emptyText="No upcoming items in this window."
        />
      </div>

      <Card aria-labelledby="recent-activity-heading">
        <div className="card-header">
          <div>
            <h2 id="recent-activity-heading" className="card-title">
              Recent activity
            </h2>
            <p className="card-description">
              Latest tenant audit events from persisted records. Generated at{" "}
              {formatTimestamp(data.generated_at)}.
            </p>
          </div>
        </div>
        <div className="card-body">
          {data.recent_activity.length === 0 ? (
            <p className="empty-state">No recent activity.</p>
          ) : (
            <ul className="report-item-list">
              {data.recent_activity.map((activity) => (
                <li key={activity.id} className="report-item-row">
                  <div>
                    <p className="cell-primary">{activityLabel(activity)}</p>
                    <p className="cell-subtle">
                      {activity.actor_display_name ?? "System"} ·{" "}
                      {formatTimestamp(activity.occurred_at)}
                    </p>
                  </div>
                  <code className="report-activity-code">{activity.action}</code>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>
    </div>
  );
}

export function ReportsPage() {
  const queryClient = useQueryClient();
  const scheduleFieldId = useId();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [windowDays, setWindowDays] = useState(30);
  const [domainFilter, setDomainFilter] = useState<DomainFilter>("all");
  const [drilldownTarget, setDrilldownTarget] = useState<DrilldownTarget | null>(null);
  const [scheduleName, setScheduleName] = useState("");
  const [scheduleReportType, setScheduleReportType] =
    useState<ReportScheduleReportType>("dashboard");
  const [scheduleFormat, setScheduleFormat] = useState<ReportScheduleFormat>("pdf");
  const [scheduleCadence, setScheduleCadence] = useState<ReportScheduleCadence>("weekly");
  const [scheduleHourUtc, setScheduleHourUtc] = useState(6);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["reports", "organizations", identity],
    queryFn: fetchOrganizations,
    retry: false,
  });
  const organizations = organizationsQuery.data ?? [];
  const currentOrganization =
    organizations.find((organization) => organization.id === selectedOrganizationId) ??
    organizations[0] ??
    null;
  const organizationId = currentOrganization?.id ?? "";
  const session = sessionQuery.data;

  const permissionsQuery = useQuery({
    queryKey: ["reports", "permissions", organizationId, identity],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];
  const canRead = permissions.includes("report.read");
  const canExport = permissions.includes("report.export");
  const canSchedule = permissions.includes("report.schedule");

  const dashboardQuery = useQuery({
    queryKey: ["reports", "dashboard", organizationId, windowDays, identity],
    queryFn: () => fetchDashboard(organizationId, windowDays),
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });

  const definitionsQuery = useQuery({
    queryKey: ["reports", "definitions", organizationId, identity],
    queryFn: () => fetchMetricDefinitions(organizationId),
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });

  const drilldownQuery = useQuery({
    queryKey: [
      "reports",
      "drilldown",
      organizationId,
      drilldownTarget?.category,
      drilldownTarget?.filter,
      windowDays,
      identity,
    ],
    queryFn: () =>
      fetchDrilldown(
        organizationId,
        drilldownTarget?.category ?? "controls",
        drilldownTarget?.filter ?? "all",
        windowDays,
      ),
    enabled: Boolean(organizationId && canRead && drilldownTarget),
    retry: false,
  });

  const schedulesQuery = useQuery({
    queryKey: ["reports", "schedules", organizationId, identity],
    queryFn: () => fetchReportSchedules(organizationId),
    enabled: Boolean(organizationId && canSchedule),
    retry: false,
  });

  const exportMutation = useMutation({
    mutationFn: (reportName: ReportExportName) => exportReportCsv(organizationId, reportName),
    onSuccess: (blob, reportName) => {
      downloadBlob(blob, `grc-nexus-${reportName}-synthetic-demo.csv`);
    },
  });

  const pdfMutation = useMutation({
    mutationFn: () => exportDashboardPdf(organizationId, windowDays),
    onSuccess: (blob) => {
      downloadBlob(blob, "grc-nexus-dashboard-synthetic-demo.pdf");
    },
  });

  const createScheduleMutation = useMutation({
    mutationFn: () =>
      createReportSchedule(
        organizationId,
        {
          name: scheduleName.trim(),
          report_type: scheduleReportType,
          format: scheduleFormat,
          cadence: scheduleCadence,
          hour_utc: scheduleHourUtc,
          enabled: true,
        },
        session?.csrf_token ?? null,
      ),
    onSuccess: async () => {
      setScheduleName("");
      await queryClient.invalidateQueries({ queryKey: ["reports", "schedules"] });
    },
  });

  const deleteScheduleMutation = useMutation({
    mutationFn: (scheduleId: string) =>
      deleteReportSchedule(organizationId, scheduleId, session?.csrf_token ?? null),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["reports", "schedules"] });
    },
  });

  const handleScheduleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!scheduleName.trim()) {
      return;
    }
    createScheduleMutation.mutate();
  };
  const schedules = schedulesQuery.data ?? [];

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    setDrilldownTarget(null);
    exportMutation.reset();
    pdfMutation.reset();
    createScheduleMutation.reset();
    deleteScheduleMutation.reset();
    void queryClient.invalidateQueries({ queryKey: ["reports"] });
  };

  const handleOrganizationChange = (value: string) => {
    setSelectedOrganizationId(value);
    setDrilldownTarget(null);
    exportMutation.reset();
    pdfMutation.reset();
    createScheduleMutation.reset();
    deleteScheduleMutation.reset();
  };

  const dashboard = dashboardQuery.data;
  const drilldown = drilldownQuery.data;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 6 · Dashboard &amp; reporting</p>
          <h1>Executive dashboard</h1>
          <p className="page-lede">
            Management visibility across controls, risks, evidence, documents, audits, findings,
            corrective actions, approvals, the Statement of Applicability and remediation
            escalations. Every indicator comes from persisted tenant data.
          </p>
        </div>
        <span className="meta-chip">Synthetic demo data</span>
      </header>

      <Alert tone="info" title="Synthetic demo data" className="mt-6">
        This local build uses synthetic demo records only. Counts, rates and exports come from the
        persisted records in the selected organization. Unknown and not assessed controls are never
        counted as compliant.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="reports-organization">Organization</label>
            <select
              id="reports-organization"
              className="select"
              value={currentOrganization?.id ?? ""}
              disabled={organizations.length === 0}
              onChange={(event) => handleOrganizationChange(event.target.value)}
            >
              {organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="reports-window">Reporting window</label>
            <select
              id="reports-window"
              className="select"
              value={windowDays}
              onChange={(event) => setWindowDays(Number(event.target.value))}
            >
              <option value={7}>Next 7 days</option>
              <option value={30}>Next 30 days</option>
              <option value={90}>Next 90 days</option>
            </select>
          </div>
          {session ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="admin-session-user">
                Signed in as <strong>{session.user.display_name}</strong>
              </p>
            </div>
          ) : sessionQuery.isPending ? (
            <div className="admin-session">
              <p className="field-hint" role="status">
                Checking sign-in state...
              </p>
            </div>
          ) : (
            <div className="field">
              <label htmlFor="reports-dev-identity">Development identity</label>
              <select
                id="reports-dev-identity"
                className="select"
                value={identity}
                onChange={(event) => handleIdentityChange(event.target.value)}
              >
                <option value="">Not set</option>
                {devIdentityOptions.map((subject) => (
                  <option key={subject} value={subject}>
                    {subject}
                  </option>
                ))}
              </select>
              <p className="field-hint">
                Local and test only.{" "}
                <Link className="text-link" to="/login">
                  Sign in through OIDC
                </Link>{" "}
                for cookie sessions.
              </p>
            </div>
          )}
        </div>
      </Card>

      {organizationsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert
            title="Organization access failed"
            error={organizationsQuery.error}
            hint="Sign in through OIDC, or choose a local development identity when the API runs in dev mode."
          />
        </div>
      ) : null}

      {currentOrganization ? (
        <>
          {permissionsQuery.isPending ? (
            <p className="loading-note" role="status">
              Loading reporting permissions...
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Reporting permissions could not be loaded"
                error={permissionsQuery.error}
              />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canRead ? (
            <div className="admin-section">
              <Alert tone="info" title="Reporting access required">
                <p>
                  This screen needs the report.read permission. Ask an organization administrator
                  for access. You can still open{" "}
                  <Link className="text-link" to="/my-work">
                    My Work
                  </Link>{" "}
                  or the{" "}
                  <Link className="text-link" to="/actions">
                    Action center
                  </Link>
                  {"."}
                </p>
              </Alert>
            </div>
          ) : null}

          {canRead ? (
            <>
              {dashboardQuery.isPending ? (
                <div className="admin-section">
                  <p className="loading-note" role="status">
                    Loading executive dashboard...
                  </p>
                </div>
              ) : null}
              {dashboardQuery.isError ? (
                <div className="admin-section">
                  <ApiErrorAlert
                    title="Dashboard could not be loaded"
                    error={dashboardQuery.error}
                  />
                </div>
              ) : null}

              {dashboard ? (
                <>
                  <DashboardContent
                    data={dashboard}
                    windowDays={windowDays}
                    domainFilter={domainFilter}
                    onDomainFilterChange={setDomainFilter}
                    onDrilldown={setDrilldownTarget}
                  />

                  <section className="admin-section" aria-labelledby="drilldown-heading">
                    {drilldownTarget ? (
                      <Card>
                        <div className="card-header">
                          <div>
                            <p className="card-kicker">Drill-down</p>
                            <h2 id="drilldown-heading" className="card-title">
                              {drilldownTarget.label}
                            </h2>
                            <p className="card-description">
                              Records from the selected organization behind this indicator.
                            </p>
                          </div>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setDrilldownTarget(null)}
                          >
                            Close drill-down
                          </Button>
                        </div>
                        <div className="card-body">
                          {drilldownQuery.isPending ? (
                            <p className="loading-note" role="status">
                              Loading records...
                            </p>
                          ) : null}
                          {drilldownQuery.isError ? (
                            <ApiErrorAlert
                              title="Records could not be loaded"
                              error={drilldownQuery.error}
                            />
                          ) : null}
                          {drilldown ? (
                            <>
                              <p className="field-hint">
                                Category: {drilldown.category} · Filter: {drilldown.filter} ·
                                Showing {drilldown.items.length} of {drilldown.total} records
                              </p>
                              {drilldown.items.length === 0 ? (
                                <p className="empty-state">No records match this drill-down.</p>
                              ) : (
                                <div className="table-wrap">
                                  <table className="data-table">
                                    <caption className="sr-only">
                                      {drilldownTarget.label} records
                                    </caption>
                                    <thead>
                                      <tr>
                                        <th scope="col">Code</th>
                                        <th scope="col">Title</th>
                                        <th scope="col">Status</th>
                                        <th scope="col">Owner</th>
                                        <th scope="col">Due date</th>
                                        <th scope="col">Detail</th>
                                        <th scope="col">Record</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {drilldown.items.map((item) => (
                                        <tr key={item.id}>
                                          <td>{item.code}</td>
                                          <td>{item.title}</td>
                                          <td>{formatStatus(item.status)}</td>
                                          <td>{item.owner ?? "—"}</td>
                                          <td>{item.due_date ? formatDate(item.due_date) : "—"}</td>
                                          <td>{item.detail ?? "—"}</td>
                                          <td>
                                            <Link
                                              className="text-link"
                                              to={item.href}
                                              aria-label={`Open ${item.code}`}
                                            >
                                              Open
                                            </Link>
                                          </td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </div>
                              )}
                            </>
                          ) : null}
                        </div>
                      </Card>
                    ) : null}
                  </section>

                  <section className="admin-section" aria-labelledby="exports-heading">
                    <div className="admin-section-header">
                      <div>
                        <h2 id="exports-heading">CSV exports</h2>
                        <p>
                          Exports contain the full tenant register with the same tenant scope and
                          permissions as the dashboard. Files are labelled synthetic demo data in
                          the filename and response headers.
                        </p>
                      </div>
                    </div>
                    {canExport ? (
                      <Card>
                        <div className="card-body">
                          <div className="report-export-row">
                            {reportExportOptions.map((option) => (
                              <Button
                                key={option.name}
                                size="sm"
                                variant="secondary"
                                disabled={exportMutation.isPending}
                                onClick={() => exportMutation.mutate(option.name)}
                              >
                                Export {option.label} CSV
                              </Button>
                            ))}
                          </div>
                          <div className="report-export-row">
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={pdfMutation.isPending}
                              onClick={() => pdfMutation.mutate()}
                            >
                              {pdfMutation.isPending
                                ? "Preparing PDF..."
                                : "Download dashboard PDF"}
                            </Button>
                          </div>
                          {exportMutation.isError ? (
                            <ApiErrorAlert
                              title="Report export failed"
                              error={exportMutation.error}
                            />
                          ) : null}
                          {pdfMutation.isError ? (
                            <ApiErrorAlert title="PDF export failed" error={pdfMutation.error} />
                          ) : null}
                        </div>
                      </Card>
                    ) : (
                      <Alert tone="info" title="Read-only reporting access">
                        CSV exports need the report.export permission. Ask an organization
                        administrator for access.
                      </Alert>
                    )}
                  </section>

                  <section className="admin-section" aria-labelledby="schedules-heading">
                    <div className="admin-section-header">
                      <div>
                        <h2 id="schedules-heading">Scheduled reports</h2>
                        <p>
                          Store export schedules for this organization. The scheduler command
                          generates due files on the server side and emails a summary to the
                          schedule owner when an SMTP relay is configured.
                        </p>
                      </div>
                    </div>
                    {canSchedule ? (
                      <Card>
                        <div className="card-body">
                          <form
                            className="form-grid"
                            aria-label="New report schedule"
                            onSubmit={handleScheduleSubmit}
                          >
                            <div className="form-row">
                              <div className="field">
                                <label htmlFor={`${scheduleFieldId}-name`}>Schedule name</label>
                                <input
                                  id={`${scheduleFieldId}-name`}
                                  className="input"
                                  required
                                  maxLength={120}
                                  value={scheduleName}
                                  onChange={(event) => setScheduleName(event.target.value)}
                                />
                              </div>
                              <div className="field">
                                <label htmlFor={`${scheduleFieldId}-report`}>Report</label>
                                <select
                                  id={`${scheduleFieldId}-report`}
                                  className="select"
                                  value={scheduleReportType}
                                  onChange={(event) => {
                                    const nextType = event.target.value as ReportScheduleReportType;
                                    setScheduleReportType(nextType);
                                    if (nextType !== "dashboard") {
                                      setScheduleFormat("csv");
                                    }
                                  }}
                                >
                                  {reportScheduleReportTypes.map((value) => (
                                    <option key={value} value={value}>
                                      {formatStatus(value)}
                                    </option>
                                  ))}
                                </select>
                              </div>
                              <div className="field">
                                <label htmlFor={`${scheduleFieldId}-format`}>Format</label>
                                <select
                                  id={`${scheduleFieldId}-format`}
                                  className="select"
                                  value={scheduleFormat}
                                  onChange={(event) =>
                                    setScheduleFormat(event.target.value as ReportScheduleFormat)
                                  }
                                >
                                  {reportScheduleFormats.map((value) => (
                                    <option
                                      key={value}
                                      value={value}
                                      disabled={
                                        value === "pdf" && scheduleReportType !== "dashboard"
                                      }
                                    >
                                      {value.toUpperCase()}
                                    </option>
                                  ))}
                                </select>
                              </div>
                              <div className="field">
                                <label htmlFor={`${scheduleFieldId}-cadence`}>Cadence</label>
                                <select
                                  id={`${scheduleFieldId}-cadence`}
                                  className="select"
                                  value={scheduleCadence}
                                  onChange={(event) =>
                                    setScheduleCadence(event.target.value as ReportScheduleCadence)
                                  }
                                >
                                  {reportScheduleCadences.map((value) => (
                                    <option key={value} value={value}>
                                      {formatStatus(value)}
                                    </option>
                                  ))}
                                </select>
                              </div>
                              <div className="field">
                                <label htmlFor={`${scheduleFieldId}-hour`}>Hour (UTC)</label>
                                <input
                                  id={`${scheduleFieldId}-hour`}
                                  className="input"
                                  type="number"
                                  min={0}
                                  max={23}
                                  value={scheduleHourUtc}
                                  onChange={(event) =>
                                    setScheduleHourUtc(
                                      Math.min(23, Math.max(0, Number(event.target.value) || 0)),
                                    )
                                  }
                                />
                              </div>
                            </div>
                            {createScheduleMutation.isError ? (
                              <ApiErrorAlert
                                title="Schedule could not be created"
                                error={createScheduleMutation.error}
                              />
                            ) : null}
                            {deleteScheduleMutation.isError ? (
                              <ApiErrorAlert
                                title="Schedule could not be deleted"
                                error={deleteScheduleMutation.error}
                              />
                            ) : null}
                            <div className="form-actions">
                              <Button
                                type="submit"
                                size="sm"
                                disabled={createScheduleMutation.isPending || !session?.csrf_token}
                              >
                                {createScheduleMutation.isPending
                                  ? "Creating..."
                                  : "Create schedule"}
                              </Button>
                            </div>
                          </form>

                          {schedulesQuery.isPending ? (
                            <p className="loading-note" role="status">
                              Loading report schedules...
                            </p>
                          ) : null}
                          {schedulesQuery.isError ? (
                            <ApiErrorAlert
                              title="Report schedules could not be loaded"
                              error={schedulesQuery.error}
                            />
                          ) : null}
                          {schedulesQuery.isSuccess && schedules.length === 0 ? (
                            <p className="empty-state">No scheduled reports yet.</p>
                          ) : null}
                          {schedules.length > 0 ? (
                            <ul className="report-item-list">
                              {schedules.map((schedule) => (
                                <li key={schedule.id} className="report-item-row">
                                  <div>
                                    <p className="cell-primary">{schedule.name}</p>
                                    <p className="cell-subtle">
                                      {formatStatus(schedule.report_type)} ·{" "}
                                      {schedule.format.toUpperCase()} · {schedule.cadence} at{" "}
                                      {String(schedule.hour_utc).padStart(2, "0")}:00 UTC · next run{" "}
                                      {formatTimestamp(schedule.next_run_at)}
                                    </p>
                                  </div>
                                  <div className="report-item-meta">
                                    <StatusBadge tone={schedule.enabled ? "success" : "neutral"}>
                                      {schedule.enabled ? "Enabled" : "Disabled"}
                                    </StatusBadge>
                                    <Button
                                      size="sm"
                                      variant="secondary"
                                      aria-label={`Delete schedule ${schedule.name}`}
                                      disabled={
                                        deleteScheduleMutation.isPending || !session?.csrf_token
                                      }
                                      onClick={() => deleteScheduleMutation.mutate(schedule.id)}
                                    >
                                      Delete
                                    </Button>
                                  </div>
                                </li>
                              ))}
                            </ul>
                          ) : null}
                        </div>
                      </Card>
                    ) : (
                      <Alert tone="info" title="Schedule permission required">
                        Managing scheduled reports needs the report.schedule permission. Ask an
                        organization administrator for access.
                      </Alert>
                    )}
                  </section>

                  <section className="admin-section" aria-labelledby="definitions-heading">
                    <Card>
                      <div className="card-header">
                        <div>
                          <p className="card-kicker">Definitions</p>
                          <h2 id="definitions-heading" className="card-title">
                            Metric definitions
                          </h2>
                          <p className="card-description">
                            Formulas and counting rules for the dashboard indicators.
                          </p>
                        </div>
                      </div>
                      <div className="card-body">
                        {definitionsQuery.isPending ? (
                          <p className="loading-note" role="status">
                            Loading metric definitions...
                          </p>
                        ) : null}
                        {definitionsQuery.isError ? (
                          <ApiErrorAlert
                            title="Metric definitions could not be loaded"
                            error={definitionsQuery.error}
                          />
                        ) : null}
                        {definitionsQuery.isSuccess ? (
                          <details className="report-definitions">
                            <summary>Show metric formulas and definitions</summary>
                            <dl className="report-definition-list">
                              {definitionsQuery.data.map((definition) => (
                                <div key={definition.key} className="report-definition-row">
                                  <dt>{definition.label}</dt>
                                  <dd>
                                    <p className="cell-primary">{definition.formula}</p>
                                    <p className="cell-subtle">{definition.notes}</p>
                                    <p className="cell-subtle">
                                      Source: {definition.source} · Category: {definition.category}
                                    </p>
                                  </dd>
                                </div>
                              ))}
                            </dl>
                          </details>
                        ) : null}
                      </div>
                    </Card>
                  </section>
                </>
              ) : null}
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
