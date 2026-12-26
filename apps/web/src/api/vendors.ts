import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const vendorCategories = [
  "software",
  "cloud",
  "services",
  "infrastructure",
  "other",
] as const;
export type VendorCategory = (typeof vendorCategories)[number];

export const vendorCriticalities = ["low", "medium", "high", "critical"] as const;
export type VendorCriticality = (typeof vendorCriticalities)[number];

export const vendorStatuses = ["active", "inactive", "under_review", "terminated"] as const;
export type VendorStatus = (typeof vendorStatuses)[number];

export const assessmentRiskRatings = ["low", "medium", "high", "critical"] as const;
export type AssessmentRiskRating = (typeof assessmentRiskRatings)[number];

export const assessmentStatuses = ["planned", "in_progress", "completed"] as const;
export type AssessmentStatus = (typeof assessmentStatuses)[number];

export interface VendorMembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface VendorAssessment {
  id: string;
  vendor_id: string;
  assessment_date: string;
  risk_rating: AssessmentRiskRating;
  status: AssessmentStatus;
  summary: string;
  assessed_by: VendorMembershipRef;
  next_review_at: string | null;
  created_at: string;
}

export interface Vendor {
  id: string;
  vendor_code: string;
  name: string;
  category: VendorCategory;
  description: string | null;
  criticality: VendorCriticality;
  status: VendorStatus;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  owner: VendorMembershipRef | null;
  next_review_at: string | null;
  assessment_count: number;
  created_at: string;
  updated_at: string;
}

export interface VendorDetail extends Vendor {
  assessments: VendorAssessment[];
}

export interface VendorList {
  items: Vendor[];
  total: number;
  limit: number;
  offset: number;
}

export interface VendorFilters {
  search?: string;
  status?: VendorStatus | "";
  criticality?: VendorCriticality | "";
  limit?: number;
  offset?: number;
}

export interface VendorInput {
  vendor_code: string;
  name: string;
  category: VendorCategory;
  description: string | null;
  criticality: VendorCriticality;
  status: VendorStatus;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  next_review_at: string | null;
}

export type VendorUpdateInput = Partial<VendorInput>;

export interface VendorAssessmentInput {
  assessment_date: string;
  risk_rating: AssessmentRiskRating;
  status: AssessmentStatus;
  summary: string;
  next_review_at: string | null;
}

const parser = createResponseParser("The API returned an unexpected vendor response.");

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseMembershipRef(value: unknown): VendorMembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseNullableMembershipRef(value: unknown): VendorMembershipRef | null {
  return value === null ? null : parseMembershipRef(value);
}

function parseAssessment(value: unknown): VendorAssessment {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    vendor_id: parser.string(record, "vendor_id"),
    assessment_date: parser.string(record, "assessment_date"),
    risk_rating: oneOf(record.risk_rating, assessmentRiskRatings),
    status: oneOf(record.status, assessmentStatuses),
    summary: parser.string(record, "summary"),
    assessed_by: parseMembershipRef(record.assessed_by),
    next_review_at: parser.nullableString(record, "next_review_at"),
    created_at: parser.string(record, "created_at"),
  };
}

function parseVendor(value: unknown): Vendor {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    vendor_code: parser.string(record, "vendor_code"),
    name: parser.string(record, "name"),
    category: oneOf(record.category, vendorCategories),
    description: parser.nullableString(record, "description"),
    criticality: oneOf(record.criticality, vendorCriticalities),
    status: oneOf(record.status, vendorStatuses),
    contact_name: parser.nullableString(record, "contact_name"),
    contact_email: parser.nullableString(record, "contact_email"),
    contact_phone: parser.nullableString(record, "contact_phone"),
    owner: parseNullableMembershipRef(record.owner),
    next_review_at: parser.nullableString(record, "next_review_at"),
    assessment_count: parser.number(record, "assessment_count"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseVendorDetail(value: unknown): VendorDetail {
  const record = parser.record(value);
  const assessments = record.assessments;
  if (!Array.isArray(assessments)) {
    throw parser.fail();
  }
  return {
    ...parseVendor(record),
    assessments: assessments.map(parseAssessment),
  };
}

function vendorQuery(organizationId: string, params: URLSearchParams = new URLSearchParams()) {
  params.set("organization_id", organizationId);
  return params.toString();
}

export async function fetchVendors(
  organizationId: string,
  filters: VendorFilters = {},
): Promise<VendorList> {
  const params = new URLSearchParams();
  if (filters.search?.trim()) {
    params.set("search", filters.search.trim());
  }
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.criticality) {
    params.set("criticality", filters.criticality);
  }
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(`/vendors?${vendorQuery(organizationId, params)}`);
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseVendor),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function fetchVendor(organizationId: string, vendorId: string): Promise<VendorDetail> {
  const raw = await apiRequest<unknown>(
    `/vendors/${encodeURIComponent(vendorId)}?${vendorQuery(organizationId)}`,
  );
  return parseVendorDetail(raw);
}

export async function createVendor(
  organizationId: string,
  input: VendorInput,
  csrfToken: string | null,
): Promise<VendorDetail> {
  const raw = await apiRequest<unknown>(`/vendors?${vendorQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseVendorDetail(raw);
}

export async function updateVendor(
  organizationId: string,
  vendorId: string,
  input: VendorUpdateInput,
  csrfToken: string | null,
): Promise<VendorDetail> {
  const raw = await apiRequest<unknown>(
    `/vendors/${encodeURIComponent(vendorId)}?${vendorQuery(organizationId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseVendorDetail(raw);
}

export async function fetchVendorAssessments(
  organizationId: string,
  vendorId: string,
): Promise<VendorAssessment[]> {
  const raw = await apiRequest<unknown>(
    `/vendors/${encodeURIComponent(vendorId)}/assessments?${vendorQuery(organizationId)}`,
  );
  return parser.items(raw).map(parseAssessment);
}

export async function createVendorAssessment(
  organizationId: string,
  vendorId: string,
  input: VendorAssessmentInput,
  csrfToken: string | null,
): Promise<VendorAssessment> {
  const raw = await apiRequest<unknown>(
    `/vendors/${encodeURIComponent(vendorId)}/assessments?${vendorQuery(organizationId)}`,
    {
      method: "POST",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseAssessment(raw);
}
