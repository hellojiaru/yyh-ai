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
  pickRomFile: () => ipcRenderer.invoke("dialog:pick-rom"),
  pickModFile: () => ipcRenderer.invoke("dialog:pick-mod"),
  openPath: (p) => ipcRenderer.invoke("shell:open-path", p),
  showItemInFolder: (p) => ipcRenderer.invoke("shell:show-item", p),
  openExternal: (url) => ipcRenderer.invoke("shell:open-external", url),

  // Multi-Studio isolated WebContentsView host
  openStudio: (studioKey, bounds) => ipcRenderer.invoke("studio:open", studioKey, bounds),
  hideStudios: () => ipcRenderer.invoke("studio:hide-all"),
  resizeStudios: (bounds) => ipcRenderer.invoke("studio:resize", bounds),
  reloadStudio: (studioKey) => ipcRenderer.invoke("studio:reload", studioKey),
  closeStudio: (studioKey) => ipcRenderer.invoke("studio:close", studioKey),
  zoomStudio: (studioKey, action) => ipcRenderer.invoke("studio:zoom", studioKey, action),
  openStudioExternal: (studioKey) => ipcRenderer.invoke("studio:open-external", studioKey),
  toggleStudioDevTools: (studioKey) => ipcRenderer.invoke("studio:devtools", studioKey),
});
