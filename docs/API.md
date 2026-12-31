# GRC Nexus — API Guide

**API version:** v1  
**Base path:** `/api/v1`  
**OpenAPI:** generated at runtime by FastAPI

This document describes the Phase 0 foundation API, the Phase 1 tenant endpoints, the Phase 2
ISMS endpoints for frameworks, requirements, controls, mappings, assessments and the Statement of
Applicability, and the Phase 3 risk management endpoints for risk categories, the risk register,
risk-control links, deterministic scoring and treatment plans. The generated OpenAPI document is
the source of truth for request and response schemas. Business modules for assets, evidence,
audits and other records arrive in later phases.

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
  "version": "0.7.0-rc.1"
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

### `GET /api/v1/health/metrics`

Returns invitation email counters stored in PostgreSQL and shared by all API processes. Counters
survive process restarts and have no tenant, recipient or token labels. Each counter changes in
the same database transaction as the related invitation or delivery work, so failed requests and
rolled-back transactions do not change the totals.

Response, HTTP 200:

```json
{
  "invitation_email": {
    "send_total": 2,
    "sent_total": 2,
    "resend_total": 1,
    "cancelled_total": 1,
    "failed_total": 0,
    "retry_total": 1,
    "bounced_total": 1
  },
  "alerts": []
}
```

`send_total` counts queued initial invitation emails, `sent_total` counts successful SMTP
acceptances (final mailbox delivery is not confirmed), `resend_total` counts queued resend
requests, `cancelled_total` counts cancelled email jobs, `failed_total` counts terminal delivery
failures, `retry_total` counts temporary failures scheduled for retry and `bounced_total` counts
accepted bounce reports. `operations` adds durable counters for `integration_sync_failures_total`,
`automation_run_failures_total`, `job_failures_total`, `audit_shipper_failures_total` and
`remediation_escalations_total` (counts escalation rows created by remediation scans). `alerts` lists operational warnings derived from thresholds and
current counters: `high_bounce_rate`, `repeated_delivery_failures`, `background_job_failures`
(job failures at or above `OPS_ALERT_FAILED_THRESHOLD`) and `audit_shipping_failures`. The
email worker also logs `stuck_email_jobs` when queued work is older than the lease-aware
threshold. Prometheus exposes the same operations counters as
`grc_nexus_operations_<counter>` gauges/counters.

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
and dev modes, or to the bounce webhook route, which uses `X-Bounce-Secret` or HMAC signature
authentication instead of a session.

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
| `GET /api/v1/organizations/{organization_id}/invitations` | `user.read` | List invitations with invited email, role, status, email delivery status, expiry and timestamps. Pending invitations past expiry are marked expired and audited. |
| `POST /api/v1/organizations/{organization_id}/invitations` | `user.manage` | Create a pending invitation for `{ "email", "role_id" }`, enqueue its acceptance email and return HTTP 201 with the invitation without waiting for SMTP. The raw token is sent only by email. Records `invitation.created`. |
| `POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/resend` | `user.manage` | Rotate the token hash and expiry for a pending or expired invitation, enqueue a new acceptance email and return the invitation without waiting for SMTP. The raw token is sent only by email. Records `invitation.resent`. |
| `POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/revoke` | `user.manage` | Revoke a pending invitation. Records `invitation.revoked`. |
| `GET /api/v1/organizations/{organization_id}/failed-email-addresses` | `user.read` | List the tenant's failed invitation email addresses, newest bounce first. |
| `POST /api/v1/organizations/{organization_id}/failed-email-addresses/{failed_address_id}/clear-suppression` | `user.manage` | Clear the hard bounce suppression while keeping the bounce record; records `invitation.email_suppression_cleared`. |

Invitation emails are normalized to lowercase. A caller cannot invite a role carrying permissions
the caller lacks, and role IDs outside the organization return HTTP 422 without echoing input.
A duplicate pending invitation for the same email, an existing organization member or a final-state
conflict returns HTTP 409. Only pending or expired invitations can be resent; accepted and revoked
invitations are final. Only pending unexpired invitations can be revoked.

Only a SHA-256 hash of the invitation token is stored in PostgreSQL. The acceptance link is
`{APP_PUBLIC_URL}/invitations/accept#token=…`; the token is in the URL fragment, so the browser
does not send it to the web server. The page clears the fragment on load and submits the token to
`POST /api/v1/auth/invitation-login` in a JSON body, not an OIDC authorization URL. The raw token
is sent only in the invitation email; it is never returned by the create, resend, list, revoke or
audit API responses, is not logged and is not stored in browser storage or the email outbox. The
administration screen queues the invitation automatically and does not receive or display the
link. Tokens are single-use and expire after `INVITATION_TOKEN_TTL_SECONDS` (default 604800
seconds).

Create and resend only enqueue email; they do not wait for SMTP. A database-backed outbox is
processed by the API's background email worker. The worker generates the raw invitation token at
delivery time and stores only its hash. Temporary SMTP failures are retried with exponential
backoff up to `EMAIL_WORKER_MAX_ATTEMPTS`; permanent SMTP rejections stop retrying. The outbox
row stores only the invitation reference and delivery state. If delivery cannot complete, the
invitation stays pending and can be retried with
`POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/resend`, which rotates
the token and queues a new link. Local Compose uses Mailpit to capture messages at
<http://127.0.0.1:8025>; production requires an operator-configured SMTP relay with TLS and
credentials.

Invitation email requests are rate limited per normalized recipient address across all
organizations. Create and resend share one fixed window: by default at most
`INVITATION_EMAIL_RATE_LIMIT_MAX_SENDS` (5) emails per
`INVITATION_EMAIL_RATE_LIMIT_WINDOW_SECONDS` (3600 seconds). Resend also has a per-invitation
cooldown of `INVITATION_RESEND_COOLDOWN_SECONDS` (60 seconds) from the last queued email. If a
limit blocks the request, the API returns HTTP 429 with a `Retry-After` header and error code
`invitation_rate_limited` or `invitation_resend_cooldown`. A blocked request does not rotate the
token, enqueue a job or record an audit event. The limiter stores only a SHA-256 hash of the
recipient address, not the address itself.

Outbound invitation emails include the correlation headers `X-GRC-Organization-ID` and
`X-GRC-Invitation-ID`, so a relay or operator can report a bounce without exposing the recipient
in the webhook URL. The relay reports a bounce to `POST /api/v1/email/bounces` with the shared
secret in the `X-Bounce-Secret` header and this JSON body:

```json
{
  "organization_id": "…",
  "invitation_id": "…",
  "recipient": "bounce@example.test",
  "bounce_type": "hard",
  "reason_code": "mailbox_unavailable",
  "event_id": "provider-event-123"
}
```

The webhook also supports HMAC-SHA256 authentication when
`BOUNCE_WEBHOOK_SIGNING_SECRET` is configured: send `X-Bounce-Timestamp` (Unix seconds) and
`X-Bounce-Signature: sha256=<hex>` where the signed content is `"<timestamp>.<raw body>"`.
Timestamps outside `BOUNCE_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` (default 300) are rejected with
HTTP 401. Legacy `X-Bounce-Secret` remains supported. The endpoint returns HTTP 404 when neither
secret is configured.

