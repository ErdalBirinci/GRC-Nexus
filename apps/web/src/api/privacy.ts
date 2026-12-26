import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const lawfulBases = [
  "consent",
  "contract",
  "legal_obligation",
  "vital_interests",
  "public_task",
  "legitimate_interests",
] as const;
export type LawfulBasis = (typeof lawfulBases)[number];

export const controllerRoles = ["controller", "joint_controller", "processor"] as const;
export type ControllerRole = (typeof controllerRoles)[number];

export const processingActivityStatuses = ["draft", "active", "under_review", "retired"] as const;
export type ProcessingActivityStatus = (typeof processingActivityStatuses)[number];

export const dpiaStatuses = [
  "screening",
  "in_progress",
  "pending_dpo",
  "approved",
  "rejected",
] as const;
export type DpiaStatus = (typeof dpiaStatuses)[number];

export const dpiaScreenings = ["not_required", "required", "prior_consultation"] as const;
export type DpiaScreening = (typeof dpiaScreenings)[number];

export const privacyRiskRatings = ["low", "medium", "high", "critical"] as const;
export type PrivacyRiskRating = (typeof privacyRiskRatings)[number];

export const dsrTypes = [
  "access",
  "rectification",
  "erasure",
  "restriction",
  "portability",
  "objection",
  "automated_decision",
] as const;
export type DsrType = (typeof dsrTypes)[number];

export const dsrStatuses = [
  "received",
  "identity_verification",
  "in_progress",
  "awaiting_processor",
  "completed",
  "rejected",
  "withdrawn",
] as const;
export type DsrStatus = (typeof dsrStatuses)[number];

export const breachStatuses = ["identified", "assessing", "notified", "closed"] as const;
export type BreachStatus = (typeof breachStatuses)[number];

export const transferMechanisms = ["adequacy", "scc", "bcr", "derogation", "other"] as const;
export type TransferMechanism = (typeof transferMechanisms)[number];

export const transferStatuses = ["draft", "active", "suspended", "retired"] as const;
export type TransferStatus = (typeof transferStatuses)[number];

export const consentLawfulBases = ["consent", "legitimate_interests"] as const;
export type ConsentLawfulBasis = (typeof consentLawfulBases)[number];

export const consentStatuses = ["active", "withdrawn", "expired"] as const;
export type ConsentStatus = (typeof consentStatuses)[number];

