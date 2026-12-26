#!/usr/bin/env bash
set -euo pipefail

# Timestamped PostgreSQL logical backup with a SHA-256 sidecar and retention pruning.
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
#           BACKUP_FORMAT (custom|plain, default custom), BACKUP_DB_NAME.

umask 077

BACKUP_MODE="${BACKUP_MODE:-direct}"
BACKUP_DEST_DIR="${BACKUP_DEST_DIR:-./backups}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
BACKUP_FORMAT="${BACKUP_FORMAT:-custom}"
DB_SERVICE="${DB_SERVICE:-db}"

fail() {
  echo "Backup failed: $*" >&2
  exit 1
}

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

hash_file() {
  local file="$1"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$file" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$file" | awk '{print $1}'
  else
    fail "Neither sha256sum nor shasum is available."
  fi
}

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
BACKUP_FILE="$BACKUP_DEST_DIR/${DB_NAME}_${TIMESTAMP}.${EXTENSION}"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
TMP_FILE="$BACKUP_DEST_DIR/.${DB_NAME}_${TIMESTAMP}.${EXTENSION}.tmp.$$"
TMP_CHECKSUM="$BACKUP_DEST_DIR/.${DB_NAME}_${TIMESTAMP}.${EXTENSION}.sha256.tmp.$$"

cleanup() {
  rm -f "$TMP_FILE" "$TMP_CHECKSUM" 2>/dev/null || true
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

if [[ "$BACKUP_FORMAT" == "plain" ]]; then
  run_dump | gzip -c > "$TMP_FILE"
else
  run_dump > "$TMP_FILE"
fi

if [[ ! -s "$TMP_FILE" ]]; then
  fail "pg_dump produced an empty backup."
fi

SHA256="$(hash_file "$TMP_FILE")"
printf '%s  %s\n' "$SHA256" "$(basename "$BACKUP_FILE")" > "$TMP_CHECKSUM"
chmod 600 "$TMP_FILE" "$TMP_CHECKSUM"
mv "$TMP_FILE" "$BACKUP_FILE"
mv "$TMP_CHECKSUM" "$CHECKSUM_FILE"
chmod 600 "$BACKUP_FILE" "$CHECKSUM_FILE"

PRUNED=0
while IFS= read -r -d '' old_backup; do
  rm -f "$old_backup"
  if [[ -f "${old_backup}.sha256" ]]; then
    rm -f "${old_backup}.sha256"
  fi
  PRUNED=$((PRUNED + 1))
done < <(
  find "$BACKUP_DEST_DIR" -maxdepth 1 -type f \
    \( -name "${DB_NAME}_*.dump" -o -name "${DB_NAME}_*.sql.gz" \) \
    -mtime +"$BACKUP_RETENTION_DAYS" -print0
)

BYTES="$(wc -c < "$BACKUP_FILE" | tr -d ' ')"
echo "Database backup completed:"
echo "  file: $BACKUP_FILE"
echo "  bytes: $BYTES"
echo "  sha256: $SHA256"
echo "  checksum_file: $CHECKSUM_FILE"
echo "  retention_days: $BACKUP_RETENTION_DAYS"
echo "  pruned_old_backups: $PRUNED"
