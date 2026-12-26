import assert from "node:assert/strict";
import process from "node:process";

import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

import {
  getFreePort,
  jsonRequest,
  runSmoke,
  runUv,
  startApi,
  startWeb,
  waitForHttp,
} from "./smoke-runtime.mjs";

const wcagTags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function assertNoAxeViolations(page, label) {
  const results = await new AxeBuilder({ page }).withTags(wcagTags).analyze();
  const summary = results.violations
    .map((violation) => {
      const targets = violation.nodes
        .slice(0, 3)
        .map((node) => node.target.join(" "))
        .join(", ");
      return `${violation.id} (${violation.impact}): ${violation.nodes.length} node(s) [${targets}]`;
    })
    .join("; ");
  assert.deepEqual(
    results.violations,
    [],
    `${label} failed automated accessibility checks: ${summary}`,
  );
}

async function assertNoHorizontalOverflow(page, label) {
  const metrics = await page.evaluate(() => ({
    scrollWidth: globalThis.document.documentElement.scrollWidth,
    clientWidth: globalThis.document.documentElement.clientWidth,
  }));
  assert.ok(
    metrics.scrollWidth <= metrics.clientWidth + 1,
    `${label} overflows horizontally: ${metrics.scrollWidth}px > ${metrics.clientWidth}px`,
  );
}

async function setIdentity(page, subject) {
  await page.evaluate((value) => {
    globalThis.sessionStorage.setItem("grc-nexus-dev-identity", value);
  }, subject);
}

