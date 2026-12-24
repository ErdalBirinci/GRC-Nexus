import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { startInvitationLogin } from "../api/auth";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { redirectToPath, safeAuthorizationUrl } from "../lib/redirect";

function tokenFromHash(hash: string): string {
  const params = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
  return (params.get("token") ?? "").trim();
}

export function AcceptInvitationPage() {
  const location = useLocation();
  const [token] = useState(() => tokenFromHash(location.hash));
  const sessionQuery = useAuthSession();
  const session = sessionQuery.data;
  const [invalidRedirect, setInvalidRedirect] = useState(false);

  useEffect(() => {
    if (window.location.hash) {
      window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);
    }
  }, []);

  const loginMutation = useMutation({
    mutationFn: (invitationToken: string) => startInvitationLogin(invitationToken),
    onSuccess: (authorizationUrl) => {
      const safeUrl = safeAuthorizationUrl(authorizationUrl);
      if (!safeUrl) {
        setInvalidRedirect(true);
        return;
      }
      setInvalidRedirect(false);
      redirectToPath(safeUrl);
    },
  });

  const tokenMissing = token.length < 16;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 1 · Invitation</p>
          <h1>Accept invitation</h1>
          <p className="page-lede">
            Sign in with the identity provider account that matches the invited email address.
            Acceptance creates your organization membership with the invited role.
          </p>
        </div>
        <span className="meta-chip">Single-use link</span>
      </header>

      {session ? (
        <div className="login-notice">
          <Alert tone="info" title="Active session">
            <p>
              You are signed in as <strong>{session.user.email}</strong>. Accepting an invitation
              signs in with the invited identity provider account. If this is not that account, sign
              out before you continue.
            </p>
            <Link className="text-link" to="/login">
              Account and sign out
            </Link>
          </Alert>
        </div>
      ) : null}

      {tokenMissing ? (
        <Alert tone="danger" title="Invitation link is incomplete">
          <p>Open the full invitation link from your organization administrator.</p>
        </Alert>
      ) : (
        <Card className="login-card" aria-labelledby="accept-invitation-heading">
          <div className="card-header">
            <div>
              <p className="card-kicker">Organization invitation</p>
              <h2 id="accept-invitation-heading" className="card-title">
                Continue with your identity provider
              </h2>
              <p className="card-description">
                Your email address must be verified by the identity provider and match the
                invitation. The invitation token is sent only for this sign-in and is not stored in
                browser storage.
              </p>
            </div>
          </div>
          <div className="card-body login-card-body">
            {invalidRedirect ? (
              <Alert tone="danger" title="Sign-in could not be started">
                <p>The identity provider returned an invalid authorization URL.</p>
              </Alert>
            ) : null}
            {loginMutation.isError ? (
              <ApiErrorAlert
                title="Sign-in could not be started"
                error={loginMutation.error}
                hint="Confirm that the API is running with OIDC configured, then try again."
              />
            ) : null}
            <div>
              <Button
                onClick={() => {
                  setInvalidRedirect(false);
                  loginMutation.mutate(token);
                }}
                disabled={loginMutation.isPending}
              >
                {loginMutation.isPending ? "Starting sign-in..." : "Continue with OIDC"}
              </Button>
            </div>
            <Alert tone="info" title="Local development">
              <p>
                Invitation acceptance requires OIDC sign-in. The local <code>AUTH_MODE=dev</code>{" "}
                identity selector cannot accept invitations.
              </p>
            </Alert>
          </div>
        </Card>
      )}
    </>
  );
}
