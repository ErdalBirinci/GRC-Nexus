# GRC Nexus — Backup, Restore and Rollback Runbook

**Current scope:** local Docker Compose profile plus repository-side backup, restore-drill and
monitoring helpers; production targets remain gated

**Status:** working tree after release candidate 0.7.0-rc.1, Alembic head `0035_oauth_authorization_code`

**Release data:** synthetic demo data only; not approved for real company or personal data

> **No RPO or RTO is approved by this repository.** The deploying organization must agree and
> record recovery point objective (RPO), recovery time objective (RTO), backup schedule, retention,
> encryption, key management, off-host location and restore rehearsal cadence before processing
> real data. Values in this runbook and in `deploy/monitoring/alerts.yml` are planning examples,
> not agreed targets.

## 1. What is protected

The local Compose profile runs PostgreSQL 17 with a named volume. A custom-format `pg_dump`
contains all public tables and data, including:

- Tenant organizations, users, memberships, roles and permissions.
- ISMS controls, risks, evidence metadata, documents, audits, findings and actions.
- Append-only tenant audit events, invitation/outbox data and aggregate metrics.
- Schema revision in `alembic_version` and synthetic seed history in `seed_runs`.
- Row-level security grants and policies for the limited application role.

At the current working tree the database has 53 public tables, of which 44 enforce forced RLS,
and the schema revision is `0023_upload_quarantine`.

**Not included in a database dump:** evidence, document and quarantined file bytes stored outside
PostgreSQL. Quarantined blobs use the `quarantine/{tenant_id}/{id}` prefix in the same private
storage backend; include that prefix in backup and access control. The Compose stack stores them
in the local S3-compatible Silo bucket (`grc-nexus-evidence`) by default, or in the `evidence_data`
volume when `COMPOSE_EVIDENCE_STORAGE_BACKEND=local`. Back up the object store or volume
separately. A local backup on the same workstation or host does not protect against a lost or
compromised host; do not treat it as a production backup.

Backup files contain the same sensitive data as the database and object store. Protect them with
the same or stronger controls as the source data.

## 2. RPO/RTO worksheet (to be approved)

Complete this worksheet with the accountable data, operations, security and change owners. Do not
treat the right-hand "planning input" as an approved value.

| Decision | Planning input (not approved) | Approval owner | Approved value and date |
| --- | --- | --- | --- |
| Database RPO | A daily full backup allows up to 24 hours of data loss; point-in-time recovery or more frequent dumps reduces it. | Data owner + operations | TBD |
| Object-storage RPO | A daily object backup or provider versioning; changes between snapshots are at risk. | Data owner + operations | TBD |
| Database RTO | Measure restore from a verified encrypted backup into an isolated environment, including role/grant checks and smoke tests. | Operations | TBD |
| Object-storage RTO | Measure decryption and restore of a complete archive or provider snapshot into an isolated bucket. | Operations | TBD |
| Backup schedule and retention | Daily encrypted backup after the agreed window; retention at least as long as the incident and legal retention policy requires. The scripts default to 14 days and prune local files only. | Operations + compliance | TBD |
| Encryption and key custody | GPG recipient public-key encryption is preferred for production; keep private keys or symmetric passphrases in the approved secret manager/HSM with documented recovery and rotation. | Security | TBD |
| Off-host target and access | Approved private object storage or backup service, separate credentials, least privilege, access logging and immutability/versioning where available. | Security + operations | TBD |
| Restore drill cadence | At least monthly and before each release or major migration; record date, operator, backup checksum, duration and result. | Operations + change owner | TBD |
| Alert thresholds and paging | `deploy/monitoring/alerts.yml` uses a 26-hour stale example for daily backups; set thresholds from the approved RPO and route critical alerts to an on-call receiver. | Operations | TBD |

## 3. Database backup

`scripts/backup-database.sh` creates a timestamped dump, a SHA-256 sidecar compatible with
`sha256sum -c`, restrictive permissions (umask 077 / mode 600) and prunes old local backups older
than `BACKUP_RETENTION_DAYS` (default 14). Optional GPG encryption, rclone off-host copy and
Prometheus textfile metrics are built in.

