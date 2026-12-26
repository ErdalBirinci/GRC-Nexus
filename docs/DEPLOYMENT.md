# GRC Nexus — Deployment Guide

**Version:** 0.7.0-rc.1 (release candidate)  
**Current scope:** local development, staging/release-candidate profile example and gated production checklist  
**Status:** Phase 0–7 release candidate for internal review with synthetic data. This is not a production deployment approval.

GRC Nexus is not production-ready. Production use still requires approved edge rate limiting/WAF
tuning, production ClamAV signature operations and upload-control review, production
identity/SMTP/object-storage configuration, secret management, TLS,
monitoring, backup targets, tenant provisioning, an accessibility audit and human security review.

## 1. Local Docker Compose profile

### Prerequisites

- Docker Desktop or Docker Engine with Compose v2.
- Ports 5432, 8000, 8080, 1025, 8025, 9000 and 9001 free on `127.0.0.1`, or alternate ports in
  `.env`.

### Start

From the repository root:

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

Compose starts five long-running services and two setup services:

| Service | Purpose | Local address |
| --- | --- | --- |
| `db` | PostgreSQL 17 with a named volume | `127.0.0.1:5432` |
| `minio` | Local private S3-compatible store for evidence and document files (Silo, a MinIO-compatible community fork) | `127.0.0.1:9000` API, `http://127.0.0.1:9001` console |
| `minio-init` | One-shot creation of the private `grc-nexus-evidence` bucket | Not exposed |
| `mailpit` | Local SMTP catcher and inbox for invitation email | `127.0.0.1:1025` SMTP, `http://127.0.0.1:8025` inbox |
| `migrate` | One-shot migrations, role bootstrap and synthetic seed | Not exposed |
| `api` | FastAPI application | `http://127.0.0.1:8000` |
| `web` | nginx serving the built React app and proxying `/api/v1/*` | `http://127.0.0.1:8080` |

The official `minio/minio` and `minio/mc` Docker Hub images are no longer published. The local
profile uses `pgsty/silo`, a community MinIO fork with the same S3 API, environment variables and
ports. It is for local development only; use a managed or approved private S3-compatible store
for any deployed environment.

Local URLs:

- Web application: `http://127.0.0.1:8080`
- Captured invitation email inbox (Mailpit): `http://127.0.0.1:8025`
- API liveness: `http://127.0.0.1:8000/api/v1/health/live`
- API readiness: `http://127.0.0.1:8000/api/v1/health/ready`
- Swagger UI: `http://127.0.0.1:8000/api/docs`
- OpenAPI document: `http://127.0.0.1:8000/api/v1/openapi.json`

The one-shot `migrate` service runs these steps before the API starts:

1. Alembic migrations.
2. Local application role bootstrap.
3. Idempotent synthetic seed.

Only `migrate` receives the owner database URL through `DATABASE_ADMIN_URL`. The API service
receives only the limited application role URL through `DATABASE_URL`. The API does not start
until `migrate` completes successfully.

The local Compose profile also runs a `worker` service (`python -m app.worker`) for scheduled
Integration Hub syncs and automation workflows. It receives `DATABASE_ADMIN_URL` because it
enumerates tenants before switching to the limited role per tenant; restrict admin URLs to
local use. An opt-in `audit-shipper` profile is available with
`docker compose --profile audit-shipper up -d`; it writes append-only JSONL to the
`audit_outbox_data` volume unless `AUDIT_SHIPPER_URL` is set.

The bootstrap step creates or updates the limited `grc_nexus_app` role with login, no superuser or
`BYPASSRLS` attributes, and removes stale privileges before granting only the privileges the API
needs. The API verifies at startup that its role is not a superuser, cannot bypass RLS and does not
own tenant tables. The local bootstrap is for local development and tests only. Production role
provisioning belongs in the approved database administration process.

Compose sets `AUTH_MODE=dev` for the local API. This mode accepts `X-Dev-User` with a seeded
synthetic subject and is rejected outside `local` and `test`. OIDC login routes are active only
with `AUTH_MODE=oidc` and configured provider settings. Invitation management works in dev mode,
but accepting an invitation requires OIDC sign-in. Try the dev identity seam:

```bash
curl -H "X-Dev-User: dev-acme-admin" http://127.0.0.1:8000/api/v1/organizations
curl -H "X-Dev-User: dev-globex-admin" http://127.0.0.1:8000/api/v1/organizations
```

