# GRC Nexus — API Guide

**API version:** v1  
**Base path:** `/api/v1`  
**OpenAPI:** generated at runtime by FastAPI

This document describes the Phase 0 foundation API, the Phase 1 tenant endpoints and the Phase 2
ISMS endpoints for frameworks, requirements, controls, mappings, assessments and the Statement of
Applicability. The generated OpenAPI document is the source of truth for request and response
schemas. Business modules for risks, evidence and other records arrive in later phases.

## 1. Documentation endpoints

When `API_DOCS_ENABLED=true` (the local default):

| Endpoint | Purpose |
| --- | --- |
| `/api/docs` | Swagger UI |
| `/api/redoc` | ReDoc UI |
| `/api/v1/openapi.json` | OpenAPI 3 schema |

With Docker Compose, open `http://127.0.0.1:8000/api/docs` on the API port. Set
`API_DOCS_ENABLED=false` to disable all three endpoints.

## 2. Health endpoints

### `GET /api/v1/health/live`

Confirms that the API process can answer requests. It does not check PostgreSQL.

Response, HTTP 200:

```json
{
  "status": "ok",
  "service": "GRC Nexus API",
  "version": "0.1.0"
}
```

### `GET /api/v1/health/ready`

Runs `SELECT 1` against PostgreSQL with a timeout. The database response is reduced to a state;
connection strings and error details are never returned.

Ready response, HTTP 200:

```json
{
  "status": "ready",
  "checks": {
    "database": "ok"
  }
}
```

Not ready response, HTTP 503:

```json
{
  "status": "not_ready",
  "checks": {
    "database": "unavailable"
  }
}
```

Example:

```bash
curl -i http://127.0.0.1:8000/api/v1/health/ready
```

## 3. Authentication and tenant context

- `AUTH_MODE=disabled` rejects all protected requests with HTTP 401. OIDC login and callback
  routes return HTTP 404; session and logout routes return HTTP 401.
- `AUTH_MODE=dev` reads the `X-Dev-User` subject header. It accepts 3–128 characters from letters,
  digits, `.`, `_`, `:`, `@` and `-`. The subject must match an active synthetic user in `users`.
  This mode is rejected outside `local` and `test`. The OIDC routes are inactive in dev mode.
- `AUTH_MODE=oidc` requires `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and
  `OIDC_REDIRECT_URI`. Startup fails when required OIDC settings are missing or invalid. Outside
  `local` and `test`, the issuer and redirect URI must use HTTPS and `SESSION_COOKIE_SECURE` must
  be true. Invalid tokens and callback checks return HTTP 401 with code `authentication_failed`.
  Provider or configuration outages return HTTP 503 with code `authentication_unavailable`.

### OIDC login and session endpoints

The browser flow uses OIDC authorization code flow with PKCE (S256).

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/auth/login` | Creates a single-use login transaction and redirects (HTTP 302) to the provider authorization endpoint. Sets the HttpOnly, SameSite=Lax transaction cookie scoped to `/api/v1/auth`. |
| `POST /api/v1/auth/invitation-login` | Accepts `{ "token": "…" }` in the JSON body, creates a login transaction bound to the invitation token hash and returns `{ "authorization_url": "…" }`. Sets the same transaction cookie. The raw invitation token is not placed in a URL. |
| `GET /api/v1/auth/callback?code=…&state=…` | Validates the transaction cookie and state, exchanges the code with PKCE and Basic client authentication, validates the ID token and creates a server-managed session. Returns HTTP 303 to `OIDC_POST_LOGIN_REDIRECT` on success. |
| `GET /api/v1/auth/session` | Returns the current session user, CSRF token and session timestamps. Returns HTTP 401 without a valid session. |
| `POST /api/v1/auth/logout` | Requires `X-CSRF-Token`. Revokes the session, clears the session cookie and returns `{"status":"logged_out","redirect_url":"…"}`. |

