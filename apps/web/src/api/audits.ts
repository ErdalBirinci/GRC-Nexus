import { API_BASE_URL, ApiError, apiErrorFromEnvelope, apiRequest } from "./client";
import { getDevIdentity } from "./devIdentity";
import { createResponseParser } from "./parse";

export const auditTypes = ["internal", "external", "supplier", "certification"] as const;
export type AuditType = (typeof auditTypes)[number];

export const auditStatuses = ["planned", "in_progress", "completed", "cancelled"] as const;
export type AuditStatus = (typeof auditStatuses)[number];

export const auditApprovalStatuses = ["pending", "approved", "rejected"] as const;
export type AuditApprovalStatus = (typeof auditApprovalStatuses)[number];
export type AuditApprovalDecision = "approved" | "rejected";

export const auditControlTestStatuses = [
  "not_tested",
  "in_progress",
  "passed",
  "failed",
  "not_applicable",
] as const;
export type AuditControlTestStatus = (typeof auditControlTestStatuses)[number];

export const auditTestResults = ["not_tested", "pass", "fail", "partial"] as const;
export type AuditTestResult = (typeof auditTestResults)[number];

export const findingSeverities = ["low", "medium", "high", "critical"] as const;
export type FindingSeverity = (typeof findingSeverities)[number];

export const findingStatuses = ["open", "in_progress", "ready_for_closure", "closed"] as const;
export type FindingStatus = (typeof findingStatuses)[number];

export const actionPriorities = ["low", "medium", "high", "critical"] as const;
export type ActionPriority = (typeof actionPriorities)[number];

export const actionStatuses = [
  "open",
  "in_progress",
  "blocked",
  "pending_approval",
  "completed",
  "cancelled",
] as const;
export type ActionStatus = (typeof actionStatuses)[number];
export type ActionClosureDecision = "approved" | "rejected";

export const dueStates = ["not_set", "scheduled", "due_soon", "overdue", "not_applicable"] as const;
export type DueState = (typeof dueStates)[number];

export interface MembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface ControlRef {
  id: string;
  control_code: string;
  title: string;
  implementation_status: string;
  control_domain: string | null;
}

export interface AuditRef {
  id: string;
  audit_code: string;
  title: string;
}

export interface FindingRef {
  id: string;
  finding_code: string;
  title: string;
}

export interface EvidenceRef {
  id: string;
  title: string;
  status: string;
}

