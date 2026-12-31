"""Idempotent synthetic seed mechanism.

Phase 0 records a foundation seed. Phase 1 adds two synthetic organizations with
synthetic users, memberships and default roles.
"""

import asyncio
import hashlib
import json
import sys
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.modules.audits.models import (
    Action,
    ActionComment,
    Audit,
    AuditControl,
    AuditTest,
    Finding,
)
from app.modules.automations.catalog import get_template as get_workflow_template
from app.modules.automations.models import AutomationWorkflow
from app.modules.compliance.catalog import (
    COMPLIANCE_FRAMEWORK_SPECS,
    COMPLIANCE_OBLIGATION_SPECS,
    SYNTHETIC_OBLIGATION_NOTES,
    obligation_framework_effective_from,
)
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.identity.service import DEFAULT_ROLE_DEFINITIONS, create_default_roles
from app.modules.integrations.catalog import CONNECTORS, get_connector
from app.modules.integrations.models import Integration, IntegrationSyncRun
from app.modules.isms.models import (
    Control,
    ControlAssessment,
    ControlRequirementMapping,
    ControlStatusHistory,
    CrossFrameworkMapping,
    Framework,
    Requirement,
    SoAEntry,
)
from app.modules.organizations.models import Organization
from app.modules.privacy.models import DataSubjectRequest, Dpia, ProcessingActivity
from app.modules.privacy.schemas import compute_dsr_due_date
from app.modules.risks.models import (
    Risk,
    RiskCategory,
    RiskControl,
    RiskStatusHistory,
    RiskTreatment,
)
from app.modules.vendors.models import Vendor  # noqa: F401 - registers vendors FK metadata
from app.platform.models import SeedRun

# Integration demo specs select connector keys from the full catalog in
# app.modules.integrations.catalog. The catalog size is derived from the actual connector tuple,
# never hardcoded in seed comments or summaries.
INTEGRATION_CATALOG_SIZE = len(CONNECTORS)

ORGANIZATION_SPECS = (
    ("acme", "Synthetic Acme", "synthetic-acme"),
    ("globex", "Synthetic Globex", "synthetic-globex"),
)

USER_SPECS = (
    ("dev-acme-admin", "admin@synthetic-acme.test", "Acme Synthetic Administrator"),
    ("dev-acme-member", "member@synthetic-acme.test", "Acme Synthetic Member"),
    ("dev-acme-auditor", "auditor@synthetic-acme.test", "Acme Synthetic Auditor"),
    ("dev-globex-admin", "admin@synthetic-globex.test", "Globex Synthetic Administrator"),
    ("dev-globex-member", "member@synthetic-globex.test", "Globex Synthetic Member"),
)

MEMBERSHIP_SPECS = (
    ("acme", "dev-acme-admin", "Organization Administrator"),
    ("acme", "dev-acme-member", "Member"),
    ("acme", "dev-acme-auditor", "Auditor"),
    ("globex", "dev-globex-admin", "Organization Administrator"),
    ("globex", "dev-globex-member", "Member"),
)

FRAMEWORK_SPECS = (
    (
        "synthetic-baseline",
        "Synthetic Information Security Baseline",
        "GRC Nexus Synthetic Catalog",
        "2026.1",
        "Global",
        "https://example.test/synthetic-baseline",
        "Synthetic demo content only. No copyrighted standard text.",
    ),
    (
        "synthetic-cloud",
        "Synthetic Cloud Security Baseline",
        "GRC Nexus Synthetic Catalog",
        "2026.1",
        "Global",
        "https://example.test/synthetic-cloud",
        "Synthetic demo content only. No copyrighted standard text.",
    ),
)

REQUIREMENT_SPECS = (
    (
        "synthetic-baseline",
        "GOV-01",
        "Security roles and responsibilities",
        "Synthetic requirement: define and review information security roles.",
        "Synthetic baseline 2026.1, requirement GOV-01",
    ),
    (
        "synthetic-baseline",
        "IAM-01",
        "Identity access reviews",
        "Synthetic requirement: review user access at planned intervals.",
        "Synthetic baseline 2026.1, requirement IAM-01",
    ),
    (
        "synthetic-baseline",
        "OPS-01",
        "Backup monitoring",
        "Synthetic requirement: monitor backup completion and failures.",
        "Synthetic baseline 2026.1, requirement OPS-01",
    ),
    (
        "synthetic-baseline",
        "INC-01",
        "Incident response exercises",
        "Synthetic requirement: exercise incident response plans.",
        "Synthetic baseline 2026.1, requirement INC-01",
    ),
    (
        "synthetic-cloud",
        "CLD-01",
        "Cloud configuration baselines",
        "Synthetic requirement: maintain approved cloud configuration baselines.",
        "Synthetic cloud baseline 2026.1, requirement CLD-01",
    ),
    (
        "synthetic-cloud",
        "CLD-02",
        "Cloud access logging",
        "Synthetic requirement: collect and review cloud access logs.",
        "Synthetic cloud baseline 2026.1, requirement CLD-02",
    ),
)

ISO27001_FRAMEWORK = (
    "iso-27001-2022",
    "ISO/IEC 27001:2022",
    "ISO/IEC",
    "2022",
    "Global",
    "https://www.iso.org/standard/27001",
    "Clause and Annex A control references and titles only, taken from the published table of "
    "contents. No standard text is reproduced. Buy the licensed standard and check titles "
    "against it before certification use.",
)

ISO27001_CLAUSE_SPECS = (
    ("4.1", "Understanding the organization and its context"),
    ("4.2", "Understanding the needs and expectations of interested parties"),
    ("4.3", "Determining the scope of the ISMS"),
    ("4.4", "Information security management system"),
    ("5.1", "Leadership and commitment"),
    ("5.2", "Policy"),
    ("5.3", "Organizational roles, responsibilities and authorities"),
    ("6.1", "Actions to address risks and opportunities"),
    ("6.2", "Information security objectives and planning to achieve them"),
    ("6.3", "Planning of changes"),
    ("7.1", "Resources"),
    ("7.2", "Competence"),
    ("7.3", "Awareness"),
    ("7.4", "Communication"),
    ("7.5", "Documented information"),
    ("8.1", "Operational planning and control"),
    ("8.2", "Information security risk assessment"),
    ("8.3", "Information security risk treatment"),
    ("9.1", "Monitoring, measurement, analysis and evaluation"),
    ("9.2", "Internal audit"),
    ("9.3", "Management review"),
    ("10.1", "Continual improvement"),
    ("10.2", "Nonconformity and corrective action"),
)

ISO27001_ANNEX_A_SPECS = (
    ("A.5.1", "Organizational", "Policies for information security"),
    ("A.5.2", "Organizational", "Information security roles and responsibilities"),
    ("A.5.3", "Organizational", "Segregation of duties"),
    ("A.5.4", "Organizational", "Management responsibilities"),
    ("A.5.5", "Organizational", "Contact with authorities"),
    ("A.5.6", "Organizational", "Contact with special interest groups"),
    ("A.5.7", "Organizational", "Threat intelligence"),
    ("A.5.8", "Organizational", "Information security in project management"),
    ("A.5.9", "Organizational", "Inventory of information and other associated assets"),
    ("A.5.10", "Organizational", "Acceptable use of information and other associated assets"),
    ("A.5.11", "Organizational", "Return of assets"),
    ("A.5.12", "Organizational", "Classification of information"),
    ("A.5.13", "Organizational", "Labelling of information"),
    ("A.5.14", "Organizational", "Information transfer"),
    ("A.5.15", "Organizational", "Access control"),
    ("A.5.16", "Organizational", "Identity management"),
    ("A.5.17", "Organizational", "Authentication information"),
    ("A.5.18", "Organizational", "Access rights"),
    ("A.5.19", "Organizational", "Information security in supplier relationships"),
    ("A.5.20", "Organizational", "Addressing information security within supplier agreements"),
    ("A.5.21", "Organizational", "Managing information security in the ICT supply chain"),
    ("A.5.22", "Organizational", "Monitoring, review and change management of supplier services"),
    ("A.5.23", "Organizational", "Information security for use of cloud services"),
    (
        "A.5.24",
        "Organizational",
        "Information security incident management planning and preparation",
    ),
    ("A.5.25", "Organizational", "Assessment and decision on information security events"),
    ("A.5.26", "Organizational", "Response to information security incidents"),
    ("A.5.27", "Organizational", "Learning from information security incidents"),
    ("A.5.28", "Organizational", "Collection of evidence"),
    ("A.5.29", "Organizational", "Information security during disruption"),
    ("A.5.30", "Organizational", "ICT readiness for business continuity"),
    ("A.5.31", "Organizational", "Legal, statutory, regulatory and contractual requirements"),
    ("A.5.32", "Organizational", "Intellectual property rights"),
    ("A.5.33", "Organizational", "Protection of records"),
    ("A.5.34", "Organizational", "Privacy and protection of PII"),
    ("A.5.35", "Organizational", "Independent review of information security"),
    (
        "A.5.36",
        "Organizational",
        "Compliance with policies, rules and standards for information security",
    ),
    ("A.5.37", "Organizational", "Documented operating procedures"),
    ("A.6.1", "People", "Screening"),
    ("A.6.2", "People", "Terms and conditions of employment"),
    ("A.6.3", "People", "Information security awareness, education and training"),
    ("A.6.4", "People", "Disciplinary process"),
    ("A.6.5", "People", "Responsibilities after termination or change of employment"),
    ("A.6.6", "People", "Confidentiality or non-disclosure agreements"),
    ("A.6.7", "People", "Remote working"),
    ("A.6.8", "People", "Information security event reporting"),
    ("A.7.1", "Physical", "Physical security perimeters"),
    ("A.7.2", "Physical", "Physical entry"),
    ("A.7.3", "Physical", "Securing offices, rooms and facilities"),
    ("A.7.4", "Physical", "Physical security monitoring"),
    ("A.7.5", "Physical", "Protecting against physical and environmental threats"),
    ("A.7.6", "Physical", "Working in secure areas"),
    ("A.7.7", "Physical", "Clear desk and clear screen"),
    ("A.7.8", "Physical", "Equipment siting and protection"),
    ("A.7.9", "Physical", "Security of assets off-premises"),
    ("A.7.10", "Physical", "Storage media"),
    ("A.7.11", "Physical", "Supporting utilities"),
    ("A.7.12", "Physical", "Cabling security"),
    ("A.7.13", "Physical", "Equipment maintenance"),
    ("A.7.14", "Physical", "Secure disposal or re-use of equipment"),
    ("A.8.1", "Technological", "User endpoint devices"),
    ("A.8.2", "Technological", "Privileged access rights"),
    ("A.8.3", "Technological", "Information access restriction"),
    ("A.8.4", "Technological", "Access to source code"),
    ("A.8.5", "Technological", "Secure authentication"),
    ("A.8.6", "Technological", "Capacity management"),
    ("A.8.7", "Technological", "Protection against malware"),
    ("A.8.8", "Technological", "Management of technical vulnerabilities"),
    ("A.8.9", "Technological", "Configuration management"),
    ("A.8.10", "Technological", "Information deletion"),
    ("A.8.11", "Technological", "Data masking"),
    ("A.8.12", "Technological", "Data leakage prevention"),
    ("A.8.13", "Technological", "Information backup"),
    ("A.8.14", "Technological", "Redundancy of information processing facilities"),
    ("A.8.15", "Technological", "Logging"),
    ("A.8.16", "Technological", "Monitoring activities"),
    ("A.8.17", "Technological", "Clock synchronization"),
    ("A.8.18", "Technological", "Use of privileged utility programs"),
    ("A.8.19", "Technological", "Installation of software on operational systems"),
    ("A.8.20", "Technological", "Networks security"),
    ("A.8.21", "Technological", "Security of network services"),
    ("A.8.22", "Technological", "Segregation of networks"),
    ("A.8.23", "Technological", "Web filtering"),
    ("A.8.24", "Technological", "Use of cryptography"),
    ("A.8.25", "Technological", "Secure development life cycle"),
    ("A.8.26", "Technological", "Application security requirements"),
    (
        "A.8.27",
        "Technological",
        "Secure system architecture and engineering principles",
    ),
    ("A.8.28", "Technological", "Secure coding"),
    ("A.8.29", "Technological", "Security testing in development and acceptance"),
    ("A.8.30", "Technological", "Outsourced development"),
    (
        "A.8.31",
        "Technological",
        "Separation of development, test and production environments",
    ),
    ("A.8.32", "Technological", "Change management"),
    ("A.8.33", "Technological", "Test information"),
    ("A.8.34", "Technological", "Protection of information systems during audit testing"),
)

