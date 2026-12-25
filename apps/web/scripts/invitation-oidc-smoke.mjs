import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import process from "node:process";

import { chromium } from "playwright";

import {
  apiDir,
  getFreePort,
  jsonRequest,
  runSmoke,
  runUv,
  startApi,
  startProcess,
  startWeb,
  waitForHttp,
} from "./smoke-runtime.mjs";

async function main() {
  const suffix = `${Date.now().toString(36)}-${randomBytes(3).toString("hex")}`;
  const subject = `smoke-invitee-${suffix}`;
  const email = `smoke.invitee.${suffix}@example.test`;
  const displayName = "Smoke Invitee";

  const [providerPort, oidcApiPort, devApiPort, webPort] = await Promise.all([
    getFreePort(),
    getFreePort(),
    getFreePort(),
    getFreePort(),
  ]);
  const providerUrl = `http://127.0.0.1:${providerPort}`;
  const oidcApiUrl = `http://127.0.0.1:${oidcApiPort}`;
  const devApiUrl = `http://127.0.0.1:${devApiPort}`;
  const webUrl = `http://127.0.0.1:${webPort}`;

  await runUv("alembic", "upgrade", "head");
  await runUv("python", "-m", "app.db_bootstrap");
  await runUv("python", "-m", "app.seed");

  const clientId = "grc-nexus-local-smoke";
  const clientSecret = "local-synthetic-smoke-secret";

  startProcess("provider", "uv", ["run", "python", "-m", "tests.local_oidc_provider"], {
    cwd: apiDir,
    env: {
      ...process.env,
      OIDC_LOCAL_ISSUER: providerUrl,
      OIDC_LOCAL_CLIENT_ID: clientId,
      OIDC_LOCAL_CLIENT_SECRET: clientSecret,
      OIDC_LOCAL_SUBJECT: subject,
      OIDC_LOCAL_EMAIL: email,
      OIDC_LOCAL_NAME: displayName,
      OIDC_LOCAL_PORT: String(providerPort),
    },
  });
  await waitForHttp(`${providerUrl}/.well-known/openid-configuration`, "provider");

  startApi("dev-api", devApiPort, { AUTH_MODE: "dev" });
  await waitForHttp(`${devApiUrl}/api/v1/health/ready`, "dev-api");

  startApi("oidc-api", oidcApiPort, {
    AUTH_MODE: "oidc",
    OIDC_ISSUER_URL: providerUrl,
    OIDC_CLIENT_ID: clientId,
    OIDC_CLIENT_SECRET: clientSecret,
    OIDC_REDIRECT_URI: `${webUrl}/api/v1/auth/callback`,
    CORS_ORIGINS: webUrl,
  });
  await waitForHttp(`${oidcApiUrl}/api/v1/health/ready`, "oidc-api");

  startWeb("web", webPort, { VITE_API_PROXY_TARGET: oidcApiUrl });
  await waitForHttp(webUrl, "web");

  const adminHeaders = { "X-Dev-User": "dev-acme-admin" };
  const organizations = await jsonRequest(`${devApiUrl}/api/v1/organizations`, {
    headers: adminHeaders,
  });
  const organization = organizations.items.find((item) => item.slug === "synthetic-acme");
  assert.ok(organization, "synthetic-acme organization is missing");

  const roles = await jsonRequest(`${devApiUrl}/api/v1/organizations/${organization.id}/roles`, {
    headers: adminHeaders,
  });
  const memberRole = roles.items.find((item) => item.name === "Member");
  assert.ok(memberRole, "Member role is missing");

  const invitation = await jsonRequest(
    `${devApiUrl}/api/v1/organizations/${organization.id}/invitations`,
    {
      method: "POST",
      headers: { ...adminHeaders, "Content-Type": "application/json" },
      body: JSON.stringify({ email, role_id: memberRole.id }),
    },
  );

  const browser = await chromium.launch({ headless: process.env.SMOKE_HEADED !== "1" });
  try {
    const page = await browser.newPage();
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await page.goto(`${webUrl}/invitations/accept#token=${encodeURIComponent(invitation.token)}`);
    const continueButton = page.getByRole("button", { name: "Continue with OIDC" });
    await continueButton.waitFor({ state: "visible", timeout: 15000 });
    assert.equal(new URL(page.url()).hash, "", "invitation token fragment was not cleared");

    await continueButton.click();
    await page.waitForURL((url) => url.origin === webUrl && url.pathname === "/", {
      timeout: 20000,
    });
    await page.getByRole("button", { name: "Sign out" }).waitFor({ state: "visible" });
    await page.getByText(displayName, { exact: true }).waitFor({ state: "visible" });

    const sessionResponse = await page.request.get(`${webUrl}/api/v1/auth/session`);
    assert.equal(sessionResponse.status(), 200);
    const session = await sessionResponse.json();
    assert.equal(session.user.subject, subject);
    assert.equal(session.user.email, email);
    assert.equal(session.user.display_name, displayName);

    const organizationResponse = await page.request.get(`${webUrl}/api/v1/organizations`);
    assert.equal(organizationResponse.status(), 200);
    const acceptedOrganizations = await organizationResponse.json();
    assert.ok(
      acceptedOrganizations.items.some((item) => item.slug === "synthetic-acme"),
      "accepted user cannot see synthetic-acme",
    );

    const invitations = await jsonRequest(
      `${devApiUrl}/api/v1/organizations/${organization.id}/invitations`,
      { headers: adminHeaders },
    );
    const accepted = invitations.items.find((item) => item.id === invitation.id);
    assert.ok(accepted, "created invitation is missing from the list");
    assert.equal(accepted.status, "accepted");
    assert.ok(accepted.accepted_at, "accepted_at is missing");
    assert.deepEqual(pageErrors, [], `browser page errors: ${pageErrors.join("; ")}`);

    console.log(
      `Invitation OIDC browser smoke passed: ${email} accepted invitation ${invitation.id}.`,
    );
  } finally {
    await browser.close();
  }
}

await runSmoke(main);
