# GRC Nexus — Threat Model (Phase 0 and Phase 1 Baseline)

**Status:** Baseline for the Phase 0 foundation and Phase 1 backend tenant foundation with OIDC
login, server-managed sessions and user invitations  
**Date:** 2026-12-25  
**Scope:** Local development and synthetic tests only

This document is a working baseline, not a complete security review. The
[Security Model](SECURITY_MODEL.md) remains authoritative. Later phases must update this
document when they add records, uploads, exports and integrations.

## 1. Current system

```text
Browser
  |
  v
nginx (web container, port 8080) ---- /api/v1/* ----> FastAPI (API container, port 8000)
  |                                                        |
  +---- static React files                                 +---- PostgreSQL 17 (RLS/session tables)
                                                           +---- JSON logs on stdout
                                                           +---- OIDC identity provider (HTTPS)
                                                           +---- SMTP relay (Mailpit locally, operator SMTP elsewhere)
```

Phase 1 adds tenant tables: `organizations`, `users`, `organization_memberships`, `roles`,
`permissions`, `role_permissions`, `membership_roles`, `organization_invitations` and
`audit_events`. It also adds `oidc_login_transactions` and `user_sessions` for OIDC authorization
code flow with PKCE and server-managed sessions. Invitation acceptance provisions users and
memberships, so the runtime role has `INSERT` on `users` and `organization_memberships` in
addition to the existing least-privilege grants. The API runtime uses a limited non-owner
application role and refuses to
start if its role is a superuser, bypasses RLS or owns tenant or authentication tables. A separate
one-shot setup service uses the owner URL for migrations, local role bootstrap and synthetic
seeding; the API service does not receive that URL. OIDC verification uses a configured external
provider. Invitation emails are sent to an operator-configured SMTP relay; local Compose captures
them in Mailpit. No evidence file or other external integration exists yet.

## 2. Assets

- Source code, dependency lockfiles, container definitions and CI configuration.
- Environment configuration and any future credentials.
- The API process, its database connection and its logs.
- The PostgreSQL test and local demo databases.
- Tenant organizations, memberships, roles, permissions, invitations and audit events
  (synthetic in this build).
- OIDC client credentials, optional SMTP credentials, login transactions, session tokens, CSRF
  tokens and invitation tokens (only hashes are stored server-side).
- Future assets: real identities, evidence files, exports, AI context and production audit
  records.

## 3. Trust boundaries

1. Browser to web container: untrusted input. The browser is not a security boundary.
2. Web container to API container: nginx forwards `/api/v1/*` only. The API still validates every
   request.
3. API to PostgreSQL: the API uses a limited application role. Tenant-owned tables have forced
   RLS. The owner/admin connection is not available to the API service.
4. Local development identity seam: `X-Dev-User` is accepted only with `AUTH_MODE=dev` in
   `local` or `test`. It is not a production authentication mechanism.
5. API to OIDC identity provider: discovery, JWKS and token endpoints are operator-configured and
   validated. ID tokens are untrusted input until signature and claim validation succeeds.
6. API to SMTP relay: configured SMTP host, optional credentials and TLS. The relay receives the
   invited email address and the single-use acceptance link. Local Compose uses Mailpit.
7. Developer workstation to repository: only synthetic local configuration belongs here.
8. CI to package registries and GitHub Actions: supply-chain trust boundary.

## 4. Phase 0 threats and controls

| Threat | Control | Verification |
| --- | --- | --- |
| Real secrets committed to the repository | `.env` is ignored. `.env.example` holds local demo placeholders only. CI runs a secret scan. | `.gitignore`, gitleaks CI job |
| Secrets or sensitive values in logs | Logs use allowlisted fields. Request bodies, headers, tokens and database URLs are not logged. Unhandled errors log file, line and function names only, without exception messages or source lines. | `test_logging.py`, `test_errors.py` |
| Log injection through request IDs | Incoming `X-Request-ID` values must match a short safe pattern. Other values are replaced with a generated ID. | `test_middleware.py` |
| Internal details in API errors | One error envelope. Validation details keep only field location, type and message. Unexpected errors return a generic message. | `test_errors.py` |
| Permissive cross-origin access | CORS uses an explicit origin list. Wildcards are rejected by configuration validation. | `test_config.py`, `test_middleware.py` |
| Development authentication in a non-local deployment | `AUTH_MODE=dev` is rejected outside `local` and `test`. OIDC mode fails closed with HTTP 503. | `test_config.py`, `test_auth.py` |
| Local demo database credentials used as a deployed configuration | `staging` and `production` reject the built-in local demo database URLs. | `test_config.py` |
| Unnecessary data exposure from health and documentation endpoints | Health returns only status, service name, version and database state. Documentation can be disabled with `API_DOCS_ENABLED=false`. Missing routes return the standard envelope. | `test_health.py`, `test_errors.py` |
| Stale security headers or transport downgrade | API responses include baseline security headers. HSTS is added only in staging and production. The web container sets a strict Content Security Policy for static files. | `test_middleware.py`, `nginx.conf` |
| Vulnerable dependencies or exposed secrets in CI | Lockfiles are committed. CI uses pinned action commits, Python and Node dependency audits, Bandit, Ruff security rules and a Gitleaks scan. | `.github/workflows/ci.yml` |
| Container runs with unnecessary privileges | The API image runs as a non-root user. The web image uses a production build with no Node runtime. | `apps/api/Dockerfile`, `apps/web/Dockerfile` |

