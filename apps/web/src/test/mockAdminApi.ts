import { vi } from "vitest";

import type {
  AuditEventItem,
  FailedEmailAddress,
  Invitation,
  Membership,
  Permission,
  Role,
  RoleInput,
} from "../api/administration";
import type { OrganizationListItem } from "../api/organizations";
import { jsonResponse } from "./mockApi";

export const testOrganizationId = "11111111-1111-4111-8111-111111111111";

export const testRoleIds = {
  admin: "aaaaaaaa-aaaa-4aaa-8aaa-000000000001",
  auditor: "aaaaaaaa-aaaa-4aaa-8aaa-000000000002",
  member: "aaaaaaaa-aaaa-4aaa-8aaa-000000000003",
} as const;

const defaultOrganization: OrganizationListItem = {
  id: testOrganizationId,
  name: "Synthetic Acme",
  slug: "synthetic-acme",
  status: "active",
  timezone: "UTC",
  default_locale: "en",
  created_at: "2026-01-01T09:00:00Z",
  updated_at: "2026-01-02T09:00:00Z",
  membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
};

const defaultPermissions: Permission[] = [
  { code: "organization.read", description: "Read organization settings." },
  { code: "organization.update", description: "Update organization settings." },
  { code: "user.read", description: "Read organization memberships." },
  { code: "user.manage", description: "Suspend or reactivate memberships." },
  { code: "role.read", description: "Read roles and permissions." },
  { code: "role.manage", description: "Create and update roles." },
  { code: "audit.read", description: "Read tenant audit events." },
];

const defaultRoles: Role[] = [
  {
    id: testRoleIds.admin,
    name: "Organization Admin",
    description: "Full tenant administration.",
    scope_type: "organization",
    permissions: defaultPermissions.map((permission) => permission.code),
  },
  {
    id: testRoleIds.auditor,
    name: "Auditor",
    description: "Read-only audit access.",
    scope_type: "organization",
    permissions: ["organization.read", "audit.read"],
  },
  {
    id: testRoleIds.member,
    name: "Member",
    description: "Basic organization access.",
    scope_type: "organization",
    permissions: ["organization.read"],
  },
];

const defaultInvitations: Invitation[] = [
  {
    id: "eeeeeeee-eeee-4eee-8eee-000000000001",
    email: "new.hire@synthetic-acme.test",
    role: { id: testRoleIds.auditor, name: "Auditor" },
    status: "pending",
    email_delivery: {
      status: "delivered",
      attempts: 1,
      last_error_code: null,
      next_attempt_at: null,
      sent_at: "2026-01-04T09:01:00Z",
    },
    invited_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
    expires_at: "2026-01-11T09:00:00Z",
    accepted_at: null,
    revoked_at: null,
    created_at: "2026-01-04T09:00:00Z",
    updated_at: "2026-01-04T09:00:00Z",
  },
  {
    id: "eeeeeeee-eeee-4eee-8eee-000000000002",
    email: "expired.invite@synthetic-acme.test",
    role: { id: testRoleIds.member, name: "Member" },
    status: "expired",
    email_delivery: {
      status: "failed",
      attempts: 1,
      last_error_code: "permanent_delivery_failed",
      next_attempt_at: null,
      sent_at: null,
    },
    invited_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
    expires_at: "2026-01-03T09:00:00Z",
    accepted_at: null,
    revoked_at: null,
    created_at: "2025-12-27T09:00:00Z",
    updated_at: "2026-01-03T09:00:00Z",
  },
  {
    id: "eeeeeeee-eeee-4eee-8eee-000000000003",
    email: "joined.person@synthetic-acme.test",
    role: { id: testRoleIds.member, name: "Member" },
    status: "accepted",
    email_delivery: {
      status: "delivered",
      attempts: 1,
      last_error_code: null,
      next_attempt_at: null,
      sent_at: "2025-12-29T09:01:00Z",
    },
    invited_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
    expires_at: "2026-01-05T09:00:00Z",
    accepted_at: "2026-01-02T11:00:00Z",
    revoked_at: null,
    created_at: "2025-12-29T09:00:00Z",
    updated_at: "2026-01-02T11:00:00Z",
  },
];

