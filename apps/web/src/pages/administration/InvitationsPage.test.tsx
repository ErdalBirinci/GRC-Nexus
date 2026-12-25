import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubAdminApi, testRoleIds } from "../../test/mockAdminApi";
import { renderApp } from "../../test/renderApp";

const pendingInvitationId = "eeeeeeee-eeee-4eee-8eee-000000000001";

describe("InvitationsPage", () => {
  it("lists invitations and queues a new invitation email with the OIDC CSRF token", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/invitations"]);

    expect(await screen.findByRole("heading", { name: "Invite a user" })).toBeInTheDocument();
    expect(await screen.findByText("new.hire@synthetic-acme.test")).toBeInTheDocument();
    expect(screen.getByText("expired.invite@synthetic-acme.test")).toBeInTheDocument();
    expect(screen.getByText("joined.person@synthetic-acme.test")).toBeInTheDocument();
    const initialTable = await screen.findByRole("region", { name: "Invitations table" });
    expect(within(initialTable).getByText("Email delivery")).toBeInTheDocument();
    const failedRow = within(initialTable)
      .getByText("expired.invite@synthetic-acme.test")
      .closest("tr");
    expect(failedRow).not.toBeNull();
    expect(within(failedRow as HTMLElement).getByText("Failed")).toBeInTheDocument();
    expect(within(failedRow as HTMLElement).getByText("1 attempt failed.")).toBeInTheDocument();
    expect(
      within(failedRow as HTMLElement).getByText(
        "Next step: Check the SMTP relay settings and the recipient address, then resend the invitation.",
      ),
    ).toBeInTheDocument();
    expect(within(initialTable).getAllByText("SMTP accepted").length).toBeGreaterThan(0);
    expect(
      within(initialTable).getAllByText(
        "The email relay accepted this message. Final mailbox delivery is not confirmed.",
      ).length,
    ).toBeGreaterThan(0);

    await user.type(screen.getByLabelText("Email"), "Invitee@Example.Test");
    await user.selectOptions(screen.getByLabelText("Role"), testRoleIds.auditor);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByText("Invitation email queued")).toBeInTheDocument();
    expect(screen.getByText(/We queued a single-use invitation link to/i)).toBeInTheDocument();
    expect(screen.queryByLabelText("Invitation link")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Copy link/i })).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Invitation email queued for Invitee@Example.Test.",
    );
    const table = await screen.findByRole("region", { name: "Invitations table" });
    expect(within(table).getByText("Invitee@Example.Test")).toBeInTheDocument();
    const createdRow = within(table).getByText("Invitee@Example.Test").closest("tr");
    expect(createdRow).not.toBeNull();
    expect(within(createdRow as HTMLElement).getByText("Queued")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("");
    expect(screen.getByLabelText("Email")).toHaveFocus();

    const call = fetchMock.mock.calls.find(
      ([input, init]) => String(input).endsWith("/invitations") && init?.method === "POST",
    );
    expect(call).toBeDefined();
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      email: "Invitee@Example.Test",
      role_id: testRoleIds.auditor,
    });
  });

  it("resends and revokes invitations with CSRF protection", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/invitations"]);

    await screen.findByText("new.hire@synthetic-acme.test");
    expect(
      screen.queryByRole("button", {
        name: "Resend invitation for joined.person@synthetic-acme.test",
      }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: "Revoke invitation for expired.invite@synthetic-acme.test",
      }),
    ).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", {
        name: "Resend invitation for new.hire@synthetic-acme.test",
      }),
    );

    expect(await screen.findByText("Invitation email queued")).toBeInTheDocument();
    expect(screen.getByText(/We queued a single-use invitation link to/i)).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Invitation email resend queued for new.hire@synthetic-acme.test.",
    );
    const resendCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith(`/invitations/${pendingInvitationId}/resend`) &&
        init?.method === "POST",
    );
    expect(resendCall).toBeDefined();
    expect(new Headers(resendCall?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    await waitFor(() => {
      const table = screen.getByRole("region", { name: "Invitations table" });
      const row = within(table).getByText("new.hire@synthetic-acme.test").closest("tr");
      expect(row).not.toBeNull();
      expect(within(row as HTMLElement).getByText("Queued")).toBeInTheDocument();
    });

    await user.click(
      screen.getByRole("button", {
        name: "Revoke invitation for new.hire@synthetic-acme.test",
      }),
    );

    await waitFor(() => {
      const revokeCall = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/invitations/${pendingInvitationId}/revoke`) &&
          init?.method === "POST",
      );
      expect(revokeCall).toBeDefined();
      expect(new Headers(revokeCall?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    });
    await waitFor(() => {
      expect(screen.queryByText("Invitation email queued")).not.toBeInTheDocument();
    });
    const table = screen.getByRole("region", { name: "Invitations table" });
    expect(table).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent("Invitation revoked.");
    const row = within(table).getByText("new.hire@synthetic-acme.test").closest("tr");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("Revoked")).toBeInTheDocument();
    expect(within(row as HTMLElement).getByText("Cancelled")).toBeInTheDocument();
    expect(
      within(row as HTMLElement).getByText(
        "Next step: Create a new invitation to contact this person again.",
      ),
    ).toBeInTheDocument();
    expect(
      within(row as HTMLElement).queryByRole("button", { name: /Revoke invitation/ }),
    ).not.toBeInTheDocument();
  });

  it("tells the user to use a different address when a bounce cancels a queued email", async () => {
    stubAdminApi({
      session: true,
      invitations: [
        {
          id: pendingInvitationId,
          email: "suppressed.bounce@synthetic-acme.test",
          role: { id: testRoleIds.member, name: "Member" },
          status: "pending",
          email_delivery: {
            status: "cancelled",
            attempts: 1,
            last_error_code: "email_address_suppressed",
            next_attempt_at: null,
            sent_at: null,
          },
          invited_by_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
          expires_at: "2026-01-11T09:00:00Z",
          accepted_at: null,
          revoked_at: null,
          created_at: "2026-01-04T09:00:00Z",
          updated_at: "2026-01-04T09:00:00Z",
        },
      ],
    });
    renderApp(["/administration/invitations"]);

    const row = (await screen.findByText("suppressed.bounce@synthetic-acme.test")).closest("tr");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("Cancelled")).toBeInTheDocument();
    expect(
      within(row as HTMLElement).getByText(
        "Next step: Use a different email address. This address is blocked for new invitations and resends.",
      ),
    ).toBeInTheDocument();
  });

  it("shows list and create errors with request IDs", async () => {
    stubAdminApi({
      session: true,
      invitationCreateError: {
        status: 403,
        code: "permission_denied",
        message: "You cannot invite users to roles with permissions you do not possess.",
        requestId: "req-invite-denied",
      },
    });
    const { user, unmount } = renderApp(["/administration/invitations"]);

    await screen.findByRole("heading", { name: "Invite a user" });
    await user.type(screen.getByLabelText("Email"), "denied@example.test");
    await user.selectOptions(screen.getByLabelText("Role"), testRoleIds.auditor);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Invitation could not be sent")).toBeInTheDocument();
    expect(within(alert).getByText("req-invite-denied")).toBeInTheDocument();
    expect(
      within(alert).getByText(
        "You cannot invite users to roles with permissions you do not possess.",
      ),
    ).toBeInTheDocument();
    unmount();

    stubAdminApi({
      session: true,
      invitationsError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-invite-list-denied",
      },
    });
    renderApp(["/administration/invitations"]);
    const listAlert = await screen.findByRole("alert");
    expect(within(listAlert).getByText("Invitations could not be loaded")).toBeInTheDocument();
    expect(within(listAlert).getByText("req-invite-list-denied")).toBeInTheDocument();
  });

  it("shows a resend cooldown error with its retry wait and request ID", async () => {
    stubAdminApi({
      session: true,
      invitationResendError: {
        status: 429,
        code: "invitation_resend_cooldown",
        message: "This invitation email was queued recently. Try again in 42 seconds.",
        requestId: "req-invite-resend-cooldown",
      },
    });
    const { user } = renderApp(["/administration/invitations"]);

    await screen.findByText("new.hire@synthetic-acme.test");
    await user.click(
      screen.getByRole("button", {
        name: "Resend invitation for new.hire@synthetic-acme.test",
      }),
    );

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Invitation could not be resent")).toBeInTheDocument();
    expect(within(alert).getByText("req-invite-resend-cooldown")).toBeInTheDocument();
    expect(
      within(alert).getByText(
        "This invitation email was queued recently. Try again in 42 seconds.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Invitation email queued")).not.toBeInTheDocument();
  });

  it("shows a create failure without showing a manual link", async () => {
    stubAdminApi({
      session: true,
      invitationCreateError: {
        status: 503,
        code: "service_unavailable",
        message: "The service is temporarily unavailable.",
        requestId: "req-invite-email-failed",
      },
    });
    const { user } = renderApp(["/administration/invitations"]);

    await screen.findByRole("heading", { name: "Invite a user" });
    await user.type(screen.getByLabelText("Email"), "retry@example.test");
    await user.selectOptions(screen.getByLabelText("Role"), testRoleIds.member);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Invitation could not be sent")).toBeInTheDocument();
    expect(within(alert).getByText("req-invite-email-failed")).toBeInTheDocument();
    expect(within(alert).getByText("The service is temporarily unavailable.")).toBeInTheDocument();
    expect(screen.queryByText("Invitation email queued")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Invitation link")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("retry@example.test");
  });
});
