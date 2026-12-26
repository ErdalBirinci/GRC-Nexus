import { vi } from "vitest";

import type { Escalation, EscalationSourceType, EscalationStatus } from "../api/remediation";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const adminRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};

const MEMBERSHIP_USER_ID = "cccccccc-cccc-4ccc-8ccc-000000000001";
const ACTION_ESCALATION_ID = "d5d5d5d5-d5d5-45d5-85d5-000000000001";
const DSR_ESCALATION_ID = "d5d5d5d5-d5d5-45d5-85d5-000000000002";

export const remediationTestIds = { ACTION_ESCALATION_ID, DSR_ESCALATION_ID };

function baseEscalations(): Escalation[] {
  return [
    {
      id: ACTION_ESCALATION_ID,
      source_type: "action",
      source_id: "11111111-1111-4111-8111-000000000001",
      source_reference: "ACT-0001",
      title: "Complete access review",
      due_on: "2026-12-01",
      days_overdue: 25,
      owner_membership_id: adminRef.id,
      owner_display_name: adminRef.display_name,
      severity: "high",
      status: "open",
      notified_at: null,
      resolved_at: null,
      created_at: "2026-12-02T09:00:00Z",
      updated_at: "2026-12-02T09:00:00Z",
    },
    {
      id: DSR_ESCALATION_ID,
      source_type: "dsr",
      source_id: "22222222-2222-4222-8222-000000000001",
      source_reference: "DSR-2026-001",
      title: "Answer synthetic access request",
      due_on: "2026-12-05",
      days_overdue: 21,
      owner_membership_id: null,
      owner_display_name: null,
      severity: "medium",
      status: "notified",
      notified_at: "2026-12-06T09:00:00Z",
      resolved_at: null,
      created_at: "2026-12-06T09:00:00Z",
      updated_at: "2026-12-06T09:00:00Z",
    },
  ];
}

export interface RemediationApiOptions {
  permissions?: string[];
}

export function stubRemediationApi(options: RemediationApiOptions = {}) {
  const permissions = options.permissions ?? [
    "organization.read",
    "remediation.read",
    "remediation.manage",
  ];
  const escalations: Escalation[] = baseEscalations();

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const method = (init?.method ?? "GET").toUpperCase();
    const bodyText = typeof init?.body === "string" ? init.body : "";
    const base = `/api/v1/organizations/${testOrganizationId}`;

    if (path === "/api/v1/auth/session" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          user: {
            id: MEMBERSHIP_USER_ID,
            subject: "dev-acme-admin",
            email: adminRef.email,
            display_name: adminRef.display_name,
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
              id: testOrganizationId,
              name: "Synthetic Acme",
              slug: "synthetic-acme",
              status: "active",
              timezone: "UTC",
              default_locale: "en",
              created_at: "2026-01-01T09:00:00Z",
              updated_at: "2026-01-02T09:00:00Z",
              membership_id: adminRef.id,
            },
          ],
        }),
      );
    }
    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }
    if (path === "/api/v1/remediation/escalations" && method === "GET") {
      const status = url.searchParams.get("status") ?? "";
      const sourceType = url.searchParams.get("source_type") ?? "";
      const items = escalations.filter(
        (item) =>
          (!status || item.status === status) &&
          (!sourceType || item.source_type === (sourceType as EscalationSourceType)),
      );
      return Promise.resolve(jsonResponse({ items, total: items.length }));
    }
    if (path === "/api/v1/remediation/escalations/scan" && method === "POST") {
      const asOf = url.searchParams.get("as_of");
      const first = escalations[0];
      if (asOf && first) {
        first.days_overdue = Math.max(
          0,
          Math.round(
            (new Date(`${asOf}T00:00:00Z`).getTime() - new Date("2026-12-01T00:00:00Z").getTime()) /
              86_400_000,
          ),
        );
      }
      return Promise.resolve(jsonResponse({ items: escalations, total: escalations.length }));
    }
    const escalationMatch = path.match(new RegExp("^/api/v1/remediation/escalations/([^/]+)$"));
    if (escalationMatch && method === "PATCH") {
      const target = escalations.find((item) => item.id === escalationMatch[1]);
      if (!target) {
        return Promise.resolve(jsonResponse({ error: { code: "not_found" } }, { status: 404 }));
      }
      const body = JSON.parse(bodyText) as { status: EscalationStatus };
      target.status = body.status;
      target.resolved_at = body.status === "resolved" ? "2026-12-26T10:00:00Z" : null;
      target.updated_at = "2026-12-26T10:00:00Z";
      return Promise.resolve(jsonResponse(target));
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${path}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, escalations };
}
