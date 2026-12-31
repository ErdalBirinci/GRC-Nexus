# GRC Nexus

GRC Nexus is a multi-tenant enterprise governance, risk and compliance workspace. It connects
requirements, controls, risks, evidence, audits and corrective actions in one system of record.

This repository contains the **Phase 0 platform foundation**, the **Phase 1 backend tenant
foundation**, **Phase 2 ISMS and control management**, the first **Phase 3 risk management**
slice, the **Phase 4 evidence and document management** slice, **Phase 5 audit and action
management**, **Phase 6 executive dashboard and reporting** and **Phase 7 product hardening and
release candidate** (`0.7.0-rc.1`). Phase 1 adds organizations, users and memberships, roles and permissions, tenant context,
PostgreSQL row-level security (RLS), audit events, OIDC login with PKCE, and server-managed
sessions with CSRF protection. Phase 2 adds a framework and requirement catalog (synthetic
demo baselines plus the ISO/IEC 27001:2022 clause and Annex A control titles), a
control register with ownership and requirement mappings, assessment workflow and status history,
and the Statement of Applicability with CSV export. Phase 3 adds risk categories, a risk register
with status history, deterministic likelihood × impact scoring, risk-control links and treatment
plans. Phase 4 adds tenant-scoped evidence and controlled document records, private file versions
with SHA-256 checksums stored through a local or S3-compatible private adapter, review and
approval workflows and computed review-due indicators. Phase 5 adds audit plans with scope,
criteria and control tests that can reference evidence, findings with severity, ownership and
closure review, and corrective actions with progress updates, comments, due-date indicators and
linked evidence. Corrective action closure needs a second person with `action.approve` to
approve or reject it. Phase 6 adds a tenant-scoped executive dashboard with persisted KPIs,
record links and drill-downs, metric definitions, CSV exports, recent activity, overdue/upcoming
items and approval queue, SoA summary and remediation escalation widgets, plus a My Work page
for the caller's open actions. The administration screens cover
memberships, invitations, failed email
addresses, roles and audit
events. The
executive dashboard is available at `/reports`, My Work at `/my-work`, the
ISMS workspace at `/controls`, the risk register at `/risks`, the evidence
register at `/evidence`, the controlled document register at `/documents`, the audit program at
`/audits` and the action center at `/actions`. A minimal frontend
OIDC sign-in and sign-out flow is available at `/login`, and invitation acceptance is available
at `/invitations/accept`. Invitation links are sent by a queued email worker over an
operator-configured SMTP relay with retries for temporary failures; local Compose captures them in
Mailpit.

> **Important:** Use synthetic demo data only. This build is not production-ready and makes no
> claim of certification, legal compliance or security approval.

## Current status

Phase 0 delivers:

- One repository with a React + TypeScript + Vite frontend and a Python + FastAPI backend.
- PostgreSQL 17, SQLAlchemy 2.x and Alembic migrations.
- Validated configuration with a guard against development authentication outside local/test.
- Structured JSON logs, request IDs, consistent error responses, CORS allowlists and security
  headers.
- Liveness and readiness endpoints, plus generated OpenAPI documentation.
- A responsive application shell with light and dark themes, accessible focus styles and clearly
  labelled planned modules.
- A Docker Compose stack with PostgreSQL, API and web, plus a CI workflow.

Phase 1 backend delivers:

- Tenant organization records with profile read and update endpoints.
- Users, organization memberships and membership status management.
- Tenant-scoped roles and the permission catalog. Default roles are Organization Administrator,
  Auditor and Member.
- Permission checks on every protected operation, including blocking grants or assignments of
  permissions the caller does not possess.
- Tenant-scoped user invitations with hashed single-use tokens, expiry, create/list/resend/revoke
  endpoints, role permission checks and invitation lifecycle audit events. Create and resend queue
  the acceptance link for the invited email address; a background worker sends it over SMTP and
  retries temporary failures. The invitation list shows email delivery status and a next-step hint
  for failed delivery. Send, resend, cancel and delivery error events are written to the tenant
  audit log, and durable aggregate counters shared by all API processes are stored in PostgreSQL
  and available at `/api/v1/health/metrics`. Recipient
  addresses have a shared rate limit and a resend cooldown to prevent email flooding. A
  bounce webhook records hard and soft bounces and supports shared-secret or HMAC signature
authentication with timestamp validation and event idempotency. Hard-bounced addresses are
  suppressed and block new invitations and resends, and the Failed addresses administration
  screen lists them with reason, count and last-bounce time. Suppression is organization-scoped.
  Users with `user.manage` can clear a hard bounce block from that screen with a two-step
  confirmation; clear history (who and when) is shown and the change is audited. Optional IMAP
  delivery status notification (DSN) ingestion adds automatic bounce processing; queued email
  sends one expiry reminder without extending invitation expiry. Email data older than the
  retention window is cleaned up while active suppressions and metrics are kept. `/health/metrics`
  returns operational alerts for high bounce rate and repeated delivery failures. Delivery status
  `delivered` is labelled "SMTP accepted" in the UI because final mailbox delivery is not confirmed. Invitation
  acceptance is bound to OIDC login and requires a verified identity-provider email that matches
  the invitation.
- Tenant context derived from an active membership. The organization ID in the path is checked
  before tenant-local database settings are applied.
- PostgreSQL RLS on all tenant-owned tables, enforced for a non-owner application database role.
- OIDC authorization code flow with PKCE, provider discovery and JWKS caching, strict ID token
  validation (signature, algorithm, issuer, audience, expiry, nonce and subject), single-use login
  transactions and secure HttpOnly session cookies. Access tokens are not stored in the browser.
- Server-managed sessions with a stored token hash, CSRF protection on unsafe cookie-authenticated
  requests, idle and absolute timeouts, logout and account-deactivation revocation, and
  authentication audit events. `AUTH_MODE=dev` remains limited to `local` and `test`; `oidc`
  fails closed on missing configuration or validation failures.
- Append-only, tenant-scoped audit events for organization updates, membership changes, role
  changes and invitation creation, resend, acceptance, revocation and expiry. Platform
  authentication events are append-only and restricted to authentication actions. The
  application role has only `SELECT` and `INSERT` on `audit_events`.
