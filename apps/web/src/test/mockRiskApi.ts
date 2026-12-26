import { vi } from "vitest";

import type { Control } from "../api/isms";
import type { OrganizationListItem } from "../api/organizations";
import type {
  Risk,
  RiskControlLink,
  RiskDetail,
  RiskInput,
  RiskStatus,
  RiskTreatment,
  RiskTreatmentInput,
  TreatmentOption,
  TreatmentStatus,
} from "../api/risks";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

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

const adminRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};

const memberRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
  display_name: "Morgan Member",
  email: "morgan@synthetic-acme.test",
};

const defaultMemberships = [
  {
    id: adminRef.id,
    user_id: "cccccccc-cccc-4ccc-8ccc-000000000001",
    email: adminRef.email,
    display_name: adminRef.display_name,
    user_status: "active",
    status: "active" as const,
    joined_at: "2026-01-01T09:00:00Z",
    roles: [{ id: "aaaaaaaa-aaaa-4aaa-8aaa-000000000001", name: "Organization Administrator" }],
  },
  {
    id: memberRef.id,
    user_id: "cccccccc-cccc-4ccc-8ccc-000000000002",
    email: memberRef.email,
    display_name: memberRef.display_name,
    user_status: "active",
    status: "active" as const,
    joined_at: "2026-01-02T09:00:00Z",
    roles: [{ id: "aaaaaaaa-aaaa-4aaa-8aaa-000000000003", name: "Member" }],
  },
];

const accessCategoryId = "91919191-9191-4191-8191-000000000001";
const operationalCategoryId = "91919191-9191-4191-8191-000000000002";
const seededRiskId = "92929292-9292-4292-8292-000000000001";
const secondRiskId = "92929292-9292-4292-8292-000000000002";
const controlOneId = "34343434-3434-4343-8343-000000000001";
const controlTwoId = "34343434-3434-4343-8343-000000000002";
const controlThreeId = "34343434-3434-4343-8343-000000000003";
const seededTreatmentId = "93939393-9393-4393-8393-000000000001";
const secondTreatmentId = "93939393-9393-4393-8393-000000000002";

export const riskTestIds = {
  accessCategoryId,
  operationalCategoryId,
  seededRiskId,
  secondRiskId,
  controlOneId,
  controlTwoId,
  controlThreeId,
  seededTreatmentId,
  secondTreatmentId,
  memberMembershipId: memberRef.id,
};

const categories = [
  {
    id: accessCategoryId,
    name: "Access and identity",
    description: "Synthetic risks related to access and identity.",
  },
  {
    id: operationalCategoryId,
    name: "Operational resilience",
    description: "Synthetic risks related to operations and recovery.",
  },
];

const controls: Control[] = [
  {
    id: controlOneId,
    control_code: "ACME-CTL-001",
    title: "Quarterly access review",
    description: "Review synthetic privileged accounts each quarter.",
    control_domain: "Access management",
    control_type: "Preventive",
    owner: memberRef,
    implementation_status: "implemented",
    review_date: "2027-03-31",
    mapping_count: 1,
    created_at: "2026-01-05T09:00:00Z",
    updated_at: "2026-01-10T09:00:00Z",
  },
  {
    id: controlTwoId,
    control_code: "ACME-CTL-002",
    title: "Backup restore test",
    description: "Test synthetic backups on a quarterly schedule.",
    control_domain: "Resilience",
    control_type: "Corrective",
    owner: adminRef,
    implementation_status: "in_progress",
    review_date: "2027-04-30",
    mapping_count: 0,
    created_at: "2026-01-05T09:00:00Z",
    updated_at: "2026-01-10T09:00:00Z",
  },
  {
    id: controlThreeId,
    control_code: "ACME-CTL-003",
    title: "Synthetic monitoring alerts",
    description: "Alert on synthetic service monitoring thresholds.",
    control_domain: "Operations",
    control_type: "Detective",
    owner: adminRef,
    implementation_status: "planned",
    review_date: "2027-05-31",
    mapping_count: 0,
    created_at: "2026-01-05T09:00:00Z",
    updated_at: "2026-01-10T09:00:00Z",
  },
];

