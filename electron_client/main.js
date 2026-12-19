"use strict";

const { app, BrowserWindow, WebContentsView, ipcMain, dialog, shell, Menu } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");

const IS_MAC = process.platform === "darwin";
const IS_WIN = process.platform === "win32";
const IS_DEV = process.argv.includes("--dev");
const APP_USER_MODEL_ID = "com.yyhai.desktop";
const SHORTCUT_NAME = "YYH-AI 3.0";
if (process.platform === "win32") {
  app.setAppUserModelId(APP_USER_MODEL_ID);
}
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
let currentLang = CLI_DEFAULT_LANG || "";

function resolveLang(override) {
  const v = String(override || currentLang || "").toLowerCase();
  if (v === "en" || v === "zh") return v;
  try {
    const loc = String(app.getLocale() || "").toLowerCase();
    return loc.startsWith("zh") ? "zh" : "en";
  } catch (_) {
    return "en";
  }
}

function isEnLang(override) {
  return resolveLang(override) === "en";
}

function pushLangToStudioView(entry, lang) {
  if (!entry?.view || entry.view.webContents.isDestroyed()) return;
  const lg = resolveLang(lang);
  entry.view.webContents
    .executeJavaScript(`window.__yyhSetLang && window.__yyhSetLang(${JSON.stringify(lg)});`)
    .catch(() => {});
}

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
  if (IS_WIN) {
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
  const unixCandidates = [
    path.join(REPO_ROOT, "runtime", "bin", "python3"),
    path.join(REPO_ROOT, "runtime", "bin", "python"),
    path.join(REPO_ROOT, ".venv", "bin", "python3"),
    "/opt/homebrew/bin/python3",
    "/usr/local/bin/python3",
    "python3",
    "python",
  ];
  for (const c of unixCandidates) {
    if (c === "python3" || c === "python" || fs.existsSync(c)) {
      return c;
    }
  }
  return "python3";
}

// ---- Native Windows Icon Shortcut Manager (Zero Custom .exe) ----------------
function resolveElectronExe() {
  const bundled = path.join(
    REPO_ROOT,
    "electron_client",
    "node_modules",
    "electron",
    "dist",
    "electron.exe"
  );
  if (fs.existsSync(bundled)) return bundled;
  return process.execPath;
}

function resolveShortcutIcon() {
  const candidates = [
    path.join(REPO_ROOT, "electron_client", "assets", "app_icon.ico"),
    path.join(REPO_ROOT, "hd_client", "assets", "yyh_icon.ico"),
  ];
  return candidates.find((p) => fs.existsSync(p)) || "";
}

function getShortcutPaths() {
  const fileName = `${SHORTCUT_NAME}.lnk`;
  const rootPath = path.join(REPO_ROOT, fileName);
  let desktopPath = "";
  try {
    desktopPath = path.join(app.getPath("desktop"), fileName);
  } catch (_) {}
  return { rootPath, desktopPath, fileName };
}

function buildShortcutDetails() {
  const target = resolveElectronExe();
  const electronDir = path.join(REPO_ROOT, "electron_client");
  const icon = resolveShortcutIcon();
  const details = {
    target,
    args: `"${electronDir}"`,
    cwd: electronDir,
    description: "YYH-AI 3.0 — Yu Yu Hakusho: Makyou Toitsusen Unified Client",
    appUserModelId: APP_USER_MODEL_ID,
  };
  if (icon) {
    details.icon = icon;
    details.iconIndex = 0;
  }
  return details;
}