- An idempotent synthetic seed with two isolated demo tenants: `synthetic-acme` and
  `synthetic-globex`.
- Unit and PostgreSQL integration tests, including two-tenant API isolation, RLS behavior with
  pooled connections, RBAC, privilege-escalation denials and append-only audit checks.

Phase 2 backend delivers:

- Global framework and requirement catalog metadata (synthetic demo baselines plus the
  ISO/IEC 27001:2022 clause and Annex A control titles) with tenant-scoped reads. Global
  catalog rows are read-only for the application role; tenant-local catalog rows remain possible.
- A control register with unique control codes, ownership by active organization membership,
  implementation status, review dates and requirement mappings with rationale, confidence and
  review status.
- An assessment workflow that records assessment history, updates control status and stores
  append-style status history entries. Assessment and status changes are audited.
- Statement of Applicability entries with applicability, rationale, approval status and approver.
  The CSV export requires `soa.export` and records a `soa.exported` audit event.
- New permissions: `framework.read`, `control.read`, `control.manage`, `assessment.manage` and
  `soa.export`. Default seeded roles receive the Phase 2 read and management permissions
  appropriate to their role.
- New tenant-scoped tables protected by PostgreSQL RLS: `controls`,
  `control_requirement_mappings`, `control_assessments`, `control_status_history` and
  `soa_entries`, plus tenant-aware catalog tables `frameworks` and `requirements`.
- A Phase 2 synthetic seed manifest (`phase2-controls-demo`) with catalog requirements, demo
  controls, mappings, assessments and SoA entries.
- A `phase14-iso27001-catalog` seed manifest that adds the global ISO/IEC 27001:2022 framework
  with 116 requirements: 23 management clauses (4.1 to 10.2) and all 93 Annex A controls
  (A.5.1 to A.8.34) by theme. It stores reference codes and titles only, with no standard text;
  check titles against the licensed standard before certification use.
- Server-side search, filtering and pagination for controls, catalog requirements and SoA entries.
  The ISMS workspace loads each tab independently so large lists do not load or render all rows at
  once; table results return `total`, `page` and `page_size` metadata.

Phase 3 backend and frontend (first slice) deliver:

- Synthetic risk categories and a tenant-scoped risk register with unique risk codes, optional
  owner and treatment option, status history, category, review date and link counts.
- Deterministic server-side scoring with model version `likelihood-impact-v1`: score =
  likelihood × impact with values from 1 to 5. Inherent likelihood and impact are required;
  residual values are optional but must be set or cleared together.
- Risk-control links with `mitigating`, `detective` and `supporting` relationships, using PUT
  upsert and DELETE unlink endpoints, with same-tenant control validation.
- Treatment plans with owners, target dates and statuses `planned`, `in_progress`, `completed`
  and `cancelled`. Allowed transitions are `planned` to `in_progress`, `completed` or `cancelled`,
  and `in_progress` to `completed` or `cancelled`; final states reject changes with HTTP 409.
- New permissions: `risk.read` and `risk.manage`. Organization Administrator receives both,
  Auditor and Member receive `risk.read`.
- New tenant-scoped tables protected by PostgreSQL RLS: `risk_categories`, `risks`,
  `risk_controls`, `risk_treatments` and `risk_status_history`.
- A Phase 3 synthetic seed manifest (`phase3-risk-demo`, version `phase3.1`) with categories,
  demo risks, scores, control links, treatment plans and status history for both tenants.
- Unit tests, PostgreSQL integration tests and frontend component tests for the risk register.

The Phase 3 slice in this build covers risk categories, register/detail, scoring, risk-control
links and treatment plans. Asset register links, risk acceptance approval workflow and dashboard
widgets remain later Phase 3 slices.

Phase 4 backend and frontend deliver:

- Tenant-scoped evidence records with optional same-tenant control and requirement references,
  owner, source, collection and review dates, and statuses `draft`, `submitted`, `reviewed`,
  `rejected`, `expired` and `archived`.
- Tenant-scoped controlled document records with code, type, owner, review due date, statuses
  `draft`, `in_review`, `approved`, `rejected` and `retired`, and version history.
- Private file versions uploaded as validated JSON base64 (PDF, PNG, JPEG, UTF-8 text, CSV,
  JSON; default 5 MiB limit), stored with server-generated keys, SHA-256 checksums and
  monotonically increasing evidence version numbers or per-document version labels. Existing
  versions are never replaced.
- A review workflow for evidence (`evidence.review`) and an approval workflow for the latest
  document version (`document.approve`). Downloads are authenticated, audited and served as
  attachments with `no-store` and `nosniff` headers.
- A private storage abstraction with a local filesystem adapter (`EVIDENCE_STORAGE_BACKEND=local`)
  and an S3-compatible adapter (`EVIDENCE_STORAGE_BACKEND=s3`, path-style requests and SigV4).
  Compose runs a local S3-compatible service (Silo, a MinIO-compatible community fork) with a
  private bucket created by `minio-init`; the official `minio/minio` images are no longer
  published.
- Honest scan state: every version stores `scan_status`. The default local/test `noop` scanner
  records `not_scanned`; ClamAV records `clean` only after a successful scan and rejects infected
  or unscannable uploads before storage. Computed `review_state` values (`not_set`, `scheduled`,
  `due_soon`, `overdue`, `not_applicable`) mark review due dates and overdue items.
- New permissions: `evidence.read`, `evidence.manage`, `evidence.review`, `document.read`,
  `document.manage` and `document.approve`. Organization Administrator receives all six; Auditor
  receives read/review for evidence and read/approve for documents; Member receives `document.read`.
- New tenant-scoped tables protected by PostgreSQL RLS: `evidence_items`, `evidence_versions`,
  `documents` and `document_versions`.
- Phase 4 seed manifests (`phase4-evidence-access`, version `phase4.1`, and
  `phase4-document-access`, version `phase4.2`) adding grants to default roles. No synthetic
  evidence or document files are seeded.
- `/evidence` and `/documents` pages with organization selector, permission-aware actions,
  create forms, upload, download, review/approval controls and review-due indicators.

