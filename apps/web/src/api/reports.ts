import { API_BASE_URL, ApiError, apiErrorFromEnvelope, apiRequest } from "./client";
import { getDevIdentity } from "./devIdentity";
import { createResponseParser } from "./parse";

export const reportCategories = [
  "controls",
  "risks",
  "evidence",
  "documents",
  "audits",
  "audit_controls",
  "findings",
  "actions",
] as const;
export type ReportCategory = (typeof reportCategories)[number];

export const reportExportOptions = [
  { name: "controls", label: "Controls" },
  { name: "risks", label: "Risks" },
  { name: "evidence", label: "Evidence" },
  { name: "documents", label: "Documents" },
  { name: "audits", label: "Audits" },
  { name: "audit_controls", label: "Audit controls" },
  { name: "findings", label: "Findings" },
  { name: "actions", label: "Actions" },
] as const;
export type ReportExportName = (typeof reportExportOptions)[number]["name"];

export const reportControlStatuses = [
  "not_assessed",
  "planned",
  "in_progress",
  "implemented",
  "not_applicable",
  "needs_improvement",
] as const;
export type ReportControlStatus = (typeof reportControlStatuses)[number];

export const reportRiskStatuses = [
  "identified",
  "assessing",
  "treatment_planned",
  "in_treatment",
  "accepted",
  "closed",
] as const;
export type ReportRiskStatus = (typeof reportRiskStatuses)[number];

export const reportEvidenceStatuses = [
  "draft",
  "submitted",
  "reviewed",
  "rejected",
  "expired",
  "archived",
] as const;
export type ReportEvidenceStatus = (typeof reportEvidenceStatuses)[number];

export const reportDocumentStatuses = [
  "draft",
  "in_review",
  "approved",
  "rejected",
  "retired",
] as const;
export type ReportDocumentStatus = (typeof reportDocumentStatuses)[number];

export const reportAuditStatuses = ["planned", "in_progress", "completed", "cancelled"] as const;
export type ReportAuditStatus = (typeof reportAuditStatuses)[number];

export const reportFindingSeverities = ["low", "medium", "high", "critical"] as const;
export type ReportFindingSeverity = (typeof reportFindingSeverities)[number];

export const reportActionStatuses = [
  "open",
  "in_progress",
  "blocked",
  "pending_approval",
  "completed",
  "cancelled",
] as const;
export type ReportActionStatus = (typeof reportActionStatuses)[number];

export const reportItemKinds = [
  "action",
  "finding",
  "evidence",
  "document",
  "risk_treatment",
  "control_review",
] as const;
export type ReportItemKind = (typeof reportItemKinds)[number];

export interface ControlSummary {
  total: number;
  by_status: Record<ReportControlStatus, number>;
  implemented: number;
  not_assessed: number;
  needs_improvement: number;
  assessment_coverage_percent: number | null;
  implementation_rate_percent: number | null;
  overdue_reviews: number;
  upcoming_reviews: number;
}

export interface RiskSummary {
  total: number;
  open: number;
  by_status: Record<ReportRiskStatus, number>;
  high_residual: number;
  unscored_residual: number;
  overdue_treatments: number;
}

export interface EvidenceSummary {
  total: number;
  by_status: Record<ReportEvidenceStatus, number>;
  overdue_reviews: number;
  upcoming_reviews: number;
}

export interface DocumentSummary {
  total: number;
  by_status: Record<ReportDocumentStatus, number>;
  overdue_reviews: number;
  upcoming_reviews: number;
}

export interface AuditSummary {
  total: number;
  by_status: Record<ReportAuditStatus, number>;
  audit_controls_total: number;
  controls_passed: number;
  controls_failed: number;
  controls_not_tested: number;
  test_pass_rate_percent: number | null;
  findings_total: number;
  open_findings: number;
  overdue_findings: number;
  open_findings_by_severity: Record<ReportFindingSeverity, number>;
  actions_total: number;
  open_actions: number;
  overdue_actions: number;
  due_soon_actions: number;
  actions_by_status: Record<ReportActionStatus, number>;
}

export interface ApprovalQueueSummary {
  audit_plans_pending: number;
  action_closures_pending: number;
  risk_acceptances_pending: number;
  total_pending: number;
}

export interface SoASummary {
  total: number;
  applicable: number;
  not_applicable: number;
  not_assessed: number;
  approved: number;
  approval_rate_percent: number | null;
}

export interface RemediationSummary {
  total: number;
  open: number;
  overdue_open: number;
  resolved: number;
}

export interface ReportItem {
  kind: ReportItemKind;
  id: string;
  code: string;
  title: string;
  status: string;
  due_date: string | null;
  owner: string | null;
  detail: string | null;
  href: string;
  days_until_due: number | null;
}

