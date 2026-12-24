import { useQuery } from "@tanstack/react-query";

import { ApiError } from "../api/client";
import { fetchHealthSummary } from "../api/health";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

const phaseZeroScope = [
  "FastAPI foundation with typed health endpoints",
  "PostgreSQL connection and an Alembic migration baseline",
  "Structured JSON logs with request IDs",
  "React application shell with light and dark themes",
  "Idempotent synthetic seed mechanism",
] as const;

const deliveryPlan = [
  { phase: "Phase 0", name: "Foundation", current: true },
  { phase: "Phase 1", name: "Tenancy, identity and access", current: false },
  { phase: "Phase 2", name: "Controls and assessments", current: false },
  { phase: "Phase 3", name: "Risk management", current: false },
  { phase: "Phase 4", name: "Evidence and documents", current: false },
  { phase: "Phase 5", name: "Audits, findings and actions", current: false },
  { phase: "Phase 6", name: "Dashboard and reports", current: false },
] as const;

function CheckIcon() {
  return (
    <svg
      className="scope-check"
      width="16"
      height="16"
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="m4.5 10.5 3.5 3.5 7.5-8" />
    </svg>
  );
}

function formatCheckedAt(timestamp: number): string {
  if (!timestamp) {
    return "Just now";
  }
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(timestamp));
}

function HealthLoading() {
  return (
    <div className="health-loading" role="status" aria-live="polite">
      <div className="skeleton-lines" aria-hidden="true">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-line" />
        <div className="skeleton skeleton-line skeleton-line-short" />
      </div>
      <span className="sr-only">Checking API and database...</span>
    </div>
  );
}

export function OverviewPage() {
  const healthQuery = useQuery({
    queryKey: ["health", "summary"],
    queryFn: fetchHealthSummary,
  });

  const { data, error, isError, isFetching, isPending, refetch, dataUpdatedAt } = healthQuery;
  const databaseAvailable = data?.database === "ok";
  const errorMessage =
    error instanceof ApiError ? error.message : "The health check could not be completed.";
  const errorRequestId = error instanceof ApiError ? error.requestId : null;
  const checking = isFetching || isPending;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 0 · Foundation</p>
          <h1>Platform foundation status</h1>
          <p className="page-lede">
            This build checks the API, the database connection and the operational baseline. GRC
            workflows arrive in later phases.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Alert tone="info" title="Development foundation" className="mt-6">
        No business records exist yet. Later phases use synthetic demo data only. Do not use this
        build for real company data.
      </Alert>

      <div className="overview-grid">
        <Card aria-labelledby="health-heading">
          <div className="card-header">
            <div>
              <p className="card-kicker">Operational checks</p>
              <h2 id="health-heading" className="card-title">
                Platform health
              </h2>
              <p className="card-description">
                Live results from the API liveness and readiness endpoints.
              </p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void refetch()}
              disabled={checking}
            >
              {checking ? "Checking..." : "Check again"}
            </Button>
          </div>

          <div className="card-body">
            {isPending ? <HealthLoading /> : null}

            {isError ? (
              <Alert tone="danger" title="Health check failed">
                <p>{errorMessage}</p>
                {errorRequestId ? (
                  <p className="request-id">
                    Request ID: <code>{errorRequestId}</code>
                  </p>
                ) : null}
                <p className="alert-hint">
                  Confirm that the API is running, then choose Check again.
                </p>
              </Alert>
            ) : null}

            {data && !isError ? (
              <div aria-live="polite">
                <div className="health-summary">
                  <StatusBadge tone={databaseAvailable ? "success" : "warning"}>
                    {databaseAvailable ? "Ready" : "Degraded"}
                  </StatusBadge>
                  <h3>
                    {databaseAvailable
                      ? "API and database are available."
                      : "API is online. Database is unavailable."}
                  </h3>
                </div>
                <p className="health-note">
                  {databaseAvailable
                    ? "Readiness checks pass. The foundation can serve API requests."
                    : "Readiness checks fail until PostgreSQL recovers. No business data is affected in Phase 0."}
                </p>

                <dl className="status-list">
                  <div>
                    <dt>API service</dt>
                    <dd>
                      <StatusBadge tone="success">Online</StatusBadge>
                      <span>{data.api.service}</span>
                    </dd>
                  </div>
                  <div>
                    <dt>Database</dt>
                    <dd>
                      <StatusBadge tone={databaseAvailable ? "success" : "warning"}>
                        {databaseAvailable ? "Available" : "Unavailable"}
                      </StatusBadge>
                    </dd>
                  </div>
                  <div>
                    <dt>API version</dt>
                    <dd>
                      <code className="version-code">{data.api.version}</code>
                    </dd>
                  </div>
                  <div>
                    <dt>Last checked</dt>
                    <dd>
                      <time dateTime={new Date(dataUpdatedAt).toISOString()}>
                        {formatCheckedAt(dataUpdatedAt)}
                      </time>
                    </dd>
                  </div>
                </dl>
              </div>
            ) : null}
          </div>
        </Card>

        <div className="stack">
          <Card aria-labelledby="scope-heading">
            <div className="card-header">
              <div>
                <p className="card-kicker">Delivered now</p>
                <h2 id="scope-heading" className="card-title">
                  Phase 0 scope
                </h2>
              </div>
            </div>
            <div className="card-body">
              <ul className="scope-list">
                {phaseZeroScope.map((item) => (
                  <li key={item}>
                    <CheckIcon />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </Card>

          <Card aria-labelledby="plan-heading">
            <div className="card-header">
              <div>
                <p className="card-kicker">Roadmap</p>
                <h2 id="plan-heading" className="card-title">
                  Delivery plan
                </h2>
              </div>
            </div>
            <div className="card-body">
              <ol className="roadmap-list">
                {deliveryPlan.map((item) => (
                  <li key={item.phase} className="roadmap-item">
                    <div>
                      <p className="roadmap-name">{item.name}</p>
                      <p className="roadmap-phase">{item.phase}</p>
                    </div>
                    <StatusBadge tone={item.current ? "info" : "neutral"}>
                      {item.current ? "Current" : "Planned"}
                    </StatusBadge>
                  </li>
                ))}
              </ol>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
