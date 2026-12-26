#!/usr/bin/env bash
# Shared helpers for repository backup scripts. Callers must define fail() and use umask 077.

validate_backup_encryption() {
  BACKUP_ENCRYPTION="${BACKUP_ENCRYPTION:-none}"
  if [[ "$BACKUP_ENCRYPTION" != "none" && "$BACKUP_ENCRYPTION" != "gpg" ]]; then
    fail "BACKUP_ENCRYPTION must be 'none' or 'gpg'."
  fi
  if [[ "$BACKUP_ENCRYPTION" == "gpg" ]]; then
    command -v gpg >/dev/null 2>&1 || fail "gpg is required for BACKUP_ENCRYPTION=gpg."
    if [[ -n "${BACKUP_GPG_RECIPIENT:-}" && -n "${BACKUP_GPG_PASSPHRASE_FILE:-}" ]]; then
      fail "Set only one of BACKUP_GPG_RECIPIENT or BACKUP_GPG_PASSPHRASE_FILE."
    fi
    if [[ -z "${BACKUP_GPG_RECIPIENT:-}" && -z "${BACKUP_GPG_PASSPHRASE_FILE:-}" ]]; then
      fail "BACKUP_ENCRYPTION=gpg requires BACKUP_GPG_RECIPIENT or BACKUP_GPG_PASSPHRASE_FILE."
    fi
    if [[ -n "${BACKUP_GPG_RECIPIENT:-}" && "${BACKUP_GPG_RECIPIENT}" == -* ]]; then
      fail "BACKUP_GPG_RECIPIENT must not start with a hyphen."
    fi
    if [[ -n "${BACKUP_GPG_PASSPHRASE_FILE:-}" ]]; then
      if [[ ! -f "$BACKUP_GPG_PASSPHRASE_FILE" || ! -r "$BACKUP_GPG_PASSPHRASE_FILE" \
        || ! -s "$BACKUP_GPG_PASSPHRASE_FILE" ]]; then
        fail "BACKUP_GPG_PASSPHRASE_FILE must be a readable, non-empty file."
      fi
    fi
  fi
  if [[ -n "${BACKUP_OFFSITE_REMOTE:-}" ]]; then
    if [[ "$BACKUP_ENCRYPTION" != "gpg" ]]; then
      fail "BACKUP_OFFSITE_REMOTE requires BACKUP_ENCRYPTION=gpg; plaintext backups must not leave the host."
    fi
    command -v rclone >/dev/null 2>&1 || fail "rclone is required when BACKUP_OFFSITE_REMOTE is set."
    if [[ "${BACKUP_OFFSITE_REMOTE}" == -* ]]; then
      fail "BACKUP_OFFSITE_REMOTE must not start with a hyphen."
    fi
  fi
}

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

encrypt_backup_file() {
  local source="$1"
  local target="$2"
  if [[ -n "${BACKUP_GPG_RECIPIENT:-}" ]]; then
    gpg --batch --yes --trust-model always --recipient "$BACKUP_GPG_RECIPIENT" \
      --encrypt --output "$target" "$source"
  else
    gpg --batch --yes --symmetric --cipher-algo AES256 --pinentry-mode loopback \
      --passphrase-file "$BACKUP_GPG_PASSPHRASE_FILE" --output "$target" "$source"
  fi
}

decrypt_backup_file() {
  local source="$1"
  local target="$2"
  command -v gpg >/dev/null 2>&1 || fail "gpg is required to decrypt this backup."
  if [[ -n "${BACKUP_GPG_PASSPHRASE_FILE:-}" ]]; then
    if [[ ! -f "$BACKUP_GPG_PASSPHRASE_FILE" || ! -r "$BACKUP_GPG_PASSPHRASE_FILE" \
      || ! -s "$BACKUP_GPG_PASSPHRASE_FILE" ]]; then
      fail "BACKUP_GPG_PASSPHRASE_FILE must be a readable, non-empty file."
    fi
    gpg --batch --yes --pinentry-mode loopback \
      --passphrase-file "$BACKUP_GPG_PASSPHRASE_FILE" --decrypt --output "$target" "$source"
  else
    gpg --batch --yes --decrypt --output "$target" "$source"
  fi
}

seal_backup_file() {
  local source="$1"
  local target="$2"
  if [[ "$BACKUP_ENCRYPTION" == "gpg" ]]; then
    encrypt_backup_file "$source" "$target"
    rm -f "$source"
  else
    mv "$source" "$target"
  fi
}

verify_backup_checksum() {
  local file="$1"
  local checksum_file="${file}.sha256"
  if [[ ! -f "$checksum_file" || ! -s "$checksum_file" ]]; then
    fail "Checksum sidecar '$checksum_file' is missing or empty."
  fi
  local expected
  local actual
  expected="$(awk 'NR==1 {print $1}' "$checksum_file")"
  actual="$(hash_file "$file")"
  if [[ -z "$expected" || "$expected" != "$actual" ]]; then
    fail "Checksum mismatch for '$file'."
  fi
}

copy_backup_offsite() {
  local file="$1"
  local checksum_file="$2"
  if [[ -n "${BACKUP_OFFSITE_REMOTE:-}" ]]; then
    local remote_dir="${BACKUP_OFFSITE_REMOTE%/}"
    rclone copyto "$file" "$remote_dir/$(basename "$file")" --immutable
    rclone copyto "$checksum_file" "$remote_dir/$(basename "$checksum_file")" --immutable
  fi
}

write_backup_metrics() {
  local prefix="$1"
  local now="$2"
  local bytes="$3"
  local elapsed="$4"
  local metrics_file="$5"
  mkdir -p "$(dirname "$metrics_file")"
  local tmp_file="${metrics_file}.tmp.$$"
  cat > "$tmp_file" <<EOF
# HELP ${prefix}_last_success_timestamp_seconds Unix time of the last successful backup.
# TYPE ${prefix}_last_success_timestamp_seconds gauge
${prefix}_last_success_timestamp_seconds ${now}
# HELP ${prefix}_last_size_bytes Size in bytes of the last successful backup file.
# TYPE ${prefix}_last_size_bytes gauge
${prefix}_last_size_bytes ${bytes}
# HELP ${prefix}_last_duration_seconds Duration in seconds of the last successful backup.
# TYPE ${prefix}_last_duration_seconds gauge
${prefix}_last_duration_seconds ${elapsed}
EOF
  chmod 640 "$tmp_file"
  mv "$tmp_file" "$metrics_file"
}
