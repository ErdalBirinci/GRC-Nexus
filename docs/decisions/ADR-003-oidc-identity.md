# ADR-003: Use an OIDC-compatible identity seam

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

Deploying organizations will use different identity providers. GRC Nexus must not implement
password hashing, password reset or token issuance itself. Local development needs a simple way to
work before an identity provider is configured, and that mode must never become an accidental
production login path.

The Security Model requires OIDC authorization code flow with PKCE, strict token validation,
secure sessions and a development-only authentication mode that is disabled in production.

## Decision

- Keep identity integration behind an OIDC-compatible interface. Production login will use an
  external provider.
- For browser login, use the authorization code flow with PKCE. Validate issuer, audience,
  signature, expiry, nonce and redirect URI.
- Application authorization remains in the GRC Nexus backend. Identity-provider groups or claims
  do not replace tenant-scoped permissions.
- Do not store access tokens in browser local storage. Use secure, HttpOnly, SameSite cookies for
  server-managed sessions, with CSRF protection for state-changing requests.
- Keep local development authentication in an isolated adapter. It is allowed only when
  `AUTH_MODE=dev` and `APP_ENV` is `local` or `test`. Configuration validation rejects this
  combination in staging and production, including when values come from environment variables.
- Record authentication success, failure, logout, deactivation and role changes as audit events
  once the identity module exists.

Phase 0 provides only configuration (`AUTH_MODE=disabled` by default) and the production guard.
It has no login endpoint, token handling or session code. Identity endpoints and OIDC validation
arrive in Phase 1.

## Consequences

- The product does not carry the risk of custom password cryptography.
- Each deployment must configure an approved identity provider for production.
- Tests need a development adapter and a fake or test OIDC provider seam.
- The production guard must be tested as security-critical configuration logic.

## Alternatives considered

- **Local password database for all modes:** rejected because it adds credential storage, reset
  flows, MFA and breach risk outside the product focus.
- **Trusting identity-provider roles as final authorization:** rejected because permissions must
  be evaluated in the active tenant membership.
- **Development authentication compiled into production builds:** rejected. Runtime configuration
  guards are easier to test, and development login remains disabled by default.

## Follow-up

- Implement the identity module, OIDC adapter and session handling in Phase 1.
- Add tests for issuer, audience, signature, expiry, nonce and redirect validation.
- Document identity-provider setup for each supported deployment profile.
