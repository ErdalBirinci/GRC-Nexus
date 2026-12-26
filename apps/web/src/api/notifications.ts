import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const approvalResourceTypes = [
  "document",
  "evidence",
  "risk_acceptance",
  "vendor",
  "asset",
] as const;
export type ApprovalResourceType = (typeof approvalResourceTypes)[number];

export const approvalStatuses = ["pending", "approved", "rejected"] as const;
export type ApprovalStatus = (typeof approvalStatuses)[number];

export const approvalDecisions = ["approved", "rejected"] as const;
export type ApprovalDecision = (typeof approvalDecisions)[number];

export interface NotificationItem {
  id: string;
  title: string;
  body: string;
  category: string | null;
  link_path: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationList {
  items: NotificationItem[];
  unread_count: number;
}

export interface ApprovalMembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface ApprovalRequest {
  id: string;
  resource_type: ApprovalResourceType;
  resource_id: string;
  title: string;
  reason: string;
  status: ApprovalStatus;
  requested_by: ApprovalMembershipRef;
  decided_by: ApprovalMembershipRef | null;
  decision_note: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface ApprovalCreateInput {
  resource_type: ApprovalResourceType;
  resource_id: string;
  title: string;
  reason: string;
}

export interface ApprovalDecisionInput {
  decision: ApprovalDecision;
  note: string;
}

const parser = createResponseParser("The API returned an unexpected notification response.");

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function closedPath(path: string, organizationId: string): string {
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}organization_id=${encodeURIComponent(organizationId)}`;
}

function parseNotification(value: unknown): NotificationItem {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    title: parser.string(record, "title"),
    body: parser.string(record, "body"),
    category: parser.nullableString(record, "category"),
    link_path: parser.nullableString(record, "link_path"),
    read_at: parser.nullableString(record, "read_at"),
    created_at: parser.string(record, "created_at"),
  };
}

function parseMembershipRef(value: unknown): ApprovalMembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseNullableMembershipRef(value: unknown): ApprovalMembershipRef | null {
  return value === null ? null : parseMembershipRef(value);
}

function parseApproval(value: unknown): ApprovalRequest {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    resource_type: oneOf(record.resource_type, approvalResourceTypes),
    resource_id: parser.string(record, "resource_id"),
    title: parser.string(record, "title"),
    reason: parser.string(record, "reason"),
    status: oneOf(record.status, approvalStatuses),
    requested_by: parseMembershipRef(record.requested_by),
    decided_by: parseNullableMembershipRef(record.decided_by),
    decision_note: parser.nullableString(record, "decision_note"),
    created_at: parser.string(record, "created_at"),
    decided_at: parser.nullableString(record, "decided_at"),
  };
}

export async function fetchNotifications(
  organizationId: string,
  options: { unreadOnly?: boolean; limit?: number } = {},
): Promise<NotificationList> {
  const params = new URLSearchParams({
    organization_id: organizationId,
    unread_only: String(options.unreadOnly ?? false),
    limit: String(options.limit ?? 50),
  });
  const raw = await apiRequest<unknown>(`/notifications?${params.toString()}`);
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseNotification),
    unread_count: parser.number(record, "unread_count"),
  };
}

export async function markNotificationRead(
  organizationId: string,
  notificationId: string,
  csrfToken: string | null,
): Promise<NotificationItem> {
  const raw = await apiRequest<unknown>(
    closedPath(`/notifications/${encodeURIComponent(notificationId)}/read`, organizationId),
    { method: "POST", csrfToken },
  );
  return parseNotification(raw);
}

export async function markAllNotificationsRead(
  organizationId: string,
  csrfToken: string | null,
): Promise<number> {
  const raw = await apiRequest<unknown>(closedPath("/notifications/read-all", organizationId), {
    method: "POST",
    csrfToken,
  });
  return parser.number(parser.record(raw), "marked_read");
}

export async function fetchApprovals(
  organizationId: string,
  status: ApprovalStatus | "" = "",
): Promise<ApprovalRequest[]> {
  const params = new URLSearchParams({ organization_id: organizationId });
  if (status) {
    params.set("status", status);
  }
  const raw = await apiRequest<unknown>(`/approvals?${params.toString()}`);
  return parser.items(raw).map(parseApproval);
}

export async function createApproval(
  organizationId: string,
  input: ApprovalCreateInput,
  csrfToken: string | null,
): Promise<ApprovalRequest> {
  const raw = await apiRequest<unknown>(closedPath("/approvals", organizationId), {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseApproval(raw);
}

export async function decideApproval(
  organizationId: string,
  approvalId: string,
  input: ApprovalDecisionInput,
  csrfToken: string | null,
): Promise<ApprovalRequest> {
  const raw = await apiRequest<unknown>(
    closedPath(`/approvals/${encodeURIComponent(approvalId)}/decision`, organizationId),
    {
      method: "POST",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseApproval(raw);
}