Invitation creation and resend enqueue the acceptance email in PostgreSQL. The API process runs
a background worker that sends queued messages through the Compose `mailpit` service and retries
temporary SMTP failures with backoff. Open <http://127.0.0.1:8025> to read captured messages. No
external email is sent. Invitation email counters are stored in PostgreSQL, shared by all API
processes and available at <http://127.0.0.1:8000/api/v1/health/metrics>; they survive process
restarts. Set `BOUNCE_WEBHOOK_SECRET` to enable `POST /api/v1/email/bounces` for relay or operator
bounce reports; when it is empty the endpoint returns HTTP 404. To use HMAC signatures instead,
set `BOUNCE_WEBHOOK_SIGNING_SECRET` (at least 32 characters) and send `X-Bounce-Timestamp` plus
`X-Bounce-Signature: sha256=<hex>` over `"<timestamp>.<raw body>"`; tolerance defaults to 300
seconds. To ingest delivery status notifications automatically, set the full `BOUNCE_INBOX_*`
IMAP pair (`BOUNCE_INBOX_HOST`, `BOUNCE_INBOX_USERNAME`, `BOUNCE_INBOX_PASSWORD`) and optionally
`BOUNCE_INBOX_PORT`, `BOUNCE_INBOX_MAILBOX` and `BOUNCE_INBOX_POLL_INTERVAL_SECONDS`.
Outbound invitation emails carry
`X-GRC-Organization-ID` and `X-GRC-Invitation-ID` headers so the relay can correlate a bounce.
Hard-bounced addresses appear in the Failed addresses administration screen and block new
invitations and resends to that address inside that organization. Users with `user.manage` can
clear a hard bounce block from that screen with a two-step confirmation; who cleared it and when
is shown, and the change is audited. Open reminders, retention cleanup (`EMAIL_DATA_RETENTION_DAYS`)
and operational alert thresholds use the `INVITATION_*`, `EMAIL_*` and `OPS_ALERT_*` settings in
`.env.example`. The health metrics endpoint returns alerts for high bounce rate or repeated
delivery failures. The invitation screen labels SMTP acceptance as "SMTP accepted" because final
mailbox delivery is not confirmed.

Evidence and controlled document file versions use the private storage adapter selected by
`EVIDENCE_STORAGE_BACKEND`. Compose sets `COMPOSE_EVIDENCE_STORAGE_BACKEND=s3` by default and
points the API at the local S3-compatible `minio` service (`http://minio:9000`) with the private
`grc-nexus-evidence` bucket created by `minio-init`. Set `COMPOSE_EVIDENCE_STORAGE_BACKEND=local`
to use the named `evidence_data` volume at `EVIDENCE_STORAGE_PATH` instead. Host-based development
defaults to the local filesystem adapter (`EVIDENCE_STORAGE_BACKEND=local`). Both profiles are for
development and tests only; do not use real company evidence or documents. Local Compose uses
`MALWARE_SCANNER_BACKEND=noop`, which records `scan_status=not_scanned`; set `clamav` and a
reachable `CLAMAV_HOST` to scan uploads fail-closed. Infected uploads are stored under the
`quarantine/{tenant_id}/{id}` prefix in the same private storage backend and recorded in
`quarantined_uploads`; include that prefix in storage access controls, backup and retention
policy. `EVIDENCE_MAX_UPLOAD_BYTES` defaults to 5 MiB.

The API docs are available on the API port. The web container's nginx configuration proxies only
`/api/v1/*`, and its strict Content Security Policy applies to the web application. Direct API
docs are for local development.

Example bounce webhook call after setting `BOUNCE_WEBHOOK_SECRET` and creating an invitation:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/email/bounces \
  -H "Content-Type: application/json" \
  -H "X-Bounce-Secret: local_only_bounce_secret_change_me" \
  -H "X-Request-ID: req-bounce-demo-1" \
  -d '{"organization_id":"<organization-uuid>","invitation_id":"<invitation-uuid>","recipient":"recipient@example.test","bounce_type":"hard","reason_code":"mailbox_unavailable","event_id":"demo-event-1"}'
```

### Check status and logs

```bash
docker compose ps
docker compose logs -f api
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

