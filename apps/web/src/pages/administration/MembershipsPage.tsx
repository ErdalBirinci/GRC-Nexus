import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState } from "react";

import {
  fetchMemberships,
  fetchRoles,
  updateMembershipRoles,
  updateMembershipStatus,
  type Membership,
  type MembershipStatus,
  type Role,
} from "../../api/administration";
import { ApiErrorAlert } from "../../components/ApiErrorAlert";
import { Button } from "../../components/Button";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminContext } from "./AdminContext";

interface RoleEditorProps {
  membership: Membership;
  roles: Role[];
  rolesLoading: boolean;
  rolesError: unknown;
  isSaving: boolean;
  onCancel: () => void;
  onSave: (roleIds: string[]) => void;
}

function RoleEditor({
  membership,
  roles,
  rolesLoading,
  rolesError,
  isSaving,
  onCancel,
  onSave,
}: RoleEditorProps) {
  const [selectedRoleIds, setSelectedRoleIds] = useState<string[]>(() =>
    membership.roles.map((role) => role.id),
  );

  const toggleRole = (roleId: string, checked: boolean) => {
    setSelectedRoleIds((current) =>
      checked ? [...current, roleId] : current.filter((id) => id !== roleId),
    );
  };

  return (
    <td colSpan={4}>
      <div className="role-editor">
        {rolesLoading ? (
          <p role="status" className="loading-note">
            Loading roles...
          </p>
        ) : null}
        {rolesError ? (
          <ApiErrorAlert
            title="Roles could not be loaded"
            error={rolesError}
            hint="Changing roles needs the role.read and role.manage permissions."
          />
        ) : null}
        {!rolesLoading && !rolesError ? (
          <fieldset className="fieldset-reset">
            <legend>Roles for {membership.display_name}</legend>
            {roles.length > 0 ? (
              <div className="checkbox-grid">
                {roles.map((role) => (
                  <label key={role.id} className="checkbox-item">
                    <input
                      type="checkbox"
                      checked={selectedRoleIds.includes(role.id)}
                      disabled={isSaving}
                      onChange={(event) => toggleRole(role.id, event.target.checked)}
                    />
                    <span>{role.name}</span>
                  </label>
                ))}
              </div>
            ) : (
              <p className="empty-state">No roles exist in this organization.</p>
            )}
          </fieldset>
        ) : null}
        <div className="form-actions">
          {!rolesLoading && !rolesError ? (
            <Button size="sm" disabled={isSaving} onClick={() => onSave(selectedRoleIds)}>
              {isSaving ? "Saving..." : "Save roles"}
            </Button>
          ) : null}
          <Button variant="secondary" size="sm" disabled={isSaving} onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </div>
    </td>
  );
}

