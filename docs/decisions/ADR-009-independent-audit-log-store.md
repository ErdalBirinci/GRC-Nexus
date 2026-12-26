# ADR-009: Shipping audit records to an independent append-only log store

- **Status:** Implemented in the working tree: migration `0033_audit_shipping` adds the outbox
  and trigger, and `python -m app.audit_shipper` provides lease/retry delivery to a local JSONL
  sink or an HTTPS collector. No external collector is selected or provisioned; production
  collection remains a deployment gate.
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

Implemented by migration `0033_audit_shipping` as `audit_outbox`:

| Column | Purpose |
| --- | --- |
| `id` | UUID primary key |
| `audit_event_id` | UUID, unique; idempotency key |
| `tenant_id` | owning tenant, forced RLS |
| `payload` | `jsonb`, allowlisted safe fields only (action, entity, actor, request ID, time, safe metadata) |
| `status` | `pending`, `leased`, `shipped` or `dead_letter` |
| `attempts` | delivery attempt count (0–100) |
| `available_at` | next eligible delivery time |
| `locked_at`, `locked_by` | short lease by a shipper |
| `shipped_at` | set after sink acknowledgement |
| `last_error` | bounded error code; no response bodies or secrets |
| `created_at` | row creation time |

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

Run as its own process/container, `python -m app.audit_shipper [--once]`, scheduled by
systemd/cron, the Compose `audit-shipper` profile or another operator job runner. It is not
started inside the API process. The loop requires `AUDIT_SHIPPER_ENABLED=true`;
`--once` processes one batch per tenant and exits (and works even while disabled).

- Poll in small batches (default 100) ordered by `id`, using `FOR UPDATE SKIP LOCKED` so multiple
  workers do not send the same row concurrently. Claim a row with a short lease and
  `available_at` backoff.
- Post one batch to `AUDIT_SHIPPER_URL` with JSON body `{"events": [...]}` and
  `Idempotency-Key: batch-<sha256 of outbox IDs>`. Redirects are refused and the response body is
  bounded to 64 KiB. When `AUDIT_SHIPPER_TOKEN` is set it is sent as `Authorization: Bearer`.
  A collector should deduplicate events by `audit_event_id` so at-least-once delivery becomes one
  stored record.
- On `2xx`, mark each row `shipped` and set `shipped_at`. Any timeout, network error or non-2xx
  response increments `attempts`, stores a bounded error code and reschedules with backoff
  (`5s * 2^(attempts-1)`, capped at `3600s`). After 10 attempts the row becomes `dead_letter`.
  No response body or secret is logged. The existing `AUDIT_SHIPPING_ENABLED` stdout stream can
  stay enabled as a secondary signal.
- When `AUDIT_SHIPPER_URL` is empty, the local `FileDeliverySink` appends JSONL records to
  `AUDIT_SHIPPER_FILE_PATH` (mode 0600) for local and internal staging use only. The process
  timeout is bounded by `AUDIT_SHIPPER_TIMEOUT_SECONDS`; the shipper never reads request bodies
  or object storage.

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

### 4. Implemented configuration

- `AUDIT_SHIPPER_ENABLED=false` — required true for the continuous shipper loop.
- `AUDIT_SHIPPER_URL` — HTTPS collector endpoint. Must be `https://`, with no credentials or
  fragment. Leave empty to use `AUDIT_SHIPPER_FILE_PATH`.
- `AUDIT_SHIPPER_TOKEN` — optional scoped bearer token; prefer the secret manager.
- `AUDIT_SHIPPER_FILE_PATH=./var/audit-outbox.jsonl` — append-only local JSONL sink fallback.
- `AUDIT_SHIPPER_BATCH_SIZE=100`, `AUDIT_SHIPPER_LEASE_SECONDS=60`,
  `AUDIT_SHIPPER_TIMEOUT_SECONDS=10`; poll interval is fixed at 5 seconds and maximum delivery
  attempts at 10.
- `DATABASE_ADMIN_URL` — required for the shipper; the role must have RLS bypass (superuser or
  `BYPASSRLS`). The shipper does not use the API runtime role.

Mutual TLS client certificates are not implemented yet; the HTTPS sink uses the system trust
store. Secrets must never use example values in real environments.

### 5. Monitoring, alerts and failure handling

- Metrics: `audit_shipper_failures_total` is exposed under `operations` in
  `/api/v1/health/metrics` and as `grc_nexus_operations_audit_shipper_failures_total` in the
  Prometheus endpoint. Per-tenant lag/waiting counts, dead-letter gauges and worker
  last-success timestamps are not implemented yet; monitor outbox status and shipper logs.
- Alerts: `audit_shipping_failures` is emitted when `audit_shipper_failures_total` reaches
  `OPS_ALERT_FAILED_THRESHOLD`. Lag, dead-letter and collector 5xx alerts remain deployment
  additions; alert payloads contain counts and codes only, never audit metadata.
- The API transaction never waits for the collector. If the outbox insert fails, the audit event
  insert also rolls back, preserving "business change and audit together".
- Restoring the database does not lose undelivered events; after failover the shipper resumes
  pending/expired-lease rows. Duplicates are expected and handled by idempotency keys.
- Documented limitation: database owner/DBA can still delete or alter `audit_events` and can
  delete outbox rows before delivery. The independent copy bounds this risk only after delivery;
  production separation of duties and database audit logging remain deployment controls.

### 6. Rollout plan

1. Done in the working tree: migration, trigger, no runtime app-role grants, migration and
   safe-payload tests.
2. Done in the working tree: shipper CLI with lease/retry logic, local JSONL sink, HTTPS sink and
   tests using a fake collector (idempotency, timeout, non-2xx backoff, dead letter, no secrets
   in logs).
3. Still required: choose and provision an approved collector; run the shipper in staging;
   verify retention, access controls and lag/dead-letter monitoring; run a restore/failover test.
4. Still required: production enablement after security review of the collector and
   separation-of-duties sign-off, then update KL-15 and KL-19.

## Consequences

- A future migration adds one table and one trigger; current API behavior is unchanged until the
  worker and collector are enabled.
- Delivery is at-least-once by design; the collector must deduplicate by `audit_event_id`.
- Storage cost is bounded by outbox pruning after confirmed delivery; collector retention is set
  by policy.
- The outbox, trigger and operator shipper CLI are implemented in this working tree. No
  external collector is provisioned or selected, mTLS is not implemented and no independent copy
  exists until an approved collector is operated and verified.

## Alternatives considered

- **Poll `audit_events` directly.** Simpler, but no delivery state or backoff, and the worker
  would need broad read access and a cursor that can miss rows on clock/ID edge cases.
- **Synchronous HTTP call from the API.** Adds latency and coupling; a collector outage would
  either fail or lose audit records.
- **Stdout shipping only.** Cheap and already available, but logging pipelines are lossy and not
  independently append-only or auditable for delivery.
- **Database logical replication.** Strong streaming, but consumes a replication slot, requires
  broad database access and does not provide per-record application idempotency by itself.