`recipient` is normalized and must match the invitation email. `bounce_type` is `hard` or `soft`.
The optional `reason_code` is normalized to lowercase and must match
`[a-z0-9][a-z0-9_.-]{0,63}`. The optional `event_id` makes reports idempotent per organization;
a duplicate event returns the existing record, and the same event with a different invitation or
bounce type returns HTTP 409. The endpoint returns the failed address record with `email`,
`bounce_type`, `suppressed`, `reason_code`, `bounce_count`, `first_bounced_at`,
`last_bounced_at`, plus suppression clear history (`suppression_cleared_at`,
`suppression_cleared_by_display_name`). A tenant or invitation mismatch returns HTTP 404, and a
recipient mismatch returns HTTP 422. A successful report records `invitation.email_bounced` with
the inviter as actor, the webhook request ID, and metadata limited to `role_id`, `bounce_type`,
`reason_code`, `bounce_count` and `suppressed`. The audit event never contains the recipient email
address or a raw token; the webhook response returns the failed address record but never a raw
token. The bounce report row also stores no recipient email or provider payload.

Hard bounces mark the address `suppressed=true`, block new invitations and resends to that
address with HTTP 409 code `email_address_suppressed` before quota use, token rotation, outbox
enqueue or audit, and keep the invitation and email job unchanged. The worker also cancels any
queued email to a suppressed address with code `email_address_suppressed` before rotating the
token or sending. Soft bounces increment
`bounce_count` and update the reason without suppressing the address; they never downgrade an
existing hard bounce. Each accepted report increments the durable `bounced_total` metric. Failed
address rows are tenant-scoped by RLS; listing returns the newest `last_bounced_at` first and
stores no raw token.

A user with `user.manage` can clear the suppression on a failed address with
`POST /api/v1/organizations/{organization_id}/failed-email-addresses/{failed_address_id}/clear-suppression`.
Clearing keeps the bounce type, reason and count, sets `suppressed=false`, stores
`suppression_cleared_at` and the clearing membership, allows create and resend again and returns
the updated record with the clearing member's display name. Suppression is organization-scoped:
the block applies only to the organization that recorded it. A later hard bounce sets
`suppressed=true` again and clears the previous clear history. Clearing an address that is not
suppressed returns HTTP 409 code `conflict`; a missing or cross-tenant address returns HTTP 404.
The change records `invitation.email_suppression_cleared` with the signed-in user as actor, the
request ID, entity type `failed_email_address` and metadata limited to `bounce_type`,
`reason_code` and `bounce_count`; it never stores the recipient email.

Every invitation response includes `email_delivery` with `status`, `attempts`,
`last_error_code`, `next_attempt_at` and `sent_at`. Delivery status values are `queued`,
`sending`, `retrying`, `delivered`, `failed`, `cancelled` and `not_queued`. `delivered` means the
SMTP relay accepted the message; final mailbox delivery is not confirmed. The administration
screen labels this state "SMTP accepted". The API returns safe failure codes only; it never
returns SMTP response text or a raw token. A failed delivery leaves the invitation pending and
can be retried with resend. The administration screen shows the delivery status and a next-step
hint for failed, retrying or cancelled delivery. The worker sends one reminder for a pending
invitation that is still unsent and expires within `INVITATION_REMINDER_LEAD_SECONDS` (default
86400); the reminder rotates the token hash without extending `expires_at` and records
`invitation.email_reminder_sent`. `EMAIL_DATA_RETENTION_DAYS` (default 90) controls cleanup of old
failed address rows without active suppression, bounce reports, rate-limit rows and terminal
reminders; active suppressions and aggregate metrics are kept.

Invitation audit actions are `invitation.created`, `invitation.resent`, `invitation.revoked`,
`invitation.expired`, `invitation.accepted`, `invitation.email_sent`,
`invitation.email_retry_scheduled`, `invitation.email_failed`,
`invitation.email_cancelled`, `invitation.email_bounced`,
`invitation.email_reminder_sent` and `invitation.email_suppression_cleared`. Worker email delivery audit events use the inviter as
actor, have no request ID, and store only the role reference, generation, attempt count and safe
codes or reasons. `invitation.email_bounced` also uses the inviter as actor, keeps the webhook
request ID, and stores only the role reference, bounce type, reason code, bounce count and
suppression state. `invitation.email_suppression_cleared` uses the signed-in user as actor and
request ID, entity type `failed_email_address`, and metadata limited to bounce type, reason code
and bounce count. Email delivery and bounce audit events never store a recipient email address,
raw token, email body or SMTP response text.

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
| `GET /api/v1/organizations/{organization_id}/permissions/me` | Active membership | Return the caller's sorted permission codes in this organization |

Permission catalog:

- `organization.read`, `organization.update`
- `user.read`, `user.manage`
- `role.read`, `role.manage`
- `audit.read`
- `framework.read`, `control.read`, `control.manage`, `assessment.manage`, `soa.export`
- `risk.read`, `risk.manage`
- `evidence.read`, `evidence.manage`, `evidence.review`
- `document.read`, `document.manage`, `document.approve`
- `audit_program.read`, `audit_program.manage`, `finding.close`
- `action.read`, `action.manage`, `action.approve`

Default seeded roles after Phase 5:

- `Organization Administrator`: all permission codes in the catalog.
- `Auditor`: `organization.read`, `user.read`, `role.read`, `audit.read`, `framework.read`,
  `control.read`, `soa.export`, `risk.read`, `evidence.read`, `evidence.review`,
  `document.read`, `document.approve`, `audit_program.read`, `audit_program.manage`,
  `finding.close`, `action.read`, `action.approve`.
- `Member`: `organization.read`, `user.read`, `role.read`, `framework.read`, `control.read`,
  `risk.read`, `document.read`, `action.read`, `action.manage`.

