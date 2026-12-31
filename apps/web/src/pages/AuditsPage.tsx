import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { fetchMemberships, fetchMyPermissions, type Membership } from "../api/administration";
import {
  actionPriorities,
  addAuditControl,
  auditTestResults,
  auditTypes,
  createAudit,
  createAuditTest,
  createFinding,
  createFindingAction,
  decideAuditApproval,
  exportAuditPackage,
  fetchAudit,
  fetchAuditEvidenceOptions,
  fetchAudits,
  findingSeverities,
  removeAuditControl,
  updateAudit,
  updateFinding,
  type ActionInput,
  type ActionPriority,
  type AuditApprovalInput,
  type AuditApprovalStatus,
  type AuditDetail,
  type AuditStatus,
  type AuditTestResult,
  type AuditType,
  type AuditUpdateInput,
  type Finding,
  type FindingSeverity,
  type FindingStatus,
  type FindingUpdateInput,
} from "../api/audits";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import { fetchControls, type Control } from "../api/isms";
import { fetchOrganizations } from "../api/organizations";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";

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

const auditTypeLabels: Record<AuditType, string> = {
  internal: "Internal",
  external: "External",
  supplier: "Supplier",
  certification: "Certification",
};

const auditStatusLabels: Record<AuditStatus, string> = {
  planned: "Planned",
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

const auditApprovalLabels: Record<AuditApprovalStatus, string> = {
  pending: "Pending approval",
  approved: "Approved",
  rejected: "Rejected",
};

function auditApprovalTone(status: AuditApprovalStatus): BadgeTone {
  switch (status) {
    case "approved":
      return "success";
    case "rejected":
      return "warning";
    default:
      return "info";
  }
}

const testResultLabels: Record<AuditTestResult, string> = {
  not_tested: "Not tested",
  pass: "Pass",
  fail: "Fail",
  partial: "Partial",
};

const controlTestStatusLabels = {
  not_tested: "Not tested",
  in_progress: "In progress",
  passed: "Passed",
  failed: "Failed",
  not_applicable: "Not applicable",
} as const;

const findingSeverityLabels: Record<FindingSeverity, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

const findingStatusLabels: Record<FindingStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  ready_for_closure: "Ready for closure",
  closed: "Closed",
};

const actionPriorityLabels: Record<ActionPriority, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

function auditStatusTone(status: AuditStatus): BadgeTone {
  switch (status) {
    case "completed":
      return "success";
    case "in_progress":
      return "info";
    case "cancelled":
      return "warning";
    default:
      return "neutral";
  }
}

function testStatusTone(status: AuditTestResult): BadgeTone {
  switch (status) {
    case "pass":
      return "success";
    case "fail":
      return "warning";
    case "partial":
      return "info";
    default:
      return "neutral";
  }
}

function findingStatusTone(status: FindingStatus): BadgeTone {
  switch (status) {
    case "closed":
      return "success";
    case "ready_for_closure":
      return "info";
    case "in_progress":
      return "info";
    default:
      return "neutral";
  }
}

