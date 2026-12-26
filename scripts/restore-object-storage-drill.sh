#!/usr/bin/env bash
set -euo pipefail

# Disposable verification drill for an object-storage backup archive.
# Verifies the SHA-256 sidecar, decrypts a GPG archive into a temporary directory,
# extracts the tar.gz archive, and optionally compares file names and SHA-256 hashes
# with OBJECT_COMPARE_PATH (for example a local evidence directory).

umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/backup-common.sh
source "$SCRIPT_DIR/lib/backup-common.sh"

fail() {
  echo "Object-storage restore drill failed: $*" >&2
  exit 1
}

BACKUP_DEST_DIR="${BACKUP_DEST_DIR:-./backups}"
BACKUP_FILE="${OBJECT_BACKUP_FILE:-}"
if [[ -z "$BACKUP_FILE" ]]; then
  shopt -s nullglob
  candidates=("$BACKUP_DEST_DIR"/object_storage_*.tar.gz \
    "$BACKUP_DEST_DIR"/object_storage_*.tar.gz.gpg)
  shopt -u nullglob
  if [[ "${#candidates[@]}" -eq 0 ]]; then
    fail "No object_storage_*.tar.gz[.gpg] archive found in '$BACKUP_DEST_DIR'."
  fi
  BACKUP_FILE="$(ls -1t "${candidates[@]}" | head -1)"
fi
if [[ ! -f "$BACKUP_FILE" || ! -r "$BACKUP_FILE" ]]; then
  fail "BACKUP_FILE must be a readable file: $BACKUP_FILE"
fi

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

START_SECONDS="$(date +%s)"
verify_backup_checksum "$BACKUP_FILE"
SHA256="$(hash_file "$BACKUP_FILE")"

ARCHIVE="$BACKUP_FILE"
if [[ "$BACKUP_FILE" == *.gpg ]]; then
  ARCHIVE="$TMP_DIR/object_storage.tar.gz"
  decrypt_backup_file "$BACKUP_FILE" "$ARCHIVE"
fi
case "$ARCHIVE" in
  *.tar.gz) ;;
  *) fail "Unsupported object-storage backup file type: $BACKUP_FILE" ;;
esac

EXTRACT_DIR="$TMP_DIR/extracted"
mkdir -p "$EXTRACT_DIR"
tar -xzf "$ARCHIVE" -C "$EXTRACT_DIR"
RESTORED_FILES="$(find "$EXTRACT_DIR" -type f | wc -l | tr -d ' ')"
RESTORED_BYTES="$(du -sk "$EXTRACT_DIR" | awk '{print $1 * 1024}')"

COMPARE_RESULT="not requested"
if [[ -n "${OBJECT_COMPARE_PATH:-}" ]]; then
  if [[ ! -d "$OBJECT_COMPARE_PATH" || ! -r "$OBJECT_COMPARE_PATH" ]]; then
    fail "OBJECT_COMPARE_PATH must be a readable directory."
  fi
  SOURCE_MANIFEST="$TMP_DIR/source.manifest"
  RESTORE_MANIFEST="$TMP_DIR/restore.manifest"
  write_manifest() {
    local root="$1"
    local output="$2"
    (
      cd "$root"
      find . -type f | LC_ALL=C sort | while IFS= read -r relative; do
        printf '%s  %s\n' "$(hash_file "$relative")" "$relative"
      done
    ) > "$output"
  }
  write_manifest "$OBJECT_COMPARE_PATH" "$SOURCE_MANIFEST"
  write_manifest "$EXTRACT_DIR" "$RESTORE_MANIFEST"
  if cmp -s "$SOURCE_MANIFEST" "$RESTORE_MANIFEST"; then
    COMPARE_RESULT="passed (file names and SHA-256 hashes matched)"
  else
    fail "Restored files differ from OBJECT_COMPARE_PATH."
  fi
fi

ELAPSED="$(( $(date +%s) - START_SECONDS ))"
echo "Object-storage restore drill passed:"
echo "  backup file: $BACKUP_FILE"
echo "  backup sha256: $SHA256"
echo "  extract target: temporary directory (removed after verification)"
echo "  restored files: $RESTORED_FILES"
echo "  restored bytes: $RESTORED_BYTES"
echo "  source comparison: $COMPARE_RESULT"
echo "  elapsed seconds: $ELAPSED"
