import { vi } from "vitest";

import type { Connector, Integration, IntegrationSyncRun } from "../api/integrations";
import type { OrganizationListItem } from "../api/organizations";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const organization: OrganizationListItem = {
  id: testOrganizationId,
  name: "Synthetic Acme",
  slug: "synthetic-acme",
  status: "active",
  timezone: "UTC",
  default_locale: "en",
  created_at: "2026-01-01T09:00:00Z",
  updated_at: "2026-01-02T09:00:00Z",
  membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
};

const adminRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};

const connectors: Connector[] = [
  {
    key: "generic-rest",
    name: "Generic REST API",
    category: "custom",
    description: "Live read-only JSON GET connector for allowlisted hosts.",
    auth_type: "none",
    scopes: [],
    capabilities: ["read_records"],
    implementation: "rest",
    simulated: false,
    docs_url: null,
    config_fields: [
      { key: "base_url", label: "Base URL", required: true, secret: false, placeholder: null },
      { key: "path", label: "Resource path", required: false, secret: false, placeholder: null },
    ],
    credential_fields: [
      {
        key: "bearer_token",
        label: "Bearer token",
        required: false,
        secret: true,
        placeholder: null,
      },
      {
        key: "api_key",
        label: "API key sent as X-API-Key",
        required: false,
        secret: true,
        placeholder: null,
      },
      {
        key: "oauth_client_id",
        label: "OAuth client ID",
        required: false,
        secret: false,
        placeholder: null,
      },
      {
        key: "oauth_client_secret",
        label: "OAuth client secret",
        required: false,
        secret: true,
        placeholder: null,
      },
      {
        key: "oauth_authorization_url",
        label: "OAuth authorization URL",
        required: false,
        secret: false,
        placeholder: "https://auth.example.test/oauth2/authorize",
      },
      {
        key: "oauth_token_url",
        label: "OAuth token URL",
        required: false,
        secret: false,
        placeholder: "https://auth.example.test/oauth2/token",
      },
      {
        key: "oauth_scope",
        label: "OAuth scope",
        required: false,
        secret: false,
        placeholder: null,
      },
    ],
    simulated_entity: null,
    simulated_record_count: 0,
  },
  {
    key: "entra-id",
    name: "Microsoft Entra ID",
    category: "identity",
    description: "Directory users, groups, roles and sign-in logs. Simulation only.",
    auth_type: "oauth2",
    scopes: ["User.Read.All", "Group.Read.All"],
    capabilities: ["identities", "groups"],
    implementation: "simulated",
    simulated: true,
    docs_url: "https://learn.microsoft.com/graph/",
    config_fields: [
      {
        key: "instance_url",
        label: "Service URL",
        required: false,
        secret: false,
        placeholder: null,
      },
    ],
    credential_fields: [
      { key: "client_id", label: "Client ID", required: true, secret: false, placeholder: null },
      {
        key: "client_secret",
        label: "Client secret",
        required: true,
        secret: true,
        placeholder: null,
      },
    ],
    simulated_entity: "identities",
    simulated_record_count: 24,
  },
  {
    key: "okta",
    name: "Okta",
    category: "identity",
    description: "Users, groups and applications. Simulation only.",
    auth_type: "api_key",
    scopes: [],
    capabilities: ["identities"],
    implementation: "simulated",
    simulated: true,
    docs_url: "https://developer.okta.com/docs/",
    config_fields: [
      {
        key: "instance_url",
        label: "Service URL",
        required: false,
        secret: false,
        placeholder: null,
      },
    ],
    credential_fields: [
      { key: "api_key", label: "API key", required: true, secret: true, placeholder: null },
    ],
    simulated_entity: "identities",
    simulated_record_count: 21,
  },
];

function nextSyncAt(minutes: number): string {
  return new Date(new Date("2026-12-26T10:00:00Z").getTime() + minutes * 60_000).toISOString();
}

const seededIntegration: Integration = {
  id: "d1d1d1d1-d1d1-41d1-81d1-000000000001",
  connector_key: "entra-id",
  connector_name: "Microsoft Entra ID",
  category: "identity",
  implementation: "simulated",
  simulated: true,
  name: "Synthetic Entra ID directory",
  description: "Demonstration Entra ID connection. No external service is contacted.",
  status: "active",
  config: { instance_url: "https://synthetic-acme.example.test" },
  has_credentials: false,
  configured_credential_fields: [],
  last_test_status: "simulated",
  last_test_at: "2026-12-20T09:00:00Z",
  last_test_message: "Demonstration record: simulation only, no external service was contacted.",
  last_sync_status: "completed",
  last_sync_at: "2026-12-20T09:05:00Z",
  sync_interval_minutes: null,
  next_sync_at: null,
  oauth_authorized: false,
  oauth_authorized_at: null,
  sync_count: 1,
  created_by: adminRef,
  created_at: "2026-12-20T09:00:00Z",
  updated_at: "2026-12-20T09:00:00Z",
};

