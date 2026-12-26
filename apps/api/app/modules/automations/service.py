"""Automation Engine queries and execution services."""

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import cast

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.modules.automations.catalog import (
    TEMPLATES,
    TemplateAction,
    WorkflowTemplate,
    WorkflowTemplateError,
    WorkflowTriggerType,
    get_template,
    render_template,
)
from app.modules.automations.models import (
    AutomationRun,
    AutomationRunStep,
    AutomationWorkflow,
)
from app.modules.automations.schemas import (
    AutomationRunRead,
    MembershipRef,
    RunListResponse,
    RunStatus,
    RunStepRead,
    StepStatus,
    TemplateListResponse,
    TemplateStepRead,
    WorkflowCreate,
    WorkflowListResponse,
    WorkflowRead,
    WorkflowStatus,
    WorkflowTemplateRead,
    WorkflowUpdate,
)
from app.modules.identity.models import OrganizationMembership, User
from app.modules.integrations.models import Integration, IntegrationSyncRun
from app.modules.notifications.service import create_notification

logger = logging.getLogger(__name__)


class AutomationAuditAction(StrEnum):
    """Audit action names for the Automation Engine."""

    WORKFLOW_CREATED = "automation.workflow_created"
    WORKFLOW_UPDATED = "automation.workflow_updated"
    RUN_COMPLETED = "automation.run_completed"
    RUN_FAILED = "automation.run_failed"


def _clip(value: str, limit: int) -> str:
    return value[:limit]


def _template_or_none(template_key: str) -> WorkflowTemplate | None:
    try:
        return get_template(template_key)
    except WorkflowTemplateError:
        return None


async def _membership_refs(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    membership_ids: set[uuid.UUID],
) -> dict[uuid.UUID, MembershipRef]:
    if not membership_ids:
        return {}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.tenant_id == tenant_id,
                OrganizationMembership.id.in_(membership_ids),
            )
        )
    ).all()
    return {row[0]: MembershipRef(id=row[0], display_name=row[1], email=row[2]) for row in rows}


async def _require_integration(
    session: AsyncSession, context: TenantContext, integration_id: uuid.UUID
) -> uuid.UUID:
    found = await session.scalar(
        select(Integration.id).where(
            Integration.id == integration_id,
            Integration.tenant_id == context.organization_id,
        )
    )
    if found is None:
        raise AppError(422, "validation_error", "The selected integration was not found.")
    return found


async def _require_recipient(
    session: AsyncSession, context: TenantContext, membership_id: uuid.UUID
) -> uuid.UUID:
    return await require_active_membership(
        session,
        membership_id,
        tenant_id=context.organization_id,
        message="Recipient must be an active member of this organization.",
    )


def _resolve_template(template_key: str) -> WorkflowTemplate:
    try:
        return get_template(template_key)
    except WorkflowTemplateError:
        raise AppError(422, "unknown_template", "Unknown workflow template.") from None


async def _get_workflow(
    session: AsyncSession, context: TenantContext, workflow_id: uuid.UUID
) -> AutomationWorkflow:
    workflow = await session.scalar(
        select(AutomationWorkflow).where(
            AutomationWorkflow.id == workflow_id,
            AutomationWorkflow.tenant_id == context.organization_id,
        )
    )
    if workflow is None:
        raise AppError(404, "not_found", "Automation workflow not found.")
    return workflow


async def _get_run(
    session: AsyncSession, context: TenantContext, run_id: uuid.UUID
) -> AutomationRun:
    run = await session.scalar(
        select(AutomationRun).where(
            AutomationRun.id == run_id,
            AutomationRun.tenant_id == context.organization_id,
        )
    )
    if run is None:
        raise AppError(404, "not_found", "Automation run not found.")
    return run


