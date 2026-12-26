import { vi } from "vitest";

import type { OrganizationListItem } from "../api/organizations";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const organization: OrganizationListItem = {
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

const entries = [
  {
    kind: "controls",
    label: "Controls",
    title: "ACME-CTL-001 — Quarterly access review",
    subtitle: "Implemented control",
    href: "/controls",
    terms: "acme-ctl-001 quarterly access review",
  },
  {
    kind: "risks",
    label: "Risks",
    title: "ACME-RSK-001 — Privileged access misuse",
    subtitle: "Risk score 16",
    href: "/risks",
    terms: "acme-rsk-001 privileged access misuse",
  },
  {
    kind: "privacy",
    label: "Privacy",
    title: "DSR-2026-001 — Access request",
    subtitle: "In progress",
    href: "/privacy",
    terms: "dsr-2026-001 access request",
  },
];

export function stubSearchApi() {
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
      return Promise.resolve(jsonResponse({ items: [organization] }));
    }
    if (path === `/api/v1/organizations/${testOrganizationId}/permissions/me` && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: [
            "control.read",
            "risk.read",
            "privacy.read",
            "evidence.read",
            "document.read",
            "audit_program.read",
            "action.read",
            "asset.read",
            "vendor.read",
            "integration.read",
            "automation.read",
          ],
        }),
      );
    }
    if (path === "/api/v1/search" && method === "GET") {
      const query = (url.searchParams.get("q") ?? "").trim().toLowerCase();
      const limit = Number(url.searchParams.get("limit") ?? "5") || 5;
      const matching = entries.filter((entry) => entry.terms.includes(query));
      const groups = new Map<string, { kind: string; label: string; items: unknown[] }>();
      for (const entry of matching) {
        const group = groups.get(entry.kind) ?? { kind: entry.kind, label: entry.label, items: [] };
        if (group.items.length < limit) {
          group.items.push({
            id: `00000000-0000-4000-8000-${String(group.items.length + 1).padStart(12, "0")}`,
            title: entry.title,
            subtitle: entry.subtitle,
            href: entry.href,
          });
        }
        groups.set(entry.kind, group);
      }
      return Promise.resolve(
        jsonResponse({
          query,
          limit,
          groups: [...groups.values()],
        }),
      );
    }
    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
