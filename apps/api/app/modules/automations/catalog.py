"""Built-in workflow templates for the Automation Engine."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class WorkflowTriggerType(StrEnum):
    MANUAL = "manual"
    INTEGRATION_SYNC_COMPLETED = "integration_sync_completed"
    INTEGRATION_SYNC_FAILED = "integration_sync_failed"
    SCHEDULED = "scheduled"


class TemplateAction(StrEnum):
    NOTIFY = "notify"
    COUNT_INACTIVE_INTEGRATIONS = "count_inactive_integrations"


@dataclass(frozen=True)
class TemplateStep:
    action: TemplateAction
    title_template: str | None = None
    body_template: str | None = None


@dataclass(frozen=True)
class WorkflowTemplate:
    key: str
    name: str
    description: str
    trigger_type: WorkflowTriggerType
    steps: tuple[TemplateStep, ...]
    link_path: str | None = "/automations"

    @property
    def integration_scope_allowed(self) -> bool:
        return self.trigger_type is not WorkflowTriggerType.MANUAL


class WorkflowTemplateError(LookupError):
    """Raised when a workflow template key is not in the catalog."""


TEMPLATES: tuple[WorkflowTemplate, ...] = (
    WorkflowTemplate(
        key="sync-failure-alert",
        name="Sync failure alert",
        description=(
            "When an Integration Hub sync run fails, notify the recipient with the integration "
            "name, sync run ID and safe error message. Optionally scope it to one integration."
        ),
        trigger_type=WorkflowTriggerType.INTEGRATION_SYNC_FAILED,
        steps=(
            TemplateStep(
                action=TemplateAction.NOTIFY,
                title_template="Integration sync failed: {integration_name}",
                body_template=(
                    "Sync run {sync_run_id} for {integration_name} failed: {error_message}"
                ),
            ),
        ),
        link_path="/integrations",
    ),
    WorkflowTemplate(
        key="sync-completion-digest",
        name="Sync completion digest",
        description=(
            "When an Integration Hub sync run completes, notify the recipient with the record "
            "count and sync run ID. Optionally scope it to one integration."
        ),
        trigger_type=WorkflowTriggerType.INTEGRATION_SYNC_COMPLETED,
        steps=(
            TemplateStep(
                action=TemplateAction.NOTIFY,
                title_template="Integration sync completed: {integration_name}",
                body_template=(
                    "Sync run {sync_run_id} for {integration_name} completed with "
                    "{records_fetched} record(s)."
                ),
            ),
        ),
        link_path="/integrations",
    ),
    WorkflowTemplate(
        key="inactive-integration-review",
        name="Inactive integration review",
        description=(
            "Count inactive Integration Hub connections and notify the recipient with the count "
            "so they can review or reactivate them."
        ),
        trigger_type=WorkflowTriggerType.MANUAL,
        steps=(
            TemplateStep(action=TemplateAction.COUNT_INACTIVE_INTEGRATIONS),
            TemplateStep(
                action=TemplateAction.NOTIFY,
                title_template="Inactive integration review",
                body_template=(
                    "Automation workflow {workflow_name} found {inactive_count} inactive "
                    "integration(s) for review."
                ),
            ),
        ),
        link_path="/integrations",
    ),
    WorkflowTemplate(
        key="manual-operator-reminder",
        name="Operator reminder",
        description=(
            "Send an in-app reminder to the recipient to review Integration Hub sync results. "
            "Useful as a manual checklist step or a retry demonstration."
        ),
        trigger_type=WorkflowTriggerType.MANUAL,
        steps=(
            TemplateStep(
                action=TemplateAction.NOTIFY,
                title_template="Automation reminder: {workflow_name}",
                body_template=(
                    "Workflow {workflow_name} asks the operator to review Integration Hub "
                    "sync results (run attempt {run_attempt})."
                ),
            ),
        ),
    ),
)

_BY_KEY: dict[str, WorkflowTemplate] = {template.key: template for template in TEMPLATES}
_PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


def get_template(template_key: str) -> WorkflowTemplate:
    template = _BY_KEY.get(template_key)
    if template is None:
        raise WorkflowTemplateError("Unknown workflow template.")
    return template


def render_template(template: str, values: Mapping[str, object]) -> str:
    """Replace known ``{placeholder}`` names with run values; unknown names become empty."""

    return _PLACEHOLDER.sub(lambda match: str(values.get(match.group(1), "")), template)
