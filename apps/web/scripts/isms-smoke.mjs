import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import process from "node:process";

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

function futureLocalDate(days) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

async function main() {
  const suffix = `${Date.now().toString(36)}-${randomBytes(3).toString("hex")}`;
  const controlCode = `SMOKE-${suffix.toUpperCase()}`;
  const controlTitle = `Smoke control ${suffix}`;
  const mappingRationale = `Smoke rationale ${suffix}: control supports the requirement.`;
  const assessmentScope = `Smoke scope ${suffix}`;
  const assessmentNotes = `Smoke assessment note ${suffix}.`;
  const soaRationale = `Smoke SoA rationale ${suffix}: requirement applies to the demo organization.`;
  const reviewDate = futureLocalDate(365);
  const nextReviewDate = futureLocalDate(180);
  const adminHeaders = { "X-Dev-User": "dev-acme-admin" };

  const [apiPort, webPort] = await Promise.all([getFreePort(), getFreePort()]);
  const apiUrl = `http://127.0.0.1:${apiPort}`;
  const webUrl = `http://127.0.0.1:${webPort}`;

  await runUv("alembic", "upgrade", "head");
  await runUv("python", "-m", "app.db_bootstrap");
  await runUv("python", "-m", "app.seed");

  startApi("dev-api", apiPort, { AUTH_MODE: "dev" });
  await waitForHttp(`${apiUrl}/api/v1/health/ready`, "dev-api");

  startWeb("web", webPort, { VITE_API_PROXY_TARGET: apiUrl });
  await waitForHttp(webUrl, "web");

  const organizations = await jsonRequest(`${apiUrl}/api/v1/organizations`, {
    headers: adminHeaders,
  });
  const organization = organizations.items.find((item) => item.slug === "synthetic-acme");
  assert.ok(organization, "synthetic-acme organization is missing");

  const browser = await chromium.launch({ headless: process.env.SMOKE_HEADED !== "1" });
  try {
    const page = await browser.newPage();
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await page.goto(`${webUrl}/controls`);
    await page
      .getByRole("heading", { name: "ISMS and controls", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });

    await page.getByLabel("Development identity").selectOption("dev-acme-admin");
    await page
      .getByRole("heading", { name: "Control register", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });

    const createForm = page.getByRole("form", { name: "Create control" });
    await createForm.getByLabel("Control code").fill(controlCode);
    await createForm.getByLabel("Title").fill(controlTitle);
    await createForm.getByLabel("Description").fill(`Synthetic smoke control ${suffix}.`);
    await createForm.getByLabel("Domain").fill("Smoke");
    await createForm.getByLabel("Type").fill("Preventive");
    await createForm
      .getByLabel("Owner")
      .selectOption({ label: "Acme Synthetic Administrator (admin@synthetic-acme.test)" });
    await createForm.getByLabel("Initial status").selectOption("planned");
    await createForm.getByLabel("Review date").fill(reviewDate);
    await createForm.getByRole("button", { name: "Create control" }).click();

    await page
      .getByRole("heading", { name: `${controlCode} — ${controlTitle}`, exact: true })
      .waitFor({ state: "visible", timeout: 15000 });
    await page.getByText("Owner: Acme Synthetic Administrator", { exact: true }).waitFor({
      state: "visible",
    });

    const mappingForm = page.getByRole("form", {
      name: `Map control ${controlCode} to a requirement`,
    });
    const requirementSelect = mappingForm.getByLabel("Requirement");
    const requirementValue = await requirementSelect
      .locator("option", { hasText: "INC-01" })
      .getAttribute("value");
    assert.ok(requirementValue, "INC-01 requirement option is missing");
    await requirementSelect.selectOption(requirementValue);
    await mappingForm.getByLabel("Mapping type").selectOption("direct");
    await mappingForm.getByLabel("Rationale").fill(mappingRationale);
    await mappingForm.getByLabel("Confidence").selectOption("high");
    await mappingForm.getByLabel("Review status").selectOption("reviewed");
    await mappingForm.getByLabel("Source reference").fill(`Smoke source ${suffix}`);
    await mappingForm.getByRole("button", { name: "Save mapping" }).click();

    const mappingsRegion = page.getByRole("region", { name: "Control mappings table" });
    await mappingsRegion.getByText(mappingRationale, { exact: true }).waitFor({
      state: "visible",
      timeout: 15000,
    });
    assert.equal(
      await mappingsRegion
        .getByText("INC-01 — Incident response exercises", { exact: true })
        .count(),
      1,
      "mapped requirement is not shown in the control detail",
    );

    const assessmentForm = page.getByRole("form", {
      name: `Assess control ${controlCode}`,
    });
    await assessmentForm.getByLabel("Result").selectOption("implemented");
    await assessmentForm.getByLabel("Scope").fill(assessmentScope);
    await assessmentForm.getByLabel("Notes").fill(assessmentNotes);
    await assessmentForm.getByLabel("Next review date").fill(nextReviewDate);
    await assessmentForm.getByRole("button", { name: "Record assessment" }).click();

    const assessmentsRegion = page.getByRole("region", { name: "Control assessments table" });
    const assessmentRow = assessmentsRegion
      .locator("tbody tr")
      .filter({ hasText: assessmentScope });
    await assessmentRow.getByText(assessmentNotes, { exact: true }).waitFor({
      state: "visible",
      timeout: 15000,
    });
    const historyRegion = page.getByRole("region", { name: "Control status history table" });
    await historyRegion
      .locator("tbody tr")
      .filter({ hasText: assessmentScope })
      .waitFor({ state: "visible", timeout: 15000 });

    await page.getByRole("button", { name: "Statement of Applicability" }).click();
    await page
      .getByRole("heading", { name: "Statement of Applicability", exact: true })
      .waitFor({ state: "visible", timeout: 15000 });

    const soaRequirementSelect = page.getByLabel("SoA requirement");
    const soaRequirementValue = await soaRequirementSelect
      .locator("option", { hasText: "INC-01" })
      .getAttribute("value");
    assert.ok(soaRequirementValue, "INC-01 SoA requirement option is missing");
    await soaRequirementSelect.selectOption(soaRequirementValue);

    const soaForm = page.getByRole("form", { name: "Update SoA entry" });
    await soaForm.getByText("INC-01 — Incident response exercises", { exact: true }).waitFor({
      state: "visible",
    });
    await soaForm.getByLabel("Applicability").selectOption("applicable");
    await soaForm.getByLabel("Rationale").fill(soaRationale);
    await soaForm.getByLabel("Approval status").selectOption("approved");
    await soaForm.getByRole("button", { name: "Save SoA entry" }).click();

    const soaRow = page
      .getByRole("region", { name: "Statement of Applicability table" })
      .locator("tbody tr")
      .filter({ hasText: "INC-01" });
    await soaRow.getByText(soaRationale, { exact: true }).waitFor({
      state: "visible",
      timeout: 15000,
    });
    assert.equal(await soaRow.getByText("Applicable", { exact: true }).count(), 1);
    assert.equal(await soaRow.getByText("Approved", { exact: true }).count(), 1);
    assert.ok(
      (await soaRow.innerText()).includes(controlCode),
      "SoA row does not show the mapped smoke control",
    );

    const controlList = await jsonRequest(
      `${apiUrl}/api/v1/organizations/${organization.id}/controls?q=${encodeURIComponent(controlCode)}`,
      { headers: adminHeaders },
    );
    const created = controlList.items.find((item) => item.control_code === controlCode);
    assert.ok(created, "created control is missing from the API");
    assert.equal(created.implementation_status, "implemented");
    assert.equal(created.review_date, nextReviewDate);
    assert.equal(created.mapping_count, 1);

    const detail = await jsonRequest(
      `${apiUrl}/api/v1/organizations/${organization.id}/controls/${created.id}`,
      { headers: adminHeaders },
    );
    const mapping = detail.mappings.find((item) => item.requirement.requirement_code === "INC-01");
    assert.ok(mapping, "mapping is missing from the control detail");
    assert.equal(mapping.rationale, mappingRationale);
    assert.equal(mapping.review_status, "reviewed");
    const assessment = detail.assessments.find((item) => item.scope === assessmentScope);
    assert.ok(assessment, "assessment is missing from the control detail");
    assert.equal(assessment.result, "implemented");
    assert.equal(assessment.notes, assessmentNotes);
    assert.ok(
      detail.status_history.some(
        (item) =>
          item.from_status === "planned" &&
          item.to_status === "implemented" &&
          item.source === "assessment",
      ),
      "assessment status history entry is missing",
    );

    const soa = await jsonRequest(`${apiUrl}/api/v1/organizations/${organization.id}/soa`, {
      headers: adminHeaders,
    });
    const soaItem = soa.items.find((item) => item.requirement.requirement_code === "INC-01");
    assert.ok(soaItem, "INC-01 SoA entry is missing from the API");
    assert.equal(soaItem.applicability, "applicable");
    assert.equal(soaItem.approval_status, "approved");
    assert.equal(soaItem.rationale, soaRationale);
    assert.equal(soaItem.approved_by?.display_name, "Acme Synthetic Administrator");
    assert.ok(
      soaItem.mapped_controls.some((item) => item.control_code === controlCode),
      "SoA entry does not include the smoke control",
    );

    assert.deepEqual(pageErrors, [], `browser page errors: ${pageErrors.join("; ")}`);
    assert.equal(await page.getByRole("alert").count(), 0, "an unexpected UI alert is visible");

    console.log(
      `ISMS controls browser smoke passed: ${controlCode} mapped, assessed and approved in SoA.`,
    );
  } finally {
    await browser.close();
  }
}

await runSmoke(main);
