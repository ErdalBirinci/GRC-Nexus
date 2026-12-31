import { useQuery } from "@tanstack/react-query";

import { ApiError } from "../api/client";
import { fetchHealthSummary } from "../api/health";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";
import type { MessageKey } from "../i18n/messages";
import { useI18n } from "../i18n/useI18n";

const deliveredScope = [
  "overviewScope1",
  "overviewScope2",
  "overviewScope3",
  "overviewScope4",
  "overviewScope5",
  "overviewScope6",
] as const satisfies readonly MessageKey[];

const deliveryPlan = [
  {
    phase: 0,
    nameKey: "overviewPhase0Name",
    summaryKey: "overviewPhase0Summary",
  },
  {
    phase: 1,
    nameKey: "overviewPhase1Name",
    summaryKey: "overviewPhase1Summary",
  },
  {
    phase: 2,
    nameKey: "overviewPhase2Name",
    summaryKey: "overviewPhase2Summary",
  },
  {
    phase: 3,
    nameKey: "overviewPhase3Name",
    summaryKey: "overviewPhase3Summary",
  },
  {
    phase: 4,
    nameKey: "overviewPhase4Name",
    summaryKey: "overviewPhase4Summary",
  },
  {
    phase: 5,
    nameKey: "overviewPhase5Name",
    summaryKey: "overviewPhase5Summary",
  },
  {
    phase: 6,
    nameKey: "overviewPhase6Name",
    summaryKey: "overviewPhase6Summary",
  },
] as const satisfies ReadonlyArray<{
  phase: number;
  nameKey: MessageKey;
  summaryKey: MessageKey;
}>;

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

function formatCheckedAt(timestamp: number, fallback: string): string {
  if (!timestamp) {
    return fallback;
  }
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(timestamp));
}

function HealthLoading() {
  const { t } = useI18n();
  return (
    <div className="health-loading" role="status" aria-live="polite">
      <div className="skeleton-lines" aria-hidden="true">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-line" />
        <div className="skeleton skeleton-line skeleton-line-short" />
      </div>
      <span className="sr-only">{t("overviewCheckingAria")}</span>
    </div>
  );
}

export function OverviewPage() {
  const { t } = useI18n();
  const healthQuery = useQuery({
    queryKey: ["health", "summary"],
    queryFn: fetchHealthSummary,
  });

  const { data, error, isError, isFetching, isPending, refetch, dataUpdatedAt } = healthQuery;
  const databaseAvailable = data?.database === "ok";
  const errorMessage = error instanceof ApiError ? error.message : t("overviewHealthErrorFallback");
  const errorRequestId = error instanceof ApiError ? error.requestId : null;
  const checking = isFetching || isPending;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">{t("overviewEyebrow")}</p>
          <h1>{t("overviewTitle")}</h1>
          <p className="page-lede">{t("overviewLede")}</p>
        </div>
        <span className="meta-chip">{t("overviewMetaChip")}</span>
      </header>

      <Alert tone="info" title={t("overviewAlertTitle")} className="mt-6">
        {t("overviewAlertBody")}
      </Alert>

      <div className="overview-grid">
        <Card aria-labelledby="health-heading">
          <div className="card-header">
            <div>
              <p className="card-kicker">{t("overviewOperationalChecks")}</p>
              <h2 id="health-heading" className="card-title">
                {t("overviewHealthTitle")}
              </h2>
              <p className="card-description">{t("overviewHealthDescription")}</p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void refetch()}
              disabled={checking}
            >
              {checking ? t("overviewChecking") : t("overviewCheckAgain")}
            </Button>
          </div>

          <div className="card-body">
            {isPending ? <HealthLoading /> : null}

            {isError ? (
              <Alert tone="danger" title={t("overviewHealthFailed")}>
                <p>{errorMessage}</p>
                {errorRequestId ? (
                  <p className="request-id">
                    {t("overviewRequestId")} <code>{errorRequestId}</code>
                  </p>
                ) : null}
                <p className="alert-hint">{t("overviewHealthFailedHint")}</p>
              </Alert>
            ) : null}

            {data && !isError ? (
              <div aria-live="polite">
                <div className="health-summary">
                  <StatusBadge tone={databaseAvailable ? "success" : "warning"}>
                    {databaseAvailable ? t("overviewReady") : t("overviewDegraded")}
                  </StatusBadge>
                  <h3>
                    {databaseAvailable
                      ? t("overviewAvailableBoth")
                      : t("overviewApiOnlineDbUnavailable")}
                  </h3>
                </div>
                <p className="health-note">
                  {databaseAvailable ? t("overviewReadyNote") : t("overviewDegradedNote")}
                </p>

                <dl className="status-list">
                  <div>
                    <dt>{t("overviewApiService")}</dt>
                    <dd>
                      <StatusBadge tone="success">{t("overviewOnline")}</StatusBadge>
                      <span>{data.api.service}</span>
                    </dd>
                  </div>
                  <div>
                    <dt>{t("overviewDatabase")}</dt>
                    <dd>
                      <StatusBadge tone={databaseAvailable ? "success" : "warning"}>
                        {databaseAvailable ? t("overviewAvailable") : t("overviewUnavailable")}
                      </StatusBadge>
                    </dd>
                  </div>
                  <div>
                    <dt>{t("overviewApiVersion")}</dt>
                    <dd>
                      <code className="version-code">{data.api.version}</code>
                    </dd>
                  </div>
                  <div>
                    <dt>{t("overviewLastChecked")}</dt>
                    <dd>
                      <time dateTime={new Date(dataUpdatedAt).toISOString()}>
                        {formatCheckedAt(dataUpdatedAt, t("overviewJustNow"))}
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
                <p className="card-kicker">{t("overviewDeliveredNow")}</p>
                <h2 id="scope-heading" className="card-title">
                  {t("overviewDeliveredScope")}
                </h2>
              </div>
            </div>
            <div className="card-body">
              <ul className="scope-list">
                {deliveredScope.map((item) => (
                  <li key={item}>
                    <CheckIcon />
                    <span>{t(item)}</span>
                  </li>
                ))}
              </ul>
            </div>
          </Card>

          <Card aria-labelledby="plan-heading">
            <div className="card-header">
              <div>
                <p className="card-kicker">{t("overviewRoadmap")}</p>
                <h2 id="plan-heading" className="card-title">
                  {t("overviewPlanTitle")}
                </h2>
                <p className="card-description">{t("overviewPlanDescription")}</p>
              </div>
            </div>
            <div className="card-body">
              <ol className="roadmap-list">
                {deliveryPlan.map((item) => (
                  <li key={item.phase} className="roadmap-item">
                    <div>
                      <p className="roadmap-name">{t(item.nameKey)}</p>
                      <p className="roadmap-phase">
                        {t("overviewPhaseLabel", { number: item.phase })}
                      </p>
                      <p className="roadmap-phase">{t(item.summaryKey)}</p>
                    </div>
                    <StatusBadge tone="success">{t("overviewDelivered")}</StatusBadge>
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
