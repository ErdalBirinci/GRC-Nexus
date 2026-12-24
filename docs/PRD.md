# GRC Nexus — Product Requirements Document (PRD)

**Document status:** Baseline v1.0  
**Product name:** GRC Nexus  
**Product category:** Enterprise GRC, Information Security & Governance Platform  
**Primary language:** English  
**Initial delivery:** Enterprise MVP  
**Deployment strategy:** Hybrid (local development; approved private/managed production environments)  
**Architecture principle:** Multi-tenant-ready, modular monolith, API-first

## 1. Product vision

GRC Nexus is a configurable platform for governing information security, risk, compliance, audits, evidence, privacy, cloud security and AI governance through a connected system of records.

The product must help organizations:
- Understand and communicate their security and compliance posture.
- Maintain traceable relationships between requirements, controls, risks, evidence, audits and remediation actions.
- Reduce duplicated work across frameworks.
- Assign accountability to control owners and risk owners.
- Prepare reliable management and audit reports.
- Establish a foundation for future AI-assisted analysis without delegating compliance decisions to AI.

GRC Nexus is not a certification body, legal adviser, automated compliance guarantee, SIEM, vulnerability scanner or replacement for professional judgement.

## 2. Product principles

1. **Evidence before scores:** Every status and KPI must be traceable to underlying records.
2. **No fabricated compliance:** Missing or unassessed data must be shown as Unknown / Not Assessed, never silently treated as compliant.
3. **Human accountability:** AI may suggest, summarize and draft; authorized humans approve decisions.
4. **Tenant isolation by design:** Every tenant-owned record must be scoped and tested.
5. **Configurable frameworks:** Framework content, versions, mappings and applicability must be maintainable without changing application code.
6. **Auditability:** Important actions must leave attributable audit records.
7. **Deployment portability:** No mandatory dependency on one cloud provider.
8. **Secure defaults:** Least privilege, deny-by-default authorization and safe file handling.
9. **Modular delivery:** Build a coherent MVP before adding every planned domain.
10. **Transparent limitations:** The UI must distinguish configured, assessed, evidenced, approved and verified states.

## 3. Target users and personas

| Persona | Primary goals |
|---|---|
| Platform Administrator | Operate platform-level configuration and tenant provisioning |
| Organization Administrator | Manage organization settings, users and access |
| CISO / Information Security Manager | Govern security posture, ISMS, risks and management reporting |
| GRC Manager | Maintain requirements, controls, assessments, audits and remediation |
| Control Owner | Maintain assigned controls and provide evidence |
| Risk Owner | Assess and treat assigned risks |
| Internal Auditor | Review authorized evidence, test controls and record findings |
| Executive / Read-only Viewer | View approved dashboards and reports |
| Future DPO / Privacy Officer | Manage privacy records, DPIAs and data subject workflows |
| Future AI Governance Manager | Govern AI systems, use cases, risks and oversight |

A user may hold multiple roles. Roles must be assigned within an organization/tenant context.

## 4. MVP scope

### 4.1 Included in MVP

**Enterprise foundation**
- Organization/tenant model.
- User invitation and lifecycle management.
- Authentication integration seam; local development authentication may be used only for development.
- Role-based permissions and tenant-scoped authorization.
- Organization settings.
- Audit event logging.
- Application configuration and health endpoints.
- Responsive English UI.
- API documentation.
- Automated tests and synthetic demo data.

**Executive dashboard**
- Summary cards for risks, controls, evidence, audits and overdue actions.
- Recent activity.
- Upcoming due dates.
- Work assigned to the current user.
- Filters by status, owner and date where relevant.
- Clear distinction between real data and seeded demo data.

**ISMS / control management**
- Framework and requirement catalog model.
- Control register.
- Control owner, status, implementation notes and review date.
- Control-to-requirement mapping.
- Control assessment records.
- Statement of Applicability (SoA) support as a structured view/export, with applicability rationale and approval status.
- Version-aware framework records; do not bundle copyrighted standard text without authorization.

**Risk management**
- Risk register.
- Risk description, category, affected assets, owner and review date.
- Inherent likelihood and impact.
- Residual likelihood and impact.
- Configurable risk matrix and scoring method.
- Risk treatment options: Avoid, Mitigate, Transfer, Accept.
- Treatment plan, actions, due dates and approval workflow for acceptance.
- Risk history and status changes.

**Evidence management**
- Evidence metadata and file upload.
- Evidence owner, source, collection date, review/expiry date and related controls/requirements/audits.
- File type and size validation.
- Secure object-storage abstraction.
- Download authorization and audit logging.
- Evidence status: Draft, Submitted, Reviewed, Rejected, Expired, Archived.
- No public file URLs.

**Audit management**
- Audit plans and audit records.
- Scope, criteria, owner, dates and status.
- Audit tests linked to controls.
- Findings with severity, description, owner and due date.
- Corrective actions linked to findings and risks.
- Finding lifecycle and evidence references.

**Action center**
- Assigned tasks and actions.
- Priority, status, owner, due date and source record.
- Overdue indicators.
- Comments and activity history.
- Notifications may initially be in-app only.

**Document register**
- Document metadata, type, owner, version, status and review date.
- File storage through the same secure storage abstraction.
- Approval state and revision history metadata.
- Full document authoring/collaboration is out of MVP scope.

### 4.2 Explicitly out of MVP

- Production connection to Kumorion systems or customer environments.
- Real customer data, confidential corporate records or production credentials.
- Automated discovery/scanning of cloud infrastructure.
- SIEM/SOC functionality.
- Automated legal conclusions or certification decisions.
- Autonomous AI actions that change records or approve compliance.
- Billing, payment processing and subscription enforcement.
- Full customer-facing SaaS onboarding and commercial tenant provisioning.
- Full GDPR RoPA/DPIA workflows, NIS2 workflow automation, ISO 42001 AI system lifecycle, SOC 2 evidence automation and vendor portal. These are roadmap modules.
- Unlicensed reproduction of ISO standards or other copyrighted content.

