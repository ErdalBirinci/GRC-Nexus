import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { fetchMyPermissions } from "../api/administration";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import {
  addEvidenceLink,
  createEvidence,
  downloadEvidenceVersion,
  evidenceEntityTypes,
  fetchEvidence,
  fetchEvidenceLinks,
  removeEvidenceLink,
  reviewEvidence,
  uploadEvidenceVersion,
  type EvidenceEntityType,
  type EvidenceInput,
  type EvidenceItem,
  type EvidenceReviewInput,
  type EvidenceStatus,
  type EvidenceVersion,
} from "../api/evidence";
import { fetchOrganizations } from "../api/organizations";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";

const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
const ALLOWED_TYPES = [
  "application/pdf",
  "image/png",
  "image/jpeg",
  "text/plain",
  "text/csv",
  "application/json",
] as const;

const statusLabels: Record<EvidenceStatus, string> = {
  draft: "Draft",
  submitted: "Submitted",
  reviewed: "Reviewed",
  rejected: "Rejected",
  expired: "Expired",
  archived: "Archived",
};

const entityTypeLabels: Record<EvidenceEntityType, string> = {
  control: "Control",
  requirement: "Requirement",
  risk: "Risk",
  vendor: "Vendor",
  processing_activity: "Processing activity",
  audit: "Audit",
};

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function statusTone(status: EvidenceStatus): BadgeTone {
  switch (status) {
    case "reviewed":
      return "success";
    case "submitted":
      return "info";
    case "rejected":
    case "expired":
      return "warning";
    default:
      return "neutral";
  }
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    date,
  );
}

function formatSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function bytesToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let index = 0; index < bytes.length; index += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunkSize));
  }
  return btoa(binary);
}

async function fileToBase64(file: File): Promise<string> {
  if (typeof file.arrayBuffer === "function") {
    return bytesToBase64(await file.arrayBuffer());
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("The selected file could not be read."));
    reader.onload = () => {
      const result = typeof reader.result === "string" ? reader.result : "";
      resolve(result.slice(result.indexOf(",") + 1));
    };
    reader.readAsDataURL(file);
  });
}

function contentFallback(file: File): string {
  const extension = file.name.toLowerCase().split(".").pop() ?? "";
  switch (extension) {
    case "pdf":
      return "application/pdf";
    case "png":
      return "image/png";
    case "jpg":
    case "jpeg":
      return "image/jpeg";
    case "csv":
      return "text/csv";
    case "json":
      return "application/json";
    default:
      return "text/plain";
  }
}

interface NewEvidenceFormProps {
  isPending: boolean;
  error: unknown;
  onSubmit: (input: EvidenceInput) => void;
}

function NewEvidenceForm({ isPending, error, onSubmit }: NewEvidenceFormProps) {
  const fieldId = useId();
  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [collectedOn, setCollectedOn] = useState("");
  const [reviewDueOn, setReviewDueOn] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!title.trim()) {
      return;
    }
    onSubmit({
      title: title.trim(),
      description: null,
      source: source.trim() || null,
      collected_on: collectedOn || null,
      review_due_on: reviewDueOn || null,
    });
  };

  return (
    <form className="form" aria-label="Create evidence" onSubmit={handleSubmit}>
      {error ? <ApiErrorAlert title="Evidence could not be created" error={error} /> : null}
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-title`}>Title</label>
          <input
            id={`${fieldId}-title`}
            className="input"
            value={title}
            maxLength={300}
            required
            onChange={(event) => setTitle(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-source`}>Source</label>
          <input
            id={`${fieldId}-source`}
            className="input"
            value={source}
            maxLength={200}
            onChange={(event) => setSource(event.target.value)}
          />
        </div>
      </div>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-collected`}>Collected on</label>
          <input
            id={`${fieldId}-collected`}
            className="input"
            type="date"
            value={collectedOn}
            onChange={(event) => setCollectedOn(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-review`}>Review due on</label>
          <input
            id={`${fieldId}-review`}
            className="input"
            type="date"
            value={reviewDueOn}
            onChange={(event) => setReviewDueOn(event.target.value)}
          />
        </div>
      </div>
      <div className="form-actions">
        <Button type="submit" disabled={isPending}>
          {isPending ? "Creating..." : "Create evidence"}
        </Button>
      </div>
    </form>
  );
}

