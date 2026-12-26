#!/usr/bin/env bash
set -euo pipefail

# Staging operator preflight. Checks required environment variables without printing
# their values, then verifies the deployed API and web endpoints over the public URL:
# liveness/readiness, security headers, disabled API docs, operational metrics, auth
# gate, OIDC login redirect, web health and web security headers.
#
# Required environment: STAGING_API_URL plus the staging API configuration variables.
# Optional: STAGING_WEB_URL (defaults to APP_PUBLIC_URL), EXPECTED_API_VERSION,
# STAGING_ALLOW_HTTP=true for internal HTTP checks.
#
# The OIDC login check performs one GET /api/v1/auth/login (counting toward the login
# rate limit and creating a short-lived login transaction). It sends no credentials.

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
  elif [[ "$value" == *CHANGE_ME* ]]; then
    fail_check "$name still contains a CHANGE_ME placeholder."
  else
    pass_check "$name is set."
  fi
}

header_has() {
  grep -qiE "$2" "$1"
}

check_url_scheme() {
  local label="$1"
  local value="$2"
  case "$value" in
    https://*)
      pass_check "$label uses https."
      ;;
    http://*)
      if [[ "${STAGING_ALLOW_HTTP:-false}" == "true" ]]; then
        pass_check "$label uses HTTP because STAGING_ALLOW_HTTP=true."
      else
        fail_check "$label must use https:// (set STAGING_ALLOW_HTTP=true only for internal tests)."
      fi
      ;;
    *)
      fail_check "$label must start with https://."
      ;;
  esac
}

