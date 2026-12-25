"""Background worker for the persistent invitation email outbox."""

import asyncio
import contextlib
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditAction, AuditEvent, validate_audit_metadata
from app.core.config import Settings
from app.core.email import (
    EmailDeliveryError,
    EmailSender,
    OutboundEmail,
    TransientEmailDeliveryError,
)
from app.core.metrics import increment_metrics, read_metrics
from app.core.tenant_context import set_current_tenant_setting, set_current_user_setting
from app.modules.identity.email_bounces import is_email_address_suppressed
from app.modules.identity.invitation_email import (
    build_invitation_email,
    build_invitation_reminder_email,
)
from app.modules.identity.invitations import generate_invitation_token, hash_invitation_token
from app.modules.identity.models import (
    EmailBounceReport,
    FailedEmailAddress,
    InvitationEmailOutbox,
    InvitationEmailRateLimit,
    InvitationEmailReminder,
    OrganizationInvitation,
    OrganizationMembership,
    Role,
    User,
)
from app.modules.organizations.models import Organization

logger = logging.getLogger(__name__)

WORKER_SETTING = "app.email_worker"


async def _enable_email_worker_setting(session: AsyncSession) -> None:
    await session.execute(select(func.set_config(WORKER_SETTING, "on", True)))


@dataclass(frozen=True)
class _ClaimedJob:
    job_id: uuid.UUID
    tenant_id: uuid.UUID
    invitation_id: uuid.UUID
    generation: int
    attempts: int


@dataclass(frozen=True)
class _PreparedDelivery:
    job: _ClaimedJob
    message: OutboundEmail


@dataclass(frozen=True)
class _ClaimedReminder:
    reminder_id: uuid.UUID
    tenant_id: uuid.UUID
    invitation_id: uuid.UUID
    attempts: int


@dataclass(frozen=True)
class _PreparedReminder:
    reminder: _ClaimedReminder
    message: OutboundEmail


