import { vi } from "vitest";

import type {
  AutomationRun,
  AutomationWorkflow,
  BackgroundJob,
  RunStatus,
  WorkflowTemplate,
} from "../api/automations";
import type { Integration } from "../api/integrations";
import type { OrganizationListItem } from "../api/organizations";
import { testOrganizationId } from "./mockAdminApi";
import { jsonResponse } from "./mockApi";

const organization: OrganizationListItem = {
  id: testOrganizationId,
  name: "Synthetic Acme",
  slug: "synthetic-acme",
  status: "active",
  timezone: "UTC",
  default_locale: "en",
  created_at: "2026-01-01T09:00:00Z",
  updated_at: "2026-01-02T09:00:00Z",
  membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
};

const adminRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000001",
  display_name: "Avery Admin",
  email: "admin@synthetic-acme.test",
};

const memberRef = {
  id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
  display_name: "Morgan Member",
  email: "member@synthetic-acme.test",
};

const INTEGRATION_ID = "d1d1d1d1-d1d1-41d1-81d1-000000000001";
const WORKFLOW_FAILURE_ID = "f1f1f1f1-f1f1-41f1-81f1-000000000001";
const WORKFLOW_MANUAL_ID = "f1f1f1f1-f1f1-41f1-81f1-000000000002";
const RUN_FAILED_ID = "a1a1a1a1-a1a1-41a1-81a1-000000000001";

const integrations: Integration[] = [
  {
    id: INTEGRATION_ID,
    connector_key: "entra-id",
    connector_name: "Microsoft Entra ID",
    category: "identity",
    implementation: "simulated",
    simulated: true,
    name: "Synthetic Entra ID directory",
    description: "Demonstration Entra ID connection. No external service is contacted.",
    status: "active",
    config: { instance_url: "https://synthetic-acme.example.test" },
    has_credentials: false,
    configured_credential_fields: [],
    last_test_status: "simulated",
    last_test_at: "2026-12-20T09:00:00Z",
    last_test_message: "Demonstration record: simulation only, no external service was contacted.",
    last_sync_status: "completed",
    last_sync_at: "2026-12-20T09:05:00Z",
    sync_interval_minutes: null,
    next_sync_at: null,
    oauth_authorized: false,
    oauth_authorized_at: null,
    sync_count: 1,
    created_by: adminRef,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
  },
];

const templates: WorkflowTemplate[] = [
  {
    key: "sync-failure-alert",
    name: "Sync failure alert",
    description: "Notify the recipient when an Integration Hub sync run fails.",
    trigger_type: "integration_sync_failed",
    integration_scope_allowed: true,
    link_path: "/integrations",
    steps: [
      {
        action: "notify",
        title_template: "Integration sync failed: {integration_name}",
        body_template: "Sync run {sync_run_id} for {integration_name} failed: {error_message}",
      },
    ],
  },
  {
    key: "sync-completion-digest",
    name: "Sync completion digest",
    description: "Notify the recipient when an Integration Hub sync run completes.",
    trigger_type: "integration_sync_completed",
    integration_scope_allowed: true,
    link_path: "/integrations",
    steps: [
      {
        action: "notify",
        title_template: "Integration sync completed: {integration_name}",
        body_template: "Sync run {sync_run_id} completed with {records_fetched} record(s).",
      },
    ],
  },
  {
    key: "inactive-integration-review",
    name: "Inactive integration review",
    description: "Count inactive Integration Hub connections and notify the recipient.",
    trigger_type: "manual",
    integration_scope_allowed: false,
    link_path: "/integrations",
    steps: [
      { action: "count_inactive_integrations", title_template: null, body_template: null },
      {
        action: "notify",
        title_template: "Inactive integration review",
        body_template: "Found {inactive_count} inactive integration(s).",
      },
    ],
  },
  {
    key: "manual-operator-reminder",
    name: "Operator reminder",
    description: "Send an in-app reminder to the recipient to review sync results.",
    trigger_type: "manual",
    integration_scope_allowed: false,
    link_path: "/automations",
    steps: [
      {
        action: "notify",
        title_template: "Automation reminder: {workflow_name}",
        body_template: "Review Integration Hub sync results.",
      },
    ],
  },
];

function templateFor(key: string): WorkflowTemplate {
  return templates.find((template) => template.key === key) ?? templates[0]!;
}