CONTROL_SPECS = (
    (
        "acme",
        "ACME-CTL-001",
        "Access review control",
        "Quarterly review of synthetic user access.",
        "Access management",
        "Preventive",
        "dev-acme-admin",
        "implemented",
        date(2027, 6, 30),
    ),
    (
        "acme",
        "ACME-CTL-002",
        "Backup monitoring",
        "Monitor synthetic backup job completion and failures.",
        "Operations",
        "Detective",
        "dev-acme-member",
        "not_assessed",
        date(2027, 3, 31),
    ),
    (
        "globex",
        "GLX-CTL-001",
        "Incident response exercise",
        "Run a synthetic tabletop incident response exercise.",
        "Incident management",
        "Corrective",
        "dev-globex-admin",
        "planned",
        date(2027, 9, 30),
    ),
)

MAPPING_SPECS = (
    (
        "acme",
        "ACME-CTL-001",
        "GOV-01",
        "direct",
        "Defines security role accountability for access reviews.",
        "high",
        "reviewed",
        "dev-acme-admin",
        "Synthetic baseline 2026.1, GOV-01",
    ),
    (
        "acme",
        "ACME-CTL-001",
        "IAM-01",
        "direct",
        "Quarterly access reviews support the identity access requirement.",
        "high",
        "reviewed",
        "dev-acme-admin",
        "Synthetic baseline 2026.1, IAM-01",
    ),
    (
        "acme",
        "ACME-CTL-002",
        "OPS-01",
        "partial",
        "Backup monitoring partially covers the backup requirement.",
        "medium",
        "unreviewed",
        None,
        "Synthetic baseline 2026.1, OPS-01",
    ),
    (
        "globex",
        "GLX-CTL-001",
        "INC-01",
        "direct",
        "Tabletop exercise supports the incident response requirement.",
        "medium",
        "reviewed",
        "dev-globex-admin",
        "Synthetic baseline 2026.1, INC-01",
    ),
)

ASSESSMENT_SPECS = (
    (
        "acme",
        "ACME-CTL-001",
        "dev-acme-admin",
        "implemented",
        "Quarterly access review",
        "Synthetic assessment: the access review control is implemented.",
        date(2027, 1, 15),
        date(2027, 6, 30),
    ),
)

PHASE2_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": (
        "framework.read",
        "control.read",
        "control.manage",
        "assessment.manage",
        "soa.export",
    ),
    "Auditor": ("framework.read", "control.read", "soa.export"),
    "Member": ("framework.read", "control.read"),
}

SOA_SPECS = (
    (
        "acme",
        "GOV-01",
        "applicable",
        "Synthetic rationale: governance requirement applies to the demo organization.",
        "approved",
        "dev-acme-admin",
    ),
    (
        "acme",
        "IAM-01",
        "applicable",
        "Synthetic rationale: access review requirement applies to the demo organization.",
        "draft",
        None,
    ),
    (
        "acme",
        "CLD-01",
        "not_applicable",
        "Synthetic rationale: no cloud environment is in scope for this demo tenant.",
        "approved",
        "dev-acme-admin",
    ),
    (
        "globex",
        "INC-01",
        "applicable",
        "Synthetic rationale: incident response applies to the demo organization.",
        "draft",
        None,
    ),
)


RISK_SCORING_MODEL = "likelihood-impact-v1"

RISK_CATEGORY_SPECS = (
    ("acme", "Access and identity", "Synthetic risks related to access and identity."),
    (
        "acme",
        "Operational resilience",
        "Synthetic risks related to operations and recovery.",
    ),
    (
        "globex",
        "Operational resilience",
        "Synthetic risks related to operations and recovery.",
    ),
)

RISK_SPECS = (
    (
        "acme",
        "ACME-RSK-001",
        "Privileged access misuse",
        "Synthetic risk statement: excessive privileged access could be misused.",
        "Access rights are not reviewed consistently.",
        "A former synthetic administrator retains access.",
        "Unauthorized changes to synthetic systems.",
        "Access and identity",
        "dev-acme-admin",
        "mitigate",
        "in_treatment",
        4,
        5,
        2,
        4,
        date(2027, 6, 30),
    ),
    (
        "acme",
        "ACME-RSK-002",
        "Backup restore failure",
        "Synthetic risk statement: backup restoration may fail during a recovery event.",
        "Restore procedures are tested infrequently.",
        "A required synthetic backup cannot be restored.",
        "Extended recovery time for synthetic services.",
        "Operational resilience",
        "dev-acme-member",
        "mitigate",
        "treatment_planned",
        3,
        4,
        2,
        3,
        date(2027, 4, 30),
    ),
    (
        "globex",
        "GLX-RSK-001",
        "Incident response delay",
        "Synthetic risk statement: incident response may be delayed.",
        "Response roles are not exercised regularly.",
        "A synthetic incident remains uncontained.",
        "Longer disruption to synthetic operations.",
        "Operational resilience",
        "dev-globex-admin",
        "mitigate",
        "identified",
        3,
        4,
        None,
        None,
        date(2027, 9, 30),
    ),
)

RISK_CONTROL_LINK_SPECS = (
    ("acme", "ACME-RSK-001", "ACME-CTL-001", "mitigating"),
    ("acme", "ACME-RSK-001", "ACME-CTL-002", "supporting"),
    ("acme", "ACME-RSK-002", "ACME-CTL-002", "mitigating"),
    ("globex", "GLX-RSK-001", "GLX-CTL-001", "mitigating"),
)

RISK_TREATMENT_SPECS = (
    (
        "acme",
        "ACME-RSK-001",
        "Continue quarterly access reviews and add synthetic monitoring alerts.",
        "dev-acme-admin",
        date(2027, 3, 31),
        "in_progress",
    ),
    (
        "acme",
        "ACME-RSK-002",
        "Run a synthetic restore test and document the result.",
        "dev-acme-member",
        date(2027, 5, 31),
        "planned",
    ),
)

PHASE3_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("risk.read", "risk.manage"),
    "Auditor": ("risk.read",),
    "Member": ("risk.read",),
}

PHASE4_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("evidence.read", "evidence.manage", "evidence.review"),
    "Auditor": ("evidence.read", "evidence.review"),
    "Member": (),
}

PHASE4_DOCUMENT_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("document.read", "document.manage", "document.approve"),
    "Auditor": ("document.read", "document.approve"),
    "Member": ("document.read",),
}

PHASE5_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": (
        "audit_program.read",
        "audit_program.manage",
        "finding.close",
        "action.read",
        "action.manage",
    ),
    "Auditor": (
        "audit_program.read",
        "audit_program.manage",
        "finding.close",
        "action.read",
    ),
    "Member": ("action.read", "action.manage"),
}

PHASE6_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("report.read", "report.export"),
    "Auditor": ("report.read", "report.export"),
}

PHASE8_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": (
        "asset.read",
        "asset.manage",
        "risk.accept",
        "approval.decide",
        "report.schedule",
        "vendor.read",
        "vendor.manage",
        "ai.use",
    ),
    "Auditor": ("asset.read", "risk.accept", "vendor.read"),
    "Member": ("asset.read", "vendor.read"),
}