async def _workflow_reads(
    session: AsyncSession, context: TenantContext, workflows: list[AutomationWorkflow]
) -> list[WorkflowRead]:
    if not workflows:
        return []
    workflow_ids = {workflow.id for workflow in workflows}
    integration_ids = {
        workflow.integration_id for workflow in workflows if workflow.integration_id is not None
    }
    membership_ids = {workflow.created_by_membership_id for workflow in workflows} | {
        workflow.recipient_membership_id
        for workflow in workflows
        if workflow.recipient_membership_id is not None
    }
    refs = await _membership_refs(session, context.organization_id, membership_ids)
    integration_names: dict[uuid.UUID, str] = {}
    if integration_ids:
        rows = (
            await session.execute(
                select(Integration.id, Integration.name).where(
                    Integration.tenant_id == context.organization_id,
                    Integration.id.in_(integration_ids),
                )
            )
        ).all()
        integration_names = {row[0]: row[1] for row in rows}
    run_counts = dict(
        (
            await session.execute(
                select(AutomationRun.workflow_id, func.count())
                .where(
                    AutomationRun.tenant_id == context.organization_id,
                    AutomationRun.workflow_id.in_(workflow_ids),
                )
                .group_by(AutomationRun.workflow_id)
            )
        ).all()
    )
    ranked_runs = (
        select(
            AutomationRun.workflow_id,
            AutomationRun.status,
            AutomationRun.started_at,
            func.row_number()
            .over(
                partition_by=AutomationRun.workflow_id,
                order_by=(AutomationRun.started_at.desc(), AutomationRun.id.desc()),
            )
            .label("run_rank"),
        )
        .where(
            AutomationRun.tenant_id == context.organization_id,
            AutomationRun.workflow_id.in_(workflow_ids),
        )
        .subquery()
    )
    latest_runs = {
        row[0]: (row[1], row[2])
        for row in (
            await session.execute(
                select(
                    ranked_runs.c.workflow_id,
                    ranked_runs.c.status,
                    ranked_runs.c.started_at,
                ).where(ranked_runs.c.run_rank == 1)
            )
        ).all()
    }
    reads: list[WorkflowRead] = []
    for workflow in workflows:
        template = _template_or_none(workflow.template_key)
        recipient_id = workflow.recipient_membership_id or workflow.created_by_membership_id
        last_run = latest_runs.get(workflow.id)
        reads.append(
            WorkflowRead(
                id=workflow.id,
                name=workflow.name,
                template_key=workflow.template_key,
                template_name=template.name if template else workflow.template_key,
                description=template.description if template else "Template is not available.",
                trigger_type=WorkflowTriggerType(workflow.trigger_type),
                integration_id=workflow.integration_id,
                integration_name=integration_names.get(workflow.integration_id)
                if workflow.integration_id
                else None,
                recipient=refs[recipient_id],
                recipient_is_default=workflow.recipient_membership_id is None,
                schedule_interval_minutes=workflow.schedule_interval_minutes,
                next_run_at=workflow.next_run_at,
                status=WorkflowStatus(workflow.status),
                run_count=int(run_counts.get(workflow.id, 0)),
                last_run_status=RunStatus(last_run[0]) if last_run else None,
                last_run_at=last_run[1] if last_run else None,
                created_by=refs[workflow.created_by_membership_id],
                created_at=workflow.created_at,
                updated_at=workflow.updated_at,
            )
        )
    return reads


