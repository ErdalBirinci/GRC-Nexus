import { vi } from "vitest";

import type {
  ActionComment,
  ActionEvidenceLink,
  ActionItem,
  AuditApprovalDecision,
  AuditControl,
  AuditDetail,
  AuditSummary,
  AuditTest,
  EvidenceRef,
  Finding,
} from "../api/audits";
import type { Control } from "../api/isms";
import type { OrganizationListItem } from "../api/organizations";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const adminId = "bbbbbbbb-bbbb-4bbb-8bbb-000000000001";
const memberId = "bbbbbbbb-bbbb-4bbb-8bbb-000000000002";
const auditorId = "bbbbbbbb-bbbb-4bbb-8bbb-000000000003";

const adminRef = { id: adminId, display_name: "Avery Admin", email: "admin@synthetic-acme.test" };
const memberRef = {
  id: memberId,
  display_name: "Morgan Member",
  email: "morgan@synthetic-acme.test",
};
const auditorRef = {
  id: auditorId,
  display_name: "Riley Auditor",
  email: "riley@synthetic-acme.test",
};

const auditId = "a1a1a1a1-a1a1-41a1-81a1-000000000001";
const createdAuditId = "a1a1a1a1-a1a1-41a1-81a1-000000000010";
const findingOneId = "f1f1f1f1-f1f1-41f1-81f1-000000000001";
const findingTwoId = "f1f1f1f1-f1f1-41f1-81f1-000000000002";
const controlOneId = "34343434-3434-4343-8343-000000000001";
const controlTwoId = "34343434-3434-4343-8343-000000000002";
const controlThreeId = "34343434-3434-4343-8343-000000000003";
const evidenceOneId = "e4e4e4e4-e4e4-44e4-84e4-000000000001";
const evidenceTwoId = "e4e4e4e4-e4e4-44e4-84e4-000000000002";
const actionMemberId = "acacacac-acac-4cac-8cac-000000000001";
const actionOverdueId = "acacacac-acac-4cac-8cac-000000000002";
const actionCompletedId = "acacacac-acac-4cac-8cac-000000000003";
const actionPendingApproveId = "acacacac-acac-4cac-8cac-000000000004";
const actionPendingRejectId = "acacacac-acac-4cac-8cac-000000000005";
const createdActionId = "acacacac-acac-4cac-8cac-000000000010";

export const auditTestIds = {
  auditId,
  createdAuditId,
  findingOneId,
  findingTwoId,
  controlOneId,
  controlTwoId,
  controlThreeId,
  evidenceOneId,
  evidenceTwoId,
  actionMemberId,
  actionOverdueId,
  actionCompletedId,
  actionPendingApproveId,
  actionPendingRejectId,
  createdActionId,
  adminId,
  memberId,
  auditorId,
};

export interface AuditApiFailure {
  status: number;
  code: string;
  message: string;
  requestId?: string;
}

export interface AuditApiOptions {
  session?: boolean;
  permissions?: string[];
  membershipId?: string;
  actionUpdateError?: AuditApiFailure;
}

const controlOne: Control = {
  id: controlOneId,
  control_code: "ACME-CTL-001",
  title: "Access review control",
  description: "Quarterly review of synthetic user access.",
  control_domain: "Access management",
  control_type: "Preventive",
  owner: adminRef,
  implementation_status: "implemented",
  review_date: "2027-06-30",
  mapping_count: 1,
  created_at: "2026-01-05T09:00:00Z",
  updated_at: "2026-01-10T09:00:00Z",
};

const controlTwo: Control = {
  id: controlTwoId,
  control_code: "ACME-CTL-002",
  title: "Backup monitoring",
  description: "Monitor synthetic backup job completion and failures.",
  control_domain: "Operations",
  control_type: "Detective",
  owner: memberRef,
  implementation_status: "not_assessed",
  review_date: "2027-03-31",
  mapping_count: 0,
  created_at: "2026-01-05T09:00:00Z",
  updated_at: "2026-01-10T09:00:00Z",
};

const controlThree: Control = {
  id: controlThreeId,
  control_code: "ACME-CTL-003",
  title: "Incident tabletop exercise",
  description: "Run a synthetic tabletop incident response exercise.",
  control_domain: "Incident management",
  control_type: "Corrective",
  owner: auditorRef,
  implementation_status: "planned",
  review_date: "2027-09-30",
  mapping_count: 0,
  created_at: "2026-01-05T09:00:00Z",
  updated_at: "2026-01-10T09:00:00Z",
};

