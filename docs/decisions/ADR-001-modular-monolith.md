# ADR-001: Use a modular monolith

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

GRC Nexus starts as one product with one primary builder and an incremental roadmap. Domains such
as identity, controls, risks, evidence, audits and reporting depend on shared records such as
users, controls and tenants. The architecture must enforce clear module boundaries without adding
network, deployment and message-broker complexity before there is a demonstrated need.

The Technical Architecture specifies a modular monolith and API-first design.

## Decision

- Deploy one FastAPI application and one React web application for the MVP.
- Organize backend code by domain under `apps/api/app/modules/`. Each domain will own its models,
  schemas, repository, services, permissions, router and tests as those parts are added.
- Keep shared infrastructure in `app/core/` and platform-only operations in `app/platform/`.
- Route handlers stay thin. Business rules, state transitions and authorization checks live in
  service layers.
- Modules may use explicit interfaces from other modules. They must not write another module's
  tables directly.
- Keep the API versioned under `/api/v1` so a future extraction or separate client does not
  require a rewrite of the internal design.

Phase 0 creates the package boundaries and shared core only. It does not add empty business
modules or placeholder endpoints.

## Consequences

- One transaction can cover related records across domains, which simplifies audit events and
  consistency in early phases.
- Local development and testing use one backend process and one database.
- Module discipline must be reviewed in code. The compiler does not enforce every boundary.
- A module with a clear scaling or operational need can be extracted later, using its service
  interface and explicit data ownership as the seam.

## Alternatives considered

- **Microservices from the start:** rejected because it adds deployment, network and consistency
  cost before product boundaries are stable.
- **Layer-based structure without domain modules:** rejected because authorization and business
  rules would spread across generic controllers and data-access files.
- **Serverless functions per feature:** rejected because shared transactions, consistent tenant
  context and audit behavior would be harder to reason about.

## Follow-up

- Add each business module with its own service and repository.
- Record any extraction decision in a new ADR.
- Use architecture tests or import rules if module coupling becomes hard to review manually.
