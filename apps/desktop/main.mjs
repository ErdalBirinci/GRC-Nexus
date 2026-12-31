// GRC Nexus desktop shell: starts embedded PostgreSQL, the bundled API and the local web server.
import { app, BrowserWindow, dialog, shell } from "electron";
import EmbeddedPostgres from "embedded-postgres";
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { startWebServer } from "./server.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PG_PASSWORD = "grc_nexus_desktop_local";
const APP_DB_PASSWORD = "grc_nexus_desktop_app_local";
const PG_PORT_FALLBACK = 55432;

app.setName("GRC Nexus");
if (process.platform === "win32") {
  app.setAppUserModelId("test.grcnexus.desktop");
}

let mainWindow = null;
let pgInstance = null;
let apiProcess = null;
let webServer = null;
let shuttingDown = false;
let logStream = null;
let logFile = null;
let apiLogTail = [];

function log(message) {
  const line = `[${new Date().toISOString()}] ${message}`;
  if (logStream) {
    logStream.write(`${line}\n`);
  }
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function resourcePath(...parts) {
  return app.isPackaged
    ? path.join(process.resourcesPath, ...parts)
    : path.join(__dirname, "resources", ...parts);
}

function loadingHtml(message) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>GRC Nexus</title>
<style>
  html,body{height:100%;margin:0}
  body{display:flex;align-items:center;justify-content:center;background:#0d1b2a;color:#e6edf3;
    font-family:"Segoe UI",system-ui,sans-serif}
  .box{text-align:center;max-width:460px;padding:32px}
  .mark{width:64px;height:64px;margin:0 auto 20px;border-radius:16px;background:#1b7f5b;
    display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:700;color:#fff}
  h1{font-size:22px;margin:0 0 10px;font-weight:600}
  p{font-size:14px;line-height:1.5;color:#a9b8c6;margin:0}
  .bar{height:3px;margin-top:22px;border-radius:3px;overflow:hidden;background:#1c2f44}
  .bar span{display:block;width:40%;height:100%;background:#2fb383;animation:slide 1.2s ease-in-out infinite}
  @keyframes slide{0%{transform:translateX(-100%)}100%{transform:translateX(350%)}}
</style></head><body><div class="box"><div class="mark">G</div>
<h1>GRC Nexus</h1><p>${message}</p><div class="bar"><span></span></div></div></body></html>`;
}

function configureLogging() {
  const logDir = path.join(app.getPath("userData"), "logs");
  fs.mkdirSync(logDir, { recursive: true });
  logFile = path.join(logDir, "desktop.log");
  logStream = fs.createWriteStream(logFile, { flags: "a" });
}

async function startPostgres(pgDataDir, pgPort) {
  const instance = new EmbeddedPostgres({
    databaseDir: pgDataDir,
    user: "postgres",
    password: PG_PASSWORD,
    port: pgPort,
    persistent: true,
  });

  if (!fs.existsSync(path.join(pgDataDir, "PG_VERSION"))) {
    log(`Initialising PostgreSQL data directory at ${pgDataDir}`);
    await instance.initialise();
  }
  await instance.start();
  log(`PostgreSQL started on 127.0.0.1:${pgPort}`);

  try {
    await instance.createDatabase("grc_nexus");
    log("Created database grc_nexus");
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (!/already exists/i.test(message)) {
      throw error;
    }
  }
  return instance;
}

function startApi({ apiPort, pgPort, dataDir }) {
  const apiRoot = resourcePath("api");
  const apiExe = path.join(apiRoot, "grc-nexus-api.exe");
  if (!fs.existsSync(apiExe)) {
    throw new Error(`The bundled API was not found at ${apiExe}.`);
  }

  const environment = {
    ...process.env,
    APP_ENV: "local",
    AUTH_MODE: "dev",
    LOG_LEVEL: "INFO",
    API_DOCS_ENABLED: "true",
    EMAIL_WORKER_ENABLED: "false",
    INVITATION_REMINDERS_ENABLED: "false",
    EVIDENCE_STORAGE_BACKEND: "local",
    EVIDENCE_STORAGE_PATH: path.join(dataDir, "evidence"),
    MALWARE_SCANNER_BACKEND: "noop",
    AUDIT_SHIPPING_ENABLED: "false",
    DATA_SUBJECT_RETENTION: "false",
    CORS_ORIGINS: `http://127.0.0.1:${apiPort}`,
    APP_PUBLIC_URL: `http://127.0.0.1:${apiPort}`,
    DATABASE_ADMIN_URL: `postgresql+asyncpg://postgres:${PG_PASSWORD}@127.0.0.1:${pgPort}/grc_nexus`,
    DATABASE_URL: `postgresql+asyncpg://grc_nexus_app:${APP_DB_PASSWORD}@127.0.0.1:${pgPort}/grc_nexus`,
    GRC_API_PORT: String(apiPort),
    PYTHONUTF8: "1",
    PYTHONUNBUFFERED: "1",
  };

  const child = spawn(apiExe, [], {
    cwd: dataDir,
    env: environment,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });

  const capture = (chunk) => {
    const text = chunk.toString();
    logStream?.write(text);
    apiLogTail.push(text);
    if (apiLogTail.length > 60) {
      apiLogTail = apiLogTail.slice(-60);
    }
  };
  child.stdout.on("data", capture);
  child.stderr.on("data", capture);
  child.on("exit", (code) => log(`API process exited with code ${code}`));
  return child;
}

async function waitForApi(apiPort, timeoutMs, child) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw new Error(`The bundled API stopped with code ${child.exitCode}.`);
    }
    try {
      const response = await fetch(`http://127.0.0.1:${apiPort}/api/v1/health/ready`, {
        signal: AbortSignal.timeout(2000),
      });
      if (response.ok) {
        return;
      }
    } catch {
      // The API is still starting.
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("Timed out while waiting for the GRC Nexus API.");
}

async function shutdown() {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;
  log("Shutting down");
  if (apiProcess && apiProcess.exitCode === null) {
    apiProcess.kill();
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 3000);
      apiProcess.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });
    });
  }
  if (webServer) {
    await new Promise((resolve) => webServer.close(() => resolve()));
    webServer = null;
  }
  if (pgInstance) {
    try {
      await pgInstance.stop();
    } catch (error) {
      log(`PostgreSQL stop error: ${error instanceof Error ? error.message : String(error)}`);
    }
    pgInstance = null;
  }
  log("Shutdown complete");
  if (logStream) {
    logStream.end();
    logStream = null;
  }
}

