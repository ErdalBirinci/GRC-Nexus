import { vi } from "vitest";

import type {
  Assessment,
  Control,
  ControlDetail,
  ControlStatus,
  Framework,
  Mapping,
  Requirement,
  SoAItem,
} from "../api/isms";
import type { OrganizationListItem } from "../api/organizations";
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
    roles: [{ id: "aaaaaaaa-aaaa-4aaa-8aaa-000000000001", name: "Organization Admin" }],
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

const frameworkId = "ffffffff-ffff-4fff-8fff-000000000001";
const cloudFrameworkId = "ffffffff-ffff-4fff-8fff-000000000002";
const govRequirementId = "12121212-1212-4121-8121-000000000001";
const iamRequirementId = "12121212-1212-4121-8121-000000000002";
const cloudBaselineRequirementId = "12121212-1212-4121-8121-000000000003";
const cloudLoggingRequirementId = "12121212-1212-4121-8121-000000000004";
const seededControlId = "34343434-3434-4343-8343-000000000001";

const defaultFrameworks: Framework[] = [
  {
    id: frameworkId,
    code: "SYN-BASE",
    name: "Synthetic Baseline",
    publisher: "GRC Nexus Synthetic Catalog",
    version: "2026.1",
    jurisdiction: "Global",
    source_url: null,
    license_notes: "Synthetic requirements for local testing only.",
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
    requirement_count: 2,
  },
  {
    id: cloudFrameworkId,
    code: "SYN-CLOUD",
    name: "Synthetic Cloud Baseline",
    publisher: "GRC Nexus Synthetic Catalog",
    version: "2026.1",
    jurisdiction: "Global",
    source_url: null,
    license_notes: "Synthetic requirements for local testing only.",
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
    requirement_count: 2,
  },
];

const defaultRequirements: Requirement[] = [
  {
    id: govRequirementId,
    framework_id: frameworkId,
    framework_code: "SYN-BASE",
    framework_name: "Synthetic Baseline",
    framework_version: "2026.1",
    requirement_code: "GOV-01",
    title: "Governance accountability",
    description_or_summary: "Assign accountability for the ISMS.",
    source_reference: "Synthetic GOV-01",
    applicability_notes: "Applies to all synthetic organizations.",
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
  },
  {
    id: iamRequirementId,
    framework_id: frameworkId,
    framework_code: "SYN-BASE",
    framework_name: "Synthetic Baseline",
    framework_version: "2026.1",
    requirement_code: "IAM-01",
    title: "Identity access review",
    description_or_summary: "Review privileged access regularly.",
    source_reference: "Synthetic IAM-01",
    applicability_notes: "Applies to all synthetic organizations.",
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
  },
  {
    id: cloudBaselineRequirementId,
    framework_id: cloudFrameworkId,
    framework_code: "SYN-CLOUD",
    framework_name: "Synthetic Cloud Baseline",
    framework_version: "2026.1",
    requirement_code: "CLD-01",
    title: "Cloud configuration baselines",
    description_or_summary: "Maintain approved synthetic cloud configuration baselines.",
    source_reference: "Synthetic SYN-CLOUD 2026.1, requirement CLD-01",
    applicability_notes: "Applies to synthetic cloud scope.",
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
  },
  {
    id: cloudLoggingRequirementId,
    framework_id: cloudFrameworkId,
    framework_code: "SYN-CLOUD",
    framework_name: "Synthetic Cloud Baseline",
    framework_version: "2026.1",
    requirement_code: "CLD-02",
    title: "Cloud access logging",
    description_or_summary: "Collect and review synthetic cloud access logs.",
    source_reference: "Synthetic SYN-CLOUD 2026.1, requirement CLD-02",
    applicability_notes: "Applies to synthetic cloud scope.",
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
  },
];

const seededMapping: Mapping = {
  id: "56565656-5656-4565-8565-000000000001",
  control_id: seededControlId,
  requirement: {
    id: govRequirementId,
    framework_id: frameworkId,
    framework_code: "SYN-BASE",
    framework_name: "Synthetic Baseline",
    framework_version: "2026.1",
    requirement_code: "GOV-01",
    title: "Governance accountability",
    status: "active",
  },
  mapping_type: "direct",
  rationale: "Defines accountability for quarterly access reviews.",
  confidence: "high",
  review_status: "reviewed",
  source_reference: "Synthetic mapping note",
  reviewed_by: adminRef,
  reviewed_at: "2026-01-08T10:00:00Z",
  created_at: "2026-01-07T09:00:00Z",
  updated_at: "2026-01-08T10:00:00Z",
};

