import { vi } from "vitest";

import type { OrganizationListItem } from "../api/organizations";
import type {
  DataSubjectRequest,
  Dpia,
  PrivacyBreach,
  PrivacyConsent,
  PrivacyTransfer,
  ProcessingActivity,
} from "../api/privacy";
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
const BREACH_ID = "e5e5e5e5-e5e5-45e5-85e5-000000000001";
const TRANSFER_ID = "f6f6f6f6-f6f6-46f6-86f6-000000000001";
const CONSENT_ID = "17171717-1717-4717-8717-000000000001";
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

const seededBreach: PrivacyBreach = {
  id: BREACH_ID,
  breach_code: "BR-2026-001",
  title: "Synthetic lost laptop",
  description: "Synthetic unencrypted laptop was lost in transit.",
  discovered_at: "2026-12-20T09:00:00Z",
  occurred_at: "2026-12-19T18:00:00Z",
  risk_level: "high",
  status: "assessing",
  supervisory_notification_required: true,
  supervisory_notified_at: null,
  notification_due_at: "2026-12-23T09:00:00Z",
  individuals_notified_at: null,
  affected_data_categories: "Contact details, employment data",
  affected_individuals_estimate: 42,
  root_cause: null,
  remediation_summary: null,
  owner: adminRef,
  created_by: adminRef,
  created_at: "2026-12-20T09:30:00Z",
  updated_at: "2026-12-20T09:30:00Z",
};

const seededTransfer: PrivacyTransfer = {
  id: TRANSFER_ID,
  transfer_code: "TR-2026-001",
  recipient_name: "Synthetic Cloud Provider",
  recipient_country: "US",
  mechanism: "scc",
  tia_summary: "Synthetic transfer impact assessment summary.",
  safeguard_reference: "SCC-2021-synthetic",
  processing_activity_id: ACTIVITY_ID,
  activity_code: "HR-PROC-001",
  activity_name: "Synthetic employee HR records",
  status: "active",
  review_at: "2027-06-01",
  owner: adminRef,
  created_by: adminRef,
  created_at: "2026-12-15T09:00:00Z",
  updated_at: "2026-12-15T09:00:00Z",
};