function seededWorkflows(): AutomationWorkflow[] {
  return [
    {
      id: WORKFLOW_FAILURE_ID,
      name: "Synthetic sync failure alert",
      template_key: "sync-failure-alert",
      template_name: "Sync failure alert",
      description: templateFor("sync-failure-alert").description,
      trigger_type: "integration_sync_failed",
      integration_id: INTEGRATION_ID,
      integration_name: "Synthetic Entra ID directory",
      recipient: adminRef,
      recipient_is_default: true,
      schedule_interval_minutes: null,
      next_run_at: null,
      status: "active",
      run_count: 1,
      last_run_status: "failed",
      last_run_at: "2026-12-21T09:00:00Z",
      created_by: adminRef,
      created_at: "2026-12-20T09:00:00Z",
      updated_at: "2026-12-20T09:00:00Z",
    },
    {
      id: WORKFLOW_MANUAL_ID,
      name: "Synthetic inactive integration review",
      template_key: "inactive-integration-review",
      template_name: "Inactive integration review",
      description: templateFor("inactive-integration-review").description,
      trigger_type: "manual",
      integration_id: null,
      integration_name: null,
      recipient: adminRef,
      recipient_is_default: true,
      schedule_interval_minutes: null,
      next_run_at: null,
      status: "active",
      run_count: 1,
      last_run_status: "completed",
      last_run_at: "2026-12-21T08:00:00Z",
      created_by: adminRef,
      created_at: "2026-12-20T09:00:00Z",
      updated_at: "2026-12-20T09:00:00Z",
    },
  ];
}

function seededRuns(): AutomationRun[] {
  return [
    {
      id: RUN_FAILED_ID,
      workflow_id: WORKFLOW_FAILURE_ID,
      workflow_name: "Synthetic sync failure alert",
      template_key: "sync-failure-alert",
      trigger: "integration_sync",
      status: "failed",
      attempt: 1,
      retried_from_run_id: null,
      trigger_payload: {
        integration_name: "Synthetic Entra ID directory",
        sync_run_id: "e1e1e1e1-e1e1-41e1-81e1-000000000001",
        sync_status: "failed",
        records_fetched: 0,
        error_message: "Synthetic provider unavailable.",
      },
      steps_total: 1,
      steps_succeeded: 0,
      error_message: "Step 1 failed: Synthetic notification failure",
      duration_ms: 12,
      triggered_by: adminRef,
      started_at: "2026-12-21T09:00:00Z",
      finished_at: "2026-12-21T09:00:00Z",
      steps: [
        {
          id: "b1b1b1b1-b1b1-41b1-81b1-000000000001",
          step_index: 0,
          action: "notify",
          status: "failed",
          message: "Step failed: Synthetic notification failure",
          started_at: "2026-12-21T09:00:00Z",
          finished_at: "2026-12-21T09:00:00Z",
          duration_ms: 3,
        },
      ],
    },
    {
      id: "a1a1a1a1-a1a1-41a1-81a1-000000000002",
      workflow_id: WORKFLOW_MANUAL_ID,
      workflow_name: "Synthetic inactive integration review",
      template_key: "inactive-integration-review",
      trigger: "manual",
      status: "completed",
      attempt: 1,
      retried_from_run_id: null,
      trigger_payload: { manual: true },
      steps_total: 2,
      steps_succeeded: 2,
      error_message: null,
      duration_ms: 18,
      triggered_by: adminRef,
      started_at: "2026-12-21T08:00:00Z",
      finished_at: "2026-12-21T08:00:00Z",
      steps: [
        {
          id: "b1b1b1b1-b1b1-41b1-81b1-000000000002",
          step_index: 0,
          action: "count_inactive_integrations",
          status: "succeeded",
          message: "0 inactive integration(s) found.",
          started_at: "2026-12-21T08:00:00Z",
          finished_at: "2026-12-21T08:00:00Z",
          duration_ms: 4,
        },
        {
          id: "b1b1b1b1-b1b1-41b1-81b1-000000000003",
          step_index: 1,
          action: "notify",
          status: "succeeded",
          message: "In-app notification created.",
          started_at: "2026-12-21T08:00:00Z",
          finished_at: "2026-12-21T08:00:00Z",
          duration_ms: 5,
        },
      ],
    },
  ];
}

