import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubAdminApi } from "../../test/mockAdminApi";
import { renderApp } from "../../test/renderApp";

describe("FailedAddressesPage", () => {
  it("lists hard and soft bounces with suppression state and next-step hints", async () => {
    stubAdminApi({ session: true });
    renderApp(["/administration/failed-addresses"]);

    expect(await screen.findByRole("heading", { name: "Failed addresses" })).toBeInTheDocument();
    const table = await screen.findByRole("region", { name: "Failed email addresses table" });
    expect(within(table).getByText("Email address")).toBeInTheDocument();
    expect(within(table).getByText("Bounce type")).toBeInTheDocument();

    const hardRow = within(table).getByText("blocked.mailbox@synthetic-acme.test").closest("tr");
    expect(hardRow).not.toBeNull();
    expect(within(hardRow as HTMLElement).getByText("Hard bounce")).toBeInTheDocument();
    expect(within(hardRow as HTMLElement).getByText("Suppressed")).toBeInTheDocument();
    expect(within(hardRow as HTMLElement).getByText("mailbox_unavailable")).toBeInTheDocument();
    expect(within(hardRow as HTMLElement).getByText("2")).toBeInTheDocument();
    expect(
      within(hardRow as HTMLElement).getByText(
        "Next step: Use a different email address. This address is blocked for new invitations and resends.",
      ),
    ).toBeInTheDocument();
    expect((hardRow as HTMLElement).querySelector("time")?.getAttribute("datetime")).toBe(
      "2026-01-04T11:30:00Z",
    );

    const softRow = within(table).getByText("soft.bounce@synthetic-acme.test").closest("tr");
    expect(softRow).not.toBeNull();
    expect(within(softRow as HTMLElement).getByText("Soft bounce")).toBeInTheDocument();
    expect(within(softRow as HTMLElement).getByText("Not suppressed")).toBeInTheDocument();
    expect(within(softRow as HTMLElement).getByText("mailbox_full")).toBeInTheDocument();
    expect(within(softRow as HTMLElement).getByText("1")).toBeInTheDocument();
    expect(
      within(softRow as HTMLElement).getByText(
        "Next step: You can resend the invitation. Repeated soft bounces may indicate a mailbox problem.",
      ),
    ).toBeInTheDocument();
  });

  it("clears a hard bounce suppression with CSRF and refreshes the list", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/failed-addresses"]);

    const table = await screen.findByRole("region", { name: "Failed email addresses table" });
    const hardRow = within(table)
      .getByText("blocked.mailbox@synthetic-acme.test")
      .closest("tr") as HTMLElement;
    await user.click(
      within(hardRow).getByRole("button", {
        name: "Clear suppression for blocked.mailbox@synthetic-acme.test",
      }),
    );
    expect(
      within(hardRow).getByRole("button", {
        name: "Confirm clear suppression for blocked.mailbox@synthetic-acme.test",
      }),
    ).toBeInTheDocument();
    await user.click(
      within(hardRow).getByRole("button", {
        name: "Confirm clear suppression for blocked.mailbox@synthetic-acme.test",
      }),
    );

    await waitFor(() => {
      const clearCall = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            "/failed-email-addresses/f0000000-0000-4000-8000-000000000001/clear-suppression",
          ) && init?.method === "POST",
      );
      expect(clearCall).toBeDefined();
      expect(new Headers(clearCall?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    });

    const refreshedTable = await screen.findByRole("region", {
      name: "Failed email addresses table",
    });
    const refreshedRow = within(refreshedTable)
      .getByText("blocked.mailbox@synthetic-acme.test")
      .closest("tr") as HTMLElement;
    expect(await within(refreshedRow).findByText("Not suppressed")).toBeInTheDocument();
    expect(within(refreshedRow).getByText("Hard bounce")).toBeInTheDocument();
    expect(
      within(refreshedRow).queryByRole("button", { name: /Clear suppression/ }),
    ).not.toBeInTheDocument();
    expect(
      within(refreshedRow).getByText(
        "Next step: Suppression was cleared. You can send a new invitation or resend it. A hard bounce may happen again.",
      ),
    ).toBeInTheDocument();
    expect(within(refreshedRow).getByText(/Cleared by Avery Admin on/)).toBeInTheDocument();
  });

  it("hides the clear action when the user lacks user.manage", async () => {
    stubAdminApi({ session: true, myPermissions: ["organization.read", "user.read"] });
    renderApp(["/administration/failed-addresses"]);

    const table = await screen.findByRole("region", { name: "Failed email addresses table" });
    expect(
      within(table).queryByRole("button", { name: /Clear suppression/ }),
    ).not.toBeInTheDocument();
    expect(within(table).getByText("Requires user.manage")).toBeInTheDocument();
  });

  it("shows request IDs when a suppression cannot be cleared", async () => {
    stubAdminApi({
      session: true,
      failedEmailAddressesClearError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-clear-suppression-denied",
      },
    });
    const { user } = renderApp(["/administration/failed-addresses"]);

    const table = await screen.findByRole("region", { name: "Failed email addresses table" });
    await user.click(
      within(table).getByRole("button", {
        name: "Clear suppression for blocked.mailbox@synthetic-acme.test",
      }),
    );
    await user.click(
      within(table).getByRole("button", {
        name: "Confirm clear suppression for blocked.mailbox@synthetic-acme.test",
      }),
    );

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Email suppression could not be cleared")).toBeInTheDocument();
    expect(within(alert).getByText("req-clear-suppression-denied")).toBeInTheDocument();
    expect(
      within(alert).getByText("You do not have permission to perform this action."),
    ).toBeInTheDocument();
  });

  it("shows an empty state when no addresses failed", async () => {
    stubAdminApi({ session: true, failedEmailAddresses: [] });
    renderApp(["/administration/failed-addresses"]);

    expect(
      await screen.findByText("No failed invitation email addresses for this organization."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: "Failed email addresses table" }),
    ).not.toBeInTheDocument();
  });

  it("shows request IDs when failed addresses cannot be loaded", async () => {
    stubAdminApi({
      session: true,
      failedEmailAddressesError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-failed-addresses-denied",
      },
    });
    renderApp(["/administration/failed-addresses"]);

    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByText("Failed email addresses could not be loaded"),
    ).toBeInTheDocument();
    expect(within(alert).getByText("req-failed-addresses-denied")).toBeInTheDocument();
    expect(
      within(alert).getByText("You do not have permission to perform this action."),
    ).toBeInTheDocument();
  });
});
