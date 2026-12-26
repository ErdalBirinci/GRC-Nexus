"""Unit tests for the Automation Engine catalog and schemas."""

import uuid

import pytest
from pydantic import ValidationError

from app.modules.automations.catalog import (
    TEMPLATES,
    TemplateAction,
    WorkflowTemplateError,
    WorkflowTriggerType,
    get_template,
    render_template,
)
from app.modules.automations.schemas import WorkflowCreate, WorkflowUpdate


def test_templates_have_unique_keys_and_valid_steps() -> None:
    keys = [template.key for template in TEMPLATES]
    assert len(keys) == len(set(keys))
    assert len(TEMPLATES) >= 4
    for template in TEMPLATES:
        assert template.name and template.description
        assert template.steps
        for step in template.steps:
            if step.action is TemplateAction.NOTIFY:
                assert step.title_template and step.body_template
        if template.trigger_type is WorkflowTriggerType.MANUAL:
            assert not template.integration_scope_allowed
        else:
            assert template.integration_scope_allowed


def test_sync_templates_cover_completed_and_failed_triggers() -> None:
    triggers = {template.trigger_type for template in TEMPLATES}
    assert WorkflowTriggerType.INTEGRATION_SYNC_COMPLETED in triggers
    assert WorkflowTriggerType.INTEGRATION_SYNC_FAILED in triggers
    assert WorkflowTriggerType.MANUAL in triggers


def test_render_template_replaces_known_placeholders_only() -> None:
    rendered = render_template(
        "Sync {sync_run_id} for {integration_name} failed: {error_message} {unknown}",
        {"sync_run_id": "run-1", "integration_name": "Synthetic", "error_message": "HTTP 503"},
    )
    assert rendered == "Sync run-1 for Synthetic failed: HTTP 503 "


def test_get_template_rejects_unknown_key() -> None:
    with pytest.raises(WorkflowTemplateError):
        get_template("not-a-template")


def test_workflow_create_and_update_validation() -> None:
    created = WorkflowCreate(template_key=" Sync-Failure-Alert ", name="  Alert owner  ")
    assert created.template_key == "sync-failure-alert"
    assert created.name == "Alert owner"
    with pytest.raises(ValidationError):
        WorkflowCreate(template_key="sync-failure-alert", name="   ")
    with pytest.raises(ValidationError):
        WorkflowUpdate()
    with pytest.raises(ValidationError):
        WorkflowUpdate(status=None)
    update = WorkflowUpdate(integration_id=None)
    assert update.integration_id is None
    assert update.model_fields_set == {"integration_id"}
    parsed = WorkflowUpdate(
        integration_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        recipient_membership_id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
    )
    assert parsed.recipient_membership_id == uuid.UUID("00000000-0000-0000-0000-000000000002")


def test_scheduled_workflow_schema_validation() -> None:
    created = WorkflowCreate(
        template_key="manual-operator-reminder",
        name="Scheduled reminder",
        trigger_type=WorkflowTriggerType.SCHEDULED,
        schedule_interval_minutes=60,
    )
    assert created.trigger_type is WorkflowTriggerType.SCHEDULED
    assert created.schedule_interval_minutes == 60

    with pytest.raises(ValidationError, match="require a schedule interval"):
        WorkflowCreate(
            template_key="manual-operator-reminder",
            name="Missing interval",
            trigger_type=WorkflowTriggerType.SCHEDULED,
        )
    with pytest.raises(ValidationError, match="requires the scheduled trigger"):
        WorkflowCreate(
            template_key="manual-operator-reminder",
            name="Unexpected interval",
            schedule_interval_minutes=30,
        )
    with pytest.raises(ValidationError):
        WorkflowCreate(
            template_key="manual-operator-reminder",
            name="Too short",
            trigger_type=WorkflowTriggerType.SCHEDULED,
            schedule_interval_minutes=4,
        )
    assert WorkflowUpdate(schedule_interval_minutes=30).schedule_interval_minutes == 30