const seededOAuthIntegrationId = "d1d1d1d1-d1d1-41d1-81d1-000000000002";

const seededOAuthIntegration: Integration = {
  id: seededOAuthIntegrationId,
  connector_key: "generic-rest",
  connector_name: "Generic REST API",
  category: "custom",
  implementation: "rest",
  simulated: false,
  name: "Synthetic REST OAuth",
  description: "OAuth authorization-code integration for tests.",
  status: "active",
  config: { base_url: "https://api.synthetic.test", path: "/v1/records" },
  has_credentials: true,
  configured_credential_fields: [
    "oauth_authorization_url",
    "oauth_client_id",
    "oauth_client_secret",
    "oauth_token_url",
    "oauth_scope",
  ],
  last_test_status: "never",
  last_test_at: null,
  last_test_message: null,
  last_sync_status: "never",
  last_sync_at: null,
  sync_interval_minutes: null,
  next_sync_at: null,
  oauth_authorized: false,
  oauth_authorized_at: null,
  sync_count: 0,
  created_by: adminRef,
  created_at: "2026-12-20T09:00:00Z",
  updated_at: "2026-12-20T09:00:00Z",
};

const seededRun: IntegrationSyncRun = {
  id: "e1e1e1e1-e1e1-41e1-81e1-000000000001",
  integration_id: seededIntegration.id,
  trigger: "manual",
  mode: "simulated",
  status: "completed",
  records_fetched: 24,
  duration_ms: 120,
  error_message: null,
  summary: {
    simulated: true,
    record_count: 24,
    entity: "identities",
    note: "Synthetic demonstration sync. No external service was contacted.",
  },
  started_at: "2026-12-20T09:05:00Z",
  finished_at: "2026-12-20T09:05:00Z",
  triggered_by: adminRef,
};

export interface IntegrationsApiOptions {
  permissions?: string[];
  permissionsGate?: Promise<void>;
  oauthIntegration?: boolean;
}

