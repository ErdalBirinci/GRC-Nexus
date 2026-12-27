# GRC Nexus — Release Notes

## Unreleased — Phase 8–13 follow-up work (working tree)

**Status:** Synthetic-data working tree, not approved for production. Alembic head is
`0036_audit_approval_links`.

### Phase 13 follow-up slices (working tree)

- Evidence graph links (`0028_evidence_links`, extended in `0036`): tenant-scoped
  `evidence_links` for risks, vendors, processing activities, audits, controls and shared
  framework requirements; `GET/POST/DELETE .../evidence/{id}/links`; UI on `/evidence`; audit
  events and cross-tenant validation.
- Audit plan approval (`0036_audit_approval_links`): new audits start `pending` and
  cannot start until a different user with `audit_program.manage` approves the plan via
  `POST .../audits/{id}/approval`; rejection needs a note, the lead auditor cannot decide their
  own plan (403 `self_approval_forbidden`), plan edits or `resubmit_plan=true` reset the decision,
  and starting before approval returns 409 `audit_approval_required`. Audit responses expose
  `approval_status`, `approval_note`, `approved_by` and `approved_at`; `/audits` shows the
  decision with approve, reject and resubmit controls. Existing audits are backfilled as
  approved by their lead auditor.
- Privacy remainder (`0027_privacy_extensions`): breach, international transfer and consent
  registers under `/privacy/{breaches,transfers,consents}`; DSR `due_days` 7–90 (default 30).
- Durable jobs, schedules and worker (`0030_durable_jobs`): `job_queue`, read-only `/api/v1/jobs`,
  integration `sync_interval_minutes`/`next_sync_at`, workflow `scheduled` trigger and
  `schedule_interval_minutes`/`next_run_at`; `python -m app.worker [--once]` and Compose
  `worker` service.
- Remediation SLA (`0029_remediation_sla`): `remediation_escalations` and `/remediation` page;
  overdue scan across actions, DSRs, DPIA/activity reviews and vendor reviews; permissions
  `remediation.read/manage`.
- Key rotation (`0034_key_rotation`): `INTEGRATION_ENCRYPTION_KEYS` keyring,
  `INTEGRATION_ACTIVE_KEY_ID`, `credentials_key_id`, legacy key fallback and
  `python -m app.rotate_integration_keys [--dry-run]` CLI.
- Framework versioning (`0031_framework_versioning`): framework versions and cross-framework
  mappings with one-time approval/review; permission `framework.manage`.
- AI governance and regulatory intelligence (`0032_governance_registers`):
  `/api/v1/governance/ai-systems`, `/regulatory-updates`, `/governance` page; permissions
  `governance.read/manage`.
- Audit outbox shipping, ADR-009 (`0033_audit_shipping`): trigger-populated `audit_outbox` with
  no runtime app-role grants; `python -m app.audit_shipper [--once]` with leases, backoff and
  dead-lettering, local JSONL and HTTPS sinks; `AUDIT_SHIPPER_*` settings; opt-in Compose
  `audit-shipper` profile.
- Interactive OAuth authorization-code consent for Generic REST (`0035_oauth_authorization_code`):
  `oauth_authorization_url` plus client credentials enable an authorization-code + PKCE S256 flow
  started from `/integrations`; the public callback validates a single-use hashed state bound to
  an HttpOnly browser cookie, re-checks active membership and `integration.manage`, stores tokens
  encrypted and refreshes them before test/sync. `INTEGRATION_OAUTH_STATE_TTL_SECONDS` (default
  600) bounds state lifetime; the provider redirect URI is
  `{APP_PUBLIC_URL}/api/v1/integrations/oauth/callback`; audit events cover start, success and
  failure. Limits: only `generic-rest`; no OAuth discovery, dynamic client registration, token
  revocation, introspection or per-user delegated consent; simulated connectors have no
  interactive flow.
- Live connector framework (Generic REST): optional OAuth2 client-credentials and authorization-code
  token flows with allowlisted/public authorization and token URL validation; bounded
  body/`Link` pagination (`INTEGRATION_MAX_PAGES`, `INTEGRATION_MAX_RECORDS`); per-run rate
  limiting (`INTEGRATION_RATE_LIMIT_PER_MINUTE`) with one bounded HTTP 429 retry
  (`INTEGRATION_MAX_RETRY_AFTER_SECONDS`); shared canonical record normalization for sync
  summaries. Other connectors remain labeled simulation shells; provider-specific connectors are
  not implemented.
