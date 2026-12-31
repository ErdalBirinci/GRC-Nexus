// GRC Nexus desktop shell: starts embedded PostgreSQL, the bundled API and the local web server.
import {
  app,
  BrowserWindow,
  dialog,
  Menu,
  nativeImage,
  Notification,
  shell,
  Tray,
} from "electron";
import EmbeddedPostgres from "embedded-postgres";
import electronUpdater from "electron-updater";
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { startWebServer } from "./server.mjs";

const { autoUpdater } = electronUpdater;

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PG_PASSWORD = "grc_nexus_desktop_local";
const APP_DB_PASSWORD = "grc_nexus_desktop_app_local";
const PREFERRED_WEB_PORT = 17645;
const PREFERRED_API_PORT = 17646;
const DEV_IDENTITY_STORAGE_KEY = "grc-nexus-dev-identity";
const NOTIFICATION_POLL_INTERVAL_MS = 60_000;
const BACKUP_FORMAT = 1;

app.setName("GRC Nexus");
if (process.platform === "win32") {
  app.setAppUserModelId("test.grcnexus.desktop");
}

let mainWindow = null;
let tray = null;
let pgInstance = null;
let apiProcess = null;
let webServer = null;
let shuttingDown = false;
let logStream = null;
let logFile = null;
let apiLogTail = [];
let resolvedApiPort = 0;
let resolvedWebPort = 0;
let resolvedPgPort = 0;
let resolvedWebUrl = "";
let resolvedDataDir = "";
let resolvedPgDataDir = "";
let notificationTimer = null;
let notificationBaselineDone = false;
const seenNotificationIds = new Set();
let updateCheckManual = false;

const cliActions = parseCliActions();
const cliMode = Boolean(cliActions.backupPath || cliActions.restorePath);

function parseCliActions() {
  const result = { backupPath: null, restorePath: null };
  for (const arg of process.argv.slice(1)) {
    if (arg.startsWith("--backup=")) {
      result.backupPath = path.resolve(arg.slice("--backup=".length));
    } else if (arg.startsWith("--restore=")) {
      result.restorePath = path.resolve(arg.slice("--restore=".length));
    }
  }
  return result;
}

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

function isPortAvailable(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.unref();
    server.once("error", () => resolve(false));
    server.listen(port, "127.0.0.1", () => {
      server.close(() => resolve(true));
    });
  });
}

async function getStablePort(preferred) {
  // A stable port keeps the web origin stable, so the chosen development identity,
  // language and theme persist between launches.
  for (let offset = 0; offset < 10; offset += 1) {
    const candidate = preferred + offset;
    if (await isPortAvailable(candidate)) {
      return candidate;
    }
  }
  return getFreePort();
}

function resourcePath(...parts) {
  return app.isPackaged
    ? path.join(process.resourcesPath, ...parts)
    : path.join(__dirname, "resources", ...parts);
}

function appResourcePath(...parts) {
  return app.isPackaged
    ? path.join(process.resourcesPath, "app", ...parts)
    : path.join(__dirname, ...parts);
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

function configFilePath() {
  return path.join(app.getPath("userData"), "config.json");
}

const CONFIG_TEMPLATE = {
  authMode: "dev",
  oidc: {
    issuerUrl: "",
    clientId: "",
    clientSecret: "",
    scopes: "openid profile email",
    redirectUri: "",
  },
};

function ensureConfigTemplate() {
  const file = configFilePath();
  if (!fs.existsSync(file)) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, `${JSON.stringify(CONFIG_TEMPLATE, null, 2)}\n`, "utf8");
  }
  return file;
}

