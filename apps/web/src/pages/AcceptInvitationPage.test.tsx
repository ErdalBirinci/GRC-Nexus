import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { redirectToPath } from "../lib/redirect";
import { stubAuthApi } from "../test/mockAuthApi";
import { renderApp } from "../test/renderApp";

vi.mock("../lib/redirect", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/redirect")>();
  return { ...actual, redirectToPath: vi.fn() };
});

const inviteToken = "synthetic-invite-token-abc123";

describe("AcceptInvitationPage", () => {
  beforeEach(() => {
    vi.mocked(redirectToPath).mockClear();
  });

  it("asks for a complete invitation link when the token is missing", async () => {
    stubAuthApi();
    renderApp(["/invitations/accept"]);

    expect(await screen.findByRole("heading", { name: "Accept invitation" })).toBeInTheDocument();
    expect(await screen.findByText("Invitation link is incomplete")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue with OIDC" })).not.toBeInTheDocument();
  });

  it("starts invitation-bound OIDC login without storing the token", async () => {
    const fetchMock = stubAuthApi();
    const { user } = renderApp([`/invitations/accept#token=${inviteToken}`]);

    await user.click(await screen.findByRole("button", { name: "Continue with OIDC" }));

    await waitFor(() => {
      expect(redirectToPath).toHaveBeenCalledWith(
        "https://idp.example.test/authorize?state=synthetic-state",
      );
    });
    const call = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/auth/invitation-login") && init?.method === "POST",
    );
    expect(call).toBeDefined();
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ token: inviteToken });
    expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBeNull();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("rejects a non-http authorization URL from the API", async () => {
    stubAuthApi({ invitationAuthorizationUrl: "javascript:alert(1)" });
    const { user } = renderApp([`/invitations/accept#token=${inviteToken}`]);

    await user.click(await screen.findByRole("button", { name: "Continue with OIDC" }));

    expect(await screen.findByText("Sign-in could not be started")).toBeInTheDocument();
    expect(
      screen.getByText("The identity provider returned an invalid authorization URL."),
    ).toBeInTheDocument();
    expect(redirectToPath).not.toHaveBeenCalled();
  });

  it("shows API errors with the request ID", async () => {
    stubAuthApi({
      invitationLoginError: {
        status: 503,
        code: "authentication_unavailable",
        message: "Authentication is currently unavailable.",
        requestId: "req-invite-login-failed",
      },
    });
    const { user } = renderApp([`/invitations/accept#token=${inviteToken}`]);

    await user.click(await screen.findByRole("button", { name: "Continue with OIDC" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Sign-in could not be started");
    expect(alert).toHaveTextContent("Authentication is currently unavailable.");
    expect(alert).toHaveTextContent("req-invite-login-failed");
    expect(redirectToPath).not.toHaveBeenCalled();
  });
});
