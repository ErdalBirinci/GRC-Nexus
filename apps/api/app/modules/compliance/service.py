"""Compliance coverage calculation across obligation frameworks and ISO/IEC 27001:2022.

Obligations are mapped to ISO requirements through approved cross-framework mappings.
The service then follows control-to-requirement mappings in the current tenant and counts
submitted or reviewed evidence attached to those controls and requirements.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.compliance.catalog import OBLIGATION_FRAMEWORK_CODES
from app.modules.compliance.schemas import (
    ComplianceControl,
    ComplianceCoverageResponse,
    ComplianceFrameworkSummary,
    ComplianceMappedRequirement,
    ComplianceObligationItem,
    ComplianceSummary,
    CoverageStatus,
)
from app.modules.evidence.models import EvidenceItem, EvidenceLink
from app.modules.isms.models import (
    Control,
    ControlRequirementMapping,
    CrossFrameworkMapping,
    Framework,
    Requirement,
)

ISO_FRAMEWORK_CODE = "iso-27001-2022"
ACTIVE_EVIDENCE_STATUSES = ("submitted", "reviewed")
REVIEWED_EVIDENCE_STATUS = "reviewed"


def _status_counts(items: list[ComplianceObligationItem]) -> tuple[int, int, int]:
    covered = sum(1 for item in items if item.status is CoverageStatus.COVERED)
    partial = sum(1 for item in items if item.status is CoverageStatus.PARTIAL)
    gap = sum(1 for item in items if item.status is CoverageStatus.GAP)
    return covered, partial, gap


def _coverage_response(
    organization_id: uuid.UUID,
    frameworks: list[Framework],
    items: list[ComplianceObligationItem],
) -> ComplianceCoverageResponse:
    covered, partial, gap = _status_counts(items)
    total = len(items)
    coverage_percent = round((covered / total) * 100.0, 1) if total else 0.0
    framework_summaries: list[ComplianceFrameworkSummary] = []
    for framework in frameworks:
        framework_items = [item for item in items if item.framework_id == framework.id]
        fw_covered, fw_partial, fw_gap = _status_counts(framework_items)
        framework_summaries.append(
            ComplianceFrameworkSummary(
                framework_id=framework.id,
                framework_code=framework.code,
                framework_name=framework.name,
                total=len(framework_items),
                covered=fw_covered,
                partial=fw_partial,
                gap=fw_gap,
            )
        )
    return ComplianceCoverageResponse(
        organization_id=organization_id,
        generated_at=datetime.now(UTC),
        summary=ComplianceSummary(
            total_obligations=total,
            covered=covered,
            partial=partial,
            gap=gap,
            coverage_percent=coverage_percent,
        ),
        frameworks=framework_summaries,
        items=items,
    )


def _evaluate_obligation(
    *,
    mapped_requirements: list[ComplianceMappedRequirement],
    mapped_controls: list[ComplianceControl],
    evidence_count: int,
    reviewed_evidence_count: int,
) -> tuple[CoverageStatus, str]:
    if not mapped_requirements:
        return (
            CoverageStatus.GAP,
            "Map this obligation to ISO/IEC 27001:2022 requirements.",
        )
    if not mapped_controls:
        return (
            CoverageStatus.GAP,
            "No controls are mapped to the linked ISO requirements. Map an implemented control.",
        )
    implemented = [
        control for control in mapped_controls if control.implementation_status == "implemented"
    ]
    remaining = [
        control
        for control in mapped_controls
        if control.implementation_status not in ("implemented", "not_applicable")
    ]
    if not implemented:
        codes = ", ".join(control.control_code for control in remaining)
        return (
            CoverageStatus.GAP,
            f"Implement the mapped controls: {codes}.",
        )
    if remaining:
        codes = ", ".join(control.control_code for control in remaining)
        return (
            CoverageStatus.PARTIAL,
            f"Implement the remaining mapped controls: {codes}.",
        )
    implemented_codes = ", ".join(control.control_code for control in implemented)
    if evidence_count == 0:
        return (
            CoverageStatus.PARTIAL,
            f"Attach evidence to the implemented controls: {implemented_codes}.",
        )
    if reviewed_evidence_count == 0:
        return (
            CoverageStatus.PARTIAL,
            f"Review the evidence attached to the implemented controls: {implemented_codes}.",
        )
    return (
        CoverageStatus.COVERED,
        "Obligation is covered by implemented controls with reviewed evidence.",
    )


async def get_compliance_coverage(
    session: AsyncSession,
    context: TenantContext,
    *,
    framework_code: str | None = None,
) -> ComplianceCoverageResponse:
    context.require(PermissionCode.FRAMEWORK_READ)

    framework_query = (
        select(Framework)
        .where(Framework.code.in_(OBLIGATION_FRAMEWORK_CODES))
        .order_by(Framework.code)
    )
    if framework_code is not None:
        framework_query = framework_query.where(Framework.code == framework_code)
    frameworks = list(await session.scalars(framework_query))
    if not frameworks:
        return _coverage_response(context.organization_id, [], [])

    framework_by_id = {framework.id: framework for framework in frameworks}
    framework_order = {framework.id: index for index, framework in enumerate(frameworks)}
    obligations = sorted(
        await session.scalars(
            select(Requirement).where(Requirement.framework_id.in_(list(framework_by_id)))
        ),
        key=lambda requirement: (
            framework_order[requirement.framework_id],
            requirement.requirement_code,
        ),
    )
    if not obligations:
        return _coverage_response(context.organization_id, frameworks, [])

    obligation_ids = {obligation.id for obligation in obligations}
    mappings = list(
        await session.scalars(
            select(CrossFrameworkMapping).where(
                CrossFrameworkMapping.status == "approved",
                or_(
                    CrossFrameworkMapping.source_requirement_id.in_(list(obligation_ids)),
                    CrossFrameworkMapping.target_requirement_id.in_(list(obligation_ids)),
                ),
            )
        )
    )

    # Pair each obligation with the ISO requirement on the other side of the mapping.
    linked_iso_ids_by_obligation: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    mapping_meta: dict[tuple[uuid.UUID, uuid.UUID], tuple[str, str]] = {}
    for mapping in mappings:
        if mapping.source_requirement_id in obligation_ids:
            obligation_id = mapping.source_requirement_id
            other_id = mapping.target_requirement_id
        else:
            obligation_id = mapping.target_requirement_id
            other_id = mapping.source_requirement_id
        linked_iso_ids_by_obligation[obligation_id].add(other_id)
        mapping_meta[(obligation_id, other_id)] = (mapping.relationship, mapping.rationale)

    all_linked_ids = {iso_id for ids in linked_iso_ids_by_obligation.values() for iso_id in ids}
    linked_requirement_rows = (
        await session.execute(
            select(Requirement, Framework)
            .join(Framework, Framework.id == Requirement.framework_id)
            .where(
                Requirement.id.in_(list(all_linked_ids)),
                Framework.code == ISO_FRAMEWORK_CODE,
            )
        )
    ).all()
    linked_requirements: dict[uuid.UUID, tuple[Requirement, Framework]] = {
        requirement.id: (requirement, framework)
        for requirement, framework in linked_requirement_rows
    }
    iso_ids_by_obligation: dict[uuid.UUID, list[uuid.UUID]] = {
        obligation_id: sorted(
            (iso_id for iso_id in ids if iso_id in linked_requirements),
            key=lambda iso_id: linked_requirements[iso_id][0].requirement_code,
        )
        for obligation_id, ids in linked_iso_ids_by_obligation.items()
    }

    relevant_requirement_ids = set(obligation_ids) | set(linked_requirements)
    control_rows = (
        await session.execute(
            select(ControlRequirementMapping.requirement_id, Control)
            .join(Control, Control.id == ControlRequirementMapping.control_id)
            .where(ControlRequirementMapping.requirement_id.in_(list(relevant_requirement_ids)))
        )
    ).all()
    controls_by_requirement: dict[uuid.UUID, dict[uuid.UUID, Control]] = defaultdict(dict)
    for requirement_id, control in control_rows:
        controls_by_requirement[requirement_id][control.id] = control

    controls_by_obligation: dict[uuid.UUID, list[Control]] = {}
    for obligation in obligations:
        control_map: dict[uuid.UUID, Control] = {}
        for requirement_id in [obligation.id, *iso_ids_by_obligation.get(obligation.id, [])]:
            control_map.update(controls_by_requirement.get(requirement_id, {}))
        controls_by_obligation[obligation.id] = sorted(
            control_map.values(), key=lambda control: control.control_code
        )

    all_control_ids = {
        control.id
        for obligation_controls in controls_by_obligation.values()
        for control in obligation_controls
    }
    evidence_rows = list(
        await session.scalars(
            select(EvidenceItem).where(
                EvidenceItem.status.in_(ACTIVE_EVIDENCE_STATUSES),
                or_(
                    EvidenceItem.control_id.in_(list(all_control_ids)),
                    EvidenceItem.requirement_id.in_(list(relevant_requirement_ids)),
                ),
            )
        )
    )
    evidence_ids: set[uuid.UUID] = {item.id for item in evidence_rows}
    evidence_links = list(
        await session.scalars(
            select(EvidenceLink).where(
                EvidenceLink.entity_type.in_(("control", "requirement")),
                or_(
                    EvidenceLink.entity_id.in_(list(all_control_ids)),
                    EvidenceLink.entity_id.in_(list(relevant_requirement_ids)),
                ),
            )
        )
    )
    evidence_ids.update(link.evidence_id for link in evidence_links)
    if evidence_rows:
        evidence_status: dict[uuid.UUID, str] = {item.id: item.status for item in evidence_rows}
    else:
        evidence_status = {}
    missing_evidence_ids = sorted(evidence_ids - set(evidence_status))
    if missing_evidence_ids:
        for item in await session.scalars(
            select(EvidenceItem).where(
                EvidenceItem.id.in_(missing_evidence_ids),
                EvidenceItem.status.in_(ACTIVE_EVIDENCE_STATUSES),
            )
        ):
            evidence_status[item.id] = item.status

    evidence_by_control: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    evidence_by_requirement: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for item in evidence_rows:
        if item.control_id is not None:
            evidence_by_control[item.control_id].add(item.id)
        if item.requirement_id is not None:
            evidence_by_requirement[item.requirement_id].add(item.id)
    for link in evidence_links:
        if link.evidence_id not in evidence_status:
            continue
        if link.entity_type == "control":
            evidence_by_control[link.entity_id].add(link.evidence_id)
        else:
            evidence_by_requirement[link.entity_id].add(link.evidence_id)

    result_items: list[ComplianceObligationItem] = []
    for obligation in obligations:
        framework = framework_by_id[obligation.framework_id]
        iso_ids = iso_ids_by_obligation.get(obligation.id, [])
        mapped_requirements = [
            ComplianceMappedRequirement(
                requirement_id=linked_requirements[iso_id][0].id,
                requirement_code=linked_requirements[iso_id][0].requirement_code,
                title=linked_requirements[iso_id][0].title,
                framework_code=linked_requirements[iso_id][1].code,
                framework_name=linked_requirements[iso_id][1].name,
                relationship=mapping_meta[(obligation.id, iso_id)][0],
                rationale=mapping_meta[(obligation.id, iso_id)][1],
            )
            for iso_id in iso_ids
        ]
        obligation_controls = controls_by_obligation.get(obligation.id, [])
        mapped_controls = [
            ComplianceControl(
                id=control.id,
                control_code=control.control_code,
                title=control.title,
                implementation_status=control.implementation_status,
            )
            for control in obligation_controls
        ]
        obligation_evidence: set[uuid.UUID] = set()
        for control in obligation_controls:
            obligation_evidence.update(evidence_by_control.get(control.id, set()))
        for requirement_id in [obligation.id, *iso_ids]:
            obligation_evidence.update(evidence_by_requirement.get(requirement_id, set()))
        reviewed_evidence_count = sum(
            1
            for evidence_id in obligation_evidence
            if evidence_status.get(evidence_id) == REVIEWED_EVIDENCE_STATUS
        )
        status, suggestion = _evaluate_obligation(
            mapped_requirements=mapped_requirements,
            mapped_controls=mapped_controls,
            evidence_count=len(obligation_evidence),
            reviewed_evidence_count=reviewed_evidence_count,
        )
        result_items.append(
            ComplianceObligationItem(
                requirement_id=obligation.id,
                requirement_code=obligation.requirement_code,
                title=obligation.title,
                description=obligation.description_or_summary,
                source_reference=obligation.source_reference,
                framework_id=framework.id,
                framework_code=framework.code,
                framework_name=framework.name,
                mapped_requirements=mapped_requirements,
                mapped_controls=mapped_controls,
                control_count=len(mapped_controls),
                implemented_control_count=sum(
                    1
                    for control in mapped_controls
                    if control.implementation_status == "implemented"
                ),
                evidence_count=len(obligation_evidence),
                reviewed_evidence_count=reviewed_evidence_count,
                status=status,
                suggestion=suggestion,
            )
        )

    return _coverage_response(context.organization_id, frameworks, result_items)