A ready response has HTTP 200 and `"status":"ready"`. When PostgreSQL is unavailable, readiness
returns HTTP 503 and `"status":"not_ready"`.

### Stop

```bash
docker compose down
```

This keeps the named PostgreSQL volume. The command below also deletes local demo data:

```bash
docker compose down -v
```

Only use `-v` when you intend to remove the local database.

## 2. Local development without the web and API containers

Start PostgreSQL, or point both database URLs at a local PostgreSQL 17 instance. Then:

```bash
cp .env.example .env
# Use the Vite dev server origin in invitation links for host-based frontend development.
# Set APP_PUBLIC_URL=http://127.0.0.1:5173 in .env.
docker compose up -d db mailpit

cd apps/api
uv sync
uv run alembic upgrade head
uv run python -m app.db_bootstrap
uv run python -m app.seed
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log
```

In a second terminal:

```bash
cd apps/web
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to `http://127.0.0.1:8000`. Set
`VITE_API_PROXY_TARGET` in `apps/web/.env.local` if the API uses another address.

`DATABASE_ADMIN_URL` must name a role that can run migrations and create/grant roles for the
bootstrap step. `DATABASE_URL` must name the limited application role. The API runtime never uses
the owner role.

## 3. Configuration

Settings load from environment variables or `.env`. `.env.example` holds local-only demo values
and is safe to copy. Never commit `.env` or real credentials.