Evidence records link to controls and shared framework requirements through `evidence_links`
(extended in `0036`); separate evidence-to-audit link records are deferred and audit tests and
actions reference existing evidence records directly. Infected uploads are
isolated in the quarantine prefix and register (ADR-008); automatic quarantine expiration is
not implemented.
The local filesystem adapter and the local S3-compatible Compose service are for
development and tests only; do not use real company evidence or documents.

Phase 5 backend and frontend deliver:

- Tenant-scoped audit plans with code, type (`internal`, `external`, `supplier`,
  `certification`), scope, criteria, lead auditor, planned dates and lifecycle statuses
  `planned`, `in_progress`, `completed` and `cancelled` with guarded transitions.
- Audit-control scope links with derived test status (`not_tested`, `in_progress`, `passed`,
  `failed`, `not_applicable`) and audit test records (objective, procedure, result, tester and
  optional reference to a same-tenant evidence item for the same control). The control status
  follows the latest test that has a recorded result; `not_tested` tests do not change it.
- Findings with code, severity, owner, due date and statuses `open`, `in_progress`,
  `ready_for_closure` and `closed`. Closing needs `finding.close`, a closure note and no open
  corrective actions. Reopening also needs `finding.close` and clears closure fields.
- Corrective actions with optional server-generated codes, source finding links, priority,
  owner, due date, progress and statuses `open`, `in_progress`, `blocked`, `pending_approval`,
  `completed` and `cancelled`. Owners can update status/progress, add comments and link or
  unlink evidence; audit managers can also change action details. Adding an action to a finding
  needs both `action.manage` and `audit_program.manage`. Closing an action is a two-step flow:
  the owner submits it as `pending_approval`, then a different member with `action.approve`
  approves or rejects it from `POST .../actions/{action_id}/closure-approval` (a rejection
  needs a note and returns the action to `in_progress`). Direct `PATCH` to `completed` returns
  HTTP 409, and pending actions reject edits. Computed due-state indicators use the shared
  `review_state` values; completed and cancelled actions report `not_applicable`.
- `GET /action-evidence-options` (available with `action.read` or `audit_program.read`) lists
  minimal evidence references (id, title, status). Callers with `evidence.read` see all tenant
  evidence; callers without it see only evidence they own. Linking action evidence and
  referencing evidence in audit tests use the same visibility rule.
- New permissions: `audit_program.read`, `audit_program.manage`, `finding.close`, `action.read`,
  `action.manage` and (from migration `0037`) `action.approve`. Organization Administrator
  receives all six; Auditor receives read/manage for audits, finding closure, action read and
  action closure approval; Member receives action read and manage.
- New tenant-scoped tables protected by PostgreSQL RLS: `audits`, `audit_controls`,
  `audit_tests`, `findings`, `actions`, `action_comments` and `action_evidence_links`.
- A Phase 5 seed manifest (`phase5-audits-actions-demo`, version `phase5.1`) with synthetic
  audits, tests, findings, actions and comments for both tenants, plus role grants. Seed
  manifest `phase15-action-approval-grants` grants `action.approve` to the seeded Organization
  Administrator and Auditor roles.
- `/audits` and `/actions` pages with organization and identity selectors, audit scope and test
  forms, finding closure review, corrective action creation, progress updates, comments,
  evidence linking, status filters and due-date indicators.

Phase 6 backend and frontend deliver:

- An executive dashboard at `/reports` calculated only from persisted tenant data: control
  implementation and assessment coverage, open/high/unscored residual risks and overdue
  treatments, evidence and document reviews, audit test pass rate, findings by severity and
  corrective action due states. Every KPI links to a drill-down list of the records behind it.
  Additional widgets show the approvals queue (audit plans and action closures awaiting
  approval, risk acceptances pending, with drill-downs), a Statement of Applicability summary
  and remediation escalation counts. Unknown and Not Assessed controls are not counted as
  compliant; empty denominators return `null` rates and empty tenants return zero counts and
  empty lists without errors.
- Backend drill-down filters for controls, risks, evidence, documents, audits, audit controls,
  findings and actions, with a bounded window of 7 to 90 days (default 30). Overdue and upcoming
  items use the same tenant context and read permissions. The recent activity feed also needs
  `audit.read`. A custom role with only `report.read` can view report counts, titles and drill-down
  records across domains, read-only; this broad reporting access is intentional and explicit.
- Metric definitions (`GET .../reports/metric-definitions`) describing each KPI formula, source
  and counting rules for both the page and API clients.
- Eight synchronous full-register CSV exports (`controls`, `risks`, `evidence`, `documents`,
  `audits`, `audit_controls`, `findings`, `actions`) under
  `GET .../reports/exports/{report_name}.csv`. Exports require both `report.read` and
  `report.export`, apply the same tenant scope and RLS as the dashboard, neutralize spreadsheet
  formula prefixes and leading control characters, and record a `report.exported` audit event
  with the report name and row count. Responses include `Cache-Control: private, no-store`,
  `X-Data-Classification: synthetic-demo` and a `-synthetic-demo.csv` filename suffix; the UI
  shows the same label.
- New permissions: `report.read` and `report.export`. Organization Administrator and Auditor
  receive both; the default Member role receives neither. My Work at `/my-work` uses the
  existing `action.read` permission and lists open actions assigned to the caller's membership.
- No new tables. Migration `0017_reporting` adds the two permissions and role grants. A Phase 6
  seed manifest (`phase6-reporting-access`, version `phase6.1`) records the grants and synthetic
  demo records (the dashboard reads the existing Phase 2–5 demo records; no duplicate data).
- `/reports` and `/my-work` pages with organization and identity selectors, window filter,
  metric definition display, drill-down records, CSV/PDF downloads, scheduled export definitions
  and a recent activity feed. Scheduled runs use the operator CLI `python -m app.report_scheduler`
  with the creator's current roles and active membership.

