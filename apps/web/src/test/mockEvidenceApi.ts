import { vi } from "vitest";

import type { EvidenceItem, EvidenceLink, EvidenceStatus } from "../api/evidence";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const versionId = "f4f4f4f4-f4f4-44f4-84f4-000000000001";
const evidenceId = "e4e4e4e4-e4e4-44e4-84e4-000000000001";
const linkId = "a5a5a5a5-a5a5-45a5-85a5-000000000001";
const linkedRiskId = "11111111-1111-4111-8111-000000000001";

export const evidenceTestIds = { evidenceId, versionId, linkId, linkedRiskId };

function baseEvidence(): EvidenceItem {
  return {
    id: evidenceId,
    title: "Quarterly access review evidence",
    description: "Synthetic access review package.",
    source: "Internal review",
    collected_on: "2026-12-01",
    review_due_on: "2027-03-01",
    review_state: "scheduled",
    status: "submitted",
    owner_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
    owner_display_name: "Morgan Member",
    control_id: "34343434-3434-4343-8343-000000000001",
    control_code: "ACME-CTL-001",
    requirement_id: null,
    requirement_code: null,
    reviewed_by_membership_id: null,
    reviewer_display_name: null,
    reviewed_at: null,
    review_note: null,
    versions: [
      {
        id: versionId,
        version_number: 1,
        filename: "review.pdf",
        content_type: "application/pdf",
        size_bytes: 18,
        sha256: "a".repeat(64),
        scan_status: "not_scanned",
        uploaded_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
        uploaded_at: "2026-12-02T09:00:00Z",
      },
    ],
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-02T09:00:00Z",
  };
}

export interface EvidenceApiOptions {
  session?: boolean;
  permissions?: string[];
}

export function stubEvidenceApi(options: EvidenceApiOptions = {}) {
  const permissions = options.permissions ?? [
    "organization.read",
    "evidence.read",
    "evidence.manage",
    "evidence.review",
  ];
  const items: EvidenceItem[] = [baseEvidence()];
  const links: EvidenceLink[] = [
    {
      id: linkId,
      evidence_id: evidenceId,
      entity_type: "risk",
      entity_id: linkedRiskId,
      linked_by: {
        id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
        display_name: "Avery Admin",
        email: "admin@synthetic-acme.test",
      },
      created_at: "2026-12-12T10:00:00Z",
    },
  ];
  const base = `/api/v1/organizations/${testOrganizationId}`;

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
          jsonResponse(
            {
              error: {
                code: "authentication_required",
                message: "Authentication is required.",
                request_id: "req-evidence-auth",
              },
            },
            { status: 401, headers: { "X-Request-ID": "req-evidence-auth" } },
          ),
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
              membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
            },
          ],
        }),
      );
    }

    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }

    if (path === `${base}/evidence` && method === "GET") {
      return Promise.resolve(jsonResponse({ items }));
    }

    if (path === `${base}/evidence` && method === "POST") {
      const body = JSON.parse(bodyText) as {
        title: string;
        description: string | null;
        source: string | null;
        collected_on: string | null;
        review_due_on: string | null;
      };
      const created: EvidenceItem = {
        ...baseEvidence(),
        id: "e4e4e4e4-e4e4-44e4-84e4-000000000010",
        title: body.title,
        description: body.description,
        source: body.source,
        collected_on: body.collected_on,
        review_due_on: body.review_due_on,
        review_state: body.review_due_on ? "scheduled" : "not_set",
        status: "draft",
        versions: [],
        created_at: "2026-12-10T09:00:00Z",
        updated_at: "2026-12-10T09:00:00Z",
      };
      items.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }

    const linksMatch = path.match(new RegExp(`^${base}/evidence/([^/]+)/links$`));
    if (linksMatch && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: links.filter((link) => link.evidence_id === linksMatch[1]) }),
      );
    }
    if (linksMatch && method === "POST") {
      const body = JSON.parse(bodyText) as {
        entity_type: EvidenceLink["entity_type"];
        entity_id: string;
      };
      if (links.some((link) => link.entity_id === body.entity_id)) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "conflict", message: "This record is already linked." } },
            { status: 409 },
          ),
        );
      }
      const created: EvidenceLink = {
        id: "a5a5a5a5-a5a5-45a5-85a5-000000000002",
        evidence_id: linksMatch[1] ?? evidenceId,
        entity_type: body.entity_type,
        entity_id: body.entity_id,
        linked_by: {
          id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
          display_name: "Avery Admin",
          email: "admin@synthetic-acme.test",
        },
        created_at: "2026-12-13T10:00:00Z",
      };
      links.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const removeLinkMatch = path.match(new RegExp(`^${base}/evidence/([^/]+)/links/([^/]+)$`));
    if (removeLinkMatch && method === "DELETE") {
      const index = links.findIndex((link) => link.id === removeLinkMatch[2]);
      if (index === -1) {
        return Promise.resolve(jsonResponse({ error: { code: "not_found" } }, { status: 404 }));
      }
      links.splice(index, 1);
      return Promise.resolve(new Response(null, { status: 204 }));
    }

    const versionMatch = path.match(new RegExp(`^${base}/evidence/([^/]+)/versions$`));
    if (versionMatch && method === "POST") {
      const target = items.find((item) => item.id === versionMatch[1]);
      if (!target) {
        return Promise.resolve(jsonResponse({ error: { code: "not_found" } }, { status: 404 }));
      }
      const body = JSON.parse(bodyText) as {
        filename: string;
        content_type: string;
        content_base64: string;
      };
      target.versions.push({
        id: "f4f4f4f4-f4f4-44f4-84f4-000000000002",
        version_number: target.versions.length + 1,
        filename: body.filename,
        content_type: body.content_type,
        size_bytes: body.content_base64.length,
        sha256: "b".repeat(64),
        scan_status: "not_scanned",
        uploaded_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
        uploaded_at: "2026-12-11T09:00:00Z",
      });
      target.status = "submitted";
      target.reviewed_at = null;
      target.reviewed_by_membership_id = null;
      target.reviewer_display_name = null;
      target.review_note = null;
      return Promise.resolve(jsonResponse(target, { status: 201 }));
    }

    const reviewMatch = path.match(new RegExp(`^${base}/evidence/([^/]+)/review$`));
    if (reviewMatch && method === "POST") {
      const target = items.find((item) => item.id === reviewMatch[1]);
      if (!target) {
        return Promise.resolve(jsonResponse({ error: { code: "not_found" } }, { status: 404 }));
      }
      const body = JSON.parse(bodyText) as { decision: EvidenceStatus; note: string | null };
      target.status = body.decision;
      target.reviewed_at = "2026-12-12T09:00:00Z";
      target.reviewed_by_membership_id = "bbbbbbbb-bbbb-4bbb-8bbb-000000000001";
      target.reviewer_display_name = "Avery Admin";
      target.review_note = body.note;
      return Promise.resolve(jsonResponse(target));
    }

    const downloadMatch = path.match(
      new RegExp(`^${base}/evidence/([^/]+)/versions/([^/]+)/download$`),
    );
    if (downloadMatch && method === "GET") {
      return Promise.resolve(
        new Response(new Blob(["%PDF-1.7 synthetic"], { type: "application/pdf" }), {
          status: 200,
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="review.pdf"',
          },
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${path}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, items, links };
}
