import { vi } from "vitest";

export interface JsonResponseOptions {
  status?: number;
  headers?: Record<string, string>;
}

export function jsonResponse(body: unknown, options: JsonResponseOptions = {}): Response {
  return new Response(JSON.stringify(body), {
    status: options.status ?? 200,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
}

export interface HealthApiOptions {
  readyStatus?: number;
  liveStatus?: number;
  liveBody?: unknown;
  readyBody?: unknown;
  failFirstLive?: boolean;
  offline?: boolean;
}

function requestUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") {
    return input;
  }
  return input instanceof Request ? input.url : input.toString();
}

export function stubHealthApi(options: HealthApiOptions = {}) {
  let liveCalls = 0;

  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = requestUrl(input);

    if (options.offline) {
      return Promise.reject(new TypeError("Failed to fetch"));
    }

    if (url.endsWith("/auth/session")) {
      return Promise.resolve(
        jsonResponse(
          {
            error: {
              code: "authentication_required",
              message: "Authentication is required.",
              request_id: "req-auth-test",
            },
          },
          { status: 401, headers: { "X-Request-ID": "req-auth-test" } },
        ),
      );
    }

    if (url.endsWith("/health/live")) {
      liveCalls += 1;
      if (options.failFirstLive && liveCalls === 1) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "internal_error",
                message: "An unexpected error occurred.",
                request_id: "req-12345678",
              },
            },
            { status: 500, headers: { "X-Request-ID": "req-12345678" } },
          ),
        );
      }

      const status = options.liveStatus ?? 200;
      const body =
        options.liveBody ??
        (status >= 400
          ? {
              error: {
                code: "internal_error",
                message: "An unexpected error occurred.",
                request_id: "req-12345678",
              },
            }
          : { status: "ok", service: "GRC Nexus API", version: "0.1.0" });
      return Promise.resolve(
        jsonResponse(body, { status, headers: { "X-Request-ID": "req-health-live" } }),
      );
    }

    if (url.endsWith("/health/ready")) {
      const status = options.readyStatus ?? 200;
      const body =
        options.readyBody ??
        (status === 503
          ? { status: "not_ready", checks: { database: "unavailable" } }
          : { status: "ready", checks: { database: "ok" } });
      return Promise.resolve(
        jsonResponse(body, { status, headers: { "X-Request-ID": "req-health-ready" } }),
      );
    }

    return Promise.reject(new Error(`Unexpected request in test: ${url}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
