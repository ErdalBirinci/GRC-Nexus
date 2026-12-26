import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const workflowTriggers = [
  "manual",
  "integration_sync_completed",
  "integration_sync_failed",
  "scheduled",
] as const;
export type WorkflowTriggerType = (typeof workflowTriggers)[number];

export const workflowStatuses = ["active", "inactive"] as const;
export type WorkflowStatus = (typeof workflowStatuses)[number];

export const runTriggers = ["manual", "integration_sync", "retry", "scheduled"] as const;
export type RunTrigger = (typeof runTriggers)[number];

export const runStatuses = ["running", "completed", "failed"] as const;
export type RunStatus = (typeof runStatuses)[number];

export const stepStatuses = ["succeeded", "failed", "skipped"] as const;
export type StepStatus = (typeof stepStatuses)[number];

export interface AutomationMembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface TemplateStep {
  action: string;
  title_template: string | null;
  body_template: string | null;
}

export interface WorkflowTemplate {
  key: string;
  name: string;
  description: string;
  trigger_type: WorkflowTriggerType;
  integration_scope_allowed: boolean;
  link_path: string | null;
  steps: TemplateStep[];
}

export interface AutomationWorkflow {
  id: string;
  name: string;
  template_key: string;
  template_name: string;
  description: string;
  trigger_type: WorkflowTriggerType;
  integration_id: string | null;
  integration_name: string | null;
  recipient: AutomationMembershipRef;
  recipient_is_default: boolean;
  schedule_interval_minutes: number | null;
  next_run_at: string | null;
  status: WorkflowStatus;
  run_count: number;
  last_run_status: RunStatus | null;
  last_run_at: string | null;
  created_by: AutomationMembershipRef;
  created_at: string;
  updated_at: string;
}

export interface AutomationRunStep {
  id: string;
  step_index: number;
  action: string;
  status: StepStatus;
  message: string | null;
  started_at: string;
  finished_at: string;
  duration_ms: number;
}

export interface AutomationRun {
  id: string;
  workflow_id: string;
  workflow_name: string;
  template_key: string;
  trigger: RunTrigger;
  status: RunStatus;
  attempt: number;
  retried_from_run_id: string | null;
  trigger_payload: Record<string, unknown>;
  steps_total: number;
  steps_succeeded: number;
  error_message: string | null;
  duration_ms: number;
  triggered_by: AutomationMembershipRef;
  started_at: string;
  finished_at: string | null;
  steps: AutomationRunStep[];
}

export interface WorkflowFilters {
  search?: string;
  status?: WorkflowStatus | "";
  trigger_type?: WorkflowTriggerType | "";
  limit?: number;
  offset?: number;
}

export interface WorkflowCreateInput {
  template_key: string;
  name: string;
  trigger_type?: WorkflowTriggerType | null;
  schedule_interval_minutes?: number | null;
  integration_id?: string | null;
  recipient_membership_id?: string | null;
}

export interface WorkflowUpdateInput {
  name?: string;
  status?: WorkflowStatus;
  integration_id?: string | null;
  recipient_membership_id?: string | null;
}

export interface RunFilters {
  workflow_id?: string;
  status?: RunStatus | "";
  limit?: number;
  offset?: number;
}

export interface WorkflowList {
  items: AutomationWorkflow[];
  total: number;
  limit: number;
  offset: number;
}

export interface RunList {
  items: AutomationRun[];
  total: number;
  limit: number;
  offset: number;
}

export const jobStatuses = ["queued", "running", "completed", "failed"] as const;
export type JobStatus = (typeof jobStatuses)[number];

export const jobTypes = ["integration_sync", "automation_workflow"] as const;
export type JobType = (typeof jobTypes)[number];

export interface BackgroundJob {
  id: string;
  job_type: JobType;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  available_at: string;
  locked_at: string | null;
  last_error: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface JobFilters {
  status?: JobStatus | "";
  job_type?: JobType | "";
  limit?: number;
  offset?: number;
}

export interface JobList {
  items: BackgroundJob[];
  total: number;
  limit: number;
  offset: number;
}

const parser = createResponseParser("The API returned an unexpected automation response.");

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseMembershipRef(value: unknown): AutomationMembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseTemplateStep(value: unknown): TemplateStep {
  const record = parser.record(value);
  return {
    action: parser.string(record, "action"),
    title_template: parser.nullableString(record, "title_template"),
    body_template: parser.nullableString(record, "body_template"),
  };
}

function parseTemplate(value: unknown): WorkflowTemplate {
  const record = parser.record(value);
  if (!Array.isArray(record.steps)) {
    throw parser.fail();
  }
  return {
    key: parser.string(record, "key"),
    name: parser.string(record, "name"),
    description: parser.string(record, "description"),
    trigger_type: oneOf(record.trigger_type, workflowTriggers),
    integration_scope_allowed: record.integration_scope_allowed === true,
    link_path: parser.nullableString(record, "link_path"),
    steps: record.steps.map(parseTemplateStep),
  };
}

function parseNullableNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key];
  if (value === null) {
    return null;
  }
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw parser.fail();
  }
  return value;
}