function severityTone(severity: FindingSeverity): BadgeTone {
  switch (severity) {
    case "critical":
    case "high":
      return "warning";
    case "medium":
      return "info";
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

function activeMembers(memberships: Membership[]): Membership[] {
  return memberships.filter((membership) => membership.status === "active");
}

interface NewAuditFormProps {
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (payload: {
    audit_code: string;
    title: string;
    audit_type: AuditType;
    scope: string;
    criteria: string;
    lead_auditor_membership_id: string;
    planned_start: string;
    planned_end: string;
  }) => void;
}

function NewAuditForm({ memberships, isPending, error, onSubmit }: NewAuditFormProps) {
  const fieldId = useId();
  const members = activeMembers(memberships);
  const [auditCode, setAuditCode] = useState("");
  const [title, setTitle] = useState("");
  const [auditType, setAuditType] = useState<AuditType>("internal");
  const [scope, setScope] = useState("");
  const [criteria, setCriteria] = useState("");
  const [leadAuditorId, setLeadAuditorId] = useState("");
  const [plannedStart, setPlannedStart] = useState("");
  const [plannedEnd, setPlannedEnd] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (
      !auditCode.trim() ||
      !title.trim() ||
      !scope.trim() ||
      !criteria.trim() ||
      !leadAuditorId ||
      !plannedStart ||
      !plannedEnd
    ) {
      return;
    }
    onSubmit({
      audit_code: auditCode.trim(),
      title: title.trim(),
      audit_type: auditType,
      scope: scope.trim(),
      criteria: criteria.trim(),
      lead_auditor_membership_id: leadAuditorId,
      planned_start: plannedStart,
      planned_end: plannedEnd,
    });
  };

  return (
    <form className="form" aria-label="Create audit" onSubmit={handleSubmit}>
      {error ? <ApiErrorAlert title="Audit could not be created" error={error} /> : null}
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-code`}>Audit code</label>
          <input
            id={`${fieldId}-code`}
            className="input"
            value={auditCode}
            maxLength={64}
            required
            onChange={(event) => setAuditCode(event.target.value)}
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
        <div className="field">
          <label htmlFor={`${fieldId}-type`}>Audit type</label>
          <select
            id={`${fieldId}-type`}
            className="select"
            value={auditType}
            onChange={(event) => setAuditType(event.target.value as AuditType)}
          >
            {auditTypes.map((value) => (
              <option key={value} value={value}>
                {auditTypeLabels[value]}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${fieldId}-scope`}>Scope</label>
        <textarea
          id={`${fieldId}-scope`}
          className="input textarea"
          value={scope}
          maxLength={4000}
          required
          onChange={(event) => setScope(event.target.value)}
        />
      </div>
      <div className="field">
        <label htmlFor={`${fieldId}-criteria`}>Criteria</label>
        <textarea
          id={`${fieldId}-criteria`}
          className="input textarea"
          value={criteria}
          maxLength={4000}
          required
          onChange={(event) => setCriteria(event.target.value)}
        />
      </div>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-lead`}>Lead auditor</label>
          <select
            id={`${fieldId}-lead`}
            className="select"
            value={leadAuditorId}
            required
            onChange={(event) => setLeadAuditorId(event.target.value)}
          >
            <option value="">Select a lead auditor</option>
            {members.map((member) => (
              <option key={member.id} value={member.id}>
                {member.display_name} ({member.email})
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-start`}>Planned start</label>
          <input
            id={`${fieldId}-start`}
            className="input"
            type="date"
            value={plannedStart}
            required
            onChange={(event) => setPlannedStart(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-end`}>Planned end</label>
          <input
            id={`${fieldId}-end`}
            className="input"
            type="date"
            value={plannedEnd}
            required
            onChange={(event) => setPlannedEnd(event.target.value)}
          />
        </div>
      </div>
      <div className="form-actions">
        <Button type="submit" disabled={isPending}>
          {isPending ? "Creating..." : "Create audit"}
        </Button>
      </div>
    </form>
  );
}

interface NewFindingFormProps {
  scopeControls: AuditDetail["controls"];
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (payload: {
    finding_code: string;
    control_id: string | null;
    title: string;
    description: string;
    severity: FindingSeverity;
    root_cause: string | null;
    owner_membership_id: string;
    due_date: string;
  }) => void;
}

function NewFindingForm({
  scopeControls,
  memberships,
  isPending,
  error,
  onSubmit,
}: NewFindingFormProps) {
  const fieldId = useId();
  const members = activeMembers(memberships);
  const [findingCode, setFindingCode] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState<FindingSeverity>("medium");
  const [controlId, setControlId] = useState("");
  const [ownerId, setOwnerId] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [rootCause, setRootCause] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!findingCode.trim() || !title.trim() || !description.trim() || !ownerId || !dueDate) {
      return;
    }
    onSubmit({
      finding_code: findingCode.trim(),
      control_id: controlId || null,
      title: title.trim(),
      description: description.trim(),
      severity,
      root_cause: rootCause.trim() || null,
      owner_membership_id: ownerId,
      due_date: dueDate,
    });
  };

  return (
    <form className="form" aria-label="Create finding" onSubmit={handleSubmit}>
      {error ? <ApiErrorAlert title="Finding could not be created" error={error} /> : null}
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-code`}>Finding code</label>
          <input
            id={`${fieldId}-code`}
            className="input"
            value={findingCode}
            maxLength={64}
            required
            onChange={(event) => setFindingCode(event.target.value)}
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
        <div className="field">
          <label htmlFor={`${fieldId}-severity`}>Severity</label>
          <select
            id={`${fieldId}-severity`}
            className="select"
            value={severity}
            onChange={(event) => setSeverity(event.target.value as FindingSeverity)}
          >
            {findingSeverities.map((value) => (
              <option key={value} value={value}>
                {findingSeverityLabels[value]}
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
          required
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-control`}>Control</label>
          <select
            id={`${fieldId}-control`}
            className="select"
            value={controlId}
            onChange={(event) => setControlId(event.target.value)}
          >
            <option value="">No control</option>
            {scopeControls.map((item) => (
              <option key={item.control.id} value={item.control.id}>
                {item.control.control_code} — {item.control.title}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-owner`}>Owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerId}
            required
            onChange={(event) => setOwnerId(event.target.value)}
          >
            <option value="">Select an owner</option>
            {members.map((member) => (
              <option key={member.id} value={member.id}>
                {member.display_name} ({member.email})
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-due`}>Due date</label>
          <input
            id={`${fieldId}-due`}
            className="input"
            type="date"
            value={dueDate}
            required
            onChange={(event) => setDueDate(event.target.value)}
          />
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${fieldId}-root-cause`}>Root cause</label>
        <textarea
          id={`${fieldId}-root-cause`}
          className="input textarea"
          value={rootCause}
          maxLength={4000}
          onChange={(event) => setRootCause(event.target.value)}
        />
      </div>
      <div className="form-actions">
        <Button type="submit" disabled={isPending}>
          {isPending ? "Creating..." : "Create finding"}
        </Button>
      </div>
    </form>
  );
}

interface FindingActionFormProps {
  findingId: string;
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (findingId: string, payload: ActionInput) => void;
}

function FindingActionForm({
  findingId,
  memberships,
  isPending,
  error,
  onSubmit,
}: FindingActionFormProps) {
  const fieldId = useId();
  const members = activeMembers(memberships);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [ownerId, setOwnerId] = useState("");
  const [priority, setPriority] = useState<ActionPriority>("medium");
  const [dueDate, setDueDate] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!title.trim() || !description.trim() || !ownerId || !dueDate) {
      return;
    }
    onSubmit(findingId, {
      title: title.trim(),
      description: description.trim(),
      owner_membership_id: ownerId,
      priority,
      due_date: dueDate,
    });
    setTitle("");
    setDescription("");
    setPriority("medium");
    setDueDate("");
  };

  return (
    <form className="form" aria-label="Create corrective action" onSubmit={handleSubmit}>
      {error ? (
        <ApiErrorAlert title="Corrective action could not be created" error={error} />
      ) : null}
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-title`}>Action title</label>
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
          <label htmlFor={`${fieldId}-owner`}>Action owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerId}
            required
            onChange={(event) => setOwnerId(event.target.value)}
          >
            <option value="">Select an owner</option>
            {members.map((member) => (
              <option key={member.id} value={member.id}>
                {member.display_name} ({member.email})
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-priority`}>Priority</label>
          <select
            id={`${fieldId}-priority`}
            className="select"
            value={priority}
            onChange={(event) => setPriority(event.target.value as ActionPriority)}
          >
            {actionPriorities.map((value) => (
              <option key={value} value={value}>
                {actionPriorityLabels[value]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-due`}>Action due date</label>
          <input
            id={`${fieldId}-due`}
            className="input"
            type="date"
            value={dueDate}
            required
            onChange={(event) => setDueDate(event.target.value)}
          />
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${fieldId}-description`}>Action description</label>
        <textarea
          id={`${fieldId}-description`}
          className="input textarea"
          value={description}
          maxLength={4000}
          required
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>
      <div className="form-actions">
        <Button type="submit" variant="secondary" disabled={isPending}>
          {isPending ? "Creating..." : "Create corrective action"}
        </Button>
      </div>
    </form>
  );
}

interface FindingCardProps {
  finding: Finding;
  canManage: boolean;
  canClose: boolean;
  canManageActions: boolean;
  memberships: Membership[];
  pendingStatus: boolean;
  statusError: unknown;
  pendingAction: boolean;
  actionError: unknown;
  onStatusChange: (findingId: string, payload: FindingUpdateInput) => void;
  onCreateAction: (findingId: string, payload: ActionInput) => void;
}

function FindingCard({
  finding,
  canManage,
  canClose,
  canManageActions,
  memberships,
  pendingStatus,
  statusError,
  pendingAction,
  actionError,
  onStatusChange,
  onCreateAction,
}: FindingCardProps) {
  const noteId = useId();
  const [closureNote, setClosureNote] = useState("");

  return (
    <Card aria-labelledby={`finding-${finding.id}-heading`}>
      <div className="card-header">
        <div>
          <p className="card-kicker">
            {finding.finding_code}
            {finding.control ? ` · ${finding.control.control_code}` : ""}
          </p>
          <h4 id={`finding-${finding.id}-heading`} className="card-title">
            {finding.title}
          </h4>
          <p className="card-description">
            Owner: {finding.owner.display_name} · Due: {formatDate(finding.due_date)} · Actions:{" "}
            {finding.open_action_count} open of {finding.action_count}
          </p>
        </div>
        <div>
          <StatusBadge tone={severityTone(finding.severity)}>
            {findingSeverityLabels[finding.severity]}
          </StatusBadge>{" "}
          <StatusBadge tone={findingStatusTone(finding.status)}>
            {findingStatusLabels[finding.status]}
          </StatusBadge>
        </div>
      </div>
      <div className="card-body">
        <p>{finding.description}</p>
        {finding.root_cause ? <p className="field-hint">Root cause: {finding.root_cause}</p> : null}
        {finding.closed_at ? (
          <p className="field-hint">
            Closed by {finding.closed_by?.display_name ?? "a reviewer"} on{" "}
            {formatDateTime(finding.closed_at)}
            {finding.closure_notes ? ` — ${finding.closure_notes}` : ""}
          </p>
        ) : null}

        {statusError ? (
          <ApiErrorAlert title="Finding could not be updated" error={statusError} />
        ) : null}

        {canManage && finding.status === "open" ? (
          <div className="form-actions">
            <Button
              size="sm"
              variant="secondary"
              disabled={pendingStatus}
              onClick={() => onStatusChange(finding.id, { status: "in_progress" })}
            >
              Start progress
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={pendingStatus}
              onClick={() => onStatusChange(finding.id, { status: "ready_for_closure" })}
            >
              Ready for closure
            </Button>
          </div>
        ) : null}

        {canManage && finding.status === "in_progress" ? (
          <div className="form-actions">
            <Button
              size="sm"
              variant="secondary"
              disabled={pendingStatus}
              onClick={() => onStatusChange(finding.id, { status: "ready_for_closure" })}
            >
              Ready for closure
            </Button>
          </div>
        ) : null}

        {canManage && finding.status === "ready_for_closure" ? (
          <div className="field">
            <Button
              size="sm"
              variant="secondary"
              disabled={pendingStatus}
              onClick={() => onStatusChange(finding.id, { status: "in_progress" })}
            >
              Return to in progress
            </Button>
            <label htmlFor={noteId}>Closure note</label>
            <textarea
              id={noteId}
              className="input textarea"
              value={closureNote}
              maxLength={4000}
              onChange={(event) => setClosureNote(event.target.value)}
            />
            <p className="field-hint">
              Closing a finding needs the finding.close permission and a closure note. All
              corrective actions must be completed or cancelled first.
            </p>
            <div className="form-actions">
              <Button
                size="sm"
                disabled={pendingStatus || !canClose || !closureNote.trim()}
                onClick={() =>
                  onStatusChange(finding.id, {
                    status: "closed",
                    closure_notes: closureNote.trim(),
                  })
                }
              >
                Close finding
              </Button>
            </div>
          </div>
        ) : null}

        {finding.status === "closed" && canClose ? (
          <div className="form-actions">
            <Button
              size="sm"
              variant="secondary"
              disabled={pendingStatus}
              onClick={() => onStatusChange(finding.id, { status: "open" })}
            >
              Reopen finding
            </Button>
          </div>
        ) : null}

        {canManageActions && finding.status !== "closed" ? (
          <FindingActionForm
            key={`${finding.id}-${finding.action_count}`}
            findingId={finding.id}
            memberships={memberships}
            isPending={pendingAction}
            error={actionError}
            onSubmit={onCreateAction}
          />
        ) : null}
      </div>
    </Card>
  );
}

interface AuditDetailPanelProps {
  audit: AuditDetail;
  controls: Control[];
  memberships: Membership[];
  evidenceOptions: { id: string; title: string; status: string }[];
  canManage: boolean;
  canClose: boolean;
  canManageActions: boolean;
  updatePending: boolean;
  updateError: unknown;
  addControlPending: boolean;
  addControlError: unknown;
  removeControlPending: boolean;
  removeControlError: unknown;
  testPending: boolean;
  testError: unknown;
  findingPending: boolean;
  findingError: unknown;
  findingStatusPending: boolean;
  findingStatusError: unknown;
  findingActionPending: boolean;
  findingActionError: unknown;
  approvalPending: boolean;
  approvalError: unknown;
  canExport: boolean;
  exportPending: boolean;
  exportError: unknown;
  onExportPackage: () => void;
  onResubmitPlan: () => void;
  onApprovalDecision: (payload: AuditApprovalInput) => void;
  onStatusChange: (status: AuditStatus) => void;
  onAddControl: (controlId: string) => void;
  onRemoveControl: (controlId: string) => void;
  onRecordTest: (payload: {
    control_id: string;
    test_objective: string;
    test_procedure: string;
    result: AuditTestResult;
    notes: string | null;
    evidence_id: string | null;
  }) => void;
  onCreateFinding: (payload: {
    finding_code: string;
    control_id: string | null;
    title: string;
    description: string;
    severity: FindingSeverity;
    root_cause: string | null;
    owner_membership_id: string;
    due_date: string;
  }) => void;
  onFindingStatusChange: (findingId: string, payload: FindingUpdateInput) => void;
  onCreateFindingAction: (findingId: string, payload: ActionInput) => void;
}

function AuditDetailPanel({
  audit,
  controls,
  memberships,
  evidenceOptions,
  canManage,
  canClose,
  canManageActions,
  updatePending,
  updateError,
  addControlPending,
  addControlError,
  removeControlPending,
  removeControlError,
  testPending,
  testError,
  findingPending,
  findingError,
  findingStatusPending,
  findingStatusError,
  findingActionPending,
  findingActionError,
  approvalPending,
  approvalError,
  canExport,
  exportPending,
  exportError,
  onExportPackage,
  onResubmitPlan,
  onApprovalDecision,
  onStatusChange,
  onAddControl,
  onRemoveControl,
  onRecordTest,
  onCreateFinding,
  onFindingStatusChange,
  onCreateFindingAction,
}: AuditDetailPanelProps) {
  const controlSelectId = useId();
  const testFieldId = useId();
  const [selectedControlId, setSelectedControlId] = useState("");
  const [testControlId, setTestControlId] = useState("");
  const [testObjective, setTestObjective] = useState("");
  const [testProcedure, setTestProcedure] = useState("");
  const [testResult, setTestResult] = useState<AuditTestResult>("not_tested");
  const [testEvidenceId, setTestEvidenceId] = useState("");
  const [testNotes, setTestNotes] = useState("");
  const [approvalNote, setApprovalNote] = useState("");
  const approvalNoteId = useId();
  const [formKey, setFormKey] = useState(0);

  const scopeControlIds = new Set(audit.controls.map((item) => item.control.id));
  const availableControls = controls.filter((control) => !scopeControlIds.has(control.id));

  const handleRecordTest = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!testControlId || !testObjective.trim() || !testProcedure.trim()) {
      return;
    }
    onRecordTest({
      control_id: testControlId,
      test_objective: testObjective.trim(),
      test_procedure: testProcedure.trim(),
      result: testResult,
      notes: testNotes.trim() || null,
      evidence_id: testEvidenceId || null,
    });
    setTestObjective("");
    setTestProcedure("");
    setTestResult("not_tested");
    setTestEvidenceId("");
    setTestNotes("");
    setFormKey((key) => key + 1);
  };

  return (
    <section className="admin-section" aria-labelledby="audit-detail-heading">
      <div className="admin-section-header">
        <div>
          <p className="card-kicker">
            {audit.audit_code} · {auditTypeLabels[audit.audit_type]}
          </p>
          <h2 id="audit-detail-heading">
            {audit.audit_code} — {audit.title}
          </h2>
          <p>
            Lead auditor: {audit.lead_auditor.display_name} · Planned{" "}
            {formatDate(audit.planned_start)} to {formatDate(audit.planned_end)}
          </p>
        </div>
        <div className="form-actions">
          {canExport ? (
            <Button
              size="sm"
              variant="secondary"
              type="button"
              disabled={exportPending}
              onClick={onExportPackage}
            >
              {exportPending ? "Preparing package..." : "Download audit package (ZIP)"}
            </Button>
          ) : null}
          <StatusBadge tone={auditStatusTone(audit.status)}>
            {auditStatusLabels[audit.status]}
          </StatusBadge>
        </div>
      </div>

      <Card>
        <div className="card-body">
          <p>
            <strong>Scope:</strong> {audit.scope}
          </p>
          <p>
            <strong>Criteria:</strong> {audit.criteria}
          </p>
          <p>
            <strong>Plan approval:</strong>{" "}
            <StatusBadge tone={auditApprovalTone(audit.approval_status)}>
              {auditApprovalLabels[audit.approval_status]}
            </StatusBadge>
            {audit.approved_by && audit.approved_at
              ? ` by ${audit.approved_by.display_name} on ${formatDate(audit.approved_at.slice(0, 10))}`
              : null}
          </p>
          {audit.approval_note ? (
            <p>
              <strong>Approval note:</strong> {audit.approval_note}
            </p>
          ) : null}
          {updateError ? (
            <ApiErrorAlert title="Audit could not be updated" error={updateError} />
          ) : null}
          {approvalError ? (
            <ApiErrorAlert title="Audit approval was not saved" error={approvalError} />
          ) : null}
          {exportError ? (
            <ApiErrorAlert title="Audit package could not be downloaded" error={exportError} />
          ) : null}
          {canManage && audit.status === "planned" && audit.approval_status === "pending" ? (
            <form
              className="form-stack"
              aria-label="Audit plan approval"
              onSubmit={(event) => {
                event.preventDefault();
                onApprovalDecision({
                  decision: "approved",
                  note: approvalNote.trim() || null,
                });
              }}
            >
              <div className="field">
                <label htmlFor={approvalNoteId}>Approval note</label>
                <textarea
                  id={approvalNoteId}
                  className="input"
                  rows={2}
                  maxLength={4000}
                  value={approvalNote}
                  onChange={(event) => setApprovalNote(event.target.value)}
                  aria-describedby={`${approvalNoteId}-hint`}
                />
                <p id={`${approvalNoteId}-hint`} className="field-hint">
                  A note is required to reject the plan. The lead auditor cannot decide their own
                  plan.
                </p>
              </div>
              <div className="form-actions">
                <Button size="sm" type="submit" disabled={approvalPending}>
                  Approve plan
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  type="button"
                  disabled={approvalPending || approvalNote.trim() === ""}
                  onClick={() =>
                    onApprovalDecision({
                      decision: "rejected",
                      note: approvalNote.trim(),
                    })
                  }
                >
                  Reject plan
                </Button>
              </div>
            </form>
          ) : null}
          {canManage && audit.status === "planned" && audit.approval_status === "rejected" ? (
            <div className="form-actions">
              <Button
                size="sm"
                variant="secondary"
                disabled={updatePending}
                onClick={onResubmitPlan}
              >
                Resubmit plan
              </Button>
            </div>
          ) : null}
          {canManage && (audit.status === "planned" || audit.status === "in_progress") ? (
            <div className="form-actions">
              {audit.status === "planned" ? (
                <>
                  <Button
                    size="sm"
                    disabled={updatePending || audit.approval_status !== "approved"}
                    onClick={() => onStatusChange("in_progress")}
                  >
                    Start audit
                  </Button>
                  {audit.approval_status !== "approved" ? (
                    <p className="field-hint">
                      The audit plan must be approved before the audit can start.
                    </p>
                  ) : null}
                </>
              ) : (
                <Button
                  size="sm"
                  disabled={updatePending}
                  onClick={() => onStatusChange("completed")}
                >
                  Complete audit
                </Button>
              )}
              <Button
                size="sm"
                variant="secondary"
                disabled={updatePending}
                onClick={() => onStatusChange("cancelled")}
              >
                Cancel audit
              </Button>
            </div>
          ) : null}
        </div>
      </Card>

      <h3>Scope controls</h3>
      {removeControlError ? (
        <ApiErrorAlert title="Control could not be removed" error={removeControlError} />
      ) : null}
      {audit.controls.length === 0 ? (
        <p className="empty-note">No controls are in the audit scope yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table" aria-label="Audit scope controls">
            <thead>
              <tr>
                <th scope="col">Control</th>
                <th scope="col">Title</th>
                <th scope="col">Test status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {audit.controls.map((item) => (
                <tr key={item.id}>
                  <td className="cell-primary">{item.control.control_code}</td>
                  <td>{item.control.title}</td>
                  <td>
                    <StatusBadge
                      tone={
                        item.test_status === "passed"
                          ? "success"
                          : item.test_status === "failed"
                            ? "warning"
                            : item.test_status === "in_progress"
                              ? "info"
                              : "neutral"
                      }
                    >
                      {controlTestStatusLabels[item.test_status]}
                    </StatusBadge>
                  </td>
                  <td>
                    {canManage && audit.status === "planned" ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={removeControlPending}
                        onClick={() => onRemoveControl(item.control.id)}
                      >
                        Remove {item.control.control_code}
                      </Button>
                    ) : (
                      <span className="cell-subtle">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canManage && (audit.status === "planned" || audit.status === "in_progress") ? (
        <div className="card-body">
          {addControlError ? (
            <ApiErrorAlert title="Control could not be added" error={addControlError} />
          ) : null}
          <form
            className="form"
            aria-label="Add control to audit"
            onSubmit={(event) => {
              event.preventDefault();
              if (!selectedControlId) {
                return;
              }
              onAddControl(selectedControlId);
              setSelectedControlId("");
            }}
          >
            <div className="field">
              <label htmlFor={controlSelectId}>Add control</label>
              <select
                id={controlSelectId}
                className="select"
                value={selectedControlId}
                onChange={(event) => setSelectedControlId(event.target.value)}
              >
                <option value="">Select a control</option>
                {availableControls.map((control) => (
                  <option key={control.id} value={control.id}>
                    {control.control_code} — {control.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-actions">
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                disabled={addControlPending || !selectedControlId}
              >
                {addControlPending ? "Adding..." : "Add control"}
              </Button>
            </div>
          </form>
        </div>
      ) : null}

      <h3>Audit tests</h3>
      {audit.tests.length === 0 ? (
        <p className="empty-note">No tests have been recorded for this audit.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table" aria-label="Audit tests">
            <thead>
              <tr>
                <th scope="col">Control</th>
                <th scope="col">Objective and procedure</th>
                <th scope="col">Result</th>
                <th scope="col">Tester</th>
                <th scope="col">Evidence</th>
              </tr>
            </thead>
            <tbody>
              {audit.tests.map((test) => (
                <tr key={test.id}>
                  <td className="cell-primary">{test.control.control_code}</td>
                  <td>
                    <span className="cell-primary">{test.test_objective}</span>
                    <br />
                    <span className="cell-subtle">{test.test_procedure}</span>
                    {test.notes ? <div className="cell-subtle">{test.notes}</div> : null}
                  </td>
                  <td>
                    <StatusBadge tone={testStatusTone(test.result)}>
                      {testResultLabels[test.result]}
                    </StatusBadge>
                  </td>
                  <td>
                    {test.tested_by ? test.tested_by.display_name : "—"}
                    {test.tested_at ? (
                      <div className="cell-subtle">{formatDateTime(test.tested_at)}</div>
                    ) : null}
                  </td>
                  <td>{test.evidence ? test.evidence.title : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canManage && audit.status === "in_progress" ? (
        <Card>
          <div className="card-body">
            <h3>Record test</h3>
            {testError ? (
              <ApiErrorAlert title="Test could not be recorded" error={testError} />
            ) : null}
            <form
              key={formKey}
              className="form"
              aria-label="Record audit test"
              onSubmit={handleRecordTest}
            >
              <div className="form-row">
                <div className="field">
                  <label htmlFor={`${testFieldId}-control`}>Scope control</label>
                  <select
                    id={`${testFieldId}-control`}
                    className="select"
                    value={testControlId}
                    required
                    onChange={(event) => setTestControlId(event.target.value)}
                  >
                    <option value="">Select a control</option>
                    {audit.controls.map((item) => (
                      <option key={item.control.id} value={item.control.id}>
                        {item.control.control_code} — {item.control.title}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor={`${testFieldId}-result`}>Result</label>
                  <select
                    id={`${testFieldId}-result`}
                    className="select"
                    value={testResult}
                    onChange={(event) => setTestResult(event.target.value as AuditTestResult)}
                  >
                    {auditTestResults.map((value) => (
                      <option key={value} value={value}>
                        {testResultLabels[value]}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor={`${testFieldId}-evidence`}>Evidence</label>
                  <select
                    id={`${testFieldId}-evidence`}
                    className="select"
                    value={testEvidenceId}
                    onChange={(event) => setTestEvidenceId(event.target.value)}
                  >
                    <option value="">No evidence</option>
                    {evidenceOptions.map((evidence) => (
                      <option key={evidence.id} value={evidence.id}>
                        {evidence.title}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="field">
                <label htmlFor={`${testFieldId}-objective`}>Test objective</label>
                <textarea
                  id={`${testFieldId}-objective`}
                  className="input textarea"
                  value={testObjective}
                  maxLength={4000}
                  required
                  onChange={(event) => setTestObjective(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor={`${testFieldId}-procedure`}>Test procedure</label>
                <textarea
                  id={`${testFieldId}-procedure`}
                  className="input textarea"
                  value={testProcedure}
                  maxLength={4000}
                  required
                  onChange={(event) => setTestProcedure(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor={`${testFieldId}-notes`}>Test notes</label>
                <textarea
                  id={`${testFieldId}-notes`}
                  className="input textarea"
                  value={testNotes}
                  maxLength={4000}
                  onChange={(event) => setTestNotes(event.target.value)}
                />
              </div>
              <div className="form-actions">
                <Button type="submit" disabled={testPending}>
                  {testPending ? "Recording..." : "Record test"}
                </Button>
              </div>
            </form>
          </div>
        </Card>
      ) : null}

      <h3>Findings</h3>
      {audit.findings.length === 0 ? (
        <p className="empty-note">No findings have been recorded for this audit.</p>
      ) : (
        audit.findings.map((finding) => (
          <FindingCard
            key={finding.id}
            finding={finding}
            canManage={canManage}
            canClose={canClose}
            canManageActions={canManageActions}
            memberships={memberships}
            pendingStatus={findingStatusPending}
            statusError={findingStatusError}
            pendingAction={findingActionPending}
            actionError={findingActionError}
            onStatusChange={onFindingStatusChange}
            onCreateAction={onCreateFindingAction}
          />
        ))
      )}

      {canManage && (audit.status === "planned" || audit.status === "in_progress") ? (
        <Card>
          <div className="card-body">
            <h3>Create finding</h3>
            <NewFindingForm
              key={`finding-form-${audit.finding_count}`}
              scopeControls={audit.controls}
              memberships={memberships}
              isPending={findingPending}
              error={findingError}
              onSubmit={onCreateFinding}
            />
          </div>
        </Card>
      ) : null}
    </section>
  );
}

export function AuditsPage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [selectedAuditId, setSelectedAuditId] = useState<string | null>(null);
  const [createFormKey, setCreateFormKey] = useState(0);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["audits", "organizations", identity],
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
    queryKey: ["audits", "permissions", organizationId],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];
  const canRead = permissions.includes("audit_program.read");
  const canExport = canRead && permissions.includes("report.export");
  const canManage = permissions.includes("audit_program.manage");
  const canClose = permissions.includes("finding.close");
  const canManageActions =
    permissions.includes("action.manage") && permissions.includes("audit_program.manage");

  const workspaceQuery = useQuery({
    queryKey: ["audits", "workspace", organizationId],
    queryFn: async () => {
      const audits = await fetchAudits(organizationId);
      let controls: Control[] = [];
      try {
        controls = await fetchControls(organizationId);
      } catch {
        // Control options only fill scope selectors.
      }
      let memberships: Membership[] = [];
      try {
        memberships = await fetchMemberships(organizationId);
      } catch {
        // Membership options only fill owner selectors.
      }
      let evidenceOptions: { id: string; title: string; status: string }[] = [];
      try {
        evidenceOptions = await fetchAuditEvidenceOptions(organizationId);
      } catch {
        // Evidence options only fill the test evidence selector.
      }
      return { audits, controls, memberships, evidenceOptions };
    },
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });

  const detailQuery = useQuery({
    queryKey: ["audits", "detail", organizationId, selectedAuditId],
    queryFn: () => fetchAudit(organizationId, selectedAuditId ?? ""),
    enabled: Boolean(organizationId && selectedAuditId && canRead),
    retry: false,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["audits", "workspace", organizationId] });
    void queryClient.invalidateQueries({ queryKey: ["audits", "detail", organizationId] });
    void queryClient.invalidateQueries({ queryKey: ["actions", "list", organizationId] });
  };

  const createAuditMutation = useMutation({
    mutationFn: (payload: Parameters<typeof createAudit>[1]) =>
      createAudit(organizationId, payload, csrfToken),
    onSuccess: (created) => {
      setSelectedAuditId(created.id);
      setCreateFormKey((key) => key + 1);
      invalidate();
    },
  });

  const updateAuditMutation = useMutation({
    mutationFn: (variables: { auditId: string; payload: AuditUpdateInput }) =>
      updateAudit(organizationId, variables.auditId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });

  const decideApprovalMutation = useMutation({
    mutationFn: (variables: { auditId: string; payload: AuditApprovalInput }) =>
      decideAuditApproval(organizationId, variables.auditId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });

  const addControlMutation = useMutation({
    mutationFn: (variables: { auditId: string; controlId: string }) =>
      addAuditControl(organizationId, variables.auditId, variables.controlId, csrfToken),
    onSuccess: invalidate,
  });

  const removeControlMutation = useMutation({
    mutationFn: (variables: { auditId: string; controlId: string }) =>
      removeAuditControl(organizationId, variables.auditId, variables.controlId, csrfToken),
    onSuccess: invalidate,
  });

  const createTestMutation = useMutation({
    mutationFn: (variables: { auditId: string; payload: Parameters<typeof createAuditTest>[2] }) =>
      createAuditTest(organizationId, variables.auditId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });

  const createFindingMutation = useMutation({
    mutationFn: (variables: { auditId: string; payload: Parameters<typeof createFinding>[2] }) =>
      createFinding(organizationId, variables.auditId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });

  const updateFindingMutation = useMutation({
    mutationFn: (variables: { findingId: string; payload: FindingUpdateInput }) =>
      updateFinding(organizationId, variables.findingId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });

  const exportPackageMutation = useMutation({
    mutationFn: (variables: { auditId: string; auditCode: string }) =>
      exportAuditPackage(organizationId, variables.auditId),
    onSuccess: (blob, variables) => {
      downloadBlob(blob, `grc-nexus-audit-${variables.auditCode}-package-synthetic-demo.zip`);
    },
  });

  const createFindingActionMutation = useMutation({
    mutationFn: (variables: { findingId: string; payload: ActionInput }) =>
      createFindingAction(organizationId, variables.findingId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    setSelectedAuditId(null);
    void queryClient.invalidateQueries({ queryKey: ["audits"] });
  };

  const audits = workspaceQuery.data?.audits ?? [];
  const controls = workspaceQuery.data?.controls ?? [];
  const memberships = workspaceQuery.data?.memberships ?? [];
  const evidenceOptions = workspaceQuery.data?.evidenceOptions ?? [];
  const selectedAudit = detailQuery.data ?? null;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 5 · Audit &amp; action management</p>
          <h1>Audit program</h1>
          <p className="page-lede">
            Plan audits, test selected controls with evidence references, record findings and track
            corrective actions. Audit records are visible only inside their organization.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Alert tone="info" title="Audit and finding lifecycle" className="mt-6">
        Audit tests can reference evidence metadata. Findings need a closure review and a closure
        note, and all corrective actions must be completed or cancelled before a finding closes. Use
        synthetic data only in this build.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="audits-organization">Organization</label>
            <select
              id="audits-organization"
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
              <label htmlFor="audits-dev-identity">Development identity</label>
              <select
                id="audits-dev-identity"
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
              Loading audit permissions...
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Audit permissions could not be loaded"
                error={permissionsQuery.error}
              />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canRead ? (
            <div className="admin-section">
              <Alert tone="info" title="Audit program access required">
                This screen needs the audit_program.read permission. Ask an organization
                administrator for access. Corrective action owners can use the{" "}
                <Link className="text-link" to="/actions">
                  Action center
                </Link>
                .
              </Alert>
            </div>
          ) : null}

          {canRead ? (
            <>
              {canManage ? (
                <section className="admin-section" aria-labelledby="create-audit-heading">
                  <div className="admin-section-header">
                    <div>
                      <h2 id="create-audit-heading">Plan an audit</h2>
                      <p>Create the audit record, then add scope controls and record tests.</p>
                    </div>
                  </div>
                  <Card>
                    <div className="card-body">
                      <NewAuditForm
                        key={createFormKey}
                        memberships={memberships}
                        isPending={createAuditMutation.isPending}
                        error={createAuditMutation.error}
                        onSubmit={(payload) => createAuditMutation.mutate(payload)}
                      />
                    </div>
                  </Card>
                </section>
              ) : null}

              {workspaceQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading audits...
                </p>
              ) : null}
              {workspaceQuery.isError ? (
                <div className="admin-section">
                  <ApiErrorAlert title="Audits could not be loaded" error={workspaceQuery.error} />
                </div>
              ) : null}
              {workspaceQuery.isSuccess && audits.length === 0 ? (
                <p className="empty-note">No audits have been planned yet.</p>
              ) : null}

              {audits.length > 0 ? (
                <section className="admin-section" aria-labelledby="audit-register-heading">
                  <div className="admin-section-header">
                    <div>
                      <h2 id="audit-register-heading">Audit register</h2>
                      <p>Select an audit to view scope controls, tests and findings.</p>
                    </div>
                  </div>
                  <div className="table-wrap">
                    <table className="data-table" aria-label="Audit register table">
                      <thead>
                        <tr>
                          <th scope="col">Audit</th>
                          <th scope="col">Type</th>
                          <th scope="col">Status</th>
                          <th scope="col">Planned dates</th>
                          <th scope="col">Lead auditor</th>
                          <th scope="col">Scope · Tests · Open findings</th>
                          <th scope="col">Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {audits.map((audit) => (
                          <tr key={audit.id}>
                            <td>
                              <span className="cell-primary">{audit.audit_code}</span>
                              <div className="cell-subtle">{audit.title}</div>
                            </td>
                            <td>{auditTypeLabels[audit.audit_type]}</td>
                            <td>
                              <StatusBadge tone={auditStatusTone(audit.status)}>
                                {auditStatusLabels[audit.status]}
                              </StatusBadge>
                              <div className="cell-subtle">
                                {auditApprovalLabels[audit.approval_status]}
                              </div>
                            </td>
                            <td>
                              {formatDate(audit.planned_start)} – {formatDate(audit.planned_end)}
                            </td>
                            <td>{audit.lead_auditor.display_name}</td>
                            <td>
                              {audit.control_count} · {audit.test_count} ·{" "}
                              {audit.open_finding_count}
                            </td>
                            <td>
                              <Button
                                size="sm"
                                variant={selectedAuditId === audit.id ? "primary" : "secondary"}
                                onClick={() => setSelectedAuditId(audit.id)}
                              >
                                Open audit {audit.audit_code}
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              ) : null}

              {selectedAuditId && detailQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading audit detail...
                </p>
              ) : null}
              {selectedAuditId && detailQuery.isError ? (
                <div className="admin-section">
                  <ApiErrorAlert
                    title="Audit detail could not be loaded"
                    error={detailQuery.error}
                  />
                </div>
              ) : null}
              {selectedAudit ? (
                <AuditDetailPanel
                  key={`${selectedAudit.id}-${selectedAudit.updated_at}`}
                  audit={selectedAudit}
                  controls={controls}
                  memberships={memberships}
                  evidenceOptions={evidenceOptions}
                  canManage={canManage}
                  canClose={canClose}
                  canManageActions={canManageActions}
                  updatePending={updateAuditMutation.isPending}
                  updateError={updateAuditMutation.error}
                  addControlPending={addControlMutation.isPending}
                  addControlError={addControlMutation.error}
                  removeControlPending={removeControlMutation.isPending}
                  removeControlError={removeControlMutation.error}
                  testPending={createTestMutation.isPending}
                  testError={createTestMutation.error}
                  findingPending={createFindingMutation.isPending}
                  findingError={createFindingMutation.error}
                  findingStatusPending={updateFindingMutation.isPending}
                  findingStatusError={updateFindingMutation.error}
                  findingActionPending={createFindingActionMutation.isPending}
                  findingActionError={createFindingActionMutation.error}
                  approvalPending={decideApprovalMutation.isPending}
                  approvalError={decideApprovalMutation.error}
                  canExport={canExport}
                  exportPending={exportPackageMutation.isPending}
                  exportError={exportPackageMutation.error}
                  onExportPackage={() =>
                    exportPackageMutation.mutate({
                      auditId: selectedAudit.id,
                      auditCode: selectedAudit.audit_code,
                    })
                  }
                  onResubmitPlan={() =>
                    updateAuditMutation.mutate({
                      auditId: selectedAudit.id,
                      payload: { resubmit_plan: true },
                    })
                  }
                  onApprovalDecision={(payload) =>
                    decideApprovalMutation.mutate({ auditId: selectedAudit.id, payload })
                  }
                  onStatusChange={(status) =>
                    updateAuditMutation.mutate({
                      auditId: selectedAudit.id,
                      payload: { status },
                    })
                  }
                  onAddControl={(controlId) =>
                    addControlMutation.mutate({ auditId: selectedAudit.id, controlId })
                  }
                  onRemoveControl={(controlId) =>
                    removeControlMutation.mutate({ auditId: selectedAudit.id, controlId })
                  }
                  onRecordTest={(payload) =>
                    createTestMutation.mutate({ auditId: selectedAudit.id, payload })
                  }
                  onCreateFinding={(payload) =>
                    createFindingMutation.mutate({ auditId: selectedAudit.id, payload })
                  }
                  onFindingStatusChange={(findingId, payload) =>
                    updateFindingMutation.mutate({ findingId, payload })
                  }
                  onCreateFindingAction={(findingId, payload) =>
                    createFindingActionMutation.mutate({ findingId, payload })
                  }
                />
              ) : null}
              {!selectedAuditId && audits.length > 0 ? (
                <p className="empty-note">Select an audit from the register to see its details.</p>
              ) : null}
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
