import { vi } from "vitest";

import type { AuthSession } from "../api/auth";
import { jsonResponse } from "./mockApi";

export const testAuthSession: AuthSession = {
  user: {
    id: "cccccccc-cccc-4ccc-8ccc-000000000001",
    subject: "dev-acme-admin",
    email: "admin@synthetic-acme.test",
    display_name: "Avery Admin",
  },
  csrf_token: "csrf-test-token",
  created_at: "2026-01-01T09:00:00Z",
  last_seen_at: "2026-01-01T10:00:00Z",
  expires_at: "2026-01-01T18:00:00Z",
};

export interface AuthApiFailure {
  status: number;
  code: string;
  message: string;
  requestId?: string;
}

export interface AuthApiOptions {
  session?: boolean;
  logoutRedirect?: string;
  logoutError?: AuthApiFailure;
  invitationAuthorizationUrl?: string;
  invitationLoginError?: AuthApiFailure;
}

export function stubAuthApi(options: AuthApiOptions = {}) {
  let signedIn = options.session ?? false;

  const fail = (failure: AuthApiFailure) => {
    const requestId = failure.requestId ?? "req-auth-test";
    return jsonResponse(
      { error: { code: failure.code, message: failure.message, request_id: requestId } },
      { status: failure.status, headers: { "X-Request-ID": requestId } },
    );
  };

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.pathname === "/api/v1/auth/invitation-login" && method === "POST") {
      if (options.invitationLoginError) {
        return Promise.resolve(fail(options.invitationLoginError));
      }
      const body = JSON.parse(String(init?.body ?? "")) as { token?: unknown };
      if (typeof body.token !== "string" || body.token.length < 16) {
        return Promise.resolve(
          fail({ status: 422, code: "validation_error", message: "Request validation failed." }),
        );
      }
      return Promise.resolve(
        jsonResponse({
          authorization_url:
            options.invitationAuthorizationUrl ??
            "https://idp.example.test/authorize?state=synthetic-state",
        }),
      );
    }

    if (url.pathname === "/api/v1/auth/session" && method === "GET") {
      if (!signedIn) {
        return Promise.resolve(
          fail({
            status: 401,
            code: "authentication_required",
            message: "Authentication is required.",
          }),
        );
      }
      return Promise.resolve(jsonResponse(testAuthSession));
    }

    if (url.pathname === "/api/v1/auth/logout" && method === "POST") {
      if (!signedIn) {
        return Promise.resolve(
          fail({
            status: 401,
            code: "authentication_required",
            message: "Authentication is required.",
          }),
        );
      }
      if (options.logoutError) {
        return Promise.resolve(fail(options.logoutError));
      }
      const headers = new Headers(init?.headers);
      if (headers.get("X-CSRF-Token") !== testAuthSession.csrf_token) {
        return Promise.resolve(
          fail({
            status: 403,
            code: "csrf_failed",
            message: "CSRF validation failed.",
          }),
        );
      }
      signedIn = false;
      return Promise.resolve(
        jsonResponse({
          status: "logged_out",
          redirect_url: options.logoutRedirect ?? "/",
        }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
