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
| A — Implemented | UI, API, persistence, RLS, permissions, audit and tests | Organizations/memberships/roles, ISMS controls/mappings/assessments/SoA, risk register and treatments, evidence and controlled documents, audits/findings/corrective actions, assets, vendors and assessments, notifications/approvals, reports/dashboard, integration hub (generic-rest live, others simulation), upload quarantine, backups/monitoring scripts |
| B — Partially implemented | Real core exists, several brief capabilities are missing | Policies (controlled documents with versions/approval; no acknowledgement or exception workflow), remediation (corrective actions; no unified CAPA/SLA escalation engine), audit (plans, tests, findings, actions; no annual audit plan, checklist templates or dossier export), identity (users, roles, invitations, OIDC; no access reviews/JML), AI (provider-neutral drafting boundary; no Copilot or execution agents), ISMS (synthetic catalog; no ISO 27001 Annex A full content or management review) |
| C — Designed only | Architecture/design exists, no implementation | Independent append-only audit-log shipping (ADR-009) |
| D — Missing | No implementation | NIS2 workspace, AI governance, cybersecurity posture, M365/cloud/SAP governance, business continuity, regulatory intelligence, GRC Copilot, global search, i18n (7 languages), public landing page, audit dossier export, CSV/XLSX import, customer offboarding |
| E — Needs architectural improvement | Works but should be generalized for the full brief | Framework/control catalog (synthetic only, no versioned framework metadata/effective dates and cross-framework mapping approval workflow); risk engine is not yet reusable by privacy/AI/vendor domains; portfolio reporting has no legal entity/business unit dimensions; jobs run in-process or as operator CLI |
| F — Duplicate/overlap | Nothing to merge now | No duplicate GRC engines found; shared context, audit, notifications and storage are already reused by modules |

## 3. Current vs target module matrix

| Domain | Existing status | Required changes | Shared dependencies | Priority |
| --- | --- | --- | --- | --- |
| Audit Management | B — plans, scopes, tests, findings, actions; no audit universe, checklists, interviews, dossier | Audit templates, observations, closures/reporting | AuditCore, evidence ledger, remediation, reporting | High |
| ISMS / ISO management | B — synthetic framework/requirements/controls/SoA/assessments | Versioned standards metadata/traceability, management review, certification readiness | Framework engine, controls, evidence, risk | High |
| Cybersecurity posture | D | Asset/attack-surface inventory, findings, CVSS context, authorized scanner connectors | Assets, risks, evidence, integrations, remediation | Medium |
| Third-party risk | B — register, assessments, criticality, owner | Questionnaires, DPA/subprocessor/transfer data, continuous monitoring, lifecycle | Vendors, privacy, evidence, remediation, integrations | High |
| NIS2 / regulatory compliance | D (only synthetic frameworks) | Applicability by jurisdiction/sector, regulatory requirements, gap assessment | Framework engine, privacy, controls, risks | High |
| Privacy & GDPR | B (new slice added in this change: RoPA, DPIA, DSR) | Consent/LIA, transfer register, breach readiness, DPA/templates, DPO workflows, full evidence graph | Vendors, evidence, controls, risks, documents, audit, reporting | High |
| Automation & orchestration | B (new foundation slice: templates, manual runs, retry, sync triggers) | Scheduled/event triggers, approval/human tasks, branching/parallel steps, external actions, dedicated worker | Integrations, notifications, audit, approvals, identity | Medium |
| AI governance | D | AI system/use-case inventory, AI Act screening, ISO 42001 mapping, incidents | Frameworks, risks, vendors, evidence, policies | High |
| Identity & access governance | B — identity/auth/admin only | Access inventory, reviews, JML, SoD, dormant/excess access detection | Identity, integrations, remediation, evidence | Medium |
| Microsoft 365 governance | D | Authorized Graph/Intune/Defender/Purview/Sentinel connectors and evidence | Integration hub, controls, evidence | Medium |
| Cloud security | D — cloud asset type only | AWS/Azure/GCP inventory, posture, IAM/storage/logging checks | Integration hub, assets, risks, evidence | Medium |
| SAP governance | D | SAP system/role/SoD assessment workspace | Controls, identity, evidence | Low |
| Business continuity | D — backup scripts only | BIA, RTO/RPO, plans, exercises, findings | Risk, vendors, incidents, reporting | Medium |
| Control management | A/B — catalog, ownership, mappings, assessments, SoA; no versioning/cross-framework reuse workbench | Cross-framework mapping rationale/approval, control tests and drift | Framework engine, evidence, monitoring | High |
| Policy operations | B — controlled documents, versions, approval, review-due | Acknowledgements, exceptions, templates, policy gap analysis | Documents, AI boundary, controls | Medium |
| Regulatory intelligence | D | Versioned regulatory updates, source metadata, impact records, owners | Framework engine, controls, risks, tasks | High |
| Evidence automation | B — private versions, SHA-256, review, mappings, expiry; no automated collection or multi-control links | Automated requests/collection, evidence ledger links to risk/audit/vendor/activity, dossier export | Storage, integrations, controls, audits | High |
| Continuous control monitoring | B — manual control assessments only | Scheduled/automated tests, drift detection, results history | Integrations, evidence, findings | Medium |
| Remediation management | B — findings, corrective actions, due dates, closure review | Unified CAPA register, SLA escalation, preventive actions, cross-module intake | AuditCore, controls, risks, notifications | High |
| Vendor monitoring (VendorPulse) | B — manual assessments and review dates | Certification/contract expiry alerts, reassessment triggers | Vendors, notifications, automation | Medium |
| Automation engine | D | Workflow definitions/versions/templates, triggers, actions, approvals, executions, retry/dead-letter | Events, integrations, notifications, approvals, scripts | High |
| AI agents / Audit Agent | B — one draft endpoint with citations; disabled provider | Agent definitions, tool permissions, executions, human approval, grounded RAG | AI boundary, permissions, audit | Medium |
| GRC Copilot | D | Permission-aware tools, citations, confirmations, history | AI boundary, search, modules | Medium |
| Portal | D | 3D public landing page, pricing/contact, sign-up journey | Auth, public site | Medium |
| i18n | D (English only, no i18n framework) | Seven locales, extraction of hardcoded strings, localized dates/numbers | Frontend architecture | Medium |
| Import/export | B — CSV exports, PDF dashboard, no import/XLSX | Import wizard/validation, XLSX, offboarding export | All modules | Medium |
| Global search | D | Permission-scoped cross-module search | Tenant context, indexes | Medium |

