# GRC Nexus — Administrator Guide

**Applies to:** 0.7.0-rc.1 release candidate (synthetic data only)

This guide is for organization administrators and operators running the candidate. It is not a
production operations manual. Read [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) before exposing the
application beyond an approved internal review environment.

## 1. Local and staging environments

| Profile | Purpose | How to start |
| --- | --- | --- |
| Local Compose | Demo, development and automated smoke tests | Copy `.env.example` to `.env`, then `docker compose up --build -d` (see [DEPLOYMENT.md](DEPLOYMENT.md)). |
| Staging / release candidate | Internal review with synthetic or approved test data, external PostgreSQL, OIDC, SMTP and S3-compatible storage | Use `.env.staging.example` as the field reference with secrets from an approved store; run migrations separately with the admin database URL; never commit the real environment file. |
| Production | **Not approved** | Keep gated on organizational approval. Use `.env.production.example` only as a checklist template. |

Local Compose creates two synthetic organizations (`synthetic-acme`, `synthetic-globex`) and seeded
identities. In local/test only, `AUTH_MODE=dev` accepts `X-Dev-User`. The API refuses `dev` mode
in staging and production. Staging and production require HTTPS public URLs, OIDC settings, secure
cookies and STARTTLS/SSL SMTP.

Demo seeding and the local role bootstrap are restricted to local/test use. In deployed
environments, the approved DBA provisions the limited application role and migrations run as a
separate one-shot job with `DATABASE_ADMIN_URL`; the runtime API gets only `DATABASE_URL` for the
limited application role. The API verifies at startup that its role is not a superuser, cannot
bypass RLS and does not own tenant tables.

## 2. Organization and memberships

- Open **Administration → Memberships** with `user.read` to see members, their status and roles.
- A new user joins through an invitation; avoid creating shared accounts.
- Suspend or deactivate a membership to remove access. Status changes and role changes are audited.
- Administrators cannot suspend themselves, change their own role assignments in a way that
  removes permissions they hold, or grant permissions they do not possess.
- An invitation is bound to the invited email address and requires a verified OIDC email at
  acceptance. Invitation token values are never returned by the API or shown to administrators.

### Invitations and email delivery

Open **Administration → Invitations**:

1. Choose the role and enter the recipient email address. Creating an invitation only queues the
   email in the tenant outbox; the background worker generates the raw token at delivery time.
2. Each recipient address has a shared rate limit (`INVITATION_EMAIL_RATE_LIMIT_MAX_SENDS` in
   `INVITATION_EMAIL_RATE_LIMIT_WINDOW_SECONDS`) and a resend cooldown
   (`INVITATION_RESEND_COOLDOWN_SECONDS`). Resending rotates the token without extending expiry.
3. The invitation list shows delivery state. "SMTP accepted" means the relay accepted the message,
   not that the mailbox delivered it. Failed messages show hints and can be resent.
4. Use Revoke to invalidate a pending invitation. Expired, revoked and accepted invitations cannot
   be accepted again.
5. Configure the SMTP worker with `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, credentials and
   `EMAIL_FROM`. Local Compose captures email in Mailpit at `http://127.0.0.1:8025`.

### Bounce handling

- **Failed addresses** lists hard-bounced recipients and their suppression state. Hard bounces
  suppress future invitations and resends to that address in the organization. A user with
  `user.manage` can clear the block with a two-step confirmation; clearing is audited.
- Send bounce reports to `POST /api/v1/email/bounces` with a shared secret
  (`BOUNCE_WEBHOOK_SECRET`, minimum 16 characters) in `X-Bounce-Secret`, or configure HMAC signing
  (`BOUNCE_WEBHOOK_SIGNING_SECRET`, minimum 32 characters) with `X-Bounce-Timestamp` and
  `X-Bounce-Signature: sha256=<hex>`. The endpoint is disabled with HTTP 404 when no secret is set.
- Optional IMAP delivery-status ingestion uses the `BOUNCE_INBOX_*` settings. Do not enable it
  until the mailbox and credentials are approved.

## 3. Roles and permissions

Open **Administration → Roles** with `role.read`/`role.manage`.

