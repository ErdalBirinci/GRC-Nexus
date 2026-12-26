import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import {
  approvalResourceTypes,
  approvalStatuses,
  createApproval,
  decideApproval,
  fetchApprovals,
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  type ApprovalDecision,
  type ApprovalResourceType,
  type ApprovalStatus,
} from "../api/notifications";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

function labelFor(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function safeLinkPath(value: string | null): string | null {
  return value && value.startsWith("/") && !value.startsWith("//") ? value : null;
}

export function NotificationsPage() {
  const queryClient = useQueryClient();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [approvalFilter, setApprovalFilter] = useState<ApprovalStatus | "">("pending");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [requestResourceType, setRequestResourceType] = useState<ApprovalResourceType>("document");
  const [requestResourceId, setRequestResourceId] = useState("");
  const [requestTitle, setRequestTitle] = useState("");
  const [requestReason, setRequestReason] = useState("");
  const canApprove = access.can("approval.decide");

  const notificationsQuery = useQuery({
    queryKey: ["notifications", access.organizationId, access.identity, unreadOnly],
    queryFn: () => fetchNotifications(access.organizationId, { unreadOnly, limit: 50 }),
    enabled: Boolean(access.organizationId && access.session),
    retry: false,
  });

  const approvalsQuery = useQuery({
    queryKey: ["approvals", access.organizationId, access.identity, approvalFilter],
    queryFn: () => fetchApprovals(access.organizationId, approvalFilter),
    enabled: Boolean(access.organizationId && canApprove),
    retry: false,
  });

  const markReadMutation = useMutation({
    mutationFn: (notificationId: string) =>
      markNotificationRead(access.organizationId, notificationId, access.csrfToken),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  const markAllMutation = useMutation({
    mutationFn: () => markAllNotificationsRead(access.organizationId, access.csrfToken),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  const requestMutation = useMutation({
    mutationFn: () =>
      createApproval(
        access.organizationId,
        {
          resource_type: requestResourceType,
          resource_id: requestResourceId.trim(),
          title: requestTitle.trim(),
          reason: requestReason.trim(),
        },
        access.csrfToken,
      ),
    onSuccess: async () => {
      setRequestResourceId("");
      setRequestTitle("");
      setRequestReason("");
      await queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
  });

  const decisionMutation = useMutation({
    mutationFn: (variables: { approvalId: string; decision: ApprovalDecision }) =>
      decideApproval(
        access.organizationId,
        variables.approvalId,
        {
          decision: variables.decision,
          note: (notes[variables.approvalId] ?? "").trim(),
        },
        access.csrfToken,
      ),
    onSuccess: async (_data, variables) => {
      setNotes((current) => ({ ...current, [variables.approvalId]: "" }));
      await queryClient.invalidateQueries({ queryKey: ["approvals"] });
      await queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  const handleRequestSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!requestResourceId.trim() || !requestTitle.trim() || !requestReason.trim()) {
      return;
    }
    requestMutation.mutate();
  };

  const notifications = notificationsQuery.data;
  const approvals = approvalsQuery.data ?? [];

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">In-app notifications</p>
          <h1>Notifications and approvals</h1>
          <p className="page-lede">
            Review updates for your membership and handle approval requests when you hold the
            approval decision permission.
          </p>
        </div>
        <span className="meta-chip">Synthetic demo data</span>
      </header>

      <Alert tone="info" title="Synthetic demo data" className="mt-6">
        Notifications are in-app records only. This local build does not send external messages for
        approval events.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="notifications-organization">Organization</label>
            <select
              id="notifications-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setApprovalFilter("pending");
                requestMutation.reset();
                decisionMutation.reset();
              }}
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
          {access.session ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="admin-session-user">
                Signed in as <strong>{access.session.user.display_name}</strong>
              </p>
            </div>
          ) : null}
        </div>
      </Card>

      <Card aria-labelledby={`${fieldId}-notifications-heading`}>
        <div className="card-header">
          <div>
            <h2 id={`${fieldId}-notifications-heading`} className="card-title">
              Your notifications
            </h2>
            <p className="card-description">
              {notifications
                ? `${notifications.unread_count} unread notification(s).`
                : "Loading notifications..."}
            </p>
          </div>
          <div className="form-actions">
            <Button
              size="sm"
              variant={unreadOnly ? "primary" : "secondary"}
              aria-pressed={unreadOnly}
              onClick={() => setUnreadOnly((value) => !value)}
            >
              Unread only
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={
                markAllMutation.isPending ||
                !access.csrfToken ||
                !notifications ||
                notifications.unread_count === 0
              }
              onClick={() => markAllMutation.mutate()}
            >
              Mark all read
            </Button>
          </div>
        </div>
        <div className="card-body">
          {!access.session ? (
            <Alert tone="info" title="Sign in required">
              Sign in to view notifications for your membership.
            </Alert>
          ) : null}
          {notificationsQuery.isPending && access.session ? (
            <p className="loading-note" role="status">
              Loading notifications...
            </p>
          ) : null}
          {markReadMutation.isError ? (
            <ApiErrorAlert
              title="Notification could not be marked read"
              error={markReadMutation.error}
            />
          ) : null}
          {markAllMutation.isError ? (
            <ApiErrorAlert
              title="Notifications could not be updated"
              error={markAllMutation.error}
            />
          ) : null}
          {notificationsQuery.isError ? (
            <ApiErrorAlert
              title="Notifications could not be loaded"
              error={notificationsQuery.error}
            />
          ) : null}
          {notifications && notifications.items.length === 0 ? (
            <p className="empty-state">No notifications to show.</p>
          ) : null}
          {notifications && notifications.items.length > 0 ? (
            <ul className="report-item-list">
              {notifications.items.map((notification) => {
                const linkPath = safeLinkPath(notification.link_path);
                return (
                  <li key={notification.id} className="report-item-row">
                    <div>
                      <p className="cell-primary">{notification.title}</p>
                      <p>{notification.body}</p>
                      <p className="cell-subtle">
                        {formatTimestamp(notification.created_at)}
                        {notification.category ? ` · ${labelFor(notification.category)}` : ""}
                        {notification.read_at ? "" : " · Unread"}
                      </p>
                      {linkPath ? (
                        <Link className="text-link" to={linkPath}>
                          Open related record
                        </Link>
                      ) : null}
                    </div>
                    <div className="report-item-meta">
                      {notification.read_at ? (
                        <StatusBadge tone="neutral">Read</StatusBadge>
                      ) : (
                        <>
                          <StatusBadge tone="info">Unread</StatusBadge>
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={markReadMutation.isPending || !access.csrfToken}
                            aria-label={`Mark "${notification.title}" as read`}
                            onClick={() => markReadMutation.mutate(notification.id)}
                          >
                            Mark read
                          </Button>
                        </>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>
      </Card>

      <Card aria-labelledby={`${fieldId}-request-heading`}>
        <div className="card-header">
          <div>
            <h2 id={`${fieldId}-request-heading`} className="card-title">
              Request an approval
            </h2>
            <p className="card-description">
              Create a pending approval request for an existing record in this organization.
              Approvers receive an in-app notification.
            </p>
          </div>
        </div>
        <div className="card-body">
          <form className="form-grid" aria-label="Approval request" onSubmit={handleRequestSubmit}>
            <div className="form-row">
              <div className="field">
                <label htmlFor={`${fieldId}-resource-type`}>Record type</label>
                <select
                  id={`${fieldId}-resource-type`}
                  className="select"
                  value={requestResourceType}
                  onChange={(event) =>
                    setRequestResourceType(event.target.value as ApprovalResourceType)
                  }
                >
                  {approvalResourceTypes.map((value) => (
                    <option key={value} value={value}>
                      {labelFor(value)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor={`${fieldId}-resource-id`}>Record ID</label>
                <input
                  id={`${fieldId}-resource-id`}
                  className="input"
                  required
                  value={requestResourceId}
                  placeholder="UUID of the record"
                  onChange={(event) => setRequestResourceId(event.target.value)}
                />
              </div>
            </div>
            <div className="field">
              <label htmlFor={`${fieldId}-request-title`}>Title</label>
              <input
                id={`${fieldId}-request-title`}
                className="input"
                required
                maxLength={300}
                value={requestTitle}
                onChange={(event) => setRequestTitle(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor={`${fieldId}-request-reason`}>Reason</label>
              <textarea
                id={`${fieldId}-request-reason`}
                className="textarea"
                required
                maxLength={4000}
                rows={3}
                value={requestReason}
                onChange={(event) => setRequestReason(event.target.value)}
              />
            </div>
            {requestMutation.isError ? (
              <ApiErrorAlert
                title="Approval request could not be created"
                error={requestMutation.error}
              />
            ) : null}
            <div className="form-actions">
              <Button type="submit" disabled={requestMutation.isPending || !access.csrfToken}>
                {requestMutation.isPending ? "Submitting..." : "Submit approval request"}
              </Button>
            </div>
          </form>
        </div>
      </Card>

      <Card aria-labelledby={`${fieldId}-approvals-heading`}>
        <div className="card-header">
          <div>
            <h2 id={`${fieldId}-approvals-heading`} className="card-title">
              Approval queue
            </h2>
            <p className="card-description">
              Decide pending approval requests. You cannot decide a request that you created.
            </p>
          </div>
          {canApprove ? (
            <div className="field">
              <label htmlFor={`${fieldId}-approval-filter`}>Status filter</label>
              <select
                id={`${fieldId}-approval-filter`}
                className="select"
                value={approvalFilter}
                onChange={(event) => setApprovalFilter(event.target.value as ApprovalStatus | "")}
              >
                <option value="">All statuses</option>
                {approvalStatuses.map((value) => (
                  <option key={value} value={value}>
                    {labelFor(value)}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
        </div>
        <div className="card-body">
          {access.permissionsQuery.isPending ? (
            <p className="loading-note" role="status">
              Loading approval permissions...
            </p>
          ) : null}
          {access.permissionsQuery.isSuccess && !canApprove ? (
            <Alert tone="info" title="Approval decision permission required">
              The approval queue and decisions need the approval.decide permission.
            </Alert>
          ) : null}
          {canApprove && approvalsQuery.isPending ? (
            <p className="loading-note" role="status">
              Loading approval requests...
            </p>
          ) : null}
          {approvalsQuery.isError ? (
            <ApiErrorAlert
              title="Approval requests could not be loaded"
              error={approvalsQuery.error}
            />
          ) : null}
          {decisionMutation.isError ? (
            <ApiErrorAlert
              title="Approval decision could not be saved"
              error={decisionMutation.error}
            />
          ) : null}
          {canApprove && approvalsQuery.isSuccess && approvals.length === 0 ? (
            <p className="empty-state">No approval requests match the current filter.</p>
          ) : null}
          {canApprove && approvals.length > 0 ? (
            <ul className="report-item-list">
              {approvals.map((approval) => (
                <li key={approval.id} className="report-item-row">
                  <div>
                    <p className="cell-primary">{approval.title}</p>
                    <p>{approval.reason}</p>
                    <p className="cell-subtle">
                      {labelFor(approval.resource_type)} · {approval.resource_id} · requested by{" "}
                      {approval.requested_by.display_name}
                    </p>
                    <p className="cell-subtle">{formatTimestamp(approval.created_at)}</p>
                    {approval.decision_note ? (
                      <p className="cell-subtle">Decision note: {approval.decision_note}</p>
                    ) : null}
                    {approval.status === "pending" ? (
                      <div className="field">
                        <label htmlFor={`${fieldId}-note-${approval.id}`}>Decision note</label>
                        <input
                          id={`${fieldId}-note-${approval.id}`}
                          className="input"
                          value={notes[approval.id] ?? ""}
                          maxLength={2000}
                          onChange={(event) =>
                            setNotes((current) => ({
                              ...current,
                              [approval.id]: event.target.value,
                            }))
                          }
                        />
                      </div>
                    ) : null}
                  </div>
                  <div className="report-item-meta">
                    <StatusBadge
                      tone={
                        approval.status === "approved"
                          ? "success"
                          : approval.status === "rejected"
                            ? "warning"
                            : "info"
                      }
                    >
                      {labelFor(approval.status)}
                    </StatusBadge>
                    {approval.status === "pending" ? (
                      <div className="table-actions">
                        <Button
                          size="sm"
                          disabled={
                            decisionMutation.isPending ||
                            !access.csrfToken ||
                            !(notes[approval.id] ?? "").trim()
                          }
                          aria-label={`Approve "${approval.title}"`}
                          onClick={() =>
                            decisionMutation.mutate({
                              approvalId: approval.id,
                              decision: "approved",
                            })
                          }
                        >
                          Approve
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={
                            decisionMutation.isPending ||
                            !access.csrfToken ||
                            !(notes[approval.id] ?? "").trim()
                          }
                          aria-label={`Reject "${approval.title}"`}
                          onClick={() =>
                            decisionMutation.mutate({
                              approvalId: approval.id,
                              decision: "rejected",
                            })
                          }
                        >
                          Reject
                        </Button>
                      </div>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </Card>
    </>
  );
}
