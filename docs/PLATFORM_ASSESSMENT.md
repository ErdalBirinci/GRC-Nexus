# GRC Nexus — Existing Platform Assessment & Consolidation Matrix

**Date:** 2026-12-26  
**Scope:** Assessment of the existing GRC Nexus repository against the consolidation and expansion
brief (unified GRC ecosystem, Privacy, AI Governance, Automation, Regulatory Intelligence, i18n,
landing page, hybrid deployment). This is an inventory and gap record, not a completion claim.

## 1. Method

The repository was inspected before changes: FastAPI modular monolith under `apps/api/app/modules`,
React/TypeScript web app under `apps/web/src`, PostgreSQL migrations `0001`–`0026`, synthetic seed
manifests, forced PostgreSQL RLS on all tenant tables, shared tenant context, RBAC permissions,
append-only audit events, notifications/approvals, private evidence storage, reporting, backup
scripts, monitoring examples and CI (lint, type-check, unit, PostgreSQL integration, Playwright,
Compose smoke, Trivy, Gitleaks).

**Preserved architectural decisions:** modular monolith, multi-tenant PostgreSQL with forced RLS,
FastAPI + SQLAlchemy async, React + TanStack Query, versioned `/api/v1`, server-side permissions,
provider-neutral AI boundary disabled by default, synthetic-only seed data, no external
certification or compliance claims. No existing module was removed or renamed.

## 2. Inventory classification

| class | Meaning | Examples in this repository |
| --- | --- | --- |
| A — Implemented | UI, API, persistence, RLS, permissions, audit and tests | Organizations/memberships/roles, ISMS controls/mappings/assessments/SoA, risk register and treatments, evidence and controlled documents, audits/findings/corrective actions (with two-person closure approval), assets, vendors and assessments, notifications/approvals, reports/dashboard, integration hub (generic-rest live with OAuth2 client credentials, pagination, rate limiting/429 retry and normalization; others simulation), upload quarantine, backups/monitoring scripts |
| B — Partially implemented | Real core exists, several brief capabilities are missing | Policies (controlled documents with versions/approval; no acknowledgement or exception workflow), remediation (unified SLA escalation scan; preventive actions and automated notifications remain), audit (plans, tests, findings, actions; no annual audit plan, checklist templates or dossier export), identity (users, roles, invitations, OIDC; no access reviews/JML), AI (provider-neutral drafting boundary; no Copilot or execution agents), ISMS (catalog with ISO/IEC 27001:2022 clause and Annex A titles, versioning and mapping approval; no management review or automated control testing), independent audit shipping (ADR-009 outbox + shipper; no external append-only collector provisioned) |
| C — Designed only | Architecture/design exists, no implementation | NIS2 applicability engine and GRC Copilot |
| D — Missing | No implementation | NIS2 workspace, cybersecurity posture, M365/cloud/SAP governance, business continuity, public landing page, audit dossier export, customer offboarding, full 7-language localization |
| E — Needs architectural improvement | Works but should be generalized for the full brief | Framework/control catalog (versioned metadata, cross-mapping approval and ISO/IEC 27001:2022 clause/Annex A title catalog added; the two synthetic demo baselines remain); risk engine is not yet reusable by privacy/AI/vendor domains; portfolio reporting has no legal entity/business unit dimensions; scheduled invitation email stays in-process while other jobs use the worker |
| F — Duplicate/overlap | Nothing to merge now | No duplicate GRC engines found; shared context, audit, notifications and storage are already reused by modules |

## 3. Current vs target module matrix