- Seeded roles are **Organization Administrator**, **Auditor** and **Member**. Custom roles combine
  permissions from the permission catalog.
- Changes to role names, descriptions or permissions are audited. You cannot grant permissions you
  do not hold, and you cannot edit permissions of a role assigned to your own membership.
- `report.read` is a read-only reporting permission across control, risk, evidence, document,
  audit, finding and action data. `report.export` allows full-register CSV downloads. Recent
  dashboard activity additionally requires `audit.read`.
- `finding.close` is separate from audit-program management. `audit_program.manage` covers audit
  plans, scope, tests and findings; action owners can update their own action progress, comments
  and evidence links. `action.approve` decides pending corrective action closures; the requester
  cannot decide their own closure. Organization Administrator and Auditor receive it by default
  (seed manifest `phase15-action-approval-grants`; operator provisioning applies the same
  defaults).
- Follow-up permissions: `remediation.read` / `remediation.manage` control the Remediation SLA
  workspace; `framework.manage` controls framework versions and cross-framework mapping
  creation/review; `governance.read` / `governance.manage` control AI systems and regulatory
  updates. Organization Administrator receives all new codes; Auditor and Member receive
  `remediation.read` and `governance.read` (seed manifest `phase13-followup-grants`; operator
  provisioning applies the same defaults).
- Phase 8 permissions: `asset.read` / `asset.manage` control the asset register and risk-to-asset
  links; `risk.accept` decides risk acceptance requests (a requester cannot approve their own
  request); `approval.decide` opens the approval queue and records decisions; `report.schedule`
  manages scheduled exports; `vendor.read` / `vendor.manage` control the vendor risk register and
  assessments; `ai.use` allows AI draft requests. `report.export` also allows dashboard PDF
  downloads. Seeded default roles get sensible read/manage grants; adjust custom roles in Roles.
- Review role assignments when someone changes duties. Membership and role changes take effect on
  the next request; sessions are revoked when an account is disabled.

## 4. Audit events

Users with `audit.read` can open **Administration → Audit events**. Events are tenant-scoped,
read-only from the application, and list actor, action, entity and safe metadata. Very large event
lists are loaded in pages; sensitive contents such as token values, descriptions, comments and
closure notes are excluded from metadata. Export audit events and application logs to an approved
external store before production use (see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).

## 5. Operations and maintenance

### Version and health

- The release version is in `VERSION`. `/api/v1/health/live` reports the runtime service version
  (`0.7.0-rc.1`) and `/api/v1/health/ready` checks PostgreSQL.
- `/api/v1/health/metrics` returns invitation email counters, `operations` counters
  (integration sync, automation run, job, audit shipper and remediation escalation failures) and
  alert codes (`high_bounce_rate`, `repeated_delivery_failures`, `background_job_failures`,
  `audit_shipping_failures`). Thresholds come from `OPS_ALERT_*` settings.
- `/api/v1/health/metrics/prometheus` returns Prometheus text format with build info, database
  readiness, email counters, operations counters and alerts. It contains no tenant or personal
  data.
- Follow [OPERATIONS.md](OPERATIONS.md) for the monitoring baseline, logs, request IDs and incident
  handling.

### Phase 8 features

- **Assets:** `/assets` lists, searches and creates/updates assets. Risks can reference an asset.
- **Vendors:** `/vendors` manages suppliers and their assessments.
- **Notifications and approvals:** `/notifications` shows your in-app notifications and lets any
  active member request an approval for an existing record. Approvers with `approval.decide` use
  the approval queue; self-approval is blocked and decisions notify the requester.
- **Risk acceptance:** request an acceptance on a risk with `risk.manage` and decide it with
  `risk.accept` (API; approval sets the risk status to `accepted` and records history).
- **Reporting:** `/reports` adds a dashboard PDF download and schedule management. Run scheduled
  exports with `python -m app.report_scheduler` from a controlled job (admin DB URL and
  `REPORT_EXPORT_DIR`); it writes CSV/PDF files and records each run. There is no email delivery.
- **AI drafts:** `/ai` creates a cited draft from records the user may read. It is disabled by
  default (`AI_ENABLED=false`), returns `503 ai_disabled`, stores only `ai_drafts` rows and never
  changes source records.
