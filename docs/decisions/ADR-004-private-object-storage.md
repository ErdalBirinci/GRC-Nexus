# ADR-004: Use private S3-compatible object storage behind an adapter

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owners:** GRC Nexus engineering

## Context

Evidence and controlled documents need private file storage. PostgreSQL should hold metadata,
relationships and version records, not large file bytes. Development needs a local storage
service, while deployments need a portable private object store. Uploaded files are untrusted
input and must never be publicly reachable or executed.

The Architecture requires an S3-compatible adapter and allows MinIO for local development. The
Security Model requires authorization before every download and append-only version history.

## Decision

- Define a private object-storage adapter interface. The first implementation targets
  S3-compatible storage; MinIO is the local development profile in Phase 4.
- PostgreSQL stores file metadata, tenant, owner, object key, size, detected MIME type, SHA-256
  checksum, version number, status and relationships. It does not store public URLs.
- Generate random object keys and include tenant context in the key structure. Never use a
  user-supplied filename as a storage path.
- Keep buckets private. Downloads pass through an authorized API endpoint or a very short-lived
  signed URL created only after backend permission checks.
- Replacing a file creates a new version record and a new object key. Prior version metadata is
  preserved.
- Validate size, file type and file signature. Never trust the extension alone. Serve downloads
  with `Content-Disposition: attachment` and safe headers. Never render uploaded active content
  inline by default.
- Show scan state honestly. If no malware scanner is configured, record `not_scanned` or an
  equivalent state and never display “scanned”.
- Audit upload, review, download, replacement, archive and deletion actions.
- Define retention and deletion behavior before production use.

Phase 0 does not implement the adapter, storage service or upload endpoints. No bucket is created
and no file can be uploaded.

## Consequences

- File bytes and metadata have separate lifecycles and backup needs.
- A guessed object key does not give access, because the storage bucket is private and the API
  resolves authorized metadata first.
- An extra storage dependency is needed in Phase 4; it is intentionally absent from the Phase 0
  Compose profile.
- Object-store versioning does not replace application version records.

## Alternatives considered

- **Store files in PostgreSQL:** rejected for backup size, streaming and storage-provider
  portability.
- **Public buckets with unguessable URLs:** rejected because URLs leak through logs, browsers and
  sharing, and revocation is weak.
- **Local filesystem in production:** rejected as the default because multi-instance deployments
  and private object storage are expected.
- **Inline browser preview for all uploads:** rejected because active content increases risk.

## Follow-up

- Add the adapter and MinIO profile in Phase 4.
- Add authorization tests for guessed IDs, guessed keys, wrong tenant and missing permission.
- Add a malware-scanner integration only when an approved scanner is available.