PHASE9_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("quarantine.read", "quarantine.manage"),
    "Auditor": ("quarantine.read",),
}

PHASE10_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("integration.read", "integration.manage"),
    "Auditor": ("integration.read",),
    "Member": ("integration.read",),
}

PHASE11_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("privacy.read", "privacy.manage"),
    "Auditor": ("privacy.read",),
    "Member": ("privacy.read",),
}

PHASE12_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": ("automation.read", "automation.manage"),
    "Auditor": ("automation.read",),
    "Member": ("automation.read",),
}

PHASE13_ROLE_PERMISSION_GRANTS = {
    "Organization Administrator": (
        "remediation.read",
        "remediation.manage",
        "framework.manage",
        "governance.read",
        "governance.manage",
    ),
    "Auditor": ("remediation.read", "governance.read"),
    "Member": ("remediation.read", "governance.read"),
}

PHASE15_ROLE_PERMISSION_GRANTS: dict[str, tuple[str, ...]] = {
    "Organization Administrator": ("action.approve",),
    "Auditor": ("action.approve",),
}

# (organization, workflow name, template key, optional scoped integration connector key)
WORKFLOW_DEMO_SPECS = (
    (
        "acme",
        "Synthetic sync failure alert",
        "sync-failure-alert",
        "entra-id",
    ),
    (
        "acme",
        "Synthetic inactive integration review",
        "inactive-integration-review",
        None,
    ),
    (
        "globex",
        "Synthetic sync completion digest",
        "sync-completion-digest",
        None,
    ),
)

PRIVACY_ACTIVITY_DEMO_SPECS = (
    (
        "acme",
        "HR-PROC-001",
        "Synthetic employee HR records",
        "Synthetic workforce administration and payroll preparation for demonstration.",
        "contract",
        "controller",
        True,
        "Synthetic employees",
        "Contact details, employment and absence data",
        "Synthetic HRIS and payroll system",
        "7 years after employment ends",
        "None - EEA only",
        "active",
        date(2026, 12, 1),
        date(2027, 12, 1),
    ),
    (
        "acme",
        "CUST-PROC-001",
        "Synthetic customer support tickets",
        "Synthetic customer support and service request handling.",
        "legitimate_interests",
        "controller",
        False,
        "Synthetic customers and prospects",
        "Contact details and ticket content",
        "Synthetic support desk",
        "3 years after ticket closure",
        None,
        "active",
        date(2026, 11, 15),
        date(2027, 11, 15),
    ),
    (
        "globex",
        "MKT-PROC-001",
        "Synthetic marketing contacts",
        "Synthetic email campaign management for business contacts.",
        "legitimate_interests",
        "controller",
        False,
        "Synthetic business contacts",
        "Business contact details and preferences",
        "Synthetic CRM and email platform",
        "2 years after last interaction",
        "SCC - synthetic demo entry",
        "under_review",
        date(2026, 10, 20),
        date(2027, 4, 20),
    ),
)

DPIA_DEMO_SPECS = (
    (
        "acme",
        "HR-PROC-001",
        "Synthetic HR records DPIA",
        "pending_dpo",
        "required",
        "high",
        "Synthetic assessment: processing is necessary for workforce administration.",
        "Synthetic assessment: special category data increases impact if misused.",
        "Synthetic mitigation: role-based access and encryption in the HR system.",
        "medium",
        None,
        date(2027, 6, 1),
    ),
)

DSR_DEMO_SPECS = (
    (
        "acme",
        "DSR-2026-001",
        "access",
        "Synthetic Employee A",
        True,
        date(2026, 12, 10),
        "in_progress",
        "HR-PROC-001",
    ),
)

INTEGRATION_DEMO_SPECS = (
    (
        "acme",
        "entra-id",
        "Synthetic Entra ID directory",
        "Demonstration Entra ID connection. No external service is contacted.",
        "https://synthetic-acme.example.test",
        True,
    ),
    (
        "acme",
        "github",
        "Synthetic GitHub organization",
        "Demonstration GitHub connection. No external service is contacted.",
        "https://synthetic-github.example.test",
        False,
    ),
    (
        "globex",
        "okta",
        "Synthetic Okta tenant",
        "Demonstration Okta connection. No external service is contacted.",
        "https://synthetic-globex.example.test",
        False,
    ),
)

AUDIT_SPECS = (
    (
        "acme",
        "ACME-AUD-001",
        "Synthetic access and backup audit",
        "internal",
        "Synthetic scope: access review and backup monitoring controls.",
        "Synthetic criteria: internal control baseline 2026.1.",
        "dev-acme-auditor",
        date(2027, 2, 1),
        date(2027, 2, 15),
        "in_progress",
    ),
    (
        "globex",
        "GLX-AUD-001",
        "Synthetic incident response audit",
        "internal",
        "Synthetic scope: incident response exercise control.",
        "Synthetic criteria: internal control baseline 2026.1.",
        "dev-globex-admin",
        date(2027, 3, 1),
        date(2027, 3, 10),
        "planned",
    ),
)

AUDIT_CONTROL_SPECS = (
    (
        "acme",
        "ACME-AUD-001",
        "ACME-CTL-001",
        "passed",
        "Synthetic access review record sample reviewed.",
    ),
    (
        "acme",
        "ACME-AUD-001",
        "ACME-CTL-002",
        "failed",
        "Synthetic backup monitoring test failed.",
    ),
    ("globex", "GLX-AUD-001", "GLX-CTL-001", "not_tested", None),
)

AUDIT_TEST_SPECS = (
    (
        "acme",
        "ACME-AUD-001",
        "ACME-CTL-001",
        "Confirm quarterly access reviews are complete",
        "Inspect the synthetic access review record for the last quarter.",
        "pass",
        "dev-acme-auditor",
        datetime(2027, 2, 5, 10, 0, tzinfo=UTC),
        "Synthetic access review sample is complete.",
    ),
    (
        "acme",
        "ACME-AUD-001",
        "ACME-CTL-002",
        "Confirm backup monitoring covers failed jobs",
        "Inspect the synthetic backup monitoring configuration.",
        "fail",
        "dev-acme-auditor",
        datetime(2027, 2, 6, 11, 0, tzinfo=UTC),
        "No synthetic alert is configured for failed jobs.",
    ),
)

FINDING_SPECS = (
    (
        "acme",
        "ACME-FND-001",
        "ACME-AUD-001",
        "ACME-CTL-002",
        "Backup failure alerts are missing",
        "Synthetic finding: failed backup jobs do not raise an alert.",
        "high",
        "Monitoring configuration does not include failed job alerts.",
        "dev-acme-member",
        date(2027, 3, 31),
        "open",
    ),
)

ACTION_SPECS = (
    (
        "acme",
        "ACT-0001",
        "Configure synthetic backup failure alert",
        "Add a synthetic alert for failed backup jobs and document the test.",
        "ACME-FND-001",
        "dev-acme-member",
        "high",
        "open",
        25,
        date(2027, 3, 15),
    ),
)

ACTION_COMMENT_SPECS = (
    (
        "acme",
        "ACT-0001",
        "dev-acme-member",
        "Drafted the synthetic alert rule and scheduled a test window.",
    ),
)


def _phase1_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for key, name, slug in ORGANIZATION_SPECS:
        records.append({"kind": "organization", "key": key, "name": name, "slug": slug})
    for subject, email, display_name in USER_SPECS:
        records.append(
            {
                "kind": "user",
                "subject": subject,
                "email": email,
                "display_name": display_name,
            }
        )
    for name, description, codes in DEFAULT_ROLE_DEFINITIONS:
        records.append(
            {
                "kind": "default_role",
                "name": name,
                "description": description,
                "permissions": [code.value for code in codes],
            }
        )
    for org_key, subject, role_name in MEMBERSHIP_SPECS:
        records.append(
            {
                "kind": "membership",
                "organization": org_key,
                "subject": subject,
                "role": role_name,
            }
        )
    return tuple(records)


