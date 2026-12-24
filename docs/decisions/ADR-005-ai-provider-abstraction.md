# ADR-005: Keep AI optional behind a provider-neutral boundary

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

AI features are future scope. GRC Nexus may later offer summarization, drafting and retrieval
help, but compliance decisions must remain with authorized humans. An AI provider must not become
a mandatory dependency for the core product, and prompt-injection or data-leak risks must be
handled deliberately.

The Architecture defines provider interfaces for text generation, embeddings, document
extraction and retrieval. The Security Model requires permission-aware retrieval, citations,
provenance and human approval.

## Decision

- AI is disabled by default and is not part of the MVP.
- Define provider-neutral interfaces for text generation, embeddings, document extraction and
  retrieval when the AI phase starts. Do not import a provider SDK into domain services.
- Before any retrieval, enforce the current user's permissions and filter every query by tenant
  and authorized record access.
- Treat uploaded files and retrieved text as untrusted data. Defend against prompt injection and
  never execute instructions found in documents that conflict with system policy.
- Generated output is a draft or recommendation. It must cite source records and documents.
- Any change to a business record, approval, communication or compliance status requires an
  authorized human action. AI must not approve risk acceptance, close findings, mark controls
  compliant or send external messages on its own.
- Log provider, model, template version, source references and approval state. Avoid retaining
  unnecessary sensitive prompt content.
- Do not send tenant data to an external model provider unless the organization has explicitly
  approved and configured that provider and data policy.

Phase 0 implements no AI interface code and no model configuration.

## Consequences

- The core product stays usable without AI credentials or network access to a model provider.
- AI features will need their own threat model update, data-flow review and tests.
- Provider replacement is possible without changing domain rules, though evaluation must be
  repeated after a provider change.
- Some helpful automation is delayed, by design, until permissions and audit controls are mature.

## Alternatives considered

- **Direct provider calls in feature code:** rejected because it couples domains to one vendor
  and scatters data-policy checks.
- **Autonomous agents that update records:** rejected because accountability and approval would
  be unclear.
- **Enabling AI by default when a key exists:** rejected. Explicit configuration and approval
  are required.

## Follow-up

- Create the provider interfaces only when an AI phase is approved.
- Update the threat model before any external provider receives data.
- Add tests for cross-tenant retrieval, unauthorized source access and approval enforcement.
