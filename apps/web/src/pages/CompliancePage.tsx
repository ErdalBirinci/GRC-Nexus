import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import {
  fetchComplianceCoverage,
  type ComplianceObligation,
  type CoverageStatus,
} from "../api/compliance";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

const statusLabels: Record<CoverageStatus, string> = {
  covered: "Covered",
  partial: "Partial",
  gap: "Gap",
};

function statusTone(status: CoverageStatus): "success" | "warning" | "neutral" {
  if (status === "covered") {
    return "success";
  }
  if (status === "partial") {
    return "warning";
  }
  return "neutral";
}

function formatPercent(value: number): string {
  return `${value.toFixed(1)}%`;
}

function ObligationCard({ obligation }: { obligation: ComplianceObligation }) {
  return (
    <Card
      className="mt-6"
      aria-labelledby={`compliance-obligation-${obligation.requirement_code}`}
    >
      <div className="card-header">
        <div>
          <p className="card-kicker">{obligation.framework_name}</p>
          <h3 id={`compliance-obligation-${obligation.requirement_code}`} className="card-title">
            {obligation.requirement_code} · {obligation.title}
          </h3>
          <p className="card-description">{obligation.description}</p>
        </div>
        <StatusBadge tone={statusTone(obligation.status)}>
          {statusLabels[obligation.status]}
        </StatusBadge>
      </div>
      <div className="card-body">
        <p className="meta-text">
          <strong>Source:</strong> {obligation.source_reference}
        </p>

        <h4>Mapped ISO/IEC 27001:2022 requirements</h4>
        {obligation.mapped_requirements.length === 0 ? (
          <p className="empty-note">No ISO/IEC 27001:2022 requirement is mapped yet.</p>
        ) : (
          <ul className="scope-list">
            {obligation.mapped_requirements.map((mapped) => (
              <li key={mapped.requirement_id}>
                <span>
                  <strong>{mapped.requirement_code}</strong> {mapped.title} (
                  {mapped.relationship})
                </span>
              </li>
            ))}
          </ul>
        )}

        <h4>Mapped controls</h4>
        {obligation.mapped_controls.length === 0 ? (
          <p className="empty-note">No controls are mapped to the linked ISO requirements.</p>
        ) : (
          <ul className="scope-list">
            {obligation.mapped_controls.map((control) => (
              <li key={control.id}>
                <span>
                  <strong>{control.control_code}</strong> {control.title} —{" "}
                  {control.implementation_status.replaceAll("_", " ")}
                </span>
              </li>
            ))}
          </ul>
        )}

        <dl className="status-list">
          <div>
            <dt>Implemented controls</dt>
            <dd>
              {obligation.implemented_control_count} of {obligation.control_count}
            </dd>
          </div>
          <div>
            <dt>Evidence</dt>
            <dd>
              {obligation.reviewed_evidence_count} reviewed of {obligation.evidence_count}
            </dd>
          </div>
        </dl>

        <p className="field-hint">
          <strong>Next step:</strong> {obligation.suggestion}
        </p>
      </div>
    </Card>
  );
}