def _phase2_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for code, name, publisher, version, jurisdiction, source_url, license_notes in FRAMEWORK_SPECS:
        records.append(
            {
                "kind": "framework",
                "code": code,
                "name": name,
                "publisher": publisher,
                "version": version,
                "jurisdiction": jurisdiction,
                "source_url": source_url,
                "license_notes": license_notes,
            }
        )
    for framework_code, requirement_code, title, description, source_reference in REQUIREMENT_SPECS:
        records.append(
            {
                "kind": "requirement",
                "framework": framework_code,
                "requirement_code": requirement_code,
                "title": title,
                "description": description,
                "source_reference": source_reference,
            }
        )
    for (
        org_key,
        control_code,
        title,
        description,
        domain,
        control_type,
        owner_subject,
        status,
        review_date,
    ) in CONTROL_SPECS:
        records.append(
            {
                "kind": "control",
                "organization": org_key,
                "control_code": control_code,
                "title": title,
                "description": description,
                "domain": domain,
                "type": control_type,
                "owner": owner_subject,
                "status": status,
                "review_date": review_date.isoformat(),
            }
        )
    for (
        org_key,
        control_code,
        requirement_code,
        mapping_type,
        rationale,
        confidence,
        review_status,
        reviewer_subject,
        source_reference,
    ) in MAPPING_SPECS:
        records.append(
            {
                "kind": "mapping",
                "organization": org_key,
                "control_code": control_code,
                "requirement_code": requirement_code,
                "mapping_type": mapping_type,
                "rationale": rationale,
                "confidence": confidence,
                "review_status": review_status,
                "reviewer": reviewer_subject,
                "source_reference": source_reference,
            }
        )
    for (
        org_key,
        control_code,
        assessor_subject,
        result,
        scope,
        notes,
        assessment_date,
        next_review_date,
    ) in ASSESSMENT_SPECS:
        records.append(
            {
                "kind": "assessment",
                "organization": org_key,
                "control_code": control_code,
                "assessor": assessor_subject,
                "result": result,
                "scope": scope,
                "notes": notes,
                "assessment_date": assessment_date.isoformat(),
                "next_review_date": next_review_date.isoformat(),
            }
        )
    for org_key, requirement_code, applicability, rationale, approval_status, approver in SOA_SPECS:
        records.append(
            {
                "kind": "soa_entry",
                "organization": org_key,
                "requirement_code": requirement_code,
                "applicability": applicability,
                "rationale": rationale,
                "approval_status": approval_status,
                "approver": approver,
            }
        )
    for role_name, codes in PHASE2_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase3_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for org_key, name, description in RISK_CATEGORY_SPECS:
        records.append(
            {
                "kind": "risk_category",
                "organization": org_key,
                "name": name,
                "description": description,
            }
        )
    for (
        org_key,
        risk_code,
        title,
        statement,
        cause,
        event,
        consequence,
        category,
        owner_subject,
        treatment_option,
        status,
        inherent_likelihood,
        inherent_impact,
        residual_likelihood,
        residual_impact,
        review_date,
    ) in RISK_SPECS:
        records.append(
            {
                "kind": "risk",
                "organization": org_key,
                "risk_code": risk_code,
                "title": title,
                "statement": statement,
                "cause": cause,
                "event": event,
                "consequence": consequence,
                "category": category,
                "owner": owner_subject,
                "treatment_option": treatment_option,
                "status": status,
                "inherent_likelihood": inherent_likelihood,
                "inherent_impact": inherent_impact,
                "residual_likelihood": residual_likelihood,
                "residual_impact": residual_impact,
                "review_date": review_date.isoformat(),
            }
        )
    for org_key, risk_code, control_code, relationship_type in RISK_CONTROL_LINK_SPECS:
        records.append(
            {
                "kind": "risk_control_link",
                "organization": org_key,
                "risk_code": risk_code,
                "control_code": control_code,
                "relationship_type": relationship_type,
            }
        )
    for org_key, risk_code, description, owner_subject, target_date, status in RISK_TREATMENT_SPECS:
        records.append(
            {
                "kind": "risk_treatment",
                "organization": org_key,
                "risk_code": risk_code,
                "description": description,
                "owner": owner_subject,
                "target_date": target_date.isoformat(),
                "status": status,
            }
        )
    for role_name, codes in PHASE3_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase4_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE4_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase4_document_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE4_DOCUMENT_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase5_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE5_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    for (
        org_key,
        audit_code,
        title,
        audit_type,
        scope,
        criteria,
        lead_subject,
        planned_start,
        planned_end,
        status,
    ) in AUDIT_SPECS:
        records.append(
            {
                "kind": "audit",
                "organization": org_key,
                "audit_code": audit_code,
                "title": title,
                "audit_type": audit_type,
                "scope": scope,
                "criteria": criteria,
                "lead_auditor": lead_subject,
                "planned_start": planned_start.isoformat(),
                "planned_end": planned_end.isoformat(),
                "status": status,
            }
        )
    for org_key, audit_code, control_code, test_status, notes in AUDIT_CONTROL_SPECS:
        records.append(
            {
                "kind": "audit_control",
                "organization": org_key,
                "audit_code": audit_code,
                "control_code": control_code,
                "test_status": test_status,
                "notes": notes,
            }
        )
    for (
        org_key,
        audit_code,
        control_code,
        objective,
        procedure,
        result,
        tester_subject,
        tested_at,
        notes,
    ) in AUDIT_TEST_SPECS:
        records.append(
            {
                "kind": "audit_test",
                "organization": org_key,
                "audit_code": audit_code,
                "control_code": control_code,
                "objective": objective,
                "procedure": procedure,
                "result": result,
                "tester": tester_subject,
                "tested_at": tested_at.isoformat(),
                "notes": notes,
            }
        )
    for (
        org_key,
        finding_code,
        audit_code,
        control_code,
        title,
        description,
        severity,
        root_cause,
        owner_subject,
        due_date,
        status,
    ) in FINDING_SPECS:
        records.append(
            {
                "kind": "finding",
                "organization": org_key,
                "finding_code": finding_code,
                "audit_code": audit_code,
                "control_code": control_code,
                "title": title,
                "description": description,
                "severity": severity,
                "root_cause": root_cause,
                "owner": owner_subject,
                "due_date": due_date.isoformat(),
                "status": status,
            }
        )
    for (
        org_key,
        action_code,
        title,
        description,
        finding_code,
        owner_subject,
        priority,
        status,
        progress_percent,
        due_date,
    ) in ACTION_SPECS:
        records.append(
            {
                "kind": "action",
                "organization": org_key,
                "action_code": action_code,
                "title": title,
                "description": description,
                "finding_code": finding_code,
                "owner": owner_subject,
                "priority": priority,
                "status": status,
                "progress_percent": progress_percent,
                "due_date": due_date.isoformat(),
            }
        )
    for org_key, action_code, author_subject, comment in ACTION_COMMENT_SPECS:
        records.append(
            {
                "kind": "action_comment",
                "organization": org_key,
                "action_code": action_code,
                "author": author_subject,
                "comment": comment,
            }
        )
    return tuple(records)


def _phase6_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE6_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase8_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE8_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase9_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE9_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase10_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE10_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    for org_key, connector_key, name, _, _, with_sync in INTEGRATION_DEMO_SPECS:
        records.append(
            {
                "kind": "integration",
                "organization": org_key,
                "connector": connector_key,
                "name": name,
                "simulated": True,
            }
        )
        if with_sync:
            records.append(
                {
                    "kind": "integration_sync",
                    "organization": org_key,
                    "connector": connector_key,
                    "mode": "simulated",
                }
            )
    return tuple(records)


def _phase12_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE12_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    for org_key, name, template_key, integration_connector in WORKFLOW_DEMO_SPECS:
        records.append(
            {
                "kind": "automation_workflow",
                "organization": org_key,
                "name": name,
                "template_key": template_key,
                "integration_connector": integration_connector,
                "synthetic": True,
            }
        )
    return tuple(records)


def _phase13_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE13_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase15_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE15_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    return tuple(records)


def _phase16_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for framework in COMPLIANCE_FRAMEWORK_SPECS:
        records.append(
            {
                "kind": "obligation_framework",
                "code": framework.code,
                "name": framework.name,
                "publisher": framework.publisher,
                "version": framework.version,
                "jurisdiction": framework.jurisdiction,
                "source_url": framework.source_url,
                "effective_from": framework.effective_from.isoformat(),
            }
        )
    for obligation in COMPLIANCE_OBLIGATION_SPECS:
        records.append(
            {
                "kind": "obligation",
                "framework": obligation.framework_code,
                "requirement_code": obligation.requirement_code,
                "title": obligation.title,
                "description": obligation.description,
                "source_reference": obligation.source_reference,
                "mappings": [
                    {
                        "iso_requirement": mapping.requirement_code,
                        "relationship": mapping.relationship,
                        "rationale": mapping.rationale,
                    }
                    for mapping in obligation.mappings
                ],
            }
        )
    return tuple(records)


def _iso27001_requirement_specs() -> tuple[tuple[str, str, str, str, str], ...]:
    """Return (requirement_code, title, description, source_reference, applicability_notes)."""
    specs: list[tuple[str, str, str, str, str]] = [
        (
            requirement_code,
            title,
            f"ISO/IEC 27001:2022 clause {requirement_code}: {title}. "
            "Management system requirement; see the licensed standard for the full text.",
            f"ISO/IEC 27001:2022, Clause {requirement_code}",
            "Applies to the ISMS scope. Read the requirement in the licensed standard.",
        )
        for requirement_code, title in ISO27001_CLAUSE_SPECS
    ]
    specs.extend(
        (
            requirement_code,
            title,
            f"ISO/IEC 27001:2022 Annex A control {requirement_code} ({theme}): {title}. "
            "Title only; see the licensed standard for the control text.",
            f"ISO/IEC 27001:2022, Annex A, {requirement_code}",
            "Record the applicability decision and justification in the Statement of "
            "Applicability. Check the control text in the licensed standard.",
        )
        for requirement_code, theme, title in ISO27001_ANNEX_A_SPECS
    )
    return tuple(specs)


def _phase14_records() -> tuple[dict[str, object], ...]:
    code, name, publisher, version, jurisdiction, source_url, license_notes = ISO27001_FRAMEWORK
    records: list[dict[str, object]] = [
        {
            "kind": "framework",
            "code": code,
            "name": name,
            "publisher": publisher,
            "version": version,
            "jurisdiction": jurisdiction,
            "source_url": source_url,
            "license_notes": license_notes,
        }
    ]
    for requirement_code, title, description, source_reference, _ in _iso27001_requirement_specs():
        records.append(
            {
                "kind": "requirement",
                "framework": code,
                "requirement_code": requirement_code,
                "title": title,
                "description": description,
                "source_reference": source_reference,
            }
        )
    return tuple(records)


def _phase11_records() -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    for role_name, codes in PHASE11_ROLE_PERMISSION_GRANTS.items():
        for code in codes:
            records.append({"kind": "role_permission_grant", "role": role_name, "permission": code})
    for activity_spec in PRIVACY_ACTIVITY_DEMO_SPECS:
        records.append(
            {
                "kind": "processing_activity",
                "organization": activity_spec[0],
                "activity_code": activity_spec[1],
                "name": activity_spec[2],
                "synthetic": True,
            }
        )
    for dpia_spec in DPIA_DEMO_SPECS:
        records.append(
            {
                "kind": "dpia",
                "organization": dpia_spec[0],
                "activity_code": dpia_spec[1],
                "title": dpia_spec[2],
                "synthetic": True,
            }
        )
    for dsr_spec in DSR_DEMO_SPECS:
        records.append(
            {
                "kind": "data_subject_request",
                "organization": dsr_spec[0],
                "request_code": dsr_spec[1],
                "synthetic": True,
            }
        )
    return tuple(records)


