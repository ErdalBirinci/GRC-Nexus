# GRC Nexus — Backup and Restore Runbook

**Current scope:** local Docker Compose demonstration database  
**Status:** initial Phase 0 runbook. Production backup policy is not defined.

No recovery point objective (RPO) or recovery time objective (RTO) is set in Phase 0. The
deploying organization must agree those values, encryption, storage location, access control and
retention before processing real data.

## 1. What exists now

The local Compose profile runs PostgreSQL 17 with a named volume. The only table is `seed_runs`,
which stores applied synthetic seed batches. Losing the local volume loses no real business data,
because none should be stored in this build.

A local backup does not protect against a lost workstation or a compromised host. Do not treat a
file on the same machine as a production backup.

## 2. Local backup

From the repository root, with `db` running:

```bash
mkdir -p backups
docker compose exec -T db pg_dump -U grc_nexus -d grc_nexus -Fc > "backups/grc_nexus_$(date +%Y%m%d_%H%M%S).dump"
```

This writes a compressed custom-format dump. The `backups/` directory is ignored by Git.

Use the `POSTGRES_USER` and `POSTGRES_DB` values from `.env` if you changed them.

## 3. Local restore

Restore replaces the current local database. Confirm that you are using the intended test or demo
environment before you run these commands.

```bash
docker compose stop api web

docker compose exec -T db psql -U grc_nexus -d postgres \
  -c "DROP DATABASE IF EXISTS grc_nexus WITH (FORCE);"
docker compose exec -T db psql -U grc_nexus -d postgres \
  -c "CREATE DATABASE grc_nexus OWNER grc_nexus;"
docker compose exec -T db pg_restore -U grc_nexus -d grc_nexus --no-owner --clean --if-exists \
  < backups/your-backup-file.dump

docker compose start api web
docker compose ps
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

Then run the seed command if the restored database needs the synthetic seed marker:

```bash
docker compose exec -T api uv run --no-sync python -m app.seed
```

Finally, check that the expected schema revision and rows exist:

```bash
docker compose exec -T db psql -U grc_nexus -d grc_nexus \
  -c "SELECT version_num FROM alembic_version;" \
  -c "SELECT name, seed_version, applied_at FROM seed_runs;"
```

## 4. Verification status

Do not claim that restore works until it has been exercised against a disposable database.
Record each drill with:

- Date and operator.
- Source backup file and checksum.
- Target environment.
- Commands used.
- Schema revision and row counts before and after.
- Result and elapsed time.

No production restore drill has been performed. Phase 7 requires a tested backup and restore
demonstration.

## 5. Production requirements

Before real data is stored, the deploying organization must define:

- Database backup schedule, retention and encryption.
- Separate storage for backups, with restricted access.
- Secret management for encryption keys and database credentials.
- Point-in-time recovery where required.
- Object-storage backup or versioning for evidence and document files.
- Restore tests on a schedule.
- Incident handling and deletion procedures that meet legal and contractual duties.

Backup copies contain the same sensitive data as the database. Protect them with the same or
stronger controls.
