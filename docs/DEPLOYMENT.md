# GRC Nexus — Deployment Guide

**Current scope:** local development and demonstration  
**Status:** Phase 0 foundation plus Phase 1 backend tenant foundation, including OIDC login,
server-managed sessions and user invitations with SMTP email delivery. This is not a production
deployment guide.

GRC Nexus is not production-ready. Production use still requires production hardening of the
minimal frontend screens, production SMTP provider and domain setup, private object storage,
production role provisioning, provider-specific setup and security review.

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
development and tests only; do not use real company evidence or documents. Malware scanning is not
implemented; every version records and shows `scan_status=not_scanned`. `EVIDENCE_MAX_UPLOAD_BYTES`
defaults to 5 MiB.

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

## 4. Container notes

- `apps/api/Dockerfile` uses Python 3.12 and uv, installs locked runtime dependencies and runs as
  the non-root `app` user.
- `apps/web/Dockerfile` builds with Node 24 and serves static files with nginx. No Node runtime is
  shipped in the final image.
- Both images are rebuilt by `docker compose up --build`.
- The local profile has no TLS terminator. It includes a local S3-compatible store (Silo, a
  MinIO-compatible community fork) with a private bucket; this is a development profile, not a
  production object-store configuration. Invitation email uses a PostgreSQL outbox processed by a
  background task inside the API process; a separate worker deployment is a future scaling
  option. Mailpit receives local invitation email over plain SMTP on `127.0.0.1:1025` and is not
  a production mail relay.

## 5. Production readiness gates

Do not deploy this build to production. Before any production decision, complete at least:

- Production hardening of the minimal frontend login/logout, invitation and administration
  screens, production SMTP provider and sending-domain setup, email deliverability and bounce
  handling, and provider-specific identity setup.
- Rate limiting and monitoring for authentication endpoints in the target deployment.
- Production provisioning for the limited database role and production review of the minimal
  tenant administration screens.
- Production secrets management, TLS, network restrictions, logging destination and monitoring.
- Private production object storage (pre-created private bucket, least-privilege IAM, TLS
  endpoint, encryption and backup), malware scanning and quarantine, and upload controls.
- Backup and restore drills with agreed recovery targets.
- Dependency, secret, static analysis and container image scanning.
- Human security review and approval for the target environment.

The Security Model defines the full acceptance criteria.
