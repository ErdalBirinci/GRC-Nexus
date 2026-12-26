import os
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "validate-staging.sh"

FAKE_CURL = r"""#!/usr/bin/env bash
set -euo pipefail

out_file=""
header_file=""
url=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --output) out_file="$2"; shift 2 ;;
    --dump-header) header_file="$2"; shift 2 ;;
    --write-out|--max-time) shift 2 ;;
    --silent|--show-error) shift ;;
    *) url="$1"; shift ;;
  esac
done

status="200"
body=""
headers=$'content-type: application/json\r\n'
case "$url" in
  */api/v1/health/live)
    body='{"status":"ok","version":"0.7.0-rc.1"}'
    headers+=$'x-content-type-options: nosniff\r\n'
    headers+=$'x-frame-options: DENY\r\n'
    headers+=$'referrer-policy: no-referrer\r\n'
    headers+=$'strict-transport-security: max-age=31536000; includeSubDomains\r\n'
    ;;
  */api/v1/health/ready)
    body='{"status":"ready","checks":{"database":"ok"}}'
    ;;
  */api/v1/health/metrics/prometheus)
    body=$'grc_nexus_build_info{service="grc-nexus",version="0.7.0-rc.1"} 1\n'
    body+=$'grc_nexus_database_ready 1\n'
    ;;
  */api/v1/health/metrics)
    body='{"alerts":[],"invitation_email":{}}'
    ;;
  */api/docs|*/api/v1/openapi.json)
    if [[ "${FAKE_CURL_DOCS_ENABLED:-0}" == "1" ]]; then
      status="200"
      body='{}'
    else
      status="404"
      body='{"detail":"Not Found"}'
    fi
    ;;
  */api/v1/auth/login)
    status="302"
    headers=$'location: https://idp.example.test/realms/grc-staging/auth\r\n'
    headers+=$'set-cookie: grc_oidc_tx=abc; HttpOnly; Path=/api/v1/auth; '
    headers+=$'SameSite=lax; Secure\r\n'
    headers+=$'cache-control: no-store\r\n'
    ;;
  */api/v1/auth/session)
    status="401"
    body='{"error":{"code":"authentication_required"}}'
    ;;
  */healthz)
    headers=$'content-type: text/plain\r\n'
    body=$'ok\n'
    ;;
  "https://grc-staging.example.test/")
    headers+=$'content-type: text/html\r\n'
    headers+=$'x-content-type-options: nosniff\r\n'
    headers+=$'x-frame-options: DENY\r\n'
    headers+=$'referrer-policy: no-referrer\r\n'
    headers+=$'permissions-policy: camera=(), microphone=(), geolocation=()\r\n'
    if [[ "${FAKE_CURL_OMIT_CSP:-0}" != "1" ]]; then
      headers+=$'content-security-policy: default-src \'self\'; script-src \'self\'; '
      headers+=$'style-src \'self\'; font-src \'self\'; img-src \'self\' data:; '
      headers+=$'connect-src \'self\'; frame-ancestors \'none\'; base-uri \'self\'; '
      headers+=$'form-action \'self\'\r\n'
    fi
    body='<html></html>'
    ;;
  *)
    status="404"
    body='{}'
    ;;
esac

if [[ -n "$out_file" ]]; then
  printf '%s' "$body" > "$out_file"
fi
if [[ -n "$header_file" ]]; then
  printf '%s' "$headers" > "$header_file"
fi
printf '%s' "$status"
"""


def staging_env(tmp_path: Path, **overrides: str) -> dict[str, str]:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    curl = fake_bin / "curl"
    curl.write_text(FAKE_CURL, encoding="utf-8")
    curl.chmod(curl.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{fake_bin}{os.pathsep}{env.get('PATH', '')}",
            "STAGING_API_URL": "https://api-staging.example.test",
            "STAGING_WEB_URL": "https://grc-staging.example.test",
            "APP_ENV": "staging",
            "AUTH_MODE": "oidc",
            "API_DOCS_ENABLED": "false",
            "APP_PUBLIC_URL": "https://grc-staging.example.test",
            "CORS_ORIGINS": "https://grc-staging.example.test",
            "DATABASE_URL": (
                "postgresql+asyncpg://grc_nexus_app:app_pw@db.staging.internal:5432/grc_nexus"
            ),
            "OIDC_ISSUER_URL": "https://idp.example.test/realms/grc-staging",
            "OIDC_CLIENT_ID": "grc-nexus-staging",
            "OIDC_CLIENT_SECRET": "synthetic-oidc-secret-value",
            "OIDC_REDIRECT_URI": "https://grc-staging.example.test/api/v1/auth/callback",
            "EMAIL_FROM": "GRC Nexus <no-reply@grc-nexus.test>",
            "SMTP_HOST": "smtp.staging.example.test",
            "SMTP_SECURITY": "starttls",
            "SMTP_USERNAME": "smtp-user",
            "SMTP_PASSWORD": "synthetic-smtp-secret-value",
            "EVIDENCE_STORAGE_BACKEND": "s3",
            "SESSION_COOKIE_SECURE": "true",
            "MALWARE_SCANNER_BACKEND": "clamav",
            "CLAMAV_HOST": "clamav.staging.internal",
            "AUTH_RATE_LIMIT_ENABLED": "true",
            "AUDIT_SHIPPING_ENABLED": "true",
            "EXPECTED_API_VERSION": "0.7.0-rc.1",
        }
    )
    for key in ("FAKE_CURL_DOCS_ENABLED", "FAKE_CURL_OMIT_CSP"):
        env.pop(key, None)
    env.update(overrides)
    return env


def run_validation(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash")
    assert bash is not None
    return subprocess.run(  # noqa: S603 - fixed repository script, test-controlled env
        [bash, str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_staging_validation_passes_and_checks_runtime_controls(tmp_path: Path) -> None:
    result = run_validation(staging_env(tmp_path))

    assert result.returncode == 0, result.stderr
    assert "Staging validation passed." in result.stdout
    assert "OIDC login redirects to HTTPS" in result.stdout
    assert "Web sends Content-Security-Policy." in result.stdout
    assert "Prometheus metrics endpoint reports build info" in result.stdout
    assert "synthetic-oidc-secret-value" not in result.stdout + result.stderr
    assert "synthetic-smtp-secret-value" not in result.stdout + result.stderr


def test_staging_validation_fails_when_web_csp_is_missing(tmp_path: Path) -> None:
    result = run_validation(staging_env(tmp_path, FAKE_CURL_OMIT_CSP="1"))

    assert result.returncode == 1
    assert "missing Content-Security-Policy" in result.stderr


def test_staging_validation_fails_when_api_docs_are_enabled(tmp_path: Path) -> None:
    result = run_validation(staging_env(tmp_path, FAKE_CURL_DOCS_ENABLED="1"))

    assert result.returncode == 1
    assert "/api/docs must return 404" in result.stderr
    assert "OpenAPI schema endpoint must return 404" in result.stderr
