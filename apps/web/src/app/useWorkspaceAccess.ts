import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { fetchMyPermissions } from "../api/administration";
import { getDevIdentity } from "../api/devIdentity";
import { fetchOrganizations } from "../api/organizations";
import { useAuthSession } from "./useAuthSession";

export function useWorkspaceAccess() {
  const identity = getDevIdentity() ?? "";
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["workspace", "organizations", identity],
    queryFn: fetchOrganizations,
    retry: false,
  });
  const organizations = organizationsQuery.data ?? [];
  const currentOrganization =
    organizations.find((organization) => organization.id === selectedOrganizationId) ??
    organizations[0] ??
    null;
  const organizationId = currentOrganization?.id ?? "";
  const permissionsQuery = useQuery({
    queryKey: ["workspace", "permissions", organizationId, identity],
    queryFn: () => fetchMyPermissions(organizationId),
    enabled: Boolean(organizationId),
    retry: false,
  });
  const permissions = permissionsQuery.data ?? [];

  return {
    identity,
    session: sessionQuery.data ?? null,
    sessionQuery,
    organizations,
    organizationsQuery,
    currentOrganization,
    organizationId,
    setSelectedOrganizationId,
    permissions,
    permissionsQuery,
    can: (permission: string) => permissions.includes(permission),
    csrfToken: sessionQuery.data?.csrf_token ?? null,
  };
}
