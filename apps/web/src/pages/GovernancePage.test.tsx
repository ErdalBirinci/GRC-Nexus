import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { stubGovernanceApi } from "../test/mockGovernanceApi";
import { GovernancePage } from "./GovernancePage";

function renderGovernancePage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/governance"]}>
        <GovernancePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { user, queryClient };
}

describe("GovernancePage", () => {
  it("lists AI systems and regulatory updates, then edits an AI system with CSRF", async () => {
    const fetchMock = stubGovernanceApi();
    const { user } = renderGovernancePage();

    expect(await screen.findByRole("heading", { name: "Governance" })).toBeInTheDocument();
    const aiTable = await screen.findByRole("region", { name: "AI systems table" });
    expect(within(aiTable).getByText("AI-CV-001")).toBeInTheDocument();
    expect(within(aiTable).getByText("Resume screening assistant")).toBeInTheDocument();

    const regulatoryTable = await screen.findByRole("region", {
      name: "Regulatory updates table",
    });
    expect(within(regulatoryTable).getByText("REG-EU-001")).toBeInTheDocument();
    expect(within(regulatoryTable).getByText("AI transparency guidance")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Edit AI system AI-CV-001" }));
    const form = await screen.findByRole("form", { name: "Edit AI system" });
    const nameInput = within(form).getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Updated screening assistant");
    await user.click(within(form).getByRole("button", { name: "Save AI system" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/governance/ai-systems/51515151-5151-4151-8151-000000000001") &&
          init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        name: "Updated screening assistant",
      });
    });
    expect(await screen.findByText("Updated screening assistant")).toBeInTheDocument();
  });

  it("shows framework versions and rejects a mapping only with a review note", async () => {
    const fetchMock = stubGovernanceApi();
    const { user } = renderGovernancePage();

    const versionsTable = await screen.findByRole("region", {
      name: "Framework versions table",
    });
    expect(within(versionsTable).getByText("SYN-BASE")).toBeInTheDocument();
    expect(within(versionsTable).getByText("2026.1")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Version label"), "2027.1");
    await user.selectOptions(
      screen.getByLabelText("Framework"),
      "11111111-1111-4111-8111-000000000001",
    );
    await user.click(screen.getByRole("button", { name: "Create version" }));
    expect(await screen.findByText("2027.1")).toBeInTheDocument();

    const mappingsTable = await screen.findByRole("region", {
      name: "Cross-framework mappings table",
    });
    const reject = within(mappingsTable).getByRole("button", {
      name: "Reject mapping GOV-01 to IAM-01",
    });
    expect(reject).toBeDisabled();
    await user.type(
      within(mappingsTable).getByLabelText("Review note for GOV-01 to IAM-01"),
      "Rationale is too broad.",
    );
    expect(reject).toBeEnabled();
    await user.click(reject);

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes(
            "/cross-framework-mappings/54545454-5454-4454-8454-000000000001/review",
          ) && init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        status: "rejected",
        review_note: "Rationale is too broad.",
      });
    });
    expect(await within(mappingsTable).findByText("Rejected")).toBeInTheDocument();
  });
});
