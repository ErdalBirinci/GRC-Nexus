import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubIsmsApi } from "../test/mockIsmsApi";
import { renderApp } from "../test/renderApp";

const seededControlId = "34343434-3434-4343-8343-000000000001";
const iamRequirementId = "12121212-1212-4121-8121-000000000002";
const memberMembershipId = "bbbbbbbb-bbbb-4bbb-8bbb-000000000002";

describe("ControlsPage", () => {
  it("shows ISMS navigation, the control register, detail and catalog", async () => {
    stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    expect(await screen.findByRole("heading", { name: "ISMS and controls" })).toBeInTheDocument();
    expect(screen.getByText("ISMS & Controls", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const ismsLink = within(sidebar).getByRole("link", { name: "ISMS & Controls" });
    expect(ismsLink).toHaveAttribute("href", "/controls");
    expect(ismsLink).toHaveAttribute("aria-current", "page");

    const register = await screen.findByRole("region", { name: "Control register table" });
    expect(within(register).getByText(/ACME-CTL-001/)).toBeInTheDocument();
    expect(within(register).getByText("Morgan Member")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Catalog" }));
    expect(await screen.findByRole("heading", { name: "Framework catalog" })).toBeInTheDocument();
    const catalog = screen.getByRole("region", { name: "Framework catalog table" });
    expect(within(catalog).getByText(/SYN-BASE/)).toBeInTheDocument();
    const requirementsTable = screen.getByRole("region", { name: "Requirement catalog table" });
    expect(
      within(requirementsTable).getByText("GOV-01 — Governance accountability"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Control register" }));
    const openButton = await screen.findByRole("button", { name: "Open control ACME-CTL-001" });
    await user.click(openButton);

    expect(
      await screen.findByRole("heading", { name: "ACME-CTL-001 — Quarterly access review" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Requirement mappings" }),
    ).toBeInTheDocument();
    const mappings = screen.getByRole("region", { name: "Control mappings table" });
    expect(within(mappings).getByText(/GOV-01/)).toBeInTheDocument();
    expect(
      within(mappings).getByText("Defines accountability for quarterly access reviews."),
    ).toBeInTheDocument();
    expect(await screen.findByText("Initial successful assessment.")).toBeInTheDocument();
    expect(await screen.findByText("Synthetic headquarters")).toBeInTheDocument();
  });

  it("creates a control with a CSRF token and opens its detail", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    await screen.findByRole("heading", { name: "Create a control" });
    const form = screen.getByRole("form", { name: "Create control" });
    await user.type(within(form).getByLabelText("Control code"), "acme-ctl-010");
    await user.type(within(form).getByLabelText("Title"), "Backup restore test");
    await user.selectOptions(within(form).getByLabelText("Owner"), memberMembershipId);
    await user.selectOptions(within(form).getByLabelText("Initial status"), "planned");
    await user.click(within(form).getByRole("button", { name: "Create control" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith("/controls") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        control_code: "acme-ctl-010",
        title: "Backup restore test",
        description: null,
        control_domain: null,
        control_type: null,
        owner_membership_id: memberMembershipId,
        implementation_status: "planned",
        review_date: null,
      });
    });

    expect(
      await screen.findByRole("heading", { name: "ACME-CTL-010 — Backup restore test" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Owner: Morgan Member")).toBeInTheDocument();
    expect(screen.getByLabelText("Control code")).toHaveValue("");
  });

  it("updates control status and sends a status note only with a status change", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    await user.click(await screen.findByRole("button", { name: "Open control ACME-CTL-001" }));
    const form = await screen.findByRole("form", { name: "Edit control ACME-CTL-001" });
    const noteInput = within(form).getByLabelText("Status note");
    expect(noteInput).toBeDisabled();

    await user.selectOptions(
      within(form).getByLabelText("Implementation status"),
      "needs_improvement",
    );
    expect(noteInput).toBeEnabled();
    await user.type(noteInput, "Synthetic gap found.");
    await user.click(within(form).getByRole("button", { name: "Save control" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/controls/${seededControlId}`) && init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body.implementation_status).toBe("needs_improvement");
      expect(body.status_note).toBe("Synthetic gap found.");
    });

    expect((await screen.findAllByText("Needs improvement")).length).toBeGreaterThan(0);
  });

  it("maps a requirement and records an assessment for a control", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    await user.click(await screen.findByRole("button", { name: "Open control ACME-CTL-001" }));
    await screen.findByRole("heading", { name: "ACME-CTL-001 — Quarterly access review" });

    const mappingForm = await screen.findByRole("form", {
      name: "Map control ACME-CTL-001 to a requirement",
    });
    const requirementSelect = within(mappingForm).getByLabelText("Requirement");
    await user.selectOptions(
      requirementSelect,
      within(requirementSelect).getByRole("option", { name: /IAM-01/ }),
    );
    await user.selectOptions(within(mappingForm).getByLabelText("Mapping type"), "partial");
    await user.type(
      within(mappingForm).getByLabelText("Rationale"),
      "Supports the identity access requirement.",
    );
    await user.selectOptions(within(mappingForm).getByLabelText("Confidence"), "high");
    await user.selectOptions(within(mappingForm).getByLabelText("Review status"), "reviewed");
    await user.click(within(mappingForm).getByRole("button", { name: "Save mapping" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/controls/${seededControlId}/requirements/${iamRequirementId}`) &&
          init?.method === "PUT",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        mapping_type: "partial",
        rationale: "Supports the identity access requirement.",
        confidence: "high",
        review_status: "reviewed",
        source_reference: null,
      });
    });

    const mappings = screen.getByRole("region", { name: "Control mappings table" });
    expect(await within(mappings).findByText(/IAM-01/)).toBeInTheDocument();

    const assessmentForm = screen.getByRole("form", { name: "Assess control ACME-CTL-001" });
    await user.type(within(assessmentForm).getByLabelText("Scope"), "Synthetic branch");
    await user.selectOptions(within(assessmentForm).getByLabelText("Result"), "needs_improvement");
    await user.type(within(assessmentForm).getByLabelText("Notes"), "Two synthetic gaps found.");
    await user.click(within(assessmentForm).getByRole("button", { name: "Record assessment" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/controls/${seededControlId}/assessments`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body.result).toBe("needs_improvement");
      expect(body.scope).toBe("Synthetic branch");
      expect(body.notes).toBe("Two synthetic gaps found.");
      expect(typeof body.assessment_date).toBe("string");
    });

    const assessments = await screen.findByRole("region", {
      name: "Control assessments table",
    });
    expect(await within(assessments).findByText("Synthetic branch")).toBeInTheDocument();
    const history = screen.getByRole("region", { name: "Control status history table" });
    expect(await within(history).findByText("Synthetic branch")).toBeInTheDocument();
    expect((await screen.findAllByText("Needs improvement")).length).toBeGreaterThan(0);
  });

  it("updates a SoA entry and exports the SoA CSV", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    await user.click(await screen.findByRole("button", { name: "Statement of Applicability" }));
    expect(
      await screen.findByRole("heading", { name: "Statement of Applicability" }),
    ).toBeInTheDocument();
    const soaTable = await screen.findByRole("region", {
      name: "Statement of Applicability table",
    });
    expect(within(soaTable).getByText(/IAM-01/)).toBeInTheDocument();

    const requirementSelect = screen.getByLabelText("SoA requirement");
    await user.selectOptions(
      requirementSelect,
      within(requirementSelect).getByRole("option", { name: /IAM-01/ }),
    );
    const form = await screen.findByRole("form", { name: "Update SoA entry" });
    expect(within(form).getByText(/IAM-01/)).toBeInTheDocument();
    await user.selectOptions(within(form).getByLabelText("Applicability"), "applicable");
    await user.type(
      within(form).getByLabelText("Rationale"),
      "Identity access review applies to this organization.",
    );
    await user.selectOptions(within(form).getByLabelText("Approval status"), "approved");
    await user.click(within(form).getByRole("button", { name: "Save SoA entry" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/soa/${iamRequirementId}`) && init?.method === "PUT",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        applicability: "applicable",
        rationale: "Identity access review applies to this organization.",
        approval_status: "approved",
      });
    });

    const updatedRow = within(soaTable)
      .getByText(/IAM-01/)
      .closest("tr");
    expect(updatedRow).not.toBeNull();
    expect(await within(updatedRow as HTMLElement).findByText("Applicable")).toBeInTheDocument();
    expect(within(updatedRow as HTMLElement).getByText("Approved")).toBeInTheDocument();
    expect(within(updatedRow as HTMLElement).getByText("Avery Admin")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Export SoA CSV" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith("/soa/export") && (init?.method ?? "GET") === "GET",
      );
      expect(call).toBeDefined();
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("loads the workspace when the membership lookup is denied", async () => {
    stubIsmsApi({
      membershipsError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
      },
    });
    renderApp(["/controls"]);

    expect(await screen.findByRole("heading", { name: "Control register" })).toBeInTheDocument();
    expect(await screen.findByText(/ACME-CTL-001/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a clear error when the ISMS workspace cannot be loaded", async () => {
    stubIsmsApi({
      workspaceError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-isms-denied",
      },
    });
    renderApp(["/controls"]);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("ISMS workspace could not be loaded");
    expect(alert).toHaveTextContent("req-isms-denied");
    expect(alert).toHaveTextContent("framework.read");
  });

  it("shows a control creation error with its request ID", async () => {
    stubIsmsApi({
      session: true,
      controlCreateError: {
        status: 409,
        code: "conflict",
        message: "A control with this code already exists.",
        requestId: "req-control-conflict",
      },
    });
    const { user } = renderApp(["/controls"]);

    await screen.findByRole("heading", { name: "Create a control" });
    const form = screen.getByRole("form", { name: "Create control" });
    await user.type(within(form).getByLabelText("Control code"), "ACME-CTL-001");
    await user.type(within(form).getByLabelText("Title"), "Duplicate control");
    await user.click(within(form).getByRole("button", { name: "Create control" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Control could not be created");
    expect(alert).toHaveTextContent("A control with this code already exists.");
    expect(alert).toHaveTextContent("req-control-conflict");
  });
});