export function MembershipsPage() {
  const { organizationId, csrfToken } = useAdminContext();
  const queryClient = useQueryClient();
  const [editingMembershipId, setEditingMembershipId] = useState<string | null>(null);

  const membershipsQuery = useQuery({
    queryKey: ["admin", "memberships", organizationId],
    queryFn: () => fetchMemberships(organizationId),
    retry: false,
  });
  const rolesQuery = useQuery({
    queryKey: ["admin", "roles", organizationId],
    queryFn: () => fetchRoles(organizationId),
    enabled: editingMembershipId !== null,
    retry: false,
  });

  const invalidateMembershipData = () => {
    void queryClient.invalidateQueries({
      queryKey: ["admin", "memberships", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "audit", organizationId],
    });
  };

  const statusMutation = useMutation({
    mutationFn: (variables: { membershipId: string; status: MembershipStatus }) =>
      updateMembershipStatus(organizationId, variables.membershipId, variables.status, csrfToken),
    onSuccess: invalidateMembershipData,
  });

  const rolesMutation = useMutation({
    mutationFn: (variables: { membershipId: string; roleIds: string[] }) =>
      updateMembershipRoles(organizationId, variables.membershipId, variables.roleIds, csrfToken),
    onSuccess: (_data, variables) => {
      setEditingMembershipId(null);
      document.getElementById(`edit-roles-${variables.membershipId}`)?.focus();
      invalidateMembershipData();
    },
  });

  const closeRoleEditor = (membershipId: string) => {
    setEditingMembershipId(null);
    rolesMutation.reset();
    document.getElementById(`edit-roles-${membershipId}`)?.focus();
  };

  const toggleRoleEditor = (membershipId: string) => {
    if (editingMembershipId === membershipId) {
      closeRoleEditor(membershipId);
      return;
    }
    rolesMutation.reset();
    setEditingMembershipId(membershipId);
  };

  const memberships = membershipsQuery.data ?? [];

  return (
    <section className="admin-section" aria-labelledby="memberships-heading">
      <div className="admin-section-header">
        <div>
          <h2 id="memberships-heading">Memberships</h2>
          <p>Review organization members, suspend or reactivate access, and assign roles.</p>
        </div>
      </div>

      {membershipsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading memberships...
        </p>
      ) : null}

      {membershipsQuery.isError ? (
        <ApiErrorAlert
          title="Memberships could not be loaded"
          error={membershipsQuery.error}
          hint="This screen needs the user.read permission."
        />
      ) : null}

      {statusMutation.isError ? (
        <ApiErrorAlert title="Membership status was not changed" error={statusMutation.error} />
      ) : null}

      {rolesMutation.isError ? (
        <ApiErrorAlert title="Membership roles were not changed" error={rolesMutation.error} />
      ) : null}

      {membershipsQuery.isSuccess && memberships.length === 0 ? (
        <p className="empty-state">No memberships were returned for this organization.</p>
      ) : null}

      {membershipsQuery.isSuccess && memberships.length > 0 ? (
        <div className="table-wrap" role="region" aria-label="Memberships table" tabIndex={0}>
          <table className="data-table">
            <caption className="sr-only">Organization memberships</caption>
            <thead>
              <tr>
                <th scope="col">Member</th>
                <th scope="col">Status</th>
                <th scope="col">Roles</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {memberships.map((membership) => {
                const statusPending =
                  statusMutation.isPending &&
                  statusMutation.variables?.membershipId === membership.id;
                const nextStatus: MembershipStatus =
                  membership.status === "active" ? "suspended" : "active";
                const isEditing = editingMembershipId === membership.id;
                const actionLabel = membership.status === "active" ? "Suspend" : "Reactivate";
                const editorId = `roles-editor-${membership.id}`;

                return (
                  <Fragment key={membership.id}>
                    <tr>
                      <td>
                        <p className="cell-primary">{membership.display_name}</p>
                        <p className="cell-subtle">{membership.email}</p>
                        {membership.user_status !== "active" ? (
                          <div className="cell-badges">
                            <StatusBadge tone="warning">User disabled</StatusBadge>
                          </div>
                        ) : null}
                      </td>
                      <td>
                        <StatusBadge tone={membership.status === "active" ? "success" : "warning"}>
                          {membership.status === "active" ? "Active" : "Suspended"}
                        </StatusBadge>
                      </td>
                      <td>
                        {membership.roles.length > 0 ? (
                          <ul className="role-badges">
                            {membership.roles.map((role) => (
                              <li key={role.id} className="role-badge">
                                {role.name}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <span className="cell-subtle">No roles</span>
                        )}
                      </td>
                      <td>
                        <div className="table-actions">
                          <Button
                            variant="secondary"
                            size="sm"
                            aria-label={`${actionLabel} ${membership.display_name}`}
                            disabled={statusPending}
                            onClick={() =>
                              statusMutation.mutate({
                                membershipId: membership.id,
                                status: nextStatus,
                              })
                            }
                          >
                            {statusPending ? "Saving..." : actionLabel}
                          </Button>
                          <Button
                            id={`edit-roles-${membership.id}`}
                            variant="secondary"
                            size="sm"
                            aria-expanded={isEditing}
                            aria-controls={editorId}
                            aria-label={
                              isEditing
                                ? `Close roles for ${membership.display_name}`
                                : `Edit roles for ${membership.display_name}`
                            }
                            onClick={() => toggleRoleEditor(membership.id)}
                          >
                            {isEditing ? "Close roles" : "Edit roles"}
                          </Button>
                        </div>
                      </td>
                    </tr>
                    {isEditing ? (
                      <tr className="detail-row" id={editorId}>
                        <RoleEditor
                          key={membership.id}
                          membership={membership}
                          roles={rolesQuery.data ?? []}
                          rolesLoading={rolesQuery.isPending}
                          rolesError={rolesQuery.isError ? rolesQuery.error : null}
                          isSaving={
                            rolesMutation.isPending &&
                            rolesMutation.variables?.membershipId === membership.id
                          }
                          onCancel={() => closeRoleEditor(membership.id)}
                          onSave={(roleIds) =>
                            rolesMutation.mutate({ membershipId: membership.id, roleIds })
                          }
                        />
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
