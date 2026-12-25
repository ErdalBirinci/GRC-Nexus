import { API_BASE_URL, ApiError, apiErrorFromEnvelope, apiRequest } from "./client";
import { getDevIdentity } from "./devIdentity";
import { createResponseParser } from "./parse";

export const controlStatuses = [
  "not_assessed",
  "planned",
  "in_progress",
  "implemented",
  "not_applicable",
  "needs_improvement",
] as const;
export type ControlStatus = (typeof controlStatuses)[number];

export const mappingTypes = ["direct", "partial", "supporting"] as const;
export type MappingType = (typeof mappingTypes)[number];

export const mappingConfidences = ["high", "medium", "low"] as const;
export type MappingConfidence = (typeof mappingConfidences)[number];

export const mappingReviewStatuses = ["unreviewed", "reviewed", "rejected"] as const;
export type MappingReviewStatus = (typeof mappingReviewStatuses)[number];

export const soaApplicabilities = ["not_assessed", "applicable", "not_applicable"] as const;
export type SoAApplicability = (typeof soaApplicabilities)[number];

export const soaApprovalStatuses = ["draft", "approved", "rejected"] as const;
export type SoAApprovalStatus = (typeof soaApprovalStatuses)[number];

export interface MembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface Framework {
  id: string;
  code: string;
  name: string;
  publisher: string;
  version: string;
  jurisdiction: string | null;
  source_url: string | null;
  license_notes: string | null;
  effective_from: string | null;
  effective_to: string | null;
  status: string;
  requirement_count: number;
}

export interface Requirement {
  id: string;
  framework_id: string;
  framework_code: string;
  framework_name: string;
  framework_version: string;
  requirement_code: string;
  title: string;
  description_or_summary: string;
  source_reference: string;
  applicability_notes: string | null;
  effective_from: string | null;
  effective_to: string | null;
  status: string;
}

export interface RequirementSummary {
  id: string;
  framework_id: string;
  framework_code: string;
  framework_name: string;
  framework_version: string;
  requirement_code: string;
  title: string;
  status: string;
}

export interface Control {
  id: string;
  control_code: string;
  title: string;
  description: string | null;
  control_domain: string | null;
  control_type: string | null;
  owner: MembershipRef | null;
  implementation_status: ControlStatus;
  review_date: string | null;
  mapping_count: number;
  created_at: string;
  updated_at: string;
}