- Mobile accessibility checks: the release-candidate smoke test now checks `/governance`,
  `/remediation` and `/search` at a 390 × 844 viewport for horizontal overflow and automated axe
  violations.
- Global search, CSV import and XLSX export: permission-filtered `GET /api/v1/search`;
  `/api/v1/imports` for controls/risks with dry-run/commit, row errors, templates and exports;
  `/search`, `/governance`, `/remediation` pages and register import/export panels.
- Partial interface i18n: `en`/`tr` shell/navigation/common catalog and persisted language
  toggle; module pages remain English (no native mobile app).
- Observability: durable `operations` counters and alerts in health metrics and Prometheus;
  new permissions and seed manifest `phase13-followup-grants`; operator provisioning grants
  updated.

- Automation Engine foundation (migration `0026_automation_engine`): tenant-scoped workflow
  templates, workflows, logged runs and run steps with forced RLS, `automation.read` /
  `automation.manage` permissions, audit events and the `/automations` workspace. Four built-in
  templates run real in-app actions (notification for the configured recipient; count inactive
  integrations). Active workflows run manually, failed runs retry as a new linked attempt, and
  completed or failed Integration Hub syncs trigger matching active workflows (all integrations
  or one scoped integration). Seed manifest `phase12-automation-engine` (`phase12.1`) adds
  synthetic demonstration workflows. Follow-up migration `0030_durable_jobs` adds scheduled
  workflow triggers and the durable worker; approval steps and external actions are not
  implemented.

- Privacy Operations first slice (migration `0025_privacy_operations`): tenant-scoped processing
  activities (RoPA), DPIAs and data subject requests with forced RLS, `privacy.read` /
  `privacy.manage` permissions, audit events and the `/privacy` workspace. DPIAs require a DPO
  opinion for approval or rejection. Data subject requests use a default 30-day due date, show
  overdue state and require a resolution summary to complete. Seed manifest
  `phase11-privacy-operations` (`phase11.1`) adds synthetic demonstration records. Follow-up
  migration `0027_privacy_extensions` adds breach, transfer and consent registers and
  configurable DSR due dates. Platform inventory and module gap matrix are in
  `docs/PLATFORM_ASSESSMENT.md`.

- Integration Hub first slice (migration `0024_integration_hub`): 35-connector catalog,
  tenant-scoped connections with AES-256-GCM encrypted write-only credentials
  (`INTEGRATION_ENCRYPTION_KEY`), connection tests, manual sync history, audit events,
  `integration.read` / `integration.manage` permissions and the `/integrations` workspace. Only
  `generic-rest` makes live HTTPS GET requests to allowlisted public hosts (with the follow-up
  connector framework adding OAuth2 client-credentials tokens, bounded pagination, rate limiting
  and normalization); all other connectors are labeled simulation shells that never contact
  external services. Seed manifest
  `phase10-integration-hub` (`phase10.1`) adds demonstration connections.
- Reporting services are split into focused modules under `app/modules/reporting/` (dashboard,
  drilldown, metric definitions, exports, PDF, schedules) with the unused compatibility facade
  removed. Schedule runs now use the creator's real roles and active membership, record
  schedule-specific audit actions, apply explicit tenant filters and write private export files
  with restrictive permissions that are removed on failed commits.
- Security gates: PostgreSQL-backed auth rate limiting (proxy-header aware behind nginx; now
  also on logout), fail-closed ClamAV upload scanning (the local/test `noop` scanner records
  `not_scanned`), audit shipping emitted only after commit, dynamic runtime-role ownership
  verification, backup URL password rejection and strict staging scanner validation.
- Upload quarantine flow (ADR-008): infected evidence/document uploads return 422 and are stored
  under `quarantine/{tenant_id}/{id}` with a `quarantined_uploads` register row (forced RLS,
  `upload.quarantined` audit). New `quarantine.read` / `quarantine.manage` permissions gate list
  and purge APIs; purge deletes bytes, retains the row as `purged` and audits
  `quarantine.purged`. Scanner-unavailable responses still store nothing. Seed manifest
  `phase9-upload-quarantine` (`phase9.1`) adds default grants.
- Independent audit-log shipping design (ADR-009): transactional outbox trigger, dedicated
  lease/retry worker, idempotent HTTPS append-only collector contract, planned configuration,
  metrics/alerts and phased rollout. Design only; not implemented and no collector selected.
