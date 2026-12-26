import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { documentTestIds, stubDocumentsApi } from "../test/mockDocumentsApi";
import { renderApp } from "../test/renderApp";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("DocumentsPage", () => {
  it("lists documents, downloads a version, approves, uploads and creates documents", async () => {
    const createObjectUrl = vi.fn(() => "blob:document-test");
    const revokeObjectUrl = vi.fn();
    class TestUrl extends URL {
      static createObjectURL = createObjectUrl;
      static revokeObjectURL = revokeObjectUrl;
    }
    vi.stubGlobal("URL", TestUrl);
    const { fetchMock } = stubDocumentsApi();
    const { user } = renderApp(["/documents"]);

    expect(await screen.findByRole("heading", { name: "Document register" })).toBeInTheDocument();
    expect(screen.getByText("Documents", { selector: ".topbar-page" })).toBeInTheDocument();
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    const documentsLink = within(sidebar).getByRole("link", { name: "Documents" });
    expect(documentsLink).toHaveAttribute("href", "/documents");
    expect(documentsLink).toHaveAttribute("aria-current", "page");
    expect(
      await screen.findByRole("heading", { name: "Access control policy" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Owner: Morgan Member", { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/Not scanned/, { selector: ".cell-subtle" })).toBeInTheDocument();
    expect(await screen.findByText(/Signed in as/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Download version 1.0" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input]) =>
        String(input).includes(
          `/documents/${documentTestIds.documentId}/versions/${documentTestIds.versionId}/download`,
        ),
      );
      expect(call).toBeDefined();
    });
    expect(createObjectUrl).toHaveBeenCalled();
    expect(revokeObjectUrl).toHaveBeenCalledWith("blob:document-test");

    await user.type(screen.getByLabelText("Decision note"), "Synthetic approval.");
    await user.click(screen.getByRole("button", { name: "Approve version" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(
            `/documents/${documentTestIds.documentId}/versions/${documentTestIds.versionId}/decision`,
          ) && init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        decision: "approved",
        note: "Synthetic approval.",
      });
    });
    expect(await screen.findByText("Approved")).toBeInTheDocument();
    expect(await screen.findByText("Version approved")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Version label"), "1.1");
    await user.type(screen.getByLabelText("Change summary"), "Second issue");
    const uploadInput = screen.getByLabelText("Upload new version");
    const file = new File(["%PDF-1.7 synthetic"], "policy-v1.1.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(uploadInput, { target: { files: [file] } });
    await user.click(screen.getByRole("button", { name: "Upload version" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith(`/documents/${documentTestIds.documentId}/versions`) &&
          init?.method === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      const body = JSON.parse(String(call?.[1]?.body)) as Record<string, string | undefined>;
      expect(body.version_label).toBe("1.1");
      expect(body.filename).toBe("policy-v1.1.pdf");
      expect(body.content_type).toBe("application/pdf");
      expect(body.change_summary).toBe("Second issue");
      expect((body.content_base64 ?? "").length).toBeGreaterThan(0);
    });
    expect(await screen.findByText("v1.1 · policy-v1.1.pdf")).toBeInTheDocument();
    expect(await screen.findAllByText("In review")).not.toHaveLength(0);

    const createForm = screen.getByRole("form", { name: "Create document" });
    await user.type(within(createForm).getByLabelText("Document code"), "acme-prc-002");
    await user.type(within(createForm).getByLabelText("Title"), "Incident response procedure");
    await user.selectOptions(within(createForm).getByLabelText("Document type"), "procedure");
    await user.click(within(createForm).getByRole("button", { name: "Create document" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith("/documents") && (init?.method ?? "GET") === "POST",
      );
      expect(call).toBeDefined();
      expect(new Headers(call?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        document_code: "acme-prc-002",
        title: "Incident response procedure",
        description: null,
        document_type: "procedure",
        review_due_on: null,
      });
    });
    expect(
      await screen.findByRole("heading", { name: "Incident response procedure" }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("form", { name: "Create document" })).getByLabelText("Title"),
    ).toHaveValue("");
  });

  it("hides create, upload and approval actions without manage or approve permissions", async () => {
    stubDocumentsApi({ permissions: ["organization.read", "document.read"] });
    renderApp(["/documents"]);

    expect(
      await screen.findByRole("heading", { name: "Access control policy" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download version 1.0" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Create document" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Upload new version")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve version" })).not.toBeInTheDocument();
    expect(screen.getByText("Read-only document access")).toBeInTheDocument();
  });
});
