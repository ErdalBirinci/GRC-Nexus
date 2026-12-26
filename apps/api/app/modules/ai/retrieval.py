"""Permission-aware, tenant-scoped source retrieval for AI drafts."""

from collections.abc import Set as AbstractSet

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.ai.providers import AISource
from app.modules.evidence.models import EvidenceItem
from app.modules.isms.models import Control
from app.modules.risks.models import Risk
from app.modules.vendors.models import Vendor

_MAX_SNIPPET_CHARS = 400


def permitted_source_types(permissions: AbstractSet[str]) -> tuple[str, ...]:
    checks = (
        ("control", PermissionCode.CONTROL_READ),
        ("risk", PermissionCode.RISK_READ),
        ("evidence", PermissionCode.EVIDENCE_READ),
        ("vendor", PermissionCode.VENDOR_READ),
    )
    return tuple(source_type for source_type, code in checks if code.value in permissions)


def _clip(parts: list[str | None]) -> str:
    text = " ".join(" ".join(part.split()) for part in parts if part)
    return text[:_MAX_SNIPPET_CHARS]


async def collect_sources(
    session: AsyncSession, context: TenantContext, *, max_snippets: int
) -> list[AISource]:
    """Collect only source types whose read permission the current user holds.

    Every query is also filtered explicitly by tenant, in addition to forced RLS.
    Source snippets are untrusted text and are only passed to the provider as data.
    """

    tenant_id = context.organization_id
    buckets: list[list[AISource]] = []

    if PermissionCode.CONTROL_READ.value in context.permissions:
        controls = list(
            await session.scalars(
                select(Control)
                .where(Control.tenant_id == tenant_id)
                .order_by(Control.control_code)
                .limit(max_snippets)
            )
        )
        buckets.append(
            [
                AISource(
                    source_type="control",
                    source_id=item.id,
                    title=f"{item.control_code} {item.title}",
                    snippet=_clip(
                        [
                            item.title,
                            item.description,
                            f"Implementation status: {item.implementation_status}.",
                        ]
                    ),
                )
                for item in controls
            ]
        )

    if PermissionCode.RISK_READ.value in context.permissions:
        risks = list(
            await session.scalars(
                select(Risk)
                .where(Risk.tenant_id == tenant_id)
                .order_by(Risk.inherent_score.desc(), Risk.risk_code)
                .limit(max_snippets)
            )
        )
        buckets.append(
            [
                AISource(
                    source_type="risk",
                    source_id=item.id,
                    title=f"{item.risk_code} {item.title}",
                    snippet=_clip([item.title, item.risk_statement, f"Status: {item.status}."]),
                )
                for item in risks
            ]
        )

    if PermissionCode.EVIDENCE_READ.value in context.permissions:
        evidence_items = list(
            await session.scalars(
                select(EvidenceItem)
                .where(EvidenceItem.tenant_id == tenant_id)
                .order_by(EvidenceItem.created_at.desc(), EvidenceItem.id)
                .limit(max_snippets)
            )
        )
        buckets.append(
            [
                AISource(
                    source_type="evidence",
                    source_id=item.id,
                    title=item.title,
                    snippet=_clip(
                        [
                            item.title,
                            item.description,
                            f"Source: {item.source}." if item.source else None,
                            f"Status: {item.status}.",
                        ]
                    ),
                )
                for item in evidence_items
            ]
        )

    if PermissionCode.VENDOR_READ.value in context.permissions:
        vendors = list(
            await session.scalars(
                select(Vendor)
                .where(Vendor.tenant_id == tenant_id)
                .order_by(Vendor.name, Vendor.vendor_code)
                .limit(max_snippets)
            )
        )
        buckets.append(
            [
                AISource(
                    source_type="vendor",
                    source_id=item.id,
                    title=f"{item.vendor_code} {item.name}",
                    snippet=_clip(
                        [
                            item.name,
                            item.description,
                            f"Category: {item.category}.",
                            f"Criticality: {item.criticality}.",
                            f"Status: {item.status}.",
                        ]
                    ),
                )
                for item in vendors
            ]
        )

    sources: list[AISource] = []
    while len(sources) < max_snippets and any(buckets):
        for bucket in buckets:
            if bucket and len(sources) < max_snippets:
                sources.append(bucket.pop(0))
    return sources
