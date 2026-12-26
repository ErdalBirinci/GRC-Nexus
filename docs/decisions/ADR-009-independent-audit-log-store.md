# ADR-009: Shipping audit records to an independent append-only log store

- **Status:** Proposed design; **not implemented yet**. No external log-store vendor is selected.
- **Date:** 2026-12-26
- **Context:** Audit integrity and production hardening
- **Related:** [KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md) KL-08, KL-15, KL-19

## Context

Audit events are written to PostgreSQL `audit_events` in the same transaction as the business
change. The runtime application role has no update/delete privilege and RLS scopes every tenant,
but a database owner or administrator can still alter history. Optional stdout shipping
(`AUDIT_SHIPPING_ENABLED=true`, logger `grc_nexus.audit.ship`) gives a collection stream, but it
is fire-and-forget: an API crash, log rotation or collector outage can lose records, there is no
delivery retry or lag signal, and no independent copy is guaranteed to exist.

The goal is a separately administered copy of audit records that the application database
administrator cannot rewrite, with explicit delivery guarantees and safe payloads. This ADR
defines that design. It does not claim cryptographic immutability unless a chosen collector
provides and verifies it.

## Decision

Use a transactional outbox in PostgreSQL, an operator-run delivery worker, and an HTTPS
append-only collector in a separate trust domain.

### 1. Transactional outbox

Add a future migration for `audit_log_outbox` (not part of `0023_upload_quarantine`):

| Column | Purpose |
| --- | --- |
| `id` | bigint identity, delivery cursor |
| `audit_event_id` | UUID, unique; also the collector idempotency key |
| `tenant_id` | owning tenant |
| `action`, `entity_type`, `entity_id` | event reference |
| `actor_membership_id`, `request_id`, `created_at` | safe audit fields |
| `payload` | `jsonb`, allowlisted safe fields only |
| `attempts` | delivery attempt count (default 0) |
| `available_at` | next eligible delivery time |
| `locked_at`, `locked_by` | short lease by a worker |
| `delivered_at` | set after collector acknowledgement |
| `last_error_code` | bounded error class; no response bodies or secrets |

- An `AFTER INSERT` trigger on `audit_events`, backed by a `SECURITY DEFINER` function owned by
  the migration owner, inserts the outbox row in the same transaction. A trigger is chosen over
  application code so new audit call sites cannot forget shipping. It copies only allowlisted
  columns; metadata is already allowlisted in `app.core.audit`, and file bytes, filenames,
  storage keys, tokens and raw request bodies are never copied.
- The runtime application role needs no access to the outbox: the trigger function writes it.
  Revoke direct `SELECT/INSERT/UPDATE/DELETE` from the application role. The shipper uses a
  dedicated role or the admin URL in a separate operator process, never the API runtime role.
- Outbox rows are append-only for the application. The shipper only updates lease/delivery
  columns. Retention pruning of delivered rows is a separate owner job after the collector
  confirms retention (suggested 30 days of outbox history, aligned with audit retention policy).

### 2. Delivery worker

Run as its own process/container, `python -m app.audit_shipper` (future module), scheduled by
systemd/cron or a separate Compose service. It is not started inside the API process.

- Poll in small batches (default 100) ordered by `id`, using `FOR UPDATE SKIP LOCKED` so multiple
  workers do not send the same row concurrently. Claim a row with a short lease and
  `available_at` backoff.
- Send each event as an idempotent append:
  `POST {AUDIT_SHIPPER_COLLECTOR_URL}/v1/audit-events` with JSON body containing the outbox
  fields and `Idempotency-Key: <audit_event_id>`. The collector must deduplicate by event ID so
  at-least-once delivery becomes one stored record.
- On `2xx` (or duplicate acknowledgement), set `delivered_at`. On `429`/`5xx`/timeout, increment
  `attempts`, set `available_at = now + min(base * 2^attempts, max_backoff)` with jitter, and
  keep the row pending. On other `4xx`, mark a dead-letter state after bounded attempts and alert;
  do not silently drop. The existing `AUDIT_SHIPPING_ENABLED` stdout stream can stay enabled as a
  secondary signal.