## 4. Architecture and data-model gap analysis

- **Shared engines:** risk, control, evidence, audit and remediation logic currently live in
  domain services and are reused only indirectly. Extracting platform-wide domain service interfaces
  remains necessary before privacy/AI/cloud domains write directly to shared engines.
- **Organization hierarchy:** tenants exist; legal entities and business units do not. Reporting
  filters by those dimensions are not possible yet.
- **Framework versioning:** requirements have source/version labels but no framework version,
  publication/effective dates, applicability conditions and cross-framework mapping review workflow.
- **Evidence ledger:** evidence links to controls through audit tests/actions; links to risks,
  vendors and processing activities are not first-class tables yet.
- **Events/workflows:** there is no shared event bus, scheduler or workflow engine; background work
  is limited to email outbox/worker and operator CLIs.
- **Privacy entities:** the new slice adds `processing_activities`, `dpias` and
  `data_subject_requests` with tenant-scoped FKs to vendors and memberships, permissions and audit
  events. Consent, transfers, breach records and document analysis remain future work.
- **i18n:** interface strings are inline English text; no translation catalog exists.
- **Deployment:** local, staging/preflight and gated production profiles, backups, monitoring
  examples and hybrid deployment notes exist; no production target credentials or infrastructure.

## 5. Migration and backward-compatibility plan

1. Additive Alembic migrations only (`0024_integration_hub`, `0025_privacy_operations`,
   `0026_automation_engine`); existing tables, APIs and permissions are unchanged. New
   permissions are additive with default grants for seeded and provisioned tenants.
2. Every new tenant table enables and forces RLS with `tenant_id = app_current_tenant_id()` and
   composite tenant FKs; runtime DB grants are updated in `db_bootstrap.TABLE_GRANTS`.
3. Synthetic seed manifests are append-only (`phase10-integration-hub`,
   `phase11-privacy-operations`, `phase12-automation-engine`); existing manifests keep their
   checksums.
4. Future modules follow the same slice: shared tables first, module workspace second, tests and
   docs last. Cross-framework mapping and event/workflow extraction should be designed before
   adding domains that depend on them.

## 6. Implementation roadmap (next slices)

1. Shared framework/control mapping versioning and evidence link tables.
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