Phase 7 hardening delivers the `0.7.0-rc.1` release candidate for internal review with synthetic
data only. It adds a release-candidate browser smoke test, a PostgreSQL security regression suite,
Trivy container scanning with CycloneDX SBOM artifacts in CI, a backup/restore runbook and
disposable restore drill, staging and gated production deployment profile templates, an operational
monitoring baseline with example Prometheus, Alertmanager and Promtail configuration in
`deploy/monitoring/`, user and administrator guides, a known limitations triage register and an
automated accessibility baseline. No production deployment is approved.

The frontend includes Phase 1 administration screens at `/administration/memberships`,
`/administration/invitations`, `/administration/failed-addresses`, `/administration/roles` and
`/administration/audit-events`, the
Phase 2 ISMS workspace at `/controls`, the Phase 3 risk register at `/risks`, the Phase 4
evidence and document registers at `/evidence` and `/documents`, the Phase 5 audit program at
`/audits`, the action center at `/actions`, the Phase 6 executive dashboard at `/reports` and
My Work at `/my-work`. The ISMS
workspace shows the control register and detail, framework and requirement catalog, requirement
mappings, assessments, status history and the Statement of Applicability with CSV export. The
risk register shows scoring, status history, linked controls and treatment plans, and lets
permitted users create and edit risks, link or remove controls and add or update treatment plans.
The ISMS workspace provides search, status/owner/framework/applicability filters and page controls
for the control register, catalog requirements and Statement of Applicability.
In local `AUTH_MODE=dev`, choose a seeded subject in the Development identity selector on those
screens to send `X-Dev-User`. The selector stores only the synthetic subject in
`sessionStorage`; it is not a token. The frontend includes a minimal OIDC sign-in and sign-out
flow at `/login` and an invitation acceptance page at `/invitations/accept`. Signed-in users can
sign out from the top bar or the login page. Invitation acceptance requires OIDC sign-in; the
local dev identity selector cannot accept invitations. All seven delivery phases (0–6) are
implemented for the synthetic-data release candidate; known limits and remaining follow-up
items are tracked in [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md). See
[docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) and the
[release notes](docs/RELEASE_NOTES.md).

## Integration Hub (Phase 11 slice)

The `/integrations` workspace adds a 35-connector catalog, tenant-scoped connections, write-only
credentials encrypted with AES-256-GCM (`INTEGRATION_ENCRYPTION_KEY`), connection tests, manual
syncs with history and audit events. Only `generic-rest` makes live read-only HTTPS GET requests to
hosts in `INTEGRATION_ALLOWED_HOSTS` that resolve to public addresses. The connector framework
supports optional OAuth2 client-credentials tokens (token URL must also be allowlisted and
public), bounded link/body pagination (`INTEGRATION_MAX_PAGES`, `INTEGRATION_MAX_RECORDS`),
per-run rate limiting with one bounded 429 retry (`INTEGRATION_RATE_LIMIT_PER_MINUTE`,
`INTEGRATION_MAX_RETRY_AFTER_SECONDS`), and shared canonical record normalization for sync
summaries. Responses are normalized and summarized, not stored. All other connectors are
clearly labeled simulation shells that never contact external services. This slice adds migration
`0024_integration_hub`; seed manifest
`phase10-integration-hub` adds synthetic demonstration connections. Follow-up migrations through
`0036_audit_approval_links` add optional sync schedules executed by the durable worker,
keyring-based credential rotation and interactive OAuth authorization-code consent for
`generic-rest` with PKCE S256, encrypted access/refresh tokens and refresh before test/sync (see
"Follow-up slices" below). Only `generic-rest` is live; provider-specific live connectors, OAuth
discovery/dynamic client registration, token revocation and introspection, per-user delegated
consent and non-sync event triggers remain future work.

## Privacy Operations (Phase 12 slice)

The `/privacy` workspace adds records of processing activities (RoPA), data protection impact
assessments (DPIA) and data subject requests (DSR). Processing activities can link to active
members and existing vendors. DPIAs require a DPO opinion before approval or rejection. DSRs
track identity verification, a default 30-day due date, overdue state and a resolution summary.
This slice adds migration `0025_privacy_operations`; seed manifest `phase11-privacy-operations`
adds synthetic demonstration rows. Follow-up migration `0027_privacy_extensions` adds breach,
international transfer and consent registers, and DSRs accept a configurable `due_days` value
(7–90, default 30). Document analysis and automated regulatory notifications are not
implemented.

## Automation Engine (Phase 13 slice)

The `/automations` workspace adds built-in workflow templates, named tenant-scoped workflows,
logged runs with per-step results and manual retry of failed runs as a new attempt. Steps run real
in-app actions: create a notification for the configured recipient and count inactive Integration
Hub connections. Active workflows can be triggered by Integration Hub sync results (sync completed
or sync failed, optionally scoped to one integration), and every sync-triggered run records its
safe trigger snapshot. Migration `0026_automation_engine` adds the foundation; follow-up
migrations add durable jobs and scheduled workflow triggers run by the worker. Seed manifest
`phase12-automation-engine` adds synthetic demonstration workflows. Approval steps, arbitrary
actions and an external event bus are not implemented yet.

## Follow-up slices (working tree, head `0036_audit_approval_links`)

These slices extend the Phase 8–13 foundation. They are synthetic-data development work, not a
production approval.

- **Evidence graph links** (`0028_evidence_links`, extended in `0036`): link evidence records to
  risks, vendors, processing activities, audits, controls and framework requirements with
  `GET/POST/DELETE .../evidence/{id}/links`; links are tenant-scoped and returned on evidence
  detail and the `/evidence` page.
- **Audit plan approval** (`0036_audit_approval_links`): new audits start with
  `approval_status=pending` and cannot start until another user with `audit_program.manage`
  approves the plan through `POST .../audits/{id}/approval` (`approved`/`rejected`, rejection
  needs a note; the lead auditor cannot decide their own plan). Plan edits or a rejected-plan
  `resubmit_plan` reset approval to pending; starting an unapproved audit returns 409
  `audit_approval_required`. Audits expose `approval_status`, `approval_note`, `approved_by` and
  `approved_at`; the `/audits` page shows the decision and approval controls.
- **Privacy remainder** (`0027_privacy_extensions`): `/privacy/breaches`, `/privacy/transfers`
  and `/privacy/consents` registers with workflow statuses; DSR creation accepts `due_days`
  from 7 to 90 (default 30).
