import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { ComplianceCoverage, ComplianceObligation } from "../api/compliance";
import { testOrganizationId } from "../test/mockAdminApi";
import { jsonResponse } from "../test/mockApi";
import { CompliancePage } from "./CompliancePage";

const organization = {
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

const coveredObligation: ComplianceObligation = {
  requirement_id: "61616161-6161-4161-8161-000000000001",
  requirement_code: "GDPR-ART32",
  title: "Security of processing",
  description: "Synthetic summary of security of processing duties.",
  source_reference: "Regulation (EU) 2016/679, Article 32",
  framework_id: "71717171-7171-4171-8171-000000000001",
  framework_code: "gdpr-obligations",
  framework_name: "GDPR Obligations",
  mapped_requirements: [
    {
      requirement_id: "72727272-7272-4272-8272-000000000001",
      requirement_code: "A.8.2",
      title: "Privileged access rights",
      framework_code: "iso-27001-2022",
      framework_name: "ISO/IEC 27001:2022",
      relationship: "related",
      rationale: "Privileged access supports processing security.",
    },
  ],
  mapped_controls: [
    {
      id: "73737373-7373-4373-8373-000000000001",
      control_code: "ACME-CTL-001",
      title: "Access review",
      implementation_status: "implemented",
    },
  ],
  control_count: 1,
  implemented_control_count: 1,
  evidence_count: 1,
  reviewed_evidence_count: 1,
  status: "covered",
  suggestion: "Obligation is covered by implemented controls with reviewed evidence.",
};

const partialObligation: ComplianceObligation = {
  requirement_id: "62626262-6262-4262-8262-000000000002",
  requirement_code: "KVKK-ART12",
  title: "Data security obligations",
  description: "Synthetic summary of data security duties.",
  source_reference: "Law No. 6698, Article 12",
  framework_id: "74747474-7474-4474-8474-000000000002",
  framework_code: "kvkk-obligations",
  framework_name: "KVKK Obligations",
  mapped_requirements: [
    {
      requirement_id: "72727272-7272-4272-8272-000000000001",
      requirement_code: "A.8.2",
      title: "Privileged access rights",
      framework_code: "iso-27001-2022",
      framework_name: "ISO/IEC 27001:2022",
      relationship: "related",
      rationale: "Privileged access supports data security.",
    },
  ],
  mapped_controls: [
    {
      id: "75757575-7575-4575-8575-000000000002",
      control_code: "ACME-CTL-002",
      title: "Backup monitoring",
      implementation_status: "planned",
    },
  ],
  control_count: 1,
  implemented_control_count: 0,
  evidence_count: 0,
  reviewed_evidence_count: 0,
  status: "partial",
  suggestion: "Implement the mapped controls: ACME-CTL-002.",
};

function coverageFor(items: ComplianceObligation[]): ComplianceCoverage {
  const covered = items.filter((item) => item.status === "covered").length;
  const partial = items.filter((item) => item.status === "partial").length;
  const gap = items.filter((item) => item.status === "gap").length;
  const frameworks = new Map<string, ComplianceCoverage["frameworks"][number]>();
  for (const item of items) {
    const existing = frameworks.get(item.framework_code) ?? {
      framework_id: item.framework_id,
      framework_code: item.framework_code,
      framework_name: item.framework_name,
      total: 0,
      covered: 0,
      partial: 0,
      gap: 0,
    };
    existing.total += 1;
    existing[item.status] += 1;
    frameworks.set(item.framework_code, existing);
  }
  return {
    organization_id: testOrganizationId,
    generated_at: "2026-12-31T09:00:00Z",
    summary: {
      total_obligations: items.length,
      covered,
      partial,
      gap,
      coverage_percent: items.length ? Math.round((covered / items.length) * 1000) / 10 : 0,
    },
    frameworks: [...frameworks.values()],
    items,
  };
}

const allObligations = [coveredObligation, partialObligation];

function stubComplianceApi(permissions: string[] = ["framework.read"]) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const urlString =
      typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(urlString, "http://localhost");
    const path = url.pathname;
    const base = `/api/v1/organizations/${testOrganizationId}`;

    if (path === "/api/v1/auth/session") {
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
    if (path === "/api/v1/organizations") {
      return Promise.resolve(jsonResponse({ items: [organization] }));
    }
    if (path === `${base}/permissions/me`) {
      return Promise.resolve(jsonResponse({ items: permissions }));
    }
    if (path === `${base}/compliance/coverage`) {
      const frameworkCode = url.searchParams.get("framework_code");
      const items = frameworkCode
        ? allObligations.filter((item) => item.framework_code === frameworkCode)
        : allObligations;
      return Promise.resolve(jsonResponse(coverageFor(items)));
    }
    return Promise.reject(new Error(`Unexpected request in test: ${url}`));
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderCompliancePage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/compliance"]}>
        <CompliancePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { user };
}

describe("CompliancePage", () => {
  it("shows coverage summary, mapped ISO requirements, controls and gap suggestions", async () => {
    stubComplianceApi();
    renderCompliancePage();

    expect(await screen.findByRole("heading", { name: "Compliance mapping" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Coverage summary" }),
    ).toBeInTheDocument();

    const frameworkTable = await screen.findByRole("region", {
      name: "Framework coverage table",
    });
    expect(within(frameworkTable).getByText("GDPR Obligations")).toBeInTheDocument();
    expect(within(frameworkTable).getByText("KVKK Obligations")).toBeInTheDocument();

    const gdprCard = await screen.findByRole("region", { name: /GDPR-ART32/ });
    expect(within(gdprCard).getByText("Covered")).toBeInTheDocument();
    expect(within(gdprCard).getByText("A.8.2")).toBeInTheDocument();
    expect(within(gdprCard).getByText(/ACME-CTL-001/)).toBeInTheDocument();
    expect(within(gdprCard).getByText(/1 reviewed of 1/)).toBeInTheDocument();
    expect(
      within(gdprCard).getByText(
        /Obligation is covered by implemented controls with reviewed evidence\./,
      ),
    ).toBeInTheDocument();

    const kvkkCard = await screen.findByRole("region", { name: /KVKK-ART12/ });
    expect(within(kvkkCard).getByText("Partial")).toBeInTheDocument();
    expect(within(kvkkCard).getByText(/Implement the mapped controls: ACME-CTL-002\./)).toBeInTheDocument();

    const summary = screen
      .getByRole("heading", { name: "Coverage summary" })
      .closest("section");
    expect(summary).not.toBeNull();
    expect(within(summary as HTMLElement).getAllByText("50.0%").length).toBeGreaterThan(0);
  });

  it("filters obligations by obligation framework", async () => {
    const fetchMock = stubComplianceApi();
    const { user } = renderCompliancePage();

    expect(await screen.findByRole("region", { name: /GDPR-ART32/ })).toBeInTheDocument();
    await user.selectOptions(await screen.findByLabelText("Framework"), "kvkk-obligations");

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input]) =>
        String(input).includes("/compliance/coverage?framework_code=kvkk-obligations"),
      );
      expect(call).toBeDefined();
    });

    expect(await screen.findByRole("region", { name: /KVKK-ART12/ })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByRole("region", { name: /GDPR-ART32/ })).not.toBeInTheDocument();
    });
    const frameworkTable = screen.getByRole("region", { name: "Framework coverage table" });
    expect(within(frameworkTable).queryByText("GDPR Obligations")).not.toBeInTheDocument();
    expect(within(frameworkTable).getByText("KVKK Obligations")).toBeInTheDocument();
  });

  it("requires the framework.read permission", async () => {
    const fetchMock = stubComplianceApi([]);
    renderCompliancePage();

    expect(
      await screen.findByText(
        "You need the framework.read permission to view compliance coverage.",
      ),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([input]) => String(input).includes("/compliance/coverage")),
    ).toBe(false);
  });
});
