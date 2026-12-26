import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubPrivacyApi } from "../test/mockPrivacyApi";
import { renderApp } from "../test/renderApp";

describe("PrivacyPage", () => {
  it("shows the RoPA, DPIA and DSR workspaces and completes a data subject request", async () => {
    const { fetchMock } = stubPrivacyApi();
    const { user } = renderApp(["/privacy"]);

    expect(await screen.findByRole("heading", { name: "Privacy Operations" })).toBeInTheDocument();
    expect(
      screen.getByText("Privacy Operations", { selector: ".topbar-page" }),
    ).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const navLink = within(sidebar).getByRole("link", { name: "Privacy" });
    expect(navLink).toHaveAttribute("href", "/privacy");
    expect(navLink).toHaveAttribute("aria-current", "page");

    const activitiesTable = await screen.findByRole("region", {
      name: "Processing activities table",
    });
    expect(within(activitiesTable).getByText("HR-PROC-001")).toBeInTheDocument();
    expect(within(activitiesTable).getByText("Avery Admin")).toBeInTheDocument();

    const dpiaTable = await screen.findByRole("region", { name: "DPIAs table" });
    expect(within(dpiaTable).getByText("Synthetic HR records DPIA")).toBeInTheDocument();
    expect(within(dpiaTable).getByText("Pending dpo")).toBeInTheDocument();

    const dsrTable = await screen.findByRole("region", {
      name: "Data subject requests table",
    });
    expect(within(dsrTable).getByText("DSR-2026-001")).toBeInTheDocument();
    expect(within(dsrTable).getByText("2027-01-09")).toBeInTheDocument();
    expect(within(dsrTable).queryByText("Overdue")).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Open data subject request DSR-2026-001" }),
    );
    const updateForm = await screen.findByRole("form", {
      name: "Update data subject request",
    });
    expect(
      within(updateForm).getByRole("heading", { name: "Update DSR-2026-001" }),
    ).toBeInTheDocument();
    await user.selectOptions(within(updateForm).getByLabelText("Request status"), "completed");
    await user.type(
      within(updateForm).getByLabelText("Resolution summary"),
      "Synthetic access export delivered to the verified requester.",
    );
    await user.click(within(updateForm).getByRole("button", { name: "Save request" }));

    expect(
      await screen.findByText("Data subject request DSR-2026-001 was updated."),
    ).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/privacy/data-subject-requests/") &&
          (init?.method ?? "GET") === "PATCH",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        status: "completed",
        identity_verified: true,
        resolution_summary: "Synthetic access export delivered to the verified requester.",
      });
    });
    await waitFor(() => {
      const table = screen.getByRole("region", { name: "Data subject requests table" });
      expect(within(table).getAllByText("Completed").length).toBeGreaterThan(0);
    });
  });

  it("creates a processing activity with an owner and vendor link", async () => {
    const { fetchMock } = stubPrivacyApi();
    const { user } = renderApp(["/privacy"]);

    await screen.findByRole("region", { name: "Processing activities table" });
    await user.click(screen.getByRole("button", { name: "Add processing activity" }));
    const form = await screen.findByRole("form", { name: "Create processing activity" });
    await user.type(within(form).getByLabelText("Activity code"), "new-proc-001");
    await user.type(within(form).getByLabelText("Activity name"), "Synthetic analytics");
    await user.selectOptions(within(form).getByLabelText("Lawful basis"), "legitimate_interests");
    await user.type(within(form).getByLabelText("Retention period"), "14 months");
    await user.type(within(form).getByLabelText("Data subject categories"), "Synthetic visitors");
    await user.type(
      within(form).getByLabelText("Personal data categories"),
      "Usage events and IP address",
    );
    await user.type(within(form).getByLabelText("Purpose"), "Synthetic product usage analytics.");
    await user.selectOptions(
      within(form).getByLabelText("Owner"),
      "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
    );
    await user.selectOptions(
      within(form).getByLabelText("Processor or vendor"),
      "d4d4d4d4-d4d4-44d4-84d4-000000000001",
    );
    await user.click(within(form).getByRole("button", { name: "Save processing activity" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/privacy/processing-activities?") &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        activity_code: "new-proc-001",
        name: "Synthetic analytics",
        lawful_basis: "legitimate_interests",
        owner_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
        vendor_id: "d4d4d4d4-d4d4-44d4-84d4-000000000001",
        special_category_data: false,
        status: "draft",
      });
    });

    const table = await screen.findByRole("region", { name: "Processing activities table" });
    expect(await within(table).findByText("NEW-PROC-001")).toBeInTheDocument();
    expect(within(table).getByText("Synthetic analytics")).toBeInTheDocument();
  });

  it("hides management actions for read-only users", async () => {
    stubPrivacyApi({ permissions: ["privacy.read"] });
    const { user } = renderApp(["/privacy"]);

    await screen.findByRole("region", { name: "Processing activities table" });
    expect(
      screen.queryByRole("button", { name: "Add processing activity" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add DPIA" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Add data subject request" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add breach" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add transfer" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add consent" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit processing activity HR-PROC-001" }),
    ).not.toBeInTheDocument();
    expect(
      await screen.findByRole("region", { name: "Privacy breaches table" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Privacy transfers table" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Privacy consents table" })).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "View data subject request DSR-2026-001" }),
    );
    expect(
      await screen.findByText("You need the privacy.manage permission to update this request."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("form", { name: "Update data subject request" }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(
      screen.queryByText("You need the privacy.manage permission to update this request."),
    ).not.toBeInTheDocument();
  });

  it("keeps DPIA activity options when the RoPA list is filtered", async () => {
    stubPrivacyApi();
    const { user } = renderApp(["/privacy"]);

    await screen.findByRole("region", { name: "Processing activities table" });
    await user.type(screen.getByLabelText("Search processing activities"), "no-match-filter");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(
      await screen.findByText(/No processing activities match these filters/),
    ).toBeInTheDocument();

    const addDpia = screen.getByRole("button", { name: "Add DPIA" });
    expect(addDpia).toBeEnabled();
    await user.click(addDpia);
    const form = await screen.findByRole("form", { name: "Create DPIA" });
    const activitySelect = within(form).getByLabelText("Processing activity") as HTMLSelectElement;
    expect(activitySelect.value).not.toBe("");
    expect(
      within(activitySelect).getByText("HR-PROC-001 — Synthetic employee HR records"),
    ).toBeInTheDocument();
  });

  it("creates breach, transfer and consent register records", async () => {
    const { fetchMock } = stubPrivacyApi();
    const { user } = renderApp(["/privacy"]);

    const breachTable = await screen.findByRole("region", { name: "Privacy breaches table" });
    expect(within(breachTable).getByText("BR-2026-001")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add breach" }));
    const breachForm = await screen.findByRole("form", { name: "Create privacy breach" });
    await user.type(within(breachForm).getByLabelText("Breach code"), "br-2026-002");
    await user.type(within(breachForm).getByLabelText("Breach title"), "Synthetic email exposure");
    await user.type(
      within(breachForm).getByLabelText("Breach description"),
      "Synthetic exposed mailbox.",
    );
    await user.type(
      within(breachForm).getByLabelText("Affected data categories"),
      "Contact details",
    );
    await user.selectOptions(within(breachForm).getByLabelText("Breach risk level"), "high");
    await user.click(within(breachForm).getByLabelText("Supervisory notification required"));
    await user.click(within(breachForm).getByRole("button", { name: "Save breach" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/privacy/breaches?") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        breach_code: "br-2026-002",
        title: "Synthetic email exposure",
        risk_level: "high",
        supervisory_notification_required: true,
      });
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
    await waitFor(() => {
      expect(within(breachTable).getByText("BR-2026-002")).toBeInTheDocument();
    });

    const transferTable = await screen.findByRole("region", { name: "Privacy transfers table" });
    await user.click(screen.getByRole("button", { name: "Add transfer" }));
    const transferForm = await screen.findByRole("form", { name: "Create privacy transfer" });
    await user.type(within(transferForm).getByLabelText("Transfer code"), "tr-2026-002");
    await user.type(within(transferForm).getByLabelText("Recipient name"), "Synthetic Payroll EU");
    await user.type(within(transferForm).getByLabelText("Recipient country"), "DE");
    await user.type(within(transferForm).getByLabelText("TIA summary"), "Synthetic TIA.");
    await user.click(within(transferForm).getByRole("button", { name: "Save transfer" }));
    await waitFor(() => {
      expect(within(transferTable).getByText("TR-2026-002")).toBeInTheDocument();
    });

    const consentTable = await screen.findByRole("region", { name: "Privacy consents table" });
    await user.click(screen.getByRole("button", { name: "Add consent" }));
    const consentForm = await screen.findByRole("form", { name: "Create privacy consent" });
    await user.type(within(consentForm).getByLabelText("Consent code"), "con-2026-002");
    await user.type(
      within(consentForm).getByLabelText("Subject reference (pseudonymous)"),
      "SUBJ-SYN-002",
    );
    await user.type(within(consentForm).getByLabelText("Consent purpose"), "Synthetic newsletter");
    await user.click(within(consentForm).getByRole("button", { name: "Save consent" }));
    await waitFor(() => {
      expect(within(consentTable).getByText("CON-2026-002")).toBeInTheDocument();
    });
  }, 15000);

  it("sends a configurable due_days value when creating a data subject request", async () => {
    const { fetchMock } = stubPrivacyApi();
    const { user } = renderApp(["/privacy"]);

    await screen.findByRole("region", { name: "Data subject requests table" });
    await user.click(screen.getByRole("button", { name: "Add data subject request" }));
    const form = await screen.findByRole("form", { name: "Create data subject request" });
    await user.type(within(form).getByLabelText("Request code"), "dsr-2026-002");
    await user.type(within(form).getByLabelText("Requester name"), "Synthetic Requester");
    const dueDays = within(form).getByLabelText("Response deadline (days)");
    fireEvent.change(dueDays, { target: { value: "45" } });
    await user.click(within(form).getByRole("button", { name: "Save data subject request" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/privacy/data-subject-requests?") &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        request_code: "dsr-2026-002",
        due_days: 45,
      });
    });
    const table = await screen.findByRole("region", { name: "Data subject requests table" });
    expect(await within(table).findByText("DSR-2026-002")).toBeInTheDocument();
  });

  it("blocks users without privacy.read", async () => {
    stubPrivacyApi({ permissions: [] });
    renderApp(["/privacy"]);

    expect(await screen.findByText("Privacy access required")).toBeInTheDocument();
    expect(
      screen.getByText("You need the privacy.read permission to view Privacy Operations."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: "Processing activities table" }),
    ).not.toBeInTheDocument();
  });
});