export interface Mapping {
  id: string;
  control_id: string;
  requirement: RequirementSummary;
  mapping_type: MappingType;
  rationale: string;
  confidence: MappingConfidence;
  review_status: MappingReviewStatus;
  source_reference: string | null;
  reviewed_by: MembershipRef | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Assessment {
  id: string;
  control_id: string;
  assessment_date: string;
  assessor: MembershipRef;
  result: ControlStatus;
  scope: string;
  notes: string | null;
  next_review_date: string | null;
  created_at: string;
  updated_at: string;
}

export interface StatusHistory {
  id: string;
  control_id: string;
  from_status: ControlStatus | null;
  to_status: ControlStatus;
  changed_by: MembershipRef;
  changed_at: string;
  source: string;
  note: string | null;
}

export interface ControlDetail extends Control {
  mappings: Mapping[];
  assessments: Assessment[];
  status_history: StatusHistory[];
}

export interface SoAControlRef {
  id: string;
  control_code: string;
  title: string;
  implementation_status: ControlStatus;
  mapping_type: MappingType;
  review_status: MappingReviewStatus;
}

export interface SoAItem {
  requirement: Requirement;
  applicability: SoAApplicability;
  rationale: string | null;
  approval_status: SoAApprovalStatus;
  approved_by: MembershipRef | null;
  approved_at: string | null;
  mapped_controls: SoAControlRef[];
}

export interface ControlInput {
  control_code: string;
  title: string;
  description: string | null;
  control_domain: string | null;
  control_type: string | null;
  owner_membership_id: string | null;
  implementation_status: ControlStatus;
  review_date: string | null;
}

export interface ControlUpdateInput {
  title: string;
  description: string | null;
  control_domain: string | null;
  control_type: string | null;
  owner_membership_id: string | null;
  implementation_status: ControlStatus;
  review_date: string | null;
  status_note?: string;
}

export interface MappingInput {
  mapping_type: MappingType;
  rationale: string;
  confidence: MappingConfidence;
  review_status: MappingReviewStatus;
  source_reference: string | null;
}

export interface AssessmentInput {
  assessment_date: string;
  result: ControlStatus;
  scope: string;
  notes: string | null;
  next_review_date: string | null;
}

export interface SoAUpdateInput {
  applicability: SoAApplicability;
  rationale: string | null;
  approval_status: SoAApprovalStatus;
}

export interface PageInfo {
  total: number;
  page: number;
  page_size: number;
}

export interface ControlPage extends PageInfo {
  items: Control[];
}

export interface RequirementPage extends PageInfo {
  items: Requirement[];
}

export interface SoAPage extends PageInfo {
  items: SoAItem[];
}

export interface ControlListQuery {
  q?: string;
  implementation_status?: ControlStatus | "";
  owner_membership_id?: string;
  page?: number;
  page_size?: number;
}

export interface RequirementListQuery {
  q?: string;
  framework_id?: string;
  page?: number;
  page_size?: number;
}

export interface SoAListQuery {
  q?: string;
  framework_id?: string;
  applicability?: SoAApplicability | "";
  approval_status?: SoAApprovalStatus | "";
  page?: number;
  page_size?: number;
}

const parser = createResponseParser("The API returned an unexpected ISMS response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function numberValue(target: Record<string, unknown>, key: string): number {
  const value = target[key];
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw parser.fail();
  }
  return value;
}

function parseMembershipRef(value: unknown): MembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseNullableMembershipRef(value: unknown): MembershipRef | null {
  return value === null ? null : parseMembershipRef(value);
}

function parseFramework(value: unknown): Framework {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    code: parser.string(record, "code"),
    name: parser.string(record, "name"),
    publisher: parser.string(record, "publisher"),
    version: parser.string(record, "version"),
    jurisdiction: parser.nullableString(record, "jurisdiction"),
    source_url: parser.nullableString(record, "source_url"),
    license_notes: parser.nullableString(record, "license_notes"),
    effective_from: parser.nullableString(record, "effective_from"),
    effective_to: parser.nullableString(record, "effective_to"),
    status: parser.string(record, "status"),
    requirement_count: numberValue(record, "requirement_count"),
  };
}

function parseRequirement(value: unknown): Requirement {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    framework_id: parser.string(record, "framework_id"),
    framework_code: parser.string(record, "framework_code"),
    framework_name: parser.string(record, "framework_name"),
    framework_version: parser.string(record, "framework_version"),
    requirement_code: parser.string(record, "requirement_code"),
    title: parser.string(record, "title"),
    description_or_summary: parser.string(record, "description_or_summary"),
    source_reference: parser.string(record, "source_reference"),
    applicability_notes: parser.nullableString(record, "applicability_notes"),
    effective_from: parser.nullableString(record, "effective_from"),
    effective_to: parser.nullableString(record, "effective_to"),
    status: parser.string(record, "status"),
  };
}

function parseRequirementSummary(value: unknown): RequirementSummary {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    framework_id: parser.string(record, "framework_id"),
    framework_code: parser.string(record, "framework_code"),
    framework_name: parser.string(record, "framework_name"),
    framework_version: parser.string(record, "framework_version"),
    requirement_code: parser.string(record, "requirement_code"),
    title: parser.string(record, "title"),
    status: parser.string(record, "status"),
  };
}

