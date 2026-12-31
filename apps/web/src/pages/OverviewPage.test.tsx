import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { I18nProvider } from "../i18n/I18nProvider";
import { stubHealthApi, type HealthApiOptions } from "../test/mockApi";
import { renderApp } from "../test/renderApp";
import { OverviewPage } from "./OverviewPage";

describe("OverviewPage", () => {
  it("shows a clear loading state while health requests are pending", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => undefined)),
    );

    renderApp();

    expect(screen.getByRole("status")).toHaveTextContent("Checking API and database...");
    expect(screen.getByRole("button", { name: "Checking..." })).toBeDisabled();
    expect(screen.queryByText("Ready")).not.toBeInTheDocument();
  });

  it("shows ready health data and the delivered roadmap phases", async () => {
    stubHealthApi();

    renderApp();

    expect(await screen.findByRole("heading", { name: "Platform status" })).toBeInTheDocument();
    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("API and database are available.")).toBeInTheDocument();
    expect(screen.getByText("Online")).toBeInTheDocument();
    expect(screen.getByText("Available")).toBeInTheDocument();
    expect(screen.getByText("GRC Nexus API")).toBeInTheDocument();
    expect(screen.getByText("0.1.0")).toBeInTheDocument();
    expect(screen.getByText("Synthetic data release candidate")).toBeInTheDocument();
    expect(screen.getByText("Synthetic data only")).toBeInTheDocument();
    expect(screen.getAllByText("Delivered")).toHaveLength(7);
    expect(screen.queryByText("Planned")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check again" })).toBeEnabled();
  });

  it("shows a degraded state when the database is unavailable", async () => {
    stubHealthApi({ readyStatus: 503 });

    renderApp();

    expect(await screen.findByText("Degraded")).toBeInTheDocument();
    expect(screen.getByText("API is online. Database is unavailable.")).toBeInTheDocument();
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Ready")).not.toBeInTheDocument();
  });

  it("shows an API error with its request ID and recovers after a retry", async () => {
    stubHealthApi({ failFirstLive: true });
    const { user } = renderApp();

    expect(await screen.findByText("Health check failed")).toBeInTheDocument();
    expect(screen.getByText("An unexpected error occurred.")).toBeInTheDocument();
    expect(screen.getByText("req-12345678")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Check again" }));

    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.queryByText("Health check failed")).not.toBeInTheDocument();
  });

  it("does not show old success data next to a failed refresh", async () => {
    const healthOptions: HealthApiOptions = {};
    stubHealthApi(healthOptions);
    const { user } = renderApp();

    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("API and database are available.")).toBeInTheDocument();

    healthOptions.offline = true;
    await user.click(screen.getByRole("button", { name: "Check again" }));

    expect(await screen.findByText("Health check failed")).toBeInTheDocument();
    expect(screen.queryByText("Ready")).not.toBeInTheDocument();
    expect(screen.queryByText("API and database are available.")).not.toBeInTheDocument();
    expect(screen.queryByText("Last checked")).not.toBeInTheDocument();
  });

  it("explains a network failure without hiding the error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    renderApp();

    expect(await screen.findByText("Health check failed")).toBeInTheDocument();
    expect(
      screen.getByText("The API is not reachable. Check that the backend is running."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Request ID:/)).not.toBeInTheDocument();
  });

  it("explains a malformed health payload as an error", async () => {
    stubHealthApi({ liveBody: { status: "ok" } });

    renderApp();

    expect(await screen.findByText("Health check failed")).toBeInTheDocument();
    expect(screen.getByText("The API returned an unexpected health response.")).toBeInTheDocument();
  });

  it("renders the overview in Turkish when Turkish is selected", async () => {
    stubHealthApi();
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 } },
    });
    render(
      <I18nProvider initialLocale="tr">
        <QueryClientProvider client={queryClient}>
          <MemoryRouter>
            <OverviewPage />
          </MemoryRouter>
        </QueryClientProvider>
      </I18nProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Platform durumu" })).toBeInTheDocument();
    expect(await screen.findByText("Hazır")).toBeInTheDocument();
    expect(screen.getByText("API ve veritabanı kullanılabilir.")).toBeInTheDocument();
    expect(screen.getAllByText("Teslim edildi")).toHaveLength(7);
    expect(screen.getByRole("button", { name: "Tekrar kontrol et" })).toBeEnabled();
  });
});