function parseWorkflow(value: unknown): AutomationWorkflow {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    name: parser.string(record, "name"),
    template_key: parser.string(record, "template_key"),
    template_name: parser.string(record, "template_name"),
    description: parser.string(record, "description"),
    trigger_type: oneOf(record.trigger_type, workflowTriggers),
    integration_id: parser.nullableString(record, "integration_id"),
    integration_name: parser.nullableString(record, "integration_name"),
    recipient: parseMembershipRef(record.recipient),
    recipient_is_default: record.recipient_is_default === true,
    schedule_interval_minutes: parseNullableNumber(record, "schedule_interval_minutes"),
    next_run_at: parser.nullableString(record, "next_run_at"),
    status: oneOf(record.status, workflowStatuses),
    run_count: parser.number(record, "run_count"),
    last_run_status:
      record.last_run_status === null ? null : oneOf(record.last_run_status, runStatuses),
    last_run_at: parser.nullableString(record, "last_run_at"),
    created_by: parseMembershipRef(record.created_by),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseRunStep(value: unknown): AutomationRunStep {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    step_index: parser.number(record, "step_index"),
    action: parser.string(record, "action"),
    status: oneOf(record.status, stepStatuses),
    message: parser.nullableString(record, "message"),
    started_at: parser.string(record, "started_at"),
    finished_at: parser.string(record, "finished_at"),
    duration_ms: parser.number(record, "duration_ms"),
  };
}

function parseRun(value: unknown): AutomationRun {
  const record = parser.record(value);
  if (!Array.isArray(record.steps)) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    workflow_id: parser.string(record, "workflow_id"),
    workflow_name: parser.string(record, "workflow_name"),
    template_key: parser.string(record, "template_key"),
    trigger: oneOf(record.trigger, runTriggers),
    status: oneOf(record.status, runStatuses),
    attempt: parser.number(record, "attempt"),
    retried_from_run_id: parser.nullableString(record, "retried_from_run_id"),
    trigger_payload: parser.record(record.trigger_payload),
    steps_total: parser.number(record, "steps_total"),
    steps_succeeded: parser.number(record, "steps_succeeded"),
    error_message: parser.nullableString(record, "error_message"),
    duration_ms: parser.number(record, "duration_ms"),
    triggered_by: parseMembershipRef(record.triggered_by),
    started_at: parser.string(record, "started_at"),
    finished_at: parser.nullableString(record, "finished_at"),
    steps: record.steps.map(parseRunStep),
  };
}

function parseJob(value: unknown): BackgroundJob {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    job_type: oneOf(record.job_type, jobTypes),
    status: oneOf(record.status, jobStatuses),
    attempts: parser.number(record, "attempts"),
    max_attempts: parser.number(record, "max_attempts"),
    available_at: parser.string(record, "available_at"),
    locked_at: parser.nullableString(record, "locked_at"),
    last_error: parser.nullableString(record, "last_error"),
    finished_at: parser.nullableString(record, "finished_at"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function organizationQuery(
  organizationId: string,
  params: URLSearchParams = new URLSearchParams(),
) {
  params.set("organization_id", organizationId);
  return params.toString();
}

export async function fetchAutomationTemplates(
  organizationId: string,
): Promise<WorkflowTemplate[]> {
  const raw = await apiRequest<unknown>(
    `/automations/templates?${organizationQuery(organizationId)}`,
  );
  return parser.items(raw).map(parseTemplate);
}

export async function fetchAutomationWorkflows(
  organizationId: string,
  filters: WorkflowFilters = {},
): Promise<WorkflowList> {
  const params = new URLSearchParams();
  if (filters.search?.trim()) params.set("search", filters.search.trim());
  if (filters.status) params.set("status", filters.status);
  if (filters.trigger_type) params.set("trigger_type", filters.trigger_type);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/automations/workflows?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseWorkflow),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createAutomationWorkflow(
  organizationId: string,
  input: WorkflowCreateInput,
  csrfToken: string | null,
): Promise<AutomationWorkflow> {
  const raw = await apiRequest<unknown>(
    `/automations/workflows?${organizationQuery(organizationId)}`,
    { method: "POST", body: JSON.stringify(input), csrfToken },
  );
  return parseWorkflow(raw);
}

export async function updateAutomationWorkflow(
  organizationId: string,
  workflowId: string,
  input: WorkflowUpdateInput,
  csrfToken: string | null,
): Promise<AutomationWorkflow> {
  const raw = await apiRequest<unknown>(
    `/automations/workflows/${encodeURIComponent(workflowId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseWorkflow(raw);
}

export async function runAutomationWorkflow(
  organizationId: string,
  workflowId: string,
  csrfToken: string | null,
): Promise<AutomationRun> {
  const raw = await apiRequest<unknown>(
    `/automations/workflows/${encodeURIComponent(workflowId)}/runs?${organizationQuery(organizationId)}`,
    { method: "POST", csrfToken },
  );
  return parseRun(raw);
}

export async function fetchAutomationRuns(
  organizationId: string,
  filters: RunFilters = {},
): Promise<RunList> {
  const params = new URLSearchParams();
  if (filters.workflow_id) params.set("workflow_id", filters.workflow_id);
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 25));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/automations/runs?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseRun),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function fetchBackgroundJobs(
  organizationId: string,
  filters: JobFilters = {},
): Promise<JobList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.job_type) params.set("job_type", filters.job_type);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(`/jobs?${organizationQuery(organizationId, params)}`);
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseJob),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function fetchAutomationRun(
  organizationId: string,
  runId: string,
): Promise<AutomationRun> {
  const raw = await apiRequest<unknown>(
    `/automations/runs/${encodeURIComponent(runId)}?${organizationQuery(organizationId)}`,
  );
  return parseRun(raw);
}

export async function retryAutomationRun(
  organizationId: string,
  runId: string,
  csrfToken: string | null,
): Promise<AutomationRun> {
  const raw = await apiRequest<unknown>(
    `/automations/runs/${encodeURIComponent(runId)}/retry?${organizationQuery(organizationId)}`,
    { method: "POST", csrfToken },
  );
  return parseRun(raw);
}