- Real-tenant onboarding hardening: `python -m app.provision` now grants the seeded Auditor and
  Member defaults, including read-only access to Integration Hub, Privacy Operations and
  Automation Engine; an integration test verifies provisioned tenants are visible only inside
  their own tenant under the limited runtime role.
- Staging preflight: `scripts/validate-staging.sh` now checks API security headers/HSTS, disabled
  API docs and OpenAPI schema, health metrics, Prometheus build/readiness, the unauthenticated
  session gate, the OIDC login redirect and secure HttpOnly transaction cookie, web `/healthz`,
  and web CSP/security headers. Shell behavior is covered by Python tests. This does not replace
  the target-environment staging run with real providers, which remains a deployment task.
- Backup, restore and monitoring helpers: `scripts/backup-database.sh` now supports GPG
  encryption (recipient public key or passphrase file), encrypted-only rclone off-host copy,
  SHA-256 sidecars and Prometheus textfile metrics (`grc_nexus_database_backup_*`).
  `scripts/backup-object-storage.sh` archives a local path, Compose evidence volume or rclone
  source with the same encryption/off-host/metrics/retention controls
  (`grc_nexus_object_backup_*`). `scripts/backup-restore-drill.sh` can rehearse existing plain or
  encrypted `.dump`/`.sql.gz` files via `DRILL_BACKUP_FILE`, and
  `scripts/restore-object-storage-drill.sh` verifies, decrypts, extracts and optionally compares
  archives by file name and SHA-256. `deploy/monitoring/` adds example Prometheus scrape/alert
  rules, Alertmanager routing and Promtail log shipping for the API and backup metrics. Scripts
  and examples are tested locally; production schedules, key custody, off-host targets,
  monitoring/log backends, paging receivers and isolated restore rehearsals require the real
  environment.
- Runbooks: [BACKUP_RESTORE.md](BACKUP_RESTORE.md) adds an approval worksheet for RPO/RTO,
  encryption/off-host/object-backup commands, recorded local drills and a repo-vs-real-environment
  boundary; [OPERATIONS.md](OPERATIONS.md) adds monitoring example mapping and an expanded
  rollback runbook. [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) KL-04, KL-08 and KL-09 record the
  remaining production gates.

- Phase 8 features: operator provisioning, Prometheus health metrics, asset register and risk
  acceptance, notifications and approvals, dashboard PDF and scheduled exports, vendor risk
  register, and the disabled-by-default AI draft boundary with UI screens and seed manifest.

### Current local verification

- Backend: Ruff format/lint, mypy, Bandit, 257 unit tests (including encrypted backup/offsite
  guard, object archive/restore drill and tamper detection tests) and 95 PostgreSQL integration
  tests.
- Frontend: Prettier, ESLint, TypeScript, 107 Vitest tests, production build and
  `npm run test:e2e` (ISMS, invitation OIDC and release smoke including axe checks on `/reports`,
  `/my-work`, `/controls`, `/assets`, `/vendors`, `/notifications`, `/ai` and `/profile`).
- Local backup/restore drills: fresh PostgreSQL dump drill passed with revision
  `0023_upload_quarantine`, 44 forced-RLS tables and 53 public tables matched; an encrypted
  `.dump.gpg` backup was created and restored through `DRILL_BACKUP_FILE`; object-storage path
  backup/restore matched 2 synthetic files and the Compose-volume smoke extracted its local
  volume. Temporary keys, passphrases and archives were deleted after the drills.
- Monitoring examples: `deploy/monitoring/` Prometheus, Alertmanager, Promtail and alerts YAML
  files parsed successfully; no live monitoring backend or alert delivery was available to test.
- Local Compose images rebuilt and checked through the web proxy at `/api/v1/health/ready`,
  `/api/v1/health/metrics/prometheus` and web CSP headers, plus direct API `/api/v1/health/live`
  (host port 8000 was occupied by an unrelated process, so the smoke used `API_PORT=18000`).

### Follow-up local verification (working tree)

- Backend: Ruff format/lint, mypy, 317 unit tests and the full PostgreSQL integration/migration
  suite (117 tests) pass locally on 2026-12-26. Full integration run includes migration chain and
  seed checks; no external collector or production environment was tested.
- Frontend: Prettier, ESLint, TypeScript, 140 Vitest tests, production build and browser smoke
  suite (`npm run test:e2e`, including axe checks on the new `/governance`, `/remediation` and
  `/search` pages) pass locally on 2026-12-26.

