# GRC Nexus — Development Roadmap & Acceptance Plan

**Version:** 1.0  
**Delivery strategy:** Incremental vertical slices  
**Initial target:** Working Enterprise MVP using synthetic data  
**Team assumption:** One primary builder with human review and testing

## 1. Delivery philosophy

Build working, testable capabilities in sequence. Do not generate the entire product in one pass.

Each phase must produce:
- Working application functionality.
- Database migrations.
- Automated tests.
- Updated documentation.
- A demonstrable user workflow.
- No unresolved critical security regression.

A feature is not complete because a screen exists. It is complete only when the UI, API, persistence, authorization, validation and tests work together.

## 2. Phase 0 — Product foundation

**Goal:** Establish a reproducible development environment and architecture.

Deliverables:
- Repository and directory structure.
- React/TypeScript frontend.
- FastAPI backend.
- PostgreSQL and migrations.
- Docker Compose local environment.
- Environment configuration and `.env.example`.
- Logging and health endpoints.
- API OpenAPI documentation.
- Design system and navigation shell.
- Architecture decision records.
- Synthetic seed strategy.
- CI workflow for lint, type-check and tests.

Acceptance criteria:
- A new developer can start the system using documented commands.
- Services report healthy status.
- Database migrations run from an empty database.
- No secret is required to run the synthetic local demo.
- Frontend can call backend health endpoint.
- CI runs successfully.

## 3. Phase 1 — Enterprise foundation

**Goal:** Establish tenant-aware identity, authorization and core records.

Deliverables:
- Organization and membership model.
- OIDC integration seam.
- Development-only local identity mode.
- Role and permission model.
- Tenant context middleware/dependency.
- PostgreSQL RLS policies.
- Tenant-aware repositories.
- Audit event service.
- Organization administration screens.
- User and role administration screens.
- Security test fixtures for two tenants.

Acceptance criteria:
- Users can only access organizations where they have membership.
- API permissions are enforced server-side.
- Cross-tenant access attempts fail.
- Role changes are audited.
- Production configuration rejects development authentication.
- RLS and application authorization tests pass.

## 4. Phase 2 — ISMS and control management

**Goal:** Manage frameworks, requirements, controls and assessments.

Deliverables:
- Framework and requirement catalog.
- Version/source/license metadata.
- Control register and detail view.
- Control ownership.
- Control-to-requirement mapping.
- Control assessment workflow.
- SoA view/export.
- Control status history.

Acceptance criteria:
- A user can create a control and assign an owner.
- A control can map to multiple requirements with rationale and review status.
- Assessment changes are persisted and audited.
- Not Assessed is distinct from Implemented.
- Framework source/version is visible.
- No unlicensed standard text is seeded.

## 5. Phase 3 — Risk management

**Goal:** Create a traceable enterprise risk workflow.

Deliverables:
- Risk register.
- Risk detail and history.
- Risk categories.
- Asset register.
- Risk-to-asset and risk-to-control links.
- Configurable scoring model baseline.
- Treatment plans.
- Risk acceptance approval workflow.
- Risk dashboard widgets.

Acceptance criteria:
- Risk scoring is deterministic and documented.
- Inherent and residual values are stored separately.
- Risk acceptance requires permission, rationale and approval.
- Risk changes create audit events.
- Risk lists and exports are tenant- and permission-scoped.

## 6. Phase 4 — Evidence and document management

**Delivery note:** Phase 4 is implemented: tenant-scoped evidence metadata and private file
versions with validation, SHA-256 checksums, authenticated download and review workflow; a
private storage abstraction with local filesystem and S3-compatible adapters; a local
S3-compatible Compose profile (Silo, a MinIO-compatible community fork, because the official
`minio/minio` images are no longer published); a controlled document register with version
history and approval workflow; computed review-due indicators (`not_set`, `scheduled`,
`due_soon`, `overdue`, `not_applicable`); an honest `scan_status` of `not_scanned` on every
version; permissions, RLS, audit events, seed grants; and `/evidence` and `/documents` pages.
Follow-up slice `0028_evidence_links` added evidence links to risks, vendors, processing
activities and audits, and `0036_audit_approval_links` extended the same table to
controls and shared framework requirements. Follow-up security work later added fail-closed
scanning and the manual upload quarantine flow (ADR-008).

