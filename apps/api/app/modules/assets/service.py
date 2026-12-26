"""Asset register services with tenant and permission checks."""

import uuid
from enum import StrEnum
from typing import cast

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.assets.models import Asset
from app.modules.assets.schemas import (
    AssetCreate,
    AssetCriticality,
    AssetOwnerRef,
    AssetRead,
    AssetStatus,
    AssetType,
    AssetUpdate,
)
from app.modules.identity.models import OrganizationMembership, User


class AssetAuditAction(StrEnum):
    """Audit action names for the asset register.

    These values are recorded through the shared audit writer. They are kept local
    until the core AuditAction enum is extended by the coordinator.
    """

    ASSET_CREATED = "asset.created"
    ASSET_UPDATED = "asset.updated"


def _audit_action(value: AssetAuditAction) -> AuditAction:
    return cast(AuditAction, value)


def _search_pattern(query: str | None) -> str | None:
    if query is None:
        return None
    normalized = query.strip()
    if not normalized:
        return None
    escaped = normalized.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def _owner_refs(
    session: AsyncSession, membership_ids: set[uuid.UUID]
) -> dict[uuid.UUID, AssetOwnerRef]:
    if not membership_ids:
        return {}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.id.in_(membership_ids))
        )
    ).all()
    return {row[0]: AssetOwnerRef(id=row[0], display_name=row[1], email=row[2]) for row in rows}


async def _asset_reads(session: AsyncSession, assets: list[Asset]) -> list[AssetRead]:
    if not assets:
        return []
    owners = await _owner_refs(
        session, {asset.owner_membership_id for asset in assets if asset.owner_membership_id}
    )
    return [
        AssetRead(
            id=asset.id,
            asset_code=asset.asset_code,
            name=asset.name,
            description=asset.description,
            asset_type=AssetType(asset.asset_type),
            criticality=AssetCriticality(asset.criticality),
            status=AssetStatus(asset.status),
            owner=owners.get(asset.owner_membership_id) if asset.owner_membership_id else None,
            created_at=asset.created_at,
            updated_at=asset.updated_at,
        )
        for asset in assets
    ]


async def _get_asset(session: AsyncSession, asset_id: uuid.UUID) -> Asset:
    asset = await session.get(Asset, asset_id)
    if asset is None:
        raise AppError(404, "not_found", "The requested asset was not found.")
    return asset


async def list_assets(
    session: AsyncSession,
    context: TenantContext,
    *,
    q: str | None = None,
    asset_type: AssetType | None = None,
    criticality: AssetCriticality | None = None,
    status: AssetStatus | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[AssetRead], int]:
    context.require(PermissionCode.ASSET_READ)
    filters = []
    pattern = _search_pattern(q)
    if pattern is not None:
        filters.append(
            or_(
                Asset.asset_code.ilike(pattern, escape="\\"),
                Asset.name.ilike(pattern, escape="\\"),
                Asset.description.ilike(pattern, escape="\\"),
            )
        )
    if asset_type is not None:
        filters.append(Asset.asset_type == asset_type.value)
    if criticality is not None:
        filters.append(Asset.criticality == criticality.value)
    if status is not None:
        filters.append(Asset.status == status.value)
    total = int(await session.scalar(select(func.count()).select_from(Asset).where(*filters)) or 0)
    assets = list(
        await session.scalars(
            select(Asset)
            .where(*filters)
            .order_by(Asset.asset_code, Asset.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return await _asset_reads(session, assets), total


async def get_asset(
    session: AsyncSession, context: TenantContext, asset_id: uuid.UUID
) -> AssetRead:
    context.require(PermissionCode.ASSET_READ)
    return (await _asset_reads(session, [await _get_asset(session, asset_id)]))[0]


async def create_asset(
    session: AsyncSession, context: TenantContext, payload: AssetCreate
) -> AssetRead:
    context.require(PermissionCode.ASSET_MANAGE)
    owner_id: uuid.UUID | None = None
    if payload.owner_membership_id is not None:
        owner_id = await require_active_membership(
            session,
            payload.owner_membership_id,
            tenant_id=context.organization_id,
            message="Asset owner must be an active member of this organization.",
        )
    asset = Asset(
        tenant_id=context.organization_id,
        asset_code=payload.asset_code,
        name=payload.name,
        description=payload.description,
        asset_type=payload.asset_type.value,
        criticality=payload.criticality.value,
        status=payload.status.value,
        owner_membership_id=owner_id,
    )
    session.add(asset)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An asset with this code already exists.") from None
    await session.refresh(asset)
    await record_audit_event(
        session,
        context=context,
        action=_audit_action(AssetAuditAction.ASSET_CREATED),
        entity_type="asset",
        entity_id=asset.id,
        metadata={
            "asset_code": asset.asset_code,
            "asset_type": asset.asset_type,
            "criticality": asset.criticality,
            "status": asset.status,
            "owner_membership_id": str(owner_id) if owner_id else None,
        },
    )
    result = (await _asset_reads(session, [asset]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An asset with this code already exists.") from None
    return result


async def update_asset(
    session: AsyncSession,
    context: TenantContext,
    asset_id: uuid.UUID,
    payload: AssetUpdate,
) -> AssetRead:
    context.require(PermissionCode.ASSET_MANAGE)
    asset = await _get_asset(session, asset_id)
    fields = payload.model_fields_set
    changed: list[str] = []

    if (
        "asset_code" in fields
        and payload.asset_code is not None
        and payload.asset_code != asset.asset_code
    ):
        asset.asset_code = payload.asset_code
        changed.append("asset_code")
    if "name" in fields and payload.name is not None and payload.name != asset.name:
        asset.name = payload.name
        changed.append("name")
    if "description" in fields and payload.description != asset.description:
        asset.description = payload.description
        changed.append("description")
    if (
        "asset_type" in fields
        and payload.asset_type is not None
        and payload.asset_type.value != asset.asset_type
    ):
        asset.asset_type = payload.asset_type.value
        changed.append("asset_type")
    if (
        "criticality" in fields
        and payload.criticality is not None
        and payload.criticality.value != asset.criticality
    ):
        asset.criticality = payload.criticality.value
        changed.append("criticality")
    if "status" in fields and payload.status is not None and payload.status.value != asset.status:
        asset.status = payload.status.value
        changed.append("status")
    if "owner_membership_id" in fields:
        owner_id = payload.owner_membership_id
        if owner_id is not None:
            owner_id = await require_active_membership(
                session,
                owner_id,
                tenant_id=context.organization_id,
                message="Asset owner must be an active member of this organization.",
            )
        if owner_id != asset.owner_membership_id:
            asset.owner_membership_id = owner_id
            changed.append("owner_membership_id")

    if not changed:
        return (await _asset_reads(session, [asset]))[0]

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An asset with this code already exists.") from None
    await session.refresh(asset)
    await record_audit_event(
        session,
        context=context,
        action=_audit_action(AssetAuditAction.ASSET_UPDATED),
        entity_type="asset",
        entity_id=asset.id,
        metadata={"fields": sorted(changed), "asset_code": asset.asset_code},
    )
    result = (await _asset_reads(session, [asset]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An asset with this code already exists.") from None
    return result
