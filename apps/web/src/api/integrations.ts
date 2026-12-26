import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const integrationStatuses = ["active", "inactive"] as const;
export type IntegrationStatus = (typeof integrationStatuses)[number];

export const connectorCategories = [
  "identity",
  "microsoft",
  "cloud",
  "itsm",
  "security",
  "business",
  "custom",
  "threat_intel",
] as const;
export type ConnectorCategory = (typeof connectorCategories)[number];

export const connectorAuthTypes = [
  "oauth2",
  "api_key",
  "bearer_token",
  "basic",
  "hmac",
  "none",
] as const;
export type ConnectorAuthType = (typeof connectorAuthTypes)[number];

export const integrationTestStatuses = ["never", "passed", "failed", "simulated"] as const;
export type IntegrationTestStatus = (typeof integrationTestStatuses)[number];

export const integrationSyncStatuses = ["never", "completed", "failed"] as const;
export type IntegrationSyncStatus = (typeof integrationSyncStatuses)[number];

export interface ConnectorField {
  key: string;
  label: string;
  required: boolean;
  secret: boolean;
  placeholder: string | null;
}

export interface Connector {
  key: string;
  name: string;
  category: ConnectorCategory;
  description: string;
  auth_type: ConnectorAuthType;
  scopes: string[];
  capabilities: string[];
  implementation: string;
  simulated: boolean;
  docs_url: string | null;
  config_fields: ConnectorField[];
  credential_fields: ConnectorField[];
  simulated_entity: string | null;
  simulated_record_count: number;
}

export interface IntegrationMembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface Integration {
  id: string;
  connector_key: string;
  connector_name: string;
  category: ConnectorCategory;
  implementation: string;
  simulated: boolean;
  name: string;
  description: string | null;
  status: IntegrationStatus;
  config: Record<string, string>;
  has_credentials: boolean;
  configured_credential_fields: string[];
  last_test_status: IntegrationTestStatus;
  last_test_at: string | null;
  last_test_message: string | null;
  last_sync_status: IntegrationSyncStatus;
  last_sync_at: string | null;
  sync_interval_minutes: number | null;
  next_sync_at: string | null;
  oauth_authorized: boolean;
  oauth_authorized_at: string | null;
  sync_count: number;
  created_by: IntegrationMembershipRef;
  created_at: string;
  updated_at: string;
}

export interface OAuthAuthorizeStart {
  authorization_url: string;
  expires_at: string;
}

export interface IntegrationSyncRun {
  id: string;
  integration_id: string;
  trigger: string;
  mode: string;
  status: string;
  records_fetched: number;
  duration_ms: number;
  error_message: string | null;
  summary: Record<string, unknown>;
  started_at: string;
  finished_at: string;
  triggered_by: IntegrationMembershipRef;
}

export interface IntegrationTestResult {
  integration_id: string;
  mode: string;
  outcome: string;
  verified: boolean;
  http_status: number | null;
  duration_ms: number;
  message: string;
  tested_at: string;
}

export interface ConnectorList {
  items: Connector[];
  categories: ConnectorCategory[];
}

export interface IntegrationList {
  items: Integration[];
  total: number;
  limit: number;
  offset: number;
}

export interface IntegrationSyncList {
  items: IntegrationSyncRun[];
  total: number;
  limit: number;
  offset: number;
}

export interface IntegrationFilters {
  search?: string;
  status?: IntegrationStatus | "";
  category?: ConnectorCategory | "";
  limit?: number;
  offset?: number;
}

export interface IntegrationCreateInput {
  connector_key: string;
  name: string;
  description: string | null;
  config: Record<string, string>;
  credentials: Record<string, string>;
  sync_interval_minutes?: number | null;
}

export interface IntegrationUpdateInput {
  name?: string;
  description?: string | null;
  status?: IntegrationStatus;
  config?: Record<string, string>;
  credentials?: Record<string, string>;
  sync_interval_minutes?: number | null;
}