## 5. Phase 1 threats and controls

| Threat | Control | Verification |
| --- | --- | --- |
| Cross-tenant read or write through API routes | Tenant context comes from an active membership. Path organization IDs are checked before tenant-local settings are applied. Services check permissions and RLS filters every query. | `test_phase1_api.py` |
| Cross-tenant data access at the database layer | RLS is enabled and forced on all tenant-owned tables. Policies use transaction-local `app.tenant_id` and `app.user_id` settings. User organization-list policies apply only when no tenant is set, so a multi-organization user sees only the active tenant inside tenant routes. Pooled connections reset settings at transaction end and tests force one pooled connection. | `test_tenant_isolation.py`, `test_migrations.py` |
| API runs as table owner or bypasses RLS | Local bootstrap creates a non-superuser, `NOBYPASSRLS` application role and revokes stale privileges before granting only required table rights. Compose puts the owner URL only in the one-shot setup service. The API checks its runtime role at startup and refuses superuser, RLS-bypass and table-owner roles. Configuration rejects the same database role for app and admin URLs. | `db_bootstrap.py`, `test_db_bootstrap.py`, `test_runtime_role.py`, `test_config.py`, Compose smoke |
| Cross-tenant record linking through IDs | Composite foreign keys include `tenant_id`. Cross-tenant role links and cross-tenant audit actors are rejected. | `test_tenant_isolation.py` |
| Missing or suspended membership used as tenant access | Queries require an active membership. Suspended members lose access. | `test_phase1_api.py` |
| Direct object reference to another tenant's ID | Path access returns HTTP 403 without revealing whether the organization exists. Role IDs from another tenant fail validation. | `test_phase1_api.py` |
| Privilege escalation through role creation, edit or assignment | Callers need `role.manage`. Callers can grant only permissions they possess. Callers cannot modify roles, change memberships or affect current roles that hold permissions they lack. | `test_phase1_api.py` |
| Privilege escalation through invitations | Creating, resending or revoking invitations needs `user.manage`. Inviting a role requires all permissions of that role. Role IDs outside the tenant are rejected. Duplicate pending invitations and existing members return conflict. | `test_invitations.py` |
| Invitation token theft, replay or long-lived links | Invitation tokens are 256-bit random values. Only their SHA-256 hash is stored. Create and resend only enqueue email; the background worker generates the raw token at delivery time and sends it only in the emailed acceptance link. The outbox row stores no raw token. Create, resend, list, revoke and audit API responses never return the raw token, and the administration screen does not receive or display it. Tokens are single-use, expire after `INVITATION_TOKEN_TTL_SECONDS` (default 7 days), and are rotated on resend or invalidated on revoke. The acceptance link puts the token in the URL fragment, which browsers do not send to the web server, and clears the fragment on load. Invitation login accepts the token in a JSON body, not an OIDC URL. Invalid or expired tokens are rejected before the provider redirect. | `test_invitations.py`, `test_email.py`, `test_oidc_auth.py`, `test_migrations.py`, `AcceptInvitationPage.test.tsx` |
| Invitation acceptance by the wrong account or unverified email | Acceptance requires a pending unexpired invitation and an ID token with `email_verified=true` whose normalized email matches the invitation. The locked lookup rechecks the token hash so a rotated token cannot be replayed. Existing subject/email conflicts fail closed without rolling back login transaction consumption. Unknown users cannot log in without a valid invitation token. | `test_oidc_auth.py`, `test_oidc.py` |
| Invitation lifecycle not attributable or stale pending rows | Creation, resend, acceptance, revocation and observed expiry record tenant audit events with safe metadata. Observed expiry is attributed to the inviting membership, not the viewer. Pending expiry is enforced at list, resend, revoke and invitation-login start and callback. | `test_invitations.py`, `test_oidc_auth.py` |
| Suspending self or locking out administration | A user cannot suspend their own membership or change their own role assignments. A user cannot change permissions of a role assigned to their own membership. Membership status changes and role assignments require the caller to possess all current permissions of the target membership. | `test_phase1_api.py` |
| Audit-log tampering | `audit_events` is append-only for the application role (`SELECT`, `INSERT` only). RLS scopes reads and inserts by tenant and current user. A composite foreign key checks that the actor user and actor membership match. | `test_tenant_isolation.py`, `test_runtime_role.py`, CI integration job |
| Sensitive values in audit events | Audit metadata uses allowlisted keys and simple values. Errors are not stored. | `test_audit.py`, service calls |
| Seed data drift goes unnoticed | The Phase 1 seed checksum covers organizations, users, default roles and memberships. Unknown seed manifests are rejected. | `test_seed_manifest.py`, `test_seed.py` |
| Unauthenticated access with default settings | `AUTH_MODE=disabled` rejects protected requests. `AUTH_MODE=oidc` requires complete configuration and fails closed on invalid state, token validation or provider failures (401/503). | `test_auth.py`, `test_config.py`, `test_oidc.py`, `test_oidc_auth.py` |
| OIDC code interception, login CSRF or session fixation | Authorization code flow uses PKCE S256, random state and nonce, single-use expiring DB transactions bound to an HttpOnly cookie, and a new opaque session token after callback. Redirect paths are validated as relative paths. | `test_oidc.py`, `test_oidc_auth.py`, `test_config.py` |
| Forged or replayed ID tokens | Signature verification uses JWKS with `kid` refresh and asymmetric algorithm allowlist. Issuer, audience/`azp`, expiry, issued-at time, nonce and subject are validated. Unknown or disabled users cannot log in. | `test_oidc.py`, `test_oidc_auth.py` |
| Session theft, token leakage or CSRF | Only a SHA-256 hash of the session token is stored. Cookies are HttpOnly, SameSite=Lax and Secure in staging/production. Browser storage does not get access tokens. Unsafe cookie-authenticated requests require `X-CSRF-Token`. | `test_oidc_auth.py`, `test_config.py` |
| Stale sessions after timeout, logout or deactivation | Idle and absolute timeouts, logout and user deactivation revoke sessions in PostgreSQL. Revoked, expired or tampered cookies return HTTP 401. | `test_oidc_auth.py` |
| Authentication audit tampering or data leakage | Authentication events are append-only platform events with `tenant_id=NULL`. RLS restricts app-role platform inserts to `auth.login_succeeded`, `auth.login_failed` and `auth.logout`, and tenant audit reads cannot see them. Metadata stores only method or short reason codes. Invitation acceptance and expiry use tenant audit events bound to valid tenant actor memberships. | `test_oidc_auth.py`, `test_migrations.py` |
| Invitation email delivery failure or spoofed link | Create and resend enqueue a tenant-scoped outbox row and return without waiting for SMTP. The API background worker claims rows with leases and row locks, builds the link from validated `APP_PUBLIC_URL`, and sends it over the configured SMTP relay to the normalized invited address. Outside local/test, `APP_PUBLIC_URL` must be HTTPS and SMTP must use STARTTLS or SSL. Temporary SMTP failures are retried with exponential backoff up to a configured limit; permanent rejections stop retrying. A revoked, expired or inactive invitation cancels pending delivery. RLS restricts outbox rows to their tenant and the explicit worker setting. The outbox stores no raw token. Create and resend requests are rate limited per normalized recipient address across organizations, with a resend cooldown; blocked requests return HTTP 429 with `Retry-After` without rotating the token or enqueueing email. The limiter stores only a SHA-256 recipient hash. The invitation list shows each email delivery state and a safe next-step hint for failures without exposing SMTP response text or a copyable link. Email send, retry, failure and cancellation events are recorded in the tenant audit log with safe codes and counted in durable aggregate metrics at `/api/v1/health/metrics`. The aggregate table is updated in the same transaction, contains no tenant, recipient or token data, and survives process restarts. Audit events and metrics contain no raw tokens or SMTP response text. Outbound emails carry organization and invitation correlation headers for bounce reporting. | `test_invitations.py`, `test_email.py`, `test_config.py`, `test_migrations.py`, `InvitationsPage.test.tsx` |
| Forged, duplicated or cross-tenant bounce reports | The bounce webhook is disabled with HTTP 404 unless a bounce secret is configured. It accepts a constant-time `X-Bounce-Secret` check or an HMAC-SHA256 `X-Bounce-Signature` over `"<timestamp>.<raw body>"` with timestamp tolerance and a signing secret of at least 32 characters. The tenant is resolved from the payload organization ID under RLS, and the invitation must exist in that tenant with a matching normalized recipient. Optional `event_id` is unique per tenant; duplicate events return the existing report and conflicting details return HTTP 409. Reason codes are normalized and allowlisted. Hard bounces upsert a suppressed address; soft bounces increment the count and never downgrade a hard bounce. Suppressed addresses block invitation create and resend with HTTP 409 before quota use, token rotation, enqueue or audit, and the worker cancels queued email to a suppressed address before rotating the token or sending. The webhook is exempt from session CSRF but not from authentication. Bounce audit metadata stores no recipient email, token, body or SMTP text, stored bounce reports contain no recipient email or payload, and accepted new reports increment the durable `bounced_total` metric. Automatic DSN ingestion polls a configured IMAP mailbox with read-only PEEK fetches, maps delivery status codes to safe reason codes, correlates organization/invitation headers or recipient, and deduplicates the same way as the webhook; parsed DSN content is not stored. The failed address list requires `user.read` and is tenant-scoped by RLS. Suppression is organization-scoped. Clearing a suppression requires `user.manage`, is tenant-scoped by RLS, keeps the bounce record, stores clear time and clearing member, and writes `invitation.email_suppression_cleared` without the recipient email. | `test_invitations.py`, `test_email_automation.py`, `test_bounce_dsn.py`, `test_oidc_auth.py`, `test_health.py`, `test_config.py`, `test_migrations.py`, `FailedAddressesPage.test.tsx` |
| Self-approved or premature corrective action closure | Action closure requires `pending_approval` with 100% progress, is locked against edits, and is decided only through the closure-approval endpoint by a holder of `action.approve` who is not the requester (HTTP 403 otherwise). Direct `PATCH` to `completed` returns HTTP 409; rejection needs a note and returns the action to `in_progress`. Every decision writes `action.closure_decided` with the action code, decision and note presence. | `test_audits.py`, `test_migrations.py`, `ActionsPage.test.tsx` |
| Unsafe demo seeding in deployed environments | Seeding refuses to run outside `local` and `test`. Role bootstrap is a local setup tool, not a deployed convenience. | `test_seed_cli.py`, `seed.py` |
| Email flood, stale expiry links and unbounded email data | Recipient rate limits and resend cooldown limit volume. The worker sends at most one reminder per pending unsent invitation that expires inside the reminder lead window, rotating the token hash without extending expiry. Retention cleanup removes old unsuppressed failed addresses, bounce reports, rate-limit rows and terminal reminders while keeping active suppressions and aggregate metrics. Metrics expose alerts for high bounce rate and repeated failures, and the worker logs stuck jobs. | `test_email_reminder.py`, `test_email_automation.py`, `test_health.py` |
| Unauthorized or premature finding closure, cross-tenant audit links or action tampering | Audit plans, scope links, tests and finding changes require `audit_program.manage`; closure and reopening require `finding.close`, a closure note and no open corrective actions, and finding rows are locked during closure and finding-linked action creation. Adding an action to a finding requires both `action.manage` and `audit_program.manage`. Action owners can change only status/progress, comments and evidence on their own actions; action details require `audit_program.manage`. All audit, finding, action, evidence and membership references use tenant-scoped RLS and composite foreign keys, so cross-tenant IDs fail with HTTP 404 or 422. Evidence options expose only minimal evidence references (never file bytes or storage keys) and return all tenant evidence only to callers with `evidence.read`; other callers see only evidence they own. Action evidence linking and audit-test evidence references apply the same rule. Lifecycle changes are recorded as tenant audit events with safe metadata that excludes finding descriptions, closure notes, comments, objectives and procedures. | `test_audits.py`, `test_migrations.py`, `AuditsPage.test.tsx`, `ActionsPage.test.tsx` |
| Cross-tenant or over-privileged reporting, wrong KPI counts and CSV formula injection | Dashboard metrics, drill-downs, metric definitions and CSV exports require `report.read` in the active tenant context; exports also require `report.export` and apply the same RLS tenant scope as the UI. `report.read` is an explicit privileged read-only permission for cross-domain report data, granted only to Administrator and Auditor by default; recent audit activity additionally needs `audit.read`. Drill-down categories and filters are server-side allowlists; invalid values return HTTP 422 and path organization IDs from another tenant return HTTP 403. KPIs are calculated from persisted rows only, Unknown and Not Assessed controls are never counted as compliant, empty denominators return `null` rates, and empty tenants return zero counts and empty lists. Overdue risk treatment drill-down returns one row per overdue treatment, matching the KPI count. CSV exports neutralize formula prefixes (`=`, `+`, `-`, `@`) even after leading whitespace or tab/CR/LF control characters, use attachment disposition with a `-synthetic-demo.csv` filename, require revalidation (`Cache-Control: private, no-store`), send `X-Data-Classification: synthetic-demo`, and record a `report.exported` audit event with report name and row count only. Dashboard PDF exports and scheduled report definitions are also tenant-scoped; schedules require `report.schedule`, and the operator CLI runs due schedules with the creator's current active membership and real role permissions. | `test_reporting.py`, `test_reporting_service.py`, `test_migrations.py`, `ReportsPage.test.tsx`, `MyWorkPage.test.tsx` |
| Upload of active or hostile files | Evidence and document version uploads are permission-gated and tenant-scoped by RLS. Content types are allowlisted; size is limited; PDF/PNG/JPEG signatures, UTF-8 text and JSON syntax are validated. Filenames are metadata only and storage keys are server-generated (local rooted path with atomic writes and restrictive permissions, or private S3-compatible bucket with SigV4 and no public URLs). Downloads require `evidence.read` or `document.read`, are audited, and use attachment disposition with `no-store` and `nosniff`. Existing versions are immutable; uploads create a new version. Document approvals apply only to the latest pending version and require `document.approve`; rejection requires a note. Uploads pass the configured malware scanner before storage: the local/test `noop` scanner records `not_scanned`, ClamAV records `clean`, and unscannable files (503) store nothing. Infected files (422) never become versions: bytes are isolated under `quarantine/{tenant_id}/{id}` with a tenant-scoped `quarantined_uploads` row and `upload.quarantined` audit event. Quarantine metadata is readable with `quarantine.read` and purged (blob deleted, row retained as `purged`) with `quarantine.manage`; there is no download endpoint and list responses omit storage keys. Audit metadata excludes file bytes, names, storage keys and change summaries. See [ADR-008](decisions/ADR-008-upload-quarantine-flow.md); retention automation is deferred. | `test_evidence.py`, `test_documents.py`, `test_storage.py`, `EvidencePage.test.tsx`, `DocumentsPage.test.tsx` |

