# GRC Nexus — Monitoring configuration examples

**Status:** configuration examples for the approved monitoring and paging
environment. No Prometheus, Alertmanager, node_exporter, blackbox_exporter,
Loki, Promtail, dashboard or paging account is provisioned by this repository.

Use [OPERATIONS.md](../../docs/OPERATIONS.md) for the baseline signals and
response steps, and [BACKUP_RESTORE.md](../../docs/BACKUP_RESTORE.md) for
backup jobs and restore drills.

## Files

| File | Purpose |
| --- | --- |
| `prometheus.yml.example` | Scrapes `GET /api/v1/health/metrics/prometheus` through the web endpoint and a host node_exporter for backup textfile metrics. Includes an optional TLS probe example. |
| `alerts.yml` | Alert rules for API scrape failure, database readiness, operational alert codes, database/object backup age and missing backup metrics. Includes commented TLS expiry rules. |
| `alertmanager.yml.example` | Warning/critical routing placeholder, inhibition rules and example webhook receivers. Replace with approved paging and ticket integrations. |
| `promtail.yml.example` | Docker Compose log collection example for JSON API logs. Replace the Loki URL and credentials, and adapt for the target orchestrator. |

All hostnames use `.example.invalid` and all receiver URLs are placeholders.
The files contain no real secrets. Validate and render them in the target
monitoring environment, then replace the placeholders there.

## API scrape and alerts

1. Copy `prometheus.yml.example` and `alerts.yml` into the monitoring
   configuration directory. Replace the API target and Alertmanager address.
2. Keep the scrape path `/api/v1/health/metrics/prometheus`. The web reverse
   proxy forwards `/api/v1/*`; restrict access to the metrics path at the edge or
   network layer. The exposition contains aggregate counters and build/readiness
   values only, with no tenant, recipient or token labels.
3. Set alert thresholds from the approved SLO, RPO and backup schedule. The
   daily backup rules use a 26-hour stale baseline; change that expression if the
   approved schedule or RPO differs. Alert on `GrcNexusOperationalAlert` and on
   both backup rule groups.
4. Configure real receivers in `alertmanager.yml.example` (paging for
   `severity="critical"`, ticket/chat for `severity="warning"`). Store receiver
   credentials in the approved secret manager. Confirm delivery with a test
   notification after the route is approved.
5. Optional: deploy `blackbox_exporter`, enable the TLS probe job and uncomment
   the certificate-expiry rules (30-day warning, 7-day critical).

Validate on the monitoring host before reloading:

```bash
promtool check config prometheus.yml
promtool check rules alerts.yml
amtool check-config alertmanager.yml
```

## Backup metrics

Both backup scripts write Prometheus textfile metrics atomically on success:

- `scripts/backup-database.sh` writes `grc_nexus_database_backup_last_success_timestamp_seconds`,
  `..._last_size_bytes` and `..._last_duration_seconds`.
- `scripts/backup-object-storage.sh` writes `grc_nexus_object_backup_last_success_timestamp_seconds`,
  `..._last_size_bytes` and `..._last_duration_seconds`.

Set `BACKUP_METRICS_FILE` per job to distinct files in the directory read by the
node_exporter textfile collector, for example:

```bash
BACKUP_METRICS_FILE=/var/lib/node_exporter/textfile_collector/grc_nexus_database_backup.prom
BACKUP_METRICS_FILE=/var/lib/node_exporter/textfile_collector/grc_nexus_object_backup.prom
```

The metrics file is written only after the backup, checksum sidecar and optional
off-host copy succeed. A failed job does not refresh the timestamp, so the stale
alerts fire (unless the old metric file is removed or the collector stops,
which triggers the missing-metrics alerts). The script does not remove stale
metric files on failure; use job logs or an external job-failure alert as well.

## Log shipping

`promtail.yml.example` shows Docker service discovery for the API/web/database
containers and JSON parsing for allowlisted API fields (`level`, `logger`,
`status_code`). Keep `request_id`, tenant names, user identifiers, email
addresses and request bodies out of log labels. Route the optional
`grc_nexus.audit.ship` best-effort stream (ADR-009) to an approved append-only
collector if required; durable independent audit shipping is not implemented.

## Not provided here

- Monitoring servers, storage, high availability, dashboards and on-call
  rotation.
- Paging, email or chat receiver accounts and credentials.
- TLS certificates and blackbox probe targets.
- Node/postgres exporters or a production log store.
- A real-environment test of alert delivery, backup age or log ingestion.