const parser = createResponseParser("The API returned an unexpected integration response.");

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function parseStringRecord(value: unknown): Record<string, string> {
  const record = parser.record(value);
  const result: Record<string, string> = {};
  for (const [key, entry] of Object.entries(record)) {
    if (typeof entry !== "string") {
      throw parser.fail();
    }
    result[key] = entry;
  }
  return result;
}

function parseUnknownRecord(value: unknown): Record<string, unknown> {
  return parser.record(value);
}

function parseField(value: unknown): ConnectorField {
  const record = parser.record(value);
  return {
    key: parser.string(record, "key"),
    label: parser.string(record, "label"),
    required: record.required === true,
    secret: record.secret === true,
    placeholder: parser.nullableString(record, "placeholder"),
  };
}

function parseFields(value: unknown): ConnectorField[] {
  if (!Array.isArray(value)) {
    throw parser.fail();
  }
  return value.map(parseField);
}

function parseConnector(value: unknown): Connector {
  const record = parser.record(value);
  return {
    key: parser.string(record, "key"),
    name: parser.string(record, "name"),
    category: oneOf(record.category, connectorCategories),
    description: parser.string(record, "description"),
    auth_type: oneOf(record.auth_type, connectorAuthTypes),
    scopes: parser.stringArray(record.scopes),
    capabilities: parser.stringArray(record.capabilities),
    implementation: parser.string(record, "implementation"),
    simulated: record.simulated === true,
    docs_url: parser.nullableString(record, "docs_url"),
    config_fields: parseFields(record.config_fields),
    credential_fields: parseFields(record.credential_fields),
    simulated_entity: parser.nullableString(record, "simulated_entity"),
    simulated_record_count: parser.number(record, "simulated_record_count"),
  };
}

function parseMembershipRef(value: unknown): IntegrationMembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseIntegration(value: unknown): Integration {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    connector_key: parser.string(record, "connector_key"),
    connector_name: parser.string(record, "connector_name"),
    category: oneOf(record.category, connectorCategories),
    implementation: parser.string(record, "implementation"),
    simulated: record.simulated === true,
    name: parser.string(record, "name"),
    description: parser.nullableString(record, "description"),
    status: oneOf(record.status, integrationStatuses),
    config: parseStringRecord(record.config),
    has_credentials: record.has_credentials === true,
    configured_credential_fields: parser.stringArray(record.configured_credential_fields),
    last_test_status: oneOf(record.last_test_status, integrationTestStatuses),
    last_test_at: parser.nullableString(record, "last_test_at"),
    last_test_message: parser.nullableString(record, "last_test_message"),
    last_sync_status: oneOf(record.last_sync_status, integrationSyncStatuses),
    last_sync_at: parser.nullableString(record, "last_sync_at"),
    sync_interval_minutes: parseNullableNumber(record, "sync_interval_minutes"),
    next_sync_at: parser.nullableString(record, "next_sync_at"),
    oauth_authorized: record.oauth_authorized === true,
    oauth_authorized_at: parser.nullableString(record, "oauth_authorized_at"),
    sync_count: parser.number(record, "sync_count"),
    created_by: parseMembershipRef(record.created_by),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseSyncRun(value: unknown): IntegrationSyncRun {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    integration_id: parser.string(record, "integration_id"),
    trigger: parser.string(record, "trigger"),
    mode: parser.string(record, "mode"),
    status: parser.string(record, "status"),
    records_fetched: parser.number(record, "records_fetched"),
    duration_ms: parser.number(record, "duration_ms"),
    error_message: parser.nullableString(record, "error_message"),
    summary: parseUnknownRecord(record.summary),
    started_at: parser.string(record, "started_at"),
    finished_at: parser.string(record, "finished_at"),
    triggered_by: parseMembershipRef(record.triggered_by),
  };
}

function parseNullableNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key];
  if (value === null) {
    return null;
  }
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw parser.fail();
  }
  return value;
}

