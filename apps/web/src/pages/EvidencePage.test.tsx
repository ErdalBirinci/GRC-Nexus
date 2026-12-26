import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { evidenceTestIds, stubEvidenceApi } from "../test/mockEvidenceApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("EvidencePage", () => {
  it("lists evidence, downloads a version, reviews, uploads, and creates evidence", async () => {
    const createObjectUrl = vi.fn(() => "blob:evidence-test");
    const revokeObjectUrl = vi.fn();
    class TestUrl extends URL {
      static createObjectURL = createObjectUrl;
      static revokeObjectURL = revokeObjectUrl;
    }
    vi.stubGlobal("URL", TestUrl);
    const { fetchMock } = stubEvidenceApi();
    const { user } = renderApp(["/evidence"]);

    expect(await screen.findByRole("heading", { name: "Evidence register" })).toBeInTheDocument();
    expect(screen.getByText("Evidence", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const evidenceLink = within(sidebar).getByRole("link", { name: "Evidence" });
    expect(evidenceLink).toHaveAttribute("href", "/evidence");
    expect(evidenceLink).toHaveAttribute("aria-current", "page");
    expect(
      await screen.findByRole("heading", { name: "Quarterly access review evidence" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Morgan Member ·", { exact: false })).toBeInTheDocument();
    expect(await screen.findByText(/Signed in as/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Download review.pdf" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input]) =>
        String(input).includes(
          `/evidence/${evidenceTestIds.evidenceId}/versions/${evidenceTestIds.versionId}/download`,
        ),
      );
      expect(call).toBeDefined();
    });
    expect(createObjectUrl).toHaveBeenCalled();
    expect(revokeObjectUrl).toHaveBeenCalledWith("blob:evidence-test");

    await user.type(screen.getByLabelText("Review note"), "Synthetic review passed.");
    await user.click(screen.getByRole("button", { name: "Approve evidence" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/evidence/${evidenceTestIds.evidenceId}/review`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        decision: "reviewed",
        note: "Synthetic review passed.",
      });
    });
    expect(await screen.findByText("Reviewed")).toBeInTheDocument();

    const uploadInput = screen.getByLabelText("Upload new version");
    const file = new File(["%PDF-1.7 synthetic"], "review-v2.pdf", { type: "application/pdf" });
    fireEvent.change(uploadInput, { target: { files: [file] } });
    await user.click(screen.getByRole("button", { name: "Upload version" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/evidence/${evidenceTestIds.evidenceId}/versions`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, string | undefined>;
      expect(body.filename).toBe("review-v2.pdf");
      expect(body.content_type).toBe("application/pdf");
      expect((body.content_base64 ?? "").length).toBeGreaterThan(0);
    });
    expect(await screen.findByText("Submitted")).toBeInTheDocument();
    expect(screen.getByText(/v2 · review-v2.pdf/)).toBeInTheDocument();

    const createForm = screen.getByRole("form", { name: "Create evidence" });
    await user.type(within(createForm).getByLabelText("Title"), "Backup restore test evidence");
    await user.type(within(createForm).getByLabelText("Source"), "Resilience test");
    await user.click(within(createForm).getByRole("button", { name: "Create evidence" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith("/evidence") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        title: "Backup restore test evidence",
        description: null,
        source: "Resilience test",
        collected_on: null,
        review_due_on: null,
      });
    });
    expect(
      await screen.findByRole("heading", { name: "Backup restore test evidence" }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("form", { name: "Create evidence" })).getByLabelText("Title"),
    ).toHaveValue("");
  });

  it("hides create, upload and review actions without manage or review permissions", async () => {
    stubEvidenceApi({ permissions: ["organization.read", "evidence.read"] });
    renderApp(["/evidence"]);

    expect(
      await screen.findByRole("heading", { name: "Quarterly access review evidence" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download review.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Create evidence" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Upload new version")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve evidence" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove link/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("form", { name: /Link record to/ })).not.toBeInTheDocument();
    expect(screen.getByText("Read-only evidence access")).toBeInTheDocument();
  });

  it("lists, adds and removes linked records", async () => {
    const { fetchMock } = stubEvidenceApi();
    const { user } = renderApp(["/evidence"]);

    expect(
      await screen.findByRole("heading", { name: "Quarterly access review evidence" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("button", {
        name: `Remove link Risk ${evidenceTestIds.linkedRiskId}`,
      }),
    ).toBeInTheDocument();

    const form = screen.getByRole("form", {
      name: "Link record to Quarterly access review evidence",
    });
    await user.click(within(form).getByRole("button", { name: "Add link" }));
    expect(await screen.findByText("Enter a valid record ID (UUID).")).toBeInTheDocument();

    const vendorId = "44444444-4444-4444-8444-000000000001";
    await user.selectOptions(within(form).getByLabelText("Record type"), "vendor");
    await user.type(within(form).getByLabelText("Record ID"), vendorId);
    await user.click(within(form).getByRole("button", { name: "Add link" }));
    expect(
      await screen.findByRole("button", { name: `Remove link Vendor ${vendorId}` }),
    ).toBeInTheDocument();
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/evidence/${evidenceTestIds.evidenceId}/links`) &&
          (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        entity_type: "vendor",
        entity_id: vendorId,
      });
    });
    expect(within(form).getByLabelText("Record ID")).toHaveValue("");

    await user.click(screen.getByRole("button", { name: `Remove link Vendor ${vendorId}` }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/evidence/${evidenceTestIds.evidenceId}/links/a5a5a5a5-a5a5-45a5-85a5-000000000002`,
          ) && init?.method === "DELETE",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    });
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: `Remove link Vendor ${vendorId}` }),
      ).not.toBeInTheDocument();
    });
  });
});
