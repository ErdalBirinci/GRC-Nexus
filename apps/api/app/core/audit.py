"""Append-only tenant audit events."""

import logging
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy import event as sqlalchemy_event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.base import Base
from app.core.tenant_context import TenantContext

_METADATA_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
logger = logging.getLogger("grc_nexus.audit.ship")
_audit_shipping_enabled = False


class AuditAction(StrEnum):
    ORGANIZATION_UPDATED = "organization.updated"
    MEMBERSHIP_STATUS_CHANGED = "membership.status_changed"
    MEMBERSHIP_ROLES_CHANGED = "membership.roles_changed"
    ROLE_CREATED = "role.created"
    ROLE_UPDATED = "role.updated"
    CONTROL_CREATED = "control.created"
    CONTROL_UPDATED = "control.updated"
    CONTROL_MAPPING_UPDATED = "control.mapping_updated"
    CONTROL_ASSESSMENT_RECORDED = "control.assessment_recorded"
    SOA_UPDATED = "soa.updated"
    SOA_EXPORTED = "soa.exported"
    RISK_CREATED = "risk.created"
    RISK_UPDATED = "risk.updated"
    RISK_CONTROL_LINK_UPDATED = "risk.control_link_updated"
    RISK_CONTROL_UNLINKED = "risk.control_unlinked"
    RISK_TREATMENT_CREATED = "risk.treatment_created"
    RISK_TREATMENT_UPDATED = "risk.treatment_updated"
    INVITATION_CREATED = "invitation.created"
    INVITATION_RESENT = "invitation.resent"
    INVITATION_ACCEPTED = "invitation.accepted"
    INVITATION_REVOKED = "invitation.revoked"
    INVITATION_EXPIRED = "invitation.expired"
    INVITATION_EMAIL_SENT = "invitation.email_sent"
    INVITATION_EMAIL_FAILED = "invitation.email_failed"
    INVITATION_EMAIL_RETRY_SCHEDULED = "invitation.email_retry_scheduled"
    INVITATION_EMAIL_CANCELLED = "invitation.email_cancelled"
    INVITATION_EMAIL_BOUNCED = "invitation.email_bounced"
    INVITATION_EMAIL_SUPPRESSION_CLEARED = "invitation.email_suppression_cleared"
    INVITATION_EMAIL_REMINDER_SENT = "invitation.email_reminder_sent"
    EVIDENCE_CREATED = "evidence.created"
    EVIDENCE_VERSION_UPLOADED = "evidence.version_uploaded"
    EVIDENCE_DOWNLOADED = "evidence.downloaded"
    EVIDENCE_REVIEWED = "evidence.reviewed"
    DOCUMENT_CREATED = "document.created"
    DOCUMENT_VERSION_UPLOADED = "document.version_uploaded"
    DOCUMENT_VERSION_APPROVED = "document.version_approved"
    DOCUMENT_VERSION_REJECTED = "document.version_rejected"
    DOCUMENT_DOWNLOADED = "document.downloaded"
    UPLOAD_QUARANTINED = "upload.quarantined"
    QUARANTINE_PURGED = "quarantine.purged"
    AUDIT_CREATED = "audit.created"
    AUDIT_UPDATED = "audit.updated"
    AUDIT_APPROVAL_DECIDED = "audit.approval_decided"
    AUDIT_CONTROL_LINKED = "audit.control_linked"
    AUDIT_CONTROL_UNLINKED = "audit.control_unlinked"
    AUDIT_TEST_RECORDED = "audit.test_recorded"
    AUDIT_TEST_UPDATED = "audit.test_updated"
    FINDING_CREATED = "finding.created"
    FINDING_UPDATED = "finding.updated"
    FINDING_CLOSED = "finding.closed"
    FINDING_REOPENED = "finding.reopened"
    ACTION_CREATED = "action.created"
    ACTION_UPDATED = "action.updated"
    ACTION_CLOSURE_DECIDED = "action.closure_decided"
    ACTION_COMMENT_ADDED = "action.comment_added"
    ACTION_EVIDENCE_LINKED = "action.evidence_linked"
    ACTION_EVIDENCE_UNLINKED = "action.evidence_unlinked"
    REPORT_EXPORTED = "report.exported"
    REPORT_SCHEDULE_CREATED = "report.schedule_created"
    REPORT_SCHEDULE_UPDATED = "report.schedule_updated"
    REPORT_SCHEDULE_DELETED = "report.schedule_deleted"
    REPORT_SCHEDULE_RUN_SUCCEEDED = "report.schedule_run_succeeded"
    REPORT_SCHEDULE_RUN_FAILED = "report.schedule_run_failed"
    AUTH_LOGIN_SUCCEEDED = "auth.login_succeeded"
    AUTH_LOGIN_FAILED = "auth.login_failed"
    AUTH_LOGOUT = "auth.logout"