fetch_url() {
  local url="$1"
  local body="$2"
  local headers="${3:-}"
  if [[ -n "$headers" ]]; then
    REQUEST_STATUS="$(curl --silent --show-error --max-time 10 --dump-header "$headers" \
      --output "$body" --write-out '%{http_code}' "$url" || echo "000")"
  else
    REQUEST_STATUS="$(curl --silent --show-error --max-time 10 --output "$body" \
      --write-out '%{http_code}' "$url" || echo "000")"
  fi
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
  [[ "$APP_ENV" == "staging" ]] \
    && pass_check "APP_ENV is staging." \
    || fail_check "APP_ENV must be 'staging' for this preflight."
fi
if [[ -n "${AUTH_MODE:-}" ]]; then
  [[ "$AUTH_MODE" == "oidc" ]] \
    && pass_check "AUTH_MODE is oidc." \
    || fail_check "AUTH_MODE must be 'oidc' in staging."
fi
if [[ -n "${API_DOCS_ENABLED:-}" ]]; then
  [[ "$API_DOCS_ENABLED" == "false" ]] \
    && pass_check "API docs are disabled by configuration." \
    || fail_check "API_DOCS_ENABLED must be 'false' in staging."
fi
if [[ -n "${SESSION_COOKIE_SECURE:-}" ]]; then
  [[ "$SESSION_COOKIE_SECURE" == "true" ]] \
    && pass_check "Session cookie secure flag is enabled." \
    || fail_check "SESSION_COOKIE_SECURE must be 'true' in staging."
fi
if [[ -n "${CORS_ORIGINS:-}" ]]; then
  [[ "$CORS_ORIGINS" != *"*"* ]] \
    && pass_check "CORS_ORIGINS has no wildcard." \
    || fail_check "CORS_ORIGINS must not contain a wildcard."
fi
if [[ -n "${EVIDENCE_STORAGE_BACKEND:-}" ]]; then
  [[ "$EVIDENCE_STORAGE_BACKEND" != "local" ]] \
    && pass_check "Evidence storage backend is not local." \
    || fail_check "EVIDENCE_STORAGE_BACKEND must not be 'local' in staging."
fi
if [[ -n "${OIDC_REDIRECT_URI:-}" ]]; then
  [[ "$OIDC_REDIRECT_URI" == https://* ]] \
    && pass_check "OIDC_REDIRECT_URI uses https." \
    || fail_check "OIDC_REDIRECT_URI must use https:// in staging."
fi
if [[ -n "${APP_PUBLIC_URL:-}" ]]; then
  check_url_scheme "APP_PUBLIC_URL" "$APP_PUBLIC_URL"
fi
if [[ -n "${DATABASE_URL:-}" ]]; then
  [[ "$DATABASE_URL" == postgresql+asyncpg://* ]] \
    && pass_check "DATABASE_URL uses asyncpg." \
    || fail_check "DATABASE_URL must use the postgresql+asyncpg:// scheme."
fi
if [[ -n "${AUTH_RATE_LIMIT_ENABLED:-}" ]]; then
  [[ "$AUTH_RATE_LIMIT_ENABLED" == "true" ]] \
    && pass_check "Auth rate limiting is enabled." \
    || fail_check "AUTH_RATE_LIMIT_ENABLED must be 'true' in staging."
fi
if [[ -n "${MALWARE_SCANNER_BACKEND:-}" ]]; then
  case "$MALWARE_SCANNER_BACKEND" in
    clamav) pass_check "Malware scanner backend is clamav." ;;
    noop) fail_check "MALWARE_SCANNER_BACKEND=noop is not allowed in staging." ;;
    *) fail_check "MALWARE_SCANNER_BACKEND must be 'clamav' in staging." ;;
  esac
fi
if [[ "${MALWARE_SCANNER_BACKEND:-}" == "clamav" ]]; then
  require_var CLAMAV_HOST
fi
if [[ -n "${AUDIT_SHIPPING_ENABLED:-}" ]]; then
  [[ "$AUDIT_SHIPPING_ENABLED" == "true" ]] \
    && pass_check "Audit event shipping is enabled." \
    || fail_check "AUDIT_SHIPPING_ENABLED must be 'true' in staging."
fi

API_URL="${STAGING_API_URL:-}"
if [[ -z "$API_URL" ]]; then
  fail_check "STAGING_API_URL is required."
else
  check_url_scheme "STAGING_API_URL" "$API_URL"
fi

WEB_URL="${STAGING_WEB_URL:-${APP_PUBLIC_URL:-}}"
if [[ -z "$WEB_URL" ]]; then
  fail_check "STAGING_WEB_URL or APP_PUBLIC_URL is required for web checks."
else
  check_url_scheme "STAGING_WEB_URL" "$WEB_URL"
fi

if ! command -v curl >/dev/null 2>&1; then
  fail_check "curl is required to check the staging endpoints."
fi

if [[ "$FAILURES" -eq 0 ]]; then
  API_URL="${API_URL%/}"
  WEB_URL="${WEB_URL%/}"

  LIVE_BODY="$TMP_DIR/live.json"
  LIVE_HEADERS="$TMP_DIR/live.headers"
  fetch_url "$API_URL/api/v1/health/live" "$LIVE_BODY" "$LIVE_HEADERS"
  if [[ "$REQUEST_STATUS" == "200" ]] && grep -q '"status":"ok"' "$LIVE_BODY"; then
    pass_check "GET /api/v1/health/live returned 200 with status ok."
  else
    fail_check "GET /api/v1/health/live failed (HTTP $REQUEST_STATUS)."
  fi
  if header_has "$LIVE_HEADERS" '^x-content-type-options: *nosniff' \
    && header_has "$LIVE_HEADERS" '^x-frame-options: *DENY' \
    && header_has "$LIVE_HEADERS" '^referrer-policy: *no-referrer'; then
    pass_check "API sends baseline security headers."
  else
    fail_check "API response is missing baseline security headers."
  fi
  if header_has "$LIVE_HEADERS" '^strict-transport-security:.*max-age=[1-9]'; then
    pass_check "API sends Strict-Transport-Security."
  else
    fail_check "API response is missing Strict-Transport-Security in staging."
  fi
  if [[ -n "${EXPECTED_API_VERSION:-}" ]]; then
    if grep -Fq "\"version\":\"${EXPECTED_API_VERSION}\"" "$LIVE_BODY"; then
      pass_check "Live endpoint reports expected API version."
    else
      fail_check "Live endpoint version does not match EXPECTED_API_VERSION."
    fi
  fi

  READY_BODY="$TMP_DIR/ready.json"
  fetch_url "$API_URL/api/v1/health/ready" "$READY_BODY"
  if [[ "$REQUEST_STATUS" == "200" ]] && grep -q '"status":"ready"' "$READY_BODY"; then
    pass_check "GET /api/v1/health/ready returned 200 with status ready."
  else
    fail_check "GET /api/v1/health/ready failed (HTTP $REQUEST_STATUS)."
  fi

  fetch_url "$API_URL/api/docs" /dev/null
  if [[ "$REQUEST_STATUS" == "404" ]]; then
    pass_check "GET /api/docs is disabled (404)."
  else
    fail_check "GET /api/docs must return 404 when API_DOCS_ENABLED=false (HTTP $REQUEST_STATUS)."
  fi
  fetch_url "$API_URL/api/v1/openapi.json" "$TMP_DIR/openapi.json"
  if [[ "$REQUEST_STATUS" == "404" ]]; then
    pass_check "OpenAPI schema endpoint is disabled (404)."
  else
    fail_check "OpenAPI schema endpoint must return 404 in staging (HTTP $REQUEST_STATUS)."
  fi

  METRICS_BODY="$TMP_DIR/metrics.json"
  fetch_url "$API_URL/api/v1/health/metrics" "$METRICS_BODY"
  if [[ "$REQUEST_STATUS" == "200" ]] && grep -q '"alerts"' "$METRICS_BODY"; then
    pass_check "GET /api/v1/health/metrics returned 200 with alerts."
  else
    fail_check "GET /api/v1/health/metrics failed (HTTP $REQUEST_STATUS)."
  fi

  PROM_BODY="$TMP_DIR/metrics.prom"
  fetch_url "$API_URL/api/v1/health/metrics/prometheus" "$PROM_BODY"
  if [[ "$REQUEST_STATUS" == "200" ]] \
    && grep -q '^grc_nexus_build_info{' "$PROM_BODY" \
    && grep -q '^grc_nexus_database_ready 1$' "$PROM_BODY"; then
    pass_check "Prometheus metrics endpoint reports build info and database readiness."
  else
    fail_check "Prometheus metrics endpoint failed or database is not ready (HTTP $REQUEST_STATUS)."
  fi

  fetch_url "$API_URL/api/v1/auth/session" /dev/null
  if [[ "$REQUEST_STATUS" == "401" ]]; then
    pass_check "Unauthenticated session request returns 401."
  else
    fail_check "Unauthenticated GET /api/v1/auth/session must return 401 (HTTP $REQUEST_STATUS)."
  fi

  LOGIN_HEADERS="$TMP_DIR/login.headers"
  fetch_url "$API_URL/api/v1/auth/login" /dev/null "$LOGIN_HEADERS"
  if [[ "$REQUEST_STATUS" == "302" ]] \
    && header_has "$LOGIN_HEADERS" '^location: *https://' \
    && header_has "$LOGIN_HEADERS" '^set-cookie:.*httponly' \
    && header_has "$LOGIN_HEADERS" '^set-cookie:.*secure'; then
    pass_check "OIDC login redirects to HTTPS and sets a secure, HttpOnly transaction cookie."
  else
    fail_check "OIDC login check failed (HTTP $REQUEST_STATUS, redirect or cookie attributes)."
  fi

  WEB_HEALTH_BODY="$TMP_DIR/web-health.txt"
  fetch_url "$WEB_URL/healthz" "$WEB_HEALTH_BODY"
  if [[ "$REQUEST_STATUS" == "200" ]] && grep -qx 'ok' "$WEB_HEALTH_BODY"; then
    pass_check "Web /healthz returned 200 ok."
  else
    fail_check "Web /healthz failed (HTTP $REQUEST_STATUS)."
  fi

  WEB_HEADERS="$TMP_DIR/web.headers"
  fetch_url "$WEB_URL/" /dev/null "$WEB_HEADERS"
  if [[ "$REQUEST_STATUS" == "200" ]]; then
    pass_check "Web root returned 200."
  else
    fail_check "Web root failed (HTTP $REQUEST_STATUS)."
  fi
  if header_has "$WEB_HEADERS" '^content-security-policy:.*default-src '; then
    pass_check "Web sends Content-Security-Policy."
  else
    fail_check "Web response is missing Content-Security-Policy."
  fi
  if header_has "$WEB_HEADERS" '^x-content-type-options: *nosniff' \
    && header_has "$WEB_HEADERS" '^x-frame-options: *DENY' \
    && header_has "$WEB_HEADERS" '^referrer-policy: *no-referrer'; then
    pass_check "Web sends baseline security headers."
  else
    fail_check "Web response is missing baseline security headers."
  fi
else
  echo "Skipping endpoint checks because configuration checks failed." >&2
fi

if [[ "$FAILURES" -ne 0 ]]; then
  echo "Staging validation failed with $FAILURES issue(s)." >&2
  exit 1
fi
echo "Staging validation passed."