function controlRef(control: Control) {
  return {
    id: control.id,
    control_code: control.control_code,
    title: control.title,
    implementation_status: control.implementation_status,
    control_domain: control.control_domain,
  };
}

const evidenceOptions: EvidenceRef[] = [
  { id: evidenceOneId, title: "Synthetic access review sample", status: "submitted" },
  { id: evidenceTwoId, title: "Synthetic backup monitoring configuration", status: "reviewed" },
];

function buildAudit(overrides: Partial<AuditDetail> = {}): AuditDetail {
  const audit: AuditDetail = {
    id: auditId,
    audit_code: "ACME-AUD-001",
    title: "Synthetic access and backup audit",
    audit_type: "internal",
    scope: "Synthetic access review and backup monitoring controls.",
    criteria: "Synthetic internal control baseline 2026.1.",
    lead_auditor: auditorRef,
    planned_start: "2027-02-01",
    planned_end: "2027-02-15",
    status: "planned",
    approval_status: "approved",
    approval_note: null,
    approved_by: adminRef,
    approved_at: "2026-12-01T10:00:00Z",
    control_count: 2,
    test_count: 0,
    finding_count: 2,
    open_finding_count: 2,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    controls: [
      {
        id: "c1c1c1c1-c1c1-41c1-81c1-000000000001",
        audit_id: auditId,
        control: controlRef(controlOne),
        test_status: "not_tested",
        notes: null,
        created_at: "2026-12-01T09:05:00Z",
        updated_at: "2026-12-01T09:05:00Z",
      },
      {
        id: "c1c1c1c1-c1c1-41c1-81c1-000000000002",
        audit_id: auditId,
        control: controlRef(controlTwo),
        test_status: "not_tested",
        notes: null,
        created_at: "2026-12-01T09:05:00Z",
        updated_at: "2026-12-01T09:05:00Z",
      },
    ],
    tests: [],
    findings: [
      {
        id: findingOneId,
        finding_code: "ACME-FND-001",
        audit: {
          id: auditId,
          audit_code: "ACME-AUD-001",
          title: "Synthetic access and backup audit",
        },
        control: controlRef(controlTwo),
        title: "Backup failure alerts are missing",
        description: "Synthetic finding: failed backup jobs do not raise an alert.",
        severity: "high",
        root_cause: "Monitoring configuration does not include failed job alerts.",
        owner: memberRef,
        due_date: "2027-03-31",
        status: "ready_for_closure",
        closure_notes: null,
        closed_by: null,
        closed_at: null,
        action_count: 0,
        open_action_count: 0,
        created_at: "2026-12-02T09:00:00Z",
        updated_at: "2026-12-02T09:00:00Z",
      },
      {
        id: findingTwoId,
        finding_code: "ACME-FND-002",
        audit: {
          id: auditId,
          audit_code: "ACME-AUD-001",
          title: "Synthetic access and backup audit",
        },
        control: controlRef(controlOne),
        title: "Access review sample is incomplete",
        description: "Synthetic finding: one user group was omitted from the review.",
        severity: "medium",
        root_cause: null,
        owner: auditorRef,
        due_date: "2027-04-15",
        status: "open",
        closure_notes: null,
        closed_by: null,
        closed_at: null,
        action_count: 1,
        open_action_count: 1,
        created_at: "2026-12-03T09:00:00Z",
        updated_at: "2026-12-03T09:00:00Z",
      },
    ],
    ...overrides,
  };
  return audit;
}

function summarize(audit: AuditDetail): AuditSummary {
  return {
    id: audit.id,
    audit_code: audit.audit_code,
    title: audit.title,
    audit_type: audit.audit_type,
    scope: audit.scope,
    criteria: audit.criteria,
    lead_auditor: audit.lead_auditor,
    planned_start: audit.planned_start,
    planned_end: audit.planned_end,
    status: audit.status,
    approval_status: audit.approval_status,
    approval_note: audit.approval_note,
    approved_by: audit.approved_by,
    approved_at: audit.approved_at,
    control_count: audit.control_count,
    test_count: audit.test_count,
    finding_count: audit.finding_count,
    open_finding_count: audit.open_finding_count,
    created_at: audit.created_at,
    updated_at: audit.updated_at,
  };
}

