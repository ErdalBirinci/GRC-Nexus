import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import {
  clearFailedEmailAddressSuppression,
  fetchFailedEmailAddresses,
  type EmailBounceType,
  type FailedEmailAddress,
} from "../../api/administration";
import { ApiErrorAlert } from "../../components/ApiErrorAlert";
import { Button } from "../../components/Button";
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

function bounceLabel(bounceType: EmailBounceType): string {
  return bounceType === "hard" ? "Hard bounce" : "Soft bounce";
}

function bounceTone(bounceType: EmailBounceType): "warning" | "info" {
  return bounceType === "hard" ? "warning" : "info";
}

function nextStepHint(address: FailedEmailAddress): string {
  if (address.suppressed) {
    return "Next step: Use a different email address. This address is blocked for new invitations and resends.";
  }
  if (address.bounce_type === "hard") {
    return "Next step: Suppression was cleared. You can send a new invitation or resend it. A hard bounce may happen again.";
  }
  return "Next step: You can resend the invitation. Repeated soft bounces may indicate a mailbox problem.";
}

function clearedDetails(address: FailedEmailAddress): string | null {
  if (address.suppressed || address.bounce_type !== "hard") {
    return null;
  }
  if (!address.suppression_cleared_at) {
    return null;
  }
  const clearedBy = address.suppression_cleared_by_display_name ?? "an administrator";
  return `Cleared by ${clearedBy} on ${formatTimestamp(address.suppression_cleared_at)}. The block applies only to this organization.`;
}

export function FailedAddressesPage() {
  const { organizationId, csrfToken, permissions } = useAdminContext();
  const queryClient = useQueryClient();
  const tableRegionRef = useRef<HTMLDivElement>(null);
  const [announcement, setAnnouncement] = useState("");
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const canManage = permissions?.includes("user.manage") ?? false;

  const addressesQuery = useQuery({
    queryKey: ["admin", "failed-email-addresses", organizationId],
    queryFn: () => fetchFailedEmailAddresses(organizationId),
    retry: false,
  });

  const invalidateFailedAddressData = () => {
    void queryClient.invalidateQueries({
      queryKey: ["admin", "failed-email-addresses", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "audit", organizationId],
    });
  };

  const clearMutation = useMutation({
    mutationFn: (failedAddressId: string) =>
      clearFailedEmailAddressSuppression(organizationId, failedAddressId, csrfToken),
    onSuccess: (cleared) => {
      setConfirmingId(null);
      setAnnouncement(`Email suppression cleared for ${cleared.email}.`);
      tableRegionRef.current?.focus();
      invalidateFailedAddressData();
    },
    onError: () => {
      setConfirmingId(null);
      invalidateFailedAddressData();
    },
  });

  const addresses = addressesQuery.data ?? [];

  return (
    <section className="admin-section" aria-labelledby="failed-addresses-heading">
      <div className="admin-section-header">
        <div>
          <h2 id="failed-addresses-heading">Failed addresses</h2>
          <p>
            Review invitation email addresses that bounced. Hard bounces are suppressed and block
            new invitations and resends to that address in this organization. Soft bounces are
            recorded but do not block email. Users with user.manage can clear a hard bounce block
            after confirmation; the bounce record stays and the change is written to the audit log.
          </p>
        </div>
      </div>

      <p className="sr-only" role="status">
        {announcement}
      </p>

      {clearMutation.isError ? (
        <ApiErrorAlert
          title="Email suppression could not be cleared"
          error={clearMutation.error}
          hint="This action needs the user.manage permission."
        />
      ) : null}

      {addressesQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading failed email addresses...
        </p>
      ) : null}

      {addressesQuery.isError ? (
        <ApiErrorAlert
          title="Failed email addresses could not be loaded"
          error={addressesQuery.error}
          hint="This screen needs the user.read permission."
        />
      ) : null}

      {addressesQuery.isSuccess && addresses.length === 0 ? (
        <p className="empty-state">No failed invitation email addresses for this organization.</p>
      ) : null}

      {addressesQuery.isSuccess && addresses.length > 0 ? (
        <div
          ref={tableRegionRef}
          className="table-wrap"
          role="region"
          aria-label="Failed email addresses table"
          tabIndex={0}
        >
          <table className="data-table">
            <caption className="sr-only">Failed invitation email addresses</caption>
            <thead>
              <tr>
                <th scope="col">Email address</th>
                <th scope="col">Bounce type</th>
                <th scope="col">Status</th>
                <th scope="col">Reason</th>
                <th scope="col">Bounces</th>
                <th scope="col">Last bounce</th>
                <th scope="col">Next step</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {addresses.map((address) => {
                const clearing = clearMutation.isPending && clearMutation.variables === address.id;
                const confirming = confirmingId === address.id;
                const cleared = clearedDetails(address);
                return (
                  <tr key={address.id}>
                    <td>
                      <p className="cell-primary">{address.email}</p>
                    </td>
                    <td>
                      <StatusBadge tone={bounceTone(address.bounce_type)}>
                        {bounceLabel(address.bounce_type)}
                      </StatusBadge>
                    </td>
                    <td>
                      <StatusBadge tone={address.suppressed ? "warning" : "neutral"}>
                        {address.suppressed ? "Suppressed" : "Not suppressed"}
                      </StatusBadge>
                      {cleared ? <p className="cell-subtle">{cleared}</p> : null}
                    </td>
                    <td>
                      <span className="role-badge">{address.reason_code ?? "Unspecified"}</span>
                    </td>
                    <td>{address.bounce_count}</td>
                    <td>
                      <time dateTime={address.last_bounced_at}>
                        {formatTimestamp(address.last_bounced_at)}
                      </time>
                      <p className="cell-subtle">
                        First bounced {formatTimestamp(address.first_bounced_at)}
                      </p>
                    </td>
                    <td>
                      <p className="cell-subtle">{nextStepHint(address)}</p>
                    </td>
                    <td>
                      <div className="table-actions">
                        {address.suppressed && canManage ? (
                          confirming ? (
                            <>
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-label={`Confirm clear suppression for ${address.email}`}
                                disabled={clearing}
                                onClick={() => {
                                  clearMutation.reset();
                                  clearMutation.mutate(address.id);
                                }}
                              >
                                {clearing ? "Clearing..." : "Confirm clear"}
                              </Button>
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-label={`Cancel clear suppression for ${address.email}`}
                                disabled={clearing}
                                onClick={() => setConfirmingId(null)}
                              >
                                Cancel
                              </Button>
                            </>
                          ) : (
                            <Button
                              variant="secondary"
                              size="sm"
                              aria-label={`Clear suppression for ${address.email}`}
                              onClick={() => setConfirmingId(address.id)}
                            >
                              Clear suppression
                            </Button>
                          )
                        ) : (
                          <span className="cell-subtle">
                            {address.suppressed && permissions !== null
                              ? "Requires user.manage"
                              : "No actions"}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
