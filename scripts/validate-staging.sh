#!/usr/bin/env bash
set -euo pipefail

# Staging operator preflight. Checks required environment variables without printing
# their values, then verifies the API liveness and readiness endpoints.
#
# Required environment: STAGING_API_URL plus the staging API configuration variables.
# Optional: EXPECTED_API_VERSION, STAGING_ALLOW_HTTP=true for internal HTTP checks.

FAILURES=0
TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

fail_check() {
  echo "FAIL: $*" >&2
  FAILURES=$((FAILURES + 1))
}

pass_check() {
  echo "PASS: $*"
}

require_var() {
  local name="$1"
  local value="${!name:-}"
  if [[ -z "$value" ]]; then
    fail_check "$name is required."
    return
  fi
  if [[ "$value" == *CHANGE_ME* ]]; then
    fail_check "$name still contains a CHANGE_ME placeholder."
    return
  fi
  pass_check "$name is set."
}

SAFE_VARS=(
  APP_ENV
  AUTH_MODE
  API_DOCS_ENABLED
  APP_PUBLIC_URL
  CORS_ORIGINS
  DATABASE_URL
  OIDC_ISSUER_URL
  OIDC_CLIENT_ID
  OIDC_CLIENT_SECRET
  OIDC_REDIRECT_URI
  EMAIL_FROM
  SMTP_HOST
  SMTP_SECURITY
  EVIDENCE_STORAGE_BACKEND
  SESSION_COOKIE_SECURE
  MALWARE_SCANNER_BACKEND
  AUTH_RATE_LIMIT_ENABLED
  AUDIT_SHIPPING_ENABLED
)
for name in "${SAFE_VARS[@]}"; do
  require_var "$name"
done
if [[ -n "${SMTP_USERNAME:-}" || -n "${SMTP_PASSWORD:-}" ]]; then
  require_var SMTP_USERNAME
  require_var SMTP_PASSWORD
fi

if [[ -n "${APP_ENV:-}" ]]; then
  if [[ "$APP_ENV" != "staging" ]]; then
    fail_check "APP_ENV must be 'staging' for this preflight."
  else
    pass_check "APP_ENV is staging."
  fi
fi
if [[ -n "${AUTH_MODE:-}" ]]; then
  if [[ "$AUTH_MODE" != "oidc" ]]; then
    fail_check "AUTH_MODE must be 'oidc' in staging."
  else
    pass_check "AUTH_MODE is oidc."
  fi
fi
if [[ -n "${API_DOCS_ENABLED:-}" ]]; then
  if [[ "$API_DOCS_ENABLED" != "false" ]]; then
    fail_check "API_DOCS_ENABLED must be 'false' in staging."
  else
    pass_check "API docs are disabled."
  fi
fi
if [[ -n "${SESSION_COOKIE_SECURE:-}" ]]; then
  if [[ "$SESSION_COOKIE_SECURE" != "true" ]]; then
    fail_check "SESSION_COOKIE_SECURE must be 'true' in staging."
  else
    pass_check "Session cookie secure flag is enabled."
  fi
fi
if [[ -n "${CORS_ORIGINS:-}" ]]; then
  if [[ "$CORS_ORIGINS" == *"*"* ]]; then
    fail_check "CORS_ORIGINS must not contain a wildcard."
  else
    pass_check "CORS_ORIGINS has no wildcard."
  fi
fi
if [[ -n "${EVIDENCE_STORAGE_BACKEND:-}" ]]; then
  if [[ "$EVIDENCE_STORAGE_BACKEND" == "local" ]]; then
    fail_check "EVIDENCE_STORAGE_BACKEND must not be 'local' in staging."
  else
    pass_check "Evidence storage backend is not local."
  fi
