import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { fetchMyPermissions } from "../api/administration";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import {
  createDocument,
  decideDocumentVersion,
  documentTypes,
  downloadDocumentVersion,
  fetchDocuments,
  uploadDocumentVersion,
  type DocumentDecisionInput,
  type DocumentInput,
  type DocumentItem,
  type DocumentStatus,
  type DocumentType,
  type DocumentVersion,
} from "../api/documents";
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

const statusLabels: Record<DocumentStatus, string> = {
  draft: "Draft",
  in_review: "In review",
  approved: "Approved",
  rejected: "Rejected",
  retired: "Retired",
};

const documentTypeLabels: Record<DocumentType, string> = {
  policy: "Policy",
  procedure: "Procedure",
  standard: "Standard",
  guideline: "Guideline",
  plan: "Plan",
  record: "Record",
  other: "Other",
};

const approvalLabels = {
  pending: "Pending approval",
  approved: "Version approved",
  rejected: "Version rejected",
} as const;

function statusTone(status: DocumentStatus): BadgeTone {
  switch (status) {
    case "approved":
      return "success";
    case "in_review":
      return "info";
    case "rejected":
    case "retired":
      return "warning";
    default:
      return "neutral";
  }
}

function approvalTone(status: DocumentVersion["approval_status"]): BadgeTone {
  switch (status) {
    case "approved":
      return "success";
    case "rejected":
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

interface NewDocumentFormProps {
  isPending: boolean;
  error: unknown;
  onSubmit: (input: DocumentInput) => void;
}

function NewDocumentForm({ isPending, error, onSubmit }: NewDocumentFormProps) {
  const fieldId = useId();
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [documentType, setDocumentType] = useState<DocumentType>("policy");
  const [reviewDueOn, setReviewDueOn] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!code.trim() || !title.trim()) {
      return;
    }
    onSubmit({
      document_code: code.trim(),
      title: title.trim(),
      description: null,
      document_type: documentType,
      review_due_on: reviewDueOn || null,
    });
  };

  return (
    <form className="form" aria-label="Create document" onSubmit={handleSubmit}>
      {error ? <ApiErrorAlert title="Document could not be created" error={error} /> : null}
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-code`}>Document code</label>
          <input
            id={`${fieldId}-code`}
            className="input"
            value={code}
            maxLength={40}
            required
            onChange={(event) => setCode(event.target.value)}
          />
        </div>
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
      </div>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-type`}>Document type</label>
          <select
            id={`${fieldId}-type`}
            className="select"
            value={documentType}
            onChange={(event) => setDocumentType(event.target.value as DocumentType)}
          >
            {documentTypes.map((type) => (
              <option key={type} value={type}>
                {documentTypeLabels[type]}
              </option>
            ))}
          </select>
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
          {isPending ? "Creating..." : "Create document"}
        </Button>
      </div>
    </form>
  );
}

interface DocumentCardProps {
  item: DocumentItem;
  canManage: boolean;
  canApprove: boolean;
  canRead: boolean;
  uploading: boolean;
  deciding: boolean;
  uploadError: unknown;
  decisionError: unknown;
  downloadError: unknown;
  onUpload: (file: File, versionLabel: string, changeSummary: string | null) => Promise<void>;
  onDecision: (versionId: string, input: DocumentDecisionInput) => Promise<void>;
  onDownload: (version: DocumentVersion) => void;
}

