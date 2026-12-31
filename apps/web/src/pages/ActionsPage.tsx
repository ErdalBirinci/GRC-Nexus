import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { fetchMemberships, fetchMyPermissions, type Membership } from "../api/administration";
import {
  actionPriorities,
  actionStatuses,
  addActionComment,
  createAction,
  decideActionClosure,
  fetchActions,
  fetchAuditEvidenceOptions,
  linkActionEvidence,
  unlinkActionEvidence,
  updateAction,
  type ActionClosureApprovalInput,
  type ActionInput,
  type ActionItem,
  type ActionPriority,
  type ActionStatus,
  type ActionUpdateInput,
  type DueState,
  type EvidenceRef,
} from "../api/audits";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import { fetchOrganizations } from "../api/organizations";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";
type ActionFilter = "all" | "overdue" | "due_soon" | "open" | "completed";

const filterLabels: Record<ActionFilter, string> = {
  all: "All",
  overdue: "Overdue",
  due_soon: "Due soon",
  open: "Open",
  completed: "Completed",
};

const priorityLabels: Record<ActionPriority, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

const actionStatusLabels: Record<ActionStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  blocked: "Blocked",
  pending_approval: "Pending approval",
  completed: "Completed",
  cancelled: "Cancelled",
};

// Completion goes through the closure approval endpoint, not the status selector.
const selectableActionStatuses = actionStatuses.filter((value) => value !== "completed");

const dueStateLabels: Record<DueState, string> = {
  not_set: "No due date",
  scheduled: "Scheduled",
  due_soon: "Due soon",
  overdue: "Overdue",
  not_applicable: "Closed",
};

function actionStatusTone(status: ActionStatus): BadgeTone {
  switch (status) {
    case "completed":
      return "success";
    case "in_progress":
      return "info";
    case "pending_approval":
      return "info";
    case "blocked":
    case "cancelled":
      return "warning";
    default:
      return "neutral";
  }
}

function priorityTone(priority: ActionPriority): BadgeTone {
  switch (priority) {
    case "critical":
    case "high":
      return "warning";
    case "medium":
      return "info";
    default:
      return "neutral";
  }
}

