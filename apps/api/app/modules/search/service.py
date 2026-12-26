"""Permission-aware global search across tenant-scoped records."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.assets.models import Asset
from app.modules.audits.models import Action, Audit
from app.modules.automations.models import AutomationWorkflow
from app.modules.documents.models import Document
from app.modules.evidence.models import EvidenceItem
from app.modules.integrations.models import Integration
from app.modules.isms.models import Control
from app.modules.privacy.models import DataSubjectRequest, Dpia, ProcessingActivity
from app.modules.risks.models import Risk
from app.modules.search.schemas import SearchGroup, SearchItem, SearchResponse
from app.modules.vendors.models import Vendor

MAX_QUERY_LENGTH = 100
MIN_QUERY_LENGTH = 2


def _like_pattern(query: str) -> str:
    """Escape LIKE wildcards so user text is matched literally."""

    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _has(context: TenantContext, code: PermissionCode) -> bool:
    return code.value in context.permissions


def _clean(values: Sequence[str | None]) -> list[str]:
    return [value for value in values if value]


async def _rows(
    session: AsyncSession,
    columns: Sequence[Any],
    filters: Sequence[Any],
    order_by: Any,
    limit: int,
) -> list[Any]:
    result = await session.execute(select(*columns).where(*filters).order_by(order_by).limit(limit))
    return list(result.all())


async def search(
    session: AsyncSession, context: TenantContext, query: str, limit: int = 5
) -> SearchResponse:
    normalized = query.strip()
    if len(normalized) < MIN_QUERY_LENGTH:
        raise AppError(422, "validation_error", "Enter at least 2 characters to search.")
    if len(normalized) > MAX_QUERY_LENGTH:
        raise AppError(422, "validation_error", "Search text must be 100 characters or fewer.")

    pattern = _like_pattern(normalized)
    tenant_id = context.organization_id
    groups: list[SearchGroup] = []

    if _has(context, PermissionCode.CONTROL_READ):
        rows = await _rows(
            session,
            (
                Control.id,
                Control.control_code,
                Control.title,
                Control.implementation_status,
            ),
            (
                Control.tenant_id == tenant_id,
                or_(
                    Control.control_code.ilike(pattern, escape="\\"),
                    Control.title.ilike(pattern, escape="\\"),
                    Control.description.ilike(pattern, escape="\\"),
                ),
            ),
            Control.control_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="controls",
                label="Controls",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Control", row[1], row[3]])),
                        href="/controls",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.RISK_READ):
        rows = await _rows(
            session,
            (Risk.id, Risk.risk_code, Risk.title, Risk.status),
            (
                Risk.tenant_id == tenant_id,
                or_(
                    Risk.risk_code.ilike(pattern, escape="\\"),
                    Risk.title.ilike(pattern, escape="\\"),
                ),
            ),
            Risk.risk_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="risks",
                label="Risks",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Risk", row[1], row[3]])),
                        href="/risks",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.EVIDENCE_READ):
        rows = await _rows(
            session,
            (EvidenceItem.id, EvidenceItem.title, EvidenceItem.status),
            (
                EvidenceItem.tenant_id == tenant_id,
                or_(
                    EvidenceItem.title.ilike(pattern, escape="\\"),
                    EvidenceItem.description.ilike(pattern, escape="\\"),
                ),
            ),
            EvidenceItem.title,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="evidence",
                label="Evidence",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[1],
                        subtitle=" · ".join(_clean(["Evidence", row[2]])),
                        href="/evidence",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.DOCUMENT_READ):
        rows = await _rows(
            session,
            (Document.id, Document.document_code, Document.title, Document.status),
            (
                Document.tenant_id == tenant_id,
                or_(
                    Document.document_code.ilike(pattern, escape="\\"),
                    Document.title.ilike(pattern, escape="\\"),
                ),
            ),
            Document.document_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="documents",
                label="Documents",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Document", row[1], row[3]])),
                        href="/documents",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.AUDIT_PROGRAM_READ):
        rows = await _rows(
            session,
            (Audit.id, Audit.audit_code, Audit.title, Audit.status),
            (
                Audit.tenant_id == tenant_id,
                or_(
                    Audit.audit_code.ilike(pattern, escape="\\"),
                    Audit.title.ilike(pattern, escape="\\"),
                ),
            ),
            Audit.audit_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="audits",
                label="Audits",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Audit", row[1], row[3]])),
                        href="/audits",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.ACTION_READ):
        rows = await _rows(
            session,
            (Action.id, Action.action_code, Action.title, Action.status),
            (
                Action.tenant_id == tenant_id,
                or_(
                    Action.action_code.ilike(pattern, escape="\\"),
                    Action.title.ilike(pattern, escape="\\"),
                ),
            ),
            Action.action_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="actions",
                label="Actions",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Action", row[1], row[3]])),
                        href="/actions",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.ASSET_READ):
        rows = await _rows(
            session,
            (Asset.id, Asset.asset_code, Asset.name, Asset.asset_type),
            (
                Asset.tenant_id == tenant_id,
                or_(
                    Asset.asset_code.ilike(pattern, escape="\\"),
                    Asset.name.ilike(pattern, escape="\\"),
                ),
            ),
            Asset.asset_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="assets",
                label="Assets",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Asset", row[1], row[3]])),
                        href="/assets",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.VENDOR_READ):
        rows = await _rows(
            session,
            (Vendor.id, Vendor.vendor_code, Vendor.name, Vendor.criticality),
            (
                Vendor.tenant_id == tenant_id,
                or_(
                    Vendor.vendor_code.ilike(pattern, escape="\\"),
                    Vendor.name.ilike(pattern, escape="\\"),
                ),
            ),
            Vendor.vendor_code,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="vendors",
                label="Vendors",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[2],
                        subtitle=" · ".join(_clean(["Vendor", row[1], row[3]])),
                        href="/vendors",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.INTEGRATION_READ):
        rows = await _rows(
            session,
            (Integration.id, Integration.name, Integration.connector_key, Integration.status),
            (
                Integration.tenant_id == tenant_id,
                or_(
                    Integration.name.ilike(pattern, escape="\\"),
                    Integration.description.ilike(pattern, escape="\\"),
                ),
            ),
            Integration.name,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="integrations",
                label="Integrations",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[1],
                        subtitle=" · ".join(_clean(["Integration", row[2], row[3]])),
                        href="/integrations",
                    )
                    for row in rows
                ],
            )
        )

    if _has(context, PermissionCode.PRIVACY_READ):
        activities = await _rows(
            session,
            (
                ProcessingActivity.id,
                ProcessingActivity.name,
                ProcessingActivity.activity_code,
                ProcessingActivity.status,
            ),
            (
                ProcessingActivity.tenant_id == tenant_id,
                or_(
                    ProcessingActivity.activity_code.ilike(pattern, escape="\\"),
                    ProcessingActivity.name.ilike(pattern, escape="\\"),
                ),
            ),
            ProcessingActivity.activity_code,
            limit,
        )
        dpias = await _rows(
            session,
            (Dpia.id, Dpia.title, Dpia.status),
            (
                Dpia.tenant_id == tenant_id,
                Dpia.title.ilike(pattern, escape="\\"),
            ),
            Dpia.title,
            limit,
        )
        requests = await _rows(
            session,
            (DataSubjectRequest.id, DataSubjectRequest.request_code, DataSubjectRequest.status),
            (
                DataSubjectRequest.tenant_id == tenant_id,
                DataSubjectRequest.request_code.ilike(pattern, escape="\\"),
            ),
            DataSubjectRequest.request_code,
            limit,
        )
        privacy_items: list[SearchItem] = [
            SearchItem(
                id=row[0],
                title=row[1],
                subtitle=" · ".join(_clean(["Processing activity", row[2], row[3]])),
                href="/privacy",
            )
            for row in activities
        ]
        privacy_items.extend(
            SearchItem(
                id=row[0],
                title=row[1],
                subtitle=" · ".join(_clean(["DPIA", row[2]])),
                href="/privacy",
            )
            for row in dpias
        )
        privacy_items.extend(
            SearchItem(
                id=row[0],
                title=row[1],
                subtitle=" · ".join(_clean(["Data subject request", row[2]])),
                href="/privacy",
            )
            for row in requests
        )
        privacy_items.sort(key=lambda item: item.title.casefold())
        groups.append(
            SearchGroup(
                kind="privacy",
                label="Privacy Operations",
                items=privacy_items[:limit],
            )
        )

    if _has(context, PermissionCode.AUTOMATION_READ):
        rows = await _rows(
            session,
            (
                AutomationWorkflow.id,
                AutomationWorkflow.name,
                AutomationWorkflow.template_key,
                AutomationWorkflow.status,
            ),
            (
                AutomationWorkflow.tenant_id == tenant_id,
                AutomationWorkflow.name.ilike(pattern, escape="\\"),
            ),
            AutomationWorkflow.name,
            limit,
        )
        groups.append(
            SearchGroup(
                kind="automations",
                label="Automation Engine",
                items=[
                    SearchItem(
                        id=row[0],
                        title=row[1],
                        subtitle=" · ".join(_clean(["Workflow", row[2], row[3]])),
                        href="/automations",
                    )
                    for row in rows
                ],
            )
        )

    return SearchResponse(query=normalized, limit=limit, groups=groups)
