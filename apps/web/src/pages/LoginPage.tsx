import { Link } from "react-router-dom";

import { authLoginUrl } from "../api/auth";
import { useAuthSession } from "../app/useAuthSession";
import { useLogout } from "../app/useLogout";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { useI18n } from "../i18n/useI18n";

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
  const { t } = useI18n();
  const sessionQuery = useAuthSession();
  const { logout, isPending, error } = useLogout();
  const session = sessionQuery.data;
  const expiresAt = session ? formatExpiresAt(session.expires_at) : null;
  const sessionCheckError = sessionQuery.isError && !sessionQuery.unauthenticated;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">{t("loginEyebrow")}</p>
          <h1>{t("loginTitle")}</h1>
          <p className="page-lede">{t("loginLede")}</p>
        </div>
        <span className="meta-chip">{t("loginMetaChip")}</span>
      </header>

      {sessionQuery.isPending ? (
        <Card className="login-card">
          <div className="card-body">
            <p className="loading-note" role="status">
              {t("loginChecking")}
            </p>
          </div>
        </Card>
      ) : null}

      {sessionCheckError ? (
        <div className="login-notice">
          <ApiErrorAlert
            title={t("loginCheckFailed")}
            error={sessionQuery.error}
            hint={t("loginCheckFailedHint")}
          />
        </div>
      ) : null}

      {sessionQuery.unauthenticated ? (
        <Card className="login-card" aria-labelledby="oidc-sign-in-heading">
          <div className="card-header">
            <div>
              <p className="card-kicker">{t("loginOrgAccount")}</p>
              <h2 id="oidc-sign-in-heading" className="card-title">
                {t("loginContinueWithIdp")}
              </h2>
              <p className="card-description">{t("loginIdpDescription")}</p>
            </div>
          </div>
          <div className="card-body login-card-body">
            <div>
              <a className="btn btn-primary btn-md" href={authLoginUrl()}>
                {t("loginSignInWithOidc")}
              </a>
            </div>
            <p className="field-hint">{t("loginNoTokens")}</p>
            <Alert tone="info" title={t("loginLocalDev")}>
              <p>
                {t("loginLocalDevOidc")} <code>AUTH_MODE=oidc</code>. {t("loginLocalDevInLocal")}{" "}
                <code>AUTH_MODE=dev</code>, {t("loginLocalDevChoose")}{" "}
                <Link className="text-link" to="/administration/memberships">
                  {t("loginAdministrationScreens")}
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
              <p className="card-kicker">{t("loginActiveSession")}</p>
              <h2 id="active-session-heading" className="card-title">
                {t("loginSignedIn")}
              </h2>
              <p className="card-description">
                {t("loginSignedInAsPrefix")} <strong>{session.user.display_name}</strong>.
              </p>
            </div>
          </div>
          <div className="card-body login-card-body">
            <dl className="status-list">
              <div>
                <dt>{t("loginEmail")}</dt>
                <dd>{session.user.email}</dd>
              </div>
              {expiresAt ? (
                <div>
                  <dt>{t("loginSessionExpires")}</dt>
                  <dd>
                    <time dateTime={session.expires_at}>{expiresAt}</time>
                  </dd>
                </div>
              ) : null}
            </dl>

            {error ? <ApiErrorAlert title={t("signOutFailed")} error={error} /> : null}

            <div className="form-actions">
              <Button
                variant="secondary"
                onClick={() => logout(session.csrf_token)}
                disabled={isPending || !session.csrf_token}
              >
                {isPending ? t("signingOut") : t("signOut")}
              </Button>
              <Link className="btn btn-primary btn-md" to="/administration/memberships">
                {t("loginOpenAdministration")}
              </Link>
            </div>
            <p className="field-hint">{t("loginSignOutHint")}</p>
          </div>
        </Card>
      ) : null}
    </>
  );
}