| Variable | Default in `.env.example` | Notes |
| --- | --- | --- |
| `APP_ENV` | `local` | `local`, `test`, `staging` or `production` |
| `AUTH_MODE` | `dev` | `disabled`, `dev` or `oidc`; `dev` is rejected outside `local`/`test`; `oidc` requires the OIDC settings below and fails closed on configuration or token validation failures |
| `OIDC_ISSUER_URL` | Not set | Required for `oidc`; exact issuer URL; HTTPS outside `local`/`test` |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | Not set | Required for `oidc`; confidential client credentials for authorization code flow |
| `OIDC_REDIRECT_URI` | Not set | Required for `oidc`; absolute callback URL ending in `/api/v1/auth/callback`; HTTPS outside `local`/`test` |
| `OIDC_SCOPES` | `openid profile email` | Must include `openid` |
| `OIDC_POST_LOGIN_REDIRECT`, `OIDC_POST_LOGOUT_REDIRECT` | `/` | Relative paths only; absolute or protocol-relative URLs are rejected |
| `OIDC_HTTP_TIMEOUT_SECONDS` | `5` | Timeout for discovery, JWKS and token requests |
| `OIDC_JWKS_CACHE_SECONDS` | `300` | Discovery and JWKS cache lifetime |
| `OIDC_CLOCK_SKEW_SECONDS` | `30` | Allowed clock skew for token time claims |
| `OIDC_TRANSACTION_TTL_SECONDS` | `300` | Lifetime of a single-use login transaction |
| `INVITATION_TOKEN_TTL_SECONDS` | `604800` | Lifetime of a single-use invitation token; maximum 30 days |
| `APP_PUBLIC_URL` | `http://127.0.0.1:8080` | Browser-facing base URL used in invitation links; HTTPS required outside `local`/`test`; no query or fragment |
| `EMAIL_FROM` | `GRC Nexus <no-reply@grc-nexus.test>` | Sender name and address; single line, valid address |
| `SMTP_HOST`, `SMTP_PORT` | `127.0.0.1`, `1025` | SMTP relay host and port; Compose uses `mailpit` on port `1025` |
| `SMTP_SECURITY` | `none` | `none`, `starttls` or `ssl`; `starttls` or `ssl` required outside `local`/`test` |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Not set | Optional SMTP credentials; set both together |
| `SMTP_TIMEOUT_SECONDS` | `10` | SMTP connection and send timeout |
| `EMAIL_WORKER_ENABLED` | `true` | Run the in-process invitation email outbox worker |
| `EMAIL_WORKER_POLL_INTERVAL_SECONDS` | `1` | Idle poll interval for the outbox worker |
| `EMAIL_WORKER_MAX_ATTEMPTS` | `5` | Maximum delivery attempts for temporary SMTP failures |
| `EMAIL_WORKER_RETRY_BASE_SECONDS` | `30` | Initial retry delay; doubles after each failed attempt |
| `EMAIL_WORKER_RETRY_MAX_SECONDS` | `3600` | Maximum retry delay |
| `EMAIL_WORKER_LEASE_SECONDS` | `120` | Time before a processing claim is considered stale; must exceed `SMTP_TIMEOUT_SECONDS` |
| `INVITATION_EMAIL_RATE_LIMIT_MAX_SENDS` | `5` | Maximum invitation emails per recipient address in one window, shared by create and resend |
| `INVITATION_EMAIL_RATE_LIMIT_WINDOW_SECONDS` | `3600` | Fixed rate-limit window for each recipient address |
| `INVITATION_RESEND_COOLDOWN_SECONDS` | `60` | Minimum wait before resending the same invitation |
| `BOUNCE_WEBHOOK_SECRET` | Not set | Shared secret (at least 16 characters) for `POST /api/v1/email/bounces`; an empty or unset value disables the webhook with HTTP 404 |
| `SESSION_COOKIE_NAME` | `grc_session` | HttpOnly, SameSite=Lax session cookie name |
| `SESSION_TRANSACTION_COOKIE_NAME` | `grc_oidc_tx` | HttpOnly login transaction cookie scoped to `/api/v1/auth` |
| `SESSION_COOKIE_SECURE` | `false` | Must be `true` when `AUTH_MODE=oidc` outside `local`/`test` |
| `SESSION_IDLE_TIMEOUT_SECONDS` | `1800` | Inactivity timeout before a session is revoked |
| `SESSION_ABSOLUTE_TIMEOUT_SECONDS` | `28800` | Maximum session lifetime; must be at least the idle timeout |
| `DATABASE_URL` | Local app role URL | API runtime URL; limited role; must use `postgresql+asyncpg://`; URL-encode special password characters |
| `DATABASE_ADMIN_URL` | Local owner URL | Owner/admin URL for migrations, role bootstrap and seeding; must use `postgresql+asyncpg://`; URL-encode special password characters |
| `COMPOSE_DATABASE_URL` | Local owner URL on host `db` | Admin URL passed to the API container by Compose |
| `COMPOSE_APP_DATABASE_URL` | Local app role URL on host `db` | API runtime URL passed to the API container by Compose |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local demo values | Compose database owner settings |
| `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` | Local demo app values | Local limited application role; created by the bootstrap step. Keep the app URLs consistent with these values |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated explicit origins; wildcards, credentials, paths, invalid ports and whitespace are rejected |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `API_DOCS_ENABLED` | `true` | Set to `false` to disable `/api/docs`, `/api/redoc` and the OpenAPI URL |
| `EVIDENCE_STORAGE_BACKEND` | `local` | `local` or `s3`; Compose uses `COMPOSE_EVIDENCE_STORAGE_BACKEND` (default `s3`) |
| `EVIDENCE_STORAGE_PATH` | `.data/evidence` | Root for the local private filesystem adapter; Compose mounts `evidence_data` at `/app/.data/evidence` |
| `EVIDENCE_S3_ENDPOINT_URL`, `EVIDENCE_S3_BUCKET` | `http://127.0.0.1:9000`, `grc-nexus-evidence` | S3-compatible endpoint (no path, query or credentials) and private bucket; Compose uses `http://minio:9000` |
| `EVIDENCE_S3_ACCESS_KEY`, `EVIDENCE_S3_SECRET_KEY` | Local demo placeholders | S3 credentials; both required with `EVIDENCE_STORAGE_BACKEND=s3`; HTTPS endpoint required outside `local`/`test` |
| `EVIDENCE_S3_REGION`, `EVIDENCE_S3_TIMEOUT_SECONDS` | `us-east-1`, `10` | SigV4 signing region and request timeout |
| `EVIDENCE_MAX_UPLOAD_BYTES` | `5242880` | Maximum evidence and document version size (5 MiB) |
| `MALWARE_SCANNER_BACKEND`, `CLAMAV_HOST`, `CLAMAV_PORT`, `CLAMAV_TIMEOUT_SECONDS` | `noop`, `127.0.0.1`, `3310`, `10` | Malware scanning before evidence/document storage. `noop` records `not_scanned` and is rejected when `APP_ENV` is `staging` or `production`; ClamAV uses clamd INSTREAM and fails closed. Infected files (422) go to the isolated quarantine prefix and register; scanner failures (503) store nothing. |
| `AUTH_RATE_LIMIT_ENABLED`, `AUTH_RATE_LIMIT_MAX_REQUESTS`, `AUTH_RATE_LIMIT_WINDOW_SECONDS` | `true`, `60`, `60` | PostgreSQL fixed-window limiter for OIDC login, invitation login, callback and session entry points. Must stay enabled outside `local`/`test`. |
| `AUDIT_SHIPPING_ENABLED` | `false` | Emit safe audit event JSON fields on logger `grc_nexus.audit.ship` after the audit transaction commits (best-effort stdout). Durable outbox shipping is configured separately below. |
| `AUDIT_SHIPPER_ENABLED` | `false` | Required true for the continuous `python -m app.audit_shipper` loop; `--once` works even while false. |
| `AUDIT_SHIPPER_URL`, `AUDIT_SHIPPER_TOKEN` | empty | HTTPS collector endpoint (no credentials/fragment) and optional Bearer token. When URL is empty the shipper uses the JSONL file sink. |
| `AUDIT_SHIPPER_FILE_PATH` | `./var/audit-outbox.jsonl` | Local append-only JSONL sink fallback; protect as audit data (mode 0600). |
| `AUDIT_SHIPPER_BATCH_SIZE`, `AUDIT_SHIPPER_LEASE_SECONDS`, `AUDIT_SHIPPER_TIMEOUT_SECONDS` | `100`, `60`, `10` | Claim batch size, lease duration and HTTPS timeout for the audit shipper. |
| `WORKER_POLL_INTERVAL_SECONDS`, `WORKER_BATCH_SIZE`, `JOB_MAX_ATTEMPTS` | `5`, `20`, `5` | Durable worker poll interval, job batch size and retry attempt limit. |
| `INTEGRATION_ENCRYPTION_KEYS`, `INTEGRATION_ACTIVE_KEY_ID` | empty, `v1` | Optional keyring (`id:base64key,...`, 32-byte keys) and active key ID for integration credentials. Keyring takes precedence over the legacy `INTEGRATION_ENCRYPTION_KEY`. |
| `INTEGRATION_ALLOWED_HOSTS` | empty | Comma-separated hostnames that the live Generic REST connector may contact over https. Also allowlist the OAuth authorization and token hosts for interactive consent. |
| `INTEGRATION_OAUTH_STATE_TTL_SECONDS` | `600` | Lifetime (60–1800 seconds) of a single-use OAuth authorization-code state. The provider redirect URI is fixed to `{APP_PUBLIC_URL}/api/v1/integrations/oauth/callback`. |
| `FORWARDED_ALLOW_IPS` | `*` in local Compose | Comma-separated reverse-proxy IPs trusted for `X-Forwarded-For` when uvicorn runs with proxy headers. Set to the edge proxy addresses outside local Compose so auth rate limiting uses the real client IP safely. |
| `REPORT_EXPORT_DIR` | `./var/report-schedules` | Output directory for the scheduled report CLI; protect it as tenant data. |
| `AI_ENABLED`, `AI_PROVIDER`, `AI_MODEL` | `false`, `disabled`, unset | Provider-neutral AI draft boundary. Keep disabled until a provider and governance approval exist. |
| `API_PORT`, `WEB_PORT`, `POSTGRES_PORT` | `8000`, `8080`, `5432` | Compose host ports, bound to `127.0.0.1` |
| `MAILPIT_SMTP_PORT`, `MAILPIT_UI_PORT` | `1025`, `8025` | Compose Mailpit host ports, bound to `127.0.0.1` |
| `MINIO_API_PORT`, `MINIO_CONSOLE_PORT` | `9000`, `9001` | Compose local S3-compatible store host ports, bound to `127.0.0.1` |