The callback validates the transaction state, single-use transaction expiry, provider discovery issuer,
ID token signature against JWKS, an allowlist of asymmetric signing algorithms, issuer, audience
and `azp`, expiry, issued-at time, nonce and subject. Optional `email`, `email_verified` and `name`
claims are shape-validated when present. On a normal login the ID token subject must match an
existing active user in `users`; unknown users are rejected with `user_not_found`.

Invitation-bound login starts at `POST /api/v1/auth/invitation-login`. The endpoint checks that the
token matches a pending, unexpired invitation before it creates a login transaction or redirects
to the provider. Invalid, revoked, accepted or expired tokens return HTTP 401 with code
`invitation_invalid`; whitespace or malformed tokens return HTTP 422. The login transaction stores
only the SHA-256 hash of the invitation token. At callback, the invitation must still be pending
and unexpired, the ID token must have `email_verified=true`, and the normalized email must match
the invited email. A new identity-provider subject creates a user, active membership and invited role
assignment; an existing active subject with the matching email gains the new membership. Email,
subject or account conflicts fail closed. Acceptance marks the invitation accepted in the same
transaction and records `invitation.accepted`; the token cannot be reused. Expired token attempts
mark the invitation expired and record `invitation.expired` before returning HTTP 401.

Session cookies (`grc_session` by default) are HttpOnly, SameSite=Lax, `Path=/` and Secure when
`SESSION_COOKIE_SECURE=true`. Only a SHA-256 hash of the opaque session token is stored in
`user_sessions`. Access and refresh tokens are not stored or returned to the browser. Sessions
have an idle timeout (`SESSION_IDLE_TIMEOUT_SECONDS`, default 1800) and an absolute timeout
(`SESSION_ABSOLUTE_TIMEOUT_SECONDS`, default 28800). Logout, idle expiry, absolute expiry and
account deactivation revoke sessions. A disabled user loses all active sessions.

When cookie authentication is active, unsafe requests (`POST`, `PUT`, `PATCH`, `DELETE`) must
include the `X-CSRF-Token` header value returned by `GET /api/v1/auth/session`. Missing or invalid
tokens return HTTP 403 with code `csrf_failed`. These CSRF checks do not apply to the disabled
and dev modes.

Authentication audit events are recorded with `auth.login_succeeded`, `auth.login_failed` and
`auth.logout`. They have `tenant_id=NULL` and `actor_membership_id=NULL`; `actor_user_id` is set
when the user is known. Failure metadata contains only a short allowlisted reason code such as
`state_mismatch`, `transaction_expired` or `token_validation_failed`. These platform events are
not returned by tenant audit list endpoints, which remain tenant-scoped by RLS.

Local Compose uses `AUTH_MODE=dev`. Seeded subjects:

| Subject | Organization | Default role |
| --- | --- | --- |
| `dev-acme-admin` | `synthetic-acme` | Organization Administrator |
| `dev-acme-member` | `synthetic-acme` | Member |
| `dev-acme-auditor` | `synthetic-acme` | Auditor |
| `dev-globex-admin` | `synthetic-globex` | Organization Administrator |
| `dev-globex-member` | `synthetic-globex` | Member |

Example:

```bash
curl -H "X-Dev-User: dev-acme-admin" http://127.0.0.1:8000/api/v1/organizations
```

Tenant organization routes include `{organization_id}` in the path. The backend resolves an
active membership for the current user in that organization before it sets transaction-local
PostgreSQL tenant settings. Missing, suspended or non-existent organizations return HTTP 403 with
code `tenant_access_denied`. The path organization ID is never trusted as the tenant context by
itself.

Permission failures return HTTP 403 with code `permission_denied`.

## 4. Tenant endpoints

All routes below require authentication. They also require an active membership in the
`{organization_id}` organization.

