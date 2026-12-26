import {
  API_BASE_URL,
  ApiError,
  apiErrorFromEnvelope,
  apiRequest,
  type ApiRequestOptions,
} from "./client";
import { getDevIdentity } from "./devIdentity";

export type ImportKind = "controls" | "risks";

export interface ImportRowError {
  row: number;
  message: string;
}

export interface ImportResult {
  total_rows: number;
  created: number;
  dry_run: boolean;
  errors: ImportRowError[];
}

function organizationQuery(organizationId: string) {
  return new URLSearchParams({ organization_id: organizationId }).toString();
}

function parseImportResult(raw: unknown): ImportResult {
  const record = raw as Record<string, unknown>;
  if (
    typeof record !== "object" ||
    record === null ||
    typeof record.total_rows !== "number" ||
    typeof record.created !== "number" ||
    typeof record.dry_run !== "boolean" ||
    !Array.isArray(record.errors)
  ) {
    throw new ApiError("The API returned an unexpected import response.", {
      status: null,
      code: "invalid_response",
      requestId: null,
    });
  }
  const errors: ImportRowError[] = record.errors.map((item) => {
    const errorRecord = item as Record<string, unknown>;
    return {
      row: typeof errorRecord.row === "number" ? errorRecord.row : 0,
      message: typeof errorRecord.message === "string" ? errorRecord.message : "Invalid row.",
    };
  });
  return {
    total_rows: record.total_rows,
    created: record.created,
    dry_run: record.dry_run,
    errors,
  };
}

export async function importCsv(
  organizationId: string,
  kind: ImportKind,
  csvText: string,
  dryRun: boolean,
  csrfToken: string | null,
): Promise<ImportResult> {
  const raw = await apiRequest<unknown>(`/imports/${kind}?${organizationQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify({ csv_text: csvText, dry_run: dryRun }),
    csrfToken,
  });
  return parseImportResult(raw);
}

async function downloadXlsx(path: string): Promise<Blob> {
  const headers = new Headers({
    Accept: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  const devIdentity = getDevIdentity();
  if (devIdentity) {
    headers.set("X-Dev-User", devIdentity);
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { headers, credentials: "same-origin" });
  } catch (error) {
    throw new ApiError("The API is not reachable. Check that the backend is running.", {
      status: null,
      code: "network_error",
      requestId: null,
      cause: error,
    });
  }
  const requestId = response.headers.get("X-Request-ID");
  let data: unknown = null;
  if (response.headers.get("content-type")?.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    throw apiErrorFromEnvelope(data, response.status, requestId);
  }
  return response.blob();
}

export function downloadImportTemplate(organizationId: string, kind: ImportKind): Promise<Blob> {
  return downloadXlsx(`/imports/${kind}/template.xlsx?${organizationQuery(organizationId)}`);
}

export function exportRegisterXlsx(organizationId: string, kind: ImportKind): Promise<Blob> {
  return downloadXlsx(`/imports/${kind}/export.xlsx?${organizationQuery(organizationId)}`);
}

export const importCsvOptions: ApiRequestOptions = {};
