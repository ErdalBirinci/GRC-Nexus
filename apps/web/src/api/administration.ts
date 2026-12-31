import {
  API_BASE_URL,
  ApiError,
  apiErrorFromEnvelope,
  apiRequest,
} from "./client";
import { getDevIdentity } from "./devIdentity";
import { createResponseParser } from "./parse";

export interface RoleRef {
  id: string;
  name: string;
}

export type MembershipStatus = "active" | "suspended";

export interface Membership {
  id: string;
  user_id: string;
  email: string;
  display_name: string;
  user_status: string;
  status: MembershipStatus;
  joined_at: string;
  roles: RoleRef[];
}

export interface Role {
  id: string;
  name: string;
  description: string | null;
  scope_type: string;
  permissions: string[];
}

export interface Permission {
  code: string;
  description: string;
}

export interface AuditEventItem {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  actor_user_id: string | null;
  actor_membership_id: string | null;
  occurred_at: string;
  request_id: string | null;
  safe_metadata: Record<string, unknown>;
}

export interface AuditEventList {
  items: AuditEventItem[];
  limit: number;
  offset: number;
}

export type InvitationStatus = "pending" | "accepted" | "revoked" | "expired";

export type InvitationEmailDeliveryStatus =
  "queued" | "sending" | "retrying" | "delivered" | "failed" | "cancelled" | "not_queued";

export interface InvitationEmailDelivery {
  status: InvitationEmailDeliveryStatus;
  attempts: number;
  last_error_code: string | null;
  next_attempt_at: string | null;
  sent_at: string | null;
}

export interface Invitation {
  id: string;
  email: string;
  role: RoleRef;
  status: InvitationStatus;
  email_delivery: InvitationEmailDelivery;
  invited_by_membership_id: string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvitationInput {
  email: string;
  role_id: string;
}

export type EmailBounceType = "hard" | "soft";

export interface FailedEmailAddress {
  id: string;
  email: string;
  bounce_type: EmailBounceType;
  suppressed: boolean;
  reason_code: string | null;
  bounce_count: number;
  first_bounced_at: string;
  last_bounced_at: string;
  suppression_cleared_at: string | null;
  suppression_cleared_by_display_name: string | null;
}

export interface RoleInput {
  name: string;
  description: string | null;
  permission_codes: string[];
}

const parser = createResponseParser("The API returned an unexpected administration response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function parseRoleRef(value: unknown): RoleRef {
  const record = parser.record(value);
  return { id: parser.string(record, "id"), name: parser.string(record, "name") };
}

function parseMembership(value: unknown): Membership {
  const record = parser.record(value);
  if (record.status !== "active" && record.status !== "suspended") {
    throw parser.fail();
  }
  if (!Array.isArray(record.roles)) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    user_id: parser.string(record, "user_id"),
    email: parser.string(record, "email"),
    display_name: parser.string(record, "display_name"),
    user_status: parser.string(record, "user_status"),
    status: record.status,
    joined_at: parser.string(record, "joined_at"),
    roles: record.roles.map(parseRoleRef),
  };
}

function parseRole(value: unknown): Role {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    name: parser.string(record, "name"),
    description: parser.nullableString(record, "description"),
    scope_type: parser.string(record, "scope_type"),
    permissions: parser.stringArray(record.permissions),
  };
}

function parsePermission(value: unknown): Permission {
  const record = parser.record(value);
  return {
    code: parser.string(record, "code"),
    description: parser.string(record, "description"),
  };
}

function parseAuditEvent(value: unknown): AuditEventItem {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    action: parser.string(record, "action"),
    entity_type: parser.string(record, "entity_type"),
    entity_id: parser.nullableString(record, "entity_id"),
    actor_user_id: parser.nullableString(record, "actor_user_id"),
    actor_membership_id: parser.nullableString(record, "actor_membership_id"),
    occurred_at: parser.string(record, "occurred_at"),
    request_id: parser.nullableString(record, "request_id"),
    safe_metadata: parser.record(record.safe_metadata),
  };
}

const invitationEmailDeliveryStatuses = new Set<string>([
  "queued",
  "sending",
  "retrying",
  "delivered",
  "failed",
  "cancelled",
  "not_queued",
]);

function parseEmailDelivery(value: unknown): InvitationEmailDelivery {
  const record = parser.record(value);
  if (typeof record.status !== "string" || !invitationEmailDeliveryStatuses.has(record.status)) {
    throw parser.fail();
  }
  const attempts = parser.number(record, "attempts");
  if (!Number.isInteger(attempts) || attempts < 0) {
    throw parser.fail();
  }
  return {
    status: record.status as InvitationEmailDeliveryStatus,
    attempts,
    last_error_code: parser.nullableString(record, "last_error_code"),
    next_attempt_at: parser.nullableString(record, "next_attempt_at"),
    sent_at: parser.nullableString(record, "sent_at"),
  };
}