### Organizations

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations` | Authenticated user | List the current user's active organizations, each with its membership ID |
| `GET /api/v1/organizations/{organization_id}` | `organization.read` | Read the active organization profile |
| `PATCH /api/v1/organizations/{organization_id}` | `organization.update` | Update `name`, `timezone` or `default_locale`; records `organization.updated` |

`PATCH` accepts at least one field and rejects `null` values. Timezones use IANA names.
`default_locale` accepts forms such as `en` or `en-US`. Validation errors return HTTP 422 without
echoing input values.

### Invitations

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/invitations` | `user.read` | List invitations with invited email, role, status, expiry and timestamps. Pending invitations past expiry are marked expired and audited. |
| `POST /api/v1/organizations/{organization_id}/invitations` | `user.manage` | Create a pending invitation for `{ "email", "role_id" }`. Returns HTTP 201 with the invitation and a one-time raw `token`. Records `invitation.created`. |
| `POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/resend` | `user.manage` | Rotate the token and expiry for a pending or expired invitation. Returns the invitation with a new one-time raw `token`. Records `invitation.resent`. |
| `POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/revoke` | `user.manage` | Revoke a pending invitation. Records `invitation.revoked`. |

Invitation emails are normalized to lowercase. A caller cannot invite a role carrying permissions
the caller lacks, and role IDs outside the organization return HTTP 422 without echoing input.
A duplicate pending invitation for the same email, an existing organization member or a final-state
conflict returns HTTP 409. Only pending or expired invitations can be resent; accepted and revoked
invitations are final. Only pending unexpired invitations can be revoked.

Only a SHA-256 hash of the invitation token is stored in PostgreSQL. The raw token is returned
only in the create and resend responses, is never present in list, revoke or audit responses, and
is not stored in browser storage. Tokens are single-use and expire after
`INVITATION_TOKEN_TTL_SECONDS` (default 604800 seconds). Email delivery is a separate integration
and is not implemented; the administration screen shows the one-time link for an administrator
to share. The acceptance page is `/invitations/accept#token=…`; the token is in the URL fragment,
so the browser does not send it to the web server. The page clears the fragment on load and submits
the token to `POST /api/v1/auth/invitation-login` in a JSON body, not an OIDC authorization URL.

### Memberships

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/memberships` | `user.read` | List the organization's memberships, users and assigned roles |
| `PATCH /api/v1/organizations/{organization_id}/memberships/{membership_id}` | `user.manage` | Set status to `active` or `suspended`; records `membership.status_changed` |
| `PUT /api/v1/organizations/{organization_id}/memberships/{membership_id}/roles` | `role.manage` | Replace all role assignments; records `membership.roles_changed` |

A user cannot suspend their own membership or change their own role assignments. Membership
status changes and role assignments reject targets whose current roles hold permissions the
caller does not possess. Role assignment also rejects role IDs outside the organization and roles
with permissions the caller does not possess.

### Roles and permissions

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/roles` | `role.read` | List tenant roles and their permission codes |
| `POST /api/v1/organizations/{organization_id}/roles` | `role.manage` | Create a role; records `role.created` |
| `PATCH /api/v1/organizations/{organization_id}/roles/{role_id}` | `role.manage` | Update name, description or permissions; records `role.updated` |
| `GET /api/v1/organizations/{organization_id}/permissions` | `role.read` | List the platform permission catalog |

Permission catalog:

- `organization.read`, `organization.update`
- `user.read`, `user.manage`
- `role.read`, `role.manage`
- `audit.read`
- `framework.read`, `control.read`, `control.manage`, `assessment.manage`, `soa.export`

Default seeded roles after Phase 2:

- `Organization Administrator`: all twelve permissions.
- `Auditor`: `organization.read`, `user.read`, `role.read`, `audit.read`, `framework.read`,
  `control.read`, `soa.export`.
- `Member`: `organization.read`, `user.read`, `role.read`, `framework.read`, `control.read`.

The Phase 1 seed manifest records the original seven-permission role definitions. Migration
`0006` and the Phase 2 seed manifest add the Phase 2 permission grants to existing and fresh
default roles.

Role names are unique within an organization. Duplicate names return HTTP 409. A caller cannot
grant permissions or assign roles carrying permissions the caller lacks. A caller cannot modify a
role that holds permissions the caller lacks. A caller cannot change permissions of a role
assigned to their own membership.

### ISMS and controls

