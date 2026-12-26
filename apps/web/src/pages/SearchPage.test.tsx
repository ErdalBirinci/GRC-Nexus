import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { stubSearchApi } from "../test/mockSearchApi";
import { SearchPage } from "./SearchPage";

function renderSearchPage(initialEntry = "/search") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <SearchPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { user, queryClient };
}

describe("SearchPage", () => {
  it("searches allowed modules and links to matching records", async () => {
    stubSearchApi();
    const { user } = renderSearchPage();

    expect(await screen.findByRole("heading", { name: "Global search" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Search records"), "access");
    await user.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByRole("heading", { name: "Search results" })).toBeInTheDocument();
    const controls = await screen.findByRole("region", { name: "Controls results" });
    expect(
      within(controls).getByRole("link", {
        name: "ACME-CTL-001 — Quarterly access review",
      }),
    ).toHaveAttribute("href", "/controls");
    expect(
      await screen.findByRole("link", { name: "DSR-2026-001 — Access request" }),
    ).toBeInTheDocument();
  });

  it("requires at least two characters before searching", async () => {
    const fetchMock = stubSearchApi();
    renderSearchPage("/search?q=a");

    expect(await screen.findByText("Search text is too short")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) => String(input).includes("/search?") && (init?.method ?? "GET") === "GET",
      ),
    ).toBe(false);
  });
});
