import { apiRequest } from "./client";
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

export interface Invitation {
  id: string;
  email: string;
  role: RoleRef;
  status: InvitationStatus;
  invited_by_membership_id: string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface IssuedInvitation extends Invitation {
  token: string;
}

export interface InvitationInput {
  email: string;
  role_id: string;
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
    invited_by_membership_id: parser.string(record, "invited_by_membership_id"),
    expires_at: parser.string(record, "expires_at"),
    accepted_at: parser.nullableString(record, "accepted_at"),
    revoked_at: parser.nullableString(record, "revoked_at"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseIssuedInvitation(value: unknown): IssuedInvitation {
  const record = parser.record(value);
  return { ...parseInvitation(record), token: parser.string(record, "token") };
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
): Promise<IssuedInvitation> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/invitations`, {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseIssuedInvitation(raw);
}

export async function resendInvitation(
  organizationId: string,
  invitationId: string,
  csrfToken: string | null,
): Promise<IssuedInvitation> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/invitations/${encodeURIComponent(invitationId)}/resend`,
    { method: "POST", csrfToken },
  );
  return parseIssuedInvitation(raw);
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