The Phase 1 seed manifest records the original seven-permission role definitions. Migration
`0006` and the Phase 2 seed manifest add the Phase 2 permission grants. Migration `0007` and the
Phase 3 seed manifest add the Phase 3 risk permission grants. Migration `0014` and the Phase 4
seed manifest (`phase4-evidence-access`, version `phase4.1`) add the evidence grants. Migration
`0015` and the Phase 4 seed manifest (`phase4-document-access`, version `phase4.2`) add the
document grants to existing and fresh default roles. Migration `0016` and the Phase 5 seed
manifest (`phase5-audits-actions-demo`, version `phase5.1`) add the audit and action grants and
synthetic demo records. Migration `0037` and seed manifest `phase15-action-approval-grants`
add `action.approve` to the seeded Organization Administrator and Auditor roles.
`GET /api/v1/organizations/{organization_id}/permissions/me` returns the
caller's sorted permission codes for UI action visibility; API authorization still applies on
every request.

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
| `GET /api/v1/organizations/{organization_id}/requirements` | `framework.read` | List available requirements; supports `q`, `framework_id`, `page` and `page_size` |
| `GET /api/v1/organizations/{organization_id}/controls` | `control.read` | List controls with owner, status, review date and mapping count; supports `q`, `implementation_status`, `owner_membership_id`, `page` and `page_size` |
| `POST /api/v1/organizations/{organization_id}/controls` | `control.manage` | Create a control; codes are normalized to upper case and unique per organization. Records `control.created` and initial status history. |
| `GET /api/v1/organizations/{organization_id}/controls/{control_id}` | `control.read` | Read control detail with mappings, assessments and status history |
| `PATCH /api/v1/organizations/{organization_id}/controls/{control_id}` | `control.manage` | Update control fields, owner, status or review date; status changes append history and record `control.updated`. `status_note` requires a status change. |
| `PUT /api/v1/organizations/{organization_id}/controls/{control_id}/requirements/{requirement_id}` | `control.manage` | Create or update a requirement mapping with rationale, confidence and review status; records `control.mapping_updated` |
| `POST /api/v1/organizations/{organization_id}/controls/{control_id}/assessments` | `assessment.manage` | Record an assessment, update the control status and append status history; records `control.assessment_recorded` |
| `GET /api/v1/organizations/{organization_id}/soa` | `control.read` | List SoA items for every visible requirement with applicability, rationale, approval and mapped controls; supports `q`, `framework_id`, `applicability`, `approval_status`, `page` and `page_size` |
| `PUT /api/v1/organizations/{organization_id}/soa/{requirement_id}` | `control.manage` | Create or update an SoA entry; approved entries require a rationale. Records `soa.updated`. |
| `GET /api/v1/organizations/{organization_id}/soa/export` | `soa.export` | Download the Statement of Applicability as `text/csv`; records `soa.exported` |

List endpoints for requirements, controls and the SoA return paginated responses with `items`,
`total`, `page` and `page_size`. `page` starts at 1 and `page_size` defaults to 25 with a maximum
of 100. `q` trims surrounding whitespace and runs a case-insensitive search over the main text
fields: requirement code, title, summary and source reference for requirements and SoA items;
control code, title, description, domain and type for controls. SQL wildcard characters in `q`
are treated as literal characters. Invalid `page`, `page_size`, enum filters or UUID filters
return HTTP 422. The SoA list supports `applicability` and `approval_status` filters; a
requirement without a stored SoA entry matches `not_assessed` and `draft`. Results are sorted by
control code for controls and by framework code and requirement code for catalog and SoA items.

Control owners are referenced by membership ID and must be active memberships in the same
organization. Requirement mappings and SoA updates reject requirement IDs from another tenant with
HTTP 422. Control codes are unique within the organization; duplicates return HTTP 409.
Assessments and manual status changes append `control_status_history` entries and update the
control's current `implementation_status`. The mapping and SoA endpoints use PUT upsert semantics
for one requirement per control or organization. The SoA CSV export includes requirement, control
or organization context, applicability, rationale, approval status, approver and mapped controls.

### Risk management

All risk routes require an active organization membership, tenant context and a permission from
the `risk.*` pair. Risk categories are seeded synthetic reference data read-only for the
application role. Risk records, risk-control links, treatment plans and status history are
tenant-scoped with PostgreSQL RLS and composite tenant foreign keys.

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/risk-categories` | `risk.read` | List risk categories available to the organization |
| `GET /api/v1/organizations/{organization_id}/risks` | `risk.read` | List risks with category, owner, status, computed scores, scoring model version and link counts |
| `POST /api/v1/organizations/{organization_id}/risks` | `risk.manage` | Create a risk; codes are normalized to upper case and unique per organization. Records `risk.created` and the initial status history entry. |
| `GET /api/v1/organizations/{organization_id}/risks/{risk_id}` | `risk.read` | Read risk detail with linked controls, treatment plans and status history |
| `PATCH /api/v1/organizations/{organization_id}/risks/{risk_id}` | `risk.manage` | Update risk fields, category, owner, treatment option, status, review date or scores; records `risk.updated`. `status_note` requires a status change. |
| `PUT /api/v1/organizations/{organization_id}/risks/{risk_id}/controls/{control_id}` | `risk.manage` | Create or update a risk-control link with relationship type `mitigating`, `detective` or `supporting`; records `risk.control_link_updated` |
| `DELETE /api/v1/organizations/{organization_id}/risks/{risk_id}/controls/{control_id}` | `risk.manage` | Remove a risk-control link and return HTTP 204; records `risk.control_unlinked` |
| `POST /api/v1/organizations/{organization_id}/risks/{risk_id}/treatments` | `risk.manage` | Create a treatment plan; records `risk.treatment_created` |
| `PATCH /api/v1/organizations/{organization_id}/risks/{risk_id}/treatments/{treatment_id}` | `risk.manage` | Update a treatment plan or its status; records `risk.treatment_updated` |

Scoring is deterministic and always calculated by the server with model version
`likelihood-impact-v1`: score = likelihood × impact, where each value is an integer from 1 to 5.
Inherent likelihood and impact are required; residual likelihood and impact are optional but must
be supplied together or cleared together. Clients cannot submit score fields directly. Risk
codes are unique within the organization; duplicates return HTTP 409.

Risk statuses are `identified`, `assessing`, `treatment_planned`, `in_treatment`, `accepted` and
`closed`. Treatment options are `avoid`, `mitigate`, `transfer` and `accept`; the field is
nullable. Risk owners and treatment owners are active memberships in the same organization.
Categories must belong to the same organization. Cross-tenant categories, owners and controls are
rejected with HTTP 422. Status changes append a `risk_status_history` entry with source `manual`;
`safe_metadata` on audit events stores allowlisted values only.

Treatment statuses are `planned`, `in_progress`, `completed` and `cancelled`. Allowed transitions
are `planned` to `in_progress`, `completed` or `cancelled`, and `in_progress` to `completed` or
`cancelled`. `completed` and `cancelled` are final. Invalid transitions return HTTP 409. Control
links use PUT upsert semantics for one control per risk; deleting a missing link returns HTTP 404.
The Phase 3 vertical slice covers categories, the risk register and detail, scoring, control links
and treatment plans. Asset links, risk acceptance approval workflow and dashboard widgets remain
later Phase 3 slices.

### Evidence

All evidence routes require an active organization membership, tenant context and a permission
from `evidence.*`. File versions are stored through a private storage adapter selected by
`EVIDENCE_STORAGE_BACKEND`: `local` (private filesystem) or `s3` (private S3-compatible bucket,
path-style requests, SigV4). Uploads pass the configured malware scanner before storage: the
local/test `noop` scanner records `scan_status: "not_scanned"`, ClamAV records `"clean"`, and
infected or unscannable uploads are rejected. Evidence responses include a computed `review_state`
(`not_set`, `scheduled`, `due_soon`, `overdue`, `not_applicable`) from `review_due_on` and status.

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/evidence` | `evidence.read` | List evidence with owner, control/requirement references, review fields and versions |
| `POST /api/v1/organizations/{organization_id}/evidence` | `evidence.manage` | Register evidence metadata in `draft` status; records `evidence.created` |
| `GET /api/v1/organizations/{organization_id}/evidence/{evidence_id}` | `evidence.read` | Read evidence metadata, versions and review decision |
| `POST /api/v1/organizations/{organization_id}/evidence/{evidence_id}/versions` | `evidence.manage` | Upload a new private file version as JSON `{ "filename", "content_type", "content_base64" }`; records `evidence.version_uploaded` |
| `GET /api/v1/organizations/{organization_id}/evidence/{evidence_id}/versions/{version_id}/download` | `evidence.read` | Download a version with `attachment`, `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`; records `evidence.downloaded` |
| `POST /api/v1/organizations/{organization_id}/evidence/{evidence_id}/review` | `evidence.review` | Set decision `reviewed` or `rejected` with optional note; records `evidence.reviewed` |

