import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { auditTestIds, stubAuditApi } from "../test/mockAuditsApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AuditsPage", () => {
  it("lists audits, creates an audit, starts it, adds a test and closes a finding", async () => {
    const { fetchMock } = stubAuditApi();
    const { user } = renderApp(["/audits"]);

    expect(await screen.findByRole("heading", { name: "Audit program" })).toBeInTheDocument();
    expect(screen.getByText("Audits", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const auditsLink = within(sidebar).getByRole("link", { name: "Audits" });
    expect(auditsLink).toHaveAttribute("href", "/audits");
    expect(auditsLink).toHaveAttribute("aria-current", "page");
    expect(within(sidebar).getByRole("link", { name: "Actions" })).toHaveAttribute(
      "href",
      "/actions",
    );

    const register = await screen.findByRole("table", { name: "Audit register table" });
    expect(within(register).getByText("ACME-AUD-001")).toBeInTheDocument();
    expect(within(register).getByText("Synthetic access and backup audit")).toBeInTheDocument();
    expect(within(register).getByText("2 · 0 · 2")).toBeInTheDocument();

    // Create a new audit with a CSRF token.
    const createForm = screen.getByRole("form", { name: "Create audit" });
    await user.type(within(createForm).getByLabelText("Audit code"), "aud-2027-01");
    await user.type(within(createForm).getByLabelText("Title"), "Synthetic tabletop audit");
    await user.type(within(createForm).getByLabelText("Scope"), "Synthetic incident exercise.");
    await user.type(within(createForm).getByLabelText("Criteria"), "Synthetic baseline 2026.1.");
    await user.selectOptions(
      within(createForm).getByLabelText("Lead auditor"),
      auditTestIds.auditorId,
    );
    await user.type(within(createForm).getByLabelText("Planned start"), "2027-05-01");
    await user.type(within(createForm).getByLabelText("Planned end"), "2027-05-15");
    await user.click(within(createForm).getByRole("button", { name: "Create audit" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) => String(input).endsWith("/audits") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        audit_code: "aud-2027-01",
        title: "Synthetic tabletop audit",
        audit_type: "internal",
        scope: "Synthetic incident exercise.",
        criteria: "Synthetic baseline 2026.1.",
        lead_auditor_membership_id: auditTestIds.auditorId,
        planned_start: "2027-05-01",
        planned_end: "2027-05-15",
      });
    });
    expect(
      await screen.findByRole("heading", { name: /AUD-2027-01 — Synthetic tabletop audit/ }),
    ).toBeInTheDocument();

    // A new audit plan cannot start until another user approves it.
    expect(screen.getByRole("button", { name: "Start audit" })).toBeDisabled();
    const approvalForm = screen.getByRole("form", { name: "Audit plan approval" });
    expect(within(approvalForm).getByRole("button", { name: "Reject plan" })).toBeDisabled();
    await user.type(
      within(approvalForm).getByLabelText("Approval note"),
      "Synthetic plan review complete.",
    );
    await user.click(within(approvalForm).getByRole("button", { name: "Approve plan" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/audits/${auditTestIds.createdAuditId}/approval`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        decision: "approved",
        note: "Synthetic plan review complete.",
      });
    });
    expect(await screen.findByRole("button", { name: "Start audit" })).toBeEnabled();

    // Open the seeded audit, start it and add a scope control.
    await user.click(screen.getByRole("button", { name: "Open audit ACME-AUD-001" }));
    expect(
      await screen.findByRole("heading", {
        name: "ACME-AUD-001 — Synthetic access and backup audit",
      }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Start audit" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/audits/${auditTestIds.auditId}`) && init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ status: "in_progress" });
    });
    expect(await screen.findByRole("form", { name: "Record audit test" })).toBeInTheDocument();

    const addControlForm = screen.getByRole("form", { name: "Add control to audit" });
    await user.selectOptions(
      within(addControlForm).getByLabelText("Add control"),
      auditTestIds.controlThreeId,
    );
    await user.click(within(addControlForm).getByRole("button", { name: "Add control" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/audits/${auditTestIds.auditId}/controls/${auditTestIds.controlThreeId}`,
          ) && init?.method === "PUT",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    });
    const scopeTable = await screen.findByRole("table", { name: "Audit scope controls" });
    expect(await within(scopeTable).findByText("ACME-CTL-003")).toBeInTheDocument();

    // Record a test that references evidence.
    const testForm = screen.getByRole("form", { name: "Record audit test" });
    await user.selectOptions(
      within(testForm).getByLabelText("Scope control"),
      auditTestIds.controlOneId,
    );
    await user.selectOptions(within(testForm).getByLabelText("Result"), "pass");
    await user.selectOptions(
      within(testForm).getByLabelText("Evidence"),
      auditTestIds.evidenceOneId,
    );
    await user.type(
      within(testForm).getByLabelText("Test objective"),
      "Confirm quarterly access reviews complete",
    );
    await user.type(
      within(testForm).getByLabelText("Test procedure"),
      "Inspect the synthetic access review record.",
    );
    await user.type(within(testForm).getByLabelText("Test notes"), "Synthetic sample complete.");
    await user.click(within(testForm).getByRole("button", { name: "Record test" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/audits/${auditTestIds.auditId}/tests`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        control_id: auditTestIds.controlOneId,
        test_objective: "Confirm quarterly access reviews complete",
        test_procedure: "Inspect the synthetic access review record.",
        result: "pass",
        notes: "Synthetic sample complete.",
        evidence_id: auditTestIds.evidenceOneId,
      });
    });
    const testsTable = await screen.findByRole("table", { name: "Audit tests" });
    expect(
      await within(testsTable).findByText("Confirm quarterly access reviews complete"),
    ).toBeInTheDocument();
    expect(within(testsTable).getByText("Synthetic access review sample")).toBeInTheDocument();
    expect(within(testsTable).getByText("Pass")).toBeInTheDocument();

    // Close a finding with a closure note and finding.close permission.
    const findingCard = screen
      .getByRole("heading", { name: "Backup failure alerts are missing" })
      .closest("article, .card") as HTMLElement | null;
    const findScope = findingCard ?? screen.getByRole("region", { name: /Backup failure alerts/i });
    await user.type(
      within(findScope).getByLabelText("Closure note"),
      "Synthetic closure review passed.",
    );
    const closeButton = within(findScope).getByRole("button", { name: "Close finding" });
    expect(closeButton).toBeEnabled();
    await user.click(closeButton);
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/findings/${auditTestIds.findingOneId}`) &&
          init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        status: "closed",
        closure_notes: "Synthetic closure review passed.",
      });
    });
    expect(await screen.findByText(/Closed by Avery Admin/)).toBeInTheDocument();
    expect(screen.getByText(/Synthetic closure review passed\./)).toBeInTheDocument();
  }, 20000);

  it("requires finding.close to close findings", async () => {
    stubAuditApi({
      permissions: [
        "organization.read",
        "audit_program.read",
        "audit_program.manage",
        "action.read",
      ],
    });
    const { user } = renderApp(["/audits"]);

    await screen.findByRole("table", { name: "Audit register table" });
    await user.click(screen.getByRole("button", { name: "Open audit ACME-AUD-001" }));
    const heading = await screen.findByRole("heading", {
      name: "ACME-AUD-001 — Synthetic access and backup audit",
    });
    expect(heading).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start audit" }));
    await screen.findByRole("form", { name: "Record audit test" });

    const findingHeading = screen.getByRole("heading", {
      name: "Backup failure alerts are missing",
    });
    const findScope = findingHeading.closest("article, .card") as HTMLElement | null;
    const scope = findScope ?? document.body;
    await user.type(within(scope).getByLabelText("Closure note"), "Synthetic closure review.");
    expect(within(scope).getByRole("button", { name: "Close finding" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Reopen finding" })).not.toBeInTheDocument();
  });

  it("downloads the audit package archive for the selected audit", async () => {
    const { fetchMock } = stubAuditApi();
    const createObjectURL = vi.fn(() => "blob:audit-package");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revokeObjectURL });
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    const { user } = renderApp(["/audits"]);

    await user.click(await screen.findByRole("button", { name: "Open audit ACME-AUD-001" }));
    expect(
      await screen.findByRole("heading", {
        name: "ACME-AUD-001 — Synthetic access and backup audit",
      }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Download audit package (ZIP)" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input]) =>
        String(input).endsWith(`/audits/${auditTestIds.auditId}/package.zip`),
      );
      expect(call).toBeDefined();
      expect(clickSpy).toHaveBeenCalled();
    });
    const anchor = clickSpy.mock.instances[0] as unknown as HTMLAnchorElement;
    expect(anchor.download).toBe("grc-nexus-audit-ACME-AUD-001-package-synthetic-demo.zip");
    expect(createObjectURL).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:audit-package");
  });

  it("explains when the audit program permission is missing", async () => {
    stubAuditApi({ permissions: ["organization.read", "action.read", "action.manage"] });
    renderApp(["/audits"]);

    expect(await screen.findByText("Audit program access required")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Audit program" })).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Audit register table" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Action center" })).toHaveAttribute("href", "/actions");
  });
});
