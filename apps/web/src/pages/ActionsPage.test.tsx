import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { auditTestIds, stubAuditApi } from "../test/mockAuditsApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function actionCardFor(title: string): HTMLElement {
  const heading = screen.getByRole("heading", { name: title });
  const card = heading.closest(".card");
  if (!(card instanceof HTMLElement)) {
    throw new Error(`Card not found for ${title}`);
  }
  return card;
}

describe("ActionsPage", () => {
  it("shows due states, filters, updates progress, comments and evidence", async () => {
    const { fetchMock } = stubAuditApi();
    const { user } = renderApp(["/actions"]);

    expect(await screen.findByRole("heading", { name: "Action center" })).toBeInTheDocument();
    expect(screen.getByText("Actions", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const actionsLink = within(sidebar).getByRole("link", { name: "Actions" });
    expect(actionsLink).toHaveAttribute("href", "/actions");
    expect(actionsLink).toHaveAttribute("aria-current", "page");

    expect(
      await screen.findByRole("heading", { name: "Configure synthetic backup failure alert" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Review synthetic access rights" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Complete synthetic tabletop exercise" }),
    ).toBeInTheDocument();

    const overdueCard = actionCardFor("Review synthetic access rights");
    expect(within(overdueCard).getAllByText("Overdue").length).toBeGreaterThan(0);
    const completedCard = actionCardFor("Complete synthetic tabletop exercise");
    expect(within(completedCard).getByText("Closed")).toBeInTheDocument();
    expect(
      within(completedCard).getByText("Completed or cancelled actions are read-only."),
    ).toBeInTheDocument();

    // Client-side due-date filter.
    await user.click(screen.getByRole("button", { name: "Overdue (1)" }));
    expect(
      screen.queryByRole("heading", { name: "Configure synthetic backup failure alert" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Review synthetic access rights" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "All (5)" }));

    // Update progress and status as an audit manager.
    const card = actionCardFor("Configure synthetic backup failure alert");
    // Actions without closure data do not show an empty closure approval section.
    expect(
      within(card).queryByRole("heading", { name: "Closure approval" }),
    ).not.toBeInTheDocument();
    const updateForm = within(card).getByRole("form", { name: "Update action" });
    await user.selectOptions(within(updateForm).getByLabelText("Status"), "in_progress");
    const progressInput = within(updateForm).getByLabelText("Progress percent");
    await user.clear(progressInput);
    await user.type(progressInput, "50");
    await user.click(within(updateForm).getByRole("button", { name: "Update action" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/actions/${auditTestIds.actionMemberId}`) &&
          init?.method === "PATCH",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        status: "in_progress",
        progress_percent: 50,
        priority: "high",
        due_date: "2027-03-15",
        owner_membership_id: auditTestIds.memberId,
      });
    });
    const updatedCard = actionCardFor("Configure synthetic backup failure alert");
    expect(await within(updatedCard).findByText(/Progress: 50%/)).toBeInTheDocument();

    // Add a progress comment.
    const commentForm = within(updatedCard).getByRole("form", { name: "Add comment" });
    await user.type(
      within(commentForm).getByLabelText("Add comment"),
      "Synthetic alert rule tested.",
    );
    await user.click(within(commentForm).getByRole("button", { name: "Add comment" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/actions/${auditTestIds.actionMemberId}/comments`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        comment: "Synthetic alert rule tested.",
      });
    });
    expect(await screen.findByText("Synthetic alert rule tested.")).toBeInTheDocument();

    // Attach and unlink evidence.
    const attachForm = within(actionCardFor("Configure synthetic backup failure alert")).getByRole(
      "form",
      { name: "Attach evidence" },
    );
    await user.selectOptions(
      within(attachForm).getByLabelText("Attach evidence"),
      auditTestIds.evidenceOneId,
    );
    await user.click(within(attachForm).getByRole("button", { name: "Attach evidence" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/actions/${auditTestIds.actionMemberId}/evidence`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        evidence_id: auditTestIds.evidenceOneId,
      });
    });
    const linkedTitle = "Synthetic access review sample";
    expect(await screen.findAllByText(linkedTitle)).not.toHaveLength(0);
    await user.click(screen.getByRole("button", { name: `Unlink ${linkedTitle}` }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/actions/${auditTestIds.actionMemberId}/evidence/${auditTestIds.evidenceOneId}`,
          ) && init?.method === "DELETE",
      );
      expect(call).toBeDefined();
    });

    // Submit for closure: pending approval forces 100% progress and locks edits.
    const completingCard = actionCardFor("Configure synthetic backup failure alert");
    const completingForm = within(completingCard).getByRole("form", { name: "Update action" });
    const statusSelect = within(completingForm).getByLabelText("Status");
    expect(
      within(statusSelect).queryByRole("option", { name: "Completed" }),
    ).not.toBeInTheDocument();
    await user.selectOptions(statusSelect, "pending_approval");
    expect(within(completingForm).getByLabelText("Progress percent")).toHaveValue(100);
    await user.click(within(completingForm).getByRole("button", { name: "Update action" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/actions/${auditTestIds.actionMemberId}`) &&
          init?.method === "PATCH" &&
          JSON.parse(String(init?.body)).status === "pending_approval",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        status: "pending_approval",
        progress_percent: 100,
      });
    });
    const pendingCard = actionCardFor("Configure synthetic backup failure alert");
    expect(await within(pendingCard).findByText(/Progress: 100%/)).toBeInTheDocument();
    expect(within(pendingCard).getByText("Pending approval")).toBeInTheDocument();
    expect(
      within(pendingCard).getByText(
        "You submitted this action for closure. Another approver must decide.",
      ),
    ).toBeInTheDocument();
    expect(
      within(pendingCard).queryByRole("form", { name: "Update action" }),
    ).not.toBeInTheDocument();

    // Create a manual action.
    const createForm = screen.getByRole("form", { name: "Create action" });
    await user.type(within(createForm).getByLabelText("Action code (optional)"), "act-0100");
    await user.type(within(createForm).getByLabelText("Title"), "Synthetic manual action");
    await user.type(
      within(createForm).getByLabelText("Description"),
      "Synthetic manual corrective action.",
    );
    await user.selectOptions(within(createForm).getByLabelText("Owner"), auditTestIds.memberId);
    await user.selectOptions(within(createForm).getByLabelText("Priority"), "high");
    await user.type(within(createForm).getByLabelText("Due date"), "2027-06-30");
    await user.click(within(createForm).getByRole("button", { name: "Create action" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) => String(input).endsWith("/actions") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        action_code: "act-0100",
        title: "Synthetic manual action",
        description: "Synthetic manual corrective action.",
        owner_membership_id: auditTestIds.memberId,
        priority: "high",
        due_date: "2027-06-30",
      });
    });
    expect(
      await screen.findByRole("heading", { name: "Synthetic manual action" }),
    ).toBeInTheDocument();
  });

  it("approves and rejects action closures with the action.approve permission", async () => {
    const { fetchMock } = stubAuditApi();
    const { user } = renderApp(["/actions"]);

    await screen.findByRole("heading", { name: "Action center" });

    // Approve the pending closure submitted by the member.
    await screen.findByRole("heading", { name: "Update synthetic supplier register" });
    const approveCard = actionCardFor("Update synthetic supplier register");
    const approveForm = within(approveCard).getByRole("form", { name: "Closure approval" });
    await user.click(within(approveForm).getByRole("button", { name: "Approve closure" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/actions/${auditTestIds.actionPendingApproveId}/closure-approval`,
          ) && init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ decision: "approved", note: null });
    });
    const approvedCard = actionCardFor("Update synthetic supplier register");
    expect(
      await within(approvedCard).findByText(/Closure approved by Avery Admin/),
    ).toBeInTheDocument();
    expect(within(approvedCard).getByText("Completed")).toBeInTheDocument();
    expect(within(approvedCard).getByText("Closed")).toBeInTheDocument();
    expect(
      within(approvedCard).queryByRole("form", { name: "Update action" }),
    ).not.toBeInTheDocument();

    // Rejecting needs a note; the action returns to in progress.
    const rejectCard = actionCardFor("Archive synthetic vendor reviews");
    const rejectForm = within(rejectCard).getByRole("form", { name: "Closure approval" });
    expect(within(rejectForm).getByRole("button", { name: "Reject closure" })).toBeDisabled();
    await user.type(
      within(rejectForm).getByLabelText("Closure note"),
      "Synthetic evidence is incomplete.",
    );
    await user.click(within(rejectForm).getByRole("button", { name: "Reject closure" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/actions/${auditTestIds.actionPendingRejectId}/closure-approval`,
          ) && init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        decision: "rejected",
        note: "Synthetic evidence is incomplete.",
      });
    });
    const rejectedCard = actionCardFor("Archive synthetic vendor reviews");
    expect(
      await within(rejectedCard).findByText(
        /Closure rejected by Avery Admin.*Synthetic evidence is incomplete\./,
      ),
    ).toBeInTheDocument();
    expect(within(rejectedCard).getAllByText("In progress").length).toBeGreaterThan(0);

    // Resubmitting after a rejection asks another approver to decide.
    const resubmitForm = within(rejectedCard).getByRole("form", { name: "Update action" });
    await user.selectOptions(within(resubmitForm).getByLabelText("Status"), "pending_approval");
    await user.click(within(resubmitForm).getByRole("button", { name: "Update action" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/actions/${auditTestIds.actionPendingRejectId}`) &&
          init?.method === "PATCH" &&
          JSON.parse(String(init?.body)).status === "pending_approval",
      );
      expect(call).toBeDefined();
    });
    const resubmittedCard = actionCardFor("Archive synthetic vendor reviews");
    expect(
      await within(resubmittedCard).findByText(
        "You submitted this action for closure. Another approver must decide.",
      ),
    ).toBeInTheDocument();
    expect(
      within(resubmittedCard).queryByRole("form", { name: "Closure approval" }),
    ).not.toBeInTheDocument();
  });

  it("lets action owners update their own actions and shows API errors", async () => {
    stubAuditApi({
      permissions: ["organization.read", "user.read", "action.read", "action.manage"],
      membershipId: auditTestIds.memberId,
      actionUpdateError: {
        status: 409,
        code: "conflict",
        message: "The action status transition is not allowed.",
        requestId: "req-action-conflict",
      },
    });
    const { user } = renderApp(["/actions"]);

    await screen.findByRole("heading", { name: "Configure synthetic backup failure alert" });
    expect(screen.getByText(/You can create actions only for yourself/)).toBeInTheDocument();
    const createForm = screen.getByRole("form", { name: "Create action" });
    const ownerSelect = within(createForm).getByLabelText("Owner");
    expect(within(ownerSelect).getAllByRole("option")).toHaveLength(2);
    expect(within(ownerSelect).getByRole("option", { name: /Morgan Member/ })).toBeInTheDocument();
    expect(ownerSelect).toHaveValue(auditTestIds.memberId);

    // Member owns ACT-0001 and can update it; ACT-0002 belongs to the admin.
    const ownedCard = actionCardFor("Configure synthetic backup failure alert");
    const ownedForm = within(ownedCard).getByRole("form", { name: "Update action" });
    expect(within(ownedForm).queryByLabelText("Priority")).not.toBeInTheDocument();
    const otherCard = actionCardFor("Review synthetic access rights");
    expect(
      within(otherCard).queryByRole("form", { name: "Update action" }),
    ).not.toBeInTheDocument();
    expect(within(otherCard).queryByRole("form", { name: "Add comment" })).not.toBeInTheDocument();

    await user.click(within(ownedForm).getByRole("button", { name: "Update action" }));
    const errorAlert = await screen.findByRole("alert");
    expect(errorAlert).toHaveTextContent("Action could not be updated");
    expect(errorAlert).toHaveTextContent("req-action-conflict");
  });

  it("explains when the action read permission is missing", async () => {
    stubAuditApi({ permissions: ["organization.read", "audit_program.read"] });
    renderApp(["/actions"]);

    expect(await screen.findByText("Action center access required")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Configure synthetic backup failure alert" }),
    ).not.toBeInTheDocument();
  });
});