## 6. Deferred threats

The following threats are not controlled yet. Their required controls are defined in the Security
Model and must be verified in their phases:

- Complete frontend account lifecycle, such as profile management and identity-provider account
  takeover recovery.
- Invitation link exposure through email forwarding, mailbox compromise or browser history; short
  expiry, single use and revocation limit but do not remove this risk.
- Edge anomaly detection and WAF credential-stuffing monitoring beyond the shipped PostgreSQL-backed authentication rate limiter.
- Browser XSS in future UI that could act through a valid session cookie; the API cookie and CSRF
  controls reduce impact but do not replace frontend output encoding and CSP.
- Production hardening and usability review of the minimal tenant administration screens;
  the screens rely on API-side permission checks, React output encoding and the frontend CSP.
- Risk acceptance and control approval without permission; notification workflows beyond the
  implemented audit, finding, approval and action permissions. Audit plans need a separate
  approver with `audit_program.manage` before starting, and plan edits reset the decision.
- Quarantine retention/lifecycle automation, public object URLs, production object-storage IAM,
  bucket policy, encryption, quarantine backup and unsafe content handling beyond the current
  adapter controls.
- Audit-log tampering through owner/admin or database administrator access before events reach an
  independent store; production separation of duties and external log integrity follow the
  [ADR-009](decisions/ADR-009-independent-audit-log-store.md) design, which is not implemented.
- Export bypass and background job tenant mix-ups.
- Prompt injection and unauthorized retrieval in future AI features.
- SSRF in future URL-fetching integrations.

## 7. Assumptions and limitations

- The local profile uses synthetic demo data only. It is not approved for real company data.
- TLS termination is outside the local Compose profile. Deployed environments must terminate TLS
  before the application and keep databases and object storage on private networks.
- No security control in this document is a claim of certification, legal compliance or
  production readiness.
- The local development identity header is a synthetic testing seam, not an authentication
  product.
- Phase 7 implements a passing local disposable restore drill, security regression tests, dependency/secret scans, Trivy image scanning and SBOM generation. Production backup policy, a production-like restore rehearsal, production ClamAV operations, edge rate-limit/WAF tuning and the remaining gates must be completed before production use; see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## 8. Review triggers

Review this threat model before each roadmap phase, and when any of these changes occurs:

- A new data store, storage provider, identity provider or external integration.
- A new export, file download or upload path.
- A change to authentication, session handling or role permissions.
- A new deployment profile or network boundary.