export interface MembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface ProcessingActivity {
  id: string;
  activity_code: string;
  name: string;
  purpose: string;
  lawful_basis: LawfulBasis;
  controller_role: ControllerRole;
  special_category_data: boolean;
  data_subject_categories: string;
  personal_data_categories: string;
  systems: string | null;
  retention_period: string;
  transfer_mechanism: string | null;
  vendor_id: string | null;
  owner: MembershipRef | null;
  status: ProcessingActivityStatus;
  last_reviewed_at: string | null;
  next_review_at: string | null;
  dpia_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProcessingActivityList {
  items: ProcessingActivity[];
  total: number;
  limit: number;
  offset: number;
}

export interface ProcessingActivityCreateInput {
  activity_code: string;
  name: string;
  purpose: string;
  lawful_basis: LawfulBasis;
  controller_role: ControllerRole;
  special_category_data: boolean;
  data_subject_categories: string;
  personal_data_categories: string;
  systems: string | null;
  retention_period: string;
  transfer_mechanism: string | null;
  vendor_id: string | null;
  owner_membership_id: string | null;
  status: ProcessingActivityStatus;
  last_reviewed_at: string | null;
  next_review_at: string | null;
}

export type ProcessingActivityUpdateInput = Partial<ProcessingActivityCreateInput>;

export interface Dpia {
  id: string;
  processing_activity_id: string;
  activity_code: string;
  activity_name: string;
  title: string;
  status: DpiaStatus;
  screening_outcome: DpiaScreening;
  risk_rating: PrivacyRiskRating;
  necessity_assessment: string;
  risk_description: string;
  mitigation_measures: string | null;
  residual_risk_rating: PrivacyRiskRating | null;
  dpo_opinion: string | null;
  next_review_at: string | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface DpiaList {
  items: Dpia[];
  total: number;
  limit: number;
  offset: number;
}

export interface DpiaCreateInput {
  processing_activity_id: string;
  title: string;
  status: DpiaStatus;
  screening_outcome: DpiaScreening;
  risk_rating: PrivacyRiskRating;
  necessity_assessment: string;
  risk_description: string;
  mitigation_measures: string | null;
  residual_risk_rating: PrivacyRiskRating | null;
  dpo_opinion: string | null;
  next_review_at: string | null;
}

export type DpiaUpdateInput = Partial<Omit<DpiaCreateInput, "processing_activity_id">>;

export interface DataSubjectRequest {
  id: string;
  request_code: string;
  request_type: DsrType;
  requester_name: string;
  identity_verified: boolean;
  received_at: string;
  due_at: string;
  overdue: boolean;
  status: DsrStatus;
  processing_activity_id: string | null;
  activity_code: string | null;
  activity_name: string | null;
  resolution_summary: string | null;
  completed_at: string | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface DataSubjectRequestList {
  items: DataSubjectRequest[];
  total: number;
  limit: number;
  offset: number;
}

export interface DsrCreateInput {
  request_code: string;
  request_type: DsrType;
  requester_name: string;
  identity_verified: boolean;
  received_at: string;
  due_days: number;
  processing_activity_id: string | null;
}

export interface PrivacyBreach {
  id: string;
  breach_code: string;
  title: string;
  description: string;
  discovered_at: string;
  occurred_at: string | null;
  risk_level: PrivacyRiskRating;
  status: BreachStatus;
  supervisory_notification_required: boolean;
  supervisory_notified_at: string | null;
  notification_due_at: string | null;
  individuals_notified_at: string | null;
  affected_data_categories: string;
  affected_individuals_estimate: number | null;
  root_cause: string | null;
  remediation_summary: string | null;
  owner: MembershipRef | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface PrivacyBreachList {
  items: PrivacyBreach[];
  total: number;
  limit: number;
  offset: number;
}

export interface PrivacyBreachCreateInput {
  breach_code: string;
  title: string;
  description: string;
  discovered_at: string;
  occurred_at: string | null;
  risk_level: PrivacyRiskRating;
  status: BreachStatus;
  supervisory_notification_required: boolean;
  supervisory_notified_at: string | null;
  notification_due_at: string | null;
  individuals_notified_at: string | null;
  affected_data_categories: string;
  affected_individuals_estimate: number | null;
  root_cause: string | null;
  remediation_summary: string | null;
  owner_membership_id: string | null;
}

export type PrivacyBreachUpdateInput = Partial<PrivacyBreachCreateInput>;

export interface PrivacyTransfer {
  id: string;
  transfer_code: string;
  recipient_name: string;
  recipient_country: string;
  mechanism: TransferMechanism;
  tia_summary: string | null;
  safeguard_reference: string | null;
  processing_activity_id: string | null;
  activity_code: string | null;
  activity_name: string | null;
  status: TransferStatus;
  review_at: string | null;
  owner: MembershipRef | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface PrivacyTransferList {
  items: PrivacyTransfer[];
  total: number;
  limit: number;
  offset: number;
}

export interface PrivacyTransferCreateInput {
  transfer_code: string;
  recipient_name: string;
  recipient_country: string;
  mechanism: TransferMechanism;
  tia_summary: string | null;
  safeguard_reference: string | null;
  processing_activity_id: string | null;
  status: TransferStatus;
  review_at: string | null;
  owner_membership_id: string | null;
}

export type PrivacyTransferUpdateInput = Partial<PrivacyTransferCreateInput>;

export interface PrivacyConsent {
  id: string;
  consent_code: string;
  subject_reference: string;
  purpose: string;
  lawful_basis: ConsentLawfulBasis;
  processing_activity_id: string | null;
  activity_code: string | null;
  activity_name: string | null;
  status: ConsentStatus;
  granted_at: string;
  withdrawn_at: string | null;
  expires_at: string | null;
  evidence_reference: string | null;
  notes: string | null;
  created_by: MembershipRef;
  created_at: string;
  updated_at: string;
}

export interface PrivacyConsentList {
  items: PrivacyConsent[];
  total: number;
  limit: number;
  offset: number;
}

export interface PrivacyConsentCreateInput {
  consent_code: string;
  subject_reference: string;
  purpose: string;
  lawful_basis: ConsentLawfulBasis;
  processing_activity_id: string | null;
  status: ConsentStatus;
  granted_at: string;
  withdrawn_at: string | null;
  expires_at: string | null;
  evidence_reference: string | null;
  notes: string | null;
}

export type PrivacyConsentUpdateInput = Partial<PrivacyConsentCreateInput>;

export interface DsrUpdateInput {
  status?: DsrStatus;
  identity_verified?: boolean;
  resolution_summary?: string | null;
}

const parser = createResponseParser("The API returned an unexpected privacy response.");

function organizationQuery(
  organizationId: string,
  params: URLSearchParams = new URLSearchParams(),
) {
  params.set("organization_id", organizationId);
  return params.toString();
}

function parseMembershipRef(value: unknown): MembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseProcessingActivity(value: unknown): ProcessingActivity {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    activity_code: parser.string(record, "activity_code"),
    name: parser.string(record, "name"),
    purpose: parser.string(record, "purpose"),
    lawful_basis: parser.string(record, "lawful_basis") as LawfulBasis,
    controller_role: parser.string(record, "controller_role") as ControllerRole,
    special_category_data: record.special_category_data === true,
    data_subject_categories: parser.string(record, "data_subject_categories"),
    personal_data_categories: parser.string(record, "personal_data_categories"),
    systems: parser.nullableString(record, "systems"),
    retention_period: parser.string(record, "retention_period"),
    transfer_mechanism: parser.nullableString(record, "transfer_mechanism"),
    vendor_id: parser.nullableString(record, "vendor_id"),
    owner: record.owner === null ? null : parseMembershipRef(record.owner),
    status: parser.string(record, "status") as ProcessingActivityStatus,
    last_reviewed_at: parser.nullableString(record, "last_reviewed_at"),
    next_review_at: parser.nullableString(record, "next_review_at"),
    dpia_count: parser.number(record, "dpia_count"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseDpia(value: unknown): Dpia {
  const record = parser.record(value);
  const residual = parser.nullableString(record, "residual_risk_rating");
  return {
    id: parser.string(record, "id"),
    processing_activity_id: parser.string(record, "processing_activity_id"),
    activity_code: parser.string(record, "activity_code"),
    activity_name: parser.string(record, "activity_name"),
    title: parser.string(record, "title"),
    status: parser.string(record, "status") as DpiaStatus,
    screening_outcome: parser.string(record, "screening_outcome") as DpiaScreening,
    risk_rating: parser.string(record, "risk_rating") as PrivacyRiskRating,
    necessity_assessment: parser.string(record, "necessity_assessment"),
    risk_description: parser.string(record, "risk_description"),
    mitigation_measures: parser.nullableString(record, "mitigation_measures"),
    residual_risk_rating: residual as PrivacyRiskRating | null,
    dpo_opinion: parser.nullableString(record, "dpo_opinion"),
    next_review_at: parser.nullableString(record, "next_review_at"),
    created_by: parseMembershipRef(record.created_by),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseDsr(value: unknown): DataSubjectRequest {
  return (() => {
    const record = parser.record(value);
    return {
      id: parser.string(record, "id"),
      request_code: parser.string(record, "request_code"),
      request_type: parser.string(record, "request_type") as DsrType,
      requester_name: parser.string(record, "requester_name"),
      identity_verified: record.identity_verified === true,
      received_at: parser.string(record, "received_at"),
      due_at: parser.string(record, "due_at"),
      overdue: record.overdue === true,
      status: parser.string(record, "status") as DsrStatus,
      processing_activity_id: parser.nullableString(record, "processing_activity_id"),
      activity_code: parser.nullableString(record, "activity_code"),
      activity_name: parser.nullableString(record, "activity_name"),
      resolution_summary: parser.nullableString(record, "resolution_summary"),
      completed_at: parser.nullableString(record, "completed_at"),
      created_by: parseMembershipRef(record.created_by),
      created_at: parser.string(record, "created_at"),
      updated_at: parser.string(record, "updated_at"),
    };
  })();
}

function parseOptionalNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key];
  return typeof value === "number" ? value : null;
}

function parseOptionalMembership(
  record: Record<string, unknown>,
  key: string,
): MembershipRef | null {
  const value = record[key];
  return value === null || value === undefined ? null : parseMembershipRef(value);
}

function parseBreach(value: unknown): PrivacyBreach {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    breach_code: parser.string(record, "breach_code"),
    title: parser.string(record, "title"),
    description: parser.string(record, "description"),
    discovered_at: parser.string(record, "discovered_at"),
    occurred_at: parser.nullableString(record, "occurred_at"),
    risk_level: parser.string(record, "risk_level") as PrivacyRiskRating,
    status: parser.string(record, "status") as BreachStatus,
    supervisory_notification_required: record.supervisory_notification_required === true,
    supervisory_notified_at: parser.nullableString(record, "supervisory_notified_at"),
    notification_due_at: parser.nullableString(record, "notification_due_at"),
    individuals_notified_at: parser.nullableString(record, "individuals_notified_at"),
    affected_data_categories: parser.string(record, "affected_data_categories"),
    affected_individuals_estimate: parseOptionalNumber(record, "affected_individuals_estimate"),
    root_cause: parser.nullableString(record, "root_cause"),
    remediation_summary: parser.nullableString(record, "remediation_summary"),
    owner: parseOptionalMembership(record, "owner"),
    created_by: parseMembershipRef(record.created_by),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseTransfer(value: unknown): PrivacyTransfer {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    transfer_code: parser.string(record, "transfer_code"),
    recipient_name: parser.string(record, "recipient_name"),
    recipient_country: parser.string(record, "recipient_country"),
    mechanism: parser.string(record, "mechanism") as TransferMechanism,
    tia_summary: parser.nullableString(record, "tia_summary"),
    safeguard_reference: parser.nullableString(record, "safeguard_reference"),
    processing_activity_id: parser.nullableString(record, "processing_activity_id"),
    activity_code: parser.nullableString(record, "activity_code"),
    activity_name: parser.nullableString(record, "activity_name"),
    status: parser.string(record, "status") as TransferStatus,
    review_at: parser.nullableString(record, "review_at"),
    owner: parseOptionalMembership(record, "owner"),
    created_by: parseMembershipRef(record.created_by),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseConsent(value: unknown): PrivacyConsent {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    consent_code: parser.string(record, "consent_code"),
    subject_reference: parser.string(record, "subject_reference"),
    purpose: parser.string(record, "purpose"),
    lawful_basis: parser.string(record, "lawful_basis") as ConsentLawfulBasis,
    processing_activity_id: parser.nullableString(record, "processing_activity_id"),
    activity_code: parser.nullableString(record, "activity_code"),
    activity_name: parser.nullableString(record, "activity_name"),
    status: parser.string(record, "status") as ConsentStatus,
    granted_at: parser.string(record, "granted_at"),
    withdrawn_at: parser.nullableString(record, "withdrawn_at"),
    expires_at: parser.nullableString(record, "expires_at"),
    evidence_reference: parser.nullableString(record, "evidence_reference"),
    notes: parser.nullableString(record, "notes"),
    created_by: parseMembershipRef(record.created_by),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

export async function fetchProcessingActivities(
  organizationId: string,
  filters: { search?: string; status?: string; limit?: number; offset?: number } = {},
): Promise<ProcessingActivityList> {
  const params = new URLSearchParams();
  if (filters.search?.trim()) params.set("search", filters.search.trim());
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/privacy/processing-activities?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseProcessingActivity),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createProcessingActivity(
  organizationId: string,
  input: ProcessingActivityCreateInput,
  csrfToken: string | null,
): Promise<ProcessingActivity> {
  const raw = await apiRequest<unknown>(
    `/privacy/processing-activities?${organizationQuery(organizationId)}`,
    { method: "POST", body: JSON.stringify(input), csrfToken },
  );
  return parseProcessingActivity(raw);
}

export async function updateProcessingActivity(
  organizationId: string,
  activityId: string,
  input: ProcessingActivityUpdateInput,
  csrfToken: string | null,
): Promise<ProcessingActivity> {
  const raw = await apiRequest<unknown>(
    `/privacy/processing-activities/${encodeURIComponent(activityId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseProcessingActivity(raw);
}

export async function fetchDpias(
  organizationId: string,
  filters: { status?: string; limit?: number; offset?: number } = {},
): Promise<DpiaList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/privacy/dpias?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseDpia),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createDpia(
  organizationId: string,
  input: DpiaCreateInput,
  csrfToken: string | null,
): Promise<Dpia> {
  const raw = await apiRequest<unknown>(`/privacy/dpias?${organizationQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseDpia(raw);
}

export async function updateDpia(
  organizationId: string,
  dpiaId: string,
  input: DpiaUpdateInput,
  csrfToken: string | null,
): Promise<Dpia> {
  const raw = await apiRequest<unknown>(
    `/privacy/dpias/${encodeURIComponent(dpiaId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseDpia(raw);
}

export async function fetchDataSubjectRequests(
  organizationId: string,
  filters: { status?: string; limit?: number; offset?: number } = {},
): Promise<DataSubjectRequestList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/privacy/data-subject-requests?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseDsr),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createDataSubjectRequest(
  organizationId: string,
  input: DsrCreateInput,
  csrfToken: string | null,
): Promise<DataSubjectRequest> {
  const raw = await apiRequest<unknown>(
    `/privacy/data-subject-requests?${organizationQuery(organizationId)}`,
    { method: "POST", body: JSON.stringify(input), csrfToken },
  );
  return parseDsr(raw);
}

export async function updateDataSubjectRequest(
  organizationId: string,
  dsrId: string,
  input: DsrUpdateInput,
  csrfToken: string | null,
): Promise<DataSubjectRequest> {
  const raw = await apiRequest<unknown>(
    `/privacy/data-subject-requests/${encodeURIComponent(dsrId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseDsr(raw);
}

export async function fetchPrivacyBreaches(
  organizationId: string,
  filters: { status?: string; limit?: number; offset?: number } = {},
): Promise<PrivacyBreachList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/privacy/breaches?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseBreach),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createPrivacyBreach(
  organizationId: string,
  input: PrivacyBreachCreateInput,
  csrfToken: string | null,
): Promise<PrivacyBreach> {
  const raw = await apiRequest<unknown>(`/privacy/breaches?${organizationQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseBreach(raw);
}

export async function updatePrivacyBreach(
  organizationId: string,
  breachId: string,
  input: PrivacyBreachUpdateInput,
  csrfToken: string | null,
): Promise<PrivacyBreach> {
  const raw = await apiRequest<unknown>(
    `/privacy/breaches/${encodeURIComponent(breachId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseBreach(raw);
}

export async function fetchPrivacyTransfers(
  organizationId: string,
  filters: { status?: string; limit?: number; offset?: number } = {},
): Promise<PrivacyTransferList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/privacy/transfers?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseTransfer),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createPrivacyTransfer(
  organizationId: string,
  input: PrivacyTransferCreateInput,
  csrfToken: string | null,
): Promise<PrivacyTransfer> {
  const raw = await apiRequest<unknown>(`/privacy/transfers?${organizationQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseTransfer(raw);
}

export async function updatePrivacyTransfer(
  organizationId: string,
  transferId: string,
  input: PrivacyTransferUpdateInput,
  csrfToken: string | null,
): Promise<PrivacyTransfer> {
  const raw = await apiRequest<unknown>(
    `/privacy/transfers/${encodeURIComponent(transferId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseTransfer(raw);
}

export async function fetchPrivacyConsents(
  organizationId: string,
  filters: { status?: string; limit?: number; offset?: number } = {},
): Promise<PrivacyConsentList> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/privacy/consents?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseConsent),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createPrivacyConsent(
  organizationId: string,
  input: PrivacyConsentCreateInput,
  csrfToken: string | null,
): Promise<PrivacyConsent> {
  const raw = await apiRequest<unknown>(`/privacy/consents?${organizationQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseConsent(raw);
}

export async function updatePrivacyConsent(
  organizationId: string,
  consentId: string,
  input: PrivacyConsentUpdateInput,
  csrfToken: string | null,
): Promise<PrivacyConsent> {
  const raw = await apiRequest<unknown>(
    `/privacy/consents/${encodeURIComponent(consentId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseConsent(raw);
}
