import { Link } from "react-router-dom";

import { authLoginUrl } from "../api/auth";
import { useAuthSession } from "../app/useAuthSession";
import { useLogout } from "../app/useLogout";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";

const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

function formatExpiresAt(value: string): string | null {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return dateTimeFormatter.format(date);
}

export function LoginPage() {
  const sessionQuery = useAuthSession();
  const { logout, isPending, error } = useLogout();
  const session = sessionQuery.data;
  const expiresAt = session ? formatExpiresAt(session.expires_at) : null;
  const sessionCheckError = sessionQuery.isError && !sessionQuery.unauthenticated;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 1 · Account</p>
          <h1>Sign in</h1>
          <p className="page-lede">
            Use your organization account to open a secure GRC Nexus session. Access follows your
            organization membership and permissions.
          </p>
        </div>
        <span className="meta-chip">OIDC with PKCE</span>
      </header>

      {sessionQuery.isPending ? (
        <Card className="login-card">
          <div className="card-body">
            <p className="loading-note" role="status">
              Checking sign-in state...
            </p>
          </div>
        </Card>
      ) : null}

      {sessionCheckError ? (
        <div className="login-notice">
          <ApiErrorAlert
            title="Sign-in state could not be checked"
            error={sessionQuery.error}
            hint="Confirm that the API is running, then reload this page."
          />
        </div>
      ) : null}

      {sessionQuery.unauthenticated ? (
        <Card className="login-card" aria-labelledby="oidc-sign-in-heading">
          <div className="card-header">
            <div>
              <p className="card-kicker">Organization account</p>
              <h2 id="oidc-sign-in-heading" className="card-title">
                Continue with your identity provider
              </h2>
              <p className="card-description">
                You will go to your organization&apos;s OIDC provider, then return to GRC Nexus with
                a secure session cookie.
              </p>
            </div>
          </div>
          <div className="card-body login-card-body">
            <div>
              <a className="btn btn-primary btn-md" href={authLoginUrl()}>
                Sign in with OIDC
              </a>
            </div>
            <p className="field-hint">
              GRC Nexus does not store access or refresh tokens in the browser.
            </p>
            <Alert tone="info" title="Local development">
              <p>
                OIDC sign-in works only when the API runs with <code>AUTH_MODE=oidc</code>. In local{" "}
                <code>AUTH_MODE=dev</code>, choose a Development identity on the{" "}
                <Link className="text-link" to="/administration/memberships">
                  administration screens
                </Link>
                .
              </p>
            </Alert>
          </div>
        </Card>
      ) : null}

      {session ? (
        <Card className="login-card" aria-labelledby="active-session-heading">
          <div className="card-header">
            <div>
              <p className="card-kicker">Active session</p>
              <h2 id="active-session-heading" className="card-title">
                Signed in
              </h2>
              <p className="card-description">
                You are signed in as <strong>{session.user.display_name}</strong>.
              </p>
            </div>
          </div>
          <div className="card-body login-card-body">
            <dl className="status-list">
              <div>
                <dt>Email</dt>
                <dd>{session.user.email}</dd>
              </div>
              {expiresAt ? (
                <div>
                  <dt>Session expires</dt>
                  <dd>
                    <time dateTime={session.expires_at}>{expiresAt}</time>
                  </dd>
                </div>
              ) : null}
            </dl>

            {error ? <ApiErrorAlert title="Sign out failed" error={error} /> : null}

            <div className="form-actions">
              <Button
                variant="secondary"
                onClick={() => logout(session.csrf_token)}
                disabled={isPending || !session.csrf_token}
              >
                {isPending ? "Signing out..." : "Sign out"}
              </Button>
              <Link className="btn btn-primary btn-md" to="/administration/memberships">
                Open administration
              </Link>
            </div>
            <p className="field-hint">
              Sign out ends this server session and clears the session cookie. Login and logout
              actions are recorded in platform audit events.
            </p>
          </div>
        </Card>
      ) : null}
    </>
  );
}
