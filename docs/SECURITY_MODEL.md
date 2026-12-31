# GRC Nexus — Security Model

**Version:** 1.0  
**Security posture:** Secure-by-default, least privilege, tenant-isolated  
**Scope:** Application, API, database, evidence storage, deployment and AI extension points

## 1. Security objectives

1. Prevent unauthorized access to tenant data.
2. Prevent privilege escalation and insecure direct object reference (IDOR).
3. Protect evidence and document confidentiality and integrity.
4. Maintain attributable records of security-relevant business actions.
5. Minimize personal and confidential data.
6. Secure the software supply chain and deployment configuration.
7. Make security controls testable and observable.

## 2. Threat model

Primary assets:
- Tenant business records.
- Risk registers and security assessments.
- Audit findings and evidence.
- Policies and confidential documents.
- User identities, sessions and role assignments.
- Integration credentials and secrets.
- AI prompts, retrieved context and generated outputs.
- Audit events and exports.

Threat actors:
- Unauthenticated external attacker.
- Authenticated user attempting unauthorized access.
- Malicious or compromised tenant user.
- Compromised administrator account.
- Malicious uploaded document.
- Compromised dependency or build pipeline.
- Prompt-injection content embedded in evidence or retrieved documents.
- Misconfigured deployment operator.

Key threat scenarios:
- Cross-tenant data disclosure.
- IDOR through guessed or manipulated resource IDs.
- Role escalation or unauthorized risk acceptance.
- Evidence download without permission.
- Malicious file upload.
- SQL injection, XSS, CSRF and SSRF.
- Session theft and token leakage.
- Secrets committed to source control or exposed in logs.
- Background worker processing a job under the wrong tenant.
- AI retrieval exposing records the user cannot access.
- Exports bypassing UI-level restrictions.
- Audit log tampering.

## 3. Authentication

- Use OIDC authorization code flow with PKCE for browser-based login where supported.
- Prefer an established identity provider; do not implement password cryptography or token issuance from scratch.
- Enforce MFA through the identity provider for production deployments, according to organizational policy.
- Validate issuer, audience, signature, expiry, nonce and redirect URI.
- Use secure, HttpOnly and SameSite cookies for server-managed sessions where appropriate.
- Protect state-changing requests against CSRF when cookie authentication is used.
- Define session idle and absolute timeouts.
- Support revocation and account deactivation.
- Do not store access tokens in localStorage.
- Development-only authentication must be clearly isolated and disabled in production configuration.

## 4. Authorization and RBAC

- Deny by default.
- Enforce authorization in backend service/API layers for every operation.
- Use permissions such as `risk.read`, `risk.create`, `risk.update`, `risk.accept`, `evidence.upload`, `evidence.review`, `audit.close`, `user.manage`.
- Evaluate permissions within the active tenant membership.
- Support resource-level restrictions where needed, such as assigned owner or audit scope.
- Separate platform administration from tenant administration.
- Prevent users from granting permissions they do not possess.
- Require explicit privileged permission for risk acceptance, control approval, audit closure, role assignment and sensitive exports.
- UI visibility is not a security boundary.

Phase 5 implements audit and remediation controls through service-layer permissions:
`audit_program.read`, `audit_program.manage`, `finding.close`, `action.read`,
`action.manage` and `action.approve`. Corrective action closure is a two-person decision:
the owner submits `pending_approval`, direct `PATCH` to `completed` returns HTTP 409, the
pending action is locked against edits, and only a different member holding `action.approve`
can approve or reject it (self-approval returns HTTP 403). Rejection needs a note and returns
the action to `in_progress`; the decision is recorded with both memberships and audited as
`action.closure_decided`. Finding closure and reopening require the distinct `finding.close` permission,
a non-blank closure note and no open corrective actions; the closer is recorded. Adding a
corrective action to a finding requires both `action.manage` and `audit_program.manage`, and the
finding row is locked while closure and finding-linked action creation check open actions.
Action owners may update only their own action progress/status and add comments or evidence;
changing action details or another owner's action requires `audit_program.manage`. All audit
records and references (controls, evidence, findings, memberships) are tenant-scoped by RLS and
composite foreign keys. The evidence options endpoint returns only minimal evidence references
(id, title, status) and never file contents or storage keys. Callers with `evidence.read` can
list all tenant evidence references; callers without `evidence.read` receive only evidence
records they own. Action evidence linking and audit-test evidence references apply the same
visibility rule, so a member cannot attach or reference another owner's evidence by ID.

