# GRC Nexus — Database Schema & Domain Model

**Version:** 1.0  
**Database:** PostgreSQL  
**Modeling principle:** Tenant-scoped relational core with explicit relationships and historical traceability.

## 1. General conventions

- Use UUID primary keys.
- Use `created_at`, `updated_at` in UTC on mutable business records.
- Include `tenant_id` on every tenant-owned table.
- Use foreign keys and database constraints wherever possible.
- Prefer explicit status columns backed by application enums or lookup tables.
- Use soft deletion only where justified; define retention and purge behavior.
- Do not use JSONB as a substitute for core relational relationships.
- Store immutable audit events separately from mutable business records.
- Add indexes for tenant-scoped list and relationship queries.
- Apply PostgreSQL RLS to tenant-owned tables.

## 2. Core entity groups

### 2.1 Tenant and identity

**organizations**
- id (UUID, PK)
- name
- slug
- status
- timezone
- default_locale
- created_at
- updated_at

**users**
- id (UUID, PK)
- identity_provider_subject (unique within identity provider context)
- email
- display_name
- status
- created_at
- updated_at

**organization_memberships**
- id (UUID, PK)
- tenant_id (FK organizations)
- user_id (FK users)
- status
- joined_at
- unique (tenant_id, user_id)

**invitation_email_outbox**
- id (UUID, PK)
- tenant_id (FK organizations, RLS-scoped)
- invitation_id (unique, composite tenant FK to organization_invitations)
- generation (increments on resend to fence stale worker attempts)
- status (`pending`, `processing`, `sent`, `failed`, `cancelled`)
- attempts, next_attempt_at, locked_at, sent_at, requested_at (last enqueue time for resend cooldown)
- last_error_code (safe code only; no SMTP response text or token)
- created_at, updated_at
- RLS: tenant isolation plus an explicit worker policy enabled by the transaction-local
  `app.email_worker` setting; the app role has SELECT, INSERT and UPDATE only
- Stores no raw token or rendered email body; the worker generates the token on delivery and
  stores only its hash on the invitation

**invitation_email_rate_limits**
- recipient_hash (SHA-256 of a normalized recipient address with a namespace prefix; PK)
- window_started_at, send_count, updated_at
- Shared by create and resend across all organizations; the app role has SELECT, INSERT and
  UPDATE only
- Stores no raw recipient address; prevents repeated emails to one address in a short window

**failed_email_addresses**
- id (UUID, PK)
- tenant_id (FK organizations, RLS-scoped)
- email (normalized lowercase)
- bounce_type (`hard`, `soft`)
- reason_code (nullable safe code only; no SMTP response text or token)
- bounce_count (at least 1)
- suppressed (true while a hard bounce blocks the address; soft bounces never downgrade a hard
  bounce; a check constraint ensures only hard bounces can be suppressed)
- first_bounced_at, last_bounced_at
- unique (tenant_id, email)
- RLS: tenant isolation; the app role has SELECT, INSERT and UPDATE only
- suppression_cleared_at, suppression_cleared_by_membership_id (composite tenant FK; cleared
  together when present)
- Stores no raw token or email body; hard-bounced addresses block invitation create and resend
  until a user with `user.manage` clears the suppression, which keeps the bounce record and
  stores who cleared it and when. Suppression applies only to the owning organization. A new hard
  bounce resets the clear fields.
- Deletes are allowed to the app role only for retention cleanup of unsuppressed rows; active
  suppressions are kept

**email_bounce_reports**
- id (UUID, PK), tenant_id (FK organizations, RLS-scoped)
- external_event_id (provider event ID or DSN message identity; unique with tenant_id)
- invitation_id (composite tenant FK to organization_invitations)
- bounce_type (`hard`, `soft`), reason_code
- created_at
- RLS: tenant isolation plus an explicit worker policy enabled by `app.email_worker`; app role
  has SELECT and INSERT only
- Makes repeated webhook or mailbox reports idempotent; stores no recipient email or payload

**invitation_email_reminders**
- id (UUID, PK), tenant_id (FK organizations, RLS-scoped)
- invitation_id (unique, composite tenant FK to organization_invitations)
- status (`pending`, `sent`, `failed`, `cancelled`), attempts, last_error_code
- created_at, sent_at, updated_at
- RLS: tenant isolation plus worker policy; app role has SELECT, INSERT and UPDATE
- Stores one reminder per invitation; sending rotates the token hash without extending expiry

