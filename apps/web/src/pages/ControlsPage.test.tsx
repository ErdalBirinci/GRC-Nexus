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
    expect(within(register).getAllByText("Morgan Member").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Catalog" }));
    expect(await screen.findByRole("heading", { name: "Framework catalog" })).toBeInTheDocument();
    const catalog = await screen.findByRole("region", { name: "Framework catalog table" });
    expect(within(catalog).getByText(/SYN-BASE/)).toBeInTheDocument();
    const requirementsTable = await screen.findByRole("region", {
      name: "Requirement catalog table",
    });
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
    const iamOption = await within(requirementSelect).findByRole("option", {
      name: /IAM-01/,
    });
    await user.selectOptions(requirementSelect, iamOption);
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
    expect(alert).toHaveTextContent("Control register could not be loaded");
    expect(alert).toHaveTextContent("req-isms-denied");
    expect(alert).toHaveTextContent("control.read");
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

  it("searches, filters and paginates controls through server queries", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    const register = await screen.findByRole("region", { name: "Control register table" });
    expect(within(register).getByText(/ACME-CTL-001/)).toBeInTheDocument();
    expect(
      await screen.findByText("Showing 1 to 12 of 12 controls. Page 1 of 1."),
    ).toBeInTheDocument();

    const filterForm = screen.getByRole("form", { name: "Filter controls" });
    await user.selectOptions(within(filterForm).getByLabelText("Rows per page"), "10");
    expect(
      await screen.findByText("Showing 1 to 10 of 12 controls. Page 1 of 2."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(
      await screen.findByText("Showing 11 to 12 of 12 controls. Page 2 of 2."),
    ).toBeInTheDocument();
    const secondPageRegister = await screen.findByRole("region", {
      name: "Control register table",
    });
    expect(within(secondPageRegister).getByText(/ACME-CTL-111/)).toBeInTheDocument();
    expect(within(secondPageRegister).queryByText(/ACME-CTL-001/)).not.toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/controls?") &&
          String(input).includes("page=2") &&
          String(input).includes("page_size=10") &&
          (init?.method ?? "GET") === "GET",
      );
      expect(call).toBeDefined();
    });

    await user.click(screen.getByRole("button", { name: "Previous page" }));
    await screen.findByText("Showing 1 to 10 of 12 controls. Page 1 of 2.");

    await user.selectOptions(within(filterForm).getByLabelText("Rows per page"), "25");
    await screen.findByText("Showing 1 to 12 of 12 controls. Page 1 of 1.");
    await user.type(within(filterForm).getByLabelText("Search controls"), "network");
    await user.selectOptions(within(filterForm).getByLabelText("Implementation status"), "planned");
    await user.selectOptions(within(filterForm).getByLabelText("Owner"), memberMembershipId);
    await user.click(within(filterForm).getByRole("button", { name: "Apply filters" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input, init]) => {
        const url = new URL(String(input), "http://localhost");
        return (
          url.pathname.endsWith("/controls") &&
          url.searchParams.get("q") === "network" &&
          url.searchParams.get("implementation_status") === "planned" &&
          url.searchParams.get("owner_membership_id") === memberMembershipId &&
          url.searchParams.get("page") === "1" &&
          (init?.method ?? "GET") === "GET"
        );
      });
      expect(call).toBeDefined();
    });
    const filteredRegister = await screen.findByRole("region", {
      name: "Control register table",
    });
    expect(await within(filteredRegister).findByText(/ACME-CTL-101/)).toBeInTheDocument();
    expect(within(filteredRegister).queryByText(/ACME-CTL-001/)).not.toBeInTheDocument();
    expect(
      await screen.findByText("Showing 1 to 1 of 1 controls. Page 1 of 1."),
    ).toBeInTheDocument();

    await user.click(within(filterForm).getByRole("button", { name: "Clear filters" }));
    expect(
      await screen.findByText("Showing 1 to 12 of 12 controls. Page 1 of 1."),
    ).toBeInTheDocument();
    const restoredRegister = await screen.findByRole("region", {
      name: "Control register table",
    });
    expect(within(restoredRegister).getByText(/ACME-CTL-001/)).toBeInTheDocument();
  });

  it("filters requirements and SoA entries on the server", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    await user.click(await screen.findByRole("button", { name: "Catalog" }));
    const requirementsTable = await screen.findByRole("region", {
      name: "Requirement catalog table",
    });
    expect(within(requirementsTable).getAllByText(/GOV-01/).length).toBeGreaterThan(0);

    const requirementFilterForm = screen.getByRole("form", { name: "Filter requirements" });
    const frameworkSelect = within(requirementFilterForm).getByLabelText("Framework");
    await user.selectOptions(
      frameworkSelect,
      within(frameworkSelect).getByRole("option", { name: /SYN-CLOUD/ }),
    );
    await user.click(within(requirementFilterForm).getByRole("button", { name: "Apply filters" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input, init]) => {
        const url = new URL(String(input), "http://localhost");
        return (
          url.pathname.endsWith("/requirements") &&
          url.searchParams.get("framework_id") !== null &&
          (init?.method ?? "GET") === "GET"
        );
      });
      expect(call).toBeDefined();
    });
    const cloudTable = await screen.findByRole("region", {
      name: "Requirement catalog table",
    });
    expect(within(cloudTable).getAllByText(/CLD-01/).length).toBeGreaterThan(0);
    expect(within(cloudTable).queryByText(/GOV-01/)).not.toBeInTheDocument();
    expect(
      await screen.findByText("Showing 1 to 2 of 2 requirements. Page 1 of 1."),
    ).toBeInTheDocument();

    await user.type(within(requirementFilterForm).getByLabelText("Search requirements"), "logging");
    await user.click(within(requirementFilterForm).getByRole("button", { name: "Apply filters" }));
    await screen.findByText("Showing 1 to 1 of 1 requirements. Page 1 of 1.");
    const searchTable = await screen.findByRole("region", {
      name: "Requirement catalog table",
    });
    expect(within(searchTable).getAllByText(/CLD-02/).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Statement of Applicability" }));
    const soaTable = await screen.findByRole("region", {
      name: "Statement of Applicability table",
    });
    expect(within(soaTable).getByText(/GOV-01/)).toBeInTheDocument();
    expect(within(soaTable).getByText(/IAM-01/)).toBeInTheDocument();
    expect(
      await screen.findByText("Showing 1 to 2 of 2 SoA entries. Page 1 of 1."),
    ).toBeInTheDocument();

    const soaFilterForm = screen.getByRole("form", { name: "Filter SoA entries" });
    await user.selectOptions(within(soaFilterForm).getByLabelText("Applicability"), "applicable");
    await user.selectOptions(within(soaFilterForm).getByLabelText("Approval status"), "approved");
    await user.click(within(soaFilterForm).getByRole("button", { name: "Apply filters" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input, init]) => {
        const url = new URL(String(input), "http://localhost");
        return (
          url.pathname.endsWith("/soa") &&
          url.searchParams.get("applicability") === "applicable" &&
          url.searchParams.get("approval_status") === "approved" &&
          (init?.method ?? "GET") === "GET"
        );
      });
      expect(call).toBeDefined();
    });
    const filteredSoaTable = await screen.findByRole("region", {
      name: "Statement of Applicability table",
    });
    expect(await within(filteredSoaTable).findByText(/GOV-01/)).toBeInTheDocument();
    expect(within(filteredSoaTable).queryByText(/IAM-01/)).not.toBeInTheDocument();
    expect(
      await screen.findByText("Showing 1 to 1 of 1 SoA entries. Page 1 of 1."),
    ).toBeInTheDocument();

    await user.click(within(soaFilterForm).getByRole("button", { name: "Clear filters" }));
    expect(
      await screen.findByText("Showing 1 to 2 of 2 SoA entries. Page 1 of 1."),
    ).toBeInTheDocument();
  });

  it("validates and imports controls from CSV with a CSRF token", async () => {
    const fetchMock = stubIsmsApi({ session: true });
    const { user } = renderApp(["/controls"]);

    const csv = "control_code,title\nACME-CTL-050,Imported control";
    const input = await screen.findByLabelText("Controls CSV data");
    await user.type(input, csv);
    await user.click(screen.getByRole("button", { name: "Validate CSV" }));
    expect(await screen.findByText("CSV validation complete")).toBeInTheDocument();
    expect(screen.getByText("Dry run: 1 row(s), 1 valid, 0 error(s).")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Import rows" }));
    expect(await screen.findByText("CSV import complete")).toBeInTheDocument();
    expect(screen.getByText("Imported 1 row(s).")).toBeInTheDocument();
    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(
        ([inputCall, init]) =>
          String(inputCall).includes("/api/v1/imports/controls") && init?.method === "POST",
      );
      expect(calls).toHaveLength(2);
      const headers = new Headers(calls[1]?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(calls[1]?.[1]?.body))).toEqual({
        csv_text: csv,
        dry_run: false,
      });
    });
  });
});
