# GRC Nexus — User Guide

**Applies to:** 0.7.0-rc.1 release candidate

> **Use synthetic demo data only.** This build is for internal review. Do not enter real company,
> personal, customer or confidential information.

## 1. Signing in and choosing an organization

- **OIDC sign-in:** open `/login` and use **Sign in** when the deployment has an approved identity
  provider. The browser is redirected to the provider and returns with a server-managed session
  cookie. Sign out from the top bar.
- **Local demo identity:** in the local/test build only, select a seeded identity from
  **Development identity** on a page. Seeded identities include `dev-acme-admin`,
  `dev-acme-member`, `dev-acme-auditor`, `dev-globex-admin` and `dev-globex-member`.
- The organization selector in register pages controls which tenant you are viewing. You can only
  see organizations where you have an active membership.
- If the session expires, sign in again. A disabled or suspended membership can no longer access
  the organization.

## 2. Roles at a glance

| Capability | Organization Administrator | Auditor | Member |
| --- | --- | --- | --- |
| View organization, members and roles | Yes | Yes | Yes |
| Manage organization profile, memberships, invitations, roles | Yes | No | No |
| Read audit events | Yes | Yes | No |
| Controls, frameworks and assessments | Manage controls and assessments | Read-only | Read-only |
| Risk register and treatments | Manage | Read-only | Read-only |
| Evidence and documents | Manage and review/approve as configured | Review/approve as configured | Documents read-only; evidence access is restricted to records allowed by their permissions/ownership |
| Audits, findings and actions | Manage; close findings; manage actions; approve action closures | Manage audits and tests; close findings; read actions; approve action closures | Read and update their own assigned actions |
| Executive dashboard and CSV exports | Yes | Yes | No (unless a custom role grants `report.read`/`report.export`) |

Custom roles can grant a narrower or wider combination of permissions. If a page says a permission
is required, ask an organization administrator for access.

## 3. Workspace pages

### Overview (`/`)

Shows the workspace summary and links to the modules available to you.

### My Work (`/my-work`)

- Shows open corrective actions assigned to your membership, with overdue, due-soon and progress
  indicators.
- Quick links open the registers you are allowed to see. Links to reports, audits, evidence or
  documents are hidden when you lack the relevant permission.
- Open an action in the Action center to update its progress, add a comment or link evidence.

### Executive dashboard (`/reports`)

Requires `report.read`; CSV exports also require `report.export`.

- Choose the organization and the reporting window (next 7, 30 or 90 days).
- Review controls, risks, evidence, documents and audit/finding/action summaries. Every number is
  calculated from persisted tenant records.
- Additional widgets show the **Statement of Applicability summary**, the **Approvals queue**
  (audit plans and action closures awaiting approval, risk acceptances pending) and
  **Remediation escalations** (open, overdue open and resolved counts).
- Use **Filters** to focus the summary on all domains or one domain.
- Select **View records** on a KPI to open a drill-down table of the records behind it.
- The **Metric definitions** section explains how each KPI is calculated. Unknown and Not Assessed
  controls are never counted as compliant.
- **CSV exports** download the full tenant register for the selected category. Files are named
  `grc-nexus-<report>-synthetic-demo.csv` and contain synthetic demo data. Exports are audited
  (`report.exported`). Recent activity is shown only when you also have `audit.read`.

### ISMS and Controls (`/controls`)

- Browse the framework and requirement catalog. Besides the two synthetic demo baselines, the
  catalog lists ISO/IEC 27001:2022 clauses 4.1 to 10.2 and Annex A controls A.5.1 to A.8.34
  (codes and titles only; no standard text). Check titles against the licensed standard before
  certification use.
- Create controls with a unique code, title, description, domain, type, owner, status and review
  date.
- Open a control to update its status with a note, map it to requirements, view status history and
  record an implementation assessment.
- Maintain Statement of Applicability (SoA) entries and export the SoA CSV.
- Control lists support search, filters and pagination.

### Risk Management (`/risks`)

- Browse risk categories and the risk register.
- Create risks with a unique code, title, category, owner, treatment option, review date and
  inherent likelihood/impact scores.
- Scores use the deterministic model `likelihood × impact` with values from 1 to 5. Residual
  likelihood and impact are optional but must be set or cleared together.
- Open a risk to update scores/status with a history note, link or unlink controls and manage
  treatment plans.

### Evidence (`/evidence`)

- Create evidence records and upload private file versions. Each version stores a SHA-256
  checksum; every new upload creates a new version. With the local/test `noop` scanner files are
  marked `not_scanned`; with ClamAV configured, clean files are marked `clean`, infected files
  are rejected and isolated in the quarantine register (never added as a version), and
  unscannable files are rejected without storage.
- Download versions you are authorised to read. Reviews and review-due indicators are tracked on
  the evidence detail.