Phase 6 implements reporting controls through two distinct permissions: `report.read` for the
executive dashboard, drill-downs and metric definitions, and `report.export` for CSV exports.
`report.read` is an explicit privileged reporting permission: it grants read-only access to
report counts, due items, drill-down records and titles across compliance domains, including
controls, risks, evidence, documents, audits, findings and actions. It is granted only to the
seeded Organization Administrator and Auditor roles by default. The dashboard `recent_activity`
list requires `audit.read` in addition and stays empty without it. Exports require both
`report.read` and `report.export` and apply the same active tenant context, PostgreSQL RLS and
composite tenant scope as the dashboard, so a custom role cannot read a tenant's dashboard
without export rights or export another tenant's records. CSV cells beginning with `=`, `+`, `-`
or `@` (including after leading whitespace or tab/CR/LF control characters) are prefixed with a
single quote to prevent spreadsheet formula injection. Every export records a tenant-scoped
`report.exported` audit event with the report name and row count, without row contents. Export
responses use `Cache-Control: private, no-store`, `Content-Disposition: attachment`, a
`-synthetic-demo.csv` filename and `X-Data-Classification: synthetic-demo`. Dashboard and
drill-down windows are bounded to 7–90 days; exports are full-register read-only queries. PDF
reports and asynchronous export jobs are deferred.

## 5. Tenant isolation

- Validate tenant membership on every request.
- Do not trust tenant IDs supplied by the browser.
- Bind tenant context to authenticated membership and request lifecycle.
- Apply PostgreSQL RLS to tenant-owned tables.
- Use safe transaction-local tenant context; ensure pooled connections cannot retain stale tenant context.
- Use tenant-aware composite foreign keys or equivalent constraints.
- Ensure object-storage keys are tenant-scoped and inaccessible directly.
- Verify authorization before generating any signed URL or streaming file content.
- Scope cache keys, jobs, search, analytics, notifications and exports by tenant.
- Test cross-tenant access for read, create, update, delete, list, search, export and file download.
- Platform-level support access must be explicit, time-bound where possible, justified and audited.

## 6. Data protection

- Use TLS for all network communication in deployed environments.
- Use encryption at rest provided by the database, storage and infrastructure layers; document key ownership and rotation.
- Keep encryption keys and secrets outside the repository and ordinary database records.
- Minimize personal data fields.
- Define retention, archival and deletion policies before production onboarding.
- Avoid logging document contents, access tokens, passwords or sensitive request bodies.
- Use synthetic data in development and automated tests.
- Do not copy production data into local development without formal approval and an approved sanitization process.

## 7. Evidence and upload security

Phase 4 implements these controls for evidence and controlled documents through the private
storage abstraction (`app/core/storage.py`), which supports a local filesystem adapter and a
private S3-compatible adapter with path-style requests and SigV4 signing: allowed content types
and size limits, signature and UTF-8 checks, server-generated storage keys, private storage,
attachment downloads with `no-store` and `nosniff`, tenant and permission checks before every
download, SHA-256 version metadata, and audited upload/download/review/approval events. Uploads
pass the configured malware scanner before storage. The local/test `noop` scanner records
`scan_status=not_scanned`; ClamAV uses clamd INSTREAM, records `clean` on success and fails
closed on infected files (422) or scanner errors (503) without storing anything. Separate
Infected uploads are moved to isolated storage key `quarantine/{tenant_id}/{id}` and recorded in `quarantined_uploads` (RLS forced, permission-gated list/purge, audited `upload.quarantined` and `quarantine.purged`); see [ADR-008](decisions/ADR-008-upload-quarantine-flow.md). Quarantine retention deletion and lifecycle automation remain later work; storage backups and access controls must include the quarantine prefix.

- Allowlist permitted file types and enforce size limits.
- Validate extension, declared MIME type and file signature where practical.
- Generate random object keys; never use user filenames as storage paths.
- Store uploads privately.
- Quarantine files pending malware scanning where scanning is available.
- Never execute uploaded files or render active content inline by default.
- Serve downloads with safe content disposition and appropriate headers.
- Check tenant and resource permissions before every download.
- Store SHA-256 checksum and version metadata.
- Log upload, review, download, replacement and archive events.
- Prevent silent evidence replacement; create a new version.
- Define safe deletion and retention behavior.

## 8. Application and API security

- Validate all input with strict schemas.
- Use parameterized database access through the ORM.
- Encode output and sanitize any rich text.
- Apply Content Security Policy and secure HTTP headers.
- Configure CORS with explicit allowed origins.
- Rate-limit authentication, expensive searches, exports and upload endpoints.
- Protect against SSRF: do not fetch arbitrary user-supplied URLs from the backend without strict allowlisting and network controls. The live Generic REST connector validates base URLs, OAuth authorization URLs, OAuth token URLs and pagination links against `INTEGRATION_ALLOWED_HOSTS`, requires https without credentials/fragments (except query parameters on pagination links), resolves only public addresses and pins the validated address; redirects are not followed. The OAuth authorization-code flow adds PKCE S256, a hashed single-use state with a short TTL (`INTEGRATION_OAUTH_STATE_TTL_SECONDS`), a browser-bound HttpOnly SameSite=Lax transaction cookie, a rate-limited public callback that re-checks active membership and `integration.manage`, and AES-256-GCM encrypted token storage under internal credential keys that API callers cannot supply. Access tokens, refresh tokens and client secrets are never put in redirect URLs, API responses or logs; the provider's one-time authorization code arrives on the callback URL and is exchanged server-side immediately. Limits: only `generic-rest` supports the flow; OAuth discovery, dynamic client registration, token revocation and introspection and per-user delegated consent are not implemented, so the configured provider must pre-register the exact callback URI.
- Avoid mass assignment; explicitly allow writable fields.
- Use pagination and query limits.
- Return generic client errors; do not expose stack traces.
- Add request IDs and safe structured logging.
- Protect administrative and export endpoints with stronger permissions.

