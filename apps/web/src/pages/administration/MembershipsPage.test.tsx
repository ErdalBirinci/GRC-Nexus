import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubAdminApi, testOrganizationId, testRoleIds } from "../../test/mockAdminApi";
import { renderApp } from "../../test/renderApp";

describe("MembershipsPage", () => {
  it("lists memberships with role badges and organization context", async () => {
    stubAdminApi();
    renderApp(["/administration/memberships"]);

    expect(await screen.findByText("Avery Admin")).toBeInTheDocument();
    expect(screen.getByText("morgan@synthetic-acme.test")).toBeInTheDocument();
    expect(screen.getByText("Riley Auditor")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Memberships" })).toBeInTheDocument();
    expect(screen.getByLabelText("Organization")).toHaveValue(testOrganizationId);
    const tabs = screen.getByRole("navigation", { name: "Administration sections" });
    expect(within(tabs).getByRole("link", { name: "Memberships" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getAllByText("Auditor").length).toBeGreaterThan(0);
  });

  it("suspends a membership with the OIDC CSRF token", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/memberships"]);

    await screen.findByText("Morgan Member");
    expect(screen.queryByLabelText("Development identity")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Suspend Morgan Member" }));

    expect(
      await screen.findByRole("button", { name: "Reactivate Morgan Member" }),
    ).toBeInTheDocument();

    const call = fetchMock.mock.calls.find(([input, init]) => {
      const url = String(input);
      return (
        init?.method === "PATCH" &&
        url.endsWith("/memberships/bbbbbbbb-bbbb-4bbb-8bbb-000000000002")
      );
    });
    expect(call).toBeDefined();
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    expect(call?.[1]?.body).toBe(JSON.stringify({ status: "suspended" }));
  });

  it("updates membership roles", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/memberships"]);

    await screen.findByText("Morgan Member");
    await user.click(screen.getByRole("button", { name: "Edit roles for Morgan Member" }));

    const editor = await screen.findByRole("group", { name: "Roles for Morgan Member" });
    await user.click(within(editor).getByRole("checkbox", { name: "Auditor" }));
    await user.click(screen.getByRole("button", { name: "Save roles" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input, init]) => {
        const url = String(input);
        return (
          init?.method === "PUT" &&
          url.endsWith("/memberships/bbbbbbbb-bbbb-4bbb-8bbb-000000000002/roles")
        );
      });
      expect(call).toBeDefined();
      const body = JSON.parse(String(call?.[1]?.body)) as { role_ids: string[] };
      expect(body.role_ids).toEqual(
        expect.arrayContaining([testRoleIds.member, testRoleIds.auditor]),
      );
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
  });

  it("sends the selected local development identity header", async () => {
    const fetchMock = stubAdminApi();
    const { user } = renderApp(["/administration/memberships"]);

    await screen.findByText("Avery Admin");
    await user.selectOptions(screen.getByLabelText("Development identity"), "dev-acme-member");

    expect(window.sessionStorage.getItem("grc-nexus-dev-identity")).toBe("dev-acme-member");
    await waitFor(() => {
      const organizationCalls = fetchMock.mock.calls.filter(([input]) =>
        String(input).endsWith("/organizations"),
      );
      expect(organizationCalls.length).toBeGreaterThan(0);
      const lastCall = organizationCalls[organizationCalls.length - 1];
      const headers = new Headers(lastCall?.[1]?.headers);
      expect(headers.get("X-Dev-User")).toBe("dev-acme-member");
    });
  });

  it("shows permission denials with the request ID", async () => {
    stubAdminApi({
      membershipPatchError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-membership-denied",
      },
    });
    const { user } = renderApp(["/administration/memberships"]);

    await screen.findByText("Avery Admin");
    await user.click(screen.getByRole("button", { name: "Suspend Avery Admin" }));

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Membership status was not changed")).toBeInTheDocument();
    expect(
      within(alert).getByText("You do not have permission to perform this action."),
    ).toBeInTheDocument();
    expect(within(alert).getByText("req-membership-denied")).toBeInTheDocument();
  });
});