export function CompliancePage() {
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [frameworkFilter, setFrameworkFilter] = useState("");

  const permissionsReady = access.permissionsQuery.isSuccess;
  const canRead = permissionsReady && access.can("framework.read");

  const allFrameworksQuery = useQuery({
    queryKey: ["compliance", "coverage", access.organizationId, access.identity, ""],
    queryFn: () => fetchComplianceCoverage(access.organizationId),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const coverageQuery = useQuery({
    queryKey: ["compliance", "coverage", access.organizationId, access.identity, frameworkFilter],
    queryFn: () => fetchComplianceCoverage(access.organizationId, frameworkFilter),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const frameworkOptions = allFrameworksQuery.data?.frameworks ?? [];
  const coverage = coverageQuery.data;
  const items = coverage?.items ?? [];

  return (
    <section className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">Compliance</p>
          <h1>Compliance mapping</h1>
          <p className="page-description">
            Map GDPR, KVKK and NIS2 obligations to ISO/IEC 27001:2022 requirements, controls and
            evidence. Gap suggestions show the next step for each obligation. Synthetic demo
            content only; not legal advice.
          </p>
        </div>
        <span className="meta-chip">ISO/IEC 27001:2022 mapping</span>
      </header>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="compliance-organization">Organization</label>
            <select
              id="compliance-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setFrameworkFilter("");
              }}
            >
              {access.organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {access.organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor={`${fieldId}-framework`}>Framework</label>
            <select
              id={`${fieldId}-framework`}
              className="select"
              value={frameworkFilter}
              disabled={!permissionsReady || !canRead}
              onChange={(event) => setFrameworkFilter(event.target.value)}
            >
              <option value="">All obligation frameworks</option>
              {frameworkOptions.map((framework) => (
                <option key={framework.framework_id} value={framework.framework_code}>
                  {framework.framework_name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>

      {access.organizationsQuery.isError ? (
        <ApiErrorAlert
          title="Organization context could not be loaded"
          error={access.organizationsQuery.error}
        />
      ) : access.organizationsQuery.isSuccess && !access.organizationId ? (
        <Alert tone="info" title="No organization available">
          Your account has no organization membership yet.
        </Alert>
      ) : access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Compliance permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : !permissionsReady ? (
        <Alert tone="info" title="Checking permissions">
          Loading your organization permissions.
        </Alert>
      ) : !canRead ? (
        <Alert tone="danger" title="Read access required">
          You need the framework.read permission to view compliance coverage.
        </Alert>
      ) : (
        <>
          {coverageQuery.isPending ? (
            <p className="loading-note" role="status">
              Loading compliance coverage...
            </p>
          ) : null}
          {coverageQuery.isError ? (
            <div className="mt-6">
              <ApiErrorAlert
                title="Compliance coverage could not be loaded"
                error={coverageQuery.error}
              />
            </div>
          ) : null}
          {coverage && !coverageQuery.isError ? (
            <>
              <Card className="mt-6" aria-labelledby="compliance-summary-heading">
                <div className="card-header">
                  <div>
                    <p className="card-kicker">Coverage</p>
                    <h2 id="compliance-summary-heading" className="card-title">
                      Coverage summary
                    </h2>
                    <p className="card-description">
                      Covered obligations have an implemented control with reviewed evidence.
                    </p>
                  </div>
                  <span className="meta-chip">
                    {formatPercent(coverage.summary.coverage_percent)} covered
                  </span>
                </div>
                <div className="card-body">
                  <dl className="status-list">
                    <div>
                      <dt>Total obligations</dt>
                      <dd>{coverage.summary.total_obligations}</dd>
                    </div>
                    <div>
                      <dt>Covered</dt>
                      <dd>{coverage.summary.covered}</dd>
                    </div>
                    <div>
                      <dt>Partial</dt>
                      <dd>{coverage.summary.partial}</dd>
                    </div>
                    <div>
                      <dt>Gap</dt>
                      <dd>{coverage.summary.gap}</dd>
                    </div>
                    <div>
                      <dt>Coverage</dt>
                      <dd>{formatPercent(coverage.summary.coverage_percent)}</dd>
                    </div>
                  </dl>

                  {coverage.frameworks.length > 0 ? (
                    <div
                      className="table-scroll mt-6"
                      role="region"
                      aria-label="Framework coverage table"
                      tabIndex={0}
                    >
                      <table aria-label="Framework coverage table">
                        <thead>
                          <tr>
                            <th scope="col">Framework</th>
                            <th scope="col">Obligations</th>
                            <th scope="col">Covered</th>
                            <th scope="col">Partial</th>
                            <th scope="col">Gap</th>
                          </tr>
                        </thead>
                        <tbody>
                          {coverage.frameworks.map((framework) => (
                            <tr key={framework.framework_id}>
                              <td>{framework.framework_name}</td>
                              <td>{framework.total}</td>
                              <td>{framework.covered}</td>
                              <td>{framework.partial}</td>
                              <td>{framework.gap}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}
                </div>
              </Card>

              {items.length === 0 ? (
                <p className="empty-note mt-6">
                  No obligations match the selected framework.
                </p>
              ) : (
                <div>
                  {items.map((obligation) => (
                    <ObligationCard key={obligation.requirement_id} obligation={obligation} />
                  ))}
                </div>
              )}
            </>
          ) : null}
        </>
      )}
    </section>
  );
}