All ISMS routes require an active organization membership and tenant context. Global synthetic
catalog rows (`frameworks` and `requirements` with `tenant_id IS NULL`) are readable by any
authenticated tenant member; catalog tables are read-only for the application role.

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/frameworks` | `framework.read` | List available framework metadata with requirement counts |
| `GET /api/v1/organizations/{organization_id}/requirements` | `framework.read` | List available requirements; optional `framework_id` query filter |
| `GET /api/v1/organizations/{organization_id}/controls` | `control.read` | List controls with owner, status, review date and mapping count |
| `POST /api/v1/organizations/{organization_id}/controls` | `control.manage` | Create a control; codes are normalized to upper case and unique per organization. Records `control.created` and initial status history. |
| `GET /api/v1/organizations/{organization_id}/controls/{control_id}` | `control.read` | Read control detail with mappings, assessments and status history |
| `PATCH /api/v1/organizations/{organization_id}/controls/{control_id}` | `control.manage` | Update control fields, owner, status or review date; status changes append history and record `control.updated`. `status_note` requires a status change. |
| `PUT /api/v1/organizations/{organization_id}/controls/{control_id}/requirements/{requirement_id}` | `control.manage` | Create or update a requirement mapping with rationale, confidence and review status; records `control.mapping_updated` |
| `POST /api/v1/organizations/{organization_id}/controls/{control_id}/assessments` | `assessment.manage` | Record an assessment, update the control status and append status history; records `control.assessment_recorded` |
| `GET /api/v1/organizations/{organization_id}/soa` | `control.read` | List SoA items for every visible requirement with applicability, rationale, approval and mapped controls |
| `PUT /api/v1/organizations/{organization_id}/soa/{requirement_id}` | `control.manage` | Create or update an SoA entry; approved entries require a rationale. Records `soa.updated`. |
| `GET /api/v1/organizations/{organization_id}/soa/export` | `soa.export` | Download the Statement of Applicability as `text/csv`; records `soa.exported` |

Control owners are referenced by membership ID and must be active memberships in the same
organization. Requirement mappings and SoA updates reject requirement IDs from another tenant with
HTTP 422. Control codes are unique within the organization; duplicates return HTTP 409.
Assessments and manual status changes append `control_status_history` entries and update the
control's current `implementation_status`. The mapping and SoA endpoints use PUT upsert semantics
for one requirement per control or organization. The SoA CSV export includes requirement, control
or organization context, applicability, rationale, approval status, approver and mapped controls.

### Audit events

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/audit-events` | `audit.read` | List tenant audit events, newest first; query `limit` 1–100 (default 50) and `offset` >= 0 |

Example response:

```json
{
  "items": [
    {
      "id": "00000000-0000-0000-0000-000000000000",
      "action": "organization.updated",
      "entity_type": "organization",
      "entity_id": "00000000-0000-0000-0000-000000000000",
      "actor_user_id": "00000000-0000-0000-0000-000000000000",
      "actor_membership_id": "00000000-0000-0000-0000-000000000000",
      "occurred_at": "2026-12-24T00:00:00Z",
      "request_id": "example-request-0001",
      "safe_metadata": {"fields": ["name"]}
    }
  ],
  "limit": 50,
  "offset": 0
}
```

Audit events are append-only for the application database role. The database checks that the
actor user belongs to the actor membership and the active tenant. Metadata uses allowlisted keys
and simple values; it does not store request bodies or secrets. Tenant audit actions include
organization updates, membership changes, role changes, invitation lifecycle actions and Phase 2
ISMS actions `control.created`, `control.updated`, `control.mapping_updated`,
`control.assessment_recorded`, `soa.updated` and `soa.exported`. The list endpoint does not expose
another tenant's events.

## 5. Request IDs

- Clients may send `X-Request-ID` with 8 to 64 characters from `A-Z`, `a-z`, `0-9`, `.`, `_` or
  `-`.
- Missing or invalid values are replaced with a generated 32-character hexadecimal ID.
- Every response includes `X-Request-ID`.
- Request logs include the same ID.
- Phase 1 audit events store the validated ID in `request_id` to connect an action with its logs.

Do not put secrets or personal data in a request ID.

## 6. Error responses