function parseControl(value: unknown): Control {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_code: parser.string(record, "control_code"),
    title: parser.string(record, "title"),
    description: parser.nullableString(record, "description"),
    control_domain: parser.nullableString(record, "control_domain"),
    control_type: parser.nullableString(record, "control_type"),
    owner: parseNullableMembershipRef(record.owner),
    implementation_status: oneOf(record.implementation_status, controlStatuses),
    review_date: parser.nullableString(record, "review_date"),
    mapping_count: numberValue(record, "mapping_count"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseMapping(value: unknown): Mapping {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_id: parser.string(record, "control_id"),
    requirement: parseRequirementSummary(record.requirement),
    mapping_type: oneOf(record.mapping_type, mappingTypes),
    rationale: parser.string(record, "rationale"),
    confidence: oneOf(record.confidence, mappingConfidences),
    review_status: oneOf(record.review_status, mappingReviewStatuses),
    source_reference: parser.nullableString(record, "source_reference"),
    reviewed_by: parseNullableMembershipRef(record.reviewed_by),
    reviewed_at: parser.nullableString(record, "reviewed_at"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseAssessment(value: unknown): Assessment {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_id: parser.string(record, "control_id"),
    assessment_date: parser.string(record, "assessment_date"),
    assessor: parseMembershipRef(record.assessor),
    result: oneOf(record.result, controlStatuses),
    scope: parser.string(record, "scope"),
    notes: parser.nullableString(record, "notes"),
    next_review_date: parser.nullableString(record, "next_review_date"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseStatusHistory(value: unknown): StatusHistory {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_id: parser.string(record, "control_id"),
    from_status: record.from_status === null ? null : oneOf(record.from_status, controlStatuses),
    to_status: oneOf(record.to_status, controlStatuses),
    changed_by: parseMembershipRef(record.changed_by),
    changed_at: parser.string(record, "changed_at"),
    source: parser.string(record, "source"),
    note: parser.nullableString(record, "note"),
  };
}

function parseControlDetail(value: unknown): ControlDetail {
  const record = parser.record(value);
  if (
    !Array.isArray(record.mappings) ||
    !Array.isArray(record.assessments) ||
    !Array.isArray(record.status_history)
  ) {
    throw parser.fail();
  }
  return {
    ...parseControl(record),
    mappings: record.mappings.map(parseMapping),
    assessments: record.assessments.map(parseAssessment),
    status_history: record.status_history.map(parseStatusHistory),
  };
}

function parseSoAControlRef(value: unknown): SoAControlRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_code: parser.string(record, "control_code"),
    title: parser.string(record, "title"),
    implementation_status: oneOf(record.implementation_status, controlStatuses),
    mapping_type: oneOf(record.mapping_type, mappingTypes),
    review_status: oneOf(record.review_status, mappingReviewStatuses),
  };
}

function parseSoAItem(value: unknown): SoAItem {
  const record = parser.record(value);
  if (!Array.isArray(record.mapped_controls)) {
    throw parser.fail();
  }
  return {
    requirement: parseRequirement(record.requirement),
    applicability: oneOf(record.applicability, soaApplicabilities),
    rationale: parser.nullableString(record, "rationale"),
    approval_status: oneOf(record.approval_status, soaApprovalStatuses),
    approved_by: parseNullableMembershipRef(record.approved_by),
    approved_at: parser.nullableString(record, "approved_at"),
    mapped_controls: record.mapped_controls.map(parseSoAControlRef),
  };
}

export async function fetchFrameworks(organizationId: string): Promise<Framework[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/frameworks`);
  return parser.items(raw).map(parseFramework);
}

export async function fetchRequirements(
  organizationId: string,
  frameworkId?: string,
): Promise<Requirement[]> {
  const params = buildQuery([
    ["framework_id", frameworkId],
    ["page", 1],
    ["page_size", 100],
  ]);
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/requirements${params}`,
  );
  return parser.items(raw).map(parseRequirement);
}

export async function fetchRequirementsPage(
  organizationId: string,
  query: RequirementListQuery = {},
): Promise<RequirementPage> {
  const params = buildQuery([
    ["q", query.q?.trim()],
    ["framework_id", query.framework_id],
    ["page", query.page ?? 1],
    ["page_size", query.page_size ?? 25],
  ]);
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/requirements${params}`,
  );
  return parsePage(raw, parseRequirement);
}

function buildQuery(entries: ReadonlyArray<[string, string | number | undefined | null]>): string {
  const params = new URLSearchParams();
  for (const [key, value] of entries) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const rendered = params.toString();
  return rendered ? `?${rendered}` : "";
}

function parsePage<T>(raw: unknown, parseItem: (value: unknown) => T): PageInfo & { items: T[] } {
  const record = parser.record(raw);
  if (!Array.isArray(record.items)) {
    throw parser.fail();
  }
  return {
    items: record.items.map(parseItem),
    total: numberValue(record, "total"),
    page: numberValue(record, "page"),
    page_size: numberValue(record, "page_size"),
  };
}

export async function fetchControls(organizationId: string): Promise<Control[]> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/controls${buildQuery([
      ["page", 1],
      ["page_size", 100],
    ])}`,
  );
  return parser.items(raw).map(parseControl);
}

export async function fetchControlsPage(
  organizationId: string,
  query: ControlListQuery = {},
): Promise<ControlPage> {
  const params = buildQuery([
    ["q", query.q?.trim()],
    ["implementation_status", query.implementation_status],
    ["owner_membership_id", query.owner_membership_id],
    ["page", query.page ?? 1],
    ["page_size", query.page_size ?? 25],
  ]);
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/controls${params}`);
  return parsePage(raw, parseControl);
}

export async function fetchControl(
  organizationId: string,
  controlId: string,
): Promise<ControlDetail> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/controls/${encodeURIComponent(controlId)}`,
  );
  return parseControlDetail(raw);
}