export interface AuditControl {
  id: string;
  audit_id: string;
  control: ControlRef;
  test_status: AuditControlTestStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditTest {
  id: string;
  audit_id: string;
  control: ControlRef;
  test_objective: string;
  test_procedure: string;
  result: AuditTestResult;
  tested_by: MembershipRef | null;
  tested_at: string | null;
  notes: string | null;
  evidence: EvidenceRef | null;
  created_at: string;
  updated_at: string;
}

export interface Finding {
  id: string;
  finding_code: string;
  audit: AuditRef;
  control: ControlRef | null;
  title: string;
  description: string;
  severity: FindingSeverity;
  root_cause: string | null;
  owner: MembershipRef;
  due_date: string;
  status: FindingStatus;
  closure_notes: string | null;
  closed_by: MembershipRef | null;
  closed_at: string | null;
  action_count: number;
  open_action_count: number;
  created_at: string;
  updated_at: string;
}

export interface AuditSummary {
  id: string;
  audit_code: string;
  title: string;
  audit_type: AuditType;
  scope: string;
  criteria: string;
  lead_auditor: MembershipRef;
  planned_start: string;
  planned_end: string;
  status: AuditStatus;
  approval_status: AuditApprovalStatus;
  approval_note: string | null;
  approved_by: MembershipRef | null;
  approved_at: string | null;
  control_count: number;
  test_count: number;
  finding_count: number;
  open_finding_count: number;
  created_at: string;
  updated_at: string;
}

export interface AuditDetail extends AuditSummary {
  controls: AuditControl[];
  tests: AuditTest[];
  findings: Finding[];
}

export interface ActionComment {
  id: string;
  action_id: string;
  author: MembershipRef;
  comment: string;
  created_at: string;
}

export interface ActionEvidenceLink {
  id: string;
  action_id: string;
  evidence: EvidenceRef;
  linked_by: MembershipRef;
  created_at: string;
}

export interface ActionItem {
  id: string;
  action_code: string;
  title: string;
  description: string;
  source_type: string;
  finding: FindingRef | null;
  owner: MembershipRef;
  priority: ActionPriority;
  status: ActionStatus;
  progress_percent: number;
  due_date: string;
  due_state: DueState;
  completed_at: string | null;
  closure_requested_by: MembershipRef | null;
  closure_requested_at: string | null;
  closure_decided_by: MembershipRef | null;
  closure_decided_at: string | null;
  closure_note: string | null;
  comments: ActionComment[];
  evidence_links: ActionEvidenceLink[];
  created_at: string;
  updated_at: string;
}

export interface AuditInput {
  audit_code: string;
  title: string;
  audit_type: AuditType;
  scope: string;
  criteria: string;
  lead_auditor_membership_id: string;
  planned_start: string;
  planned_end: string;
}

export interface AuditUpdateInput {
  title?: string;
  audit_type?: AuditType;
  scope?: string;
  criteria?: string;
  lead_auditor_membership_id?: string;
  planned_start?: string;
  planned_end?: string;
  status?: AuditStatus;
  resubmit_plan?: boolean;
}

export interface AuditApprovalInput {
  decision: AuditApprovalDecision;
  note?: string | null;
}

export interface AuditTestInput {
  control_id: string;
  test_objective: string;
  test_procedure: string;
  result: AuditTestResult;
  notes?: string | null;
  evidence_id?: string | null;
}

export interface FindingInput {
  finding_code: string;
  control_id: string | null;
  title: string;
  description: string;
  severity: FindingSeverity;
  root_cause: string | null;
  owner_membership_id: string;
  due_date: string;
}

export interface FindingUpdateInput {
  title?: string;
  description?: string;
  severity?: FindingSeverity;
  root_cause?: string | null;
  owner_membership_id?: string;
  due_date?: string;
  status?: FindingStatus;
  closure_notes?: string | null;
}

export interface ActionInput {
  action_code?: string | null;
  title: string;
  description: string;
  owner_membership_id: string;
  priority: ActionPriority;
  due_date: string;
}

export interface ActionUpdateInput {
  title?: string;
  description?: string;
  owner_membership_id?: string;
  priority?: ActionPriority;
  due_date?: string;
  status?: ActionStatus;
  progress_percent?: number;
}

export interface ActionClosureApprovalInput {
  decision: ActionClosureDecision;
  note?: string | null;
}

const parser = createResponseParser("The API returned an unexpected audit response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function auditPath(organizationId: string): string {
  return `${organizationPath(organizationId)}/audits`;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseMembershipRef(value: unknown): MembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseNullableMembershipRef(value: unknown): MembershipRef | null {
  return value === null || value === undefined ? null : parseMembershipRef(value);
}

function parseControlRef(value: unknown): ControlRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_code: parser.string(record, "control_code"),
    title: parser.string(record, "title"),
    implementation_status: parser.string(record, "implementation_status"),
    control_domain: parser.nullableString(record, "control_domain"),
  };
}

function parseNullableControlRef(value: unknown): ControlRef | null {
  return value === null || value === undefined ? null : parseControlRef(value);
}

function parseAuditRef(value: unknown): AuditRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    audit_code: parser.string(record, "audit_code"),
    title: parser.string(record, "title"),
  };
}

function parseFindingRef(value: unknown): FindingRef | null {
  if (value === null || value === undefined) {
    return null;
  }
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    finding_code: parser.string(record, "finding_code"),
    title: parser.string(record, "title"),
  };
}

function parseEvidenceRef(value: unknown): EvidenceRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    title: parser.string(record, "title"),
    status: parser.string(record, "status"),
  };
}

function parseNullableEvidenceRef(value: unknown): EvidenceRef | null {
  return value === null || value === undefined ? null : parseEvidenceRef(value);
}