Evidence statuses are `draft`, `submitted`, `reviewed`, `rejected`, `expired` and `archived`.
Registering evidence starts in `draft`. Uploading a version sets `submitted` and clears prior
review fields; version numbers increase by one and never replace an existing version. Only
`submitted` evidence can be reviewed, and archived evidence rejects new versions with HTTP 409.

Uploads are limited to `EVIDENCE_MAX_UPLOAD_BYTES` (default 5 MiB) and allow `application/pdf`,
`image/png`, `image/jpeg`, `text/plain`, `text/csv` and `application/json`. PDF, PNG and JPEG must
match their file signatures; text types must be valid UTF-8, contain no NUL bytes and JSON must
parse. Filenames must be single safe names. The server generates random storage keys and never
uses the filename as a path; responses never return storage keys or file contents except the
download route. Each version stores SHA-256, size, type and uploader. Evidence responses include
owner, reviewer, control and requirement references only for same-tenant records or global
requirements. Cross-tenant IDs return HTTP 404. Audit metadata excludes file contents,
filenames, storage keys and base64 data.

### Controlled documents

All document routes require an active organization membership, tenant context and a permission
from `document.*`. Document file versions use the same private storage adapter and validation as
evidence, with storage keys generated as `documents/{tenant_id}/{document_id}/{version_id}`. Every
version records `scan_status` from the configured scanner (`not_scanned` with the local/test
`noop` scanner, `clean` after a ClamAV scan). Responses
include a computed `review_state` from `review_due_on` and status; retired documents report
`not_applicable`.

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/documents` | `document.read` | List controlled documents with owner, status, review indicator and versions |
| `POST /api/v1/organizations/{organization_id}/documents` | `document.manage` | Register a document in `draft` status; records `document.created` |
| `GET /api/v1/organizations/{organization_id}/documents/{document_id}` | `document.read` | Read document metadata and version history |
| `POST /api/v1/organizations/{organization_id}/documents/{document_id}/versions` | `document.manage` | Upload a new version as JSON `{ "version_label", "filename", "content_type", "content_base64", "change_summary" }`; records `document.version_uploaded` |
| `GET /api/v1/organizations/{organization_id}/documents/{document_id}/versions/{version_id}/download` | `document.read` | Download a version with `attachment`, `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`; records `document.downloaded` |
| `POST /api/v1/organizations/{organization_id}/documents/{document_id}/versions/{version_id}/decision` | `document.approve` | Set decision `approved` or `rejected` with optional note (note required for rejection); records `document.version_approved` or `document.version_rejected` |

Document codes are unique per organization, normalized to uppercase and return HTTP 409 on
duplicates. Document statuses are `draft`, `in_review`, `approved`, `rejected` and `retired`.
Registering a document starts in `draft`; uploading a version sets `in_review` and leaves prior
approval records unchanged. Version labels are unique per document and return HTTP 409 on
duplicates. Only the latest version can be approved or rejected, and only while it is `pending`;
other decisions return HTTP 409. Rejecting a version requires a note. Retired documents reject
new versions with HTTP 409. Audit metadata excludes file contents, filenames, storage keys,
change summaries and base64 data.

### Audits, findings and corrective actions

Audit routes require an active organization membership and tenant context. Audit access needs
`audit_program.read`; planning, scope changes, tests and finding content changes need
`audit_program.manage`. Closing or reopening a finding additionally needs `finding.close`. All
records are tenant-scoped by RLS and composite foreign keys; IDs from another tenant return
HTTP 404 or HTTP 422 for references. Audit-plan status transitions are `planned -> in_progress`
(or `cancelled`) and `in_progress -> completed` (or `cancelled`); other transitions return
HTTP 409. Audit tests can be recorded only while the audit is `in_progress` and only for a
control already added to the audit scope. A test may reference same-tenant evidence; evidence
linked to a different control returns HTTP 422. The audit-control `test_status` is derived from
the test result (`pass -> passed`, `fail -> failed`, `partial -> in_progress`).

Finding status transitions are `open -> in_progress | ready_for_closure`,
`in_progress -> ready_for_closure`, `ready_for_closure -> in_progress | closed` and
`closed -> open`. Closing requires `finding.close`, a non-blank closure note, and no corrective
actions that are not `completed` or `cancelled`; blocked closures return HTTP 409. Closure
fields are cleared on reopen. Action status transitions are `open -> in_progress | blocked |
pending_approval | cancelled`, `in_progress -> blocked | pending_approval | cancelled`,
`blocked -> in_progress | cancelled` and `pending_approval -> completed | in_progress`;
completed or cancelled actions are terminal. Submitting a closure (`pending_approval`) requires
`progress_percent: 100`; progress 100 without that status returns HTTP 422. Submissions record
the requester and time; the status is locked until a different member with `action.approve`
calls the closure-approval endpoint. Direct `PATCH` to `completed` returns HTTP 409. A rejection
needs a non-blank note and returns the action to `in_progress`; the requester cannot approve or
reject their own submission (HTTP 403). Action owners can update status and progress, add
comments and link or unlink evidence for themselves; audit managers (`audit_program.manage`)
can also change action details and edit other owners' actions. Computed `due_state` uses
`not_set`, `scheduled`, `due_soon`, `overdue` and `not_applicable` (completed or cancelled
actions).

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/audits` | `audit_program.read` | List audits with scope control, test and finding counts |
| `POST /api/v1/organizations/{organization_id}/audits` | `audit_program.manage` | Create a `planned` audit with code, type, scope, criteria, lead auditor and planned dates; records `audit.created` |
| `GET /api/v1/organizations/{organization_id}/audits/{audit_id}` | `audit_program.read` | Read an audit with scope controls, tests and findings |
| `PATCH /api/v1/organizations/{organization_id}/audits/{audit_id}` | `audit_program.manage` | Update audit details or apply a guarded status transition; records `audit.updated` |
| `PUT /api/v1/organizations/{organization_id}/audits/{audit_id}/controls/{control_id}` | `audit_program.manage` | Add or update a control in the audit scope (planned or in-progress audits); records `audit.control_linked` |
| `DELETE /api/v1/organizations/{organization_id}/audits/{audit_id}/controls/{control_id}` | `audit_program.manage` | Remove an untested control from a planned audit; records `audit.control_unlinked` |
| `POST /api/v1/organizations/{organization_id}/audits/{audit_id}/tests` | `audit_program.manage` | Record a test with objective, procedure, result, notes and optional `evidence_id` (`evidence.read` or owned evidence); records `audit.test_recorded` |
| `PATCH /api/v1/organizations/{organization_id}/audits/{audit_id}/tests/{test_id}` | `audit_program.manage` | Update a test objective, procedure, result, notes or evidence; records `audit.test_updated` |
| `POST /api/v1/organizations/{organization_id}/audits/{audit_id}/findings` | `audit_program.manage` | Create a finding in `open` status for a scope control; records `finding.created` |
| `PATCH /api/v1/organizations/{organization_id}/findings/{finding_id}` | `audit_program.manage` (`finding.close` to close or reopen) | Update finding details or apply a guarded status transition; closing requires `closure_notes`; records `finding.updated`, `finding.closed` or `finding.reopened` |
| `POST /api/v1/organizations/{organization_id}/findings/{finding_id}/actions` | `action.manage` and `audit_program.manage` | Create a corrective action linked to an open finding; records `action.created` |
| `GET /api/v1/organizations/{organization_id}/action-evidence-options` | `action.read` or `audit_program.read` | List minimal evidence references (id, title, status) for evidence selectors. Callers with `evidence.read` see all tenant evidence; other callers see only evidence they own. |
| `GET /api/v1/organizations/{organization_id}/actions` | `action.read` | List corrective actions with owner, finding, comments, evidence links and computed `due_state` |
| `POST /api/v1/organizations/{organization_id}/actions` | `action.manage` | Create a manual action; callers without `audit_program.manage` can assign only themselves; records `action.created` |
| `PATCH /api/v1/organizations/{organization_id}/actions/{action_id}` | `action.manage` | Update progress/status (owner or manager) or action details (manager only); records `action.updated`. Pending actions are locked; use the closure-approval endpoint to complete |
| `POST /api/v1/organizations/{organization_id}/actions/{action_id}/closure-approval` | `action.approve` | Approve or reject a pending closure (`decision`: `approved` or `rejected`, optional `note`, required on rejection). The requester cannot decide; rejection returns the action to `in_progress`; records `action.closure_decided` |
| `POST /api/v1/organizations/{organization_id}/actions/{action_id}/comments` | `action.manage` | Add a progress comment as owner or manager; records `action.comment_added` |
| `POST /api/v1/organizations/{organization_id}/actions/{action_id}/evidence` | `action.manage` | Link same-tenant evidence to an action as owner or manager (`evidence.read` or owned evidence); records `action.evidence_linked` |
| `DELETE /api/v1/organizations/{organization_id}/actions/{action_id}/evidence/{evidence_id}` | `action.manage` | Unlink evidence from an action as owner or manager; records `action.evidence_unlinked` |

