# GRC Nexus — Deployment Guide

**Current scope:** local development and demonstration  
**Status:** Phase 0 foundation plus Phase 1 backend tenant foundation, including OIDC login,
server-managed sessions and user invitations. This is not a production deployment guide.

GRC Nexus is not production-ready. Production use still requires production hardening of the
minimal frontend screens, invitation email delivery, private object storage, production role
provisioning, provider-specific setup and security review.

## 1. Local Docker Compose profile

### Prerequisites

- Docker Desktop or Docker Engine with Compose v2.
- Ports 5432, 8000 and 8080 free on `127.0.0.1`, or alternate ports in `.env`.

### Start

From the repository root:

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

Compose starts three long-running services and one setup service:

| Service | Purpose | Local address |
| --- | --- | --- |
| `db` | PostgreSQL 17 with a named volume | `127.0.0.1:5432` |
| `migrate` | One-shot migrations, role bootstrap and synthetic seed | Not exposed |
| `api` | FastAPI application | `http://127.0.0.1:8000` |
| `web` | nginx serving the built React app and proxying `/api/v1/*` | `http://127.0.0.1:8080` |

Local URLs:

- Web application: `http://127.0.0.1:8080`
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

The API docs are available on the API port. The web container's nginx configuration proxies only
`/api/v1/*`, and its strict Content Security Policy applies to the web application. Direct API
docs are for local development.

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
docker compose up -d db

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
| `API_PORT`, `WEB_PORT`, `POSTGRES_PORT` | `8000`, `8080`, `5432` | Compose host ports, bound to `127.0.0.1` |

If a password changes, update the matching URLs and URL-encode characters such as `@`, `:`, `/`,
`#` and `%` in the password part.

Safety checks enforced by backend configuration:

- `AUTH_MODE=dev` in `staging` or `production` stops startup.
- `AUTH_MODE=oidc` without issuer, client ID, client secret or redirect URI stops startup.
- In `staging` or `production`, OIDC issuer and redirect URLs must use HTTPS and
  `SESSION_COOKIE_SECURE` must be true.
- Built-in local demo database URLs in `staging` or `production` stop startup.
- `DATABASE_URL` and `DATABASE_ADMIN_URL` must use different database roles.
- The API runtime role must not be a superuser, bypass RLS or own tenant tables.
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
- The local profile has no TLS terminator, Redis worker or object storage. MinIO arrives with the
  evidence phase.

## 5. Production readiness gates

Do not deploy this build to production. Before any production decision, complete at least:

- Production hardening of the minimal frontend login/logout, invitation and administration
  screens, invitation email delivery and provider-specific identity setup.
- Rate limiting and monitoring for authentication endpoints in the target deployment.
- Production provisioning for the limited database role and production review of the minimal
  tenant administration screens.
- Production secrets management, TLS, network restrictions, logging destination and monitoring.
- Private object storage and upload controls.
- Backup and restore drills with agreed recovery targets.
- Dependency, secret, static analysis and container image scanning.
- Human security review and approval for the target environment.

The Security Model defines the full acceptance criteria.