function buildActions(): ActionItem[] {
  const findingOneAction: ActionItem = {
    id: actionMemberId,
    action_code: "ACT-0001",
    title: "Configure synthetic backup failure alert",
    description: "Add a synthetic alert for failed backup jobs and document the test.",
    source_type: "finding",
    finding: {
      id: findingOneId,
      finding_code: "ACME-FND-001",
      title: "Backup failure alerts are missing",
    },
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
    comments: [
      {
        id: "c0c0c0c0-c0c0-40c0-80c0-000000000001",
        action_id: actionMemberId,
        author: memberRef,
        comment: "Drafted the synthetic alert rule and scheduled a test window.",
        created_at: "2026-12-05T09:00:00Z",
      },
    ],
    evidence_links: [],
    created_at: "2026-12-04T09:00:00Z",
    updated_at: "2026-12-05T09:00:00Z",
  };
  const overdueAction: ActionItem = {
    id: actionOverdueId,
    action_code: "ACT-0002",
    title: "Review synthetic access rights",
    description: "Confirm the synthetic access review includes all user groups.",
    source_type: "manual",
    finding: null,
    owner: adminRef,
    priority: "medium",
    status: "in_progress",
    progress_percent: 50,
    due_date: "2026-12-20",
    due_state: "overdue",
    completed_at: null,
    closure_requested_by: null,
    closure_requested_at: null,
    closure_decided_by: null,
    closure_decided_at: null,
    closure_note: null,
    comments: [],
    evidence_links: [
      {
        id: "e1e1e1e1-e1e1-41e1-81e1-000000000001",
        action_id: actionOverdueId,
        evidence: evidenceOptions[1] as EvidenceRef,
        linked_by: adminRef,
        created_at: "2026-12-06T09:00:00Z",
      },
    ],
    created_at: "2026-12-04T09:00:00Z",
    updated_at: "2026-12-06T09:00:00Z",
  };
  const completedAction: ActionItem = {
    id: actionCompletedId,
    action_code: "ACT-0003",
    title: "Complete synthetic tabletop exercise",
    description: "Run and document the synthetic incident response tabletop exercise.",
    source_type: "manual",
    finding: null,
    owner: memberRef,
    priority: "low",
    status: "completed",
    progress_percent: 100,
    due_date: "2026-12-01",
    due_state: "not_applicable",
    completed_at: "2026-12-01T12:00:00Z",
    closure_requested_by: memberRef,
    closure_requested_at: "2026-12-01T11:00:00Z",
    closure_decided_by: adminRef,
    closure_decided_at: "2026-12-01T12:00:00Z",
    closure_note: "Synthetic closure evidence verified.",
    comments: [],
    evidence_links: [],
    created_at: "2026-11-20T09:00:00Z",
    updated_at: "2026-12-01T12:00:00Z",
  };
  const pendingApproveAction: ActionItem = {
    id: actionPendingApproveId,
    action_code: "ACT-0004",
    title: "Update synthetic supplier register",
    description: "Refresh the synthetic supplier contact list and review date.",
    source_type: "manual",
    finding: null,
    owner: memberRef,
    priority: "medium",
    status: "pending_approval",
    progress_percent: 100,
    due_date: "2027-04-15",
    due_state: "scheduled",
    completed_at: null,
    closure_requested_by: memberRef,
    closure_requested_at: "2026-12-10T09:00:00Z",
    closure_decided_by: null,
    closure_decided_at: null,
    closure_note: null,
    comments: [],
    evidence_links: [],
    created_at: "2026-11-25T09:00:00Z",
    updated_at: "2026-12-10T09:00:00Z",
  };
  const pendingRejectAction: ActionItem = {
    id: actionPendingRejectId,
    action_code: "ACT-0005",
    title: "Archive synthetic vendor reviews",
    description: "Archive the completed synthetic vendor review records.",
    source_type: "manual",
    finding: null,
    owner: memberRef,
    priority: "low",
    status: "pending_approval",
    progress_percent: 100,
    due_date: "2027-04-30",
    due_state: "scheduled",
    completed_at: null,
    closure_requested_by: memberRef,
    closure_requested_at: "2026-12-11T09:00:00Z",
    closure_decided_by: null,
    closure_decided_at: null,
    closure_note: null,
    comments: [],
    evidence_links: [],
    created_at: "2026-11-26T09:00:00Z",
    updated_at: "2026-12-11T09:00:00Z",
  };
  return [
    findingOneAction,
    overdueAction,
    completedAction,
    pendingApproveAction,
    pendingRejectAction,
  ];
}

const defaultPermissions = [
  "organization.read",
  "user.read",
  "audit_program.read",
  "audit_program.manage",
  "finding.close",
  "action.read",
  "action.manage",
  "action.approve",
  "report.export",
];