- Process timeout is bounded (`AUDIT_SHIPPER_TIMEOUT_SECONDS`); the worker never reads request
  bodies or object storage.

### 3. Independent collector

Contract requirements for the chosen service (selection is a separate deployment decision):

- HTTPS with certificate validation; mutual TLS with a client certificate is the preferred
  authentication, with a scoped bearer token only if mTLS is unavailable. Credentials come from
  the approved secret manager.
- Append-only ingestion API keyed by event ID; no update or delete endpoint for the shipper
  credential. Storage must be in a separate account/project/trust domain from the application
  database and restricted to the logging operator.
- Configurable retention and legal hold; export or read access limited to the auditor role.
- Acknowledges durable receipt before the worker marks delivery. Receipt metadata (collector ID,
  timestamp) may be logged but audit payloads must not be logged in full.
- No direct network path from the API to the collector is required; only the worker needs egress.

### 4. Planned configuration (not yet read by the application)

Document these names only when the worker is implemented; they are not active settings today:

- `AUDIT_SHIPPER_ENABLED=false`
- `AUDIT_SHIPPER_COLLECTOR_URL`
- `AUDIT_SHIPPER_CLIENT_CERT_PATH`, `AUDIT_SHIPPER_CLIENT_KEY_PATH`, `AUDIT_SHIPPER_CA_PATH`
- `AUDIT_SHIPPER_API_TOKEN` (optional fallback; prefer mTLS)
- `AUDIT_SHIPPER_BATCH_SIZE=100`, `AUDIT_SHIPPER_POLL_SECONDS=5`,
  `AUDIT_SHIPPER_TIMEOUT_SECONDS=10`, `AUDIT_SHIPPER_MAX_ATTEMPTS=10`
- `DATABASE_ADMIN_URL` or a dedicated `AUDIT_SHIPPER_DATABASE_URL` for the worker only

Secrets must never use example values in real environments.

### 5. Monitoring, alerts and failure handling

- Metrics: oldest undelivered age (lag), pending count by age bucket, delivery success/failure
  counts, dead-letter count, collector response class, worker last-success timestamp.
- Alerts: lag above 5 minutes, any dead-letter row, sustained collector 5xx, worker not
  completed recently. Alert payloads contain counts and IDs only, never audit metadata.
- The API transaction never waits for the collector. If the outbox insert fails, the audit event
  insert also rolls back, preserving "business change and audit together".
- Restoring the database does not lose undelivered events; after failover the worker resumes
  from `delivered_at IS NULL`. Duplicates are expected and handled by idempotency keys.
- Documented limitation: database owner/DBA can still delete or alter `audit_events` and can
  delete outbox rows before delivery. The independent copy bounds this risk only after delivery;
  production separation of duties and database audit logging remain deployment controls.

### 6. Rollout plan

1. Add migration, trigger, least-privilege grants, migration tests and safe-payload assertions.
2. Add worker with retry/lease logic and unit tests using a fake collector (idempotency,
   timeout, 429/5xx backoff, 4xx dead letter, no secrets in logs).
3. Run worker in staging against the chosen collector; verify retention, access controls and
   lag alerts; run a restore/failover test.
4. Enable in production after security review of the collector and separation-of-duties sign-off.
   Update KL-15 and KL-19 only after live verification.

## Consequences

- A future migration adds one table and one trigger; current API behavior is unchanged until the
  worker and collector are enabled.
- Delivery is at-least-once by design; the collector must deduplicate by `audit_event_id`.
- Storage cost is bounded by outbox pruning after confirmed delivery; collector retention is set
  by policy.
- This ADR records the design only. No outbox, worker, collector integration or environment
  variable is implemented in this change.

## Alternatives considered

- **Poll `audit_events` directly.** Simpler, but no delivery state or backoff, and the worker
  would need broad read access and a cursor that can miss rows on clock/ID edge cases.
- **Synchronous HTTP call from the API.** Adds latency and coupling; a collector outage would
  either fail or lose audit records.
- **Stdout shipping only.** Cheap and already available, but logging pipelines are lossy and not
  independently append-only or auditable for delivery.
- **Database logical replication.** Strong streaming, but consumes a replication slot, requires
  broad database access and does not provide per-record application idempotency by itself.
