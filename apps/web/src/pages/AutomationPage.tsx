import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import { fetchMemberships } from "../api/administration";
import {
  createAutomationWorkflow,
  fetchAutomationRuns,
  fetchAutomationTemplates,
  fetchAutomationWorkflows,
  fetchBackgroundJobs,
  retryAutomationRun,
  runAutomationWorkflow,
  updateAutomationWorkflow,
  type AutomationRun,
  type AutomationWorkflow,
  type JobStatus,
  type JobType,
  type RunStatus,
  type WorkflowStatus,
  type WorkflowTemplate,
  type WorkflowTriggerType,
} from "../api/automations";
import { fetchIntegrations } from "../api/integrations";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

interface WorkflowFormState {
  template_key: string;
  name: string;
  trigger_mode: "template" | "scheduled";
  schedule_interval_minutes: string;
  integration_id: string;
  recipient_membership_id: string;
}

function emptyForm(templateKey = ""): WorkflowFormState {
  return {
    template_key: templateKey,
    name: "",
    trigger_mode: "template",
    schedule_interval_minutes: "",
    integration_id: "",
    recipient_membership_id: "",
  };
}

function triggerLabel(trigger: WorkflowTriggerType): string {
  if (trigger === "integration_sync_completed") {
    return "Sync completed";
  }
  if (trigger === "integration_sync_failed") {
    return "Sync failed";
  }
  if (trigger === "scheduled") {
    return "Scheduled";
  }
  return "Manual";
}

function jobTypeLabel(jobType: JobType): string {
  return jobType === "integration_sync" ? "Integration sync" : "Automation workflow";
}

function actionLabel(action: string): string {
  if (action === "count_inactive_integrations") {
    return "Count inactive integrations";
  }
  if (action === "notify") {
    return "Notify recipient";
  }
  return action.replaceAll("_", " ");
}

function formatDateTime(value: string | null): string {
  if (!value) {
    return "Never";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    parsed,
  );
}

function statusTone(status: string): "success" | "warning" | "info" | "neutral" {
  if (status === "completed" || status === "active") {
    return "success";
  }
  if (status === "failed") {
    return "warning";
  }
  if (status === "running") {
    return "info";
  }
  return "neutral";
}

