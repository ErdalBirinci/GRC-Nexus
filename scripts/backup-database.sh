#!/usr/bin/env bash
set -euo pipefail

# Timestamped PostgreSQL logical backup with a SHA-256 sidecar, optional GPG
# encryption, optional rclone off-host copy (fails the job on copy error),
# Prometheus textfile metrics and retention pruning.
#
# Modes:
#   BACKUP_MODE=direct  (default) runs local pg_dump. Set BACKUP_DATABASE_URL (libpq URI,
#                       postgresql://...) or standard libpq variables such as PGDATABASE.
#                       The URL must not embed a password; use PGPASSWORD or ~/.pgpass.
#   BACKUP_MODE=compose runs pg_dump through "docker compose exec" in DB_SERVICE
#                       (local Compose conventions, POSTGRES_USER/POSTGRES_DB).
#
# Required settings in direct mode: BACKUP_DATABASE_URL or PGDATABASE.
# Optional: BACKUP_DEST_DIR (default ./backups), BACKUP_RETENTION_DAYS (default 14),
#           BACKUP_FORMAT (custom|plain, default custom), BACKUP_DB_NAME,
#           BACKUP_ENCRYPTION (none|gpg, default none),
#           BACKUP_GPG_RECIPIENT or BACKUP_GPG_PASSPHRASE_FILE (for gpg),
#           BACKUP_OFFSITE_REMOTE (rclone remote directory; requires gpg),
#           BACKUP_METRICS_FILE (default $BACKUP_DEST_DIR/grc_nexus_backup.prom).

umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/backup-common.sh
source "$SCRIPT_DIR/lib/backup-common.sh"

fail() {
  echo "Backup failed: $*" >&2
  exit 1
}

BACKUP_MODE="${BACKUP_MODE:-direct}"
BACKUP_DEST_DIR="${BACKUP_DEST_DIR:-./backups}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
BACKUP_FORMAT="${BACKUP_FORMAT:-custom}"
DB_SERVICE="${DB_SERVICE:-db}"

if [[ "$BACKUP_MODE" != "direct" && "$BACKUP_MODE" != "compose" ]]; then
  fail "BACKUP_MODE must be 'direct' or 'compose'."
fi
if [[ "$BACKUP_FORMAT" != "custom" && "$BACKUP_FORMAT" != "plain" ]]; then
  fail "BACKUP_FORMAT must be 'custom' or 'plain'."
fi
if [[ ! "$BACKUP_RETENTION_DAYS" =~ ^[0-9]+$ ]] \
  || (( BACKUP_RETENTION_DAYS < 1 || BACKUP_RETENTION_DAYS > 3650 )); then
  fail "BACKUP_RETENTION_DAYS must be an integer between 1 and 3650."
fi
validate_backup_encryption

if [[ "$BACKUP_MODE" == "compose" ]]; then
  command -v docker >/dev/null 2>&1 || fail "docker is required for BACKUP_MODE=compose."
  DB_USER="${POSTGRES_USER:-grc_nexus}"
  DB_NAME="${BACKUP_DB_NAME:-${POSTGRES_DB:-grc_nexus}}"
  if [[ ! "$DB_USER" =~ ^[A-Za-z0-9_]+$ ]]; then
    fail "POSTGRES_USER contains unsupported characters."
  fi
