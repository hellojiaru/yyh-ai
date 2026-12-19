"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("yyhDesktop", {
  isElectron: true,
  getApiConfig: () => ipcRenderer.invoke("app:get-api-config"),
  relaunchAfterUpdate: () => ipcRenderer.invoke("app:relaunch-after-update"),

  // Frameless window controls
  minimize: () => ipcRenderer.invoke("win:minimize"),
  toggleMaximize: () => ipcRenderer.invoke("win:toggle-maximize"),
  close: () => ipcRenderer.invoke("win:close"),
  isMaximized: () => ipcRenderer.invoke("win:is-maximized"),
  onMaximizeChange: (cb) => {
    const fn = (_ev, val) => cb(Boolean(val));
    ipcRenderer.on("win:maximized-changed", fn);
    return () => ipcRenderer.removeListener("win:maximized-changed", fn);
  },

  // Native dialogs & OS shell
  pickRomFile: (lang) => ipcRenderer.invoke("dialog:pick-rom", lang),
  pickModFile: (lang) => ipcRenderer.invoke("dialog:pick-mod", lang),
  openPath: (p) => ipcRenderer.invoke("shell:open-path", p),
  showItemInFolder: (p) => ipcRenderer.invoke("shell:show-item", p),
  openExternal: (url) => ipcRenderer.invoke("shell:open-external", url),

  // Native Windows icon shortcuts (zero custom .exe)
  getShortcutStatus: () => ipcRenderer.invoke("shortcut:status"),
  createDesktopShortcut: () => ipcRenderer.invoke("shortcut:create-desktop"),
  ensureRootShortcut: () => ipcRenderer.invoke("shortcut:ensure-root"),
  revealRootShortcut: () => ipcRenderer.invoke("shortcut:reveal-root"),

  // Multi-Studio isolated WebContentsView host
  openStudio: (studioKey, bounds, lang) => ipcRenderer.invoke("studio:open", studioKey, bounds, lang),
  setStudioLang: (lang) => ipcRenderer.invoke("studio:set-lang", lang),
  hideStudios: () => ipcRenderer.invoke("studio:hide-all"),
  resizeStudios: (bounds) => ipcRenderer.invoke("studio:resize", bounds),
  reloadStudio: (studioKey) => ipcRenderer.invoke("studio:reload", studioKey),
  closeStudio: (studioKey) => ipcRenderer.invoke("studio:close", studioKey),
  zoomStudio: (studioKey, action) => ipcRenderer.invoke("studio:zoom", studioKey, action),
  openStudioExternal: (studioKey) => ipcRenderer.invoke("studio:open-external", studioKey),
  toggleStudioDevTools: (studioKey) => ipcRenderer.invoke("studio:devtools", studioKey),
  getStudioContext: (studioKey) => ipcRenderer.invoke("studio:get-context", studioKey),
  copyStudioPrompt: (studioKey) => ipcRenderer.invoke("studio:copy-prompt", studioKey),
  getStudioServices: () => ipcRenderer.invoke("studio:get-services"),
  onStudioSwitchTab: (cb) => {
    const fn = (_ev, payload) => cb(payload);
    ipcRenderer.on("studio:switch-tab", fn);
    return () => ipcRenderer.removeListener("studio:switch-tab", fn);
  },
});
