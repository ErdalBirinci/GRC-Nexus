# GRC Nexus — Technical Architecture

**Version:** 1.0  
**Architecture style:** Modular monolith, API-first  
**Deployment:** Hybrid and environment-independent  
**Initial implementation:** Single deployable backend with explicit domain modules

## 1. Architecture goals

- Support enterprise workflows without premature microservice complexity.
- Enable future SaaS, dedicated tenant and private/on-premises deployment models.
- Enforce tenant and permission boundaries at every data access layer.
- Keep framework catalogs and mappings versioned and configurable.
- Provide safe extension points for AI and external integrations.
- Keep the application portable across infrastructure providers.

## 2. High-level architecture

```text
Browser
  |
  v
Web UI (React + TypeScript)
  |
  v
Reverse Proxy / TLS termination
  |
  v
FastAPI Application
  |-- Identity & Tenant Context
  |-- Organization Administration
  |-- Framework & Requirement Catalog
  |-- Controls & Assessments
  |-- Risk Management
  |-- Evidence & Document Register
  |-- Audit & Findings
  |-- Actions & Notifications
  |-- Reporting
  |-- Integration Adapters (future)
  |-- AI Orchestration (future)
  |
  +---- PostgreSQL
  +---- Redis / Background Worker
  +---- S3-compatible Object Storage
  +---- External OIDC Identity Provider
  +---- Observability Stack
```

## 3. Technology baseline

### Frontend
- React and TypeScript.
- Vite.
- React Router.
- TanStack Query for server state.
- React Hook Form and Zod (or equivalent) for form validation.
- Tailwind CSS and a consistent accessible component system.
- Recharts or equivalent for data visualization.
- Generated or maintained typed API client based on OpenAPI.

### Backend
- Python and FastAPI.
- Pydantic for request/response validation.
- SQLAlchemy 2.x for persistence.
- Alembic for database migrations.
- PostgreSQL as the system of record.
- Redis for cache/queue support where justified.
- Celery or a comparable worker for asynchronous jobs.

### Storage
- S3-compatible object storage abstraction.
- MinIO may be used in local development.
- Production storage must be selected and approved by the deploying organization.
- Store object keys and metadata in PostgreSQL; do not store public object URLs.

### Identity
- OIDC-compatible identity provider.
- Keycloak may be used for local development and deployments that approve it.
- Production may integrate with the organization's identity provider.
- Application authorization remains enforced by the backend, regardless of identity provider.

### Deployment
- Dockerfiles and Docker Compose for local development.
- Production deployment manifests/profile documented separately.
- Kubernetes support may be added for target environments; do not make Kubernetes mandatory for the MVP.
- Configuration through environment variables or mounted secrets.
- No environment-specific secrets committed to source control.

## 4. Modular monolith boundaries

Each domain module owns its business rules and service layer. Modules may reference shared core entities through explicit interfaces, but must not mutate another module's tables directly.

Recommended backend layout:

```text
apps/api/app/
  core/
    config.py
    database.py
    security.py
    tenant_context.py
    permissions.py
    audit.py
    errors.py
  modules/
    identity/
    organizations/
    frameworks/
    controls/
    assessments/
    risks/
    evidence/
    documents/
    audits/
    actions/
    reporting/
    notifications/
    integrations/
    ai/
  api/
    v1/
  workers/
  main.py
```

Each module should contain, where applicable:
- models
- schemas
- repository
- service
- router
- permissions
- tests

Business logic belongs in services, not route handlers or frontend components.

## 5. Tenant architecture

Initial approach: shared PostgreSQL database and shared tables with mandatory `tenant_id` on tenant-owned records, combined with PostgreSQL Row-Level Security (RLS).

Requirements:
- Resolve tenant context from authenticated membership and validated request context.
- Never trust a client-supplied tenant ID without membership authorization.
- Set tenant context safely for each database transaction/request.
- Ensure connection pooling cannot leak tenant session context.
- Apply RLS policies to tenant-owned tables.
- Use composite foreign keys or equivalent constraints to prevent cross-tenant references.
- Scope object-storage keys by tenant and verify access in the backend.
- Scope cache keys, background jobs, exports and search queries by tenant.
- Add negative tests that attempt cross-tenant reads, updates, deletes, exports and file downloads.
- Platform-level operations must use separate explicit privileges and audited code paths.

