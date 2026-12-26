#!/usr/bin/env bash
set -euo pipefail

# Object-storage backup archive with SHA-256 sidecar, optional GPG encryption,
# optional rclone off-host copy (fails the job on copy error), Prometheus textfile
# metrics and retention pruning.
#
# Source modes:
#   BACKUP_STORAGE_MODE=path (default) archives BACKUP_STORAGE_PATH (local filesystem).
#   BACKUP_STORAGE_MODE=compose-volume streams COMPOSE_STORAGE_PATH from API_SERVICE
#                              through "docker compose run" (local Compose volume).
#   BACKUP_STORAGE_MODE=rclone copies BACKUP_STORAGE_RCLONE_SOURCE (remote:bucket/prefix)
#                            into a temporary staging directory first (requires rclone).
#
# Optional: BACKUP_DEST_DIR (default ./backups), BACKUP_RETENTION_DAYS (default 14),
#           BACKUP_ENCRYPTION (none|gpg, default none),
#           BACKUP_GPG_RECIPIENT or BACKUP_GPG_PASSPHRASE_FILE (for gpg),
#           BACKUP_OFFSITE_REMOTE (rclone remote directory; requires gpg),
#           BACKUP_METRICS_FILE (default $BACKUP_DEST_DIR/grc_nexus_object_backup.prom).
#
# Production S3-compatible providers should also enable bucket versioning,
# object lock or provider-native backups; this script is the portable snapshot path.

umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/backup-common.sh
source "$SCRIPT_DIR/lib/backup-common.sh"

fail() {
  echo "Object-storage backup failed: $*" >&2
  exit 1
}

BACKUP_STORAGE_MODE="${BACKUP_STORAGE_MODE:-path}"
BACKUP_DEST_DIR="${BACKUP_DEST_DIR:-./backups}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
API_SERVICE="${API_SERVICE:-api}"
COMPOSE_STORAGE_PATH="${COMPOSE_STORAGE_PATH:-/app/.data/evidence}"

if [[ "$BACKUP_STORAGE_MODE" != "path" && "$BACKUP_STORAGE_MODE" != "compose-volume" \
  && "$BACKUP_STORAGE_MODE" != "rclone" ]]; then
  fail "BACKUP_STORAGE_MODE must be 'path', 'compose-volume' or 'rclone'."
fi
if [[ ! "$BACKUP_RETENTION_DAYS" =~ ^[0-9]+$ ]] \
  || (( BACKUP_RETENTION_DAYS < 1 || BACKUP_RETENTION_DAYS > 3650 )); then
  fail "BACKUP_RETENTION_DAYS must be an integer between 1 and 3650."
fi
validate_backup_encryption
command -v tar >/dev/null 2>&1 || fail "tar is required."
command -v gzip >/dev/null 2>&1 || fail "gzip is required."

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

if [[ "$BACKUP_STORAGE_MODE" == "path" ]]; then
  SOURCE_PATH="${BACKUP_STORAGE_PATH:-.data/evidence}"
  if [[ ! -d "$SOURCE_PATH" || ! -r "$SOURCE_PATH" ]]; then
    fail "BACKUP_STORAGE_PATH must be a readable directory."
  fi
elif [[ "$BACKUP_STORAGE_MODE" == "compose-volume" ]]; then
  command -v docker >/dev/null 2>&1 || fail "docker is required for compose-volume mode."
else
  if [[ -z "${BACKUP_STORAGE_RCLONE_SOURCE:-}" ]]; then
    fail "BACKUP_STORAGE_RCLONE_SOURCE is required for rclone mode."
  fi
  command -v rclone >/dev/null 2>&1 || fail "rclone is required for rclone mode."
fi

mkdir -p "$BACKUP_DEST_DIR"
if [[ ! -d "$BACKUP_DEST_DIR" || ! -w "$BACKUP_DEST_DIR" ]]; then
  fail "Backup destination is not a writable directory."
fi

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
EXTENSION="tar.gz"
if [[ "$BACKUP_ENCRYPTION" == "gpg" ]]; then
  EXTENSION="tar.gz.gpg"
fi
BACKUP_NAME="object_storage_${TIMESTAMP}.${EXTENSION}"
BACKUP_FILE="$BACKUP_DEST_DIR/${BACKUP_NAME}"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
WORK_FILE="$BACKUP_DEST_DIR/.object_storage_${TIMESTAMP}.plain.tmp.$$"
TMP_FILE="$BACKUP_DEST_DIR/.${BACKUP_NAME}.tmp.$$"
TMP_CHECKSUM="$BACKUP_DEST_DIR/.${BACKUP_NAME}.sha256.tmp.$$"
BACKUP_METRICS_FILE="${BACKUP_METRICS_FILE:-$BACKUP_DEST_DIR/grc_nexus_object_backup.prom}"
STAGE_DIR="$TMP_DIR/contents"

cleanup_files() {
  rm -f "$WORK_FILE" "$TMP_FILE" "$TMP_CHECKSUM" 2>/dev/null || true
}
trap 'cleanup_files; cleanup' EXIT

START_SECONDS="$(date +%s)"
if [[ "$BACKUP_STORAGE_MODE" == "path" ]]; then
  tar -C "$SOURCE_PATH" -cf - . | gzip -c > "$WORK_FILE"
elif [[ "$BACKUP_STORAGE_MODE" == "compose-volume" ]]; then
  # Keep container-side paths unchanged when the script runs from Git Bash.
  MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*' \
    docker compose run --rm --no-deps -T --entrypoint tar "$API_SERVICE" \
    -C "$COMPOSE_STORAGE_PATH" -cf - . | gzip -c > "$WORK_FILE"
else
  mkdir -p "$STAGE_DIR"
  rclone copy "$BACKUP_STORAGE_RCLONE_SOURCE" "$STAGE_DIR" --create-empty-src-dirs
  tar -C "$STAGE_DIR" -cf - . | gzip -c > "$WORK_FILE"
fi
if [[ ! -s "$WORK_FILE" ]]; then
  fail "Object-storage archive is empty."
fi

seal_backup_file "$WORK_FILE" "$TMP_FILE"
if [[ ! -s "$TMP_FILE" ]]; then
  fail "Sealed object-storage archive is empty."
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
    \( -name "object_storage_*.tar.gz" -o -name "object_storage_*.tar.gz.gpg" \) \
    -mtime +"$BACKUP_RETENTION_DAYS" -print0
)

NOW_SECONDS="$(date +%s)"
ELAPSED="$((NOW_SECONDS - START_SECONDS))"
BYTES="$(wc -c < "$BACKUP_FILE" | tr -d ' ')"
write_backup_metrics "grc_nexus_object_backup" "$NOW_SECONDS" "$BYTES" "$ELAPSED" \
  "$BACKUP_METRICS_FILE"

echo "Object-storage backup completed:"
echo "  mode: $BACKUP_STORAGE_MODE"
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
