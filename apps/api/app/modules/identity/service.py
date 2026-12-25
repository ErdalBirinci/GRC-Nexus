"""Membership and role services with permission and tenant checks."""

import uuid
from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.identity.schemas import (
    MembershipRead,
    MembershipStatusUpdate,
    RoleCreate,
    RoleRead,
    RoleRef,
    RoleUpdate,
)

DEFAULT_ROLE_DEFINITIONS: tuple[tuple[str, str, tuple[PermissionCode, ...]], ...] = (
    (
        "Organization Administrator",
        "Full Phase 1 organization administration access.",
        (
            PermissionCode.ORGANIZATION_READ,
            PermissionCode.ORGANIZATION_UPDATE,
            PermissionCode.USER_READ,
            PermissionCode.USER_MANAGE,
            PermissionCode.ROLE_READ,
            PermissionCode.ROLE_MANAGE,
            PermissionCode.AUDIT_READ,
        ),
    ),
    (
        "Auditor",
        "Read-only access to organization records, members, roles and audit events.",
        (
            PermissionCode.ORGANIZATION_READ,
            PermissionCode.USER_READ,
            PermissionCode.ROLE_READ,
            PermissionCode.AUDIT_READ,
        ),
    ),
    (
        "Member",
        "Basic organization access without audit or administration permissions.",
        (
            PermissionCode.ORGANIZATION_READ,
            PermissionCode.USER_READ,
            PermissionCode.ROLE_READ,
        ),
    ),
)


async def create_default_roles(session: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Role]:
    permissions = {
        permission.code: permission for permission in await session.scalars(select(Permission))
    }
    roles: dict[str, Role] = {}
    for name, description, codes in DEFAULT_ROLE_DEFINITIONS:
        role = Role(
            tenant_id=tenant_id,
            name=name,
            description=description,
            scope_type="organization",
        )
        session.add(role)
        await session.flush()
        for code in codes:
            permission = permissions.get(code.value)
            if permission is None:
                raise RuntimeError(f"Permission catalog is missing {code.value}.")
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role.id,
                    permission_id=permission.id,
                )
            )
        roles[name] = role
    await session.flush()
    return roles