- **Durable jobs and worker** (`0030_durable_jobs`): PostgreSQL `job_queue`, read-only
  `GET /api/v1/jobs`, schedule fields on integrations (`sync_interval_minutes`, `next_sync_at`)
  and automation workflows (`trigger_type=scheduled`, `schedule_interval_minutes`,
  `next_run_at`). Run `uv run --no-sync python -m app.worker [--once]` or the Compose `worker`
  service; it uses `DATABASE_ADMIN_URL` to enumerate tenants and the limited role per tenant.
- **Remediation SLA** (`0029_remediation_sla`): scan actions, DSRs, DPIA/processing-activity
  reviews and vendor reviews for overdue items; `/remediation` shows escalations.
  Permissions: `remediation.read` / `remediation.manage`.
- **Key rotation** (`0034_key_rotation`): `INTEGRATION_ENCRYPTION_KEYS` (comma-separated
  `id:base64` 32-byte keys) and `INTEGRATION_ACTIVE_KEY_ID`; legacy
  `INTEGRATION_ENCRYPTION_KEY` still works under the active ID. Operator CLI:
  `python -m app.rotate_integration_keys --dry-run` then without `--dry-run` using
  `DATABASE_ADMIN_URL` with RLS bypass.
- **Framework versioning and cross-mapping approval** (`0031_framework_versioning`):
  `/framework-versions` and `/cross-framework-mappings` (with `/review`); permission
  `framework.manage`.
- **AI governance and regulatory intelligence** (`0032_governance_registers`):
  `/api/v1/governance/ai-systems` and `/regulatory-updates`, `/governance` page;
  permissions `governance.read` / `governance.manage`.
- **Independent audit shipping (ADR-009)** (`0033_audit_shipping`): `audit_outbox` trigger and
  operator CLI `python -m app.audit_shipper [--once]` with lease/retry, local JSONL sink or
  HTTPS collector (`AUDIT_SHIPPER_*`). No collector is provisioned yet.
- **Search and import/export**: `GET /api/v1/search` returns permission-filtered results across
  registers; `/api/v1/imports` supports CSV dry-run/commit for controls and risks plus XLSX
  templates and exports. The `/search` page and register import/export panels use these APIs.
- **Interactive OAuth authorization-code consent** (`0035_oauth_authorization_code`): the
  `generic-rest` connector accepts `oauth_authorization_url` with its OAuth client credentials.
  `/integrations` starts an authorization-code + PKCE S256 flow; the public callback validates a
  single-use hashed state bound to an HttpOnly browser cookie, re-checks the initiating active
  membership and `integration.manage`, stores tokens encrypted and refreshes them before
  test/sync. `INTEGRATION_OAUTH_STATE_TTL_SECONDS` (default 600, 60–1800) bounds the state
  lifetime and the provider redirect URI is `{APP_PUBLIC_URL}/api/v1/integrations/oauth/callback`.
  Limits: only `generic-rest`; no OAuth discovery, dynamic client registration, token revocation,
  introspection or per-user delegated consent; simulated connectors keep no interactive flow.
- **Mobile accessibility smoke**: the release-candidate smoke test checks `/governance`,
  `/remediation` and `/search` at a 390 × 844 viewport for horizontal overflow and automated axe
  violations, in addition to the existing desktop checks.
- **Observability**: durable `operations` counters and alerts in `/health/metrics` and
  Prometheus (`integration_sync_failures_total`, `automation_run_failures_total`,
  `job_failures_total`, `audit_shipper_failures_total`, `remediation_escalations_total`).
- **Partial i18n**: shell, navigation and common labels have an `en`/`tr` catalog with a
  language toggle persisted in local storage. Module page content remains English; there is no
  native mobile app.
- **Seed grants**: `phase13-followup-grants` gives Organization Administrator all new codes
  and gives Auditor/Member `remediation.read` and `governance.read`. Operator provisioning
  applies the same defaults.

## Quick start with Docker Compose

Requirements: Docker Desktop or Docker Engine with Compose v2, and free ports 5432, 8000, 8080,
1025, 8025, 9000 and 9001 on `127.0.0.1`.

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

Open:

- Web application: <http://127.0.0.1:8080>
- Tenant administration: <http://127.0.0.1:8080/administration/memberships>
- Invitations: <http://127.0.0.1:8080/administration/invitations>
- Failed email addresses: <http://127.0.0.1:8080/administration/failed-addresses>
- Local captured email (Mailpit): <http://127.0.0.1:8025>
- ISMS and controls: <http://127.0.0.1:8080/controls>
- Risk register: <http://127.0.0.1:8080/risks>
- Evidence register: <http://127.0.0.1:8080/evidence>
- Controlled documents: <http://127.0.0.1:8080/documents>
- Audit program: <http://127.0.0.1:8080/audits>
- Action center: <http://127.0.0.1:8080/actions>
- Executive dashboard: <http://127.0.0.1:8080/reports>
- My Work: <http://127.0.0.1:8080/my-work>
- Sign in: <http://127.0.0.1:8080/login>
- API liveness: <http://127.0.0.1:8000/api/v1/health/live>
- API readiness: <http://127.0.0.1:8000/api/v1/health/ready>
- Swagger UI: <http://127.0.0.1:8000/api/docs>

The local values in `.env.example` are non-secret demo placeholders. A one-shot `migrate` service
runs migrations, bootstraps the limited `grc_nexus_app` database role and runs the idempotent
synthetic seed before the API starts. Only `migrate` receives the owner database URL. The API
container receives only the limited application role URL and checks at startup that its role is
not a superuser, cannot bypass RLS and does not own tenant tables. Compose uses `AUTH_MODE=dev`,
which is allowed only in local/test.

In the local Compose stack, open the administration, ISMS or risk screen and choose a Development
identity such as `dev-acme-admin` or `dev-globex-admin`. Invitation emails sent from the
Invitations screen appear in the Mailpit inbox at <http://127.0.0.1:8025>; no manual link copy is
needed.

Try the seeded tenant API with the development identity header:

