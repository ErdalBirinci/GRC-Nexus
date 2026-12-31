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
import type { MessageKey } from "../i18n/messages";
import { useI18n } from "../i18n/useI18n";

type BadgeTone = "neutral" | "success" | "warning" | "info";

const priorityLabelKeys: Record<ActionPriority, MessageKey> = {
  low: "myWorkPriorityLow",
  medium: "myWorkPriorityMedium",
  high: "myWorkPriorityHigh",
  critical: "myWorkPriorityCritical",
};

const statusLabelKeys: Record<ActionStatus, MessageKey> = {
  open: "myWorkStatusOpen",
  in_progress: "myWorkStatusInProgress",
  blocked: "myWorkStatusBlocked",
  pending_approval: "myWorkStatusPendingApproval",
  completed: "myWorkStatusCompleted",
  cancelled: "myWorkStatusCancelled",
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

function dueStateLabelKey(action: ActionItem): MessageKey {
  switch (action.due_state) {
    case "overdue":
      return "myWorkDueOverdue";
    case "due_soon":
      return "myWorkDueDueSoon";
    case "not_set":
      return "myWorkDueNotSet";
    case "not_applicable":
      return "myWorkDueNotApplicable";
    default:
      return "myWorkDueScheduled";
  }
}

function isOpen(action: ActionItem): boolean {
  return action.status !== "completed" && action.status !== "cancelled";
}

export function MyWorkPage() {
  const { t } = useI18n();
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
          <p className="eyebrow">{t("myWorkEyebrow")}</p>
          <h1>{t("myWorkTitle")}</h1>
          <p className="page-lede">{t("myWorkLede")}</p>
        </div>
        <span className="meta-chip">{t("myWorkMetaChip")}</span>
      </header>

      <Alert tone="info" title={t("myWorkAlertTitle")} className="mt-6">
        {t("myWorkAlertBody")}
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="my-work-organization">{t("myWorkOrganization")}</label>
            <select
              id="my-work-organization"
              className="select"
              value={currentOrganization?.id ?? ""}
              disabled={organizations.length === 0}
              onChange={(event) => setSelectedOrganizationId(event.target.value)}
            >
              {organizations.length === 0 ? (
                <option value="">{t("myWorkNoOrganization")}</option>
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
              <p className="card-kicker">{t("myWorkSession")}</p>
              <p className="admin-session-user">
                {t("myWorkSignedInAs")} <strong>{session.user.display_name}</strong>
              </p>
            </div>
          ) : sessionQuery.isPending ? (
            <div className="admin-session">
              <p className="field-hint" role="status">
                {t("loginChecking")}
              </p>
            </div>
          ) : (
            <div className="field">
              <label htmlFor="my-work-dev-identity">{t("myWorkDevIdentity")}</label>
              <select
                id="my-work-dev-identity"
                className="select"
                value={identity}
                onChange={(event) => handleIdentityChange(event.target.value)}
              >
                <option value="">{t("myWorkNotSet")}</option>
                {devIdentityOptions.map((subject) => (
                  <option key={subject} value={subject}>
                    {subject}
                  </option>
                ))}
              </select>
              <p className="field-hint">
                {t("myWorkDevHintBefore")}{" "}
                <Link className="text-link" to="/login">
                  {t("myWorkDevHintLink")}
                </Link>{" "}
                {t("myWorkDevHintAfter")}
              </p>
            </div>
          )}
        </div>
      </Card>

      {organizationsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert
            title={t("myWorkOrgAccessFailed")}
            error={organizationsQuery.error}
            hint={t("myWorkOrgAccessHint")}
          />
        </div>
      ) : null}

      {currentOrganization ? (
        <>
          {permissionsQuery.isPending ? (
            <p className="loading-note" role="status">
              {t("myWorkLoadingPermissions")}
            </p>
          ) : null}
          {permissionsQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert title={t("myWorkPermissionsFailed")} error={permissionsQuery.error} />
            </div>
          ) : null}
          {permissionsQuery.isSuccess && !canReadActions ? (
            <div className="admin-section">
              <Alert tone="info" title={t("myWorkAccessRequiredTitle")}>
                {t("myWorkAccessRequiredBody")}
              </Alert>
            </div>
          ) : null}

          {canReadActions ? (
            <>
              <section className="admin-section" aria-labelledby="my-work-links-heading">
                <div className="admin-section-header">
                  <div>
                    <h2 id="my-work-links-heading">{t("myWorkQuickLinks")}</h2>
                    <p>{t("myWorkQuickLinksHint")}</p>
                  </div>
                </div>
                <Card>
                  <div className="card-body">
                    <div className="report-export-row">
                      <Link className="btn btn-secondary btn-sm" to="/actions">
                        {t("myWorkActionCenter")}
                      </Link>
                      {canReadReports ? (
                        <Link className="btn btn-secondary btn-sm" to="/reports">
                          {t("myWorkExecutiveDashboard")}
                        </Link>
                      ) : null}
                      {canReadAudits ? (
                        <Link className="btn btn-secondary btn-sm" to="/audits">
                          {t("myWorkAudits")}
                        </Link>
                      ) : null}
                      {canReadEvidence ? (
                        <Link className="btn btn-secondary btn-sm" to="/evidence">
                          {t("myWorkEvidence")}
                        </Link>
                      ) : null}
                      {canReadDocuments ? (
                        <Link className="btn btn-secondary btn-sm" to="/documents">
                          {t("myWorkDocuments")}
                        </Link>
                      ) : null}
                    </div>
                  </div>
                </Card>
              </section>

              <section className="admin-section" aria-labelledby="my-work-actions-heading">
                <div className="admin-section-header">
                  <div>
                    <h2 id="my-work-actions-heading">{t("myWorkAssignedActions")}</h2>
                    <p>{t("myWorkAssignedHint")}</p>
                  </div>
                </div>

                <div className="report-metric-grid" aria-label={t("myWorkSummaryAria")}>
                  <div className="report-metric">
                    <p className="report-metric-label">{t("myWorkOpenAssigned")}</p>
                    <p className="report-metric-value">{openAssigned.length}</p>
                  </div>
                  <div className="report-metric">
                    <p className="report-metric-label">{t("myWorkOverdue")}</p>
                    <p className="report-metric-value">{overdueCount}</p>
                  </div>
                  <div className="report-metric">
                    <p className="report-metric-label">{t("myWorkDueSoon")}</p>
                    <p className="report-metric-value">{dueSoonCount}</p>
                  </div>
                </div>

                {actionsQuery.isPending ? (
                  <p className="loading-note" role="status">
                    {t("myWorkLoadingActions")}
                  </p>
                ) : null}
                {actionsQuery.isError ? (
                  <ApiErrorAlert title={t("myWorkActionsFailed")} error={actionsQuery.error} />
                ) : null}
                {actionsQuery.isSuccess && openAssigned.length === 0 ? (
                  <p className="empty-state">{t("myWorkNoActions")}</p>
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
                              : ` · ${t("myWorkManualAction")}`}
                          </p>
                          <p className="cell-primary">
                            <Link className="text-link" to="/actions">
                              {action.title}
                            </Link>
                          </p>
                          <p className="cell-subtle">
                            {t("myWorkDueLine", {
                              date: formatDate(action.due_date),
                              progress: action.progress_percent,
                            })}
                          </p>
                        </div>
                        <div className="report-item-meta">
                          <StatusBadge tone={priorityTone(action.priority)}>
                            {t(priorityLabelKeys[action.priority])}
                          </StatusBadge>
                          <StatusBadge tone={statusTone(action.status)}>
                            {t(statusLabelKeys[action.status])}
                          </StatusBadge>
                          <StatusBadge tone={dueStateTone(action)}>
                            {t(dueStateLabelKey(action))}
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
