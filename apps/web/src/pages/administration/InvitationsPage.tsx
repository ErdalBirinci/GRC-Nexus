import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import {
  createInvitation,
  fetchInvitations,
  fetchRoles,
  resendInvitation,
  revokeInvitation,
  type Invitation,
  type InvitationInput,
  type InvitationStatus,
  type IssuedInvitation,
} from "../../api/administration";
import { Alert } from "../../components/Alert";
import { ApiErrorAlert } from "../../components/ApiErrorAlert";
import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminContext } from "./AdminContext";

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

function invitationLink(token: string): string {
  return `${window.location.origin}/invitations/accept#token=${encodeURIComponent(token)}`;
}

function statusTone(status: InvitationStatus): "neutral" | "success" | "warning" | "info" {
  switch (status) {
    case "pending":
      return "info";
    case "accepted":
      return "success";
    case "expired":
      return "warning";
    case "revoked":
      return "neutral";
  }
}

function statusLabel(status: InvitationStatus): string {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function InvitationsPage() {
  const { organizationId, csrfToken } = useAdminContext();
  const queryClient = useQueryClient();
  const fieldId = useId();
  const linkInputRef = useRef<HTMLInputElement>(null);
  const emailInputRef = useRef<HTMLInputElement>(null);
  const tableRegionRef = useRef<HTMLDivElement>(null);
  const [email, setEmail] = useState("");
  const [roleId, setRoleId] = useState("");
  const [issued, setIssued] = useState<IssuedInvitation | null>(null);
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "unavailable">("idle");
  const [announcement, setAnnouncement] = useState("");

  useEffect(() => {
    if (issued) {
      linkInputRef.current?.focus();
    }
  }, [issued]);

  const catalogQuery = useQuery({
    queryKey: ["admin", "invitations", organizationId],
    queryFn: async () => {
      const [invitations, roles] = await Promise.all([
        fetchInvitations(organizationId),
        fetchRoles(organizationId),
      ]);
      return { invitations, roles };
    },
    retry: false,
  });

  const invalidateInvitationData = () => {
    void queryClient.invalidateQueries({
      queryKey: ["admin", "invitations", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "audit", organizationId],
    });
  };

  const createMutation = useMutation({
    mutationFn: (payload: InvitationInput) => createInvitation(organizationId, payload, csrfToken),
    onSuccess: (created) => {
      setEmail("");
      setIssued(created);
      setCopyStatus("idle");
      setAnnouncement(`Invitation link ready for ${created.email}.`);
      invalidateInvitationData();
    },
  });

  const resendMutation = useMutation({
    mutationFn: (invitationId: string) => resendInvitation(organizationId, invitationId, csrfToken),
    onSuccess: (resent) => {
      setIssued(resent);
      setCopyStatus("idle");
      setAnnouncement(`Invitation link resent for ${resent.email}.`);
      invalidateInvitationData();
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (invitationId: string) => revokeInvitation(organizationId, invitationId, csrfToken),
    onSuccess: (_data, invitationId) => {
      setIssued((current) => (current?.id === invitationId ? null : current));
      setAnnouncement("Invitation revoked.");
      tableRegionRef.current?.focus();
      invalidateInvitationData();
    },
  });

  const invitations = catalogQuery.data?.invitations ?? [];
  const roles = catalogQuery.data?.roles ?? [];

  const handleCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !roleId) {
      return;
    }
    createMutation.reset();
    setAnnouncement("");
    createMutation.mutate({ email: trimmedEmail, role_id: roleId });
  };

  const handleCopy = async () => {
    if (!issued) {
      return;
    }
    setAnnouncement("");
    try {
      if (!navigator.clipboard) {
        throw new Error("Clipboard is not available.");
      }
      await navigator.clipboard.writeText(invitationLink(issued.token));
      setCopyStatus("copied");
      setAnnouncement("Invitation link copied.");
    } catch {
      setCopyStatus("unavailable");
      setAnnouncement("Clipboard access is unavailable. Select and copy the link.");
    }
  };

  return (
    <section className="admin-section" aria-labelledby="invitations-heading">
      <div className="admin-section-header">
        <div>
          <h2 id="invitations-heading">Invitations</h2>
          <p>
            Invite people to this organization with one role. Invitation links are single-use,
            expire, and can be resent or revoked.
          </p>
        </div>
      </div>

      <p className="sr-only" role="status">
        {announcement}
      </p>

      {issued ? (
        <Alert tone="info" title="One-time invitation link">
          <p>
            Share this link with <strong>{issued.email}</strong>. It is shown once and cannot be
            recovered; only a hash of the token is stored. Email delivery is not configured.
          </p>
          <div className="field">
            <label htmlFor={`${fieldId}-issued-link`}>Invitation link</label>
            <input
              ref={linkInputRef}
              id={`${fieldId}-issued-link`}
              className="input"
              readOnly
              value={invitationLink(issued.token)}
              onFocus={(event) => event.currentTarget.select()}
            />
          </div>
          <div className="form-actions">
            <Button variant="secondary" size="sm" onClick={() => void handleCopy()}>
              {copyStatus === "copied" ? "Link copied" : "Copy link"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                emailInputRef.current?.focus();
                setIssued(null);
                setCopyStatus("idle");
                setAnnouncement("Invitation link dismissed.");
              }}
            >
              Dismiss link
            </Button>
          </div>
          {copyStatus === "unavailable" ? (
            <p className="field-hint">Clipboard access is unavailable. Select and copy the link.</p>
          ) : null}
        </Alert>
      ) : null}

      {catalogQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading invitations and roles...
        </p>
      ) : null}

      {catalogQuery.isError ? (
        <ApiErrorAlert
          title="Invitations could not be loaded"
          error={catalogQuery.error}
          hint="This screen needs the user.read and role.read permissions."
        />
      ) : null}

      {catalogQuery.isSuccess ? (
        <>
          <Card aria-labelledby="create-invitation-heading">
            <div className="card-header">
              <div>
                <p className="card-kicker">New invitation</p>
                <h3 id="create-invitation-heading" className="card-title">
                  Invite a user
                </h3>
                <p className="card-description">
                  The accepted invitation creates organization membership with the selected role.
                  You cannot invite users to roles with permissions you do not possess.
                </p>
              </div>
            </div>
            <div className="card-body">
              <form className="form-grid" aria-label="Invite a user" onSubmit={handleCreate}>
                <div className="form-row">
                  <div className="field">
                    <label htmlFor={`${fieldId}-email`}>Email</label>
                    <input
                      ref={emailInputRef}
                      id={`${fieldId}-email`}
                      className="input"
                      type="email"
                      autoComplete="off"
                      maxLength={320}
                      required
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-role`}>Role</label>
                    <select
                      id={`${fieldId}-role`}
                      className="select"
                      required
                      disabled={roles.length === 0}
                      value={roleId}
                      onChange={(event) => setRoleId(event.target.value)}
                    >
                      <option value="">Select a role</option>
                      {roles.map((role) => (
                        <option key={role.id} value={role.id}>
                          {role.name}
                        </option>
                      ))}
                    </select>
                    {roles.length === 0 ? (
                      <p className="field-hint">No roles exist in this organization.</p>
                    ) : null}
                  </div>
                </div>

                {createMutation.isError ? (
                  <ApiErrorAlert
                    title="Invitation could not be created"
                    error={createMutation.error}
                  />
                ) : null}

                <div className="form-actions">
                  <Button
                    type="submit"
                    size="sm"
                    disabled={createMutation.isPending || !email.trim() || !roleId}
                  >
                    {createMutation.isPending ? "Creating..." : "Create invitation"}
                  </Button>
                </div>
              </form>
            </div>
          </Card>

          {resendMutation.isError ? (
            <ApiErrorAlert title="Invitation could not be resent" error={resendMutation.error} />
          ) : null}

          {revokeMutation.isError ? (
            <ApiErrorAlert title="Invitation could not be revoked" error={revokeMutation.error} />
          ) : null}

          {invitations.length === 0 ? (
            <p className="empty-state">No invitations have been created for this organization.</p>
          ) : (
            <div
              ref={tableRegionRef}
              className="table-wrap"
              role="region"
              aria-label="Invitations table"
              tabIndex={0}
            >
              <table className="data-table">
                <caption className="sr-only">Organization invitations</caption>
                <thead>
                  <tr>
                    <th scope="col">Invited email</th>
                    <th scope="col">Role</th>
                    <th scope="col">Status</th>
                    <th scope="col">Expires</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {invitations.map((invitation: Invitation) => {
                    const resending =
                      resendMutation.isPending && resendMutation.variables === invitation.id;
                    const revoking =
                      revokeMutation.isPending && revokeMutation.variables === invitation.id;
                    const canResend =
                      invitation.status === "pending" || invitation.status === "expired";
                    const canRevoke = invitation.status === "pending";
                    return (
                      <tr key={invitation.id}>
                        <td>
                          <p className="cell-primary">{invitation.email}</p>
                          <p className="cell-subtle">
                            Created {formatTimestamp(invitation.created_at)}
                          </p>
                        </td>
                        <td>
                          <span className="role-badge">{invitation.role.name}</span>
                        </td>
                        <td>
                          <StatusBadge tone={statusTone(invitation.status)}>
                            {statusLabel(invitation.status)}
                          </StatusBadge>
                        </td>
                        <td>
                          <time dateTime={invitation.expires_at}>
                            {formatTimestamp(invitation.expires_at)}
                          </time>
                        </td>
                        <td>
                          <div className="table-actions">
                            {canResend ? (
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-label={`Resend invitation for ${invitation.email}`}
                                disabled={resending || revoking}
                                onClick={() => {
                                  resendMutation.reset();
                                  setAnnouncement("");
                                  resendMutation.mutate(invitation.id);
                                }}
                              >
                                {resending ? "Sending..." : "Resend"}
                              </Button>
                            ) : null}
                            {canRevoke ? (
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-label={`Revoke invitation for ${invitation.email}`}
                                disabled={resending || revoking}
                                onClick={() => {
                                  revokeMutation.reset();
                                  revokeMutation.mutate(invitation.id);
                                }}
                              >
                                {revoking ? "Revoking..." : "Revoke"}
                              </Button>
                            ) : null}
                            {!canResend && !canRevoke ? (
                              <span className="cell-subtle">No actions</span>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
