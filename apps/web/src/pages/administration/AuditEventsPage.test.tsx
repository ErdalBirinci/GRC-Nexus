import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { createAuditEvents, stubAdminApi, testRoleIds } from "../../test/mockAdminApi";
import { renderApp } from "../../test/renderApp";

describe("AuditEventsPage", () => {
  it("lists audit events with safe metadata and pagination state", async () => {
    stubAdminApi();
    renderApp(["/administration/audit-events"]);

    expect(await screen.findByText("membership.roles_updated")).toBeInTheDocument();
    expect(screen.getByText("Showing events 1 to 2.")).toBeInTheDocument();
    expect(screen.getByText(`role_ids: ${testRoleIds.auditor}`)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
  });

  it("offers CSV and JSON exports for the audit trail", async () => {
    stubAdminApi();
    renderApp(["/administration/audit-events"]);

    expect(await screen.findByRole("button", { name: "Export CSV" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Export JSON" })).toBeEnabled();
  });

  it("loads the next page with offset pagination", async () => {
    const fetchMock = stubAdminApi({ auditEvents: createAuditEvents(26) });
    const { user } = renderApp(["/administration/audit-events"]);

    expect(await screen.findByText("Showing events 1 to 25.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next page" }));

    expect(await screen.findByText("Showing events 26 to 26.")).toBeInTheDocument();
    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(([input]) =>
        String(input).includes("/audit-events?"),
      );
      expect(calls.some(([input]) => String(input).includes("limit=25&offset=25"))).toBe(true);
    });
    expect(screen.getByRole("button", { name: "Previous page" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
  });

  it("shows an empty state and an audit access error", async () => {
    stubAdminApi({ auditEvents: [] });
    const { unmount } = renderApp(["/administration/audit-events"]);

    expect(
      await screen.findByText("No audit events have been recorded for this organization."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    unmount();

    stubAdminApi({
      auditError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-audit-denied",
      },
    });
    renderApp(["/administration/audit-events"]);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Audit events could not be loaded");
    expect(alert).toHaveTextContent("req-audit-denied");
  });
});