fi
if [[ -n "${OIDC_REDIRECT_URI:-}" ]]; then
  if [[ "$OIDC_REDIRECT_URI" != https://* ]]; then
    fail_check "OIDC_REDIRECT_URI must use https:// in staging."
  else
    pass_check "OIDC_REDIRECT_URI uses https."
  fi
fi
if [[ -n "${APP_PUBLIC_URL:-}" ]]; then
  if [[ "$APP_PUBLIC_URL" != https://* ]]; then
    fail_check "APP_PUBLIC_URL must use https:// in staging."
  else
    pass_check "APP_PUBLIC_URL uses https."
  fi
fi
if [[ -n "${DATABASE_URL:-}" ]]; then
  if [[ "$DATABASE_URL" != postgresql+asyncpg://* ]]; then
    fail_check "DATABASE_URL must use the postgresql+asyncpg:// scheme."
  else
    pass_check "DATABASE_URL uses asyncpg."
  fi
fi
if [[ -n "${AUTH_RATE_LIMIT_ENABLED:-}" ]]; then
  if [[ "$AUTH_RATE_LIMIT_ENABLED" != "true" ]]; then
    fail_check "AUTH_RATE_LIMIT_ENABLED must be 'true' in staging."
  else
    pass_check "Auth rate limiting is enabled."
  fi
fi
if [[ -n "${MALWARE_SCANNER_BACKEND:-}" ]]; then
  case "$MALWARE_SCANNER_BACKEND" in
    clamav)
      pass_check "Malware scanner backend is clamav."
      ;;
    noop)
      fail_check "MALWARE_SCANNER_BACKEND=noop is not allowed in staging."
      ;;
    *)
      fail_check "MALWARE_SCANNER_BACKEND must be 'clamav' in staging."
      ;;
  esac
fi
if [[ "${MALWARE_SCANNER_BACKEND:-}" == "clamav" ]]; then
  require_var CLAMAV_HOST
fi
if [[ -n "${AUDIT_SHIPPING_ENABLED:-}" ]]; then
  if [[ "$AUDIT_SHIPPING_ENABLED" != "true" ]]; then
    fail_check "AUDIT_SHIPPING_ENABLED must be 'true' in staging."
  else
    pass_check "Audit event shipping is enabled."
  fi
fi

API_URL="${STAGING_API_URL:-}"
if [[ -z "$API_URL" ]]; then
  fail_check "STAGING_API_URL is required."
else
  case "$API_URL" in
    https://*) ;;
    http://*)
      if [[ "${STAGING_ALLOW_HTTP:-false}" == "true" ]]; then
        pass_check "STAGING_API_URL uses HTTP because STAGING_ALLOW_HTTP=true."
      else
        fail_check "STAGING_API_URL must use https:// (set STAGING_ALLOW_HTTP=true only for internal tests)."
      fi
      ;;
    *)
      fail_check "STAGING_API_URL must start with https://."
      ;;
  esac
fi

if ! command -v curl >/dev/null 2>&1; then
  fail_check "curl is required to check the staging API."
fi

if [[ "$FAILURES" -eq 0 ]]; then
  API_URL="${API_URL%/}"
  LIVE_BODY="$TMP_DIR/live.json"
  LIVE_STATUS="$(curl --silent --show-error --max-time 10 --output "$LIVE_BODY" \
    --write-out '%{http_code}' "$API_URL/api/v1/health/live" || echo "000")"
  if [[ "$LIVE_STATUS" == "200" ]] && grep -q '"status":"ok"' "$LIVE_BODY"; then
    pass_check "GET /api/v1/health/live returned 200 with status ok."
  else
    fail_check "GET /api/v1/health/live failed (HTTP $LIVE_STATUS)."
  fi

  READY_BODY="$TMP_DIR/ready.json"
  READY_STATUS="$(curl --silent --show-error --max-time 10 --output "$READY_BODY" \
    --write-out '%{http_code}' "$API_URL/api/v1/health/ready" || echo "000")"
  if [[ "$READY_STATUS" == "200" ]] && grep -q '"status":"ready"' "$READY_BODY"; then
    pass_check "GET /api/v1/health/ready returned 200 with status ready."
  else
    fail_check "GET /api/v1/health/ready failed (HTTP $READY_STATUS)."
  fi

  if [[ -n "${EXPECTED_API_VERSION:-}" ]]; then
    if grep -Fq "\"version\":\"${EXPECTED_API_VERSION}\"" "$LIVE_BODY"; then
      pass_check "Live endpoint reports expected API version."
    else
      fail_check "Live endpoint version does not match EXPECTED_API_VERSION."
    fi
  fi
else
  echo "Skipping API endpoint checks because configuration checks failed." >&2
fi

if [[ "$FAILURES" -ne 0 ]]; then
  echo "Staging validation failed with $FAILURES issue(s)." >&2
  exit 1
fi
echo "Staging validation passed."
