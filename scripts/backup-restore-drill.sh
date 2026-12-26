#!/usr/bin/env bash
set -euo pipefail

# Disposable restore drill for the local Compose PostgreSQL database.
# By default it takes a fresh compressed custom-format dump, restores it into a
# temporary database, then compares schema revision, forced RLS coverage and row
# counts for every public table.
#
# To rehearse an existing backup file instead (including GPG-encrypted .dump.gpg,
# .sql.gz.gpg or plain .dump/.sql.gz files), set DRILL_BACKUP_FILE. The .sha256
# sidecar is verified and GPG input is decrypted with BACKUP_GPG_PASSPHRASE_FILE
# or the local gpg keyring. Source comparison defaults to false for an existing
# backup file; set DRILL_COMPARE_SOURCE=true only when the source database still
# matches that backup snapshot.

umask 077

DB_SERVICE="${DB_SERVICE:-db}"
DB_USER="${POSTGRES_USER:-grc_nexus}"
DB_NAME="${POSTGRES_DB:-grc_nexus}"
RESTORE_DB="${DB_NAME}_restore_drill"
DRILL_BACKUP_FILE="${DRILL_BACKUP_FILE:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/backup-common.sh
source "$SCRIPT_DIR/lib/backup-common.sh"

fail() {
  echo "Backup restore drill failed: $*" >&2
  exit 1
}

if [[ ! "$DB_NAME" =~ ^[A-Za-z0-9_]+$ ]]; then
  fail "POSTGRES_DB must contain only letters, digits and underscores."
fi

compose() {
  docker compose "$@"
}

query() {
  local database="$1"
  local sql="$2"
  compose exec -T "$DB_SERVICE" psql -U "$DB_USER" -d "$database" -At -v ON_ERROR_STOP=1 -c "$sql"
}

if [[ -n "$DRILL_BACKUP_FILE" ]]; then
  COMPARE_SOURCE="${DRILL_COMPARE_SOURCE:-false}"
else
  COMPARE_SOURCE="${DRILL_COMPARE_SOURCE:-true}"
fi
if [[ "$COMPARE_SOURCE" != "true" && "$COMPARE_SOURCE" != "false" ]]; then
  fail "DRILL_COMPARE_SOURCE must be 'true' or 'false'."
fi

TMP_DIR="$(mktemp -d)"
cleanup() {
  query postgres "DROP DATABASE IF EXISTS \"$RESTORE_DB\" WITH (FORCE);" >/dev/null 2>&1 || true
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

START_SECONDS="$(date +%s)"
RESTORE_KIND="custom"
if [[ -n "$DRILL_BACKUP_FILE" ]]; then
  if [[ ! -f "$DRILL_BACKUP_FILE" || ! -r "$DRILL_BACKUP_FILE" ]]; then
    fail "DRILL_BACKUP_FILE must be a readable file."
  fi
  verify_backup_checksum "$DRILL_BACKUP_FILE"
  DUMP_SHA256="$(hash_file "$DRILL_BACKUP_FILE")"
  BACKUP_BASE="$DRILL_BACKUP_FILE"
  if [[ "$BACKUP_BASE" == *.gpg ]]; then
    RESTORE_FILE="$TMP_DIR/restore_input"
    decrypt_backup_file "$DRILL_BACKUP_FILE" "$RESTORE_FILE"
    BACKUP_BASE="${BACKUP_BASE%.gpg}"
  else
    RESTORE_FILE="$DRILL_BACKUP_FILE"
  fi
  case "$BACKUP_BASE" in
    *.dump)
      RESTORE_KIND="custom"
      ;;
    *.sql.gz)
      RESTORE_KIND="plain_gz"
      command -v gzip >/dev/null 2>&1 || fail "gzip is required for a plain SQL backup."
      ;;
    *)
      fail "Unsupported backup file type (use .dump, .dump.gpg, .sql.gz or .sql.gz.gpg)."
      ;;
  esac
  echo "Using existing backup file '$DRILL_BACKUP_FILE' (checksum verified)."
else
  RESTORE_FILE="$TMP_DIR/${DB_NAME}_restore_drill.dump"
  echo "Creating a disposable dump of database '$DB_NAME'..."
  compose exec -T "$DB_SERVICE" pg_dump -U "$DB_USER" -d "$DB_NAME" \
    --format=custom --no-owner > "$RESTORE_FILE"
  DUMP_SHA256="$(hash_file "$RESTORE_FILE")"
fi

