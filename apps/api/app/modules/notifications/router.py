"""Notification and approval request API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.errors import AppError
from app.core.tenant_context import (
    CurrentUser,
    TenantContext,
    get_current_user,
    get_tenant_context,
)
from app.modules.identity.models import OrganizationMembership
from app.modules.notifications import service
from app.modules.notifications.schemas import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalListResponse,
    ApprovalRead,
    ApprovalStatus,
    NotificationListResponse,
    NotificationRead,
    NotificationReadAllResponse,
)

notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])
approvals_router = APIRouter(prefix="/approvals", tags=["approvals"])


async def get_notifications_tenant_context(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    organization_id: Annotated[
        uuid.UUID | None,
        Query(description="Organization ID. Optional when the user has one active membership."),
    ] = None,
) -> TenantContext:
    """Resolve the active tenant from the query, header or single membership."""

    resolved = organization_id
    if resolved is None:
        header_value = request.headers.get("X-Organization-ID")
        if header_value:
            try:
                resolved = uuid.UUID(header_value)
            except ValueError:
                raise AppError(
                    400,
                    "invalid_organization",
                    "The X-Organization-ID header must be a valid organization identifier.",
                ) from None
    if resolved is None:
        memberships = list(
            await session.scalars(
                select(OrganizationMembership.tenant_id).where(
                    OrganizationMembership.user_id == current_user.id,
                    OrganizationMembership.status == "active",
                )
            )
        )
        unique_org_ids = set(memberships)
        if len(unique_org_ids) == 1:
            resolved = next(iter(unique_org_ids))
        elif not unique_org_ids:
            raise AppError(
                403,
                "tenant_access_denied",
                "You do not have access to this organization.",
            )
        else:
            raise AppError(
                400,
                "organization_required",
                "Provide an organization via the X-Organization-ID header or "
                "organization_id query parameter.",
            )
    return await get_tenant_context(request, resolved, current_user, session)


@notifications_router.get("", response_model=NotificationListResponse)
async def list_notifications(
    context: Annotated[TenantContext, Depends(get_notifications_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    unread_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> NotificationListResponse:
    items, unread_count = await service.list_notifications(
        session, context, unread_only=unread_only, limit=limit
    )
    return NotificationListResponse(items=items, unread_count=unread_count)


@notifications_router.post("/read-all", response_model=NotificationReadAllResponse)
async def mark_all_notifications_read(
    context: Annotated[TenantContext, Depends(get_notifications_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> NotificationReadAllResponse:
    marked_read = await service.mark_all_notifications_read(session, context)
    return NotificationReadAllResponse(marked_read=marked_read)


@notifications_router.post("/{notification_id}/read", response_model=NotificationRead)
async def mark_notification_read(
    notification_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_notifications_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> NotificationRead:
    return await service.mark_notification_read(session, context, notification_id)


@approvals_router.post("", response_model=ApprovalRead, status_code=201)
async def create_approval_request(
    payload: ApprovalCreate,
    context: Annotated[TenantContext, Depends(get_notifications_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ApprovalRead:
    return await service.create_approval_request(session, context, payload)


@approvals_router.get("", response_model=ApprovalListResponse)
async def list_approval_requests(
    context: Annotated[TenantContext, Depends(get_notifications_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: Annotated[ApprovalStatus | None, Query()] = None,
) -> ApprovalListResponse:
    return ApprovalListResponse(
        items=await service.list_approval_requests(session, context, status=status)
    )


@approvals_router.post("/{approval_id}/decision", response_model=ApprovalRead)
async def decide_approval_request(
    approval_id: uuid.UUID,
    payload: ApprovalDecision,
    context: Annotated[TenantContext, Depends(get_notifications_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ApprovalRead:
    return await service.decide_approval_request(session, context, approval_id, payload)


router = APIRouter()
router.include_router(notifications_router)
router.include_router(approvals_router)
