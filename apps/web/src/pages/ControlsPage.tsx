import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { fetchMemberships, type Membership } from "../api/administration";
import {
  controlStatuses,
  createAssessment,
  createControl,
  exportSoaCsv,
  fetchControl,
  fetchControls,
  fetchFrameworks,
  fetchRequirements,
  fetchSoa,
  mappingConfidences,
  mappingReviewStatuses,
  mappingTypes,
  soaApplicabilities,
  soaApprovalStatuses,
  updateControl,
  updateSoa,
  upsertMapping,
  type AssessmentInput,
  type ControlDetail,
  type ControlInput,
  type ControlStatus,
  type ControlUpdateInput,
  type Framework,
  type MappingConfidence,
  type MappingInput,
  type MappingReviewStatus,
  type MappingType,
  type MembershipRef,
  type Requirement,
  type SoAApplicability,
  type SoAApprovalStatus,
  type SoAItem,
  type SoAUpdateInput,
} from "../api/isms";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import { fetchOrganizations } from "../api/organizations";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";

const controlStatusLabels: Record<ControlStatus, string> = {
  not_assessed: "Not assessed",
  planned: "Planned",
  in_progress: "In progress",
  implemented: "Implemented",
  not_applicable: "Not applicable",
  needs_improvement: "Needs improvement",
};

const mappingTypeLabels: Record<MappingType, string> = {
  direct: "Direct",
  partial: "Partial",
  supporting: "Supporting",
};

const confidenceLabels: Record<MappingConfidence, string> = {
  high: "High",
  medium: "Medium",
  low: "Low",
};

const reviewStatusLabels: Record<MappingReviewStatus, string> = {
  unreviewed: "Unreviewed",
  reviewed: "Reviewed",
  rejected: "Rejected",
};

const applicabilityLabels: Record<SoAApplicability, string> = {
  not_assessed: "Not assessed",
  applicable: "Applicable",
  not_applicable: "Not applicable",
};

const approvalStatusLabels: Record<SoAApprovalStatus, string> = {
  draft: "Draft",
  approved: "Approved",
  rejected: "Rejected",
};

const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return dateTimeFormatter.format(date);
}

function todayLocalDate(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

function controlStatusTone(status: ControlStatus): BadgeTone {
  switch (status) {
    case "implemented":
      return "success";
    case "in_progress":
      return "info";
    case "planned":
    case "needs_improvement":
      return "warning";
    case "not_assessed":
    case "not_applicable":
      return "neutral";
  }
}

function applicabilityTone(applicability: SoAApplicability): BadgeTone {
  if (applicability === "applicable") {
    return "success";
  }
  if (applicability === "not_assessed") {
    return "warning";
  }
  return "neutral";
}

function approvalTone(status: SoAApprovalStatus): BadgeTone {
  if (status === "approved") {
    return "success";
  }
  if (status === "draft") {
    return "info";
  }
  return "warning";
}

function reviewTone(status: MappingReviewStatus): BadgeTone {
  if (status === "reviewed") {
    return "success";
  }
  if (status === "rejected") {
    return "warning";
  }
  return "neutral";
}

function downloadBlob(blob: Blob, filename: string) {
  if (typeof URL.createObjectURL !== "function") {
    return;
  }
  try {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  } catch {
    // Download is unavailable in some embedded and test environments.
  }
}

interface NewControlFormProps {
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (input: ControlInput) => void;
}

function NewControlForm({ memberships, isPending, error, onSubmit }: NewControlFormProps) {
  const fieldId = useId();
  const [controlCode, setControlCode] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [controlDomain, setControlDomain] = useState("");
  const [controlType, setControlType] = useState("");
  const [ownerMembershipId, setOwnerMembershipId] = useState("");
  const [implementationStatus, setImplementationStatus] = useState<ControlStatus>("not_assessed");
  const [reviewDate, setReviewDate] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!controlCode.trim() || !title.trim()) {
      return;
    }
    onSubmit({
      control_code: controlCode.trim(),
      title: title.trim(),
      description: description.trim() || null,
      control_domain: controlDomain.trim() || null,
      control_type: controlType.trim() || null,
      owner_membership_id: ownerMembershipId || null,
      implementation_status: implementationStatus,
      review_date: reviewDate || null,
    });
  };

  return (
    <form className="form-grid" aria-label="Create control" onSubmit={handleSubmit}>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-code`}>Control code</label>
          <input
            id={`${fieldId}-code`}
            className="input"
            value={controlCode}
            maxLength={64}
            required
            onChange={(event) => setControlCode(event.target.value)}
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

      <div className="field">
        <label htmlFor={`${fieldId}-description`}>Description</label>
        <textarea
          id={`${fieldId}-description`}
          className="input textarea"
          value={description}
          maxLength={4000}
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-domain`}>Domain</label>
          <input
            id={`${fieldId}-domain`}
            className="input"
            value={controlDomain}
            maxLength={120}
            onChange={(event) => setControlDomain(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-type`}>Type</label>
          <input
            id={`${fieldId}-type`}
            className="input"
            value={controlType}
            maxLength={60}
            onChange={(event) => setControlType(event.target.value)}
          />
        </div>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-owner`}>Owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerMembershipId}
            onChange={(event) => setOwnerMembershipId(event.target.value)}
          >
            <option value="">Unassigned</option>
            {memberships.map((membership) => (
              <option key={membership.id} value={membership.id}>
                {membership.display_name} ({membership.email})
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-status`}>Initial status</label>
          <select
            id={`${fieldId}-status`}
            className="select"
            value={implementationStatus}
            onChange={(event) => setImplementationStatus(event.target.value as ControlStatus)}
          >
            {controlStatuses.map((status) => (
              <option key={status} value={status}>
                {controlStatusLabels[status]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-review`}>Review date</label>
          <input
            id={`${fieldId}-review`}
            className="input"
            type="date"
            value={reviewDate}
            onChange={(event) => setReviewDate(event.target.value)}
          />
        </div>
      </div>

      {error ? <ApiErrorAlert title="Control could not be created" error={error} /> : null}

      <div className="form-actions">
        <Button
          type="submit"
          size="sm"
          disabled={isPending || !controlCode.trim() || !title.trim()}
        >
          {isPending ? "Creating..." : "Create control"}
        </Button>
      </div>
    </form>
  );
}

