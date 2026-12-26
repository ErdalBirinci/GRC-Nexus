# GRC Nexus — Operations and Monitoring Baseline

**Applies to:** 0.7.0-rc.1 synthetic-data release candidate  
**Scope:** Local Compose profile and the deployment profiles described in
[DEPLOYMENT.md](DEPLOYMENT.md). Production monitoring and paging are not provisioned.

## 1. Health endpoints

| Endpoint | Purpose | Success | Notes |
| --- | --- | --- | --- |
| `GET /api/v1/health/live` | API process liveness | HTTP 200 `status: "ok"` | Returns service name and version. Does not touch the database. |
| `GET /api/v1/health/ready` | API and PostgreSQL readiness | HTTP 200 `status: "ready"`, `checks.database: "ok"` | HTTP 503 with `not_ready` when PostgreSQL is unavailable. |
| `GET /api/v1/health/metrics` | Durable aggregate email counters and alert codes | HTTP 200 | No tenant, recipient or token labels. Supported by PostgreSQL. |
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

The response also includes an `alerts` array derived from configuration thresholds:

- `high_bounce_rate`: `bounced_total / sent_total >= OPS_ALERT_BOUNCE_RATE` once
  `sent_total >= OPS_ALERT_MIN_SAMPLES`.
- `repeated_delivery_failures`: `failed_total >= OPS_ALERT_FAILED_THRESHOLD`.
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
personal data: `grc_nexus_build_info{version=...}`, PostgreSQL readiness (`grc_nexus_ready`),
invitation email durable counters and active alert gauges. Scrape it with Prometheus or an
approved agent. Keep the existing JSON `/health/metrics` endpoint for simple probes.

```bash
curl -fsS http://127.0.0.1:8000/api/v1/health/metrics/prometheus
```

### Security gate signals

- Auth rate limiting (`AUTH_RATE_LIMIT_*`) uses PostgreSQL table `api_rate_limits`. Alert on 429
  spikes in access logs; keys are hashed and contain no raw tokens or emails.
- Upload scanning uses `MALWARE_SCANNER_BACKEND=clamav` outside local/test. `malware_detected`
  (422) and `malware_scanner_unavailable` (503) responses mean nothing was stored; alert on
  scanner outages.
- Set `AUDIT_SHIPPING_ENABLED=true` to emit safe audit fields on logger `grc_nexus.audit.ship`.
  Collect that stream in an approved append-only store; it contains identifiers and actions, not
  secrets or raw request bodies.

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

## 4. Monitoring baseline and suggested responses

| Signal | Source | Suggested baseline | First response |
| --- | --- | --- | --- |
| API process down | liveness probe or container state | 3 consecutive failures | Restart the instance, inspect startup logs and configuration. |
| Database unavailable | readiness probe returns 503 | 2 consecutive failures | Check PostgreSQL availability, credentials, connection limits and network. Keep the instance out of rotation. |
| API 5xx rate | structured request logs or reverse-proxy metrics | > 1% over 5 minutes, or any sustained 5xx | Inspect request IDs, logs and recent deployment; roll back if correlated with a release. |
| API latency | request duration logs or proxy metrics | p95 > 2s over 10 minutes | Check database health, locks and host resources. |
| Authentication and authorization failures | reverse-proxy logs and audit events | Spike over baseline | Investigate rate-limit/credential-stuffing signals (see production gate KL-01). |
| Email failures | `/health/metrics` and worker logs | `repeated_delivery_failures` or `high_bounce_rate` alert | Check SMTP connectivity, credentials, sending domain and bounce reports. |
| Stuck email work | API logs (`stuck` job warning / `OPS_ALERT_STUCK_SECONDS`) | Any warning | Check worker loop, database locks and SMTP timeout settings. |
| Container restarts | orchestrator or Docker | Any repeated restart | Inspect container logs and health checks; verify memory/CPU limits. |
| Disk and storage capacity | host/volume monitoring | > 80% warning, > 90% critical | Expand storage or clean temporary data; verify backup space. |
| TLS certificate expiry | external probe | 30 days warning, 7 days critical | Renew certificate and verify chain and HSTS in staging/production. |
| Backup age | backup job metadata | 24 hours warning for a daily policy (to be agreed) | Run backup, verify checksum and destination access. |
| Restore drill | scheduled drill records | At least monthly and before release (to be agreed) | Run `scripts/backup-restore-drill.sh` or the environment equivalent and record results. |
| Dependency, secret or image scan failure | CI job result | Any failure | Triage by severity, patch and rebuild; record exceptions in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). |
| Audit event integrity | audit export or database review | Unexpected owner-level changes | Escalate as a security incident; restore from a trusted backup if tampering is suspected. |

## 5. Backup and restore operations

Use [BACKUP_RESTORE.md](BACKUP_RESTORE.md). For a timestamped backup with a SHA-256 sidecar and
retention pruning, run `scripts/backup-database.sh` (see the runbook). For local verification, with
application writers stopped:

```bash
docker compose stop api web
bash scripts/backup-restore-drill.sh
docker compose start api web
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

The drill creates a temporary database, restores the dump and compares schema revision, forced RLS
coverage and all public table row counts. It then drops the temporary database.

Object storage is not included in a PostgreSQL dump. Back up the private evidence/document bucket
or filesystem separately. The local Compose stack uses Silo for development; production must use an
approved private store.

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

## 7. Deployment and rollback notes

- Deploy immutable image tags; the release candidate reports `0.7.0-rc.1` at `/api/v1/health/live`.
- Run migrations once with the owner/admin URL before starting the new API instances. Do not give
  that URL to the API runtime.
- Verify `/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/health/metrics`, web `/healthz`
  and the security headers after deployment.
- Rollback options: redeploy the previous image tag when no incompatible migration was applied;
  otherwise follow the approved database restore or migration rollback plan. Alembic
  downgrade/upgrade is tested in CI, but production rollback must be rehearsed in staging and
  approved by the change owner.
- Production rollout remains blocked on the gates in [DEPLOYMENT.md](DEPLOYMENT.md) and
  [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).