else
  if [[ -z "${BACKUP_DATABASE_URL:-}" && -z "${PGDATABASE:-}" ]]; then
    fail "BACKUP_DATABASE_URL or PGDATABASE is required in direct mode."
  fi
  if [[ -n "${BACKUP_DATABASE_URL:-}" ]]; then
    case "$BACKUP_DATABASE_URL" in
      postgresql://*|postgres://*) ;;
      postgresql+asyncpg://*)
        fail "BACKUP_DATABASE_URL must use postgresql://, not postgresql+asyncpg://."
        ;;
      *)
        fail "BACKUP_DATABASE_URL must start with postgresql:// or postgres://."
        ;;
    esac
    if [[ "$BACKUP_DATABASE_URL" =~ ^postgres(ql)?://[^/@:]+:[^/@]*@ ]]; then
      fail "BACKUP_DATABASE_URL must not embed a password; use PGPASSWORD or ~/.pgpass."
    fi
    if [[ "${BACKUP_DATABASE_URL,,}" == *"password="* ]]; then
      fail "BACKUP_DATABASE_URL must not embed a password; use PGPASSWORD or ~/.pgpass."
    fi
  fi
  command -v pg_dump >/dev/null 2>&1 || fail "pg_dump is required in direct mode."
  if [[ "$BACKUP_FORMAT" == "plain" ]]; then
    command -v gzip >/dev/null 2>&1 || fail "gzip is required for plain backups."
  fi
  DB_NAME="${BACKUP_DB_NAME:-${PGDATABASE:-}}"
  if [[ -z "$DB_NAME" && -n "${BACKUP_DATABASE_URL:-}" ]]; then
    without_query="${BACKUP_DATABASE_URL%%\?*}"
    DB_NAME="${without_query##*/}"
  fi
  DB_NAME="${DB_NAME:-grc_nexus}"
fi

if [[ ! "$DB_NAME" =~ ^[A-Za-z0-9_]+$ ]]; then
  fail "Backup database name must contain only letters, digits and underscores."
fi

mkdir -p "$BACKUP_DEST_DIR"
if [[ ! -d "$BACKUP_DEST_DIR" || ! -w "$BACKUP_DEST_DIR" ]]; then
  fail "Backup destination is not a writable directory."
fi

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
if [[ "$BACKUP_FORMAT" == "plain" ]]; then
  EXTENSION="sql.gz"
else
  EXTENSION="dump"
fi
if [[ "$BACKUP_ENCRYPTION" == "gpg" ]]; then
  EXTENSION="${EXTENSION}.gpg"
fi
BACKUP_NAME="${DB_NAME}_${TIMESTAMP}.${EXTENSION}"
BACKUP_FILE="$BACKUP_DEST_DIR/${BACKUP_NAME}"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
WORK_FILE="$BACKUP_DEST_DIR/.${DB_NAME}_${TIMESTAMP}.plain.tmp.$$"
TMP_FILE="$BACKUP_DEST_DIR/.${BACKUP_NAME}.tmp.$$"
TMP_CHECKSUM="$BACKUP_DEST_DIR/.${BACKUP_NAME}.sha256.tmp.$$"
BACKUP_METRICS_FILE="${BACKUP_METRICS_FILE:-$BACKUP_DEST_DIR/grc_nexus_backup.prom}"

cleanup() {
  rm -f "$WORK_FILE" "$TMP_FILE" "$TMP_CHECKSUM" 2>/dev/null || true
}
trap cleanup EXIT

run_dump() {
  if [[ "$BACKUP_MODE" == "compose" ]]; then
    docker compose exec -T "$DB_SERVICE" pg_dump -U "$DB_USER" -d "$DB_NAME" \
      --format="$BACKUP_FORMAT" --no-owner
  else
    local dump_args=(--format="$BACKUP_FORMAT" --no-owner)
    if [[ -n "${BACKUP_DATABASE_URL:-}" ]]; then
      dump_args+=(--dbname="$BACKUP_DATABASE_URL")
    fi
    pg_dump "${dump_args[@]}"
  fi
}

START_SECONDS="$(date +%s)"
if [[ "$BACKUP_FORMAT" == "plain" ]]; then
  run_dump | gzip -c > "$WORK_FILE"
else
  run_dump > "$WORK_FILE"
fi
if [[ ! -s "$WORK_FILE" ]]; then
  fail "pg_dump produced an empty backup."
fi

seal_backup_file "$WORK_FILE" "$TMP_FILE"
if [[ ! -s "$TMP_FILE" ]]; then
  fail "Sealed backup file is empty."
fi
SHA256="$(hash_file "$TMP_FILE")"
printf '%s  %s\n' "$SHA256" "$BACKUP_NAME" > "$TMP_CHECKSUM"
chmod 600 "$TMP_FILE" "$TMP_CHECKSUM"
mv "$TMP_FILE" "$BACKUP_FILE"
mv "$TMP_CHECKSUM" "$CHECKSUM_FILE"
chmod 600 "$BACKUP_FILE" "$CHECKSUM_FILE"

copy_backup_offsite "$BACKUP_FILE" "$CHECKSUM_FILE"

PRUNED=0
while IFS= read -r -d '' old_backup; do
  rm -f "$old_backup" "${old_backup}.sha256"
  PRUNED=$((PRUNED + 1))
done < <(
  find "$BACKUP_DEST_DIR" -maxdepth 1 -type f \
    \( -name "${DB_NAME}_*.dump" -o -name "${DB_NAME}_*.dump.gpg" \
      -o -name "${DB_NAME}_*.sql.gz" -o -name "${DB_NAME}_*.sql.gz.gpg" \) \
    -mtime +"$BACKUP_RETENTION_DAYS" -print0
)

NOW_SECONDS="$(date +%s)"
ELAPSED="$((NOW_SECONDS - START_SECONDS))"
BYTES="$(wc -c < "$BACKUP_FILE" | tr -d ' ')"
write_backup_metrics "grc_nexus_database_backup" "$NOW_SECONDS" "$BYTES" "$ELAPSED" \
  "$BACKUP_METRICS_FILE"

echo "Database backup completed:"
echo "  file: $BACKUP_FILE"
echo "  bytes: $BYTES"
echo "  sha256: $SHA256"
echo "  checksum_file: $CHECKSUM_FILE"
echo "  encryption: $BACKUP_ENCRYPTION"
echo "  retention_days: $BACKUP_RETENTION_DAYS"
echo "  pruned_old_backups: $PRUNED"
if [[ -n "${BACKUP_OFFSITE_REMOTE:-}" ]]; then
  echo "  offsite_copy: rclone"
fi
echo "  metrics_file: $BACKUP_METRICS_FILE"