if [[ ! -s "$RESTORE_FILE" ]]; then
  fail "Restore input is empty."
fi
echo "Backup size: $(wc -c < "$RESTORE_FILE") bytes; sha256: $DUMP_SHA256"

query postgres "DROP DATABASE IF EXISTS \"$RESTORE_DB\" WITH (FORCE);" >/dev/null
query postgres "CREATE DATABASE \"$RESTORE_DB\" OWNER \"$DB_USER\";" >/dev/null

echo "Restoring into disposable database '$RESTORE_DB'..."
if [[ "$RESTORE_KIND" == "custom" ]]; then
  compose exec -T "$DB_SERVICE" pg_restore -U "$DB_USER" -d "$RESTORE_DB" \
    --no-owner --exit-on-error < "$RESTORE_FILE"
else
  gzip -dc "$RESTORE_FILE" | compose exec -T "$DB_SERVICE" psql -U "$DB_USER" \
    -d "$RESTORE_DB" -v ON_ERROR_STOP=1 --quiet >/dev/null
fi

RESTORE_REVISION="$(query "$RESTORE_DB" "SELECT version_num FROM alembic_version;")"
if [[ -z "$RESTORE_REVISION" ]]; then
  fail "Restored database has no Alembic schema revision."
fi
if [[ -n "${DRILL_EXPECTED_REVISION:-}" && "$RESTORE_REVISION" != "$DRILL_EXPECTED_REVISION" ]]; then
  fail "Restored revision '$RESTORE_REVISION' does not match DRILL_EXPECTED_REVISION."
fi

RLS_SQL="SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity AND c.relforcerowsecurity;"
RESTORE_RLS="$(query "$RESTORE_DB" "$RLS_SQL")"
if [[ "$RESTORE_RLS" == "0" ]]; then
  fail "Restored database has no tables with forced RLS."
fi
RESTORE_TABLES="$(query "$RESTORE_DB" "SELECT count(*) FROM pg_tables WHERE schemaname = 'public';")"

if [[ "$COMPARE_SOURCE" == "true" ]]; then
  SOURCE_REVISION="$(query "$DB_NAME" "SELECT version_num FROM alembic_version;")"
  if [[ "$SOURCE_REVISION" != "$RESTORE_REVISION" || -z "$SOURCE_REVISION" ]]; then
    fail "Revision mismatch: source='$SOURCE_REVISION' restore='$RESTORE_REVISION'"
  fi
  SOURCE_RLS="$(query "$DB_NAME" "$RLS_SQL")"
  if [[ "$SOURCE_RLS" != "$RESTORE_RLS" ]]; then
    fail "RLS mismatch: source='$SOURCE_RLS' restore='$RESTORE_RLS'"
  fi
  TABLES="$(query "$DB_NAME" "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;")"
  TABLE_COUNT=0
  MISMATCHES=0
  for table in $TABLES; do
    source_count="$(query "$DB_NAME" "SELECT count(*) FROM \"$table\";")"
    restore_count="$(query "$RESTORE_DB" "SELECT count(*) FROM \"$table\";")"
    TABLE_COUNT=$((TABLE_COUNT + 1))
    if [[ "$source_count" != "$restore_count" ]]; then
      echo "Row count mismatch for $table: source=$source_count restore=$restore_count" >&2
      MISMATCHES=$((MISMATCHES + 1))
    fi
  done
  if [[ "$MISMATCHES" -ne 0 ]]; then
    fail "$MISMATCHES table(s) differ."
  fi
  SOURCE_SUMMARY="source database: $DB_NAME"
  TABLE_SUMMARY="public tables compared: $TABLE_COUNT"
else
  SOURCE_SUMMARY="source comparison: skipped (restored from existing backup file)"
  TABLE_SUMMARY="restored public tables: $RESTORE_TABLES"
fi

ELAPSED="$(( $(date +%s) - START_SECONDS ))"
echo "Backup restore drill passed:"
echo "  $SOURCE_SUMMARY"
echo "  disposable restore database: $RESTORE_DB (dropped after verification)"
print_input="fresh dump"
if [[ -n "$DRILL_BACKUP_FILE" ]]; then
  print_input="existing backup file"
fi
echo "  backup input: $print_input"
echo "  backup sha256: $DUMP_SHA256"
echo "  schema revision: $RESTORE_REVISION"
echo "  tables with forced RLS: $RESTORE_RLS"
echo "  $TABLE_SUMMARY"
echo "  elapsed seconds: $ELAPSED"
