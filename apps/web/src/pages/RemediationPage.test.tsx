import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { testOrganizationId } from "../test/mockAdminApi";
import { remediationTestIds, stubRemediationApi } from "../test/mockRemediationApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("RemediationPage", () => {
  it("lists overdue escalations, scans with a chosen date and resolves an item", async () => {
    const { fetchMock } = stubRemediationApi();
    const { user } = renderApp(["/remediation"]);

    expect(await screen.findByRole("heading", { name: "Remediation SLA" })).toBeInTheDocument();
    expect(screen.getByText("Remediation SLA", { selector: ".topbar-page" })).toBeInTheDocument();
    const table = await screen.findByRole("region", { name: "Remediation escalations table" });
    expect(within(table).getByText("ACT-0001")).toBeInTheDocument();
    expect(within(table).getByText("DSR-2026-001")).toBeInTheDocument();
    expect(within(table).getByText("Avery Admin")).toBeInTheDocument();

    await user.type(screen.getByLabelText("As of date"), "2026-12-20");
    await user.click(screen.getByRole("button", { name: "Scan overdue items" }));
    expect(
      await screen.findByText("SLA scan completed. 2 escalation(s) tracked."),
    ).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/remediation/escalations/scan?as_of=2026-12-20") &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    });
    expect(await screen.findByText("19 day(s)")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Resolve escalation ACT-0001" }));
    expect(await screen.findByText("Escalation ACT-0001 marked as resolved.")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input, init]) => {
        const url = new URL(String(input), "http://localhost");
        return (
          url.pathname ===
            `/api/v1/remediation/escalations/${remediationTestIds.ACTION_ESCALATION_ID}` &&
          url.searchParams.get("organization_id") === testOrganizationId &&
          init?.method === "PATCH"
        );
      });
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ status: "resolved" });
    });
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: "Resolve escalation ACT-0001" }),
      ).not.toBeInTheDocument();
    });
  });

  it("filters escalations by status and hides actions without manage permission", async () => {
    const { fetchMock } = stubRemediationApi({
      permissions: ["organization.read", "remediation.read"],
    });
    const { user } = renderApp(["/remediation"]);

    const table = await screen.findByRole("region", { name: "Remediation escalations table" });
    expect(within(table).getByText("ACT-0001")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Scan overdue items" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Resolve escalation/ })).not.toBeInTheDocument();
    expect(
      screen.getByText("Scan and resolve actions need the remediation.manage permission."),
    ).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by status"), "notified");
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).includes("/remediation/escalations?status=notified"),
        ),
      ).toBe(true);
    });
    const filtered = await screen.findByRole("region", { name: "Remediation escalations table" });
    expect(await within(filtered).findByText("DSR-2026-001")).toBeInTheDocument();
    expect(within(filtered).queryByText("ACT-0001")).not.toBeInTheDocument();
  });

  it("blocks users without remediation.read", async () => {
    stubRemediationApi({ permissions: ["organization.read"] });
    renderApp(["/remediation"]);

    expect(await screen.findByText("Read access required")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Remediation escalations table" })).toBeNull();
  });
});
