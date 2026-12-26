import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { stubAutomationsApi } from "../test/mockAutomationsApi";
import { renderApp } from "../test/renderApp";

describe("AutomationPage", () => {
  it("shows workflow templates, workflows and runs, then logs a manual run", async () => {
    const { fetchMock } = stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    expect(await screen.findByRole("heading", { name: "Automation Engine" })).toBeInTheDocument();
    expect(screen.getByText("Automation Engine", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const navLink = within(sidebar).getByRole("link", { name: "Automation" });
    expect(navLink).toHaveAttribute("href", "/automations");
    expect(navLink).toHaveAttribute("aria-current", "page");

    const templatesTable = await screen.findByRole("region", {
      name: "Workflow templates table",
    });
    expect(within(templatesTable).getByText("Sync failure alert")).toBeInTheDocument();
    expect(within(templatesTable).getByText("Inactive integration review")).toBeInTheDocument();
    expect(within(templatesTable).getByText("Sync completed")).toBeInTheDocument();

    const workflowsTable = await screen.findByRole("region", {
      name: "Automation workflows table",
    });
    expect(within(workflowsTable).getByText("Synthetic sync failure alert")).toBeInTheDocument();
    expect(
      within(workflowsTable).getByText("Synthetic inactive integration review"),
    ).toBeInTheDocument();
    expect(within(workflowsTable).getByText("Synthetic Entra ID directory")).toBeInTheDocument();

    const runsTable = await screen.findByRole("region", { name: "Automation runs table" });
    expect(within(runsTable).getByText("Synthetic sync failure alert")).toBeInTheDocument();
    expect(within(runsTable).getByText("Integration sync")).toBeInTheDocument();
    expect(within(runsTable).getByText("Failed")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Run now: Synthetic inactive integration review" }),
    );
    expect(await screen.findByText(/Manual run completed/)).toBeInTheDocument();
    const detail = await screen.findByRole("region", { name: "Workflow run detail" });
    expect(
      within(detail).getByRole("heading", {
        name: "Run detail: Synthetic inactive integration review (attempt 1)",
      }),
    ).toBeInTheDocument();
    const steps = within(detail).getByRole("table", { name: "Run steps table" });
    expect(within(steps).getByText("0 inactive integration(s) found.")).toBeInTheDocument();
    expect(within(steps).getByText("In-app notification created.")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes(
            "/api/v1/automations/workflows/f1f1f1f1-f1f1-41f1-81f1-000000000002/runs?",
          ) && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
  });

  it("creates a workflow from a template with integration scope and recipient", async () => {
    const { fetchMock } = stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    await screen.findByRole("region", { name: "Workflow templates table" });
    await user.click(screen.getByRole("button", { name: "Use template Sync completion digest" }));
    const form = await screen.findByRole("form", { name: "Create workflow" });
    expect(within(form).getByLabelText("Workflow template")).toHaveValue("sync-completion-digest");
    const nameInput = within(form).getByLabelText("Workflow name");
    await user.clear(nameInput);
    await user.type(nameInput, "Synthetic completion watcher");
    await user.selectOptions(
      within(form).getByLabelText("Integration scope"),
      "d1d1d1d1-d1d1-41d1-81d1-000000000001",
    );
    await user.selectOptions(
      within(form).getByLabelText("Notification recipient"),
      "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
    );
    await user.click(within(form).getByRole("button", { name: "Create workflow" }));

    expect(
      await screen.findByText("Workflow created: Synthetic completion watcher"),
    ).toBeInTheDocument();
    const workflowsTable = await screen.findByRole("region", {
      name: "Automation workflows table",
    });
    expect(
      await within(workflowsTable).findByText("Synthetic completion watcher"),
    ).toBeInTheDocument();
    expect(within(workflowsTable).getByText("Morgan Member")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/automations/workflows?") &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body).toEqual({
        template_key: "sync-completion-digest",
        name: "Synthetic completion watcher",
        integration_id: "d1d1d1d1-d1d1-41d1-81d1-000000000001",
        recipient_membership_id: "bbbbbbbb-bbbb-4bbb-8bbb-000000000002",
      });
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
  });

  it("opens a failed run and retries it as a new logged attempt", async () => {
    const { fetchMock } = stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    await screen.findByRole("region", { name: "Automation runs table" });
    await user.click(
      screen.getByRole("button", {
        name: "Open run Synthetic sync failure alert attempt 1",
      }),
    );
    const detail = await screen.findByRole("region", { name: "Workflow run detail" });
    expect(within(detail).getByText("Run failed")).toBeInTheDocument();
    expect(
      within(detail).getByText("Step 1 failed: Synthetic notification failure"),
    ).toBeInTheDocument();
    const failedSteps = within(detail).getByRole("table", { name: "Run steps table" });
    expect(within(failedSteps).getByText("Failed")).toBeInTheDocument();

    await user.click(within(detail).getByRole("button", { name: "Retry failed run" }));
    expect(await screen.findByText("Retry attempt 2 finished: completed.")).toBeInTheDocument();
    const retriedDetail = await screen.findByRole("region", { name: "Workflow run detail" });
    expect(
      within(retriedDetail).getByRole("heading", {
        name: "Run detail: Synthetic sync failure alert (attempt 2)",
      }),
    ).toBeInTheDocument();
    expect(
      within(retriedDetail).queryByRole("button", { name: "Retry failed run" }),
    ).not.toBeInTheDocument();
    const steps = within(retriedDetail).getByRole("table", { name: "Run steps table" });
    expect(within(steps).getByText("In-app notification created.")).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes(
            "/api/v1/automations/runs/a1a1a1a1-a1a1-41a1-81a1-000000000001/retry?",
          ) && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const headers = new Headers(call?.[1]?.headers);
      expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    });
  });

  it("creates a scheduled workflow and shows its interval and next run", async () => {
    const { fetchMock } = stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    await screen.findByRole("region", { name: "Workflow templates table" });
    await user.click(screen.getByRole("button", { name: "Add workflow" }));
    const form = await screen.findByRole("form", { name: "Create workflow" });
    await user.selectOptions(within(form).getByLabelText("Trigger type"), "scheduled");
    await user.type(within(form).getByLabelText("Schedule interval (minutes)"), "60");
    await user.click(within(form).getByRole("button", { name: "Create workflow" }));

    expect(await screen.findByText("Workflow created: Sync failure alert")).toBeInTheDocument();
    const table = await screen.findByRole("region", { name: "Automation workflows table" });
    expect(within(table).getByText("Scheduled")).toBeInTheDocument();
    expect(within(table).getByText(/Every 60 min/)).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/api/v1/automations/workflows?") &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
      expect(body.trigger_type).toBe("scheduled");
      expect(body.schedule_interval_minutes).toBe(60);
    });
  });

  it("requires a valid schedule interval for scheduled workflows", async () => {
    const { fetchMock } = stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    await screen.findByRole("region", { name: "Workflow templates table" });
    await user.click(screen.getByRole("button", { name: "Add workflow" }));
    const form = await screen.findByRole("form", { name: "Create workflow" });
    await user.selectOptions(within(form).getByLabelText("Trigger type"), "scheduled");
    await user.clear(within(form).getByLabelText("Schedule interval (minutes)"));
    await user.type(within(form).getByLabelText("Schedule interval (minutes)"), "4");
    await user.click(within(form).getByRole("button", { name: "Create workflow" }));

    expect(
      await screen.findByText(
        "Scheduled workflows need a whole-number interval between 5 and 10080 minutes.",
      ),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).includes("/api/v1/automations/workflows?") &&
          (init?.method ?? "GET") === "POST",
      ),
    ).toBe(false);
  });

  it("shows background jobs and filters them by status", async () => {
    stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    const table = await screen.findByRole("region", { name: "Background jobs table" });
    expect(within(table).getByText("Integration sync")).toBeInTheDocument();
    expect(within(table).getByText("Queued")).toBeInTheDocument();
    expect(within(table).getByText(/workflow_inactive/)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Job status filter"), "failed");
    await waitFor(() => {
      const filtered = screen.getByRole("region", { name: "Background jobs table" });
      expect(within(filtered).queryByText("Integration sync")).not.toBeInTheDocument();
      expect(within(filtered).getByText("Automation workflow")).toBeInTheDocument();
    });
  });

  it("replaces the default workflow name when the template changes", async () => {
    stubAutomationsApi();
    const { user } = renderApp(["/automations"]);

    await screen.findByRole("region", { name: "Workflow templates table" });
    await user.click(screen.getByRole("button", { name: "Add workflow" }));
    const form = await screen.findByRole("form", { name: "Create workflow" });
    const templateSelect = within(form).getByLabelText("Workflow template");
    const nameInput = within(form).getByLabelText("Workflow name");
    expect(templateSelect).toHaveValue("sync-failure-alert");
    expect(nameInput).toHaveValue("Sync failure alert");

    await user.selectOptions(templateSelect, "sync-completion-digest");
    expect(nameInput).toHaveValue("Sync completion digest");

    await user.clear(nameInput);
    await user.type(nameInput, "Custom digest");
    await user.selectOptions(templateSelect, "sync-failure-alert");
    expect(nameInput).toHaveValue("Custom digest");
  });

  it("hides management actions for read-only permissions", async () => {
    stubAutomationsApi({ permissions: ["automation.read"] });
    const { user } = renderApp(["/automations"]);

    await screen.findByRole("region", { name: "Automation workflows table" });
    expect(screen.queryByRole("button", { name: "Add workflow" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Use template Sync failure alert" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Run now: Synthetic sync failure alert" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Run now: Synthetic inactive integration review" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Deactivate workflow Synthetic sync failure alert" }),
    ).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", {
        name: "Open run Synthetic sync failure alert attempt 1",
      }),
    );
    const detail = await screen.findByRole("region", { name: "Workflow run detail" });
    expect(within(detail).getByText("Run failed")).toBeInTheDocument();
    expect(
      within(detail).queryByRole("button", { name: "Retry failed run" }),
    ).not.toBeInTheDocument();
  });
});