**application_metrics**
- name (PK; for example `invitation_email.send_total`)
- value (BIGINT, non-negative), updated_at
- Global aggregate counters shared by all API processes; updated in the same transaction as the
  related work, so rollbacks do not change counters
- Stores no tenant, recipient, token or email content data; no RLS is needed for these global
  aggregates, and the app role has SELECT, INSERT and UPDATE only

**organization_invitations**
- id (UUID, PK)
- tenant_id (FK organizations)
- email (normalized lowercase)
- role_id (tenant-scoped FK to roles)
- invited_by_membership_id (tenant-scoped FK to organization_memberships)
- status (`pending`, `accepted`, `revoked`, `expired`)
- token_hash (unique SHA-256 hash of the single-use token; raw token is never stored)
- expires_at, accepted_at, revoked_at
- created_at, updated_at
- unique pending (tenant_id, email); RLS scoped by tenant, plus a pending-only exact token-hash
  lookup policy for invitation-bound OIDC validation and acceptance

**roles**
- id
- tenant_id (nullable only for explicitly defined platform roles)
- name
- description
- scope_type

**permissions**
- id
- code (unique)
- description

**role_permissions**
- role_id
- permission_id

**membership_roles**
- membership_id
- role_id

A user may belong to multiple organizations. Authorization must be evaluated against the active membership and tenant context.

### 2.2 Framework catalog

**frameworks**
- id
- tenant_id (nullable for approved global catalog entries)
- code
- name
- publisher
- version
- jurisdiction
- source_url
- license_notes
- effective_from
- effective_to
- status
- created_at
- updated_at

**requirements**
- id
- tenant_id (nullable for approved global catalog entries)
- framework_id
- requirement_code
- title
- description_or_summary
- source_reference
- applicability_notes
- effective_from
- effective_to
- status

Global catalog entries must be read-only to tenant users unless explicitly copied or customized through a controlled process. Copyright and licensing metadata must be retained.

### 2.3 Controls and mappings

**controls**
- id
- tenant_id
- control_code
- title
- description
- control_domain
- control_type
- owner_membership_id
- implementation_status
- design_status
- operating_status
- review_date
- created_at
- updated_at
- unique (tenant_id, control_code)

**control_requirement_mappings**
- id
- tenant_id
- control_id
- requirement_id
- mapping_type
- rationale
- confidence
- review_status
- source_reference
- reviewed_by_membership_id
- reviewed_at

A mapping is a documented relationship, not proof that two requirements are equivalent.

**control_assessments**
- id
- tenant_id
- control_id
- assessment_date
- assessor_membership_id
- result
- scope
- notes
- next_review_date
- status

### 2.4 Risk management

**risk_categories**
- id
- tenant_id
- name
- description

**assets**
- id
- tenant_id
- asset_code
- name
- asset_type
- owner_membership_id
- classification
- status

**risks**
- id
- tenant_id
- risk_code
- title
- risk_statement
- cause
- event
- consequence
- category_id
- owner_membership_id
- treatment_option
- status
- inherent_likelihood
- inherent_impact
- inherent_score
- residual_likelihood
- residual_impact
- residual_score
- scoring_model_version
- review_date
- created_at
- updated_at
- unique (tenant_id, risk_code)

**risk_assets**
- tenant_id
- risk_id
- asset_id

**risk_controls**
- tenant_id
- risk_id
- control_id
- relationship_type

**risk_treatments**
- id
- tenant_id
- risk_id
- treatment_description
- owner_membership_id
- target_date
- status
- acceptance_rationale
- accepted_by_membership_id
- accepted_at

Risk acceptance must require an explicit permission, rationale and attributable approval event.

### 2.5 Evidence and documents