async def _run_reads(
    session: AsyncSession, context: TenantContext, runs: list[AutomationRun]
) -> list[AutomationRunRead]:
    if not runs:
        return []
    run_ids = {run.id for run in runs}
    workflow_ids = {run.workflow_id for run in runs}
    workflow_rows = (
        await session.execute(
            select(
                AutomationWorkflow.id, AutomationWorkflow.name, AutomationWorkflow.template_key
            ).where(
                AutomationWorkflow.tenant_id == context.organization_id,
                AutomationWorkflow.id.in_(workflow_ids),
            )
        )
    ).all()
    workflows = {row[0]: (row[1], row[2]) for row in workflow_rows}
    refs = await _membership_refs(
        session,
        context.organization_id,
        {run.triggered_by_membership_id for run in runs},
    )
    step_rows = (
        await session.scalars(
            select(AutomationRunStep)
            .where(
                AutomationRunStep.tenant_id == context.organization_id,
                AutomationRunStep.run_id.in_(run_ids),
            )
            .order_by(AutomationRunStep.run_id, AutomationRunStep.step_index)
        )
    ).all()
    steps_by_run: dict[uuid.UUID, list[RunStepRead]] = {}
    for step in step_rows:
        steps_by_run.setdefault(step.run_id, []).append(
            RunStepRead(
                id=step.id,
                step_index=step.step_index,
                action=step.action,
                status=StepStatus(step.status),
                message=step.message,
                started_at=step.started_at,
                finished_at=step.finished_at,
                duration_ms=max(
                    0, int((step.finished_at - step.started_at).total_seconds() * 1000)
                ),
            )
        )
    reads: list[AutomationRunRead] = []
    for run in runs:
        workflow_name, template_key = workflows[run.workflow_id]
        reads.append(
            AutomationRunRead(
                id=run.id,
                workflow_id=run.workflow_id,
                workflow_name=workflow_name,
                template_key=template_key,
                trigger=run.trigger,
                status=RunStatus(run.status),
                attempt=run.attempt,
                retried_from_run_id=run.retried_from_run_id,
                trigger_payload=dict(run.trigger_payload),
                steps_total=run.steps_total,
                steps_succeeded=run.steps_succeeded,
                error_message=run.error_message,
                duration_ms=run.duration_ms,
                triggered_by=refs[run.triggered_by_membership_id],
                started_at=run.started_at,
                finished_at=run.finished_at,
                steps=steps_by_run.get(run.id, []),
            )
        )
    return reads


def list_templates() -> TemplateListResponse:
    return TemplateListResponse(
        items=[
            WorkflowTemplateRead(
                key=template.key,
                name=template.name,
                description=template.description,
                trigger_type=template.trigger_type,
                integration_scope_allowed=template.integration_scope_allowed,
                link_path=template.link_path,
                steps=[
                    TemplateStepRead(
                        action=step.action,
                        title_template=step.title_template,
                        body_template=step.body_template,
                    )
                    for step in template.steps
                ],
            )
            for template in TEMPLATES
        ]
    )