If a password changes, update the matching URLs and URL-encode characters such as `@`, `:`, `/`,
`#` and `%` in the password part.

Safety checks enforced by backend configuration:

- `AUTH_MODE=dev` in `staging` or `production` stops startup.
- `AUTH_MODE=oidc` without issuer, client ID, client secret or redirect URI stops startup.
- In `staging` or `production`, OIDC issuer and redirect URLs must use HTTPS and
  `SESSION_COOKIE_SECURE` must be true.
- In `staging` or `production`, `APP_PUBLIC_URL` must use HTTPS and `SMTP_SECURITY` must be
  `starttls` or `ssl`.
- `EMAIL_FROM` must be a single-line valid sender address, and SMTP credentials must be set as a
  username/password pair. Email worker retry limits must be ordered and the worker lease must
  exceed the SMTP timeout.
- Built-in local demo database URLs in `staging` or `production` stop startup.
- `DATABASE_URL` and `DATABASE_ADMIN_URL` must use different database roles.
- The API runtime role must not be a superuser, bypass RLS or own tenant tables.
- `EVIDENCE_STORAGE_BACKEND=s3` without endpoint, bucket and credentials stops startup, and the
  endpoint must use HTTPS outside `local`/`test`.
- A wildcard or malformed CORS origin stops startup.
- A non-PostgreSQL database URL stops startup.
- Demo seeding and role bootstrap stop outside their allowed local/test use.

