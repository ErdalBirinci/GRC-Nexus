# ADR-002: Shared database multi-tenancy with PostgreSQL RLS

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

GRC Nexus must support multiple organizations without letting one tenant read, change, delete,
export or download another tenant's records. The initial delivery targets a shared PostgreSQL
database. The deployment strategy also allows dedicated environments for customers that need
stronger isolation later.

The Database Schema requires `tenant_id` on every tenant-owned table, tenant-aware foreign keys
and RLS. The Security Model requires transaction-local tenant context and tests for cross-tenant
access.

## Decision

- Use one PostgreSQL database and shared tables for the MVP. Every tenant-owned table carries a
  non-null `tenant_id`.
- Derive tenant context from the authenticated membership and the selected organization. Never
  trust a tenant ID supplied only by the browser.
- Set the tenant context with a transaction-local PostgreSQL setting. Clear or reset it at the end
  of every transaction so a pooled connection cannot keep a previous tenant's context.
- Enable RLS on every tenant-owned table. The application database role must not bypass RLS.
- Use composite unique keys and foreign keys, such as `(tenant_id, id)`, so both sides of a
  tenant-owned relationship must belong to the same tenant.
- Keep platform administration on a separate, explicit permission path. Platform actions must be
  justified and audited.
- Global framework and requirement catalog rows are read-only. When a tenant adopts a global
  requirement, copy it into a tenant-scoped snapshot with source, version and licence metadata.
  Tenant mappings point to tenant-scoped snapshots. This keeps composite tenant foreign keys
  enforceable. (Approved resolution for the global-row ambiguity.)
- Phase 0 contains only the platform-level `seed_runs` table and does not apply RLS to it.
  Tenant tables and policies begin in Phase 1 and Phase 2.

## Consequences

- Authorization must be enforced twice: by backend services and by RLS. A bug in one layer does not
  remove the other barrier.
- Tests must use a non-owner database role for RLS checks, because table owners normally bypass
  RLS unless forced.
- Admin maintenance and migrations need a separate role with controlled privileges.
- Pooled connections are safe only if every transaction sets and clears context correctly. Tests
  must reuse pooled connections across tenants to prove this.
- Copy-on-adopt uses more rows than direct links to global catalog entries, but it removes an
  unenforceable foreign-key path.

## Alternatives considered

- **Schema per tenant:** stronger separation, but migration and connection management grow with
  the tenant count.
- **Database per tenant:** useful for dedicated deployments, but too heavy as the default MVP
  model.
- **Application filtering only:** rejected because one missed filter would disclose tenant data.

## Follow-up

- Implement tenant context, RLS policies, roles and composite constraints in Phase 1.
- Add cross-tenant tests for every resource and file path as each module is delivered.
- Document the dedicated deployment profile only after it exists and is tested.
