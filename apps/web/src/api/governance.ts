import { ApiError, apiRequest } from "./client";
import type { MembershipRef, RequirementSummary } from "./isms";

export const aiLifecycleStatuses = ["proposed", "development", "production", "retired"] as const;
export type AiLifecycleStatus = (typeof aiLifecycleStatuses)[number];

export const aiRiskClassifications = ["minimal", "limited", "high", "unacceptable"] as const;
export type AiRiskClassification = (typeof aiRiskClassifications)[number];

export const aiScreeningOutcomes = ["not_required", "required", "prohibited"] as const;
export type AiScreeningOutcome = (typeof aiScreeningOutcomes)[number];

export const regulatoryImpactLevels = ["low", "medium", "high"] as const;
export type RegulatoryImpactLevel = (typeof regulatoryImpactLevels)[number];

export const regulatoryUpdateStatuses = ["new", "assessing", "implemented", "dismissed"] as const;
export type RegulatoryUpdateStatus = (typeof regulatoryUpdateStatuses)[number];

export const frameworkVersionStatuses = ["draft", "active", "retired"] as const;
export type FrameworkVersionStatus = (typeof frameworkVersionStatuses)[number];

export const crossFrameworkRelationships = ["equivalent", "partial", "related"] as const;
export type CrossFrameworkRelationship = (typeof crossFrameworkRelationships)[number];

export const mappingApprovalStatuses = ["pending", "approved", "rejected"] as const;
export type MappingApprovalStatus = (typeof mappingApprovalStatuses)[number];

