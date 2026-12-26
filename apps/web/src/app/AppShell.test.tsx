import { act, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL } from "../api/client";
import { redirectToPath } from "../lib/redirect";
import { stubAdminApi } from "../test/mockAdminApi";
import { stubAuthApi, testAuthSession } from "../test/mockAuthApi";
import { stubHealthApi } from "../test/mockApi";
import { renderApp } from "../test/renderApp";

vi.mock("../lib/redirect", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/redirect")>();
  return { ...actual, redirectToPath: vi.fn() };
});

describe("AppShell", () => {
  beforeEach(() => {
    vi.mocked(redirectToPath).mockClear();
  });

  it("shows workspace links", async () => {
    stubHealthApi();
    renderApp();

    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const overviewLink = within(sidebar).getByRole("link", { name: "Overview" });

    expect(overviewLink).toHaveAttribute("href", "/");
    expect(overviewLink).toHaveAttribute("aria-current", "page");
    expect(within(sidebar).getByRole("link", { name: "My Work" })).toHaveAttribute(
      "href",
      "/my-work",
    );
    expect(within(sidebar).getByRole("link", { name: "Reports" })).toHaveAttribute(
      "href",
      "/reports",
    );
    expect(within(sidebar).queryByText("Planned modules")).not.toBeInTheDocument();
    expect(within(sidebar).queryByText("Planned")).not.toBeInTheDocument();
    await screen.findByText("Ready");
  });

  it("provides a skip link and a main landmark target", async () => {
    stubHealthApi();
    renderApp();

    const skipLink = screen.getByRole("link", { name: "Skip to main content" });
    expect(skipLink).toHaveAttribute("href", "#main-content");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");
    await screen.findByText("Ready");
  });

  it("opens the responsive navigation, moves focus and closes on Escape", async () => {
    stubHealthApi();
    const { user } = renderApp();

    const openButton = screen.getByRole("button", { name: "Open navigation" });
    expect(openButton).toHaveAttribute("aria-expanded", "false");

    await user.click(openButton);

    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    expect(sidebar).toHaveClass("is-open");
    expect(openButton).toHaveAttribute("aria-expanded", "true");
    expect(openButton).toHaveAttribute("aria-label", "Close navigation");
    expect(within(sidebar).getByRole("link", { name: "Overview" })).toHaveFocus();

    await user.keyboard("{Escape}");

    expect(screen.getByRole("complementary", { name: "Primary navigation" })).not.toHaveClass(
      "is-open",
    );
    expect(screen.getByRole("button", { name: "Open navigation" })).toHaveFocus();
    await screen.findByText("Ready");
  });

  it("makes the page behind the open drawer inert", async () => {
    stubHealthApi();
    const { user } = renderApp();

    const background = screen.getByRole("main").closest(".shell-column");
    const skipLink = screen.getByRole("link", { name: "Skip to main content" });
    expect(background).not.toHaveAttribute("inert");
    expect(skipLink).not.toHaveAttribute("inert");

    await user.click(screen.getByRole("button", { name: "Open navigation" }));

    expect(background).toHaveAttribute("inert");
    expect(skipLink).toHaveAttribute("inert");

    await user.keyboard("{Escape}");

    expect(background).not.toHaveAttribute("inert");
    expect(skipLink).not.toHaveAttribute("inert");
    await screen.findByText("Ready");
  });

  it("closes the drawer when the viewport leaves the mobile layout", async () => {
    const mobileChangeListeners: Array<(event: MediaQueryListEvent) => void> = [];
    vi.spyOn(window, "matchMedia").mockImplementation((query: string) => {
      const isMobile = query === "(max-width: 960px)";
      return {
        matches: isMobile,
        media: query,
        onchange: null,
        addEventListener: vi.fn((event: string, listener: (event: MediaQueryListEvent) => void) => {
          if (isMobile && event === "change") {
            mobileChangeListeners.push(listener);
          }
        }),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      } as unknown as MediaQueryList;
    });
    stubHealthApi();
    const { user } = renderApp();

    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    expect(screen.getByRole("complementary", { name: "Primary navigation" })).toHaveClass(
      "is-open",
    );

    act(() => {
      for (const listener of mobileChangeListeners) {
        listener({ matches: false } as MediaQueryListEvent);
      }
    });

    expect(screen.getByRole("complementary", { name: "Primary navigation" })).not.toHaveClass(
      "is-open",
    );
    expect(screen.getByRole("main").closest(".shell-column")).not.toHaveAttribute("inert");
    await screen.findByText("Ready");
  });

  it("shows administration navigation links and the current section label", async () => {
    stubAdminApi();
    renderApp(["/administration/roles"]);

    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    expect(within(sidebar).getByRole("link", { name: "Memberships" })).toHaveAttribute(
      "href",
      "/administration/memberships",
    );
    expect(within(sidebar).getByRole("link", { name: "Roles" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(sidebar).getByRole("link", { name: "Failed addresses" })).toHaveAttribute(
      "href",
      "/administration/failed-addresses",
    );
    expect(within(sidebar).getByRole("link", { name: "Audit events" })).toHaveAttribute(
      "href",
      "/administration/audit-events",
    );
    expect(
      await screen.findByRole("heading", { name: "Tenant administration" }),
    ).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Roles" })).toBeInTheDocument();
    expect(screen.getByText("Roles", { selector: ".topbar-page" })).toBeInTheDocument();
  });

  it("shows a sign-in link in the topbar and opens the login page", async () => {
    stubAuthApi();
    const { user } = renderApp(["/unknown-route"]);

    const banner = screen.getByRole("banner");
    const signInLink = await within(banner).findByRole("link", { name: "Sign in" });
    expect(signInLink).toHaveAttribute("href", "/login");

    await user.click(signInLink);

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in with OIDC" })).toHaveAttribute(
      "href",
      `${API_BASE_URL}/auth/login`,
    );
  });

  it("signs out from the topbar with the session CSRF token", async () => {
    const fetchMock = stubAuthApi({ session: true });
    const { user } = renderApp(["/unknown-route"]);

    const banner = screen.getByRole("banner");
    expect(await within(banner).findByText("Avery Admin")).toBeInTheDocument();
    await user.click(within(banner).getByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(redirectToPath).toHaveBeenCalledWith("/");
    });
    const call = fetchMock.mock.calls.find(
      ([input, init]) => String(input).endsWith("/auth/logout") && init?.method === "POST",
    );
    expect(call).toBeDefined();
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get("X-CSRF-Token")).toBe(testAuthSession.csrf_token);
  });

  it("shows a dismissible topbar sign-out error", async () => {
    stubAuthApi({
      session: true,
      logoutError: {
        status: 500,
        code: "internal_error",
        message: "An unexpected error occurred.",
        requestId: "req-logout-failed",
      },
    });
    const { user } = renderApp(["/unknown-route"]);

    const banner = screen.getByRole("banner");
    await within(banner).findByText("Avery Admin");
    await user.click(within(banner).getByRole("button", { name: "Sign out" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Sign out failed");
    expect(alert).toHaveTextContent("req-logout-failed");

    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("changes the theme and stores the choice", async () => {
    document.documentElement.dataset.theme = "light";
    stubHealthApi();
    const { user } = renderApp();

    await user.click(screen.getByRole("button", { name: "Switch to dark theme" }));

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem("grc-nexus-theme")).toBe("dark");
    expect(screen.getByRole("button", { name: "Switch to light theme" })).toBeInTheDocument();
    await screen.findByText("Ready");
  });

  it("renders a clear not-found page for an unknown route", async () => {
    stubHealthApi();
    renderApp(["/unknown-route"]);

    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Return to overview" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("heading", { name: "Platform health" })).not.toBeInTheDocument();
  });
});