**Goal:** Securely manage evidence and controlled document metadata.

Deliverables:
- S3-compatible storage adapter.
- Local MinIO development profile.
- Evidence metadata and version records.
- Upload validation.
- Private download flow.
- Evidence review workflow.
- Evidence-to-control/requirement links.
- Document register and version metadata.
- Review due dates and expiry indicators.

Acceptance criteria:
- Files are not publicly accessible.
- Unauthorized users cannot download files by guessing IDs or object keys.
- Upload size/type validation works.
- Replacing evidence creates a new version.
- File actions are audited.
- Tenant isolation is tested at metadata and object-storage layers.

## 7. Phase 5 — Audit and action management

**Delivery note:** Phase 5 is implemented: tenant-scoped audit plans with scope, criteria,
lead auditor, planned dates and guarded status transitions; audit-control links with derived test
status; audit tests that can reference same-tenant evidence for the same control; findings with
severity, ownership, due dates and a closure-review workflow requiring `finding.close`, a closure
note and no open corrective actions; corrective actions (manual or created from a finding) with
progress, status transitions, comments, evidence links and computed due-date indicators;
permissions, RLS, audit events, seed grants and synthetic demo records (`phase5.1`); and `/audits`
and `/actions` pages with status filters. Follow-up migration `0036_audit_approval_links`
adds the audit plan approval workflow: new plans start `pending`, another user with
`audit_program.manage` must approve or reject them (rejection needs a note; the lead auditor
cannot decide their own plan), plan edits reset the decision, and an audit cannot start until
its plan is approved. Action closure approval beyond completion is deferred, and notification
delivery uses the in-app notification register.

**Goal:** Connect control testing, findings and remediation.

Deliverables:
- Audit plans and records.
- Audit scope and criteria.
- Audit-control relationships.
- Audit test records.
- Findings with severity and ownership.
- Corrective action workflow.
- Action center and due-date views.
- Closure review.

Acceptance criteria:
- An audit can test selected controls.
- Tests can reference evidence.
- Findings can create corrective actions.
- Action owners can update progress and attach evidence.
- Finding closure requires appropriate authorization.
- Audit and finding lifecycle changes are audited.

## 8. Phase 6 — Executive dashboard and reporting

**Delivery note:** Phase 6 is implemented: a tenant-scoped executive dashboard and eight drill-down
categories calculated from persisted data; control, risk, evidence, document, audit, finding and
action KPIs; overdue and upcoming items with a bounded window; a recent activity feed; metric
definitions; synchronous full-register CSV exports with formula-prefix neutralization, shared
tenant/permission checks, synthetic-demo filenames/headers and `report.exported` audit events;
`/reports` and `/my-work` pages labelled as synthetic demo data; `report.read` and `report.export`
permissions (migration `0017_reporting`, no new
tables) and a `phase6.1` seed manifest. Unknown and Not Assessed controls are not counted as
compliant, and empty tenants return zero counts, empty lists and `null` rates. Follow-up slices
added PDF report exports, scheduled report runs (see section 9) and evidence exports.

**Goal:** Provide reliable management visibility.

Deliverables:
- Executive dashboard.
- My Work / Action Center.
- Risk, control, evidence and audit summaries.
- Overdue and upcoming items.
- Recent activity feed.
- Filters and drill-downs.
- CSV exports.
- Selected PDF reports if feasible.
- Metric definitions page or tooltip.

Acceptance criteria:
- Every KPI is calculated from persisted data.
- Each KPI links to the records behind it.
- Demo data is clearly labeled.
- Unknown and Not Assessed are not counted as compliant.
- Exports apply the same tenant and permission constraints as the UI.
- Dashboard handles empty tenant data gracefully.

## 9. Phase 7 — Product hardening and release candidate

**Delivery note:** Phase 7 is implemented as release candidate `0.7.0-rc.1` for internal review with
synthetic data only: a release-candidate Playwright smoke test (`npm run smoke:release`) covering
reports, CSV export, permission boundaries, My Work, core routes, responsive layout, keyboard
checks and axe scans; a PostgreSQL security regression suite; Trivy 0.77.0 image scanning with
CycloneDX SBOM artifacts and Node/Python audits in CI; a backup/restore runbook with a passing
disposable restore drill (also in CI); local, staging and gated production deployment profiles;
an operations/monitoring baseline; user and admin guides; a known limitations triage register with no
untriaged critical/high known security defects; release notes and `0.7.0-rc.1` versioning; and an
automated accessibility baseline. Clean install and migration upgrade/downgrade/upgrade remain
tested in CI; tenant-isolation and security integration tests pass. Production rollout remains
blocked on organizational approval and the gates in `docs/KNOWN_LIMITATIONS.md`.