function statusLabel(status: string): string {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function AutomationPage() {
  const queryClient = useQueryClient();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState<WorkflowFormState>(emptyForm);
  const [formError, setFormError] = useState<string | null>(null);
  const [runWorkflowFilter, setRunWorkflowFilter] = useState("");
  const [runStatusFilter, setRunStatusFilter] = useState<RunStatus | "">("");
  const [jobStatusFilter, setJobStatusFilter] = useState<JobStatus | "">("");
  const [jobTypeFilter, setJobTypeFilter] = useState<JobType | "">("");
  const [selectedRun, setSelectedRun] = useState<AutomationRun | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const permissionsReady = access.permissionsQuery.isSuccess;
  const canRead = permissionsReady && access.can("automation.read");
  const canManage = permissionsReady && access.can("automation.manage");

  const templatesQuery = useQuery({
    queryKey: ["automations", "templates", access.organizationId, access.identity],
    queryFn: () => fetchAutomationTemplates(access.organizationId),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const workflowsQuery = useQuery({
    queryKey: ["automations", "workflows", access.organizationId, access.identity],
    queryFn: () => fetchAutomationWorkflows(access.organizationId, { limit: 50, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const runsQuery = useQuery({
    queryKey: [
      "automations",
      "runs",
      access.organizationId,
      access.identity,
      runWorkflowFilter,
      runStatusFilter,
    ],
    queryFn: () =>
      fetchAutomationRuns(access.organizationId, {
        workflow_id: runWorkflowFilter,
        status: runStatusFilter,
        limit: 25,
        offset: 0,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const jobsQuery = useQuery({
    queryKey: [
      "automations",
      "jobs",
      access.organizationId,
      access.identity,
      jobStatusFilter,
      jobTypeFilter,
    ],
    queryFn: () =>
      fetchBackgroundJobs(access.organizationId, {
        status: jobStatusFilter,
        job_type: jobTypeFilter,
        limit: 25,
        offset: 0,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const integrationsQuery = useQuery({
    queryKey: ["automations", "integrations", access.organizationId, access.identity],
    queryFn: () => fetchIntegrations(access.organizationId, { limit: 100, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead && canManage),
    retry: false,
  });

  const membershipsQuery = useQuery({
    queryKey: ["automations", "memberships", access.organizationId, access.identity],
    queryFn: () => fetchMemberships(access.organizationId),
    enabled: Boolean(access.organizationId && canRead && canManage),
    retry: false,
  });

  const templates = templatesQuery.data ?? [];
  const workflows = workflowsQuery.data?.items ?? [];
  const runs = runsQuery.data?.items ?? [];
  const jobs = jobsQuery.data?.items ?? [];
  const integrations = integrationsQuery.data?.items ?? [];
  const activeMembers = (membershipsQuery.data ?? []).filter(
    (membership) => membership.status === "active",
  );
  const selectedTemplate = templates.find((template) => template.key === form.template_key) ?? null;

  const saveMutation = useMutation({
    mutationFn: (state: WorkflowFormState) =>
      createAutomationWorkflow(
        access.organizationId,
        {
          template_key: state.template_key,
          name: state.name.trim(),
          ...(state.trigger_mode === "scheduled"
            ? {
                trigger_type: "scheduled" as const,
                schedule_interval_minutes: Number(state.schedule_interval_minutes),
              }
            : {}),
          integration_id: state.integration_id || null,
          recipient_membership_id: state.recipient_membership_id || null,
        },
        access.csrfToken,
      ),
    onSuccess: async (workflow) => {
      setFormOpen(false);
      setForm(emptyForm());
      setFormError(null);
      setActionMessage(`Workflow created: ${workflow.name}`);
      await queryClient.invalidateQueries({ queryKey: ["automations"] });
    },
  });

  const statusMutation = useMutation({
    mutationFn: (input: { workflow: AutomationWorkflow; status: WorkflowStatus }) =>
      updateAutomationWorkflow(
        access.organizationId,
        input.workflow.id,
        { status: input.status },
        access.csrfToken,
      ),
    onSuccess: async (workflow) => {
      setActionMessage(
        `${workflow.name} is now ${workflow.status === "active" ? "active" : "inactive"}.`,
      );
      await queryClient.invalidateQueries({ queryKey: ["automations"] });
    },
  });

  const runMutation = useMutation({
    mutationFn: (workflow: AutomationWorkflow) =>
      runAutomationWorkflow(access.organizationId, workflow.id, access.csrfToken),
    onSuccess: async (run) => {
      setSelectedRun(run);
      setActionMessage(`Manual run ${run.status}: ${run.workflow_name} (attempt ${run.attempt}).`);
      await queryClient.invalidateQueries({ queryKey: ["automations"] });
    },
  });

  const retryMutation = useMutation({
    mutationFn: (run: AutomationRun) =>
      retryAutomationRun(access.organizationId, run.id, access.csrfToken),
    onSuccess: async (run) => {
      setSelectedRun(run);
      setActionMessage(`Retry attempt ${run.attempt} finished: ${run.status}.`);
      await queryClient.invalidateQueries({ queryKey: ["automations"] });
    },
  });

  function resetActionState() {
    setActionMessage(null);
    saveMutation.reset();
    statusMutation.reset();
    runMutation.reset();
    retryMutation.reset();
  }

  function openForm(templateKey: string) {
    resetActionState();
    const template = templates.find((item) => item.key === templateKey);
    setForm({ ...emptyForm(templateKey), name: template ? template.name : "" });
    setFormError(null);
    setFormOpen(true);
  }

  function submitForm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    resetActionState();
    if (form.trigger_mode === "scheduled") {
      const minutes = Number(form.schedule_interval_minutes);
      if (
        !form.schedule_interval_minutes.trim() ||
        !Number.isInteger(minutes) ||
        minutes < 5 ||
        minutes > 10080
      ) {
        setFormError(
          "Scheduled workflows need a whole-number interval between 5 and 10080 minutes.",
        );
        return;
      }
    }
    setFormError(null);
    saveMutation.mutate(form);
  }

  function openRun(run: AutomationRun) {
    resetActionState();
    setSelectedRun(run);
  }

  const mutationError =
    saveMutation.error ?? statusMutation.error ?? runMutation.error ?? retryMutation.error;

  return (
    <section className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">Operations</p>
          <h1>Automation Engine</h1>
          <p className="page-description">
            Create workflows from built-in templates, run them manually, schedule them, and review
            every logged run. Integration Hub sync results trigger matching active workflows
            automatically.
          </p>
        </div>
        <span className="meta-chip">Templates, manual and scheduled runs</span>
      </header>

      <Alert tone="info" title="What is real in this build" className="mt-6">
        Workflow runs execute real in-app actions: they create notifications for the configured
        recipient and count inactive integrations. Failed runs keep their step log and can be
        retried as a new attempt. Scheduled workflows and scheduled integration syncs are queued for
        the operator worker (<code>python -m app.worker</code>); no external service is called by
        the Automation Engine, and other event triggers are not implemented yet.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="automation-organization">Organization</label>
            <select
              id="automation-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setRunWorkflowFilter("");
                setRunStatusFilter("");
                setSelectedRun(null);
                setFormOpen(false);
                setForm(emptyForm());
                resetActionState();
              }}
            >
              {access.organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {access.organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          {canManage ? (
            <Button
              onClick={() => openForm(templates[0]?.key ?? "")}
              disabled={templates.length === 0}
            >
              Add workflow
            </Button>
          ) : null}
        </div>
      </Card>

      {access.organizationsQuery.isError ? (
        <ApiErrorAlert
          title="Organization context could not be loaded"
          error={access.organizationsQuery.error}
        />
      ) : access.organizationsQuery.isSuccess && !access.organizationId ? (
        <Alert tone="info" title="No organization available">
          Your account has no organization membership yet.
        </Alert>
      ) : access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Automation permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : !permissionsReady ? (
        <Alert tone="info" title="Checking permissions">
          Loading your organization permissions.
        </Alert>
      ) : !canRead ? (
        <Alert tone="danger" title="Read access required">
          You need the automation.read permission to view workflows and runs.
        </Alert>
      ) : (
        <>
          {actionMessage ? (
            <Alert tone="info" title="Automation activity" className="mt-6">
              {actionMessage}
            </Alert>
          ) : null}
          {mutationError ? (
            <div className="mt-6">
              <ApiErrorAlert title="Automation action failed" error={mutationError} />
            </div>
          ) : null}

          <Card className="mt-6">
            <div className="card-body">
              <div className="section-heading">
                <h2>Workflow templates</h2>
                <span className="meta-chip">{templates.length} templates</span>
              </div>
              <p className="page-description">
                Templates define the trigger and the ordered steps. A workflow is a named copy with
                its own status, optional integration scope and notification recipient.
              </p>
              {templatesQuery.isLoading ? (
                <p>Loading templates…</p>
              ) : templatesQuery.error ? (
                <ApiErrorAlert
                  title="Could not load workflow templates"
                  error={templatesQuery.error}
                />
              ) : (
                <div className="table-scroll" role="region" aria-label="Workflow templates table">
                  <table aria-label="Workflow templates table">
                    <thead>
                      <tr>
                        <th scope="col">Template</th>
                        <th scope="col">Trigger</th>
                        <th scope="col">Steps</th>
                        <th scope="col">Description</th>
                        {canManage ? <th scope="col">Action</th> : null}
                      </tr>
                    </thead>
                    <tbody>
                      {templates.map((template: WorkflowTemplate) => (
                        <tr key={template.key}>
                          <td>
                            <strong>{template.name}</strong>
                            <div className="meta-text">{template.key}</div>
                          </td>
                          <td>
                            <StatusBadge tone="info">
                              {triggerLabel(template.trigger_type)}
                            </StatusBadge>
                            <div className="meta-text">
                              {template.integration_scope_allowed
                                ? "Optional integration scope"
                                : "No integration scope"}
                            </div>
                          </td>
                          <td>
                            {template.steps
                              .map((step, index) => `${index + 1}. ${actionLabel(step.action)}`)
                              .join(" → ")}
                          </td>
                          <td>{template.description}</td>
                          {canManage ? (
                            <td>
                              <Button
                                variant="secondary"
                                onClick={() => openForm(template.key)}
                                aria-label={`Use template ${template.name}`}
                              >
                                Use template
                              </Button>
                            </td>
                          ) : null}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>

          {canManage && formOpen ? (
            <Card className="mt-6">
              <div className="card-body">
                <div className="section-heading">
                  <h2>Create workflow from template</h2>
                  <Button
                    variant="secondary"
                    onClick={() => {
                      resetActionState();
                      setFormOpen(false);
                    }}
                  >
                    Close
                  </Button>
                </div>
                <form aria-label="Create workflow" onSubmit={submitForm}>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-template`}>Workflow template</label>
                      <select
                        id={`${fieldId}-template`}
                        className="select"
                        value={form.template_key}
                        onChange={(event) => {
                          const templateKey = event.target.value;
                          const template = templates.find((item) => item.key === templateKey);
                          setForm((current) => {
                            const previous = templates.find(
                              (item) => item.key === current.template_key,
                            );
                            const shouldReplaceName =
                              !current.name.trim() || current.name === previous?.name;
                            return {
                              ...current,
                              template_key: templateKey,
                              name: shouldReplaceName ? (template?.name ?? "") : current.name,
                              integration_id: template?.integration_scope_allowed
                                ? current.integration_id
                                : "",
                            };
                          });
                        }}
                        required
                      >
                        <option value="">Select a template</option>
                        {templates.map((template) => (
                          <option key={template.key} value={template.key}>
                            {template.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-name`}>Workflow name</label>
                      <input
                        id={`${fieldId}-name`}
                        className="input"
                        maxLength={150}
                        value={form.name}
                        onChange={(event) =>
                          setForm((current) => ({ ...current, name: event.target.value }))
                        }
                        required
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-trigger-mode`}>Trigger type</label>
                      <select
                        id={`${fieldId}-trigger-mode`}
                        className="select"
                        value={form.trigger_mode}
                        onChange={(event) =>
                          setForm((current) => ({
                            ...current,
                            trigger_mode: event.target.value as "template" | "scheduled",
                          }))
                        }
                      >
                        <option value="template">
                          Template default
                          {selectedTemplate
                            ? ` (${triggerLabel(selectedTemplate.trigger_type)})`
                            : ""}
                        </option>
                        <option value="scheduled">Scheduled</option>
                      </select>
                    </div>
                    {form.trigger_mode === "scheduled" ? (
                      <div className="field">
                        <label htmlFor={`${fieldId}-schedule-interval`}>
                          Schedule interval (minutes)
                        </label>
                        <input
                          id={`${fieldId}-schedule-interval`}
                          className="input"
                          type="number"
                          step={1}
                          required
                          value={form.schedule_interval_minutes}
                          onChange={(event) =>
                            setForm((current) => ({
                              ...current,
                              schedule_interval_minutes: event.target.value,
                            }))
                          }
                        />
                        <p className="meta-text">
                          The operator worker queues this workflow at this interval. Runs keep the
                          template steps and the recipient above.
                        </p>
                      </div>
                    ) : null}
                    {selectedTemplate?.integration_scope_allowed ? (
                      <div className="field">
                        <label htmlFor={`${fieldId}-integration`}>Integration scope</label>
                        <select
                          id={`${fieldId}-integration`}
                          className="select"
                          value={form.integration_id}
                          onChange={(event) =>
                            setForm((current) => ({
                              ...current,
                              integration_id: event.target.value,
                            }))
                          }
                        >
                          <option value="">Any integration</option>
                          {integrations.map((integration) => (
                            <option key={integration.id} value={integration.id}>
                              {integration.name} (
                              {integration.simulated ? "simulation" : "live REST"})
                            </option>
                          ))}
                        </select>
                      </div>
                    ) : null}
                    <div className="field">
                      <label htmlFor={`${fieldId}-recipient`}>Notification recipient</label>
                      <select
                        id={`${fieldId}-recipient`}
                        className="select"
                        value={form.recipient_membership_id}
                        onChange={(event) =>
                          setForm((current) => ({
                            ...current,
                            recipient_membership_id: event.target.value,
                          }))
                        }
                      >
                        <option value="">Default: workflow creator</option>
                        {activeMembers.map((membership) => (
                          <option key={membership.id} value={membership.id}>
                            {membership.display_name} ({membership.email})
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  {selectedTemplate ? (
                    <p className="meta-text">
                      Trigger:{" "}
                      {form.trigger_mode === "scheduled"
                        ? "Scheduled"
                        : triggerLabel(selectedTemplate.trigger_type)}
                      . Steps:{" "}
                      {selectedTemplate.steps.map((step) => actionLabel(step.action)).join(", ")}.
                    </p>
                  ) : null}
                  {formError ? (
                    <Alert tone="danger" title="Workflow could not be saved">
                      <p>{formError}</p>
                    </Alert>
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={saveMutation.isPending}>
                      {saveMutation.isPending ? "Creating workflow…" : "Create workflow"}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setFormOpen(false);
                        setForm(emptyForm());
                        setFormError(null);
                        saveMutation.reset();
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              </div>
            </Card>
          ) : null}

          <Card className="mt-6">
            <div className="card-body">
              <div className="section-heading">
                <h2>Workflows</h2>
                <span className="meta-chip">{workflowsQuery.data?.total ?? workflows.length}</span>
              </div>
              {workflowsQuery.isLoading ? (
                <p>Loading workflows…</p>
              ) : workflowsQuery.error ? (
                <ApiErrorAlert title="Could not load workflows" error={workflowsQuery.error} />
              ) : workflows.length === 0 ? (
                <p>No workflows yet. Use a template to create one.</p>
              ) : (
                <div className="table-scroll" role="region" aria-label="Automation workflows table">
                  <table aria-label="Automation workflows table">
                    <thead>
                      <tr>
                        <th scope="col">Workflow</th>
                        <th scope="col">Trigger</th>
                        <th scope="col">Integration scope</th>
                        <th scope="col">Recipient</th>
                        <th scope="col">Status</th>
                        <th scope="col">Runs</th>
                        <th scope="col">Last run</th>
                        {canManage ? <th scope="col">Actions</th> : null}
                      </tr>
                    </thead>
                    <tbody>
                      {workflows.map((workflow) => (
                        <tr key={workflow.id}>
                          <td>
                            <strong>{workflow.name}</strong>
                            <div className="meta-text">{workflow.template_name}</div>
                          </td>
                          <td>
                            {triggerLabel(workflow.trigger_type)}
                            {workflow.schedule_interval_minutes !== null ? (
                              <div className="meta-text">
                                Every {workflow.schedule_interval_minutes} min
                                {workflow.next_run_at
                                  ? ` · next ${formatDateTime(workflow.next_run_at)}`
                                  : ""}
                              </div>
                            ) : null}
                          </td>
                          <td>
                            {workflow.integration_name ??
                              (workflow.trigger_type === "manual"
                                ? "Not applicable"
                                : "Any integration")}
                          </td>
                          <td>
                            {workflow.recipient.display_name}
                            {workflow.recipient_is_default ? (
                              <div className="meta-text">Default: creator</div>
                            ) : null}
                          </td>
                          <td>
                            <StatusBadge tone={statusTone(workflow.status)}>
                              {statusLabel(workflow.status)}
                            </StatusBadge>
                          </td>
                          <td>{workflow.run_count}</td>
                          <td>
                            {workflow.last_run_status ? (
                              <>
                                <StatusBadge tone={statusTone(workflow.last_run_status)}>
                                  {statusLabel(workflow.last_run_status)}
                                </StatusBadge>{" "}
                                <span className="meta-text">
                                  {formatDateTime(workflow.last_run_at)}
                                </span>
                              </>
                            ) : (
                              "Never"
                            )}
                          </td>
                          {canManage ? (
                            <td>
                              <div className="button-row">
                                {workflow.trigger_type === "manual" ? (
                                  <Button
                                    variant="secondary"
                                    onClick={() => {
                                      resetActionState();
                                      runMutation.mutate(workflow);
                                    }}
                                    disabled={workflow.status !== "active" || runMutation.isPending}
                                    aria-label={`Run now: ${workflow.name}`}
                                  >
                                    Run now
                                  </Button>
                                ) : null}
                                <Button
                                  variant="secondary"
                                  onClick={() => {
                                    resetActionState();
                                    statusMutation.mutate({
                                      workflow,
                                      status: workflow.status === "active" ? "inactive" : "active",
                                    });
                                  }}
                                  disabled={statusMutation.isPending}
                                  aria-label={`${
                                    workflow.status === "active" ? "Deactivate" : "Activate"
                                  } workflow ${workflow.name}`}
                                >
                                  {workflow.status === "active" ? "Deactivate" : "Activate"}
                                </Button>
                              </div>
                            </td>
                          ) : null}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>

          <Card className="mt-6">
            <div className="card-body">
              <div className="section-heading">
                <h2>Runs and retries</h2>
                <span className="meta-chip">{runsQuery.data?.total ?? runs.length}</span>
              </div>
              <div className="filter-row">
                <div className="field">
                  <label htmlFor="automation-run-workflow-filter">Run workflow filter</label>
                  <select
                    id="automation-run-workflow-filter"
                    className="select"
                    value={runWorkflowFilter}
                    onChange={(event) => setRunWorkflowFilter(event.target.value)}
                  >
                    <option value="">All workflows</option>
                    {workflows.map((workflow) => (
                      <option key={workflow.id} value={workflow.id}>
                        {workflow.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="automation-run-status-filter">Run status filter</label>
                  <select
                    id="automation-run-status-filter"
                    className="select"
                    value={runStatusFilter}
                    onChange={(event) => setRunStatusFilter(event.target.value as RunStatus | "")}
                  >
                    <option value="">All statuses</option>
                    <option value="completed">Completed</option>
                    <option value="failed">Failed</option>
                  </select>
                </div>
              </div>
              {runsQuery.isLoading ? (
                <p>Loading runs…</p>
              ) : runsQuery.error ? (
                <ApiErrorAlert title="Could not load runs" error={runsQuery.error} />
              ) : runs.length === 0 ? (
                <p>No automation runs yet. Run a workflow to create the first logged run.</p>
              ) : (
                <div className="table-scroll" role="region" aria-label="Automation runs table">
                  <table aria-label="Automation runs table">
                    <thead>
                      <tr>
                        <th scope="col">Workflow</th>
                        <th scope="col">Trigger</th>
                        <th scope="col">Status</th>
                        <th scope="col">Attempt</th>
                        <th scope="col">Steps</th>
                        <th scope="col">Duration</th>
                        <th scope="col">Started</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {runs.map((run) => (
                        <tr key={run.id}>
                          <td>
                            <strong>{run.workflow_name}</strong>
                            <div className="meta-text">{run.template_key}</div>
                          </td>
                          <td>
                            <StatusBadge tone="info">
                              {statusLabel(run.trigger.replaceAll("_", " "))}
                            </StatusBadge>
                          </td>
                          <td>
                            <StatusBadge tone={statusTone(run.status)}>
                              {statusLabel(run.status)}
                            </StatusBadge>
                          </td>
                          <td>{run.attempt}</td>
                          <td>
                            {run.steps_succeeded}/{run.steps_total}
                          </td>
                          <td>{run.duration_ms} ms</td>
                          <td>{formatDateTime(run.started_at)}</td>
                          <td>
                            <Button
                              variant="secondary"
                              onClick={() => openRun(run)}
                              aria-label={`Open run ${run.workflow_name} attempt ${run.attempt}`}
                            >
                              Open run
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>

          <Card className="mt-6">
            <div className="card-body">
              <div className="section-heading">
                <h2>Background jobs</h2>
                <span className="meta-chip">{jobsQuery.data?.total ?? jobs.length}</span>
              </div>
              <p className="page-description">
                Scheduled integration syncs and workflow runs wait in the durable job queue. An
                operator worker processes queued jobs. This table shows safe job metadata only.
              </p>
              <div className="filter-row">
                <div className="field">
                  <label htmlFor="automation-job-status-filter">Job status filter</label>
                  <select
                    id="automation-job-status-filter"
                    className="select"
                    value={jobStatusFilter}
                    onChange={(event) => setJobStatusFilter(event.target.value as JobStatus | "")}
                  >
                    <option value="">All statuses</option>
                    <option value="queued">Queued</option>
                    <option value="running">Running</option>
                    <option value="completed">Completed</option>
                    <option value="failed">Failed</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="automation-job-type-filter">Job type filter</label>
                  <select
                    id="automation-job-type-filter"
                    className="select"
                    value={jobTypeFilter}
                    onChange={(event) => setJobTypeFilter(event.target.value as JobType | "")}
                  >
                    <option value="">All job types</option>
                    <option value="integration_sync">Integration sync</option>
                    <option value="automation_workflow">Automation workflow</option>
                  </select>
                </div>
                <Button variant="secondary" onClick={() => void jobsQuery.refetch()}>
                  Refresh jobs
                </Button>
              </div>
              {jobsQuery.isLoading ? (
                <p>Loading background jobs…</p>
              ) : jobsQuery.error ? (
                <ApiErrorAlert title="Could not load background jobs" error={jobsQuery.error} />
              ) : jobs.length === 0 ? (
                <p className="empty-state">No background jobs match these filters.</p>
              ) : (
                <div className="table-scroll" role="region" aria-label="Background jobs table">
                  <table aria-label="Background jobs table">
                    <thead>
                      <tr>
                        <th scope="col">Job type</th>
                        <th scope="col">Status</th>
                        <th scope="col">Attempts</th>
                        <th scope="col">Available</th>
                        <th scope="col">Last error</th>
                        <th scope="col">Created</th>
                      </tr>
                    </thead>
                    <tbody>
                      {jobs.map((job) => (
                        <tr key={job.id}>
                          <td>{jobTypeLabel(job.job_type)}</td>
                          <td>
                            <StatusBadge tone={statusTone(job.status)}>
                              {statusLabel(job.status)}
                            </StatusBadge>
                          </td>
                          <td>
                            {job.attempts}/{job.max_attempts}
                          </td>
                          <td>{formatDateTime(job.available_at)}</td>
                          <td>{job.last_error ?? "None"}</td>
                          <td>{formatDateTime(job.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>

          {selectedRun ? (
            <Card className="mt-6">
              <div className="card-body" role="region" aria-label="Workflow run detail">
                <div className="section-heading">
                  <h2>
                    Run detail: {selectedRun.workflow_name} (attempt {selectedRun.attempt})
                  </h2>
                  <StatusBadge tone={statusTone(selectedRun.status)}>
                    {statusLabel(selectedRun.status)}
                  </StatusBadge>
                </div>
                <p className="meta-text">
                  Trigger: {selectedRun.trigger.replaceAll("_", " ")} · Steps:{" "}
                  {selectedRun.steps_succeeded}/{selectedRun.steps_total} succeeded · Duration:{" "}
                  {selectedRun.duration_ms} ms · Started: {formatDateTime(selectedRun.started_at)}
                  {selectedRun.retried_from_run_id
                    ? ` · Retried from run ${selectedRun.retried_from_run_id}`
                    : ""}
                </p>
                {selectedRun.error_message ? (
                  <Alert tone="danger" title="Run failed">
                    {selectedRun.error_message}
                  </Alert>
                ) : null}
                {selectedRun.status === "failed" && canManage ? (
                  <div className="button-row mt-4">
                    <Button
                      onClick={() => {
                        resetActionState();
                        retryMutation.mutate(selectedRun);
                      }}
                      disabled={retryMutation.isPending}
                      aria-label="Retry failed run"
                    >
                      {retryMutation.isPending ? "Retrying…" : "Retry failed run"}
                    </Button>
                  </div>
                ) : null}
                <div className="table-scroll mt-4">
                  <table aria-label="Run steps table">
                    <thead>
                      <tr>
                        <th scope="col">#</th>
                        <th scope="col">Action</th>
                        <th scope="col">Status</th>
                        <th scope="col">Message</th>
                        <th scope="col">Duration</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedRun.steps.map((step) => (
                        <tr key={step.id}>
                          <td>{step.step_index + 1}</td>
                          <td>{actionLabel(step.action)}</td>
                          <td>
                            <StatusBadge tone={statusTone(step.status)}>
                              {statusLabel(step.status)}
                            </StatusBadge>
                          </td>
                          <td>{step.message ?? "No message"}</td>
                          <td>{step.duration_ms} ms</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </Card>
          ) : null}
        </>
      )}
    </section>
  );
}
