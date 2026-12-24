import { ApiError, apiRequest } from "./client";

export interface LivenessResponse {
  status: "ok";
  service: string;
  version: string;
}

export type DatabaseState = "ok" | "unavailable";

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: {
    database: DatabaseState;
  };
}

export interface HealthSummary {
  api: LivenessResponse;
  database: DatabaseState;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function invalidHealthResponse(): ApiError {
  return new ApiError("The API returned an unexpected health response.", {
    status: null,
    code: "invalid_response",
    requestId: null,
  });
}

function parseLiveness(value: unknown): LivenessResponse {
  if (
    !isRecord(value) ||
    value.status !== "ok" ||
    typeof value.service !== "string" ||
    value.service.length === 0 ||
    typeof value.version !== "string" ||
    value.version.length === 0
  ) {
    throw invalidHealthResponse();
  }
  return { status: "ok", service: value.service, version: value.version };
}

function parseReadiness(value: unknown): ReadinessResponse {
  if (
    !isRecord(value) ||
    !isRecord(value.checks) ||
    (value.checks.database !== "ok" && value.checks.database !== "unavailable") ||
    (value.status !== "ready" && value.status !== "not_ready")
  ) {
    throw invalidHealthResponse();
  }

  const database = value.checks.database;
  if (
    (value.status === "ready" && database !== "ok") ||
    (value.status === "not_ready" && database !== "unavailable")
  ) {
    throw invalidHealthResponse();
  }

  return { status: value.status, checks: { database } };
}

export async function fetchHealthSummary(): Promise<HealthSummary> {
  const [livenessRaw, readinessRaw] = await Promise.all([
    apiRequest<unknown>("/health/live"),
    apiRequest<unknown>("/health/ready", { acceptedStatuses: [503] }),
  ]);

  const api = parseLiveness(livenessRaw);
  const readiness = parseReadiness(readinessRaw);

  return { api, database: readiness.checks.database };
}
