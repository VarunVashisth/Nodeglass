import { app, BrowserWindow, dialog, ipcMain, protocol, net } from "electron";
import { join, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { BackendProcess, type BackendConnection } from "./backend-process";

protocol.registerSchemesAsPrivileged([
  {
    scheme: "nodeglass",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
    },
  },
]);
let window: BrowserWindow | undefined;
let connection: BackendConnection;
const backendProcess = new BackendProcess();
const devOrigin = "http://127.0.0.1:5173";
const origin = app.isPackaged ? "nodeglass://app" : devOrigin;

function trusted(event: Electron.IpcMainInvokeEvent) {
  const url = event.senderFrame?.url;
  if (
    !window ||
    event.sender !== window.webContents ||
    !url ||
    new URL(url).origin !== new URL(origin).origin ||
    !url.startsWith(origin + "/")
  ) {
    throw new Error("Untrusted IPC sender");
  }
}

app.whenReady().then(async () => {
  try {
    if (app.isPackaged) {
      const root = resolve(__dirname, "../dist");
      protocol.handle("nodeglass", (request) => {
        const url = new URL(request.url);
        const path = resolve(
          root,
          "." +
            decodeURIComponent(
              url.pathname === "/" ? "/index.html" : url.pathname,
            ),
        );
        if (url.host !== "app" || !path.startsWith(root + sep))
          return new Response("Forbidden", { status: 403 });
        return net.fetch(pathToFileURL(path).toString());
      });
    }
    connection = await backendProcess.start(origin);
    let ready = false;
    for (let i = 0; i < 100; i++) {
      try {
        const response = await fetch(connection.url + "/health", {
          headers: { Authorization: `Bearer ${connection.token}` },
        });
        if (response.ok) {
          ready = true;
          break;
        }
      } catch {
        /* wait for uvicorn */
      }
      await new Promise((r) => setTimeout(r, 100));
    }
    if (!ready) throw new Error("Backend health check failed");
    ipcMain.handle("connection", (event) => {
      trusted(event);
      return connection;
    });
    ipcMain.handle("choose-repository", async (event) => {
      trusted(event);
      const selected = await dialog.showOpenDialog(window!, {
        properties: ["openDirectory"],
      });
      if (selected.canceled) return null;
      const response = await fetch(connection.url + "/api/projects/open", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${connection.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ path: selected.filePaths[0] }),
      });
      const result = await response.json();
      if (!response.ok)
        throw new Error(result.detail || "Could not open repository");
      return result;
    });
    window = new BrowserWindow({
      width: 1450,
      height: 940,
      minWidth: 1000,
      minHeight: 650,
      backgroundColor: "#101216",
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        preload: join(__dirname, "preload.js"),
      },
    });
    window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    window.webContents.on("will-navigate", (event, url) => {
      if (url !== origin + "/") event.preventDefault();
    });
    window.webContents.on("will-attach-webview", (event) =>
      event.preventDefault(),
    );
    await window.loadURL(origin + "/");
  } catch (error) {
    dialog.showErrorBox("Nodeglass could not start", String(error));
    app.quit();
  }
});
app.on("window-all-closed", () => app.quit());
app.on("before-quit", (event) => {
  if (backendProcess.stop(() => app.quit())) {
    event.preventDefault();
  }
});