function parseAuditControl(value: unknown): AuditControl {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    audit_id: parser.string(record, "audit_id"),
    control: parseControlRef(record.control),
    test_status: oneOf(record.test_status, auditControlTestStatuses),
    notes: parser.nullableString(record, "notes"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseAuditTest(value: unknown): AuditTest {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    audit_id: parser.string(record, "audit_id"),
    control: parseControlRef(record.control),
    test_objective: parser.string(record, "test_objective"),
    test_procedure: parser.string(record, "test_procedure"),
    result: oneOf(record.result, auditTestResults),
    tested_by: parseNullableMembershipRef(record.tested_by),
    tested_at: parser.nullableString(record, "tested_at"),
    notes: parser.nullableString(record, "notes"),
    evidence: parseNullableEvidenceRef(record.evidence),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseFinding(value: unknown): Finding {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    finding_code: parser.string(record, "finding_code"),
    audit: parseAuditRef(record.audit),
    control: parseNullableControlRef(record.control),
    title: parser.string(record, "title"),
    description: parser.string(record, "description"),
    severity: oneOf(record.severity, findingSeverities),
    root_cause: parser.nullableString(record, "root_cause"),
    owner: parseMembershipRef(record.owner),
    due_date: parser.string(record, "due_date"),
    status: oneOf(record.status, findingStatuses),
    closure_notes: parser.nullableString(record, "closure_notes"),
    closed_by: parseNullableMembershipRef(record.closed_by),
    closed_at: parser.nullableString(record, "closed_at"),
    action_count: parser.number(record, "action_count"),
    open_action_count: parser.number(record, "open_action_count"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseAuditSummary(value: unknown): AuditSummary {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    audit_code: parser.string(record, "audit_code"),
    title: parser.string(record, "title"),
    audit_type: oneOf(record.audit_type, auditTypes),
    scope: parser.string(record, "scope"),
    criteria: parser.string(record, "criteria"),
    lead_auditor: parseMembershipRef(record.lead_auditor),
    planned_start: parser.string(record, "planned_start"),
    planned_end: parser.string(record, "planned_end"),
    status: oneOf(record.status, auditStatuses),
    approval_status: oneOf(record.approval_status, auditApprovalStatuses),
    approval_note: parser.nullableString(record, "approval_note"),
    approved_by: parseNullableMembershipRef(record.approved_by),
    approved_at: parser.nullableString(record, "approved_at"),
    control_count: parser.number(record, "control_count"),
    test_count: parser.number(record, "test_count"),
    finding_count: parser.number(record, "finding_count"),
    open_finding_count: parser.number(record, "open_finding_count"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseAuditDetail(value: unknown): AuditDetail {
  const record = parser.record(value);
  if (
    !Array.isArray(record.controls) ||
    !Array.isArray(record.tests) ||
    !Array.isArray(record.findings)
  ) {
    throw parser.fail();
  }
  return {
    ...parseAuditSummary(record),
    controls: record.controls.map(parseAuditControl),
    tests: record.tests.map(parseAuditTest),
    findings: record.findings.map(parseFinding),
  };
}

function parseActionComment(value: unknown): ActionComment {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    action_id: parser.string(record, "action_id"),
    author: parseMembershipRef(record.author),
    comment: parser.string(record, "comment"),
    created_at: parser.string(record, "created_at"),
  };
}

function parseActionEvidenceLink(value: unknown): ActionEvidenceLink {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    action_id: parser.string(record, "action_id"),
    evidence: parseEvidenceRef(record.evidence),
    linked_by: parseMembershipRef(record.linked_by),
    created_at: parser.string(record, "created_at"),
  };
}

function parseAction(value: unknown): ActionItem {
  const record = parser.record(value);
  if (!Array.isArray(record.comments) || !Array.isArray(record.evidence_links)) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    action_code: parser.string(record, "action_code"),
    title: parser.string(record, "title"),
    description: parser.string(record, "description"),
    source_type: parser.string(record, "source_type"),
    finding: parseFindingRef(record.finding),
    owner: parseMembershipRef(record.owner),
    priority: oneOf(record.priority, actionPriorities),
    status: oneOf(record.status, actionStatuses),
    progress_percent: parser.number(record, "progress_percent"),
    due_date: parser.string(record, "due_date"),
    due_state: oneOf(record.due_state, dueStates),
    completed_at: parser.nullableString(record, "completed_at"),
    closure_requested_by: parseNullableMembershipRef(record.closure_requested_by),
    closure_requested_at: parser.nullableString(record, "closure_requested_at"),
    closure_decided_by: parseNullableMembershipRef(record.closure_decided_by),
    closure_decided_at: parser.nullableString(record, "closure_decided_at"),
    closure_note: parser.nullableString(record, "closure_note"),
    comments: record.comments.map(parseActionComment),
    evidence_links: record.evidence_links.map(parseActionEvidenceLink),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

export async function fetchAudits(organizationId: string): Promise<AuditSummary[]> {
  const raw = await apiRequest<unknown>(auditPath(organizationId));
  return parser.items(raw).map(parseAuditSummary);
}

export async function fetchAudit(organizationId: string, auditId: string): Promise<AuditDetail> {
  const raw = await apiRequest<unknown>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}`,
  );
  return parseAuditDetail(raw);
}

export async function createAudit(
  organizationId: string,
  payload: AuditInput,
  csrfToken: string | null,
): Promise<AuditDetail> {
  const raw = await apiRequest<unknown>(auditPath(organizationId), {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseAuditDetail(raw);
}

export async function updateAudit(
  organizationId: string,
  auditId: string,
  payload: AuditUpdateInput,
  csrfToken: string | null,
): Promise<AuditDetail> {
  const raw = await apiRequest<unknown>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAuditDetail(raw);
}

export async function decideAuditApproval(
  organizationId: string,
  auditId: string,
  payload: AuditApprovalInput,
  csrfToken: string | null,
): Promise<AuditDetail> {
  const raw = await apiRequest<unknown>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}/approval`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAuditDetail(raw);
}

export async function addAuditControl(
  organizationId: string,
  auditId: string,
  controlId: string,
  csrfToken: string | null,
  notes: string | null = null,
): Promise<AuditControl> {
  const raw = await apiRequest<unknown>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}/controls/${encodeURIComponent(controlId)}`,
    {
      method: "PUT",
      body: JSON.stringify({ notes }),
      csrfToken,
    },
  );
  return parseAuditControl(raw);
}

export async function removeAuditControl(
  organizationId: string,
  auditId: string,
  controlId: string,
  csrfToken: string | null,
): Promise<void> {
  await apiRequest<void>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}/controls/${encodeURIComponent(controlId)}`,
    { method: "DELETE", csrfToken },
  );
}

export async function createAuditTest(
  organizationId: string,
  auditId: string,
  payload: AuditTestInput,
  csrfToken: string | null,
): Promise<AuditTest> {
  const raw = await apiRequest<unknown>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}/tests`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAuditTest(raw);
}

export async function createFinding(
  organizationId: string,
  auditId: string,
  payload: FindingInput,
  csrfToken: string | null,
): Promise<Finding> {
  const raw = await apiRequest<unknown>(
    `${auditPath(organizationId)}/${encodeURIComponent(auditId)}/findings`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseFinding(raw);
}

export async function updateFinding(
  organizationId: string,
  findingId: string,
  payload: FindingUpdateInput,
  csrfToken: string | null,
): Promise<Finding> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/findings/${encodeURIComponent(findingId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseFinding(raw);
}

export async function fetchActions(organizationId: string): Promise<ActionItem[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/actions`);
  return parser.items(raw).map(parseAction);
}

export async function createAction(
  organizationId: string,
  payload: ActionInput,
  csrfToken: string | null,
): Promise<ActionItem> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/actions`, {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseAction(raw);
}

export async function createFindingAction(
  organizationId: string,
  findingId: string,
  payload: ActionInput,
  csrfToken: string | null,
): Promise<ActionItem> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/findings/${encodeURIComponent(findingId)}/actions`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAction(raw);
}