function seededJobs(): BackgroundJob[] {
  return [
    {
      id: "c1c1c1c1-c1c1-41c1-81c1-000000000001",
      job_type: "integration_sync",
      status: "queued",
      attempts: 0,
      max_attempts: 5,
      available_at: "2026-12-26T10:15:00Z",
      locked_at: null,
      last_error: null,
      finished_at: null,
      created_at: "2026-12-26T10:00:00Z",
      updated_at: "2026-12-26T10:00:00Z",
    },
    {
      id: "c1c1c1c1-c1c1-41c1-81c1-000000000002",
      job_type: "automation_workflow",
      status: "failed",
      attempts: 5,
      max_attempts: 5,
      available_at: "2026-12-26T09:30:00Z",
      locked_at: null,
      last_error: "workflow_inactive: Activate the workflow first.",
      finished_at: "2026-12-26T09:30:00Z",
      created_at: "2026-12-26T09:00:00Z",
      updated_at: "2026-12-26T09:30:00Z",
    },
  ];
}

export interface AutomationsApiOptions {
  permissions?: string[];
}

export function stubAutomationsApi(options: AutomationsApiOptions = {}) {
  const permissions = options.permissions ?? ["automation.read", "automation.manage"];
  const workflows = seededWorkflows();
  const runs = seededRuns();
  const jobs = seededJobs();
  let newIdCounter = 100;

  function nextId(prefix: string) {
    newIdCounter += 1;
    return `${prefix}9999999-9999-4999-8999-${String(newIdCounter).padStart(12, "0")}`;
  }

  function completedRun(workflow: AutomationWorkflow, run: AutomationRun): AutomationRun {
    const now = "2026-12-26T10:00:00Z";
    const template = templateFor(workflow.template_key);
    const steps = template.steps.map((step, index) => ({
      id: nextId("b"),
      step_index: index,
      action: step.action,
      status: "succeeded" as const,
      message:
        step.action === "count_inactive_integrations"
          ? "0 inactive integration(s) found."
          : "In-app notification created.",
      started_at: now,
      finished_at: now,
      duration_ms: 4,
    }));
    workflow.run_count += 1;
    workflow.last_run_status = "completed";
    workflow.last_run_at = now;
    return {
      ...run,
      status: "completed",
      steps_total: steps.length,
      steps_succeeded: steps.length,
      error_message: null,
      finished_at: now,
      steps,
    };
  }

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const method = (init?.method ?? "GET").toUpperCase();
    const bodyText = typeof init?.body === "string" ? init.body : "";
    const base = `/api/v1/organizations/${testOrganizationId}`;

    if (path === "/api/v1/auth/session" && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          user: {
            id: "cccccccc-cccc-4ccc-8ccc-000000000001",
            subject: "dev-acme-admin",
            email: "admin@synthetic-acme.test",
            display_name: "Avery Admin",
          },
          csrf_token: "csrf-test-token",
          created_at: "2026-01-01T09:00:00Z",
          last_seen_at: "2026-01-01T10:00:00Z",
          expires_at: "2026-01-01T18:00:00Z",
        }),
      );
    }
    if (path === "/api/v1/organizations" && method === "GET") {
      return Promise.resolve(jsonResponse({ items: [organization] }));
    }
    if (path === `${base}/permissions/me` && method === "GET") {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }
    if (path === `${base}/memberships` && method === "GET") {
      return Promise.resolve(
        jsonResponse({
          items: [
            {
              id: adminRef.id,
              user_id: "cccccccc-cccc-4ccc-8ccc-000000000001",
              email: adminRef.email,
              display_name: adminRef.display_name,
              user_status: "active",
              status: "active",
              joined_at: "2026-01-01T09:00:00Z",
              roles: [],
            },
            {
              id: memberRef.id,
              user_id: "cccccccc-cccc-4ccc-8ccc-000000000002",
              email: memberRef.email,
              display_name: memberRef.display_name,
              user_status: "active",
              status: "active",
              joined_at: "2026-01-01T09:00:00Z",
              roles: [],
            },
          ],
        }),
      );
    }
    if (path === "/api/v1/integrations" && method === "GET") {
      return Promise.resolve(
        jsonResponse({ items: integrations, total: integrations.length, limit: 100, offset: 0 }),
      );
    }
    if (path === "/api/v1/automations/templates" && method === "GET") {
      return Promise.resolve(jsonResponse({ items: templates }));
    }
    if (path === "/api/v1/automations/workflows" && method === "GET") {
      const search = (url.searchParams.get("search") ?? "").toLowerCase();
      const status = url.searchParams.get("status") ?? "";
      const triggerType = url.searchParams.get("trigger_type") ?? "";
      const items = workflows.filter(
        (workflow) =>
          (!search ||
            workflow.name.toLowerCase().includes(search) ||
            workflow.template_key.toLowerCase().includes(search)) &&
          (!status || workflow.status === status) &&
          (!triggerType || workflow.trigger_type === triggerType),
      );
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 50, offset: 0 }));
    }
    if (path === "/api/v1/automations/workflows" && method === "POST") {
      const body = JSON.parse(bodyText) as {
        template_key: string;
        name: string;
        trigger_type?: string | null;
        schedule_interval_minutes?: number | null;
        integration_id?: string | null;
        recipient_membership_id?: string | null;
      };
      const template = templates.find((item) => item.key === body.template_key);
      if (!template) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "unknown_template",
                message: "Unknown workflow template.",
                request_id: "r",
              },
            },
            { status: 422 },
          ),
        );
      }
      if (workflows.some((workflow) => workflow.name === body.name)) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "conflict",
                message: "A workflow with this name already exists.",
                request_id: "r",
              },
            },
            { status: 409 },
          ),
        );
      }
      if (template.trigger_type === "manual" && body.integration_id) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "validation_error",
                message: "Manual workflows do not accept an integration scope.",
                request_id: "r",
              },
            },
            { status: 422 },
          ),
        );
      }
      if (body.trigger_type === "scheduled") {
        const interval = body.schedule_interval_minutes;
        if (
          typeof interval !== "number" ||
          !Number.isInteger(interval) ||
          interval < 5 ||
          interval > 10080
        ) {
          return Promise.resolve(
            jsonResponse(
              {
                error: {
                  code: "validation_error",
                  message: "Scheduled workflows require an interval between 5 and 10080 minutes.",
                  request_id: "r",
                },
              },
              { status: 422 },
            ),
          );
        }
      } else if (
        body.schedule_interval_minutes !== undefined &&
        body.schedule_interval_minutes !== null
      ) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "validation_error",
                message: "Schedule interval requires the scheduled trigger type.",
                request_id: "r",
              },
            },
            { status: 422 },
          ),
        );
      }
      const integration = body.integration_id
        ? integrations.find((item) => item.id === body.integration_id)
        : null;
      if (body.integration_id && !integration) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "validation_error",
                message: "The selected integration was not found.",
                request_id: "r",
              },
            },
            { status: 422 },
          ),
        );
      }
      const recipient =
        body.recipient_membership_id === memberRef.id
          ? memberRef
          : body.recipient_membership_id === adminRef.id
            ? adminRef
            : null;
      if (body.recipient_membership_id && !recipient) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "validation_error",
                message: "Recipient must be an active member.",
                request_id: "r",
              },
            },
            { status: 422 },
          ),
        );
      }
      const now = "2026-12-26T10:00:00Z";
      const triggerType = body.trigger_type === "scheduled" ? "scheduled" : template.trigger_type;
      const created: AutomationWorkflow = {
        id: nextId("f"),
        name: body.name,
        template_key: template.key,
        template_name: template.name,
        description: template.description,
        trigger_type: triggerType,
        integration_id: integration ? integration.id : null,
        integration_name: integration ? integration.name : null,
        recipient: recipient ?? adminRef,
        recipient_is_default: !body.recipient_membership_id,
        schedule_interval_minutes:
          triggerType === "scheduled" ? (body.schedule_interval_minutes ?? null) : null,
        next_run_at:
          triggerType === "scheduled" && body.schedule_interval_minutes
            ? new Date(
                new Date(now).getTime() + body.schedule_interval_minutes * 60_000,
              ).toISOString()
            : null,
        status: "active",
        run_count: 0,
        last_run_status: null,
        last_run_at: null,
        created_by: adminRef,
        created_at: now,
        updated_at: now,
      };
      workflows.unshift(created);
      return Promise.resolve(jsonResponse(created, { status: 201 }));
    }
    const workflowMatch = path.match(/^\/api\/v1\/automations\/workflows\/([^/]+)$/);
    if (workflowMatch && method === "PATCH") {
      const target = workflows.find((item) => item.id === workflowMatch[1]);
      if (!target) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "not_found",
                message: "Automation workflow not found.",
                request_id: "r",
              },
            },
            { status: 404 },
          ),
        );
      }
      const body = JSON.parse(bodyText) as { name?: string; status?: "active" | "inactive" };
      if (body.name !== undefined) target.name = body.name;
      if (body.status !== undefined) target.status = body.status;
      return Promise.resolve(jsonResponse(target));
    }
    const workflowRunMatch = path.match(/^\/api\/v1\/automations\/workflows\/([^/]+)\/runs$/);
    if (workflowRunMatch && method === "POST") {
      const workflow = workflows.find((item) => item.id === workflowRunMatch[1]);
      if (!workflow) {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "not_found",
                message: "Automation workflow not found.",
                request_id: "r",
              },
            },
            { status: 404 },
          ),
        );
      }
      if (workflow.status !== "active") {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "workflow_inactive",
                message: "Activate the workflow before running it.",
                request_id: "r",
              },
            },
            { status: 409 },
          ),
        );
      }
      const runId = nextId("a");
      const run = completedRun(workflow, {
        id: runId,
        workflow_id: workflow.id,
        workflow_name: workflow.name,
        template_key: workflow.template_key,
        trigger: "manual",
        status: "completed",
        attempt: 1,
        retried_from_run_id: null,
        trigger_payload: { manual: true },
        steps_total: 0,
        steps_succeeded: 0,
        error_message: null,
        duration_ms: 20,
        triggered_by: adminRef,
        started_at: "2026-12-26T10:00:00Z",
        finished_at: null,
        steps: [],
      });
      runs.unshift(run);
      return Promise.resolve(jsonResponse(run, { status: 201 }));
    }
    if (path === "/api/v1/automations/runs" && method === "GET") {
      const workflowId = url.searchParams.get("workflow_id") ?? "";
      const status = (url.searchParams.get("status") ?? "") as RunStatus | "";
      const items = runs.filter(
        (run) =>
          (!workflowId || run.workflow_id === workflowId) && (!status || run.status === status),
      );
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 25, offset: 0 }));
    }
    const runRetryMatch = path.match(/^\/api\/v1\/automations\/runs\/([^/]+)\/retry$/);
    if (runRetryMatch && method === "POST") {
      const original = runs.find((item) => item.id === runRetryMatch[1]);
      if (!original) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Automation run not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      if (original.status !== "failed") {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "run_not_retryable",
                message: "Only failed automation runs can be retried.",
                request_id: "r",
              },
            },
            { status: 409 },
          ),
        );
      }
      const workflow = workflows.find((item) => item.id === original.workflow_id);
      if (!workflow || workflow.status !== "active") {
        return Promise.resolve(
          jsonResponse(
            {
              error: {
                code: "workflow_inactive",
                message: "Activate the workflow before retrying its runs.",
                request_id: "r",
              },
            },
            { status: 409 },
          ),
        );
      }
      const retry = completedRun(workflow, {
        ...original,
        id: nextId("a"),
        trigger: "retry",
        attempt: original.attempt + 1,
        retried_from_run_id: original.id,
        started_at: "2026-12-26T10:05:00Z",
      });
      runs.unshift(retry);
      return Promise.resolve(jsonResponse(retry, { status: 201 }));
    }
    if (path === "/api/v1/jobs" && method === "GET") {
      const status = url.searchParams.get("status") ?? "";
      const jobType = url.searchParams.get("job_type") ?? "";
      const items = jobs.filter(
        (job) => (!status || job.status === status) && (!jobType || job.job_type === jobType),
      );
      return Promise.resolve(jsonResponse({ items, total: items.length, limit: 50, offset: 0 }));
    }
    const runMatch = path.match(/^\/api\/v1\/automations\/runs\/([^/]+)$/);
    if (runMatch && method === "GET") {
      const run = runs.find((item) => item.id === runMatch[1]);
      if (!run) {
        return Promise.resolve(
          jsonResponse(
            { error: { code: "not_found", message: "Automation run not found.", request_id: "r" } },
            { status: 404 },
          ),
        );
      }
      return Promise.resolve(jsonResponse(run));
    }
    return Promise.resolve(
      jsonResponse(
        { error: { code: "not_found", message: "Not found.", request_id: "r" } },
        { status: 404 },
      ),
    );
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock };
}