export interface RecentActivityItem {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  actor_display_name: string | null;
  occurred_at: string;
}

export interface DashboardData {
  generated_at: string;
  as_of_date: string;
  window_days: number;
  controls: ControlSummary;
  risks: RiskSummary;
  evidence: EvidenceSummary;
  documents: DocumentSummary;
  audits: AuditSummary;
  approvals: ApprovalQueueSummary;
  soa: SoASummary;
  remediation: RemediationSummary;
  overdue_items: ReportItem[];
  upcoming_items: ReportItem[];
  recent_activity: RecentActivityItem[];
}

export interface ReportRecord {
  id: string;
  code: string;
  title: string;
  status: string;
  owner: string | null;
  due_date: string | null;
  detail: string | null;
  href: string;
}

export interface DrilldownData {
  category: ReportCategory;
  filter: string;
  generated_at: string;
  total: number;
  items: ReportRecord[];
}

export interface MetricDefinition {
  key: string;
  label: string;
  category: string;
  formula: string;
  notes: string;
  source: string;
}

const parser = createResponseParser("The API returned an unexpected reporting response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function nullableNumber(record: Record<string, unknown>, key: string): number | null {
  if (record[key] === null) {
    return null;
  }
  return parser.number(record, key);
}

function parseCounts<K extends string>(
  record: Record<string, unknown>,
  keys: readonly K[],
): Record<K, number> {
  const result = {} as Record<K, number>;
  for (const key of keys) {
    result[key] = parser.number(record, key);
  }
  return result;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseControlSummary(value: unknown): ControlSummary {
  const record = parser.record(value);
  const byStatus = parser.record(record.by_status);
  return {
    total: parser.number(record, "total"),
    by_status: parseCounts(byStatus, reportControlStatuses),
    implemented: parser.number(record, "implemented"),
    not_assessed: parser.number(record, "not_assessed"),
    needs_improvement: parser.number(record, "needs_improvement"),
    assessment_coverage_percent: nullableNumber(record, "assessment_coverage_percent"),
    implementation_rate_percent: nullableNumber(record, "implementation_rate_percent"),
    overdue_reviews: parser.number(record, "overdue_reviews"),
    upcoming_reviews: parser.number(record, "upcoming_reviews"),
  };
}

function parseRiskSummary(value: unknown): RiskSummary {
  const record = parser.record(value);
  const byStatus = parser.record(record.by_status);
  return {
    total: parser.number(record, "total"),
    open: parser.number(record, "open"),
    by_status: parseCounts(byStatus, reportRiskStatuses),
    high_residual: parser.number(record, "high_residual"),
    unscored_residual: parser.number(record, "unscored_residual"),
    overdue_treatments: parser.number(record, "overdue_treatments"),
  };
}

function parseEvidenceSummary(value: unknown): EvidenceSummary {
  const record = parser.record(value);
  const byStatus = parser.record(record.by_status);
  return {
    total: parser.number(record, "total"),
    by_status: parseCounts(byStatus, reportEvidenceStatuses),
    overdue_reviews: parser.number(record, "overdue_reviews"),
    upcoming_reviews: parser.number(record, "upcoming_reviews"),
  };
}

function parseDocumentSummary(value: unknown): DocumentSummary {
  const record = parser.record(value);
  const byStatus = parser.record(record.by_status);
  return {
    total: parser.number(record, "total"),
    by_status: parseCounts(byStatus, reportDocumentStatuses),
    overdue_reviews: parser.number(record, "overdue_reviews"),
    upcoming_reviews: parser.number(record, "upcoming_reviews"),
  };
}

function parseAuditSummary(value: unknown): AuditSummary {
  const record = parser.record(value);
  const byStatus = parser.record(record.by_status);
  const actionsByStatus = parser.record(record.actions_by_status);
  const severity = parser.record(record.open_findings_by_severity);
  return {
    total: parser.number(record, "total"),
    by_status: parseCounts(byStatus, reportAuditStatuses),
    audit_controls_total: parser.number(record, "audit_controls_total"),
    controls_passed: parser.number(record, "controls_passed"),
    controls_failed: parser.number(record, "controls_failed"),
    controls_not_tested: parser.number(record, "controls_not_tested"),
    test_pass_rate_percent: nullableNumber(record, "test_pass_rate_percent"),
    findings_total: parser.number(record, "findings_total"),
    open_findings: parser.number(record, "open_findings"),
    overdue_findings: parser.number(record, "overdue_findings"),
    open_findings_by_severity: parseCounts(severity, reportFindingSeverities),
    actions_total: parser.number(record, "actions_total"),
    open_actions: parser.number(record, "open_actions"),
    overdue_actions: parser.number(record, "overdue_actions"),
    due_soon_actions: parser.number(record, "due_soon_actions"),
    actions_by_status: parseCounts(actionsByStatus, reportActionStatuses),
  };
}

function parseApprovalQueue(value: unknown): ApprovalQueueSummary {
  const record = parser.record(value);
  return {
    audit_plans_pending: parser.number(record, "audit_plans_pending"),
    action_closures_pending: parser.number(record, "action_closures_pending"),
    risk_acceptances_pending: parser.number(record, "risk_acceptances_pending"),
    total_pending: parser.number(record, "total_pending"),
  };
}

function parseSoASummary(value: unknown): SoASummary {
  const record = parser.record(value);
  return {
    total: parser.number(record, "total"),
    applicable: parser.number(record, "applicable"),
    not_applicable: parser.number(record, "not_applicable"),
    not_assessed: parser.number(record, "not_assessed"),
    approved: parser.number(record, "approved"),
    approval_rate_percent: nullableNumber(record, "approval_rate_percent"),
  };
}

function parseRemediationSummary(value: unknown): RemediationSummary {
  const record = parser.record(value);
  return {
    total: parser.number(record, "total"),
    open: parser.number(record, "open"),
    overdue_open: parser.number(record, "overdue_open"),
    resolved: parser.number(record, "resolved"),
  };
}

function parseReportItem(value: unknown): ReportItem {
  const record = parser.record(value);
  return {
    kind: oneOf(record.kind, reportItemKinds),
    id: parser.string(record, "id"),
    code: parser.string(record, "code"),
    title: parser.string(record, "title"),
    status: parser.string(record, "status"),
    due_date: parser.nullableString(record, "due_date"),
    owner: parser.nullableString(record, "owner"),
    detail: parser.nullableString(record, "detail"),
    href: parser.string(record, "href"),
    days_until_due: nullableNumber(record, "days_until_due"),
  };
}

function parseRecentActivity(value: unknown): RecentActivityItem {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    action: parser.string(record, "action"),
    entity_type: parser.string(record, "entity_type"),
    entity_id: parser.nullableString(record, "entity_id"),
    actor_display_name: parser.nullableString(record, "actor_display_name"),
    occurred_at: parser.string(record, "occurred_at"),
  };
}

