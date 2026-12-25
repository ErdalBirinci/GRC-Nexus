import { spawn, spawnSync } from "node:child_process";
import net from "node:net";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(scriptDir, "..");
export const apiDir = path.resolve(webDir, "..", "api");

const processes = new Map();
const logs = new Map();
const servers = new Map();

export function startProcess(name, command, args, options) {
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
  if (!child?.pid || child.exitCode !== null || child.signalCode !== null) {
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

function stopAllServers() {
  for (const [name, { server, sockets }] of servers.entries()) {
    for (const socket of sockets) {
      socket.destroy();
    }
    server.close();
    servers.delete(name);
  }
}

export async function runSmoke(main) {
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
    stopAllServers();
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

export function runUv(...args) {
  return runCommand("uv", ["run", ...args], { cwd: apiDir });
}

export function getFreePort() {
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

export function startSmtpSink() {
  const messages = [];
  const sockets = new Set();
  const server = net.createServer((socket) => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
    socket.on("error", () => {});
    socket.setEncoding("utf8");
    socket.write("220 localhost ESMTP smoke\r\n");
    let buffer = "";
    let inData = false;
    let data = "";
    socket.on("data", (chunk) => {
      buffer += chunk;
      let index = buffer.indexOf("\r\n");
      while (index !== -1) {
        const line = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        if (inData) {
          if (line === ".") {
            inData = false;
            messages.push(data);
            data = "";
            socket.write("250 2.0.0 Message accepted\r\n");
          } else {
            data += `${line.startsWith("..") ? line.slice(1) : line}\r\n`;
          }
          index = buffer.indexOf("\r\n");
          continue;
        }
        const upper = line.toUpperCase();
        if (upper.startsWith("EHLO") || upper.startsWith("HELO")) {
          socket.write("250-localhost\r\n250 OK\r\n");
        } else if (upper.startsWith("DATA")) {
          inData = true;
          socket.write("354 End data with <CR><LF>.<CR><LF>\r\n");
        } else if (upper.startsWith("QUIT")) {
          socket.write("221 Bye\r\n");
          socket.end();
        } else {
          socket.write("250 OK\r\n");
        }
        index = buffer.indexOf("\r\n");
      }
    });
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (!address || typeof address !== "object") {
        reject(new Error("Could not bind the local SMTP sink."));
        return;
      }
      servers.set(`smtp-${address.port}`, { server, sockets });
      resolve({ port: address.port, messages });
    });
  });
}

export async function waitForHttp(url, name, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "";
  while (Date.now() < deadline) {
    const child = processes.get(name);
    if (child && (child.exitCode !== null || child.signalCode !== null)) {
      throw new Error(`${name} exited before becoming ready.\n${logs.get(name) ?? ""}`);
    }
    try {
      const response = await fetch(url, {
        signal: AbortSignal.timeout(Math.max(1, deadline - Date.now())),
      });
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

export async function jsonRequest(url, options = {}) {
  const response = await fetch(url, options);
  const text = await response.text();
  if (!response.ok) {
    throw new Error(
      `Request failed: ${options.method ?? "GET"} ${url} -> ${response.status}: ${text.slice(0, 500)}`,
    );
  }
  return JSON.parse(text);
}

export function startApi(name, port, extraEnv) {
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

export function startWeb(name, port, extraEnv = {}) {
  startProcess(
    name,
    process.execPath,
    [
      path.join(webDir, "node_modules", "vite", "bin", "vite.js"),
      "--port",
      String(port),
      "--strictPort",
      "--bypass-lock",
    ],
    {
      cwd: webDir,
      env: {
        ...process.env,
        ...extraEnv,
      },
    },
  );
}
