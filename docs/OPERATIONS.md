# GRC Nexus — Operations, Monitoring and Rollback Baseline

**Applies to:** working tree after 0.7.0-rc.1, Alembic head `0035_oauth_authorization_code`

**Scope:** local Compose profile, repository-side backup/restore helpers and deployment profiles
described in [DEPLOYMENT.md](DEPLOYMENT.md). No production monitoring backend, paging account,
backup schedule, off-host target or isolated production-like restore environment is provisioned.

## 1. Health endpoints

| Endpoint | Purpose | Success | Notes |
| --- | --- | --- | --- |
| `GET /api/v1/health/live` | API process liveness | HTTP 200 `status: "ok"` | Returns service name and version. Does not touch the database. |
| `GET /api/v1/health/ready` | API and PostgreSQL readiness | HTTP 200 `status: "ready"`, `checks.database: "ok"` | HTTP 503 with `not_ready` when PostgreSQL is unavailable. |
| `GET /api/v1/health/metrics` | Durable aggregate email counters and alert codes | HTTP 200 | No tenant, recipient or token labels. Supported by PostgreSQL. |
| `GET /api/v1/health/metrics/prometheus` | Prometheus text exposition | HTTP 200 `text/plain; version=0.0.4` | Build info, database readiness, email counters, operational alert gauges. No tenant or personal data. |
| `GET /healthz` (web) | nginx and static web process | HTTP 200 `ok` | Served by the web container; does not check the API. |

### Suggested probe configuration

- API liveness: path `/api/v1/health/live`, period 10s, timeout 2s, failure threshold 3, initial
  delay 20s.
- API readiness: path `/api/v1/health/ready`, period 10s, timeout 5s, failure threshold 3, initial
  delay 20s. Do not send traffic to an instance that returns 503.
- Web liveness: path `/healthz`, period 10s, timeout 2s, failure threshold 3.
- The Compose definitions in `compose.yaml` use the same probes for local use.

## 2. Metrics and alert signals

`GET /api/v1/health/metrics` returns the `invitation_email` counters:

| Counter | Meaning |
| --- | --- |
| `send_total` | Email jobs requested. |
| `sent_total` | Messages accepted by the SMTP relay. |
| `resend_total` | Resend requests processed. |
| `cancelled_total` | Messages cancelled before sending. |
| `failed_total` | Delivery attempts that failed. |
| `retry_total` | Retries scheduled for temporary failures. |
| `bounced_total` | Hard and soft bounce reports recorded. |

The response also includes an `operations` object with durable counters shared by API and worker
processes:

| Counter | Meaning |
| --- | --- |
| `integration_sync_failures_total` | Integration Hub syncs that ended in failure. |
| `automation_run_failures_total` | Automation workflow job attempts that failed in the worker. |
| `job_failures_total` | Background job attempts that failed (including attempts later retried). |
| `audit_shipper_failures_total` | Audit outbox batches that failed delivery. |
| `remediation_escalations_total` | Counts escalation rows created by remediation scans. |

The response also includes an `alerts` array derived from configuration thresholds:

- `high_bounce_rate`: `bounced_total / sent_total >= OPS_ALERT_BOUNCE_RATE` once
  `sent_total >= OPS_ALERT_MIN_SAMPLES`.
- `repeated_delivery_failures`: `failed_total >= OPS_ALERT_FAILED_THRESHOLD`.
- `background_job_failures`: `operations.job_failures_total >= OPS_ALERT_FAILED_THRESHOLD`.
- `audit_shipping_failures`: `operations.audit_shipper_failures_total >= OPS_ALERT_FAILED_THRESHOLD`.
- `OPS_ALERT_STUCK_SECONDS` is the threshold for stuck email work; workers also log stuck jobs.

Example:

```bash
curl -fsS http://127.0.0.1:8000/api/v1/health/metrics
```

Scrape or poll the endpoint every 30–60 seconds in an approved monitoring environment. The
counters are durable in PostgreSQL and shared by API processes, so they survive restarts. They are
not a replacement for host, database, queue or HTTP latency metrics.

### Prometheus text metrics

`GET /api/v1/health/metrics/prometheus` returns `text/plain; version=0.0.4` with no tenant or
personal data:

- `grc_nexus_build_info{service=...,version=...}`.
- `grc_nexus_database_ready` (`1` ready, `0` not ready).
- Durable `grc_nexus_invitation_email_*` counters (`send_total`, `sent_total`, `resend_total`,
  `cancelled_total`, `failed_total`, `retry_total`, `bounced_total`).