```bash
curl -H "X-Dev-User: dev-acme-admin" http://127.0.0.1:8000/api/v1/organizations
curl -H "X-Dev-User: dev-globex-admin" http://127.0.0.1:8000/api/v1/organizations
```

Each user sees only their own organization. Stop the stack with `docker compose down`. Add `-v`
only if you want to delete the local database volume.

The API docs are on the API port. The web container proxies only `/api/v1/*` and serves the built
frontend under a strict Content Security Policy.

For detailed setup, configuration and troubleshooting, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Local development without app containers

Start PostgreSQL and the local Mailpit SMTP catcher with `docker compose up -d db mailpit`, then
run migrations, role bootstrap, seed and the API. Set `APP_PUBLIC_URL=http://127.0.0.1:5173` in
`.env` so invitation links point to the Vite dev server:

```bash
cp .env.example .env
cd apps/api
uv sync
uv run alembic upgrade head
uv run python -m app.db_bootstrap
uv run python -m app.seed
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log
```

`DATABASE_ADMIN_URL` is the database owner URL. Migrations, role bootstrap and seeding use it.
`DATABASE_URL` is the limited application role URL used by the API.

In a second terminal, run the frontend:

```bash
cd apps/web
npm ci
npm run dev
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` to `http://127.0.0.1:8000`.

## Checks

Backend, from `apps/api`:

```bash
uv sync
uv run ruff format --check .
uv run ruff check .
uv run mypy app
uv run bandit -c pyproject.toml -r app -q
uv run pytest -m "not integration"
uv run pip-audit
```

PostgreSQL integration tests need a dedicated test database. They run migrations, create a
non-owner test application role, reset tables per test and drop the schema inside that database.
Do not point them at a database you want to keep. The test database owner must be allowed to run
migrations and create roles:

```bash
TEST_DATABASE_URL="postgresql+asyncpg://grc_nexus:local_demo_only_change_me@127.0.0.1:5432/grc_nexus_test" \
  uv run pytest -m integration
```

Create the empty `grc_nexus_test` database first, for example:

```bash
docker compose exec db createdb -U grc_nexus grc_nexus_test
```

Frontend, from `apps/web`:

```bash
npm ci
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npm audit --audit-level=high
```

The CI workflow at `.github/workflows/ci.yml` runs these checks with a dedicated PostgreSQL
service, including the migration downgrade/upgrade cycle, synthetic seed idempotency, PostgreSQL
integration and security regression tests, the invitation OIDC, ISMS controls and release-candidate
browser smoke tests, and the Compose smoke test. It builds and scans the API and web images with
pinned Trivy 0.77.0 for fixed high/critical vulnerabilities, uploads CycloneDX SBOM artifacts,
checks tenant separation with the dev header and runs the database and object-storage backup and
restore drills, including encrypted backup files. Gitleaks scans Git history for secrets.
Dependabot checks GitHub Actions, npm, uv and Docker updates weekly.

### Local OIDC invitation browser smoke test

The browser smoke test starts a synthetic OIDC provider, a temporary dev API, an OIDC API and
Vite on free local ports. It creates a fresh synthetic invitation, accepts it through the real
`/invitations/accept` page, and checks the signed-in session, organization visibility and accepted
invitation status.

Use the local PostgreSQL database from `.env` (`DATABASE_URL` and `DATABASE_ADMIN_URL`). The script
runs migrations, role bootstrap and seed before the browser flow. Install Chromium for Playwright
once, then run:

```bash
cd apps/web
npx playwright install chromium
npm run smoke:invitation-oidc
```

Set `SMOKE_HEADED=1` to watch the browser. Each run creates unique synthetic smoke data in the
local database.

### Local ISMS controls browser smoke test

The ISMS smoke test starts a temporary dev API and Vite on free local ports. It selects the
`dev-acme-admin` development identity on `/controls`, creates a unique synthetic control, maps it
to `INC-01`, records an implementation assessment, updates the `INC-01` SoA entry, and verifies the
saved data through the API.

Use the local PostgreSQL database from `.env` (`DATABASE_URL` and `DATABASE_ADMIN_URL`). The script
runs migrations, role bootstrap and seed before the browser flow. Install Chromium for Playwright
once, then run:

```bash
cd apps/web
npx playwright install chromium
npm run smoke:isms
```

Set `SMOKE_HEADED=1` to watch the browser. Each run creates a unique synthetic control and updates
the synthetic `INC-01` SoA entry in the local database.

### Local release-candidate browser smoke test

The release-candidate smoke test starts a temporary dev API and Vite on free local ports. It checks
web-proxy authorization boundaries, the `/reports` dashboard, a KPI drill-down and CSV download for
`dev-acme-admin`, the read-only permission message for `dev-acme-member`, core register routes,
My Work quick-link gating and assigned actions, 390 px mobile layout with the navigation drawer and
focus return, the skip link, horizontal overflow and axe accessibility scans on `/reports` and
`/my-work`.

Use the local PostgreSQL database from `.env` (`DATABASE_URL` and `DATABASE_ADMIN_URL`):

```bash
cd apps/web
npx playwright install chromium
npm run smoke:release
```

Run the whole browser E2E suite (ISMS controls, invitation OIDC and release candidate) with
`npm run test:e2e`. Set `SMOKE_HEADED=1` to watch the browser.

### Local backup and restore drills

With the Compose stack running and application writers stopped, verify PostgreSQL backup and
restore into a disposable database:

```bash
docker compose stop api web
bash scripts/backup-restore-drill.sh
docker compose start api web
```

The script compares schema revision, forced RLS coverage and every public table row count, then
drops the disposable database. Repository backup scripts support encrypted database backups
(GPG recipient or passphrase file), optional encrypted-only rclone off-host copies, SHA-256
sidecars, retention and Prometheus textfile metrics; `scripts/backup-object-storage.sh` backs up
local paths, the Compose evidence volume or an rclone source into an archive, and
`scripts/restore-object-storage-drill.sh` verifies and compares archive contents. Rehearse an
existing encrypted backup with `DRILL_BACKUP_FILE=./backups/<file>.dump.gpg` on the database drill.
See [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) for the RPO/RTO worksheet, commands, recorded
drills and production limits. Monitoring and alert-routing examples are in
[deploy/monitoring/README.md](deploy/monitoring/README.md). CI runs encrypted database and object
backup/restore drills in the Compose smoke job. Real schedules, keys, off-host targets, monitoring
backends, paging and isolated production-like restore rehearsals require the target environment.