const seededAssessment: Assessment = {
  id: "67676767-6767-4676-8676-000000000001",
  control_id: seededControlId,
  assessment_date: "2026-01-10",
  assessor: adminRef,
  result: "implemented",
  scope: "Synthetic headquarters",
  notes: "Sampled synthetic accounts.",
  next_review_date: "2027-03-31",
  created_at: "2026-01-10T09:00:00Z",
  updated_at: "2026-01-10T09:00:00Z",
};

const defaultControl: Control = {
  id: seededControlId,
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
};

const fillerControls: Control[] = [
  {
    id: "34343434-3434-4343-8343-000000000101",
    control_code: "ACME-CTL-101",
    title: "Synthetic network filtering",
    description: "Filter synthetic network traffic at the demo boundary.",
    control_domain: "Network",
    control_type: "Preventive",
    owner: memberRef,
    implementation_status: "planned",
    review_date: null,
    mapping_count: 0,
    created_at: "2026-01-05T09:00:00Z",
    updated_at: "2026-01-05T09:00:00Z",
  },
  {
    id: "34343434-3434-4343-8343-000000000102",
    control_code: "ACME-CTL-102",
    title: "100% synthetic coverage review",
    description: "Review synthetic coverage samples.",
    control_domain: "Assurance",
    control_type: "Detective",
    owner: adminRef,
    implementation_status: "implemented",
    review_date: null,
    mapping_count: 0,
    created_at: "2026-01-05T09:00:00Z",
    updated_at: "2026-01-05T09:00:00Z",
  },
  ...Array.from({ length: 9 }, (_, index): Control => {
    const suffix = 103 + index;
    return {
      id: `34343434-3434-4343-8343-${String(suffix).padStart(12, "0")}`,
      control_code: `ACME-CTL-${suffix}`,
      title: `Synthetic filler control ${suffix}`,
      description: `Synthetic filler description for control ${suffix}.`,
      control_domain: "Operations",
      control_type: "Preventive",
      owner: adminRef,
      implementation_status: "not_assessed",
      review_date: null,
      mapping_count: 0,
      created_at: "2026-01-05T09:00:00Z",
      updated_at: "2026-01-05T09:00:00Z",
    };
  }),
];

const defaultControls: Control[] = [defaultControl, ...fillerControls];

const defaultDetails: ControlDetail[] = [
  {
    ...defaultControl,
    mappings: [seededMapping],
    assessments: [seededAssessment],
    status_history: [
      {
        id: "78787878-7878-4787-8787-000000000001",
        control_id: seededControlId,
        from_status: "in_progress",
        to_status: "implemented",
        changed_by: adminRef,
        changed_at: "2026-01-10T09:00:00Z",
        source: "assessment",
        note: "Initial successful assessment.",
      },
      {
        id: "78787878-7878-4787-8787-000000000002",
        control_id: seededControlId,
        from_status: null,
        to_status: "not_assessed",
        changed_by: adminRef,
        changed_at: "2026-01-05T09:00:00Z",
        source: "create",
        note: null,
      },
    ],
  },
];

const defaultSoa: SoAItem[] = [
  {
    requirement: defaultRequirements[0] as Requirement,
    applicability: "applicable",
    rationale: "Synthetic rationale: governance accountability applies.",
    approval_status: "approved",
    approved_by: adminRef,
    approved_at: "2026-01-09T09:00:00Z",
    mapped_controls: [
      {
        id: seededControlId,
        control_code: "ACME-CTL-001",
        title: "Quarterly access review",
        implementation_status: "implemented",
        mapping_type: "direct",
        review_status: "reviewed",
      },
    ],
  },
  {
    requirement: defaultRequirements[1] as Requirement,
    applicability: "not_assessed",
    rationale: null,
    approval_status: "draft",
    approved_by: null,
    approved_at: null,
    mapped_controls: [],
  },
];

export interface IsmsApiFailure {
  status: number;
  code: string;
  message: string;
  requestId?: string;
}