@dataclass(frozen=True)
class SeedManifest:
    name: str
    version: str
    synthetic_only: bool
    records: tuple[dict[str, object], ...] = ()

    @property
    def checksum(self) -> str:
        canonical = json.dumps(
            {
                "name": self.name,
                "version": self.version,
                "synthetic_only": self.synthetic_only,
                "records": list(self.records),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


FOUNDATION_SEED = SeedManifest(
    name="foundation-scaffold",
    version="phase0.1",
    synthetic_only=True,
)
PHASE1_DEMO_SEED = SeedManifest(
    name="phase1-demo-tenants",
    version="phase1.2",
    synthetic_only=True,
    records=_phase1_records(),
)
PHASE2_DEMO_SEED = SeedManifest(
    name="phase2-controls-demo",
    version="phase2.1",
    synthetic_only=True,
    records=_phase2_records(),
)
PHASE3_DEMO_SEED = SeedManifest(
    name="phase3-risk-demo",
    version="phase3.1",
    synthetic_only=True,
    records=_phase3_records(),
)
PHASE4_DEMO_SEED = SeedManifest(
    name="phase4-evidence-access",
    version="phase4.1",
    synthetic_only=True,
    records=_phase4_records(),
)
PHASE4_DOCUMENT_ACCESS_SEED = SeedManifest(
    name="phase4-document-access",
    version="phase4.2",
    synthetic_only=True,
    records=_phase4_document_records(),
)
PHASE5_DEMO_SEED = SeedManifest(
    name="phase5-audits-actions-demo",
    version="phase5.1",
    synthetic_only=True,
    records=_phase5_records(),
)
PHASE6_DEMO_SEED = SeedManifest(
    name="phase6-reporting-access",
    version="phase6.1",
    synthetic_only=True,
    records=_phase6_records(),
)
PHASE8_DEMO_SEED = SeedManifest(
    name="phase8-governance-extensions",
    version="phase8.1",
    synthetic_only=True,
    records=_phase8_records(),
)
PHASE9_DEMO_SEED = SeedManifest(
    name="phase9-upload-quarantine",
    version="phase9.1",
    synthetic_only=True,
    records=_phase9_records(),
)
PHASE10_DEMO_SEED = SeedManifest(
    name="phase10-integration-hub",
    version="phase10.1",
    synthetic_only=True,
    records=_phase10_records(),
)
PHASE11_DEMO_SEED = SeedManifest(
    name="phase11-privacy-operations",
    version="phase11.1",
    synthetic_only=True,
    records=_phase11_records(),
)
PHASE12_DEMO_SEED = SeedManifest(
    name="phase12-automation-engine",
    version="phase12.1",
    synthetic_only=True,
    records=_phase12_records(),
)
PHASE13_DEMO_SEED = SeedManifest(
    name="phase13-followup-grants",
    version="phase13.1",
    synthetic_only=True,
    records=_phase13_records(),
)
PHASE14_DEMO_SEED = SeedManifest(
    name="phase14-iso27001-catalog",
    version="phase14.1",
    synthetic_only=True,
    records=_phase14_records(),
)
PHASE15_DEMO_SEED = SeedManifest(
    name="phase15-action-approval-grants",
    version="phase15.1",
    synthetic_only=True,
    records=_phase15_records(),
)
PHASE16_DEMO_SEED = SeedManifest(
    name="phase16-compliance-mapping",
    version="phase16.1",
    synthetic_only=True,
    records=_phase16_records(),
)
SEED_MANIFESTS = (
    FOUNDATION_SEED,
    PHASE1_DEMO_SEED,
    PHASE2_DEMO_SEED,
    PHASE3_DEMO_SEED,
    PHASE4_DEMO_SEED,
    PHASE4_DOCUMENT_ACCESS_SEED,
    PHASE5_DEMO_SEED,
    PHASE6_DEMO_SEED,
    PHASE8_DEMO_SEED,
    PHASE9_DEMO_SEED,
    PHASE10_DEMO_SEED,
    PHASE11_DEMO_SEED,
    PHASE12_DEMO_SEED,
    PHASE13_DEMO_SEED,
    PHASE14_DEMO_SEED,
    PHASE15_DEMO_SEED,
    PHASE16_DEMO_SEED,
)


@dataclass(frozen=True)
class SeedOutcome:
    status: Literal["applied", "already_applied"]
    name: str
    row_count: int


class SeedConflictError(RuntimeError):
    """Raised when an applied seed differs or the environment is not allowed."""


def _seed_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"grc-nexus:phase1:{key}")


async def _apply_foundation(_: AsyncSession) -> int:
    return 0


async def _apply_phase1_demo(session: AsyncSession) -> int:
    created = 0

    organizations: dict[str, Organization] = {}
    for key, name, slug in ORGANIZATION_SPECS:
        organization = Organization(
            id=_seed_uuid(f"organization:{slug}"),
            name=name,
            slug=slug,
            status="active",
            timezone="UTC",
            default_locale="en",
        )
        session.add(organization)
        organizations[key] = organization
        created += 1

    users: dict[str, User] = {}
    for subject, email, display_name in USER_SPECS:
        user = User(
            id=_seed_uuid(f"user:{subject}"),
            identity_provider_subject=subject,
            email=email,
            display_name=display_name,
            status="active",
        )
        session.add(user)
        users[subject] = user
        created += 1
    await session.flush()

    roles_by_org: dict[str, dict[str, Role]] = {}
    for key, organization in organizations.items():
        roles = await create_default_roles(session, organization.id)
        roles_by_org[key] = roles
        created += len(DEFAULT_ROLE_DEFINITIONS)
        created += sum(len(codes) for _, _, codes in DEFAULT_ROLE_DEFINITIONS)

    memberships: list[tuple[str, str, OrganizationMembership]] = []
    for org_key, subject, role_name in MEMBERSHIP_SPECS:
        membership = OrganizationMembership(
            id=_seed_uuid(f"membership:{org_key}:{subject}"),
            tenant_id=organizations[org_key].id,
            user_id=users[subject].id,
            status="active",
        )
        session.add(membership)
        memberships.append((org_key, role_name, membership))
        created += 1
    await session.flush()

    for org_key, role_name, membership in memberships:
        session.add(
            MembershipRole(
                tenant_id=membership.tenant_id,
                membership_id=membership.id,
                role_id=roles_by_org[org_key][role_name].id,
            )
        )
        created += 1
    await session.flush()
    return created


async def _apply_phase2_demo(session: AsyncSession) -> int:
    created = 0
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }

    frameworks: dict[str, Framework] = {}
    for code, name, publisher, version, jurisdiction, source_url, license_notes in FRAMEWORK_SPECS:
        framework = Framework(
            id=_seed_uuid(f"phase2:framework:{code}"),
            tenant_id=None,
            code=code,
            name=name,
            publisher=publisher,
            version=version,
            jurisdiction=jurisdiction,
            source_url=source_url,
            license_notes=license_notes,
            effective_from=date(2026, 1, 1),
            status="active",
        )
        session.add(framework)
        frameworks[code] = framework
        created += 1
    await session.flush()

    requirements: dict[str, Requirement] = {}
    for framework_code, requirement_code, title, description, source_reference in REQUIREMENT_SPECS:
        requirement = Requirement(
            id=_seed_uuid(f"phase2:requirement:{requirement_code}"),
            tenant_id=None,
            framework_id=frameworks[framework_code].id,
            requirement_code=requirement_code,
            title=title,
            description_or_summary=description,
            source_reference=source_reference,
            applicability_notes="Synthetic demo requirement for local testing.",
            effective_from=date(2026, 1, 1),
            status="active",
        )
        session.add(requirement)
        requirements[requirement_code] = requirement
        created += 1
    await session.flush()

    controls: dict[tuple[str, str], Control] = {}
    for (
        org_key,
        control_code,
        title,
        description,
        domain,
        control_type,
        owner_subject,
        status,
        review_date,
    ) in CONTROL_SPECS:
        control = Control(
            id=_seed_uuid(f"phase2:control:{org_key}:{control_code}"),
            tenant_id=organization_ids[org_key],
            control_code=control_code,
            title=title,
            description=description,
            control_domain=domain,
            control_type=control_type,
            owner_membership_id=_seed_uuid(f"membership:{org_key}:{owner_subject}"),
            implementation_status=status,
            review_date=review_date,
        )
        session.add(control)
        controls[(org_key, control_code)] = control
        created += 1
    await session.flush()

    for (
        org_key,
        control_code,
        requirement_code,
        mapping_type,
        rationale,
        confidence,
        review_status,
        reviewer_subject,
        source_reference,
    ) in MAPPING_SPECS:
        reviewed_at = datetime.now(UTC) if reviewer_subject is not None else None
        session.add(
            ControlRequirementMapping(
                id=_seed_uuid(f"phase2:mapping:{org_key}:{control_code}:{requirement_code}"),
                tenant_id=organization_ids[org_key],
                control_id=controls[(org_key, control_code)].id,
                requirement_id=requirements[requirement_code].id,
                mapping_type=mapping_type,
                rationale=rationale,
                confidence=confidence,
                review_status=review_status,
                source_reference=source_reference,
                reviewed_by_membership_id=(
                    _seed_uuid(f"membership:{org_key}:{reviewer_subject}")
                    if reviewer_subject is not None
                    else None
                ),
                reviewed_at=reviewed_at,
            )
        )
        created += 1
    await session.flush()

    for (
        org_key,
        control_code,
        assessor_subject,
        result,
        scope,
        notes,
        assessment_date,
        next_review_date,
    ) in ASSESSMENT_SPECS:
        control = controls[(org_key, control_code)]
        assessment = ControlAssessment(
            id=_seed_uuid(f"phase2:assessment:{org_key}:{control_code}:{assessment_date}"),
            tenant_id=organization_ids[org_key],
            control_id=control.id,
            assessment_date=assessment_date,
            assessor_membership_id=_seed_uuid(f"membership:{org_key}:{assessor_subject}"),
            result=result,
            scope=scope,
            notes=notes,
            next_review_date=next_review_date,
        )
        session.add(assessment)
        session.add(
            ControlStatusHistory(
                id=_seed_uuid(f"phase2:history:{org_key}:{control_code}:{assessment_date}"),
                tenant_id=organization_ids[org_key],
                control_id=control.id,
                from_status="not_assessed",
                to_status=result,
                changed_by_membership_id=_seed_uuid(f"membership:{org_key}:{assessor_subject}"),
                source="assessment",
                note=scope,
            )
        )
        created += 2
    await session.flush()

    for org_key, requirement_code, applicability, rationale, approval_status, approver in SOA_SPECS:
        approved_at = datetime.now(UTC) if approval_status == "approved" else None
        session.add(
            SoAEntry(
                id=_seed_uuid(f"phase2:soa:{org_key}:{requirement_code}"),
                tenant_id=organization_ids[org_key],
                requirement_id=requirements[requirement_code].id,
                applicability=applicability,
                rationale=rationale,
                approval_status=approval_status,
                approved_by_membership_id=(
                    _seed_uuid(f"membership:{org_key}:{approver}") if approver else None
                ),
                approved_at=approved_at,
            )
        )
        created += 1
    await session.flush()

    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_key, org_id in organization_ids.items():
        for role_name, codes in PHASE2_ROLE_PERMISSION_GRANTS.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(f"Default role {role_name!r} is missing for {org_key}.")
            for code in codes:
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase3_demo(session: AsyncSession) -> int:
    created = 0
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }

    categories: dict[tuple[str, str], RiskCategory] = {}
    for org_key, name, description in RISK_CATEGORY_SPECS:
        category = RiskCategory(
            id=_seed_uuid(f"phase3:risk_category:{org_key}:{name}"),
            tenant_id=organization_ids[org_key],
            name=name,
            description=description,
        )
        session.add(category)
        categories[(org_key, name)] = category
        created += 1
    await session.flush()

    risks: dict[tuple[str, str], Risk] = {}
    for (
        org_key,
        risk_code,
        title,
        statement,
        cause,
        event,
        consequence,
        category_name,
        owner_subject,
        treatment_option,
        status,
        inherent_likelihood,
        inherent_impact,
        residual_likelihood,
        residual_impact,
        review_date,
    ) in RISK_SPECS:
        owner_membership_id = _seed_uuid(f"membership:{org_key}:{owner_subject}")
        risk = Risk(
            id=_seed_uuid(f"phase3:risk:{org_key}:{risk_code}"),
            tenant_id=organization_ids[org_key],
            risk_code=risk_code,
            title=title,
            risk_statement=statement,
            cause=cause,
            event=event,
            consequence=consequence,
            category_id=categories[(org_key, category_name)].id,
            owner_membership_id=owner_membership_id,
            treatment_option=treatment_option,
            status=status,
            inherent_likelihood=inherent_likelihood,
            inherent_impact=inherent_impact,
            inherent_score=inherent_likelihood * inherent_impact,
            residual_likelihood=residual_likelihood,
            residual_impact=residual_impact,
            residual_score=(
                residual_likelihood * residual_impact
                if residual_likelihood is not None and residual_impact is not None
                else None
            ),
            scoring_model_version=RISK_SCORING_MODEL,
            review_date=review_date,
        )
        session.add(risk)
        risks[(org_key, risk_code)] = risk
        session.add(
            RiskStatusHistory(
                id=_seed_uuid(f"phase3:risk_status_history:{org_key}:{risk_code}"),
                tenant_id=organization_ids[org_key],
                risk_id=risk.id,
                from_status=None,
                to_status=status,
                changed_by_membership_id=owner_membership_id,
                source="manual",
                note="Risk created",
            )
        )
        created += 2
    await session.flush()

    for org_key, risk_code, control_code, relationship_type in RISK_CONTROL_LINK_SPECS:
        session.add(
            RiskControl(
                id=_seed_uuid(f"phase3:risk_control:{org_key}:{risk_code}:{control_code}"),
                tenant_id=organization_ids[org_key],
                risk_id=risks[(org_key, risk_code)].id,
                control_id=_seed_uuid(f"phase2:control:{org_key}:{control_code}"),
                relationship_type=relationship_type,
            )
        )
        created += 1
    await session.flush()

    for org_key, risk_code, description, owner_subject, target_date, status in RISK_TREATMENT_SPECS:
        session.add(
            RiskTreatment(
                id=_seed_uuid(f"phase3:risk_treatment:{org_key}:{risk_code}:{target_date}"),
                tenant_id=organization_ids[org_key],
                risk_id=risks[(org_key, risk_code)].id,
                treatment_description=description,
                owner_membership_id=_seed_uuid(f"membership:{org_key}:{owner_subject}"),
                target_date=target_date,
                status=status,
            )
        )
        created += 1
    await session.flush()

    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_key, org_id in organization_ids.items():
        for role_name, codes in PHASE3_ROLE_PERMISSION_GRANTS.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(f"Default role {role_name!r} is missing for {org_key}.")
            for code in codes:
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase4_demo(session: AsyncSession) -> int:
    created = 0
    organization_ids = list(await session.scalars(select(Organization.id)))
    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_id in organization_ids:
        for role_name, codes in PHASE4_ROLE_PERMISSION_GRANTS.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(
                    f"Default role {role_name!r} is missing for organization {org_id}."
                )
            for code in codes:
                if code not in permission_ids:
                    raise RuntimeError(f"Permission {code!r} is missing. Run migrations first.")
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase4_document_demo(session: AsyncSession) -> int:
    created = 0
    organization_ids = list(await session.scalars(select(Organization.id)))
    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_id in organization_ids:
        for role_name, codes in PHASE4_DOCUMENT_ROLE_PERMISSION_GRANTS.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(
                    f"Default role {role_name!r} is missing for organization {org_id}."
                )
            for code in codes:
                if code not in permission_ids:
                    raise RuntimeError(f"Permission {code!r} is missing. Run migrations first.")
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase5_demo(session: AsyncSession) -> int:
    created = 0
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }

    audits: dict[tuple[str, str], Audit] = {}
    for (
        org_key,
        audit_code,
        title,
        audit_type,
        scope,
        criteria,
        lead_subject,
        planned_start,
        planned_end,
        status,
    ) in AUDIT_SPECS:
        audit = Audit(
            id=_seed_uuid(f"phase5:audit:{org_key}:{audit_code}"),
            tenant_id=organization_ids[org_key],
            audit_code=audit_code,
            title=title,
            audit_type=audit_type,
            scope=scope,
            criteria=criteria,
            lead_auditor_membership_id=_seed_uuid(f"membership:{org_key}:{lead_subject}"),
            planned_start=planned_start,
            planned_end=planned_end,
            status=status,
            approval_status="approved",
            approved_by_membership_id=_seed_uuid(f"membership:{org_key}:dev-{org_key}-admin"),
            approved_at=datetime(
                planned_start.year, planned_start.month, planned_start.day, tzinfo=UTC
            ),
        )
        session.add(audit)
        audits[(org_key, audit_code)] = audit
        created += 1
    await session.flush()

    for org_key, audit_code, control_code, test_status, notes in AUDIT_CONTROL_SPECS:
        session.add(
            AuditControl(
                id=_seed_uuid(f"phase5:audit_control:{org_key}:{audit_code}:{control_code}"),
                tenant_id=organization_ids[org_key],
                audit_id=audits[(org_key, audit_code)].id,
                control_id=_seed_uuid(f"phase2:control:{org_key}:{control_code}"),
                test_status=test_status,
                notes=notes,
            )
        )
        created += 1
    await session.flush()

    for (
        org_key,
        audit_code,
        control_code,
        objective,
        procedure,
        result,
        tester_subject,
        tested_at,
        notes,
    ) in AUDIT_TEST_SPECS:
        tested = result != "not_tested"
        session.add(
            AuditTest(
                id=_seed_uuid(f"phase5:audit_test:{org_key}:{audit_code}:{control_code}"),
                tenant_id=organization_ids[org_key],
                audit_id=audits[(org_key, audit_code)].id,
                control_id=_seed_uuid(f"phase2:control:{org_key}:{control_code}"),
                test_objective=objective,
                test_procedure=procedure,
                result=result,
                tested_by_membership_id=(
                    _seed_uuid(f"membership:{org_key}:{tester_subject}") if tested else None
                ),
                tested_at=tested_at if tested else None,
                notes=notes,
            )
        )
        created += 1
    await session.flush()

    findings: dict[tuple[str, str], Finding] = {}
    for (
        org_key,
        finding_code,
        audit_code,
        control_code,
        title,
        description,
        severity,
        root_cause,
        owner_subject,
        due_date,
        status,
    ) in FINDING_SPECS:
        finding = Finding(
            id=_seed_uuid(f"phase5:finding:{org_key}:{finding_code}"),
            tenant_id=organization_ids[org_key],
            finding_code=finding_code,
            audit_id=audits[(org_key, audit_code)].id,
            control_id=_seed_uuid(f"phase2:control:{org_key}:{control_code}"),
            title=title,
            description=description,
            severity=severity,
            root_cause=root_cause,
            owner_membership_id=_seed_uuid(f"membership:{org_key}:{owner_subject}"),
            due_date=due_date,
            status=status,
        )
        session.add(finding)
        findings[(org_key, finding_code)] = finding
        created += 1
    await session.flush()

    actions: dict[tuple[str, str], Action] = {}
    for (
        org_key,
        action_code,
        title,
        description,
        finding_code,
        owner_subject,
        priority,
        status,
        progress_percent,
        due_date,
    ) in ACTION_SPECS:
        action = Action(
            id=_seed_uuid(f"phase5:action:{org_key}:{action_code}"),
            tenant_id=organization_ids[org_key],
            action_code=action_code,
            title=title,
            description=description,
            source_type="finding",
            finding_id=findings[(org_key, finding_code)].id,
            owner_membership_id=_seed_uuid(f"membership:{org_key}:{owner_subject}"),
            priority=priority,
            status=status,
            progress_percent=progress_percent,
            due_date=due_date,
        )
        session.add(action)
        actions[(org_key, action_code)] = action
        created += 1
    await session.flush()

    for org_key, action_code, author_subject, comment in ACTION_COMMENT_SPECS:
        session.add(
            ActionComment(
                id=_seed_uuid(f"phase5:action_comment:{org_key}:{action_code}:1"),
                tenant_id=organization_ids[org_key],
                action_id=actions[(org_key, action_code)].id,
                author_membership_id=_seed_uuid(f"membership:{org_key}:{author_subject}"),
                comment=comment,
            )
        )
        created += 1
    await session.flush()

    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_key, org_id in organization_ids.items():
        for role_name, codes in PHASE5_ROLE_PERMISSION_GRANTS.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(f"Default role {role_name!r} is missing for {org_key}.")
            for code in codes:
                if code not in permission_ids:
                    raise RuntimeError(f"Permission {code!r} is missing. Run migrations first.")
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase6_demo(session: AsyncSession) -> int:
    created = 0
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }
    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_key, org_id in organization_ids.items():
        for role_name, codes in PHASE6_ROLE_PERMISSION_GRANTS.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(f"Default role {role_name!r} is missing for {org_key}.")
            for code in codes:
                if code not in permission_ids:
                    raise RuntimeError(f"Permission {code!r} is missing. Run migrations first.")
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_role_grants(session: AsyncSession, grants: dict[str, tuple[str, ...]]) -> int:
    created = 0
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }
    permission_ids = {
        code: permission_id
        for permission_id, code in (
            await session.execute(select(Permission.id, Permission.code))
        ).all()
    }
    for org_key, org_id in organization_ids.items():
        for role_name, codes in grants.items():
            role = await session.scalar(
                select(Role).where(Role.tenant_id == org_id, Role.name == role_name)
            )
            if role is None:
                raise RuntimeError(f"Default role {role_name!r} is missing for {org_key}.")
            for code in codes:
                if code not in permission_ids:
                    raise RuntimeError(f"Permission {code!r} is missing. Run migrations first.")
                existing = await session.scalar(
                    select(RolePermission.role_id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == permission_ids[code],
                    )
                )
                if existing is not None:
                    continue
                session.add(
                    RolePermission(
                        tenant_id=org_id,
                        role_id=role.id,
                        permission_id=permission_ids[code],
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase8_demo(session: AsyncSession) -> int:
    return await _apply_role_grants(session, PHASE8_ROLE_PERMISSION_GRANTS)


async def _apply_phase9_demo(session: AsyncSession) -> int:
    return await _apply_role_grants(session, PHASE9_ROLE_PERMISSION_GRANTS)


async def _apply_phase10_demo(session: AsyncSession) -> int:
    created = await _apply_role_grants(session, PHASE10_ROLE_PERMISSION_GRANTS)
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }
    admin_subjects = {"acme": "dev-acme-admin", "globex": "dev-globex-admin"}
    tested_at = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    sync_at = datetime(2026, 12, 20, 9, 5, tzinfo=UTC)
    for (
        org_key,
        connector_key,
        name,
        description,
        instance_url,
        with_sync,
    ) in INTEGRATION_DEMO_SPECS:
        org_id = organization_ids[org_key]
        admin_membership_id = _seed_uuid(f"membership:{org_key}:{admin_subjects[org_key]}")
        connector = get_connector(connector_key)
        integration_id = _seed_uuid(f"phase10:integration:{org_key}:{connector_key}")
        session.add(
            Integration(
                id=integration_id,
                tenant_id=org_id,
                connector_key=connector_key,
                name=name,
                description=description,
                status="active",
                config={"instance_url": instance_url},
                credentials_ciphertext=None,
                credentials_nonce=None,
                credentials_fields=[],
                last_test_status="simulated",
                last_test_at=tested_at,
                last_test_message=(
                    "Demonstration record: simulation only, no external service was contacted."
                ),
                last_sync_status="completed" if with_sync else "never",
                last_sync_at=sync_at if with_sync else None,
                created_by_membership_id=admin_membership_id,
                created_at=tested_at,
                updated_at=tested_at,
            )
        )
        created += 1
        if with_sync:
            session.add(
                IntegrationSyncRun(
                    id=_seed_uuid(f"phase10:sync:{org_key}:{connector_key}:1"),
                    tenant_id=org_id,
                    integration_id=integration_id,
                    trigger="manual",
                    mode="simulated",
                    status="completed",
                    records_fetched=connector.simulated_record_count,
                    duration_ms=120,
                    error_message=None,
                    summary={
                        "simulated": True,
                        "record_count": connector.simulated_record_count,
                        "entity": connector.simulated_entity or "records",
                        "note": (
                            "Synthetic demonstration sync. No external service was contacted."
                        ),
                    },
                    started_at=sync_at,
                    finished_at=sync_at,
                    triggered_by_membership_id=admin_membership_id,
                )
            )
            created += 1
    await session.flush()
    return created


async def _apply_phase11_demo(session: AsyncSession) -> int:
    created = await _apply_role_grants(session, PHASE11_ROLE_PERMISSION_GRANTS)
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }
    admin_subjects = {"acme": "dev-acme-admin", "globex": "dev-globex-admin"}
    recorded_at = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    activity_ids: dict[tuple[str, str], uuid.UUID] = {}
    for (
        org_key,
        activity_code,
        name,
        purpose,
        lawful_basis,
        controller_role,
        special_category_data,
        data_subjects,
        personal_data,
        systems,
        retention,
        transfer,
        status,
        last_reviewed,
        next_review,
    ) in PRIVACY_ACTIVITY_DEMO_SPECS:
        org_id = organization_ids[org_key]
        activity_id = _seed_uuid(f"phase11:activity:{org_key}:{activity_code}")
        activity_ids[(org_key, activity_code)] = activity_id
        session.add(
            ProcessingActivity(
                id=activity_id,
                tenant_id=org_id,
                activity_code=activity_code,
                name=name,
                purpose=purpose,
                lawful_basis=lawful_basis,
                controller_role=controller_role,
                special_category_data=special_category_data,
                data_subject_categories=data_subjects,
                personal_data_categories=personal_data,
                systems=systems,
                retention_period=retention,
                transfer_mechanism=transfer,
                vendor_id=None,
                owner_membership_id=_seed_uuid(f"membership:{org_key}:{admin_subjects[org_key]}"),
                status=status,
                last_reviewed_at=last_reviewed,
                next_review_at=next_review,
                created_at=recorded_at,
                updated_at=recorded_at,
            )
        )
        created += 1
    await session.flush()
    for (
        d_org_key,
        d_activity_code,
        d_title,
        d_status,
        d_screening,
        d_risk_rating,
        d_necessity,
        d_risk_description,
        d_mitigation,
        d_residual,
        d_dpo_opinion,
        d_next_review,
    ) in DPIA_DEMO_SPECS:
        d_org_id = organization_ids[d_org_key]
        session.add(
            Dpia(
                id=_seed_uuid(f"phase11:dpia:{d_org_key}:{d_activity_code}"),
                tenant_id=d_org_id,
                processing_activity_id=activity_ids[(d_org_key, d_activity_code)],
                title=d_title,
                status=d_status,
                screening_outcome=d_screening,
                risk_rating=d_risk_rating,
                necessity_assessment=d_necessity,
                risk_description=d_risk_description,
                mitigation_measures=d_mitigation,
                residual_risk_rating=d_residual,
                dpo_opinion=d_dpo_opinion,
                next_review_at=d_next_review,
                created_by_membership_id=_seed_uuid(
                    f"membership:{d_org_key}:{admin_subjects[d_org_key]}"
                ),
                created_at=recorded_at,
                updated_at=recorded_at,
            )
        )
        created += 1
    await session.flush()
    for (
        q_org_key,
        q_request_code,
        q_request_type,
        q_requester_name,
        q_identity_verified,
        q_received_at,
        q_status,
        q_activity_code,
    ) in DSR_DEMO_SPECS:
        q_org_id = organization_ids[q_org_key]
        session.add(
            DataSubjectRequest(
                id=_seed_uuid(f"phase11:dsr:{q_org_key}:{q_request_code}"),
                tenant_id=q_org_id,
                request_code=q_request_code,
                request_type=q_request_type,
                requester_name=q_requester_name,
                identity_verified=q_identity_verified,
                received_at=q_received_at,
                due_at=compute_dsr_due_date(q_received_at),
                status=q_status,
                processing_activity_id=activity_ids.get((q_org_key, q_activity_code)),
                resolution_summary=None,
                completed_at=None,
                created_by_membership_id=_seed_uuid(
                    f"membership:{q_org_key}:{admin_subjects[q_org_key]}"
                ),
                created_at=recorded_at,
                updated_at=recorded_at,
            )
        )
        created += 1
    await session.flush()
    return created


