# ADR-008: Upload quarantine flow for infected files

- **Status:** Accepted and implemented (migration `0023_upload_quarantine`)
- **Date:** 2026-12-26
- **Context:** Phase 8 security gates
- **Related:** [ADR-004](ADR-004-private-object-storage.md), [SECURITY_MODEL.md](../SECURITY_MODEL.md), [THREAT_MODEL.md](../THREAT_MODEL.md)

## Context

Evidence and document uploads pass a fail-closed malware scanner before they are written to the
normal version store. Before this change an infected upload returned HTTP 422 and left no trace:
operators could not see what was rejected, and there was no isolated storage area for the bytes.
Retaining infected bytes in the normal evidence/document prefix would mix hostile content with
trusted versions and make accidental download too easy.

## Decision

Keep the existing fail-closed rejection, and add an explicit quarantine path that is separate from
normal upload storage and normal version tables.

1. **Scan decision.** `app.core.malware.inspect_upload` returns `clean`, `not_scanned` or
   `infected` plus an optional scanner signature. A scanner error still returns HTTP 503
   (`malware_scanner_unavailable`) and nothing is stored. Evidence and document services
   quarantine infected files and then return HTTP 422.
2. **Isolated storage.** Infected bytes are written through the existing private storage adapter
   under the server-generated key `quarantine/{tenant_id}/{quarantine_id}`. They never enter the
   evidence or document prefix, are not linked to a version, and have no download endpoint.
3. **Metadata register.** A new tenant-scoped table `quarantined_uploads` (migration
   `0023_upload_quarantine`, RLS forced) records:
   - `id`, `tenant_id`, `source_type` (`evidence` | `document`), `source_id`;
   - `filename`, `content_type`, `size_bytes`, `sha256`, nullable `signature`;
   - `storage_key` (unique), `status` (`quarantined` | `purged`);
   - `uploaded_by_membership_id`, `created_at`, `updated_at`;
   - `purged_at`, `purged_by_membership_id` (must be set together).
   The runtime role receives only `SELECT, INSERT, UPDATE`; rows are not deleted by the
   application.
4. **Upload behavior.** When `inspect_upload` reports `infected`, the evidence/document service
   calls `quarantine_infected_upload` before returning HTTP 422 `malware_detected`. The helper
   runs before any upload writes, discards the open read transaction, and commits only its own
   quarantine row and `upload.quarantined` audit event. If this sequence fails, it rolls back,
   attempts blob cleanup, logs a cleanup failure with the error class only, and returns HTTP 503
   `service_unavailable` instead of claiming the file was safely handled. The scanner signature
   is retained in the register and audit metadata but is not returned in the 422 response.
5. **Administration API.** Under `/api/v1/organizations/{organization_id}/quarantine`:
   - `GET /` lists register rows (`status=quarantined|purged|all`, `limit` 1–100, `offset`),
     requires `quarantine.read`. It returns metadata only, never `storage_key` or file bytes.
   - `POST /{quarantine_id}/purge` requires `quarantine.manage`, deletes the blob through the
     storage adapter, marks the row `purged` with actor/time, records `quarantine.purged`, and
     commits. A repeated purge returns HTTP 409. A storage failure returns HTTP 503 and leaves the
     row `quarantined`.
6. **Permissions and seed.** New permissions `quarantine.read` and `quarantine.manage` are in the
   catalog. Organization Administrator gets both; Auditor gets read. Existing databases receive
   the grants from the migration; the seed manifest `phase9-upload-quarantine` (`phase9.1`)
   grants them on clean installs without changing earlier manifest checksums.
7. **Audit.** `upload.quarantined` stores source type/id, content type, size and signature (no
   filename, bytes or storage key). `quarantine.purged` stores source type/id and SHA-256. Both
   use the existing post-commit shipping path.

## Consequences

- Malicious uploads are rejected from normal workflows and remain available only to authorized
  administrators for triage and purge.
- The local filesystem adapter and private S3-compatible adapter must include the quarantine
  prefix in backup, access-control and retention planning. Purging removes the blob and keeps the
  register row as an audit trail.
- Quarantine retention and automatic expiry are operational policies, not automated in this
  change. Scan-unavailable requests never write a row or blob.
- Tests cover infected and unavailable uploads for evidence and documents, quarantine listing,
  permission checks, purge/repeat purge, tenant scope and audit events.

## Alternatives considered

- **Discard infected bytes immediately.** Simple, but loses evidence needed for incident triage
  and cannot satisfy retention policy expectations.
- **Store infected bytes as a normal version marked rejected.** Rejected because it widens the
  download and processing surface for hostile content.
- **Move files with a storage lifecycle rule only.** Lifecycle rules cannot record the actor,
  source record, signature or purge decision in the tenant audit trail.
