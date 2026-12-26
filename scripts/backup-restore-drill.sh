#!/usr/bin/env bash
set -euo pipefail

# Disposable restore drill for the local Compose PostgreSQL database.
# It takes a compressed custom-format dump, restores it into a temporary database,
# then compares schema revision, forced RLS coverage and row counts for every public table.

DB_SERVICE="${DB_SERVICE:-db}"
DB_USER="${POSTGRES_USER:-grc_nexus}"
DB_NAME="${POSTGRES_DB:-grc_nexus}"
RESTORE_DB="${DB_NAME}_restore_drill"

if [[ ! "$DB_NAME" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "POSTGRES_DB must contain only letters, digits and underscores." >&2
  exit 1
fi

compose() {
  docker compose "$@"
}

query() {
  local database="$1"
  local sql="$2"
  compose exec -T "$DB_SERVICE" psql -U "$DB_USER" -d "$database" -At -v ON_ERROR_STOP=1 -c "$sql"
}

TMP_DIR="$(mktemp -d)"
DUMP_FILE="$TMP_DIR/${DB_NAME}_restore_drill.dump"

cleanup() {
  query postgres "DROP DATABASE IF EXISTS \"$RESTORE_DB\" WITH (FORCE);" >/dev/null 2>&1 || true
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

START_SECONDS="$(date +%s)"

echo "Creating a disposable dump of database '$DB_NAME'..."
compose exec -T "$DB_SERVICE" pg_dump -U "$DB_USER" -d "$DB_NAME" \
  --format=custom --no-owner > "$DUMP_FILE"

if command -v sha256sum >/dev/null 2>&1; then
  DUMP_SHA256="$(sha256sum "$DUMP_FILE" | awk '{print $1}')"
else
  DUMP_SHA256="$(shasum -a 256 "$DUMP_FILE" | awk '{print $1}')"
fi
echo "Dump size: $(wc -c < "$DUMP_FILE") bytes; sha256: $DUMP_SHA256"

query postgres "DROP DATABASE IF EXISTS \"$RESTORE_DB\" WITH (FORCE);" >/dev/null
query postgres "CREATE DATABASE \"$RESTORE_DB\" OWNER \"$DB_USER\";" >/dev/null

echo "Restoring into disposable database '$RESTORE_DB'..."
compose exec -T "$DB_SERVICE" pg_restore -U "$DB_USER" -d "$RESTORE_DB" \
  --no-owner --exit-on-error < "$DUMP_FILE"

SOURCE_REVISION="$(query "$DB_NAME" "SELECT version_num FROM alembic_version;")"
RESTORE_REVISION="$(query "$RESTORE_DB" "SELECT version_num FROM alembic_version;")"
if [[ "$SOURCE_REVISION" != "$RESTORE_REVISION" || -z "$SOURCE_REVISION" ]]; then
  echo "Revision mismatch: source='$SOURCE_REVISION' restore='$RESTORE_REVISION'" >&2
  exit 1
fi

RLS_SQL="SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity AND c.relforcerowsecurity;"
SOURCE_RLS="$(query "$DB_NAME" "$RLS_SQL")"
RESTORE_RLS="$(query "$RESTORE_DB" "$RLS_SQL")"
if [[ "$SOURCE_RLS" != "$RESTORE_RLS" || "$SOURCE_RLS" == "0" ]]; then
  echo "RLS mismatch: source='$SOURCE_RLS' restore='$RESTORE_RLS'" >&2
  exit 1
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
  echo "Backup restore drill failed: $MISMATCHES table(s) differ." >&2
  exit 1
fi

ELAPSED="$(( $(date +%s) - START_SECONDS ))"
echo "Backup restore drill passed:"
echo "  source database: $DB_NAME"
echo "  disposable restore database: $RESTORE_DB (dropped after verification)"
echo "  dump sha256: $DUMP_SHA256"
echo "  schema revision: $SOURCE_REVISION"
echo "  tables with forced RLS: $SOURCE_RLS"
echo "  public tables compared: $TABLE_COUNT"
echo "  elapsed seconds: $ELAPSED"