- Durable `grc_nexus_operations_<counter>` counters (`integration_sync_failures_total`,
  `automation_run_failures_total`, `job_failures_total`, `audit_shipper_failures_total`,
  `remediation_escalations_total`).
- `grc_nexus_operational_alert{alert="..."} 1` for each active alert code.

```bash
curl -fsS http://127.0.0.1:8000/api/v1/health/metrics/prometheus
```

### Backup textfile metrics

The backup scripts write Prometheus textfile metrics atomically only after a successful backup,
checksum sidecar and optional off-host copy:

| Metric prefix | Producer | Meaning |
| --- | --- | --- |
| `grc_nexus_database_backup_last_success_timestamp_seconds` | `scripts/backup-database.sh` | Unix time of the last successful database backup. |
| `grc_nexus_database_backup_last_size_bytes`, `..._last_duration_seconds` | `scripts/backup-database.sh` | Size and duration of the last successful database backup. |
| `grc_nexus_object_backup_last_success_timestamp_seconds` | `scripts/backup-object-storage.sh` | Unix time of the last successful object-storage backup. |
| `grc_nexus_object_backup_last_size_bytes`, `..._last_duration_seconds` | `scripts/backup-object-storage.sh` | Size and duration of the last successful object-storage backup. |

Set `BACKUP_METRICS_FILE` for each job to distinct files in the directory read by the
node_exporter textfile collector. A failed job does not refresh the timestamp (and does not delete
an old metric file); alert on backup job failure logs in addition to the stale/missing rules.
Point `BACKUP_METRICS_FILE` outside the local backup directory if the backup directory is not
writable by the monitoring collector user, or make it readable (the script writes mode 640).

### Monitoring configuration examples

[`deploy/monitoring/`](../deploy/monitoring/README.md) contains examples you can adapt in the
approved monitoring environment:

| File | Contents |
| --- | --- |
| `prometheus.yml.example` | API scrape job for `/api/v1/health/metrics/prometheus`, node_exporter host job for backup textfile metrics, optional TLS probe example. |
| `alerts.yml` | `GrcNexusApiDown`, `GrcNexusDatabaseNotReady`, `GrcNexusOperationalAlert`, `GrcNexusDatabaseBackupStale`, `GrcNexusDatabaseBackupMetricsMissing`, `GrcNexusObjectBackupStale`, `GrcNexusObjectBackupMetricsMissing`; commented TLS-expiry rules. |
| `alertmanager.yml.example` | Placeholder critical/warning routing, webhook receiver examples and inhibition rules. |
| `promtail.yml.example` | Docker Compose log collection example with JSON field parsing for API logs. |

These are examples only. The example backup rules use a 26-hour stale threshold for a daily
schedule. Set thresholds from the approved RPO/RTO and confirm alert delivery with a test
notification; do not treat the example values as agreed targets. All hostnames and receiver URLs
are placeholders and contain no secrets.

### Security gate signals

- Auth rate limiting (`AUTH_RATE_LIMIT_*`) uses PostgreSQL table `api_rate_limits`. Alert on 429
  spikes in access logs; keys are hashed and contain no raw tokens or emails.
- Upload scanning uses `MALWARE_SCANNER_BACKEND=clamav` outside local/test. `malware_detected`
  (422) means the file was rejected as a version and stored in the quarantine prefix with a
  `quarantined_uploads` row; `malware_scanner_unavailable` (503) means nothing was stored. Alert
  on scanner outages and monitor quarantine volume/age.
- Quarantine triage: an Administrator (or Auditor for read-only) can list
  `GET /api/v1/organizations/{org}/quarantine` and purge with `POST .../quarantine/{id}/purge`.
  Purging deletes the blob and keeps the row as `purged`. Check that backups include the same
  private storage backend and quarantine prefix, and restrict access to that prefix to operators.
  Automatic expiry is not implemented; define a manual or external retention procedure.
- Set `AUDIT_SHIPPING_ENABLED=true` to emit safe audit fields on logger `grc_nexus.audit.ship`.
  This stdout stream is best-effort; durable shipping uses the `audit_outbox` table, trigger and
  `python -m app.audit_shipper` CLI described below.
  Collect that stream in an approved append-only store; it contains identifiers and actions, not
  secrets or raw request bodies. This stdout path is best-effort. Durable outbox shipping is
  implemented by the `audit_outbox` trigger and `python -m app.audit_shipper` (ADR-009); no
  external collector is provisioned yet, and outbox lag/dead-letter gauges are future work.

