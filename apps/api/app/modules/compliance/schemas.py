"""Compliance coverage API schemas."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class CoverageStatus(StrEnum):
    COVERED = "covered"
    PARTIAL = "partial"
    GAP = "gap"


class ComplianceMappedRequirement(BaseModel):
    requirement_id: uuid.UUID
    requirement_code: str
    title: str
    framework_code: str
    framework_name: str
    relationship: str
    rationale: str


class ComplianceControl(BaseModel):
    id: uuid.UUID
    control_code: str
    title: str
    implementation_status: str


class ComplianceObligationItem(BaseModel):
    requirement_id: uuid.UUID
    requirement_code: str
    title: str
    description: str
    source_reference: str
    framework_id: uuid.UUID
    framework_code: str
    framework_name: str
    mapped_requirements: list[ComplianceMappedRequirement]
    mapped_controls: list[ComplianceControl]
    control_count: int
    implemented_control_count: int
    evidence_count: int
    reviewed_evidence_count: int
    status: CoverageStatus
    suggestion: str


class ComplianceFrameworkSummary(BaseModel):
    framework_id: uuid.UUID
    framework_code: str
    framework_name: str
    total: int
    covered: int
    partial: int
    gap: int


class ComplianceSummary(BaseModel):
    total_obligations: int
    covered: int
    partial: int
    gap: int
    coverage_percent: float


class ComplianceCoverageResponse(BaseModel):
    organization_id: uuid.UUID
    generated_at: datetime
    summary: ComplianceSummary
    frameworks: list[ComplianceFrameworkSummary]
    items: list[ComplianceObligationItem]