interface EvidenceCardProps {
  item: EvidenceItem;
  organizationId: string;
  csrfToken: string | null;
  canManage: boolean;
  canReview: boolean;
  canRead: boolean;
  uploading: boolean;
  reviewing: boolean;
  uploadError: unknown;
  reviewError: unknown;
  downloadError: unknown;
  onUpload: (file: File) => Promise<void>;
  onReview: (input: EvidenceReviewInput) => Promise<void>;
  onDownload: (version: EvidenceVersion) => void;
}

function EvidenceCard({
  item,
  organizationId,
  csrfToken,
  canManage,
  canReview,
  canRead,
  uploading,
  reviewing,
  uploadError,
  reviewError,
  downloadError,
  onUpload,
  onReview,
  onDownload,
}: EvidenceCardProps) {
  const queryClient = useQueryClient();
  const fileId = useId();
  const noteId = useId();
  const linkTypeId = useId();
  const linkEntityIdId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [linkType, setLinkType] = useState<EvidenceEntityType>("risk");
  const [linkEntityId, setLinkEntityId] = useState("");
  const [linkFormError, setLinkFormError] = useState<string | null>(null);

  const linksQuery = useQuery({
    queryKey: ["evidence", "links", organizationId, item.id],
    queryFn: () => fetchEvidenceLinks(organizationId, item.id),
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });
  const invalidateLinks = () => {
    void queryClient.invalidateQueries({
      queryKey: ["evidence", "links", organizationId, item.id],
    });
  };
  const addLinkMutation = useMutation({
    mutationFn: (payload: { entity_type: EvidenceEntityType; entity_id: string }) =>
      addEvidenceLink(organizationId, item.id, payload, csrfToken),
    onSuccess: () => {
      setLinkEntityId("");
      setLinkFormError(null);
      invalidateLinks();
    },
  });
  const removeLinkMutation = useMutation({
    mutationFn: (linkId: string) => removeEvidenceLink(organizationId, item.id, linkId, csrfToken),
    onSuccess: invalidateLinks,
  });

  const handleAddLink = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = linkEntityId.trim();
    addLinkMutation.reset();
    removeLinkMutation.reset();
    if (!UUID_PATTERN.test(trimmed)) {
      setLinkFormError("Enter a valid record ID (UUID).");
      return;
    }
    setLinkFormError(null);
    addLinkMutation.mutate({ entity_type: linkType, entity_id: trimmed });
  };

  const handleFileChange = (selected: File | null) => {
    setFile(null);
    setFileError(null);
    if (!selected) {
      return;
    }
    const contentType = (selected.type || contentFallback(selected)).toLowerCase();
    if (!(ALLOWED_TYPES as readonly string[]).includes(contentType)) {
      setFileError("Use PDF, PNG, JPEG, plain text, CSV or JSON files.");
      return;
    }
    if (selected.size === 0) {
      setFileError("The file is empty.");
      return;
    }
    if (selected.size > MAX_UPLOAD_BYTES) {
      setFileError("The file must not be larger than 5 MB.");
      return;
    }
    setFile(selected);
  };

  const handleUpload = async () => {
    if (!file) {
      setFileError("Choose a file before uploading.");
      return;
    }
    await onUpload(file);
    setFile(null);
  };

  const handleReview = async (decision: "reviewed" | "rejected") => {
    if (decision === "rejected" && !note.trim()) {
      setFileError(null);
      return;
    }
    await onReview({ decision, note: note.trim() || null });
    setNote("");
  };

  return (
    <Card aria-labelledby={`evidence-${item.id}-heading`}>
      <div className="card-header">
        <div>
          <p className="card-kicker">
            {item.control_code ?? "Evidence"}{" "}
            {item.requirement_code ? `· ${item.requirement_code}` : ""}
          </p>
          <h3 id={`evidence-${item.id}-heading`} className="card-title">
            {item.title}
          </h3>
          <p className="card-description">
            Owner: {item.owner_display_name}
            {item.source ? ` · Source: ${item.source}` : ""}
            {item.review_due_on ? ` · Review due: ${formatDate(item.review_due_on)}` : ""}
            {item.review_state === "overdue" ? " · Review overdue" : ""}
            {item.review_state === "due_soon" ? " · Review due soon" : ""}
          </p>
        </div>
        <StatusBadge tone={statusTone(item.status)}>{statusLabels[item.status]}</StatusBadge>
      </div>
      <div className="card-body">
        {item.description ? <p>{item.description}</p> : null}
        {item.reviewed_at ? (
          <p className="field-hint">
            Reviewed by {item.reviewer_display_name ?? "a reviewer"} on{" "}
            {formatDate(item.reviewed_at)}
            {item.review_note ? ` — ${item.review_note}` : ""}
          </p>
        ) : null}

        <h4>Versions</h4>
        {item.versions.length === 0 ? (
          <p className="empty-note">No file has been uploaded yet.</p>
        ) : (
          <ul>
            {item.versions.map((version) => (
              <li key={version.id}>
                <span className="cell-primary">
                  v{version.version_number} · {version.filename}
                </span>{" "}
                <span className="cell-subtle">
                  {formatSize(version.size_bytes)} · {formatDate(version.uploaded_at)} · SHA-256{" "}
                  {version.sha256.slice(0, 12)}… ·{" "}
                  {version.scan_status === "not_scanned" ? "Not scanned" : version.scan_status}
                </span>{" "}
                {canRead ? (
                  <Button variant="secondary" size="sm" onClick={() => onDownload(version)}>
                    Download {version.filename}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {downloadError ? (
          <ApiErrorAlert title="Evidence could not be downloaded" error={downloadError} />
        ) : null}

        <h4>Linked records</h4>
        {linksQuery.isPending ? (
          <p className="field-hint" role="status">
            Loading linked records...
          </p>
        ) : null}
        {linksQuery.isError ? (
          <ApiErrorAlert title="Linked records could not be loaded" error={linksQuery.error} />
        ) : null}
        {linksQuery.isSuccess && (linksQuery.data ?? []).length === 0 ? (
          <p className="empty-note">No linked records yet.</p>
        ) : null}
        {(linksQuery.data ?? []).length > 0 ? (
          <ul>
            {(linksQuery.data ?? []).map((link) => (
              <li key={link.id}>
                <span className="cell-primary">{entityTypeLabels[link.entity_type]}</span>{" "}
                <span className="mono-break">{link.entity_id}</span>{" "}
                <span className="cell-subtle">
                  Linked by {link.linked_by.display_name} · {formatDateTime(link.created_at)}
                </span>{" "}
                {canManage ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={
                      removeLinkMutation.isPending && removeLinkMutation.variables === link.id
                    }
                    aria-label={`Remove link ${entityTypeLabels[link.entity_type]} ${link.entity_id}`}
                    onClick={() => {
                      addLinkMutation.reset();
                      removeLinkMutation.reset();
                      removeLinkMutation.mutate(link.id);
                    }}
                  >
                    Remove link
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        {removeLinkMutation.error ? (
          <ApiErrorAlert title="Link could not be removed" error={removeLinkMutation.error} />
        ) : null}
        {canManage ? (
          <form
            className="form-stack"
            aria-label={`Link record to ${item.title}`}
            onSubmit={handleAddLink}
          >
            <div className="filter-row">
              <div className="field">
                <label htmlFor={linkTypeId}>Record type</label>
                <select
                  id={linkTypeId}
                  className="select"
                  value={linkType}
                  onChange={(event) => {
                    setLinkType(event.target.value as EvidenceEntityType);
                    setLinkFormError(null);
                    addLinkMutation.reset();
                  }}
                >
                  {evidenceEntityTypes.map((entityType) => (
                    <option key={entityType} value={entityType}>
                      {entityTypeLabels[entityType]}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor={linkEntityIdId}>Record ID</label>
                <input
                  id={linkEntityIdId}
                  className="input"
                  value={linkEntityId}
                  placeholder="00000000-0000-0000-0000-000000000000"
                  onChange={(event) => {
                    setLinkEntityId(event.target.value);
                    setLinkFormError(null);
                    addLinkMutation.reset();
                  }}
                />
              </div>
            </div>
            {linkFormError ? (
              <p className="field-error" role="alert">
                {linkFormError}
              </p>
            ) : null}
            {addLinkMutation.error ? (
              <ApiErrorAlert title="Link could not be added" error={addLinkMutation.error} />
            ) : null}
            <div className="form-actions">
              <Button type="submit" variant="secondary" disabled={addLinkMutation.isPending}>
                {addLinkMutation.isPending ? "Adding..." : "Add link"}
              </Button>
            </div>
          </form>
        ) : null}

        {canManage && item.status !== "archived" ? (
          <div className="field">
            <label htmlFor={fileId}>Upload new version</label>
            <input
              id={fileId}
              className="input"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt,.csv,.json,application/pdf,image/png,image/jpeg,text/plain,text/csv,application/json"
              disabled={uploading}
              onChange={(event) => handleFileChange(event.target.files?.[0] ?? null)}
            />
            <p className="field-hint">
              Allowed: PDF, PNG, JPEG, UTF-8 text, CSV or JSON, up to 5 MB. Uploading a version
              moves this evidence to Submitted and clears the previous review.
            </p>
            {fileError ? <p className="field-error">{fileError}</p> : null}
            {uploadError ? (
              <ApiErrorAlert title="Version could not be uploaded" error={uploadError} />
            ) : null}
            <div className="form-actions">
              <Button
                type="button"
                variant="secondary"
                disabled={uploading || !file}
                onClick={() => void handleUpload()}
              >
                {uploading ? "Uploading..." : "Upload version"}
              </Button>
            </div>
          </div>
        ) : null}

        {canReview && item.status === "submitted" ? (
          <div className="field">
            <label htmlFor={noteId}>Review note</label>
            <textarea
              id={noteId}
              className="input textarea"
              value={note}
              maxLength={500}
              onChange={(event) => setNote(event.target.value)}
            />
            <p className="field-hint">A note is required to reject evidence.</p>
            {reviewError ? (
              <ApiErrorAlert title="Review could not be saved" error={reviewError} />
            ) : null}
            <div className="form-actions">
              <Button
                type="button"
                disabled={reviewing}
                onClick={() => void handleReview("reviewed")}
              >
                {reviewing ? "Saving..." : "Approve evidence"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={reviewing || !note.trim()}
                onClick={() => void handleReview("rejected")}
              >
                Reject evidence
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

export function EvidencePage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [createFormKey, setCreateFormKey] = useState(0);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["evidence", "organizations", identity],
    queryFn: fetchOrganizations,
    retry: false,
  });
  const organizations = organizationsQuery.data ?? [];
  const currentOrganization =
    organizations.find((organization) => organization.id === selectedOrganizationId) ??
    organizations[0] ??
    null;
  const organizationId = currentOrganization?.id ?? "";
  const session = sessionQuery.data;
  const csrfToken = session?.csrf_token ?? null;

  const permissionsQuery = useQuery({
    queryKey: ["evidence", "permissions", organizationId],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];
  const canRead = permissions.includes("evidence.read");
  const canManage = permissions.includes("evidence.manage");
  const canReview = permissions.includes("evidence.review");

  const evidenceQuery = useQuery({
    queryKey: ["evidence", "list", organizationId],
    queryFn: () => fetchEvidence(organizationId),
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["evidence", "list", organizationId] });
  };

  const createMutation = useMutation({
    mutationFn: (payload: EvidenceInput) => createEvidence(organizationId, payload, csrfToken),
    onSuccess: () => {
      setCreateFormKey((key) => key + 1);
      invalidate();
    },
  });
  const uploadMutation = useMutation({
    mutationFn: async (variables: { evidenceId: string; file: File }) => {
      const contentType = (variables.file.type || contentFallback(variables.file)).toLowerCase();
      const contentBase64 = await fileToBase64(variables.file);
      return uploadEvidenceVersion(
        organizationId,
        variables.evidenceId,
        {
          filename: variables.file.name,
          content_type: contentType,
          content_base64: contentBase64,
        },
        csrfToken,
      );
    },
    onSuccess: invalidate,
  });
  const reviewMutation = useMutation({
    mutationFn: (variables: { evidenceId: string; payload: EvidenceReviewInput }) =>
      reviewEvidence(organizationId, variables.evidenceId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });
  const downloadMutation = useMutation({
    mutationFn: async (version: EvidenceVersion) => {
      const evidence = evidenceQuery.data?.find((entry) =>
        entry.versions.some((candidate) => candidate.id === version.id),
      );
      if (!evidence) {
        return;
      }
      const blob = await downloadEvidenceVersion(organizationId, evidence.id, version.id);
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = version.filename;
      anchor.click();
      URL.revokeObjectURL(objectUrl);
    },
  });

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    void queryClient.invalidateQueries({ queryKey: ["evidence"] });
  };

  const evidence = evidenceQuery.data ?? [];

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 4 · Evidence management</p>
          <h1>Evidence register</h1>
          <p className="page-lede">
            Register evidence, keep private file versions with SHA-256 checksums, and record review
            decisions. Evidence is visible only inside its organization.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Alert tone="info" title="Private evidence storage" className="mt-6">
        File versions use the private storage adapter (local filesystem, or the S3-compatible local
        profile). Malware scanning is not enabled; versions show Not scanned. Do not use real
        company evidence in this build.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="evidence-organization">Organization</label>
            <select
              id="evidence-organization"
              className="select"
              value={currentOrganization?.id ?? ""}
              disabled={organizations.length === 0}
              onChange={(event) => setSelectedOrganizationId(event.target.value)}
            >
              {organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          {session ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="admin-session-user">
                Signed in as <strong>{session.user.display_name}</strong>
              </p>
            </div>
          ) : sessionQuery.isPending ? (
            <div className="admin-session">
              <p className="field-hint" role="status">
                Checking sign-in state...
              </p>
            </div>
          ) : (
            <div className="field">
              <label htmlFor="evidence-dev-identity">Development identity</label>
              <select
                id="evidence-dev-identity"
                className="select"
                value={identity}
                onChange={(event) => handleIdentityChange(event.target.value)}
              >
                <option value="">Not set</option>
                {devIdentityOptions.map((subject) => (
                  <option key={subject} value={subject}>
                    {subject}
                  </option>
                ))}
              </select>
              <p className="field-hint">
                Local and test only.{" "}
                <Link className="text-link" to="/login">
                  Sign in through OIDC
                </Link>{" "}
                for cookie sessions.
              </p>
            </div>
          )}
        </div>
      </Card>

      {organizationsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert
            title="Organization access failed"
            error={organizationsQuery.error}
            hint="Sign in through OIDC, or choose a local development identity when the API runs in dev mode."
          />
        </div>
      ) : null}

      {currentOrganization ? (
        <>
          {permissionsQuery.isPending ? (
            <p className="loading-note" role="status">
              Loading evidence permissions...
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Evidence permissions could not be loaded"
                error={permissionsQuery.error}
              />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canRead ? (
            <div className="admin-section">
              <Alert tone="info" title="Evidence access required">
                This screen needs the evidence.read permission. Ask an organization administrator
                for access.
              </Alert>
            </div>
          ) : null}

          {canRead ? (
            <>
              {canManage ? (
                <section className="admin-section" aria-labelledby="create-evidence-heading">
                  <div className="admin-section-header">
                    <div>
                      <h2 id="create-evidence-heading">Register evidence</h2>
                      <p>
                        Create the evidence record first, then upload one or more file versions.
                      </p>
                    </div>
                  </div>
                  <Card>
                    <div className="card-body">
                      <NewEvidenceForm
                        key={createFormKey}
                        isPending={createMutation.isPending}
                        error={createMutation.error}
                        onSubmit={(input) => createMutation.mutate(input)}
                      />
                    </div>
                  </Card>
                </section>
              ) : (
                <div className="admin-section">
                  <Alert tone="info" title="Read-only evidence access">
                    You can view and download evidence. Creating evidence and uploading versions
                    needs the evidence.manage permission. Recording a review needs evidence.review.
                  </Alert>
                </div>
              )}

              {evidenceQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading evidence...
                </p>
              ) : null}
              {evidenceQuery.isError ? (
                <div className="admin-section">
                  <ApiErrorAlert title="Evidence could not be loaded" error={evidenceQuery.error} />
                </div>
              ) : null}
              {evidenceQuery.isSuccess && evidence.length === 0 ? (
                <p className="empty-note">No evidence has been registered yet.</p>
              ) : null}
              {evidence.map((item) => (
                <div className="admin-section" key={item.id}>
                  <EvidenceCard
                    item={item}
                    organizationId={organizationId}
                    csrfToken={csrfToken}
                    canManage={canManage}
                    canReview={canReview}
                    canRead={canRead}
                    uploading={
                      uploadMutation.isPending && uploadMutation.variables?.evidenceId === item.id
                    }
                    reviewing={
                      reviewMutation.isPending && reviewMutation.variables?.evidenceId === item.id
                    }
                    uploadError={
                      uploadMutation.variables?.evidenceId === item.id ? uploadMutation.error : null
                    }
                    reviewError={
                      reviewMutation.variables?.evidenceId === item.id ? reviewMutation.error : null
                    }
                    downloadError={downloadMutation.error}
                    onUpload={async (file) => {
                      await uploadMutation.mutateAsync({ evidenceId: item.id, file });
                    }}
                    onReview={async (payload) => {
                      await reviewMutation.mutateAsync({ evidenceId: item.id, payload });
                    }}
                    onDownload={(version) => downloadMutation.mutate(version)}
                  />
                </div>
              ))}
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