These checks are tested, but they do not make this build production-ready.

## 4. Deployment profiles

| Profile | `APP_ENV` | Authentication | Data | Status |
| --- | --- | --- | --- | --- |
| Local Compose | `local` | `dev` synthetic header or local OIDC test | Synthetic seed only | Tested in CI and locally. |
| Staging / release candidate | `staging` | `oidc` | Synthetic or approved test data; never real company data without approval | Template and configuration guards exist; target-environment validation is required. |
| Production | `production` | `oidc` | Real data only after all gates are closed | **Blocked pending organizational approval.** Do not deploy this candidate. |

The local profile is defined by `compose.yaml` and `.env.example`. Staging and production are the
same application images configured from environment variables described in `.env.staging.example`
and `.env.production.example`. Those files contain structural placeholders, not secrets. Render the
real environment from an approved secret manager; never commit it.

### 4.1 Local Compose profile

Use Section 1. Services bind only to `127.0.0.1`. `migrate` runs migrations, role bootstrap and the
synthetic seed before the API starts.

### 4.2 Staging / release-candidate profile

Prerequisites: external PostgreSQL 17, an OIDC provider with a confidential client, an SMTP relay
using STARTTLS or SSL, a private S3-compatible bucket over HTTPS, an approved TLS terminator and
secret manager, and a DBA-provided limited runtime database role. Copy `.env.staging.example` as a
field checklist. The validation guards refuse local demo database URLs, `AUTH_MODE=dev`, HTTP
public URLs, `SMTP_SECURITY=none` and insecure cookies when `APP_ENV=staging`.

Build versioned images from the release commit:

```bash
export GRC_VERSION=0.7.0-rc.1
docker build -t "grc-nexus-api:${GRC_VERSION}" apps/api
docker build -t "grc-nexus-web:${GRC_VERSION}" apps/web
```

Run migrations and role provisioning once with the owner/admin URL, using a secret-rendered
environment file that only the migration job receives. The runtime API environment must not
contain `DATABASE_ADMIN_URL`.

```bash
# Render /run/secrets/grc-migrate.env from the approved secret manager first.
docker run --rm --env-file /run/secrets/grc-migrate.env --entrypoint sh \
  "grc-nexus-api:${GRC_VERSION}" \
  -c "uv run --no-sync alembic upgrade head && uv run --no-sync python -m app.db_bootstrap"
```

Run the API and web containers on an internal network. The web image's nginx configuration proxies
`/api/v1/` to the hostname `api:8000`, so give the API container the network alias `api`. Terminate
TLS at the approved reverse proxy and forward only to the web container; do not expose the API
port directly.

```bash
docker network create grc-staging
docker run -d --name grc-staging-api --network grc-staging --network-alias api \
  --env-file /run/secrets/grc-staging-api.env "grc-nexus-api:${GRC_VERSION}"
docker run -d --name grc-staging-web --network grc-staging \
  -p 127.0.0.1:8080:80 "grc-nexus-web:${GRC_VERSION}"
```

Run the operator processes as separate supervised containers/units: the durable worker
(`uv run --no-sync python -m app.worker`) needs an admin/RLS-bypass URL to enumerate tenants and
the limited DB URL for tenant work; the audit shipper (`uv run --no-sync python -m app.audit_shipper`)
needs an admin/RLS-bypass URL and either an approved HTTPS `AUDIT_SHIPPER_URL`/token or a
protected local JSONL path. Do not give the runtime API container `DATABASE_ADMIN_URL`. Rotate
integration keys with `uv run --no-sync python -m app.rotate_integration_keys --dry-run` then
without `--dry-run` in a one-shot job holding the old+new keyring and admin URL.