Phase 4 implements `evidence_items`, `evidence_versions`, `documents` and `document_versions`
(migrations `0014_evidence_management` and `0015_documents`). Phase 5 adds `audits`,
`audit_controls`, `audit_tests`, `findings`, `actions`, `action_comments` and
`action_evidence_links` (migration `0016_audits_actions`). Control and framework requirement
links use `evidence_links` (`0036`); separate evidence-to-audit link tables are deferred;
`scan_status` records `not_scanned` with the local/test `noop` scanner and `clean` after a
successful ClamAV scan. Infected uploads never enter the version tables: migration
`0023_upload_quarantine` adds the tenant-scoped, forced-RLS `quarantined_uploads` register with
an isolated storage key (`quarantine/{tenant_id}/{id}`), status (`quarantined`/`purged`) and
audited list/purge endpoints. Audit tests and actions reference `evidence_items` directly through
tenant-scoped composite foreign keys. Phase 6 adds no tables: migration `0017_reporting` adds the
`report.read` and `report.export` permission catalog entries and grants them to the seeded
Organization Administrator and Auditor roles (not the default Member role). Dashboard KPIs,
drill-downs, CSV/PDF exports and report schedules read the existing tables under tenant context
and PostgreSQL RLS; later migrations extend the schema through `0023_upload_quarantine`.

**quarantined_uploads** (implemented, migration `0023_upload_quarantine`)
- id (UUID, PK), tenant_id (FK organizations, RLS-scoped)
- source_type (`evidence`, `document`), source_id (UUID of the rejected source record)
- filename, content_type, size_bytes, sha256, nullable scanner signature
- storage_key (unique `quarantine/{tenant_id}/{id}`), status (`quarantined`, `purged`)
- uploaded_by_membership_id; created_at, updated_at; purged_at, purged_by_membership_id
- application role has SELECT/INSERT/UPDATE only; purge deletes the blob and keeps the row.

**evidence_items** (implemented)
- id (UUID, PK), tenant_id (FK organizations, RLS-scoped)
- title, description, source
- collected_on, review_due_on (dates; review due not before collected)
- status (`draft`, `submitted`, `reviewed`, `rejected`, `expired`, `archived`)
- owner_membership_id (composite tenant FK), control_id (optional composite tenant FK),
  requirement_id (optional FK to global or tenant requirement)
- reviewed_by_membership_id (composite tenant FK), reviewed_at, review_note
- created_at, updated_at
- Check constraints enforce non-blank title, valid status, reviewed/rejected with reviewer time,
  and reviewer time paired with reviewer membership
- RLS: tenant isolation; app role has SELECT, INSERT and UPDATE

**evidence_versions** (implemented)
- id (UUID, PK), tenant_id, evidence_id (composite tenant FK with cascade delete)
- version_number (unique per evidence item, starts at 1)
- filename, content_type, size_bytes, sha256, scan_status (`not_scanned`, `clean`, `infected`,
  `scan_failed`; default `not_scanned`), storage_key (unique)
- uploaded_by_membership_id (composite tenant FK), uploaded_at
- Storage keys are server-generated as `{tenant_id}/{evidence_id}/{version_id}`; the filename is
  metadata only. File bytes live in the private storage adapter (local filesystem or private
  S3-compatible bucket), not in PostgreSQL.
- RLS: tenant isolation; app role has SELECT and INSERT only

**documents** (implemented, migration `0015_documents`)
- id (UUID, PK), tenant_id (FK organizations, RLS-scoped)
- document_code (unique per tenant; 2–40 letters, digits, dots, underscores or hyphens;
  normalized to uppercase), title, description, document_type (`policy`, `procedure`, `standard`,
  `guideline`, `plan`, `record`, `other`)
- owner_membership_id (composite tenant FK), status (`draft`, `in_review`, `approved`,
  `rejected`, `retired`), review_due_on (date)
- created_at, updated_at
- RLS: tenant isolation; app role has SELECT, INSERT and UPDATE

**document_versions** (implemented)
- id (UUID, PK), tenant_id, document_id (composite tenant FK with cascade delete)
- version_label (unique per document; 1–30 letters, digits, dots, underscores or hyphens),
  filename, content_type, size_bytes, sha256, scan_status (default `not_scanned`), storage_key
  (unique)
- uploaded_by_membership_id (composite tenant FK), uploaded_at
- approval_status (`pending`, `approved`, `rejected`), approved_by_membership_id (composite
  tenant FK), approved_at, approval_note, change_summary
