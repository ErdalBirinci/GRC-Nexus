import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useRef, useState, type FormEvent } from "react";

import {
  createInvitation,
  fetchInvitations,
  fetchRoles,
  resendInvitation,
  revokeInvitation,
  type Invitation,
  type InvitationEmailDelivery,
  type InvitationEmailDeliveryStatus,
  type InvitationInput,
  type InvitationStatus,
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

function emailDeliveryTone(
  status: InvitationEmailDeliveryStatus,
): "neutral" | "success" | "warning" | "info" {
  switch (status) {
    case "delivered":
      return "success";
    case "failed":
    case "retrying":
      return "warning";
    case "queued":
    case "sending":
      return "info";
    case "cancelled":
    case "not_queued":
      return "neutral";
  }
}

function emailDeliveryLabel(status: InvitationEmailDeliveryStatus): string {
  switch (status) {
    case "queued":
      return "Queued";
    case "sending":
      return "Sending";
    case "retrying":
      return "Retrying";
    case "delivered":
      return "SMTP accepted";
    case "failed":
      return "Failed";
    case "cancelled":
      return "Cancelled";
    case "not_queued":
      return "Not queued";
  }
}

function emailDeliveryHint(
  delivery: InvitationEmailDelivery,
  invitationStatus: InvitationStatus,
): string | null {
  if (delivery.status === "queued") {
    return "Waiting for the email worker.";
  }
  if (delivery.status === "sending") {
    return "Sending now.";
  }
  if (delivery.status === "retrying") {
    return "Next step: Wait for the automatic retry. If it still fails, resend the invitation.";
  }
  if (delivery.status === "failed") {
    if (delivery.last_error_code === "transient_delivery_exhausted") {
      return "Next step: Check the SMTP relay settings, then resend the invitation.";
    }
    if (delivery.last_error_code === "delivery_lease_expired") {
      return "Next step: Resend the invitation.";
    }
    if (delivery.last_error_code === "invitation_context_missing") {
      return "Next step: Resend the invitation or create a new one.";
    }
    return "Next step: Check the SMTP relay settings and the recipient address, then resend the invitation.";
  }
  if (delivery.status === "cancelled") {
    if (delivery.last_error_code === "email_address_suppressed") {
      return "Next step: Use a different email address. This address is blocked for new invitations and resends.";
    }
    if (delivery.last_error_code === "invitation_expired" || invitationStatus === "expired") {
      return "Next step: Resend the invitation to send a new link.";
    }
    if (delivery.last_error_code === "invitation_revoked" || invitationStatus === "revoked") {
      return "Next step: Create a new invitation to contact this person again.";
    }
    return "Next step: Resend the invitation if it is still needed.";
  }
  if (delivery.status === "delivered") {
    return "The email relay accepted this message. Final mailbox delivery is not confirmed.";
  }
  if (delivery.status === "not_queued") {
    if (invitationStatus === "pending" || invitationStatus === "expired") {
      return "Next step: Resend the invitation.";
    }
  }
  return null;
}

export function InvitationsPage() {
  const { organizationId, csrfToken } = useAdminContext();
  const queryClient = useQueryClient();
  const fieldId = useId();
  const emailInputRef = useRef<HTMLInputElement>(null);
  const tableRegionRef = useRef<HTMLDivElement>(null);
  const [email, setEmail] = useState("");
  const [roleId, setRoleId] = useState("");
  const [sentInvitation, setSentInvitation] = useState<{ id: string; email: string } | null>(null);
  const [announcement, setAnnouncement] = useState("");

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
      setSentInvitation({ id: created.id, email: created.email });
      setAnnouncement(`Invitation email queued for ${created.email}.`);
      emailInputRef.current?.focus();
      invalidateInvitationData();
    },
    onError: () => {
      setSentInvitation(null);
      invalidateInvitationData();
    },
  });

  const resendMutation = useMutation({
    mutationFn: (invitationId: string) => resendInvitation(organizationId, invitationId, csrfToken),
    onSuccess: (resent) => {
      setSentInvitation({ id: resent.id, email: resent.email });
      setAnnouncement(`Invitation email resend queued for ${resent.email}.`);
      invalidateInvitationData();
    },
    onError: () => {
      setSentInvitation(null);
      invalidateInvitationData();
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (invitationId: string) => revokeInvitation(organizationId, invitationId, csrfToken),
    onSuccess: (_data, invitationId) => {
      setSentInvitation((current) => (current?.id === invitationId ? null : current));
      setAnnouncement("Invitation revoked.");
      tableRegionRef.current?.focus();
      invalidateInvitationData();
    },
    onError: () => {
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
    setSentInvitation(null);
    setAnnouncement("");
    createMutation.mutate({ email: trimmedEmail, role_id: roleId });
  };

  return (
    <section className="admin-section" aria-labelledby="invitations-heading">
      <div className="admin-section-header">
        <div>
          <h2 id="invitations-heading">Invitations</h2>
          <p>
            Invite people to this organization with one role. GRC Nexus emails each invited user a
            single-use link that expires and can be resent or revoked.
          </p>
        </div>
      </div>

      <p className="sr-only" role="status">
        {announcement}
      </p>

      {sentInvitation ? (
        <Alert tone="info" title="Invitation email queued">
          <p>
            We queued a single-use invitation link to <strong>{sentInvitation.email}</strong>. Ask
            the recipient to check their inbox or spam folder.
          </p>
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
                  GRC Nexus emails the invited user a single-use link. When they accept it, they
                  become a member with the selected role. You cannot invite users to roles with
                  permissions you do not possess.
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
                    title="Invitation could not be sent"
                    error={createMutation.error}
                  />
                ) : null}

                <div className="form-actions">
                  <Button
                    type="submit"
                    size="sm"
                    disabled={createMutation.isPending || !email.trim() || !roleId}
                  >
                    {createMutation.isPending ? "Sending..." : "Send invitation"}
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
                    <th scope="col">Email delivery</th>
                    <th scope="col">Expires</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {invitations.map((invitation: Invitation) => {
                    const delivery = invitation.email_delivery;
                    const deliveryHint = emailDeliveryHint(delivery, invitation.status);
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
                          <StatusBadge tone={emailDeliveryTone(delivery.status)}>
                            {emailDeliveryLabel(delivery.status)}
                          </StatusBadge>
                          {delivery.status === "delivered" && delivery.sent_at ? (
                            <p className="cell-subtle">Sent {formatTimestamp(delivery.sent_at)}</p>
                          ) : null}
                          {(delivery.status === "failed" || delivery.status === "retrying") &&
                          delivery.attempts > 0 ? (
                            <p className="cell-subtle">
                              {delivery.attempts === 1
                                ? "1 attempt failed."
                                : `${delivery.attempts} attempts failed.`}
                            </p>
                          ) : null}
                          {deliveryHint ? <p className="cell-subtle">{deliveryHint}</p> : null}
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
                                  setSentInvitation(null);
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
                                  setSentInvitation((current) =>
                                    current?.id === invitation.id ? null : current,
                                  );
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