| Setting | Meaning |
| --- | --- |
| `BACKUP_MODE` | `direct` (default, local `pg_dump` against `BACKUP_DATABASE_URL` or `PGDATABASE`) or `compose` (`docker compose exec` against `DB_SERVICE`, local Compose conventions). |
| `BACKUP_DATABASE_URL` | Direct-mode libpq URI (`postgresql://...`). Must not embed a password; use `PGPASSWORD` or `~/.pgpass`. `postgresql+asyncpg://` is rejected. |
| `BACKUP_FORMAT` | `custom` (default) or `plain` (gzip-compressed SQL). |
| `BACKUP_ENCRYPTION` | `none` (default) or `gpg`. `gpg` requires exactly one of `BACKUP_GPG_RECIPIENT` (public-key recipient) or `BACKUP_GPG_PASSPHRASE_FILE` (symmetric AES256 with a readable non-empty passphrase file). |
| `BACKUP_OFFSITE_REMOTE` | Optional rclone remote directory, for example `remote:grc-nexus/backups`. Requires `BACKUP_ENCRYPTION=gpg` and `rclone`; plaintext backups are refused. The script copies the encrypted file and sidecar with `--immutable`. It does not prune remote files. |
| `BACKUP_DEST_DIR` | Local backup directory (default `./backups`). |
| `BACKUP_METRICS_FILE` | Prometheus textfile output (default `$BACKUP_DEST_DIR/grc_nexus_backup.prom`). Written only after the backup, checksum and optional off-host copy succeed. |

Examples (run from the repository root):

```bash
# Local plaintext backup in Compose mode (synthetic/local use only).
BACKUP_MODE=compose BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh

# Encrypted local backup using a passphrase file (local/drill example).
umask 077
printf '%s\n' 'replace-with-secret-from-secret-manager' > /run/secrets/grc_backup_passphrase
BACKUP_MODE=compose BACKUP_ENCRYPTION=gpg \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh

# Production-style: public-key encryption and encrypted off-host copy.
PGPASSWORD="$(cat /run/secrets/grc_backup_db_password)" \
BACKUP_DATABASE_URL="postgresql://grc_nexus_backup@db.example.test:5432/grc_nexus" \
BACKUP_ENCRYPTION=gpg BACKUP_GPG_RECIPIENT="backup-operator@example.test" \
BACKUP_OFFSITE_REMOTE="offsite:grc-nexus/backups" \
BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh

# Verify the latest local backup sidecar.
(cd backups && sha256sum -c "$(ls -1t *.dump.sha256 *.dump.gpg.sha256 2>/dev/null | head -1)")
```

The script does not print passphrases or secrets. Prefer stopping application writers for a
consistent maintenance backup:

```bash
docker compose stop api web
BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh
docker compose start api web
```

Store production backups off-host in an encrypted, access-restricted location with retention and
monitoring in line with the agreed policy. `backups/` is ignored by Git.

## 4. Object-storage backup

`scripts/backup-object-storage.sh` creates an encrypted-or-plain gzip tar archive of the private
object storage with a SHA-256 sidecar, optional rclone off-host copy (fails the job on copy
error), Prometheus textfile metrics and local retention pruning. File names are
`object_storage_<UTC timestamp>.tar.gz[.gpg]`.

| `BACKUP_STORAGE_MODE` | Source |
| --- | --- |
| `path` (default) | Local directory in `BACKUP_STORAGE_PATH` (default `.data/evidence`). |
| `compose-volume` | Streams `COMPOSE_STORAGE_PATH` from `API_SERVICE` through `docker compose run` (local Compose `evidence_data` volume). |
| `rclone` | Copies `BACKUP_STORAGE_RCLONE_SOURCE` (for example `store:bucket`) into a temporary staging directory using `rclone copy`, then archives it. Requires `rclone`. |

The same `BACKUP_DEST_DIR`, `BACKUP_RETENTION_DAYS`, `BACKUP_ENCRYPTION`,
`BACKUP_GPG_RECIPIENT`, `BACKUP_GPG_PASSPHRASE_FILE`, `BACKUP_OFFSITE_REMOTE` and
`BACKUP_METRICS_FILE` rules apply as in Section 3. Default metrics file:
`$BACKUP_DEST_DIR/grc_nexus_object_backup.prom`. Off-host copy is refused for plaintext archives.
The script prunes local archives only.