function loadDesktopConfig() {
  const file = configFilePath();
  if (!fs.existsSync(file)) {
    return { authMode: "dev", oidc: null };
  }
  try {
    const parsed = JSON.parse(fs.readFileSync(file, "utf8"));
    const authMode = parsed?.authMode === "oidc" ? "oidc" : "dev";
    if (authMode !== "oidc") {
      return { authMode: "dev", oidc: null };
    }
    const oidc = parsed?.oidc ?? {};
    const issuerUrl = typeof oidc.issuerUrl === "string" ? oidc.issuerUrl.trim() : "";
    const clientId = typeof oidc.clientId === "string" ? oidc.clientId.trim() : "";
    const clientSecret = typeof oidc.clientSecret === "string" ? oidc.clientSecret.trim() : "";
    const scopes =
      typeof oidc.scopes === "string" && oidc.scopes.trim()
        ? oidc.scopes.trim()
        : "openid profile email";
    const redirectUriOverride =
      typeof oidc.redirectUri === "string" ? oidc.redirectUri.trim() : "";
    if (!issuerUrl || !clientId || !clientSecret) {
      log(
        "config.json requests authMode=oidc but issuerUrl, clientId or clientSecret is missing; using the development identity selector.",
      );
      return { authMode: "dev", oidc: null };
    }
    return {
      authMode: "oidc",
      oidc: { issuerUrl, clientId, clientSecret, scopes, redirectUriOverride },
    };
  } catch (error) {
    log(
      `config.json could not be read (${error instanceof Error ? error.message : String(error)}); using the development identity selector.`,
    );
    return { authMode: "dev", oidc: null };
  }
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

function buildApiEnvironment({ apiPort, pgPort, dataDir, webUrl, desktopConfig }) {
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
    CORS_ORIGINS: webUrl,
    APP_PUBLIC_URL: webUrl,
    SESSION_COOKIE_SECURE: "false",
    DATABASE_ADMIN_URL: `postgresql+asyncpg://postgres:${PG_PASSWORD}@127.0.0.1:${pgPort}/grc_nexus`,
    DATABASE_URL: `postgresql+asyncpg://grc_nexus_app:${APP_DB_PASSWORD}@127.0.0.1:${pgPort}/grc_nexus`,
    GRC_API_PORT: String(apiPort),
    PYTHONUTF8: "1",
    PYTHONUNBUFFERED: "1",
  };

  for (const key of Object.keys(environment)) {
    if (key.startsWith("OIDC_") || key === "AUTH_MODE") {
      delete environment[key];
      if (key === "AUTH_MODE") {
        environment.AUTH_MODE = "dev";
      }
    }
  }

  if (desktopConfig?.authMode === "oidc" && desktopConfig.oidc) {
    const { oidc } = desktopConfig;
    environment.AUTH_MODE = "oidc";
    environment.OIDC_ISSUER_URL = oidc.issuerUrl;
    environment.OIDC_CLIENT_ID = oidc.clientId;
    environment.OIDC_CLIENT_SECRET = oidc.clientSecret;
    environment.OIDC_SCOPES = oidc.scopes;
    environment.OIDC_REDIRECT_URI =
      oidc.redirectUriOverride || `http://127.0.0.1:${resolvedWebPort}/api/v1/auth/oidc/callback`;
  }
  return environment;
}

function startApi({ apiPort, pgPort, dataDir, webUrl, desktopConfig }) {
  const apiRoot = resourcePath("api");
  const apiExe = path.join(apiRoot, "grc-nexus-api.exe");
  if (!fs.existsSync(apiExe)) {
    throw new Error(`The bundled API was not found at ${apiExe}.`);
  }

  const environment = buildApiEnvironment({ apiPort, pgPort, dataDir, webUrl, desktopConfig });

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

async function startServices() {
  const desktopConfig = loadDesktopConfig();
  if (desktopConfig.authMode === "oidc") {
    log("Authentication mode: OIDC (config.json)");
  }
  resolvedPgPort = resolvedPgPort || (await getFreePort());
  pgInstance = await startPostgres(resolvedPgDataDir, resolvedPgPort);
  apiProcess = startApi({
    apiPort: resolvedApiPort,
    pgPort: resolvedPgPort,
    dataDir: resolvedDataDir,
    webUrl: resolvedWebUrl,
    desktopConfig,
  });
  await waitForApi(resolvedApiPort, 240_000, apiProcess);
  log("API is ready");
}

function pgCtlPath() {
  const modulesRoot = app.isPackaged
    ? path.join(process.resourcesPath, "app", "node_modules")
    : path.join(__dirname, "node_modules");
  const candidate = path.join(
    modulesRoot,
    "@embedded-postgres",
    "windows-x64",
    "native",
    "bin",
    process.platform === "win32" ? "pg_ctl.exe" : "pg_ctl",
  );
  return fs.existsSync(candidate) ? candidate : null;
}

function stopPostgresCleanly(pgDataDir) {
  // embedded-postgres stops PostgreSQL with taskkill on Windows. Prefer a checkpointed
  // shutdown so backups and restarts never depend on crash recovery.
  const pgCtl = pgCtlPath();
  if (!pgCtl || !fs.existsSync(path.join(pgDataDir, "postmaster.pid"))) {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    const child = spawn(pgCtl, ["stop", "-D", pgDataDir, "-m", "fast", "-w", "-t", "30"], {
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stderr = "";
    child.stderr?.on("data", (chunk) => {
      stderr += chunk.toString();
    });
    child.on("error", () => resolve(false));
    child.on("exit", (code) => {
      if (code !== 0) {
        log(`pg_ctl stop failed (code ${code}): ${stderr.trim().slice(-300)}`);
      }
      resolve(code === 0);
    });
  });
}

async function stopServices() {
  if (apiProcess && apiProcess.exitCode === null) {
    apiProcess.kill();
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 5000);
      apiProcess.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });
    });
  }
  apiProcess = null;
  if (pgInstance) {
    const stoppedCleanly = await stopPostgresCleanly(resolvedPgDataDir);
    if (!stoppedCleanly) {
      try {
        await pgInstance.stop();
      } catch (error) {
        log(`PostgreSQL stop error: ${error instanceof Error ? error.message : String(error)}`);
      }
    }
    pgInstance = null;
  }
}