- **Tenant provisioning:** operators run `python -m app.provision` with the organization and first
  admin details, using the admin database URL. See [DEPLOYMENT.md](DEPLOYMENT.md) Section 4.2.
- **Security gates:** authentication entry points (login, invitation login, callback, session and
  logout) use PostgreSQL rate limiting; uploads are scanned before storage (ClamAV required
  outside local/test, fail-closed). Infected uploads are rejected, isolated under the quarantine
  prefix and listed at `/api/v1/organizations/{org}/quarantine` (`quarantine.read` for
  Administrator/Auditor). Administrators with `quarantine.manage` can purge an item (blob
  deleted, register row kept as `purged`); no download is offered. Optional audit log shipping
  emits safe fields on logger `grc_nexus.audit.ship`; durable outbox shipping is implemented
  with `python -m app.audit_shipper` as described in Section 13 and
  [ADR-009](decisions/ADR-009-independent-audit-log-store.md). No external collector is
  provisioned yet.

### Database migrations

- Local Compose: the one-shot `migrate` service runs `alembic upgrade head`,
  `python -m app.db_bootstrap` and the synthetic seed before the API starts.
- Deployed environments: run `alembic upgrade head` as a one-shot job with the owner/admin URL;
  never place `DATABASE_ADMIN_URL` in the runtime API environment. Provision the runtime role with
  `python -m app.db_bootstrap` using the admin URL if the role does not exist. The current head is
  `0023_upload_quarantine`.
- Never edit migration history of a database that contains data you need. Take and verify a backup
  before an upgrade.

### Backup, restore and drills

Read [BACKUP_RESTORE.md](BACKUP_RESTORE.md). A custom-format `pg_dump` covers PostgreSQL tables and
data, including tenant data, audit events, quarantine metadata and schema revision. It does
**not** include evidence, document or quarantined file bytes in S3 or the local filesystem
volume; back those up separately. Run the
disposable restore drill from the repository root after stopping application writers:

```bash
docker compose stop api web
BACKUP_MODE=compose BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh
bash scripts/backup-restore-drill.sh
docker compose start api web
```

The backup script writes a SHA-256 sidecar and prunes backups older than
`BACKUP_RETENTION_DAYS` (default 14). Use direct mode with `BACKUP_DATABASE_URL` for external
PostgreSQL. For encrypted and off-host backups, set `BACKUP_ENCRYPTION=gpg` with
`BACKUP_GPG_RECIPIENT` or `BACKUP_GPG_PASSPHRASE_FILE`, and optionally
`BACKUP_OFFSITE_REMOTE` (rclone, encrypted backups only). Back up object storage separately with
`scripts/backup-object-storage.sh` (`path`, `compose-volume` or `rclone` source mode) and verify
archives with `scripts/restore-object-storage-drill.sh`. To rehearse restoring an existing
backup file, set `DRILL_BACKUP_FILE` on `scripts/backup-restore-drill.sh`; `.dump`, `.sql.gz` and
`.gpg` inputs are supported. The scripts write Prometheus textfile metrics on success
(`BACKUP_METRICS_FILE`); see [BACKUP_RESTORE.md](BACKUP_RESTORE.md) for exact commands, RPO/RTO
worksheet and recorded drills.

Validate a staging deployment with `scripts/validate-staging.sh`: set
`STAGING_API_URL` and `STAGING_WEB_URL` (or `APP_PUBLIC_URL`) and run it in the staging operator
context; it checks configuration guards, API/web security headers, disabled API docs, metrics,
the unauthenticated auth gate and the OIDC login redirect without printing secrets. It does not
replace a real OIDC sign-in, SMTP delivery, S3 upload or backup/restore rehearsal in staging.

CI runs encrypted database/object backup and restore drills in the Compose smoke job. Monitoring
examples live in `deploy/monitoring/`. Production backup schedule, encryption key custody,
off-host storage, monitoring/paging and RPO/RTO must be agreed and validated by the deploying
organization.

### Scans and release gates