export async function createControl(
  organizationId: string,
  payload: ControlInput,
  csrfToken: string | null,
): Promise<ControlDetail> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/controls`, {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseControlDetail(raw);
}

export async function updateControl(
  organizationId: string,
  controlId: string,
  payload: ControlUpdateInput,
  csrfToken: string | null,
): Promise<ControlDetail> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/controls/${encodeURIComponent(controlId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseControlDetail(raw);
}

export async function upsertMapping(
  organizationId: string,
  controlId: string,
  requirementId: string,
  payload: MappingInput,
  csrfToken: string | null,
): Promise<Mapping> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/controls/${encodeURIComponent(controlId)}` +
      `/requirements/${encodeURIComponent(requirementId)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseMapping(raw);
}

export async function createAssessment(
  organizationId: string,
  controlId: string,
  payload: AssessmentInput,
  csrfToken: string | null,
): Promise<Assessment> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/controls/${encodeURIComponent(controlId)}/assessments`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseAssessment(raw);
}

export async function fetchSoa(organizationId: string): Promise<SoAItem[]> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/soa${buildQuery([
      ["page", 1],
      ["page_size", 100],
    ])}`,
  );
  return parser.items(raw).map(parseSoAItem);
}

export async function fetchSoaPage(
  organizationId: string,
  query: SoAListQuery = {},
): Promise<SoAPage> {
  const params = buildQuery([
    ["q", query.q?.trim()],
    ["framework_id", query.framework_id],
    ["applicability", query.applicability],
    ["approval_status", query.approval_status],
    ["page", query.page ?? 1],
    ["page_size", query.page_size ?? 25],
  ]);
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/soa${params}`);
  return parsePage(raw, parseSoAItem);
}

export async function updateSoa(
  organizationId: string,
  requirementId: string,
  payload: SoAUpdateInput,
  csrfToken: string | null,
): Promise<SoAItem> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/soa/${encodeURIComponent(requirementId)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseSoAItem(raw);
}

export async function exportSoaCsv(organizationId: string): Promise<Blob> {
  const headers = new Headers({ Accept: "text/csv" });
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${organizationPath(organizationId)}/soa/export`, {
      headers,
      credentials: "same-origin",
    });
  } catch (error) {
    throw new ApiError("The API is not reachable. Check that the backend is running.", {
      status: null,
      code: "network_error",
      requestId: null,
      cause: error,
    });
  }

  const requestId = response.headers.get("X-Request-ID");
  let data: unknown = null;
  if (response.headers.get("content-type")?.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}