const seededConsent: PrivacyConsent = {
  id: CONSENT_ID,
  consent_code: "CON-2026-001",
  subject_reference: "SUBJ-SYN-001",
  purpose: "Synthetic marketing communication consent",
  lawful_basis: "consent",
  processing_activity_id: ACTIVITY_ID,
  activity_code: "HR-PROC-001",
  activity_name: "Synthetic employee HR records",
  status: "active",
  granted_at: "2026-12-01",
  withdrawn_at: null,
  expires_at: "2027-12-01",
  evidence_reference: "Synthetic consent form v1",
  notes: null,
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
  const breaches: PrivacyBreach[] = structuredClone([seededBreach]);
  const transfers: PrivacyTransfer[] = structuredClone([seededTransfer]);
  const consents: PrivacyConsent[] = structuredClone([seededConsent]);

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
      const dueDays = typeof body.due_days === "number" ? body.due_days : 30;
      dueDate.setUTCDate(dueDate.getUTCDate() + dueDays);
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

    if (path === "/api/v1/privacy/breaches" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: breaches, total: breaches.length, limit: 50, offset: 0 }),
      );
    }
    if (path === "/api/v1/privacy/breaches" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const code = String(body.breach_code).toUpperCase();
      if (breaches.some((item) => item.breach_code === code)) {
        return Promise.resolve(
          errorResponse(409, "conflict", "A privacy breach with this code already exists."),
        );
      }
      const ownerId = typeof body.owner_membership_id === "string" ? body.owner_membership_id : "";
      const created: PrivacyBreach = {
        id: "e5e5e5e5-e5e5-45e5-85e5-000000000099",
        breach_code: code,
        title: String(body.title),
        description: String(body.description),
        discovered_at: String(body.discovered_at),
        occurred_at: (body.occurred_at as string | null) ?? null,
        risk_level: body.risk_level as PrivacyBreach["risk_level"],
        status: body.status as PrivacyBreach["status"],
        supervisory_notification_required: body.supervisory_notification_required === true,
        supervisory_notified_at: (body.supervisory_notified_at as string | null) ?? null,
        notification_due_at: (body.notification_due_at as string | null) ?? null,
        individuals_notified_at: (body.individuals_notified_at as string | null) ?? null,
        affected_data_categories: String(body.affected_data_categories),
        affected_individuals_estimate:
          typeof body.affected_individuals_estimate === "number"
            ? body.affected_individuals_estimate
            : null,
        root_cause: (body.root_cause as string | null) ?? null,
        remediation_summary: (body.remediation_summary as string | null) ?? null,
        owner: ownerId === adminRef.id ? adminRef : null,
        created_by: adminRef,
        created_at: now,
        updated_at: now,
      };
      breaches.unshift(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const breachMatch = path.match(/^\/api\/v1\/privacy\/breaches\/([^/]+)$/);
    if (breachMatch && method === "PATCH") {
      const target = breaches.find((item) => item.id === breachMatch[1]);
      if (!target) return Promise.resolve(errorResponse(404, "not_found", "Not found."));
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const nextCode =
        typeof body.breach_code === "string" ? body.breach_code.toUpperCase() : target.breach_code;
      if (breaches.some((item) => item.id !== target.id && item.breach_code === nextCode)) {
        return Promise.resolve(
          errorResponse(409, "conflict", "A privacy breach with this code already exists."),
        );
      }
      target.breach_code = nextCode;
      if (typeof body.title === "string") target.title = body.title;
      if (typeof body.description === "string") target.description = body.description;
      if (typeof body.discovered_at === "string") target.discovered_at = body.discovered_at;
      if ("occurred_at" in body) target.occurred_at = body.occurred_at as string | null;
      if (typeof body.risk_level === "string")
        target.risk_level = body.risk_level as PrivacyBreach["risk_level"];
      if (typeof body.status === "string") target.status = body.status as PrivacyBreach["status"];
      if ("supervisory_notification_required" in body)
        target.supervisory_notification_required = body.supervisory_notification_required === true;
      if ("supervisory_notified_at" in body)
        target.supervisory_notified_at = body.supervisory_notified_at as string | null;
      if ("notification_due_at" in body)
        target.notification_due_at = body.notification_due_at as string | null;
      if ("individuals_notified_at" in body)
        target.individuals_notified_at = body.individuals_notified_at as string | null;
      if (typeof body.affected_data_categories === "string")
        target.affected_data_categories = body.affected_data_categories;
      if ("affected_individuals_estimate" in body)
        target.affected_individuals_estimate =
          typeof body.affected_individuals_estimate === "number"
            ? body.affected_individuals_estimate
            : null;
      if ("root_cause" in body) target.root_cause = body.root_cause as string | null;
      if ("remediation_summary" in body)
        target.remediation_summary = body.remediation_summary as string | null;
      if ("owner_membership_id" in body)
        target.owner = body.owner_membership_id === adminRef.id ? adminRef : null;
      target.updated_at = now;
      return Promise.resolve(jsonResponse(target));
    }
    if (path === "/api/v1/privacy/transfers" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: transfers, total: transfers.length, limit: 50, offset: 0 }),
      );
    }
    if (path === "/api/v1/privacy/transfers" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const code = String(body.transfer_code).toUpperCase();
      if (transfers.some((item) => item.transfer_code === code)) {
        return Promise.resolve(
          errorResponse(409, "conflict", "A transfer with this code already exists."),
        );
      }
      const activity = activities.find((item) => item.id === body.processing_activity_id);
      const ownerId = typeof body.owner_membership_id === "string" ? body.owner_membership_id : "";
      const created: PrivacyTransfer = {
        id: "f6f6f6f6-f6f6-46f6-86f6-000000000099",
        transfer_code: code,
        recipient_name: String(body.recipient_name),
        recipient_country: String(body.recipient_country),
        mechanism: body.mechanism as PrivacyTransfer["mechanism"],
        tia_summary: (body.tia_summary as string | null) ?? null,
        safeguard_reference: (body.safeguard_reference as string | null) ?? null,
        processing_activity_id: activity?.id ?? null,
        activity_code: activity?.activity_code ?? null,
        activity_name: activity?.name ?? null,
        status: body.status as PrivacyTransfer["status"],
        review_at: (body.review_at as string | null) ?? null,
        owner: ownerId === adminRef.id ? adminRef : null,
        created_by: adminRef,
        created_at: now,
        updated_at: now,
      };
      transfers.unshift(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const transferMatch = path.match(/^\/api\/v1\/privacy\/transfers\/([^/]+)$/);
    if (transferMatch && method === "PATCH") {
      const target = transfers.find((item) => item.id === transferMatch[1]);
      if (!target) return Promise.resolve(errorResponse(404, "not_found", "Not found."));
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      if (typeof body.transfer_code === "string")
        target.transfer_code = body.transfer_code.toUpperCase();
      if (typeof body.recipient_name === "string") target.recipient_name = body.recipient_name;
      if (typeof body.recipient_country === "string")
        target.recipient_country = body.recipient_country;
      if (typeof body.mechanism === "string")
        target.mechanism = body.mechanism as PrivacyTransfer["mechanism"];
      if ("tia_summary" in body) target.tia_summary = body.tia_summary as string | null;
      if ("safeguard_reference" in body)
        target.safeguard_reference = body.safeguard_reference as string | null;
      if ("processing_activity_id" in body) {
        const activity = activities.find((item) => item.id === body.processing_activity_id);
        target.processing_activity_id = activity?.id ?? null;
        target.activity_code = activity?.activity_code ?? null;
        target.activity_name = activity?.name ?? null;
      }
      if (typeof body.status === "string") target.status = body.status as PrivacyTransfer["status"];
      if ("review_at" in body) target.review_at = body.review_at as string | null;
      if ("owner_membership_id" in body)
        target.owner = body.owner_membership_id === adminRef.id ? adminRef : null;
      target.updated_at = now;
      return Promise.resolve(jsonResponse(target));
    }
    if (path === "/api/v1/privacy/consents" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: consents, total: consents.length, limit: 50, offset: 0 }),
      );
    }
    if (path === "/api/v1/privacy/consents" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const code = String(body.consent_code).toUpperCase();
      if (consents.some((item) => item.consent_code === code)) {
        return Promise.resolve(
          errorResponse(409, "conflict", "A consent with this code already exists."),
        );
      }
      const activity = activities.find((item) => item.id === body.processing_activity_id);
      const created: PrivacyConsent = {
        id: "17171717-1717-4717-8717-000000000099",
        consent_code: code,
        subject_reference: String(body.subject_reference),
        purpose: String(body.purpose),
        lawful_basis: body.lawful_basis as PrivacyConsent["lawful_basis"],
        processing_activity_id: activity?.id ?? null,
        activity_code: activity?.activity_code ?? null,
        activity_name: activity?.name ?? null,
        status: body.status as PrivacyConsent["status"],
        granted_at: String(body.granted_at),
        withdrawn_at: (body.withdrawn_at as string | null) ?? null,
        expires_at: (body.expires_at as string | null) ?? null,
        evidence_reference: (body.evidence_reference as string | null) ?? null,
        notes: (body.notes as string | null) ?? null,
        created_by: adminRef,
        created_at: now,
        updated_at: now,
      };
      consents.unshift(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const consentMatch = path.match(/^\/api\/v1\/privacy\/consents\/([^/]+)$/);
    if (consentMatch && method === "PATCH") {
      const target = consents.find((item) => item.id === consentMatch[1]);
      if (!target) return Promise.resolve(errorResponse(404, "not_found", "Not found."));
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      if (typeof body.consent_code === "string")
        target.consent_code = body.consent_code.toUpperCase();
      if (typeof body.subject_reference === "string")
        target.subject_reference = body.subject_reference;
      if (typeof body.purpose === "string") target.purpose = body.purpose;
      if (typeof body.lawful_basis === "string")
        target.lawful_basis = body.lawful_basis as PrivacyConsent["lawful_basis"];
      if ("processing_activity_id" in body) {
        const activity = activities.find((item) => item.id === body.processing_activity_id);
        target.processing_activity_id = activity?.id ?? null;
        target.activity_code = activity?.activity_code ?? null;
        target.activity_name = activity?.name ?? null;
      }
      if (typeof body.status === "string") target.status = body.status as PrivacyConsent["status"];
      if (typeof body.granted_at === "string") target.granted_at = body.granted_at;
      if ("withdrawn_at" in body) target.withdrawn_at = body.withdrawn_at as string | null;
      if ("expires_at" in body) target.expires_at = body.expires_at as string | null;
      if ("evidence_reference" in body)
        target.evidence_reference = body.evidence_reference as string | null;
      if ("notes" in body) target.notes = body.notes as string | null;
      target.updated_at = now;
      return Promise.resolve(jsonResponse(target));
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, activities, dpias, dsrs, breaches, transfers, consents };
}