export interface IsmsApiOptions {
  session?: boolean;
  workspaceError?: IsmsApiFailure;
  membershipsError?: IsmsApiFailure;
  controlCreateError?: IsmsApiFailure;
  controlUpdateError?: IsmsApiFailure;
  mappingError?: IsmsApiFailure;
  assessmentError?: IsmsApiFailure;
  soaError?: IsmsApiFailure;
  exportError?: IsmsApiFailure;
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

export function stubIsmsApi(options: IsmsApiOptions = {}) {
  const organizations = clone([defaultOrganization]);
  const memberships = clone(defaultMemberships);
  const frameworks = clone(defaultFrameworks);
  const requirements = clone(defaultRequirements);
  const controls = clone(defaultControls);
  const details = clone(defaultDetails);
  const soa = clone(defaultSoa);

  const fail = (failure: IsmsApiFailure) => {
    const requestId = failure.requestId ?? "req-isms-test";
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
    const searchParams = url.searchParams;
    const searchQuery = (searchParams.get("q") ?? "").trim().toLowerCase();
    const page = Math.max(1, Number(searchParams.get("page") ?? "1") || 1);
    const pageSize = Math.min(
      100,
      Math.max(1, Number(searchParams.get("page_size") ?? "25") || 25),
    );
    const paginate = <T>(items: T[]) => ({
      items: items.slice((page - 1) * pageSize, page * pageSize),
      total: items.length,
      page,
      page_size: pageSize,
    });
    const matches = (values: Array<string | null>, query: string) =>
      !query || values.some((value) => value?.toLowerCase().includes(query));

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
      if (options.membershipsError) {
        return Promise.resolve(fail(options.membershipsError));
      }
      return Promise.resolve(jsonResponse({ items: memberships }));
    }

    if (path === `${base}/frameworks` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: frameworks }));
    }

    if (path === `${base}/requirements` && method === "GET") {
      const frameworkId = searchParams.get("framework_id") ?? "";
      const filtered = requirements.filter(
        (requirement) =>
          (!frameworkId || requirement.framework_id === frameworkId) &&
          matches(
            [
              requirement.requirement_code,
              requirement.title,
              requirement.description_or_summary,
              requirement.source_reference,
            ],
            searchQuery,
          ),
      );
      return Promise.resolve(jsonResponse(paginate(filtered)));
    }

    if (path === `${base}/controls` && method === "GET") {
      const status = searchParams.get("implementation_status") ?? "";
      const ownerId = searchParams.get("owner_membership_id") ?? "";
      const filtered = controls.filter(
        (control) =>
          matches(
            [
              control.control_code,
              control.title,
              control.description,
              control.control_domain,
              control.control_type,
            ],
            searchQuery,
          ) &&
          (!status || control.implementation_status === status) &&
          (!ownerId || control.owner?.id === ownerId),
      );
      return Promise.resolve(jsonResponse(paginate(filtered)));
    }

    if (path === `${base}/controls` && method === "POST") {
      if (options.controlCreateError) {
        return Promise.resolve(fail(options.controlCreateError));
      }
      const body = JSON.parse(bodyText) as {
        control_code: string;
        title: string;
        description: string | null;
        control_domain: string | null;
        control_type: string | null;
        owner_membership_id: string | null;
        implementation_status: ControlStatus;
        review_date: string | null;
      };
      const owner = memberships.find((item) => item.id === body.owner_membership_id) ?? null;
      const now = "2026-01-12T09:00:00Z";
      const id = "34343434-3434-4343-8343-000000000002";
      const detail: ControlDetail = {
        id,
        control_code: body.control_code.toUpperCase(),
        title: body.title,
        description: body.description,
        control_domain: body.control_domain,
        control_type: body.control_type,
        owner: owner
          ? { id: owner.id, display_name: owner.display_name, email: owner.email }
          : null,
        implementation_status: body.implementation_status,
        review_date: body.review_date,
        mapping_count: 0,
        created_at: now,
        updated_at: now,
        mappings: [],
        assessments: [],
        status_history: [
          {
            id: "78787878-7878-4787-8787-000000000003",
            control_id: id,
            from_status: null,
            to_status: body.implementation_status,
            changed_by: adminRef,
            changed_at: now,
            source: "create",
            note: null,
          },
        ],
      };
      const listItem: Control = {
        id: detail.id,
        control_code: detail.control_code,
        title: detail.title,
        description: detail.description,
        control_domain: detail.control_domain,
        control_type: detail.control_type,
        owner: detail.owner,
        implementation_status: detail.implementation_status,
        review_date: detail.review_date,
        mapping_count: detail.mapping_count,
        created_at: detail.created_at,
        updated_at: detail.updated_at,
      };
      details.push(detail);
      controls.push(listItem);
      return Promise.resolve(jsonResponse(detail, { status: 201 }));
    }

    const controlMatch = path.match(new RegExp(`^${base}/controls/([^/]+)$`));
    if (controlMatch && method === "GET") {
      const detail = details.find((item) => item.id === controlMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Control not found." }),
        );
      }
      return Promise.resolve(jsonResponse(detail));
    }

    if (controlMatch && method === "PATCH") {
      if (options.controlUpdateError) {
        return Promise.resolve(fail(options.controlUpdateError));
      }
      const detail = details.find((item) => item.id === controlMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Control not found." }),
        );
      }
      const body = JSON.parse(bodyText) as {
        title?: string;
        description?: string | null;
        control_domain?: string | null;
        control_type?: string | null;
        owner_membership_id?: string | null;
        implementation_status?: ControlStatus;
        review_date?: string | null;
        status_note?: string;
      };
      if (body.title !== undefined) {
        detail.title = body.title;
      }
      if (body.description !== undefined) {
        detail.description = body.description;
      }
      if (body.control_domain !== undefined) {
        detail.control_domain = body.control_domain;
      }
      if (body.control_type !== undefined) {
        detail.control_type = body.control_type;
      }
      if (body.owner_membership_id !== undefined) {
        const owner = memberships.find((item) => item.id === body.owner_membership_id) ?? null;
        detail.owner = owner
          ? { id: owner.id, display_name: owner.display_name, email: owner.email }
          : null;
      }
      if (body.review_date !== undefined) {
        detail.review_date = body.review_date;
      }
      if (body.implementation_status !== undefined) {
        if (body.implementation_status !== detail.implementation_status) {
          detail.status_history.unshift({
            id: "78787878-7878-4787-8787-000000000004",
            control_id: detail.id,
            from_status: detail.implementation_status,
            to_status: body.implementation_status,
            changed_by: adminRef,
            changed_at: "2026-01-12T10:00:00Z",
            source: "update",
            note: body.status_note ?? null,
          });
          detail.implementation_status = body.implementation_status;
        }
      }
      detail.updated_at = "2026-01-12T10:00:00Z";
      const listItem = controls.find((item) => item.id === detail.id);
      if (listItem) {
        Object.assign(listItem, {
          title: detail.title,
          description: detail.description,
          control_domain: detail.control_domain,
          control_type: detail.control_type,
          owner: detail.owner,
          implementation_status: detail.implementation_status,
          review_date: detail.review_date,
          updated_at: detail.updated_at,
        });
      }
      return Promise.resolve(jsonResponse(detail));
    }

    const mappingMatch = path.match(new RegExp(`^${base}/controls/([^/]+)/requirements/([^/]+)$`));
    if (mappingMatch && method === "PUT") {
      if (options.mappingError) {
        return Promise.resolve(fail(options.mappingError));
      }
      const detail = details.find((item) => item.id === mappingMatch[1]);
      const requirement = requirements.find((item) => item.id === mappingMatch[2]);
      if (!detail || !requirement) {
        return Promise.resolve(
          fail({ status: 422, code: "validation_error", message: "Requirement not found." }),
        );
      }
      const body = JSON.parse(bodyText) as {
        mapping_type: Mapping["mapping_type"];
        rationale: string;
        confidence: Mapping["confidence"];
        review_status: Mapping["review_status"];
        source_reference: string | null;
      };
      const mapping: Mapping = {
        id:
          detail.mappings.find((item) => item.requirement.id === requirement.id)?.id ??
          "56565656-5656-4565-8565-000000000002",
        control_id: detail.id,
        requirement: {
          id: requirement.id,
          framework_id: requirement.framework_id,
          framework_code: requirement.framework_code,
          framework_name: requirement.framework_name,
          framework_version: requirement.framework_version,
          requirement_code: requirement.requirement_code,
          title: requirement.title,
          status: requirement.status,
        },
        mapping_type: body.mapping_type,
        rationale: body.rationale,
        confidence: body.confidence,
        review_status: body.review_status,
        source_reference: body.source_reference,
        reviewed_by: body.review_status === "unreviewed" ? null : adminRef,
        reviewed_at: body.review_status === "unreviewed" ? null : "2026-01-12T11:00:00Z",
        created_at: "2026-01-12T11:00:00Z",
        updated_at: "2026-01-12T11:00:00Z",
      };
      const index = detail.mappings.findIndex((item) => item.requirement.id === requirement.id);
      if (index >= 0) {
        detail.mappings[index] = mapping;
      } else {
        detail.mappings.push(mapping);
      }
      detail.mapping_count = detail.mappings.length;
      const listItem = controls.find((item) => item.id === detail.id);
      if (listItem) {
        listItem.mapping_count = detail.mapping_count;
      }
      return Promise.resolve(jsonResponse(mapping));
    }

    const assessmentMatch = path.match(new RegExp(`^${base}/controls/([^/]+)/assessments$`));
    if (assessmentMatch && method === "POST") {
      if (options.assessmentError) {
        return Promise.resolve(fail(options.assessmentError));
      }
      const detail = details.find((item) => item.id === assessmentMatch[1]);
      if (!detail) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Control not found." }),
        );
      }
      const body = JSON.parse(bodyText) as {
        assessment_date: string;
        result: ControlStatus;
        scope: string;
        notes: string | null;
        next_review_date: string | null;
      };
      const assessment: Assessment = {
        id: "67676767-6767-4676-8676-000000000002",
        control_id: detail.id,
        assessment_date: body.assessment_date,
        assessor: adminRef,
        result: body.result,
        scope: body.scope,
        notes: body.notes,
        next_review_date: body.next_review_date,
        created_at: "2026-01-13T09:00:00Z",
        updated_at: "2026-01-13T09:00:00Z",
      };
      const previous = detail.implementation_status;
      detail.assessments.unshift(assessment);
      detail.implementation_status = body.result;
      if (body.next_review_date) {
        detail.review_date = body.next_review_date;
      }
      detail.status_history.unshift({
        id: "78787878-7878-4787-8787-000000000005",
        control_id: detail.id,
        from_status: previous,
        to_status: body.result,
        changed_by: adminRef,
        changed_at: "2026-01-13T09:00:00Z",
        source: "assessment",
        note: body.scope,
      });
      detail.updated_at = "2026-01-13T09:00:00Z";
      const listItem = controls.find((item) => item.id === detail.id);
      if (listItem) {
        listItem.implementation_status = detail.implementation_status;
        listItem.review_date = detail.review_date;
        listItem.updated_at = detail.updated_at;
      }
      return Promise.resolve(jsonResponse(assessment, { status: 201 }));
    }

    if (path === `${base}/soa` && method === "GET") {
      const applicability = searchParams.get("applicability") ?? "";
      const approvalStatus = searchParams.get("approval_status") ?? "";
      const frameworkId = searchParams.get("framework_id") ?? "";
      const filtered = soa.filter(
        (item) =>
          matches(
            [
              item.requirement.requirement_code,
              item.requirement.title,
              item.requirement.description_or_summary,
              item.requirement.source_reference,
              item.requirement.framework_code,
              item.requirement.framework_name,
            ],
            searchQuery,
          ) &&
          (!applicability || item.applicability === applicability) &&
          (!approvalStatus || item.approval_status === approvalStatus) &&
          (!frameworkId || item.requirement.framework_id === frameworkId),
      );
      return Promise.resolve(jsonResponse(paginate(filtered)));
    }

    if (path === `${base}/soa/export` && method === "GET") {
      if (options.exportError) {
        return Promise.resolve(fail(options.exportError));
      }
      return Promise.resolve(
        new Response(
          "requirement_code,applicability,approval_status\nGOV-01,applicable,approved\n",
          {
            status: 200,
            headers: {
              "content-type": "text/csv; charset=utf-8",
              "content-disposition": 'attachment; filename="statement-of-applicability.csv"',
            },
          },
        ),
      );
    }

    const soaMatch = path.match(new RegExp(`^${base}/soa/([^/]+)$`));
    if (soaMatch && method === "PUT") {
      if (options.soaError) {
        return Promise.resolve(fail(options.soaError));
      }
      const item = soa.find((entry) => entry.requirement.id === soaMatch[1]);
      if (!item) {
        return Promise.resolve(
          fail({ status: 404, code: "not_found", message: "Requirement not found." }),
        );
      }
      const body = JSON.parse(bodyText) as {
        applicability: SoAItem["applicability"];
        rationale: string | null;
        approval_status: SoAItem["approval_status"];
      };
      item.applicability = body.applicability;
      item.rationale = body.rationale;
      item.approval_status = body.approval_status;
      if (body.approval_status === "approved") {
        item.approved_by = adminRef;
        item.approved_at = "2026-01-14T09:00:00Z";
      }
      return Promise.resolve(jsonResponse(item));
    }

    if (path === "/api/v1/imports/controls" && method === "POST") {
      const body = JSON.parse(bodyText) as { csv_text: string; dry_run?: boolean };
      const lines = body.csv_text.trim().split(/\r?\n/).filter(Boolean);
      const header = (lines[0] ?? "").toLowerCase();
      if (!header.includes("control_code") || !header.includes("title")) {
        return Promise.resolve(
          fail({
            status: 422,
            code: "validation_error",
            message: "CSV header is missing required columns: control_code, title.",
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
    if (path === "/api/v1/imports/controls/template.xlsx" && method === "GET") {
      return Promise.resolve(
        new Response(new Uint8Array([80, 75, 3, 4]), {
          status: 200,
          headers: {
            "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          },
        }),
      );
    }
    if (path === "/api/v1/imports/controls/export.xlsx" && method === "GET") {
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