export function stubAuditApi(options: AuditApiOptions = {}) {
  const permissions = options.permissions ?? defaultPermissions;
  const selfMembershipId = options.membershipId ?? adminId;
  const selfRef =
    selfMembershipId === memberId
      ? memberRef
      : selfMembershipId === auditorId
        ? auditorRef
        : adminRef;
  const base = `/api/v1/organizations/${testOrganizationId}`;

  const memberships = [adminRef, memberRef, auditorRef].map((ref, index) => ({
    id: ref.id,
    user_id: `cccccccc-cccc-4ccc-8ccc-00000000000${index + 1}`,
    email: ref.email,
    display_name: ref.display_name,
    user_status: "active",
    status: "active" as const,
    joined_at: "2026-01-01T09:00:00Z",
    roles: [{ id: `aaaaaaaa-aaaa-4aaa-8aaa-00000000000${index + 1}`, name: "Role" }],
  }));

  const organizations: OrganizationListItem[] = [
    {
      id: testOrganizationId,
      name: "Synthetic Acme",
      slug: "synthetic-acme",
      status: "active",
      timezone: "UTC",
      default_locale: "en",
      created_at: "2026-01-01T09:00:00Z",
      updated_at: "2026-01-02T09:00:00Z",
      membership_id: selfMembershipId,
    },
  ];

  const audits: AuditDetail[] = [buildAudit()];
  const actions: ActionItem[] = buildActions();
  const controls: Control[] = [controlOne, controlTwo, controlThree];

  const fail = (failure: AuditApiFailure) => {
    const requestId = failure.requestId ?? "req-audit-test";
    return jsonResponse(
      { error: { code: failure.code, message: failure.message, request_id: requestId } },
      { status: failure.status, headers: { "X-Request-ID": requestId } },
    );
  };

  const findAudit = (id: string) => audits.find((audit) => audit.id === id);
  const findAction = (id: string) => actions.find((action) => action.id === id);

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const method = (init?.method ?? "GET").toUpperCase();
    const bodyText = typeof init?.body === "string" ? init.body : "";

    if (path === "/api/v1/auth/session" && method === "GET") {
      if (options.session === false) {
        return Promise.resolve(
          fail({
            status: 401,
            code: "authentication_required",
            message: "Authentication is required.",
          }),
        );
      }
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
      return Promise.resolve(jsonResponse({ items: organizations }));
    }

    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }

    if (path === `${base}/memberships` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: memberships }));
    }

    if (path === `${base}/controls` && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: controls.map((control) => ({
            ...control,
            created_at: control.created_at,
            updated_at: control.updated_at,
          })),
          total: controls.length,
          page: 1,
          page_size: 100,
        }),
      );
    }

    if (path === `${base}/action-evidence-options` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: evidenceOptions }));
    }

    if (path === `${base}/audits` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: audits.map(summarize) }));
    }

    if (path === `${base}/audits` && method === "POST") {
      const body = JSON.parse(bodyText) as AuditDetail;
      const created = buildAudit({
        id: createdAuditId,
        audit_code: body.audit_code.toUpperCase(),
        title: body.title,
        audit_type: body.audit_type,
        scope: body.scope,
        criteria: body.criteria,
        lead_auditor: auditorRef,
        planned_start: body.planned_start,
        planned_end: body.planned_end,
        status: "planned",
        approval_status: "pending",
        approval_note: null,
        approved_by: null,
        approved_at: null,
        control_count: 0,
        test_count: 0,
        finding_count: 0,
        open_finding_count: 0,
        controls: [],
        tests: [],
        findings: [],
        created_at: "2026-12-10T09:00:00Z",
        updated_at: "2026-12-10T09:00:00Z",
      });
      audits.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }

    const auditDetailMatch = path.match(new RegExp(`^${base}/audits/([^/]+)$`));
    if (auditDetailMatch && method === "GET") {
      const audit = findAudit(auditDetailMatch[1] ?? "");
      if (!audit) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      return Promise.resolve(jsonResponse(audit));
    }

    if (auditDetailMatch && method === "PATCH") {
      const audit = findAudit(auditDetailMatch[1] ?? "");
      if (!audit) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as {
        status?: AuditDetail["status"];
        scope?: string;
        resubmit_plan?: boolean;
      };
      if (body.resubmit_plan) {
        if (audit.status !== "planned" || audit.approval_status !== "rejected") {
          return Promise.resolve(
            fail({
              status: 409,
              code: "conflict",
              message: "The audit plan cannot be resubmitted.",
            }),
          );
        }
        audit.approval_status = "pending";
        audit.approval_note = null;
        audit.approved_by = null;
        audit.approved_at = null;
      }
      if (body.scope && body.scope !== audit.scope) {
        audit.scope = body.scope;
        if (audit.status === "planned") {
          audit.approval_status = "pending";
          audit.approval_note = null;
          audit.approved_by = null;
          audit.approved_at = null;
        }
      }
      if (body.status === "in_progress" && audit.approval_status !== "approved") {
        return Promise.resolve(
          fail({
            status: 409,
            code: "audit_approval_required",
            message: "Approve the audit plan before starting the audit.",
          }),
        );
      }
      if (body.status) {
        audit.status = body.status;
      }
      audit.updated_at = "2026-12-11T09:00:00Z";
      return Promise.resolve(jsonResponse(audit));
    }

    const auditApprovalMatch = path.match(new RegExp(`^${base}/audits/([^/]+)/approval$`));
    if (auditApprovalMatch && method === "POST") {
      const audit = findAudit(auditApprovalMatch[1] ?? "");
      if (!audit) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as {
        decision: AuditApprovalDecision;
        note?: string | null;
      };
      const note = body.note?.trim() || null;
      if (body.decision === "rejected" && note === null) {
        return Promise.resolve(
          fail({
            status: 422,
            code: "validation_error",
            message: "A note is required when rejecting an audit plan.",
          }),
        );
      }
      if (audit.status !== "planned" || audit.approval_status !== "pending") {
        return Promise.resolve(
          fail({
            status: 409,
            code: "conflict",
            message: "This audit plan has already been decided.",
          }),
        );
      }
      audit.approval_status = body.decision;
      audit.approval_note = note;
      audit.approved_by = selfRef;
      audit.approved_at = "2026-12-12T10:00:00Z";
      audit.updated_at = "2026-12-12T10:00:00Z";
      return Promise.resolve(jsonResponse(audit));
    }

    const auditControlMatch = path.match(new RegExp(`^${base}/audits/([^/]+)/controls/([^/]+)$`));
    if (auditControlMatch && method === "PUT") {
      const audit = findAudit(auditControlMatch[1] ?? "");
      const controlId = auditControlMatch[2] ?? "";
      const control = controls.find((item) => item.id === controlId);
      if (!audit || !control) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const existing = audit.controls.find((item) => item.control.id === control.id);
      const link: AuditControl = existing ?? {
        id: `c1c1c1c1-c1c1-41c1-81c1-${String(audit.controls.length + 1).padStart(12, "0")}`,
        audit_id: audit.id,
        control: controlRef(control),
        test_status: "not_tested",
        notes: null,
        created_at: "2026-12-11T09:00:00Z",
        updated_at: "2026-12-11T09:00:00Z",
      };
      if (!existing) {
        audit.controls.push(link);
      }
      audit.control_count = audit.controls.length;
      return Promise.resolve(jsonResponse(link));
    }

    if (auditControlMatch && method === "DELETE") {
      const audit = findAudit(auditControlMatch[1] ?? "");
      if (!audit) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      audit.controls = audit.controls.filter(
        (item) => item.control.id !== (auditControlMatch[2] ?? ""),
      );
      audit.control_count = audit.controls.length;
      return Promise.resolve(new Response(null, { status: 204 }));
    }

    const auditTestsMatch = path.match(new RegExp(`^${base}/audits/([^/]+)/tests$`));
    if (auditTestsMatch && method === "POST") {
      const audit = findAudit(auditTestsMatch[1] ?? "");
      if (!audit) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as {
        control_id: string;
        test_objective: string;
        test_procedure: string;
        result: AuditTest["result"];
        notes?: string | null;
        evidence_id?: string | null;
      };
      const scopeControl = audit.controls.find((item) => item.control.id === body.control_id);
      const control = controls.find((item) => item.id === body.control_id);
      if (!scopeControl || !control) {
        return Promise.resolve(
          fail({ status: 409, code: "conflict", message: "Control is not in the audit scope." }),
        );
      }
      const test: AuditTest = {
        id: "a2a2a2a2-a2a2-42a2-82a2-000000000001",
        audit_id: audit.id,
        control: controlRef(control),
        test_objective: body.test_objective,
        test_procedure: body.test_procedure,
        result: body.result,
        tested_by: body.result === "not_tested" ? null : selfRef,
        tested_at: body.result === "not_tested" ? null : "2026-12-12T09:00:00Z",
        notes: body.notes ?? null,
        evidence: evidenceOptions.find((evidence) => evidence.id === body.evidence_id) ?? null,
        created_at: "2026-12-12T09:00:00Z",
        updated_at: "2026-12-12T09:00:00Z",
      };
      audit.tests.push(test);
      audit.test_count = audit.tests.length;
      scopeControl.test_status =
        body.result === "pass"
          ? "passed"
          : body.result === "fail"
            ? "failed"
            : body.result === "partial"
              ? "in_progress"
              : "not_tested";
      return Promise.resolve(jsonResponse(test, { status: 201 }));
    }

    const auditFindingsMatch = path.match(new RegExp(`^${base}/audits/([^/]+)/findings$`));
    if (auditFindingsMatch && method === "POST") {
      const audit = findAudit(auditFindingsMatch[1] ?? "");
      if (!audit) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as {
        finding_code?: string;
        title?: string;
        description?: string;
        severity?: Finding["severity"];
        control_id?: string | null;
        root_cause?: string | null;
        due_date?: string;
      };
      const control = controls.find((item) => item.id === body.control_id) ?? null;
      const finding: Finding = {
        id: "f1f1f1f1-f1f1-41f1-81f1-000000000010",
        finding_code: (body.finding_code ?? "FND-NEW").toUpperCase(),
        audit: { id: audit.id, audit_code: audit.audit_code, title: audit.title },
        control: control ? controlRef(control) : null,
        title: body.title ?? "",
        description: body.description ?? "",
        severity: body.severity ?? "medium",
        root_cause: body.root_cause ?? null,
        owner: memberRef,
        due_date: body.due_date ?? "2027-05-01",
        status: "open",
        closure_notes: null,
        closed_by: null,
        closed_at: null,
        action_count: 0,
        open_action_count: 0,
        created_at: "2026-12-12T09:00:00Z",
        updated_at: "2026-12-12T09:00:00Z",
      };
      audit.findings.push(finding);
      audit.finding_count = audit.findings.length;
      audit.open_finding_count = audit.findings.filter((item) => item.status !== "closed").length;
      return Promise.resolve(jsonResponse(finding, { status: 201 }));
    }

    const findingActionsMatch = path.match(new RegExp(`^${base}/findings/([^/]+)/actions$`));
    if (findingActionsMatch && method === "POST") {
      const audit = audits.find((entry) =>
        entry.findings.some((finding) => finding.id === (findingActionsMatch[1] ?? "")),
      );
      const finding = audit?.findings.find((item) => item.id === (findingActionsMatch[1] ?? ""));
      if (!audit || !finding) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as {
        title: string;
        description: string;
        priority: ActionItem["priority"];
        due_date: string;
      };
      const created: ActionItem = {
        id: createdActionId,
        action_code: "ACT-0004",
        title: body.title,
        description: body.description,
        source_type: "finding",
        finding: { id: finding.id, finding_code: finding.finding_code, title: finding.title },
        owner: memberRef,
        priority: body.priority,
        status: "open",
        progress_percent: 0,
        due_date: body.due_date,
        due_state: "scheduled",
        completed_at: null,
        closure_requested_by: null,
        closure_requested_at: null,
        closure_decided_by: null,
        closure_decided_at: null,
        closure_note: null,
        comments: [],
        evidence_links: [],
        created_at: "2026-12-12T10:00:00Z",
        updated_at: "2026-12-12T10:00:00Z",
      };
      actions.push(created);
      finding.action_count += 1;
      finding.open_action_count += 1;
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }

    const findingMatch = path.match(new RegExp(`^${base}/findings/([^/]+)$`));
    if (findingMatch && method === "PATCH") {
      const audit = audits.find((entry) =>
        entry.findings.some((finding) => finding.id === (findingMatch[1] ?? "")),
      );
      const finding = audit?.findings.find((item) => item.id === (findingMatch[1] ?? ""));
      if (!audit || !finding) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as {
        status?: Finding["status"];
        closure_notes?: string | null;
      };
      if (body.status === "closed") {
        if (!body.closure_notes?.trim()) {
          return Promise.resolve(
            fail({
              status: 422,
              code: "validation_error",
              message: "Closure notes are required to close a finding.",
            }),
          );
        }
        finding.status = "closed";
        finding.closure_notes = body.closure_notes.trim();
        finding.closed_by = selfRef;
        finding.closed_at = "2026-12-13T09:00:00Z";
      } else if (body.status === "open") {
        finding.status = "open";
        finding.closure_notes = null;
        finding.closed_by = null;
        finding.closed_at = null;
      } else if (body.status) {
        finding.status = body.status;
      }
      finding.updated_at = "2026-12-13T09:00:00Z";
      audit.open_finding_count = audit.findings.filter((item) => item.status !== "closed").length;
      return Promise.resolve(jsonResponse(finding));
    }

    if (path === `${base}/actions` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: actions }));
    }

    if (path === `${base}/actions` && method === "POST") {
      const body = JSON.parse(bodyText) as {
        action_code?: string | null;
        title: string;
        description: string;
        owner_membership_id: string;
        priority: ActionItem["priority"];
        due_date: string;
      };
      const owner =
        body.owner_membership_id === memberId
          ? memberRef
          : body.owner_membership_id === auditorId
            ? auditorRef
            : adminRef;
      const created: ActionItem = {
        id: createdActionId,
        action_code: body.action_code?.toUpperCase() ?? "ACT-ABC12345",
        title: body.title,
        description: body.description,
        source_type: "manual",
        finding: null,
        owner,
        priority: body.priority,
        status: "open",
        progress_percent: 0,
        due_date: body.due_date,
        due_state: "scheduled",
        completed_at: null,
        closure_requested_by: null,
        closure_requested_at: null,
        closure_decided_by: null,
        closure_decided_at: null,
        closure_note: null,
        comments: [],
        evidence_links: [],
        created_at: "2026-12-12T10:00:00Z",
        updated_at: "2026-12-12T10:00:00Z",
      };
      actions.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }

    const actionClosureMatch = path.match(new RegExp(`^${base}/actions/([^/]+)/closure-approval$`));
    if (actionClosureMatch && method === "POST") {
      const action = findAction(actionClosureMatch[1] ?? "");
      if (!action) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      if (action.status !== "pending_approval") {
        return Promise.resolve(
          fail({
            status: 409,
            code: "conflict",
            message: "Only an action waiting for closure approval can be decided.",
          }),
        );
      }
      if (action.closure_requested_by?.id === selfRef.id) {
        return Promise.resolve(
          fail({
            status: 403,
            code: "self_approval_forbidden",
            message:
              "The person who submitted this action for closure cannot approve or reject it.",
          }),
        );
      }
      const body = JSON.parse(bodyText) as {
        decision: "approved" | "rejected";
        note?: string | null;
      };
      const note = body.note?.trim() || null;
      if (body.decision === "rejected" && !note) {
        return Promise.resolve(
          fail({
            status: 422,
            code: "validation_error",
            message: "A note is required when rejecting an action closure.",
          }),
        );
      }
      action.closure_decided_by = selfRef;
      action.closure_decided_at = "2026-12-13T10:00:00Z";
      action.closure_note = note;
      if (body.decision === "approved") {
        action.status = "completed";
        action.completed_at = "2026-12-13T10:00:00Z";
        action.due_state = "not_applicable";
      } else {
        action.status = "in_progress";
        action.completed_at = null;
        action.due_state = "scheduled";
      }
      action.updated_at = "2026-12-13T10:00:00Z";
      return Promise.resolve(jsonResponse(action));
    }

    const actionMatch = path.match(new RegExp(`^${base}/actions/([^/]+)$`));
    if (actionMatch && method === "PATCH") {
      if (options.actionUpdateError) {
        return Promise.resolve(fail(options.actionUpdateError));
      }
      const action = findAction(actionMatch[1] ?? "");
      if (!action) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as Partial<ActionItem> & { owner_membership_id?: string };
      if (action.status === "pending_approval") {
        return Promise.resolve(
          fail({
            status: 409,
            code: "conflict",
            message:
              "This action is waiting for closure approval. An approver must decide it first.",
          }),
        );
      }
      if (action.status === "completed" || action.status === "cancelled") {
        return Promise.resolve(
          fail({
            status: 409,
            code: "conflict",
            message: "Completed or cancelled actions cannot be changed.",
          }),
        );
      }
      const nextStatus = body.status ?? action.status;
      const nextProgress = body.progress_percent ?? action.progress_percent;
      if (nextStatus === "completed") {
        return Promise.resolve(
          fail({
            status: 409,
            code: "conflict",
            message: "A completed action needs a second person to approve its closure.",
          }),
        );
      }
      if (nextStatus === "pending_approval") {
        if (body.progress_percent !== undefined && body.progress_percent !== 100) {
          return Promise.resolve(
            fail({
              status: 422,
              code: "validation_error",
              message: "An action submitted for closure approval must have 100% progress.",
            }),
          );
        }
        action.status = "pending_approval";
        action.progress_percent = 100;
        action.completed_at = null;
        action.closure_requested_by = selfRef;
        action.closure_requested_at = "2026-12-13T10:00:00Z";
        action.closure_decided_by = null;
        action.closure_decided_at = null;
        action.closure_note = null;
        action.due_state = "scheduled";
      } else {
        if (body.progress_percent === 100 && action.progress_percent !== 100) {
          return Promise.resolve(
            fail({
              status: 422,
              code: "validation_error",
              message: "Set the action status to pending approval when progress reaches 100%.",
            }),
          );
        }
        action.status = nextStatus;
        action.progress_percent = nextProgress;
        action.completed_at = null;
        action.due_state = nextStatus === "cancelled" ? "not_applicable" : "scheduled";
      }
      if (body.priority) {
        action.priority = body.priority;
      }
      if (body.due_date) {
        action.due_date = body.due_date;
      }
      if (body.owner_membership_id) {
        action.owner =
          body.owner_membership_id === memberId
            ? memberRef
            : body.owner_membership_id === auditorId
              ? auditorRef
              : adminRef;
      }
      action.updated_at = "2026-12-13T10:00:00Z";
      return Promise.resolve(jsonResponse(action));
    }

    const actionCommentsMatch = path.match(new RegExp(`^${base}/actions/([^/]+)/comments$`));
    if (actionCommentsMatch && method === "POST") {
      const action = findAction(actionCommentsMatch[1] ?? "");
      if (!action) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as { comment: string };
      const comment: ActionComment = {
        id: `c0c0c0c0-c0c0-40c0-80c0-${String(action.comments.length + 10).padStart(12, "0")}`,
        action_id: action.id,
        author: selfRef,
        comment: body.comment,
        created_at: "2026-12-13T11:00:00Z",
      };
      action.comments.push(comment);
      return Promise.resolve(jsonResponse(comment, { status: 201 }));
    }

    const actionEvidenceMatch = path.match(new RegExp(`^${base}/actions/([^/]+)/evidence$`));
    if (actionEvidenceMatch && method === "POST") {
      const action = findAction(actionEvidenceMatch[1] ?? "");
      if (!action) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      const body = JSON.parse(bodyText) as { evidence_id: string };
      const evidence = evidenceOptions.find((item) => item.id === body.evidence_id);
      if (!evidence) {
        return Promise.resolve(
          fail({ status: 422, code: "validation_error", message: "Evidence not found." }),
        );
      }
      if (action.evidence_links.some((link) => link.evidence.id === evidence.id)) {
        return Promise.resolve(
          fail({ status: 409, code: "conflict", message: "Evidence is already linked." }),
        );
      }
      const link: ActionEvidenceLink = {
        id: `e1e1e1e1-e1e1-41e1-81e1-${String(action.evidence_links.length + 10).padStart(12, "0")}`,
        action_id: action.id,
        evidence,
        linked_by: selfRef,
        created_at: "2026-12-13T11:30:00Z",
      };
      action.evidence_links.push(link);
      return Promise.resolve(jsonResponse(link, { status: 201 }));
    }

    const actionEvidenceDeleteMatch = path.match(
      new RegExp(`^${base}/actions/([^/]+)/evidence/([^/]+)$`),
    );
    if (actionEvidenceDeleteMatch && method === "DELETE") {
      const action = findAction(actionEvidenceDeleteMatch[1] ?? "");
      if (!action) {
        return Promise.resolve(fail({ status: 404, code: "not_found", message: "Not found." }));
      }
      action.evidence_links = action.evidence_links.filter(
        (link) => link.evidence.id !== actionEvidenceDeleteMatch[2],
      );
      return Promise.resolve(new Response(null, { status: 204 }));
    }

    const auditPackageMatch = path.match(new RegExp(`^${base}/audits/([^/]+)/package\\.zip$`));
    if (auditPackageMatch && method === "GET") {
      return Promise.resolve(
        new Response(new Blob([new Uint8Array([0x50, 0x4b, 0x03, 0x04])]), {
          status: 200,
          headers: { "Content-Type": "application/zip" },
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${path}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, audits, actions, evidenceOptions };
}