_PLATFORM_AUTH_ACTIONS = frozenset(
    {
        AuditAction.AUTH_LOGIN_SUCCEEDED,
        AuditAction.AUTH_LOGIN_FAILED,
        AuditAction.AUTH_LOGOUT,
    }
)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(safe_metadata) = 'object'",
            name="safe_metadata_object",
        ),
        CheckConstraint(
            "(actor_membership_id IS NULL OR actor_user_id IS NOT NULL) "
            "AND (tenant_id IS NULL OR (actor_user_id IS NOT NULL "
            "AND actor_membership_id IS NOT NULL))",
            name="actor_pair_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "actor_membership_id", "actor_user_id"],
            [
                "organization_memberships.tenant_id",
                "organization_memberships.id",
                "organization_memberships.user_id",
            ],
            ondelete="RESTRICT",
            name="fk_audit_events_tenant_actor_membership_user",
        ),
        Index("ix_audit_events_tenant_occurred_at", "tenant_id", "occurred_at"),
        Index("ix_audit_events_tenant_entity", "tenant_id", "entity_type", "entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_audit_events_tenant_id"),
        nullable=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_audit_events_actor_user_id"),
        nullable=True,
    )
    actor_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    safe_metadata: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    integrity_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)


def configure_audit_shipping(enabled: bool) -> None:
    """Enable or disable structured stdout shipping of recorded audit events."""

    global _audit_shipping_enabled
    _audit_shipping_enabled = enabled


def is_audit_shipping_enabled() -> bool:
    return _audit_shipping_enabled


def _audit_outcome(action: str) -> str:
    return "failure" if action.endswith("_failed") else "success"


def emit_audit_event_for_shipping(event: AuditEvent) -> None:
    """Emit safe, non-secret audit fields to the dedicated shipper logger."""

    if not _audit_shipping_enabled:
        return
    logger.info(
        "Audit event recorded",
        extra={
            "event": "audit.event",
            "audit_event_id": str(event.id),
            "audit_action": event.action,
            "audit_organization_id": str(event.tenant_id) if event.tenant_id else None,
            "audit_actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
            "audit_actor_membership_id": (
                str(event.actor_membership_id) if event.actor_membership_id else None
            ),
            "audit_target_type": event.entity_type,
            "audit_target_id": str(event.entity_id) if event.entity_id else None,
            "audit_outcome": _audit_outcome(event.action),
            "audit_request_id": event.request_id,
        },
    )


_PENDING_AUDIT_EVENTS_KEY = "_pending_audit_shipping_events"


def queue_audit_event_for_shipping(session: Session, event: AuditEvent) -> None:
    """Queue an audit event to ship only after its transaction commits."""

    if not _audit_shipping_enabled:
        return
    session.info.setdefault(_PENDING_AUDIT_EVENTS_KEY, []).append(event)


def emit_committed_audit_events(session: Session) -> None:
    events = session.info.pop(_PENDING_AUDIT_EVENTS_KEY, [])
    for event in events:
        emit_audit_event_for_shipping(event)


def discard_pending_audit_events(session: Session) -> None:
    session.info.pop(_PENDING_AUDIT_EVENTS_KEY, None)


@sqlalchemy_event.listens_for(Session, "after_commit")
def _emit_audit_events_after_commit(session: Session) -> None:
    emit_committed_audit_events(session)


@sqlalchemy_event.listens_for(Session, "after_rollback")
def _discard_audit_events_after_rollback(session: Session) -> None:
    discard_pending_audit_events(session)


def validate_audit_metadata(metadata: Mapping[str, object] | None) -> dict[str, object]:
    if not metadata:
        return {}
    clean: dict[str, object] = {}
    for key, value in metadata.items():
        if not _METADATA_KEY_PATTERN.fullmatch(key):
            raise ValueError("Audit metadata keys must be lower snake_case.")
        if isinstance(value, str):
            if len(value) > 500:
                raise ValueError("Audit metadata strings must be at most 500 characters.")
        elif isinstance(value, list):
            if len(value) > 50 or not all(
                isinstance(item, str) and len(item) <= 200 for item in value
            ):
                raise ValueError("Audit metadata lists must contain up to 50 short strings.")
        elif value is not None and not isinstance(value, (bool, int, float)):
            raise ValueError("Audit metadata values must be simple scalar values or string lists.")
        clean[key] = value
    return clean


async def record_audit_event(
    session: AsyncSession,
    *,
    context: TenantContext,
    action: AuditAction,
    entity_type: str,
    entity_id: uuid.UUID | None,
    metadata: Mapping[str, object] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        tenant_id=context.organization_id,
        actor_user_id=context.user.id,
        actor_membership_id=context.membership_id,
        action=action.value,
        entity_type=entity_type,
        entity_id=entity_id,
        request_id=context.request_id,
        safe_metadata=validate_audit_metadata(metadata),
    )
    session.add(event)
    await session.flush()
    _queue_for_session(session, event)
    return event


def _queue_for_session(session: AsyncSession, event: AuditEvent) -> None:
    sync_session = getattr(session, "sync_session", None)
    if sync_session is not None:
        queue_audit_event_for_shipping(sync_session, event)


async def record_platform_audit_event(
    session: AsyncSession,
    *,
    action: AuditAction,
    actor_user_id: uuid.UUID | None,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    request_id: str | None = None,
    source_ip: str | None = None,
    metadata: Mapping[str, object] | None = None,
) -> AuditEvent:
    if action not in _PLATFORM_AUTH_ACTIONS:
        raise ValueError("Platform audit events are limited to authentication actions.")
    event = AuditEvent(
        tenant_id=None,
        actor_user_id=actor_user_id,
        actor_membership_id=None,
        action=action.value,
        entity_type=entity_type,
        entity_id=entity_id,
        occurred_at=datetime.now(UTC),
        request_id=request_id,
        source_ip=source_ip,
        safe_metadata=validate_audit_metadata(metadata),
    )
    session.add(event)
    await session.flush()
    _queue_for_session(session, event)
    return event