export function stubIntegrationsApi(options: IntegrationsApiOptions = {}) {
  const permissions = options.permissions ?? ["integration.read", "integration.manage"];
  const integrations: Integration[] = structuredClone([
    seededIntegration,
    ...(options.oauthIntegration ? [seededOAuthIntegration] : []),
  ]);
  const runs: IntegrationSyncRun[] = structuredClone([seededRun]);

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const method = (init?.method ?? "GET").toUpperCase();
    const bodyText = typeof init?.body === "string" ? init.body : "";
    const base = `/api/v1/organizations/${testOrganizationId}`;

    if (path === "/api/v1/auth/session" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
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
        }),
      );
    }
    if (path === "/api/v1/organizations" && method === "GET") {
      return Promise.resolve(jsonResponse({ items: [organization] }));
    }
    if (path === `${base}/permissions/me` && method === "GET") {
      if (options.permissionsGate) {
        return options.permissionsGate.then(() => jsonResponse({ items: permissions }));
      }
      return Promise.resolve(jsonResponse({ items: permissions }));
    }
    if (path === "/api/v1/integrations/catalog" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: connectors, categories: ["custom", "identity"] }),
      );
    }
    if (path === "/api/v1/integrations" && method === "GET") {
      const search = (url.searchParams.get("search") ?? "").toLowerCase();
      const status = url.searchParams.get("status") ?? "";
      const category = url.searchParams.get("category") ?? "";
      const items = integrations.filter(
        (item) =>
          (!search ||
            item.name.toLowerCase().includes(search) ||
            item.connector_name.toLowerCase().includes(search)) &&
          (!status || item.status === status) &&
          (!category || item.category === category),
      );
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 25, offset: 0 }));
    }
    if (path === "/api/v1/integrations" && method === "POST") {
      const body = JSON.parse(bodyText) as {
        connector_key: string;
        name: string;
        description: string | null;
        config: Record<string, string>;
        credentials: Record<string, string>;
        sync_interval_minutes?: number | null;
      };
      const connector = connectors.find((item) => item.key === body.connector_key);
      if (!connector) {
        return Promise.resolve(
          jsonResponse(
            {
              error: { code: "unknown_connector", message: "Unknown connector.", request_id: "r" },
            },
            { status: 422 },
          ),
        );
      }
      const created: Integration = {
        id: "d1d1d1d1-d1d1-41d1-81d1-000000000099",
        connector_key: connector.key,
        connector_name: connector.name,
        category: connector.category,
        implementation: connector.implementation,
        simulated: connector.simulated,
        name: body.name,
        description: body.description,
        status: "active",
        config: body.config,
        has_credentials: Object.keys(body.credentials).length > 0,
        configured_credential_fields: Object.keys(body.credentials).sort(),
        last_test_status: "never",
        last_test_at: null,
        last_test_message: null,
        last_sync_status: "never",
        last_sync_at: null,
        sync_interval_minutes: body.sync_interval_minutes ?? null,
        next_sync_at: body.sync_interval_minutes ? nextSyncAt(body.sync_interval_minutes) : null,
        oauth_authorized: false,
        oauth_authorized_at: null,
        sync_count: 0,
        created_by: adminRef,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      integrations.push(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const oauthMatch = path.match(/^\/api\/v1\/integrations\/([^/]+)\/oauth\/authorize$/);
    if (oauthMatch && method === "POST") {
      const target = integrations.find((item) => item.id === oauthMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      return Promise.resolve(
        jsonResponse({
          authorization_url: `https://auth.synthetic.test/oauth2/authorize?client_id=synthetic-oauth-client&state=synthetic-state`,
          expires_at: "2026-12-26T10:10:00Z",
        }),
      );
    }
    const testMatch = path.match(/^\/api\/v1\/integrations\/([^/]+)\/test$/);
    if (testMatch && method === "POST") {
      const target = integrations.find((item) => item.id === testMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      target.last_test_status = "simulated";
      target.last_test_at = "2026-12-26T10:05:00Z";
      const message = `Simulation only: no request was sent to ${target.connector_name}.`;
      target.last_test_message = message;
      return Promise.resolve(
        jsonResponse({
          integration_id: target.id,
          mode: "simulated",
          outcome: "simulated",
          verified: false,
          http_status: null,
          duration_ms: 4,
          message,
          tested_at: "2026-12-26T10:05:00Z",
        }),
      );
    }
    const syncMatch = path.match(/^\/api\/v1\/integrations\/([^/]+)\/syncs$/);
    if (syncMatch && method === "POST") {
      const target = integrations.find((item) => item.id === syncMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      const run: IntegrationSyncRun = {
        id: "e1e1e1e1-e1e1-41e1-81e1-000000000002",
        integration_id: target.id,
        trigger: "manual",
        mode: target.simulated ? "simulated" : "live",
        status: "completed",
        records_fetched: target.simulated ? 24 : 2,
        duration_ms: 15,
        error_message: null,
        summary: target.simulated
          ? { simulated: true, record_count: 24, entity: "identities" }
          : { record_count: 2 },
        started_at: "2026-12-26T10:06:00Z",
        finished_at: "2026-12-26T10:06:00Z",
        triggered_by: adminRef,
      };
      runs.unshift(run);
      target.last_sync_status = "completed";
      target.last_sync_at = "2026-12-26T10:06:00Z";
      target.sync_count += 1;
      return Promise.resolve(jsonResponse(run, { status: 201 }));
    }
    if (syncMatch && method === "GET") {
      const items = runs.filter((run) => run.integration_id === syncMatch[1]);
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 25, offset: 0 }));
    }
    const integrationMatch = path.match(/^\/api\/v1\/integrations\/([^/]+)$/);
    if (integrationMatch && method === "PATCH") {
      const target = integrations.find((item) => item.id === integrationMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      const body = JSON.parse(bodyText) as {
        name?: string;
        description?: string | null;
        status?: "active" | "inactive";
        config?: Record<string, string>;
        credentials?: Record<string, string>;
        sync_interval_minutes?: number | null;
      };
      if (body.name !== undefined) target.name = body.name;
      if (body.description !== undefined) target.description = body.description;
      if (body.status !== undefined) target.status = body.status;
      if (body.sync_interval_minutes !== undefined) {
        target.sync_interval_minutes = body.sync_interval_minutes;
      }
      target.next_sync_at =
        target.status === "active" && target.sync_interval_minutes
          ? nextSyncAt(target.sync_interval_minutes)
          : null;
      if (body.config !== undefined) target.config = body.config;
      if (body.credentials !== undefined) {
        target.has_credentials = Object.keys(body.credentials).length > 0;
        target.configured_credential_fields = Object.keys(body.credentials).sort();
      }
      return Promise.resolve(jsonResponse(target));
    }
    if (integrationMatch && method === "GET") {
      const target = integrations.find((item) => item.id === integrationMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      return Promise.resolve(jsonResponse(target));
    }
    return Promise.reject(new Error(`Unexpected request in test: ${method} ${urlString}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, integrations, seededOAuthIntegrationId };
}