For interactive Generic REST OAuth, register `{APP_PUBLIC_URL}/api/v1/integrations/oauth/callback`
as the exact redirect URI at the provider, keep `APP_PUBLIC_URL` fixed to the public origin behind
the reverse proxy, set `INTEGRATION_OAUTH_STATE_TTL_SECONDS` if the default 600 seconds does not suit
the provider, and add both the authorization and token hosts to `INTEGRATION_ALLOWED_HOSTS`. The
callback is a public GET route and does not require the API port to be exposed directly; serve it
through the same public origin as the web app. Limits: no OAuth discovery, dynamic client
registration, token revocation or introspection, and no per-user delegated consent; only
`generic-rest` supports the flow.

The synthetic seed refuses to run outside `local` and `test`. Provision each real staging
organization with the operator CLI, using the admin database URL from the one-shot job environment
(never from the runtime API service). It creates the organization, first administrator, default
roles and an audit event in one transaction and refuses duplicate slugs or users. The first
administrator receives the full migrated permission catalog; the Auditor and Member defaults match
the seeded defaults (including `risk.accept` and `quarantine.read` for Auditor).

```bash
uv run --no-sync python -m app.provision \
  --organization-name "Example Organization" \
  --organization-slug example-org \
  --admin-email admin@example.test \
  --admin-subject "oidc|example-admin" \
  --admin-display-name "Example Admin"
```

Record each provisioning in the change ticket. Self-service or API-driven onboarding remains
deferred.

Staging verification checklist:

```bash
bash scripts/validate-staging.sh
curl -fsS https://grc-staging.example.test/api/v1/health/live
curl -fsS https://grc-staging.example.test/api/v1/health/ready
curl -fsS https://grc-staging.example.test/api/v1/health/metrics
curl -fsS https://grc-staging.example.test/api/v1/health/metrics/prometheus
curl -fsS https://grc-staging.example.test/healthz
curl -fsSI https://grc-staging.example.test/ | grep -i '^content-security-policy:'
```

Set `STAGING_API_URL`, `STAGING_WEB_URL` (defaults to `APP_PUBLIC_URL`) and optionally
`EXPECTED_API_VERSION` for `validate-staging.sh`; it checks required environment settings without
printing secret values, confirms the new security settings (`MALWARE_SCANNER_BACKEND=clamav`,
rate limiting enabled, audit shipping), and verifies live/ready, API security headers and HSTS,
disabled `/api/docs` and OpenAPI schema, `/health/metrics`, Prometheus build/readiness, the
unauthenticated session gate, the OIDC login redirect with a secure HttpOnly transaction cookie,
web `/healthz`, and web CSP/baseline security headers. The login check sends no credentials but
creates one short-lived login transaction and counts toward the login rate limit. Confirm
liveness reports `0.7.0-rc.1`, readiness is `ready`, metrics include `alerts`, the Prometheus
endpoint returns build/readiness/email counters, the web page loads over HTTPS, and an OIDC test
user can sign in. Review `docs/OPERATIONS.md` for monitoring and rollback steps. Record the results
and any exceptions in the change ticket. Before staging sign-off, also render the examples in
`deploy/monitoring/` in the staging monitoring environment, test alert delivery, and rehearse the
encrypted backup and restore drills against staging PostgreSQL/object storage using staging-owned
keys and an isolated restore target. These checks require the real staging environment and
provider configuration; the repository does not include a provisioned staging environment.

### 4.3 Production profile (gated)

Use `.env.production.example` only as a checklist template. Production rollout is blocked until
the gates in Section 6 and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) are closed or formally
accepted by the accountable security, privacy, operations and change owners. At minimum require:

- Written approval with named security, data, operations and change owners.
- Edge anomaly monitoring/WAF tuning in addition to the shipped in-app rate limiter (KL-01).
- ClamAV signature-update operations and an approved upload/quarantine review on top of the shipped fail-closed scanner gate (KL-02).
- Production OIDC, SMTP/domain authentication, secret manager, private S3 bucket and key rotation
  (KL-03, KL-07, KL-09).
