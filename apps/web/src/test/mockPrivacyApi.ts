import { vi } from "vitest";

import type { OrganizationListItem } from "../api/organizations";
import type { DataSubjectRequest, Dpia, ProcessingActivity } from "../api/privacy";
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

const adminRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};

const MEMBERSHIP_USER_ID = "cccccccc-cccc-4ccc-8ccc-000000000001";
const ACTIVITY_ID = "a1a1a1a1-a1a1-41a1-81a1-000000000001";
const DPIA_ID = "b2b2b2b2-b2b2-42b2-82b2-000000000001";
const DSR_ID = "c3c3c3c3-c3c3-43c3-83c3-000000000001";
const VENDOR_ID = "d4d4d4d4-d4d4-44d4-84d4-000000000001";

const seededActivity: ProcessingActivity = {
  id: ACTIVITY_ID,
  activity_code: "HR-PROC-001",
  name: "Synthetic employee HR records",
  purpose: "Synthetic workforce administration and payroll preparation.",
  lawful_basis: "contract",
  controller_role: "controller",
  special_category_data: true,
  data_subject_categories: "Synthetic employees",
  personal_data_categories: "Contact details, employment and absence data",
  systems: "Synthetic HRIS and payroll system",
  retention_period: "7 years after employment ends",
  transfer_mechanism: null,
  vendor_id: null,
  owner: adminRef,
  status: "active",
  last_reviewed_at: "2026-12-01",
  next_review_at: "2027-12-01",
  dpia_count: 1,
  created_at: "2026-12-15T09:00:00Z",
  updated_at: "2026-12-15T09:00:00Z",
};

const seededDpia: Dpia = {
  id: DPIA_ID,
  processing_activity_id: ACTIVITY_ID,
  activity_code: "HR-PROC-001",
  activity_name: "Synthetic employee HR records",
  title: "Synthetic HR records DPIA",
  status: "pending_dpo",
  screening_outcome: "required",
  risk_rating: "high",
  necessity_assessment:
    "Synthetic assessment: processing is necessary for workforce administration.",
  risk_description: "Synthetic assessment: special category data increases impact if misused.",
  mitigation_measures: "Synthetic mitigation: role-based access and encryption in the HR system.",
  residual_risk_rating: "medium",
  dpo_opinion: null,
  next_review_at: "2027-06-01",
  created_by: adminRef,
  created_at: "2026-12-15T09:00:00Z",
  updated_at: "2026-12-15T09:00:00Z",
};

const seededDsr: DataSubjectRequest = {
  id: DSR_ID,
  request_code: "DSR-2026-001",
  request_type: "access",
  requester_name: "Synthetic Employee A",
  identity_verified: true,
  received_at: "2026-12-10",
  due_at: "2027-01-09",
  overdue: false,
  status: "in_progress",
  processing_activity_id: ACTIVITY_ID,
  activity_code: "HR-PROC-001",
  activity_name: "Synthetic employee HR records",
  resolution_summary: null,
  completed_at: null,
  created_by: adminRef,
  created_at: "2026-12-15T09:00:00Z",
  updated_at: "2026-12-15T09:00:00Z",
};

const CLOSED = new Set(["completed", "rejected", "withdrawn"]);

function errorResponse(status: number, code: string, message: string) {
  return jsonResponse({ error: { code, message, request_id: "test-request" } }, { status });
}

export interface PrivacyApiOptions {
  permissions?: string[];
}