function link(
  id: string,
  riskId: string,
  control: Control,
  relationshipType: RiskControlLink["relationship_type"],
): RiskControlLink {
  return {
    id,
    risk_id: riskId,
    control: {
      id: control.id,
      control_code: control.control_code,
      title: control.title,
      implementation_status: control.implementation_status,
      control_domain: control.control_domain,
    },
    relationship_type: relationshipType,
    created_at: "2026-01-11T09:00:00Z",
    updated_at: "2026-01-11T09:00:00Z",
  };
}

const defaultDetails: RiskDetail[] = [
  {
    id: seededRiskId,
    risk_code: "ACME-RSK-001",
    title: "Privileged access misuse",
    risk_statement: "Synthetic risk statement: excessive privileged access could be misused.",
    cause: "Access rights are not reviewed consistently.",
    event: "A former synthetic administrator retains access.",
    consequence: "Unauthorized changes to synthetic systems.",
    category: { id: accessCategoryId, name: "Access and identity" },
    owner: adminRef,
    treatment_option: "mitigate",
    status: "in_treatment",
    inherent_likelihood: 4,
    inherent_impact: 5,
    inherent_score: 20,
    residual_likelihood: 2,
    residual_impact: 4,
    residual_score: 8,
    scoring_model_version: "likelihood-impact-v1",
    review_date: "2027-06-30",
    control_count: 2,
    treatment_count: 1,
    created_at: "2026-01-11T09:00:00Z",
    updated_at: "2026-01-11T09:00:00Z",
    controls: [
      link(
        "94949494-9494-4494-8494-000000000001",
        seededRiskId,
        controls[0] as Control,
        "mitigating",
      ),
      link(
        "94949494-9494-4494-8494-000000000002",
        seededRiskId,
        controls[1] as Control,
        "supporting",
      ),
    ],
    treatments: [
      {
        id: seededTreatmentId,
        risk_id: seededRiskId,
        treatment_description:
          "Continue quarterly access reviews and add synthetic monitoring alerts.",
        owner: adminRef,
        target_date: "2027-03-31",
        status: "in_progress",
        created_at: "2026-01-11T09:00:00Z",
        updated_at: "2026-01-11T09:00:00Z",
      },
    ],
    status_history: [
      {
        id: "95959595-9595-4595-8595-000000000001",
        risk_id: seededRiskId,
        from_status: "assessing",
        to_status: "in_treatment",
        changed_by: adminRef,
        changed_at: "2026-01-11T09:00:00Z",
        source: "update",
        note: "Initial successful assessment.",
      },
      {
        id: "95959595-9595-4595-8595-000000000002",
        risk_id: seededRiskId,
        from_status: null,
        to_status: "assessing",
        changed_by: adminRef,
        changed_at: "2026-01-11T08:00:00Z",
        source: "create",
        note: "Risk created",
      },
    ],
  },
  {
    id: secondRiskId,
    risk_code: "ACME-RSK-002",
    title: "Backup restore failure",
    risk_statement:
      "Synthetic risk statement: backup restoration may fail during a recovery event.",
    cause: "Restore procedures are tested infrequently.",
    event: "A required synthetic backup cannot be restored.",
    consequence: "Extended recovery time for synthetic services.",
    category: { id: operationalCategoryId, name: "Operational resilience" },
    owner: memberRef,
    treatment_option: "mitigate",
    status: "treatment_planned",
    inherent_likelihood: 3,
    inherent_impact: 4,
    inherent_score: 12,
    residual_likelihood: 2,
    residual_impact: 3,
    residual_score: 6,
    scoring_model_version: "likelihood-impact-v1",
    review_date: "2027-04-30",
    control_count: 1,
    treatment_count: 1,
    created_at: "2026-01-11T09:00:00Z",
    updated_at: "2026-01-11T09:00:00Z",
    controls: [
      link(
        "94949494-9494-4494-8494-000000000003",
        secondRiskId,
        controls[1] as Control,
        "mitigating",
      ),
    ],
    treatments: [
      {
        id: secondTreatmentId,
        risk_id: secondRiskId,
        treatment_description: "Run a synthetic restore test and document the result.",
        owner: memberRef,
        target_date: "2027-05-31",
        status: "planned",
        created_at: "2026-01-11T09:00:00Z",
        updated_at: "2026-01-11T09:00:00Z",
      },
    ],
    status_history: [
      {
        id: "95959595-9595-4595-8595-000000000003",
        risk_id: secondRiskId,
        from_status: null,
        to_status: "treatment_planned",
        changed_by: memberRef,
        changed_at: "2026-01-11T09:00:00Z",
        source: "create",
        note: "Risk created",
      },
    ],
  },
];

