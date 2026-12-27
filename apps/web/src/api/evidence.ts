import { API_BASE_URL, ApiError, apiErrorFromEnvelope, apiRequest } from "./client";
import { getDevIdentity } from "./devIdentity";
import { createResponseParser } from "./parse";

export const evidenceStatuses = [
  "draft",
  "submitted",
  "reviewed",
  "rejected",
  "expired",
  "archived",
] as const;
export type EvidenceStatus = (typeof evidenceStatuses)[number];

export const scanStatuses = ["not_scanned", "clean", "infected", "scan_failed"] as const;
export type ScanStatus = (typeof scanStatuses)[number];

export const reviewStates = [
  "not_set",
  "scheduled",
  "due_soon",
  "overdue",
  "not_applicable",
] as const;
export type ReviewState = (typeof reviewStates)[number];

export const evidenceEntityTypes = [
  "risk",
  "vendor",
  "processing_activity",
  "audit",
  "control",
  "requirement",
] as const;
export type EvidenceEntityType = (typeof evidenceEntityTypes)[number];

export interface EvidenceLinkMembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface EvidenceLink {
  id: string;
  evidence_id: string;
  entity_type: EvidenceEntityType;
  entity_id: string;
  linked_by: EvidenceLinkMembershipRef;
  created_at: string;
}

export interface EvidenceLinkInput {
  entity_type: EvidenceEntityType;
  entity_id: string;
}

export interface EvidenceVersion {
  id: string;
  version_number: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  scan_status: ScanStatus;
  uploaded_by_membership_id: string;
  uploaded_at: string;
}

export interface EvidenceItem {
  id: string;
  title: string;
  description: string | null;
  source: string | null;
  collected_on: string | null;
  review_due_on: string | null;
  review_state: ReviewState;
  status: EvidenceStatus;
  owner_membership_id: string;
  owner_display_name: string;
  control_id: string | null;
  control_code: string | null;
  requirement_id: string | null;
  requirement_code: string | null;
  reviewed_by_membership_id: string | null;
  reviewer_display_name: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  versions: EvidenceVersion[];
  created_at: string;
  updated_at: string;
}

export interface EvidenceInput {
  title: string;
  description: string | null;
  source: string | null;
  collected_on: string | null;
  review_due_on: string | null;
}

export interface EvidenceVersionInput {
  filename: string;
  content_type: string;
  content_base64: string;
}

export interface EvidenceReviewInput {
  decision: "reviewed" | "rejected";
  note: string | null;
}

const parser = createResponseParser("The API returned an unexpected evidence response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function evidencePath(organizationId: string): string {
  return `${organizationPath(organizationId)}/evidence`;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseVersion(value: unknown): EvidenceVersion {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    version_number: parser.number(record, "version_number"),
    filename: parser.string(record, "filename"),
    content_type: parser.string(record, "content_type"),
    size_bytes: parser.number(record, "size_bytes"),
    sha256: parser.string(record, "sha256"),
    scan_status: oneOf(record.scan_status, scanStatuses),
    uploaded_by_membership_id: parser.string(record, "uploaded_by_membership_id"),
    uploaded_at: parser.string(record, "uploaded_at"),
  };
}

function parseLink(value: unknown): EvidenceLink {
  const record = parser.record(value);
  const linkedBy = parser.record(record.linked_by);
  return {
    id: parser.string(record, "id"),
    evidence_id: parser.string(record, "evidence_id"),
    entity_type: oneOf(record.entity_type, evidenceEntityTypes),
    entity_id: parser.string(record, "entity_id"),
    linked_by: {
      id: parser.string(linkedBy, "id"),
      display_name: parser.string(linkedBy, "display_name"),
      email: parser.string(linkedBy, "email"),
    },
    created_at: parser.string(record, "created_at"),
  };
}

