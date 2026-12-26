import { vi } from "vitest";

import type { DocumentItem, DocumentStatus } from "../api/documents";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const versionId = "f5f5f5f5-f5f5-45f5-85f5-000000000001";
const documentId = "d4d4d4d4-d4d4-44d4-84d4-000000000001";

export const documentTestIds = { documentId, versionId };

function baseDocument(): DocumentItem {
  return {
    id: documentId,
    document_code: "ACME-POL-001",
    title: "Access control policy",
    description: "Synthetic controlled policy.",
    document_type: "policy",
    owner_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
    owner_display_name: "Morgan Member",
    status: "in_review",
    review_due_on: "2027-03-01",
    review_state: "scheduled",
    versions: [
      {
        id: versionId,
        version_label: "1.0",
        filename: "policy.pdf",
        content_type: "application/pdf",
        size_bytes: 18,
        sha256: "a".repeat(64),
        scan_status: "not_scanned",
        uploaded_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
        uploaded_by_display_name: "Morgan Member",
        uploaded_at: "2026-12-02T09:00:00Z",
        approval_status: "pending",
        approved_by_membership_id: null,
        approver_display_name: null,
        approved_at: null,
        approval_note: null,
        change_summary: "Initial issue",
      },
    ],
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-02T09:00:00Z",
  };
}

export interface DocumentsApiOptions {
  session?: boolean;
  permissions?: string[];
}

export function stubDocumentsApi(options: DocumentsApiOptions = {}) {
  const permissions = options.permissions ?? [
    "organization.read",
    "document.read",
    "document.manage",
    "document.approve",
  ];
  const items: DocumentItem[] = [baseDocument()];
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
                request_id: "req-documents-auth",
              },
            },
            { status: 401, headers: { "X-Request-ID": "req-documents-auth" } },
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

    if (path === `${base}/documents` && method === "GET") {
      return Promise.resolve(jsonResponse({ items }));
    }

    if (path === `${base}/documents` && method === "POST") {
      const body = JSON.parse(bodyText) as {
        document_code: string;
        title: string;
        description: string | null;
        document_type: DocumentItem["document_type"];
        review_due_on: string | null;
      };
      const created: DocumentItem = {
        ...baseDocument(),
        id: "d4d4d4d4-d4d4-44d4-84d4-000000000010",
        document_code: body.document_code.toUpperCase(),
        title: body.title,
        description: body.description,
        document_type: body.document_type,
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

    const versionMatch = path.match(new RegExp(`^${base}/documents/([^/]+)/versions$`));
    if (versionMatch && method === "POST") {
      const target = items.find((item) => item.id === versionMatch[1]);
      if (!target) {
        return Promise.resolve(jsonResponse({ error: { code: "not_found" } }, { status: 404 }));
      }
      const body = JSON.parse(bodyText) as {
        version_label: string;
        filename: string;
        content_type: string;
        content_base64: string;
        change_summary: string | null;
      };
      const label = body.version_label;
      target.versions.push({
        id: `f5f5f5f5-f5f5-45f5-85f5-00000000000${target.versions.length + 1}`,
        version_label: label,
        filename: body.filename,
        content_type: body.content_type,
        size_bytes: body.content_base64.length,
        sha256: "b".repeat(64),
        scan_status: "not_scanned",
        uploaded_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
        uploaded_by_display_name: "Avery Admin",
        uploaded_at: "2026-12-11T09:00:00Z",
        approval_status: "pending",
        approved_by_membership_id: null,
        approver_display_name: null,
        approved_at: null,
        approval_note: null,
        change_summary: body.change_summary,
      });
      target.status = "in_review";
      target.updated_at = "2026-12-11T09:00:00Z";
      return Promise.resolve(jsonResponse(target, { status: 201 }));
    }

    const decisionMatch = path.match(
      new RegExp(`^${base}/documents/([^/]+)/versions/([^/]+)/decision$`),
    );
    if (decisionMatch && method === "POST") {
      const target = items.find((item) => item.id === decisionMatch[1]);
      const version = target?.versions.find((entry) => entry.id === decisionMatch[2]);
      if (!target || !version) {
        return Promise.resolve(jsonResponse({ error: { code: "not_found" } }, { status: 404 }));
      }
      const body = JSON.parse(bodyText) as {
        decision: "approved" | "rejected";
        note: string | null;
      };
      version.approval_status = body.decision;
      version.approved_at = "2026-12-12T09:00:00Z";
      version.approved_by_membership_id = "bbbbbbbb-bbbb-4bbb-8bbb-000000000001";
      version.approver_display_name = "Avery Admin";
      version.approval_note = body.note;
      target.status = body.decision as DocumentStatus;
      target.updated_at = "2026-12-12T09:00:00Z";
      return Promise.resolve(jsonResponse(target));
    }

    const downloadMatch = path.match(
      new RegExp(`^${base}/documents/([^/]+)/versions/([^/]+)/download$`),
    );
    if (downloadMatch && method === "GET") {
      return Promise.resolve(
        new Response(new Blob(["%PDF-1.7 synthetic"], { type: "application/pdf" }), {
          status: 200,
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="policy.pdf"',
          },
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${path}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, items };
}