**Goal:** Prepare an internally reviewable release candidate, not an unapproved production deployment.

Deliverables:
- End-to-end test suite.
- Security regression suite.
- Dependency and container scanning.
- Backup and restore runbook.
- Deployment profiles.
- Operational monitoring baseline.
- User and administrator documentation.
- Known limitations register.
- Release notes and versioning.
- Accessibility review.

Acceptance criteria:
- Clean install and upgrade are tested.
- Backup restore is demonstrated.
- No critical/high known security defect remains untriaged.
- Tenant isolation tests pass.
- Core user journeys pass E2E tests.
- Deployment guide is reproducible.
- Production rollout remains gated on organizational approval.

## 9.1 Phase 8 extensions (implemented)

After the 0.7.0-rc.1 candidate, the following post-Phase-6 next steps were implemented with
migrations `0018`–`0023` and tests:

1. Real-data security gates: PostgreSQL-backed auth rate limiting (including logout), ClamAV-
   compatible fail-closed upload scanning, manual quarantine register/purge flow (ADR-008), and
   optional structured audit shipping. Independent append-only audit-log shipping is designed in
   ADR-009 and remains to be implemented.
2. Operator tenant provisioning CLI (`python -m app.provision`) and staging validation script.
3. Backup script with checksum/retention and a Prometheus health metrics endpoint.
4. Asset register linked to risks, plus risk-acceptance approval workflow.
5. In-app notifications and generic approval requests/decisions.
6. Dashboard PDF export and scheduled report definitions with an operator CLI runner.
7. Accessible frontend screens for the new modules and expanded automated axe coverage.
8. Vendor risk register with assessments.
9. Provider-neutral AI draft boundary, disabled by default, with permission-aware retrieval,
   citations, draft-only storage and no autonomous changes.

For item 2, operator tenant provisioning and the staging preflight script are implemented; the
provisioned default role grants match seeded defaults and RLS coverage verifies the runtime role.
The live staging run with real OIDC, SMTP, S3, secret management and TLS remains a deployment task
because no target staging environment or provider credentials exist in this repository.

For item 3, database and object-storage backup scripts now cover GPG encryption, SHA-256
verification, local retention, rclone off-host copies (encrypted only), Prometheus textfile
metrics and disposable restore drills for fresh dumps and existing encrypted/plain files. Example
Prometheus scrape/alert rules, Alertmanager routing and Promtail log shipping are in
`deploy/monitoring/`, and the RPO/RTO worksheet and rollback runbook are in
[BACKUP_RESTORE.md](BACKUP_RESTORE.md) and [OPERATIONS.md](OPERATIONS.md). The scripts, drills,
metrics and examples are tested locally, but the approved RPO/RTO, production schedules, key
custody/rotation, real off-host or S3 destinations, monitoring/log backends, receiver credentials
and paging, isolated production-like restore rehearsal and real rollback rehearsal require the
target environment.

Remaining production gates are tracked in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## 9.2 Phase 11 — Integration Hub (implemented slice)