async def _role_permission_map(
    session: AsyncSession, role_ids: list[uuid.UUID] | None = None
) -> dict[uuid.UUID, list[str]]:
    query = (
        select(RolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .order_by(Permission.code)
    )
    if role_ids is not None:
        query = query.where(RolePermission.role_id.in_(role_ids))
    mapping: dict[uuid.UUID, list[str]] = defaultdict(list)
    for role_id, code in (await session.execute(query)).all():
        mapping[role_id].append(code)
    return mapping


async def _get_role_read(session: AsyncSession, role_id: uuid.UUID) -> RoleRead:
    role = await session.get(Role, role_id)
    if role is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    permissions = await _role_permission_map(session, [role.id])
    return RoleRead(
        id=role.id,
        name=role.name,
        description=role.description,
        scope_type=role.scope_type,
        permissions=permissions[role.id],
    )


async def list_roles(session: AsyncSession, context: TenantContext) -> list[RoleRead]:
    context.require(PermissionCode.ROLE_READ)
    roles = (await session.scalars(select(Role).order_by(Role.name))).all()
    permission_map = await _role_permission_map(session)
    return [
        RoleRead(
            id=role.id,
            name=role.name,
            description=role.description,
            scope_type=role.scope_type,
            permissions=permission_map[role.id],
        )
        for role in roles
    ]


async def list_permissions(session: AsyncSession, context: TenantContext) -> list[Permission]:
    context.require(PermissionCode.ROLE_READ)
    return list(await session.scalars(select(Permission).order_by(Permission.code)))


def _ensure_possesses(context: TenantContext, codes: Iterable[str], message: str) -> None:
    if any(code not in context.permissions for code in codes):
        raise AppError(403, "permission_denied", message)


def _ensure_can_grant(context: TenantContext, codes: list[PermissionCode]) -> None:
    _ensure_possesses(
        context,
        (code.value for code in codes),
        "You cannot grant permissions you do not possess.",
    )


async def _permissions_for_codes(
    session: AsyncSession, codes: list[PermissionCode]
) -> list[Permission]:
    if not codes:
        return []
    permissions = list(
        await session.scalars(
            select(Permission).where(Permission.code.in_([c.value for c in codes]))
        )
    )
    if len(permissions) != len(codes):
        raise AppError(422, "validation_error", "One or more permission codes are not valid.")
    return permissions


async def create_role(
    session: AsyncSession, context: TenantContext, payload: RoleCreate
) -> RoleRead:
    context.require(PermissionCode.ROLE_MANAGE)
    _ensure_can_grant(context, payload.permission_codes)
    permissions = await _permissions_for_codes(session, payload.permission_codes)
    existing = await session.scalar(select(Role).where(Role.name == payload.name))
    if existing is not None:
        raise AppError(409, "conflict", "A role with this name already exists.")

    role = Role(
        tenant_id=context.organization_id,
        name=payload.name,
        description=payload.description,
        scope_type="organization",
    )
    session.add(role)
    await session.flush()
    for permission in permissions:
        session.add(
            RolePermission(
                tenant_id=context.organization_id,
                role_id=role.id,
                permission_id=permission.id,
            )
        )
    await session.flush()
    result = await _get_role_read(session, role.id)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ROLE_CREATED,
        entity_type="role",
        entity_id=role.id,
        metadata={
            "name": role.name,
            "permissions": [code.value for code in payload.permission_codes],
        },
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A role with this name already exists.") from None
    return result


async def update_role(
    session: AsyncSession,
    context: TenantContext,
    role_id: uuid.UUID,
    payload: RoleUpdate,
) -> RoleRead:
    context.require(PermissionCode.ROLE_MANAGE)
    role = await session.get(Role, role_id)
    if role is None:
        raise AppError(404, "not_found", "The requested resource was not found.")

    existing_codes = set((await _role_permission_map(session, [role.id]))[role.id])
    _ensure_possesses(
        context,
        existing_codes,
        "You cannot modify roles with permissions you do not possess.",
    )
    permissions: list[Permission] | None = None
    if payload.permission_codes is not None:
        _ensure_can_grant(context, payload.permission_codes)
        permissions = await _permissions_for_codes(session, payload.permission_codes)
        requested_codes = {code.value for code in payload.permission_codes}
        if requested_codes != existing_codes:
            assigned_to_actor = await session.scalar(
                select(MembershipRole.role_id).where(
                    MembershipRole.membership_id == context.membership_id,
                    MembershipRole.role_id == role.id,
                )
            )
            if assigned_to_actor is not None:
                raise AppError(
                    409,
                    "conflict",
                    "You cannot change permissions of a role assigned to your own membership.",
                )

    fields = payload.model_fields_set
    changed: list[str] = []
    if "name" in fields and payload.name is not None and payload.name != role.name:
        duplicate = await session.scalar(
            select(Role).where(Role.name == payload.name, Role.id != role.id)
        )
        if duplicate is not None:
            raise AppError(409, "conflict", "A role with this name already exists.")
        role.name = payload.name
        changed.append("name")
    if "description" in fields and payload.description != role.description:
        role.description = payload.description
        changed.append("description")
    if permissions is not None:
        new_codes = sorted(code.value for code in payload.permission_codes or [])
        if sorted(existing_codes) != new_codes:
            await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
            for permission in permissions:
                session.add(
                    RolePermission(
                        tenant_id=context.organization_id,
                        role_id=role.id,
                        permission_id=permission.id,
                    )
                )
            changed.append("permissions")

    if not changed:
        return await _get_role_read(session, role.id)

    await session.flush()
    result = await _get_role_read(session, role.id)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.ROLE_UPDATED,
        entity_type="role",
        entity_id=role.id,
        metadata={"fields": sorted(changed)},
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A role with this name already exists.") from None
    return result


async def _get_membership_read(session: AsyncSession, membership_id: uuid.UUID) -> MembershipRead:
    row = (
        await session.execute(
            select(OrganizationMembership, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.id == membership_id)
        )
    ).one_or_none()
    if row is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    membership, user = row
    role_rows = (
        await session.execute(
            select(Role.id, Role.name)
            .join(MembershipRole, MembershipRole.role_id == Role.id)
            .where(MembershipRole.membership_id == membership.id)
            .order_by(Role.name)
        )
    ).all()
    return MembershipRead(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        user_status=user.status,
        status=membership.status,
        joined_at=membership.joined_at,
        roles=[RoleRef(id=row[0], name=row[1]) for row in role_rows],
    )


async def list_memberships(session: AsyncSession, context: TenantContext) -> list[MembershipRead]:
    context.require(PermissionCode.USER_READ)
    rows = (
        await session.execute(
            select(OrganizationMembership, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .order_by(User.display_name, User.email)
        )
    ).all()
    membership_ids = [membership.id for membership, _ in rows]
    role_map: dict[uuid.UUID, list[RoleRef]] = defaultdict(list)
    if membership_ids:
        role_rows = (
            await session.execute(
                select(MembershipRole.membership_id, Role.id, Role.name)
                .join(Role, Role.id == MembershipRole.role_id)
                .where(MembershipRole.membership_id.in_(membership_ids))
                .order_by(Role.name)
            )
        ).all()
        for membership_id, role_id, role_name in role_rows:
            role_map[membership_id].append(RoleRef(id=role_id, name=role_name))
    return [
        MembershipRead(
            id=membership.id,
            user_id=user.id,
            email=user.email,
            display_name=user.display_name,
            user_status=user.status,
            status=membership.status,
            joined_at=membership.joined_at,
            roles=role_map[membership.id],
        )
        for membership, user in rows
    ]


async def update_membership_status(
    session: AsyncSession,
    context: TenantContext,
    membership_id: uuid.UUID,
    payload: MembershipStatusUpdate,
) -> MembershipRead:
    context.require(PermissionCode.USER_MANAGE)
    membership = await session.get(OrganizationMembership, membership_id)
    if membership is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    new_status = payload.status.value
    if membership.status == new_status:
        return await _get_membership_read(session, membership.id)
    if membership.id == context.membership_id and new_status == "suspended":
        raise AppError(409, "conflict", "You cannot suspend your own membership.")

    current_ids = set(
        await session.scalars(
            select(MembershipRole.role_id).where(MembershipRole.membership_id == membership.id)
        )
    )
    current_permissions = (
        await _role_permission_map(session, list(current_ids)) if current_ids else {}
    )
    _ensure_possesses(
        context,
        {code for codes in current_permissions.values() for code in codes},
        "You cannot change the status of memberships with permissions you do not possess.",
    )

    previous = membership.status
    membership.status = new_status
    await session.flush()
    result = await _get_membership_read(session, membership.id)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.MEMBERSHIP_STATUS_CHANGED,
        entity_type="organization_membership",
        entity_id=membership.id,
        metadata={"from": previous, "to": new_status},
    )
    await session.commit()
    return result


async def set_membership_roles(
    session: AsyncSession,
    context: TenantContext,
    membership_id: uuid.UUID,
    role_ids: list[uuid.UUID],
) -> MembershipRead:
    context.require(PermissionCode.ROLE_MANAGE)
    membership = await session.get(OrganizationMembership, membership_id)
    if membership is None:
        raise AppError(404, "not_found", "The requested resource was not found.")

    roles: list[Role] = []
    if role_ids:
        roles = list(await session.scalars(select(Role).where(Role.id.in_(role_ids))))
    if len(roles) != len(role_ids):
        raise AppError(422, "validation_error", "One or more roles are not available.")

    current_ids = set(
        await session.scalars(
            select(MembershipRole.role_id).where(MembershipRole.membership_id == membership.id)
        )
    )
    current_permissions = (
        await _role_permission_map(session, list(current_ids)) if current_ids else {}
    )
    _ensure_possesses(
        context,
        {code for codes in current_permissions.values() for code in codes},
        "You cannot change roles with permissions you do not possess.",
    )

    permission_map = await _role_permission_map(session, [role.id for role in roles])
    granted_codes = {code for codes in permission_map.values() for code in codes}
    _ensure_possesses(
        context,
        granted_codes,
        "You cannot assign roles with permissions you do not possess.",
    )

    requested_ids = set(role_ids)
    if membership.id == context.membership_id and requested_ids != current_ids:
        raise AppError(409, "conflict", "You cannot change your own role assignments.")
    if current_ids == requested_ids:
        return await _get_membership_read(session, membership.id)

    await session.execute(
        delete(MembershipRole).where(MembershipRole.membership_id == membership.id)
    )
    for role in roles:
        session.add(
            MembershipRole(
                tenant_id=context.organization_id,
                membership_id=membership.id,
                role_id=role.id,
            )
        )
    await session.flush()
    result = await _get_membership_read(session, membership.id)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.MEMBERSHIP_ROLES_CHANGED,
        entity_type="organization_membership",
        entity_id=membership.id,
        metadata={
            "added_role_ids": [str(role_id) for role_id in sorted(requested_ids - current_ids)],
            "removed_role_ids": [str(role_id) for role_id in sorted(current_ids - requested_ids)],
        },
    )
    await session.commit()
    return result