function parseTestResult(value: unknown): IntegrationTestResult {
  const record = parser.record(value);
  return {
    integration_id: parser.string(record, "integration_id"),
    mode: parser.string(record, "mode"),
    outcome: parser.string(record, "outcome"),
    verified: record.verified === true,
    http_status: parseNullableNumber(record, "http_status"),
    duration_ms: parser.number(record, "duration_ms"),
    message: parser.string(record, "message"),
    tested_at: parser.string(record, "tested_at"),
  };
}

function organizationQuery(
  organizationId: string,
  params: URLSearchParams = new URLSearchParams(),
): string {
  params.set("organization_id", organizationId);
  return params.toString();
}

export async function fetchIntegrationCatalog(organizationId: string): Promise<ConnectorList> {
  const raw = await apiRequest<unknown>(
    `/integrations/catalog?${organizationQuery(organizationId)}`,
  );
  const record = parser.record(raw);
  const categories = parser
    .stringArray(record.categories)
    .map((value) => oneOf(value, connectorCategories));
  return { items: parser.items(raw).map(parseConnector), categories };
}

export async function fetchIntegrations(
  organizationId: string,
  filters: IntegrationFilters = {},
): Promise<IntegrationList> {
  const params = new URLSearchParams();
  if (filters.search?.trim()) {
    params.set("search", filters.search.trim());
  }
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.category) {
    params.set("category", filters.category);
  }
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  const raw = await apiRequest<unknown>(
    `/integrations?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseIntegration),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}

export async function createIntegration(
  organizationId: string,
  input: IntegrationCreateInput,
  csrfToken: string | null,
): Promise<Integration> {
  const raw = await apiRequest<unknown>(`/integrations?${organizationQuery(organizationId)}`, {
    method: "POST",
    body: JSON.stringify(input),
    csrfToken,
  });
  return parseIntegration(raw);
}

export async function updateIntegration(
  organizationId: string,
  integrationId: string,
  input: IntegrationUpdateInput,
  csrfToken: string | null,
): Promise<Integration> {
  const raw = await apiRequest<unknown>(
    `/integrations/${encodeURIComponent(integrationId)}?${organizationQuery(organizationId)}`,
    { method: "PATCH", body: JSON.stringify(input), csrfToken },
  );
  return parseIntegration(raw);
}

export async function startIntegrationOAuth(
  organizationId: string,
  integrationId: string,
  csrfToken: string | null,
): Promise<OAuthAuthorizeStart> {
  const raw = await apiRequest<unknown>(
    `/integrations/${encodeURIComponent(integrationId)}/oauth/authorize?${organizationQuery(organizationId)}`,
    { method: "POST", csrfToken },
  );
  const record = parser.record(raw);
  return {
    authorization_url: parser.string(record, "authorization_url"),
    expires_at: parser.string(record, "expires_at"),
  };
}

export async function testIntegration(
  organizationId: string,
  integrationId: string,
  csrfToken: string | null,
): Promise<IntegrationTestResult> {
  const raw = await apiRequest<unknown>(
    `/integrations/${encodeURIComponent(integrationId)}/test?${organizationQuery(organizationId)}`,
    { method: "POST", csrfToken },
  );
  return parseTestResult(raw);
}

export async function runIntegrationSync(
  organizationId: string,
  integrationId: string,
  csrfToken: string | null,
): Promise<IntegrationSyncRun> {
  const raw = await apiRequest<unknown>(
    `/integrations/${encodeURIComponent(integrationId)}/syncs?${organizationQuery(organizationId)}`,
    { method: "POST", csrfToken },
  );
  return parseSyncRun(raw);
}

export async function fetchIntegrationSyncs(
  organizationId: string,
  integrationId: string,
  limit = 25,
): Promise<IntegrationSyncList> {
  const params = new URLSearchParams({ limit: String(limit), offset: "0" });
  const raw = await apiRequest<unknown>(
    `/integrations/${encodeURIComponent(integrationId)}/syncs?${organizationQuery(organizationId, params)}`,
  );
  const record = parser.record(raw);
  return {
    items: parser.items(raw).map(parseSyncRun),
    total: parser.number(record, "total"),
    limit: parser.number(record, "limit"),
    offset: parser.number(record, "offset"),
  };
}