| Domain | Existing status | Required changes | Shared dependencies | Priority |
| --- | --- | --- | --- | --- |
| Audit Management | B — plans, scopes, tests, findings, actions; no audit universe, checklists, interviews, dossier | Audit templates, observations, closures/reporting | AuditCore, evidence ledger, remediation, reporting | High |
| ISMS / ISO management | B — ISO/IEC 27001:2022 title catalog plus synthetic baselines/controls/SoA/assessments | Versioned standards metadata/traceability, management review, certification readiness | Framework engine, controls, evidence, risk | High |
| Cybersecurity posture | D | Asset/attack-surface inventory, findings, CVSS context, authorized scanner connectors | Assets, risks, evidence, integrations, remediation | Medium |
| Third-party risk | B — register, assessments, criticality, owner | Questionnaires, DPA/subprocessor/transfer data, continuous monitoring, lifecycle | Vendors, privacy, evidence, remediation, integrations | High |
| NIS2 / regulatory compliance | D (only synthetic frameworks) | Applicability by jurisdiction/sector, regulatory requirements, gap assessment | Framework engine, privacy, controls, risks | High |
| Privacy & GDPR | B+ (RoPA, DPIA, DSR, breach, transfer, consent registers, evidence links, SLA scan) | DPA/templates, DPO workflows, automated regulatory notifications | Vendors, evidence, controls, risks, documents, audit, reporting, remediation | High |
| Automation & orchestration | B+ (templates, manual/retry/sync triggers, scheduled triggers, durable `job_queue` and worker) | Approval/human tasks, branching/parallel steps, external actions | Integrations, notifications, audit, approvals, identity | Medium |
| AI governance | C (manual AI system register with lifecycle, risk classification, screening, oversight; governance.read/manage) | Automated incident workflow, ISO 42001 mapping, model evaluation evidence | Frameworks, risks, vendors, evidence, policies | High |
| Identity & access governance | B — identity/auth/admin only | Access inventory, reviews, JML, SoD, dormant/excess access detection | Identity, integrations, remediation, evidence | Medium |
| Microsoft 365 governance | D | Authorized Graph/Intune/Defender/Purview/Sentinel connectors and evidence | Integration hub, controls, evidence | Medium |
| Cloud security | D — cloud asset type only | AWS/Azure/GCP inventory, posture, IAM/storage/logging checks | Integration hub, assets, risks, evidence | Medium |
| SAP governance | D | SAP system/role/SoD assessment workspace | Controls, identity, evidence | Low |
| Business continuity | D — backup scripts only | BIA, RTO/RPO, plans, exercises, findings | Risk, vendors, incidents, reporting | Medium |
| Control management | B+ (catalog, mappings, assessments, SoA, framework versioning, cross-framework mapping approval) | Automated control testing/drift | Framework engine, evidence, monitoring | High |
| Policy operations | B — controlled documents, versions, approval, review-due | Acknowledgements, exceptions, templates, policy gap analysis | Documents, AI boundary, controls | Medium |
| Regulatory intelligence | C (manual regulatory update register with impact/status/framework link) | Automated source feeds, legal applicability rules | Framework engine, controls, risks, tasks | High |
| Evidence automation | B+ (private versions, SHA-256, review, ledger links to risk/audit/vendor/activity) | Automated collection, dossier export | Storage, integrations, controls, audits | High |
| Continuous control monitoring | B — manual control assessments only | Scheduled/automated tests, drift detection, results history | Integrations, evidence, findings | Medium |
| Remediation management | B+ (findings, corrective actions, due dates, two-person closure approval, unified SLA escalation scan) | Preventive actions, cross-module intake, automated notifications | AuditCore, controls, risks, notifications, remediation | High |
| Vendor monitoring (VendorPulse) | B — manual assessments and review dates | Certification/contract expiry alerts, reassessment triggers | Vendors, notifications, automation | Medium |
| Automation engine | B+ (templates, triggers, executions, retry, scheduled runs, durable job queue/worker) | Approvals, branching/parallel steps, external actions, workflow versioning | Events, integrations, notifications, approvals, scripts | High |
| AI agents / Audit Agent | B — one draft endpoint with citations; disabled provider | Agent definitions, tool permissions, executions, human approval, grounded RAG | AI boundary, permissions, audit | Medium |
| GRC Copilot | D | Permission-aware tools, citations, confirmations, history | AI boundary, search, modules | Medium |
| Portal | D | 3D public landing page, pricing/contact, sign-up journey | Auth, public site | Medium |
| i18n | C (shell/navigation/common `en`/`tr` catalog and language toggle; module pages English, no native mobile app) | Module translation, localized dates/numbers, mobile packaging | Frontend architecture | Medium |
| Import/export | B (CSV exports/PDF, controls/risks CSV import with dry-run/errors, XLSX templates and exports) | Import coverage for other registers, offboarding export | All modules | Medium |
| Global search | C (permission-filtered bounded `/api/v1/search` across registers and `/search` page) | Full-text ranking/indexing | Tenant context, indexes | Medium |

## 4. Architecture and data-model gap analysis

- **Shared engines:** risk, control, evidence, audit and remediation logic currently live in
  domain services and are reused only indirectly. Extracting platform-wide domain service interfaces
  remains necessary before privacy/AI/cloud domains write directly to shared engines.
- **Organization hierarchy:** tenants exist; legal entities and business units do not. Reporting
  filters by those dimensions are not possible yet.
- **Framework versioning:** requirements have source/version labels but no framework version,
  publication/effective dates, applicability conditions and cross-framework mapping review workflow.
- **Evidence ledger:** evidence links to controls through audit tests/actions and through
  `evidence_links`; the shared link table also covers risks, vendors, processing activities,
  audits and framework requirements. Links to multiple controls/requirements are stored as
  separate link rows, while evidence items keep optional primary control/requirement pointers.
- **Events/workflows:** there is no shared event bus, scheduler or workflow engine; background work
  includes the email outbox/worker, operator CLIs and (follow-up slices) a separate durable job
  worker for scheduled Integration Hub syncs and automation workflows.
- **Privacy entities:** the new slice adds `processing_activities`, `dpias` and
  `data_subject_requests` with tenant-scoped FKs to vendors and memberships, permissions and audit
  events. Consent, transfers, breach records and document analysis remain future work.
- **Privacy:** extended with breach, transfer and consent registers plus evidence links and SLA
  escalation; DPA/template analysis and automated notifications remain absent.
