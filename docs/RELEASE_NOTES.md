# GRC Nexus — Release Notes

## Unreleased — Phase 8 follow-up work (working tree)

**Status:** Synthetic-data working tree, not approved for production. Alembic head is
`0022_vendors_ai`.

- Reporting services are split into focused modules under `app/modules/reporting/` (dashboard,
  drilldown, metric definitions, exports, PDF, schedules) with the unused compatibility facade
  removed. Schedule runs now use the creator's real roles and active membership, record
  schedule-specific audit actions, apply explicit tenant filters and write private export files
  with restrictive permissions that are removed on failed commits.
- Security gates: PostgreSQL-backed auth rate limiting (proxy-header aware behind nginx),
  fail-closed ClamAV upload scanning (the local/test `noop` scanner records `not_scanned`),
  audit shipping emitted only after commit, dynamic runtime-role ownership verification,
  backup URL password rejection and strict staging scanner validation.
- Phase 8 features: operator provisioning, Prometheus health metrics, asset register and risk
  acceptance, notifications and approvals, dashboard PDF and scheduled exports, vendor risk
  register, and the disabled-by-default AI draft boundary with UI screens and seed manifest.

### Current local verification

- Backend: Ruff format/lint, mypy, Bandit, 249 unit tests and 91 PostgreSQL integration tests.
- Frontend: Prettier, ESLint, TypeScript, 107 Vitest tests, production build and
  `npm run smoke:release` (axe checks on `/reports`, `/my-work`, `/controls`, `/assets`,
  `/vendors`, `/notifications`, `/ai` and `/profile`).
- Local Compose stack rebuilt and checked at `/api/v1/health/live`, `/ready` and
  `/metrics/prometheus`, plus web headers and `/profile`.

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
  `0017_reporting` (later unreleased work extends it through `0022_vendors_ai`).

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
  `0017_reporting`; the current working tree requires migrations through `0022_vendors_ai`.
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
