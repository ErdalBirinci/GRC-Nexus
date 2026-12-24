import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import net from "node:net";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(scriptDir, "..");
const apiDir = path.resolve(webDir, "..", "api");

const processes = new Map();
const logs = new Map();

function startProcess(name, command, args, options) {
  const child = spawn(command, args, {
    ...options,
    stdio: ["ignore", "pipe", "pipe"],
    detached: process.platform !== "win32",
  });
  processes.set(name, child);
  let output = "";
  const capture = (chunk) => {
    output = (output + chunk.toString()).slice(-12000);
    logs.set(name, output);
  };
  child.stdout.on("data", capture);
  child.stderr.on("data", capture);
  child.on("error", (error) => {
    capture(`Process error: ${error.message}\n`);
  });
}

function stopProcess(name) {
  const child = processes.get(name);
  processes.delete(name);
  if (!child?.pid || child.exitCode !== null) {
    return;
  }
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    return;
  }
  try {
    process.kill(-child.pid, "SIGTERM");
  } catch {
    // The process already stopped.
  }
}

function stopAllProcesses() {
  for (const name of [...processes.keys()]) {
    stopProcess(name);
  }
}

function runCommand(command, args, options) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      ...options,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let output = "";
    child.stdout.on("data", (chunk) => {
      output += chunk.toString();
    });
    child.stderr.on("data", (chunk) => {
      output += chunk.toString();
    });
    child.on("error", (error) => reject(new Error(`${command} failed to start: ${error.message}`)));
    child.on("close", (code) => {
      if (code === 0) {
        resolve();
      } else {
        reject(new Error(`${command} ${args.join(" ")} exited with ${code}\n${output}`));
      }
    });
  });
}

function runUv(...args) {
  return runCommand("uv", ["run", ...args], { cwd: apiDir });
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => {
        if (address && typeof address === "object") {
          resolve(address.port);
        } else {
          reject(new Error("Could not get a free local port."));
        }
      });
    });
  });
}

async function waitForHttp(url, name, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "";
  while (Date.now() < deadline) {
    const child = processes.get(name);
    if (child && child.exitCode !== null) {
      throw new Error(`${name} exited before becoming ready.\n${logs.get(name) ?? ""}`);
    }
    try {
      const response = await fetch(url);
      if (response.ok) {
        return;
      }
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`${name} did not become ready at ${url}: ${lastError}\n${logs.get(name) ?? ""}`);
}

async function jsonRequest(url, options = {}) {
  const response = await fetch(url, options);
  const text = await response.text();
  if (!response.ok) {
    throw new Error(
      `Request failed: ${options.method ?? "GET"} ${url} -> ${response.status}: ${text.slice(0, 500)}`,
    );
  }
  return JSON.parse(text);
}

function startApi(name, port, extraEnv) {
  startProcess(
    name,
    "uv",
    [
      "run",
      "uvicorn",
      "app.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      String(port),
      "--no-access-log",
    ],
    {
      cwd: apiDir,
      env: {
        ...process.env,
        APP_ENV: "local",
        LOG_LEVEL: "WARNING",
        API_DOCS_ENABLED: "false",
        ...extraEnv,
      },
    },
  );
}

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

  startProcess(
    "web",
    process.execPath,
    [
      path.join(webDir, "node_modules", "vite", "bin", "vite.js"),
      "--port",
      String(webPort),
      "--strictPort",
      "--bypass-lock",
    ],
    {
      cwd: webDir,
      env: {
        ...process.env,
        VITE_API_PROXY_TARGET: oidcApiUrl,
      },
    },
  );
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

try {
  await main();
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  for (const [name, output] of logs.entries()) {
    if (output.trim()) {
      console.error(`\n--- ${name} log ---\n${output.slice(-4000)}`);
    }
  }
  process.exitCode = 1;
} finally {
  stopAllProcesses();
}