function parseInvitation(value: unknown): Invitation {
  const record = parser.record(value);
  if (
    record.status !== "pending" &&
    record.status !== "accepted" &&
    record.status !== "revoked" &&
    record.status !== "expired"
  ) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    email: parser.string(record, "email"),
    role: parseRoleRef(record.role),
    status: record.status,
    email_delivery: parseEmailDelivery(record.email_delivery),
    invited_by_membership_id: parser.string(record, "invited_by_membership_id"),
    expires_at: parser.string(record, "expires_at"),
    accepted_at: parser.nullableString(record, "accepted_at"),
    revoked_at: parser.nullableString(record, "revoked_at"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseFailedEmailAddress(value: unknown): FailedEmailAddress {
  const record = parser.record(value);
  if (record.bounce_type !== "hard" && record.bounce_type !== "soft") {
    throw parser.fail();
  }
  if (typeof record.suppressed !== "boolean") {
    throw parser.fail();
  }
  const bounceCount = parser.number(record, "bounce_count");
  if (!Number.isInteger(bounceCount) || bounceCount < 1) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    email: parser.string(record, "email"),
    bounce_type: record.bounce_type,
    suppressed: record.suppressed,
    reason_code: parser.nullableString(record, "reason_code"),
    bounce_count: bounceCount,
    first_bounced_at: parser.string(record, "first_bounced_at"),
    last_bounced_at: parser.string(record, "last_bounced_at"),
    suppression_cleared_at: parser.nullableString(record, "suppression_cleared_at"),
    suppression_cleared_by_display_name: parser.nullableString(
      record,
      "suppression_cleared_by_display_name",
    ),
  };
}

export async function fetchMemberships(organizationId: string): Promise<Membership[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/memberships`);
  return parser.items(raw).map(parseMembership);
}

export async function updateMembershipStatus(
  organizationId: string,
  membershipId: string,
  status: MembershipStatus,
  csrfToken: string | null,
): Promise<Membership> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/memberships/${encodeURIComponent(membershipId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ status }),
      csrfToken,
    },
  );
  return parseMembership(raw);
}

export async function updateMembershipRoles(
  organizationId: string,
  membershipId: string,
  roleIds: string[],
  csrfToken: string | null,
): Promise<Membership> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/memberships/${encodeURIComponent(membershipId)}/roles`,
    {
      method: "PUT",
      body: JSON.stringify({ role_ids: roleIds }),
      csrfToken,
    },
  );
  return parseMembership(raw);
}

export async function fetchRoles(organizationId: string): Promise<Role[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/roles`);
  return parser.items(raw).map(parseRole);
}

export async function fetchPermissions(organizationId: string): Promise<Permission[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/permissions`);
  return parser.items(raw).map(parsePermission);
}

export async function createRole(
  organizationId: string,
  payload: RoleInput,
  csrfToken: string | null,
): Promise<Role> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/roles`, {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseRole(raw);
}

export async function updateRole(
  organizationId: string,
  roleId: string,
  payload: RoleInput,
  csrfToken: string | null,
): Promise<Role> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/roles/${encodeURIComponent(roleId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseRole(raw);
}

export async function fetchInvitations(organizationId: string): Promise<Invitation[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/invitations`);
  return parser.items(raw).map(parseInvitation);
}

export async function createInvitation(
  organizationId: string,
  payload: InvitationInput,
  csrfToken: string | null,
): Promise<Invitation> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/invitations`, {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseInvitation(raw);
}

export async function resendInvitation(
  organizationId: string,
  invitationId: string,
  csrfToken: string | null,
): Promise<Invitation> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/invitations/${encodeURIComponent(invitationId)}/resend`,
    { method: "POST", csrfToken },
  );
  return parseInvitation(raw);
}

export async function revokeInvitation(
  organizationId: string,
  invitationId: string,
  csrfToken: string | null,
): Promise<Invitation> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/invitations/${encodeURIComponent(invitationId)}/revoke`,
    { method: "POST", csrfToken },
  );
  return parseInvitation(raw);
}

export async function fetchMyPermissions(organizationId: string): Promise<string[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/permissions/me`);
  return parser.stringArray(parser.record(raw).items);
}

export async function fetchFailedEmailAddresses(
  organizationId: string,
): Promise<FailedEmailAddress[]> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/failed-email-addresses`,
  );
  return parser.items(raw).map(parseFailedEmailAddress);
}

export async function clearFailedEmailAddressSuppression(
  organizationId: string,
  failedAddressId: string,
  csrfToken: string | null,
): Promise<FailedEmailAddress> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/failed-email-addresses/${encodeURIComponent(failedAddressId)}/clear-suppression`,
    { method: "POST", csrfToken },
  );
  return parseFailedEmailAddress(raw);
}

export type AuditExportFormat = "csv" | "json";

export async function exportAuditEvents(
  organizationId: string,
  format: AuditExportFormat,
): Promise<Blob> {
  const headers = new Headers({
    Accept: format === "csv" ? "text/csv" : "application/json",
  });
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }

  const path = `${organizationPath(organizationId)}/audit-events/export.${format}`;
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { headers, credentials: "same-origin" });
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
      // A JSON success body is not expected for exports; ignore parse errors.
      data = null;
    }
  }

  if (!response.ok) {
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}

export async function fetchAuditEvents(
  organizationId: string,
  options: { limit: number; offset: number },
): Promise<AuditEventList> {
  const params = new URLSearchParams({
    limit: String(options.limit),
    offset: String(options.offset),
  });
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/audit-events?${params.toString()}`,
  );
  const record = parser.record(raw);
  const limit = record.limit;
  const offset = record.offset;
  if (!Array.isArray(record.items) || typeof limit !== "number" || typeof offset !== "number") {
    throw parser.fail();
  }
  return { items: record.items.map(parseAuditEvent), limit, offset };
}