The evidence options endpoint returns only minimal evidence references (id, title, status)
and never file contents or storage keys. Callers without `evidence.read` (for example the
default Member role) receive only evidence items where they are the owner; callers with
`evidence.read` receive all evidence in their organization. Action evidence linking and
audit-test evidence references apply the same rule: the evidence must exist in the same
organization and the caller must have `evidence.read` or own the evidence.

Audit-control `test_status` is derived in one place from the latest recorded test with a
result (`pass`, `fail` or `partial`). Tests in `not_tested` state do not change the derived
status. Finding closure and finding-linked action creation lock the finding row so a
concurrent request cannot close a finding while an open action is added.

Audit codes, finding codes and explicit action codes are unique per organization, normalized to
uppercase and return HTTP 409 on duplicates. Audit metadata contains codes, statuses, IDs,
counts and due dates only; it excludes finding descriptions, root causes, closure notes, action
comments, objectives, procedures and test notes.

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
organization updates, membership changes, role changes, invitation lifecycle actions, Phase 2 ISMS
actions `control.created`, `control.updated`, `control.mapping_updated`,
`control.assessment_recorded`, `soa.updated` and `soa.exported`, and Phase 3 actions
`risk.created`, `risk.updated`, `risk.control_link_updated`, `risk.control_unlinked`,
`risk.treatment_created` and `risk.treatment_updated`, and Phase 4 actions `evidence.created`,
`evidence.version_uploaded`, `evidence.downloaded` and `evidence.reviewed`. Phase 5 adds
audit, finding and action actions, and Phase 6 adds `report.exported` (report name and row count
only). The list endpoint does not expose another tenant's events.

### Executive dashboard and reporting

All reporting endpoints are tenant-scoped by the path organization ID, active membership and
PostgreSQL RLS. They require `report.read`; CSV exports also require `report.export`. Dashboard
and drill-down accept `window_days` from 7 to 90 (default 30). Drill-down filters are allowlisted
per category; unsupported combinations return HTTP 422. `report.read` is an explicit read-only
reporting permission that covers report counts, due items, drill-down records and titles across
domains. The dashboard `recent_activity` list additionally requires `audit.read` and is empty
without it.

| Method and path | Permission | Purpose |
| --- | --- | --- |
| `GET /api/v1/organizations/{organization_id}/reports/dashboard` | `report.read` | Persisted KPI summary for controls, risks, evidence, documents, audits, findings and actions; approvals queue, SoA summary and remediation escalation widgets; plus overdue/upcoming items and recent activity |
| `GET /api/v1/organizations/{organization_id}/reports/drilldown` | `report.read` | Records behind a KPI: query `category`, allowlisted `filter` and `window_days` |
| `GET /api/v1/organizations/{organization_id}/reports/metric-definitions` | `report.read` | Metric keys, formulas, sources and counting rules |
| `GET /api/v1/organizations/{organization_id}/reports/exports/{report_name}.csv` | `report.read` and `report.export` | Synchronous full-register CSV export (`controls`, `risks`, `evidence`, `documents`, `audits`, `audit_controls`, `findings`, `actions`); records `report.exported` |

Drill-down categories and filters:

- `controls`: `all`, `implemented`, `not_assessed`, `needs_improvement`, `overdue_review`,
  `upcoming_review`
- `risks`: `all`, `open`, `high_residual`, `unscored_residual`, `overdue_treatments`
  (returns overdue treatment rows, one per treatment)
- `evidence` and `documents`: `all`, `overdue_review`, `upcoming_review`
- `audits`: `all`, `planned`, `in_progress`, `completed`, `cancelled`, `pending_approval`
- `audit_controls`: `all`, `tested`, `passed`, `failed`, `not_tested`, `in_progress`,
  `not_applicable`
- `findings`: `all`, `open`, `overdue`, `open_high_critical`
- `actions`: `all`, `open`, `overdue`, `due_soon`, `completed`, `pending_closure`

