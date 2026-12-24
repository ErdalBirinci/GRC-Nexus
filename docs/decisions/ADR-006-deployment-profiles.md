# ADR-006: Use environment-independent deployment profiles

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

GRC Nexus must run in local development first and later in approved private or managed
environments. The product must not depend on one cloud provider or require Kubernetes for every
deployment. Local development should be reproducible without real credentials, and production
secrets must stay outside the repository.

The Technical Architecture defines Docker Compose for local development, a modular monolith and
environment-based configuration.

## Decision

- Build deployable API and web container images from the repository.
- Use Docker Compose for the local profile. PostgreSQL runs locally; the web container serves
  static assets and proxies only `/api/v1/*` to the API.
- Read all environment-specific settings from environment variables or mounted secrets. Commit
  only `.env.example` with non-secret local placeholders.
- Keep provider-specific services behind adapters: identity through OIDC, file storage through
  the S3-compatible interface, and optional cache or queue services behind explicit interfaces.
- Do not make Kubernetes mandatory. Deployment manifests for target environments will be
  documented separately when approved.
- Start application containers as non-root users where practical. Bind local Compose ports to
  `127.0.0.1`. Do not bake secrets into images.
- Treat Redis, background workers, object storage and an external identity provider as services
  added only when a phase needs them. Phase 0 needs only PostgreSQL.

## Consequences

- The same API and web images can run locally and in a target environment with different
  configuration.
- A production deployment still needs a reverse proxy with TLS, secret management, backup,
  monitoring, network controls and an approved identity provider. Compose is not a production
  architecture.
- More than one deployment profile means more documentation and configuration tests.
- Delaying optional services keeps the Phase 0 footprint small, but later phases must add their
  own local profiles and health checks.

## Alternatives considered

- **Cloud-managed services tied to one provider:** rejected because it weakens portability.
- **Kubernetes as the only local run path:** rejected because it slows developer setup and is
  not required for the MVP.
- **Separate Compose files per developer:** rejected to keep a clean checkout reproducible.

## Follow-up

- Document each approved deployment profile in `docs/DEPLOYMENT.md`.
- Add service-specific profiles and health checks as phases introduce them.
- Keep `.env.example` free of real credentials.