function syncCounts(detail: RiskDetail): void {
  detail.control_count = detail.controls.length;
  detail.treatment_count = detail.treatments.length;
}

function toRisk(detail: RiskDetail): Risk {
  return {
    id: detail.id,
    risk_code: detail.risk_code,
    title: detail.title,
    risk_statement: detail.risk_statement,
    cause: detail.cause,
    event: detail.event,
    consequence: detail.consequence,
    category: detail.category,
    owner: detail.owner,
    treatment_option: detail.treatment_option,
    status: detail.status,
    inherent_likelihood: detail.inherent_likelihood,
    inherent_impact: detail.inherent_impact,
    inherent_score: detail.inherent_score,
    residual_likelihood: detail.residual_likelihood,
    residual_impact: detail.residual_impact,
    residual_score: detail.residual_score,
    scoring_model_version: detail.scoring_model_version,
    review_date: detail.review_date,
    control_count: detail.control_count,
    treatment_count: detail.treatment_count,
    created_at: detail.created_at,
    updated_at: detail.updated_at,
  };
}

function ownerRef(memberships: typeof defaultMemberships, membershipId: string | null) {
  const membership = memberships.find((item) => item.id === membershipId);
  return membership
    ? {
        id: membership.id,
        display_name: membership.display_name,
        email: membership.email,
      }
    : null;
}

function categoryRef(categoryId: string) {
  const category = categories.find((item) => item.id === categoryId);
  return category
    ? { id: category.id, name: category.name }
    : (categories[0] as (typeof categories)[number]);
}

export interface RiskApiFailure {
  status: number;
  code: string;
  message: string;
  requestId?: string;
}

export interface RiskApiOptions {
  session?: boolean;
  workspaceError?: RiskApiFailure;
  createError?: RiskApiFailure;
  updateError?: RiskApiFailure;
  linkError?: RiskApiFailure;
  treatmentError?: RiskApiFailure;
}