Migration `0024_integration_hub` adds tenant-scoped `integrations` and `integration_sync_runs`
tables with forced RLS, `integration.read` / `integration.manage` permissions and default role
grants. The Integration Hub at `/integrations` provides a 35-connector catalog across identity,
Microsoft, cloud, ITSM, security, business, custom and threat-intelligence categories, a
connection wizard, write-only credentials encrypted with AES-256-GCM (tenant-bound additional
authenticated data, `INTEGRATION_ENCRYPTION_KEY`), connection tests, manual syncs with history and
audit events, and a connector health/last-sync view. Only `generic-rest` performs live read-only
GET requests: targets must be https, listed in `INTEGRATION_ALLOWED_HOSTS` and resolve only to
public addresses; responses are bounded in size, redirects are not followed and only a summary is
stored. The follow-up connector framework adds optional OAuth2 client-credentials tokens (token
URL validated by the same allowlist/SSRF rules), bounded `Link`/JSON pagination
(`INTEGRATION_MAX_PAGES`, `INTEGRATION_MAX_RECORDS`), per-run rate limiting with one bounded 429
retry (`INTEGRATION_RATE_LIMIT_PER_MINUTE`, `INTEGRATION_MAX_RETRY_AFTER_SECONDS`), and shared
canonical record normalization for sync summaries. Every other connector is an explicitly labeled
simulation shell that stores configuration and credentials but never contacts the external
service; its test and sync results are marked `simulated` with `verified=false`. Seed manifest
`phase10-integration-hub` (`phase10.1`) adds three synthetic demonstration connections and one
simulated sync. Still out of scope: interactive OAuth authorization-code consent, provider-specific
live connectors and normalization mappings, inbound webhooks and workflow triggers other than
Integration Hub sync completion or failure, scheduled/manual runs. This is the first slice of the
Integration Hub and shared automation foundation, not the complete module.

## 9.3 Phase 12 — Privacy Operations (implemented slice)

Migration `0025_privacy_operations` adds tenant-scoped `processing_activities`, `dpias` and
`data_subject_requests` tables with forced RLS, tenant-scoped composite foreign keys (vendors,
memberships, processing activities), checks that block DPIA decisions without a DPO opinion and
completed DSRs without a resolution summary, `privacy.read` / `privacy.manage` permissions and
default role grants. The `/privacy` workspace provides a searchable and filterable RoPA table,
DPIA creation and editing, manager approval/rejection with DPO opinion, and data subject request
creation, identity verification, status tracking, default 30-day deadline, overdue indicator and
resolution capture. Mutations write audit events. Seed manifest `phase11-privacy-operations`
(`phase11.1`) adds synthetic processing activities, one DPIA and one DSR. Remaining privacy scope:
consent and legitimate interest registers, international transfer assessments, breach readiness
and Article 33/34 tracking, DPA and notice document analysis, privacy evidence graph links beyond
vendor/activity/owner, automated SLA escalation and scheduled reviews. The module inventory and
gap analysis for the broader consolidation brief is in
[PLATFORM_ASSESSMENT.md](PLATFORM_ASSESSMENT.md).

## 9.4 Phase 13 — Automation Engine (implemented slice)

Migration `0026_automation_engine` adds tenant-scoped `automation_workflows`, `automation_runs`
and `automation_run_steps` tables with forced RLS, composite tenant foreign keys and checks for
valid triggers, statuses, attempt numbering, step counts and failed-run messages.
`automation.read` / `automation.manage` permissions and default role grants are added. The
`/automations` workspace lists four built-in templates, creates workflows from templates, runs
active workflows manually, shows logged runs with per-step results and retries failed runs as a
new attempt linked to the failed run. Steps perform real in-app actions: create a notification
for the configured recipient and count inactive Integration Hub connections. Integration Hub
sync completion and failure triggers run matching active workflows (all integrations or one
scoped integration) and log a safe trigger snapshot; workflow errors never fail the committed
sync response. Mutations and runs write audit events. Seed manifest `phase12-automation-engine`
(`phase12.1`) adds synthetic demonstration workflows. Remaining automation scope: scheduled/cron
triggers, event bus, approval and human-task steps, parallel/branching steps, external actions,
and a separate worker. The module inventory and gap analysis for the broader consolidation brief
is in [PLATFORM_ASSESSMENT.md](PLATFORM_ASSESSMENT.md).

## 9.5 Phase 13 follow-up slices (implemented in working tree)

Follow-up migrations `0027_privacy_extensions` through `0036_audit_approval_links` add
the items above that were previously listed as gaps:

- Evidence links to risks, vendors, processing activities, audits, controls and framework
  requirements (`0028_evidence_links`, extended in `0036`).
- Privacy breach, transfer and consent registers plus configurable DSR `due_days` 7–90
  (`0027_privacy_extensions`).
- Unified remediation SLA escalation scan and `/remediation` page (`0029_remediation_sla`).
- Durable `job_queue`, integration/workflow schedules, scheduled workflow trigger and the
  separate `python -m app.worker` process (`0030_durable_jobs`).
- Framework versions, cross-framework mapping approval/review and `framework.manage`
  (`0031_framework_versioning`).
- AI system and regulatory update registers with `governance.read/manage`
  (`0032_governance_registers`).
