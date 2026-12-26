# GRC Nexus — Backup and Restore Runbook

**Current scope:** local Docker Compose demonstration database, with a production checklist  
**Status:** Phase 7 runbook for release candidate 0.7.0-rc.1  
**Release data:** synthetic demo data only; not approved for real company or personal data

No recovery point objective (RPO) or recovery time objective (RTO) is set by this repository. The
deploying organization must agree those values, encryption, storage location, access control,
retention and tested restore procedures before processing real data.

## 1. What is backed up

The local Compose profile runs PostgreSQL 17 with a named volume. A custom-format `pg_dump`
contains all public tables and data, including:

- Tenant organizations, users, memberships, roles and permissions.
- ISMS controls, risks, evidence metadata, documents, audits, findings and actions.
- Append-only tenant audit events, invitation/outbox data and aggregate metrics.
- Schema revision in `alembic_version` and synthetic seed history in `seed_runs`.
- Row-level security grants and policies for the limited application role.

At release 0.7.0-rc.1 the database has 42 public tables, of which 34 enforce forced RLS, and the
schema revision is `0022_vendors_ai`.

**Not included in a database dump:** evidence and document file bytes stored outside PostgreSQL.
The Compose stack stores them in the local S3-compatible Silo bucket (`grc-nexus-evidence`) by
default, or in the `evidence_data` volume when `COMPOSE_EVIDENCE_STORAGE_BACKEND=local`. Back up the
object store or volume separately. A local backup on the same workstation or host does not protect
against a lost or compromised host; do not treat it as a production backup.

## 2. Local manual backup

Use the backup script from the repository root. It creates a timestamped dump, a SHA-256 sidecar
compatible with `sha256sum -c`, applies restrictive permissions (umask 077 / mode 600) and prunes
old backups by `BACKUP_RETENTION_DAYS` (default 14).

```bash
# Direct mode (default): use BACKUP_DATABASE_URL (libpq URI, postgresql://...).
PGPASSWORD="..." \
BACKUP_DATABASE_URL="postgresql://grc_nexus_backup@db.example.test:5432/grc_nexus" \
  BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh

# Compose mode: dumps the local db service through Docker Compose.
BACKUP_MODE=compose BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh

# Verify the latest backup.
(cd backups && sha256sum -c "$(ls -1t *.dump.sha256 | head -1)")
```

The script does not print secrets. Prefer stopping application writers for a consistent
maintenance backup:

```bash
docker compose stop api web
BACKUP_DEST_DIR=./backups bash scripts/backup-database.sh
docker compose start api web
```

Store production backups off-host in an encrypted, access-restricted location with retention and
monitoring in line with the agreed policy. `backups/` is ignored by Git.

## 3. Disposable restore drill (recommended verification)

`scripts/backup-restore-drill.sh` demonstrates backup and restore without overwriting the source
database:

1. Takes a custom-format dump of the Compose database into a temporary directory.
2. Computes and prints the SHA-256 checksum of the dump.
3. Creates a throwaway database named `<POSTGRES_DB>_restore_drill` on the same PostgreSQL server.
4. Restores the dump with `pg_restore --no-owner --exit-on-error`.
5. Compares the Alembic schema revision, the count of tables with forced RLS and the row count of
   every public table between source and restored databases.
6. Drops the throwaway database and deletes temporary files, even on failure.

Run from the repository root with writers stopped so row counts stay consistent:

```bash
docker compose stop api web
bash scripts/backup-restore-drill.sh
docker compose start api web
```

The CI Compose smoke job runs the same drill after stopping `api` and `web`, before it tears the
stack down. The script exits non-zero on any revision, RLS or row-count mismatch.

### Recorded local drill

| Field | Result |
| --- | --- |
| Date | 2026-12-26 |
| Operator | Local release-candidate verification (automated drill script) |
| Target environment | Local Docker Compose on Docker Desktop, PostgreSQL 17 Alpine |
| Source database | `grc_nexus` |
| Disposable restore database | `grc_nexus_restore_drill` (dropped after verification) |
| Backup | Temporary custom-format dump, 231,416 bytes; not retained after the drill |
| Dump SHA-256 | `acbf09e1fd92264697c4fc326d17c9ee4a2b261fb567fb5087e798863bd7089b` |
| Schema revision | `0022_vendors_ai` on both source and restore |
| Tables with forced RLS | 34 on both source and restore |
| Public tables compared | 42, all row counts matched |
| Result | Passed |
| Elapsed | 42 seconds |

This drill validates PostgreSQL restore on the local profile. It does not validate production
object-storage restore, encryption, key management, off-host retention or RPO/RTO.

## 4. Local destructive restore

Restore replaces the current local database. Confirm that you are using the intended test or demo
environment before running these commands.

```bash
docker compose stop api web

docker compose exec -T db psql -U "${POSTGRES_USER:-grc_nexus}" -d postgres \
  -c "DROP DATABASE IF EXISTS \"${POSTGRES_DB:-grc_nexus}\" WITH (FORCE);"
docker compose exec -T db psql -U "${POSTGRES_USER:-grc_nexus}" -d postgres \
  -c "CREATE DATABASE \"${POSTGRES_DB:-grc_nexus}\" OWNER \"${POSTGRES_USER:-grc_nexus}\";"
docker compose exec -T db pg_restore -U "${POSTGRES_USER:-grc_nexus}" \
  -d "${POSTGRES_DB:-grc_nexus}" --no-owner --clean --if-exists \
  < backups/your-backup-file.dump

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

## 5. Production requirements

Before real data is stored, the deploying organization must define and test:

- Database backup schedule, retention, encryption and off-host storage.
- Separate backup credentials and restricted restore access with separation of duties.
- Secret management for encryption keys and database credentials.
- Point-in-time recovery where required.
- Object-storage backup or versioning for evidence and document files.
- Agreed RPO and RTO, alerting for backup age and failures, and scheduled restore drills.
- Incident handling and deletion procedures that meet legal and contractual duties.
- A tested restore into an isolated environment using the production database engine version and
  the limited application role.

Backup copies contain the same sensitive data as the database and object store. Protect them with
the same or stronger controls. Production restore remains a release gate in
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) and [DEPLOYMENT.md](DEPLOYMENT.md).