export function stubRiskApi(options: RiskApiOptions = {}) {
  const organizations = structuredClone([defaultOrganization]);
  const memberships = structuredClone(defaultMemberships);
  const riskCategories = structuredClone(categories);
  const details = structuredClone(defaultDetails);
  const controlItems = structuredClone(controls);

  const fail = (failure: RiskApiFailure) => {
    const requestId = failure.requestId ?? "req-risk-test";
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

    if (options.workspaceError && path.startsWith(base)) {
      return Promise.resolve(fail(options.workspaceError));
    }

    if (path === `${base}/memberships` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: memberships }));
    }

    if (path === `${base}/controls` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: controlItems }));
    }

    if (path === `${base}/risk-categories` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: riskCategories }));
    }

    if (path === `${base}/risks` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: details.map(toRisk) }));
    }

    if (path === `${base}/risks` && method === "POST") {
      if (options.createError) {
        return Promise.resolve(fail(options.createError));
      }
      const body = JSON.parse(bodyText) as RiskInput;
      const now = "2026-01-12T09:00:00Z";
      const id = "92929292-9292-4292-8292-000000000010";
      const detail: RiskDetail = {
        id,
        risk_code: body.risk_code,
        title: body.title,
        risk_statement: body.risk_statement,
        cause: body.cause,
        event: body.event,
        consequence: body.consequence,
        category: categoryRef(body.category_id),
        owner: ownerRef(memberships, body.owner_membership_id),
        treatment_option: body.treatment_option,
        status: body.status,
        inherent_likelihood: body.inherent_likelihood,
        inherent_impact: body.inherent_impact,
        inherent_score: body.inherent_likelihood * body.inherent_impact,
        residual_likelihood: body.residual_likelihood,
        residual_impact: body.residual_impact,
        residual_score:
          body.residual_likelihood !== null && body.residual_impact !== null
            ? body.residual_likelihood * body.residual_impact
            : null,
        scoring_model_version: "likelihood-impact-v1",
        review_date: body.review_date,
        control_count: 0,
        treatment_count: 0,
        created_at: now,
        updated_at: now,
        controls: [],
        treatments: [],
        status_history: [
          {
            id: "95959595-9595-4595-8595-000000000010",
            risk_id: id,
            from_status: null,
            to_status: body.status,
            changed_by: adminRef,
            changed_at: now,
            source: "manual",
            note: "Risk created",
          },
        ],
      };
      details.push(detail);
      return Promise.resolve(jsonResponse(detail, { status: 201 }));
    }

    const riskMatch = path.match(new RegExp(`^${base}/risks/([^/]+)$`));
    if (riskMatch && method === "GET") {
      const detail = details.find((item) => item.id === riskMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Risk not found." }),
        );
      }
      return Promise.resolve(jsonResponse(detail));
    }

    if (riskMatch && method === "PATCH") {
      if (options.updateError) {
        return Promise.resolve(fail(options.updateError));
      }
      const detail = details.find((item) => item.id === riskMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Risk not found." }),
        );
      }
      const body = JSON.parse(bodyText) as Partial<RiskInput> & {
        status_note?: string;
      };
      if (body.title !== undefined) {
        detail.title = body.title;
      }
      if (body.risk_statement !== undefined) {
        detail.risk_statement = body.risk_statement;
      }
      if (body.cause !== undefined) {
        detail.cause = body.cause;
      }
      if (body.event !== undefined) {
        detail.event = body.event;
      }
      if (body.consequence !== undefined) {
        detail.consequence = body.consequence;
      }
      if (body.category_id !== undefined) {
        detail.category = categoryRef(body.category_id);
      }
      if (body.owner_membership_id !== undefined) {
        detail.owner = ownerRef(memberships, body.owner_membership_id);
      }
      if (body.treatment_option !== undefined) {
        detail.treatment_option = body.treatment_option as TreatmentOption | null;
      }
      if (body.review_date !== undefined) {
        detail.review_date = body.review_date;
      }
      if (body.inherent_likelihood !== undefined) {
        detail.inherent_likelihood = body.inherent_likelihood;
      }
      if (body.inherent_impact !== undefined) {
        detail.inherent_impact = body.inherent_impact;
      }
      detail.inherent_score = detail.inherent_likelihood * detail.inherent_impact;
      if (body.residual_likelihood !== undefined) {
        detail.residual_likelihood = body.residual_likelihood;
      }
      if (body.residual_impact !== undefined) {
        detail.residual_impact = body.residual_impact;
      }
      detail.residual_score =
        detail.residual_likelihood !== null && detail.residual_impact !== null
          ? detail.residual_likelihood * detail.residual_impact
          : null;
      if (body.status !== undefined && body.status !== detail.status) {
        detail.status_history.unshift({
          id: `95959595-9595-4595-8595-${String(detail.status_history.length + 1).padStart(12, "0")}`,
          risk_id: detail.id,
          from_status: detail.status,
          to_status: body.status as RiskStatus,
          changed_by: adminRef,
          changed_at: "2026-01-12T10:00:00Z",
          source: "manual",
          note: body.status_note ?? null,
        });
        detail.status = body.status;
      }
      detail.updated_at = "2026-01-12T10:00:00Z";
      syncCounts(detail);
      return Promise.resolve(jsonResponse(detail));
    }

    const linkMatch = path.match(new RegExp(`^${base}/risks/([^/]+)/controls/([^/]+)$`));
    if (linkMatch && method === "PUT") {
      if (options.linkError) {
        return Promise.resolve(fail(options.linkError));
      }
      const detail = details.find((item) => item.id === linkMatch[1]);
      const control = controlItems.find((item) => item.id === linkMatch[2]);
      if (!detail || !control) {
        return Promise.resolve(
          fail({ status: 422, code: "validation_error", message: "Control not found." }),
        );
      }
      const body = JSON.parse(bodyText) as {
        relationship_type: RiskControlLink["relationship_type"];
      };
      const existing = detail.controls.find((item) => item.control.id === control.id);
      const saved: RiskControlLink = existing
        ? {
            ...existing,
            relationship_type: body.relationship_type,
            updated_at: "2026-01-12T11:00:00Z",
          }
        : link("94949494-9494-4494-8494-000000000010", detail.id, control, body.relationship_type);
      if (existing) {
        existing.relationship_type = saved.relationship_type;
        existing.updated_at = saved.updated_at;
      } else {
        detail.controls.push(saved);
      }
      syncCounts(detail);
      return Promise.resolve(jsonResponse(saved));
    }

    if (linkMatch && method === "DELETE") {
      const detail = details.find((item) => item.id === linkMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Risk not found." }),
        );
      }
      const index = detail.controls.findIndex((item) => item.control.id === linkMatch[2]);
      if (index < 0) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Control link not found." }),
        );
      }
      detail.controls.splice(index, 1);
      syncCounts(detail);
      return Promise.resolve(new Response(null, { status: 204 }));
    }

    const treatmentCreateMatch = path.match(new RegExp(`^${base}/risks/([^/]+)/treatments$`));
    if (treatmentCreateMatch && method === "POST") {
      if (options.treatmentError) {
        return Promise.resolve(fail(options.treatmentError));
      }
      const detail = details.find((item) => item.id === treatmentCreateMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Risk not found." }),
        );
      }
      const body = JSON.parse(bodyText) as RiskTreatmentInput;
      const owner = ownerRef(memberships, body.owner_membership_id) ?? adminRef;
      const treatment: RiskTreatment = {
        id: "93939393-9393-4393-8393-000000000010",
        risk_id: detail.id,
        treatment_description: body.treatment_description,
        owner,
        target_date: body.target_date,
        status: body.status,
        created_at: "2026-01-12T12:00:00Z",
        updated_at: "2026-01-12T12:00:00Z",
      };
      detail.treatments.push(treatment);
      syncCounts(detail);
      return Promise.resolve(jsonResponse(treatment, { status: 201 }));
    }

    const treatmentMatch = path.match(new RegExp(`^${base}/risks/([^/]+)/treatments/([^/]+)$`));
    if (treatmentMatch && method === "PATCH") {
      if (options.treatmentError) {
        return Promise.resolve(fail(options.treatmentError));
      }
      const detail = details.find((item) => item.id === treatmentMatch[1]);
      const treatment = detail?.treatments.find((item) => item.id === treatmentMatch[2]);
      if (!detail || !treatment) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Treatment not found." }),
        );
      }
      const body = JSON.parse(bodyText) as Partial<RiskTreatmentInput>;
      if (body.treatment_description !== undefined) {
        treatment.treatment_description = body.treatment_description;
      }
      if (body.owner_membership_id !== undefined) {
        treatment.owner = ownerRef(memberships, body.owner_membership_id) ?? treatment.owner;
      }
      if (body.target_date !== undefined) {
        treatment.target_date = body.target_date;
      }
      if (body.status !== undefined) {
        treatment.status = body.status as TreatmentStatus;
      }
      treatment.updated_at = "2026-01-12T13:00:00Z";
      return Promise.resolve(jsonResponse(treatment));
    }

    if (path === "/api/v1/imports/risks" && method === "POST") {
      const body = JSON.parse(bodyText) as { csv_text: string; dry_run?: boolean };
      const lines = body.csv_text.trim().split(/\r?\n/).filter(Boolean);
      const header = (lines[0] ?? "").toLowerCase();
      if (!header.includes("risk_code") || !header.includes("title")) {
        return Promise.resolve(
          fail({
            status: 422,
            code: "validation_error",
            message: "CSV header is missing required columns: risk_code, title.",
          }),
        );
      }
      const total = Math.max(0, lines.length - 1);
      const dryRun = body.dry_run !== false;
      return Promise.resolve(
        jsonResponse({
          total_rows: total,
          created: dryRun ? 0 : total,
          dry_run: dryRun,
          errors: [],
        }),
      );
    }
    if (path === "/api/v1/imports/risks/template.xlsx" && method === "GET") {
      return Promise.resolve(
        new Response(new Uint8Array([80, 75, 3, 4]), {
          status: 200,
          headers: {
            "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          },
        }),
      );
    }
    if (path === "/api/v1/imports/risks/export.xlsx" && method === "GET") {
      return Promise.resolve(
        new Response(new Uint8Array([80, 75, 3, 4]), {
          status: 200,
          headers: {
            "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          },
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