function normWinStr(s) {
  return String(s || "").trim().replace(/\//g, "\\").toLowerCase();
}

function shortcutMatches(existing, expected) {
  if (!existing || !expected) return false;
  if (normWinStr(existing.target) !== normWinStr(expected.target)) return false;
  if (normWinStr(existing.args) !== normWinStr(expected.args)) return false;
  if (normWinStr(existing.cwd) !== normWinStr(expected.cwd)) return false;
  if ((expected.icon || "") && normWinStr(existing.icon) !== normWinStr(expected.icon)) return false;
  if (String(existing.appUserModelId || "") !== String(expected.appUserModelId || "")) return false;
  return true;
}

function isOwnedYyhShortcut(existing) {
  if (!existing) return false;
  if (String(existing.appUserModelId || "") === APP_USER_MODEL_ID) return true;
  const t = normWinStr(existing.target);
  const a = normWinStr(existing.args);
  return t.endsWith("\\electron.exe") && a.includes("electron_client");
}

function writeNativeShortcut(shortcutPath, { onlyIfChanged = false } = {}) {
  if (process.platform !== "win32" || !shortcutPath) {
    return { ok: false, supported: false, error: "Windows only" };
  }
  const details = buildShortcutDetails();
  try {
    if (onlyIfChanged && fs.existsSync(shortcutPath)) {
      try {
        const cur = shell.readShortcutLink(shortcutPath);
        if (shortcutMatches(cur, details)) {
          return { ok: true, supported: true, path: shortcutPath, changed: false };
        }
      } catch (_) {}
    }
    const ok = shell.writeShortcutLink(shortcutPath, "create", details);
    return {
      ok: Boolean(ok),
      supported: true,
      path: shortcutPath,
      changed: Boolean(ok),
      error: ok ? "" : "shell.writeShortcutLink returned false",
    };
  } catch (err) {
    return { ok: false, supported: true, path: shortcutPath, error: String(err?.message || err) };
  }
}

function getShortcutStatus() {
  const supported = process.platform === "win32";
  const { rootPath, desktopPath, fileName } = getShortcutPaths();
  const details = supported ? buildShortcutDetails() : null;
  let rootExists = false;
  let desktopExists = false;
  let desktopUpToDate = false;
  if (supported) {
    rootExists = Boolean(rootPath && fs.existsSync(rootPath));
    desktopExists = Boolean(desktopPath && fs.existsSync(desktopPath));
    if (desktopExists && details) {
      try {
        desktopUpToDate = shortcutMatches(shell.readShortcutLink(desktopPath), details);
      } catch (_) {}
    }
  }
  return {
    supported,
    name: SHORTCUT_NAME,
    fileName,
    rootPath,
    rootExists,
    desktopPath,
    desktopExists,
    desktopUpToDate,
    hasIcon: Boolean(details?.icon),
  };
}

function syncRootAndExistingDesktopShortcuts() {
  if (process.platform !== "win32") return;
  const { rootPath, desktopPath } = getShortcutPaths();
  // Strategy A: always ensure/refresh root folder icon shortcut silently on launch
  writeNativeShortcut(rootPath, { onlyIfChanged: true });
  // Never create Desktop shortcut unasked; only auto-repair if player already created one and moved folder
  if (desktopPath && fs.existsSync(desktopPath)) {
    try {
      const cur = shell.readShortcutLink(desktopPath);
      if (isOwnedYyhShortcut(cur)) {
        writeNativeShortcut(desktopPath, { onlyIfChanged: true });
      }
    } catch (_) {}
  }
}

function startPythonBackend() {
  return new Promise((resolve, reject) => {
    const pyExe = findPythonExecutable();
    const apiScript = path.join(REPO_ROOT, "scripts", "launcher_api.py");
    if (!fs.existsSync(apiScript)) {
      reject(new Error(isEnLang() ? `Backend script not found: ${apiScript}` : `找不到后端脚本: ${apiScript}`));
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
        reject(new Error(isEnLang() ? `Python backend startup timed out (15s)\n${stderrTail}` : `Python 后端启动超时 (15s)\n${stderrTail}`));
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
        reject(new Error(isEnLang() ? `Python backend exited prematurely (code=${code})\n${stderrTail}` : `Python 后端提前退出 (code=${code})\n${stderrTail}`));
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

function apiGet(apiPath) {
  return new Promise((resolve, reject) => {
    if (!apiConfig) {
      reject(new Error("Backend not initialized"));
      return;
    }
    const req = http.request(
      {
        hostname: apiConfig.host,
        port: apiConfig.port,
        path: apiPath,
        method: "GET",
        headers: { "X-YYH-Token": apiConfig.token },
        timeout: 10000,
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
    req.on("timeout", () => req.destroy(new Error("API GET timed out")));
    req.end();
  });
}

async function getLiveStudioServices() {
  const services = {
    character: { running: false, port: null, url: "" },
    hd: { running: false, port: null, url: "" },
    stage: { running: false, port: null, url: "" },
  };
  try {
    const r = await apiGet("/api/v1/studios/status");
    if (r && r.ok && r.studios) {
      for (const k of ["character", "hd", "stage"]) {
        if (r.studios[k]) services[k] = r.studios[k];
      }
    }
  } catch (_) {}
  for (const [k, entry] of studioViews.entries()) {
    if (services[k] && entry?.url) {
      services[k] = { running: true, port: entry.port, url: String(entry.url).replace(/\/+$/, "") };
    }
  }
  return services;
}

async function broadcastHostServicesToStudioViews() {
  const services = await getLiveStudioServices();
  const payload = JSON.stringify(services);
  for (const entry of studioViews.values()) {
    try {
      if (!entry.view.webContents.isDestroyed()) {
        entry.view.webContents.executeJavaScript(
          `window.__yyhHostServices = ${payload}; if (typeof window.__yyhOnHostServicesUpdate === 'function') window.__yyhOnHostServicesUpdate(window.__yyhHostServices);`,
          true
        ).catch(() => {});
      }
    } catch (_) {}
  }
  return services;
}

const pendingStudioHandoffs = new Map();

function deliverPendingHandoff(studioKey, entry) {
  const draft = pendingStudioHandoffs.get(studioKey);
  if (!draft || !entry || entry.view.webContents.isDestroyed()) return;
  pendingStudioHandoffs.delete(studioKey);
  const serialized = JSON.stringify(draft);
  entry.view.webContents.executeJavaScript(
    `window.__yyhPendingHandoff = ${serialized}; if (typeof window.__yyhReceiveStudioHandoff === 'function') window.__yyhReceiveStudioHandoff(window.__yyhPendingHandoff);`,
    true
  ).catch(() => {});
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

function createStudioView(studioKey, url, port, lang) {
  const view = new WebContentsView({
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  view.setBackgroundColor("#080615");

  view.webContents.setWindowOpenHandler(({ url: targetUrl }) => {
    if (targetUrl.startsWith("yyh-studio://open/")) {
      try {
        const parsed = new URL(targetUrl);
        const targetStudio = String(parsed.pathname || "").replace(/^\/+/, "").split("/")[0].toLowerCase();
        const rawDraft = parsed.searchParams.get("draft");
        let draft = null;
        if (rawDraft) {
          try { draft = JSON.parse(rawDraft); } catch (_) {}
        }
        if (["character", "hd", "stage"].includes(targetStudio) && mainWindow && !mainWindow.isDestroyed()) {
          if (draft) pendingStudioHandoffs.set(targetStudio, draft);
          mainWindow.webContents.send("studio:switch-tab", { studio: targetStudio, draft });
        }
      } catch (_) {}
      return { action: "deny" };
    }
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

  const lg = resolveLang(lang);
  const sep = url.includes("?") ? "&" : "?";
  const embedUrl = `${url}${sep}embedded=1&lang=${encodeURIComponent(lg)}`;
  view.webContents.loadURL(embedUrl);
  const entry = { view, url, port, zoom: 1.0 };
  view.webContents.on("did-finish-load", () => {
    broadcastHostServicesToStudioViews().catch(() => {});
    deliverPendingHandoff(studioKey, entry);
  });
  studioViews.set(studioKey, entry);
  return entry;
}

function createMainWindow() {
  if (IS_MAC) {
    // Preserve native macOS Edit/App shortcuts (Cmd+C/V/X/A/Z/Q) inside launcher & embedded Studios
    const template = [
      {
        label: app.name,
        submenu: [
          { role: "about" },
          { type: "separator" },
          { role: "hide" },
          { role: "hideOthers" },
          { role: "unhide" },
          { type: "separator" },
          { role: "quit" },
        ],
      },
      {
        label: "Edit",
        submenu: [
          { role: "undo" },
          { role: "redo" },
          { type: "separator" },
          { role: "cut" },
          { role: "copy" },
          { role: "paste" },
          { role: "selectAll" },
        ],
      },
      {
        label: "Window",
        submenu: [
          { role: "minimize" },
          { role: "zoom" },
          { role: "close" },
        ],
      },
    ];
    Menu.setApplicationMenu(Menu.buildFromTemplate(template));
  } else {
    Menu.setApplicationMenu(null);
  }

  const icoCandidates = IS_MAC
    ? [
        path.join(__dirname, "assets", "app_icon_512.png"),
        path.join(__dirname, "assets", "app_icon.png"),
        path.join(REPO_ROOT, "hd_client", "assets", "yyh_icon.png"),
      ]
    : [
        path.join(__dirname, "assets", "app_icon.ico"),
        path.join(__dirname, "assets", "app_icon.png"),
        path.join(REPO_ROOT, "hd_client", "assets", "yyh_icon.ico"),
      ];
  const icoPath = icoCandidates.find((p) => fs.existsSync(p));
  const testHidden = process.env.YYH_TEST_HIDDEN === "1";
  const winOpts = {
    width: 1360,
    height: 840,
    minWidth: 1080,
    minHeight: 680,
    backgroundColor: "#070512",
    show: false,
    paintWhenInitiallyHidden: true,
    ...(testHidden
      ? { skipTaskbar: true, focusable: false, x: -24000, y: -24000 }
      : {}),
    icon: icoPath || undefined,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      backgroundThrottling: false,
    },
  };
  if (IS_MAC) {
    winOpts.titleBarStyle = "hiddenInset";
    winOpts.trafficLightPosition = { x: 14, y: 15 };
  } else {
    winOpts.frame = false;
  }
  mainWindow = new BrowserWindow(winOpts);

  let shownOnce = false;
  const revealMainWindow = () => {
    if (shownOnce || !mainWindow || mainWindow.isDestroyed()) return;
    shownOnce = true;
    if (testHidden) {
      mainWindow.setPosition(-24000, -24000);
      mainWindow.showInactive();
    } else {
      mainWindow.show();
      mainWindow.focus();
    }
  };

  mainWindow.once("ready-to-show", revealMainWindow);
  mainWindow.webContents.once("did-finish-load", () => {
    setTimeout(revealMainWindow, 400);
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
    platform: process.platform,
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

  ipcMain.handle("dialog:pick-rom", async (_ev, lang) => {
    const res = await dialog.showOpenDialog(mainWindow, {
      title: isEnLang(lang)
        ? "Select Official Yu Yu Hakusho: Makyou Toitsusen MD ROM"
        : "选择《幽游白书：魔强统一战》原版 ROM 文件",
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

  ipcMain.handle("dialog:pick-mod", async (_ev, lang) => {
    const res = await dialog.showOpenDialog(mainWindow, {
      title: isEnLang(lang)
        ? "Import Character Mod / Stage Mod / HD Pack"
        : "导入角色 Mod / 地图 Mod / HD 高清资源包",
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

  // ---- Native Windows Icon Shortcut IPC ----
  ipcMain.handle("shortcut:status", () => getShortcutStatus());
  ipcMain.handle("shortcut:create-desktop", () => {
    const { rootPath, desktopPath } = getShortcutPaths();
    writeNativeShortcut(rootPath, { onlyIfChanged: true });
    const res = writeNativeShortcut(desktopPath, { onlyIfChanged: false });
    return { ...res, status: getShortcutStatus() };
  });
  ipcMain.handle("shortcut:ensure-root", () => {
    const { rootPath } = getShortcutPaths();
    const res = writeNativeShortcut(rootPath, { onlyIfChanged: false });
    return { ...res, status: getShortcutStatus() };
  });
  ipcMain.handle("shortcut:reveal-root", () => {
    const { rootPath } = getShortcutPaths();
    if (process.platform === "win32" && rootPath) {
      writeNativeShortcut(rootPath, { onlyIfChanged: true });
      if (fs.existsSync(rootPath)) {
        shell.showItemInFolder(rootPath);
        return { ok: true, path: rootPath, status: getShortcutStatus() };
      }
    }
    return { ok: false, path: rootPath, status: getShortcutStatus() };
  });

  // ---- Multi-Studio Isolated WebContentsView IPC ----
  ipcMain.handle("studio:open", async (_ev, studioKey, boundsHint, lang) => {
    if (lang === "en" || lang === "zh") currentLang = lang;
    const res = await apiPost("/api/v1/studios/ensure", { studio: studioKey });
    if (!res || !res.ok) {
      return { ok: false, error: res?.error || (isEnLang(lang) ? "Failed to start Studio" : "启动工坊失败") };
    }
    let entry = studioViews.get(studioKey);
    if (!entry) {
      entry = createStudioView(studioKey, res.url, res.port, currentLang);
    } else {
      pushLangToStudioView(entry, currentLang);
    }
    attachStudioView(studioKey, boundsHint);
    broadcastHostServicesToStudioViews().catch(() => {});
    if (pendingStudioHandoffs.has(studioKey) && !entry.view.webContents.isLoading()) {
      deliverPendingHandoff(studioKey, entry);
    }
    return { ok: true, studio: studioKey, url: entry.url, port: entry.port, zoom: entry.zoom };
  });

  ipcMain.handle("studio:get-services", async () => {
    return { ok: true, services: await getLiveStudioServices() };
  });

  ipcMain.handle("studio:set-lang", (_ev, lang) => {
    if (lang === "en" || lang === "zh") {
      currentLang = lang;
      for (const entry of studioViews.values()) {
        pushLangToStudioView(entry, currentLang);
      }
    }
    return { ok: true, lang: resolveLang() };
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
    if (entry?.url) {
      const sep = entry.url.includes("?") ? "&" : "?";
      shell.openExternal(`${entry.url}${sep}lang=${encodeURIComponent(resolveLang())}`);
    }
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

  // Safe read-only context snapshot from active sandboxed Studio WebContentsView (no arbitrary eval)
  ipcMain.handle("studio:get-context", async (_ev, studioKey) => {
    const entry = studioViews.get(studioKey);
    if (!entry) return { ok: false, context: null, error: "studio_view_not_open" };
    try {
      const ctx = await entry.view.webContents.executeJavaScript(
        "(typeof window.__yyhGetStudioContext === 'function') ? window.__yyhGetStudioContext() : null",
        true
      );
      if (ctx && typeof ctx === "object") {
        return {
          ok: true,
          url: String(entry.url || "").replace(/\/+$/, ""),
          port: entry.port,
          context: {
            studio: String(ctx.studio || studioKey),
            route: String(ctx.route || ""),
            project_mode: String(ctx.project_mode || ""),
            project_id: String(ctx.project_id || ""),
            project_name: String(ctx.project_name || ""),
            project_kind: String(ctx.project_kind || ""),
            revision: String(ctx.revision || ""),
            is_example: Boolean(ctx.is_example),
            lang: String(ctx.lang || resolveLang()),
            agent_mode: String(ctx.agent_mode || "local"),
            goal: String(ctx.goal || ""),
            preserve: String(ctx.preserve || ""),
            mechanics: Array.isArray(ctx.mechanics) ? ctx.mechanics : [],
            source_reference: ctx.source_reference && typeof ctx.source_reference === "object" ? ctx.source_reference : null,
            target_locked: Boolean(ctx.target_locked),
            target_confirmed: Boolean(ctx.target_confirmed),
            target_aspect: String(ctx.target_aspect || ""),
            previous_round: ctx.previous_round && typeof ctx.previous_round === "object" ? ctx.previous_round : null,
            selection: ctx.selection && typeof ctx.selection === "object" ? ctx.selection : {},
            studio_url: String(ctx.studio_url || entry.url || "").replace(/\/+$/, ""),
          },
        };
      }
      return { ok: false, url: String(entry.url || "").replace(/\/+$/, ""), port: entry.port, context: null, error: "context_hook_missing" };
    } catch (_) {
      return { ok: false, url: String(entry.url || "").replace(/\/+$/, ""), port: entry.port, context: null, error: "context_read_failed" };
    }
  });

  // Delegate Launcher's topbar Copy Prompt directly to the active Studio's unified copy pipeline (E02!)
  ipcMain.handle("studio:copy-prompt", async (_ev, studioKey) => {
    const entry = studioViews.get(studioKey);
    if (!entry || entry.view.webContents.isDestroyed()) {
      return { ok: false, error: "studio_view_not_open" };
    }
    try {
      const res = await entry.view.webContents.executeJavaScript(
        "(typeof window.__yyhCopyActiveTask === 'function') ? window.__yyhCopyActiveTask({ source: 'launcher' }) : { ok: false, error: 'copy_hook_missing' }",
        true
      );
      if (res && typeof res === "object") {
        return { ...res, studio_url: String(entry.url || "").replace(/\/+$/, ""), port: entry.port };
      }
      return { ok: false, error: "invalid_copy_result" };
    } catch (err) {
      return { ok: false, error: String(err?.message || err || "copy_delegate_failed") };
    }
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
    broadcastHostServicesToStudioViews().catch(() => {});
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

// Single-Instance Lock (bypassed ONLY when YYH_MULTI_INSTANCE=1 for local dual-client testing)
const allowMultiInstance = process.env.YYH_MULTI_INSTANCE === "1";
if (allowMultiInstance) {
  const suffix = process.env.YYH_PROFILE_TAG || String(process.pid);
  app.setPath("userData", path.join(app.getPath("temp"), `yyh_client_${suffix}`));
}
const gotLock = allowMultiInstance ? true : app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      if (process.env.YYH_TEST_HIDDEN !== "1" && !mainWindow.isVisible()) {
        mainWindow.show();
      }
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    try {
      if (!allowMultiInstance && process.env.YYH_SKIP_SHORTCUTS !== "1") {
        syncRootAndExistingDesktopShortcuts();
      }
      await startPythonBackend();
      registerIpcHandlers();
      createMainWindow();
    } catch (err) {
      dialog.showErrorBox(
        isEnLang() ? "YYH-AI Desktop Client Startup Failed" : "幽游白书统一客户端启动失败",
        String(err?.stack || err)
      );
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

  app.on("activate", () => {
    if (mainWindow && !mainWindow.isDestroyed() && process.env.YYH_TEST_HIDDEN !== "1") {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });

  app.on("window-all-closed", () => {
    app.quit();
  });
}