function DocumentCard({
  item,
  canManage,
  canApprove,
  canRead,
  uploading,
  deciding,
  uploadError,
  decisionError,
  downloadError,
  onUpload,
  onDecision,
  onDownload,
}: DocumentCardProps) {
  const fileId = useId();
  const versionLabelId = useId();
  const summaryId = useId();
  const noteId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [versionLabel, setVersionLabel] = useState("");
  const [changeSummary, setChangeSummary] = useState("");
  const [note, setNote] = useState("");

  const latestVersion = item.versions.length > 0 ? item.versions[item.versions.length - 1] : null;
  const canDecide = canApprove && latestVersion?.approval_status === "pending";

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
    if (!versionLabel.trim()) {
      setFileError("Enter a version label before uploading.");
      return;
    }
    if (!file) {
      setFileError("Choose a file before uploading.");
      return;
    }
    await onUpload(file, versionLabel.trim(), changeSummary.trim() || null);
    setFile(null);
    setVersionLabel("");
    setChangeSummary("");
  };

  const handleDecision = async (decision: "approved" | "rejected") => {
    if (!latestVersion) {
      return;
    }
    if (decision === "rejected" && !note.trim()) {
      return;
    }
    await onDecision(latestVersion.id, { decision, note: note.trim() || null });
    setNote("");
  };

  return (
    <Card aria-labelledby={`document-${item.id}-heading`}>
      <div className="card-header">
        <div>
          <p className="card-kicker">
            {item.document_code} · {documentTypeLabels[item.document_type]}
          </p>
          <h3 id={`document-${item.id}-heading`} className="card-title">
            {item.title}
          </h3>
          <p className="card-description">
            Owner: {item.owner_display_name}
            {item.review_due_on ? ` · Review due: ${formatDate(item.review_due_on)}` : ""}
            {item.review_state === "overdue" ? " · Review overdue" : ""}
            {item.review_state === "due_soon" ? " · Review due soon" : ""}
          </p>
        </div>
        <StatusBadge tone={statusTone(item.status)}>{statusLabels[item.status]}</StatusBadge>
      </div>
      <div className="card-body">
        {item.description ? <p>{item.description}</p> : null}

        <h4>Versions</h4>
        {item.versions.length === 0 ? (
          <p className="empty-note">No file has been uploaded yet.</p>
        ) : (
          <ul>
            {item.versions.map((version) => (
              <li key={version.id}>
                <span className="cell-primary">
                  v{version.version_label} · {version.filename}
                </span>{" "}
                <span className="cell-subtle">
                  {formatSize(version.size_bytes)} · {formatDate(version.uploaded_at)} · SHA-256{" "}
                  {version.sha256.slice(0, 12)}… ·{" "}
                  {version.scan_status === "not_scanned" ? "Not scanned" : version.scan_status}
                </span>{" "}
                <StatusBadge tone={approvalTone(version.approval_status)}>
                  {approvalLabels[version.approval_status]}
                </StatusBadge>{" "}
                {version.approval_status !== "pending" && version.approved_at ? (
                  <span className="cell-subtle">
                    {version.approver_display_name ?? "A reviewer"} on{" "}
                    {formatDate(version.approved_at)}
                    {version.approval_note ? ` — ${version.approval_note}` : ""}
                  </span>
                ) : null}{" "}
                {version.change_summary ? (
                  <span className="cell-subtle">Change: {version.change_summary}</span>
                ) : null}{" "}
                {canRead ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    aria-label={`Download version ${version.version_label}`}
                    onClick={() => onDownload(version)}
                  >
                    Download {version.filename}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {downloadError ? (
          <ApiErrorAlert title="Document could not be downloaded" error={downloadError} />
        ) : null}

        {canManage && item.status !== "retired" ? (
          <div className="field">
            <label htmlFor={versionLabelId}>Version label</label>
            <input
              id={versionLabelId}
              className="input"
              value={versionLabel}
              maxLength={30}
              placeholder="1.0"
              disabled={uploading}
              onChange={(event) => setVersionLabel(event.target.value)}
            />
            <label htmlFor={summaryId}>Change summary</label>
            <input
              id={summaryId}
              className="input"
              value={changeSummary}
              maxLength={500}
              disabled={uploading}
              onChange={(event) => setChangeSummary(event.target.value)}
            />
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
              moves this document to In review and waits for approval.
            </p>
            {fileError ? <p className="field-error">{fileError}</p> : null}
            {uploadError ? (
              <ApiErrorAlert title="Version could not be uploaded" error={uploadError} />
            ) : null}
            <div className="form-actions">
              <Button
                type="button"
                variant="secondary"
                disabled={uploading || !file || !versionLabel.trim()}
                onClick={() => void handleUpload()}
              >
                {uploading ? "Uploading..." : "Upload version"}
              </Button>
            </div>
          </div>
        ) : null}

        {canDecide && latestVersion ? (
          <div className="field">
            <label htmlFor={noteId}>Decision note</label>
            <textarea
              id={noteId}
              className="input textarea"
              value={note}
              maxLength={500}
              onChange={(event) => setNote(event.target.value)}
            />
            <p className="field-hint">
              Only the latest version can be approved or rejected. A note is required to reject a
              version.
            </p>
            {decisionError ? (
              <ApiErrorAlert title="Decision could not be saved" error={decisionError} />
            ) : null}
            <div className="form-actions">
              <Button
                type="button"
                disabled={deciding}
                onClick={() => void handleDecision("approved")}
              >
                {deciding ? "Saving..." : "Approve version"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={deciding || !note.trim()}
                onClick={() => void handleDecision("rejected")}
              >
                Reject version
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

export function DocumentsPage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [createFormKey, setCreateFormKey] = useState(0);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["documents", "organizations", identity],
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
    queryKey: ["documents", "permissions", organizationId],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];
  const canRead = permissions.includes("document.read");
  const canManage = permissions.includes("document.manage");
  const canApprove = permissions.includes("document.approve");

  const documentsQuery = useQuery({
    queryKey: ["documents", "list", organizationId],
    queryFn: () => fetchDocuments(organizationId),
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["documents", "list", organizationId] });
  };

  const createMutation = useMutation({
    mutationFn: (payload: DocumentInput) => createDocument(organizationId, payload, csrfToken),
    onSuccess: () => {
      setCreateFormKey((key) => key + 1);
      invalidate();
    },
  });
  const uploadMutation = useMutation({
    mutationFn: async (variables: {
      documentId: string;
      versionLabel: string;
      changeSummary: string | null;
      file: File;
    }) => {
      const contentType = (variables.file.type || contentFallback(variables.file)).toLowerCase();
      const contentBase64 = await fileToBase64(variables.file);
      return uploadDocumentVersion(
        organizationId,
        variables.documentId,
        {
          version_label: variables.versionLabel,
          filename: variables.file.name,
          content_type: contentType,
          content_base64: contentBase64,
          change_summary: variables.changeSummary,
        },
        csrfToken,
      );
    },
    onSuccess: invalidate,
  });
  const decisionMutation = useMutation({
    mutationFn: (variables: {
      documentId: string;
      versionId: string;
      payload: DocumentDecisionInput;
    }) =>
      decideDocumentVersion(
        organizationId,
        variables.documentId,
        variables.versionId,
        variables.payload,
        csrfToken,
      ),
    onSuccess: invalidate,
  });
  const downloadMutation = useMutation({
    mutationFn: async (variables: { documentId: string; versionId: string; filename: string }) => {
      const blob = await downloadDocumentVersion(
        organizationId,
        variables.documentId,
        variables.versionId,
      );
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = variables.filename;
      anchor.click();
      URL.revokeObjectURL(objectUrl);
    },
  });

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    void queryClient.invalidateQueries({ queryKey: ["documents"] });
  };

  const documents = documentsQuery.data ?? [];

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 4 · Controlled documents</p>
          <h1>Document register</h1>
          <p className="page-lede">
            Register controlled documents, keep private file versions with SHA-256 checksums, and
            record approval decisions. Documents are visible only inside their organization.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Alert tone="info" title="Private document storage" className="mt-6">
        File versions use the same private storage adapter as evidence. Malware scanning is not
        enabled; versions show Not scanned. Do not use real company documents in this build.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="documents-organization">Organization</label>
            <select
              id="documents-organization"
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
              <label htmlFor="documents-dev-identity">Development identity</label>
              <select
                id="documents-dev-identity"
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
              Loading document permissions...
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Document permissions could not be loaded"
                error={permissionsQuery.error}
              />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canRead ? (
            <div className="admin-section">
              <Alert tone="info" title="Document access required">
                This screen needs the document.read permission. Ask an organization administrator
                for access.
              </Alert>
            </div>
          ) : null}

          {canRead ? (
            <>
              {canManage ? (
                <section className="admin-section" aria-labelledby="create-document-heading">
                  <div className="admin-section-header">
                    <div>
                      <h2 id="create-document-heading">Register document</h2>
                      <p>
                        Create the document record first, then upload one or more file versions.
                      </p>
                    </div>
                  </div>
                  <Card>
                    <div className="card-body">
                      <NewDocumentForm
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
                  <Alert tone="info" title="Read-only document access">
                    You can view and download controlled documents. Creating documents and uploading
                    versions needs the document.manage permission. Recording an approval needs
                    document.approve.
                  </Alert>
                </div>
              )}

              {documentsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading documents...
                </p>
              ) : null}
              {documentsQuery.isError ? (
                <div className="admin-section">
                  <ApiErrorAlert
                    title="Documents could not be loaded"
                    error={documentsQuery.error}
                  />
                </div>
              ) : null}
              {documentsQuery.isSuccess && documents.length === 0 ? (
                <p className="empty-note">No controlled documents have been registered yet.</p>
              ) : null}
              {documents.map((item) => (
                <div className="admin-section" key={item.id}>
                  <DocumentCard
                    item={item}
                    canManage={canManage}
                    canApprove={canApprove}
                    canRead={canRead}
                    uploading={
                      uploadMutation.isPending && uploadMutation.variables?.documentId === item.id
                    }
                    deciding={
                      decisionMutation.isPending &&
                      decisionMutation.variables?.documentId === item.id
                    }
                    uploadError={
                      uploadMutation.variables?.documentId === item.id ? uploadMutation.error : null
                    }
                    decisionError={
                      decisionMutation.variables?.documentId === item.id
                        ? decisionMutation.error
                        : null
                    }
                    downloadError={downloadMutation.error}
                    onUpload={async (file, versionLabel, changeSummary) => {
                      await uploadMutation.mutateAsync({
                        documentId: item.id,
                        versionLabel,
                        changeSummary,
                        file,
                      });
                    }}
                    onDecision={async (versionId, payload) => {
                      await decisionMutation.mutateAsync({
                        documentId: item.id,
                        versionId,
                        payload,
                      });
                    }}
                    onDownload={(version) => {
                      downloadMutation.mutate({
                        documentId: item.id,
                        versionId: version.id,
                        filename: version.filename,
                      });
                    }}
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