const defaultFailedEmailAddresses: FailedEmailAddress[] = [
  {
    id: "f0000000-0000-4000-8000-000000000001",
    email: "blocked.mailbox@synthetic-acme.test",
    bounce_type: "hard",
    suppressed: true,
    reason_code: "mailbox_unavailable",
    bounce_count: 2,
    first_bounced_at: "2026-01-04T09:00:00Z",
    last_bounced_at: "2026-01-04T11:30:00Z",
    suppression_cleared_at: null,
    suppression_cleared_by_display_name: null,
  },
  {
    id: "f0000000-0000-4000-8000-000000000002",
    email: "soft.bounce@synthetic-acme.test",
    bounce_type: "soft",
    suppressed: false,
    reason_code: "mailbox_full",
    bounce_count: 1,
    first_bounced_at: "2026-01-03T10:00:00Z",
    last_bounced_at: "2026-01-03T10:00:00Z",
    suppression_cleared_at: null,
    suppression_cleared_by_display_name: null,
  },
];

const defaultMemberships: Membership[] = [
  {
    id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
    user_id: "cccccccc-cccc-4ccc-8ccc-000000000001",
    email: "admin@synthetic-acme.test",
    display_name: "Avery Admin",
    user_status: "active",
    status: "active",
    joined_at: "2026-01-01T09:00:00Z",
    roles: [{ id: testRoleIds.admin, name: "Organization Admin" }],
  },
  {
    id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
    user_id: "cccccccc-cccc-4ccc-8ccc-000000000002",
    email: "morgan@synthetic-acme.test",
    display_name: "Morgan Member",
    user_status: "active",
    status: "active",
    joined_at: "2026-01-02T09:00:00Z",
    roles: [{ id: testRoleIds.member, name: "Member" }],
  },
  {
    id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000003",
    user_id: "cccccccc-cccc-4ccc-8ccc-000000000003",
    email: "riley@synthetic-acme.test",
    display_name: "Riley Auditor",
    user_status: "active",
    status: "active",
    joined_at: "2026-01-03T09:00:00Z",
    roles: [{ id: testRoleIds.auditor, name: "Auditor" }],
  },
];

