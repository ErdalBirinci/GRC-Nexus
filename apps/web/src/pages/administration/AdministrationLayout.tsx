import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";

import { useAuthSession } from "../../app/useAuthSession";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../../api/devIdentity";
import { fetchMyPermissions } from "../../api/administration";
import { fetchOrganizations } from "../../api/organizations";
import { Alert } from "../../components/Alert";
import { ApiErrorAlert } from "../../components/ApiErrorAlert";
import { Card } from "../../components/Card";

const adminTabs = [
  { to: "memberships", label: "Memberships" },
  { to: "invitations", label: "Invitations" },
  { to: "failed-addresses", label: "Failed addresses" },
  { to: "roles", label: "Roles" },
  { to: "audit-events", label: "Audit events" },
] as const;

export function AdministrationLayout() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["admin", "organizations", identity],
    queryFn: fetchOrganizations,
    retry: false,
  });

  const organizations = organizationsQuery.data ?? [];
  const currentOrganization =
    organizations.find((organization) => organization.id === selectedOrganizationId) ??
    organizations[0] ??
    null;
  const permissionsQuery = useQuery({
    queryKey: ["admin", "my-permissions", currentOrganization?.id],
    queryFn: () => fetchMyPermissions(currentOrganization?.id ?? ""),
    enabled: currentOrganization !== null,
    retry: false,
  });
  const session = sessionQuery.data;
  const unauthenticated = sessionQuery.unauthenticated;

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    void queryClient.invalidateQueries({ queryKey: ["admin"] });
  };

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 1 · Administration</p>
          <h1>Tenant administration</h1>
          <p className="page-lede">
            Review memberships, invite users, manage roles and inspect tenant audit events. Access
            follows your active organization membership and permissions.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="admin-organization">Organization</label>
            <select
              id="admin-organization"
              className="select"
              value={currentOrganization?.id ?? ""}
              disabled={organizations.length === 0}
              onChange={(event) => setSelectedOrganizationId(event.target.value)}
            >
              {organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>

          {session ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="admin-session-user">
                Signed in as <strong>{session.user.display_name}</strong>
              </p>
              <p className="field-hint">
                {session.user.email}. Session data uses an HttpOnly cookie; unsafe actions send the
                session CSRF token.
              </p>
            </div>
          ) : sessionQuery.isPending ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="field-hint" role="status">
                Checking sign-in state...
              </p>
            </div>
          ) : (
            <div className="field">
              <label htmlFor="dev-identity">Development identity</label>
              <select
                id="dev-identity"
                className="select"
                value={identity}
                onChange={(event) => handleIdentityChange(event.target.value)}
              >
                <option value="">Not set</option>
                {devIdentityOptions.map((subject) => (
                  <option key={subject} value={subject}>
                    {subject}
                  </option>
                ))}
              </select>
              <p className="field-hint">
                Local and test only. Chooses a seeded subject for AUTH_MODE=dev. Ignored in OIDC
                mode.
              </p>
              {unauthenticated ? (
                <p className="field-hint">
                  No OIDC session is active.{" "}
                  <Link className="text-link" to="/login">
                    Sign in through OIDC
                  </Link>
                  , or choose a local development identity when the API runs in dev mode.
                </p>
              ) : null}
            </div>
          )}
        </div>
      </Card>

      {organizationsQuery.isPending ? (
        <div className="admin-section">
          <p className="loading-note" role="status">
            Loading organizations...
          </p>
        </div>
      ) : null}

      {organizationsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert
            title="Organization access failed"
            error={organizationsQuery.error}
            hint="Sign in through OIDC, or choose a local development identity when the API runs in dev mode."
          />
        </div>
      ) : null}

      {organizationsQuery.isSuccess && organizations.length === 0 ? (
        <div className="admin-section">
          <Alert tone="info" title="No active organizations">
            Your account has no active organization memberships. Ask an organization administrator
            for access.
          </Alert>
        </div>
      ) : null}

      {currentOrganization ? (
        <>
          <nav className="admin-tabs" aria-label="Administration sections">
            {adminTabs.map((tab) => (
              <NavLink
                key={tab.to}
                to={`/administration/${tab.to}`}
                className={({ isActive }) => `admin-tab${isActive ? " is-active" : ""}`}
              >
                {tab.label}
              </NavLink>
            ))}
          </nav>
          <Outlet
            key={currentOrganization.id}
            context={{
              organizationId: currentOrganization.id,
              csrfToken: session?.csrf_token ?? null,
              permissions: permissionsQuery.data ?? null,
            }}
          />
        </>
      ) : null}
    </>
  );
}
