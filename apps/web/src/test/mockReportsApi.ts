import { vi } from "vitest";

import type { ActionItem } from "../api/audits";
import type { DashboardData, DrilldownData, MetricDefinition } from "../api/reports";
import { jsonResponse } from "./mockApi";

export const reportTestIds = {
  organizationId: "11111111-1111-4111-8111-111111111111",
  adminMembershipId: "22222222-2222-4222-8222-222222222222",
  memberMembershipId: "33333333-3333-4333-8333-333333333333",
  actionOpenId: "44444444-4444-4444-8444-444444444444",
  actionOverdueId: "55555555-5555-4555-8555-555555555555",
  actionOtherId: "66666666-6666-4666-8666-666666666666",
  controlDrillId: "77777777-7777-4777-8777-777777777777",
};

const defaultPermissions = [
  "organization.read",
  "user.read",
  "control.read",
  "risk.read",
  "evidence.read",
  "document.read",
  "audit_program.read",
  "action.read",
  "report.read",
  "report.export",
];

const adminRef = {
  id: reportTestIds.adminMembershipId,
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};
const memberRef = {
  id: reportTestIds.memberMembershipId,
  display_name: "Morgan Member",
  email: "member@synthetic-acme.test",
};

export const reportDashboard: DashboardData = {
  generated_at: "2026-12-26T10:00:00Z",
  as_of_date: "2026-12-26",
  window_days: 30,
  controls: {
    total: 2,
    by_status: {
      not_assessed: 1,
      planned: 0,
      in_progress: 0,
      implemented: 1,
      not_applicable: 0,
      needs_improvement: 0,
    },
    implemented: 1,
    not_assessed: 1,
    needs_improvement: 0,
    assessment_coverage_percent: 50,
    implementation_rate_percent: 50,
    overdue_reviews: 0,
    upcoming_reviews: 1,
  },
  risks: {
    total: 2,
    open: 2,
    by_status: {
      identified: 0,
      assessing: 0,
      treatment_planned: 1,
      in_treatment: 1,
      accepted: 0,
      closed: 0,
    },
    high_residual: 1,
    unscored_residual: 0,
    overdue_treatments: 1,
  },
  evidence: {
    total: 1,
    by_status: {
      draft: 0,
      submitted: 1,
      reviewed: 0,
      rejected: 0,
      expired: 0,
      archived: 0,
    },
    overdue_reviews: 0,
    upcoming_reviews: 1,
  },
  documents: {
    total: 1,
    by_status: { draft: 1, in_review: 0, approved: 0, rejected: 0, retired: 0 },
    overdue_reviews: 0,
    upcoming_reviews: 0,
  },
  audits: {
    total: 1,
    by_status: { planned: 0, in_progress: 1, completed: 0, cancelled: 0 },
    audit_controls_total: 2,
    controls_passed: 1,
    controls_failed: 1,
    controls_not_tested: 0,
    test_pass_rate_percent: 50,
    findings_total: 1,
    open_findings: 1,
    overdue_findings: 1,
    open_findings_by_severity: { low: 0, medium: 0, high: 1, critical: 0 },
    actions_total: 3,
    open_actions: 2,
    overdue_actions: 1,
    due_soon_actions: 1,
    actions_by_status: {
      open: 1,
      in_progress: 1,
      blocked: 0,
      pending_approval: 0,
      completed: 1,
      cancelled: 0,
    },
  },
  approvals: {
    audit_plans_pending: 1,
    action_closures_pending: 0,
    risk_acceptances_pending: 1,
    total_pending: 2,
  },
  soa: {
    total: 120,
    applicable: 80,
    not_applicable: 30,
    not_assessed: 10,
    approved: 60,
    approval_rate_percent: 50,
  },
  remediation: { total: 3, open: 2, overdue_open: 1, resolved: 1 },
  overdue_items: [
    {
      kind: "action",
      id: reportTestIds.actionOverdueId,
      code: "ACT-0002",
      title: "Review synthetic access rights",
      status: "in_progress",
      due_date: "2026-12-20",
      owner: "Avery Admin",
      detail: "High priority",
      href: "/actions",
      days_until_due: -6,
    },
  ],
  upcoming_items: [
    {
      kind: "evidence",
      id: "88888888-8888-4888-8888-888888888888",
      code: "EVD-0001",
      title: "Synthetic access review sample",
      status: "submitted",
      due_date: "2027-01-05",
      owner: "Morgan Member",
      detail: "Review due soon",
      href: "/evidence",
      days_until_due: 10,
    },
  ],
  recent_activity: [
    {
      id: "99999999-9999-4999-8999-999999999999",
      action: "action.created",
      entity_type: "action",
      entity_id: reportTestIds.actionOpenId,
      actor_display_name: "Avery Admin",
      occurred_at: "2026-12-26T09:30:00Z",
    },
  ],
};

