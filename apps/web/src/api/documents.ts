import { API_BASE_URL, ApiError, apiErrorFromEnvelope, apiRequest } from "./client";
import { getDevIdentity } from "./devIdentity";
import { createResponseParser } from "./parse";

export const documentTypes = [
  "policy",
  "procedure",
  "standard",
  "guideline",
  "plan",
  "record",
  "other",
] as const;
export type DocumentType = (typeof documentTypes)[number];

export const documentStatuses = ["draft", "in_review", "approved", "rejected", "retired"] as const;
export type DocumentStatus = (typeof documentStatuses)[number];

export const approvalStatuses = ["pending", "approved", "rejected"] as const;
export type ApprovalStatus = (typeof approvalStatuses)[number];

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

export interface DocumentVersion {
  id: string;
  version_label: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  scan_status: ScanStatus;
  uploaded_by_membership_id: string;
  uploaded_by_display_name: string;
  uploaded_at: string;
  approval_status: ApprovalStatus;
  approved_by_membership_id: string | null;
  approver_display_name: string | null;
  approved_at: string | null;
  approval_note: string | null;
  change_summary: string | null;
}

export interface DocumentItem {
  id: string;
  document_code: string;
  title: string;
  description: string | null;
  document_type: DocumentType;
  owner_membership_id: string;
  owner_display_name: string;
  status: DocumentStatus;
  review_due_on: string | null;
  review_state: ReviewState;
  versions: DocumentVersion[];
  created_at: string;
  updated_at: string;
}

export interface DocumentInput {
  document_code: string;
  title: string;
  description: string | null;
  document_type: DocumentType;
  review_due_on: string | null;
}

export interface DocumentVersionInput {
  version_label: string;
  filename: string;
  content_type: string;
  content_base64: string;
  change_summary: string | null;
}

export interface DocumentDecisionInput {
  decision: "approved" | "rejected";
  note: string | null;
}

const parser = createResponseParser("The API returned an unexpected document response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function documentsPath(organizationId: string): string {
  return `${organizationPath(organizationId)}/documents`;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseVersion(value: unknown): DocumentVersion {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    version_label: parser.string(record, "version_label"),
    filename: parser.string(record, "filename"),
    content_type: parser.string(record, "content_type"),
    size_bytes: parser.number(record, "size_bytes"),
    sha256: parser.string(record, "sha256"),
    scan_status: oneOf(record.scan_status, scanStatuses),
    uploaded_by_membership_id: parser.string(record, "uploaded_by_membership_id"),
    uploaded_by_display_name: parser.string(record, "uploaded_by_display_name"),
    uploaded_at: parser.string(record, "uploaded_at"),
    approval_status: oneOf(record.approval_status, approvalStatuses),
    approved_by_membership_id: parser.nullableString(record, "approved_by_membership_id"),
    approver_display_name: parser.nullableString(record, "approver_display_name"),
    approved_at: parser.nullableString(record, "approved_at"),
    approval_note: parser.nullableString(record, "approval_note"),
    change_summary: parser.nullableString(record, "change_summary"),
  };
}

function parseDocument(value: unknown): DocumentItem {
  const record = parser.record(value);
  if (!Array.isArray(record.versions)) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    document_code: parser.string(record, "document_code"),
    title: parser.string(record, "title"),
    description: parser.nullableString(record, "description"),
    document_type: oneOf(record.document_type, documentTypes),
    owner_membership_id: parser.string(record, "owner_membership_id"),
    owner_display_name: parser.string(record, "owner_display_name"),
    status: oneOf(record.status, documentStatuses),
    review_due_on: parser.nullableString(record, "review_due_on"),
    review_state: oneOf(record.review_state, reviewStates),
    versions: record.versions.map(parseVersion),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

export async function fetchDocuments(organizationId: string): Promise<DocumentItem[]> {
  const raw = await apiRequest<unknown>(documentsPath(organizationId));
  return parser.items(raw).map(parseDocument);
}

export async function createDocument(
  organizationId: string,
  payload: DocumentInput,
  csrfToken: string | null,
): Promise<DocumentItem> {
  const raw = await apiRequest<unknown>(documentsPath(organizationId), {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseDocument(raw);
}

export async function uploadDocumentVersion(
  organizationId: string,
  documentId: string,
  payload: DocumentVersionInput,
  csrfToken: string | null,
): Promise<DocumentItem> {
  const raw = await apiRequest<unknown>(
    `${documentsPath(organizationId)}/${encodeURIComponent(documentId)}/versions`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseDocument(raw);
}

export async function decideDocumentVersion(
  organizationId: string,
  documentId: string,
  versionId: string,
  payload: DocumentDecisionInput,
  csrfToken: string | null,
): Promise<DocumentItem> {
  const raw = await apiRequest<unknown>(
    `${documentsPath(organizationId)}/${encodeURIComponent(documentId)}` +
      `/versions/${encodeURIComponent(versionId)}/decision`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseDocument(raw);
}

export async function downloadDocumentVersion(
  organizationId: string,
  documentId: string,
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
      `${API_BASE_URL}${documentsPath(organizationId)}/${encodeURIComponent(documentId)}` +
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