function parseDashboard(value: unknown): DashboardData {
  const record = parser.record(value);
  if (
    !Array.isArray(record.overdue_items) ||
    !Array.isArray(record.upcoming_items) ||
    !Array.isArray(record.recent_activity)
  ) {
    throw parser.fail();
  }
  return {
    generated_at: parser.string(record, "generated_at"),
    as_of_date: parser.string(record, "as_of_date"),
    window_days: parser.number(record, "window_days"),
    controls: parseControlSummary(record.controls),
    risks: parseRiskSummary(record.risks),
    evidence: parseEvidenceSummary(record.evidence),
    documents: parseDocumentSummary(record.documents),
    audits: parseAuditSummary(record.audits),
    approvals: parseApprovalQueue(record.approvals),
    soa: parseSoASummary(record.soa),
    remediation: parseRemediationSummary(record.remediation),
    overdue_items: record.overdue_items.map(parseReportItem),
    upcoming_items: record.upcoming_items.map(parseReportItem),
    recent_activity: record.recent_activity.map(parseRecentActivity),
  };
}

function parseReportRecord(value: unknown): ReportRecord {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    code: parser.string(record, "code"),
    title: parser.string(record, "title"),
    status: parser.string(record, "status"),
    owner: parser.nullableString(record, "owner"),
    due_date: parser.nullableString(record, "due_date"),
    detail: parser.nullableString(record, "detail"),
    href: parser.string(record, "href"),
  };
}

function parseDrilldown(value: unknown): DrilldownData {
  const record = parser.record(value);
  if (!Array.isArray(record.items)) {
    throw parser.fail();
  }
  return {
    category: oneOf(record.category, reportCategories),
    filter: parser.string(record, "filter"),
    generated_at: parser.string(record, "generated_at"),
    total: parser.number(record, "total"),
    items: record.items.map(parseReportRecord),
  };
}

function parseMetricDefinition(value: unknown): MetricDefinition {
  const record = parser.record(value);
  return {
    key: parser.string(record, "key"),
    label: parser.string(record, "label"),
    category: parser.string(record, "category"),
    formula: parser.string(record, "formula"),
    notes: parser.string(record, "notes"),
    source: parser.string(record, "source"),
  };
}

export async function fetchDashboard(
  organizationId: string,
  windowDays = 30,
): Promise<DashboardData> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/reports/dashboard?window_days=${encodeURIComponent(String(windowDays))}`,
  );
  return parseDashboard(raw);
}

export async function fetchDrilldown(
  organizationId: string,
  category: ReportCategory,
  filter: string,
  windowDays = 30,
): Promise<DrilldownData> {
  const params = new URLSearchParams({
    category,
    filter,
    window_days: String(windowDays),
  });
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/reports/drilldown?${params.toString()}`,
  );
  return parseDrilldown(raw);
}