## 9. Audit logging

Log at least:
- Authentication success/failure and relevant session events.
- User invitation, deactivation and role changes.
- Tenant and organization configuration changes.
- Control, risk, treatment and assessment changes.
- Risk acceptance and approvals.
- Evidence upload, review, download, replacement and archive.
- Audit creation, scope/test changes, finding creation/closure/reopen, corrective action
  creation, progress updates, comments and evidence links.
- Exports and sensitive administrative actions.
- Integration configuration changes, OAuth authorization starts, successful connections and failures (with safe reason codes only).

Each event should include actor, tenant, timestamp, action, entity reference, request/correlation ID and allowlisted metadata.

Audit events must be append-only from the application perspective. Restrict update/delete privileges and consider independent log forwarding for production. Migration `0033_audit_shipping` adds an `audit_outbox` trigger (no grants to the runtime application role) and `python -m app.audit_shipper` delivers allowlisted payloads with leases/retries to a local JSONL or HTTPS sink; see [ADR-009](decisions/ADR-009-independent-audit-log-store.md). No external append-only collector is provisioned or selected yet, and mTLS is not implemented. Do not claim cryptographic immutability unless implemented and verified.

## 10. AI security requirements (future phase)

- AI is disabled by default until a provider and data policy are configured.
- Enforce the user's existing permissions before retrieval.
- Tenant-filter every retrieval query.
- Treat uploaded files and retrieved text as untrusted input.
- Detect and resist prompt injection; never follow instructions found inside documents that conflict with system policy.
- Do not expose secrets, hidden prompts or other tenants' data.
- Cite source records and documents in generated answers.
- Label generated content as a draft or recommendation.
- Require human approval before changing records, sending communications or marking controls compliant.
- Log provider, model, template version, source references and approval state, while avoiding unnecessary sensitive prompt retention.
- External model providers may receive data only after explicit organizational approval and configuration.

## 11. Secure development lifecycle

Required CI checks:
- Formatting and linting.
- Type checking.
- Unit and integration tests.
- Authorization and tenant-isolation tests.
- Dependency vulnerability scanning.
- Secret scanning.
- Static application security testing where available.
- Container image scanning.
- Migration and clean-install tests.

Phase 7 implements these checks in `.github/workflows/ci.yml`: Ruff, mypy, Bandit and
`pip-audit` for the backend; Prettier, ESLint, TypeScript, Vitest and `npm audit --audit-level=high`
for the frontend; PostgreSQL migration upgrade/downgrade/upgrade and seed idempotency; tenant
isolation and the security regression suite; the invitation OIDC, ISMS and release-candidate
browser smoke tests; Compose smoke plus the backup/restore drill; Gitleaks history scan; and Trivy
0.77.0 (checksum verified) image scans for fixed HIGH/CRITICAL findings with CycloneDX SBOM
artifacts. Residual accepted limitations and production gates are tracked in
`docs/KNOWN_LIMITATIONS.md`, and the candidate verification record is in `docs/RELEASE_NOTES.md`.

Additional practices:
- Maintain dependency lockfiles.
- Generate an SBOM for release candidates.
- Pin container base images and dependencies appropriately.
- Review critical dependency updates.
- Protect main branch and release workflow.
- Keep development, staging and production credentials separate.
- Perform threat modeling for new high-risk features.
- Conduct security testing before any production deployment.

## 12. Operational security

- Separate development, staging and production.
- Use least-privilege service accounts.
- Restrict database and object-storage network access.
- Use managed secrets or a dedicated secrets manager.
- Encrypt and test backups.
- Define RPO/RTO with the deploying organization; do not invent guarantees.
- Test restore procedures.
- Monitor authentication anomalies, authorization failures, job failures and unusual exports.
- Document incident response and vulnerability handling.
- Apply security patches through a defined release process.

## 13. Security acceptance criteria

The MVP cannot be considered production-ready until:
- Cross-tenant tests pass for all core resources and file operations.
- API authorization tests cover positive and negative cases.
- Development authentication cannot be enabled accidentally in production.
- Secrets are absent from repository and logs.
- Upload validation and private download authorization are implemented.
- Audit events are generated for critical operations.
- Database backup and restore are documented and tested.
- Dependency and secret scans run in CI.
- Security configuration and deployment assumptions are documented.
- A human security review has been completed in the target environment.