- Check constraints enforce approval time paired with the approved/rejected status and with the
  approver membership; only the latest version can be reviewed and rejected versions require a
  note.
- Storage keys are server-generated as `documents/{tenant_id}/{document_id}/{version_id}`; the
  filename is metadata only. File bytes live in the private storage adapter.
- RLS: tenant isolation; app role has SELECT, INSERT and UPDATE

**Evidence links to controls and requirements (implemented in `0036`)**

Control and framework requirement links use the shared `evidence_links` table with
`entity_type` `control` or `requirement` instead of separate tables. Requirement links point to
shared catalog requirements (no tenant owner); control links must reference a control in the same
tenant.

**evidence_audit_links**
- tenant_id
- evidence_item_id
- audit_id


### 2.6 Audit and remediation

Phase 5 implements the audit and remediation tables (migration `0016_audits_actions`). All are
tenant-scoped with RLS tenant isolation and composite tenant foreign keys.

**audits** (implemented)
- id (UUID, PK), tenant_id (FK organizations)
- audit_code (2–64 letters, digits, dots, underscores or hyphens; unique per tenant), title,
  audit_type (`internal`, `external`, `supplier`, `certification`), scope, criteria
- lead_auditor_membership_id (composite tenant FK), planned_start, planned_end (not before start)
- status (`planned`, `in_progress`, `completed`, `cancelled`), created_at, updated_at

**audit_controls** (implemented)
- id (UUID, PK), tenant_id, audit_id (composite tenant FK with cascade delete), control_id
  (composite tenant FK)
- test_status (`not_tested`, `in_progress`, `passed`, `failed`, `not_applicable`), derived by
  the service from the latest test with a recorded result; `not_tested` tests do not change it
- notes; unique (tenant_id, audit_id, control_id); created_at, updated_at

**audit_tests** (implemented)
- id (UUID, PK), tenant_id, audit_id (composite tenant FK with cascade delete), control_id
  (composite tenant FK)
- test_objective, test_procedure, result (`not_tested`, `pass`, `fail`, `partial`)
- tested_by_membership_id (composite tenant FK, required for a recorded result), tested_at
- notes, evidence_id (optional composite tenant FK to `evidence_items`), created_at, updated_at
- Check constraints pair the tested fields with the result and reject blank objective/procedure.

**findings** (implemented)
- id (UUID, PK), tenant_id, finding_code (unique per tenant), audit_id (composite tenant FK),
  control_id (optional composite tenant FK)
- title, description, severity (`low`, `medium`, `high`, `critical`), root_cause
- owner_membership_id (composite tenant FK), due_date
- status (`open`, `in_progress`, `ready_for_closure`, `closed`)
- closure_notes, closed_by_membership_id (composite tenant FK), closed_at
- Check constraints require closure fields exactly when closed and a non-blank closure note.
- created_at, updated_at

**actions** (implemented)
- id (UUID, PK), tenant_id, action_code (unique per tenant, server-generated when omitted),
  title, description
- source_type (`finding`, `manual`), finding_id (composite tenant FK; required exactly for
  `finding` source)
- owner_membership_id (composite tenant FK), priority (`low`, `medium`, `high`, `critical`)
- status (`open`, `in_progress`, `blocked`, `completed`, `cancelled`), progress_percent (0–100)
- due_date, completed_at (set exactly when completed, with progress 100), created_at, updated_at

**action_comments** (implemented)
- id (UUID, PK), tenant_id, action_id (composite tenant FK with cascade delete)
- author_membership_id (composite tenant FK), comment (non-blank), created_at

**action_evidence_links** (implemented)
- id (UUID, PK), tenant_id, action_id (composite tenant FK with cascade delete), evidence_id
  (composite tenant FK to `evidence_items`)
- linked_by_membership_id (composite tenant FK), created_at
- unique (tenant_id, action_id, evidence_id)

### 2.7 Audit trail and platform operations

**audit_events**
- id
- tenant_id (nullable for platform-level events)
- actor_user_id
- actor_membership_id
- action
- entity_type
- entity_id
- occurred_at
- request_id
- source_ip (only where lawful and necessary)
- safe_metadata (JSONB; allowlisted fields only)
- integrity_reference (optional future tamper-evidence mechanism)