async def _apply_phase12_demo(session: AsyncSession) -> int:
    created = await _apply_role_grants(session, PHASE12_ROLE_PERMISSION_GRANTS)
    organization_ids = {
        key: _seed_uuid(f"organization:{slug}") for key, _, slug in ORGANIZATION_SPECS
    }
    admin_subjects = {"acme": "dev-acme-admin", "globex": "dev-globex-admin"}
    recorded_at = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    for org_key, name, template_key, integration_connector in WORKFLOW_DEMO_SPECS:
        template = get_workflow_template(template_key)
        integration_id = (
            _seed_uuid(f"phase10:integration:{org_key}:{integration_connector}")
            if integration_connector is not None
            else None
        )
        session.add(
            AutomationWorkflow(
                id=_seed_uuid(f"phase12:workflow:{org_key}:{template_key}"),
                tenant_id=organization_ids[org_key],
                template_key=template.key,
                name=name,
                trigger_type=template.trigger_type.value,
                integration_id=integration_id,
                recipient_membership_id=None,
                status="active",
                created_by_membership_id=_seed_uuid(
                    f"membership:{org_key}:{admin_subjects[org_key]}"
                ),
                created_at=recorded_at,
                updated_at=recorded_at,
            )
        )
        created += 1
    await session.flush()
    return created