- Other modules can reference evidence only within the same organization.

### Documents (`/documents`)

- Create controlled documents and upload private versions.
- Review, approve or reject the latest pending version; approval requires the `document.approve`
  permission and rejection requires a note.
- Review-due and overdue dates are shown. Downloading a version is audited.

### Audits (`/audits`)

- Create audit plans with scope and criteria, select in-scope controls and record tests with
  results and optional evidence references.
- New audit plans start as pending approval. A different user with `audit_program.manage`
  approves or rejects the plan from the audit detail; a rejection needs a note, and the lead
  auditor cannot decide their own plan. Plan edits or resubmitting a rejected plan reset the
  decision, and an audit cannot start until its plan is approved.
- Create findings with severity and ownership. Closing or reopening a finding requires
  `finding.close`, a closure note and no open corrective actions.
- Corrective actions can be linked to findings.

### Action center (`/actions`)

- View corrective actions with status, priority, due date, progress, owner and due-state badges.
- Action owners can update status/progress, add comments and link evidence. Creating and managing
  actions for others requires the appropriate manage permission.
- To close an action, set progress to 100% and status to **Pending approval**. The card then shows
  **Closure approval** for a different user with `action.approve` (Organization Administrator or
  Auditor by default). Approving completes the action; rejecting needs a note and returns it to
  **In progress**. The requester cannot approve or reject their own closure.

### Privacy, Integration Hub and Automation

- **Privacy (`/privacy`)** includes RoPA, DPIA, DSR, breach, international transfer and consent
  registers. DSR creation accepts a deadline from 7 to 90 days (default 30). `privacy.read`
  views; `privacy.manage` changes records.
- **Integrations (`/integrations`)** lists the connector catalog and connections. Only Generic
  REST performs live allowlisted HTTPS GET checks; other connectors are labeled simulation
  shells. Users with `integration.manage` can set a sync interval (5–10080 minutes) that the
  background worker runs.
- **Automation (`/automations`)** lists templates, workflows, runs and job history. Scheduled
  workflows use a 5–10080 minute interval; the worker runs them. Approval and external service
  steps are not available.

### Remediation SLA (`/remediation`)

- Lists overdue escalations from actions, data subject requests, DPIA/processing-activity
  reviews and vendor reviews. Requires `remediation.read`; scanning with a chosen date and
  changing status require `remediation.manage`.

### Governance (`/governance`)

- Maintains the AI system inventory and manual regulatory update register (`governance.read`
  to view, `governance.manage` to change), plus framework versions and cross-framework mappings
  (`framework.manage`). Registers are operational records, not legal advice or automated feeds.

### Global search (`/search`)

- Searches records you have read permission for in the selected organization. Enter at least 2
  characters; results are grouped by module and bounded per group. The shell navigation and
  common labels can switch between English and Turkish; module page content is currently
  English only.

### Evidence links and register import/export

- On `/evidence`, link an evidence record to a risk, vendor, processing activity, audit,
  control or framework requirement and remove links. On `/controls` and `/risks`, download XLSX
  templates/exports and import CSV with a dry run before committing; row-level errors are shown.

### Administration (`/administration`)

Available to users with the relevant administration permissions. Screens cover memberships,
invitations, failed email addresses, roles and audit events. See the
[Administrator Guide](ADMIN_GUIDE.md).

## 4. Invitations

1. An administrator invites your email address from the Invitations screen.
2. Open the link in the email. The token is carried in the URL fragment and is not stored in
   browser storage.
3. Sign in through OIDC with the invited email address. Only a verified identity-provider email
   that matches the pending invitation can accept it.
4. After acceptance, the invitation is marked accepted and the organization appears in your
   organization list.

Invitations expire, can be revoked and can only be used once. If a message fails to send, ask an
administrator to check the invitation status and resend after the cooldown.

## 5. Common messages and next steps

| Message | Meaning | Next step |
| --- | --- | --- |
| Reporting access required | Your role lacks `report.read`. | Ask an administrator for a role with report access or use My Work. |
| Read-only reporting access | You can view reports but lack `report.export`. | Ask an administrator if you need CSV exports. |
| Action or audit permission required | Your role lacks the required permission. | Ask an administrator to review your role. |
| Session expired or signed out | The session reached its idle or absolute timeout, or was revoked. | Sign in again. |
| Invitation expired, revoked or already accepted | The invitation can no longer be accepted. | Request a new invitation from an administrator. |
| Export failed | The report could not be generated. | Retry; if it persists, give your administrator the request ID shown in the error. |

## 6. Accessibility and devices

The workspace supports desktop and narrow mobile layouts, keyboard navigation, a skip link and
light/dark themes. The release candidate passes automated accessibility checks on `/reports` and
`/my-work`; see [ACCESSIBILITY.md](ACCESSIBILITY.md) for the review status and known gaps.