Audit events should be append-only for application users. Restrict database privileges for
update/delete. Migration `0033_audit_shipping` adds an `AFTER INSERT` trigger on `audit_events`
that copies an allowlisted payload to `audit_outbox`; the runtime application role has no direct
grants on the outbox. Exporting to an independently protected store requires an operated
collector (ADR-009).

**oidc_login_transactions**
- id
- token_hash (SHA-256 of the transaction cookie token)
- invitation_token_hash (optional SHA-256 of an invitation token bound to invitation login)
- state_hash (SHA-256 of the OIDC state value)
- nonce
- code_verifier (PKCE verifier)
- redirect_uri
- created_at
- expires_at
- consumed_at (single-use marker)

**user_sessions**
- id
- user_id (FK users)
- token_hash (SHA-256 of the opaque session cookie token)
- csrf_token
- created_at
- last_seen_at
- expires_at (absolute timeout)
- revoked_at
- revoked_reason (`logout`, `user_disabled`, `idle_timeout`, `expired`)

Session tables are platform-level, do not store access or refresh tokens, and are accessed by the
limited application role with only the required privileges.

**notifications**
- id
- tenant_id
- recipient_membership_id
- notification_type
- title
- body
- read_at
- created_at
- related_entity_type
- related_entity_id

**integration_connections** (future-ready)
- id
- tenant_id
- provider
- display_name
- status
- secret_reference
- configuration_metadata
- created_at
- updated_at

Do not store raw integration secrets in ordinary application tables.

### 2.8 Follow-up tables (migrations 0027–0034)

All tenant-owned tables below use forced RLS with `tenant_id = app_current_tenant_id()` and
composite tenant foreign keys; timestamps are UTC.

- **Privacy (`0027_privacy_extensions`):** `privacy_breaches` (status, discovered/occurred dates,
  risk level, supervisory/individual notification fields, owner), `privacy_transfers`
  (recipient country, mechanism, TIA summary, safeguard reference, processing activity link,
  review date, owner, status), `privacy_consents` (subject reference, purpose, lawful basis,
  status, granted/withdrawn/expiry dates, activity link). DSRs keep `due_at` computed from
  received date plus configurable `due_days` (7–90).
- **Evidence links (`0028_evidence_links`):** `evidence_links` (evidence_id, entity_type in
  `risk`/`vendor`/`processing_activity`/`audit`/`control`/`requirement`, entity_id,
  linked_by_membership_id); unique `(tenant_id, evidence_id, entity_type, entity_id)`.
- **Remediation (`0029_remediation_sla`):** `remediation_escalations` (source_type
  `action`/`dsr`/`dpia_review`/`processing_activity_review`/`vendor_review`, source_id/reference,
  title, due_on, owner, severity, status open/notified/resolved, notified/resolved timestamps);
  unique `(tenant_id, source_type, source_id, due_on)`.
- **Durable jobs (`0030_durable_jobs`):** `job_queue` (job_type `integration_sync` or
  `automation_workflow`, JSONB scalar payload with no credential keys, status
  queued/running/completed/failed, attempts/max_attempts, available_at, lease
  locked_at/locked_by, last_error, finished_at); schedule columns `sync_interval_minutes`/
  `next_sync_at` on `integration_connections` and `trigger_type`/`schedule_interval_minutes`/
  `next_run_at` on `automation_workflows`.
- **Framework versions and mappings (`0031_framework_versioning`):** `framework_versions`
  (framework_id, unique version_label per tenant/framework, status draft/active/retired,
  published/effective dates, source reference, change summary, creator) and
  `cross_framework_mappings` (source/target requirement, relationship, rationale, status
  pending/approved/rejected, review note/reviewer/time).
- **Governance (`0032_governance_registers`):** `ai_systems` (system code, purpose, provider,
  lifecycle status, risk classification, screening outcome, oversight, data categories, model
  reference, owner, next review) and `regulatory_updates` (reference code, regulator,
  jurisdiction, dates, impact level, status, impact assessment, optional framework/owner).
- **Audit outbox (`0033_audit_shipping`):** `audit_outbox` (audit_event_id unique, tenant_id,
  allowlisted JSONB payload, status pending/leased/shipped/dead_letter, attempts, available_at,
  lease fields, shipped_at, last_error, created_at). No grants for the runtime app role.
