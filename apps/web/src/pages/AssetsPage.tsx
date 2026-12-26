import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import {
  assetCriticalities,
  assetStatuses,
  assetTypes,
  createAsset,
  fetchAssets,
  updateAsset,
  type Asset,
  type AssetCriticality,
  type AssetInput,
  type AssetStatus,
  type AssetType,
} from "../api/assets";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

const pageSize = 25;

function labelFor(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function emptyInput(): AssetInput {
  return {
    asset_code: "",
    name: "",
    description: null,
    asset_type: "application",
    criticality: "medium",
    status: "active",
  };
}

export function AssetsPage() {
  const queryClient = useQueryClient();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [criticality, setCriticality] = useState<AssetCriticality | "">("");
  const [status, setStatus] = useState<AssetStatus | "">("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Asset | null>(null);
  const [form, setForm] = useState<AssetInput>(emptyInput);
  const canRead = access.can("asset.read");
  const canManage = access.can("asset.manage");

  const assetsQuery = useQuery({
    queryKey: [
      "assets",
      access.organizationId,
      access.identity,
      appliedSearch,
      criticality,
      status,
      page,
    ],
    queryFn: () =>
      fetchAssets(access.organizationId, {
        q: appliedSearch,
        criticality,
        status,
        page,
        page_size: pageSize,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const saveMutation = useMutation({
    mutationFn: (input: AssetInput) =>
      editing
        ? updateAsset(access.organizationId, editing.id, input, access.csrfToken)
        : createAsset(access.organizationId, input, access.csrfToken),
    onSuccess: async () => {
      setEditing(null);
      setForm(emptyInput());
      await queryClient.invalidateQueries({ queryKey: ["assets"] });
    },
  });

  const startEdit = (asset: Asset) => {
    setEditing(asset);
    setForm({
      asset_code: asset.asset_code,
      name: asset.name,
      description: asset.description,
      asset_type: asset.asset_type,
      criticality: asset.criticality,
      status: asset.status,
    });
    saveMutation.reset();
  };

  const cancelEdit = () => {
    setEditing(null);
    setForm(emptyInput());
    saveMutation.reset();
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form.asset_code.trim() || !form.name.trim()) {
      return;
    }
    saveMutation.mutate({
      ...form,
      asset_code: form.asset_code.trim().toUpperCase(),
      name: form.name.trim(),
      description: form.description?.trim() || null,
    });
  };

  const handleSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPage(1);
    setAppliedSearch(search.trim());
  };

  const data = assetsQuery.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Asset register</p>
          <h1>Assets</h1>
          <p className="page-lede">
            Track the assets in scope and link them to risks. Asset records stay inside the selected
            organization.
          </p>
        </div>
        <span className="meta-chip">Synthetic demo data</span>
      </header>

      <Alert tone="info" title="Synthetic demo data" className="mt-6">
        This local build uses synthetic records only. Asset changes are saved to the selected
        organization and recorded in the audit trail.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="assets-organization">Organization</label>
            <select
              id="assets-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setPage(1);
                cancelEdit();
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
            <label htmlFor="assets-criticality-filter">Criticality</label>
            <select
              id="assets-criticality-filter"
              className="select"
              value={criticality}
              onChange={(event) => {
                setPage(1);
                setCriticality(event.target.value as AssetCriticality | "");
              }}
            >
              <option value="">All criticalities</option>
              {assetCriticalities.map((value) => (
                <option key={value} value={value}>
                  {labelFor(value)}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="assets-status-filter">Status</label>
            <select
              id="assets-status-filter"
              className="select"
              value={status}
              onChange={(event) => {
                setPage(1);
                setStatus(event.target.value as AssetStatus | "");
              }}
            >
              <option value="">All statuses</option>
              {assetStatuses.map((value) => (
                <option key={value} value={value}>
                  {labelFor(value)}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>

      {access.permissionsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading asset permissions...
        </p>
      ) : null}
      {access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Asset permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : null}
      {access.permissionsQuery.isSuccess && !canRead ? (
        <Alert tone="danger" title="Asset access required">
          You need the asset.read permission to view this register.
        </Alert>
      ) : null}

      {canRead ? (
        <>
          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Find assets</h2>
                <p className="card-description">Search by asset code, name or description.</p>
              </div>
            </div>
            <div className="card-body">
              <form className="form-row" role="search" onSubmit={handleSearch}>
                <div className="field">
                  <label htmlFor={`${fieldId}-search`}>Search assets</label>
                  <input
                    id={`${fieldId}-search`}
                    className="input"
                    value={search}
                    maxLength={120}
                    placeholder="Asset code or name"
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </div>
                <div className="form-actions">
                  <Button type="submit" variant="secondary">
                    Search
                  </Button>
                </div>
              </form>
            </div>
          </Card>

          {canManage ? (
            <Card aria-labelledby={`${fieldId}-form-heading`}>
              <div className="card-header">
                <div>
                  <h2 id={`${fieldId}-form-heading`} className="card-title">
                    {editing ? `Edit asset ${editing.asset_code}` : "Add an asset"}
                  </h2>
                  <p className="card-description">
                    {editing
                      ? "Update the asset record. Changes are audited."
                      : "Register a new asset in the selected organization."}
                  </p>
                </div>
              </div>
              <div className="card-body">
                <form className="form-grid" aria-label="Asset details" onSubmit={handleSubmit}>
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-code`}>Asset code</label>
                      <input
                        id={`${fieldId}-code`}
                        className="input"
                        value={form.asset_code}
                        maxLength={64}
                        required
                        onChange={(event) => setForm({ ...form, asset_code: event.target.value })}
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-name`}>Name</label>
                      <input
                        id={`${fieldId}-name`}
                        className="input"
                        value={form.name}
                        maxLength={200}
                        required
                        onChange={(event) => setForm({ ...form, name: event.target.value })}
                      />
                    </div>
                  </div>
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-type`}>Type</label>
                      <select
                        id={`${fieldId}-type`}
                        className="select"
                        value={form.asset_type}
                        onChange={(event) =>
                          setForm({ ...form, asset_type: event.target.value as AssetType })
                        }
                      >
                        {assetTypes.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-criticality`}>Criticality</label>
                      <select
                        id={`${fieldId}-criticality`}
                        className="select"
                        value={form.criticality}
                        onChange={(event) =>
                          setForm({ ...form, criticality: event.target.value as AssetCriticality })
                        }
                      >
                        {assetCriticalities.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-status`}>Status</label>
                      <select
                        id={`${fieldId}-status`}
                        className="select"
                        value={form.status}
                        onChange={(event) =>
                          setForm({ ...form, status: event.target.value as AssetStatus })
                        }
                      >
                        {assetStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-description`}>Description</label>
                    <textarea
                      id={`${fieldId}-description`}
                      className="textarea"
                      value={form.description ?? ""}
                      maxLength={2000}
                      rows={3}
                      onChange={(event) =>
                        setForm({ ...form, description: event.target.value || null })
                      }
                    />
                  </div>
                  {saveMutation.isError ? (
                    <ApiErrorAlert title="Asset could not be saved" error={saveMutation.error} />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={saveMutation.isPending}>
                      {saveMutation.isPending
                        ? "Saving..."
                        : editing
                          ? "Save changes"
                          : "Create asset"}
                    </Button>
                    {editing ? (
                      <Button variant="secondary" onClick={cancelEdit}>
                        Cancel edit
                      </Button>
                    ) : null}
                  </div>
                </form>
              </div>
            </Card>
          ) : null}

          <Card aria-labelledby={`${fieldId}-list-heading`}>
            <div className="card-header">
              <div>
                <h2 id={`${fieldId}-list-heading`} className="card-title">
                  Asset register
                </h2>
                <p className="card-description">
                  {data ? `${data.total} asset(s) in this organization.` : "Loading assets..."}
                </p>
              </div>
            </div>
            <div className="card-body">
              {assetsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading assets...
                </p>
              ) : null}
              {assetsQuery.isError ? (
                <ApiErrorAlert title="Assets could not be loaded" error={assetsQuery.error} />
              ) : null}
              {assetsQuery.isSuccess && data && data.items.length === 0 ? (
                <p className="empty-state">No assets match the current filters.</p>
              ) : null}
              {assetsQuery.isSuccess && data && data.items.length > 0 ? (
                <>
                  <div className="table-wrap">
                    <table className="data-table">
                      <caption className="sr-only">Assets in the selected organization</caption>
                      <thead>
                        <tr>
                          <th scope="col">Code</th>
                          <th scope="col">Name</th>
                          <th scope="col">Type</th>
                          <th scope="col">Criticality</th>
                          <th scope="col">Status</th>
                          {canManage ? <th scope="col">Actions</th> : null}
                        </tr>
                      </thead>
                      <tbody>
                        {data.items.map((asset) => (
                          <tr key={asset.id}>
                            <td>{asset.asset_code}</td>
                            <td>{asset.name}</td>
                            <td>{labelFor(asset.asset_type)}</td>
                            <td>
                              <StatusBadge
                                tone={
                                  asset.criticality === "critical" || asset.criticality === "high"
                                    ? "warning"
                                    : asset.criticality === "medium"
                                      ? "info"
                                      : "success"
                                }
                              >
                                {labelFor(asset.criticality)}
                              </StatusBadge>
                            </td>
                            <td>
                              <StatusBadge tone={asset.status === "active" ? "success" : "neutral"}>
                                {labelFor(asset.status)}
                              </StatusBadge>
                            </td>
                            {canManage ? (
                              <td>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  aria-label={`Edit ${asset.asset_code}`}
                                  onClick={() => startEdit(asset)}
                                >
                                  Edit
                                </Button>
                              </td>
                            ) : null}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="form-actions">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={page <= 1}
                      onClick={() => setPage((value) => Math.max(1, value - 1))}
                    >
                      Previous page
                    </Button>
                    <span role="status">
                      Page {data.page} of {totalPages}
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={page >= totalPages}
                      onClick={() => setPage((value) => value + 1)}
                    >
                      Next page
                    </Button>
                  </div>
                </>
              ) : null}
            </div>
          </Card>
        </>
      ) : null}
    </>
  );
}