async def _apply_phase13_demo(session: AsyncSession) -> int:
    return await _apply_role_grants(session, PHASE13_ROLE_PERMISSION_GRANTS)


async def _apply_phase15_demo(session: AsyncSession) -> int:
    return await _apply_role_grants(session, PHASE15_ROLE_PERMISSION_GRANTS)


async def _apply_phase16_demo(session: AsyncSession) -> int:
    created = 0
    frameworks: dict[str, Framework] = {}
    for spec in COMPLIANCE_FRAMEWORK_SPECS:
        framework = Framework(
            id=_seed_uuid(f"phase16:framework:{spec.code}"),
            tenant_id=None,
            code=spec.code,
            name=spec.name,
            publisher=spec.publisher,
            version=spec.version,
            jurisdiction=spec.jurisdiction,
            source_url=spec.source_url,
            license_notes=SYNTHETIC_OBLIGATION_NOTES,
            effective_from=spec.effective_from,
            effective_to=spec.effective_to,
            status="active",
        )
        session.add(framework)
        frameworks[spec.code] = framework
        created += 1
    await session.flush()

    obligations: dict[str, Requirement] = {}
    for obligation in COMPLIANCE_OBLIGATION_SPECS:
        framework = frameworks[obligation.framework_code]
        requirement = Requirement(
            id=_seed_uuid(f"phase16:requirement:{obligation.requirement_code}"),
            tenant_id=None,
            framework_id=framework.id,
            requirement_code=obligation.requirement_code,
            title=obligation.title,
            description_or_summary=obligation.description,
            source_reference=obligation.source_reference,
            applicability_notes=SYNTHETIC_OBLIGATION_NOTES,
            effective_from=obligation_framework_effective_from(obligation.framework_code),
            status="active",
        )
        session.add(requirement)
        obligations[obligation.requirement_code] = requirement
        created += 1
    await session.flush()

    iso_rows = (
        await session.execute(
            select(Requirement.id, Requirement.requirement_code)
            .join(Framework, Framework.id == Requirement.framework_id)
            .where(
                Framework.code == ISO27001_FRAMEWORK[0],
                Requirement.tenant_id.is_(None),
            )
        )
    ).all()
    iso_ids = {requirement_code: requirement_id for requirement_id, requirement_code in iso_rows}
    required_iso_codes = {
        mapping.requirement_code
        for obligation in COMPLIANCE_OBLIGATION_SPECS
        for mapping in obligation.mappings
    }
    missing_iso_codes = sorted(required_iso_codes - set(iso_ids))
    if missing_iso_codes:
        raise RuntimeError(
            "Compliance seed requires the ISO/IEC 27001:2022 catalog. Missing: "
            + ", ".join(missing_iso_codes)
        )

    admin_subjects = {
        org_key: subject
        for org_key, subject, role_name in MEMBERSHIP_SPECS
        if role_name == "Organization Administrator"
    }
    reviewed_at = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    for org_key, _name, slug in ORGANIZATION_SPECS:
        organization_id = _seed_uuid(f"organization:{slug}")
        admin_membership_id = _seed_uuid(f"membership:{org_key}:{admin_subjects[org_key]}")
        for obligation in COMPLIANCE_OBLIGATION_SPECS:
            target = obligations[obligation.requirement_code]
            for mapping in obligation.mappings:
                session.add(
                    CrossFrameworkMapping(
                        id=_seed_uuid(
                            "phase16:mapping:"
                            f"{org_key}:{obligation.requirement_code}:{mapping.requirement_code}"
                        ),
                        tenant_id=organization_id,
                        source_requirement_id=iso_ids[mapping.requirement_code],
                        target_requirement_id=target.id,
                        relationship=mapping.relationship,
                        rationale=mapping.rationale,
                        status="approved",
                        created_by_membership_id=admin_membership_id,
                        reviewed_by_membership_id=admin_membership_id,
                        reviewed_at=reviewed_at,
                        review_note="Synthetic seed mapping reviewed by the demo administrator.",
                    )
                )
                created += 1
    await session.flush()
    return created