function stopNotificationPolling() {
  if (notificationTimer) {
    clearInterval(notificationTimer);
    notificationTimer = null;
  }
}

async function shutdown() {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;
  log("Shutting down");
  stopNotificationPolling();
  await stopServices();
  if (webServer) {
    await new Promise((resolve) => webServer.close(() => resolve()));
    webServer = null;
  }
  if (tray) {
    tray.destroy();
    tray = null;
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
  if (!cliMode) {
    dialog.showErrorBox("GRC Nexus could not start", message);
  }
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
    autoHideMenuBar: false,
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

function runPowerShell(script) {
  return new Promise((resolve, reject) => {
    const child = spawn(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
      { windowsHide: true, stdio: ["ignore", "pipe", "pipe"] },
    );
    let stderr = "";
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
    });
    child.on("error", reject);
    child.on("exit", (code) => {
      if (code === 0) {
        resolve();
      } else {
        reject(new Error(`PowerShell failed with code ${code}: ${stderr.trim().slice(-500)}`));
      }
    });
  });
}

function psQuote(value) {
  return `'${String(value).replace(/'/g, "''")}'`;
}

function compressDirectory(sourceDir, zipPath) {
  const script = `Compress-Archive -Path ${psQuote(path.join(sourceDir, "*"))} -DestinationPath ${psQuote(zipPath)} -Force`;
  return runPowerShell(script);
}

function expandZip(zipPath, destinationDir) {
  const script = `Expand-Archive -LiteralPath ${psQuote(zipPath)} -DestinationPath ${psQuote(destinationDir)} -Force`;
  return runPowerShell(script);
}

