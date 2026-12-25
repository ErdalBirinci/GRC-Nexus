"""Permission codes used for tenant-scoped API authorization."""

from enum import StrEnum


class PermissionCode(StrEnum):
    ORGANIZATION_READ = "organization.read"
    ORGANIZATION_UPDATE = "organization.update"
    USER_READ = "user.read"
    USER_MANAGE = "user.manage"
    ROLE_READ = "role.read"
    ROLE_MANAGE = "role.manage"
    AUDIT_READ = "audit.read"
    FRAMEWORK_READ = "framework.read"
    CONTROL_READ = "control.read"
    CONTROL_MANAGE = "control.manage"
    ASSESSMENT_MANAGE = "assessment.manage"
    SOA_EXPORT = "soa.export"
    RISK_READ = "risk.read"
    RISK_MANAGE = "risk.manage"
    EVIDENCE_READ = "evidence.read"
    EVIDENCE_MANAGE = "evidence.manage"
    EVIDENCE_REVIEW = "evidence.review"