Metric rules: implementation rate is `implemented / total` controls; assessment coverage is
`(total - not_assessed) / total`; test pass rate is `passed / (passed + failed)`; empty
denominators return `null`. Unknown and Not Assessed controls are not counted as compliant.
High residual risks use residual score >= 15; unscored residual risks have no residual score.
Completed and cancelled actions are terminal and excluded from open/overdue/due-soon counts.
Evidence and document review states exclude archived and retired records. CSV exports return
the full tenant register, neutralize cells beginning with `=`, `+`, `-` or `@` (including after
leading whitespace or control characters) with a leading single quote, and return `text/csv`
with an attachment disposition, `Cache-Control: private, no-store`,
`X-Data-Classification: synthetic-demo` and a filename ending in `-synthetic-demo.csv`.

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
- Unreadable or malformed successful responses are errors, not silent empty data. HTTP 204
  responses have no body and resolve without JSON parsing.
- Authentication tokens must not be stored in local storage. Session state is carried in the
  HttpOnly session cookie. The administration screens read `GET /api/v1/auth/session` and send
  its `csrf_token` in `X-CSRF-Token` for unsafe requests.
- The `/login` page starts OIDC sign-in with a full-page navigation to
  `GET /api/v1/auth/login`. Signed-in users can sign out from the top bar or the login page with
  `POST /api/v1/auth/logout` and the session CSRF token. The page follows the server-provided
  relative redirect path after logout.
- In local `AUTH_MODE=dev`, the administration layout, the ISMS workspace and the risk register
  have an explicit Development identity selector. It stores only a seeded synthetic subject in
  `sessionStorage` and sends it as `X-Dev-User`. It is ignored in OIDC mode and is not an
  authentication credential. Invitation management at `/administration/invitations`, the ISMS
  workspace at `/controls`, the risk register at `/risks` and the evidence register at `/evidence` use the same API client, CSRF token
  and design system. The invitations screen queues the acceptance email and shows a queued
  confirmation; it never receives or displays the raw token. The ISMS workspace loads controls, catalog
  requirements and SoA entries with
  independent server-side paginated queries per tab and does not fetch all rows up front. Its
  filter forms send `q`, status/owner, framework, applicability and approval filters to the API,
  and the table controls request the selected `page` and `page_size`. The ISMS workspace sends
  `X-CSRF-Token` for control, mapping, assessment and
  SoA updates, and downloads the SoA CSV via
  `GET /api/v1/organizations/{organization_id}/soa/export`. The risk register sends
  `X-CSRF-Token` for risk create/update, control link upsert/removal and treatment plan
  create/update requests. The evidence register hides create, upload and review controls unless
  `GET /permissions/me` includes the matching permission, and downloads versions through the
  authenticated download route.
- The invitation acceptance page at `/invitations/accept` reads the token from its link, calls
  `POST /api/v1/auth/invitation-login` on user action, validates that the returned authorization
  URL uses `http` or `https`, and navigates the browser to it. The token is read from the URL
  fragment and removed from browser history on load. It requires OIDC; the local dev identity
  selector cannot accept invitations.

## 9. Phase 8 extension and follow-up endpoints

All endpoints require the normal tenant context and permission checks. Tenant-scoped paths use
`/api/v1/organizations/{organization_id}` unless noted.

| Area | Endpoint | Permission |
| --- | --- | --- |
| Assets | `GET/POST .../assets`, `GET/PATCH .../assets/{asset_id}` | `asset.read` / `asset.manage` |
| Risk acceptance | `GET/POST .../risks/{risk_id}/acceptances`, `POST .../acceptances/{acceptance_id}/decision` | read via `risk.read`; request `risk.manage`; decide `risk.accept` (self-approval forbidden) |
| Risk asset link | `asset_id` on risk create/update/read | `risk.manage` / `risk.read` |
| Vendors | `GET/POST /api/v1/vendors?organization_id=...`, `GET/PATCH /api/v1/vendors/{vendor_id}`, `GET/POST /api/v1/vendors/{vendor_id}/assessments` (with `organization_id`) | `vendor.read` / `vendor.manage` |
| Notifications | `GET /api/v1/notifications` (`organization_id` or `X-Organization-ID`), `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all` | own membership notifications |
| Approvals | `POST /api/v1/approvals`, `GET /api/v1/approvals`, `POST /api/v1/approvals/{id}/decision` | request: active member; queue/decision: `approval.decide`; self-decision forbidden |
| Reporting | `GET .../reports/dashboard/export.pdf`, `GET/POST/PATCH/DELETE .../reports/schedules` | `report.read` + `report.export` for PDF; `report.schedule` for schedules |
| AI drafts | `POST /api/v1/ai/drafts?organization_id=...` with `{"prompt": "..."}` | `ai.use`; returns `503 ai_disabled` while `AI_ENABLED=false`, stores draft with citations only |
| Quarantine | `GET .../quarantine` (query: `status` = `quarantined`, `purged` or `all`; `limit`; `offset`), `POST .../quarantine/{quarantine_id}/purge` | read: `quarantine.read` (Admin, Auditor); purge: `quarantine.manage` (Admin) |

Reliability and safety notes:

- Auth rate limiting applies to `/api/v1/auth/login`, `/invitation-login`, `/callback`,
  `/session` and `/logout`; HTTP 429 includes a `Retry-After` header and standard error envelope.
- Evidence and document uploads are scanned before storage. Infected files return HTTP 422
  (`malware_detected`) and are recorded in the tenant quarantine register and isolated storage
  prefix, not as evidence/document versions; scanner failures return HTTP 503
  (`malware_scanner_unavailable`) and store nothing.
- Quarantine list responses return metadata only and never expose storage keys or file bytes.
  Purging deletes the stored blob, keeps the register row as `purged`, writes
  `quarantine.purged` and returns HTTP 409 on a repeated purge. `upload.quarantined` and
  `quarantine.purged` are tenant audit actions.
- Approval, asset, vendor, AI draft and report schedule mutations write tenant audit events.
- The dashboard PDF uses a stdlib PDF writer with no new runtime dependency; scheduled exports
  are generated by the operator CLI, not by an API worker.

### Integration Hub (`/api/v1/integrations`)

All routes require the `organization_id` query parameter and `integration.read`, except the
public OAuth callback. Mutations, tests and syncs require `integration.manage`. Responses never
include stored credentials.

