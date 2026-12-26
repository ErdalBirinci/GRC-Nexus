import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import {
  escalationSourceTypes,
  escalationStatuses,
  fetchEscalations,
  scanEscalations,
  updateEscalation,
  type Escalation,
  type EscalationSeverity,
  type EscalationSourceType,
  type EscalationStatus,
} from "../api/remediation";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

const sourceLabels: Record<EscalationSourceType, string> = {
  action: "Corrective action",
  dsr: "Data subject request",
  dpia_review: "DPIA review",
  processing_activity_review: "Processing activity review",
  vendor_review: "Vendor review",
};

const severityLabels: Record<EscalationSeverity, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

const statusLabels: Record<EscalationStatus, string> = {
  open: "Open",
  notified: "Notified",
  resolved: "Resolved",
};

function severityTone(severity: EscalationSeverity): "neutral" | "warning" | "info" {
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

function statusTone(status: EscalationStatus): "neutral" | "success" | "info" | "warning" {
  if (status === "resolved") {
    return "success";
  }
  if (status === "notified") {
    return "info";
  }
  return "warning";
}

function formatDate(value: string): string {
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(
    parsed,
  );
}

export function RemediationPage() {
  const queryClient = useQueryClient();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [statusFilter, setStatusFilter] = useState<EscalationStatus | "">("");
  const [sourceFilter, setSourceFilter] = useState<EscalationSourceType | "">("");
  const [asOf, setAsOf] = useState("");
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const permissionsReady = access.permissionsQuery.isSuccess;
  const canRead = permissionsReady && access.can("remediation.read");
  const canManage = permissionsReady && access.can("remediation.manage");

  const escalationsQuery = useQuery({
    queryKey: [
      "remediation",
      "escalations",
      access.organizationId,
      access.identity,
      statusFilter,
      sourceFilter,
    ],
    queryFn: () =>
      fetchEscalations(access.organizationId, {
        status: statusFilter,
        source_type: sourceFilter,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const scanMutation = useMutation({
    mutationFn: (asOfDate: string) =>
      scanEscalations(access.organizationId, access.csrfToken, asOfDate || undefined),
    onSuccess: (result) => {
      setActionMessage(`SLA scan completed. ${result.total} escalation(s) tracked.`);
      void queryClient.invalidateQueries({
        queryKey: ["remediation", "escalations", access.organizationId],
      });
    },
  });

  const resolveMutation = useMutation({
    mutationFn: (escalationId: string) =>
      updateEscalation(access.organizationId, escalationId, "resolved", access.csrfToken),
    onSuccess: (updated) => {
      setActionMessage(`Escalation ${updated.source_reference} marked as resolved.`);
      void queryClient.invalidateQueries({
        queryKey: ["remediation", "escalations", access.organizationId],
      });
    },
  });

  const resetActionState = () => {
    setActionMessage(null);
    scanMutation.reset();
    resolveMutation.reset();
  };

  const escalations = escalationsQuery.data?.items ?? [];
  const mutationError = scanMutation.error ?? resolveMutation.error;

  const handleOrganizationChange = (organizationId: string) => {
    access.setSelectedOrganizationId(organizationId);
    setStatusFilter("");
    setSourceFilter("");
    setAsOf("");
    resetActionState();
  };

  return (
    <section className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">Operations</p>
          <h1>Remediation SLA</h1>
          <p className="page-description">
            Collect overdue corrective actions, data subject requests, DPIA reviews, processing
            activity reviews and vendor reviews in one escalation queue. Owners receive an in-app
            notification when a record is first escalated.
          </p>
        </div>
        <span className="meta-chip">Unified SLA queue</span>
      </header>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="remediation-organization">Organization</label>
            <select
              id="remediation-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => handleOrganizationChange(event.target.value)}
            >
              {access.organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {access.organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          {canManage ? (
            <div className="field">
              <label htmlFor={`${fieldId}-as-of`}>As of date</label>
              <div className="button-row">
                <input
                  id={`${fieldId}-as-of`}
                  className="input"
                  type="date"
                  value={asOf}
                  onChange={(event) => {
                    setAsOf(event.target.value);
                    resetActionState();
                  }}
                />
                <Button
                  disabled={scanMutation.isPending}
                  onClick={() => {
                    resetActionState();
                    scanMutation.mutate(asOf);
                  }}
                >
                  {scanMutation.isPending ? "Scanning..." : "Scan overdue items"}
                </Button>
              </div>
              <p className="field-hint">Leave blank to scan against today in UTC.</p>
            </div>
          ) : null}
        </div>
      </Card>

      {access.organizationsQuery.isError ? (
        <ApiErrorAlert
          title="Organization context could not be loaded"
          error={access.organizationsQuery.error}
        />
      ) : access.organizationsQuery.isSuccess && !access.organizationId ? (
        <Alert tone="info" title="No organization available">
          Your account has no organization membership yet.
        </Alert>
      ) : access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Remediation permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : !permissionsReady ? (
        <Alert tone="info" title="Checking permissions">
          Loading your organization permissions.
        </Alert>
      ) : !canRead ? (
        <Alert tone="danger" title="Read access required">
          You need the remediation.read permission to view SLA escalations.
        </Alert>
      ) : (
        <>
          {actionMessage ? (
            <Alert tone="info" title="Remediation activity" className="mt-6">
              {actionMessage}
            </Alert>
          ) : null}
          {mutationError ? (
            <div className="mt-6">
              <ApiErrorAlert title="Remediation action failed" error={mutationError} />
            </div>
          ) : null}

          <Card className="mt-6">
            <div className="card-body">
              <div className="section-heading">
                <h2>Overdue escalations</h2>
                <span className="meta-chip">{escalationsQuery.data?.total ?? 0} tracked</span>
              </div>
              <div className="filter-row">
                <div className="field">
                  <label htmlFor={`${fieldId}-status`}>Filter by status</label>
                  <select
                    id={`${fieldId}-status`}
                    className="select"
                    value={statusFilter}
                    onChange={(event) => {
                      setStatusFilter(event.target.value as EscalationStatus | "");
                      resetActionState();
                    }}
                  >
                    <option value="">All statuses</option>
                    {escalationStatuses.map((status) => (
                      <option key={status} value={status}>
                        {statusLabels[status]}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor={`${fieldId}-source`}>Filter by source</label>
                  <select
                    id={`${fieldId}-source`}
                    className="select"
                    value={sourceFilter}
                    onChange={(event) => {
                      setSourceFilter(event.target.value as EscalationSourceType | "");
                      resetActionState();
                    }}
                  >
                    <option value="">All sources</option>
                    {escalationSourceTypes.map((sourceType) => (
                      <option key={sourceType} value={sourceType}>
                        {sourceLabels[sourceType]}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {escalationsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading remediation escalations...
                </p>
              ) : null}
              {escalationsQuery.isError ? (
                <ApiErrorAlert
                  title="Remediation escalations could not be loaded"
                  error={escalationsQuery.error}
                />
              ) : null}
              {escalationsQuery.isSuccess && escalations.length === 0 ? (
                <p className="empty-note">
                  No overdue remediation escalations match these filters.
                </p>
              ) : null}
              {escalationsQuery.isSuccess && escalations.length > 0 ? (
                <div
                  className="table-scroll"
                  role="region"
                  aria-label="Remediation escalations table"
                  tabIndex={0}
                >
                  <table aria-label="Remediation escalations table">
                    <thead>
                      <tr>
                        <th scope="col">Source</th>
                        <th scope="col">Record</th>
                        <th scope="col">Due on</th>
                        <th scope="col">Overdue</th>
                        <th scope="col">Owner</th>
                        <th scope="col">Severity</th>
                        <th scope="col">Status</th>
                        {canManage ? <th scope="col">Action</th> : null}
                      </tr>
                    </thead>
                    <tbody>
                      {escalations.map((escalation: Escalation) => (
                        <tr key={escalation.id}>
                          <td>{sourceLabels[escalation.source_type]}</td>
                          <td>
                            <strong>{escalation.source_reference}</strong>
                            <div className="meta-text">{escalation.title}</div>
                          </td>
                          <td>{formatDate(escalation.due_on)}</td>
                          <td>{escalation.days_overdue} day(s)</td>
                          <td>{escalation.owner_display_name ?? "Unassigned"}</td>
                          <td>
                            <StatusBadge tone={severityTone(escalation.severity)}>
                              {severityLabels[escalation.severity]}
                            </StatusBadge>
                          </td>
                          <td>
                            <StatusBadge tone={statusTone(escalation.status)}>
                              {statusLabels[escalation.status]}
                            </StatusBadge>
                          </td>
                          {canManage ? (
                            <td>
                              {escalation.status !== "resolved" ? (
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  disabled={
                                    resolveMutation.isPending &&
                                    resolveMutation.variables === escalation.id
                                  }
                                  aria-label={`Resolve escalation ${escalation.source_reference}`}
                                  onClick={() => {
                                    resetActionState();
                                    resolveMutation.mutate(escalation.id);
                                  }}
                                >
                                  Resolve
                                </Button>
                              ) : (
                                <span className="cell-detail">Resolved</span>
                              )}
                            </td>
                          ) : null}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
              {!canManage ? (
                <p className="field-hint">
                  Scan and resolve actions need the remediation.manage permission.
                </p>
              ) : null}
            </div>
          </Card>
        </>
      )}
    </section>
  );
}