- **Key rotation (`0034_key_rotation`):** `credentials_key_id` on integration connection
  credential storage identifies which keyring entry decrypts the ciphertext.
- **OAuth authorization code (`0035_oauth_authorization_code`):** `oauth_authorized_at` on
  `integrations` (nullable; requires stored credentials when set) and non-RLS
  `integration_oauth_states` (tenant_id, integration_id, user_id, created_by_membership_id,
  unique hashed `state_hash`, encrypted PKCE `code_verifier` + nonce + key ID, `redirect_uri`,
  created_at/expires_at/consumed_at, expiry index). The table stores no tokens or client secrets
  and is looked up by unguessable state hash before tenant context is set; tokens remain only in
  the encrypted integration credentials payload.
- **Audit plan approval and evidence link targets (`0036_audit_approval_links`):**
  `audits.approval_status` (`pending`/`approved`/`rejected`, default `pending`),
  `approval_note`, `approved_by_membership_id` (composite tenant FK to memberships) and
  `approved_at`; check constraints pair decision/approver/timestamp, forbid notes while pending
  and require a non-blank note on rejection; index `(tenant_id, approval_status)`. Existing audits
  are backfilled as approved by their lead auditor. `evidence_links.entity_type` also accepts
  `control` and `requirement`.

## 3. Relationships

- Organization 1:N memberships.
- User 1:N memberships.
- Membership N:M roles.
- Organization 1:N invitations; role 1:N invitations; inviting membership 1:N sent invitations.
- Role N:M permissions.
- Framework 1:N requirements.
- Control N:M requirements through mappings.
- Control 1:N assessments.
- Risk N:M assets.
- Risk N:M controls.
- Risk 1:N treatments.
- Evidence item 1:N file versions.
- Evidence N:M controls and requirements.
- Audit N:M controls.
- Audit 1:N tests and findings.
- Finding 1:N actions (or use explicit source relationships if actions can have multiple sources).
- All tenant-owned records belong to exactly one tenant.

## 4. Tenant integrity rules

- Every tenant-owned relationship must ensure both sides belong to the same tenant.
- Use composite unique keys such as `(tenant_id, id)` where needed for composite foreign keys.
- RLS policies must apply to all tenant-owned tables.
- Background jobs must establish tenant context before accessing data.
- File download endpoints must resolve evidence metadata under tenant scope before accessing object storage.
- Search, exports and reports must apply the same tenant and permission filters.
- Platform administration must use separate explicit authorization paths.

## 5. Suggested indexes

At minimum:
- `(tenant_id, status)` on controls, risks, audits, findings, actions and evidence.
- `(tenant_id, owner_membership_id)` on assigned work entities.
- `(tenant_id, due_date)` on actions and findings.
- `(tenant_id, review_due_at)` on evidence and documents.
- `(tenant_id, created_at)` on audit_events and activity feeds.
- Foreign-key indexes for all relationship columns.
- Unique `(tenant_id, control_code)`, `(tenant_id, risk_code)` and equivalent codes.
- Consider full-text search indexes only after query requirements are clear.

## 6. Enumerations and lifecycle states

Use explicit, documented state machines rather than arbitrary strings.

Example control implementation states:
- Not Assessed
- Planned
- In Progress
- Implemented
- Not Applicable
- Needs Improvement

Example evidence states:
- Draft
- Submitted
- In Review
- Accepted
- Rejected
- Expired
- Archived

Example risk states:
- Identified
- Assessing
- Treatment Planned
- In Treatment
- Accepted
- Closed

Transitions must be validated by the backend and may require permissions or approval.

## 7. Migration and seed strategy

- All schema changes use Alembic migrations.
- Migrations must be reversible where practical and documented when not.
- Seed only synthetic demo data.
- Demo tenant and sample records must be clearly labeled.
- Never seed real employee, customer, supplier or infrastructure data.
- Include a clean-install test that creates the schema and loads demo data.
- Do not rely on manual database edits.

## 8. ERD deliverable

The implementation team must create and maintain an ER diagram in Mermaid or an equivalent editable format. The diagram must reflect the actual migrated schema, not only this conceptual model.