function dueStateTone(dueState: DueState): BadgeTone {
  switch (dueState) {
    case "overdue":
      return "warning";
    case "due_soon":
      return "info";
    case "not_applicable":
      return "success";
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

function matchesFilter(action: ActionItem, filter: ActionFilter): boolean {
  switch (filter) {
    case "overdue":
      return action.due_state === "overdue";
    case "due_soon":
      return action.due_state === "due_soon";
    case "open":
      return action.status !== "completed" && action.status !== "cancelled";
    case "completed":
      return action.status === "completed";
    default:
      return true;
  }
}

interface NewActionFormProps {
  memberships: Membership[];
  canManageDetails: boolean;
  selfMembershipId: string;
  isPending: boolean;
  error: unknown;
  onSubmit: (payload: ActionInput) => void;
}

function NewActionForm({
  memberships,
  canManageDetails,
  selfMembershipId,
  isPending,
  error,
  onSubmit,
}: NewActionFormProps) {
  const fieldId = useId();
  const activeMembers = memberships.filter((membership) => membership.status === "active");
  const ownerOptions = canManageDetails
    ? activeMembers
    : activeMembers.filter((member) => member.id === selfMembershipId);
  const [actionCode, setActionCode] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [ownerId, setOwnerId] = useState(canManageDetails ? "" : selfMembershipId);
  const [priority, setPriority] = useState<ActionPriority>("medium");
  const [dueDate, setDueDate] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!title.trim() || !description.trim() || !ownerId || !dueDate) {
      return;
    }
    onSubmit({
      action_code: actionCode.trim() || null,
      title: title.trim(),
      description: description.trim(),
      owner_membership_id: ownerId,
      priority,
      due_date: dueDate,
    });
    setActionCode("");
    setTitle("");
    setDescription("");
    setPriority("medium");
    setDueDate("");
  };

  return (
    <form className="form" aria-label="Create action" onSubmit={handleSubmit}>
      {error ? <ApiErrorAlert title="Action could not be created" error={error} /> : null}
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-code`}>Action code (optional)</label>
          <input
            id={`${fieldId}-code`}
            className="input"
            value={actionCode}
            maxLength={64}
            onChange={(event) => setActionCode(event.target.value)}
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
          <label htmlFor={`${fieldId}-owner`}>Owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerId}
            required
            onChange={(event) => setOwnerId(event.target.value)}
          >
            <option value="">Select an owner</option>
            {ownerOptions.map((member) => (
              <option key={member.id} value={member.id}>
                {member.display_name} ({member.email})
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
          <label htmlFor={`${fieldId}-priority`}>Priority</label>
          <select
            id={`${fieldId}-priority`}
            className="select"
            value={priority}
            onChange={(event) => setPriority(event.target.value as ActionPriority)}
          >
            {actionPriorities.map((value) => (
              <option key={value} value={value}>
                {priorityLabels[value]}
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
      {!canManageDetails ? (
        <p className="field-hint">
          You can create actions only for yourself as the owner. An audit manager can assign other
          owners.
        </p>
      ) : null}
      <div className="form-actions">
        <Button type="submit" disabled={isPending}>
          {isPending ? "Creating..." : "Create action"}
        </Button>
      </div>
    </form>
  );
}

interface ActionCardProps {
  action: ActionItem;
  evidenceOptions: EvidenceRef[];
  memberships: Membership[];
  canManage: boolean;
  canManageDetails: boolean;
  canApprove: boolean;
  selfMembershipId: string;
  busy: boolean;
  updateError: unknown;
  commentError: unknown;
  evidenceError: unknown;
  decideError: unknown;
  onUpdate: (actionId: string, payload: ActionUpdateInput) => void;
  onComment: (actionId: string, comment: string) => void;
  onAttachEvidence: (actionId: string, evidenceId: string) => void;
  onUnlinkEvidence: (actionId: string, evidenceId: string) => void;
  onDecideClosure: (actionId: string, payload: ActionClosureApprovalInput) => void;
}

function ActionCard({
  action,
  evidenceOptions,
  memberships,
  canManage,
  canManageDetails,
  canApprove,
  selfMembershipId,
  busy,
  updateError,
  commentError,
  evidenceError,
  decideError,
  onUpdate,
  onComment,
  onAttachEvidence,
  onUnlinkEvidence,
  onDecideClosure,
}: ActionCardProps) {
  const fieldId = useId();
  const isOwner = action.owner.id === selfMembershipId;
  const canEdit = canManage && (canManageDetails || isOwner);
  const isClosed = action.status === "completed" || action.status === "cancelled";
  const isAwaitingApproval = action.status === "pending_approval";
  const isSelfSubmitted = action.closure_requested_by?.id === selfMembershipId;
  const closureRejected =
    !isAwaitingApproval && action.closure_decided_by !== null && action.status !== "completed";
  const activeMembers = memberships.filter((membership) => membership.status === "active");
  const linkedEvidenceIds = new Set(action.evidence_links.map((link) => link.evidence.id));
  const linkableEvidence = evidenceOptions.filter(
    (evidence) => !linkedEvidenceIds.has(evidence.id),
  );
  const [status, setStatus] = useState<ActionStatus>(action.status);
  const [progress, setProgress] = useState(String(action.progress_percent));
  const [priority, setPriority] = useState<ActionPriority>(action.priority);
  const [dueDate, setDueDate] = useState(action.due_date);
  const [ownerId, setOwnerId] = useState(action.owner.id);
  const [comment, setComment] = useState("");
  const [evidenceId, setEvidenceId] = useState("");
  const [closureNote, setClosureNote] = useState("");

  const handleStatusChange = (value: ActionStatus) => {
    setStatus(value);
    if (value === "pending_approval") {
      setProgress("100");
    }
  };

  const handleDecision = (decision: "approved" | "rejected") => {
    onDecideClosure(action.id, {
      decision,
      note: closureNote.trim() || null,
    });
  };

  const handleUpdate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const parsed = Number(progress);
    if (!Number.isFinite(parsed) || parsed < 0 || parsed > 100) {
      return;
    }
    const payload: ActionUpdateInput = {
      status,
      progress_percent: Math.round(parsed),
    };
    if (canManageDetails) {
      payload.priority = priority;
      payload.due_date = dueDate;
      payload.owner_membership_id = ownerId;
    }
    onUpdate(action.id, payload);
  };

  const handleComment = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!comment.trim()) {
      return;
    }
    onComment(action.id, comment.trim());
    setComment("");
  };

  const handleAttach = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!evidenceId) {
      return;
    }
    onAttachEvidence(action.id, evidenceId);
    setEvidenceId("");
  };

  return (
    <Card aria-labelledby={`action-${action.id}-heading`}>
      <div className="card-header">
        <div>
          <p className="card-kicker">
            {action.action_code}
            {action.finding ? ` · ${action.finding.finding_code}` : " · Manual action"}
          </p>
          <h3 id={`action-${action.id}-heading`} className="card-title">
            {action.title}
          </h3>
          <p className="card-description">
            Owner: {action.owner.display_name} · Due: {formatDate(action.due_date)} · Progress:{" "}
            {action.progress_percent}%
            {action.completed_at ? ` · Completed ${formatDate(action.completed_at)}` : ""}
          </p>
        </div>
        <div>
          <StatusBadge tone={priorityTone(action.priority)}>
            {priorityLabels[action.priority]}
          </StatusBadge>{" "}
          <StatusBadge tone={actionStatusTone(action.status)}>
            {actionStatusLabels[action.status]}
          </StatusBadge>{" "}
          <StatusBadge tone={dueStateTone(action.due_state)}>
            {dueStateLabels[action.due_state]}
          </StatusBadge>
        </div>
      </div>
      <div className="card-body">
        <p>{action.description}</p>
        {action.finding ? (
          <p className="field-hint">
            Source finding: {action.finding.finding_code} — {action.finding.title}
          </p>
        ) : null}

        <h4>Evidence</h4>
        {action.evidence_links.length === 0 ? (
          <p className="empty-note">No evidence is linked to this action.</p>
        ) : (
          <ul>
            {action.evidence_links.map((link) => (
              <li key={link.id}>
                <span className="cell-primary">{link.evidence.title}</span>{" "}
                <span className="cell-subtle">
                  Linked by {link.linked_by.display_name} · {formatDate(link.created_at)}
                </span>{" "}
                {canEdit && !isClosed ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy}
                    onClick={() => onUnlinkEvidence(action.id, link.evidence.id)}
                  >
                    Unlink {link.evidence.title}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {evidenceError ? (
          <ApiErrorAlert title="Action evidence could not be changed" error={evidenceError} />
        ) : null}
        {canEdit && !isClosed ? (
          <form className="form" aria-label="Attach evidence" onSubmit={handleAttach}>
            <div className="field">
              <label htmlFor={`${fieldId}-evidence`}>Attach evidence</label>
              <select
                id={`${fieldId}-evidence`}
                className="select"
                value={evidenceId}
                onChange={(event) => setEvidenceId(event.target.value)}
              >
                <option value="">Select evidence</option>
                {linkableEvidence.map((evidence) => (
                  <option key={evidence.id} value={evidence.id}>
                    {evidence.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-actions">
              <Button type="submit" size="sm" variant="secondary" disabled={busy || !evidenceId}>
                Attach evidence
              </Button>
            </div>
          </form>
        ) : null}

        {action.closure_requested_by || action.closure_decided_by || isAwaitingApproval ? (
          <h4>Closure approval</h4>
        ) : null}
        {action.closure_requested_by && action.closure_requested_at ? (
          <p className="field-hint">
            Closure requested by {action.closure_requested_by.display_name} on{" "}
            {formatDate(action.closure_requested_at)}.
          </p>
        ) : null}
        {action.closure_decided_by && action.closure_decided_at ? (
          <p className="field-hint">
            Closure {closureRejected ? "rejected" : "approved"} by{" "}
            {action.closure_decided_by.display_name} on {formatDate(action.closure_decided_at)}
            {action.closure_note ? `: ${action.closure_note}` : "."}
          </p>
        ) : null}
        {isAwaitingApproval ? (
          <>
            {isSelfSubmitted ? (
              <p className="field-hint">
                You submitted this action for closure. Another approver must decide.
              </p>
            ) : canApprove ? (
              <form
                className="form"
                aria-label="Closure approval"
                onSubmit={(event) => event.preventDefault()}
              >
                {decideError ? (
                  <ApiErrorAlert title="Closure decision could not be saved" error={decideError} />
                ) : null}
                <div className="field">
                  <label htmlFor={`${fieldId}-closure-note`}>Closure note</label>
                  <textarea
                    id={`${fieldId}-closure-note`}
                    className="input textarea"
                    value={closureNote}
                    maxLength={4000}
                    onChange={(event) => setClosureNote(event.target.value)}
                  />
                  <p className="field-hint">A note is required when rejecting.</p>
                </div>
                <div className="form-actions">
                  <Button
                    type="button"
                    size="sm"
                    disabled={busy}
                    onClick={() => handleDecision("approved")}
                  >
                    Approve closure
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={busy || !closureNote.trim()}
                    onClick={() => handleDecision("rejected")}
                  >
                    Reject closure
                  </Button>
                </div>
              </form>
            ) : (
              <p className="field-hint">
                Waiting for an approver with the action.approve permission.
              </p>
            )}
          </>
        ) : null}

        <h4>Progress notes</h4>
        {action.comments.length === 0 ? (
          <p className="empty-note">No progress notes have been added yet.</p>
        ) : (
          <ul>
            {action.comments.map((entry) => (
              <li key={entry.id}>
                <span className="cell-primary">{entry.comment}</span>{" "}
                <span className="cell-subtle">
                  {entry.author.display_name} · {formatDate(entry.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
        {commentError ? (
          <ApiErrorAlert title="Comment could not be added" error={commentError} />
        ) : null}
        {canManage && (canManageDetails || isOwner) ? (
          <form className="form" aria-label="Add comment" onSubmit={handleComment}>
            <div className="field">
              <label htmlFor={`${fieldId}-comment`}>Add comment</label>
              <textarea
                id={`${fieldId}-comment`}
                className="input textarea"
                value={comment}
                maxLength={2000}
                onChange={(event) => setComment(event.target.value)}
              />
            </div>
            <div className="form-actions">
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                disabled={busy || !comment.trim()}
              >
                Add comment
              </Button>
            </div>
          </form>
        ) : null}

        {canEdit && !isClosed && !isAwaitingApproval ? (
          <div className="field">
            {updateError ? (
              <ApiErrorAlert title="Action could not be updated" error={updateError} />
            ) : null}
            <form className="form" aria-label="Update action" onSubmit={handleUpdate}>
              <div className="form-row">
                <div className="field">
                  <label htmlFor={`${fieldId}-status`}>Status</label>
                  <select
                    id={`${fieldId}-status`}
                    className="select"
                    value={status}
                    onChange={(event) => handleStatusChange(event.target.value as ActionStatus)}
                  >
                    {selectableActionStatuses.map((value) => (
                      <option key={value} value={value}>
                        {actionStatusLabels[value]}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor={`${fieldId}-progress`}>Progress percent</label>
                  <input
                    id={`${fieldId}-progress`}
                    className="input"
                    type="number"
                    min={0}
                    max={100}
                    step={5}
                    value={progress}
                    onChange={(event) => setProgress(event.target.value)}
                  />
                  <p className="field-hint">
                    Set status to Pending approval with 100% progress. A second approver decides
                    closure.
                  </p>
                </div>
                {canManageDetails ? (
                  <>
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
                            {priorityLabels[value]}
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
                        onChange={(event) => setDueDate(event.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-owner`}>Owner</label>
                      <select
                        id={`${fieldId}-owner`}
                        className="select"
                        value={ownerId}
                        onChange={(event) => setOwnerId(event.target.value)}
                      >
                        {activeMembers.map((member) => (
                          <option key={member.id} value={member.id}>
                            {member.display_name} ({member.email})
                          </option>
                        ))}
                      </select>
                    </div>
                  </>
                ) : null}
              </div>
              <div className="form-actions">
                <Button type="submit" size="sm" disabled={busy}>
                  Update action
                </Button>
              </div>
            </form>
          </div>
        ) : null}
        {isClosed ? (
          <p className="field-hint">Completed or cancelled actions are read-only.</p>
        ) : null}
        {isAwaitingApproval && !canEdit ? (
          <p className="field-hint">This action is waiting for closure approval.</p>
        ) : null}
      </div>
    </Card>
  );
}

