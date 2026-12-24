import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubAdminApi, testRoleIds } from "../../test/mockAdminApi";
import { renderApp } from "../../test/renderApp";

describe("RolesPage", () => {
  it("lists roles and permission choices", async () => {
    stubAdminApi();
    renderApp(["/administration/roles"]);

    expect(await screen.findByRole("heading", { name: "Create a role" })).toBeInTheDocument();
    expect(await screen.findByText("Auditor")).toBeInTheDocument();
    expect(screen.getByText("Read-only audit access.")).toBeInTheDocument();
    const permissions = screen.getByRole("group", { name: "Permissions" });
    expect(within(permissions).getByRole("checkbox", { name: /audit\.read/ })).toBeInTheDocument();
  });

  it("creates a role with selected permissions and CSRF token", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/roles"]);

    await screen.findByRole("heading", { name: "Create a role" });
    await user.type(screen.getByLabelText("Role name"), "Audit Reviewer");
    await user.type(screen.getByLabelText("Description"), "Reviews tenant audit events.");
    const permissions = screen.getByRole("group", { name: "Permissions" });
    await user.click(within(permissions).getByRole("checkbox", { name: /audit\.read/ }));
    await user.click(screen.getByRole("button", { name: "Create role" }));

    expect(await screen.findByText("Audit Reviewer")).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(
      ([input, init]) => String(input).endsWith("/roles") && init?.method === "POST",
    );
    expect(call).toBeDefined();
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      name: "Audit Reviewer",
      description: "Reviews tenant audit events.",
      permission_codes: ["audit.read"],
    });
    expect(screen.getByLabelText("Role name")).toHaveValue("");
  });

  it("updates an existing role", async () => {
    const fetchMock = stubAdminApi({ session: true });
    const { user } = renderApp(["/administration/roles"]);

    await screen.findByText("Auditor");
    await user.click(screen.getByRole("button", { name: "Edit role Auditor" }));

    const nameInput = screen.getByDisplayValue("Auditor");
    await user.clear(nameInput);
    await user.type(nameInput, "Audit Reviewer");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Audit Reviewer")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          init?.method === "PATCH" && String(input).endsWith(`/roles/${testRoleIds.auditor}`),
      );
      expect(call).toBeDefined();
      const body = JSON.parse(String(call?.[1]?.body)) as {
        name: string;
        description: string | null;
        permission_codes: string[];
      };
      expect(body).toEqual({
        name: "Audit Reviewer",
        description: "Read-only audit access.",
        permission_codes: ["organization.read", "audit.read"],
      });
    });
  });

  it("clears a failed edit error when the editor closes", async () => {
    stubAdminApi({
      session: true,
      roleUpdateError: {
        status: 409,
        code: "conflict",
        message: "You cannot change permissions of a role assigned to your own membership.",
        requestId: "req-role-conflict",
      },
    });
    const { user } = renderApp(["/administration/roles"]);

    await screen.findByText("Auditor");
    await user.click(screen.getByRole("button", { name: "Edit role Auditor" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Role could not be updated");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Edit role Auditor" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows role creation errors", async () => {
    stubAdminApi({
      roleCreateError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-role-denied",
      },
    });
    const { user } = renderApp(["/administration/roles"]);

    await screen.findByRole("heading", { name: "Create a role" });
    await user.type(screen.getByLabelText("Role name"), "Audit Reviewer");
    await user.click(screen.getByRole("button", { name: "Create role" }));

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Role could not be created")).toBeInTheDocument();
    expect(within(alert).getByText("req-role-denied")).toBeInTheDocument();
  });
});