async function main() {
  const adminHeaders = { "X-Dev-User": "dev-acme-admin" };
  const memberHeaders = { "X-Dev-User": "dev-acme-member" };
  const globexHeaders = { "X-Dev-User": "dev-globex-admin" };

  const [apiPort, webPort] = await Promise.all([getFreePort(), getFreePort()]);
  const apiUrl = `http://127.0.0.1:${apiPort}`;
  const webUrl = `http://127.0.0.1:${webPort}`;

  await runUv("alembic", "upgrade", "head");
  await runUv("python", "-m", "app.db_bootstrap");
  await runUv("python", "-m", "app.seed");

  startApi("rc-api", apiPort, { AUTH_MODE: "dev" });
  await waitForHttp(`${apiUrl}/api/v1/health/ready`, "rc-api");

  startWeb("web", webPort, { VITE_API_PROXY_TARGET: apiUrl });
  await waitForHttp(webUrl, "web");

  const organizations = await jsonRequest(`${apiUrl}/api/v1/organizations`, {
    headers: adminHeaders,
  });
  const organization = organizations.items.find((item) => item.slug === "synthetic-acme");
  assert.ok(organization, "synthetic-acme organization is missing");
  const orgBase = `${apiUrl}/api/v1/organizations/${organization.id}`;

  // End-to-end authorization checks through the web proxy.
  assert.equal(
    (await fetch(`${webUrl}/api/v1/organizations/${organization.id}/reports/dashboard`)).status,
    401,
  );
  assert.equal(
    (
      await fetch(`${webUrl}/api/v1/organizations/${organization.id}/reports/dashboard`, {
        headers: memberHeaders,
      })
    ).status,
    403,
  );
  assert.equal(
    (
      await fetch(
        `${webUrl}/api/v1/organizations/${organization.id}/reports/exports/controls.csv`,
        {
          headers: memberHeaders,
        },
      )
    ).status,
    403,
  );
  assert.equal(
    (
      await fetch(`${webUrl}/api/v1/organizations/${organization.id}/reports/dashboard`, {
        headers: globexHeaders,
      })
    ).status,
    403,
  );
  const exportResponse = await fetch(`${orgBase}/reports/exports/controls.csv`, {
    headers: adminHeaders,
  });
  assert.equal(exportResponse.status, 200);
  assert.equal(exportResponse.headers.get("cache-control"), "private, no-store");
  assert.equal(exportResponse.headers.get("x-data-classification"), "synthetic-demo");
  assert.equal(exportResponse.headers.get("x-content-type-options"), "nosniff");
  assert.match(
    exportResponse.headers.get("content-disposition") ?? "",
    /filename="grc-nexus-controls-synthetic-demo\.csv"/,
  );
  await exportResponse.arrayBuffer();

  const browser = await chromium.launch({ headless: process.env.SMOKE_HEADED !== "1" });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    const consoleErrors = [];
    page.on("console", (message) => {
      if (message.type() === "error" && !message.text().includes("Failed to load resource")) {
        consoleErrors.push(message.text());
      }
    });

    await page.goto(`${webUrl}/reports`);
    await page
      .getByRole("heading", { name: "Executive dashboard", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });

    // Keyboard access: the skip link is the first focus target and moves focus to main.
    await page.keyboard.press("Tab");
    const firstFocus = await page.evaluate(() => ({
      text: globalThis.document.activeElement?.textContent?.trim() ?? "",
      className: globalThis.document.activeElement?.className ?? "",
    }));
    assert.equal(firstFocus.text, "Skip to main content");
    assert.match(firstFocus.className, /skip-link/);
    await page.keyboard.press("Enter");
    assert.equal(
      await page.evaluate(() => globalThis.document.activeElement?.id ?? ""),
      "main-content",
      "skip link did not move focus to main content",
    );

    await page.getByLabel("Development identity").selectOption("dev-acme-admin");
    await page
      .getByRole("heading", { name: "Controls summary", exact: true })
      .waitFor({ state: "visible", timeout: 20000 });

    await page.getByRole("button", { name: "View records for Total controls" }).click();
    await page
      .getByRole("heading", { name: "All controls", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    await page.getByText(/Showing \d+ of \d+ records/).waitFor({ state: "visible" });
    assert.ok(
      (await page.locator("table tbody tr").count()) > 0,
      "control drill-down rendered no rows",
    );

    const downloadPromise = page.waitForEvent("download", { timeout: 15000 });
    await page.getByRole("button", { name: "Export Controls CSV" }).click();
    const download = await downloadPromise;
    assert.equal(download.suggestedFilename(), "grc-nexus-controls-synthetic-demo.csv");
    await assertNoHorizontalOverflow(page, "Reports dashboard at 1440px");
    await assertNoAxeViolations(page, "Reports dashboard (desktop)");

    // Member without report.read sees a clear permission message instead of data.
    await page.getByLabel("Development identity").selectOption("dev-acme-member");
    await page
      .getByText("Reporting access required", { exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    assert.equal(await page.getByRole("heading", { name: "Controls summary" }).count(), 0);

    // Core register routes load without page errors for an organization administrator.
    await setIdentity(page, "dev-acme-admin");
    const routes = [
      ["/controls", "ISMS and controls"],
      ["/risks", "Risk register"],
      ["/evidence", "Evidence register"],
      ["/documents", "Document register"],
      ["/audits", "Audit program"],
      ["/actions", "Action center"],
      ["/assets", "Assets"],
      ["/vendors", "Vendor register"],
      ["/integrations", "Integration Hub"],
      ["/privacy", "Privacy Operations"],
      ["/automations", "Automation Engine"],
      ["/governance", "Governance"],
      ["/remediation", "Remediation SLA"],
      ["/search", "Global search"],
      ["/notifications", "Notifications and approvals"],
      ["/ai", "AI drafting assistant"],
      ["/profile", "Profile"],
    ];
    for (const [route, heading] of routes) {
      await page.goto(`${webUrl}${route}`);
      await page
        .getByRole("heading", { name: heading, exact: true })
        .first()
        .waitFor({ state: "visible", timeout: 15000 });
      await page.waitForLoadState("networkidle", { timeout: 10000 }).catch(() => {});
      await assertNoHorizontalOverflow(page, `${route} at 1440px`);
    }

    // Core register and Phase 8 pages pass automated accessibility checks.
    for (const [route, label] of [
      ["/controls", "ISMS and controls"],
      ["/assets", "Assets"],
      ["/vendors", "Vendor register"],
      ["/integrations", "Integration Hub"],
      ["/privacy", "Privacy Operations"],
      ["/automations", "Automation Engine"],
      ["/governance", "Governance"],
      ["/remediation", "Remediation SLA"],
      ["/search", "Global search"],
      ["/notifications", "Notifications and approvals"],
      ["/ai", "AI drafting assistant"],
      ["/profile", "Profile"],
    ]) {
      await page.goto(`${webUrl}${route}`);
      await page.getByRole("heading", { name: label, exact: true }).waitFor({
        state: "visible",
        timeout: 15000,
      });
      await page.waitForLoadState("networkidle", { timeout: 10000 }).catch(() => {});
      await assertNoAxeViolations(page, `${label} (desktop)`);
    }

    // Dashboard PDF export returns a real PDF document.
    const pdfResponse = await fetch(`${orgBase}/reports/dashboard/export.pdf`, {
      headers: adminHeaders,
    });
    assert.equal(pdfResponse.status, 200);
    assert.match(pdfResponse.headers.get("content-type") ?? "", /^application\/pdf/);
    assert.equal(
      Buffer.from(await pdfResponse.arrayBuffer())
        .subarray(0, 5)
        .toString("ascii"),
      "%PDF-",
    );

    // My Work shows the assigned seeded action and respects quick-link permissions.
    await setIdentity(page, "dev-acme-member");
    await page.goto(`${webUrl}/my-work`);
    await page
      .getByRole("heading", { name: "My Work", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    await page
      .getByRole("heading", { name: "My assigned actions", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    await page
      .getByText("ACT-0001", { exact: false })
      .waitFor({ state: "visible", timeout: 15000 });
    await page
      .getByRole("link", { name: "Action center", exact: true })
      .first()
      .waitFor({ state: "visible" });
    assert.equal(
      await page.getByRole("link", { name: "Executive dashboard", exact: true }).count(),
      0,
      "member must not receive the report quick link without report.read",
    );
    await assertNoAxeViolations(page, "My Work (desktop)");

    // Mobile layout: drawer keyboard behavior, no horizontal overflow, and accessibility scan.
    await page.setViewportSize({ width: 390, height: 844 });
    await setIdentity(page, "dev-acme-admin");
    await page.goto(`${webUrl}/reports`);
    await page
      .getByRole("heading", { name: "Controls summary", exact: true })
      .waitFor({ state: "visible", timeout: 20000 });
    await assertNoHorizontalOverflow(page, "Reports dashboard at 390px");
    await assertNoAxeViolations(page, "Reports dashboard (mobile)");

    const menuButton = page.getByRole("button", { name: "Open navigation" });
    await menuButton.click();
    const closeButton = page.getByRole("button", { name: "Close navigation", exact: true });
    await closeButton.waitFor({ state: "visible" });
    await page
      .getByRole("link", { name: "Reports", exact: true })
      .first()
      .waitFor({ state: "visible" });
    await page.keyboard.press("Escape");
    await menuButton.waitFor({ state: "visible" });
    assert.equal(
      await page.evaluate(
        () => globalThis.document.activeElement?.getAttribute("aria-label") ?? "",
      ),
      "Open navigation",
      "focus did not return to the navigation button after Escape",
    );

    await page.goto(`${webUrl}/my-work`);
    await page
      .getByRole("heading", { name: "My Work", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    await assertNoHorizontalOverflow(page, "My Work at 390px");

    await page.goto(`${webUrl}/controls`);
    await page
      .getByRole("heading", { name: "ISMS and controls", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    await assertNoHorizontalOverflow(page, "ISMS and controls at 390px");

    // New governance, remediation and search pages must fit and pass axe checks on mobile.
    for (const [route, label] of [
      ["/governance", "Governance"],
      ["/remediation", "Remediation SLA"],
      ["/search", "Global search"],
    ]) {
      await page.goto(`${webUrl}${route}`);
      await page.getByRole("heading", { name: label, exact: true }).waitFor({
        state: "visible",
        timeout: 15000,
      });
      await page.waitForLoadState("networkidle", { timeout: 10000 }).catch(() => {});
      await assertNoHorizontalOverflow(page, `${label} at 390px`);
      await assertNoAxeViolations(page, `${label} (mobile)`);
    }

    assert.deepEqual(pageErrors, [], `browser page errors: ${pageErrors.join("; ")}`);
    assert.deepEqual(consoleErrors, [], `browser console errors: ${consoleErrors.join("; ")}`);

    console.log(
      "Release candidate browser smoke passed: reports, PDF/CSV export, permissions, My Work, core and Phase 8 routes, mobile governance/remediation/search layout and axe accessibility checks.",
    );
  } finally {
    await browser.close();
  }
}

await runSmoke(main);