export function ActionsPage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [filter, setFilter] = useState<ActionFilter>("all");
  const [createFormKey, setCreateFormKey] = useState(0);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["actions", "organizations", identity],
    queryFn: fetchOrganizations,
    retry: false,
  });
  const organizations = organizationsQuery.data ?? [];
  const currentOrganization =
    organizations.find((organization) => organization.id === selectedOrganizationId) ??
    organizations[0] ??
    null;
  const organizationId = currentOrganization?.id ?? "";
  const selfMembershipId = currentOrganization?.membership_id ?? "";
  const session = sessionQuery.data;
  const csrfToken = session?.csrf_token ?? null;

  const permissionsQuery = useQuery({
    queryKey: ["actions", "permissions", organizationId],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];
  const canRead = permissions.includes("action.read");
  const canManage = permissions.includes("action.manage");
  const canManageDetails = permissions.includes("audit_program.manage");
  const canApprove = permissions.includes("action.approve");

  const workspaceQuery = useQuery({
    queryKey: ["actions", "list", organizationId],
    queryFn: async () => {
      const actions = await fetchActions(organizationId);
      let evidenceOptions: EvidenceRef[] = [];
      try {
        evidenceOptions = await fetchAuditEvidenceOptions(organizationId);
      } catch {
        // Evidence options only fill the attach selector.
      }
      let memberships: Membership[] = [];
      try {
        memberships = await fetchMemberships(organizationId);
      } catch {
        // Membership options only fill owner selectors.
      }
      return { actions, evidenceOptions, memberships };
    },
    enabled: Boolean(organizationId && canRead),
    retry: false,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["actions", "list", organizationId] });
    void queryClient.invalidateQueries({ queryKey: ["audits", "detail", organizationId] });
    void queryClient.invalidateQueries({ queryKey: ["audits", "workspace", organizationId] });
  };

  const createMutation = useMutation({
    mutationFn: (payload: ActionInput) => createAction(organizationId, payload, csrfToken),
    onSuccess: () => {
      setCreateFormKey((key) => key + 1);
      invalidate();
    },
  });
  const updateMutation = useMutation({
    mutationFn: (variables: { actionId: string; payload: ActionUpdateInput }) =>
      updateAction(organizationId, variables.actionId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });
  const closureMutation = useMutation({
    mutationFn: (variables: { actionId: string; payload: ActionClosureApprovalInput }) =>
      decideActionClosure(organizationId, variables.actionId, variables.payload, csrfToken),
    onSuccess: invalidate,
  });
  const commentMutation = useMutation({
    mutationFn: (variables: { actionId: string; comment: string }) =>
      addActionComment(organizationId, variables.actionId, variables.comment, csrfToken),
    onSuccess: invalidate,
  });
  const attachMutation = useMutation({
    mutationFn: (variables: { actionId: string; evidenceId: string }) =>
      linkActionEvidence(organizationId, variables.actionId, variables.evidenceId, csrfToken),
    onSuccess: invalidate,
  });
  const unlinkMutation = useMutation({
    mutationFn: (variables: { actionId: string; evidenceId: string }) =>
      unlinkActionEvidence(organizationId, variables.actionId, variables.evidenceId, csrfToken),
    onSuccess: invalidate,
  });

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    void queryClient.invalidateQueries({ queryKey: ["actions"] });
  };

  const actions = workspaceQuery.data?.actions ?? [];
  const evidenceOptions = workspaceQuery.data?.evidenceOptions ?? [];
  const memberships = workspaceQuery.data?.memberships ?? [];
  const visibleActions = actions.filter((action) => matchesFilter(action, filter));
  const counts: Record<ActionFilter, number> = {
    all: actions.length,
    overdue: actions.filter((action) => matchesFilter(action, "overdue")).length,
    due_soon: actions.filter((action) => matchesFilter(action, "due_soon")).length,
    open: actions.filter((action) => matchesFilter(action, "open")).length,
    completed: actions.filter((action) => matchesFilter(action, "completed")).length,
  };
  const isActionBusy = (actionId: string) =>
    (updateMutation.isPending && updateMutation.variables?.actionId === actionId) ||
    (closureMutation.isPending && closureMutation.variables?.actionId === actionId) ||
    (commentMutation.isPending && commentMutation.variables?.actionId === actionId) ||
    (attachMutation.isPending && attachMutation.variables?.actionId === actionId) ||
    (unlinkMutation.isPending && unlinkMutation.variables?.actionId === actionId);

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 5 · Audit &amp; action management</p>
          <h1>Action center</h1>
          <p className="page-lede">
            Track corrective actions, owners, progress, due dates and linked evidence. Overdue and
            due-soon items are highlighted from the due date and status.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Alert tone="info" title="Corrective action ownership" className="mt-6">
        Action owners can update progress and attach evidence. Audit managers can edit action
        details and assign owners. Closure needs 100% progress and approval by a second person with
        the action.approve permission.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="actions-organization">Organization</label>
            <select
              id="actions-organization"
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
              <label htmlFor="actions-dev-identity">Development identity</label>
              <select
                id="actions-dev-identity"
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
              Loading action permissions...
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Action permissions could not be loaded"
                error={permissionsQuery.error}
              />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canRead ? (
            <div className="admin-section">
              <Alert tone="info" title="Action center access required">
                This screen needs the action.read permission. Ask an organization administrator for
                access.
              </Alert>
            </div>
          ) : null}

          {canRead ? (
            <>
              {canManage ? (
                <section className="admin-section" aria-labelledby="create-action-heading">
                  <div className="admin-section-header">
                    <div>
                      <h2 id="create-action-heading">Create a manual action</h2>
                      <p>Corrective actions linked to findings are created from the audit page.</p>
                    </div>
                  </div>
                  <Card>
                    <div className="card-body">
                      <NewActionForm
                        key={createFormKey}
                        memberships={memberships}
                        canManageDetails={canManageDetails}
                        selfMembershipId={selfMembershipId}
                        isPending={createMutation.isPending}
                        error={createMutation.error}
                        onSubmit={(payload) => createMutation.mutate(payload)}
                      />
                    </div>
                  </Card>
                </section>
              ) : (
                <div className="admin-section">
                  <Alert tone="info" title="Read-only action access">
                    You can view corrective actions. Updating progress, adding comments and
                    attaching evidence need the action.manage permission.
                  </Alert>
                </div>
              )}

              <section className="admin-section" aria-labelledby="action-list-heading">
                <div className="admin-section-header">
                  <div>
                    <h2 id="action-list-heading">Actions and due dates</h2>
                    <p>Filter the action center by due state or status.</p>
                  </div>
                  <div role="group" aria-label="Action filters">
                    {(Object.keys(filterLabels) as ActionFilter[]).map((value) => (
                      <Button
                        key={value}
                        size="sm"
                        variant={filter === value ? "primary" : "secondary"}
                        aria-pressed={filter === value}
                        onClick={() => setFilter(value)}
                      >
                        {filterLabels[value]} ({counts[value]})
                      </Button>
                    ))}
                  </div>
                </div>

                {workspaceQuery.isPending ? (
                  <p className="loading-note" role="status">
                    Loading actions...
                  </p>
                ) : null}
                {workspaceQuery.isError ? (
                  <ApiErrorAlert title="Actions could not be loaded" error={workspaceQuery.error} />
                ) : null}
                {workspaceQuery.isSuccess && actions.length === 0 ? (
                  <p className="empty-note">No corrective actions have been created yet.</p>
                ) : null}
                {workspaceQuery.isSuccess && actions.length > 0 && visibleActions.length === 0 ? (
                  <p className="empty-note">No actions match this filter.</p>
                ) : null}
                {visibleActions.map((action) => (
                  <ActionCard
                    key={`${action.id}-${action.updated_at}-${action.evidence_links.length}-${action.comments.length}`}
                    action={action}
                    evidenceOptions={evidenceOptions}
                    memberships={memberships}
                    canManage={canManage}
                    canManageDetails={canManageDetails}
                    canApprove={canApprove}
                    selfMembershipId={selfMembershipId}
                    busy={isActionBusy(action.id)}
                    updateError={
                      updateMutation.variables?.actionId === action.id ? updateMutation.error : null
                    }
                    commentError={
                      commentMutation.variables?.actionId === action.id
                        ? commentMutation.error
                        : null
                    }
                    evidenceError={
                      (attachMutation.variables?.actionId === action.id && attachMutation.error) ||
                      (unlinkMutation.variables?.actionId === action.id && unlinkMutation.error) ||
                      null
                    }
                    decideError={
                      closureMutation.variables?.actionId === action.id
                        ? closureMutation.error
                        : null
                    }
                    onUpdate={(actionId, payload) => updateMutation.mutate({ actionId, payload })}
                    onComment={(actionId, value) =>
                      commentMutation.mutate({ actionId, comment: value })
                    }
                    onAttachEvidence={(actionId, value) =>
                      attachMutation.mutate({ actionId, evidenceId: value })
                    }
                    onUnlinkEvidence={(actionId, value) =>
                      unlinkMutation.mutate({ actionId, evidenceId: value })
                    }
                    onDecideClosure={(actionId, payload) =>
                      closureMutation.mutate({ actionId, payload })
                    }
                  />
                ))}
              </section>
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