CI runs Python and Node dependency audits, Bandit, Gitleaks, the security regression suite, Trivy
image scans (fixed high/critical vulnerabilities fail the job) and generates CycloneDX SBOMs.
Upgrade base images and dependencies when scans fail, rebuild, and record any risk decision in
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). Do not suppress a critical or high finding without a
written triage decision.

### Data retention and synthetic data

- Use synthetic data only in this candidate. Never copy real evidence, personal data or production
  backups into the RC environment.
- Email data retention cleanup uses `EMAIL_DATA_RETENTION_DAYS`; active bounce suppressions and
  aggregate metrics are kept.
- When disposing of a local demo, run `docker compose down -v` only with confirmation that local
  synthetic data and volumes are no longer needed.

## 6. Emergency actions

- **Suspected account compromise:** suspend the membership in **Memberships**, which blocks access
  on the next request, and deactivate the account if supported by the identity provider; rotate any
  affected SMTP/OIDC/S3 credentials out of band.
- **Email abuse or relay failure:** disable or correct SMTP settings, review failed addresses and
  bounce reports, and check `/api/v1/health/metrics` alerts.
- **Database unavailable:** readiness returns 503. Keep API instances out of rotation, check
  PostgreSQL health and network access, and restore from backup only after the approved incident
  procedure.
- **Suspected data tampering:** preserve logs and audit exports, restrict access, then restore from
  a trusted verified backup into an isolated environment for investigation.

## 7. Integration Hub

The `/integrations` workspace shows the connector catalog, tenant connections and sync history.
Users need `integration.read` to view the hub and `integration.manage` to add, edit, test or
synchronize connections (Organization Administrator has both; Auditor and Member are read-only).

- Configure `INTEGRATION_ENCRYPTION_KEY` (base64-encoded 32 random bytes) before storing
  credentials. Without it, credential-bearing requests return HTTP 503 and no secret is saved.
- For rotation, set `INTEGRATION_ENCRYPTION_KEYS` to `id:base64key` entries containing both the
  old and new keys (each 32 bytes; IDs are short ASCII tokens), leave the legacy variable set
  only if needed, and set `INTEGRATION_ACTIVE_KEY_ID` to the new ID. New credentials use the
  active key; existing ones decrypt with their stored `credentials_key_id`. Run
  `uv run --no-sync python -m app.rotate_integration_keys --dry-run` first, then run it without
  `--dry-run`. The CLI needs `DATABASE_ADMIN_URL` with RLS bypass and re-encrypts per tenant.
- Optional sync schedules: set `sync_interval_minutes` (5–10080) on create/update; the API
  records `next_sync_at` and the worker enqueues due syncs. Active integrations only.
- Only `generic-rest` makes real requests. Add approved hostnames to
  `INTEGRATION_ALLOWED_HOSTS`; requests require https and hosts must resolve only to public IP
  addresses. Requests time out after `INTEGRATION_HTTP_TIMEOUT_SECONDS`; responses over
  `INTEGRATION_MAX_RESPONSE_BYTES` are rejected and redirects are refused.
- Generic REST authentication is one of: bearer token, API key, basic auth, OAuth2 client
  credentials (`oauth_client_id`, `oauth_client_secret`, `oauth_token_url`, optional
  `oauth_scope`), or OAuth2 authorization code (the same fields plus `oauth_authorization_url`).
  The authorization and token URLs must be https, allowlisted and public. In client-credentials
  mode the token is fetched at test/sync time and never returned.
- Interactive OAuth authorization code: set `oauth_client_id`, `oauth_client_secret`,
  `oauth_authorization_url`, `oauth_token_url` and optional `oauth_scope`, then open the
  integration in `/integrations` and select **Connect OAuth**. Register the provider redirect URI
  `{APP_PUBLIC_URL}/api/v1/integrations/oauth/callback` exactly and add the authorization host to
  `INTEGRATION_ALLOWED_HOSTS`. The flow uses PKCE S256, a single-use state valid for
  `INTEGRATION_OAUTH_STATE_TTL_SECONDS` (default 600, range 60–1800) and an HttpOnly browser-bound
  transaction cookie. The callback re-checks that the initiating user and membership are active
  and still have `integration.manage`. Access and refresh tokens are stored encrypted, never
  shown in API responses or audit logs, and refreshed before test/sync when near expiry. Testing
  or syncing before consent returns HTTP 409 `integration_oauth_required`. Changing stored
  credentials or the base URL clears consent, so reconnect afterwards. Limits: only `generic-rest`
  supports this flow; simulated connectors have no interactive consent; OAuth discovery, dynamic
  client registration, token revocation and introspection and per-user delegated consent are not
  implemented.