```bash
# Local directory backup (synthetic/local drill).
BACKUP_STORAGE_MODE=path BACKUP_STORAGE_PATH=.data/evidence \
  BACKUP_ENCRYPTION=gpg BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
  BACKUP_DEST_DIR=./backups bash scripts/backup-object-storage.sh

# Local Compose volume (evidence_data), encrypted.
BACKUP_STORAGE_MODE=compose-volume BACKUP_ENCRYPTION=gpg \
  BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
  BACKUP_DEST_DIR=./backups bash scripts/backup-object-storage.sh

# Production-style: read from an S3-compatible remote through an rclone remote.
BACKUP_STORAGE_MODE=rclone BACKUP_STORAGE_RCLONE_SOURCE="evidence:grc-nexus-evidence" \
  BACKUP_ENCRYPTION=gpg BACKUP_GPG_RECIPIENT="backup-operator@example.test" \
  BACKUP_OFFSITE_REMOTE="offsite:grc-nexus/object-backups" \
  BACKUP_DEST_DIR=./backups bash scripts/backup-object-storage.sh
```

The local Silo bucket is for development only. For a production S3-compatible store, also use
provider-native controls such as versioning, object lock/immutability, lifecycle rules, access
logging, cross-region replication where required and least-privilege backup credentials. This
script is the portable snapshot path, not a replacement for provider guarantees.

## 5. Disposable restore drills

### 5.1 Fresh PostgreSQL dump drill

`scripts/backup-restore-drill.sh` demonstrates database backup and restore without overwriting the
source database:

1. By default, takes a custom-format dump of the Compose database into a temporary directory and
   computes its SHA-256.
2. With `DRILL_BACKUP_FILE` set, verifies the existing file's `.sha256` sidecar, decrypts
   `.dump.gpg` / `.sql.gz.gpg` with `BACKUP_GPG_PASSPHRASE_FILE` or the local gpg keyring, and
   restores `.dump`, `.dump.gpg`, `.sql.gz` or `.sql.gz.gpg` input. Generate the input with
   `scripts/backup-database.sh` or export a dump plus sidecar with a compatible checksum format.
3. Creates a throwaway database named `<POSTGRES_DB>_restore_drill` on the same PostgreSQL server.
4. Restores with `pg_restore --no-owner --exit-on-error` for custom format or `psql -v ON_ERROR_STOP=1`
   for plain SQL.
5. Checks the Alembic schema revision, the count of tables with forced RLS and the public table
   count. When comparing the source (default for a fresh dump; optional `DRILL_COMPARE_SOURCE=true`
   for an existing backup file), it compares revision, forced RLS and every public table row count.
6. Drops the throwaway database and deletes temporary files, even on failure.

`DRILL_EXPECTED_REVISION` fails the drill when the restored revision does not match the expected
value. This drill validates PostgreSQL restore on the local Compose profile; it does not test the
limited runtime role, production engine version or isolated network.

```bash
docker compose stop api web

# Fresh dump and compare against the source database.
bash scripts/backup-restore-drill.sh

# Rehearse an existing encrypted or plain backup file (source comparison skipped by default).
DRILL_BACKUP_FILE=./backups/grc_nexus_20261226T133134Z.dump.gpg \
DRILL_EXPECTED_REVISION=0023_upload_quarantine \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
  bash scripts/backup-restore-drill.sh

docker compose start api web
```

### 5.2 Object-storage restore drill

`scripts/restore-object-storage-drill.sh` verifies an object-storage archive without restoring
into production storage:

1. Selects `OBJECT_BACKUP_FILE`, or the newest matching archive in `BACKUP_DEST_DIR` (default
   `./backups`).
2. Verifies the `.sha256` sidecar and decrypts `.tar.gz.gpg` input using
   `BACKUP_GPG_PASSPHRASE_FILE` or the local gpg keyring.
3. Extracts into a temporary directory, removes it on exit, and reports file count and bytes.
4. With `OBJECT_COMPARE_PATH` set, compares every relative file path and SHA-256 hash against the
   local directory. A checksum or content mismatch exits non-zero.

```bash
OBJECT_BACKUP_FILE=./backups/object_storage_20261226T133141Z.tar.gz.gpg \
OBJECT_COMPARE_PATH=.data/evidence \
BACKUP_GPG_PASSPHRASE_FILE=/run/secrets/grc_backup_passphrase \
  bash scripts/restore-object-storage-drill.sh
```