export interface AiSystem {
  id: string;
  system_code: string;
  name: string;
  description: string | null;
  purpose: string;
  provider: string;
  lifecycle_status: AiLifecycleStatus;
  risk_classification: AiRiskClassification;
  screening_outcome: AiScreeningOutcome;
  human_oversight: string;
  data_categories: string;
  model_reference: string | null;
  owner: MembershipRef | null;
  next_review_at: string | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface AiSystemList {
  items: AiSystem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AiSystemInput {
  system_code?: string;
  name: string;
  description: string | null;
  purpose: string;
  provider: string;
  lifecycle_status: AiLifecycleStatus;
  risk_classification: AiRiskClassification;
  screening_outcome: AiScreeningOutcome;
  human_oversight: string;
  data_categories: string;
  model_reference: string | null;
  next_review_at: string | null;
}

export interface RegulatoryUpdate {
  id: string;
  reference_code: string;
  title: string;
  regulator: string;
  jurisdiction: string;
  summary: string;
  source_url: string | null;
  published_at: string | null;
  effective_at: string | null;
  impact_level: RegulatoryImpactLevel;
  status: RegulatoryUpdateStatus;
  impact_assessment: string | null;
  affected_framework_id: string | null;
  affected_framework_code: string | null;
  affected_framework_name: string | null;
  owner: MembershipRef | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface RegulatoryUpdateList {
  items: RegulatoryUpdate[];
  total: number;
  limit: number;
  offset: number;
}

export interface RegulatoryUpdateInput {
  reference_code?: string;
  title: string;
  regulator: string;
  jurisdiction: string;
  summary: string;
  source_url: string | null;
  published_at: string | null;
  effective_at: string | null;
  impact_level: RegulatoryImpactLevel;
  status: RegulatoryUpdateStatus;
  impact_assessment: string | null;
  affected_framework_id: string | null;
}

export interface FrameworkVersion {
  id: string;
  framework_id: string;
  framework_code: string;
  framework_name: string;
  version_label: string;
  status: FrameworkVersionStatus;
  published_at: string | null;
  effective_from: string | null;
  effective_to: string | null;
  source_reference: string | null;
  change_summary: string | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface FrameworkVersionList {
  items: FrameworkVersion[];
  total: number;
  page: number;
  page_size: number;
}

export interface FrameworkVersionInput {
  framework_id?: string;
  version_label: string;
  status: FrameworkVersionStatus;
  published_at: string | null;
  effective_from: string | null;
  effective_to: string | null;
  source_reference: string | null;
  change_summary: string | null;
}

export interface CrossFrameworkMapping {
  id: string;
  source_requirement: RequirementSummary;
  target_requirement: RequirementSummary;
  relationship: CrossFrameworkRelationship;
  rationale: string;
  status: MappingApprovalStatus;
  created_by: MembershipRef;
  reviewed_by: MembershipRef | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface CrossFrameworkMappingList {
  items: CrossFrameworkMapping[];
  total: number;
  page: number;
  page_size: number;
}

export interface CrossFrameworkMappingInput {
  source_requirement_id: string;
  target_requirement_id: string;
  relationship: CrossFrameworkRelationship;
  rationale: string;
}

interface PaginationQuery {
  page?: number;
  page_size?: number;
}

function invalid(): ApiError {
  return new ApiError("The API returned an unexpected governance response.", {
    status: null,
    code: "invalid_response",
    requestId: null,
  });
}

function object(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null) {
    throw invalid();
  }
  return value as Record<string, unknown>;
}

function items(raw: unknown): Record<string, unknown>[] {
  const target = object(raw);
  if (!Array.isArray(target.items)) {
    throw invalid();
  }
  return target.items.map(object);
}

function text(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  if (typeof value !== "string") {
    throw invalid();
  }
  return value;
}

function nullableText(record: Record<string, unknown>, key: string): string | null {
  const value = record[key];
  if (value === null) {
    return null;
  }
  if (typeof value !== "string") {
    throw invalid();
  }
  return value;
}

function membership(value: unknown): MembershipRef | null {
  if (value === null) {
    return null;
  }
  const record = object(value);
  return {
    id: text(record, "id"),
    display_name: text(record, "display_name"),
    email: text(record, "email"),
  };
}

function requirementSummary(value: unknown): RequirementSummary {
  const record = object(value);
  return {
    id: text(record, "id"),
    framework_id: text(record, "framework_id"),
    framework_code: text(record, "framework_code"),
    framework_name: text(record, "framework_name"),
    framework_version: text(record, "framework_version"),
    requirement_code: text(record, "requirement_code"),
    title: text(record, "title"),
    status: text(record, "status"),
  };
}

function orgQuery(organizationId: string, params: URLSearchParams = new URLSearchParams()) {
  params.set("organization_id", organizationId);
  return params.toString();
}

function orgPath(organizationId: string) {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function queryString(entries: ReadonlyArray<[string, string | number | undefined]>): string {
  const params = new URLSearchParams();
  for (const [key, value] of entries) {
    if (value !== undefined && value !== "") {
      params.set(key, String(value));
    }
  }
  const textValue = params.toString();
  return textValue ? `?${textValue}` : "";
}

function parseAiSystem(raw: unknown): AiSystem {
  const r = object(raw);
  return {
    id: text(r, "id"),
    system_code: text(r, "system_code"),
    name: text(r, "name"),
    description: nullableText(r, "description"),
    purpose: text(r, "purpose"),
    provider: text(r, "provider"),
    lifecycle_status: text(r, "lifecycle_status") as AiLifecycleStatus,
    risk_classification: text(r, "risk_classification") as AiRiskClassification,
    screening_outcome: text(r, "screening_outcome") as AiScreeningOutcome,
    human_oversight: text(r, "human_oversight"),
    data_categories: text(r, "data_categories"),
    model_reference: nullableText(r, "model_reference"),
    owner: membership(r.owner),
    next_review_at: nullableText(r, "next_review_at"),
    created_by: membership(r.created_by) ?? { id: "", display_name: "", email: "" },
    created_at: text(r, "created_at"),
    updated_at: text(r, "updated_at"),
  };
}

function parseRegulatoryUpdate(raw: unknown): RegulatoryUpdate {
  const r = object(raw);
  return {
    id: text(r, "id"),
    reference_code: text(r, "reference_code"),
    title: text(r, "title"),
    regulator: text(r, "regulator"),
    jurisdiction: text(r, "jurisdiction"),
    summary: text(r, "summary"),
    source_url: nullableText(r, "source_url"),
    published_at: nullableText(r, "published_at"),
    effective_at: nullableText(r, "effective_at"),
    impact_level: text(r, "impact_level") as RegulatoryImpactLevel,
    status: text(r, "status") as RegulatoryUpdateStatus,
    impact_assessment: nullableText(r, "impact_assessment"),
    affected_framework_id: nullableText(r, "affected_framework_id"),
    affected_framework_code: nullableText(r, "affected_framework_code"),
    affected_framework_name: nullableText(r, "affected_framework_name"),
    owner: membership(r.owner),
    created_by: membership(r.created_by) ?? { id: "", display_name: "", email: "" },
    created_at: text(r, "created_at"),
    updated_at: text(r, "updated_at"),
  };
}

function parseFrameworkVersion(raw: unknown): FrameworkVersion {
  const r = object(raw);
  return {
    id: text(r, "id"),
    framework_id: text(r, "framework_id"),
    framework_code: text(r, "framework_code"),
    framework_name: text(r, "framework_name"),
    version_label: text(r, "version_label"),
    status: text(r, "status") as FrameworkVersionStatus,
    published_at: nullableText(r, "published_at"),
    effective_from: nullableText(r, "effective_from"),
    effective_to: nullableText(r, "effective_to"),
    source_reference: nullableText(r, "source_reference"),
    change_summary: nullableText(r, "change_summary"),
    created_by: membership(r.created_by) ?? { id: "", display_name: "", email: "" },
    created_at: text(r, "created_at"),
    updated_at: text(r, "updated_at"),
  };
}

function parseMapping(raw: unknown): CrossFrameworkMapping {
  const r = object(raw);
  return {
    id: text(r, "id"),
    source_requirement: requirementSummary(r.source_requirement),
    target_requirement: requirementSummary(r.target_requirement),
    relationship: text(r, "relationship") as CrossFrameworkRelationship,
    rationale: text(r, "rationale"),
    status: text(r, "status") as MappingApprovalStatus,
    created_by: membership(r.created_by) ?? { id: "", display_name: "", email: "" },
    reviewed_by: membership(r.reviewed_by),
    reviewed_at: nullableText(r, "reviewed_at"),
    review_note: nullableText(r, "review_note"),
    created_at: text(r, "created_at"),
    updated_at: text(r, "updated_at"),
  };
}

export async function fetchAiSystems(
  organizationId: string,
  filters: { lifecycle_status?: AiLifecycleStatus | ""; limit?: number; offset?: number } = {},
): Promise<AiSystemList> {
  const params = new URLSearchParams();
  if (filters.lifecycle_status) params.set("lifecycle_status", filters.lifecycle_status);
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));
  if (filters.offset !== undefined) params.set("offset", String(filters.offset));
  const raw = await apiRequest<unknown>(
    `/governance/ai-systems?${orgQuery(organizationId, params)}`,
  );
  const target = object(raw);
  return {
    items: items(raw).map(parseAiSystem),
    total: typeof target.total === "number" ? target.total : items(raw).length,
    limit: typeof target.limit === "number" ? target.limit : 50,
    offset: typeof target.offset === "number" ? target.offset : 0,
  };
}

export async function createAiSystem(
  organizationId: string,
  input: AiSystemInput & { system_code: string },
  csrfToken: string | null,
): Promise<AiSystem> {
  const raw = await apiRequest<unknown>(`/governance/ai-systems?${orgQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseAiSystem(raw);
}

export async function updateAiSystem(
  organizationId: string,
  systemId: string,
  input: Partial<AiSystemInput>,
  csrfToken: string | null,
): Promise<AiSystem> {
  const raw = await apiRequest<unknown>(
    `/governance/ai-systems/${encodeURIComponent(systemId)}?${orgQuery(organizationId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseAiSystem(raw);
}

export async function fetchRegulatoryUpdates(
  organizationId: string,
  filters: { status?: RegulatoryUpdateStatus | ""; impact_level?: RegulatoryImpactLevel | "" } = {},
): Promise<RegulatoryUpdateList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.impact_level) params.set("impact_level", filters.impact_level);
  const raw = await apiRequest<unknown>(
    `/governance/regulatory-updates?${orgQuery(organizationId, params)}`,
  );
  const target = object(raw);
  return {
    items: items(raw).map(parseRegulatoryUpdate),
    total: typeof target.total === "number" ? target.total : items(raw).length,
    limit: typeof target.limit === "number" ? target.limit : 50,
    offset: typeof target.offset === "number" ? target.offset : 0,
  };
}

export async function createRegulatoryUpdate(
  organizationId: string,
  input: RegulatoryUpdateInput & { reference_code: string },
  csrfToken: string | null,
): Promise<RegulatoryUpdate> {
  const raw = await apiRequest<unknown>(
    `/governance/regulatory-updates?${orgQuery(organizationId)}`,
    {
      method: "POST",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseRegulatoryUpdate(raw);
}

export async function updateRegulatoryUpdate(
  organizationId: string,
  updateId: string,
  input: Partial<RegulatoryUpdateInput>,
  csrfToken: string | null,
): Promise<RegulatoryUpdate> {
  const raw = await apiRequest<unknown>(
    `/governance/regulatory-updates/${encodeURIComponent(updateId)}?${orgQuery(organizationId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseRegulatoryUpdate(raw);
}

export async function fetchFrameworkVersions(
  organizationId: string,
  query: PaginationQuery & { framework_id?: string; status?: FrameworkVersionStatus | "" } = {},
): Promise<FrameworkVersionList> {
  const raw = await apiRequest<unknown>(
    `${orgPath(organizationId)}/framework-versions${queryString([
      ["framework_id", query.framework_id],
      ["status", query.status],
      ["page", query.page ?? 1],
      ["page_size", query.page_size ?? 100],
    ])}`,
  );
  const target = object(raw);
  return {
    items: items(raw).map(parseFrameworkVersion),
    total: typeof target.total === "number" ? target.total : items(raw).length,
    page: typeof target.page === "number" ? target.page : 1,
    page_size: typeof target.page_size === "number" ? target.page_size : 100,
  };
}

export async function createFrameworkVersion(
  organizationId: string,
  input: FrameworkVersionInput & { framework_id: string },
  csrfToken: string | null,
): Promise<FrameworkVersion> {
  const raw = await apiRequest<unknown>(`${orgPath(organizationId)}/framework-versions`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseFrameworkVersion(raw);
}

export async function updateFrameworkVersion(
  organizationId: string,
  versionId: string,
  input: Partial<FrameworkVersionInput>,
  csrfToken: string | null,
): Promise<FrameworkVersion> {
  const raw = await apiRequest<unknown>(
    `${orgPath(organizationId)}/framework-versions/${encodeURIComponent(versionId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseFrameworkVersion(raw);
}

export async function fetchCrossFrameworkMappings(
  organizationId: string,
  query: PaginationQuery & { status?: MappingApprovalStatus | "" } = {},
): Promise<CrossFrameworkMappingList> {
  const raw = await apiRequest<unknown>(
    `${orgPath(organizationId)}/cross-framework-mappings${queryString([
      ["status", query.status],
      ["page", query.page ?? 1],
      ["page_size", query.page_size ?? 100],
    ])}`,
  );
  const target = object(raw);
  return {
    items: items(raw).map(parseMapping),
    total: typeof target.total === "number" ? target.total : items(raw).length,
    page: typeof target.page === "number" ? target.page : 1,
    page_size: typeof target.page_size === "number" ? target.page_size : 100,
  };
}

export async function createCrossFrameworkMapping(
  organizationId: string,
  input: CrossFrameworkMappingInput,
  csrfToken: string | null,
): Promise<CrossFrameworkMapping> {
  const raw = await apiRequest<unknown>(`${orgPath(organizationId)}/cross-framework-mappings`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseMapping(raw);
}

export async function reviewCrossFrameworkMapping(
  organizationId: string,
  mappingId: string,
  input: { status: "approved" | "rejected"; review_note: string | null },
  csrfToken: string | null,
): Promise<CrossFrameworkMapping> {
  const raw = await apiRequest<unknown>(
    `${orgPath(organizationId)}/cross-framework-mappings/${encodeURIComponent(mappingId)}/review`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseMapping(raw);
}