| Endpoint | Purpose |
| --- | --- |
| `GET /integrations/catalog` | Connector catalog with auth type, scopes, config/credential fields and implementation mode (`rest` or `simulated`). `generic-rest` credential fields include `oauth_authorization_url` for the interactive flow. |
| `GET /integrations` | List tenant integrations with `search`, `status`, `category`, `limit`, `offset`. Each item includes `oauth_authorized` and `oauth_authorized_at`. |
| `POST /integrations` | Create an integration. Credentials are write-only and encrypted with AES-256-GCM; requests that include credentials require `INTEGRATION_ENCRYPTION_KEY` or an `INTEGRATION_ENCRYPTION_KEYS` keyring with a valid active key. Optional `sync_interval_minutes` (5–10080) sets a schedule returned with `next_sync_at`. |
| `GET /integrations/{integration_id}` | Read one integration, including last test/sync status, `sync_interval_minutes`, `next_sync_at`, `oauth_authorized` and `oauth_authorized_at`. Internal OAuth token fields never appear in `configured_credential_fields`. |
| `PATCH /integrations/{integration_id}` | Update name, description, status, non-secret config, sync schedule or rotate/clear credentials. Changing `config.base_url` clears stored credentials unless new credentials are sent in the same request. Changing credentials or clearing credentials also resets OAuth authorization; reconnect afterwards. |
| `POST /integrations/{integration_id}/oauth/authorize` | Requires `integration.manage`. Start the interactive authorization-code flow for `generic-rest`; requires stored `oauth_client_id`, `oauth_client_secret`, `oauth_token_url` and `oauth_authorization_url`, with authorization/token hosts allowlisted and public. Returns `{authorization_url, expires_at}` (PKCE S256, `response_type=code`, optional scope) and sets an HttpOnly SameSite=Lax single-use transaction cookie scoped to the OAuth path. |
| `GET /integrations/oauth/callback` | Public browser callback (no `organization_id`; rate-limited). Validates the single-use hashed state, expiry and browser cookie, re-checks the initiating active user/membership and `integration.manage`, exchanges the code with PKCE, stores encrypted tokens and redirects to `{APP_PUBLIC_URL}/integrations?oauth=success|error&reason=...`. Failure redirects use safe reasons: `access_denied`, `invalid_state`, `expired_state`, `exchange_failed`, `permission_denied`, `provider_error`, `configuration_error`. Access tokens, refresh tokens and client secrets never appear in redirect URLs, API responses or logs; the provider's one-time code arrives on the callback URL and the app redirect does not include it. |
| `POST /integrations/{integration_id}/test` | Run a connection test. Simulated connectors return `outcome=simulated`, `verified=false` without network calls. For an authorization-code integration, refreshes and persists an expiring token before the request. |
| `POST /integrations/{integration_id}/syncs` | Run a manual sync and persist a `live` or `simulated` sync run. Inactive integrations return 409. Refreshes and persists an expiring OAuth token before the request. |
| `GET /integrations/{integration_id}/syncs` | List sync history newest first. |

The live `generic-rest` connector returns HTTP 422 `integration_blocked` when the target host is
not in `INTEGRATION_ALLOWED_HOSTS` or resolves to a non-public address. Credentials support one of
bearer token, API key, basic auth, OAuth2 client credentials (`oauth_client_id`,
`oauth_client_secret`, `oauth_token_url`, optional `oauth_scope`) or OAuth2 authorization code
(the same fields plus `oauth_authorization_url`); authorization, token and resource endpoints must
all be allowlisted https hosts that resolve to public addresses. Authorization-code tokens are
stored encrypted under internal keys excluded from API input and `configured_credential_fields`.
The flow uses PKCE S256, a hashed single-use state with `INTEGRATION_OAUTH_STATE_TTL_SECONDS`
(default 600, range 60–1800), a browser-bound HttpOnly transaction cookie, and the redirect URI
`{APP_PUBLIC_URL}/api/v1/integrations/oauth/callback`. Testing or syncing before consent returns
HTTP 409 `integration_oauth_required`; a failed refresh returns HTTP 502
`integration_oauth_refresh_failed`. Starting the flow without the required OAuth fields returns
HTTP 409 `integration_oauth_not_configured`; other connectors return HTTP 409
`integration_oauth_not_supported`. Limits: only `generic-rest` supports the flow; there is no OAuth
discovery, dynamic client registration, token revocation, token introspection, per-user delegated
consent or interactive flow for simulated connectors. Syncs follow `Link: rel="next"` headers or JSON
`@odata.nextLink`/`nextLink`/`next` links on allowlisted public hosts, bounded by
`INTEGRATION_MAX_PAGES` and `INTEGRATION_MAX_RECORDS`; pages wait `INTEGRATION_RATE_LIMIT_PER_MINUTE`
and one HTTP 429 retry waits at most `INTEGRATION_MAX_RETRY_AFTER_SECONDS`. The sync `summary`
reports `record_count`, `pages_fetched`, `truncated`, `normalization_version`, `normalized_count`,
`normalized_fields` and `entity_type` in addition to response metadata; raw records and secrets
are not stored.

### Privacy Operations (`/api/v1/privacy`)

All routes require the `organization_id` query parameter and `privacy.read`. Mutations require
`privacy.manage`. Records are tenant-scoped and mutations write audit events (`privacy.*`).

| Endpoint | Purpose |
| --- | --- |
| `GET /privacy/processing-activities` | List RoPA records with `search`, `status`, `lawful_basis`, `limit`, `offset`. Each item includes owner reference and `dpia_count`. |
| `POST /privacy/processing-activities` | Create a processing activity. `vendor_id` must reference a vendor in the same tenant; `owner_membership_id` must be an active member. Duplicate codes return 409. |
| `GET/PATCH /privacy/processing-activities/{activity_id}` | Read or update a processing activity. |
| `GET /privacy/dpias` | List DPIAs, optionally filtered by `activity_id` and `status`. |
| `POST /privacy/dpias` | Create a DPIA linked to a processing activity. `approved` or `rejected` require a DPO opinion (422 otherwise). |
| `GET/PATCH /privacy/dpias/{dpia_id}` | Read or update a DPIA. |
| `GET /privacy/data-subject-requests` | List DSRs, optionally filtered by `status` and `request_type`. `overdue` is computed for open requests past `due_at`. |
| `POST /privacy/data-subject-requests` | Create a DSR. Optional `due_days` (7–90, default 30) sets `due_at = received_at + due_days`. Duplicate codes return 409. |
| `GET/PATCH /privacy/data-subject-requests/{dsr_id}` | Read or update status, identity verification or resolution summary. Closed statuses set `completed_at` and clear it when reopened. Completing a request requires a resolution summary (422 otherwise). |
| `GET/POST /privacy/breaches`, `GET/PATCH /privacy/breaches/{breach_id}` | Breach register with status (`identified`, `assessing`, `notified`, `closed`), notification tracking fields and owner. |
| `GET/POST /privacy/transfers`, `GET/PATCH /privacy/transfers/{transfer_id}` | International transfer register with mechanism (`adequacy`, `scc`, `bcr`, `derogation`, `other`), TIA summary, safeguard reference and status. |
| `GET/POST /privacy/consents`, `GET/PATCH /privacy/consents/{consent_id}` | Consent and legitimate-interest register with status (`active`, `withdrawn`, `expired`), dates and optional processing activity link. |

### Automation Engine (`/api/v1/automations`)