## 3. Logs and request correlation

- The API emits JSON logs to stdout with allowlisted fields. Request completion logs include the
  request path, method, status code, duration and `request_id`; stack frames are reduced to safe
  summaries for handled errors.
- `X-Request-ID` is accepted only when it matches a short safe token pattern; otherwise the API
  generates a 32-character hexadecimal ID. The response always carries `X-Request-ID`.
- Access logs from uvicorn are disabled; the request middleware emits one structured completion
  log per request.
- Do not log credentials, invitation tokens, raw request bodies, file bytes or session cookies.
  Candidate logs are for synthetic demo use only.

In Compose, inspect logs with:

```bash
docker compose logs --no-color -f api
docker compose logs --no-color -f web
```

For a deployed environment, forward API/web/database logs to the approved log backend using the
example in `deploy/monitoring/promtail.yml.example` or the platform's native collector. Keep
`request_id`, tenant identifiers, user identifiers, email addresses and request bodies out of
indexed labels. Log-shipping credentials belong in the secret manager. No Loki/log backend is
provisioned by this repository.

## 4. Monitoring baseline and suggested responses

| Signal | Source | Suggested baseline | First response |
| --- | --- | --- | --- |
| API process down | `up{job="grc-nexus-api"} == 0`, liveness probe or container state | 3 consecutive failures or scrape failure for 2 minutes | Restart the instance, inspect startup logs, proxy and configuration. |
| Database unavailable | `grc_nexus_database_ready == 0`, readiness probe returns 503 | 1–2 minutes | Check PostgreSQL availability, credentials, connection limits and network. Keep the instance out of rotation. |
| API 5xx rate | structured request logs or reverse-proxy metrics | > 1% over 5 minutes, or any sustained 5xx | Inspect request IDs, logs and recent deployment; roll back if correlated with a release. |
| API latency | request duration logs or proxy metrics | p95 > 2s over 10 minutes | Check database health, locks and host resources. |
| Authentication and authorization failures | reverse-proxy logs and audit events | Spike over baseline | Investigate rate-limit/credential-stuffing signals (see production gate KL-01). |
| Email failures | `/health/metrics` and worker logs | `repeated_delivery_failures` or `high_bounce_rate` alert (`GrcNexusOperationalAlert`) | Check SMTP connectivity, credentials, sending domain and bounce reports. |
| Stuck email work | API logs (`stuck` job warning / `OPS_ALERT_STUCK_SECONDS`) | Any warning | Check worker loop, database locks and SMTP timeout settings. |
| Container restarts | orchestrator or Docker | Any repeated restart | Inspect container logs and health checks; verify memory/CPU limits. |
| Disk and storage capacity | host/volume monitoring | > 80% warning, > 90% critical | Expand storage or clean temporary data; verify backup space. |
| TLS certificate expiry | external probe (optional blackbox example) | 30 days warning, 7 days critical | Renew certificate and verify chain and HSTS in staging/production. |
| Database backup age | `grc_nexus_database_backup_last_success_timestamp_seconds` | Example 26 hours warning/critical for a daily policy; set from approved RPO | Check the backup job, GPG key/passphrase access, checksum and off-host copy; run a verified backup. |
| Object-storage backup age | `grc_nexus_object_backup_last_success_timestamp_seconds` | Example 26 hours for a daily policy; set from approved RPO | Check the object backup job, storage access, checksum and off-host copy; run a verified backup. |
| Backup metrics missing | `absent(...)` alert rules | 1 hour | Check the backup job and node_exporter textfile collector directory/permissions. |
| Restore drill | scheduled drill records | At least monthly and before release (to be agreed) | Run `scripts/backup-restore-drill.sh` and `scripts/restore-object-storage-drill.sh` (or environment equivalents) and record results. |
| Dependency, secret or image scan failure | CI job result | Any failure | Triage by severity, patch and rebuild; record exceptions in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). |
| Audit event integrity | audit export or database review | Unexpected owner-level changes | Escalate as a security incident; restore from a trusted backup if tampering is suspected. |

## 5. Backup and restore operations

Use [BACKUP_RESTORE.md](BACKUP_RESTORE.md) for the full settings table, recorded drills and
production limits. Repository scripts:

