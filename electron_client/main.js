"use strict";

const { app, BrowserWindow, WebContentsView, ipcMain, dialog, shell, Menu } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");

const IS_DEV = process.argv.includes("--dev");
const CLI_DEFAULT_LANG = (() => {
  const idx = process.argv.indexOf("--lang");
  if (idx !== -1 && process.argv[idx + 1]) {
    const v = String(process.argv[idx + 1]).toLowerCase();
    if (v === "en" || v === "zh") return v;
  }
  return "";
})();
const REPO_ROOT = resolveRepoRoot();

let mainWindow = null;
let pyProc = null;
let apiConfig = null; // { host, port, token, baseUrl, version }
let isQuitting = false;

// studioKey -> { view: WebContentsView, url: string, port: number, zoom: number }
const studioViews = new Map();
let activeStudioKey = null;
let lastStudioBounds = { x: 92, y: 46, width: 1200, height: 760 };

function resolveRepoRoot() {
  const candidates = [
    path.resolve(__dirname, ".."),
    path.resolve(process.resourcesPath || "", ".."),
    process.cwd(),
  ];
  for (const c of candidates) {
    if (c && fs.existsSync(path.join(c, "scripts", "launcher_api.py"))) {
      return c;
    }
  }
  return path.resolve(__dirname, "..");
}

function findPythonExecutable() {
  const candidates = [
    path.join(REPO_ROOT, "runtime", "python.exe"),
    "C:\\Python312\\python.exe",
    "python",
  ];
  for (const c of candidates) {
    if (c === "python" || fs.existsSync(c)) {
      return c;
    }
  }
  return "python";
}

function startPythonBackend() {
  return new Promise((resolve, reject) => {
    const pyExe = findPythonExecutable();
    const apiScript = path.join(REPO_ROOT, "scripts", "launcher_api.py");
    if (!fs.existsSync(apiScript)) {
      reject(new Error(`找不到后端脚本: ${apiScript}`));
      return;
    }

    const args = ["-u", apiScript, "--port", "0", "--parent-pid", String(process.pid)];
    const child = spawn(pyExe, args, {
      cwd: REPO_ROOT,
      windowsHide: true,
      env: {
        ...process.env,
        PYTHONUTF8: "1",
        PYTHONIOENCODING: "utf-8",
      },
      stdio: ["ignore", "pipe", "pipe"],
    });
    pyProc = child;

    let settled = false;
    let buf = "";
    let stderrTail = "";

    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        reject(new Error(`Python 后端启动超时 (15s)\n${stderrTail}`));
      }
    }, 15000);

    child.stdout.on("data", (chunk) => {
      buf += chunk.toString("utf-8");
      const lines = buf.split(/\r?\n/);
      buf = lines.pop() || "";
      for (const line of lines) {
        const idx = line.indexOf("YYH_API_READY:");
        if (idx !== -1 && !settled) {
          try {
            const payload = JSON.parse(line.slice(idx + "YYH_API_READY:".length));
            settled = true;
            clearTimeout(timer);
            apiConfig = {
              ...payload,
              baseUrl: `http://${payload.host}:${payload.port}`,
            };
            resolve(apiConfig);
          } catch (err) {
            settled = true;
            clearTimeout(timer);
            reject(err);
          }
        }
      }
    });

    child.stderr.on("data", (chunk) => {
      stderrTail = (stderrTail + chunk.toString("utf-8")).slice(-2000);
      if (IS_DEV) process.stderr.write(chunk);
    });

    child.on("exit", (code) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(new Error(`Python 后端提前退出 (code=${code})\n${stderrTail}`));
      }
    });

    child.on("error", (err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(err);
      }
    });
  });
}

