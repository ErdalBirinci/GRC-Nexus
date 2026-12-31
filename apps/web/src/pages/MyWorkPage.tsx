import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { fetchMyPermissions } from "../api/administration";
import {
  fetchActions,
  type ActionItem,
  type ActionPriority,
  type ActionStatus,
} from "../api/audits";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import { fetchOrganizations } from "../api/organizations";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";

const priorityLabels: Record<ActionPriority, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

const statusLabels: Record<ActionStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  blocked: "Blocked",
  pending_approval: "Pending approval",
  completed: "Completed",
  cancelled: "Cancelled",
};

function formatDate(value: string): string {
  const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

function priorityTone(priority: ActionPriority): BadgeTone {
  return priority === "high" || priority === "critical" ? "warning" : "neutral";
}

function statusTone(status: ActionStatus): BadgeTone {
  if (status === "completed") {
    return "success";
  }
  if (status === "in_progress" || status === "pending_approval") {
    return "info";
  }
  if (status === "blocked" || status === "cancelled") {
    return "warning";
  }
  return "neutral";
}

function dueStateTone(action: ActionItem): BadgeTone {
  if (action.due_state === "overdue") {
    return "warning";
  }
  if (action.due_state === "due_soon") {
    return "info";
  }
  return "neutral";
}

function dueStateLabel(action: ActionItem): string {
  switch (action.due_state) {
    case "overdue":
      return "Overdue";
    case "due_soon":
      return "Due soon";
    case "not_set":
      return "No due date";
    case "not_applicable":
      return "Closed";
    default:
      return "Scheduled";
  }
}

function isOpen(action: ActionItem): boolean {
  return action.status !== "completed" && action.status !== "cancelled";
}

export function MyWorkPage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["my-work", "organizations", identity],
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

  const permissionsQuery = useQuery({
    queryKey: ["my-work", "permissions", organizationId, identity],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];
  const canReadActions = permissions.includes("action.read");
  const canReadReports = permissions.includes("report.read");
  const canReadAudits = permissions.includes("audit_program.read");
  const canReadEvidence = permissions.includes("evidence.read");
  const canReadDocuments = permissions.includes("document.read");

  const actionsQuery = useQuery({
    queryKey: ["my-work", "actions", organizationId, identity],
    queryFn: () => fetchActions(organizationId),
    enabled: Boolean(organizationId && canReadActions),
    retry: false,
  });

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    void queryClient.invalidateQueries({ queryKey: ["my-work"] });
  };

  const allActions = actionsQuery.data ?? [];
  const assignedActions = allActions.filter((action) => action.owner.id === selfMembershipId);
  const openAssigned = assignedActions.filter(isOpen);
  const overdueCount = openAssigned.filter((action) => action.due_state === "overdue").length;
  const dueSoonCount = openAssigned.filter((action) => action.due_state === "due_soon").length;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 6 · Personal workspace</p>
          <h1>My Work</h1>
          <p className="page-lede">
            Your assigned corrective actions, due dates and quick links to the registers you work
            with.
          </p>
        </div>
        <span className="meta-chip">Synthetic demo data</span>
      </header>

      <Alert tone="info" title="Synthetic demo data" className="mt-6">
        This workspace lists synthetic corrective actions assigned to your membership. Update
        progress and evidence in the action center.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="my-work-organization">Organization</label>
            <select
              id="my-work-organization"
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
              <label htmlFor="my-work-dev-identity">Development identity</label>
              <select
                id="my-work-dev-identity"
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
              Loading work permissions...
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Work permissions could not be loaded"
                error={permissionsQuery.error}
              />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canReadActions ? (
            <div className="admin-section">
              <Alert tone="info" title="My Work access required">
                This screen needs the action.read permission. Ask an organization administrator for
                access.
              </Alert>
            </div>
          ) : null}

          {canReadActions ? (
            <>
              <section className="admin-section" aria-labelledby="my-work-links-heading">
                <div className="admin-section-header">
                  <div>
                    <h2 id="my-work-links-heading">Quick links</h2>
                    <p>Open the registers behind your assigned work.</p>
                  </div>
                </div>
                <Card>
                  <div className="card-body">
                    <div className="report-export-row">
                      <Link className="btn btn-secondary btn-sm" to="/actions">
                        Action center
                      </Link>
                      {canReadReports ? (
                        <Link className="btn btn-secondary btn-sm" to="/reports">
                          Executive dashboard
                        </Link>
                      ) : null}
                      {canReadAudits ? (
                        <Link className="btn btn-secondary btn-sm" to="/audits">
                          Audits
                        </Link>
                      ) : null}
                      {canReadEvidence ? (
                        <Link className="btn btn-secondary btn-sm" to="/evidence">
                          Evidence
                        </Link>
                      ) : null}
                      {canReadDocuments ? (
                        <Link className="btn btn-secondary btn-sm" to="/documents">
                          Documents
                        </Link>
                      ) : null}
                    </div>
                  </div>
                </Card>
              </section>

              <section className="admin-section" aria-labelledby="my-work-actions-heading">
                <div className="admin-section-header">
                  <div>
                    <h2 id="my-work-actions-heading">My assigned actions</h2>
                    <p>
                      Open actions assigned to you. Overdue and due-soon items are highlighted from
                      the due date and status.
                    </p>
                  </div>
                </div>

                <div className="report-metric-grid" aria-label="My work summary">
                  <div className="report-metric">
                    <p className="report-metric-label">Open assigned actions</p>
                    <p className="report-metric-value">{openAssigned.length}</p>
                  </div>
                  <div className="report-metric">
                    <p className="report-metric-label">Overdue</p>
                    <p className="report-metric-value">{overdueCount}</p>
                  </div>
                  <div className="report-metric">
                    <p className="report-metric-label">Due soon</p>
                    <p className="report-metric-value">{dueSoonCount}</p>
                  </div>
                </div>

                {actionsQuery.isPending ? (
                  <p className="loading-note" role="status">
                    Loading assigned actions...
                  </p>
                ) : null}
                {actionsQuery.isError ? (
                  <ApiErrorAlert
                    title="Assigned actions could not be loaded"
                    error={actionsQuery.error}
                  />
                ) : null}
                {actionsQuery.isSuccess && openAssigned.length === 0 ? (
                  <p className="empty-state">No assigned actions.</p>
                ) : null}
                {openAssigned.length > 0 ? (
                  <ul className="report-item-list">
                    {openAssigned.map((action) => (
                      <li key={action.id} className="report-item-row">
                        <div>
                          <p className="cell-subtle">
                            {action.action_code}
                            {action.finding
                              ? ` · ${action.finding.finding_code}`
                              : " · Manual action"}
                          </p>
                          <p className="cell-primary">
                            <Link className="text-link" to="/actions">
                              {action.title}
                            </Link>
                          </p>
                          <p className="cell-subtle">
                            Due {formatDate(action.due_date)} · Progress {action.progress_percent}%
                          </p>
                        </div>
                        <div className="report-item-meta">
                          <StatusBadge tone={priorityTone(action.priority)}>
                            {priorityLabels[action.priority]}
                          </StatusBadge>
                          <StatusBadge tone={statusTone(action.status)}>
                            {statusLabels[action.status]}
                          </StatusBadge>
                          <StatusBadge tone={dueStateTone(action)}>
                            {dueStateLabel(action)}
                          </StatusBadge>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </section>
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
