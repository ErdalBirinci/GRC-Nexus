import { getDevIdentity } from "./devIdentity";

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(/\/+$/, "");

export interface ApiErrorOptions {
  status: number | null;
  code: string;
  requestId: string | null;
  cause?: unknown;
}

export class ApiError extends Error {
  readonly status: number | null;
  readonly code: string;
  readonly requestId: string | null;

  constructor(message: string, options: ApiErrorOptions) {
    super(message, options.cause === undefined ? undefined : { cause: options.cause });
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.requestId = options.requestId;
  }
}

export interface ApiRequestOptions extends RequestInit {
  /** HTTP error statuses whose JSON body is a valid response for this call. */
  acceptedStatuses?: readonly number[];
  /** CSRF token for unsafe requests when OIDC cookie sessions are active. */
  csrfToken?: string | null;
}

interface ErrorEnvelope {
  error: {
    code?: unknown;
    message?: unknown;
    request_id?: unknown;
  };
}

function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null || !("error" in value)) {
    return false;
  }
  const error = (value as { error?: unknown }).error;
  return typeof error === "object" && error !== null;
}

export function apiErrorFromEnvelope(
  data: unknown,
  status: number,
  requestId: string | null,
): ApiError {
  const envelope = isErrorEnvelope(data) ? data : null;
  const code = typeof envelope?.error.code === "string" ? envelope.error.code : "http_error";
  const message =
    typeof envelope?.error.message === "string"
      ? envelope.error.message
      : `The API returned HTTP ${status}.`;
  const envelopeRequestId =
    typeof envelope?.error.request_id === "string" ? envelope.error.request_id : null;
  return new ApiError(message, {
    status,
    code,
    requestId: envelopeRequestId ?? requestId,
  });
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { acceptedStatuses = [], csrfToken, ...init } = options;
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  const devIdentity = getDevIdentity();
  if (devIdentity && !headers.has("X-Dev-User")) {
    headers.set("X-Dev-User", devIdentity);
  }
  if (csrfToken && !headers.has("X-CSRF-Token")) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  if (typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
      credentials: init.credentials ?? "same-origin",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError("The API is not reachable. Check that the backend is running.", {
      status: null,
      code: "network_error",
      requestId: null,
      cause: error,
    });
  }

  const responseRequestId = response.headers.get("X-Request-ID");
  let data: unknown = null;
  if (response.headers.get("content-type")?.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok && !acceptedStatuses.includes(response.status)) {
    throw apiErrorFromEnvelope(data, response.status, responseRequestId);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  if (data === null) {
    throw new ApiError("The API returned an unreadable response.", {
      status: response.status,
      code: "invalid_response",
      requestId: responseRequestId,
    });
  }

  return data as T;
}