export function createAuditEvents(count: number): AuditEventItem[] {
  return Array.from({ length: count }, (_, index) => ({
    id: `e0000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
    action: index === 0 ? "membership.roles_updated" : "role.updated",
    entity_type: index === 0 ? "membership" : "role",
    entity_id: index === 0 ? "bbbbbbbb-bbbb-4bbb-8bbb-000000000002" : testRoleIds.member,
    actor_user_id: "cccccccc-cccc-4ccc-8ccc-000000000001",
    actor_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
    occurred_at: new Date(Date.UTC(2026, 0, 1, 12, index)).toISOString(),
    request_id: `req-audit-${index + 1}`,
    safe_metadata: index === 0 ? { role_ids: [testRoleIds.auditor] } : {},
  }));
}

export interface AdminApiFailure {
  status: number;
  code: string;
  message: string;
  requestId?: string;
}

export interface AdminApiOptions {
  session?: boolean;
  auditEvents?: AuditEventItem[];
  membershipPatchError?: AdminApiFailure;
  roleCreateError?: AdminApiFailure;
  roleUpdateError?: AdminApiFailure;
  auditError?: AdminApiFailure;
  invitations?: Invitation[];
  invitationsError?: AdminApiFailure;
  invitationCreateError?: AdminApiFailure;
  invitationResendError?: AdminApiFailure;
  failedEmailAddresses?: FailedEmailAddress[];
  failedEmailAddressesError?: AdminApiFailure;
  failedEmailAddressesClearError?: AdminApiFailure;
  myPermissions?: string[];
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

export function stubAdminApi(options: AdminApiOptions = {}) {
  const organizations = clone([defaultOrganization]);
  const memberships = clone(defaultMemberships);
  const roles = clone(defaultRoles);
  const permissions = clone(defaultPermissions);
  const myPermissions = clone(
    options.myPermissions ?? defaultPermissions.map((permission) => permission.code),
  );
  const auditEvents = clone(options.auditEvents ?? createAuditEvents(2));
  const invitations = clone(options.invitations ?? defaultInvitations);
  const failedEmailAddresses = clone(options.failedEmailAddresses ?? defaultFailedEmailAddresses);
  let invitationCounter = 0;

  const fail = (failure: AdminApiFailure) => {
    const requestId = failure.requestId ?? "req-admin-test";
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
    const bodyText = typeof init?.body === "string" ? init.body : "";
    const base = `/api/v1/organizations/${testOrganizationId}`;

    if (path === "/api/v1/auth/session" && method === "GET") {
      if (!options.session) {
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
            id: "cccccccc-cccc-4ccc-8ccc-000000000001",
            subject: "dev-acme-admin",
            email: "admin@synthetic-acme.test",
            display_name: "Avery Admin",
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

    if (path === `${base}/memberships` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: memberships }));
    }

    const membershipPatch = path.match(new RegExp(`^${base}/memberships/([^/]+)$`));
    if (membershipPatch && method === "PATCH") {
      if (options.membershipPatchError) {
        return Promise.resolve(fail(options.membershipPatchError));
      }
      const membership = memberships.find((item) => item.id === membershipPatch[1]);
      const body = JSON.parse(bodyText) as { status?: Membership["status"] };
      if (!membership || (body.status !== "active" && body.status !== "suspended")) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Membership not found." }),
        );
      }
      membership.status = body.status;
      return Promise.resolve(jsonResponse(membership));
    }

    const membershipRoles = path.match(new RegExp(`^${base}/memberships/([^/]+)/roles$`));
    if (membershipRoles && method === "PUT") {
      const membership = memberships.find((item) => item.id === membershipRoles[1]);
      const body = JSON.parse(bodyText) as { role_ids?: string[] };
      if (!membership || !Array.isArray(body.role_ids)) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Membership not found." }),
        );
      }
      membership.roles = roles
        .filter((role) => body.role_ids?.includes(role.id))
        .map((role) => ({ id: role.id, name: role.name }));
      return Promise.resolve(jsonResponse(membership));
    }

    if (path === `${base}/roles` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: roles }));
    }

    if (path === `${base}/permissions` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }

    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: myPermissions }));
    }

    if (path === `${base}/roles` && method === "POST") {
      if (options.roleCreateError) {
        return Promise.resolve(fail(options.roleCreateError));
      }
      const body = JSON.parse(bodyText) as Partial<RoleInput>;
      const role: Role = {
        id: "dddddddd-dddd-4ddd-8ddd-000000000001",
        name: body.name ?? "",
        description: body.description ?? null,
        scope_type: "organization",
        permissions: body.permission_codes ?? [],
      };
      roles.push(role);
      return Promise.resolve(jsonResponse(role, { status: 201 }));
    }

    const roleUpdate = path.match(new RegExp(`^${base}/roles/([^/]+)$`));
    if (roleUpdate && method === "PATCH") {
      if (options.roleUpdateError) {
        return Promise.resolve(fail(options.roleUpdateError));
      }
      const role = roles.find((item) => item.id === roleUpdate[1]);
      const body = JSON.parse(bodyText) as Partial<RoleInput>;
      if (!role) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Role not found." }),
        );
      }
      if (body.name !== undefined) {
        role.name = body.name;
      }
      if (body.description !== undefined) {
        role.description = body.description;
      }
      if (body.permission_codes !== undefined) {
        role.permissions = body.permission_codes;
      }
      return Promise.resolve(jsonResponse(role));
    }

    if (path === `${base}/invitations` && method === "GET") {
      if (options.invitationsError) {
        return Promise.resolve(fail(options.invitationsError));
      }
      return Promise.resolve(jsonResponse({ items: invitations }));
    }

    if (path === `${base}/invitations` && method === "POST") {
      if (options.invitationCreateError) {
        return Promise.resolve(fail(options.invitationCreateError));
      }
      const body = JSON.parse(bodyText) as { email?: string; role_id?: string };
      const role = roles.find((item) => item.id === body.role_id);
      if (!body.email || !role) {
        return Promise.resolve(
          fail({ status: 422, code: "validation_error", message: "Request validation failed." }),
        );
      }
      invitationCounter += 1;
      const now = new Date(Date.UTC(2026, 0, 4, 12, invitationCounter)).toISOString();
      const invitation: Invitation = {
        id: `eeeeeeee-eeee-4eee-8eee-${String(invitationCounter + 10).padStart(12, "0")}`,
        email: body.email,
        role: { id: role.id, name: role.name },
        status: "pending",
        email_delivery: {
          status: "queued",
          attempts: 0,
          last_error_code: null,
          next_attempt_at: now,
          sent_at: null,
        },
        invited_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
        expires_at: "2026-01-11T12:00:00Z",
        accepted_at: null,
        revoked_at: null,
        created_at: now,
        updated_at: now,
      };
      invitations.unshift(invitation);
      return Promise.resolve(jsonResponse(invitation, { status: 201 }));
    }

    const invitationResend = path.match(new RegExp(`^${base}/invitations/([^/]+)/resend$`));
    if (invitationResend && method === "POST") {
      if (options.invitationResendError) {
        return Promise.resolve(fail(options.invitationResendError));
      }
      const invitation = invitations.find((item) => item.id === invitationResend[1]);
      if (!invitation) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Invitation not found." }),
        );
      }
      if (invitation.status !== "pending" && invitation.status !== "expired") {
        return Promise.resolve(
          fail({ status: 409, code: "conflict", message: "Invitation cannot be resent." }),
        );
      }
      invitationCounter += 1;
      invitation.status = "pending";
      invitation.revoked_at = null;
      invitation.updated_at = new Date(Date.UTC(2026, 0, 4, 13, invitationCounter)).toISOString();
      invitation.email_delivery = {
        status: "queued",
        attempts: 0,
        last_error_code: null,
        next_attempt_at: invitation.updated_at,
        sent_at: null,
      };
      return Promise.resolve(jsonResponse(invitation));
    }

    const invitationRevoke = path.match(new RegExp(`^${base}/invitations/([^/]+)/revoke$`));
    if (invitationRevoke && method === "POST") {
      const invitation = invitations.find((item) => item.id === invitationRevoke[1]);
      if (!invitation) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Invitation not found." }),
        );
      }
      if (invitation.status !== "pending") {
        return Promise.resolve(
          fail({ status: 409, code: "conflict", message: "Invitation cannot be revoked." }),
        );
      }
      invitation.status = "revoked";
      invitation.revoked_at = "2026-01-04T14:00:00Z";
      invitation.updated_at = invitation.revoked_at;
      invitation.email_delivery = {
        status: "cancelled",
        attempts: invitation.email_delivery.attempts,
        last_error_code: "invitation_revoked",
        next_attempt_at: null,
        sent_at: null,
      };
      return Promise.resolve(jsonResponse(invitation));
    }

    if (path === `${base}/failed-email-addresses` && method === "GET") {
      if (options.failedEmailAddressesError) {
        return Promise.resolve(fail(options.failedEmailAddressesError));
      }
      return Promise.resolve(jsonResponse({ items: failedEmailAddresses }));
    }

    const failedAddressClear = path.match(
      new RegExp(`^${base}/failed-email-addresses/([^/]+)/clear-suppression$`),
    );
    if (failedAddressClear && method === "POST") {
      if (options.failedEmailAddressesClearError) {
        return Promise.resolve(fail(options.failedEmailAddressesClearError));
      }
      const address = failedEmailAddresses.find((item) => item.id === failedAddressClear[1]);
      if (!address) {
        return Promise.resolve(
          fail({
            status: 404,
            code: "not_found",
            message: "The requested resource was not found.",
          }),
        );
      }
      if (!address.suppressed) {
        return Promise.resolve(
          fail({ status: 409, code: "conflict", message: "This email address is not suppressed." }),
        );
      }
      address.suppressed = false;
      address.suppression_cleared_at = "2026-01-04T15:00:00Z";
      address.suppression_cleared_by_display_name = "Avery Admin";
      return Promise.resolve(jsonResponse(address));
    }

    if (path === `${base}/audit-events` && method === "GET") {
      if (options.auditError) {
        return Promise.resolve(fail(options.auditError));
      }
      const limit = Number(url.searchParams.get("limit") ?? "50");
      const offset = Number(url.searchParams.get("offset") ?? "0");
      return Promise.resolve(
        jsonResponse({
          items: auditEvents.slice(offset, offset + limit),
          limit,
          offset,
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