All routes require the `organization_id` query parameter and `automation.read`. Workflow creation
and updates, manual runs and retries require `automation.manage`. Workflows, runs and run steps are
tenant-scoped with forced RLS; mutations and every run write audit events (`automation.*`).

| Endpoint | Purpose |
| --- | --- |
| `GET /automations/templates` | List built-in workflow templates with trigger type, ordered steps and whether an optional integration scope is allowed. |
| `GET /automations/workflows` | List workflows with `search`, `status`, `trigger_type`, `limit`, `offset`. Each item includes recipient, integration name, run count and last run summary. |
| `POST /automations/workflows` | Create a workflow from a template (`template_key`, unique `name`, optional `integration_id` for sync triggers, optional active `recipient_membership_id`). Unknown templates return 422 `unknown_template`; duplicate names return 409. |
| `GET/PATCH /automations/workflows/{workflow_id}` | Read or update name, status (`active` / `inactive`), integration scope, recipient or schedule. Trigger type is fixed after creation. |
| `POST /automations/workflows/{workflow_id}/runs` | Execute an active workflow manually and return the logged run with steps. Inactive workflows return 409 `workflow_inactive`. A failed step still returns the run with status `failed`. |
| `GET /automations/runs` | List runs newest first with `workflow_id`, `status`, `limit`, `offset`. Each item includes its steps, safe trigger snapshot and triggerer reference. |
| `GET /automations/runs/{run_id}` | Read one run with its step log. |
| `POST /automations/runs/{run_id}/retry` | Retry a failed run as a new attempt with `trigger=retry` and `retried_from_run_id`. Non-failed runs return 409 `run_not_retryable`; inactive workflows return 409 `workflow_inactive`. |

Completing or failing an Integration Hub sync automatically triggers matching active workflows for
the same tenant: trigger type `integration_sync_completed` or `integration_sync_failed`, with an
empty or matching `integration_id`. Triggered runs use `trigger=integration_sync` and store a
safe snapshot (integration id and name, sync run id, sync status, record count, error message).
Workflow trigger failures never fail the committed sync response.

### Follow-up endpoints (head `0036_audit_approval_links`)

All routes use the normal tenant context and permission checks. Tenant-scoped paths use
`/api/v1/organizations/{organization_id}` unless noted.

| Area | Endpoint | Permission / notes |
| --- | --- | --- |
| Interactive OAuth (Generic REST) | `POST /api/v1/integrations/{integration_id}/oauth/authorize?organization_id=...`, `GET /api/v1/integrations/oauth/callback` | Start needs `integration.manage`; callback is public, rate-limited and browser-cookie/state bound. See the Integration Hub section for flow, reasons and limits. |
| Evidence links | `GET/POST .../evidence/{evidence_id}/links`, `DELETE .../evidence/{evidence_id}/links/{link_id}` | read `evidence.read`; add/delete `evidence.manage`. Body: `entity_type` (`risk`, `vendor`, `processing_activity`, `audit`, `control`, `requirement`) and `entity_id`. Duplicate target 409; unknown/cross-tenant target 422 (framework requirements are shared catalog rows and must exist). Responses never expose storage keys. |
| Audit plan approval | `POST .../audits/{audit_id}/approval` | `audit_program.manage`. Body: `decision` (`approved`/`rejected`) and optional `note` (required for rejection). Planned, pending audits only; the lead auditor cannot decide their own plan (403 `self_approval_forbidden`); repeat decisions return 409; starting before approval returns 409 `audit_approval_required`. Plan edits on a planned audit or `PATCH .../audits/{audit_id}` with `resubmit_plan=true` on a rejected plan reset approval to pending. Audit responses add `approval_status`, `approval_note`, `approved_by` and `approved_at`. |
| Remediation SLA | `GET /api/v1/remediation/escalations?organization_id=...` (`status`, `source_type`), `POST /api/v1/remediation/escalations/scan?organization_id=...` (optional `as_of` date), `PATCH /api/v1/remediation/escalations/{id}?organization_id=...` (`status`: `open`, `notified`, `resolved`) | read `remediation.read`; scan/update `remediation.manage`. Scans overdue actions, DSRs, DPIA/processing-activity reviews and vendor reviews; one escalation per source and due date. |
| Durable jobs | `GET /api/v1/jobs?organization_id=...` (`status`, `job_type`, `limit`, `offset`) | `automation.read`. Read-only queue view; job types `integration_sync` and `automation_workflow`, statuses `queued`, `running`, `completed`, `failed`. Worker CLI writes and processes jobs. |
| Framework versions | `GET/POST .../framework-versions` (`framework_id`, `status`), `PATCH .../framework-versions/{version_id}` | read `framework.read`; write `framework.manage`. Labels (`draft`, `active`, `retired`), effective dates and change summary; duplicate label 409. |
| Cross-framework mappings | `GET/POST .../cross-framework-mappings`, `PATCH .../cross-framework-mappings/{mapping_id}/review` | read `framework.read`; write/review `framework.manage`. Relationship `equivalent`, `partial` or `related`; starts `pending`; review is one-time (`approved`/`rejected`; rejection needs a note; second review 409). |
| AI governance | `GET/POST /api/v1/governance/ai-systems?organization_id=...`, `GET/PATCH /api/v1/governance/ai-systems/{system_id}` | read `governance.read`; write `governance.manage`. Tracks lifecycle, risk classification, screening outcome, oversight, owner and review date. |
| Regulatory updates | `GET/POST /api/v1/governance/regulatory-updates?organization_id=...`, `GET/PATCH /api/v1/governance/regulatory-updates/{update_id}` | read `governance.read`; write `governance.manage`. Manual register of regulator, jurisdiction, dates, impact level, status and optional framework/owner link. |
| Global search | `GET /api/v1/search?organization_id=...&q=...&limit=...` | Active member; `q` 2–100 characters, `limit` 1–20 (default 5). Returns only groups the caller may read (controls, risks, evidence, documents, audits, actions, assets, vendors, integrations, privacy, automations). |
| Import/export | `POST /api/v1/imports/controls`, `POST /api/v1/imports/risks` with `{csv_text, dry_run}`; `GET /api/v1/imports/controls/template.xlsx`, `.../risks/template.xlsx`, `.../controls/export.xlsx`, `.../risks/export.xlsx` | import requires `control.manage` / `risk.manage` (`dry_run` defaults true; max 256 KiB and 500 rows); templates/exports require `control.read` / `risk.read`. |

Automation scheduled workflows use `trigger_type=scheduled` on create with
`schedule_interval_minutes` (5–10080); only scheduled workflows accept a schedule interval.
The worker enqueues due Integration Hub syncs and scheduled workflows into `job_queue`.

## 10. Versioning and changes

- Business endpoints remain under `/api/v1` until a deliberate version change.
- Add typed Pydantic request and response models for every endpoint.
- Validate sort fields against allowlists and bound pagination limits.
- Keep business logic in services, not route handlers.
- Update OpenAPI-facing frontend types when response contracts change.
- Breaking changes require a new API version or a documented migration plan.