function apiPost(apiPath, bodyObj) {
  return new Promise((resolve, reject) => {
    if (!apiConfig) {
      reject(new Error("Backend not initialized"));
      return;
    }
    const data = Buffer.from(JSON.stringify(bodyObj || {}), "utf-8");
    const req = http.request(
      {
        hostname: apiConfig.host,
        port: apiConfig.port,
        path: apiPath,
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": data.length,
          "X-YYH-Token": apiConfig.token,
        },
        timeout: 15000,
      },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          try {
            resolve(JSON.parse(Buffer.concat(chunks).toString("utf-8")));
          } catch (e) {
            reject(e);
          }
        });
      }
    );
    req.on("error", reject);
    req.on("timeout", () => {
      req.destroy(new Error("API request timed out"));
    });
    req.write(data);
    req.end();
  });
}

function computeStudioBounds(hint) {
  if (!mainWindow || mainWindow.isDestroyed()) return lastStudioBounds;
  const [cw, ch] = mainWindow.getContentSize();
  const x = Math.max(0, Math.round(hint?.x ?? lastStudioBounds.x ?? 92));
  const y = Math.max(0, Math.round(hint?.y ?? lastStudioBounds.y ?? 46));
  const width = Math.max(320, Math.round(hint?.width ?? (cw - x)));
  const height = Math.max(240, Math.round(hint?.height ?? (ch - y)));
  lastStudioBounds = { x, y, width, height };
  return lastStudioBounds;
}

function attachStudioView(studioKey, boundsHint) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const entry = studioViews.get(studioKey);
  if (!entry) return;

  // Hide any previously shown studio view without destroying its renderer state
  for (const [k, item] of studioViews.entries()) {
    if (k !== studioKey) {
      try {
        mainWindow.contentView.removeChildView(item.view);
      } catch (_) {}
    }
  }

  const b = computeStudioBounds(boundsHint);
  try {
    mainWindow.contentView.addChildView(entry.view);
  } catch (_) {}
  entry.view.setBounds(b);
  activeStudioKey = studioKey;
}

function hideAllStudioViews() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  for (const item of studioViews.values()) {
    try {
      mainWindow.contentView.removeChildView(item.view);
    } catch (_) {}
  }
  activeStudioKey = null;
}

