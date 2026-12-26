import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { riskTestIds, stubRiskApi } from "../test/mockRiskApi";
import { renderApp } from "../test/renderApp";

describe("RisksPage", () => {
  it("shows risk navigation, register scoring, detail history, links and treatments", async () => {
    stubRiskApi({ session: true });
    const { user } = renderApp(["/risks"]);

    expect(await screen.findByRole("heading", { name: "Risk register" })).toBeInTheDocument();
    expect(screen.getByText("Risk Management", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const riskLink = within(sidebar).getByRole("link", { name: "Risk Management" });
    expect(riskLink).toHaveAttribute("href", "/risks");
    expect(riskLink).toHaveAttribute("aria-current", "page");

    const register = await screen.findByRole("region", { name: "Risk register table" });
    expect(within(register).getByText("ACME-RSK-001")).toBeInTheDocument();
    expect(within(register).getByText("Privileged access misuse")).toBeInTheDocument();
    expect(within(register).getByText("ACME-RSK-002")).toBeInTheDocument();
    expect(within(register).getByText("20 · Critical")).toBeInTheDocument();
    expect(within(register).getByText("12 · High")).toBeInTheDocument();
    expect(within(register).getByText("Morgan Member")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open risk ACME-RSK-001" }));
    expect(
      await screen.findByRole("heading", { name: "ACME-RSK-001 — Privileged access misuse" }),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("20 · Critical")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText("8 · Medium")).length).toBeGreaterThan(0);
    expect(screen.getByText("likelihood-impact-v1")).toBeInTheDocument();

    const links = await screen.findByRole("region", { name: "Risk control links table" });
    expect(within(links).getByText("ACME-CTL-001")).toBeInTheDocument();
    expect(within(links).getByText("ACME-CTL-002")).toBeInTheDocument();
    expect(within(links).getAllByText("Mitigating").length).toBeGreaterThan(0);

    const treatments = screen.getByRole("region", { name: "Risk treatment plans table" });
    expect(
      within(treatments).getByText(
        "Continue quarterly access reviews and add synthetic monitoring alerts.",
      ),
    ).toBeInTheDocument();
    expect(within(treatments).getByText("In progress")).toBeInTheDocument();

    const history = screen.getByRole("region", { name: "Risk status history table" });
    expect(within(history).getByText("Initial successful assessment.")).toBeInTheDocument();
    expect(within(history).getAllByText("Assessing").length).toBeGreaterThan(0);
  });

  it("creates a risk with a CSRF token and shows its computed score", async () => {
    const fetchMock = stubRiskApi({ session: true });
    const { user } = renderApp(["/risks"]);

    await screen.findByRole("heading", { name: "Create a risk" });
    const form = screen.getByRole("form", { name: "Create risk" });
    await user.type(within(form).getByLabelText("Risk code"), "acme-rsk-010");
    await user.type(within(form).getByLabelText("Title"), "Synthetic vendor outage");
    await user.type(
      within(form).getByLabelText("Risk statement"),
      "A synthetic vendor outage could interrupt a demo service.",
    );
    await user.selectOptions(within(form).getByLabelText("Owner"), riskTestIds.memberMembershipId);
    await user.selectOptions(within(form).getByLabelText("Treatment option"), "transfer");
    await user.selectOptions(within(form).getByLabelText("Inherent likelihood"), "4");
    await user.selectOptions(within(form).getByLabelText("Inherent impact"), "4");
    await user.click(within(form).getByRole("button", { name: "Create risk" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) => String(input).endsWith("/risks") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        risk_code: "ACME-RSK-010",
        title: "Synthetic vendor outage",
        risk_statement: "A synthetic vendor outage could interrupt a demo service.",
        cause: null,
        event: null,
        consequence: null,
        category_id: riskTestIds.accessCategoryId,
        owner_membership_id: riskTestIds.memberMembershipId,
        treatment_option: "transfer",
        status: "identified",
        inherent_likelihood: 4,
        inherent_impact: 4,
        residual_likelihood: null,
        residual_impact: null,
        review_date: null,
      });
    });

    expect(
      await screen.findByRole("heading", {
        name: "ACME-RSK-010 — Synthetic vendor outage",
      }),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("16 · Critical")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Morgan Member").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Risk code")).toHaveValue("");
  });

  it("updates scores and status with a status note and shows the history entry", async () => {
    const fetchMock = stubRiskApi({ session: true });
    const { user } = renderApp(["/risks"]);

    await user.click(await screen.findByRole("button", { name: "Open risk ACME-RSK-001" }));
    const form = await screen.findByRole("form", { name: "Edit risk ACME-RSK-001" });
    const noteInput = within(form).getByLabelText("Status note");
    expect(noteInput).toBeDisabled();

    await user.selectOptions(within(form).getByLabelText("Inherent likelihood"), "5");
    await user.selectOptions(within(form).getByLabelText("Inherent impact"), "5");
    await user.selectOptions(within(form).getByLabelText("Residual likelihood"), "2");
    await user.selectOptions(within(form).getByLabelText("Residual impact"), "3");
    await user.selectOptions(within(form).getByLabelText("Status"), "treatment_planned");
    expect(noteInput).toBeEnabled();
    await user.type(noteInput, "Treatment selected.");
    await user.click(within(form).getByRole("button", { name: "Save risk" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/risks/${riskTestIds.seededRiskId}`) && init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body.inherent_likelihood).toBe(5);
      expect(body.inherent_impact).toBe(5);
      expect(body.residual_likelihood).toBe(2);
      expect(body.residual_impact).toBe(3);
      expect(body.status).toBe("treatment_planned");
      expect(body.status_note).toBe("Treatment selected.");
    });

    expect((await screen.findAllByText("25 · Critical")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("6 · Medium").length).toBeGreaterThan(0);
    const history = screen.getByRole("region", { name: "Risk status history table" });
    expect(within(history).getByText("Treatment selected.")).toBeInTheDocument();
    expect((await screen.findAllByText("Treatment planned")).length).toBeGreaterThan(0);
    const refreshedForm = await screen.findByRole("form", { name: "Edit risk ACME-RSK-001" });
    expect(within(refreshedForm).getByLabelText("Status note")).toBeDisabled();
  });

  it("links a control and removes an existing risk-control link", async () => {
    const fetchMock = stubRiskApi({ session: true });
    const { user } = renderApp(["/risks"]);

    await user.click(await screen.findByRole("button", { name: "Open risk ACME-RSK-001" }));
    const linkForm = await screen.findByRole("form", {
      name: "Link control to ACME-RSK-001",
    });
    const controlSelect = within(linkForm).getByLabelText("Control");
    await user.selectOptions(
      controlSelect,
      within(controlSelect).getByRole("option", { name: /ACME-CTL-003/ }),
    );
    await user.selectOptions(within(linkForm).getByLabelText("Relationship"), "supporting");
    await user.click(within(linkForm).getByRole("button", { name: "Link control" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/risks/${riskTestIds.seededRiskId}/controls/${riskTestIds.controlThreeId}`,
          ) && init?.method === "PUT",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        relationship_type: "supporting",
      });
    });

    const links = await screen.findByRole("region", { name: "Risk control links table" });
    expect(await within(links).findByText("ACME-CTL-003")).toBeInTheDocument();

    await user.click(within(links).getByRole("button", { name: "Remove link for ACME-CTL-001" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/risks/${riskTestIds.seededRiskId}/controls/${riskTestIds.controlOneId}`,
          ) && init?.method === "DELETE",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
    await waitFor(() => {
      expect(
        within(screen.getByRole("region", { name: "Risk control links table" })).queryByText(
          "ACME-CTL-001",
        ),
      ).not.toBeInTheDocument();
    });
  });

  it("adds a treatment plan and updates the status of an existing one", async () => {
    const fetchMock = stubRiskApi({ session: true });
    const { user } = renderApp(["/risks"]);

    await user.click(await screen.findByRole("button", { name: "Open risk ACME-RSK-001" }));
    const addForm = await screen.findByRole("form", {
      name: "Add treatment plan for ACME-RSK-001",
    });
    await user.type(
      within(addForm).getByLabelText("Treatment action"),
      "Agree a synthetic continuity plan with the vendor.",
    );
    await user.selectOptions(
      within(addForm).getByLabelText("Treatment owner"),
      riskTestIds.memberMembershipId,
    );
    fireEvent.change(within(addForm).getByLabelText("Target date"), {
      target: { value: "2027-09-30" },
    });
    await user.click(within(addForm).getByRole("button", { name: "Add treatment" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/risks/${riskTestIds.seededRiskId}/treatments`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        treatment_description: "Agree a synthetic continuity plan with the vendor.",
        owner_membership_id: riskTestIds.memberMembershipId,
        target_date: "2027-09-30",
        status: "planned",
      });
    });

    const treatments = await screen.findByRole("region", {
      name: "Risk treatment plans table",
    });
    expect(
      await within(treatments).findByText("Agree a synthetic continuity plan with the vendor."),
    ).toBeInTheDocument();

    await user.click(
      within(treatments).getByRole("button", {
        name: `Edit treatment ${riskTestIds.seededTreatmentId}`,
      }),
    );
    const editForm = await screen.findByRole("form", {
      name: "Edit treatment plan for ACME-RSK-001",
    });
    const descriptionInput = within(editForm).getByLabelText("Treatment action");
    await user.clear(descriptionInput);
    await user.type(descriptionInput, "Close the synthetic treatment plan.");
    await user.selectOptions(within(editForm).getByLabelText("Status"), "completed");
    await user.click(within(editForm).getByRole("button", { name: "Save treatment" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/risks/${riskTestIds.seededRiskId}/treatments/${riskTestIds.seededTreatmentId}`,
          ) && init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body.treatment_description).toBe("Close the synthetic treatment plan.");
      expect(body.status).toBe("completed");
    });

    const refreshedTreatments = screen.getByRole("region", {
      name: "Risk treatment plans table",
    });
    expect(
      await within(refreshedTreatments).findByText("Close the synthetic treatment plan."),
    ).toBeInTheDocument();
    expect(await within(refreshedTreatments).findByText("Completed")).toBeInTheDocument();
    expect(
      await screen.findByRole("form", { name: "Add treatment plan for ACME-RSK-001" }),
    ).toBeInTheDocument();
  });

  it("shows a clear workspace error and a risk creation error with its request ID", async () => {
    stubRiskApi({
      workspaceError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-risk-denied",
      },
    });
    const { unmount } = renderApp(["/risks"]);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Risk workspace could not be loaded");
    expect(alert).toHaveTextContent("req-risk-denied");
    expect(alert).toHaveTextContent("risk.read");
    unmount();

    const fetchMock = stubRiskApi({
      session: true,
      createError: {
        status: 409,
        code: "conflict",
        message: "A risk with this code already exists.",
        requestId: "req-risk-conflict",
      },
    });
    const { user } = renderApp(["/risks"]);

    await screen.findByRole("heading", { name: "Create a risk" });
    const form = screen.getByRole("form", { name: "Create risk" });
    await user.type(within(form).getByLabelText("Risk code"), "ACME-RSK-001");
    await user.type(within(form).getByLabelText("Title"), "Duplicate risk");
    await user.type(within(form).getByLabelText("Risk statement"), "Synthetic duplicate risk.");
    await user.click(within(form).getByRole("button", { name: "Create risk" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Risk could not be created");
    expect(screen.getByRole("alert")).toHaveTextContent("req-risk-conflict");
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) => String(input).endsWith("/risks") && (init?.method ?? "GET") === "POST",
      ),
    ).toBe(true);
  });

  it("validates and imports risks from CSV", async () => {
    const fetchMock = stubRiskApi({ session: true });
    const { user } = renderApp(["/risks"]);

    const csv = "risk_code,title\nACME-RSK-050,Imported risk";
    const input = await screen.findByLabelText("Risks CSV data");
    await user.type(input, csv);
    await user.click(screen.getByRole("button", { name: "Validate CSV" }));
    expect(await screen.findByText("CSV validation complete")).toBeInTheDocument();
    expect(screen.getByText("Dry run: 1 row(s), 1 valid, 0 error(s).")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Import rows" }));
    expect(await screen.findByText("Imported 1 row(s).")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([inputCall, init]) =>
          String(inputCall).includes("/api/v1/imports/risks") &&
          init?.method === "POST" &&
          JSON.parse(String(init.body)).dry_run === false,
      );
      expect(call).toBeDefined();
    });
  });
});
