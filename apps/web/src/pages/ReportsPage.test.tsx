import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { reportTestIds, stubReportsApi } from "../test/mockReportsApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function metricCard(label: string): HTMLElement {
  const labelNode = screen.getByText(label, { selector: ".report-metric-label" });
  const card = labelNode.closest(".report-metric");
  if (!(card instanceof HTMLElement)) {
    throw new Error(`Metric card not found for ${label}`);
  }
  return card;
}

describe("ReportsPage", () => {
  it("renders persisted KPIs, overdue items, activity and metric definitions", async () => {
    stubReportsApi();
    const { user } = renderApp(["/reports"]);

    expect(await screen.findByRole("heading", { name: "Executive dashboard" })).toBeInTheDocument();
    expect(screen.getByText("Reports", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const reportsLink = within(sidebar).getByRole("link", { name: "Reports" });
    expect(reportsLink).toHaveAttribute("href", "/reports");
    expect(reportsLink).toHaveAttribute("aria-current", "page");
    expect(screen.getAllByText("Synthetic demo data").length).toBeGreaterThan(0);
    expect(
      screen.getByText(/This local build uses synthetic demo records only/),
    ).toBeInTheDocument();

    expect(await screen.findByRole("heading", { name: "Controls summary" })).toBeInTheDocument();
    expect(within(metricCard("Total controls")).getByText("2")).toBeInTheDocument();
    expect(within(metricCard("Implemented controls")).getByText("1")).toBeInTheDocument();
    expect(within(metricCard("Not assessed")).getByText("1")).toBeInTheDocument();
    expect(within(metricCard("Implementation rate")).getByText("50%")).toBeInTheDocument();
    expect(within(metricCard("Assessment coverage")).getByText("50%")).toBeInTheDocument();
    expect(within(metricCard("High or critical open findings")).getByText("1")).toBeInTheDocument();
    expect(within(metricCard("Audit test pass rate")).getByText("50%")).toBeInTheDocument();

    // Additional management widgets: SoA coverage, approvals queue and remediation.
    expect(
      screen.getByRole("heading", { name: "Statement of Applicability summary" }),
    ).toBeInTheDocument();
    expect(within(metricCard("Total SoA entries")).getByText("120")).toBeInTheDocument();
    expect(within(metricCard("SoA approval rate")).getByText("50%")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Approvals queue" })).toBeInTheDocument();
    expect(within(metricCard("Pending approvals")).getByText("2")).toBeInTheDocument();
    expect(within(metricCard("Audit plans awaiting approval")).getByText("1")).toBeInTheDocument();
    expect(
      within(metricCard("Action closures awaiting approval")).getByText("0"),
    ).toBeInTheDocument();
    expect(within(metricCard("Risk acceptances pending")).getByText("1")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Remediation escalations" })).toBeInTheDocument();
    expect(within(metricCard("Open escalations")).getByText("2")).toBeInTheDocument();
    expect(within(metricCard("Overdue open escalations")).getByText("1")).toBeInTheDocument();
    expect(within(metricCard("Resolved escalations")).getByText("1")).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Overdue items" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review synthetic access rights" })).toHaveAttribute(
      "href",
      "/actions",
    );
    expect(screen.getByText("6 days overdue")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Upcoming items (next 30 days)" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Synthetic access review sample" })).toHaveAttribute(
      "href",
      "/evidence",
    );
    expect(screen.getByText("Due in 10 days")).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Recent activity" })).toBeInTheDocument();
    expect(screen.getByText("Action created")).toBeInTheDocument();
    expect(screen.getByText("action.created")).toBeInTheDocument();
    expect(screen.getAllByText(/Avery Admin/).length).toBeGreaterThan(0);

    await user.click(screen.getByText("Show metric formulas and definitions"));
    expect(screen.getByText("Implemented controls / all controls * 100")).toBeInTheDocument();
    expect(
      screen.getByText("Not assessed and not applicable controls are never counted as compliant."),
    ).toBeInTheDocument();
  });

  it("opens a drill-down for a KPI and changes the reporting window", async () => {
    const { dashboardCalls, drilldownCalls } = stubReportsApi();
    const { user } = renderApp(["/reports"]);

    await screen.findByRole("heading", { name: "Controls summary" });
    await user.click(screen.getByRole("button", { name: "View records for Not assessed" }));

    expect(
      await screen.findByRole("heading", { name: "Not assessed controls" }),
    ).toBeInTheDocument();
    expect(drilldownCalls).toEqual([{ category: "controls", filter: "not_assessed" }]);
    const table = await screen.findByRole("table", { name: "Not assessed controls records" });
    expect(within(table).getByText("ACME-CTL-002")).toBeInTheDocument();
    expect(within(table).getByText("Backup monitoring")).toBeInTheDocument();
    expect(within(table).getByRole("link", { name: "Open ACME-CTL-002" })).toHaveAttribute(
      "href",
      "/controls",
    );

    await user.click(screen.getByRole("button", { name: "Close drill-down" }));
    expect(
      screen.queryByRole("heading", { name: "Not assessed controls" }),
    ).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "View records for Unscored residual risks" }),
    );
    await waitFor(() => {
      expect(drilldownCalls.at(-1)).toEqual({ category: "risks", filter: "unscored_residual" });
    });
    await user.click(screen.getByRole("button", { name: "Close drill-down" }));

    await user.click(
      screen.getByRole("button", { name: "View records for High or critical open findings" }),
    );
    await waitFor(() => {
      expect(drilldownCalls.at(-1)).toEqual({
        category: "findings",
        filter: "open_high_critical",
      });
    });
    await user.click(screen.getByRole("button", { name: "Close drill-down" }));

    await user.click(
      screen.getByRole("button", { name: "View records for Audit plans awaiting approval" }),
    );
    await waitFor(() => {
      expect(drilldownCalls.at(-1)).toEqual({
        category: "audits",
        filter: "pending_approval",
      });
    });
    await user.click(screen.getByRole("button", { name: "Close drill-down" }));

    await user.click(
      screen.getByRole("button", { name: "View records for Action closures awaiting approval" }),
    );
    await waitFor(() => {
      expect(drilldownCalls.at(-1)).toEqual({
        category: "actions",
        filter: "pending_closure",
      });
    });
    await user.click(screen.getByRole("button", { name: "Close drill-down" }));

    await user.selectOptions(screen.getByLabelText("Reporting window"), "7");
    await waitFor(() => {
      expect(dashboardCalls.at(-1)?.windowDays).toBe("7");
    });
    expect(
      await screen.findByRole("heading", { name: "Upcoming items (next 7 days)" }),
    ).toBeInTheDocument();
  });

  it("filters summary sections by domain", async () => {
    stubReportsApi();
    const { user } = renderApp(["/reports"]);

    await screen.findByRole("heading", { name: "Controls summary" });
    const domainFilters = screen.getByRole("group", { name: "Domain filters" });
    await user.click(within(domainFilters).getByRole("button", { name: "Risks" }));

    expect(screen.getByRole("heading", { name: "Risk summary" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Controls summary" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Statement of Applicability summary" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Document summary" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Approvals queue" })).toBeInTheDocument();

    await user.click(within(domainFilters).getByRole("button", { name: "Audits" }));
    expect(
      screen.getByRole("heading", { name: "Audit, finding and action summary" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Risk summary" })).not.toBeInTheDocument();

    await user.click(within(domainFilters).getByRole("button", { name: "All domains" }));
    expect(screen.getByRole("heading", { name: "Controls summary" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Risk summary" })).toBeInTheDocument();
  });

  it("handles an empty tenant with zeros, missing rates and empty lists", async () => {
    stubReportsApi({ empty: true });
    renderApp(["/reports"]);

    expect(await screen.findByRole("heading", { name: "Controls summary" })).toBeInTheDocument();
    expect(within(metricCard("Total controls")).getByText("0")).toBeInTheDocument();
    expect(within(metricCard("Implementation rate")).getByText("—")).toBeInTheDocument();
    expect(within(metricCard("Assessment coverage")).getByText("—")).toBeInTheDocument();
    expect(within(metricCard("Audit test pass rate")).getByText("—")).toBeInTheDocument();
    expect(screen.getByText("No overdue items.")).toBeInTheDocument();
    expect(screen.getByText("No upcoming items in this window.")).toBeInTheDocument();
    expect(screen.getByText("No recent activity.")).toBeInTheDocument();
  });

  it("explains when the report read permission is missing", async () => {
    stubReportsApi({ permissions: ["organization.read", "action.read"] });
    renderApp(["/reports"]);

    const message = await screen.findByText("Reporting access required");
    const alert = message.closest(".alert");
    expect(alert).not.toBeNull();
    expect(within(alert as HTMLElement).getByRole("link", { name: "My Work" })).toHaveAttribute(
      "href",
      "/my-work",
    );
    expect(
      within(alert as HTMLElement).getByRole("link", { name: "Action center" }),
    ).toHaveAttribute("href", "/actions");
    expect(screen.queryByRole("heading", { name: "Controls summary" })).not.toBeInTheDocument();
  });

  it("downloads a CSV export with the report export permission", async () => {
    const { exportCalls } = stubReportsApi();
    const createObjectUrl = vi.fn(() => "blob:synthetic-report");
    if (typeof URL.createObjectURL === "function") {
      vi.spyOn(URL, "createObjectURL").mockImplementation(createObjectUrl);
    }
    if (typeof URL.revokeObjectURL === "function") {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
    }
    const { user } = renderApp(["/reports"]);

    await screen.findByRole("heading", { name: "CSV exports" });
    expect(screen.getAllByRole("button", { name: /^Export .* CSV$/ })).toHaveLength(8);

    await user.click(screen.getByRole("button", { name: "Export Controls CSV" }));
    await waitFor(() => {
      expect(exportCalls).toHaveLength(1);
    });
    expect(exportCalls[0]?.path).toContain(
      `/api/v1/organizations/${reportTestIds.organizationId}/reports/exports/controls.csv`,
    );
    expect(exportCalls[0]?.path).not.toContain("window_days");
    expect(exportCalls[0]?.headers.get("Accept")).toBe("text/csv");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("hides CSV exports without the report export permission", async () => {
    stubReportsApi({
      permissions: ["organization.read", "report.read"],
    });
    renderApp(["/reports"]);

    expect(await screen.findByRole("heading", { name: "CSV exports" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Export .* CSV$/ })).not.toBeInTheDocument();
    expect(screen.getByText(/CSV exports need the report.export permission/)).toBeInTheDocument();
  });

  it("shows export errors with the request ID", async () => {
    stubReportsApi({
      exportError: {
        status: 403,
        code: "permission_denied",
        message: "You do not have permission to perform this action.",
        requestId: "req-export-denied",
      },
    });
    const { user } = renderApp(["/reports"]);

    await screen.findByRole("heading", { name: "CSV exports" });
    await user.click(screen.getByRole("button", { name: "Export Risks CSV" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Report export failed");
    expect(alert).toHaveTextContent("req-export-denied");
  });

  it("shows a dashboard load error with the request ID", async () => {
    stubReportsApi({
      dashboardError: {
        status: 500,
        code: "internal_error",
        message: "An unexpected error occurred.",
        requestId: "req-dashboard-failed",
      },
    });
    renderApp(["/reports"]);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Dashboard could not be loaded");
    expect(alert).toHaveTextContent("req-dashboard-failed");
  });
});