- Pagination follows `Link: rel="next"` headers or JSON next-link fields only on allowlisted
  public hosts, up to `INTEGRATION_MAX_PAGES` and `INTEGRATION_MAX_RECORDS`. A request limiter
  applies `INTEGRATION_RATE_LIMIT_PER_MINUTE` between pages and retries HTTP 429 once, waiting at
  most `INTEGRATION_MAX_RETRY_AFTER_SECONDS`. Sync summaries report pages, truncation and the
  canonical normalized fields (`external_id`, `title`, `status`, `owner`, `updated_at`,
  `attributes`) without storing raw records.
- All other connectors are simulation shells. Their test and sync results are marked
  "Simulation only" / "Not verified" and never prove real connectivity or permissions.
- Rotate credentials with the Edit form (leave fields blank to keep the stored values, or tick
  "Remove stored credentials"). Changing the base URL clears stored credentials; enter them again
  to connect the integration to the new host. Credential values are never displayed again or
  written to audit metadata. Reconnect OAuth after changing credentials or clearing them.

## 8. Privacy Operations

The `/privacy` workspace contains records of processing activities (RoPA), DPIAs and data subject
requests. Users need `privacy.read` to view the workspace and `privacy.manage` to add or change
records (Organization Administrator has both; Auditor and Member are read-only).

- Link a processing activity to an active member owner and, where relevant, to a vendor from the
  shared vendor register. Vendor links are tenant-scoped.
- A DPIA cannot be approved or rejected without a recorded DPO opinion. This is an application
  control, not a legal determination.
- Data subject requests store a due date from the received date. The UI/API accepts `due_days`
  from 7 to 90 (default 30). Overdue status is shown while the request is open. Completing a
  request requires a resolution summary; closing sets the completion time and reopening clears
  it.
- Breach, international transfer and consent registers track statuses, owners and key dates.
  They are operational registers, not legal determinations.
- The workspace does not send notifications to supervisory authorities. All demonstration rows
  are synthetic and must not be replaced with real personal data in shared environments.

## 9. Automation Engine

The `/automations` workspace lists built-in workflow templates, tenant workflows and logged runs.
Users need `automation.read` to view the workspace and `automation.manage` to create or change
workflows, run workflows manually and retry failed runs (Organization Administrator has both;
Auditor and Member are read-only).

- Workflows are created from templates. The template fixes the trigger and steps; each workflow
  has its own name, active/inactive status, optional integration scope (sync triggers only) and
  notification recipient (default: the workflow creator).
- Templates use real in-app actions: count inactive Integration Hub connections and create an
  in-app notification for the recipient in the existing notifications workspace. No external
  service is contacted by the Automation Engine.
- Active sync-triggered workflows run automatically after a committed Integration Hub sync run.
  Scope a workflow to one integration or leave the scope empty to match every integration in the
  organization. Inactive workflows never run automatically or manually.
- Every run stores its trigger, safe trigger snapshot, step log, duration and outcome. A failed
  step marks the run as failed and records the error on the run and step; later steps are logged as
  skipped. Retry creates a new attempt linked to the failed run and uses the original trigger
  snapshot. Only failed runs can be retried, and the workflow must be active.
- Schedules are supported: create a workflow with `trigger_type=scheduled` and
  `schedule_interval_minutes` (5–10080). The worker enqueues due active scheduled workflows and
  executes them with the creator's current roles. Manual runs remain limited to manual
  templates. Approval steps, arbitrary actions and external service calls are not implemented.

## 10. Remediation SLA

The `/remediation` workspace lists overdue escalations. Reads need `remediation.read`; scanning
and status changes need `remediation.manage` (Organization Administrator; Auditor and Member
are read-only).

