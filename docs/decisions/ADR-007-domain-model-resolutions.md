# ADR-007: Resolve domain model conflicts and gaps

- **Status:** Accepted by product owner before Phase 0 implementation
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

Reviewing the five specifications found places where the PRD, Architecture, Database Schema and
Roadmap disagreed or left a required relationship undefined. These do not affect the Phase 0
schema, which contains only `seed_runs`. The product owner approved the resolutions below so the
affected phases do not silently choose an interpretation.

The global catalog ambiguity is recorded separately under the approved copy-on-adopt decision in
[ADR-002](ADR-002-shared-database-rls.md).

## Decisions

### 1. Evidence statuses

The PRD uses `Draft`, `Submitted`, `Reviewed`, `Rejected`, `Expired`, `Archived`. The Database
Schema uses `Draft`, `Submitted`, `In Review`, `Accepted`, `Rejected`, `Expired`, `Archived`.

Use the Database Schema set:

`Draft`, `Submitted`, `In Review`, `Accepted`, `Rejected`, `Expired`, `Archived`.

`Accepted` and `Rejected` replace the single `Reviewed` state. A review that requests changes
returns the item to `Draft` or requires a new file version; the exact transition rules are part
of the Phase 4 state machine.

### 2. Actions and their source records

The Database Schema has `actions.source_type` and `actions.source_id`, and also mentions direct
finding links. A generic pair cannot use a tenant-aware foreign key and can point to missing or
cross-tenant records.

Use explicit, tenant-scoped link tables. The first required links are finding-to-action and
risk-to-action. Add another explicit link table if a new source type is needed. Do not use a
generic polymorphic source reference for core relationships.

### 3. Statement of Applicability

The PRD requires applicability rationale and approval status. The control and mapping fields do
not record a framework-level applicability decision with its own approval.

Add a tenant-scoped `soa_entries` record for each framework version. It records the applicable
requirement or control, applicability, justification, approval status, approver membership and
approval time. Phase 2 defines the final constraints and view/export format.

### 4. Audit test evidence

The Roadmap requires an audit test to reference evidence. The Database Schema links evidence to
an audit only, not to an individual test.

Add a tenant-scoped `audit_test_evidence` link between an `audit_tests` record, an evidence item
or evidence file version, and the tenant. The audit must match the test's audit.

### 5. User invitations

The PRD includes user invitation and lifecycle management. The Database Schema has no invitation
record.

Add a tenant-scoped `organization_invitations` record in Phase 1. It stores the invited email,
role, status, inviting membership, expiry and timestamps. Store only a hash of a single-use
invitation token, never the raw token. Creation, resend, acceptance, revocation and expiry must
be audited. Email delivery is a separate integration and is not implied by the record.

## Consequences

- Later migrations and services follow one consistent set of rules.
- Actions, SoA approvals and audit tests become fully tenant-linkable with database constraints.
- Invitations require token hashing and security tests before any email delivery is added.
- Some schema names differ from the conceptual Database Schema document; the ADR and the
  implemented migrations will show the actual model.

## Scope

None of these tables or workflow changes are implemented in Phase 0. Each is delivered in its
affected phase with migrations, authorization checks, tests and documentation.