Application errors use one JSON envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "The requested resource was not found.",
    "request_id": "8efb4c0d2f8a4ca0a2d24d5f8fd1c123"
  }
}
```

Common codes: `authentication_required` (401), `authentication_failed` (401),
`tenant_access_denied`, `permission_denied` and `csrf_failed` (403), `not_found` (404),
`conflict` (409), `validation_error` (422), `authentication_unavailable` (503).

Validation errors use HTTP 422 and add safe details:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "request_id": "8efb4c0d2f8a4ca0a2d24d5f8fd1c123",
    "details": [
      {
        "loc": "body.timezone",
        "message": "Value error, Unknown timezone.",
        "type": "value_error"
      }
    ]
  }
}
```

Details include field location, message and type only. Request inputs are not echoed. Unhandled
errors return HTTP 500 with the generic message `An unexpected error occurred.` and do not expose
stack traces or exception text.

The readiness endpoint uses its own health schema for HTTP 503 so clients can read the check
state directly. Other 5xx responses from the application use the error envelope.

## 7. HTTP behavior

- JSON responses use `Content-Type: application/json`.
- Baseline security headers are added to API responses: `X-Content-Type-Options`,
  `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`.
- `Strict-Transport-Security` is added only in `staging` and `production`. TLS must be terminated
  before the API.
- CORS allows only origins in `CORS_ORIGINS`. Credentials are allowed for those explicit origins.
  Wildcards stop startup. `X-Dev-User` and `X-CSRF-Token` are allowed headers; the backend accepts
  `X-Dev-User` only with `AUTH_MODE=dev` in local/test.
- `OPTIONS` preflight is supported for the configured origins.
- Request bodies, authorization headers and tokens are not logged.

## 8. Frontend client

All browser calls go through `apps/web/src/api/client.ts`.

- The default base URL is `/api/v1`, which works through the nginx proxy and Vite development
  proxy. `VITE_API_BASE_URL` can override it.
- Network failures become an `ApiError` with code `network_error`.
- Standard error envelopes become an `ApiError` with the server code, message, HTTP status and
  request ID.
- Callers can declare accepted error statuses when the body is a valid response, as readiness does
  for HTTP 503.
- Unreadable or malformed successful responses are errors, not silent empty data.
- Authentication tokens must not be stored in local storage. Session state is carried in the
  HttpOnly session cookie. The administration screens read `GET /api/v1/auth/session` and send
  its `csrf_token` in `X-CSRF-Token` for unsafe requests.
- The `/login` page starts OIDC sign-in with a full-page navigation to
  `GET /api/v1/auth/login`. Signed-in users can sign out from the top bar or the login page with
  `POST /api/v1/auth/logout` and the session CSRF token. The page follows the server-provided
  relative redirect path after logout.
- In local `AUTH_MODE=dev`, the administration layout and the ISMS workspace have an explicit
  Development identity selector. It stores only a seeded synthetic subject in `sessionStorage`
  and sends it as `X-Dev-User`. It is ignored in OIDC mode and is not an authentication
  credential. Invitation management at `/administration/invitations` and the ISMS workspace at
  `/controls` use the same API client, CSRF token and design system. The one-time invitation link
  shown after create or resend is not kept after the page is left. The ISMS workspace sends
  `X-CSRF-Token` for control, mapping, assessment and SoA updates, and downloads the SoA CSV via
  `GET /api/v1/organizations/{organization_id}/soa/export`.
- The invitation acceptance page at `/invitations/accept` reads the token from its link, calls
  `POST /api/v1/auth/invitation-login` on user action, validates that the returned authorization
  URL uses `http` or `https`, and navigates the browser to it. The token is read from the URL
  fragment and removed from browser history on load. It requires OIDC; the local dev identity
  selector cannot accept invitations.

## 9. Versioning and changes

- Business endpoints remain under `/api/v1` until a deliberate version change.
- Add typed Pydantic request and response models for every endpoint.
- Validate sort fields against allowlists and bound pagination limits.
- Keep business logic in services, not route handlers.
- Update OpenAPI-facing frontend types when response contracts change.
- Breaking changes require a new API version or a documented migration plan.