function parseEvidence(value: unknown): EvidenceItem {
  const record = parser.record(value);
  if (!Array.isArray(record.versions)) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    title: parser.string(record, "title"),
    description: parser.nullableString(record, "description"),
    source: parser.nullableString(record, "source"),
    collected_on: parser.nullableString(record, "collected_on"),
    review_due_on: parser.nullableString(record, "review_due_on"),
    review_state: oneOf(record.review_state, reviewStates),
    status: oneOf(record.status, evidenceStatuses),
    owner_membership_id: parser.string(record, "owner_membership_id"),
    owner_display_name: parser.string(record, "owner_display_name"),
    control_id: parser.nullableString(record, "control_id"),
    control_code: parser.nullableString(record, "control_code"),
    requirement_id: parser.nullableString(record, "requirement_id"),
    requirement_code: parser.nullableString(record, "requirement_code"),
    reviewed_by_membership_id: parser.nullableString(record, "reviewed_by_membership_id"),
    reviewer_display_name: parser.nullableString(record, "reviewer_display_name"),
    reviewed_at: parser.nullableString(record, "reviewed_at"),
    review_note: parser.nullableString(record, "review_note"),
    versions: record.versions.map(parseVersion),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

export async function fetchEvidence(organizationId: string): Promise<EvidenceItem[]> {
  const raw = await apiRequest<unknown>(evidencePath(organizationId));
  return parser.items(raw).map(parseEvidence);
}

export async function fetchEvidenceLinks(
  organizationId: string,
  evidenceId: string,
): Promise<EvidenceLink[]> {
  const raw = await apiRequest<unknown>(
    `${evidencePath(organizationId)}/${encodeURIComponent(evidenceId)}/links`,
  );
  return parser.items(raw).map(parseLink);
}

export async function addEvidenceLink(
  organizationId: string,
  evidenceId: string,
  payload: EvidenceLinkInput,
  csrfToken: string | null,
): Promise<EvidenceLink> {
  const raw = await apiRequest<unknown>(
    `${evidencePath(organizationId)}/${encodeURIComponent(evidenceId)}/links`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseLink(raw);
}

export async function removeEvidenceLink(
  organizationId: string,
  evidenceId: string,
  linkId: string,
  csrfToken: string | null,
): Promise<void> {
  await apiRequest<void>(
    `${evidencePath(organizationId)}/${encodeURIComponent(evidenceId)}/links/${encodeURIComponent(linkId)}`,
    { method: "DELETE", csrfToken },
  );
}

export async function createEvidence(
  organizationId: string,
  payload: EvidenceInput,
  csrfToken: string | null,
): Promise<EvidenceItem> {
  const raw = await apiRequest<unknown>(evidencePath(organizationId), {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseEvidence(raw);
}

export async function uploadEvidenceVersion(
  organizationId: string,
  evidenceId: string,
  payload: EvidenceVersionInput,
  csrfToken: string | null,
): Promise<EvidenceItem> {
  const raw = await apiRequest<unknown>(
    `${evidencePath(organizationId)}/${encodeURIComponent(evidenceId)}/versions`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseEvidence(raw);
}

export async function reviewEvidence(
  organizationId: string,
  evidenceId: string,
  payload: EvidenceReviewInput,
  csrfToken: string | null,
): Promise<EvidenceItem> {
  const raw = await apiRequest<unknown>(
    `${evidencePath(organizationId)}/${encodeURIComponent(evidenceId)}/review`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseEvidence(raw);
}

export async function downloadEvidenceVersion(
  organizationId: string,
  evidenceId: string,
  versionId: string,
): Promise<Blob> {
  const headers = new Headers();
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }

  let response: Response;
  try {
    response = await fetch(
      `${API_BASE_URL}${evidencePath(organizationId)}/${encodeURIComponent(evidenceId)}` +
        `/versions/${encodeURIComponent(versionId)}/download`,
      { headers, credentials: "same-origin" },
    );
  } catch (error) {
    throw new ApiError("The API is not reachable. Check that the backend is running.", {
      status: null,
      code: "network_error",
      requestId: null,
      cause: error,
    });
  }

  const requestId = response.headers.get("X-Request-ID");
  if (!response.ok) {
    let data: unknown = null;
    if (response.headers.get("content-type")?.includes("application/json")) {
      try {
        data = await response.json();
      } catch {
        data = null;
      }
    }
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}
