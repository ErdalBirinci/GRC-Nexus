import { describe, expect, it, vi } from "vitest";

import { jsonResponse } from "../test/mockApi";
import { API_BASE_URL, ApiError, apiRequest } from "./client";

describe("apiRequest", () => {
  it("sends the expected headers and returns parsed JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ status: "ok" }));
    vi.stubGlobal("fetch", fetchMock);

    const data = await apiRequest<{ status: string }>("/health/live");

    expect(data).toEqual({ status: "ok" });
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/health/live`,
      expect.objectContaining({ credentials: "same-origin" }),
    );
    const requestInit = fetchMock.mock.calls[0]?.[1] as RequestInit;
    const headers = new Headers(requestInit.headers);
    expect(headers.get("Accept")).toBe("application/json");
  });

  it("sends JSON content type when a body is present", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ saved: true }));
    vi.stubGlobal("fetch", fetchMock);

    await apiRequest("/future-resource", { method: "POST", body: '{"name":"Example"}' });

    const requestInit = fetchMock.mock.calls[0]?.[1] as RequestInit;
    const headers = new Headers(requestInit.headers);
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(requestInit.method).toBe("POST");
  });

  it("does not force JSON content type for non-string bodies", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ uploaded: true }));
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.append("name", "Example");

    await apiRequest("/future-upload", { method: "POST", body: form });

    const requestInit = fetchMock.mock.calls[0]?.[1] as RequestInit;
    const headers = new Headers(requestInit.headers);
    expect(headers.get("Content-Type")).toBeNull();
  });

  it("uses the standard error envelope and its request ID", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: "not_found",
              message: "The requested resource was not found.",
              request_id: "req-12345678",
            },
          },
          { status: 404, headers: { "X-Request-ID": "req-12345678" } },
        ),
      ),
    );

    const error: unknown = await apiRequest("/missing").catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 404,
      code: "not_found",
      message: "The requested resource was not found.",
      requestId: "req-12345678",
    });
  });

  it("falls back to the response header when no error envelope exists", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("gateway down", {
          status: 502,
          headers: { "X-Request-ID": "req-gateway-0001" },
        }),
      ),
    );

    await expect(apiRequest("/health/live")).rejects.toMatchObject({
      status: 502,
      code: "http_error",
      requestId: "req-gateway-0001",
    });
  });

  it("returns parsed JSON for an explicitly accepted error status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ status: "not_ready" }, { status: 503 })),
    );

    await expect(apiRequest("/health/ready", { acceptedStatuses: [503] })).resolves.toEqual({
      status: "not_ready",
    });
  });

  it("turns a network failure into a clear ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    await expect(apiRequest("/health/live")).rejects.toMatchObject({
      status: null,
      code: "network_error",
      message: "The API is not reachable. Check that the backend is running.",
    });
  });

  it("does not hide an unreadable successful response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("not json", {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(apiRequest("/health/live")).rejects.toMatchObject({
      code: "invalid_response",
    });
  });
});