| Script | Purpose |
| --- | --- |
| `scripts/backup-database.sh` | Database dump with SHA-256 sidecar, retention, optional GPG encryption, rclone off-host copy (requires GPG) and Prometheus textfile metrics. |
| `scripts/backup-object-storage.sh` | Object-storage archive from local path, Compose volume or rclone source, with GPG, off-host copy, metrics and local retention. |
| `scripts/backup-restore-drill.sh` | Disposable PostgreSQL restore drill: fresh dump or existing `.dump`/`.sql.gz`/`.gpg` backup file, checksum verification, decrypt, revision/RLS/row-count checks. |
| `scripts/restore-object-storage-drill.sh` | Disposable object archive verification: sidecar check, decrypt, extract and optional path/SHA-256 comparison. |

Local drill sequence with writers stopped:

```bash
docker compose stop api web

# Encrypted database backup, then rehearse restoring that existing file.
umask 077
BACKUP_MODE=compose BACKUP_ENCRYPTION=gpg \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh
DRILL_BACKUP_FILE="$(ls -1t ./backups/grc_nexus_*.dump.gpg | head -1)" \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
  bash scripts/backup-restore-drill.sh

# Object archive from a local Compose volume, then verify it.
BACKUP_STORAGE_MODE=compose-volume BACKUP_ENCRYPTION=gpg \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
BACKUP_DEST_DIR=./backups bash scripts/backup-object-storage.sh
OBJECT_BACKUP_FILE="$(ls -1t ./backups/object_storage_*.tar.gz.gpg | head -1)" \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
  bash scripts/restore-object-storage-drill.sh

docker compose start api web
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

The database drill creates a temporary database, restores and compares schema revision, forced
RLS coverage and public table row counts (when source comparison is enabled), then drops the
temporary database. The object drill extracts only into a temporary directory removed on exit.
For production, use `BACKUP_OFFSITE_REMOTE` with `rclone`, an approved destination and
`BACKUP_METRICS_FILE` under the node_exporter textfile collector; see
[`deploy/monitoring/README.md`](../deploy/monitoring/README.md). These scripts do not configure
schedules, off-host credentials, key custody, remote retention or production restore access.

Object storage is not included in a PostgreSQL dump. The local Compose stack uses Silo for
development; production must use an approved private store with its own versioning/snapshot,
access-control and backup design.

### Durable worker and audit outbox shipper

- Run `python -m app.worker` (or `python -m app.worker --once`) as a supervised process with
  `DATABASE_ADMIN_URL` (RLS-bypass role) and the limited `DATABASE_URL`. It enqueues due
  Integration Hub syncs and scheduled workflows into `job_queue`, processes jobs per tenant and
  writes `operations.job_failures_total` / `automation_run_failures_total` on failures. Local
  Compose runs it as the `worker` service. Tune `WORKER_POLL_INTERVAL_SECONDS`,
  `WORKER_BATCH_SIZE` and `JOB_MAX_ATTEMPTS`.
- Run `python -m app.audit_shipper` as a separate supervised process or `--once` from a scheduler
  with `DATABASE_ADMIN_URL`. The continuous loop requires `AUDIT_SHIPPER_ENABLED=true`. It
  claims `audit_outbox` rows per tenant with leases, retries with backoff and dead-letters after
  10 attempts. Configure `AUDIT_SHIPPER_URL` (HTTPS only) and optionally `AUDIT_SHIPPER_TOKEN`
  for a collector, or leave URL empty to append JSONL to `AUDIT_SHIPPER_FILE_PATH` (mode 0600)
  for local/staging use. Protect the file/volume and monitor `audit_shipper_failures_total` and
  the `audit_shipping_failures` alert. Local Compose provides the opt-in `audit-shipper` profile.
- No independent collector is selected in this repository; production needs an approved
  append-only HTTPS endpoint, secret-managed token, retention policy and lag/dead-letter
  monitoring. See [ADR-009](decisions/ADR-009-independent-audit-log-store.md).

### Scheduled reports and AI boundary

- Run `python -m app.report_scheduler` from a controlled cron/systemd job with
  `DATABASE_ADMIN_URL` and `REPORT_EXPORT_DIR`. It processes due schedules, writes CSV/PDF files
  under tenant/schedule folders and records success/failure rows. Protect the output directory as
  tenant data; there is no email delivery or queue.
- Keep `AI_ENABLED=false` unless an approved provider and governance process exist. The AI
  endpoint returns `503 ai_disabled` and writes no draft while disabled. When enabled, drafts are
  stored with citations in `ai_drafts` and never modify source records.

## 6. Vulnerability and incident handling

1. Confirm the affected version and exposure. Preserve logs and request IDs.
2. Contain: disable a compromised account through membership status, revoke sessions by
   suspension/deactivation, rotate credentials or block the affected route at the edge.
3. Triage severity and whether real data or synthetic data is affected. Synthetic-only RC issues
   do not justify exposing real data to close them.
4. Fix, add a regression test where possible, and re-run backend, frontend, E2E, security and
   container checks.
5. Record the decision in the known limitations register or incident record, including approval for
   any residual risk.

CI security checks: Ruff, mypy, Bandit, `pip-audit`, `npm audit --audit-level=high`, PostgreSQL
integration and security regression tests, Gitleaks secret scan, Trivy image scans for fixed
high/critical findings, and CycloneDX SBOM artifacts.

## 7. Deployment and rollback runbook

### 7.1 Before deployment

1. Record the current image tags/digests, schema revision (`alembic_version`), migration plan,
   change owner and rollback decision owner.
2. Confirm the approved RPO/RTO and take a fresh verified backup of PostgreSQL and object storage
   (encrypted, checksum sidecar verified, off-host copy if configured). Do not start a deployment
   without a recoverable backup and a way to decrypt it.
3. Check the target release notes for migrations `0023` and earlier. Alembic
   upgrade/downgrade/upgrade is tested in CI, but production rollback and any destructive change
   must be rehearsed in staging and approved.
4. Deploy immutable image tags. Run migrations once with the owner/admin URL before starting the
   new API instances. Do not give that URL to the API runtime.
5. Verify `/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/health/metrics`,
   `/api/v1/health/metrics/prometheus`, web `/healthz`, security headers, and a real sign-in or
   tenant-scoped request in staging. Watch logs, API errors, latency and database health for the
   agreed observation window.

### 7.2 Decide and execute rollback

Choose the smallest rollback that restores service safely. Do not downgrade a database or restore
over production data without the change owner's approval.

1. **Application-only rollback (preferred when schema is compatible):** if the incident is caused
   by new application code and the previous image can run against the current schema, route
   traffic to or redeploy the previous image tag/digest. Keep the schema forward-compatible where
   possible. Verify health endpoints, metrics and logs; record the rollback time and reason.
2. **Migration rollback:** if the new release applied a migration and the previous image cannot
   run with it, stop writers and consult the approved migration plan. Run
   `alembic downgrade <previous_revision>` only when it has been rehearsed in staging, the
   downgrade is non-destructive or data loss is explicitly accepted, and the owner approves. Use
   the owner/admin URL from a one-shot job, never from the runtime API. If a safe downgrade is not
   proven, do not attempt it; restore the verified pre-deployment backup instead.
3. **Database restore:** stop application writers and keep them stopped. Verify the backup
   `.sha256` and test decryption first. When possible, restore into an isolated database or
   environment and validate the schema revision, forced-RLS tables, row counts and a tenant-scoped
   query before touching production. Restore production using the procedure in
   [BACKUP_RESTORE.md](BACKUP_RESTORE.md) (or the approved managed-database restore process),
   reapply limited application-role grants only through the approved bootstrap/DBA procedure, and
   restart the API. Remember that data written after the backup is lost up to the actual recovery
   point; record the gap against the approved RPO.
4. **Object-storage restore:** restore the bucket/prefix snapshot or archive from a point in time
   compatible with the database backup, including evidence, document and quarantine prefixes.
   Check sample object hashes and access controls before re-enabling uploads and downloads.
5. **Security incident:** if compromise is suspected, rotate affected database, SMTP, S3, OIDC,
   backup and encryption credentials out of band, revoke sessions, preserve logs/audit exports
   before restoration where possible, and investigate in an isolated environment.
6. **After rollback:** verify liveness/readiness, metrics and Prometheus endpoints, web `/healthz`,
   headers, a tenant-scoped read request and an upload/download check where applicable. Monitor
   5xx rate, latency, database locks and queue/email failures. Record actual recovery time and
   data loss, update the incident/change record and follow up with a fix and regression test.

### 7.3 Real-environment boundary

The scripts and monitoring examples in this repository are locally tested, but rollback against
the real deployment platform, managed PostgreSQL/S3 services, production secrets and paging
providers has not been rehearsed here. Production rollout remains blocked on the gates in
[DEPLOYMENT.md](DEPLOYMENT.md) and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md), including a
production-like isolated restore rehearsal and tested alert delivery.