export const emptyDashboard: DashboardData = {
  generated_at: "2026-12-26T10:00:00Z",
  as_of_date: "2026-12-26",
  window_days: 30,
  controls: {
    total: 0,
    by_status: {
      not_assessed: 0,
      planned: 0,
      in_progress: 0,
      implemented: 0,
      not_applicable: 0,
      needs_improvement: 0,
    },
    implemented: 0,
    not_assessed: 0,
    needs_improvement: 0,
    assessment_coverage_percent: null,
    implementation_rate_percent: null,
    overdue_reviews: 0,
    upcoming_reviews: 0,
  },
  risks: {
    total: 0,
    open: 0,
    by_status: {
      identified: 0,
      assessing: 0,
      treatment_planned: 0,
      in_treatment: 0,
      accepted: 0,
      closed: 0,
    },
    high_residual: 0,
    unscored_residual: 0,
    overdue_treatments: 0,
  },
  evidence: {
    total: 0,
    by_status: {
      draft: 0,
      submitted: 0,
      reviewed: 0,
      rejected: 0,
      expired: 0,
      archived: 0,
    },
    overdue_reviews: 0,
    upcoming_reviews: 0,
  },
  documents: {
    total: 0,
    by_status: { draft: 0, in_review: 0, approved: 0, rejected: 0, retired: 0 },
    overdue_reviews: 0,
    upcoming_reviews: 0,
  },
  audits: {
    total: 0,
    by_status: { planned: 0, in_progress: 0, completed: 0, cancelled: 0 },
    audit_controls_total: 0,
    controls_passed: 0,
    controls_failed: 0,
    controls_not_tested: 0,
    test_pass_rate_percent: null,
    findings_total: 0,
    open_findings: 0,
    overdue_findings: 0,
    open_findings_by_severity: { low: 0, medium: 0, high: 0, critical: 0 },
    actions_total: 0,
    open_actions: 0,
    overdue_actions: 0,
    due_soon_actions: 0,
    actions_by_status: {
      open: 0,
      in_progress: 0,
      blocked: 0,
      pending_approval: 0,
      completed: 0,
      cancelled: 0,
    },
  },
  approvals: {
    audit_plans_pending: 0,
    action_closures_pending: 0,
    risk_acceptances_pending: 0,
    total_pending: 0,
  },
  soa: {
    total: 0,
    applicable: 0,
    not_applicable: 0,
    not_assessed: 0,
    approved: 0,
    approval_rate_percent: null,
  },
  remediation: { total: 0, open: 0, overdue_open: 0, resolved: 0 },
  overdue_items: [],
  upcoming_items: [],
  recent_activity: [],
};

export const reportMetricDefinitions: MetricDefinition[] = [
  {
    key: "control_implementation_rate",
    label: "Control implementation rate",
    category: "controls",
    formula: "Implemented controls / all controls * 100",
    notes: "Not assessed and not applicable controls are never counted as compliant.",
    source: "Controls register",
  },
  {
    key: "control_assessment_coverage",
    label: "Control assessment coverage",
    category: "controls",
    formula: "(All controls - not assessed controls) / all controls * 100",
    notes: "Not assessed controls are unknown and reduce coverage.",
    source: "Controls register",
  },
  {
    key: "audit_test_pass_rate",
    label: "Audit test pass rate",
    category: "audits",
    formula: "Passed audit control tests / (passed + failed) * 100",
    notes: "Not tested and in-progress tests are excluded.",
    source: "Audit controls",
  },
];

const manualAction: ActionItem = {
  id: reportTestIds.actionOpenId,
  action_code: "ACT-0001",
  title: "Configure synthetic backup failure alert",
  description: "Synthetic corrective action owned by the member.",
  source_type: "manual",
  finding: null,
  owner: memberRef,
  priority: "high",
  status: "open",
  progress_percent: 25,
  due_date: "2027-03-15",
  due_state: "scheduled",
  completed_at: null,
  closure_requested_by: null,
  closure_requested_at: null,
  closure_decided_by: null,
  closure_decided_at: null,
  closure_note: null,
  comments: [],
  evidence_links: [],
  created_at: "2026-11-20T09:00:00Z",
  updated_at: "2026-12-01T12:00:00Z",
};

const overdueAction: ActionItem = {
  ...manualAction,
  id: reportTestIds.actionOverdueId,
  action_code: "ACT-0002",
  title: "Review synthetic access rights",
  status: "in_progress",
  progress_percent: 50,
  due_date: "2026-12-20",
  due_state: "overdue",
};

const otherAction: ActionItem = {
  ...manualAction,
  id: reportTestIds.actionOtherId,
  action_code: "ACT-0003",
  title: "Complete synthetic tabletop exercise",
  owner: adminRef,
  status: "completed",
  progress_percent: 100,
  due_state: "not_applicable",
  completed_at: "2026-12-10T12:00:00Z",
  closure_requested_by: memberRef,
  closure_requested_at: "2026-12-10T11:00:00Z",
  closure_decided_by: adminRef,
  closure_decided_at: "2026-12-10T12:00:00Z",
  closure_note: "Synthetic closure evidence verified.",
};