## Project structure

```text
.
├── apps/
│   ├── api/                 FastAPI app, Alembic migrations and backend tests
│   └── web/                 React app, design system and frontend tests
├── deploy/monitoring/       Example Prometheus, Alertmanager and Promtail configs
├── docs/
│   ├── decisions/           Architecture decision records
│   └── ...                  Product, architecture, security and operations guides
├── .github/workflows/ci.yml CI checks
├── compose.yaml             Local PostgreSQL, API and web services
├── .env.example             Local-only configuration placeholders
└── README.md
```

Backend modules live under `apps/api/app/modules/`. Phase 1 adds `organizations`, `identity` and
`audit` modules, and Phase 2 adds the `isms` module, plus shared tenant, permission, audit and
bootstrap code under `app/core/` and `app/`.

## Security baseline

- Tenant-owned access is checked by the backend and enforced by PostgreSQL RLS. The API uses a
  non-owner, non-superuser, `NOBYPASSRLS` application role and refuses to start with a role that
  bypasses RLS or owns tenant tables. The frontend is never the security boundary.
- RLS tenant settings are transaction-local (`app.tenant_id`, `app.user_id`) and do not persist
  across pooled connections. Tenant context policies take priority over the user's organization
  list policies, so a multi-organization user sees only the active tenant inside tenant routes.
- Configuration rejects `AUTH_MODE=dev` outside `local` and `test`, and rejects incomplete OIDC
  configuration. Outside `local`/`test`, OIDC issuer and redirect URLs require HTTPS and session
  cookies require `SESSION_COOKIE_SECURE=true`.
- `AUTH_MODE=disabled` rejects protected requests. `AUTH_MODE=oidc` validates state, PKCE, issuer,
  audience, signature, expiry, nonce and redirect configuration and fails closed on validation or
  provider failures (HTTP 401 or 503).
- Session cookies are HttpOnly and SameSite=Lax; only token hashes are stored in PostgreSQL.
  Unsafe cookie-authenticated requests require `X-CSRF-Token`. Session idle and absolute timeouts,
  logout and account deactivation revoke sessions.
- Configuration rejects wildcard or malformed CORS origins and non-PostgreSQL database URLs.
- API errors use one envelope without stack traces, exception text or echoed inputs.
- Logs use allowlisted fields and safe stack frames. Request IDs are validated before use.
- RBAC prevents self-suspension, self role changes and edits that remove permissions the caller
  does not hold. Callers cannot change permissions of a role assigned to their own membership.
- Invitations store only a SHA-256 hash of a single-use, expiring token. Create and resend only
  enqueue email in a tenant-scoped outbox; a background worker generates the raw token at delivery
  time and sends it only in the acceptance link by email. The outbox stores no raw token. Invitation
  email requests are rate limited per recipient address across organizations, with a resend
  cooldown; the limiter stores only a recipient hash. API responses never return the raw token and
  the administration screen does not receive or display it. The link puts the token in the URL
  fragment rather than its query string, and sends it to the invitation-login endpoint in a JSON
  body. It is never stored in browser storage. Only a verified identity-provider email matching a
  pending invitation can accept it. Invitation creation, resend, acceptance, revocation and expiry
  are audited. Bounce reports require the shared `X-Bounce-Secret` header and match the tenant,
  invitation and recipient; hard bounces suppress the address for future create and resend
  requests, soft bounces never downgrade a hard bounce, and bounce audit events contain no
  recipient email, token or SMTP text.
- ISMS catalog, controls, mappings, assessments, status history and SoA entries enforce tenant
  context with RLS. Global catalog rows are read-only for the application role. Control
  creation, updates, mappings, assessments and SoA changes validate same-tenant references and
  record audit events. SoA CSV export requires `soa.export` and is audited.
- Risk categories, risks, risk-control links, treatment plans and status history enforce tenant
  context with RLS and composite tenant foreign keys. Risk create/update, control link upsert and
  removal, and treatment create/update validate same-tenant references and record audit events.
- Audit events are append-only for the application role and tenant-scoped by RLS. The database
  checks that the actor user and actor membership match.
- The API container runs as a non-root user. Dependencies and container base images are pinned by
  lockfiles or tags.
- Secrets and attachment folders are ignored by Git. `.env.example` holds local placeholders only.

Phase 1 has minimal frontend login, logout, invitation management, invitation acceptance and
administration screens. Invitation email uses operator-configured SMTP; local Compose captures
messages in Mailpit. File storage and configured production identity provider onboarding are not
included. Do not expose this build to real data.

## Synthetic data

`python -m app.seed` is idempotent and refuses to run outside `local` and `test`. It records the
Phase 0 `foundation-scaffold` seed, a Phase 1 manifest, a Phase 2 manifest and a Phase 3 manifest.
The Phase 1 manifest creates:

| Organization slug | Users (development subjects) | Default roles |
| --- | --- | --- |
| `synthetic-acme` | `dev-acme-admin`, `dev-acme-member`, `dev-acme-auditor` | Organization Administrator, Member, Auditor |
| `synthetic-globex` | `dev-globex-admin`, `dev-globex-member` | Organization Administrator, Member |

The Phase 2 manifest (`phase2-controls-demo`) adds synthetic global frameworks and requirements,
demo controls with owners and mappings, assessments, status history and SoA entries for the demo
organizations, plus Phase 2 permission grants for the default roles. The Phase 3 manifest
(`phase3-risk-demo`, version `phase3.1`) adds risk categories, demo risks with inherent and
residual scores, control links, treatment plans and initial status history, plus Phase 3 risk
permission grants for the default roles. The Phase 4 manifests (`phase4-evidence-access` and
`phase4-document-access`) add evidence and document permission grants, the Phase 5 manifest
(`phase5-audits-actions-demo`, version `phase5.1`) adds synthetic audits, tests, findings,
actions and comments, and the Phase 6 manifest (`phase6-reporting-access`, version `phase6.1`)
adds the reporting permission grants. The dashboard reads these existing records; Phase 6 does
not duplicate demo data.