- Production backup schedule, approved RPO/RTO, secret-managed encryption keys, off-host encrypted
  database and object-storage backups, monitoring of backup age and a rehearsed restore into an
  isolated environment (KL-04, KL-09). Repository backup/drill scripts and examples exist but do
  not provision the schedule, keys, destination or isolated target.
- TLS termination, HSTS, network restrictions, production monitoring/log backend, backup-age
  alert delivery, paging/ticket routing and independent log forwarding (KL-06, KL-08, KL-15).
  `deploy/monitoring/` contains examples only; credentials, receivers and environment validation
  remain deployment tasks.
- Controlled access to the operator tenant provisioning CLI and admin database URL (KL-17).
- Approval of the disabled-by-default AI boundary and any future provider, plus shipping audit events to an append-only external store (KL-18, KL-19).
- Current clean dependency, secret, static-analysis and container scans with SBOMs for the release
  tag, plus human security review.
- Rollback plan with the previous image tag and database rollback or restore plan rehearsed in
  staging, including measured recovery time against the approved RTO.

## 5. Container notes

- `apps/api/Dockerfile` uses Python 3.12, installs pinned `uv==0.14.0`, installs locked runtime
  dependencies and runs as the non-root `app` user.
- `apps/web/Dockerfile` builds with Node 24 and serves static files with nginx 1.31 on Alpine. The
  final stage runs `apk upgrade --no-cache`; no Node runtime is shipped in the final image.
- Both images are rebuilt by `docker compose up --build`. CI builds the same Dockerfiles, scans them
  with pinned Trivy 0.77.0 (checksum verified) for fixed HIGH/CRITICAL vulnerabilities and uploads
  CycloneDX SBOM artifacts. The 0.7.0-rc.1 images passed the local Trivy scan clean.
- The local profile has no TLS terminator. It includes a local S3-compatible store (Silo, a
  MinIO-compatible community fork) with a private bucket; this is a development profile, not a
  production object-store configuration. Invitation email uses a PostgreSQL outbox processed by a
  background task inside the API process; a separate worker deployment is a future scaling
  option. Mailpit receives local invitation email over plain SMTP on `127.0.0.1:1025` and is not
  a production mail relay.

## 6. Production readiness gates

Do not deploy this build to production. Phase 7 completed the following hardening for internal
review: local backup/restore drill, security regression and tenant-isolation tests, dependency and
secret scans, Trivy container scans with SBOMs, staging/production configuration guards, environment
profile templates, monitoring baseline, user/admin documentation and an accessibility baseline.

Phase 8 added PostgreSQL-backed auth rate limiting, ClamAV-compatible fail-closed upload scanning,
optional structured audit shipping, operator tenant provisioning, a Prometheus health endpoint,
encrypted/off-host-capable database and object-storage backup scripts with restore drills and
Prometheus backup metrics, monitoring configuration examples under `deploy/monitoring/`, the asset
register with risk acceptance, in-app notifications and approvals, PDF and scheduled exports,
vendor risk, the disabled-by-default AI draft boundary, and accessible screens for the new modules.

Before any production decision, still complete at least:

- Edge anomaly monitoring/WAF tuning and ClamAV signature operations on top of the shipped limiter and scanner gate.
- Upload/quarantine review for real evidence and documents, including retention/expiry for the
  quarantine prefix and export of quarantine decisions to the independent audit store.
- Production identity-provider, SMTP/sending-domain and bounce setup, secret management and key
  rotation; provider-specific tests in staging.
- Private production object storage (pre-created private bucket, least-privilege IAM, TLS endpoint,
  encryption and backup) and an approved production database role provisioning procedure.
- Tenant provisioning and administrator onboarding for real organizations.
- Production backup schedule, approved RPO/RTO, key management, off-host encrypted backups and a
  restore rehearsal in an isolated production-like environment, including object storage
  (repository scripts and drills exist; real environment and credentials are required).
- TLS termination, HSTS, network restrictions, production monitoring/log backend, paging and
  independent log forwarding (repository examples exist; receivers, credentials and alert-delivery
  testing are required in the target environment).
- Manual accessibility testing with assistive technology and a formal review where required.
- No untriaged critical or high findings in dependency, static-analysis, secret or container scans
  for the release tag; human security review and organizational approval for the target environment.

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for the item-by-item triage register. The Security
Model defines the full acceptance criteria.
