import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useId, useState, type FormEvent } from "react";

import {
  createRole,
  fetchPermissions,
  fetchRoles,
  updateRole,
  type Permission,
  type Role,
  type RoleInput,
} from "../../api/administration";
import { ApiErrorAlert } from "../../components/ApiErrorAlert";
import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import { useAdminContext } from "./AdminContext";

interface RoleFormProps {
  permissions: Permission[];
  initialRole?: Role;
  formLabel: string;
  submitLabel: string;
  pendingLabel: string;
  isPending: boolean;
  error: unknown;
  errorTitle: string;
  onSubmit: (input: RoleInput) => void;
  onCancel?: () => void;
}

function RoleForm({
  permissions,
  initialRole,
  formLabel,
  submitLabel,
  pendingLabel,
  isPending,
  error,
  errorTitle,
  onSubmit,
  onCancel,
}: RoleFormProps) {
  const fieldId = useId();
  const [name, setName] = useState(initialRole?.name ?? "");
  const [description, setDescription] = useState(initialRole?.description ?? "");
  const [selectedCodes, setSelectedCodes] = useState<string[]>(
    () => initialRole?.permissions ?? [],
  );

  const togglePermission = (code: string, checked: boolean) => {
    setSelectedCodes((current) =>
      checked ? [...current, code] : current.filter((value) => value !== code),
    );
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) {
      return;
    }
    onSubmit({
      name: trimmedName,
      description: description.trim() ? description.trim() : null,
      permission_codes: selectedCodes,
    });
  };

  return (
    <form className="form-grid" aria-label={formLabel} onSubmit={handleSubmit}>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-name`}>Role name</label>
          <input
            id={`${fieldId}-name`}
            className="input"
            value={name}
            maxLength={100}
            required
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-description`}>Description</label>
          <input
            id={`${fieldId}-description`}
            className="input"
            value={description}
            maxLength={500}
            onChange={(event) => setDescription(event.target.value)}
          />
        </div>
      </div>

      <fieldset className="fieldset-reset">
        <legend>Permissions</legend>
        <div className="checkbox-grid">
          {permissions.map((permission) => (
            <label key={permission.code} className="checkbox-item">
              <input
                type="checkbox"
                checked={selectedCodes.includes(permission.code)}
                onChange={(event) => togglePermission(permission.code, event.target.checked)}
              />
              <span>
                <code>{permission.code}</code>
                <span className="checkbox-description">{permission.description}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {error ? <ApiErrorAlert title={errorTitle} error={error} /> : null}

      <div className="form-actions">
        <Button type="submit" size="sm" disabled={isPending || !name.trim()}>
          {isPending ? pendingLabel : submitLabel}
        </Button>
        {onCancel ? (
          <Button variant="secondary" size="sm" disabled={isPending} onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
      </div>
    </form>
  );
}

export function RolesPage() {
  const { organizationId, csrfToken } = useAdminContext();
  const queryClient = useQueryClient();
  const [editingRoleId, setEditingRoleId] = useState<string | null>(null);
  const [createFormKey, setCreateFormKey] = useState(0);

  const catalogQuery = useQuery({
    queryKey: ["admin", "roles-permissions", organizationId],
    queryFn: async () => {
      const [roles, permissions] = await Promise.all([
        fetchRoles(organizationId),
        fetchPermissions(organizationId),
      ]);
      return { roles, permissions };
    },
    retry: false,
  });

  const invalidateRoleData = () => {
    void queryClient.invalidateQueries({
      queryKey: ["admin", "roles-permissions", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "roles", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "audit", organizationId],
    });
  };

  const createMutation = useMutation({
    mutationFn: (payload: RoleInput) => createRole(organizationId, payload, csrfToken),
    onSuccess: () => {
      setCreateFormKey((key) => key + 1);
      invalidateRoleData();
    },
  });

  const updateMutation = useMutation({
    mutationFn: (variables: { roleId: string; payload: RoleInput }) =>
      updateRole(organizationId, variables.roleId, variables.payload, csrfToken),
    onSuccess: (_data, variables) => {
      setEditingRoleId(null);
      document.getElementById(`edit-role-${variables.roleId}`)?.focus();
      invalidateRoleData();
    },
  });

  const closeRoleEditor = (roleId: string) => {
    setEditingRoleId(null);
    updateMutation.reset();
    document.getElementById(`edit-role-${roleId}`)?.focus();
  };

  const toggleRoleEditor = (roleId: string) => {
    if (editingRoleId === roleId) {
      closeRoleEditor(roleId);
      return;
    }
    updateMutation.reset();
    setEditingRoleId(roleId);
  };

  const roles = catalogQuery.data?.roles ?? [];
  const permissions = catalogQuery.data?.permissions ?? [];

  return (
    <section className="admin-section" aria-labelledby="roles-heading">
      <div className="admin-section-header">
        <div>
          <h2 id="roles-heading">Roles</h2>
          <p>Create tenant roles and control the permissions each role grants.</p>
        </div>
      </div>

      {catalogQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading roles and permissions...
        </p>
      ) : null}

      {catalogQuery.isError ? (
        <ApiErrorAlert
          title="Roles could not be loaded"
          error={catalogQuery.error}
          hint="This screen needs the role.read permission."
        />
      ) : null}

      {catalogQuery.isSuccess ? (
        <>
          <Card aria-labelledby="create-role-heading">
            <div className="card-header">
              <div>
                <p className="card-kicker">New role</p>
                <h3 id="create-role-heading" className="card-title">
                  Create a role
                </h3>
                <p className="card-description">
                  Pick only the permissions this role needs. You cannot grant permissions you do not
                  possess.
                </p>
              </div>
            </div>
            <div className="card-body">
              <RoleForm
                key={createFormKey}
                permissions={permissions}
                formLabel="Create a role"
                submitLabel="Create role"
                pendingLabel="Creating..."
                isPending={createMutation.isPending}
                error={createMutation.isError ? createMutation.error : null}
                errorTitle="Role could not be created"
                onSubmit={(input) => createMutation.mutate(input)}
              />
            </div>
          </Card>

          {roles.length === 0 ? (
            <p className="empty-state">No roles exist in this organization.</p>
          ) : (
            <div className="table-wrap" role="region" aria-label="Roles table" tabIndex={0}>
              <table className="data-table">
                <caption className="sr-only">Organization roles</caption>
                <thead>
                  <tr>
                    <th scope="col">Role</th>
                    <th scope="col">Scope</th>
                    <th scope="col">Permissions</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {roles.map((role) => {
                    const isEditing = editingRoleId === role.id;
                    const editorId = `role-editor-${role.id}`;
                    return (
                      <Fragment key={role.id}>
                        <tr>
                          <td>
                            <p className="cell-primary">{role.name}</p>
                            <p className="cell-subtle">{role.description || "No description"}</p>
                          </td>
                          <td>
                            <span className="role-badge">{role.scope_type}</span>
                          </td>
                          <td>
                            {role.permissions.length > 0 ? (
                              <ul className="role-badges">
                                {role.permissions.map((code) => (
                                  <li key={code} className="code-chip">
                                    {code}
                                  </li>
                                ))}
                              </ul>
                            ) : (
                              <span className="cell-subtle">No permissions</span>
                            )}
                          </td>
                          <td>
                            <Button
                              id={`edit-role-${role.id}`}
                              variant="secondary"
                              size="sm"
                              aria-expanded={isEditing}
                              aria-controls={editorId}
                              aria-label={
                                isEditing
                                  ? `Close editor for ${role.name}`
                                  : `Edit role ${role.name}`
                              }
                              onClick={() => toggleRoleEditor(role.id)}
                            >
                              {isEditing ? "Close" : "Edit"}
                            </Button>
                          </td>
                        </tr>
                        {isEditing ? (
                          <tr className="detail-row" id={editorId}>
                            <td colSpan={4}>
                              <div className="role-editor">
                                <RoleForm
                                  permissions={permissions}
                                  initialRole={role}
                                  formLabel={`Edit role ${role.name}`}
                                  submitLabel="Save changes"
                                  pendingLabel="Saving..."
                                  isPending={updateMutation.isPending}
                                  error={updateMutation.isError ? updateMutation.error : null}
                                  errorTitle="Role could not be updated"
                                  onSubmit={(input) =>
                                    updateMutation.mutate({
                                      roleId: role.id,
                                      payload: input,
                                    })
                                  }
                                  onCancel={() => closeRoleEditor(role.id)}
                                />
                              </div>
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