For higher-isolation customers, support a future deployment profile with a dedicated database and/or dedicated storage. Do not promise this feature until implemented and tested.

## 6. API design

- Version API under `/api/v1`.
- Use REST conventions and consistent resource naming.
- Use Pydantic request and response models.
- Use standard pagination (`limit`, `offset` or cursor-based pagination) with bounded maximums.
- Validate sorting fields against allowlists.
- Return consistent error structures without leaking stack traces or secrets.
- Generate OpenAPI documentation.
- Use idempotency keys for selected retry-sensitive create operations when needed.
- Apply rate limiting at the edge and/or application layer.
- Do not expose internal database identifiers or storage paths unnecessarily.

Example endpoint groups:
- `/api/v1/organizations`
- `/api/v1/users`
- `/api/v1/frameworks`
- `/api/v1/requirements`
- `/api/v1/controls`
- `/api/v1/assessments`
- `/api/v1/risks`
- `/api/v1/evidence`
- `/api/v1/documents`
- `/api/v1/audits`
- `/api/v1/findings`
- `/api/v1/actions`
- `/api/v1/dashboard`

## 7. Data and event handling

PostgreSQL is the source of truth. Use explicit transactions for related state changes.

For important domain changes, create an internal event/outbox record in the same transaction. Background workers may process notifications, report generation and future integrations from the outbox. Workers must revalidate tenant context and permissions where relevant.

Do not introduce a message broker in the MVP unless a demonstrated need exists. Redis-backed jobs are sufficient initially.

## 8. Evidence and document architecture

- File bytes live in private object storage.
- PostgreSQL stores metadata, object key, checksum, size, MIME type, owner, tenant, status and relationships.
- Generate short-lived signed download links only after backend authorization, or stream files through an authorized endpoint.
- Validate extension, MIME type and file signature where practical.
- Enforce file size limits.
- Quarantine or scan uploads before making them available, where scanning infrastructure exists.
- Never execute uploaded files.
- Do not trust filenames; generate storage object keys.
- Record upload, review, download, replacement and deletion/archive events.
- Use version records rather than silently overwriting evidence.
- Define retention and deletion behavior before production use.

## 9. Reporting architecture

Dashboard aggregates must be computed from persisted records and scoped to the current tenant and permissions.

For MVP:
- Use optimized SQL queries and indexes.
- Avoid unbounded in-memory aggregation.
- Provide drill-down links to source records.
- Label sample/demo data.
- Include “data last updated” where useful.
- Show Not Assessed / Unknown separately from Compliant.

PDF/CSV exports must apply the same authorization and tenant filtering as the UI and be logged.

## 10. AI architecture (future-ready seam)

Do not make an LLM mandatory for the core application.

Create provider interfaces for:
- text generation
- embeddings
- document extraction
- retrieval

AI orchestration must:
- Check user permissions before retrieving records.
- Filter retrieval by tenant and access rights.
- Treat uploaded documents and retrieved content as untrusted data.
- Defend against prompt injection in documents.
- Cite source documents and record identifiers in generated answers.
- Record provider/model/version and prompt/template version where appropriate.
- Require human approval for business-state changes and external communications.
- Avoid sending sensitive data to an external provider unless explicitly approved and configured.

## 11. Observability and operations

- Structured application logs with request/correlation IDs.
- Never log passwords, tokens, secrets, file contents or unnecessary personal data.
- Health and readiness endpoints.
- Metrics for request latency, errors, job failures and database health.
- Centralized error handling.
- Backup and restore instructions.
- Database migration strategy.
- Operational runbook for deployment, rollback and recovery.

## 12. Architecture decision records

Create ADRs for material choices:
- ADR-001 Modular monolith.
- ADR-002 Shared database multi-tenancy with RLS.
- ADR-003 OIDC identity integration.
- ADR-004 S3-compatible private evidence storage.
- ADR-005 Provider-independent AI abstraction.
- ADR-006 Environment-independent deployment profiles.

Any deviation must include rationale, impact and migration considerations.
