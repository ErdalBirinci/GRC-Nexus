import { vi } from "vitest";

import type {
  AiSystem,
  CrossFrameworkMapping,
  FrameworkVersion,
  RegulatoryUpdate,
} from "../api/governance";
import type { Framework, Requirement } from "../api/isms";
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

const adminRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};

const frameworkId = "11111111-1111-4111-8111-000000000001";
const govRequirementId = "12121212-1212-4121-8121-000000000001";
const iamRequirementId = "12121212-1212-4121-8121-000000000002";

const frameworks: Framework[] = [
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
];

const requirements: Requirement[] = [
  {
    id: govRequirementId,
    framework_id: frameworkId,
    framework_code: "SYN-BASE",
    framework_name: "Synthetic Baseline",
    framework_version: "2026.1",
    requirement_code: "GOV-01",
    title: "Governance accountability",
    description_or_summary: "Synthetic governance requirement.",
    source_reference: "Synthetic baseline 2026.1, GOV-01",
    applicability_notes: null,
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
    title: "Identity access management",
    description_or_summary: "Synthetic access requirement.",
    source_reference: "Synthetic baseline 2026.1, IAM-01",
    applicability_notes: null,
    effective_from: "2026-01-01",
    effective_to: null,
    status: "active",
  },
];

const aiSystems: AiSystem[] = [
  {
    id: "51515151-5151-4151-8151-000000000001",
    system_code: "AI-CV-001",
    name: "Resume screening assistant",
    description: "Synthetic candidate ranking assistant for demo only.",
    purpose: "Rank synthetic candidate profiles for human review.",
    provider: "Synthetic AI Labs",
    lifecycle_status: "production",
    risk_classification: "high",
    screening_outcome: "required",
    human_oversight: "A human recruiter reviews every recommendation before action.",
    data_categories: "Synthetic candidate CV and application data",
    model_reference: "synthetic-model-v1",
    owner: adminRef,
    next_review_at: "2027-03-31",
    created_by: adminRef,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
  },
];

const regulatoryUpdates: RegulatoryUpdate[] = [
  {
    id: "52525252-5252-4252-8252-000000000001",
    reference_code: "REG-EU-001",
    title: "AI transparency guidance",
    regulator: "Synthetic EU Regulator",
    jurisdiction: "EU",
    summary: "Synthetic guidance for AI transparency disclosures.",
    source_url: "https://example.test/ai-guidance",
    published_at: "2026-11-01",
    effective_at: "2027-01-01",
    impact_level: "high",
    status: "assessing",
    impact_assessment: "Review AI system disclosures and human oversight notes.",
    affected_framework_id: frameworkId,
    affected_framework_code: "SYN-BASE",
    affected_framework_name: "Synthetic Baseline",
    owner: adminRef,
    created_by: adminRef,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
  },
];

const versions: FrameworkVersion[] = [
  {
    id: "53535353-5353-4353-8353-000000000001",
    framework_id: frameworkId,
    framework_code: "SYN-BASE",
    framework_name: "Synthetic Baseline",
    version_label: "2026.1",
    status: "active",
    published_at: "2026-01-01",
    effective_from: "2026-01-01",
    effective_to: null,
    source_reference: "Synthetic baseline",
    change_summary: "Initial synthetic baseline.",
    created_by: adminRef,
    created_at: "2026-01-01T09:00:00Z",
    updated_at: "2026-01-01T09:00:00Z",
  },
];

const mappings: CrossFrameworkMapping[] = [
  {
    id: "54545454-5454-4454-8454-000000000001",
    source_requirement: {
      id: govRequirementId,
      framework_id: frameworkId,
      framework_code: "SYN-BASE",
      framework_name: "Synthetic Baseline",
      framework_version: "2026.1",
      requirement_code: "GOV-01",
      title: "Governance accountability",
      status: "active",
    },
    target_requirement: {
      id: iamRequirementId,
      framework_id: frameworkId,
      framework_code: "SYN-BASE",
      framework_name: "Synthetic Baseline",
      framework_version: "2026.1",
      requirement_code: "IAM-01",
      title: "Identity access management",
      status: "active",
    },
    relationship: "partial",
    rationale: "Governance accountability overlaps with access ownership.",
    status: "pending",
    created_by: adminRef,
    reviewed_by: null,
    reviewed_at: null,
    review_note: null,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
  },
];