## 0.7.0-rc.1 — Phase 7 release candidate

**Release date:** 2026-12-26  
**Status:** Release candidate for internal review with synthetic demo data only. Not approved for production deployment.

### Release summary

This candidate includes the Phase 0–6 product slices plus the Phase 7 hardening work:

- A release-candidate end-to-end browser smoke test for reports, CSV export, permission boundaries,
  My Work, core register routes, responsive layout, keyboard navigation and automated
  accessibility checks.
- A PostgreSQL security regression suite covering unauthenticated access, cross-tenant denial,
  role-escalation attempts, security headers, safe export headers and CSV formula neutralization.
- Container image scanning with pinned Trivy 0.77.0 (checksum verified), CycloneDX SBOM generation
  and SBOM artifact upload in CI. Node and Python dependency audits continue in CI. Dependabot
  configuration covers GitHub Actions, npm, uv and Docker.
- A backup and restore runbook plus a disposable-database restore drill script
  (`scripts/backup-restore-drill.sh`). The drill is also run by the Compose smoke job in CI.
- Deployment profiles for local Compose, a staging/release-candidate template and a gated
  production template.
- An operational monitoring baseline in `docs/OPERATIONS.md`.
- User and administrator guides, a known limitations register with security triage and an
  accessibility review.
- Version `0.7.0-rc.1` in `VERSION`, the API runtime metadata, OpenAPI metadata and web packages.
  No new database migration was added in Phase 7; at the Phase 7 release tag the Alembic head was
  `0017_reporting` (later unreleased work extends it through `0023_upload_quarantine`).

### Security and dependency updates

- Container scans of the initial candidate images found fixable high/critical findings in the
  bundled `uv` binary and in the old nginx Alpine base packages. The API image now installs
  `uv==0.14.0`; the web image uses `nginx:1.31-alpine` and upgrades Alpine packages during build.
  Both rebuilt images pass the local Trivy high/critical fixed-vulnerability scan.
- Python dependency audit (`pip-audit`) and Node dependency audit (`npm audit`) report no known
  vulnerabilities at release time.
- Details of residual, accepted limitations are recorded in
  [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). No known critical or high security defect remains
  untriaged for this synthetic-data release candidate.

### Verification performed

- Backend: Ruff formatting/lint, mypy, Bandit, 155 unit tests, 77 PostgreSQL integration tests
  (including tenant isolation and the new security regression suite), and migration
  upgrade/downgrade/upgrade checks in CI.
- Frontend: Prettier, ESLint, TypeScript, 107 component/state tests, production build and
  `npm audit --audit-level=high`.
- Browser smoke tests: invitation OIDC, ISMS controls, and the new release-candidate flow
  (`npm run smoke:release`). The release-candidate flow passed locally on desktop and 390 px
  mobile viewports, including axe accessibility scans on `/reports` and `/my-work` with zero
  violations.
- Backup restore drill: passed against a disposable database created from a custom-format dump of
  the local Compose database. The drill compared schema revision, forced RLS tables and row counts
  for all public tables. See [BACKUP_RESTORE.md](BACKUP_RESTORE.md) for the recorded run.
- Local Compose images rebuilt and live health checks returned `version: "0.7.0-rc.1"` and
  `status: "ready"`; the web `/healthz` endpoint returned `ok`.

### Upgrade notes

- Run `uv run alembic upgrade head` with the owner/admin database URL before deploying the new API
  image. At the 0.7.0-rc.1 tag no schema change was expected on a database already at
  `0017_reporting`; the current working tree requires migrations through
  `0036_audit_approval_links`.
- Provision the limited application database role through `python -m app.db_bootstrap` using the
  owner URL; never give the owner/admin URL to the runtime API service.
- Update the base images and rebuild. Review the CI container scan and SBOM artifacts for the
  release tag. Pin the API image tag to the release candidate version in the deployment system.
- The API reports `0.7.0-rc.1` at `/api/v1/health/live` and in the OpenAPI `info.version`.
  Python package metadata normalizes the pre-release version to `0.7.0rc1` in `uv.lock`.

### Production gate

This candidate is **not production-ready**. Production rollout remains gated on organizational
security, privacy, operations and change-management approval, plus the items listed in
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) and [DEPLOYMENT.md](DEPLOYMENT.md). Do not store real
company or personal data in this build.