export interface ReportsApiOptions {
  permissions?: string[];
  window?: number;
  empty?: boolean;
  membershipId?: string;
  dashboardError?: { status: number; code: string; message: string; requestId?: string };
  exportError?: { status: number; code: string; message: string; requestId?: string };
  actions?: ActionItem[];
}

export function stubReportsApi(options: ReportsApiOptions = {}) {
  const permissions = options.permissions ?? defaultPermissions;
  const selfMembershipId = options.membershipId ?? reportTestIds.adminMembershipId;
  const selfRef = selfMembershipId === memberRef.id ? memberRef : adminRef;
  const base = `/api/v1/organizations/${reportTestIds.organizationId}`;
  const dashboard = options.empty ? emptyDashboard : reportDashboard;
  const dashboardCalls: Array<{ windowDays: string | null }> = [];
  const drilldownCalls: Array<{ category: string | null; filter: string | null }> = [];
  const exportCalls: Array<{ path: string; headers: Headers }> = [];
  const actions = options.actions ?? [manualAction, overdueAction, otherAction];

  const fail = (failure: { status: number; code: string; message: string; requestId?: string }) => {
    const requestId = failure.requestId ?? "req-report-test";
    return jsonResponse(
      { error: { code: failure.code, message: failure.message, request_id: requestId } },
      { status: failure.status, headers: { "X-Request-ID": requestId } },
    );
  };

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const method = (init?.method ?? "GET").toUpperCase();

    if (path === "/api/v1/auth/session" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          user: {
            id: `cccccccc-cccc-4ccc-8ccc-${selfMembershipId.slice(-12)}`,
            subject: "dev-acme-admin",
            email: selfRef.email,
            display_name: selfRef.display_name,
          },
          csrf_token: "csrf-test-token",
          created_at: "2026-01-01T09:00:00Z",
          last_seen_at: "2026-01-01T10:00:00Z",
          expires_at: "2026-01-01T18:00:00Z",
        }),
      );
    }

    if (path === "/api/v1/organizations" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: [
            {
              id: reportTestIds.organizationId,
              name: "Synthetic Acme",
              slug: "synthetic-acme",
              status: "active",
              timezone: "UTC",
              default_locale: "en",
              created_at: "2026-01-01T09:00:00Z",
              updated_at: "2026-01-02T09:00:00Z",
              membership_id: selfMembershipId,
            },
          ],
        }),
      );
    }

    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }

    if (path === `${base}/actions` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: actions }));
    }

    if (path === `${base}/reports/dashboard` && method === "GET") {
      const windowDays = url.searchParams.get("window_days");
      dashboardCalls.push({ windowDays });
      if (options.dashboardError) {
        return Promise.resolve(fail(options.dashboardError));
      }
      const requestedWindow = Number(windowDays ?? "30");
      return Promise.resolve(
        jsonResponse({
          ...dashboard,
          window_days: requestedWindow,
          upcoming_items: dashboard.upcoming_items,
        }),
      );
    }

    if (path === `${base}/reports/metric-definitions` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: reportMetricDefinitions }));
    }

    if (path === `${base}/reports/drilldown` && method === "GET") {
      const category = url.searchParams.get("category");
      const filter = url.searchParams.get("filter");
      drilldownCalls.push({ category, filter });
      const allowedCategories = [
        "controls",
        "risks",
        "evidence",
        "documents",
        "audits",
        "audit_controls",
        "findings",
        "actions",
      ] as const;
      const resolvedCategory = allowedCategories.find((item) => item === category) ?? "controls";
      const body: DrilldownData = {
        category: resolvedCategory,
        filter: filter ?? "all",
        generated_at: "2026-12-26T10:00:00Z",
        total: 1,
        items: [
          {
            id: reportTestIds.controlDrillId,
            code: "ACME-CTL-002",
            title: "Backup monitoring",
            status: "not_assessed",
            owner: "Morgan Member",
            due_date: "2027-03-31",
            detail: "Operations",
            href: "/controls",
          },
        ],
      };
      return Promise.resolve(jsonResponse(body));
    }

    const exportMatch = path.match(new RegExp(`^${base}/reports/exports/([^/]+)\\.csv$`));
    if (exportMatch && method === "GET") {
      exportCalls.push({ path: urlString, headers: new Headers(init?.headers) });
      if (options.exportError) {
        return Promise.resolve(fail(options.exportError));
      }
      return Promise.resolve(
        new Response("Control code,Title\\nACME-CTL-001,Access review control\\n", {
          status: 200,
          headers: {
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": 'attachment; filename="grc-nexus-controls-synthetic-demo.csv"',
            "Cache-Control": "private, no-store",
            "X-Data-Classification": "synthetic-demo",
          },
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in reports test: ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, dashboardCalls, drilldownCalls, exportCalls };
}
