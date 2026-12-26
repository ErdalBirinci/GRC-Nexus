import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const assetTypes = [
  "application",
  "infrastructure",
  "data",
  "service",
  "people",
  "facility",
  "other",
] as const;
export type AssetType = (typeof assetTypes)[number];

export const assetCriticalities = ["low", "medium", "high", "critical"] as const;
export type AssetCriticality = (typeof assetCriticalities)[number];

export const assetStatuses = ["active", "retired"] as const;
export type AssetStatus = (typeof assetStatuses)[number];

export interface AssetOwnerRef {
  id: string;
  display_name: string;
  email: string;
}

export interface Asset {
  id: string;
  asset_code: string;
  name: string;
  description: string | null;
  asset_type: AssetType;
  criticality: AssetCriticality;
  status: AssetStatus;
  owner: AssetOwnerRef | null;
  created_at: string;
  updated_at: string;
}

export interface AssetList {
  items: Asset[];
  total: number;
  page: number;
  page_size: number;
}

export interface AssetFilters {
  q?: string;
  asset_type?: AssetType | "";
  criticality?: AssetCriticality | "";
  status?: AssetStatus | "";
  page?: number;
  page_size?: number;
}

export interface AssetInput {
  asset_code: string;
  name: string;
  description: string | null;
  asset_type: AssetType;
  criticality: AssetCriticality;
  status: AssetStatus;
}

export type AssetUpdateInput = Partial<AssetInput>;

const parser = createResponseParser("The API returned an unexpected asset response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseOwnerRef(value: unknown): AssetOwnerRef | null {
  if (value === null) {
    return null;
  }
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseAsset(value: unknown): Asset {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    asset_code: parser.string(record, "asset_code"),
    name: parser.string(record, "name"),
    description: parser.nullableString(record, "description"),
    asset_type: oneOf(record.asset_type, assetTypes),
    criticality: oneOf(record.criticality, assetCriticalities),
    status: oneOf(record.status, assetStatuses),
    owner: parseOwnerRef(record.owner),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

export async function fetchAssets(
  organizationId: string,
  filters: AssetFilters = {},
): Promise<AssetList> {
  const params = new URLSearchParams();
  if (filters.q?.trim()) {
    params.set("q", filters.q.trim());
  }
  if (filters.asset_type) {
    params.set("asset_type", filters.asset_type);
  }
  if (filters.criticality) {
    params.set("criticality", filters.criticality);
  }
  if (filters.status) {
    params.set("status", filters.status);
  }
  params.set("page", String(filters.page ?? 1));
  params.set("page_size", String(filters.page_size ?? 25));
  const query = params.toString();
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/assets${query ? `?${query}` : ""}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseAsset),
    total: parser.number(record, "total"),
    page: parser.number(record, "page"),
    page_size: parser.number(record, "page_size"),
  };
}

export async function fetchAsset(organizationId: string, assetId: string): Promise<Asset> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/assets/${encodeURIComponent(assetId)}`,
  );
  return parseAsset(raw);
}

export async function createAsset(
  organizationId: string,
  input: AssetInput,
  csrfToken: string | null,
): Promise<Asset> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/assets`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseAsset(raw);
}

export async function updateAsset(
  organizationId: string,
  assetId: string,
  input: AssetUpdateInput,
  csrfToken: string | null,
): Promise<Asset> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/assets/${encodeURIComponent(assetId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
      csrfToken,
    },
  );
  return parseAsset(raw);
}
