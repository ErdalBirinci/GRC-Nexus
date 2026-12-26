import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { useLocation } from "react-router-dom";

import {
  connectorCategories,
  createIntegration,
  fetchIntegrationCatalog,
  fetchIntegrations,
  fetchIntegrationSyncs,
  integrationStatuses,
  runIntegrationSync,
  startIntegrationOAuth,
  testIntegration,
  updateIntegration,
  type Connector,
  type ConnectorCategory,
  type Integration,
  type IntegrationCreateInput,
  type IntegrationSyncRun,
  type IntegrationTestResult,
  type IntegrationUpdateInput,
} from "../api/integrations";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

interface IntegrationFormState {
  connector_key: string;
  name: string;
  description: string;
  config: Record<string, string>;
  credentials: Record<string, string>;
  sync_interval_minutes: string;
  clearCredentials: boolean;
}

function emptyForm(): IntegrationFormState {
  return {
    connector_key: "",
    name: "",
    description: "",
    config: {},
    credentials: {},
    sync_interval_minutes: "",
    clearCredentials: false,
  };
}

function labelFor(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function formatDateTime(value: string | null): string {
  if (!value) {
    return "Never";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    parsed,
  );
}

function testTone(status: string): "neutral" | "success" | "warning" | "info" {
  if (status === "passed") {
    return "success";
  }
  if (status === "failed") {
    return "warning";
  }
  if (status === "simulated") {
    return "info";
  }
  return "neutral";
}

function testLabel(status: string): string {
  if (status === "simulated") {
    return "Simulation only";
  }
  return labelFor(status);
}

function runDetail(run: IntegrationSyncRun): string {
  if (run.error_message) {
    return run.error_message;
  }
  const note = run.summary.note;
  if (typeof note === "string" && note.length > 0) {
    return note;
  }
  const entity = run.summary.entity;
  if (typeof entity === "string" && entity.length > 0) {
    return `${run.records_fetched} ${entity} record(s)`;
  }
  return run.summary.simulated === true ? "Simulated run" : "Live REST summary stored";
}

type ActionNotice =
  | { kind: "test"; integrationId: string; result: IntegrationTestResult }
  | { kind: "sync"; integrationId: string; run: IntegrationSyncRun };

interface OAuthNotice {
  status: "success" | "error";
  reason: string | null;
  integrationId: string | null;
}

const oauthErrorMessages: Record<string, string> = {
  access_denied: "The authorization was cancelled or denied at the provider.",
  invalid_state:
    "The authorization response was invalid or was already used. Start the connection again.",
  expired_state: "The authorization request expired. Start the connection again.",
  exchange_failed:
    "The provider did not return usable tokens. Check the client credentials and token URL.",
  permission_denied: "Your membership can no longer manage this integration.",
  provider_error: "The provider returned an authorization error.",
  configuration_error: "The OAuth configuration or encryption key is incomplete.",
};

function parseOAuthNotice(search: string): OAuthNotice | null {
  const params = new URLSearchParams(search);
  const status = params.get("oauth");
  if (status !== "success" && status !== "error") {
    return null;
  }
  return {
    status,
    reason: params.get("reason"),
    integrationId: params.get("integration_id"),
  };
}

function hasOAuthAuthorization(integration: Integration): boolean {
  return integration.configured_credential_fields.includes("oauth_authorization_url");
}

export function IntegrationsPage() {
  const queryClient = useQueryClient();
  const location = useLocation();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const oauthNotice = parseOAuthNotice(location.search);
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState<ConnectorCategory | "">("");
  const [offset, setOffset] = useState(0);
  const [selectedId, setSelectedId] = useState(() => oauthNotice?.integrationId ?? "");
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Integration | null>(null);
  const [form, setForm] = useState<IntegrationFormState>(emptyForm);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<ActionNotice | null>(null);
  const limit = 25;

  const permissionsReady = access.permissionsQuery.isSuccess;
  const canRead = permissionsReady && access.can("integration.read");
  const canManage = permissionsReady && access.can("integration.manage");

  const catalogQuery = useQuery({
    queryKey: ["integrations", "catalog", access.organizationId, access.identity],
    queryFn: () => fetchIntegrationCatalog(access.organizationId),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const integrationsQuery = useQuery({
    queryKey: [
      "integrations",
      "list",
      access.organizationId,
      access.identity,
      appliedSearch,
      status,
      category,
      offset,
    ],
    queryFn: () =>
      fetchIntegrations(access.organizationId, {
        search: appliedSearch,
        status: status as "" | "active" | "inactive",
        category,
        limit,
        offset,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const syncsQuery = useQuery({
    queryKey: ["integrations", "syncs", access.organizationId, selectedId, access.identity],
    queryFn: () => fetchIntegrationSyncs(access.organizationId, selectedId),
    enabled: Boolean(access.organizationId && selectedId && canRead),
    retry: false,
  });

  const catalog = catalogQuery.data?.items ?? [];
  const selectedConnectorForForm = catalog.find(
    (connector) => connector.key === form.connector_key,
  );
  const selectedIntegration =
    integrationsQuery.data?.items.find((item) => item.id === selectedId) ?? null;

  const saveMutation = useMutation({
    mutationFn: (state: IntegrationFormState) => {
      const config: Record<string, string> = {};
      for (const [key, value] of Object.entries(state.config)) {
        if (value.trim()) {
          config[key] = value.trim();
        }
      }
      const credentials: Record<string, string> = {};
      for (const [key, value] of Object.entries(state.credentials)) {
        if (value.trim()) {
          credentials[key] = value;
        }
      }
      const syncInterval = state.sync_interval_minutes.trim()
        ? Number(state.sync_interval_minutes)
        : null;
      if (editing) {
        const update: IntegrationUpdateInput = {
          name: state.name.trim(),
          description: state.description.trim() || null,
          config,
        };
        if ((editing.sync_interval_minutes ?? null) !== syncInterval) {
          update.sync_interval_minutes = syncInterval;
        }
        if (state.clearCredentials) {
          update.credentials = {};
        } else if (Object.keys(credentials).length > 0) {
          update.credentials = credentials;
        }
        return updateIntegration(access.organizationId, editing.id, update, access.csrfToken);
      }
      const create: IntegrationCreateInput = {
        connector_key: state.connector_key,
        name: state.name.trim(),
        description: state.description.trim() || null,
        config,
        credentials,
      };
      if (syncInterval !== null) {
        create.sync_interval_minutes = syncInterval;
      }
      return createIntegration(access.organizationId, create, access.csrfToken);
    },
    onSuccess: async (saved) => {
      setSelectedId(saved.id);
      setFormOpen(false);
      setEditing(null);
      setForm(emptyForm());
      setNotice(null);
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const statusMutation = useMutation({
    mutationFn: (integration: Integration) =>
      updateIntegration(
        access.organizationId,
        integration.id,
        { status: integration.status === "active" ? "inactive" : "active" },
        access.csrfToken,
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const testMutation = useMutation({
    mutationFn: (integrationId: string) =>
      testIntegration(access.organizationId, integrationId, access.csrfToken),
    onSuccess: async (result) => {
      setNotice({ kind: "test", integrationId: result.integration_id, result });
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const syncMutation = useMutation({
    mutationFn: (integrationId: string) =>
      runIntegrationSync(access.organizationId, integrationId, access.csrfToken),
    onSuccess: async (run) => {
      setNotice({ kind: "sync", integrationId: run.integration_id, run });
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const oauthMutation = useMutation({
    mutationFn: (integrationId: string) =>
      startIntegrationOAuth(access.organizationId, integrationId, access.csrfToken),
    onSuccess: (started) => {
      window.location.assign(started.authorization_url);
    },
  });

  const clearActionFeedback = () => {
    setNotice(null);
    testMutation.reset();
    syncMutation.reset();
    statusMutation.reset();
    oauthMutation.reset();
  };

  const handleTest = (integrationId: string) => {
    clearActionFeedback();
    testMutation.mutate(integrationId);
  };

  const handleSync = (integrationId: string) => {
    clearActionFeedback();
    syncMutation.mutate(integrationId);
  };

  const handleStatusChange = (integration: Integration) => {
    clearActionFeedback();
    statusMutation.mutate(integration);
  };

  const handleOAuthConnect = (integrationId: string) => {
    clearActionFeedback();
    oauthMutation.mutate(integrationId);
  };

  const openCreateForm = () => {
    clearActionFeedback();
    setEditing(null);
    setForm(emptyForm());
    setFormError(null);
    setFormOpen(true);
    saveMutation.reset();
  };

  const openEditForm = (integration: Integration) => {
    clearActionFeedback();
    setEditing(integration);
    setForm({
      connector_key: integration.connector_key,
      name: integration.name,
      description: integration.description ?? "",
      config: { ...integration.config },
      credentials: {},
      sync_interval_minutes:
        integration.sync_interval_minutes === null ? "" : String(integration.sync_interval_minutes),
      clearCredentials: false,
    });
    setFormError(null);
    setFormOpen(true);
    saveMutation.reset();
  };

  const closeForm = () => {
    setEditing(null);
    setForm(emptyForm());
    setFormError(null);
    setFormOpen(false);
    saveMutation.reset();
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form.connector_key) {
      setFormError("Select a connector.");
      return;
    }
    if (!form.name.trim()) {
      setFormError("Enter an integration name.");
      return;
    }
    if (form.sync_interval_minutes.trim()) {
      const minutes = Number(form.sync_interval_minutes);
      if (!Number.isInteger(minutes) || minutes < 5 || minutes > 10080) {
        setFormError("Sync interval must be a whole number between 5 and 10080 minutes.");
        return;
      }
    }
    setFormError(null);
    saveMutation.mutate(form);
  };

  const handleConnectorChange = (connector: Connector) => {
    setFormError(null);
    setForm({
      ...emptyForm(),
      connector_key: connector.key,
      name: form.name,
      description: form.description,
    });
  };

  const data = integrationsQuery.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const visibleCatalog = category
    ? catalog.filter((connector) => connector.category === category)
    : catalog;

  const noticeForSelected =
    notice && selectedIntegration && notice.integrationId === selectedIntegration.id
      ? notice
      : null;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Connect. Automate. Govern.</p>
          <h1>Integration Hub</h1>
          <p className="page-lede">
            Connect enterprise systems through a shared connector catalog. Only the Generic REST
            connector makes live read-only requests, and only to allowlisted hosts. Every other
            connector runs in clearly labeled simulation mode.
          </p>
        </div>
        <span className="meta-chip">Simulation and REST only</span>
      </header>

      <Alert tone="info" title="What is real in this build" className="mt-6">
        Credentials are encrypted with AES-256-GCM and never returned by the API. The Generic REST
        connector sends a live GET request over HTTPS to hosts listed in{" "}
        <code>INTEGRATION_ALLOWED_HOSTS</code> that resolve to public addresses. It also supports an
        interactive OAuth authorization-code flow when an authorization URL is configured. Other
        connectors store configuration and credentials but never contact the external service; their
        test and sync results are marked simulation only and do not verify connectivity or
        permissions.
      </Alert>

      {oauthNotice ? (
        <Alert
          tone={oauthNotice.status === "success" ? "info" : "danger"}
          title={
            oauthNotice.status === "success"
              ? "OAuth authorization connected"
              : "OAuth authorization failed"
          }
        >
          <p>
            {oauthNotice.status === "success"
              ? "Tokens were stored encrypted for this integration. You can now test or sync it."
              : (oauthErrorMessages[oauthNotice.reason ?? ""] ??
                "The authorization could not be completed. Start the connection again.")}
          </p>
        </Alert>
      ) : null}

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="integrations-organization">Organization</label>
            <select
              id="integrations-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setOffset(0);
                setSearch("");
                setAppliedSearch("");
                setStatus("");
                setCategory("");
                setSelectedId("");
                clearActionFeedback();
                closeForm();
              }}
            >
              {access.organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {access.organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="integrations-category-filter">Category</label>
            <select
              id="integrations-category-filter"
              className="select"
              value={category}
              onChange={(event) => {
                setOffset(0);
                setCategory(event.target.value as ConnectorCategory | "");
              }}
            >
              <option value="">All categories</option>
              {connectorCategories.map((value) => (
                <option key={value} value={value}>
                  {labelFor(value)}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="integrations-status-filter">Status</label>
            <select
              id="integrations-status-filter"
              className="select"
              value={status}
              onChange={(event) => {
                setOffset(0);
                setStatus(event.target.value);
              }}
            >
              <option value="">All statuses</option>
              {integrationStatuses.map((value) => (
                <option key={value} value={value}>
                  {labelFor(value)}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>

      {access.organizationsQuery.isError ? (
        <ApiErrorAlert
          title="Organization context could not be loaded"
          error={access.organizationsQuery.error}
        />
      ) : access.organizationsQuery.isSuccess && !access.organizationId ? (
        <Alert tone="info" title="No organization available">
          Your account has no organization membership yet.
        </Alert>
      ) : access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Integration permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : access.permissionsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading integration permissions...
        </p>
      ) : null}
      {permissionsReady && !access.can("integration.read") ? (
        <Alert tone="danger" title="Integration access required">
          You need the integration.read permission to view the Integration Hub.
        </Alert>
      ) : null}

      {permissionsReady && canRead ? (
        <>
          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Connections</h2>
                <p className="card-description">
                  {data
                    ? `${data.total} integration(s) in this organization.`
                    : "Loading integrations..."}
                </p>
              </div>
              {canManage ? (
                <Button variant="secondary" onClick={openCreateForm}>
                  Add integration
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              <form
                className="form-row"
                role="search"
                onSubmit={(event) => {
                  event.preventDefault();
                  setOffset(0);
                  setAppliedSearch(search.trim());
                }}
              >
                <div className="field">
                  <label htmlFor={`${fieldId}-search`}>Search integrations</label>
                  <input
                    id={`${fieldId}-search`}
                    className="input"
                    value={search}
                    maxLength={120}
                    placeholder="Name, connector or description"
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </div>
                <div className="form-actions">
                  <Button type="submit" variant="secondary">
                    Search
                  </Button>
                </div>
              </form>

              {integrationsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading integrations...
                </p>
              ) : null}
              {integrationsQuery.isError ? (
                <ApiErrorAlert
                  title="Integrations could not be loaded"
                  error={integrationsQuery.error}
                />
              ) : null}
              {data && data.items.length === 0 ? (
                <p className="empty-state">
                  No integrations match these filters.{" "}
                  {canManage ? "Add an integration to start." : ""}
                </p>
              ) : null}
              {data && data.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Integrations table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Name</th>
                        <th scope="col">Connector</th>
                        <th scope="col">Mode</th>
                        <th scope="col">Status</th>
                        <th scope="col">Last test</th>
                        <th scope="col">Last sync</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.items.map((integration) => (
                        <tr key={integration.id}>
                          <td>{integration.name}</td>
                          <td>{integration.connector_name}</td>
                          <td>
                            <StatusBadge tone={integration.simulated ? "info" : "success"}>
                              {integration.simulated ? "Simulation" : "Live REST"}
                            </StatusBadge>
                          </td>
                          <td>
                            <StatusBadge
                              tone={integration.status === "active" ? "success" : "neutral"}
                            >
                              {labelFor(integration.status)}
                            </StatusBadge>
                          </td>
                          <td>
                            <span className="cell-badges">
                              <StatusBadge tone={testTone(integration.last_test_status)}>
                                {testLabel(integration.last_test_status)}
                              </StatusBadge>
                            </span>
                          </td>
                          <td>
                            <span className="cell-badges">
                              <StatusBadge
                                tone={
                                  integration.last_sync_status === "completed"
                                    ? "success"
                                    : integration.last_sync_status === "failed"
                                      ? "warning"
                                      : "neutral"
                                }
                              >
                                {labelFor(integration.last_sync_status)}
                              </StatusBadge>
                            </span>
                          </td>
                          <td>
                            <Button
                              size="sm"
                              variant="secondary"
                              aria-label={`Open integration ${integration.name}`}
                              onClick={() => {
                                setSelectedId(integration.id);
                                setNotice(null);
                                testMutation.reset();
                                syncMutation.reset();
                                statusMutation.reset();
                              }}
                            >
                              Open
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}

              {data && data.total > limit ? (
                <div className="pagination">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - limit))}
                  >
                    Previous
                  </Button>
                  <span className="pagination-status">
                    Page {Math.floor(offset / limit) + 1} of {totalPages}
                  </span>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={offset + limit >= data.total}
                    onClick={() => setOffset(offset + limit)}
                  >
                    Next
                  </Button>
                </div>
              ) : null}
            </div>
          </Card>

          {formOpen ? (
            <Card aria-labelledby={`${fieldId}-form-heading`}>
              <div className="card-header">
                <div>
                  <h2 id={`${fieldId}-form-heading`} className="card-title">
                    {editing ? `Edit ${editing.name}` : "Add an integration"}
                  </h2>
                  <p className="card-description">
                    Credentials are write-only. Secret values never appear in API responses or audit
                    logs.
                  </p>
                </div>
              </div>
              <div className="card-body">
                <form
                  className="form-grid"
                  aria-label={editing ? "Edit integration" : "Create integration"}
                  onSubmit={handleSubmit}
                >
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-connector`}>Connector</label>
                      <select
                        id={`${fieldId}-connector`}
                        className="select"
                        required
                        disabled={Boolean(editing)}
                        value={form.connector_key}
                        onChange={(event) => {
                          const connector = catalog.find((item) => item.key === event.target.value);
                          if (connector) {
                            handleConnectorChange(connector);
                          }
                        }}
                      >
                        <option value="">Select a connector</option>
                        {catalog.map((connector) => (
                          <option key={connector.key} value={connector.key}>
                            {connector.name} — {connector.simulated ? "Simulation" : "Live REST"}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-name`}>Integration name</label>
                      <input
                        id={`${fieldId}-name`}
                        className="input"
                        value={form.name}
                        maxLength={150}
                        required
                        onChange={(event) => setForm({ ...form, name: event.target.value })}
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-description`}>Description</label>
                    <textarea
                      id={`${fieldId}-description`}
                      className="textarea"
                      rows={2}
                      maxLength={2000}
                      value={form.description}
                      onChange={(event) => setForm({ ...form, description: event.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-sync-interval`}>Sync interval (minutes)</label>
                    <input
                      id={`${fieldId}-sync-interval`}
                      className="input"
                      type="number"
                      step={1}
                      value={form.sync_interval_minutes}
                      placeholder="Leave blank for manual sync only"
                      onChange={(event) =>
                        setForm({ ...form, sync_interval_minutes: event.target.value })
                      }
                    />
                    <p className="meta-text">
                      Optional. When set on an active integration, the operator worker queues a sync
                      at this interval. Leave blank to keep manual syncs only.
                    </p>
                  </div>

                  {selectedConnectorForForm ? (
                    <>
                      <Alert
                        tone="info"
                        title={
                          selectedConnectorForForm.simulated
                            ? "Simulation connector"
                            : "Live REST connector"
                        }
                      >
                        {selectedConnectorForForm.description}
                        {selectedConnectorForForm.simulated
                          ? " Tests and syncs for this connector return synthetic results and do not contact the service."
                          : " Live requests require the host to be allowlisted in INTEGRATION_ALLOWED_HOSTS."}
                      </Alert>
                      {selectedConnectorForForm.config_fields.length > 0 ? (
                        <div className="form-row">
                          {selectedConnectorForForm.config_fields.map((field) => (
                            <div className="field" key={field.key}>
                              <label htmlFor={`${fieldId}-config-${field.key}`}>
                                {field.label}
                              </label>
                              <input
                                id={`${fieldId}-config-${field.key}`}
                                className="input"
                                value={form.config[field.key] ?? ""}
                                required={field.required}
                                maxLength={2000}
                                placeholder={field.placeholder ?? ""}
                                onChange={(event) =>
                                  setForm({
                                    ...form,
                                    config: { ...form.config, [field.key]: event.target.value },
                                  })
                                }
                              />
                            </div>
                          ))}
                        </div>
                      ) : null}
                      {selectedConnectorForForm.credential_fields.length > 0 ? (
                        <>
                          {editing && editing.has_credentials ? (
                            <Alert tone="info" title="Stored credentials">
                              <p>
                                Configured fields:{" "}
                                {editing.configured_credential_fields.join(", ") || "none"}. Leave
                                credential inputs blank to keep the stored values.
                              </p>
                              <label className="checkbox-item">
                                <input
                                  type="checkbox"
                                  checked={form.clearCredentials}
                                  onChange={(event) =>
                                    setForm({
                                      ...form,
                                      clearCredentials: event.target.checked,
                                      credentials: {},
                                    })
                                  }
                                />
                                Remove stored credentials
                              </label>
                            </Alert>
                          ) : null}
                          <div className="form-row">
                            {selectedConnectorForForm.credential_fields.map((field) => (
                              <div className="field" key={field.key}>
                                <label htmlFor={`${fieldId}-credential-${field.key}`}>
                                  {field.label}
                                </label>
                                <input
                                  id={`${fieldId}-credential-${field.key}`}
                                  className="input"
                                  type={field.secret ? "password" : "text"}
                                  autoComplete="off"
                                  disabled={form.clearCredentials}
                                  value={form.credentials[field.key] ?? ""}
                                  maxLength={2000}
                                  placeholder={
                                    editing && editing.has_credentials
                                      ? "Leave blank to keep stored value"
                                      : ""
                                  }
                                  onChange={(event) =>
                                    setForm({
                                      ...form,
                                      credentials: {
                                        ...form.credentials,
                                        [field.key]: event.target.value,
                                      },
                                    })
                                  }
                                />
                              </div>
                            ))}
                          </div>
                        </>
                      ) : null}
                      {selectedConnectorForForm.scopes.length > 0 ? (
                        <p className="cell-subtle">
                          Requested scopes: {selectedConnectorForForm.scopes.join(", ")}
                        </p>
                      ) : null}
                    </>
                  ) : null}

                  {formError ? (
                    <Alert tone="danger" title="Integration could not be saved">
                      <p>{formError}</p>
                    </Alert>
                  ) : null}
                  {saveMutation.isError ? (
                    <ApiErrorAlert
                      title="Integration could not be saved"
                      error={saveMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={saveMutation.isPending}>
                      {saveMutation.isPending
                        ? "Saving..."
                        : editing
                          ? "Save integration"
                          : "Create integration"}
                    </Button>
                    <Button variant="secondary" onClick={closeForm}>
                      Cancel
                    </Button>
                  </div>
                </form>
              </div>
            </Card>
          ) : null}

          {selectedIntegration ? (
            <Card aria-labelledby={`${fieldId}-detail-heading`}>
              <div className="card-header">
                <div>
                  <h2 id={`${fieldId}-detail-heading`} className="card-title">
                    {selectedIntegration.name}
                  </h2>
                  <p className="card-description">
                    {selectedIntegration.connector_name} · created by{" "}
                    {selectedIntegration.created_by.display_name} · {selectedIntegration.sync_count}{" "}
                    sync run(s)
                  </p>
                </div>
                <span className="cell-badges">
                  <StatusBadge tone={selectedIntegration.simulated ? "info" : "success"}>
                    {selectedIntegration.simulated ? "Simulation only" : "Live REST"}
                  </StatusBadge>
                  <StatusBadge
                    tone={selectedIntegration.status === "active" ? "success" : "neutral"}
                  >
                    {labelFor(selectedIntegration.status)}
                  </StatusBadge>
                  {hasOAuthAuthorization(selectedIntegration) ? (
                    <StatusBadge
                      tone={selectedIntegration.oauth_authorized ? "success" : "warning"}
                    >
                      {selectedIntegration.oauth_authorized
                        ? "OAuth connected"
                        : "OAuth authorization required"}
                    </StatusBadge>
                  ) : null}
                </span>
              </div>
              <div className="card-body">
                {selectedIntegration.description ? <p>{selectedIntegration.description}</p> : null}
                <dl className="detail-list">
                  <div>
                    <dt>Last test</dt>
                    <dd>
                      {testLabel(selectedIntegration.last_test_status)} ·{" "}
                      {formatDateTime(selectedIntegration.last_test_at)}
                      {selectedIntegration.last_test_message
                        ? ` — ${selectedIntegration.last_test_message}`
                        : ""}
                    </dd>
                  </div>
                  <div>
                    <dt>Last sync</dt>
                    <dd>
                      {labelFor(selectedIntegration.last_sync_status)} ·{" "}
                      {formatDateTime(selectedIntegration.last_sync_at)}
                    </dd>
                  </div>
                  <div>
                    <dt>Sync schedule</dt>
                    <dd>
                      {selectedIntegration.sync_interval_minutes !== null
                        ? `Every ${selectedIntegration.sync_interval_minutes} min · next ${formatDateTime(selectedIntegration.next_sync_at)}`
                        : "Manual only"}
                    </dd>
                  </div>
                  <div>
                    <dt>Stored credentials</dt>
                    <dd>
                      {selectedIntegration.has_credentials
                        ? selectedIntegration.configured_credential_fields.join(", ")
                        : "None stored"}
                    </dd>
                  </div>
                  <div>
                    <dt>OAuth authorization</dt>
                    <dd>
                      {!hasOAuthAuthorization(selectedIntegration)
                        ? "Not configured"
                        : selectedIntegration.oauth_authorized
                          ? `Connected · ${formatDateTime(selectedIntegration.oauth_authorized_at)}`
                          : "Not connected"}
                    </dd>
                  </div>
                  <div>
                    <dt>Configuration</dt>
                    <dd>
                      {Object.entries(selectedIntegration.config).length === 0
                        ? "No non-secret configuration"
                        : Object.entries(selectedIntegration.config)
                            .map(([key, value]) => `${key}: ${value}`)
                            .join(" · ")}
                    </dd>
                  </div>
                </dl>

                {canManage ? (
                  <div className="form-actions">
                    {hasOAuthAuthorization(selectedIntegration) ? (
                      <Button
                        disabled={oauthMutation.isPending}
                        onClick={() => handleOAuthConnect(selectedIntegration.id)}
                      >
                        {oauthMutation.isPending
                          ? "Redirecting..."
                          : selectedIntegration.oauth_authorized
                            ? "Reconnect OAuth"
                            : "Connect OAuth"}
                      </Button>
                    ) : null}
                    <Button
                      disabled={testMutation.isPending}
                      onClick={() => handleTest(selectedIntegration.id)}
                    >
                      {testMutation.isPending ? "Testing..." : "Test connection"}
                    </Button>
                    <Button
                      variant="secondary"
                      disabled={syncMutation.isPending || selectedIntegration.status !== "active"}
                      onClick={() => handleSync(selectedIntegration.id)}
                    >
                      {syncMutation.isPending ? "Running sync..." : "Run sync"}
                    </Button>
                    <Button variant="secondary" onClick={() => openEditForm(selectedIntegration)}>
                      Edit
                    </Button>
                    <Button
                      variant="secondary"
                      disabled={statusMutation.isPending}
                      onClick={() => handleStatusChange(selectedIntegration)}
                    >
                      {selectedIntegration.status === "active" ? "Deactivate" : "Activate"}
                    </Button>
                  </div>
                ) : null}
                {selectedIntegration.status !== "active" ? (
                  <Alert tone="info" title="Integration is inactive">
                    Inactive integrations keep their configuration but cannot run syncs. Activate
                    the integration to run a sync.
                  </Alert>
                ) : null}
                {oauthMutation.isError ? (
                  <ApiErrorAlert
                    title="OAuth authorization could not be started"
                    error={oauthMutation.error}
                  />
                ) : null}
                {testMutation.isError ? (
                  <ApiErrorAlert title="Connection test failed" error={testMutation.error} />
                ) : null}
                {syncMutation.isError ? (
                  <ApiErrorAlert title="Sync could not be started" error={syncMutation.error} />
                ) : null}
                {statusMutation.isError ? (
                  <ApiErrorAlert
                    title="Integration status could not be changed"
                    error={statusMutation.error}
                  />
                ) : null}

                {noticeForSelected?.kind === "test" ? (
                  <Alert
                    tone={noticeForSelected.result.outcome === "failed" ? "danger" : "info"}
                    title={`Connection test: ${
                      noticeForSelected.result.outcome === "simulated"
                        ? "simulation only"
                        : labelFor(noticeForSelected.result.outcome)
                    }`}
                  >
                    <p>{noticeForSelected.result.message}</p>
                    <p>
                      Mode: {labelFor(noticeForSelected.result.mode)} ·{" "}
                      {noticeForSelected.result.verified
                        ? "Verified live response"
                        : "Not verified"}
                      {noticeForSelected.result.http_status !== null
                        ? ` · HTTP ${noticeForSelected.result.http_status}`
                        : ""}{" "}
                      · {noticeForSelected.result.duration_ms} ms
                    </p>
                  </Alert>
                ) : null}
                {noticeForSelected?.kind === "sync" ? (
                  <Alert
                    tone={noticeForSelected.run.status === "failed" ? "danger" : "info"}
                    title={
                      noticeForSelected.run.status === "failed"
                        ? "Sync failed"
                        : noticeForSelected.run.mode === "simulated"
                          ? "Simulated sync completed"
                          : "Sync completed"
                    }
                  >
                    <p>
                      {noticeForSelected.run.error_message ??
                        `${noticeForSelected.run.records_fetched} record(s) summarized in ${noticeForSelected.run.duration_ms} ms.`}
                    </p>
                  </Alert>
                ) : null}

                <h3>Sync history</h3>
                {syncsQuery.isPending ? (
                  <p className="loading-note" role="status">
                    Loading sync history...
                  </p>
                ) : null}
                {syncsQuery.isError ? (
                  <ApiErrorAlert
                    title="Sync history could not be loaded"
                    error={syncsQuery.error}
                  />
                ) : null}
                {syncsQuery.data && syncsQuery.data.items.length === 0 ? (
                  <p className="empty-state">No sync runs recorded yet.</p>
                ) : null}
                {syncsQuery.data && syncsQuery.data.items.length > 0 ? (
                  <div className="table-wrap" role="region" aria-label="Sync history table">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th scope="col">Started</th>
                          <th scope="col">Mode</th>
                          <th scope="col">Status</th>
                          <th scope="col">Records</th>
                          <th scope="col">Duration</th>
                          <th scope="col">Details</th>
                        </tr>
                      </thead>
                      <tbody>
                        {syncsQuery.data.items.map((run) => (
                          <tr key={run.id}>
                            <td>{formatDateTime(run.started_at)}</td>
                            <td>
                              <StatusBadge tone={run.mode === "simulated" ? "info" : "success"}>
                                {run.mode === "simulated" ? "Simulation" : "Live REST"}
                              </StatusBadge>
                            </td>
                            <td>
                              <StatusBadge
                                tone={run.status === "completed" ? "success" : "warning"}
                              >
                                {labelFor(run.status)}
                              </StatusBadge>
                            </td>
                            <td>{run.records_fetched}</td>
                            <td>{run.duration_ms} ms</td>
                            <td>{runDetail(run)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </div>
            </Card>
          ) : null}

          <Card aria-labelledby={`${fieldId}-catalog-heading`}>
            <div className="card-header">
              <div>
                <h2 id={`${fieldId}-catalog-heading`} className="card-title">
                  Connector catalog
                </h2>
                <p className="card-description">
                  {visibleCatalog.length} connector(s). Simulation connectors are configuration
                  shells and do not contact external services.
                </p>
              </div>
            </div>
            <div className="card-body">
              {catalogQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading connector catalog...
                </p>
              ) : null}
              {catalogQuery.isError ? (
                <ApiErrorAlert
                  title="Connector catalog could not be loaded"
                  error={catalogQuery.error}
                />
              ) : null}
              {visibleCatalog.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Connector catalog table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Connector</th>
                        <th scope="col">Category</th>
                        <th scope="col">Auth</th>
                        <th scope="col">Capabilities</th>
                        <th scope="col">Mode</th>
                        <th scope="col">Documentation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleCatalog.map((connector) => (
                        <tr key={connector.key}>
                          <td>
                            <strong>{connector.name}</strong>
                            <div className="cell-subtle">{connector.description}</div>
                          </td>
                          <td>{labelFor(connector.category)}</td>
                          <td>{labelFor(connector.auth_type)}</td>
                          <td>{connector.capabilities.join(", ")}</td>
                          <td>
                            <StatusBadge tone={connector.simulated ? "warning" : "success"}>
                              {connector.simulated ? "Simulation" : "Live REST"}
                            </StatusBadge>
                            {connector.simulated ? (
                              <div className="cell-subtle">
                                {connector.simulated_record_count}{" "}
                                {connector.simulated_entity ?? "records"} (synthetic)
                              </div>
                            ) : null}
                          </td>
                          <td>
                            {connector.docs_url ? (
                              <a href={connector.docs_url} target="_blank" rel="noreferrer">
                                Provider docs
                              </a>
                            ) : (
                              "—"
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </Card>
        </>
      ) : null}
    </>
  );
}