async def list_workflows(
    session: AsyncSession,
    context: TenantContext,
    *,
    search: str | None = None,
    status: WorkflowStatus | None = None,
    trigger_type: WorkflowTriggerType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> WorkflowListResponse:
    context.require(PermissionCode.AUTOMATION_READ)
    conditions = [AutomationWorkflow.tenant_id == context.organization_id]
    if search and search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(
            or_(
                AutomationWorkflow.name.ilike(f"%{escaped}%", escape="\\"),
                AutomationWorkflow.template_key.ilike(f"%{escaped}%", escape="\\"),
            )
        )
    if status is not None:
        conditions.append(AutomationWorkflow.status == status.value)
    if trigger_type is not None:
        conditions.append(AutomationWorkflow.trigger_type == trigger_type.value)
    total = (
        await session.scalar(
            select(func.count()).select_from(AutomationWorkflow).where(*conditions)
        )
        or 0
    )
    rows = list(
        await session.scalars(
            select(AutomationWorkflow)
            .where(*conditions)
            .order_by(AutomationWorkflow.name, AutomationWorkflow.id)
            .limit(limit)
            .offset(offset)
        )
    )
    return WorkflowListResponse(
        items=await _workflow_reads(session, context, rows),
        total=int(total),
        limit=limit,
        offset=offset,
    )


async def get_workflow(
    session: AsyncSession, context: TenantContext, workflow_id: uuid.UUID
) -> WorkflowRead:
    context.require(PermissionCode.AUTOMATION_READ)
    workflow = await _get_workflow(session, context, workflow_id)
    return (await _workflow_reads(session, context, [workflow]))[0]


async def create_workflow(
    session: AsyncSession, context: TenantContext, payload: WorkflowCreate
) -> WorkflowRead:
    context.require(PermissionCode.AUTOMATION_MANAGE)
    template = _resolve_template(payload.template_key)
    if payload.trigger_type is None:
        trigger_type = template.trigger_type
    elif payload.trigger_type is WorkflowTriggerType.SCHEDULED:
        trigger_type = WorkflowTriggerType.SCHEDULED
    elif payload.trigger_type is template.trigger_type:
        trigger_type = template.trigger_type
    else:
        raise AppError(
            422,
            "validation_error",
            "Trigger type does not match the selected template.",
        )
    if payload.integration_id is not None and not template.integration_scope_allowed:
        raise AppError(
            422,
            "validation_error",
            "This template does not accept an integration scope.",
        )
    integration_id = (
        await _require_integration(session, context, payload.integration_id)
        if payload.integration_id is not None
        else None
    )
    recipient_id = (
        await _require_recipient(session, context, payload.recipient_membership_id)
        if payload.recipient_membership_id is not None
        else None
    )
    now = datetime.now(UTC)
    schedule_interval = (
        payload.schedule_interval_minutes if trigger_type is WorkflowTriggerType.SCHEDULED else None
    )
    next_run_at = (
        now + timedelta(minutes=schedule_interval) if schedule_interval is not None else None
    )
    workflow = AutomationWorkflow(
        tenant_id=context.organization_id,
        template_key=template.key,
        name=payload.name,
        trigger_type=trigger_type.value,
        integration_id=integration_id,
        recipient_membership_id=recipient_id,
        schedule_interval_minutes=schedule_interval,
        next_run_at=next_run_at,
        status=WorkflowStatus.ACTIVE.value,
        created_by_membership_id=context.membership_id,
    )
    session.add(workflow)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A workflow with this name already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, AutomationAuditAction.WORKFLOW_CREATED),
        entity_type="automation_workflow",
        entity_id=workflow.id,
        metadata={
            "template_key": template.key,
            "trigger_type": trigger_type.value,
            "integration_id": str(integration_id) if integration_id is not None else None,
            "schedule_interval_minutes": schedule_interval,
            "status": workflow.status,
        },
    )
    result = (await _workflow_reads(session, context, [workflow]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A workflow with this name already exists.") from None
    await restore_tenant_context(session, context)
    return result


async def update_workflow(
    session: AsyncSession,
    context: TenantContext,
    workflow_id: uuid.UUID,
    payload: WorkflowUpdate,
) -> WorkflowRead:
    context.require(PermissionCode.AUTOMATION_MANAGE)
    workflow = await _get_workflow(session, context, workflow_id)
    fields = payload.model_fields_set
    template = _resolve_template(workflow.template_key)
    new_integration_id = workflow.integration_id
    if "integration_id" in fields:
        if payload.integration_id is not None and not template.integration_scope_allowed:
            raise AppError(
                422,
                "validation_error",
                "This template does not accept an integration scope.",
            )
        new_integration_id = (
            await _require_integration(session, context, payload.integration_id)
            if payload.integration_id is not None
            else None
        )
    new_recipient_id = workflow.recipient_membership_id
    if "recipient_membership_id" in fields:
        new_recipient_id = (
            await _require_recipient(session, context, payload.recipient_membership_id)
            if payload.recipient_membership_id is not None
            else None
        )
    new_schedule_interval = workflow.schedule_interval_minutes
    if "schedule_interval_minutes" in fields:
        if workflow.trigger_type != WorkflowTriggerType.SCHEDULED.value:
            raise AppError(
                422,
                "validation_error",
                "Only scheduled workflows accept a schedule interval.",
            )
        if payload.schedule_interval_minutes is None:
            raise AppError(
                422,
                "validation_error",
                "Scheduled workflows require a schedule interval.",
            )
        new_schedule_interval = payload.schedule_interval_minutes
    changes: dict[str, object] = {}
    now = datetime.now(UTC)
    if "name" in fields and payload.name is not None and payload.name != workflow.name:
        changes["name"] = payload.name
        workflow.name = payload.name
    if "status" in fields and payload.status is not None:
        new_status = payload.status.value
        if new_status != workflow.status:
            changes["status"] = new_status
            workflow.status = new_status
    if new_integration_id != workflow.integration_id:
        changes["integration_id"] = (
            str(new_integration_id) if new_integration_id is not None else None
        )
        workflow.integration_id = new_integration_id
    if new_recipient_id != workflow.recipient_membership_id:
        changes["recipient_membership_id"] = (
            str(new_recipient_id) if new_recipient_id is not None else None
        )
        workflow.recipient_membership_id = new_recipient_id
    if new_schedule_interval != workflow.schedule_interval_minutes:
        changes["schedule_interval_minutes"] = new_schedule_interval
        workflow.schedule_interval_minutes = new_schedule_interval
    schedule_recomputed = False
    if workflow.trigger_type == WorkflowTriggerType.SCHEDULED.value:
        previous_next_run = workflow.next_run_at
        if workflow.status == WorkflowStatus.ACTIVE.value:
            if (
                "status" in changes
                or "schedule_interval_minutes" in changes
                or workflow.next_run_at is None
            ) and workflow.schedule_interval_minutes is not None:
                workflow.next_run_at = now + timedelta(minutes=workflow.schedule_interval_minutes)
        else:
            workflow.next_run_at = None
        schedule_recomputed = workflow.next_run_at != previous_next_run
    if not changes and not schedule_recomputed:
        return (await _workflow_reads(session, context, [workflow]))[0]
    if schedule_recomputed and not changes:
        changes["next_run_at"] = (
            workflow.next_run_at.isoformat() if workflow.next_run_at is not None else None
        )
    workflow.updated_at = now
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, AutomationAuditAction.WORKFLOW_UPDATED),
        entity_type="automation_workflow",
        entity_id=workflow.id,
        metadata={"changed_fields": ",".join(sorted(changes)), "status": workflow.status},
    )
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A workflow with this name already exists.") from None
    result = (await _workflow_reads(session, context, [workflow]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A workflow with this name already exists.") from None
    await restore_tenant_context(session, context)
    return result


def _run_values(
    workflow: AutomationWorkflow, trigger_payload: dict[str, object], attempt: int
) -> dict[str, object]:
    return {
        "workflow_name": workflow.name,
        "integration_name": trigger_payload.get("integration_name") or "the integration",
        "sync_run_id": trigger_payload.get("sync_run_id") or "manual",
        "records_fetched": trigger_payload.get("records_fetched", 0),
        "error_message": trigger_payload.get("error_message") or "No error message was recorded.",
        "run_attempt": attempt,
        "inactive_count": 0,
    }


async def _execute_workflow(
    session: AsyncSession,
    context: TenantContext,
    workflow: AutomationWorkflow,
    *,
    trigger: str,
    trigger_payload: dict[str, object],
    attempt: int,
    retried_from_run_id: uuid.UUID | None,
) -> AutomationRun:
    template = _template_or_none(workflow.template_key)
    steps = template.steps if template is not None else ()
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    run = AutomationRun(
        tenant_id=context.organization_id,
        workflow_id=workflow.id,
        trigger=trigger,
        status=RunStatus.RUNNING.value,
        attempt=attempt,
        retried_from_run_id=retried_from_run_id,
        trigger_payload=trigger_payload,
        steps_total=len(steps),
        steps_succeeded=0,
        started_at=started_at,
        finished_at=None,
        duration_ms=0,
        triggered_by_membership_id=context.membership_id,
    )
    session.add(run)
    await session.flush()

    values = _run_values(workflow, trigger_payload, attempt)
    succeeded = 0
    error_message: str | None = None
    if template is None:
        error_message = "Workflow template is no longer available."
    else:
        for index, step in enumerate(steps):
            step_started = datetime.now(UTC)
            step_status = StepStatus.SUCCEEDED.value
            message: str | None
            try:
                if step.action is TemplateAction.NOTIFY:
                    recipient_id = (
                        workflow.recipient_membership_id or workflow.created_by_membership_id
                    )
                    title = (
                        render_template(
                            step.title_template or "Automation notification", values
                        ).strip()
                        or "Automation notification"
                    )
                    body = (
                        render_template(
                            step.body_template or "Automation workflow notification.", values
                        ).strip()
                        or "Automation workflow notification."
                    )
                    await create_notification(
                        session,
                        tenant_id=context.organization_id,
                        recipient_membership_id=recipient_id,
                        title=_clip(title, 200),
                        body=_clip(body, 2000),
                        category="automation",
                        link_path=template.link_path,
                    )
                    message = "In-app notification created."
                elif step.action is TemplateAction.COUNT_INACTIVE_INTEGRATIONS:
                    inactive_count = int(
                        await session.scalar(
                            select(func.count())
                            .select_from(Integration)
                            .where(
                                Integration.tenant_id == context.organization_id,
                                Integration.status == "inactive",
                            )
                        )
                        or 0
                    )
                    values["inactive_count"] = inactive_count
                    message = f"{inactive_count} inactive integration(s) found."
                else:
                    raise ValueError("Unsupported workflow action.")
                succeeded += 1
            except SQLAlchemyError:
                raise
            except Exception as exc:  # noqa: BLE001 - step failures are recorded on the run
                step_status = StepStatus.FAILED.value
                error_message = _clip(f"Step {index + 1} failed: {exc}", 300)
                message = _clip(f"Step failed: {exc}", 300)
            step_finished = datetime.now(UTC)
            session.add(
                AutomationRunStep(
                    tenant_id=context.organization_id,
                    run_id=run.id,
                    step_index=index,
                    action=step.action.value,
                    status=step_status,
                    message=message,
                    started_at=step_started,
                    finished_at=step_finished,
                )
            )
            if step_status == StepStatus.FAILED.value:
                for skipped_index in range(index + 1, len(steps)):
                    skipped_at = datetime.now(UTC)
                    session.add(
                        AutomationRunStep(
                            tenant_id=context.organization_id,
                            run_id=run.id,
                            step_index=skipped_index,
                            action=steps[skipped_index].action.value,
                            status=StepStatus.SKIPPED.value,
                            message="Skipped after an earlier failure.",
                            started_at=skipped_at,
                            finished_at=skipped_at,
                        )
                    )
                break

    finished_at = max(datetime.now(UTC), started_at)
    run.status = RunStatus.FAILED.value if error_message else RunStatus.COMPLETED.value
    run.steps_succeeded = succeeded
    run.error_message = error_message
    run.finished_at = finished_at
    run.duration_ms = max(0, int((time.perf_counter() - started) * 1000))
    await record_audit_event(
        session,
        context=context,
        action=cast(
            AuditAction,
            AutomationAuditAction.RUN_FAILED
            if error_message
            else AutomationAuditAction.RUN_COMPLETED,
        ),
        entity_type="automation_run",
        entity_id=run.id,
        metadata={
            "workflow_id": str(workflow.id),
            "template_key": workflow.template_key,
            "trigger": trigger,
            "status": run.status,
            "attempt": attempt,
            "steps_total": run.steps_total,
            "steps_succeeded": succeeded,
            "retried_from_run_id": (
                str(retried_from_run_id) if retried_from_run_id is not None else None
            ),
        },
    )
    await session.flush()
    return run


async def _manual_trigger_payload(
    session: AsyncSession,
    context: TenantContext,
    workflow: AutomationWorkflow,
    *,
    source_key: str = "manual",
) -> dict[str, object]:
    payload: dict[str, object] = {source_key: True}
    if workflow.integration_id is None:
        return payload
    integration = await session.scalar(
        select(Integration).where(
            Integration.id == workflow.integration_id,
            Integration.tenant_id == context.organization_id,
        )
    )
    if integration is None:
        return payload
    payload["integration_id"] = str(integration.id)
    payload["integration_name"] = integration.name
    latest = await session.scalar(
        select(IntegrationSyncRun)
        .where(
            IntegrationSyncRun.tenant_id == context.organization_id,
            IntegrationSyncRun.integration_id == integration.id,
        )
        .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc())
        .limit(1)
    )
    if latest is not None:
        payload["sync_run_id"] = str(latest.id)
        payload["sync_status"] = latest.status
        payload["records_fetched"] = latest.records_fetched
        if latest.error_message:
            payload["error_message"] = latest.error_message
    return payload


async def run_workflow_manually(
    session: AsyncSession, context: TenantContext, workflow_id: uuid.UUID
) -> AutomationRunRead:
    context.require(PermissionCode.AUTOMATION_MANAGE)
    workflow = await _get_workflow(session, context, workflow_id)
    if workflow.status != WorkflowStatus.ACTIVE.value:
        raise AppError(409, "workflow_inactive", "Activate the workflow before running it.")
    template = _template_or_none(workflow.template_key)
    if (
        workflow.trigger_type != WorkflowTriggerType.MANUAL.value
        or template is None
        or template.trigger_type is not WorkflowTriggerType.MANUAL
    ):
        raise AppError(409, "workflow_not_manual", "Only manual workflows can be started manually.")
    payload = await _manual_trigger_payload(session, context, workflow)
    run = await _execute_workflow(
        session,
        context,
        workflow,
        trigger="manual",
        trigger_payload=payload,
        attempt=1,
        retried_from_run_id=None,
    )
    result = (await _run_reads(session, context, [run]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "The automation run could not be saved.") from None
    await restore_tenant_context(session, context)
    return result


async def run_scheduled_workflow(
    session: AsyncSession, context: TenantContext, workflow_id: uuid.UUID
) -> AutomationRunRead:
    """Execute one scheduled workflow for the background worker.

    The worker builds the tenant context for the workflow creator. This function is not exposed
    through an API route; scheduled runs still require an active scheduled workflow.
    """

    workflow = await _get_workflow(session, context, workflow_id)
    if workflow.status != WorkflowStatus.ACTIVE.value:
        raise AppError(409, "workflow_inactive", "Activate the workflow before running it.")
    if workflow.trigger_type != WorkflowTriggerType.SCHEDULED.value:
        raise AppError(
            409,
            "workflow_not_scheduled",
            "Only scheduled workflows can be started by the worker.",
        )
    if _template_or_none(workflow.template_key) is None:
        raise AppError(409, "unknown_template", "Workflow template is no longer available.")
    payload = await _manual_trigger_payload(session, context, workflow, source_key="scheduled")
    run = await _execute_workflow(
        session,
        context,
        workflow,
        trigger="scheduled",
        trigger_payload=payload,
        attempt=1,
        retried_from_run_id=None,
    )
    result = (await _run_reads(session, context, [run]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "The automation run could not be saved.") from None
    await restore_tenant_context(session, context)
    return result


async def retry_run(
    session: AsyncSession, context: TenantContext, run_id: uuid.UUID
) -> AutomationRunRead:
    context.require(PermissionCode.AUTOMATION_MANAGE)
    original = await _get_run(session, context, run_id)
    if original.status != RunStatus.FAILED.value:
        raise AppError(409, "run_not_retryable", "Only failed automation runs can be retried.")
    workflow = await _get_workflow(session, context, original.workflow_id)
    if workflow.status != WorkflowStatus.ACTIVE.value:
        raise AppError(409, "workflow_inactive", "Activate the workflow before retrying its runs.")
    existing_retry = await session.scalar(
        select(AutomationRun.id).where(
            AutomationRun.tenant_id == context.organization_id,
            AutomationRun.retried_from_run_id == original.id,
        )
    )
    if existing_retry is not None:
        raise AppError(409, "run_already_retried", "This failed run has already been retried.")
    try:
        run = await _execute_workflow(
            session,
            context,
            workflow,
            trigger="retry",
            trigger_payload=dict(original.trigger_payload),
            attempt=original.attempt + 1,
            retried_from_run_id=original.id,
        )
    except IntegrityError:
        await session.rollback()
        await restore_tenant_context(session, context)
        raise AppError(
            409, "run_already_retried", "This failed run has already been retried."
        ) from None
    result = (await _run_reads(session, context, [run]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "The automation run could not be saved.") from None
    await restore_tenant_context(session, context)
    return result


async def list_runs(
    session: AsyncSession,
    context: TenantContext,
    *,
    workflow_id: uuid.UUID | None = None,
    status: RunStatus | None = None,
    limit: int = 25,
    offset: int = 0,
) -> RunListResponse:
    context.require(PermissionCode.AUTOMATION_READ)
    conditions = [AutomationRun.tenant_id == context.organization_id]
    if workflow_id is not None:
        conditions.append(AutomationRun.workflow_id == workflow_id)
    if status is not None:
        conditions.append(AutomationRun.status == status.value)
    total = (
        await session.scalar(select(func.count()).select_from(AutomationRun).where(*conditions))
        or 0
    )
    runs = list(
        await session.scalars(
            select(AutomationRun)
            .where(*conditions)
            .order_by(AutomationRun.started_at.desc(), AutomationRun.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return RunListResponse(
        items=await _run_reads(session, context, runs),
        total=int(total),
        limit=limit,
        offset=offset,
    )


async def get_run(
    session: AsyncSession, context: TenantContext, run_id: uuid.UUID
) -> AutomationRunRead:
    context.require(PermissionCode.AUTOMATION_READ)
    run = await _get_run(session, context, run_id)
    return (await _run_reads(session, context, [run]))[0]


async def trigger_sync_workflows(
    session: AsyncSession,
    context: TenantContext,
    *,
    sync_run: IntegrationSyncRun,
) -> int:
    """Run active workflows that match a committed Integration Hub sync result."""

    integration_id = sync_run.integration_id
    sync_run_id = sync_run.id
    sync_status = sync_run.status
    records_fetched = sync_run.records_fetched
    sync_error = sync_run.error_message
    trigger_type = (
        WorkflowTriggerType.INTEGRATION_SYNC_COMPLETED.value
        if sync_status == "completed"
        else WorkflowTriggerType.INTEGRATION_SYNC_FAILED.value
    )
    workflow_ids = list(
        await session.scalars(
            select(AutomationWorkflow.id)
            .where(
                AutomationWorkflow.tenant_id == context.organization_id,
                AutomationWorkflow.status == WorkflowStatus.ACTIVE.value,
                AutomationWorkflow.trigger_type == trigger_type,
                or_(
                    AutomationWorkflow.integration_id.is_(None),
                    AutomationWorkflow.integration_id == integration_id,
                ),
            )
            .order_by(AutomationWorkflow.name, AutomationWorkflow.id)
        )
    )
    if not workflow_ids:
        return 0
    integration_name = (
        await session.scalar(
            select(Integration.name).where(
                Integration.id == integration_id,
                Integration.tenant_id == context.organization_id,
            )
        )
        or "the integration"
    )
    base_payload: dict[str, object] = {
        "integration_id": str(integration_id),
        "integration_name": integration_name,
        "sync_run_id": str(sync_run_id),
        "sync_status": sync_status,
        "records_fetched": records_fetched,
    }
    if sync_error:
        base_payload["error_message"] = sync_error
    executed = 0
    for workflow_id in workflow_ids:
        try:
            workflow = await _get_workflow(session, context, workflow_id)
            await _execute_workflow(
                session,
                context,
                workflow,
                trigger="integration_sync",
                trigger_payload=dict(base_payload),
                attempt=1,
                retried_from_run_id=None,
            )
            await session.commit()
            executed += 1
        except (SQLAlchemyError, AppError):
            await session.rollback()
            logger.exception(
                "Automation workflow %s failed for sync run %s", workflow_id, sync_run_id
            )
        await restore_tenant_context(session, context)
    return executed