function createStudioView(studioKey, url, port) {
  const view = new WebContentsView({
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  view.setBackgroundColor("#080615");

  view.webContents.setWindowOpenHandler(({ url: targetUrl }) => {
    if (targetUrl.startsWith("http://127.0.0.1:") || targetUrl.startsWith("http://localhost:")) {
      shell.openExternal(targetUrl);
    } else if (targetUrl.startsWith("http://") || targetUrl.startsWith("https://")) {
      shell.openExternal(targetUrl);
    }
    return { action: "deny" };
  });

  // Clean native download experience for Studio exports (.yyhchar / .yyhpack / .yyhstage / .png / .mp4)
  view.webContents.session.on("will-download", (_ev, item) => {
    const defaultName = item.getFilename();
    let defaultDir = app.getPath("downloads");
    if (defaultName.endsWith(".yyhchar")) defaultDir = path.join(REPO_ROOT, "char_mods");
    else if (defaultName.endsWith(".yyhstage")) defaultDir = path.join(REPO_ROOT, "stage_mods");
    else if (defaultName.endsWith(".yyhpack")) defaultDir = path.join(REPO_ROOT, "hd_packs");
    item.setSaveDialogOptions({
      defaultPath: path.join(defaultDir, defaultName),
    });
  });

  const embedUrl = url.includes("?") ? `${url}&embedded=1` : `${url}?embedded=1`;
  view.webContents.loadURL(embedUrl);
  const entry = { view, url, port, zoom: 1.0 };
  studioViews.set(studioKey, entry);
  return entry;
}

function createMainWindow() {
  Menu.setApplicationMenu(null);

  const icoCandidates = [
    path.join(__dirname, "assets", "app_icon.ico"),
    path.join(__dirname, "assets", "app_icon.png"),
    path.join(REPO_ROOT, "hd_client", "assets", "yyh_icon.ico"),
  ];
  const icoPath = icoCandidates.find((p) => fs.existsSync(p));
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 840,
    minWidth: 1080,
    minHeight: 680,
    frame: false,
    backgroundColor: "#070512",
    show: false,
    icon: icoPath || undefined,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow.show();
  });

  const syncBounds = () => {
    if (!activeStudioKey || !mainWindow || mainWindow.isDestroyed()) return;
    const entry = studioViews.get(activeStudioKey);
    if (!entry) return;
    const [cw, ch] = mainWindow.getContentSize();
    const b = {
      x: lastStudioBounds.x,
      y: lastStudioBounds.y,
      width: Math.max(320, cw - lastStudioBounds.x),
      height: Math.max(240, ch - lastStudioBounds.y),
    };
    lastStudioBounds = b;
    entry.view.setBounds(b);
  };

  mainWindow.on("resize", syncBounds);
  mainWindow.on("maximize", () => {
    mainWindow.webContents.send("win:maximized-changed", true);
    setTimeout(syncBounds, 40);
  });
  mainWindow.on("unmaximize", () => {
    mainWindow.webContents.send("win:maximized-changed", false);
    setTimeout(syncBounds, 40);
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http://") || url.startsWith("https://")) {
      shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.loadFile(path.join(__dirname, "renderer", "index.html"));
  if (IS_DEV) {
    mainWindow.webContents.openDevTools({ mode: "detach" });
  }
}

function registerIpcHandlers() {
  ipcMain.handle("app:get-api-config", () => ({
    ...apiConfig,
    isElectron: true,
    repoRoot: REPO_ROOT,
    defaultLang: CLI_DEFAULT_LANG,
  }));

  ipcMain.handle("app:relaunch-after-update", async () => {
    try {
      await apiPost("/api/v1/update/relaunch", {});
    } catch (_) {}
    setTimeout(() => {
      app.quit();
    }, 120);
    return { ok: true };
  });

  ipcMain.handle("win:minimize", () => mainWindow?.minimize());
  ipcMain.handle("win:toggle-maximize", () => {
    if (!mainWindow) return false;
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
    return mainWindow.isMaximized();
  });
  ipcMain.handle("win:is-maximized", () => Boolean(mainWindow?.isMaximized()));
  ipcMain.handle("win:close", () => mainWindow?.close());

  ipcMain.handle("dialog:pick-rom", async () => {
    const res = await dialog.showOpenDialog(mainWindow, {
      title: "选择《幽游白书：魔强统一战》原版 ROM 文件",
      defaultPath: path.join(REPO_ROOT, "roms"),
      properties: ["openFile"],
      filters: [
        { name: "Mega Drive ROM", extensions: ["md", "bin", "gen", "smd", "zip"] },
        { name: "All Files", extensions: ["*"] },
      ],
    });
    if (res.canceled || !res.filePaths.length) return null;
    return res.filePaths[0];
  });

  ipcMain.handle("dialog:pick-mod", async () => {
    const res = await dialog.showOpenDialog(mainWindow, {
      title: "导入角色 Mod / 地图 Mod / HD 高清资源包",
      properties: ["openFile"],
      filters: [
        { name: "YYH Mods & Packs", extensions: ["yyhchar", "yyhstage", "yyhpack", "zip"] },
        { name: "All Files", extensions: ["*"] },
      ],
    });
    if (res.canceled || !res.filePaths.length) return null;
    return res.filePaths[0];
  });

  ipcMain.handle("shell:open-path", async (_ev, p) => {
    if (!p) return "";
    return shell.openPath(String(p));
  });
  ipcMain.handle("shell:show-item", (_ev, p) => {
    if (p) shell.showItemInFolder(String(p));
    return true;
  });
  ipcMain.handle("shell:open-external", (_ev, url) => {
    if (url && (String(url).startsWith("http://") || String(url).startsWith("https://"))) {
      shell.openExternal(String(url));
    }
    return true;
  });

  // ---- Multi-Studio Isolated WebContentsView IPC ----
  ipcMain.handle("studio:open", async (_ev, studioKey, boundsHint) => {
    const res = await apiPost("/api/v1/studios/ensure", { studio: studioKey });
    if (!res || !res.ok) {
      return { ok: false, error: res?.error || "启动工坊失败" };
    }
    let entry = studioViews.get(studioKey);
    if (!entry) {
      entry = createStudioView(studioKey, res.url, res.port);
    }
    attachStudioView(studioKey, boundsHint);
    return { ok: true, studio: studioKey, url: entry.url, port: entry.port, zoom: entry.zoom };
  });

  ipcMain.handle("studio:hide-all", () => {
    hideAllStudioViews();
    return { ok: true };
  });

  ipcMain.handle("studio:resize", (_ev, boundsHint) => {
    const b = computeStudioBounds(boundsHint);
    if (activeStudioKey && studioViews.has(activeStudioKey)) {
      studioViews.get(activeStudioKey).view.setBounds(b);
    }
    return { ok: true, bounds: b };
  });

  ipcMain.handle("studio:reload", (_ev, studioKey) => {
    const entry = studioViews.get(studioKey);
    if (entry) entry.view.webContents.reloadIgnoringCache();
    return { ok: Boolean(entry) };
  });

  ipcMain.handle("studio:zoom", (_ev, studioKey, action) => {
    const entry = studioViews.get(studioKey);
    if (!entry) return { ok: false };
    let z = entry.zoom || 1.0;
    if (action === "in") z = Math.min(1.5, +(z + 0.1).toFixed(2));
    else if (action === "out") z = Math.max(0.7, +(z - 0.1).toFixed(2));
    else z = 1.0;
    entry.zoom = z;
    entry.view.webContents.setZoomFactor(z);
    return { ok: true, zoom: z };
  });

  ipcMain.handle("studio:open-external", (_ev, studioKey) => {
    const entry = studioViews.get(studioKey);
    if (entry?.url) shell.openExternal(entry.url);
    return { ok: Boolean(entry) };
  });

  ipcMain.handle("studio:devtools", (_ev, studioKey) => {
    const entry = studioViews.get(studioKey);
    if (entry) {
      if (entry.view.webContents.isDevToolsOpened()) entry.view.webContents.closeDevTools();
      else entry.view.webContents.openDevTools({ mode: "detach" });
    }
    return { ok: Boolean(entry) };
  });

  ipcMain.handle("studio:close", async (_ev, studioKey) => {
    const entry = studioViews.get(studioKey);
    if (entry) {
      try {
        mainWindow?.contentView.removeChildView(entry.view);
      } catch (_) {}
      try {
        entry.view.webContents.close({ waitForBeforeUnload: false });
      } catch (_) {}
      studioViews.delete(studioKey);
    }
    if (activeStudioKey === studioKey) activeStudioKey = null;
    try {
      await apiPost("/api/v1/studios/stop", { studio: studioKey });
    } catch (_) {}
    return { ok: true };
  });
}

async function shutdownBackendGracefully() {
  if (!pyProc || pyProc.killed) return;
  try {
    await Promise.race([
      apiPost("/api/v1/shutdown", {}),
      new Promise((r) => setTimeout(r, 1200)),
    ]);
  } catch (_) {}
  try {
    if (pyProc && !pyProc.killed) pyProc.kill();
  } catch (_) {}
}

// Single-Instance Lock
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    try {
      await startPythonBackend();
      registerIpcHandlers();
      createMainWindow();
    } catch (err) {
      dialog.showErrorBox("幽游白书统一客户端启动失败", String(err?.stack || err));
      app.quit();
    }
  });

  app.on("before-quit", async (ev) => {
    if (isQuitting) return;
    isQuitting = true;
    ev.preventDefault();
    hideAllStudioViews();
    await shutdownBackendGracefully();
    app.exit(0);
  });

  app.on("window-all-closed", () => {
    app.quit();
  });
}
