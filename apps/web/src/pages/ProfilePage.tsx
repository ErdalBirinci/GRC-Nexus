import { Link } from "react-router-dom";

import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { Card } from "../components/Card";
import { useI18n } from "../i18n/useI18n";

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function ProfilePage() {
  const { t } = useI18n();
  const sessionQuery = useAuthSession();
  const session = sessionQuery.data;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">{t("profileEyebrow")}</p>
          <h1>{t("profileTitle")}</h1>
          <p className="page-lede">{t("profileLede")}</p>
        </div>
      </header>

      {sessionQuery.isError && !session ? (
        <Alert tone="info" title={t("profileSignInRequired")}>
          <p>
            <Link className="text-link" to="/login">
              {t("profileSignInPrompt")}
            </Link>
          </p>
        </Alert>
      ) : null}

      {sessionQuery.isPending ? (
        <p className="loading-note" role="status">
          {t("profileLoading")}
        </p>
      ) : null}

      {session ? (
        <Card aria-labelledby="profile-details-heading">
          <div className="card-header">
            <div>
              <h2 id="profile-details-heading" className="card-title">
                {t("profileSignedInIdentity")}
              </h2>
              <p className="card-description">{t("profileDescription")}</p>
            </div>
          </div>
          <div className="card-body">
            <dl className="detail-list">
              <div>
                <dt>{t("profileDisplayName")}</dt>
                <dd>{session.user.display_name}</dd>
              </div>
              <div>
                <dt>{t("profileEmail")}</dt>
                <dd>{session.user.email}</dd>
              </div>
              <div>
                <dt>{t("profileIdentitySubject")}</dt>
                <dd>{session.user.subject}</dd>
              </div>
              <div>
                <dt>{t("profileSessionStarted")}</dt>
                <dd>{formatTimestamp(session.created_at)}</dd>
              </div>
              <div>
                <dt>{t("profileLastSeen")}</dt>
                <dd>{formatTimestamp(session.last_seen_at)}</dd>
              </div>
              <div>
                <dt>{t("profileSessionExpires")}</dt>
                <dd>{formatTimestamp(session.expires_at)}</dd>
              </div>
            </dl>
            <p>
              <Link className="text-link" to="/notifications">
                {t("profileOpenNotifications")}
              </Link>{" "}
              {t("profileLinksOr")}{" "}
              <Link className="text-link" to="/my-work">
                {t("profileReviewWork")}
              </Link>
              .
            </p>
          </div>
        </Card>
      ) : null}
    </>
  );
}
