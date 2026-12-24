"""Membership, role and permission API routes."""

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.identity import invitations, service
from app.modules.identity.schemas import (
    InvitationCreate,
    InvitationIssuedRead,
    InvitationListResponse,
    InvitationRead,
    MembershipListResponse,
    MembershipRead,
    MembershipRolesUpdate,
    MembershipStatusUpdate,
    PermissionListResponse,
    PermissionRead,
    RoleCreate,
    RoleListResponse,
    RoleRead,
    RoleUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["identity"])


@router.get("/memberships", response_model=MembershipListResponse)
async def list_memberships(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MembershipListResponse:
    return MembershipListResponse(items=await service.list_memberships(session, context))


@router.patch("/memberships/{membership_id}", response_model=MembershipRead)
async def update_membership_status(
    membership_id: uuid.UUID,
    payload: MembershipStatusUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MembershipRead:
    return await service.update_membership_status(session, context, membership_id, payload)


@router.put("/memberships/{membership_id}/roles", response_model=MembershipRead)
async def set_membership_roles(
    membership_id: uuid.UUID,
    payload: MembershipRolesUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MembershipRead:
    return await service.set_membership_roles(session, context, membership_id, payload.role_ids)


@router.get("/roles", response_model=RoleListResponse)
async def list_roles(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RoleListResponse:
    return RoleListResponse(items=await service.list_roles(session, context))


@router.post("/roles", response_model=RoleRead, status_code=201)
async def create_role(
    payload: RoleCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RoleRead:
    return await service.create_role(session, context, payload)


@router.patch("/roles/{role_id}", response_model=RoleRead)
async def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RoleRead:
    return await service.update_role(session, context, role_id, payload)


@router.get("/invitations", response_model=InvitationListResponse)
async def list_invitations(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> InvitationListResponse:
    return InvitationListResponse(items=await invitations.list_invitations(session, context))


@router.post("/invitations", response_model=InvitationIssuedRead, status_code=201)
async def create_invitation(
    payload: InvitationCreate,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> InvitationIssuedRead:
    settings = cast(Settings, request.app.state.settings)
    return await invitations.create_invitation(
        session,
        context,
        email=payload.email,
        role_id=payload.role_id,
        ttl_seconds=settings.invitation_token_ttl_seconds,
    )


@router.post("/invitations/{invitation_id}/resend", response_model=InvitationIssuedRead)
async def resend_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> InvitationIssuedRead:
    settings = cast(Settings, request.app.state.settings)
    return await invitations.resend_invitation(
        session,
        context,
        invitation_id,
        ttl_seconds=settings.invitation_token_ttl_seconds,
    )


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationRead)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> InvitationRead:
    return await invitations.revoke_invitation(session, context, invitation_id)


@router.get("/permissions", response_model=PermissionListResponse)
async def list_permissions(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PermissionListResponse:
    permissions = await service.list_permissions(session, context)
    return PermissionListResponse(
        items=[PermissionRead.model_validate(permission) for permission in permissions]
    )
