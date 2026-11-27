import { app, dialog } from "electron";
import { spawn, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";

export interface BackendConnection {
  url: string;
  token: string;
}

export class BackendProcess {
  private child?: ChildProcess;
  private closing = false;

  async start(origin: string): Promise<BackendConnection> {
    if (!app.isPackaged && process.env.NODEGLASS_BACKEND_URL) {
      const url = new URL(process.env.NODEGLASS_BACKEND_URL);
      if (url.hostname !== "127.0.0.1" || url.protocol !== "http:" || !process.env.NODEGLASS_TOKEN)
        throw new Error("Invalid development backend configuration");
      return { url: url.origin, token: process.env.NODEGLASS_TOKEN };
    }
    const token = randomBytes(32).toString("hex");
    const root = resolve(__dirname, "../..");
    const executable = app.isPackaged
      ? join(process.resourcesPath, "backend", process.platform === "win32" ? "nodeglass-backend.exe" : "nodeglass-backend")
      : process.env.NODEGLASS_PYTHON || join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
    let diagnostics = "";
    this.child = spawn(executable, app.isPackaged ? [] : ["-m", "backend.entry"], {
      cwd: app.isPackaged ? app.getPath("userData") : root,
      env: { ...process.env, NODEGLASS_TOKEN: token, PYTHONFAULTHANDLER: "1",
        NODEGLASS_DATA_DIR: app.getPath("userData"), NODEGLASS_ORIGIN: origin },
      stdio: ["ignore", "pipe", "pipe"], windowsHide: true,
    });
    this.child.stderr?.on("data", (data) => {
      const message = String(data).replaceAll(token, "[redacted]");
      diagnostics = (diagnostics + message).slice(-8000);
      console.error(message);
    });
    const port = await this.readPort(this.child);
    this.child.once("exit", (code, signal) => {
      if (!this.closing) dialog.showErrorBox("Backend stopped",
        "The local analysis server stopped. Restart Nodeglass to reconnect.\n\n" +
        (signal ? `Signal: ${signal}` : `Exit code: ${code}`) +
        (diagnostics ? `\n\n${diagnostics.slice(-2000)}` : ""));
    });
    return { url: `http://127.0.0.1:${port}`, token };
  }

  private readPort(child: ChildProcess): Promise<number> {
    return new Promise((accept, reject) => {
      const timer = setTimeout(() => reject(new Error("Backend startup timed out")), 20000);
      const lines = createInterface({ input: child.stdout! });
      lines.once("line", (line) => {
        clearTimeout(timer);
        try {
          const data = JSON.parse(line);
          if (data.protocol !== 1 || !Number.isInteger(data.port) || data.port < 1 || data.port > 65535)
            throw new Error("Invalid backend handshake");
          accept(data.port);
        } catch (error) { reject(error); }
      });
      child.once("error", (error) => { clearTimeout(timer); reject(error); });
      child.once("exit", () => { clearTimeout(timer); reject(new Error("Backend exited during startup")); });
    });
  }

  stop(onStopped: () => void): boolean {
    if (this.closing) return false;
    this.closing = true;
    if (!this.child || this.child.exitCode !== null || this.child.signalCode !== null) return false;
    const processToStop = this.child;
    const timer = setTimeout(() => processToStop.kill("SIGKILL"), 3000);
    processToStop.once("exit", () => { clearTimeout(timer); onStopped(); });
    processToStop.kill("SIGTERM");
    return true;
  }
}
