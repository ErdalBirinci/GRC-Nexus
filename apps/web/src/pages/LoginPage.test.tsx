import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL } from "../api/client";
import { I18nProvider } from "../i18n/I18nProvider";
import { redirectToPath } from "../lib/redirect";
import { stubAuthApi, testAuthSession } from "../test/mockAuthApi";
import { renderApp } from "../test/renderApp";
import { LoginPage } from "./LoginPage";

vi.mock("../lib/redirect", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/redirect")>();
  return { ...actual, redirectToPath: vi.fn() };
});

describe("LoginPage", () => {
  beforeEach(() => {
    vi.mocked(redirectToPath).mockClear();
  });

  it("sends signed-out users to the OIDC login endpoint", async () => {
    stubAuthApi();
    renderApp(["/login"]);

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Sign in with OIDC" })).toHaveAttribute(
      "href",
      `${API_BASE_URL}/auth/login`,
    );
    expect(screen.getByRole("link", { name: "administration screens" })).toHaveAttribute(
      "href",
      "/administration/memberships",
    );
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("shows the active session and signs out with the CSRF token", async () => {
    const fetchMock = stubAuthApi({
      session: true,
      logoutRedirect: "/administration/memberships",
    });
    const { user } = renderApp(["/login"]);

    expect(await screen.findByText("Avery Admin")).toBeInTheDocument();
    expect(screen.getByText("admin@synthetic-acme.test")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Sign in with OIDC" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(redirectToPath).toHaveBeenCalledWith("/administration/memberships");
    });
    const call = fetchMock.mock.calls.find(
      ([input, init]) => String(input).endsWith("/auth/logout") && init?.method === "POST",
    );
    expect(call).toBeDefined();
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get("X-CSRF-Token")).toBe(testAuthSession.csrf_token);
  });

  it("rejects an absolute logout redirect URL", async () => {
    stubAuthApi({ session: true, logoutRedirect: "https://example.test/elsewhere" });
    const { user } = renderApp(["/login"]);

    await screen.findByText("Avery Admin");
    await user.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(redirectToPath).toHaveBeenCalledWith("/");
    });
  });

  it("shows a sign-out error without leaving the session screen", async () => {
    stubAuthApi({
      session: true,
      logoutError: {
        status: 403,
        code: "csrf_failed",
        message: "CSRF validation failed.",
        requestId: "req-csrf-failed",
      },
    });
    const { user } = renderApp(["/login"]);

    await screen.findByText("Avery Admin");
    await user.click(screen.getByRole("button", { name: "Sign out" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Sign out failed");
    expect(alert).toHaveTextContent("CSRF validation failed.");
    expect(alert).toHaveTextContent("req-csrf-failed");
    expect(redirectToPath).not.toHaveBeenCalled();
  });

  it("shows a clear error when the session check fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderApp(["/login"]);

    expect(await screen.findByText("Sign-in state could not be checked")).toBeInTheDocument();
    expect(
      screen.getByText("The API is not reachable. Check that the backend is running."),
    ).toBeInTheDocument();
  });

  it("renders the sign-in screen in Turkish when Turkish is selected", async () => {
    stubAuthApi();
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
    });
    render(
      <I18nProvider initialLocale="tr">
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/login"]}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      </I18nProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Oturum aç" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "OIDC ile oturum aç" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "yönetim ekranları" })).toHaveAttribute(
      "href",
      "/administration/memberships",
    );
    expect(screen.queryByRole("button", { name: "Oturumu kapat" })).not.toBeInTheDocument();
  });
});