async function failStartup(error) {
  const detail = error instanceof Error ? error.message : String(error);
  log(`Startup failed: ${detail}`);
  const tail = apiLogTail.join("").trim();
  const message = [detail, tail ? `\n\n${tail.slice(-1500)}` : "", `\nLog: ${logFile}`]
    .filter(Boolean)
    .join("\n");
  dialog.showErrorBox("GRC Nexus could not start", message);
  await shutdown();
  app.exit(1);
}

async function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 640,
    title: "GRC Nexus",
    backgroundColor: "#0d1b2a",
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.once("ready-to-show", () => mainWindow?.show());
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });
  await mainWindow.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(loadingHtml("Starting local services..."))}`,
  );
}

async function boot() {
  configureLogging();
  log(`Starting GRC Nexus desktop ${app.getVersion()} (packaged=${app.isPackaged})`);

  const dataDir = path.join(app.getPath("userData"), "data");
  const pgDataDir = path.join(dataDir, "postgres");
  fs.mkdirSync(pgDataDir, { recursive: true });

  await createMainWindow();

  const pgPort = (await getFreePort()) || PG_PORT_FALLBACK;
  const apiPort = await getFreePort();
  const webPort = await getFreePort();

  await mainWindow?.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(
      loadingHtml("Preparing the local database. The first start can take up to a minute."),
    )}`,
  );

  pgInstance = await startPostgres(pgDataDir, pgPort);

  await mainWindow?.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(
      loadingHtml("Applying database migrations and demo data..."),
    )}`,
  );

  apiProcess = startApi({ apiPort, pgPort, dataDir });
  await waitForApi(apiPort, 240_000, apiProcess);
  log("API is ready");

  const web = await startWebServer({
    webRoot: resourcePath("web"),
    apiPort,
    port: webPort,
  });
  webServer = web.server;
  log(`Web server listening on ${web.url}`);

  await mainWindow?.loadURL(web.url);
  const localOrigin = new URL(web.url).origin;
  mainWindow?.webContents.on("will-navigate", (event, url) => {
    if (!url.startsWith(localOrigin)) {
      event.preventDefault();
    }
  });
  log("Main window loaded");
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    try {
      await boot();
    } catch (error) {
      await failStartup(error);
    }
  });

  app.on("window-all-closed", () => {
    app.quit();
  });

  app.on("before-quit", (event) => {
    if (!shuttingDown) {
      event.preventDefault();
      void shutdown().finally(() => app.exit(0));
    }
  });
}