## 5. Functional requirements

### FR-001 Tenant context
Every authenticated request that accesses tenant data must resolve an authorized tenant context. The backend must reject missing, invalid or unauthorized tenant context.

### FR-002 Authorization
Every read, create, update, delete, export and file operation must be permission-checked server-side. UI hiding is not authorization.

### FR-003 Organization administration
Organization administrators can manage organization profile and tenant-scoped users, subject to assigned permissions.

### FR-004 Control register
Authorized users can create, view, update, assign and assess controls. Each control has a stable identifier within its tenant or framework catalog.

### FR-005 Framework requirements
Requirements must support source, version, jurisdiction, effective date, status, licensing/source notes and applicability metadata.

### FR-006 Mapping
A control may map to multiple requirements. Each mapping must include rationale, mapping type, confidence/review state and source/reference. Mappings must not imply that requirements are legally or technically identical.

### FR-007 Risk register
Authorized users can record and assess risks, maintain treatment plans and link risks to assets, controls, findings and actions.

### FR-008 Risk scoring
Scoring must be configurable. The initial implementation may use a documented likelihood × impact matrix. Store input values and scoring-model version so historical scores remain interpretable.

### FR-009 Evidence
Evidence metadata and file bytes must be protected by tenant-aware authorization. Every upload, review, download, replacement and archive action must be logged.

### FR-010 Audit
Audits, tests, findings and corrective actions must be traceable and linked to the relevant controls and evidence.

### FR-011 Dashboard
Dashboard metrics must be calculated from persisted records and expose the underlying filtered records. No hardcoded KPI values in production screens.

### FR-012 Activity history
Critical business changes must produce attributable audit events with actor, tenant, timestamp, action, entity reference and safe change metadata.

### FR-013 Export
Authorized users can export permitted records to CSV and selected reports to PDF. Exports must be tenant-scoped and logged.

### FR-014 Search and filtering
List views must support pagination, sorting and server-side filtering. Search must not bypass tenant or permission constraints.

### FR-015 Accessibility and usability
The interface must support keyboard navigation, visible focus, semantic labels, responsive layouts and readable contrast.

## 6. Core workflows

### Workflow A — Register and assess a control
1. Authorized user opens the control register.
2. User creates or selects a control.
3. User assigns an owner and review date.
4. User links applicable framework requirements.
5. User records implementation status and assessment notes.
6. User attaches evidence or requests evidence.
7. Reviewer records review outcome.
8. Dashboard metrics update from persisted state.

### Workflow B — Create and treat a risk
1. User records risk statement, cause, event and consequence.
2. User links affected assets and related controls.
3. User assigns risk owner.
4. User records inherent likelihood and impact.
5. System calculates score using active scoring model.
6. User selects treatment and defines actions.
7. Risk acceptance requires authorized approval and rationale.
8. Residual risk is recorded after treatment review.
9. All state changes are auditable.

### Workflow C — Conduct an audit
1. Auditor creates audit plan and scope.
2. Auditor links criteria and controls.
3. Auditor records tests and evidence reviewed.
4. Auditor records findings and severity.
5. Finding owner receives corrective action.
6. Owner updates action and attaches evidence.
7. Auditor reviews closure evidence.
8. Finding is closed only by an authorized role.

### Workflow D — Review evidence
1. Owner uploads evidence with metadata.
2. System validates file and stores it privately.
3. Reviewer examines metadata and content outside any automatic trust assumption.
4. Reviewer accepts, rejects or requests changes.
5. Review decision and comments are logged.
6. Expiry/review reminders appear in the action center.

## 7. Non-functional requirements

- Security: threat-modelled, least privilege, secure session handling and tenant isolation.
- Reliability: graceful error handling, health checks and documented backup/restore.
- Performance: paginated list endpoints; dashboard aggregation should avoid unbounded queries.
- Maintainability: typed interfaces, modular domain boundaries and documented decisions.
- Portability: environment-driven configuration and containerized services.
- Observability: structured logs, correlation/request IDs and health metrics.
- Data protection: data minimization, configurable retention and no secrets in logs.
- Testability: unit, integration, authorization and end-to-end tests.
- Internationalization readiness: English UI initially, translation-ready message catalog.
- Time handling: store timestamps in UTC; display in user/organization timezone.

## 8. Success metrics

Initial product metrics must be descriptive, not marketing claims:
- Percentage of controls with an assigned owner.
- Percentage of assessed controls.
- Evidence coverage for selected controls.
- Number of open critical/high risks.
- Number of overdue treatment actions.
- Number of open audit findings by severity.
- Percentage of findings with assigned owners.
- Evidence nearing review/expiry date.
- Time to produce a selected management report (measured after baseline exists).

A single overall “compliance score” must not be presented as an objective certification or security rating. If a configurable readiness indicator is introduced, show its calculation, data coverage, exclusions and limitations.

## 9. Product acceptance principles

The MVP is accepted only when:
- A tenant can be created in a controlled administrative workflow.
- Users can authenticate through the configured development/identity mode.
- Cross-tenant access tests pass for all core entities and files.
- Permissions are enforced by the API.
- Controls, risks, evidence, audits and actions can be linked end-to-end.
- Dashboard metrics are derived from persisted records.
- Audit events are generated for critical actions.
- Database migrations and synthetic seed data work from a clean environment.
- Automated tests pass.
- Setup, backup, restore and deployment documentation exists.
- No production credentials or real corporate data are included in the repository.
