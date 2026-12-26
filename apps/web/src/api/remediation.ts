import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const escalationSourceTypes = [
  "action",
  "dsr",
  "dpia_review",
  "processing_activity_review",
  "vendor_review",
] as const;
export type EscalationSourceType = (typeof escalationSourceTypes)[number];

export const escalationSeverities = ["low", "medium", "high", "critical"] as const;
export type EscalationSeverity = (typeof escalationSeverities)[number];

export const escalationStatuses = ["open", "notified", "resolved"] as const;
export type EscalationStatus = (typeof escalationStatuses)[number];

export interface Escalation {
  id: string;
  source_type: EscalationSourceType;
  source_id: string;
  source_reference: string;
  title: string;
  due_on: string;
  days_overdue: number;
  owner_membership_id: string | null;
  owner_display_name: string | null;
  severity: EscalationSeverity;
  status: EscalationStatus;
  notified_at: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EscalationList {
  items: Escalation[];
  total: number;
}

export interface EscalationFilters {
  status?: EscalationStatus | "";
  source_type?: EscalationSourceType | "";
}

const parser = createResponseParser("The API returned an unexpected remediation response.");

const ESCALATIONS_PATH = "/remediation/escalations";

function organizationQuery(
  organizationId: string,
  params: URLSearchParams = new URLSearchParams(),
): string {
  params.set("organization_id", organizationId);
  return params.toString();
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseEscalation(value: unknown): Escalation {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    source_type: oneOf(record.source_type, escalationSourceTypes),
    source_id: parser.string(record, "source_id"),
    source_reference: parser.string(record, "source_reference"),
    title: parser.string(record, "title"),
    due_on: parser.string(record, "due_on"),
    days_overdue: parser.number(record, "days_overdue"),
    owner_membership_id: parser.nullableString(record, "owner_membership_id"),
    owner_display_name: parser.nullableString(record, "owner_display_name"),
    severity: oneOf(record.severity, escalationSeverities),
    status: oneOf(record.status, escalationStatuses),
    notified_at: parser.nullableString(record, "notified_at"),
    resolved_at: parser.nullableString(record, "resolved_at"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseList(raw: unknown): EscalationList {
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseEscalation),
    total: parser.number(record, "total"),
  };
}

export async function fetchEscalations(
  organizationId: string,
  filters: EscalationFilters = {},
): Promise<EscalationList> {
  const params = new URLSearchParams();
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.source_type) {
    params.set("source_type", filters.source_type);
  }
  const raw = await apiRequest<unknown>(
    `${ESCALATIONS_PATH}?${organizationQuery(organizationId, params)}`,
  );
  return parseList(raw);
}

export async function scanEscalations(
  organizationId: string,
  csrfToken: string | null,
  asOf?: string,
): Promise<EscalationList> {
  const params = new URLSearchParams();
  if (asOf) {
    params.set("as_of", asOf);
  }
  const raw = await apiRequest<unknown>(
    `${ESCALATIONS_PATH}/scan?${organizationQuery(organizationId, params)}`,
    {
      method: "POST",
      csrfToken,
    },
  );
  return parseList(raw);
}

export async function updateEscalation(
  organizationId: string,
  escalationId: string,
  status: EscalationStatus,
  csrfToken: string | null,
): Promise<Escalation> {
  const raw = await apiRequest<unknown>(
    `${ESCALATIONS_PATH}/${encodeURIComponent(escalationId)}?${organizationQuery(organizationId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ status }),
      csrfToken,
    },
  );
  return parseEscalation(raw);
}