- Audit outbox trigger and operator shipper CLI with local JSONL/HTTPS sinks (ADR-009,
  `0033_audit_shipping`).
- Integration credential keyring and rotation CLI (`0034_key_rotation`); Generic REST connector
  framework with OAuth2 client-credentials tokens, bounded pagination, per-run rate limiting/429
  retry and shared record normalization.
- Interactive OAuth authorization-code consent for Generic REST (`0035_oauth_authorization_code`):
  PKCE S256, single-use hashed state bound to an HttpOnly browser cookie, encrypted token storage,
  refresh before test/sync, safe callback reasons and audit events. Limits: only `generic-rest`;
  no OAuth discovery, dynamic client registration, revocation/introspection or per-user consent;
  simulated connectors keep no interactive flow.
- Audit plan approval and control/requirement evidence links
  (`0036_audit_approval_links`): new audits start `pending` and need a decision by a
  different user with `audit_program.manage` before starting (`approved`/`rejected`, rejection
  needs a note, self-approval 403, unapproved start 409 `audit_approval_required`, plan edits reset
  approval); `/audits` shows the decision with approve/reject/resubmit controls; evidence links
  accept `control` and shared framework `requirement` targets.
- Mobile accessibility smoke checks for `/governance`, `/remediation` and `/search` at a
  390 × 844 viewport for horizontal overflow and automated axe violations.
- Permission-filtered global search, CSV import/XLSX templates and exports for controls/risks,
  `/search` and `/governance` pages, partial `en`/`tr` shell/navigation i18n and durable
  `operations` health metrics.

Still not implemented: provider-specific live connectors, advanced OAuth lifecycle features
  (discovery, dynamic client registration, revocation, introspection, per-user delegated
  consent), automated regulatory feeds, document/DPA analysis, workflow approval/external
  actions, full module translation, native mobile app and a provisioned independent audit
  collector. Synthetic data only; production gates remain.

## 10. Future roadmap (not MVP commitments)

### Compliance Intelligence
- Expanded ISO 27001 and ISO 42001 support.
- GDPR and NIS2 obligation management.
- SOC 2 mapping.
- Cross-framework mapping review workflow.
- Regulatory source/version monitoring.

### Specialized governance
- Privacy: RoPA, DPIA, retention and data subject request workflows.
- AI Governance: AI inventory, use cases, risk classification, oversight and lifecycle.
- Cloud Security: cloud asset/control governance and configuration assessment integrations.
- Vendor Risk: supplier inventory, questionnaires and reassessment.
- Incident and business continuity management.
- Customer Security Assurance and trust portal.

### AI Copilot
- Permission-aware retrieval.
- Document summarization and analysis.
- Evidence gap suggestions.
- Risk assessment drafting.
- Questionnaire answer drafting.
- Management report drafting.
- Human approval and provenance tracking.

### Productization
- Customer self-service onboarding.
- Tenant provisioning.
- Licensing and subscription management.
- Dedicated tenant deployments.
- Customer-managed deployment profile.
- Integration marketplace and additional live provider connectors.
- Multilingual UI.

## 11. Suggested sprint sequence

A sprint is assumed to be one focused development iteration; actual duration depends on builder throughput and review.

| Sprint | Focus | Demonstrable outcome |
|---|---|---|
| 0 | Foundation | Local app and CI working |
| 1 | Identity/tenancy | Two isolated demo tenants |
| 2 | RBAC/admin | User, role and permission workflows |
| 3 | Framework/control | Working control register |
| 4 | Assessments/mapping | Control assessments and requirement mappings |
| 5 | Risk | Risk register and treatment |
| 6 | Evidence | Secure upload, review and download |
| 7 | Audit/actions | Audit findings and remediation |
| 8 | Dashboard/reporting | Data-driven executive view |
| 9 | Hardening | Security tests, restore and release candidate |

## 12. Definition of Done

A feature is done only when:
- Requirements and acceptance criteria are met.
- UI is connected to real API endpoints.
- Data persists correctly.
- Tenant and permission checks are implemented.
- Validation and error states exist.
- Audit events are emitted where required.
- Unit/integration/E2E tests are added at the appropriate level.
- No secrets or real customer data are introduced.
- Documentation is updated.
- Feature is reviewed using synthetic data.