All emails use synthetic `.test` addresses. The development identity seam accepts `X-Dev-User`
with a synthetic subject only when `AUTH_MODE=dev` in local/test. Do not load real employee,
customer, supplier or infrastructure data.

## Known limitations

- Privacy Operations limitations: RoPA, DPIA, DSR, breach, transfer and consent registers are
  implemented with tenant RLS and audit events. DPA/template document analysis, automated
  regulatory notifications and legal determinations are not implemented. DSR deadlines are
  operator-configurable from 7 to 90 days (default 30) and are not legal advice.
- Integration Hub limitations: only the Generic REST connector makes live
  requests (allowlisted public https hosts, read-only GET, summary only). It supports OAuth2
  client-credentials tokens, bounded pagination, per-run rate limiting/429 retry and shared
  normalization; interactive OAuth authorization-code consent, provider-specific connectors,
  inbound webhooks and workflow triggers other than scheduled, manual and Integration Hub sync
  completion/failure are not implemented. Scheduled syncs require the separate worker to be
  running.
- Minimal frontend OIDC login, logout and invitation screens exist. Invitation email delivery
  uses SMTP; local Compose captures messages in Mailpit instead of delivering them externally.
  Production SMTP credentials and automatic relay bounce ingestion are not implemented; bounce
  reports use the authenticated webhook. The OIDC and invitation flows are tested with a
  synthetic provider; connect a real provider only in an approved environment.
- Tenant administration screens cover memberships, invitations, failed email addresses, roles
  and audit events. The ISMS
  workspace at `/controls` covers the Phase 2 catalog, controls, assessments and SoA. The risk
  register at `/risks` covers risk categories, scoring, risk-control links and treatment plans.
  The evidence register at `/evidence` and the controlled document register at `/documents` cover
  private versions, review/approval workflows and review-due indicators. The audit program at
  `/audits` and the action center at `/actions` cover audit plans, control tests, findings,
  closure review and corrective actions with comments, evidence links and due-date views. The
  executive dashboard at `/reports` and My Work at `/my-work` cover KPIs, drill-downs, metric
  definitions, CSV/PDF exports and report schedules. Scheduled runs are an operator CLI job, not
  a queue worker.
- Authentication endpoints have PostgreSQL-backed fixed-window rate limiting. Edge anomaly
  detection and WAF credential-stuffing rules are not provisioned. Staging and production
  environment templates exist, but provider-specific identity, SMTP and object-storage setup has
  not been validated outside local tests.
- The asset register and risk acceptance workflow are implemented; asset-to-control links and
  automated asset discovery are not. There is no self-service tenant provisioning workflow.
- ClamAV-compatible scanning is fail-closed outside local/test; infected uploads are stored in
  the isolated quarantine prefix with tenant-scoped metadata and an admin-only list/purge API.
  Automatic quarantine retention deletion is deferred.   Separate evidence-to-audit link records
  are deferred. Audit tests and actions can reference existing evidence records. Action closure
  approval is implemented through the separate `action.approve` permission; other approval
  workflows beyond the documented permissions are not implemented.
- Local Compose runs a local S3-compatible store (Silo, a MinIO-compatible community fork); the
  official `minio/minio` images are no longer published. Scheduled Integration Hub syncs and
  automation workflows use PostgreSQL `job_queue` and the separate `worker` service/CLI; there
  is no Redis. Invitation email still uses an in-process worker and a PostgreSQL outbox.
  Scheduled report exports remain an operator CLI job.
- CI builds the container images, scans fixed high/critical vulnerabilities with pinned Trivy
  0.77.0 and uploads CycloneDX SBOMs. The `0.7.0-rc.1` images passed the local Trivy scan.
- The local profile has no TLS terminator. HSTS is enabled only for staging and production
  configuration. Malware scanning and manual quarantine handling are implemented; automatic
  quarantine retention is not implemented. Audit outbox shipping (ADR-009) is implemented with
  local JSONL and HTTPS sinks, but no independent collector is provisioned or verified.
  Shell/navigation i18n is partial (`en`/`tr`); module pages remain English and there is no
  native mobile app.
- A disposable PostgreSQL restore drill passed locally and runs in CI. Production backup policy,
  RPO/RTO, object-storage backup, tenant provisioning and production monitoring remain open gates.
  Use synthetic demo data only; production rollout is not approved.

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) for the item-by-item triage register.

## Documentation

- [Product Requirements](docs/PRD.md)
- [Technical Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Security Model](docs/SECURITY_MODEL.md)
- [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md)
- [Threat Model](docs/THREAT_MODEL.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Operations and Monitoring Baseline](docs/OPERATIONS.md)
- [Backup and Restore](docs/BACKUP_RESTORE.md)
- [User Guide](docs/USER_GUIDE.md)
- [Administrator Guide](docs/ADMIN_GUIDE.md)
- [Known Limitations and Triage Register](docs/KNOWN_LIMITATIONS.md)
- [Accessibility Review](docs/ACCESSIBILITY.md)
- [Release Notes](docs/RELEASE_NOTES.md)
- [API Guide](docs/API.md)

Architecture decisions:

- [ADR-001: Modular monolith](docs/decisions/ADR-001-modular-monolith.md)
- [ADR-002: Shared database with RLS](docs/decisions/ADR-002-shared-database-rls.md)
- [ADR-003: OIDC identity seam](docs/decisions/ADR-003-oidc-identity.md)
- [ADR-004: Private object storage](docs/decisions/ADR-004-private-object-storage.md)
- [ADR-005: AI provider abstraction](docs/decisions/ADR-005-ai-provider-abstraction.md)
- [ADR-006: Deployment profiles](docs/decisions/ADR-006-deployment-profiles.md)
- [ADR-007: Domain model conflict resolutions](docs/decisions/ADR-007-domain-model-resolutions.md)
- [ADR-008: Upload quarantine flow](docs/decisions/ADR-008-upload-quarantine-flow.md)
- [ADR-009: Independent audit log store](docs/decisions/ADR-009-independent-audit-log-store.md)
