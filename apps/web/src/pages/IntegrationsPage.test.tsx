import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { stubIntegrationsApi } from "../test/mockIntegrationsApi";
import { renderApp } from "../test/renderApp";

describe("IntegrationsPage", () => {
  it("starts OAuth authorization for an integration with an authorization URL", async () => {
    const { fetchMock, seededOAuthIntegrationId } = stubIntegrationsApi({ oauthIntegration: true });
    const assign = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: {
        ...originalLocation,
        assign,
        pathname: originalLocation.pathname,
        search: originalLocation.search,
      },
    });
    try {
      const { user } = renderApp(["/integrations"]);
      await screen.findByRole("region", { name: "Integrations table" });
      await user.click(
        screen.getByRole("button", { name: "Open integration Synthetic REST OAuth" }),
      );
      expect(
        await screen.findByRole("heading", { name: "Synthetic REST OAuth" }),
      ).toBeInTheDocument();
      expect(screen.getAllByText("OAuth authorization required").length).toBeGreaterThan(0);
      expect(screen.getByText("Not connected")).toBeInTheDocument();
      expect(screen.queryByText("OAuth connected")).not.toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: "Connect OAuth" }));
      await waitFor(() => {
        expect(assign).toHaveBeenCalledWith(
          "https://auth.synthetic.test/oauth2/authorize?client_id=synthetic-oauth-client&state=synthetic-state",
        );
      });
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes(`/integrations/${seededOAuthIntegrationId}/oauth/authorize?`) &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: originalLocation,
      });
    }
  });

  it("shows an OAuth callback notice and selects the returned integration", async () => {
    const { seededOAuthIntegrationId } = stubIntegrationsApi({ oauthIntegration: true });
    renderApp([`/integrations?oauth=success&integration_id=${seededOAuthIntegrationId}`]);

    expect(await screen.findByText("OAuth authorization connected")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Synthetic REST OAuth" }),
    ).toBeInTheDocument();
  });

  it("shows a safe message when the OAuth authorization callback reports an error", async () => {
    stubIntegrationsApi({ oauthIntegration: true });
    renderApp(["/integrations?oauth=error&reason=access_denied"]);

    expect(await screen.findByText("OAuth authorization failed")).toBeInTheDocument();
    expect(
      screen.getByText("The authorization was cancelled or denied at the provider."),
    ).toBeInTheDocument();
  });

  it("shows seeded simulation integration, runs a test and sync with honest labels", async () => {
    const { fetchMock } = stubIntegrationsApi();
    const { user } = renderApp(["/integrations"]);

    expect(await screen.findByRole("heading", { name: "Integration Hub" })).toBeInTheDocument();
    expect(screen.getByText("Integration Hub", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const navLink = within(sidebar).getByRole("link", { name: "Integrations" });
    expect(navLink).toHaveAttribute("href", "/integrations");
    expect(navLink).toHaveAttribute("aria-current", "page");

    const table = await screen.findByRole("region", { name: "Integrations table" });
    expect(within(table).getByText("Synthetic Entra ID directory")).toBeInTheDocument();
    expect(within(table).getByText("Simulation")).toBeInTheDocument();

    const catalog = await screen.findByRole("region", { name: "Connector catalog table" });
    expect(within(catalog).getByText("Generic REST API")).toBeInTheDocument();
    expect(within(catalog).getByText("Live REST")).toBeInTheDocument();
    expect(within(catalog).getByText("Microsoft Entra ID")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Open integration Synthetic Entra ID directory" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Synthetic Entra ID directory" }),
    ).toBeInTheDocument();
    const history = await screen.findByRole("region", { name: "Sync history table" });
    expect(
      within(history).getByText("Synthetic demonstration sync. No external service was contacted."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Test connection" }));
    const testAlert = await screen.findByText(/Connection test: simulation only/);
    expect(testAlert).toBeInTheDocument();
    expect(
      (await screen.findAllByText(/Simulation only: no request was sent to Microsoft Entra ID/))
        .length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText(/Not verified/).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Run sync" }));
    expect(await screen.findByText("Simulated sync completed")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) => String(input).includes("/syncs") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
  });

  it("creates a simulated integration with write-only credentials", async () => {
    const { fetchMock } = stubIntegrationsApi();
    const { user } = renderApp(["/integrations"]);

    await screen.findByRole("region", { name: "Integrations table" });
    await user.click(screen.getByRole("button", { name: "Add integration" }));
    const form = await screen.findByRole("form", { name: "Create integration" });
    await user.selectOptions(within(form).getByLabelText("Connector"), "okta");
    await user.type(within(form).getByLabelText("Integration name"), "Synthetic Okta tenant");
    await user.type(
      within(form).getByLabelText("Service URL"),
      "https://synthetic-okta.example.test",
    );
    await user.type(within(form).getByLabelText("API key"), "synthetic-secret-value");
    await user.click(within(form).getByRole("button", { name: "Create integration" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/integrations?") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        connector_key: "okta",
        name: "Synthetic Okta tenant",
        description: null,
        config: { instance_url: "https://synthetic-okta.example.test" },
        credentials: { api_key: "synthetic-secret-value" },
      });
    });

    expect(
      await screen.findByRole("heading", { name: "Synthetic Okta tenant" }),
    ).toBeInTheDocument();
    expect(screen.getByText("api_key")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("synthetic-secret-value")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain("synthetic-secret-value");
  });

  it("creates an integration with a sync schedule and shows its next sync", async () => {
    const { fetchMock } = stubIntegrationsApi();
    const { user } = renderApp(["/integrations"]);

    await screen.findByRole("region", { name: "Integrations table" });
    await user.click(screen.getByRole("button", { name: "Add integration" }));
    const form = await screen.findByRole("form", { name: "Create integration" });
    await user.selectOptions(within(form).getByLabelText("Connector"), "okta");
    await user.type(within(form).getByLabelText("Integration name"), "Synthetic Okta schedule");
    await user.type(within(form).getByLabelText("API key"), "synthetic-okta-key");
    await user.type(within(form).getByLabelText("Sync interval (minutes)"), "30");
    await user.click(within(form).getByRole("button", { name: "Create integration" }));

    expect(
      await screen.findByRole("heading", { name: "Synthetic Okta schedule" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Sync schedule")).toBeInTheDocument();
    expect(screen.getByText(/Every 30 min/)).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/integrations?") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body.sync_interval_minutes).toBe(30);
    });
  });

  it("shows a validation message for an out-of-range sync interval", async () => {
    const { fetchMock } = stubIntegrationsApi();
    const { user } = renderApp(["/integrations"]);

    await screen.findByRole("region", { name: "Integrations table" });
    await user.click(screen.getByRole("button", { name: "Add integration" }));
    const form = await screen.findByRole("form", { name: "Create integration" });
    await user.selectOptions(within(form).getByLabelText("Connector"), "okta");
    await user.type(within(form).getByLabelText("Integration name"), "Synthetic Okta bad schedule");
    await user.type(within(form).getByLabelText("API key"), "synthetic-okta-key");
    await user.type(within(form).getByLabelText("Sync interval (minutes)"), "4");
    await user.click(within(form).getByRole("button", { name: "Create integration" }));

    expect(
      await screen.findByText("Sync interval must be a whole number between 5 and 10080 minutes."),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).includes("/api/v1/integrations?") && (init?.method ?? "GET") === "POST",
      ),
    ).toBe(false);
  });

  it("shows a validation message when the integration name is blank", async () => {
    const { fetchMock } = stubIntegrationsApi();
    const { user } = renderApp(["/integrations"]);

    await screen.findByRole("region", { name: "Integrations table" });
    await user.click(screen.getByRole("button", { name: "Add integration" }));
    const form = await screen.findByRole("form", { name: "Create integration" });
    await user.selectOptions(within(form).getByLabelText("Connector"), "okta");
    await user.type(within(form).getByLabelText("Integration name"), "   ");
    await user.click(within(form).getByRole("button", { name: "Create integration" }));

    expect(await screen.findByText("Enter an integration name.")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).includes("/api/v1/integrations?") && (init?.method ?? "GET") === "POST",
      ),
    ).toBe(false);
  });

  it("does not show the access-required alert or workspace while permissions load", async () => {
    let releasePermissions: () => void = () => undefined;
    const permissionsGate = new Promise<void>((resolve) => {
      releasePermissions = resolve;
    });
    stubIntegrationsApi({ permissions: ["integration.read"], permissionsGate });
    renderApp(["/integrations"]);

    expect(await screen.findByText("Loading integration permissions...")).toBeInTheDocument();
    expect(screen.queryByText("Integration access required")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Integrations table" })).not.toBeInTheDocument();

    releasePermissions();
    expect(await screen.findByRole("region", { name: "Integrations table" })).toBeInTheDocument();
    expect(screen.queryByText("Loading integration permissions...")).not.toBeInTheDocument();
    expect(screen.queryByText("Integration access required")).not.toBeInTheDocument();
  });

  it("hides management actions for read-only users and blocks users without integration.read", async () => {
    stubIntegrationsApi({ permissions: ["integration.read"] });
    const readOnly = renderApp(["/integrations"]);
    await screen.findByRole("region", { name: "Integrations table" });
    expect(screen.queryByRole("button", { name: "Add integration" })).not.toBeInTheDocument();
    await readOnly.user.click(
      screen.getByRole("button", { name: "Open integration Synthetic Entra ID directory" }),
    );
    await screen.findByRole("heading", { name: "Synthetic Entra ID directory" });
    expect(screen.queryByRole("button", { name: "Test connection" })).not.toBeInTheDocument();
    readOnly.unmount();

    stubIntegrationsApi({ permissions: [] });
    renderApp(["/integrations"]);
    expect(await screen.findByText("Integration access required")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Integrations table" })).not.toBeInTheDocument();
  });
});