export async function fetchMetricDefinitions(organizationId: string): Promise<MetricDefinition[]> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/reports/metric-definitions`,
  );
  return parser.items(raw).map(parseMetricDefinition);
}

export async function exportReportCsv(
  organizationId: string,
  reportName: ReportExportName,
): Promise<Blob> {
  const headers = new Headers({ Accept: "text/csv" });
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }

  const path = `${organizationPath(organizationId)}/reports/exports/${encodeURIComponent(reportName)}.csv`;
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      headers,
      credentials: "same-origin",
    });
  } catch (error) {
    throw new ApiError("The API is not reachable. Check that the backend is running.", {
      status: null,
      code: "network_error",
      requestId: null,
      cause: error,
    });
  }

  const requestId = response.headers.get("X-Request-ID");
  let data: unknown = null;
  if (response.headers.get("content-type")?.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}

export async function exportDashboardPdf(organizationId: string, windowDays = 30): Promise<Blob> {
  const headers = new Headers({ Accept: "application/pdf" });
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }

  const path = `${organizationPath(organizationId)}/reports/dashboard/export.pdf?window_days=${encodeURIComponent(String(windowDays))}`;
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      headers,
      credentials: "same-origin",
    });
  } catch (error) {
    throw new ApiError("The API is not reachable. Check that the backend is running.", {
      status: null,
      code: "network_error",
      requestId: null,
      cause: error,
    });
  }

  const requestId = response.headers.get("X-Request-ID");
  let data: unknown = null;
  if (response.headers.get("content-type")?.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}

export const reportScheduleFormats = ["pdf", "csv"] as const;
export type ReportScheduleFormat = (typeof reportScheduleFormats)[number];

export const reportScheduleCadences = ["daily", "weekly", "monthly"] as const;
export type ReportScheduleCadence = (typeof reportScheduleCadences)[number];

export const reportScheduleReportTypes = [
  "dashboard",
  "controls",
  "risks",
  "evidence",
  "documents",
  "audits",
  "audit_controls",
  "findings",
  "actions",
] as const;
export type ReportScheduleReportType = (typeof reportScheduleReportTypes)[number];

export interface ReportSchedule {
  id: string;
  name: string;
  report_type: ReportScheduleReportType;
  format: ReportScheduleFormat;
  cadence: ReportScheduleCadence;
  hour_utc: number;
  enabled: boolean;
  next_run_at: string;
  last_run_at: string | null;
  created_by_membership_id: string;
  created_at: string;
  updated_at: string;
}

export interface ReportScheduleInput {
  name: string;
  report_type: ReportScheduleReportType;
  format: ReportScheduleFormat;
  cadence: ReportScheduleCadence;
  hour_utc: number;
  enabled: boolean;
}

export type ReportScheduleUpdateInput = Partial<ReportScheduleInput>;

function parseReportSchedule(value: unknown): ReportSchedule {
  const record = parser.record(value);
  if (typeof record.enabled !== "boolean") {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    name: parser.string(record, "name"),
    report_type: oneOf(record.report_type, reportScheduleReportTypes),
    format: oneOf(record.format, reportScheduleFormats),
    cadence: oneOf(record.cadence, reportScheduleCadences),
    hour_utc: parser.number(record, "hour_utc"),
    enabled: record.enabled,
    next_run_at: parser.string(record, "next_run_at"),
    last_run_at: parser.nullableString(record, "last_run_at"),
    created_by_membership_id: parser.string(record, "created_by_membership_id"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

export async function fetchReportSchedules(organizationId: string): Promise<ReportSchedule[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/reports/schedules`);
  return parser.items(raw).map(parseReportSchedule);
}

export async function createReportSchedule(
  organizationId: string,
  input: ReportScheduleInput,
  csrfToken: string | null,
): Promise<ReportSchedule> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/reports/schedules`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseReportSchedule(raw);
}

export async function updateReportSchedule(
  organizationId: string,
  scheduleId: string,
  input: ReportScheduleUpdateInput,
  csrfToken: string | null,
): Promise<ReportSchedule> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/reports/schedules/${encodeURIComponent(scheduleId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseReportSchedule(raw);
}

export async function deleteReportSchedule(
  organizationId: string,
  scheduleId: string,
  csrfToken: string | null,
): Promise<void> {
  await apiRequest<void>(
    `${organizationPath(organizationId)}/reports/schedules/${encodeURIComponent(scheduleId)}`,
    { method: "DELETE", csrfToken },
  );
}
