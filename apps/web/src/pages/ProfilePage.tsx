import { Link } from "react-router-dom";

import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { Card } from "../components/Card";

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
  const sessionQuery = useAuthSession();
  const session = sessionQuery.data;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Account</p>
          <h1>Profile</h1>
          <p className="page-lede">
            Review the identity and session details for the signed-in account. Memberships and roles
            are managed under Administration.
          </p>
        </div>
      </header>

      {sessionQuery.isError && !session ? (
        <Alert tone="info" title="Sign in required">
          <p>
            <Link className="text-link" to="/login">
              Sign in
            </Link>{" "}
            to view your profile and session details.
          </p>
        </Alert>
      ) : null}

      {sessionQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading profile...
        </p>
      ) : null}

      {session ? (
        <Card aria-labelledby="profile-details-heading">
          <div className="card-header">
            <div>
              <h2 id="profile-details-heading" className="card-title">
                Signed-in identity
              </h2>
              <p className="card-description">
                This read-only view uses the active session cookie. Change your display name, email
                or role assignments through your identity provider or an organization administrator.
              </p>
            </div>
          </div>
          <div className="card-body">
            <dl className="detail-list">
              <div>
                <dt>Display name</dt>
                <dd>{session.user.display_name}</dd>
              </div>
              <div>
                <dt>Email</dt>
                <dd>{session.user.email}</dd>
              </div>
              <div>
                <dt>Identity subject</dt>
                <dd>{session.user.subject}</dd>
              </div>
              <div>
                <dt>Session started</dt>
                <dd>{formatTimestamp(session.created_at)}</dd>
              </div>
              <div>
                <dt>Last seen</dt>
                <dd>{formatTimestamp(session.last_seen_at)}</dd>
              </div>
              <div>
                <dt>Session expires</dt>
                <dd>{formatTimestamp(session.expires_at)}</dd>
              </div>
            </dl>
            <p>
              <Link className="text-link" to="/notifications">
                Open notifications
              </Link>{" "}
              or{" "}
              <Link className="text-link" to="/my-work">
                review your assigned work
              </Link>
              .
            </p>
          </div>
        </Card>
      ) : null}
    </>
  );
}