- **Scan overdue items** checks overdue corrective actions, open data subject requests,
  DPIA/processing-activity reviews and vendor reviews. Each source and due date creates at most
  one escalation. The API accepts an optional `as_of` date; the UI defaults to today.
- Update status to `open`, `notified` or `resolved`. Resolving sets `resolved_at`; reopening
  clears it. Mutations are audited. No external notifications are sent automatically.

## 11. Framework versions and governance

- **Framework versions:** users with `framework.read` view versions under `/framework-versions`;
  `framework.manage` creates versions (`draft`, `active`, `retired`) with effective dates,
  source reference and change summary. Labels are unique per framework.
- **Cross-framework mappings:** create `equivalent`, `partial` or `related` mappings between two
  requirements; they start `pending` and require a one-time review (`approved` or `rejected`;
  rejection requires a note). Only `framework.manage` can create or review.
- **AI systems and regulatory updates:** `/governance` uses `governance.read` and
  `governance.manage` to maintain an AI inventory (lifecycle, risk classification, screening,
  oversight, data categories, owner) and a manual regulatory update register. These are
  registers, not automated regulatory feeds or legal advice.

## 12. Durable jobs and worker

- Scheduled Integration Hub syncs and scheduled automation workflows are queued in the
  tenant-scoped `job_queue` table. The API exposes read-only `GET /api/v1/jobs` (`automation.read`)
  and the `/automations` page shows job history.
- Run the worker as a separate process: `uv run --no-sync python -m app.worker` (continuous) or
  `... --once` for a single pass. It requires `DATABASE_ADMIN_URL` with RLS bypass to enumerate
  tenants and uses the limited `DATABASE_URL` role inside each tenant context. In local Compose
  the `worker` service runs it.
- Worker poll/batch settings: `WORKER_POLL_INTERVAL_SECONDS` (default 5), `WORKER_BATCH_SIZE`
  (default 20) and `JOB_MAX_ATTEMPTS` (default 5). Failed jobs retry with backoff and record a
  bounded error; no credential fields are accepted in job payloads.

## 13. Audit outbox shipping (ADR-009)

- Migration `0033_audit_shipping` creates `audit_outbox` and a `SECURITY DEFINER` trigger on
  `audit_events`. The runtime app role has no direct grants on the outbox; an operator process
  with an RLS-bypass `DATABASE_ADMIN_URL` claims rows per tenant with leases.
- Run `uv run --no-sync python -m app.audit_shipper` as a controlled process (the continuous
  loop requires `AUDIT_SHIPPER_ENABLED=true`), or use `--once` for one batch per tenant. Local
  Compose provides an opt-in `audit-shipper` profile that writes JSONL to a volume.
- Configure `AUDIT_SHIPPER_URL` (HTTPS only) and optionally `AUDIT_SHIPPER_TOKEN` (Bearer) for
  a collector. When URL is empty, the shipper appends JSONL to `AUDIT_SHIPPER_FILE_PATH`.
  Other settings: `AUDIT_SHIPPER_BATCH_SIZE` (100), `AUDIT_SHIPPER_LEASE_SECONDS` (60) and
  `AUDIT_SHIPPER_TIMEOUT_SECONDS` (10). Failures retry with backoff up to 10 attempts, then
  become `dead_letter`; `audit_shipper_failures_total` and alert `audit_shipping_failures`
  surface failures. Delivery is at-least-once; no collector is selected or provisioned yet.

## 14. Search, import/export and interface language

- **Global search** at `/search` calls `GET /api/v1/search` and only returns record groups the
  caller has read permission for. It is a bounded lookup, not a full-text analytics index.
- **CSV import / XLSX export:** `/controls` and `/risks` expose dry-run/commit CSV import panels
  with row-level errors and download XLSX templates/exports. Imports need `control.manage` or
  `risk.manage`; templates/exports need the matching read permission. Limits: 256 KiB and
  500 rows per import.
- **Interface language:** the shell, navigation and common labels support English and Turkish
  with a topbar toggle persisted in browser local storage. Module page content remains English;
  this is a partial i18n foundation, not a fully translated product or native mobile app.
