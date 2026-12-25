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

The Phase 4 vertical slice implements `evidence_items` and `evidence_versions` (migration
`0014_evidence_management`). Links to audits, multiple control/requirement links, malware scan
status and the document register are deferred to later Phase 4 slices.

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
- filename, content_type, size_bytes, sha256, storage_key (unique)
- uploaded_by_membership_id (composite tenant FK), uploaded_at
- Storage keys are server-generated as `{tenant_id}/{evidence_id}/{version_id}`; the filename is
  metadata only. File bytes live in the private storage adapter, not in PostgreSQL.
- RLS: tenant isolation; app role has SELECT and INSERT only

**Planned evidence links and document register (not implemented)**

**evidence_control_links**
- tenant_id
- evidence_item_id
- control_id
- relationship_notes

**evidence_requirement_links**
- tenant_id
- evidence_item_id
- requirement_id

**evidence_audit_links**
- tenant_id
- evidence_item_id
- audit_id

**documents**
- id
- tenant_id
- document_code
- title
- document_type
- owner_membership_id
- current_version
- status
- review_due_at
- created_at
- updated_at

**document_versions**
- id
- tenant_id
- document_id
- version_label
- object_key
- checksum
- uploaded_by_membership_id
- uploaded_at
- approval_status
- approved_by_membership_id
- approved_at
- change_summary

### 2.6 Audit and remediation

**audits**
- id
- tenant_id
- audit_code
- title
- audit_type
- scope
- criteria
- lead_auditor_membership_id
- planned_start
- planned_end
- status
- created_at
- updated_at

**audit_controls**
- tenant_id
- audit_id
- control_id
- test_status
- test_notes

**audit_tests**
- id
- tenant_id
- audit_id
- control_id
- test_objective
- test_procedure
- result
- tested_by_membership_id
- tested_at
- notes

**findings**
- id
- tenant_id
- finding_code
- audit_id
- control_id
- title
- description
- severity
- root_cause
- owner_membership_id
- due_date
- status
- closure_notes
- closed_by_membership_id
- closed_at

**actions**
- id
- tenant_id
- action_code
- title
- description
- source_type
- source_id
- owner_membership_id
- priority
- status
- due_date
- completed_at
- created_at
- updated_at

**action_comments**
- id
- tenant_id
- action_id
- author_membership_id
- comment
- created_at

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

Audit events should be append-only for application users. Restrict database privileges for update/delete. Consider exporting to an independently protected log destination for production.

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