class InvitationEmailWorker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        email_sender: EmailSender,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._email_sender = email_sender
        self._settings = settings
        self._stop = asyncio.Event()
        self._wakeup = asyncio.Event()
        self._last_cleanup_monotonic = 0.0

    def notify(self) -> None:
        self._wakeup.set()

    def stop(self) -> None:
        self._stop.set()
        self._wakeup.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            self._wakeup.clear()
            try:
                worked = await self.process_next()
                current_time = datetime.now(UTC)
                if not worked and self._settings.invitation_reminders_enabled:
                    await self.enqueue_due_reminders(current_time)
                    worked = await self.process_next_reminder(now=current_time)
                if time.monotonic() - self._last_cleanup_monotonic > (
                    self._settings.email_cleanup_interval_seconds
                ):
                    self._last_cleanup_monotonic = time.monotonic()
                    await self.run_retention_cleanup(current_time)
                    await self.check_operational_alerts(current_time)
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                logger.warning(
                    "Invitation email worker iteration failed",
                    extra={"event": "email.worker_failed", "error_type": type(exc).__name__},
                )
                worked = False
            if worked:
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._wakeup.wait(),
                    timeout=self._settings.email_worker_poll_interval_seconds,
                )

    async def process_next(self, *, now: datetime | None = None) -> bool:
        current_time = now or datetime.now(UTC)
        claimed = await self._claim_next(current_time)
        if claimed is None:
            return False
        prepared = await self._prepare(claimed, current_time)
        if prepared is None:
            return True
        try:
            await self._email_sender.send(prepared.message)
        except TransientEmailDeliveryError:
            await self._schedule_retry(claimed, current_time)
            logger.warning(
                "Invitation email delivery will be retried",
                extra={"event": "email.retry_scheduled", "attempt": claimed.attempts},
            )
        except EmailDeliveryError:
            await self._mark_failed(claimed, "permanent_delivery_failed", current_time)
            logger.warning(
                "Invitation email delivery failed permanently",
                extra={"event": "email.delivery_failed", "attempt": claimed.attempts},
            )
        except Exception as exc:  # noqa: BLE001 - unknown failures stay retryable
            await self._schedule_retry(claimed, current_time)
            logger.warning(
                "Invitation email delivery failed unexpectedly",
                extra={
                    "event": "email.retry_scheduled",
                    "attempt": claimed.attempts,
                    "error_type": type(exc).__name__,
                },
            )
        else:
            await self._mark_sent(claimed, current_time)
        return True

    async def _claim_next(self, now: datetime) -> _ClaimedJob | None:
        async with self._session_factory() as session:
            await _enable_email_worker_setting(session)
            stale_before = now - timedelta(seconds=self._settings.email_worker_lease_seconds)
            stale_jobs = (
                await session.scalars(
                    select(InvitationEmailOutbox)
                    .where(
                        InvitationEmailOutbox.status == "processing",
                        InvitationEmailOutbox.locked_at <= stale_before,
                    )
                    .with_for_update(skip_locked=True)
                )
            ).all()
            stale_failed = 0
            stale_retried = 0
            for stale_job in stale_jobs:
                if stale_job.attempts >= self._settings.email_worker_max_attempts:
                    stale_job.status = "failed"
                    stale_job.locked_at = None
                    stale_job.last_error_code = "delivery_lease_expired"
                    await self._record_email_event(
                        session,
                        stale_job,
                        action=AuditAction.INVITATION_EMAIL_FAILED,
                        metadata={
                            "error_code": "delivery_lease_expired",
                            "attempts": stale_job.attempts,
                        },
                        now=now,
                    )
                    stale_failed += 1
                else:
                    stale_job.status = "pending"
                    stale_job.locked_at = None
                    stale_job.next_attempt_at = now
                    stale_job.last_error_code = "delivery_lease_expired"
                    await self._record_email_event(
                        session,
                        stale_job,
                        action=AuditAction.INVITATION_EMAIL_RETRY_SCHEDULED,
                        metadata={
                            "error_code": "delivery_lease_expired",
                            "attempts": stale_job.attempts,
                        },
                        now=now,
                    )
                    stale_retried += 1
            job = await session.scalar(
                select(InvitationEmailOutbox)
                .where(
                    InvitationEmailOutbox.status == "pending",
                    InvitationEmailOutbox.next_attempt_at <= now,
                )
                .order_by(
                    InvitationEmailOutbox.next_attempt_at.asc(),
                    InvitationEmailOutbox.created_at.asc(),
                    InvitationEmailOutbox.id.asc(),
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            claimed: _ClaimedJob | None = None
            if job is not None:
                job.status = "processing"
                job.locked_at = now
                job.attempts += 1
                claimed = _ClaimedJob(
                    job_id=job.id,
                    tenant_id=job.tenant_id,
                    invitation_id=job.invitation_id,
                    generation=job.generation,
                    attempts=job.attempts,
                )
            await increment_metrics(
                session,
                {"failed_total": stale_failed, "retry_total": stale_retried},
            )
            await session.commit()
            return claimed

    async def _record_email_event(
        self,
        session: AsyncSession,
        job: InvitationEmailOutbox,
        *,
        action: AuditAction,
        metadata: dict[str, object],
        now: datetime,
    ) -> None:
        await set_current_tenant_setting(session, job.tenant_id)
        invitation = await session.get(OrganizationInvitation, job.invitation_id)
        if invitation is None:
            return
        inviter_user_id = await session.scalar(
            select(OrganizationMembership.user_id).where(
                OrganizationMembership.id == invitation.invited_by_membership_id
            )
        )
        if inviter_user_id is None:
            return
        await set_current_user_setting(session, inviter_user_id)
        event_metadata: dict[str, object] = {
            "role_id": str(invitation.role_id),
            "generation": job.generation,
            **metadata,
        }
        session.add(
            AuditEvent(
                tenant_id=job.tenant_id,
                actor_user_id=inviter_user_id,
                actor_membership_id=invitation.invited_by_membership_id,
                action=action.value,
                entity_type="organization_invitation",
                entity_id=invitation.id,
                occurred_at=now,
                request_id=None,
                safe_metadata=validate_audit_metadata(event_metadata),
            )
        )
        await session.flush()

    async def _prepare(self, claimed: _ClaimedJob, now: datetime) -> _PreparedDelivery | None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            # Keep the same lock order as invitation lifecycle updates: invitation, then outbox.
            invitation = await session.scalar(
                select(OrganizationInvitation)
                .where(OrganizationInvitation.id == claimed.invitation_id)
                .with_for_update()
            )
            job = await session.scalar(
                select(InvitationEmailOutbox)
                .where(InvitationEmailOutbox.id == claimed.job_id)
                .with_for_update()
            )
            if job is None or job.status != "processing" or job.generation != claimed.generation:
                await session.rollback()
                return None
            if invitation is None or invitation.status != "pending" or invitation.expires_at <= now:
                expired_pending = (
                    invitation is not None
                    and invitation.status == "pending"
                    and invitation.expires_at <= now
                )
                job.status = "cancelled"
                job.locked_at = None
                job.last_error_code = (
                    "invitation_expired" if expired_pending else "invitation_unavailable"
                )
                await self._record_email_event(
                    session,
                    job,
                    action=AuditAction.INVITATION_EMAIL_CANCELLED,
                    metadata={
                        "reason": job.last_error_code,
                        "attempts": job.attempts,
                    },
                    now=now,
                )
                await increment_metrics(session, {"cancelled_total": 1})
                await session.commit()
                return None

            if await is_email_address_suppressed(session, invitation.email):
                job.status = "cancelled"
                job.locked_at = None
                job.last_error_code = "email_address_suppressed"
                await self._record_email_event(
                    session,
                    job,
                    action=AuditAction.INVITATION_EMAIL_CANCELLED,
                    metadata={
                        "reason": "email_address_suppressed",
                        "attempts": job.attempts,
                    },
                    now=now,
                )
                await increment_metrics(session, {"cancelled_total": 1})
                await session.commit()
                return None

            role = await session.scalar(select(Role).where(Role.id == invitation.role_id))
            organization = await session.get(Organization, invitation.tenant_id)
            inviter_name = await session.scalar(
                select(User.display_name)
                .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
                .where(OrganizationMembership.id == invitation.invited_by_membership_id)
            )
            if role is None or organization is None or inviter_name is None:
                job.status = "failed"
                job.locked_at = None
                job.last_error_code = "invitation_context_missing"
                await self._record_email_event(
                    session,
                    job,
                    action=AuditAction.INVITATION_EMAIL_FAILED,
                    metadata={
                        "error_code": "invitation_context_missing",
                        "attempts": job.attempts,
                    },
                    now=now,
                )
                await increment_metrics(session, {"failed_total": 1})
                await session.commit()
                return None

            raw_token = generate_invitation_token()
            invitation.token_hash = hash_invitation_token(raw_token)
            message = build_invitation_email(
                recipient=invitation.email,
                organization_name=organization.name,
                role_name=role.name,
                inviter_name=inviter_name,
                token=raw_token,
                expires_at=invitation.expires_at,
                app_public_url=self._settings.app_public_url,
                organization_id=invitation.tenant_id,
                invitation_id=invitation.id,
            )
            await session.commit()
            return _PreparedDelivery(job=claimed, message=message)

    async def enqueue_due_reminders(self, now: datetime | None = None) -> int:
        if not self._settings.invitation_reminders_enabled:
            return 0
        current_time = now or datetime.now(UTC)
        async with self._session_factory() as session:
            await _enable_email_worker_setting(session)
            due = (
                await session.execute(
                    select(OrganizationInvitation.id, OrganizationInvitation.tenant_id)
                    .join(
                        InvitationEmailOutbox,
                        InvitationEmailOutbox.invitation_id == OrganizationInvitation.id,
                    )
                    .outerjoin(
                        InvitationEmailReminder,
                        InvitationEmailReminder.invitation_id == OrganizationInvitation.id,
                    )
                    .where(
                        OrganizationInvitation.status == "pending",
                        OrganizationInvitation.expires_at > current_time,
                        OrganizationInvitation.expires_at
                        <= current_time
                        + timedelta(seconds=self._settings.invitation_reminder_lead_seconds),
                        InvitationEmailOutbox.status == "sent",
                        InvitationEmailReminder.id.is_(None),
                    )
                )
            ).all()
            created = 0
            for invitation_id, tenant_id in due:
                inserted = await session.scalar(
                    pg_insert(InvitationEmailReminder)
                    .values(
                        id=uuid.uuid4(),
                        tenant_id=tenant_id,
                        invitation_id=invitation_id,
                        status="pending",
                        attempts=0,
                        next_attempt_at=current_time,
                    )
                    .on_conflict_do_nothing(index_elements=[InvitationEmailReminder.invitation_id])
                    .returning(InvitationEmailReminder.id)
                )
                if inserted is not None:
                    created += 1
            await session.commit()
            return created

    async def process_next_reminder(self, *, now: datetime | None = None) -> bool:
        current_time = now or datetime.now(UTC)
        claimed = await self._claim_next_reminder(current_time)
        if claimed is None:
            return False
        prepared = await self._prepare_reminder(claimed, current_time)
        if prepared is None:
            return True
        try:
            await self._email_sender.send(prepared.message)
        except TransientEmailDeliveryError:
            await self._schedule_reminder_retry(claimed, current_time)
            logger.warning(
                "Invitation reminder delivery will be retried",
                extra={"event": "email.reminder_retry_scheduled", "attempt": claimed.attempts},
            )
        except EmailDeliveryError:
            await self._mark_reminder_failed(claimed, "permanent_delivery_failed", current_time)
            logger.warning(
                "Invitation reminder delivery failed permanently",
                extra={"event": "email.reminder_failed", "attempt": claimed.attempts},
            )
        except Exception as exc:  # noqa: BLE001 - unknown failures stay retryable
            await self._schedule_reminder_retry(claimed, current_time)
            logger.warning(
                "Invitation reminder delivery failed unexpectedly",
                extra={
                    "event": "email.reminder_retry_scheduled",
                    "attempt": claimed.attempts,
                    "error_type": type(exc).__name__,
                },
            )
        else:
            await self._mark_reminder_sent(claimed, current_time)
        return True

    async def _claim_next_reminder(self, now: datetime) -> _ClaimedReminder | None:
        async with self._session_factory() as session:
            await _enable_email_worker_setting(session)
            stale_before = now - timedelta(seconds=self._settings.email_worker_lease_seconds)
            stale = (
                await session.scalars(
                    select(InvitationEmailReminder)
                    .where(
                        InvitationEmailReminder.status == "processing",
                        InvitationEmailReminder.locked_at <= stale_before,
                    )
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for stale_reminder in stale:
                stale_reminder.locked_at = None
                if stale_reminder.attempts >= self._settings.email_worker_max_attempts:
                    stale_reminder.status = "failed"
                    stale_reminder.last_error_code = "delivery_lease_expired"
                else:
                    stale_reminder.status = "pending"
                    stale_reminder.next_attempt_at = now
                    stale_reminder.last_error_code = "delivery_lease_expired"
            reminder = await session.scalar(
                select(InvitationEmailReminder)
                .where(
                    InvitationEmailReminder.status == "pending",
                    InvitationEmailReminder.next_attempt_at <= now,
                )
                .order_by(
                    InvitationEmailReminder.next_attempt_at.asc(),
                    InvitationEmailReminder.created_at.asc(),
                    InvitationEmailReminder.id.asc(),
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            claimed: _ClaimedReminder | None = None
            if reminder is not None:
                reminder.status = "processing"
                reminder.locked_at = now
                reminder.attempts += 1
                claimed = _ClaimedReminder(
                    reminder_id=reminder.id,
                    tenant_id=reminder.tenant_id,
                    invitation_id=reminder.invitation_id,
                    attempts=reminder.attempts,
                )
            await session.commit()
            return claimed

    async def _record_reminder_event(
        self,
        session: AsyncSession,
        reminder: _ClaimedReminder,
        *,
        action: AuditAction,
        metadata: dict[str, object],
        now: datetime,
    ) -> None:
        await set_current_tenant_setting(session, reminder.tenant_id)
        invitation = await session.get(OrganizationInvitation, reminder.invitation_id)
        if invitation is None:
            return
        inviter_user_id = await session.scalar(
            select(OrganizationMembership.user_id).where(
                OrganizationMembership.id == invitation.invited_by_membership_id
            )
        )
        if inviter_user_id is None:
            return
        await set_current_user_setting(session, inviter_user_id)
        session.add(
            AuditEvent(
                tenant_id=reminder.tenant_id,
                actor_user_id=inviter_user_id,
                actor_membership_id=invitation.invited_by_membership_id,
                action=action.value,
                entity_type="organization_invitation",
                entity_id=invitation.id,
                occurred_at=now,
                request_id=None,
                safe_metadata=validate_audit_metadata(
                    {
                        "role_id": str(invitation.role_id),
                        "delivery": "reminder",
                        "attempts": reminder.attempts,
                        **metadata,
                    }
                ),
            )
        )
        await session.flush()

    async def _cancel_reminder(
        self, session: AsyncSession, reminder: InvitationEmailReminder, code: str
    ) -> None:
        reminder.status = "cancelled"
        reminder.locked_at = None
        reminder.last_error_code = code

    async def _prepare_reminder(
        self, claimed: _ClaimedReminder, now: datetime
    ) -> _PreparedReminder | None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            invitation = await session.scalar(
                select(OrganizationInvitation)
                .where(OrganizationInvitation.id == claimed.invitation_id)
                .with_for_update()
            )
            reminder = await session.scalar(
                select(InvitationEmailReminder)
                .where(InvitationEmailReminder.id == claimed.reminder_id)
                .with_for_update()
            )
            if (
                reminder is None
                or reminder.status != "processing"
                or reminder.attempts != claimed.attempts
            ):
                await session.rollback()
                return None
            if invitation is None or invitation.status != "pending" or invitation.expires_at <= now:
                code = (
                    "invitation_expired"
                    if invitation is not None
                    and invitation.status == "pending"
                    and invitation.expires_at <= now
                    else "invitation_unavailable"
                )
                await self._cancel_reminder(session, reminder, code)
                await self._record_reminder_event(
                    session,
                    claimed,
                    action=AuditAction.INVITATION_EMAIL_CANCELLED,
                    metadata={"reason": code},
                    now=now,
                )
                await session.commit()
                return None
            if await is_email_address_suppressed(session, invitation.email):
                await self._cancel_reminder(session, reminder, "email_address_suppressed")
                await self._record_reminder_event(
                    session,
                    claimed,
                    action=AuditAction.INVITATION_EMAIL_CANCELLED,
                    metadata={"reason": "email_address_suppressed"},
                    now=now,
                )
                await session.commit()
                return None

            role = await session.scalar(select(Role).where(Role.id == invitation.role_id))
            organization = await session.get(Organization, invitation.tenant_id)
            inviter_name = await session.scalar(
                select(User.display_name)
                .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
                .where(OrganizationMembership.id == invitation.invited_by_membership_id)
            )
            if role is None or organization is None or inviter_name is None:
                reminder.status = "failed"
                reminder.locked_at = None
                reminder.last_error_code = "invitation_context_missing"
                await self._record_reminder_event(
                    session,
                    claimed,
                    action=AuditAction.INVITATION_EMAIL_FAILED,
                    metadata={"error_code": "invitation_context_missing"},
                    now=now,
                )
                await session.commit()
                return None

            raw_token = generate_invitation_token()
            invitation.token_hash = hash_invitation_token(raw_token)
            message = build_invitation_reminder_email(
                recipient=invitation.email,
                organization_name=organization.name,
                role_name=role.name,
                inviter_name=inviter_name,
                token=raw_token,
                expires_at=invitation.expires_at,
                app_public_url=self._settings.app_public_url,
                organization_id=invitation.tenant_id,
                invitation_id=invitation.id,
            )
            await session.commit()
            return _PreparedReminder(reminder=claimed, message=message)

    @staticmethod
    async def _lock_active_reminder(
        session: AsyncSession, claimed: _ClaimedReminder
    ) -> InvitationEmailReminder | None:
        reminder = await session.scalar(
            select(InvitationEmailReminder)
            .where(InvitationEmailReminder.id == claimed.reminder_id)
            .with_for_update()
        )
        if (
            reminder is None
            or reminder.status != "processing"
            or reminder.attempts != claimed.attempts
        ):
            await session.rollback()
            return None
        return reminder

    async def _mark_reminder_sent(self, claimed: _ClaimedReminder, now: datetime) -> None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            reminder = await self._lock_active_reminder(session, claimed)
            if reminder is None:
                return
            reminder.status = "sent"
            reminder.locked_at = None
            reminder.sent_at = now
            reminder.last_error_code = None
            await self._record_reminder_event(
                session,
                claimed,
                action=AuditAction.INVITATION_EMAIL_REMINDER_SENT,
                metadata={},
                now=now,
            )
            await session.commit()

    async def _mark_reminder_failed(
        self, claimed: _ClaimedReminder, code: str, now: datetime
    ) -> None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            reminder = await self._lock_active_reminder(session, claimed)
            if reminder is None:
                return
            reminder.status = "failed"
            reminder.locked_at = None
            reminder.last_error_code = code
            reminder.next_attempt_at = now
            await self._record_reminder_event(
                session,
                claimed,
                action=AuditAction.INVITATION_EMAIL_FAILED,
                metadata={"error_code": code},
                now=now,
            )
            await session.commit()

    async def _schedule_reminder_retry(self, claimed: _ClaimedReminder, now: datetime) -> None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            reminder = await self._lock_active_reminder(session, claimed)
            if reminder is None:
                return
            if claimed.attempts >= self._settings.email_worker_max_attempts:
                reminder.status = "failed"
                reminder.locked_at = None
                reminder.last_error_code = "transient_delivery_exhausted"
                reminder.next_attempt_at = now
                await self._record_reminder_event(
                    session,
                    claimed,
                    action=AuditAction.INVITATION_EMAIL_FAILED,
                    metadata={"error_code": "transient_delivery_exhausted"},
                    now=now,
                )
            else:
                delay = min(
                    self._settings.email_worker_retry_max_seconds,
                    self._settings.email_worker_retry_base_seconds * (2 ** (claimed.attempts - 1)),
                )
                reminder.status = "pending"
                reminder.locked_at = None
                reminder.last_error_code = "transient_delivery_failed"
                reminder.next_attempt_at = now + timedelta(seconds=delay)
            await session.commit()

    async def run_retention_cleanup(self, now: datetime | None = None) -> int:
        current_time = now or datetime.now(UTC)
        cutoff = current_time - timedelta(days=self._settings.email_data_retention_days)
        async with self._session_factory() as session:
            await _enable_email_worker_setting(session)
            result = await session.execute(
                delete(FailedEmailAddress).where(
                    FailedEmailAddress.suppressed.is_(False),
                    FailedEmailAddress.last_bounced_at < cutoff,
                )
            )
            deleted = int(getattr(result, "rowcount", 0) or 0)
            result = await session.execute(
                delete(EmailBounceReport).where(EmailBounceReport.received_at < cutoff)
            )
            deleted += int(getattr(result, "rowcount", 0) or 0)
            result = await session.execute(
                delete(InvitationEmailRateLimit).where(
                    InvitationEmailRateLimit.window_started_at < cutoff
                )
            )
            deleted += int(getattr(result, "rowcount", 0) or 0)
            result = await session.execute(
                delete(InvitationEmailReminder).where(
                    InvitationEmailReminder.status.in_(("sent", "failed", "cancelled")),
                    InvitationEmailReminder.updated_at < cutoff,
                )
            )
            deleted += int(getattr(result, "rowcount", 0) or 0)
            await session.commit()
            return deleted

    async def check_operational_alerts(self, now: datetime | None = None) -> list[str]:
        current_time = now or datetime.now(UTC)
        alerts: list[str] = []
        async with self._session_factory() as session:
            await _enable_email_worker_setting(session)
            metrics = await read_metrics(session)
            email_metrics = metrics["invitation_email"]
            sent_total = email_metrics["sent_total"]
            if (
                sent_total >= self._settings.ops_alert_min_samples
                and email_metrics["bounced_total"] / sent_total
                >= self._settings.ops_alert_bounce_rate
            ):
                alerts.append("high_bounce_rate")
            if email_metrics["failed_total"] >= self._settings.ops_alert_failed_threshold:
                alerts.append("repeated_delivery_failures")
            stuck_before = current_time - timedelta(
                seconds=max(
                    self._settings.ops_alert_stuck_seconds,
                    self._settings.email_worker_retry_max_seconds + 60,
                )
            )
            stale_processing = await session.scalar(
                select(func.count())
                .select_from(InvitationEmailOutbox)
                .where(
                    InvitationEmailOutbox.status == "processing",
                    InvitationEmailOutbox.locked_at <= stuck_before,
                )
            )
            if stale_processing:
                alerts.append("stuck_email_jobs")
            failed_jobs = await session.scalar(
                select(func.count())
                .select_from(InvitationEmailOutbox)
                .where(InvitationEmailOutbox.status == "failed")
            )
            if (
                failed_jobs
                and int(failed_jobs) >= self._settings.ops_alert_failed_threshold
                and "repeated_delivery_failures" not in alerts
            ):
                alerts.append("repeated_delivery_failures")
        for alert in alerts:
            logger.warning(
                "Email operational alert",
                extra={"event": "email.operational_alert", "alert": alert},
            )
        return alerts

    async def _mark_sent(self, claimed: _ClaimedJob, now: datetime) -> None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            job = await self._lock_active_job(session, claimed)
            if job is None:
                return
            job.status = "sent"
            job.locked_at = None
            job.sent_at = now
            job.last_error_code = None
            job.next_attempt_at = now
            await self._record_email_event(
                session,
                job,
                action=AuditAction.INVITATION_EMAIL_SENT,
                metadata={
                    "attempts": job.attempts,
                    "delivery": "resend" if job.generation > 1 else "initial",
                },
                now=now,
            )
            await increment_metrics(session, {"sent_total": 1})
            await session.commit()

    async def _mark_failed(self, claimed: _ClaimedJob, code: str, now: datetime) -> None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            job = await self._lock_active_job(session, claimed)
            if job is None:
                return
            job.status = "failed"
            job.locked_at = None
            job.last_error_code = code
            job.next_attempt_at = now
            await self._record_email_event(
                session,
                job,
                action=AuditAction.INVITATION_EMAIL_FAILED,
                metadata={"error_code": code, "attempts": job.attempts},
                now=now,
            )
            await increment_metrics(session, {"failed_total": 1})
            await session.commit()

    async def _schedule_retry(self, claimed: _ClaimedJob, now: datetime) -> None:
        async with self._session_factory() as session:
            await set_current_tenant_setting(session, claimed.tenant_id)
            job = await self._lock_active_job(session, claimed)
            if job is None:
                return
            if claimed.attempts >= self._settings.email_worker_max_attempts:
                job.status = "failed"
                job.locked_at = None
                job.last_error_code = "transient_delivery_exhausted"
                job.next_attempt_at = now
                await self._record_email_event(
                    session,
                    job,
                    action=AuditAction.INVITATION_EMAIL_FAILED,
                    metadata={
                        "error_code": "transient_delivery_exhausted",
                        "attempts": job.attempts,
                    },
                    now=now,
                )
                await increment_metrics(session, {"failed_total": 1})
                await session.commit()
                return
            delay = min(
                self._settings.email_worker_retry_max_seconds,
                self._settings.email_worker_retry_base_seconds * (2 ** (claimed.attempts - 1)),
            )
            job.status = "pending"
            job.locked_at = None
            job.last_error_code = "transient_delivery_failed"
            job.next_attempt_at = now + timedelta(seconds=delay)
            await self._record_email_event(
                session,
                job,
                action=AuditAction.INVITATION_EMAIL_RETRY_SCHEDULED,
                metadata={
                    "error_code": "transient_delivery_failed",
                    "attempts": job.attempts,
                },
                now=now,
            )
            await increment_metrics(session, {"retry_total": 1})
            await session.commit()

    @staticmethod
    async def _lock_active_job(
        session: AsyncSession, claimed: _ClaimedJob
    ) -> InvitationEmailOutbox | None:
        job = await session.scalar(
            select(InvitationEmailOutbox)
            .where(InvitationEmailOutbox.id == claimed.job_id)
            .with_for_update()
        )
        if job is None or job.status != "processing" or job.generation != claimed.generation:
            await session.rollback()
            return None
        return job
