import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { reportTestIds, stubReportsApi } from "../test/mockReportsApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("MyWorkPage", () => {
  it("lists open actions assigned to the current membership", async () => {
    stubReportsApi({
      membershipId: reportTestIds.memberMembershipId,
      permissions: ["organization.read", "action.read", "evidence.read"],
    });
    renderApp(["/my-work"]);

    expect(await screen.findByRole("heading", { name: "My Work" })).toBeInTheDocument();
    expect(screen.getByText("My Work", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    expect(within(sidebar).getByRole("link", { name: "My Work" })).toHaveAttribute(
      "aria-current",
      "page",
    );

    expect(await screen.findByRole("heading", { name: "My assigned actions" })).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Configure synthetic backup failure alert" }),
    ).toHaveAttribute("href", "/actions");
    expect(
      screen.getByRole("link", { name: "Review synthetic access rights" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Complete synthetic tabletop exercise" }),
    ).not.toBeInTheDocument();

    const summary = screen.getByLabelText("My work summary");
    expect(within(summary).getAllByText("2").length).toBeGreaterThan(0);
    const overdueCard = screen
      .getByRole("link", { name: "Review synthetic access rights" })
      .closest(".report-item-row");
    expect(overdueCard).not.toBeNull();
    expect(within(overdueCard as HTMLElement).getByText("Overdue")).toBeInTheDocument();
    expect(within(overdueCard as HTMLElement).getByText("High")).toBeInTheDocument();

    const quickLinksHeading = screen.getByRole("heading", { name: "Quick links" });
    const quickLinks = quickLinksHeading.closest("section");
    expect(quickLinks).not.toBeNull();
    expect(
      within(quickLinks as HTMLElement).getByRole("link", { name: "Action center" }),
    ).toHaveAttribute("href", "/actions");
    expect(
      within(quickLinks as HTMLElement).getByRole("link", { name: "Evidence" }),
    ).toHaveAttribute("href", "/evidence");
    expect(
      within(quickLinks as HTMLElement).queryByRole("link", { name: "Audits" }),
    ).not.toBeInTheDocument();
    expect(
      within(quickLinks as HTMLElement).queryByRole("link", { name: "Documents" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Executive dashboard" })).not.toBeInTheDocument();
  });

  it("shows an empty state and dashboard link for an administrator without assigned actions", async () => {
    stubReportsApi();
    renderApp(["/my-work"]);

    expect(await screen.findByRole("heading", { name: "My assigned actions" })).toBeInTheDocument();
    expect(await screen.findByText("No assigned actions.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Executive dashboard" })).toHaveAttribute(
      "href",
      "/reports",
    );
  });

  it("explains when the action read permission is missing", async () => {
    stubReportsApi({ permissions: ["organization.read", "report.read"] });
    renderApp(["/my-work"]);

    expect(await screen.findByText("My Work access required")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "My assigned actions" })).not.toBeInTheDocument();
  });
});