async function reloadMainWindow() {
  if (!mainWindow || !resolvedWebUrl) {
    return;
  }
  try {
    await mainWindow.loadURL(resolvedWebUrl);
  } catch (error) {
    log(`Window reload failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

async function backupData(targetPath, { reload = true } = {}) {
  const evidenceDir = path.join(resolvedDataDir, "evidence");
  log(`Starting backup to ${targetPath}`);
  await stopServices();
  const stagingDir = fs.mkdtempSync(path.join(os.tmpdir(), "grc-nexus-backup-"));
  try {
    fs.cpSync(resolvedPgDataDir, path.join(stagingDir, "postgres"), { recursive: true });
    if (fs.existsSync(evidenceDir)) {
      fs.cpSync(evidenceDir, path.join(stagingDir, "evidence"), { recursive: true });
    }
    fs.writeFileSync(
      path.join(stagingDir, "manifest.json"),
      `${JSON.stringify(
        {
          format: BACKUP_FORMAT,
          app: "GRC Nexus",
          appVersion: app.getVersion(),
          createdAt: new Date().toISOString(),
          includes: ["postgres", "evidence"],
        },
        null,
        2,
      )}\n`,
      "utf8",
    );
    fs.mkdirSync(path.dirname(targetPath), { recursive: true });
    await compressDirectory(stagingDir, targetPath);
    log(`Backup complete: ${targetPath}`);
  } finally {
    fs.rmSync(stagingDir, { recursive: true, force: true });
    await startServices();
    if (reload) {
      await reloadMainWindow();
    }
  }
}

async function restoreData(sourcePath, { reload = true } = {}) {
  if (!fs.existsSync(sourcePath)) {
    throw new Error(`Backup file not found: ${sourcePath}`);
  }
  log(`Starting restore from ${sourcePath}`);
  const stagingDir = fs.mkdtempSync(path.join(os.tmpdir(), "grc-nexus-restore-"));
  await expandZip(sourcePath, stagingDir);
  const restoredPg = path.join(stagingDir, "postgres");
  if (!fs.existsSync(path.join(restoredPg, "PG_VERSION"))) {
    fs.rmSync(stagingDir, { recursive: true, force: true });
    throw new Error("The selected file is not a GRC Nexus backup (postgres/PG_VERSION missing).");
  }
  const restoredEvidence = path.join(stagingDir, "evidence");
  await stopServices();
  try {
    fs.rmSync(resolvedPgDataDir, { recursive: true, force: true });
    fs.cpSync(restoredPg, resolvedPgDataDir, { recursive: true });
    const evidenceDir = path.join(resolvedDataDir, "evidence");
    fs.rmSync(evidenceDir, { recursive: true, force: true });
    if (fs.existsSync(restoredEvidence)) {
      fs.cpSync(restoredEvidence, evidenceDir, { recursive: true });
    }
    log("Restored database and evidence files");
  } finally {
    fs.rmSync(stagingDir, { recursive: true, force: true });
    await startServices();
    if (reload) {
      await reloadMainWindow();
    }
  }
}

async function handleBackupMenu() {
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  const result = await dialog.showSaveDialog(mainWindow ?? undefined, {
    title: "Back up GRC Nexus data",
    defaultPath: path.join(app.getPath("documents"), `grc-nexus-backup-${stamp}.zip`),
    filters: [{ name: "GRC Nexus backup", extensions: ["zip"] }],
  });
  if (result.canceled || !result.filePath) {
    return;
  }
  try {
    await backupData(result.filePath);
    dialog.showMessageBox(mainWindow ?? undefined, {
      type: "info",
      title: "Backup complete",
      message: "GRC Nexus data was backed up.",
      detail: result.filePath,
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    log(`Backup failed: ${detail}`);
    dialog.showErrorBox("Backup failed", detail);
  }
}

async function handleRestoreMenu() {
  const result = await dialog.showOpenDialog(mainWindow ?? undefined, {
    title: "Restore GRC Nexus data",
    properties: ["openFile"],
    filters: [{ name: "GRC Nexus backup", extensions: ["zip"] }],
  });
  if (result.canceled || result.filePaths.length === 0) {
    return;
  }
  const sourcePath = result.filePaths[0];
  const confirmation = await dialog.showMessageBox(mainWindow ?? undefined, {
    type: "warning",
    buttons: ["Cancel", "Restore"],
    defaultId: 0,
    cancelId: 0,
    title: "Restore GRC Nexus data",
    message: "Restore data from this backup?",
    detail: "The current local database and evidence files will be replaced.",
  });
  if (confirmation.response !== 1) {
    return;
  }
  try {
    await restoreData(sourcePath);
    dialog.showMessageBox(mainWindow ?? undefined, {
      type: "info",
      title: "Restore complete",
      message: "GRC Nexus data was restored.",
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    log(`Restore failed: ${detail}`);
    dialog.showErrorBox("Restore failed", detail);
  }
}

function checkForUpdates({ manual = false } = {}) {
  if (!app.isPackaged) {
    if (manual) {
      dialog.showMessageBox(mainWindow ?? undefined, {
        type: "info",
        title: "Updates",
        message: "Update checks are available in the installed app only.",
      });
    }
    return;
  }
  updateCheckManual = manual;
  log(`Checking for updates (manual=${manual})`);
  autoUpdater.checkForUpdates().catch((error) => {
    const detail = error instanceof Error ? error.message : String(error);
    log(`Update check failed: ${detail}`);
    if (manual) {
      dialog.showMessageBox(mainWindow ?? undefined, {
        type: "warning",
        title: "Update check failed",
        message: "GRC Nexus could not check for updates.",
        detail,
      });
    }
  });
}

function configureUpdater() {
  autoUpdater.autoDownload = false;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.on("update-not-available", () => {
    log("No update available");
    if (updateCheckManual) {
      updateCheckManual = false;
      dialog.showMessageBox(mainWindow ?? undefined, {
        type: "info",
        title: "Updates",
        message: "GRC Nexus is up to date.",
      });
    }
  });
  autoUpdater.on("update-available", (info) => {
    log(`Update available: ${info?.version ?? "unknown"}`);
    if (!info) {
      return;
    }
    const answer = dialog.showMessageBoxSync(mainWindow ?? undefined, {
      type: "info",
      buttons: ["Cancel", "Download"],
      defaultId: 1,
      cancelId: 0,
      title: "Update available",
      message: `GRC Nexus ${info.version} is available.`,
      detail: "Download the update now? It installs when the app restarts.",
    });
    if (answer === 1) {
      autoUpdater.downloadUpdate().catch((error) => {
        const detail = error instanceof Error ? error.message : String(error);
        log(`Update download failed: ${detail}`);
        dialog.showErrorBox("Update download failed", detail);
      });
    }
  });
  autoUpdater.on("update-downloaded", (info) => {
    log(`Update downloaded: ${info?.version ?? "unknown"}`);
    const answer = dialog.showMessageBoxSync(mainWindow ?? undefined, {
      type: "info",
      buttons: ["Later", "Restart now"],
      defaultId: 1,
      cancelId: 0,
      title: "Update ready",
      message: "The update was downloaded.",
      detail: "Restart GRC Nexus to install it.",
    });
    if (answer === 1) {
      autoUpdater.quitAndInstall();
    }
  });
  autoUpdater.on("error", (error) => {
    const detail = error instanceof Error ? error.message : String(error);
    log(`Updater error: ${detail}`);
    if (updateCheckManual) {
      updateCheckManual = false;
      dialog.showMessageBox(mainWindow ?? undefined, {
        type: "warning",
        title: "Update check failed",
        message: "GRC Nexus could not check for updates.",
        detail,
      });
    }
  });
}

function showMainWindow() {
  if (!mainWindow) {
    return;
  }
  if (mainWindow.isMinimized()) {
    mainWindow.restore();
  }
  mainWindow.show();
  mainWindow.focus();
}

function createTray() {
  try {
    const iconFile = app.isPackaged
      ? path.join(process.resourcesPath, "icon.png")
      : appResourcePath("build", "icon.png");
    if (!fs.existsSync(iconFile)) {
      log("Tray icon not found; skipping tray");
      return;
    }
    const image = nativeImage.createFromPath(iconFile).resize({ width: 16, height: 16 });
    tray = new Tray(image);
    tray.setToolTip("GRC Nexus");
    tray.setContextMenu(
      Menu.buildFromTemplate([
        { label: "Open GRC Nexus", click: showMainWindow },
        { type: "separator" },
        {
          label: "Quit",
          click: () => {
            app.quit();
          },
        },
      ]),
    );
    tray.on("click", showMainWindow);
  } catch (error) {
    log(`Tray setup failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

function createMenu() {
  const template = [
    {
      label: "Data",
      submenu: [
        { label: "Back up data...", click: () => void handleBackupMenu() },
        { label: "Restore data...", click: () => void handleRestoreMenu() },
        { type: "separator" },
        { label: "Open settings file (config.json)", click: () => shell.openPath(ensureConfigTemplate()) },
        { type: "separator" },
        { label: "Quit", role: "quit" },
      ],
    },
    {
      label: "View",
      submenu: [
        { label: "Reload", role: "reload" },
        { label: "Zoom in", role: "zoomIn" },
        { label: "Zoom out", role: "zoomOut" },
        { label: "Reset zoom", role: "resetZoom" },
        { type: "separator" },
        { label: "Toggle developer tools", role: "toggleDevTools" },
      ],
    },
    {
      label: "Help",
      submenu: [
        { label: "Check for updates", click: () => checkForUpdates({ manual: true }) },
        { label: "Open data folder", click: () => shell.openPath(app.getPath("userData")) },
        { label: "Open log file", click: () => shell.openPath(logFile ?? app.getPath("userData")) },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function pollNotifications() {
  if (!mainWindow || !resolvedApiPort || shuttingDown) {
    return;
  }
  if (typeof Notification.isSupported === "function" && !Notification.isSupported()) {
    return;
  }
  try {
    const identity = await mainWindow.webContents.executeJavaScript(
      `window.localStorage.getItem(${JSON.stringify(DEV_IDENTITY_STORAGE_KEY)})`,
    );
    if (!identity || typeof identity !== "string") {
      return;
    }
    const apiBase = `http://127.0.0.1:${resolvedApiPort}/api/v1`;
    const headers = { Accept: "application/json", "X-Dev-User": identity };
    const orgResponse = await fetch(`${apiBase}/organizations`, {
      headers,
      signal: AbortSignal.timeout(4000),
    });
    if (!orgResponse.ok) {
      return;
    }
    const organizations = await orgResponse.json();
    const organizationId = organizations?.items?.[0]?.id;
    if (!organizationId) {
      return;
    }
    const params = new URLSearchParams({
      organization_id: organizationId,
      unread_only: "true",
      limit: "10",
    });
    const response = await fetch(`${apiBase}/notifications?${params.toString()}`, {
      headers,
      signal: AbortSignal.timeout(4000),
    });
    if (!response.ok) {
      return;
    }
    const payload = await response.json();
    const items = Array.isArray(payload?.items) ? payload.items : [];
    if (!notificationBaselineDone) {
      for (const item of items) {
        seenNotificationIds.add(item.id);
      }
      notificationBaselineDone = true;
      return;
    }
    for (const item of items) {
      if (seenNotificationIds.has(item.id)) {
        continue;
      }
      seenNotificationIds.add(item.id);
      const notification = new Notification({
        title: typeof item.title === "string" ? item.title : "GRC Nexus",
        body: typeof item.body === "string" ? item.body : "",
      });
      notification.on("click", () => {
        showMainWindow();
        if (typeof item.link_path === "string" && item.link_path.startsWith("/") && resolvedWebUrl) {
          void mainWindow?.loadURL(`${resolvedWebUrl}${item.link_path}`);
        }
      });
      notification.show();
    }
  } catch (error) {
    log(`Notification poll failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

function startNotificationPolling() {
  stopNotificationPolling();
  notificationBaselineDone = false;
  void pollNotifications();
  notificationTimer = setInterval(() => void pollNotifications(), NOTIFICATION_POLL_INTERVAL_MS);
}

async function runCliActionIfRequested() {
  if (cliActions.backupPath) {
    await backupData(cliActions.backupPath, { reload: false });
    log("CLI backup finished");
    return true;
  }
  if (cliActions.restorePath) {
    await restoreData(cliActions.restorePath, { reload: false });
    log("CLI restore finished");
    return true;
  }
  return false;
}

async function boot() {
  configureLogging();
  log(`Starting GRC Nexus desktop ${app.getVersion()} (packaged=${app.isPackaged})`);

  resolvedDataDir = path.join(app.getPath("userData"), "data");
  resolvedPgDataDir = path.join(resolvedDataDir, "postgres");
  fs.mkdirSync(resolvedPgDataDir, { recursive: true });

  await createMainWindow();

  resolvedApiPort = await getStablePort(PREFERRED_API_PORT);
  resolvedWebPort = await getStablePort(PREFERRED_WEB_PORT);
  resolvedWebUrl = `http://127.0.0.1:${resolvedWebPort}`;
  log(`Selected ports: api=${resolvedApiPort} web=${resolvedWebPort}`);

  await mainWindow?.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(
      loadingHtml("Preparing the local database. The first start can take up to a minute."),
    )}`,
  );

  resolvedPgPort = (await getFreePort()) || 55432;
  pgInstance = await startPostgres(resolvedPgDataDir, resolvedPgPort);

  await mainWindow?.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(
      loadingHtml("Applying database migrations and demo data..."),
    )}`,
  );

  const desktopConfig = loadDesktopConfig();
  if (desktopConfig.authMode === "oidc") {
    log("Authentication mode: OIDC (config.json)");
  }
  apiProcess = startApi({
    apiPort: resolvedApiPort,
    pgPort: resolvedPgPort,
    dataDir: resolvedDataDir,
    webUrl: resolvedWebUrl,
    desktopConfig,
  });
  await waitForApi(resolvedApiPort, 240_000, apiProcess);
  log("API is ready");

  const web = await startWebServer({
    webRoot: resourcePath("web"),
    apiPort: resolvedApiPort,
    port: resolvedWebPort,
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

  if (cliMode) {
    const handled = await runCliActionIfRequested();
    if (handled) {
      await shutdown();
      app.exit(0);
      return;
    }
  }

  createMenu();
  createTray();
  configureUpdater();
  startNotificationPolling();
  if (app.isPackaged) {
    setTimeout(() => checkForUpdates({ manual: false }), 20_000);
  }
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    showMainWindow();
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