export interface GovernanceApiOptions {
  permissions?: string[];
}

export function stubGovernanceApi(options: GovernanceApiOptions = {}) {
  const permissions = options.permissions ?? [
    "governance.read",
    "governance.manage",
    "framework.read",
    "framework.manage",
    "control.read",
  ];
  const ai = structuredClone(aiSystems);
  const updates = structuredClone(regulatoryUpdates);
  const frameworkVersions = structuredClone(versions);
  const crossMappings = structuredClone(mappings);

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
    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }
    if (path === `${base}/frameworks` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: frameworks }));
    }
    if (path === `${base}/requirements` && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: requirements, total: requirements.length, page: 1, page_size: 100 }),
      );
    }
    if (path === "/api/v1/governance/ai-systems" && method === "GET") {
      return Promise.resolve(jsonResponse({ items: ai, total: ai.length, limit: 50, offset: 0 }));
    }
    if (path === "/api/v1/governance/ai-systems" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const created: AiSystem = {
        ...ai[0]!,
        id: "51515151-5151-4151-8151-000000000002",
        system_code: String(body.system_code),
        name: String(body.name),
        description: (body.description as string | null) ?? null,
        purpose: String(body.purpose),
        provider: String(body.provider),
        lifecycle_status: body.lifecycle_status as AiSystem["lifecycle_status"],
        risk_classification: body.risk_classification as AiSystem["risk_classification"],
        screening_outcome: body.screening_outcome as AiSystem["screening_outcome"],
        human_oversight: String(body.human_oversight),
        data_categories: String(body.data_categories),
        model_reference: (body.model_reference as string | null) ?? null,
        next_review_at: (body.next_review_at as string | null) ?? null,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      ai.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const aiMatch = path.match(/^\/api\/v1\/governance\/ai-systems\/([^/]+)$/);
    if (aiMatch && method === "PATCH") {
      const target = ai.find((item) => item.id === aiMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse({ error: { code: "not_found", message: "Not found." } }, { status: 404 }),
        );
      }
      const body = JSON.parse(bodyText) as Partial<AiSystem>;
      Object.assign(target, body, { updated_at: "2026-12-26T10:05:00Z" });
      return Promise.resolve(jsonResponse(target));
    }
    if (path === "/api/v1/governance/regulatory-updates" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: updates, total: updates.length, limit: 50, offset: 0 }),
      );
    }
    if (path === "/api/v1/governance/regulatory-updates" && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const created: RegulatoryUpdate = {
        ...updates[0]!,
        id: "52525252-5252-4252-8252-000000000002",
        reference_code: String(body.reference_code),
        title: String(body.title),
        regulator: String(body.regulator),
        jurisdiction: String(body.jurisdiction),
        summary: String(body.summary),
        source_url: (body.source_url as string | null) ?? null,
        published_at: (body.published_at as string | null) ?? null,
        effective_at: (body.effective_at as string | null) ?? null,
        impact_level: body.impact_level as RegulatoryUpdate["impact_level"],
        status: body.status as RegulatoryUpdate["status"],
        impact_assessment: (body.impact_assessment as string | null) ?? null,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      updates.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const updateMatch = path.match(/^\/api\/v1\/governance\/regulatory-updates\/([^/]+)$/);
    if (updateMatch && method === "PATCH") {
      const target = updates.find((item) => item.id === updateMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse({ error: { code: "not_found", message: "Not found." } }, { status: 404 }),
        );
      }
      const body = JSON.parse(bodyText) as Partial<RegulatoryUpdate>;
      Object.assign(target, body, { updated_at: "2026-12-26T10:05:00Z" });
      return Promise.resolve(jsonResponse(target));
    }
    if (path === `${base}/framework-versions` && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: frameworkVersions,
          total: frameworkVersions.length,
          page: 1,
          page_size: 100,
        }),
      );
    }
    if (path === `${base}/framework-versions` && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const created: FrameworkVersion = {
        ...frameworkVersions[0]!,
        id: "53535353-5353-4353-8353-000000000002",
        framework_id: String(body.framework_id),
        version_label: String(body.version_label),
        status: body.status as FrameworkVersion["status"],
        published_at: (body.published_at as string | null) ?? null,
        effective_from: (body.effective_from as string | null) ?? null,
        effective_to: (body.effective_to as string | null) ?? null,
        source_reference: (body.source_reference as string | null) ?? null,
        change_summary: (body.change_summary as string | null) ?? null,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      frameworkVersions.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const versionMatch = path.match(new RegExp(`^${base}/framework-versions/([^/]+)$`));
    if (versionMatch && method === "PATCH") {
      const target = frameworkVersions.find((item) => item.id === versionMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse({ error: { code: "not_found", message: "Not found." } }, { status: 404 }),
        );
      }
      Object.assign(target, JSON.parse(bodyText), { updated_at: "2026-12-26T10:05:00Z" });
      return Promise.resolve(jsonResponse(target));
    }
    if (path === `${base}/cross-framework-mappings` && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: crossMappings,
          total: crossMappings.length,
          page: 1,
          page_size: 100,
        }),
      );
    }
    if (path === `${base}/cross-framework-mappings` && method === "POST") {
      const body = JSON.parse(bodyText) as Record<string, unknown>;
      const source = requirements.find((item) => item.id === body.source_requirement_id);
      const target = requirements.find((item) => item.id === body.target_requirement_id);
      if (!source || !target) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Requirement not found." } },
            { status: 404 },
          ),
        );
      }
      const created: CrossFrameworkMapping = {
        ...crossMappings[0]!,
        id: "54545454-5454-4454-8454-000000000002",
        source_requirement: {
          id: source.id,
          framework_id: source.framework_id,
          framework_code: source.framework_code,
          framework_name: source.framework_name,
          framework_version: source.framework_version,
          requirement_code: source.requirement_code,
          title: source.title,
          status: source.status,
        },
        target_requirement: {
          id: target.id,
          framework_id: target.framework_id,
          framework_code: target.framework_code,
          framework_name: target.framework_name,
          framework_version: target.framework_version,
          requirement_code: target.requirement_code,
          title: target.title,
          status: target.status,
        },
        relationship: body.relationship as CrossFrameworkMapping["relationship"],
        rationale: String(body.rationale),
        status: "pending",
        reviewed_by: null,
        reviewed_at: null,
        review_note: null,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      crossMappings.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const reviewMatch = path.match(new RegExp(`^${base}/cross-framework-mappings/([^/]+)/review$`));
    if (reviewMatch && method === "PATCH") {
      const target = crossMappings.find((item) => item.id === reviewMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse({ error: { code: "not_found", message: "Not found." } }, { status: 404 }),
        );
      }
      const body = JSON.parse(bodyText) as {
        status: "approved" | "rejected";
        review_note: string | null;
      };
      if (body.status === "rejected" && !(body.review_note ?? "").trim()) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "validation_error",
                message: "A rejected mapping requires a review note.",
              },
            },
            { status: 422 },
          ),
        );
      }
      target.status = body.status;
      target.review_note = body.review_note;
      target.reviewed_by = adminRef;
      target.reviewed_at = "2026-12-26T10:05:00Z";
      target.updated_at = "2026-12-26T10:05:00Z";
      return Promise.resolve(jsonResponse(target));
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