The CI Compose smoke job exercises a fresh dump drill, an encrypted database backup restored from
its `.dump.gpg` file, and an encrypted object-storage archive restore comparison. It runs in the
ephemeral CI workspace with an ephemeral GPG passphrase; no production keys are used.

### 5.3 Recorded local drills

All rows below are synthetic local verification on Docker Desktop (Git Bash on Windows), PostgreSQL
17 Alpine, Alembic `0023_upload_quarantine`. Temporary backups and GPG home were deleted after the
runs and are not retained.

| Check | Input and result | Duration |
| --- | --- | --- |
| Fresh PostgreSQL dump drill | 294,847-byte custom dump; SHA-256 `7d463afd45c1edee82fd0b4dac0a4e6e3d1c97e5a30ffc26fdb6329bd9a1964c`; source and restored revision `0023_upload_quarantine`; 44 forced RLS tables and 53 public tables matched on both. | 48 s |
| Encrypted database backup + existing-file drill | GPG AES256 backup `grc_nexus_20261226T133134Z.dump.gpg` (70,218 bytes; SHA-256 `f14afe326258542bc8724b506c7f55fb35908421a5201f0b272eb8a5c3782b47`); sidecar verified and decrypted; restored revision `0023_upload_quarantine`, 44 forced RLS tables and 53 public tables; source comparison skipped as designed. | 4 s |
| Object-storage path backup + restore drill | Synthetic directory with 2 files; encrypted archive 342 bytes; sidecar verified, decrypted, extracted, file names and SHA-256 hashes matched. | 2 s |
| Object-storage compose-volume smoke | Local `evidence_data` volume was empty; encrypted archive 218 bytes; sidecar verified, decrypted and extracted 0 files. | 1 s |

These drills do not validate production object-storage restore, key management, off-host
retention, isolated-environment restore or approved RPO/RTO.

## 6. Restoring object storage

For production, prefer provider-native restore (snapshot or versioned bucket) when available. To
restore from a portable archive, perform this in an isolated environment first and get change
approval before writing to production:

```bash
umask 077
RESTORE_DIR="$(mktemp -d)"
TMP_ARCHIVE="$RESTORE_DIR/object_storage.tar.gz"
gpg --batch --yes --pinentry-mode loopback \
  --passphrase-file /run/secrets/grc_backup_passphrase \
  --decrypt backups/object_storage_<timestamp>.tar.gz.gpg > "$TMP_ARCHIVE"
mkdir -p "$RESTORE_DIR/evidence"
tar -xzf "$TMP_ARCHIVE" -C "$RESTORE_DIR/evidence"
# Verify the archive independently; if the original directory is available, add
# OBJECT_COMPARE_PATH=<original directory> to compare every file name and SHA-256 hash.
OBJECT_BACKUP_FILE=backups/object_storage_<timestamp>.tar.gz.gpg \
  bash scripts/restore-object-storage-drill.sh
# Upload "$RESTORE_DIR/evidence" to the approved private bucket with the approved tool and
# least-privilege credentials (for example an rclone remote), then verify sample object hashes.
# Remove "$RESTORE_DIR" after verification.
```

Restoring object storage and the database must use backups from compatible points in time:
re-uploading files without matching metadata, or restoring metadata without its file bytes, leaves
evidence, documents and quarantine records inconsistent.

## 7. Local destructive database restore

Restore replaces the current local database. Confirm that you are using the intended test or demo
environment before running these commands.

