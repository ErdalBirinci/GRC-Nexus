import { ApiError, apiRequest } from "./client";

export interface SearchItem {
  id: string;
  title: string;
  subtitle: string | null;
  href: string;
}

export interface SearchGroup {
  kind: string;
  label: string;
  items: SearchItem[];
}

export interface SearchResponse {
  query: string;
  limit: number;
  groups: SearchGroup[];
}

function invalid(): ApiError {
  return new ApiError("The API returned an unexpected search response.", {
    status: null,
    code: "invalid_response",
    requestId: null,
  });
}

function object(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null) {
    throw invalid();
  }
  return value as Record<string, unknown>;
}

function text(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  if (typeof value !== "string") {
    throw invalid();
  }
  return value;
}

function nullableText(record: Record<string, unknown>, key: string): string | null {
  const value = record[key];
  if (value === null) {
    return null;
  }
  if (typeof value !== "string") {
    throw invalid();
  }
  return value;
}

export async function fetchSearchResults(
  organizationId: string,
  query: string,
  limit = 5,
): Promise<SearchResponse> {
  const params = new URLSearchParams({
    organization_id: organizationId,
    q: query.trim(),
    limit: String(limit),
  });
  const raw = await apiRequest<unknown>(`/search?${params.toString()}`);
  const record = object(raw);
  if (!Array.isArray(record.groups)) {
    throw invalid();
  }
  const groups: SearchGroup[] = record.groups.map((groupRaw) => {
    const group = object(groupRaw);
    if (!Array.isArray(group.items)) {
      throw invalid();
    }
    return {
      kind: text(group, "kind"),
      label: text(group, "label"),
      items: group.items.map((itemRaw) => {
        const item = object(itemRaw);
        return {
          id: text(item, "id"),
          title: text(item, "title"),
          subtitle: nullableText(item, "subtitle"),
          href: text(item, "href"),
        };
      }),
    };
  });
  return {
    query: text(record, "query"),
    limit: typeof record.limit === "number" ? record.limit : limit,
    groups,
  };
}