async def _apply_phase14_demo(session: AsyncSession) -> int:
    code, name, publisher, version, jurisdiction, source_url, license_notes = ISO27001_FRAMEWORK
    effective_from = date(2022, 10, 25)
    framework = Framework(
        id=_seed_uuid(f"phase14:framework:{code}"),
        tenant_id=None,
        code=code,
        name=name,
        publisher=publisher,
        version=version,
        jurisdiction=jurisdiction,
        source_url=source_url,
        license_notes=license_notes,
        effective_from=effective_from,
        status="active",
    )
    session.add(framework)
    await session.flush()

    specs = _iso27001_requirement_specs()
    for requirement_code, title, description, source_reference, notes in specs:
        session.add(
            Requirement(
                id=_seed_uuid(f"phase14:requirement:{requirement_code}"),
                tenant_id=None,
                framework_id=framework.id,
                requirement_code=requirement_code,
                title=title,
                description_or_summary=description,
                source_reference=source_reference,
                applicability_notes=notes,
                effective_from=effective_from,
                status="active",
            )
        )
    await session.flush()
    return 1 + len(specs)


SeedApplier = Callable[[AsyncSession], Awaitable[int]]
_SEED_APPLIERS: dict[str, SeedApplier] = {
    FOUNDATION_SEED.name: _apply_foundation,
    PHASE1_DEMO_SEED.name: _apply_phase1_demo,
    PHASE2_DEMO_SEED.name: _apply_phase2_demo,
    PHASE3_DEMO_SEED.name: _apply_phase3_demo,
    PHASE4_DEMO_SEED.name: _apply_phase4_demo,
    PHASE4_DOCUMENT_ACCESS_SEED.name: _apply_phase4_document_demo,
    PHASE5_DEMO_SEED.name: _apply_phase5_demo,
    PHASE6_DEMO_SEED.name: _apply_phase6_demo,
    PHASE8_DEMO_SEED.name: _apply_phase8_demo,
    PHASE9_DEMO_SEED.name: _apply_phase9_demo,
    PHASE10_DEMO_SEED.name: _apply_phase10_demo,
    PHASE11_DEMO_SEED.name: _apply_phase11_demo,
    PHASE12_DEMO_SEED.name: _apply_phase12_demo,
    PHASE13_DEMO_SEED.name: _apply_phase13_demo,
    PHASE14_DEMO_SEED.name: _apply_phase14_demo,
    PHASE15_DEMO_SEED.name: _apply_phase15_demo,
    PHASE16_DEMO_SEED.name: _apply_phase16_demo,
}


async def run_seed(
    session_factory: async_sessionmaker[AsyncSession],
    manifest: SeedManifest = FOUNDATION_SEED,
) -> SeedOutcome:
    if not manifest.synthetic_only:
        raise ValueError("Only synthetic seed manifests are allowed.")
    applier = _SEED_APPLIERS.get(manifest.name)
    if applier is None:
        raise SeedConflictError(f"Seed {manifest.name!r} has no applier.")

    checksum = manifest.checksum
    async with session_factory() as session:
        existing = await session.scalar(select(SeedRun).where(SeedRun.name == manifest.name))
        if existing is not None:
            return _outcome_for_existing(existing, manifest, checksum)

        row_count = await applier(session)

        session.add(
            SeedRun(
                name=manifest.name,
                seed_version=manifest.version,
                checksum=checksum,
                row_count=row_count,
            )
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            existing = await session.scalar(select(SeedRun).where(SeedRun.name == manifest.name))
            if existing is not None:
                return _outcome_for_existing(existing, manifest, checksum)
            raise SeedConflictError(
                f"Seed {manifest.name!r} could not be recorded because of a conflict."
            ) from exc

        return SeedOutcome(
            status="applied",
            name=manifest.name,
            row_count=row_count,
        )


def _outcome_for_existing(
    existing: SeedRun,
    manifest: SeedManifest,
    checksum: str,
) -> SeedOutcome:
    if existing.seed_version != manifest.version or existing.checksum != checksum:
        raise SeedConflictError(
            f"Seed {manifest.name!r} already exists with a different version or checksum."
        )
    return SeedOutcome(
        status="already_applied",
        name=existing.name,
        row_count=existing.row_count,
    )


async def run_all_seeds(
    session_factory: async_sessionmaker[AsyncSession],
) -> list[SeedOutcome]:
    return [await run_seed(session_factory, manifest) for manifest in SEED_MANIFESTS]


async def _run_all(settings: Settings) -> list[SeedOutcome]:
    if settings.app_env not in {AppEnvironment.LOCAL, AppEnvironment.TEST}:
        raise SeedConflictError(
            "Synthetic demo seeding is disabled outside local and test environments."
        )

    engine = create_engine(settings, admin=True)
    try:
        return await run_all_seeds(create_session_factory(engine))
    finally:
        await engine.dispose()


def main() -> int:
    try:
        settings = get_settings()
        outcomes = asyncio.run(_run_all(settings))
    except ValidationError:
        print("Seed failed: invalid configuration. Check the API settings.", file=sys.stderr)
        return 1
    except SeedConflictError as exc:
        print(f"Seed failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Seed failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and run the migrations.",
            file=sys.stderr,
        )
        return 1

    for outcome in outcomes:
        if outcome.status == "applied":
            print(f"Applied synthetic seed {outcome.name} with {outcome.row_count} records.")
        else:
            print(f"Seed {outcome.name} is already applied. No changes made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