```bash
docker compose stop api web

# Encrypted custom-format backup: decrypt into a private temporary file.
umask 077
TMP_DUMP="$(mktemp)"
gpg --batch --yes --pinentry-mode loopback \
  --passphrase-file /run/secrets/grc_backup_passphrase \
  --decrypt backups/your-backup-file.dump.gpg > "$TMP_DUMP"
# With a recipient key instead: gpg --batch --yes --decrypt backups/your-backup-file.dump.gpg > "$TMP_DUMP"

docker compose exec -T db psql -U "${POSTGRES_USER:-grc_nexus}" -d postgres \
  -c "DROP DATABASE IF EXISTS \"${POSTGRES_DB:-grc_nexus}\" WITH (FORCE);"
docker compose exec -T db psql -U "${POSTGRES_USER:-grc_nexus}" -d postgres \
  -c "CREATE DATABASE \"${POSTGRES_DB:-grc_nexus}\" OWNER \"${POSTGRES_USER:-grc_nexus}\";"
docker compose exec -T db pg_restore -U "${POSTGRES_USER:-grc_nexus}" \
  -d "${POSTGRES_DB:-grc_nexus}" --no-owner --exit-on-error < "$TMP_DUMP"
rm -f "$TMP_DUMP"

# Plain SQL backup (.sql.gz, or decrypt .sql.gz.gpg to a temp file first):
# gzip -dc backups/your-backup-file.sql.gz | docker compose exec -T db psql \
#   -U "${POSTGRES_USER:-grc_nexus}" -d "${POSTGRES_DB:-grc_nexus}" -v ON_ERROR_STOP=1

# Reapply only the limited application role grants when restoring into a fresh cluster.
docker compose run --rm --no-deps --entrypoint sh migrate \
  -c "uv run --no-sync python -m app.db_bootstrap"

docker compose start api web
docker compose ps
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

The API starts only when PostgreSQL is ready and its runtime role passes the least-privilege
checks. If you restored into a fresh PostgreSQL cluster, the application role and its grants must
exist first; the `app.db_bootstrap` command above uses the `migrate` service's owner/admin URL and
is for local/test use. Do not run `app.seed` unless you need to reapply the synthetic seed marker.

Verify the restored database:

```bash
docker compose exec -T db psql -U "${POSTGRES_USER:-grc_nexus}" -d "${POSTGRES_DB:-grc_nexus}" \
  -c "SELECT version_num FROM alembic_version;" \
  -c "SELECT name, seed_version, applied_at FROM seed_runs ORDER BY applied_at;" \
  -c "SELECT count(*) AS forced_rls_tables FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity AND c.relforcerowsecurity;"
```

Also confirm the web health endpoint and a tenant-scoped API call, for example the ready check and
a synthetic organization request, then record the drill result.

## 8. Production requirements and repository boundary

**Implemented in this repository and verifiable locally:**

- Database backup script with SHA-256 sidecar, retention, GPG encryption, rclone off-host copy
  enforcement (encrypted only) and Prometheus textfile metrics.
- Object-storage backup script for local path, Compose volume and rclone sources, with the same
  encryption, off-host, metrics and checksum controls, plus a disposable restore drill.
- Database restore drill for fresh dumps and existing plain/encrypted `.dump` or `.sql.gz` files,
  with revision, forced-RLS and optional row-count comparison.
- Python tests for script encryption/checksum/metrics/off-site guard and object round-trip/tamper
  detection; CI Compose job exercises encrypted database and object backups and restores.
- Monitoring examples in [`deploy/monitoring/`](../deploy/monitoring/README.md): Prometheus scrape
  config and alert rules, Alertmanager routing placeholder and Promtail log-shipping example.

**Requires the real target environment (not verifiable in this repository):**

- Approved RPO/RTO, schedule, retention and ownership, plus a production scheduler or backup job
  runner and failure alerting.
- Production secret manager/HSM custody, key generation, rotation, recovery and separate backup
  credentials; off-host rclone remote or storage bucket, network access, least privilege,
  immutability/versioning and remote retention.
- Object-storage backup from the real private S3-compatible bucket (not local Silo), including
  quarantine prefix and provider-native snapshots if used.
- Isolated production-like restore rehearsal with the production PostgreSQL engine version, limited
  application role, real object store, measured RTO and post-restore smoke tests.
- Deployed Prometheus/Alertmanager/node_exporter/log backend, dashboards, TLS probe, paging/ticket
  receiver accounts and credentials, and a real test alert delivery.
- Durable audit outbox shipping to an independently operated append-only collector is implemented
  in the working tree (`audit_outbox` trigger and `python -m app.audit_shipper`); an approved
  external collector, retention verification and restore/failover rehearsal remain open
  ([ADR-009](decisions/ADR-009-independent-audit-log-store.md)).
- Real staging/production rollback rehearsal with the previous image tag and database rollback or
  restore.

Production rollout remains a release gate in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) and
[DEPLOYMENT.md](DEPLOYMENT.md). See [OPERATIONS.md](OPERATIONS.md) for monitoring, alert response
and rollback procedures.