- **i18n:** shell, navigation and common labels use an `en`/`tr` catalog with a persisted
  language toggle; module pages remain inline English and there is no native mobile app.
- **Deployment:** local, staging/preflight and gated production profiles, backups, monitoring
  examples and hybrid deployment notes exist; no production target credentials or infrastructure.

## 5. Migration and backward-compatibility plan

1. Additive Alembic migrations only (`0024_integration_hub` through
   `0036_audit_approval_links`); existing tables, APIs and permissions are unchanged. New
   permissions are additive with default grants for seeded and provisioned tenants. The OAuth
   transaction table is a non-RLS, hash-lookup platform table like `oidc_login_transactions`;
   all tenant data tables keep forced RLS.
2. Every new tenant table enables and forces RLS with `tenant_id = app_current_tenant_id()` and
   composite tenant FKs; runtime DB grants are updated in `db_bootstrap.TABLE_GRANTS`.
3. Synthetic seed manifests are append-only (`phase10-integration-hub` through `phase15-action-approval-grants`); existing manifests keep their checksums.
4. Future modules follow the same slice: shared tables first, module workspace second, tests and
   docs last. Cross-framework mapping and event/workflow extraction should be designed before
   adding domains that depend on them.

## 6. Implementation roadmap (next slices)

1. ~~Action closure approval beyond completion and extra dashboard widgets.~~ Implemented 2026-12-27 (`0037_action_closure_approval`, seed manifest `phase15-action-approval-grants`, dashboard approvals/SoA/remediation widgets and drill-down filters).
2. Automation engine remainder (scheduled/event triggers, approval and human-task steps,
   branching/parallel steps, external actions, dedicated worker); foundation slice implemented.
3. Policy operations extensions and Privacy remainder (consent, transfers, breach register).
4. Regulatory Intelligence and AI Governance registers on the versioned framework engine.
5. Regulatory/NIS2 applicability, Identity access reviews, continuous monitoring connectors.
6. Global search, import/export (CSV/XLSX), i18n framework and public landing page.
7. Full provider connectors, Copilot tool layer, dossier exports and hybrid deployment packaging.

## 7. Progress log

- 2026-12-26: Assessment recorded. Integration Hub slice added (`0024_integration_hub`,
  `/integrations`, tests). Privacy Operations slice added (`0025_privacy_operations`, `/privacy`,
  processing activities, DPIAs, data subject requests, tests). Automation Engine foundation slice
  added (`0026_automation_engine`, `/automations`, templates, workflows, logged runs, retry, sync
  triggers, tests). Remaining modules listed above are **not implemented**.
- 2026-12-26: Follow-up slices added (`0027_privacy_extensions`, `0028_evidence_links`,
  `0029_remediation_sla`, `0030_durable_jobs`, `0031_framework_versioning`,
  `0032_governance_registers`, `0033_audit_shipping`, `0034_key_rotation`,
  `0035_oauth_authorization_code`, `0036_audit_approval_links`): privacy registers and
  DSR due_days, evidence links (controls and framework requirements added in `0036`), audit plan
  approval (two-person decision before start, `0036`),
  remediation SLA, scheduled jobs/worker, framework versioning and mapping approval, AI
  governance/regulatory registers, audit outbox shipper, key rotation, search/import/export,
  partial `en`/`tr` shell i18n and operation metrics. Generic REST connector framework added:
  OAuth2 client-credentials and authorization-code consent (PKCE S256, single-use state,
  encrypted tokens and refresh), bounded pagination, per-run rate limiting with 429 retry and
  shared canonical normalization. Mobile accessibility smoke checks cover `/governance`,
  `/remediation` and `/search`. Still deferred: provider-specific live connectors, advanced OAuth
  lifecycle features (discovery, dynamic client registration, revocation, introspection,
  per-user consent), automated regulatory feeds, analysis/notifications, approvals and external
  workflow actions, full translation/mobile app and a provisioned audit collector.
- 2026-12-27: Next-step item 2 started. Seed manifest `phase14-iso27001-catalog` adds the global
  ISO/IEC 27001:2022 framework with 116 requirements: 23 management clauses (4.1 to 10.2) and all
  93 Annex A controls (A.5.1 to A.8.34) by theme. It stores reference codes and titles only; no
  standard text is reproduced. SoA entries for both demo tenants now include these requirements as
  `not_assessed`. Still deferred in this area: ISO/IEC 27002 guidance, framework version rows
  for the catalog, management review and certification readiness reporting.
- 2026-12-27: Next-step item 4 implemented (`0037_action_closure_approval`, seed manifest
  `phase15-action-approval-grants`). Corrective action closure now goes through
  `pending_approval` and a second person holding `action.approve` (Organization Administrator
  and Auditor by default); direct completion returns HTTP 409, pending actions are locked,
  rejection needs a note and returns to `in_progress`, and self-approval returns HTTP 403.
  The executive dashboard adds approvals queue, SoA summary and remediation escalation widgets
  with `pending_approval` (audits) and `pending_closure` (actions) drill-down filters; CSV and
  PDF exports and metric definitions include the new fields.
