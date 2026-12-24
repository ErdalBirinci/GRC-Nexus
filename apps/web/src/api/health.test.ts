import { describe, expect, it, vi } from "vitest";

import { jsonResponse, stubHealthApi } from "../test/mockApi";
import { fetchHealthSummary } from "./health";

describe("fetchHealthSummary", () => {
  it("combines liveness and readiness responses", async () => {
    const fetchMock = stubHealthApi();

    const summary = await fetchHealthSummary();

    expect(summary).toEqual({
      api: { status: "ok", service: "GRC Nexus API", version: "0.1.0" },
      database: "ok",
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("accepts a 503 readiness response as a degraded database state", async () => {
    stubHealthApi({ readyStatus: 503 });

    const summary = await fetchHealthSummary();

    expect(summary.database).toBe("unavailable");
    expect(summary.api.status).toBe("ok");
  });

  it("rejects a readiness payload with contradictory fields", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          jsonResponse({ status: "ok", service: "GRC Nexus API", version: "0.1.0" }),
        )
        .mockResolvedValueOnce(
          jsonResponse({ status: "ready", checks: { database: "unavailable" } }),
        ),
    );

    await expect(fetchHealthSummary()).rejects.toMatchObject({
      code: "invalid_response",
      message: "The API returned an unexpected health response.",
    });
  });

  it("rejects a liveness payload with missing fields", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ status: "ok" })));

    await expect(fetchHealthSummary()).rejects.toMatchObject({
      code: "invalid_response",
    });
  });
});
