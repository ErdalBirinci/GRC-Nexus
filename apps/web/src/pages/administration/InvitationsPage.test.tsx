import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { stubAdminApi, testRoleIds } from "../../test/mockAdminApi";
import { renderApp } from "../../test/renderApp";

const pendingInvitationId = "eeeeeeee-eeee-4eee-8eee-000000000001";

describe("InvitationsPage", () => {
  it("lists invitations and creates one with the OIDC CSRF token", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/invitations"]);

    expect(await screen.findByRole("heading", { name: "Invite a user" })).toBeInTheDocument();
    expect(await screen.findByText("new.hire@synthetic-acme.test")).toBeInTheDocument();
    expect(screen.getByText("expired.invite@synthetic-acme.test")).toBeInTheDocument();
    expect(screen.getByText("joined.person@synthetic-acme.test")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Email"), "Invitee@Example.Test");
    await user.selectOptions(screen.getByLabelText("Role"), testRoleIds.auditor);
    await user.click(screen.getByRole("button", { name: "Create invitation" }));

    const linkInput = await screen.findByLabelText("Invitation link");
    expect(linkInput).toHaveValue(
      `${window.location.origin}/invitations/accept#token=synthetic-invite-token-1`,
    );
    expect(linkInput).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Invitation link ready for Invitee@Example.Test.",
    );
    expect(screen.getByText("One-time invitation link")).toBeInTheDocument();
    expect(screen.getByText(/only a hash of the token is stored/i)).toBeInTheDocument();
    const table = await screen.findByRole("region", { name: "Invitations table" });
    expect(within(table).getByText("Invitee@Example.Test")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("");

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

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    await user.click(screen.getByRole("button", { name: "Copy link" }));
    expect(writeText).toHaveBeenCalledWith(
      `${window.location.origin}/invitations/accept#token=synthetic-invite-token-1`,
    );
    expect(await screen.findByRole("button", { name: "Link copied" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Invitation link copied.");

    await user.click(screen.getByRole("button", { name: "Dismiss link" }));
    expect(screen.queryByLabelText("Invitation link")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent("Invitation link dismissed.");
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

    const linkInput = await screen.findByLabelText("Invitation link");
    expect(linkInput).toHaveValue(
      `${window.location.origin}/invitations/accept#token=synthetic-invite-token-1`,
    );
    expect(linkInput).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Invitation link resent for new.hire@synthetic-acme.test.",
    );
    const resendCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith(`/invitations/${pendingInvitationId}/resend`) &&
        init?.method === "POST",
    );
    expect(resendCall).toBeDefined();
    expect(new Headers(resendCall?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");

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
      expect(screen.queryByLabelText("Invitation link")).not.toBeInTheDocument();
    });
    const table = screen.getByRole("region", { name: "Invitations table" });
    expect(table).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent("Invitation revoked.");
    const row = within(table).getByText("new.hire@synthetic-acme.test").closest("tr");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("Revoked")).toBeInTheDocument();
    expect(
      within(row as HTMLElement).queryByRole("button", { name: /Revoke invitation/ }),
    ).not.toBeInTheDocument();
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
    await user.click(screen.getByRole("button", { name: "Create invitation" }));

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Invitation could not be created")).toBeInTheDocument();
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
});