export async function updateAction(
  organizationId: string,
  actionId: string,
  payload: ActionUpdateInput,
  csrfToken: string | null,
): Promise<ActionItem> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/actions/${encodeURIComponent(actionId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAction(raw);
}

export async function decideActionClosure(
  organizationId: string,
  actionId: string,
  payload: ActionClosureApprovalInput,
  csrfToken: string | null,
): Promise<ActionItem> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/actions/${encodeURIComponent(actionId)}/closure-approval`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAction(raw);
}

export async function addActionComment(
  organizationId: string,
  actionId: string,
  comment: string,
  csrfToken: string | null,
): Promise<ActionComment> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/actions/${encodeURIComponent(actionId)}/comments`,
    {
      method: "POST",
      body: JSON.stringify({ comment }),
      csrfToken,
    },
  );
  return parseActionComment(raw);
}

export async function linkActionEvidence(
  organizationId: string,
  actionId: string,
  evidenceId: string,
  csrfToken: string | null,
): Promise<ActionEvidenceLink> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/actions/${encodeURIComponent(actionId)}/evidence`,
    {
      method: "POST",
      body: JSON.stringify({ evidence_id: evidenceId }),
      csrfToken,
    },
  );
  return parseActionEvidenceLink(raw);
}

export async function unlinkActionEvidence(
  organizationId: string,
  actionId: string,
  evidenceId: string,
  csrfToken: string | null,
): Promise<void> {
  await apiRequest<void>(
    `${organizationPath(organizationId)}/actions/${encodeURIComponent(actionId)}/evidence/${encodeURIComponent(evidenceId)}`,
    { method: "DELETE", csrfToken },
  );
}

export async function fetchAuditEvidenceOptions(organizationId: string): Promise<EvidenceRef[]> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/action-evidence-options`,
  );
  return parser.items(raw).map(parseEvidenceRef);
}

export async function exportAuditPackage(organizationId: string, auditId: string): Promise<Blob> {
  const headers = new Headers({ Accept: "application/zip" });
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }
  const path = `${organizationPath(organizationId)}/audits/${encodeURIComponent(auditId)}/package.zip`;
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
  if (!response.ok) {
    let data: unknown = null;
    if (response.headers.get("content-type")?.includes("application/json")) {
      try {
        data = await response.json();
      } catch {
        data = null;
      }
    }
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}