interface ControlEditFormProps {
  detail: ControlDetail;
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (input: ControlUpdateInput) => void;
}

function ControlEditForm({
  detail,
  memberships,
  isPending,
  error,
  onSubmit,
}: ControlEditFormProps) {
  const fieldId = useId();
  const [title, setTitle] = useState(detail.title);
  const [description, setDescription] = useState(detail.description ?? "");
  const [controlDomain, setControlDomain] = useState(detail.control_domain ?? "");
  const [controlType, setControlType] = useState(detail.control_type ?? "");
  const [ownerMembershipId, setOwnerMembershipId] = useState(detail.owner?.id ?? "");
  const [implementationStatus, setImplementationStatus] = useState<ControlStatus>(
    detail.implementation_status,
  );
  const [reviewDate, setReviewDate] = useState(detail.review_date ?? "");
  const [statusNote, setStatusNote] = useState("");
  const statusChanged = implementationStatus !== detail.implementation_status;

  const ownerOptions: Array<Pick<Membership | MembershipRef, "id" | "display_name" | "email">> =
    detail.owner && !memberships.some((membership) => membership.id === detail.owner?.id)
      ? [...memberships, detail.owner]
      : memberships;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!title.trim()) {
      return;
    }
    const payload: ControlUpdateInput = {
      title: title.trim(),
      description: description.trim() || null,
      control_domain: controlDomain.trim() || null,
      control_type: controlType.trim() || null,
      owner_membership_id: ownerMembershipId || null,
      implementation_status: implementationStatus,
      review_date: reviewDate || null,
    };
    if (statusChanged && statusNote.trim()) {
      payload.status_note = statusNote.trim();
    }
    onSubmit(payload);
  };

  return (
    <form
      className="form-grid"
      aria-label={`Edit control ${detail.control_code}`}
      onSubmit={handleSubmit}
    >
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
          <label htmlFor={`${fieldId}-owner`}>Owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerMembershipId}
            onChange={(event) => setOwnerMembershipId(event.target.value)}
          >
            <option value="">Unassigned</option>
            {ownerOptions.map((owner) => (
              <option key={owner.id} value={owner.id}>
                {owner.display_name} ({owner.email})
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-description`}>Description</label>
        <textarea
          id={`${fieldId}-description`}
          className="input textarea"
          value={description}
          maxLength={4000}
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-domain`}>Domain</label>
          <input
            id={`${fieldId}-domain`}
            className="input"
            value={controlDomain}
            maxLength={120}
            onChange={(event) => setControlDomain(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-type`}>Type</label>
          <input
            id={`${fieldId}-type`}
            className="input"
            value={controlType}
            maxLength={60}
            onChange={(event) => setControlType(event.target.value)}
          />
        </div>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-status`}>Implementation status</label>
          <select
            id={`${fieldId}-status`}
            className="select"
            value={implementationStatus}
            onChange={(event) => {
              const value = event.target.value as ControlStatus;
              setImplementationStatus(value);
              if (value === detail.implementation_status) {
                setStatusNote("");
              }
            }}
          >
            {controlStatuses.map((status) => (
              <option key={status} value={status}>
                {controlStatusLabels[status]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-review`}>Review date</label>
          <input
            id={`${fieldId}-review`}
            className="input"
            type="date"
            value={reviewDate}
            onChange={(event) => setReviewDate(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-note`}>Status note</label>
          <input
            id={`${fieldId}-note`}
            className="input"
            value={statusNote}
            maxLength={500}
            disabled={!statusChanged}
            placeholder={
              statusChanged ? "Optional note for the status history" : "Change status to add a note"
            }
            onChange={(event) => setStatusNote(event.target.value)}
          />
        </div>
      </div>

      {error ? <ApiErrorAlert title="Control could not be updated" error={error} /> : null}

      <div className="form-actions">
        <Button type="submit" size="sm" disabled={isPending || !title.trim()}>
          {isPending ? "Saving..." : "Save control"}
        </Button>
      </div>
    </form>
  );
}

interface MappingFormProps {
  controlCode: string;
  requirements: Requirement[];
  isPending: boolean;
  error: unknown;
  onSubmit: (requirementId: string, input: MappingInput) => void;
}

function MappingForm({ controlCode, requirements, isPending, error, onSubmit }: MappingFormProps) {
  const fieldId = useId();
  const [requirementId, setRequirementId] = useState("");
  const [mappingType, setMappingType] = useState<MappingType>("direct");
  const [rationale, setRationale] = useState("");
  const [confidence, setConfidence] = useState<MappingConfidence>("medium");
  const [reviewStatus, setReviewStatus] = useState<MappingReviewStatus>("unreviewed");
  const [sourceReference, setSourceReference] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!requirementId || !rationale.trim()) {
      return;
    }
    onSubmit(requirementId, {
      mapping_type: mappingType,
      rationale: rationale.trim(),
      confidence,
      review_status: reviewStatus,
      source_reference: sourceReference.trim() || null,
    });
  };

  return (
    <form
      className="form-grid"
      aria-label={`Map control ${controlCode} to a requirement`}
      onSubmit={handleSubmit}
    >
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-requirement`}>Requirement</label>
          <select
            id={`${fieldId}-requirement`}
            className="select"
            value={requirementId}
            disabled={requirements.length === 0}
            onChange={(event) => setRequirementId(event.target.value)}
          >
            <option value="">Select a requirement</option>
            {requirements.map((requirement) => (
              <option key={requirement.id} value={requirement.id}>
                {requirement.requirement_code} — {requirement.title}
              </option>
            ))}
          </select>
          {requirements.length === 0 ? (
            <p className="field-hint">No requirements are available in the catalog.</p>
          ) : null}
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-mapping-type`}>Mapping type</label>
          <select
            id={`${fieldId}-mapping-type`}
            className="select"
            value={mappingType}
            onChange={(event) => setMappingType(event.target.value as MappingType)}
          >
            {mappingTypes.map((value) => (
              <option key={value} value={value}>
                {mappingTypeLabels[value]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-confidence`}>Confidence</label>
          <select
            id={`${fieldId}-confidence`}
            className="select"
            value={confidence}
            onChange={(event) => setConfidence(event.target.value as MappingConfidence)}
          >
            {mappingConfidences.map((value) => (
              <option key={value} value={value}>
                {confidenceLabels[value]}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-review-status`}>Review status</label>
          <select
            id={`${fieldId}-review-status`}
            className="select"
            value={reviewStatus}
            onChange={(event) => setReviewStatus(event.target.value as MappingReviewStatus)}
          >
            {mappingReviewStatuses.map((value) => (
              <option key={value} value={value}>
                {reviewStatusLabels[value]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-source`}>Source reference</label>
          <input
            id={`${fieldId}-source`}
            className="input"
            value={sourceReference}
            maxLength={255}
            onChange={(event) => setSourceReference(event.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-rationale`}>Rationale</label>
        <textarea
          id={`${fieldId}-rationale`}
          className="input textarea"
          value={rationale}
          maxLength={4000}
          required
          onChange={(event) => setRationale(event.target.value)}
        />
      </div>

      {error ? <ApiErrorAlert title="Mapping could not be saved" error={error} /> : null}

      <div className="form-actions">
        <Button type="submit" size="sm" disabled={isPending || !requirementId || !rationale.trim()}>
          {isPending ? "Saving..." : "Save mapping"}
        </Button>
      </div>
    </form>
  );
}

interface AssessmentFormProps {
  controlCode: string;
  isPending: boolean;
  error: unknown;
  onSubmit: (input: AssessmentInput) => void;
}

function AssessmentForm({ controlCode, isPending, error, onSubmit }: AssessmentFormProps) {
  const fieldId = useId();
  const [assessmentDate, setAssessmentDate] = useState(todayLocalDate);
  const [result, setResult] = useState<ControlStatus>("implemented");
  const [scope, setScope] = useState("");
  const [notes, setNotes] = useState("");
  const [nextReviewDate, setNextReviewDate] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!assessmentDate || !scope.trim()) {
      return;
    }
    onSubmit({
      assessment_date: assessmentDate,
      result,
      scope: scope.trim(),
      notes: notes.trim() || null,
      next_review_date: nextReviewDate || null,
    });
  };

  return (
    <form
      className="form-grid"
      aria-label={`Assess control ${controlCode}`}
      onSubmit={handleSubmit}
    >
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-date`}>Assessment date</label>
          <input
            id={`${fieldId}-date`}
            className="input"
            type="date"
            value={assessmentDate}
            required
            onChange={(event) => setAssessmentDate(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-result`}>Result</label>
          <select
            id={`${fieldId}-result`}
            className="select"
            value={result}
            onChange={(event) => setResult(event.target.value as ControlStatus)}
          >
            {controlStatuses.map((status) => (
              <option key={status} value={status}>
                {controlStatusLabels[status]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-next-review`}>Next review date</label>
          <input
            id={`${fieldId}-next-review`}
            className="input"
            type="date"
            value={nextReviewDate}
            onChange={(event) => setNextReviewDate(event.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-scope`}>Scope</label>
        <input
          id={`${fieldId}-scope`}
          className="input"
          value={scope}
          maxLength={500}
          required
          onChange={(event) => setScope(event.target.value)}
        />
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-notes`}>Notes</label>
        <textarea
          id={`${fieldId}-notes`}
          className="input textarea"
          value={notes}
          maxLength={4000}
          onChange={(event) => setNotes(event.target.value)}
        />
      </div>

      {error ? <ApiErrorAlert title="Assessment could not be recorded" error={error} /> : null}

      <div className="form-actions">
        <Button type="submit" size="sm" disabled={isPending || !assessmentDate || !scope.trim()}>
          {isPending ? "Recording..." : "Record assessment"}
        </Button>
      </div>
    </form>
  );
}

interface SoAEditFormProps {
  item: SoAItem;
  isPending: boolean;
  error: unknown;
  onSubmit: (input: SoAUpdateInput) => void;
}

function SoAEditForm({ item, isPending, error, onSubmit }: SoAEditFormProps) {
  const fieldId = useId();
  const [applicability, setApplicability] = useState<SoAApplicability>(item.applicability);
  const [rationale, setRationale] = useState(item.rationale ?? "");
  const [approvalStatus, setApprovalStatus] = useState<SoAApprovalStatus>(item.approval_status);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit({
      applicability,
      rationale: rationale.trim() || null,
      approval_status: approvalStatus,
    });
  };

  return (
    <form className="form-grid" aria-label="Update SoA entry" onSubmit={handleSubmit}>
      <div>
        <p className="cell-primary">
          {item.requirement.requirement_code} — {item.requirement.title}
        </p>
        <p className="cell-subtle">
          {item.requirement.framework_name} ({item.requirement.framework_version})
        </p>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-applicability`}>Applicability</label>
          <select
            id={`${fieldId}-applicability`}
            className="select"
            value={applicability}
            onChange={(event) => setApplicability(event.target.value as SoAApplicability)}
          >
            {soaApplicabilities.map((value) => (
              <option key={value} value={value}>
                {applicabilityLabels[value]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-approval`}>Approval status</label>
          <select
            id={`${fieldId}-approval`}
            className="select"
            value={approvalStatus}
            onChange={(event) => setApprovalStatus(event.target.value as SoAApprovalStatus)}
          >
            {soaApprovalStatuses.map((value) => (
              <option key={value} value={value}>
                {approvalStatusLabels[value]}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-rationale`}>Rationale</label>
        <textarea
          id={`${fieldId}-rationale`}
          className="input textarea"
          value={rationale}
          maxLength={4000}
          onChange={(event) => setRationale(event.target.value)}
        />
        <p className="field-hint">An approved entry requires a rationale.</p>
      </div>

      {error ? <ApiErrorAlert title="SoA entry could not be updated" error={error} /> : null}

      <div className="form-actions">
        <Button type="submit" size="sm" disabled={isPending}>
          {isPending ? "Saving..." : "Save SoA entry"}
        </Button>
      </div>
    </form>
  );
}

const ismsTabs = [
  { id: "controls", label: "Control register" },
  { id: "soa", label: "Statement of Applicability" },
  { id: "catalog", label: "Catalog" },
] as const;

type IsmsTab = (typeof ismsTabs)[number]["id"];

export function ControlsPage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [activeTab, setActiveTab] = useState<IsmsTab>("controls");
  const [selectedControlId, setSelectedControlId] = useState<string | null>(null);
  const [selectedSoaRequirementId, setSelectedSoaRequirementId] = useState<string | null>(null);
  const [createFormKey, setCreateFormKey] = useState(0);
  const [mappingFormKey, setMappingFormKey] = useState(0);
  const [assessmentFormKey, setAssessmentFormKey] = useState(0);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["isms", "organizations", identity],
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
  const unauthenticated = sessionQuery.unauthenticated;

  const workspaceQuery = useQuery({
    queryKey: ["isms", "workspace", organizationId],
    queryFn: async () => {
      const [frameworks, requirements, controls, soa] = await Promise.all([
        fetchFrameworks(organizationId),
        fetchRequirements(organizationId),
        fetchControls(organizationId),
        fetchSoa(organizationId),
      ]);
      let memberships: Membership[] = [];
      try {
        memberships = await fetchMemberships(organizationId);
      } catch {
        // Membership data only fills owner selectors; ISMS access does not require user.read.
      }
      return { frameworks, requirements, controls, soa, memberships };
    },
    enabled: Boolean(organizationId),
    retry: false,
  });

  const detailQuery = useQuery({
    queryKey: ["isms", "control", organizationId, selectedControlId],
    queryFn: () => fetchControl(organizationId, selectedControlId ?? ""),
    enabled: Boolean(organizationId && selectedControlId),
    retry: false,
  });

  const invalidateIsms = () => {
    void queryClient.invalidateQueries({
      queryKey: ["isms", "workspace", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["isms", "control", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "audit", organizationId],
    });
  };

  const createControlMutation = useMutation({
    mutationFn: (payload: ControlInput) => createControl(organizationId, payload, csrfToken),
    onSuccess: (created) => {
      setCreateFormKey((key) => key + 1);
      setSelectedControlId(created.id);
      setActiveTab("controls");
      invalidateIsms();
    },
  });

  const updateControlMutation = useMutation({
    mutationFn: (variables: { controlId: string; payload: ControlUpdateInput }) =>
      updateControl(organizationId, variables.controlId, variables.payload, csrfToken),
    onSuccess: () => {
      invalidateIsms();
    },
  });

  const mappingMutation = useMutation({
    mutationFn: (variables: { controlId: string; requirementId: string; payload: MappingInput }) =>
      upsertMapping(
        organizationId,
        variables.controlId,
        variables.requirementId,
        variables.payload,
        csrfToken,
      ),
    onSuccess: () => {
      setMappingFormKey((key) => key + 1);
      invalidateIsms();
    },
  });

  const assessmentMutation = useMutation({
    mutationFn: (variables: { controlId: string; payload: AssessmentInput }) =>
      createAssessment(organizationId, variables.controlId, variables.payload, csrfToken),
    onSuccess: () => {
      setAssessmentFormKey((key) => key + 1);
      invalidateIsms();
    },
  });

  const soaMutation = useMutation({
    mutationFn: (variables: { requirementId: string; payload: SoAUpdateInput }) =>
      updateSoa(organizationId, variables.requirementId, variables.payload, csrfToken),
    onSuccess: () => {
      invalidateIsms();
    },
  });

  const exportMutation = useMutation({
    mutationFn: () => exportSoaCsv(organizationId),
    onSuccess: (blob) => {
      downloadBlob(blob, "statement-of-applicability.csv");
    },
  });

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    setSelectedControlId(null);
    setSelectedSoaRequirementId(null);
    void queryClient.invalidateQueries({ queryKey: ["isms"] });
  };

  const handleOrganizationChange = (value: string) => {
    setSelectedOrganizationId(value);
    setSelectedControlId(null);
    setSelectedSoaRequirementId(null);
    createControlMutation.reset();
    updateControlMutation.reset();
    mappingMutation.reset();
    assessmentMutation.reset();
    soaMutation.reset();
    exportMutation.reset();
  };

  const frameworks: Framework[] = workspaceQuery.data?.frameworks ?? [];
  const requirements: Requirement[] = workspaceQuery.data?.requirements ?? [];
  const controls = workspaceQuery.data?.controls ?? [];
  const soa = workspaceQuery.data?.soa ?? [];
  const memberships: Membership[] = workspaceQuery.data?.memberships ?? [];
  const activeSoaItem =
    soa.find((item) => item.requirement.id === selectedSoaRequirementId) ?? soa[0] ?? null;
  const detail = detailQuery.data;
  const selectedControl = controls.find((control) => control.id === selectedControlId) ?? null;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 2 · ISMS &amp; Controls</p>
          <h1>ISMS and controls</h1>
          <p className="page-lede">
            Review the framework catalog, manage control ownership and requirement mappings, record
            assessments, and maintain the Statement of Applicability.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="isms-organization">Organization</label>
            <select
              id="isms-organization"
              className="select"
              value={currentOrganization?.id ?? ""}
              disabled={organizations.length === 0}
              onChange={(event) => handleOrganizationChange(event.target.value)}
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
              <p className="field-hint">
                {session.user.email}. Unsafe actions send the session CSRF token.
              </p>
            </div>
          ) : sessionQuery.isPending ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="field-hint" role="status">
                Checking sign-in state...
              </p>
            </div>
          ) : (
            <div className="field">
              <label htmlFor="isms-dev-identity">Development identity</label>
              <select
                id="isms-dev-identity"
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
                Local and test only. Chooses a seeded subject for AUTH_MODE=dev. Ignored in OIDC
                mode.
              </p>
              {unauthenticated ? (
                <p className="field-hint">
                  No OIDC session is active.{" "}
                  <Link className="text-link" to="/login">
                    Sign in through OIDC
                  </Link>
                  , or choose a local development identity when the API runs in dev mode.
                </p>
              ) : null}
            </div>
          )}
        </div>
      </Card>

      {organizationsQuery.isPending ? (
        <div className="admin-section">
          <p className="loading-note" role="status">
            Loading organizations...
          </p>
        </div>
      ) : null}

      {organizationsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert
            title="Organization access failed"
            error={organizationsQuery.error}
            hint="Sign in through OIDC, or choose a local development identity when the API runs in dev mode."
          />
        </div>
      ) : null}

      {organizationsQuery.isSuccess && organizations.length === 0 ? (
        <div className="admin-section">
          <Alert tone="info" title="No active organizations">
            Your account has no active organization memberships. Ask an organization administrator
            for access.
          </Alert>
        </div>
      ) : null}

      {currentOrganization ? (
        <>
          <nav className="admin-tabs" aria-label="ISMS sections">
            {ismsTabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                className={`admin-tab${activeTab === tab.id ? " is-active" : ""}`}
                aria-pressed={activeTab === tab.id}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          {workspaceQuery.isPending ? (
            <div className="admin-section">
              <p className="loading-note" role="status">
                Loading frameworks, controls and SoA entries...
              </p>
            </div>
          ) : null}

          {workspaceQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="ISMS workspace could not be loaded"
                error={workspaceQuery.error}
                hint="This screen needs the framework.read and control.read permissions."
              />
            </div>
          ) : null}

          {workspaceQuery.isSuccess && activeTab === "controls" ? (
            <section className="admin-section" aria-labelledby="controls-heading">
              <div className="admin-section-header">
                <div>
                  <h2 id="controls-heading">Control register</h2>
                  <p>
                    Create controls, assign an owner, map them to catalog requirements and record
                    assessments. Status changes are kept in the audit history.
                  </p>
                </div>
              </div>

              <Card aria-labelledby="create-control-heading">
                <div className="card-header">
                  <div>
                    <p className="card-kicker">New control</p>
                    <h3 id="create-control-heading" className="card-title">
                      Create a control
                    </h3>
                    <p className="card-description">
                      Control codes are stored in upper case and must be unique in the organization.
                    </p>
                  </div>
                </div>
                <div className="card-body">
                  <NewControlForm
                    key={createFormKey}
                    memberships={memberships}
                    isPending={createControlMutation.isPending}
                    error={createControlMutation.isError ? createControlMutation.error : null}
                    onSubmit={(input) => {
                      createControlMutation.reset();
                      createControlMutation.mutate(input);
                    }}
                  />
                </div>
              </Card>

              {controls.length === 0 ? (
                <p className="empty-state">No controls are registered for this organization.</p>
              ) : (
                <div
                  className="table-wrap"
                  role="region"
                  aria-label="Control register table"
                  tabIndex={0}
                >
                  <table className="data-table">
                    <caption className="sr-only">Organization controls</caption>
                    <thead>
                      <tr>
                        <th scope="col">Control</th>
                        <th scope="col">Owner</th>
                        <th scope="col">Status</th>
                        <th scope="col">Mappings</th>
                        <th scope="col">Review date</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {controls.map((control) => {
                        const isSelected = selectedControlId === control.id;
                        return (
                          <tr key={control.id}>
                            <td>
                              <p className="cell-primary">
                                {control.control_code} — {control.title}
                              </p>
                              <p className="cell-subtle">
                                {[control.control_domain, control.control_type]
                                  .filter(Boolean)
                                  .join(" · ") || "No domain or type"}
                              </p>
                            </td>
                            <td>
                              {control.owner ? (
                                <>
                                  <p className="cell-primary">{control.owner.display_name}</p>
                                  <p className="cell-subtle">{control.owner.email}</p>
                                </>
                              ) : (
                                <span className="cell-subtle">Unassigned</span>
                              )}
                            </td>
                            <td>
                              <StatusBadge tone={controlStatusTone(control.implementation_status)}>
                                {controlStatusLabels[control.implementation_status]}
                              </StatusBadge>
                            </td>
                            <td>{control.mapping_count}</td>
                            <td>{control.review_date ?? "Not set"}</td>
                            <td>
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-expanded={isSelected}
                                aria-label={
                                  isSelected
                                    ? `Close control ${control.control_code}`
                                    : `Open control ${control.control_code}`
                                }
                                onClick={() => {
                                  updateControlMutation.reset();
                                  mappingMutation.reset();
                                  assessmentMutation.reset();
                                  setSelectedControlId(isSelected ? null : control.id);
                                }}
                              >
                                {isSelected ? "Close" : "Open"}
                              </Button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {selectedControlId ? (
                <Card aria-labelledby="control-detail-heading">
                  <div className="card-header">
                    <div>
                      <p className="card-kicker">Control detail</p>
                      <h3 id="control-detail-heading" className="card-title">
                        {detail
                          ? `${detail.control_code} — ${detail.title}`
                          : selectedControl
                            ? `${selectedControl.control_code} — ${selectedControl.title}`
                            : "Selected control"}
                      </h3>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => {
                        setSelectedControlId(null);
                        updateControlMutation.reset();
                        mappingMutation.reset();
                        assessmentMutation.reset();
                      }}
                    >
                      Close detail
                    </Button>
                  </div>
                  <div className="card-body">
                    {detailQuery.isPending ? (
                      <p className="loading-note" role="status">
                        Loading control detail...
                      </p>
                    ) : null}

                    {detailQuery.isError ? (
                      <ApiErrorAlert
                        title="Control detail could not be loaded"
                        error={detailQuery.error}
                      />
                    ) : null}

                    {detail && detailQuery.isSuccess ? (
                      <div className="stack">
                        <div>
                          <p className="cell-primary">{detail.description ?? "No description."}</p>
                          <div className="table-actions cell-badges">
                            <StatusBadge tone={controlStatusTone(detail.implementation_status)}>
                              {controlStatusLabels[detail.implementation_status]}
                            </StatusBadge>
                            <span className="role-badge">
                              Owner: {detail.owner?.display_name ?? "Unassigned"}
                            </span>
                            <span className="role-badge">
                              Review: {detail.review_date ?? "Not set"}
                            </span>
                          </div>
                        </div>

                        <section aria-labelledby="edit-control-heading">
                          <h4 id="edit-control-heading" className="card-title">
                            Update control
                          </h4>
                          <ControlEditForm
                            key={`${detail.id}-${detail.updated_at}`}
                            detail={detail}
                            memberships={memberships}
                            isPending={updateControlMutation.isPending}
                            error={
                              updateControlMutation.isError ? updateControlMutation.error : null
                            }
                            onSubmit={(input) => {
                              updateControlMutation.reset();
                              updateControlMutation.mutate({
                                controlId: detail.id,
                                payload: input,
                              });
                            }}
                          />
                        </section>

                        <section aria-labelledby="mappings-heading">
                          <h4 id="mappings-heading" className="card-title">
                            Requirement mappings
                          </h4>
                          {detail.mappings.length === 0 ? (
                            <p className="cell-subtle">
                              This control has no requirement mappings yet.
                            </p>
                          ) : (
                            <div
                              className="table-wrap"
                              role="region"
                              aria-label="Control mappings table"
                              tabIndex={0}
                            >
                              <table className="data-table">
                                <caption className="sr-only">Control requirement mappings</caption>
                                <thead>
                                  <tr>
                                    <th scope="col">Requirement</th>
                                    <th scope="col">Mapping</th>
                                    <th scope="col">Rationale</th>
                                    <th scope="col">Review</th>
                                    <th scope="col">Reviewed by</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {detail.mappings.map((mapping) => (
                                    <tr key={mapping.id}>
                                      <td>
                                        <p className="cell-primary">
                                          {mapping.requirement.requirement_code} —{" "}
                                          {mapping.requirement.title}
                                        </p>
                                        <p className="cell-subtle">
                                          {mapping.requirement.framework_name} (
                                          {mapping.requirement.framework_version})
                                        </p>
                                      </td>
                                      <td>
                                        {mappingTypeLabels[mapping.mapping_type]}
                                        <p className="cell-subtle">
                                          Confidence: {confidenceLabels[mapping.confidence]}
                                        </p>
                                      </td>
                                      <td>{mapping.rationale}</td>
                                      <td>
                                        <StatusBadge tone={reviewTone(mapping.review_status)}>
                                          {reviewStatusLabels[mapping.review_status]}
                                        </StatusBadge>
                                        {mapping.source_reference ? (
                                          <p className="cell-subtle">{mapping.source_reference}</p>
                                        ) : null}
                                      </td>
                                      <td>{mapping.reviewed_by?.display_name ?? "Not reviewed"}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}

                          <MappingForm
                            key={`${detail.id}-${mappingFormKey}`}
                            controlCode={detail.control_code}
                            requirements={requirements}
                            isPending={mappingMutation.isPending}
                            error={mappingMutation.isError ? mappingMutation.error : null}
                            onSubmit={(requirementId, input) => {
                              mappingMutation.reset();
                              mappingMutation.mutate({
                                controlId: detail.id,
                                requirementId,
                                payload: input,
                              });
                            }}
                          />
                        </section>

                        <section aria-labelledby="assessments-heading">
                          <h4 id="assessments-heading" className="card-title">
                            Assessments
                          </h4>
                          {detail.assessments.length === 0 ? (
                            <p className="cell-subtle">No assessments recorded yet.</p>
                          ) : (
                            <div
                              className="table-wrap"
                              role="region"
                              aria-label="Control assessments table"
                              tabIndex={0}
                            >
                              <table className="data-table">
                                <caption className="sr-only">Control assessments</caption>
                                <thead>
                                  <tr>
                                    <th scope="col">Date</th>
                                    <th scope="col">Result</th>
                                    <th scope="col">Scope</th>
                                    <th scope="col">Assessor</th>
                                    <th scope="col">Next review</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {detail.assessments.map((assessment) => (
                                    <tr key={assessment.id}>
                                      <td>{assessment.assessment_date}</td>
                                      <td>
                                        <StatusBadge tone={controlStatusTone(assessment.result)}>
                                          {controlStatusLabels[assessment.result]}
                                        </StatusBadge>
                                      </td>
                                      <td>
                                        {assessment.scope}
                                        {assessment.notes ? (
                                          <p className="cell-subtle">{assessment.notes}</p>
                                        ) : null}
                                      </td>
                                      <td>{assessment.assessor.display_name}</td>
                                      <td>{assessment.next_review_date ?? "Not set"}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}

                          <AssessmentForm
                            key={`${detail.id}-${assessmentFormKey}`}
                            controlCode={detail.control_code}
                            isPending={assessmentMutation.isPending}
                            error={assessmentMutation.isError ? assessmentMutation.error : null}
                            onSubmit={(input) => {
                              assessmentMutation.reset();
                              assessmentMutation.mutate({ controlId: detail.id, payload: input });
                            }}
                          />
                        </section>

                        <section aria-labelledby="history-heading">
                          <h4 id="history-heading" className="card-title">
                            Status history
                          </h4>
                          <div
                            className="table-wrap"
                            role="region"
                            aria-label="Control status history table"
                            tabIndex={0}
                          >
                            <table className="data-table">
                              <caption className="sr-only">Control status history</caption>
                              <thead>
                                <tr>
                                  <th scope="col">Changed at</th>
                                  <th scope="col">From</th>
                                  <th scope="col">To</th>
                                  <th scope="col">Changed by</th>
                                  <th scope="col">Source</th>
                                  <th scope="col">Note</th>
                                </tr>
                              </thead>
                              <tbody>
                                {detail.status_history.map((history) => (
                                  <tr key={history.id}>
                                    <td>{formatTimestamp(history.changed_at)}</td>
                                    <td>
                                      {history.from_status
                                        ? controlStatusLabels[history.from_status]
                                        : "None"}
                                    </td>
                                    <td>{controlStatusLabels[history.to_status]}</td>
                                    <td>{history.changed_by.display_name}</td>
                                    <td>{history.source}</td>
                                    <td>{history.note ?? "No note"}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </section>
                      </div>
                    ) : null}
                  </div>
                </Card>
              ) : null}
            </section>
          ) : null}

          {workspaceQuery.isSuccess && activeTab === "soa" ? (
            <section className="admin-section" aria-labelledby="soa-heading">
              <div className="admin-section-header">
                <div>
                  <h2 id="soa-heading">Statement of Applicability</h2>
                  <p>
                    Record applicability, rationale and approval for each requirement. Export the
                    current SoA as a CSV file.
                  </p>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={exportMutation.isPending || soa.length === 0}
                  onClick={() => {
                    exportMutation.reset();
                    exportMutation.mutate();
                  }}
                >
                  {exportMutation.isPending ? "Exporting..." : "Export SoA CSV"}
                </Button>
              </div>

              {exportMutation.isError ? (
                <ApiErrorAlert title="SoA export failed" error={exportMutation.error} />
              ) : null}

              {soa.length === 0 ? (
                <p className="empty-state">No SoA entries are available for this organization.</p>
              ) : (
                <>
                  <Card aria-labelledby="soa-editor-heading">
                    <div className="card-header">
                      <div>
                        <p className="card-kicker">SoA entry</p>
                        <h3 id="soa-editor-heading" className="card-title">
                          Update SoA entry
                        </h3>
                        <p className="card-description">
                          Approved entries need a rationale. Select a row in the table or use the
                          list below to change the active requirement.
                        </p>
                      </div>
                    </div>
                    <div className="card-body">
                      <div className="field">
                        <label htmlFor="soa-requirement-select">SoA requirement</label>
                        <select
                          id="soa-requirement-select"
                          className="select"
                          value={activeSoaItem?.requirement.id ?? ""}
                          onChange={(event) => {
                            soaMutation.reset();
                            setSelectedSoaRequirementId(event.target.value);
                          }}
                        >
                          {soa.map((item) => (
                            <option key={item.requirement.id} value={item.requirement.id}>
                              {item.requirement.requirement_code} — {item.requirement.title}
                            </option>
                          ))}
                        </select>
                      </div>
                      {activeSoaItem ? (
                        <SoAEditForm
                          key={activeSoaItem.requirement.id}
                          item={activeSoaItem}
                          isPending={soaMutation.isPending}
                          error={soaMutation.isError ? soaMutation.error : null}
                          onSubmit={(input) => {
                            soaMutation.reset();
                            soaMutation.mutate({
                              requirementId: activeSoaItem.requirement.id,
                              payload: input,
                            });
                          }}
                        />
                      ) : null}
                    </div>
                  </Card>

                  <div
                    className="table-wrap"
                    role="region"
                    aria-label="Statement of Applicability table"
                    tabIndex={0}
                  >
                    <table className="data-table">
                      <caption className="sr-only">Statement of Applicability entries</caption>
                      <thead>
                        <tr>
                          <th scope="col">Requirement</th>
                          <th scope="col">Applicability</th>
                          <th scope="col">Rationale</th>
                          <th scope="col">Approval</th>
                          <th scope="col">Approved by</th>
                          <th scope="col">Mapped controls</th>
                          <th scope="col">Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {soa.map((item) => (
                          <tr key={item.requirement.id}>
                            <td>
                              <p className="cell-primary">
                                {item.requirement.requirement_code} — {item.requirement.title}
                              </p>
                              <p className="cell-subtle">
                                {item.requirement.framework_name} (
                                {item.requirement.framework_version})
                              </p>
                            </td>
                            <td>
                              <StatusBadge tone={applicabilityTone(item.applicability)}>
                                {applicabilityLabels[item.applicability]}
                              </StatusBadge>
                            </td>
                            <td>{item.rationale ?? "No rationale"}</td>
                            <td>
                              <StatusBadge tone={approvalTone(item.approval_status)}>
                                {approvalStatusLabels[item.approval_status]}
                              </StatusBadge>
                            </td>
                            <td>{item.approved_by?.display_name ?? "Not approved"}</td>
                            <td>
                              {item.mapped_controls.length === 0 ? (
                                <span className="cell-subtle">No controls</span>
                              ) : (
                                <ul className="role-badges">
                                  {item.mapped_controls.map((control) => (
                                    <li key={control.id} className="code-chip">
                                      {control.control_code}
                                    </li>
                                  ))}
                                </ul>
                              )}
                            </td>
                            <td>
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-label={`Edit SoA ${item.requirement.requirement_code}`}
                                onClick={() => {
                                  soaMutation.reset();
                                  setSelectedSoaRequirementId(item.requirement.id);
                                }}
                              >
                                Edit
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </section>
          ) : null}

          {workspaceQuery.isSuccess && activeTab === "catalog" ? (
            <section className="admin-section" aria-labelledby="catalog-heading">
              <div className="admin-section-header">
                <div>
                  <h2 id="catalog-heading">Framework catalog</h2>
                  <p>
                    Global synthetic framework metadata and requirements available to this
                    organization.
                  </p>
                </div>
              </div>

              {frameworks.length === 0 ? (
                <p className="empty-state">No frameworks are available in the catalog.</p>
              ) : (
                <div
                  className="table-wrap"
                  role="region"
                  aria-label="Framework catalog table"
                  tabIndex={0}
                >
                  <table className="data-table">
                    <caption className="sr-only">Framework catalog</caption>
                    <thead>
                      <tr>
                        <th scope="col">Framework</th>
                        <th scope="col">Publisher</th>
                        <th scope="col">Version</th>
                        <th scope="col">Status</th>
                        <th scope="col">Requirements</th>
                        <th scope="col">License notes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {frameworks.map((framework) => (
                        <tr key={framework.id}>
                          <td>
                            <p className="cell-primary">
                              {framework.code} — {framework.name}
                            </p>
                            <p className="cell-subtle">
                              {[framework.jurisdiction, framework.status]
                                .filter(Boolean)
                                .join(" · ")}
                            </p>
                          </td>
                          <td>{framework.publisher}</td>
                          <td>{framework.version}</td>
                          <td>{framework.status}</td>
                          <td>{framework.requirement_count}</td>
                          <td>{framework.license_notes ?? "Not specified"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {requirements.length === 0 ? (
                <p className="empty-state">No requirements are available in the catalog.</p>
              ) : (
                <div
                  className="table-wrap"
                  role="region"
                  aria-label="Requirement catalog table"
                  tabIndex={0}
                >
                  <table className="data-table">
                    <caption className="sr-only">Catalog requirements</caption>
                    <thead>
                      <tr>
                        <th scope="col">Requirement</th>
                        <th scope="col">Framework</th>
                        <th scope="col">Summary</th>
                        <th scope="col">Source reference</th>
                        <th scope="col">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {requirements.map((requirement) => (
                        <tr key={requirement.id}>
                          <td>
                            <p className="cell-primary">
                              {requirement.requirement_code} — {requirement.title}
                            </p>
                          </td>
                          <td>
                            {requirement.framework_code} ({requirement.framework_version})
                            <p className="cell-subtle">{requirement.framework_name}</p>
                          </td>
                          <td>{requirement.description_or_summary}</td>
                          <td>{requirement.source_reference}</td>
                          <td>{requirement.status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          ) : null}
        </>
      ) : null}
    </>
  );
}