export function stubPrivacyApi(options: PrivacyApiOptions = {}) {
  const permissions = options.permissions ?? ["privacy.read", "privacy.manage"];
  const activities: ProcessingActivity[] = structuredClone([seededActivity]);
  const dpias: Dpia[] = structuredClone([seededDpia]);
  const dsrs: DataSubjectRequest[] = structuredClone([seededDsr]);

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const method = (init?.method ?? "GET").toUpperCase();
    const bodyText = typeof init?.body === "string" ? init.body : "";
    const base = `/api/v1/organizations/${testOrganizationId}`;
    const now = "2026-12-26T10:00:00Z";

    if (path === "/api/v1/auth/session" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          user: {
            id: MEMBERSHIP_USER_ID,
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
    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }
    if (path === `${base}/memberships` && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: [
            {
              id: adminRef.id,
              user_id: MEMBERSHIP_USER_ID,
              email: adminRef.email,
              display_name: adminRef.display_name,
              user_status: "active",
              status: "active",
              joined_at: "2026-01-01T09:00:00Z",
              roles: [],
            },
          ],
        }),
      );
    }
    if (path === "/api/v1/vendors" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: [
            {
              id: VENDOR_ID,
              vendor_code: "VEND-001",
              name: "Synthetic Payroll Cloud",
              category: "cloud",
              description: null,
              criticality: "high",
              status: "active",
              contact_name: null,
              contact_email: null,
              contact_phone: null,
              owner: null,
              next_review_at: null,
              assessment_count: 0,
              created_at: "2026-01-01T09:00:00Z",
              updated_at: "2026-01-01T09:00:00Z",
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        }),
      );
    }

    if (path === "/api/v1/privacy/processing-activities" && method === "GET") {
      const search = (url.searchParams.get("search") ?? "").toLowerCase();
      const status = url.searchParams.get("status") ?? "";
      const items = activities.filter(
        (item) =>
          (!search ||
            item.name.toLowerCase().includes(search) ||
            item.activity_code.toLowerCase().includes(search) ||
            item.purpose.toLowerCase().includes(search)) &&
          (!status || item.status === status),
      );
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 25, offset: 0 }));
    }
    if (path === "/api/v1/privacy/processing-activities" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const code = String(body.activity_code).toUpperCase();
      if (activities.some((item) => item.activity_code === code)) {
        return Promise.resolve(
          errorResponse(409, "conflict", "A processing activity with this code already exists."),
        );
      }
      const owner = body.owner_membership_id === adminRef.id ? adminRef : null;
      const created: ProcessingActivity = {
        id: "a1a1a1a1-a1a1-41a1-81a1-000000000099",
        activity_code: code,
        name: String(body.name),
        purpose: String(body.purpose),
        lawful_basis: body.lawful_basis as ProcessingActivity["lawful_basis"],
        controller_role: body.controller_role as ProcessingActivity["controller_role"],
        special_category_data: body.special_category_data === true,
        data_subject_categories: String(body.data_subject_categories),
        personal_data_categories: String(body.personal_data_categories),
        systems: (body.systems as string | null) ?? null,
        retention_period: String(body.retention_period),
        transfer_mechanism: (body.transfer_mechanism as string | null) ?? null,
        vendor_id: (body.vendor_id as string | null) ?? null,
        owner,
        status: body.status as ProcessingActivity["status"],
        last_reviewed_at: (body.last_reviewed_at as string | null) ?? null,
        next_review_at: (body.next_review_at as string | null) ?? null,
        dpia_count: 0,
        created_at: now,
        updated_at: now,
      };
      activities.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const activityMatch = path.match(/^\/api\/v1\/privacy\/processing-activities\/([^/]+)$/);
    if (activityMatch && method === "PATCH") {
      const target = activities.find((item) => item.id === activityMatch[1]);
      if (!target) {
        return Promise.resolve(errorResponse(404, "not_found", "Not found."));
      }
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      Object.assign(target, body, { updated_at: now });
      if (typeof body.activity_code === "string") {
        target.activity_code = body.activity_code.toUpperCase();
      }
      if (typeof body.owner_membership_id === "string") {
        target.owner = body.owner_membership_id === adminRef.id ? adminRef : null;
      }
      return Promise.resolve(jsonResponse(target));
    }

    if (path === "/api/v1/privacy/dpias" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: dpias, total: dpias.length, limit: 50, offset: 0 }),
      );
    }
    if (path === "/api/v1/privacy/dpias" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      if (
        (body.status === "approved" || body.status === "rejected") &&
        !(typeof body.dpo_opinion === "string" && body.dpo_opinion.trim())
      ) {
        return Promise.resolve(
          errorResponse(422, "validation_error", "A DPO opinion is required."),
        );
      }
      const activity = activities.find((item) => item.id === body.processing_activity_id);
      if (!activity) {
        return Promise.resolve(errorResponse(404, "not_found", "Activity not found."));
      }
      const created: Dpia = {
        id: "b2b2b2b2-b2b2-42b2-82b2-000000000099",
        processing_activity_id: activity.id,
        activity_code: activity.activity_code,
        activity_name: activity.name,
        title: String(body.title),
        status: body.status as Dpia["status"],
        screening_outcome: body.screening_outcome as Dpia["screening_outcome"],
        risk_rating: body.risk_rating as Dpia["risk_rating"],
        necessity_assessment: String(body.necessity_assessment),
        risk_description: String(body.risk_description),
        mitigation_measures: (body.mitigation_measures as string | null) ?? null,
        residual_risk_rating: (body.residual_risk_rating as Dpia["residual_risk_rating"]) ?? null,
        dpo_opinion: (body.dpo_opinion as string | null) ?? null,
        next_review_at: (body.next_review_at as string | null) ?? null,
        created_by: adminRef,
        created_at: now,
        updated_at: now,
      };
      dpias.unshift(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const dpiaMatch = path.match(/^\/api\/v1\/privacy\/dpias\/([^/]+)$/);
    if (dpiaMatch && method === "PATCH") {
      const target = dpias.find((item) => item.id === dpiaMatch[1]);
      if (!target) {
        return Promise.resolve(errorResponse(404, "not_found", "Not found."));
      }
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      Object.assign(target, body, { updated_at: now });
      if (
        (target.status === "approved" || target.status === "rejected") &&
        !(target.dpo_opinion && target.dpo_opinion.trim())
      ) {
        return Promise.resolve(
          errorResponse(422, "validation_error", "A DPO opinion is required."),
        );
      }
      return Promise.resolve(jsonResponse(target));
    }

    if (path === "/api/v1/privacy/data-subject-requests" && method === "GET") {
      const status = url.searchParams.get("status") ?? "";
      const items = dsrs.filter((item) => !status || item.status === status);
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 50, offset: 0 }));
    }
    if (path === "/api/v1/privacy/data-subject-requests" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const code = String(body.request_code).toUpperCase();
      if (dsrs.some((item) => item.request_code === code)) {
        return Promise.resolve(
          errorResponse(409, "conflict", "A data subject request with this code already exists."),
        );
      }
      const received = String(body.received_at);
      const dueDate = new Date(`${received}T00:00:00Z`);
      dueDate.setUTCDate(dueDate.getUTCDate() + 30);
      const activity = activities.find((item) => item.id === body.processing_activity_id);
      const created: DataSubjectRequest = {
        id: "c3c3c3c3-c3c3-43c3-83c3-000000000099",
        request_code: code,
        request_type: body.request_type as DataSubjectRequest["request_type"],
        requester_name: String(body.requester_name),
        identity_verified: body.identity_verified === true,
        received_at: received,
        due_at: dueDate.toISOString().slice(0, 10),
        overdue: false,
        status: "received",
        processing_activity_id: activity?.id ?? null,
        activity_code: activity?.activity_code ?? null,
        activity_name: activity?.name ?? null,
        resolution_summary: null,
        completed_at: null,
        created_by: adminRef,
        created_at: now,
        updated_at: now,
      };
      dsrs.unshift(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const dsrMatch = path.match(/^\/api\/v1\/privacy\/data-subject-requests\/([^/]+)$/);
    if (dsrMatch && method === "PATCH") {
      const target = dsrs.find((item) => item.id === dsrMatch[1]);
      if (!target) {
        return Promise.resolve(errorResponse(404, "not_found", "Not found."));
      }
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const nextStatus = typeof body.status === "string" ? body.status : target.status;
      const summary =
        body.resolution_summary !== undefined
          ? (body.resolution_summary as string | null)
          : target.resolution_summary;
      if (nextStatus === "completed" && !(summary && summary.trim())) {
        return Promise.resolve(
          errorResponse(
            422,
            "validation_error",
            "A resolution summary is required to complete a data subject request.",
          ),
        );
      }
      target.status = nextStatus as DataSubjectRequest["status"];
      target.identity_verified =
        body.identity_verified !== undefined
          ? body.identity_verified === true
          : target.identity_verified;
      target.resolution_summary = summary;
      target.completed_at = CLOSED.has(target.status) ? now : null;
      target.overdue =
        !CLOSED.has(target.status) && target.due_at < new Date().toISOString().slice(0, 10);
      target.updated_at = now;
      return Promise.resolve(jsonResponse(target));
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, activities, dpias, dsrs };
}
