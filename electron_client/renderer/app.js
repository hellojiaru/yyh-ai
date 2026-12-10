/* ============================================================================
 * 幽游白书 · 魔强统一战 — Electron 统一客户端渲染进程核心逻辑
 * - 100% 对接 scripts/launcher_api.py 真实配置、ROM、AI实战、模组、手柄、回放接口
 * - 深度集成三大 Mod 工坊 (character / hd / stage) 独立 WebContentsView 懒启动与热联动
 * ========================================================================== */

(() => {
  "use strict";

  const desktop = window.yyhDesktop || null;
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  // ---- 1. API Client & Runtime State ----------------------------------------
  let API_BASE = "";
  let API_TOKEN = "";

  const state = {
    version: "3.1.1",
    lang: "zh",
    sfx: true,
    activeTab: "battle",        // "battle" | "mods" | "controls" | "replays" | "settings" | "studio:character" | "studio:hd" | "studio:stage"
    lastStudioOpened: null,     // tracks if we just left a studio to auto-refresh mods!
    activeModTab: "hd",
    activeCharSlot: null,
    activeCharFilter: "all",
    activeMapperTarget: "kb1",
    listeningAct: null,
    replayFilter: "all",
    activeHelpIdx: 0,
    activeRenderPreview: null,
    assetRev: 1,

    // Real data from Python backend
    settings: null,
    rom: null,
    aiReady: false,
    aiError: "",
    missingDeps: [],
    battle: { running: false, state: "idle", text: "" },
    gamepads: {},
    kbCollisions: [],
    fighters: [],
    fighterMap: {},
    stages: [],
    mods: { hd_packs: [], char_mods: [], stage_mods: [], subscriptions: [], hd_client_available: true },
    subFeeds: [],
    subFetching: false,
    subFetchedOnce: false,
    subLastFetchText: "",
    activeSubFilter: "all",
    subProxyOpen: false,
    dlDismissedJobId: 0,
    replays: [],
    catalog: null,
    helpSections: [],
    studios: { character: { running: false, port: 19940 }, hd: { running: false, port: 19960 }, stage: { running: false, port: 19970 } },
    dirs: {},
    download: { active: false, pct: 0 },
    update: null,
    updateModalOpen: false,
    updatePoller: null,
    prevStudioBeforeUpdateModal: null,
  };

  const STUDIO_META = {
    character: { zh: "角色工坊", en: "Character Studio", dot: "#dotStudioChar" },
    hd:        { zh: "高清工坊", en: "HD Pack Studio",   dot: "#dotStudioHd" },
    stage:     { zh: "地图工坊", en: "Stage Studio",     dot: "#dotStudioStage" },
  };

  const I18N = {
    zh: {
      appTitle: "幽游白书 · 魔强统一战",
      changeRom: "更换 ROM",
      pickRom: "选择 ROM",
      railPlay: "实战",
      railStudios: "创作工坊",
      navBattle: "实战大厅",
      navOnline: "联机天梯",
      navMods: "模组中心",
      navControls: "控制器",
      navReplays: "对局回放",
      navSettings: "系统指南",
      stCharShort: "角色工坊",
      stHdShort: "高清工坊",
      stStageShort: "地图工坊",
      quickLabel: "快捷组合",
      stageSelect: "对战舞台 STAGE",
      swHd: "HD-2D 高清",
      swSingleLane: "单线模式",
      swReplay: "自动录像",
      swSound: "游戏原声",
      startFight: "启动实战",
      startVanilla: "🕹 原版菜单",
      modsTitle: "模组中心与创作工坊",
      modsSub: "所有扩展纯内存加载，绝不修改原版 ROM · 在左侧工坊导出后切回大厅自动热刷新",
      btnImportMod: "+ 导入本地 Mod / 资源包",
      btnOpenDir: "📂 打开目录",
      studioChar: "🎨 打开角色工坊",
      studioCharDesc: "原创角色 / 68000 技能改写 / 181 判定框 / Z80 语音",
      studioHd: "✨ 打开高清工坊",
      studioHdDesc: "L4 赛璐璐精灵重绘 / 2P-4P 配色 / 8舞台高清包",
      studioStage: "🏯 打开地图工坊",
      studioStageDesc: "2048×1024 双层卷轴 / 60fps 天气 / 地形机关",
      btnCopyPrompt: "🤖 复制 Agent 提示词",
      stCopyPrompt: "🤖 复制提示词",
      ctrlTitle: "多人控制器配对与改键中心",
      ctrlSub: "内置 SEGA Team Player 4P 分线模拟 · 双键盘 + 4 手柄物理隔离 · 点击按键实时改键（支持真手柄按键捕获）",
      repTitle: "对局回放库",
      repSub: "逐帧 100% 确定性输入录像 (.yyhrep.gz) · 原画质复现历史实战对决",
      setTitle: "渲染画质、高级选项与新手指南",
      setSub: "实时对比 HD-2D 渲染模式 · 所有选项即时持久化到 user_settings.json",
    },
    en: {
      appTitle: "Yu Yu Hakusho: Makyou Toitsusen",
      changeRom: "Swap ROM",
      pickRom: "Pick ROM",
      railPlay: "PLAY",
      railStudios: "STUDIOS",
      navBattle: "Battle",
      navOnline: "Online",
      navMods: "Mods Hub",
      navControls: "Controls",
      navReplays: "Replays",
      navSettings: "Settings",
      stCharShort: "Char Studio",
      stHdShort: "HD Studio",
      stStageShort: "Stage Studio",
      quickLabel: "Quick Preset",
      stageSelect: "BATTLE STAGE",
      swHd: "HD-2D Render",
      swSingleLane: "Single Lane",
      swReplay: "Auto Replay",
      swSound: "FM Audio",
      startFight: "START FIGHT",
      startVanilla: "🕹 Vanilla Menu",
      modsTitle: "Unified Mods Hub & Studios",
      modsSub: "100% in-memory patching · Export in any Studio tab and switch back for instant refresh",
      btnImportMod: "+ Import Mod / HD Pack",
      btnOpenDir: "📂 Open Folder",
      studioChar: "🎨 Open Character Studio",
      studioCharDesc: "Custom Fighters / M68K Skill-Forge / 181 Hitboxes",
      studioHd: "✨ Open HD Pack Studio",
      studioHdDesc: "L4 Cel-Anime Sprites / 2P-4P Skins / 8 Stages",
      studioStage: "🏯 Open Stage Studio",
      studioStageDesc: "Dual-Plane Parallax / 60fps Weather / Gimmicks",
      btnCopyPrompt: "🤖 Copy Agent Prompt",
      stCopyPrompt: "🤖 Copy Prompt",
      ctrlTitle: "Multi-Controller Pairing & Keybinds",
      ctrlSub: "SEGA Team Player 4P isolated devices · Click any button to bind keyboard or live gamepad input",
      repTitle: "Match Replay Library",
      repSub: "Bit-exact deterministic input replays (.yyhrep.gz)",
      setTitle: "Graphics, Advanced & Combat Guide",
      setSub: "Live HD-2D vs CRT vs Raw comparison · Persists cleanly to user_settings.json",
    },
  };

  async function apiGet(path) {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: API_TOKEN ? { "X-YYH-Token": API_TOKEN } : {},
    });
    const data = await res.json();
    if (!res.ok && !data.error) throw new Error(`HTTP ${res.status}`);
    return data;
  }

  async function apiPost(path, body = {}) {
    const res = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(API_TOKEN ? { "X-YYH-Token": API_TOKEN } : {}),
      },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok && !data.error) throw new Error(`HTTP ${res.status}`);
    return data;
  }

  function assetUrl(rel) {
    if (!rel) return "";
    return `${API_BASE}${rel}`;
  }

  // ---- 2. Retro Arcade Synth SFX & Toast ------------------------------------
  let audioCtx = null;
  function playSfx(type = "tick") {
    if (!state.sfx) return;
    try {
      if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      if (type === "tick") {
        osc.type = "triangle";
        osc.frequency.setValueAtTime(660, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.04);
        gain.gain.setValueAtTime(0.035, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.05);
        osc.start(now); osc.stop(now + 0.055);
      } else if (type === "confirm") {
        osc.type = "square";
        osc.frequency.setValueAtTime(523.25, now);
        osc.frequency.setValueAtTime(783.99, now + 0.05);
        gain.gain.setValueAtTime(0.035, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.13);
        osc.start(now); osc.stop(now + 0.14);
      } else if (type === "fight") {
        osc.type = "sawtooth";
        osc.frequency.setValueAtTime(330, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.16);
        gain.gain.setValueAtTime(0.05, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.24);
        osc.start(now); osc.stop(now + 0.25);
      }
    } catch (_) {}
  }

  function toast(msg, ms = 2800) {
    const stack = $("#toastStack");
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateX(16px)";
      el.style.transition = "0.22s ease";
      setTimeout(() => el.remove(), 240);
    }, ms);
  }

  // ---- 3. Debounced Persistence to user_settings.json -----------------------
  let saveTimer = null;
  let pendingSavePromise = Promise.resolve();
  function persistSettings(immediate = false) {
    if (!state.settings) return Promise.resolve();
    const doSave = async () => {
      try {
        const res = await apiPost("/api/v1/settings", state.settings);
        if (res.kb_collisions) {
          state.kbCollisions = res.kb_collisions;
          if (state.activeTab === "controls") renderControlsView();
        }
        if (res.asset_rev) state.assetRev = res.asset_rev;
        if (res.visual_changed && res.fighters && res.stages) {
          state.mods = res.mods || state.mods;
          state.fighters = res.fighters;
          state.fighterMap = Object.fromEntries(res.fighters.map(f => [f.id, f]));
          state.stages = res.stages;
          renderBattleView();
          renderModsView();
          renderSettingsPreview();
        }
      } catch (err) {
        console.error("Save settings failed:", err);
      }
    };
    clearTimeout(saveTimer);
    saveTimer = null;
    if (immediate) {
      pendingSavePromise = pendingSavePromise.then(doSave, doSave);
      return pendingSavePromise;
    }
    saveTimer = setTimeout(() => {
      saveTimer = null;
      pendingSavePromise = pendingSavePromise.then(doSave, doSave);
    }, 180);
    return pendingSavePromise;
  }

  async function flushPendingSettings() {
    if (saveTimer) {
      await persistSettings(true);
    } else {
      await pendingSavePromise;
    }
  }

  // ---- 4. Helpers -----------------------------------------------------------
  function fName(f) { return state.lang === "en" ? f.en : f.zh; }
  function sName(s) { return state.lang === "en" ? s.en : s.zh; }
  function getFighter(id) {
    return state.fighterMap[String(id)] || state.fighterMap["random"] || state.fighters[0];
  }
  function getBrain(key) {
    return (state.catalog?.brains || []).find(b => b.key === key) || state.catalog?.brains?.[0];
  }

  function formatDeviceOption(dk) {
    const en = state.lang === "en";
    if (dk === "auto") return en ? "Auto (Smart Assign)" : "自动分配 (即插即用)";
    if (dk === "kb1")  return en ? "⌨️ Keyboard 1 (WASD)" : "⌨️ 键盘 1 (WASD)";
    if (dk === "kb2")  return en ? "⌨️ Keyboard 2 (Numpad)" : "⌨️ 键盘 2 (副键盘)";
    if (dk.startsWith("pad")) {
      const idx = dk.slice(3);
      const p = state.gamepads[idx];
      if (p?.connected) return `🎮 ${p.name || ("Pad #" + (Number(idx) + 1))}`;
      return en ? `🎮 Pad #${Number(idx) + 1} (Offline)` : `🎮 手柄 #${Number(idx) + 1} (未插入)`;
    }
    return dk;
  }

  function getGamepadSig(pads) {
    let s = "";
    for (let i = 0; i < 4; i++) {
      const p = pads?.[String(i)];
      s += `${i}:${p?.connected ? 1 : 0}:${p?.name || ""}|`;
    }
    return s;
  }

  function syncBattleDeviceSelects() {
    const center = $("#arenaCenter");
    if (!center) return;
    center.querySelectorAll('select[data-field="device"] option').forEach(opt => {
      const nextLabel = formatDeviceOption(opt.value);
      if (opt.textContent !== nextLabel) opt.textContent = nextLabel;
    });
  }

  function formatPadTokensShort(tokens) {
    if (!Array.isArray(tokens) || !tokens.length) return state.lang === "en" ? "Unbound" : "未绑定";
    const map = state.lang === "en" ? state.catalog.pad_token_labels_en : state.catalog.pad_token_labels_zh;
    const x = tokens.find(t => t.startsWith("X1 ")) || tokens[0];
    return map[x] || x.replace(/^X1 |^J1 /, "");
  }

  function formatPadTokensTooltip(tokens) {
    if (!Array.isArray(tokens) || !tokens.length) return state.lang === "en" ? "Unbound" : "未绑定";
    const map = state.lang === "en" ? state.catalog.pad_token_labels_en : state.catalog.pad_token_labels_zh;
    const seen = new Set();
    const parts = [];
    for (const tok of tokens) {
      const lbl = map[tok] || tok.replace(/^X1 |^J1 /, "");
      if (!seen.has(lbl)) { seen.add(lbl); parts.push(lbl); }
    }
    return parts.join(" + ");
  }

  function expandPadBindingTokens(act, norm) {
    /* When binding a direction to D-Pad / POV, keep Left Stick dual-linked just like the default preset! */
    const dpadCombos = {
      "X1 DpadUp":    ["X1 DpadUp",    "X1 LStickUp",    "J1 POV1U"],
      "J1 POV1U":     ["X1 DpadUp",    "X1 LStickUp",    "J1 POV1U"],
      "X1 DpadDown":  ["X1 DpadDown",  "X1 LStickDown",  "J1 POV1D"],
      "J1 POV1D":     ["X1 DpadDown",  "X1 LStickDown",  "J1 POV1D"],
      "X1 DpadLeft":  ["X1 DpadLeft",  "X1 LStickLeft",  "J1 POV1L"],
      "J1 POV1L":     ["X1 DpadLeft",  "X1 LStickLeft",  "J1 POV1L"],
      "X1 DpadRight": ["X1 DpadRight", "X1 LStickRight", "J1 POV1R"],
      "J1 POV1R":     ["X1 DpadRight", "X1 LStickRight", "J1 POV1R"],
    };
    if ((act === "Up" || act === "Down" || act === "Left" || act === "Right") && dpadCombos[norm]) {
      return [...dpadCombos[norm]];
    }
    return [norm];
  }

  // Browser KeyboardEvent.code -> BizHawk Key Token
  function eventToBizHawkKey(ev) {
    const code = ev.code || "";
    if (code.startsWith("Key") && code.length === 4) return code.slice(3);
    if (code.startsWith("Digit") && code.length === 6) return "D" + code.slice(5);
    if (code.startsWith("Numpad")) {
      const rest = code.slice(6);
      const npMap = { Add: "KeypadAdd", Subtract: "KeypadSubtract", Multiply: "KeypadMultiply", Divide: "KeypadDivide", Decimal: "KeypadDecimal", Enter: "KeypadEnter" };
      return npMap[rest] || ("Keypad" + rest);
    }
    const map = {
      ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right",
      Space: "Space", Enter: "Enter", Backspace: "Backspace", Tab: "Tab",
      ShiftLeft: "LShift", ShiftRight: "RShift", ControlLeft: "LCtrl", ControlRight: "RCtrl",
      AltLeft: "LAlt", AltRight: "RAlt",
      Comma: "Comma", Period: "Period", Slash: "Slash", Semicolon: "Semicolon",
      Quote: "Apostrophe", BracketLeft: "LeftBracket", BracketRight: "RightBracket",
      Backslash: "Backslash", Minus: "Minus", Equal: "Equals", Backquote: "Grave",
    };
    return map[code] || (ev.key?.length === 1 ? ev.key.toUpperCase() : code);
  }

  function formatKbDisplay(tok) {
    const m = {
      Comma: ",", Period: ".", Slash: "/", Semicolon: ";", Apostrophe: "'",
      LeftBracket: "[", RightBracket: "]", Backslash: "\\",
      Up: "↑", Down: "↓", Left: "←", Right: "→",
      Keypad0: "Num0", Keypad1: "Num1", Keypad2: "Num2", Keypad3: "Num3",
      Keypad4: "Num4", Keypad5: "Num5", Keypad6: "Num6", Keypad7: "Num7",
      Keypad8: "Num8", Keypad9: "Num9", KeypadEnter: "NumEnt",
    };
    return m[tok] || tok || "-";
  }

  // ---- 5. Header ROM Pill & Studio Status Dots ------------------------------
  function renderRomBanner() {
    const ban = $("#globalRomBanner");
    if (!ban) return;
    const isStudio = String(state.activeTab || "").startsWith("studio:");
    const show = !state.rom && !isStudio;
    ban.classList.toggle("hidden", !show);
    if (!show) return;
    const t = $("#grbTitle");
    const d = $("#grbDesc");
    const b = $("#btnBannerImportRom");
    if (state.lang === "en") {
      if (t) t.textContent = "No Local MD ROM Imported Yet";
      if (d) d.textContent = "Zero copyrighted ROM assets are bundled. Portraits, stages, battles & online play decode live from your own legal MD ROM (JP 71CEAC6F recommended).";
      if (b) b.textContent = "📂 Import ROM Now";
    } else {
      if (t) t.textContent = "尚未导入《幽游白书：魔强统一战》本地 ROM";
      if (d) d.textContent = "启动器零版权内置素材：角色头像、舞台预览、实战与联机均需由您导入自备的合法 MD ROM（推荐日版原版 71CEAC6F）。";
      if (b) b.textContent = "📂 立即导入 ROM";
    }
  }

  function renderRomPill() {
    renderRomBanner();
    const pill = $("#btnRomPill");
    const lbl = $("#romLabel");
    const crc = $("#romCrc");
    const swap = pill.querySelector(".rom-swap");
    pill.classList.remove("rom-green", "rom-yellow", "rom-missing");

    if (!state.rom) {
      pill.classList.add("rom-missing");
      lbl.textContent = state.lang === "en" ? "No ROM Loaded — Click to Select Official MD ROM" : "尚未导入 ROM — 点击选择原版 ROM";
      crc.textContent = "";
      swap.textContent = I18N[state.lang].pickRom;
      return;
    }

    const tier = state.rom.tier || "yellow";
    pill.classList.add(tier === "green" ? "rom-green" : "rom-yellow");
    if (tier === "green") {
      lbl.textContent = state.lang === "en" ? "JP Official ROM · 100% Native" : "日版原版 · 100% 原生适配";
    } else {
      lbl.textContent = state.rom.name || "MD ROM";
    }
    crc.textContent = state.rom.crc32 || "";
    swap.textContent = I18N[state.lang].changeRom;
  }

  function renderStudioDots() {
    for (const [k, meta] of Object.entries(STUDIO_META)) {
      const dot = $(meta.dot);
      const running = Boolean(state.studios?.[k]?.running);
      if (dot) dot.classList.toggle("running", running);
    }
    const c = state.studios;
    if ($("#cardBadgeChar")) $("#cardBadgeChar").textContent = c.character?.running ? `RUNNING · PORT ${c.character.port}` : "CHARACTER STUDIO · 懒启动内置标签";
    if ($("#cardBadgeHd"))   $("#cardBadgeHd").textContent   = c.hd?.running ? `RUNNING · PORT ${c.hd.port}` : "HD PACK STUDIO · 懒启动内置标签";
    if ($("#cardBadgeStage")) $("#cardBadgeStage").textContent = c.stage?.running ? `RUNNING · PORT ${c.stage.port}` : "STAGE STUDIO · 懒启动内置标签";
  }

  // ---- 6. Render Battle Lobby -----------------------------------------------
  function renderModeTabs() {
    const curMode = state.settings.mode;
    const wrap = $("#modeTabs");
    wrap.innerHTML = state.catalog.modes.map(m => `
      <button class="mode-tab ${m.key === curMode ? "active" : ""}" data-mode="${m.key}">
        ${state.lang === "en" ? m.en : m.zh}
      </button>
    `).join("");
    wrap.querySelectorAll(".mode-tab").forEach(btn => {
      btn.addEventListener("click", () => {
        state.settings.mode = btn.dataset.mode;
        playSfx("confirm");
        persistSettings();
        renderBattleView();
      });
    });
  }

  function renderScenarioChips() {
    const curMode = state.settings.mode;
    const list = state.catalog.quick_scenarios[curMode] || [];
    const modeObj = state.catalog.modes.find(m => m.key === curMode);
    const curRoster = state.settings.roster_by_mode[curMode];
    const curBrains = modeObj.slots.map(sl => curRoster[String(sl)].brain);
    const wrap = $("#scenarioChips");
    wrap.innerHTML = list.map(sc => {
      const matched = sc.brains.every((b, idx) => curBrains[idx] === b);
      return `<button class="sc-chip ${matched ? "active" : ""}" data-sc="${sc.id}">${state.lang === "en" ? sc.en : sc.zh}</button>`;
    }).join("");
    wrap.querySelectorAll(".sc-chip").forEach(btn => {
      btn.addEventListener("click", () => {
        const sc = list.find(x => x.id === btn.dataset.sc);
        if (!sc) return;
        modeObj.slots.forEach((sl, idx) => {
          curRoster[String(sl)].brain = sc.brains[idx];
          if (sc.devices?.[idx]) curRoster[String(sl)].device = sc.devices[idx];
        });
        playSfx("confirm");
        persistSettings();
        renderBattleView();
        toast(`⚡ ${state.lang === "en" ? sc.en : sc.zh}`);
      });
    });
  }

  function buildPortraitHTML(f) {
    if (!f || f.id === "random") {
      return `
        <div class="portrait-random"><div class="q-mark">?</div><span>RANDOM</span></div>
        <div class="portrait-hover-hint">${state.lang === "en" ? "PICK" : "更换角色"}</div>
      `;
    }
    if (!f.portrait_url) {
      return `
        <div class="portrait-random portrait-norom">
          <div class="q-mark">${escHtml(fName(f).slice(0, 1))}</div>
          <span>${state.lang === "en" ? "IMPORT ROM" : "需导入 ROM"}</span>
        </div>
        <div class="portrait-hover-hint">${state.lang === "en" ? "PICK" : "更换角色"}</div>
      `;
    }
    return `
      <img src="${assetUrl(f.portrait_url)}" alt="${fName(f)}" class="${f.pixelated ? "pixelated" : ""}" />
      <div class="portrait-hover-hint">${state.lang === "en" ? "CHANGE" : "点击换将"}</div>
    `;
  }

  function formatStyleShort(s) {
    if (state.lang === "en") {
      const m = { "-1": "🎲 Random Persona", "0": "👑 All-Rounder", "1": "🛡 Anti-Boss", "2": "⚡ Guard-Breaker", "3": "🌀 Wildcard" };
      return m[String(s.id)] || s.en;
    }
    const m = { "-1": "🎲 随机分身", "0": "👑 全能纳什", "1": "🛡 破Boss反压", "2": "⚡ 破防进攻", "3": "🌀 乱战奇袭" };
    return m[String(s.id)] || s.zh;
  }

  function buildContextControlHTML(slot, seat, brain) {
    if (brain.kind === "human") {
      return `
        <div class="ctl-group">
          <span class="ctl-label">${state.lang === "en" ? "CONTROLLER" : "输入控制器"}</span>
          <select class="arcade-select" data-slot="${slot}" data-field="device">
            ${state.catalog.device_keys.map(dk => `<option value="${dk}" ${seat.device === dk ? "selected" : ""}>${formatDeviceOption(dk)}</option>`).join("")}
          </select>
        </div>
      `;
    }
    if (brain.supports_style) {
      return `
        <div class="ctl-group">
          <span class="ctl-label">${state.lang === "en" ? "AI PERSONA" : "AI 生态位流派"}</span>
          <select class="arcade-select" data-slot="${slot}" data-field="style_id">
            ${state.catalog.styles.map(s => `<option value="${s.id}" ${Number(seat.style_id) === s.id ? "selected" : ""}>${formatStyleShort(s)}</option>`).join("")}
          </select>
        </div>
      `;
    }
    const pillTxt = state.lang === "en" ? brain.desc_en : brain.desc_zh;
    return `
      <div class="ctl-group">
        <span class="ctl-label">${state.lang === "en" ? "ENGINE INFO" : "引擎特性"}</span>
        <div class="ctl-static-pill" title="${pillTxt}">${pillTxt || "AI"}</div>
      </div>
    `;
  }

  function buildHeroCard(modeKey, slot, isRight, compactPortrait = false) {
    const seat = state.settings.roster_by_mode[modeKey][String(slot)];
    const meta = state.catalog.team_meta[modeKey][String(slot)];
    const f = getFighter(seat.char_id);
    const brain = getBrain(seat.brain);
    const badgeCls = brain.kind === "human" ? "human" : (brain.kind === "rom_cpu" ? "rom" : "");
    const badgeTxt = brain.kind === "human" ? (slot === 0 ? "1P" : `${slot + 1}P`) : brain.badge;
    const modTag = f.kind === "char_mod" ? `<span class="mod-pill-mini">★ MOD</span>`
      : (f.kind === "skill_mod" ? `<span class="mod-pill-mini">⚡ SKILL</span>` : "");

    return `
      <div class="fighter-card ${isRight ? "side-right" : ""}" style="--seat-color:${meta.color}">
        <div class="fc-top">
          <button class="portrait-btn" data-pick-slot="${slot}" ${compactPortrait ? 'style="width:108px;height:108px;"' : ""} title="点击打开街机选人网格">
            ${buildPortraitHTML(f)}
          </button>
          <div class="fc-meta">
            <div class="fc-badges">
              <span class="seat-badge">${state.lang === "en" ? meta.en : meta.zh}</span>
              <span class="ingame-badge ${badgeCls}">${badgeTxt}</span>
              ${modTag}
            </div>
            <div class="fc-name-row">
              <div class="fc-name" ${compactPortrait ? 'style="font-size:19px;"' : ""}>${fName(f)}</div>
              <button class="btn-dice" data-roll-slot="${slot}" title="随机抽取一位斗士">🎲 ${state.lang === "en" ? "Roll" : "随机"}</button>
            </div>
            <div class="hud-bars">
              <div class="hud-bar-row"><span class="bar-kanji hp">体</span><div class="bar-track hp"><div class="bar-fill hp" style="width:${f.hp}%"></div></div></div>
              <div class="hud-bar-row"><span class="bar-kanji sp">霊</span><div class="bar-track sp"><div class="bar-fill sp" style="width:${f.sp}%"></div></div></div>
            </div>
          </div>
        </div>
        <div class="fc-controls">
          <div class="ctl-group">
            <span class="ctl-label">${state.lang === "en" ? "PLAYER / AI ENGINE" : "控制方 / AI 版本"}</span>
            <select class="arcade-select" data-slot="${slot}" data-field="brain">
              ${state.catalog.brains.map(b => `<option value="${b.key}" ${seat.brain === b.key ? "selected" : ""}>${state.lang === "en" ? b.en : b.zh}</option>`).join("")}
            </select>
          </div>
          ${buildContextControlHTML(slot, seat, brain)}
        </div>
      </div>
    `;
  }

  function buildMiniSeatCard(slot) {
    const curMode = state.settings.mode;
    const seat = state.settings.roster_by_mode[curMode][String(slot)];
    const meta = state.catalog.team_meta[curMode][String(slot)];
    const f = getFighter(seat.char_id);
    const brain = getBrain(seat.brain);
    const badgeCls = brain.kind === "human" ? "human" : (brain.kind === "rom_cpu" ? "rom" : "");
    const badgeTxt = brain.kind === "human" ? `${slot + 1}P` : brain.badge;

    let secondCtl = "";
    if (brain.kind === "human") {
      secondCtl = `
        <select class="arcade-select" data-slot="${slot}" data-field="device">
          ${state.catalog.device_keys.map(dk => `<option value="${dk}" ${seat.device === dk ? "selected" : ""}>${formatDeviceOption(dk)}</option>`).join("")}
        </select>`;
    } else if (brain.supports_style) {
      secondCtl = `
        <select class="arcade-select" data-slot="${slot}" data-field="style_id">
          ${state.catalog.styles.map(s => `<option value="${s.id}" ${Number(seat.style_id) === s.id ? "selected" : ""}>${formatStyleShort(s)}</option>`).join("")}
        </select>`;
    } else {
      secondCtl = `<div class="ctl-static-pill">${state.lang === "en" ? brain.desc_en : brain.desc_zh}</div>`;
    }

    return `
      <div class="seat-mini-card" style="--seat-color:${meta.color}">
        <button class="portrait-btn" data-pick-slot="${slot}" title="点击更换角色">
          ${buildPortraitHTML(f)}
        </button>
        <div class="smc-body">
          <div class="smc-head">
            <div class="smc-head-left">
              <span class="seat-badge">${state.lang === "en" ? meta.en : meta.zh}</span>
              <span class="ingame-badge ${badgeCls}">${badgeTxt}</span>
              <span class="smc-name">${fName(f)}</span>
            </div>
            <button class="btn-dice" data-roll-slot="${slot}" title="随机角色">🎲</button>
          </div>
          <div class="smc-controls">
            <select class="arcade-select" data-slot="${slot}" data-field="brain">
              ${state.catalog.brains.map(b => `<option value="${b.key}" ${seat.brain === b.key ? "selected" : ""}>${state.lang === "en" ? b.en : b.zh}</option>`).join("")}
            </select>
            ${secondCtl}
          </div>
        </div>
      </div>
    `;
  }

  function renderArena() {
    const center = $("#arenaCenter");
    const curMode = state.settings.mode;
    if (curMode === "1v1") {
      center.innerHTML = `
        <div class="vs-layout-1v1">
          ${buildHeroCard("1v1", 0, false)}
          <div class="vs-emblem"><div class="vs-ring"><span class="vs-text">VS</span></div><div class="vs-sub">ROUND 1</div></div>
          ${buildHeroCard("1v1", 3, true)}
        </div>`;
    } else if (curMode === "2v2") {
      center.innerHTML = `
        <div class="vs-layout-2v2">
          <div class="team-col">
            <div class="team-banner blue">◆ ${state.lang === "en" ? "TEAM BLUE (1P + 2P)" : "蓝队阵营 · 1P + 2P"}</div>
            ${buildMiniSeatCard(0)}
            ${buildMiniSeatCard(1)}
          </div>
          <div class="vs-emblem"><div class="vs-ring" style="width:68px;height:68px;"><span class="vs-text" style="font-size:30px;">VS</span></div><div class="vs-sub">2 ON 2</div></div>
          <div class="team-col">
            <div class="team-banner red">◆ ${state.lang === "en" ? "TEAM RED (3P + 4P)" : "红队阵营 · 3P + 4P"}</div>
            ${buildMiniSeatCard(2)}
            ${buildMiniSeatCard(3)}
          </div>
        </div>`;
    } else if (curMode === "1v3") {
      center.innerHTML = `
        <div class="vs-layout-1v3">
          <div class="team-col">
            <div class="team-banner boss">👑 ${state.lang === "en" ? "SOLO BOSS (1P)" : "孤胆魔王 · 1P 迎战三人"}</div>
            ${buildHeroCard("1v3", 0, false, true)}
          </div>
          <div class="vs-emblem"><div class="vs-ring" style="width:68px;height:68px;"><span class="vs-text" style="font-size:30px;">VS</span></div><div class="vs-sub">1 VS 3</div></div>
          <div class="team-col">
            <div class="team-banner red">⚔ ${state.lang === "en" ? "CHALLENGERS (2P + 3P + 4P)" : "围攻小队 · 2P + 3P + 4P"}</div>
            ${buildMiniSeatCard(1)}
            ${buildMiniSeatCard(2)}
            ${buildMiniSeatCard(3)}
          </div>
        </div>`;
    } else {
      center.innerHTML = `<div class="vs-layout-ffa">${[0, 1, 2, 3].map(sl => buildMiniSeatCard(sl)).join("")}</div>`;
    }

    center.querySelectorAll("[data-pick-slot]").forEach(btn => {
      btn.addEventListener("click", () => openCharModal(Number(btn.dataset.pickSlot)));
    });
    center.querySelectorAll("[data-roll-slot]").forEach(btn => {
      btn.addEventListener("click", () => {
        const sl = String(btn.dataset.rollSlot);
        const pool = state.fighters.filter(x => x.id !== "random");
        const pick = pool[Math.floor(Math.random() * pool.length)];
        state.settings.roster_by_mode[curMode][sl].char_id = pick.id;
        playSfx("tick");
        persistSettings();
        renderBattleView();
      });
    });
    center.querySelectorAll("select[data-slot]").forEach(sel => {
      sel.addEventListener("change", () => {
        const sl = String(sel.dataset.slot);
        const field = sel.dataset.field;
        state.settings.roster_by_mode[curMode][sl][field] = field === "style_id" ? Number(sel.value) : sel.value;
        playSfx("tick");
        persistSettings();
        renderBattleView();
      });
    });

    const wrapSL = $("#wrapSingleLane");
    const hasV28 = curMode === "1v1" && ["0", "3"].some(sl => String(state.settings.roster_by_mode["1v1"][sl].brain).startsWith("v22_"));
    wrapSL.style.opacity = hasV28 ? "1" : "0.35";
    wrapSL.style.pointerEvents = hasV28 ? "auto" : "none";
  }

  function renderStageStrip() {
    const curStageId = String(state.settings.stage || "random");
    const active = state.stages.find(s => s.id === curStageId) || state.stages[0];
    if (!active) return;

    $("#stageActiveName").textContent = sName(active);
    const anyHdActive = state.fighters.some(f => f.is_hd) || state.stages.some(s => !s.is_mod && s.is_hd);
    const modePill = $("#assetModePill");
    if (modePill) {
      modePill.classList.toggle("is-hd", anyHdActive);
      modePill.textContent = anyHdActive
        ? (state.lang === "en" ? "✨ HD Pack Active" : "✨ 高清包素材生效中")
        : (state.lang === "en" ? "1994 Vanilla ROM" : "1994 原版像素素材");
    }

    const pB = $("#stagePlaneB");
    const pA = $("#stagePlaneA");
    pB.classList.toggle("pixelated", Boolean(active.pixelated));
    pA.classList.toggle("pixelated", Boolean(active.pixelated));
    pB.style.backgroundImage = active.bg_b ? `url('${assetUrl(active.bg_b)}')` : "none";
    if (active.bg_a) {
      pA.style.backgroundImage = `url('${assetUrl(active.bg_a)}')`;
      pA.style.opacity = "1";
    } else {
      pA.style.backgroundImage = "none";
      pA.style.opacity = "0";
    }

    const strip = $("#stageStrip");
    strip.innerHTML = state.stages.map(s => {
      if (s.random) {
        return `
          <button class="stage-thumb st-random ${s.id === curStageId ? "active" : ""}" data-stage="${s.id}">
            <span class="st-dice">🎲</span>
            <span class="st-label">${sName(s)}</span>
          </button>`;
      }
      const pixCls = s.pixelated ? "pixelated" : "";
      let thumbImg = "";
      if (s.thumb) {
        thumbImg = `<img class="${pixCls}" src="${assetUrl(s.thumb)}" alt="${sName(s)}" />`;
      } else if (s.bg_b) {
        thumbImg = `<img class="${pixCls}" src="${assetUrl(s.bg_b)}" alt="${sName(s)}" />${s.bg_a ? `<img class="st-fg ${pixCls}" src="${assetUrl(s.bg_a)}" alt="" />` : ""}`;
      }
      return `
        <button class="stage-thumb ${s.id === curStageId ? "active" : ""}" data-stage="${s.id}">
          ${thumbImg}
          ${s.is_mod ? `<span class="st-mod-star">MOD</span>` : ""}
          <span class="st-label">${sName(s)}</span>
        </button>`;
    }).join("");

    strip.querySelectorAll(".stage-thumb").forEach(btn => {
      btn.addEventListener("click", () => {
        state.settings.stage = btn.dataset.stage;
        playSfx("tick");
        persistSettings();
        renderStageStrip();
        renderDock();
      });
    });
  }

  function syncQuickSwitches() {
    $("#swHd").checked = Boolean(state.settings.hd_renderer);
    $("#swHd").disabled = !state.mods.hd_client_available;
    $("#swSingleLane").checked = Boolean(state.settings.single_lane);
    $("#swReplay").checked = Boolean(state.settings.record_replay);
    $("#swSound").checked = Boolean(state.settings.sound_on);
    $("#stageScanlines").style.opacity = state.settings.hd_renderer ? "0.42" : "0.72";
  }

  function renderDock() {
    const orb = $("#statusOrb");
    const main = $("#statusMain");
    const sub = $("#statusSub");
    const btnStart = $("#btnStartBattle");
    const btnVanilla = $("#btnStartVanilla");
    const btnStop = $("#btnStopBattle");

    if (state.battle.running) {
      orb.className = "status-orb running";
      main.textContent = state.battle.text || (state.lang === "en" ? "Live Battle Running..." : "实战运行中...");
      btnStart.classList.add("is-running");
      btnStart.disabled = true;
      btnStart.querySelector("strong").textContent = state.lang === "en" ? "LIVE" : "对局运行中";
      if (btnVanilla) btnVanilla.disabled = true;
      btnStop.disabled = false;
    } else {
      btnStart.classList.remove("is-running");
      btnStart.disabled = !state.rom;
      btnStart.querySelector("strong").textContent = I18N[state.lang].startFight;
      if (btnVanilla) btnVanilla.disabled = !state.rom;
      btnStop.disabled = true;
      if (state.aiError) {
        orb.className = "status-orb error";
        main.textContent = `AI 引擎异常: ${state.aiError}`;
      } else if (!state.rom) {
        orb.className = "status-orb warming";
        main.textContent = state.lang === "en" ? "Please select your official MD ROM from the top bar" : "请先点击顶部状态栏选择您的原版 ROM 文件";
      } else if (!state.aiReady) {
        orb.className = "status-orb warming";
        main.textContent = state.lang === "en" ? "Warming up Neural AI runtime..." : "正在后台预热神经网络 AI 推理引擎（可直接开战）...";
      } else {
        orb.className = "status-orb ready";
        main.textContent = state.battle.state === "error" && state.battle.text
          ? state.battle.text
          : (state.lang === "en" ? "AI Engine & ROM Ready — Click FIGHT!" : "AI 引擎与日版 ROM 已就绪 · 随时开战");
      }
    }

    if (state.settings && state.catalog) {
      const curMode = state.settings.mode;
      const modeObj = state.catalog.modes.find(m => m.key === curMode);
      const activeStage = state.stages.find(s => s.id === String(state.settings.stage)) || state.stages[0];
      const parts = modeObj.slots.map(sl => {
        const seat = state.settings.roster_by_mode[curMode][String(sl)];
        const f = getFighter(seat.char_id);
        const b = getBrain(seat.brain);
        return `${fName(f)}(${b.kind === "human" ? `${sl + 1}P` : b.badge})`;
      });
      const matchup = curMode === "1v1" ? `${parts[0]} vs ${parts[1]}` : parts.join(" · ");
      const ren = state.settings.hd_renderer ? "HD-2D" : "1994 原版";
      sub.textContent = `${state.lang === "en" ? modeObj.en : modeObj.zh} · ${matchup} · ${activeStage ? sName(activeStage) : ""} · ${ren}`;
    }
  }

  function renderBattleView() {
    if (!state.settings || !state.catalog) return;
    renderModeTabs();
    renderScenarioChips();
    renderArena();
    renderStageStrip();
    syncQuickSwitches();
    renderDock();
  }

  // ---- 7. Arcade Character Select Modal -------------------------------------
  function openCharModal(slot) {
    state.activeCharSlot = slot;
    const meta = state.catalog.team_meta[state.settings.mode][String(slot)];
    const pill = $("#cmSeatPill");
    pill.textContent = state.lang === "en" ? meta.en : meta.zh;
    pill.style.background = meta.color;
    $("#charModal").classList.remove("hidden");
    playSfx("confirm");
    renderCharGrid();
    const curId = state.settings.roster_by_mode[state.settings.mode][String(slot)].char_id;
    updateCharPreview(getFighter(curId));
  }

  function closeCharModal() {
    $("#charModal").classList.add("hidden");
    state.activeCharSlot = null;
  }

  function updateCharPreview(f) {
    if (!f) return;
    const img = $("#cmpImg");
    if (f.portrait_url) {
      img.src = assetUrl(f.portrait_url);
      img.style.opacity = "1";
      img.classList.toggle("pixelated", Boolean(f.pixelated));
    } else {
      img.src = assetUrl("/assets/app_icon.png");
      img.style.opacity = "0.85";
      img.classList.remove("pixelated");
    }
    $("#cmpTag").textContent = f.kind === "vanilla" ? "ORIGINAL · 1994" : (f.kind === "char_mod" ? "★ CUSTOM FIGHTER MOD" : (f.kind === "skill_mod" ? "⚡ VANILLA SKILL MOD" : "RANDOM SELECT"));
    $("#cmpName").textContent = fName(f);
    $("#cmpEn").textContent = String(f.en || "").toUpperCase();
    $("#cmpHp").style.width = `${f.hp || 85}%`;
    $("#cmpSp").style.width = `${f.sp || 85}%`;
    $("#cmpBio").textContent = state.lang === "en" ? (f.bio_en || f.bio_zh || "") : (f.bio_zh || "");
    const tags = state.lang === "en" ? (f.tags_en || f.tags_zh || []) : (f.tags_zh || []);
    $("#cmpChips").innerHTML = tags.map(t => `<span class="m-tag">${t}</span>`).join("");
  }

  function renderCharGrid() {
    const grid = $("#cmGrid");
    const curId = state.activeCharSlot !== null ? String(state.settings.roster_by_mode[state.settings.mode][String(state.activeCharSlot)].char_id) : "";
    const list = state.fighters.filter(f => {
      if (state.activeCharFilter === "vanilla") return f.kind === "vanilla" || f.kind === "random";
      if (state.activeCharFilter === "mod") return f.kind === "char_mod" || f.kind === "skill_mod";
      return true;
    });

    grid.innerHTML = list.map(f => {
      const badge = f.kind === "char_mod" ? `<span class="cm-cell-badge">★ MOD</span>`
        : (f.kind === "skill_mod" ? `<span class="cm-cell-badge skill">⚡ 技能</span>` : "");
      const media = f.portrait_url
        ? `<img class="cm-cell-img ${f.pixelated ? "pixelated" : ""}" src="${assetUrl(f.portrait_url)}" alt="${fName(f)}" />`
        : `<div class="cm-cell-img portrait-random"><div class="q-mark" style="font-size:44px;">?</div><span>RANDOM</span></div>`;
      return `
        <button class="cm-cell ${f.id === curId ? "selected" : ""}" data-fid="${f.id}">
          ${badge}
          ${media}
          <div class="cm-cell-name">${fName(f)}</div>
        </button>`;
    }).join("");

    grid.querySelectorAll(".cm-cell").forEach(cell => {
      const f = getFighter(cell.dataset.fid);
      cell.addEventListener("mouseenter", () => { updateCharPreview(f); playSfx("tick"); });
      cell.addEventListener("click", () => {
        if (state.activeCharSlot !== null) {
          state.settings.roster_by_mode[state.settings.mode][String(state.activeCharSlot)].char_id = f.id;
          playSfx("confirm");
          persistSettings();
          closeCharModal();
          renderBattleView();
        }
      });
    });
  }

  // ---- 8. Unified Mods Hub & GameBanana Subscriptions -----------------------
  async function refreshModsFromDisk(silent = false) {
    try {
      const res = await apiGet("/api/v1/mods");
      if (res.ok) {
        if (res.asset_rev) state.assetRev = res.asset_rev;
        state.mods = res.mods;
        state.fighters = res.fighters;
        state.fighterMap = Object.fromEntries(res.fighters.map(f => [f.id, f]));
        state.stages = res.stages;
        renderModsView();
        renderBattleView();
        renderSettingsPreview();
        if (!silent) toast("↻ 已刷新本地角色、地图与高清包列表");
      }
    } catch (err) {
      if (!silent) toast(`刷新失败: ${err.message}`);
    }
  }

  function escHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtBytes(n) {
    const b = Number(n || 0);
    if (!Number.isFinite(b) || b <= 0) return "";
    if (b >= 1048576) return `${(b / 1048576).toFixed(1)} MB`;
    if (b >= 1024) return `${Math.round(b / 1024)} KB`;
    return `${b} B`;
  }

  function fmtSpeed(bps) {
    const v = Number(bps || 0);
    if (!Number.isFinite(v) || v <= 0) return "";
    if (v >= 1048576) return `${(v / 1048576).toFixed(1)} MB/s`;
    if (v >= 1024) return `${Math.round(v / 1024)} KB/s`;
    return `${Math.round(v)} B/s`;
  }

  function fmtEta(sec) {
    const s = Number(sec);
    if (!Number.isFinite(s) || s <= 0) return "";
    if (s >= 3600) {
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      return `${h}h${m}m`;
    }
    if (s >= 60) {
      const m = Math.floor(s / 60);
      const r = Math.floor(s % 60);
      return `${m}m${r}s`;
    }
    return `${Math.max(1, Math.round(s))}s`;
  }

  function getSavedSubProxy() {
    return String((state.settings && state.settings.mod_download_proxy) || (state.mods && state.mods.mod_download_proxy) || "").trim();
  }

  function updateSubProxyUi() {
    const proxy = getSavedSubProxy();
    const btn = $("#btnToggleSubProxy");
    const row = $("#subsProxyRow");
    const inp = $("#inputSubProxy");
    const en = state.lang === "en";
    if (btn) {
      btn.classList.toggle("active", Boolean(proxy));
      if (proxy) {
        const shortProxy = proxy.replace(/^https?:\/\//i, "");
        btn.textContent = en ? `🌐 Proxy: ${shortProxy}` : `🌐 代理: ${shortProxy}`;
      } else {
        btn.textContent = en ? "🌐 Proxy: Default" : "🌐 代理: 默认";
      }
    }
    if (row) row.classList.toggle("hidden", !state.subProxyOpen);
    if (inp && document.activeElement !== inp) inp.value = proxy;
  }

  async function startModDownloadJob(itemPayload, fileUrl, mirrorUrls = []) {
    const res = await apiPost("/api/v1/mods/subs/download", {
      item: itemPayload,
      file_url: fileUrl,
      mirror_urls: mirrorUrls,
    });
    if (res.ok) {
      state.dlDismissedJobId = 0;
      const errBar = $("#dlErrorBar");
      if (errBar) errBar.classList.add("hidden");
      const bar = $("#dlProgressBar");
      if (bar) {
        bar.classList.remove("hidden");
        $("#dlText").textContent = `🔗 正在连接下载 ${itemPayload.name || "Mod"}...`;
        const metaEl = $("#dlMeta");
        if (metaEl) metaEl.textContent = mirrorUrls.length ? `多镜像 (${1 + mirrorUrls.length} 源)` : "";
        $("#dlFill").style.width = "0%";
      }
      toast(`⬇ 开始下载安装: ${itemPayload.name || "Mod"}`);
    } else {
      toast(`⚠ ${res.error}`, 4500);
    }
    return res;
  }

  async function fetchCommunitySubs({ silent = false, force = false } = {}) {
    const subs = state.mods.subscriptions || [];
    if (!subs.length) {
      state.subFeeds = [];
      state.subFetchedOnce = true;
      renderModsView();
      return;
    }
    if (state.subFetching) return;
    if (!force && state.subFetchedOnce) return;

    state.subFetching = true;
    renderModsView();
    if (!silent) toast("🌐 正在并发拉取社区订阅列表...");
    try {
      const res = await apiPost("/api/v1/mods/subs/fetch", { force: Boolean(force) });
      if (res.ok) {
        state.subFeeds = res.feeds || [];
        if (Array.isArray(res.subscriptions)) {
          state.mods.subscriptions = res.subscriptions;
          if (state.settings) state.settings.mod_subscriptions = res.subscriptions;
        }
        if (typeof res.mod_download_proxy === "string") {
          state.mods.mod_download_proxy = res.mod_download_proxy;
          if (state.settings) state.settings.mod_download_proxy = res.mod_download_proxy;
        }
        state.subFetchedOnce = true;
        const now = new Date();
        const hh = String(now.getHours()).padStart(2, "0");
        const mm = String(now.getMinutes()).padStart(2, "0");
        state.subLastFetchText = `${hh}:${mm}`;
        if (!silent) {
          const totalItems = state.subFeeds.reduce((acc, f) => acc + ((f.ok && Array.isArray(f.items)) ? f.items.length : 0), 0);
          toast(`✅ 已拉取 ${totalItems} 个社区 Mod`);
        }
      } else if (!silent) {
        toast(`⚠ ${res.error || "拉取社区列表失败"}`);
      }
    } catch (err) {
      if (!silent) toast(`⚠ 拉取失败: ${err.message}`);
    } finally {
      state.subFetching = false;
      renderModsView();
    }
  }

  function renderModsView() {
    const hd = state.mods.hd_packs || [];
    const cm = state.mods.char_mods || [];
    const sm = state.mods.stage_mods || [];
    const subs = state.mods.subscriptions || [];
    $("#cntHd").textContent = String(hd.length);
    $("#cntChar").textContent = String(cm.length);
    $("#cntStage").textContent = String(sm.length);
    const totalSubItems = state.subFeeds.reduce((acc, f) => acc + ((f.ok && Array.isArray(f.items)) ? f.items.length : 0), 0);
    const cntSubsEl = $("#cntSubs");
    if (cntSubsEl) cntSubsEl.textContent = String(state.subFetchedOnce ? totalSubItems : subs.length);
    const enabledCount = hd.filter(x => x.enabled).length + cm.filter(x => x.enabled).length + sm.filter(x => x.enabled).length;
    $("#modsCountBadge").textContent = String(enabledCount);

    const isSubs = state.activeModTab === "subs";
    $("#subsPanel").classList.toggle("hidden", !isSubs);
    $("#subsFeedHeader").classList.toggle("hidden", !isSubs);
    $("#subsErrorBox").classList.toggle("hidden", !isSubs);
    const container = $("#modsList");

    if (isSubs) {
      updateSubProxyUi();
      const btnFetch = $("#btnFetchSubs");
      if (btnFetch) {
        btnFetch.disabled = state.subFetching || !subs.length;
        btnFetch.textContent = state.subFetching ? "⏳ 拉取中..." : "↻ 刷新列表";
      }

      const feedByUrl = new Map(state.subFeeds.map(f => [f.url, f]));
      if (state.activeSubFilter !== "all" && !subs.some(s => s.url === state.activeSubFilter)) {
        state.activeSubFilter = "all";
      }

      // Layer 1: Compact Subscription Sources Strip (NOT mixed into Mod grid!)
      const lbl = $("#subsSourcesLbl");
      if (lbl) lbl.textContent = state.lang === "en" ? `Sources (${subs.length})` : `已订阅源 (${subs.length})`;
      const srcBox = $("#subsSourcesList");
      if (!subs.length) {
        srcBox.innerHTML = `<span class="subs-empty-hint">尚未添加订阅源 — 支持粘贴社区 feed.json（多镜像）、国内直链 (如 CNB Release) 或 GameBanana 链接</span>`;
      } else {
        let chipsHtml = "";
        if (subs.length > 1) {
          chipsHtml += `
            <div class="sub-chip ${state.activeSubFilter === "all" ? "active" : ""}">
              <button type="button" class="sub-chip-btn" data-sub-filter="all">
                <span>全部来源</span>
                <span class="sub-chip-cnt">${totalSubItems}</span>
              </button>
            </div>`;
        }
        chipsHtml += subs.map(s => {
          const f = feedByUrl.get(s.url);
          const dotCls = state.subFetching ? "loading" : (f ? (f.ok ? "ok" : "err") : "");
          const cntTxt = f && f.ok ? `${(f.items || []).length}` : (f && !f.ok ? "!" : "—");
          const active = state.activeSubFilter === s.url;
          const titleTip = `${s.url}${f && !f.ok ? `\n拉取失败: ${f.error}` : ""}`;
          return `
            <div class="sub-chip ${active ? "active" : ""}" title="${escHtml(titleTip)}">
              <button type="button" class="sub-chip-btn" data-sub-filter="${encodeURIComponent(s.url)}">
                <span class="sub-dot ${dotCls}"></span>
                <span class="sub-chip-name">${escHtml(s.name || s.url)}</span>
                <span class="sub-chip-cnt">${cntTxt}</span>
              </button>
              <button type="button" class="sub-chip-icon" data-open-sub="${encodeURIComponent(s.url)}" title="在浏览器打开来源页">↗</button>
              <button type="button" class="sub-chip-icon rm" data-rm-sub="${encodeURIComponent(s.url)}" title="移除此订阅源">✕</button>
            </div>`;
        }).join("");
        srcBox.innerHTML = chipsHtml;

        srcBox.querySelectorAll("[data-sub-filter]").forEach(btn => {
          btn.addEventListener("click", () => {
            const raw = btn.dataset.subFilter;
            const val = raw === "all" ? "all" : decodeURIComponent(raw);
            state.activeSubFilter = (state.activeSubFilter === val && subs.length > 1) ? "all" : val;
            playSfx("tick");
            renderModsView();
          });
        });
        srcBox.querySelectorAll("[data-open-sub]").forEach(btn => {
          btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            const u = decodeURIComponent(btn.dataset.openSub);
            if (desktop?.openExternal) desktop.openExternal(u);
            else window.open(u, "_blank");
          });
        });
        srcBox.querySelectorAll("[data-rm-sub]").forEach(btn => {
          btn.addEventListener("click", async (ev) => {
            ev.stopPropagation();
            const u = decodeURIComponent(btn.dataset.rmSub);
            const res = await apiPost("/api/v1/mods/subs/remove", { url: u });
            if (res.ok) {
              state.settings.mod_subscriptions = res.subscriptions;
              state.mods.subscriptions = res.subscriptions;
              state.subFeeds = state.subFeeds.filter(f => f.url !== u);
              if (state.activeSubFilter === u) state.activeSubFilter = "all";
              renderModsView();
              toast("🗑 已移除订阅源");
            }
          });
        });
      }

      // Layer 2: Dedicated Community Mods List (strictly downloadable Mod cards!)
      const visibleFeeds = state.subFeeds.filter(f => state.activeSubFilter === "all" || f.url === state.activeSubFilter);
      const errFeeds = visibleFeeds.filter(f => !f.ok);
      const errBox = $("#subsErrorBox");
      if (errFeeds.length) {
        errBox.classList.remove("hidden");
        errBox.innerHTML = errFeeds.map(f =>
          `<div class="subs-error-item">⚠ 订阅源「${escHtml(f.name || f.url)}」拉取失败：${escHtml(f.error || "网络错误")}</div>`
        ).join("");
      } else {
        errBox.classList.add("hidden");
        errBox.innerHTML = "";
      }

      const modCards = [];
      for (const feed of visibleFeeds) {
        if (!feed.ok) continue;
        for (const it of (feed.items || []).slice(0, 24)) {
          modCards.push({ it, feed });
        }
      }

      const feedTitleEl = $("#subsFeedTitle");
      const feedMetaEl = $("#subsFeedMeta");
      if (feedTitleEl) {
        const filterName = state.activeSubFilter === "all"
          ? ""
          : ` · ${subs.find(s => s.url === state.activeSubFilter)?.name || ""}`;
        feedTitleEl.innerHTML = `📦 社区可安装 Mod <span class="m-tag">${modCards.length} 项</span>${filterName ? `<span style="font-size:11.5px;color:var(--text-sub);font-weight:600;">${escHtml(filterName)}</span>` : ""}`;
      }
      if (feedMetaEl) {
        if (state.subFetching) feedMetaEl.textContent = "正在同步社区目录（仅拉取轻量 JSON）...";
        else if (state.subLastFetchText) feedMetaEl.textContent = `上次更新 ${state.subLastFetchText} · 进入此页自动拉取`;
        else feedMetaEl.textContent = subs.length ? "进入此页自动拉取" : "添加订阅源后自动拉取";
      }

      if (modCards.length) {
        const subInstalledMap = (state.mods && state.mods.sub_installed) || {};
        const _normSlug = (s) => String(s || "")
          .toLowerCase()
          .replace(/\.?(yyhstage|yyhchar|yyhpack|zip|7z|rar)$/i, "")
          .replace(/^\[(stage|char|character|hd|texture)\s*mod\]\s*/i, "")
          .replace(/[^a-z0-9\u4e00-\u9fff]+/g, " ")
          .trim();
        const _verTag = (s) => {
          const m = String(s || "").toLowerCase().match(/\bv(\d+)(?:\.\d+)*\b/);
          return m ? `v${m[1]}` : "";
        };
        const _tokens = (s) => {
          const stop = new Set(["a", "an", "the", "for", "of", "and", "in", "to", "with", "mod", "yyh", "yyhmt"]);
          return new Set(_normSlug(s).split(/\s+/).filter(w => w.length >= 2 && !stop.has(w)));
        };
        const localPool = [
          ...hd.map(m => ({ tab: "hd", kind: "hd_pack", m })),
          ...cm.map(m => ({ tab: "char", kind: "char_mod", m })),
          ...sm.map(m => ({ tab: "stage", kind: "stage_mod", m })),
        ];
        const findInstalledMatch = (it, dlUrl, dlFile) => {
          // 1. Exact record from previous subscription install
          const keys = [it.uid, it.page_url, dlUrl].filter(Boolean);
          for (const k of keys) {
            const rec = subInstalledMap[k];
            if (rec && rec.mod_id) {
              const found = localPool.find(x => x.kind === rec.kind && x.m.id === rec.mod_id);
              if (found) {
                const f0 = (Array.isArray(it.files) && it.files[0]) || null;
                const remoteMd5 = String((f0 && f0.md5) || it.md5 || "").toLowerCase();
                const remoteVer = String(it.version || "").trim();
                const hasUpdate = Boolean(
                  (remoteMd5 && rec.md5 && remoteMd5 !== rec.md5) ||
                  (dlUrl && rec.file_url && dlUrl !== rec.file_url) ||
                  (remoteVer && rec.version && remoteVer !== rec.version)
                );
                return { installed: true, hasUpdate, tab: found.tab, local: found.m };
              }
            }
          }
          // 2. Fallback match against already-installed local mods (handles pre-existing or local imports)
          const itemTitle = _normSlug(it.name || "");
          const fileStem = _normSlug(dlFile || "");
          const itemVer = _verTag(`${it.name || ""} ${dlFile || ""} ${it.version ? "v" + it.version : ""}`);
          const itemToks = _tokens(it.name || "");
          const fileToks = _tokens(dlFile || "");
          for (const entry of localPool) {
            if (it.kind && it.kind !== "unknown" && it.kind !== entry.kind) continue;
            const locId = _normSlug(entry.m.id || "");
            const locZh = _normSlug(entry.m.name || "");
            const locEn = _normSlug(entry.m.name_en || "");
            const locVer = _verTag(`${entry.m.id || ""} ${entry.m.name || ""} ${entry.m.name_en || ""} ${entry.m.version ? "v" + entry.m.version : ""}`);
            if (itemVer && locVer && itemVer !== locVer) continue;
            if ((locId && (fileStem === locId || itemTitle === locId)) ||
                (locZh && itemTitle === locZh) ||
                (locEn && itemTitle === locEn)) {
              return { installed: true, hasUpdate: false, tab: entry.tab, local: entry.m };
            }
            const candToks = new Set([..._tokens(entry.m.name_en || ""), ..._tokens(entry.m.name || ""), ..._tokens(entry.m.id || "")]);
            if (itemToks.size >= 3 && candToks.size >= 2) {
              let overlap = 0;
              for (const t of itemToks) if (candToks.has(t)) overlap++;
              if (overlap / itemToks.size >= 0.78) {
                return { installed: true, hasUpdate: false, tab: entry.tab, local: entry.m };
              }
            }
            if (locId.length >= 6 && (fileStem.includes(locId) || (fileToks.size >= 3 && [..._tokens(entry.m.id)].every(t => fileToks.has(t))))) {
              return { installed: true, hasUpdate: false, tab: entry.tab, local: entry.m };
            }
          }
          return { installed: false, hasUpdate: false, tab: "", local: null };
        };

        container.innerHTML = modCards.map(({ it, feed }, idx) => {
          const f0 = (Array.isArray(it.files) && it.files[0]) || null;
          const dlUrl = (f0 && (f0.download_url || f0.url)) || it.download_url || "";
          const dlMirrors = (f0 && Array.isArray(f0.mirrors) && f0.mirrors.length)
            ? f0.mirrors
            : (Array.isArray(it.mirrors) ? it.mirrors : []);
          const dlFile = (f0 && (f0.filename || f0.name)) || it.filename || "";
          const sizeTxt = fmtBytes((f0 && f0.size_bytes) || it.size_bytes || 0);
          const fallbackIcon = assetUrl("/assets/app_icon.png");
          const thumbHtml = it.thumb
            ? `<img src="${escHtml(it.thumb)}" alt="" onerror="this.onerror=null;this.src='${fallbackIcon}';this.style.objectFit='contain';this.style.padding='6px';" />`
            : `<img src="${fallbackIcon}" alt="" style="object-fit:contain;padding:6px;" />`;
          const match = findInstalledMatch(it, dlUrl, dlFile);
          const tags = [];
          if (it.category) tags.push({ text: it.category, cls: "" });
          if (dlMirrors.length > 0) tags.push({ text: `⚡ ${1 + dlMirrors.length} 镜像源`, cls: "mirror" });
          if (it.version && it.version !== "1.0") tags.push({ text: `v${it.version}`, cls: "" });
          if (sizeTxt) tags.push({ text: sizeTxt, cls: "" });
          if (it.author) tags.push({ text: `by ${it.author}`, cls: "" });
          if (!sizeTxt && dlFile) tags.push({ text: dlFile, cls: "" });
          const en = state.lang === "en";
          let actionHtml = "";
          if (dlUrl) {
            if (match.installed && match.hasUpdate) {
              actionHtml = `<button class="btn-secondary" data-dl-idx="${idx}" title="${escHtml(dlFile || it.name || 'Mod')}">${en ? "⬆ Update" : "⬆ 更新"}</button>`;
            } else if (match.installed) {
              actionHtml = `
                <button type="button" class="btn-installed-pill" data-goto-mod-tab="${match.tab}" title="${en ? "Already installed locally — click to view" : "本地已安装，点击前往对应标签页管理"}">${en ? "✓ Installed" : "✓ 已安装"}</button>
                <button type="button" class="btn-reinstall-mini" data-dl-idx="${idx}" title="${escHtml((en ? "Redownload & reinstall: " : "重新下载覆盖安装：") + (dlFile || it.name || 'Mod'))}">${en ? "↻ Reinstall" : "↻ 重装"}</button>`;
            } else {
              actionHtml = `<button class="btn-secondary" data-dl-idx="${idx}" title="${escHtml(dlFile || it.name || 'Mod')}">${en ? "⬇ Install" : "⬇ 一键安装"}</button>`;
            }
          }
          return `
            <div class="mod-item ${match.installed ? "enabled" : ""}">
              <div class="mod-thumb">${thumbHtml}</div>
              <div class="mod-info">
                <div class="mod-name">
                  <span>${escHtml(it.name || "Untitled Mod")}</span>
                  ${it.page_url ? `<button type="button" class="mod-link-btn" data-open-mod="${encodeURIComponent(it.page_url)}" title="打开社区原帖">↗ 详情</button>` : ""}
                  ${dlUrl ? `<button type="button" class="mod-link-btn dl" data-browser-dl="${encodeURIComponent(dlUrl)}" title="使用系统浏览器下载（适合配合下载器，下载后点击右上角本地导入）">🌐 浏览器下</button>` : ""}
                </div>
                <div class="mod-desc">${escHtml(it.summary || (dlFile ? `${dlFile} · ${feed.name}` : feed.name))}</div>
                <div class="mod-tags">
                  ${tags.map(t => `<span class="m-tag ${t.cls}">${escHtml(t.text)}</span>`).join("")}
                </div>
              </div>
              <div class="mod-actions">
                ${actionHtml}
              </div>
            </div>`;
        }).join("");

        container.querySelectorAll("[data-goto-mod-tab]").forEach(btn => {
          btn.addEventListener("click", () => {
            const targetTab = btn.dataset.gotoModTab;
            if (!targetTab) return;
            playSfx("tick");
            state.activeModTab = targetTab;
            renderModsView();
          });
        });
        container.querySelectorAll("[data-open-mod]").forEach(btn => {
          btn.addEventListener("click", () => {
            const u = decodeURIComponent(btn.dataset.openMod);
            if (desktop?.openExternal) desktop.openExternal(u);
            else window.open(u, "_blank");
          });
        });
        container.querySelectorAll("[data-browser-dl]").forEach(btn => {
          btn.addEventListener("click", () => {
            const u = decodeURIComponent(btn.dataset.browserDl);
            if (desktop?.openExternal) desktop.openExternal(u);
            else window.open(u, "_blank");
            toast("🌐 已调用系统浏览器下载，完成后点击右上角「+ 导入本地 Mod / 资源包」即可安装", 5000);
          });
        });
        container.querySelectorAll("[data-dl-idx]").forEach(btn => {
          btn.addEventListener("click", async () => {
            const entry = modCards[Number(btn.dataset.dlIdx)];
            if (!entry) return;
            const { it } = entry;
            const f0 = (Array.isArray(it.files) && it.files[0]) || null;
            const dlUrl = (f0 && (f0.download_url || f0.url)) || it.download_url || "";
            const dlMirrors = (f0 && Array.isArray(f0.mirrors) && f0.mirrors.length)
              ? f0.mirrors
              : (Array.isArray(it.mirrors) ? it.mirrors : []);
            if (!dlUrl) {
              toast("⚠ 该条目缺少有效下载地址");
              return;
            }
            await startModDownloadJob({
              uid: it.uid || "",
              page_url: it.page_url || "",
              version: it.version || "",
              name: it.name || "Mod",
              filename: (f0 && (f0.filename || f0.name)) || it.filename || "",
              kind: it.kind || "",
              md5: (f0 && f0.md5) || it.md5 || "",
              sha256: (f0 && f0.sha256) || it.sha256 || "",
              mirrors: dlMirrors,
            }, dlUrl, dlMirrors);
          });
        });
      } else if (state.subFetching) {
        container.innerHTML = `<div class="mod-item" style="grid-column:1/-1;"><div class="mod-info"><div class="mod-name">⏳ 正在并发拉取社区 Mod 列表...</div><div class="mod-desc">仅请求轻量索引 JSON，拉取完成后支持 Range 断点续传、多镜像自动回退与一键安装。</div></div></div>`;
      } else if (!subs.length) {
        container.innerHTML = `<div class="mod-item" style="grid-column:1/-1;"><div class="mod-info"><div class="mod-name">暂无已订阅的社区源</div><div class="mod-desc">在上方输入国内高速 feed.json（如 CNB.cool Release 源）、Mod 文件直链或 GameBanana 链接，添加后即可自动拉取并支持断点续传安装。</div></div></div>`;
      } else {
        container.innerHTML = `<div class="mod-item" style="grid-column:1/-1;"><div class="mod-info"><div class="mod-name">当前筛选来源下暂无可安装的 Mod 条目</div><div class="mod-desc">可点击上方「↻ 刷新列表」重新同步，或检查订阅源链接是否有效。</div></div></div>`;
      }
      return;
    }

    if (state.activeModTab === "hd") {
      container.innerHTML = hd.map((p, idx) => {
        const tags = [];
        if (p.stages_cnt) tags.push(`${p.stages_cnt} 舞台`);
        if (p.portraits_cnt) tags.push(`${p.portraits_cnt} 头像`);
        if (p.l4_fighters_cnt) tags.push(`${p.l4_fighters_cnt} 角色 L4`);
        if (p.custom_fighters_cnt) tags.push(`${p.custom_fighters_cnt} 联动 L4`);
        tags.push(`${p.size_mb} MB`);
        return `
          <div class="mod-item ${p.enabled ? "enabled" : ""}">
            <div class="mod-thumb"><img src="${assetUrl(p.thumb_url)}" alt="${p.name}" /></div>
            <div class="mod-info">
              <div class="mod-name">${state.lang === "en" ? (p.name_en || p.name) : p.name}</div>
              <div class="mod-desc">${state.lang === "en" ? (p.description_en || p.description || p.author) : (p.description || p.author)}</div>
              <div class="mod-tags">${tags.map(t => `<span class="m-tag">${t}</span>`).join("")}</div>
            </div>
            <div class="mod-actions">
              <input type="checkbox" class="ios-sw" data-hd-toggle="${p.id}" ${p.enabled ? "checked" : ""} />
              <div class="prio-btns">
                <button class="prio-btn" data-hd-move="${idx}:-1" title="提高优先级">▲</button>
                <button class="prio-btn" data-hd-move="${idx}:1" title="降低优先级">▼</button>
                <button class="btn-danger-sm" data-rm-kind="hd_pack" data-rm-id="${p.id}" title="删除">✕</button>
              </div>
            </div>
          </div>`;
      }).join("");

      container.querySelectorAll("[data-hd-toggle]").forEach(sw => {
        sw.addEventListener("change", () => {
          const pid = sw.dataset.hdToggle;
          const set = new Set(state.settings.enabled_hd_packs || []);
          if (sw.checked) set.add(pid); else set.delete(pid);
          state.settings.enabled_hd_packs = Array.from(set);
          playSfx("tick");
          persistSettings(true);
          refreshModsFromDisk(true);
        });
      });
      container.querySelectorAll("[data-hd-move]").forEach(btn => {
        btn.addEventListener("click", () => {
          const [iS, dS] = btn.dataset.hdMove.split(":");
          const i = Number(iS), j = i + Number(dS);
          const ids = hd.map(x => x.id);
          if (j >= 0 && j < ids.length) {
            [ids[i], ids[j]] = [ids[j], ids[i]];
            state.settings.hd_pack_order = ids;
            playSfx("tick");
            persistSettings(true);
            refreshModsFromDisk(true);
          }
        });
      });
    } else if (state.activeModTab === "char") {
      container.innerHTML = cm.map(m => `
        <div class="mod-item ${m.enabled ? "enabled" : ""}">
          <div class="mod-thumb"><img src="${assetUrl(m.portrait_url)}" alt="${m.name}" /></div>
          <div class="mod-info">
            <div class="mod-name">${m.name}</div>
            <div class="mod-desc">${m.title || ""} · 作者: ${m.author || "Community"}</div>
            <div class="mod-tags">
              <span class="m-tag">${m.project_kind === "vanilla_mod" ? "⚡ 原版技能 Mod" : "★ 原创角色"}</span>
              <span class="m-tag">${m.n_frames || 0} 帧</span>
              <span class="m-tag">${m.size_kb} KB</span>
            </div>
          </div>
          <div class="mod-actions">
            <input type="checkbox" class="ios-sw" data-cm-toggle="${m.id}" ${m.enabled ? "checked" : ""} />
            <button class="btn-danger-sm" data-rm-kind="char_mod" data-rm-id="${m.id}">移除</button>
          </div>
        </div>
      `).join("");

      container.querySelectorAll("[data-cm-toggle]").forEach(sw => {
        sw.addEventListener("change", () => {
          const id = sw.dataset.cmToggle;
          const dis = new Set(state.settings.disabled_char_mods || []);
          if (sw.checked) dis.delete(id); else dis.add(id);
          state.settings.disabled_char_mods = Array.from(dis);
          playSfx("tick");
          persistSettings(true);
          refreshModsFromDisk(true);
        });
      });
    } else {
      container.innerHTML = sm.map(m => `
        <div class="mod-item ${m.enabled ? "enabled" : ""}">
          <div class="mod-thumb"><img src="${assetUrl(m.thumb_url)}" alt="${m.name}" /></div>
          <div class="mod-info">
            <div class="mod-name">${state.lang === "en" ? (m.name_en || m.name) : m.name}</div>
            <div class="mod-desc">${state.lang === "en" ? (m.description_en || m.description) : m.description}</div>
            <div class="mod-tags">
              <span class="m-tag">天气: ${m.weather_type || "none"}</span>
              ${m.has_bgm ? `<span class="m-tag">定制 BGM</span>` : ""}
              <span class="m-tag">${(m.size_kb / 1024).toFixed(1)} MB</span>
            </div>
          </div>
          <div class="mod-actions">
            <input type="checkbox" class="ios-sw" data-sm-toggle="${m.id}" ${m.enabled ? "checked" : ""} />
            <button class="btn-danger-sm" data-rm-kind="stage_mod" data-rm-id="${m.id}">移除</button>
          </div>
        </div>
      `).join("");

      container.querySelectorAll("[data-sm-toggle]").forEach(sw => {
        sw.addEventListener("change", () => {
          const id = sw.dataset.smToggle;
          const dis = new Set(state.settings.disabled_stage_mods || []);
          if (sw.checked) dis.delete(id); else dis.add(id);
          state.settings.disabled_stage_mods = Array.from(dis);
          playSfx("tick");
          persistSettings(true);
          refreshModsFromDisk(true);
        });
      });
    }

    container.querySelectorAll("[data-rm-kind]").forEach(btn => {
      btn.addEventListener("click", async () => {
        if (!confirm(`确认移除该 Mod (${btn.dataset.rmId})？（角色 Mod 会安全归档至 archived/）`)) return;
        const res = await apiPost("/api/v1/mods/remove", { kind: btn.dataset.rmKind, id: btn.dataset.rmId });
        if (res.ok) {
          toast("🗑 已移除 Mod");
          await refreshModsFromDisk(true);
        }
      });
    });
  }

  // ---- 9. Controllers & Live Physical Gamepad Capture -----------------------
  let padCaptureTimer = null;
  function stopPadCapture() {
    if (padCaptureTimer) { clearInterval(padCaptureTimer); padCaptureTimer = null; }
  }

  function renderControlsView() {
    if (!state.settings || !state.catalog) return;
    const onlinePads = Object.entries(state.gamepads || {}).filter(([, p]) => p.connected);
    $("#padLiveDot").classList.toggle("offline", onlinePads.length === 0);
    $("#padCountTag").textContent = `${2 + onlinePads.length} 设备就绪 (${onlinePads.length} 手柄)`;

    const banner = $("#kbCollisionBanner");
    if (state.kbCollisions?.length) {
      banner.classList.remove("hidden");
      banner.innerHTML = `<span>⚠ 检测到键盘 1 与键盘 2 存在键位冲突：${state.kbCollisions.map(c => `${c[0]} (${c[1]})`).join("、")}</span>`;
    } else {
      banner.classList.add("hidden");
    }

    const devRows = [
      { name: "⌨️ 键盘 1 (主键盘)", sub: "默认 1P · 可与 2P 键盘独立共存", online: true },
      { name: "⌨️ 键盘 2 (副键盘)", sub: "默认 2P · 小键盘 / 方向键隔离方案", online: true },
    ];
    for (let i = 0; i < 4; i++) {
      const p = state.gamepads[String(i)];
      devRows.push({
        name: `🎮 手柄插槽 #${i + 1}${p?.connected ? ` · ${p.name}` : ""}`,
        sub: p?.connected ? `${p.kind || "XInput"} 已连接 · 即插即用` : "未检测到手柄（插入后自动亮灯）",
        online: Boolean(p?.connected),
      });
    }
    $("#deviceList").innerHTML = devRows.map(d => `
      <div class="dev-row ${d.online ? "online" : ""}">
        <div><div class="dev-name">${d.name}</div><div class="dev-sub">${d.sub}</div></div>
        <span class="${d.online ? "tag-green" : "m-tag"}">${d.online ? "在线" : "待机"}</span>
      </div>
    `).join("");

    const t = state.activeMapperTarget;
    $$(".pad-key").forEach(btn => {
      const act = btn.dataset.act;
      btn.classList.toggle("listening", state.listeningAct === act);
      const valEl = btn.querySelector(".pk-val");
      if (state.listeningAct === act) {
        valEl.textContent = t === "pad" ? "按手柄..." : "请按键...";
      } else if (t === "kb1") {
        valEl.textContent = formatKbDisplay(state.settings.custom_kb[act]);
        btn.title = state.settings.custom_kb[act] || "";
      } else if (t === "kb2") {
        valEl.textContent = formatKbDisplay(state.settings.custom_kb2[act]);
        btn.title = state.settings.custom_kb2[act] || "";
      } else {
        valEl.textContent = formatPadTokensShort(state.settings.custom_pad[act]);
        btn.title = formatPadTokensTooltip(state.settings.custom_pad[act]);
      }
    });
  }

  function startPadButtonListen(act) {
    stopPadCapture();
    let baseline = new Set();
    let initialized = false;
    padCaptureTimer = setInterval(async () => {
      if (state.listeningAct !== act || state.activeMapperTarget !== "pad") {
        stopPadCapture();
        return;
      }
      try {
        const res = await apiGet("/api/v1/gamepad/poll");
        const pads = res.gamepads || {};
        const pressedNow = [];
        for (const p of Object.values(pads)) {
          if (p.connected && Array.isArray(p.pressed)) pressedNow.push(...p.pressed);
        }
        if (!initialized) {
          baseline = new Set(pressedNow);
          initialized = true;
          return;
        }
        const fresh = pressedNow.find(tok => !baseline.has(tok));
        if (fresh) {
          // Normalize X2/X3/X4 -> X1 for shared gamepad template; preserve D-Pad + L-Stick combo on directions!
          const norm = fresh.replace(/^X[1-4] /, "X1 ").replace(/^J[1-4] /, "J1 ");
          const boundToks = expandPadBindingTokens(act, norm);
          state.settings.custom_pad[act] = boundToks;
          state.settings.custom_pad_overrides = {};
          state.listeningAct = null;
          stopPadCapture();
          playSfx("confirm");
          persistSettings(true);
          const lbl = formatPadTokensTooltip(boundToks);
          const liveNote = state.battle?.running ? "（已实时同步至游戏窗口）" : "";
          $("#rebindHint").textContent = `已捕获手柄按键: ${lbl}${liveNote}`;
          toast(`🎮 已将 [${act}] 绑定为 ${lbl}${liveNote}`);
          renderControlsView();
        }
      } catch (_) {}
    }, 90);
  }

  // ---- 10. Replays Library --------------------------------------------------
  async function loadReplays() {
    try {
      const res = await apiGet("/api/v1/replays?limit=100");
      if (res.ok) {
        state.replays = res.replays || [];
        renderReplaysView();
      }
    } catch (err) {
      toast(`加载录像失败: ${err.message}`);
    }
  }

  function renderReplaysView() {
    const all = state.replays || [];
    $("#rfAllBtn").textContent = `全部 (${all.length})`;
    const list = state.replayFilter === "star" ? all.filter(r => r.starred) : all;
    const container = $("#replayList");

    if (!list.length) {
      container.innerHTML = `<div class="mod-item"><div class="mod-info"><div class="mod-name">暂无对局录像</div><div class="mod-desc">开启「自动录像」并完成对局后，录像会自动保存在 replays/ 目录中。</div></div></div>`;
      return;
    }

    container.innerHTML = list.map(r => {
      const durM = Math.floor(r.duration_s / 60);
      const durS = String(Math.floor(r.duration_s % 60)).padStart(2, "0");
      return `
        <div class="rep-row">
          <button class="star-btn ${r.starred ? "starred" : ""}" data-star-path="${encodeURIComponent(r.path)}" title="收藏 / 取消收藏">${r.starred ? "★" : "☆"}</button>
          <div class="rep-matchup">
            <img class="rep-ava ${r.p1_pixelated ? "pixelated" : ""}" src="${assetUrl(r.p1_portrait)}" alt="" />
            <span class="rep-vs">VS</span>
            <img class="rep-ava ${r.p2_pixelated ? "pixelated" : ""}" src="${assetUrl(r.p2_portrait)}" alt="" />
            <div style="min-width:0;">
              <div class="rep-names" title="${r.matchup}">${r.matchup}</div>
              <div class="rep-meta">${r.mode_label} ${r.ai_badge ? `· <span class="ai-chip-inline">${r.ai_badge}</span>` : ""}</div>
            </div>
          </div>
          <div>
            <div class="rep-names" style="font-size:12.5px;">${r.stage_name}</div>
            <div class="rep-meta">时长 ${durM}:${durS} · ${r.created_at} · ${r.size_kb} KB</div>
          </div>
          <div class="rep-res ${r.is_win ? "win" : "lose"}">${r.result || "完成"}</div>
          <div class="rep-actions">
            <button class="btn-secondary" data-watch-path="${encodeURIComponent(r.path)}">▶ 播放</button>
            <button class="btn-ghost" data-loc-path="${encodeURIComponent(r.path)}" title="在资源管理器中定位">📂</button>
            <button class="btn-danger-sm" data-del-path="${encodeURIComponent(r.path)}" title="删除录像">✕</button>
          </div>
        </div>
      `;
    }).join("");

    container.querySelectorAll("[data-star-path]").forEach(btn => {
      btn.addEventListener("click", async () => {
        const res = await apiPost("/api/v1/replays/star", { path: decodeURIComponent(btn.dataset.starPath) });
        if (res.ok) { state.replays = res.replays; playSfx("tick"); renderReplaysView(); }
      });
    });
    container.querySelectorAll("[data-watch-path]").forEach(btn => {
      btn.addEventListener("click", async () => {
        playSfx("fight");
        const res = await apiPost("/api/v1/replays/watch", { path: decodeURIComponent(btn.dataset.watchPath) });
        if (res.ok) toast("📼 正在启动 60fps 逐帧零偏差回放窗口...");
        else toast(`⚠ ${res.error}`);
      });
    });
    container.querySelectorAll("[data-loc-path]").forEach(btn => {
      btn.addEventListener("click", () => desktop?.showItemInFolder(decodeURIComponent(btn.dataset.locPath)));
    });
    container.querySelectorAll("[data-del-path]").forEach(btn => {
      btn.addEventListener("click", async () => {
        if (!confirm("确认永久删除这条录像？")) return;
        const res = await apiPost("/api/v1/replays/delete", { path: decodeURIComponent(btn.dataset.delPath) });
        if (res.ok) { state.replays = res.replays; toast("🗑 已删除录像"); renderReplaysView(); }
      });
    });
  }

  // ---- 11. Settings & Built-in Help Guide -----------------------------------
  function renderSettingsPreview() {
    const box = $("#renderPreviewBox");
    const lB = $("#rpLayerB");
    const lA = $("#rpLayerA");
    const crt = $("#rpCrtMask");
    const empty = $("#rpEmpty");
    const cap = $("#renderCaption");
    if (!box || !lB || !lA) return;

    const hdStage = state.stages.find(s => s.id === "6" && s.is_hd) || state.stages.find(s => s.is_hd && !s.is_custom);
    const hasHdStage = Boolean(hdStage && state.settings?.hd_renderer);
    const k = state.activeRenderPreview || (hasHdStage ? "l4" : "vanilla");
    const previewStageId = (k === "l4" && hdStage) ? hdStage.id : "6";
    const v = state.assetRev || 1;

    $("#renderPills")?.querySelectorAll(".rp-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.render === k);
    });

    box.classList.toggle("mode-crt", k === "crt");
    crt.classList.toggle("hidden", k !== "crt");

    if (k === "l4") {
      if (hasHdStage) {
        empty.classList.add("hidden");
        lB.classList.remove("pixelated");
        lA.classList.remove("pixelated");
        lB.style.backgroundImage = `url('${assetUrl(`/assets/stage/${encodeURIComponent(previewStageId)}/b?mode=hd&v=${v}`)}')`;
        lA.style.backgroundImage = `url('${assetUrl(`/assets/stage/${encodeURIComponent(previewStageId)}/a?mode=hd&v=${v}`)}')`;
        cap.textContent = "已启用外部 HD-2D 高清扩展包：双层 2048×1024 高清舞台 + 赛璐璐高清头像与角色精灵";
      } else {
        empty.classList.remove("hidden");
        lB.style.backgroundImage = "none";
        lA.style.backgroundImage = "none";
        $("#rpEmptyText").textContent = state.settings?.hd_renderer
          ? "当前未启用包含舞台的高清包（默认纯合规原版素材）"
          : "当前「HD-2D 高清」开关未开启（默认纯原版像素素材）";
        cap.textContent = "合规声明：客户端本体不含任何高清重绘素材，导入并启用外部高清包后自动切换";
      }
      return;
    }

    empty.classList.add("hidden");
    lB.classList.add("pixelated");
    lA.classList.add("pixelated");
    if (state.rom) {
      lB.style.backgroundImage = `url('${assetUrl(`/assets/stage/${encodeURIComponent(previewStageId)}/b?mode=vanilla&v=${v}`)}')`;
      lA.style.backgroundImage = `url('${assetUrl(`/assets/stage/${encodeURIComponent(previewStageId)}/a?mode=vanilla&v=${v}`)}')`;
    } else {
      lB.style.backgroundImage = "none";
      lA.style.backgroundImage = "none";
    }
    cap.textContent = k === "crt"
      ? "1994 原版像素叠加 CRT 显像管扫描线与荧光柔化滤镜（实时解码自您本地 ROM）"
      : "1994 Sega Mega Drive 320×224 原生点对点像素输出（直接从您本地 ROM 实时解码）";
  }

  function renderSettingsView() {
    if (!state.settings) return;
    renderSettingsPreview();
    $("#swHitboxes").checked = Boolean(state.settings.debug_hitboxes);
    $("#swCompatManual").checked = Boolean(state.settings.compat_manual);
    $("#zoomBtns").querySelectorAll(".seg-btn").forEach(b => {
      b.classList.toggle("active", Number(b.dataset.zoom) === Number(state.settings.zoom));
    });
    const curNd = Number(state.settings.netplay_input_delay ?? 2);
    $("#netDelayBtns")?.querySelectorAll(".seg-btn").forEach(b => {
      b.classList.toggle("active", Number(b.dataset.nd) === curNd);
    });

    const depBanner = $("#depsAlertBanner");
    if (state.missingDeps?.length) {
      depBanner.classList.remove("hidden");
      depBanner.innerHTML = `
        <span>⚠ 检测到缺少系统运行库：${state.missingDeps.join(" / ")}（可能导致 HD-2D 或模拟器无法启动）</span>
        ${state.missingDeps.includes("vc_redist_x64") ? `<button class="btn-secondary" id="btnInstallVc">一键安装 VC++ 运行库</button>` : ""}
      `;
      $("#btnInstallVc")?.addEventListener("click", async () => {
        toast("⚙ 正在安装 Microsoft VC++ x64 运行库...");
        const r = await apiPost("/api/v1/deps/install_vc", {});
        state.missingDeps = r.missing_deps || [];
        toast(r.message || (r.ok ? "✅ 安装完成" : "⚠ 安装失败"));
        renderSettingsView();
      });
    } else {
      depBanner.classList.add("hidden");
    }

    // Help guide tabs from Python launcher_help.py
    const secs = state.helpSections || [];
    const tabWrap = $("#helpSectionTabs");
    tabWrap.innerHTML = secs.map((s, idx) => `
      <button class="hp-btn ${idx === state.activeHelpIdx ? "active" : ""}" data-hidx="${idx}">
        ${state.lang === "en" ? s.en_nav : s.zh_nav}
      </button>
    `).join("");
    tabWrap.querySelectorAll(".hp-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        state.activeHelpIdx = Number(btn.dataset.hidx);
        playSfx("tick");
        renderSettingsView();
      });
    });

    const cur = secs[state.activeHelpIdx];
    const hc = $("#helpContent");
    if (cur) {
      const blocks = state.lang === "en" ? cur.en_blocks : cur.zh_blocks;
      hc.innerHTML = blocks.map(([kind, text]) => {
        if (kind === "h2") return `<div class="help-h2">${text}</div>`;
        if (kind === "tip") return `<div class="help-tip">💡 ${text}</div>`;
        if (kind === "warn") return `<div class="help-warn">⚠ ${text}</div>`;
        if (kind === "bullet") return `<div class="help-bullet">${text}</div>`;
        return `<div>${text}</div>`;
      }).join("");
    }
  }

  // ---- 12. Unified Tab Switching + Electron WebContentsView Studios ---------
  function getWorkspaceRect() {
    const rect = $("#workspace").getBoundingClientRect();
    return {
      x: Math.round(rect.left),
      y: Math.round(rect.top),
      width: Math.round(rect.width),
      height: Math.round(rect.height),
    };
  }

  async function switchTab(tabKey) {
    const prevTab = state.activeTab;
    state.activeTab = tabKey;
    stopPadCapture();
    state.listeningAct = null;

    $$(".rail-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tabKey));
    const isStudio = tabKey.startsWith("studio:");

    // Toggle Titlebar ROM pill vs Studio toolbar, and Bottom Action Dock
    $("#btnRomPill").classList.toggle("hidden", isStudio);
    $("#studioToolbar").classList.toggle("hidden", !isStudio);
    $("#actionDock").classList.toggle("hidden", isStudio || tabKey === "online");
    renderRomBanner();

    if (isStudio) {
      const studioKey = tabKey.split(":")[1];
      const meta = STUDIO_META[studioKey];
      $$(".view").forEach(v => v.classList.toggle("active", v.id === "view-studio-host"));
      $("#slTitle").textContent = `正在启动 ${meta.zh}...`;
      $("#stTbName").textContent = state.lang === "en" ? meta.en : meta.zh;
      $("#stTbPort").textContent = "启动中...";

      if (desktop?.openStudio) {
        const bounds = getWorkspaceRect();
        const res = await desktop.openStudio(studioKey, bounds);
        if (res?.ok) {
          state.studios[studioKey] = { running: true, port: res.port, url: res.url };
          state.lastStudioOpened = studioKey;
          $("#stTbPort").textContent = `127.0.0.1:${res.port}`;
          $("#stZoomLabel").textContent = `${Math.round((res.zoom || 1) * 100)}%`;
          renderStudioDots();
        } else {
          toast(`⚠ 启动工坊失败：${res?.error || "未知错误"}`);
          switchTab("battle");
        }
      } else {
        // Fallback for non-Electron browser debugging
        const res = await apiPost("/api/v1/studios/ensure", { studio: studioKey });
        if (res.ok) {
          state.studios[studioKey] = { running: true, port: res.port, url: res.url };
          renderStudioDots();
          window.open(res.url, "_blank");
          toast(`已在浏览器新标签打开 ${meta.zh} (${res.url})`);
        }
        switchTab("battle");
      }
      return;
    }

    // Leaving a Studio tab -> hide WebContentsView cleanly AND hot-refresh newly created mods!
    if (desktop?.hideStudios) {
      await desktop.hideStudios();
    }
    $$(".view").forEach(v => v.classList.toggle("active", v.id === `view-${tabKey}`));

    if (prevTab.startsWith("studio:") && (tabKey === "battle" || tabKey === "mods")) {
      refreshModsFromDisk(true);
    }
    if (tabKey === "mods" && state.activeModTab === "subs" && !state.subFetchedOnce && (state.mods.subscriptions || []).length > 0) {
      fetchCommunitySubs({ silent: true });
    }
    if (tabKey === "battle") syncBattleDeviceSelects();
    if (tabKey === "online") ensureOnlineAutoConnect();
    if (tabKey === "replays") loadReplays();
    if (tabKey === "controls") renderControlsView();
    if (tabKey === "settings") renderSettingsView();
  }

  // ---- 12.5 Online Lobby, Custom Rooms & Auto-Matched Ranked Ladder ---------
  const onlineState = {
    subtab: "ranked",
    sideTab: "lb",
    selectedRkFighter: null, // Must explicitly click a vanilla portrait before match CTA lights up!
    selectedRoomFighter: 4,
    rkOpponentMode: "pvp", // "pvp" | "ai"
    lbFilter: "all",       // "all" | "human" | "ai"
    drawnAiOpp: null,
    autoConnectAttempted: false,
    lastAutoReauthMs: 0,
    connecting: false,
    refreshInFlight: false,
    refreshQueued: false,
    lastNetplayErrShown: "",
    busyAction: "", // "" | "queueing" | "ai_starting" | "cancelling" | "launching"
    lastRkError: "",
    queueStartMs: 0,
    queueTicker: null,
    stateSeq: 0,
    data: null,
    launchedMatchIds: new Set(),
    poller: null,
  };

  function formatQueueElapsed() {
    if (!onlineState.queueStartMs) return "00:00";
    const sec = Math.max(0, Math.floor((Date.now() - onlineState.queueStartMs) / 1000));
    const mm = String(Math.floor(sec / 60)).padStart(2, "0");
    const ss = String(sec % 60).padStart(2, "0");
    return `${mm}:${ss}`;
  }

  function syncQueueTicker(active) {
    if (active) {
      if (!onlineState.queueStartMs) onlineState.queueStartMs = Date.now();
      if (!onlineState.queueTicker) {
        onlineState.queueTicker = setInterval(() => {
          if (onlineState.data?.in_ranked_queue && !onlineState.busyAction) {
            const btnGo = $("#btnRkQueue");
            if (btnGo && btnGo.classList.contains("is-matching")) {
              btnGo.textContent = `⏳ 正在匹配对手 (${formatQueueElapsed()})...`;
            }
          }
        }, 1000);
      }
    } else {
      onlineState.queueStartMs = 0;
      if (onlineState.queueTicker) {
        clearInterval(onlineState.queueTicker);
        onlineState.queueTicker = null;
      }
    }
  }

  async function withButtonBusy(btn, busyLabel, fn) {
    if (!btn || btn.disabled) return;
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = busyLabel;
    try {
      return await fn();
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  }

  const CHAR_ID_TO_ROM_IDX = { 14: 1, 16: 2, 18: 3, 20: 4, 22: 5, 24: 6, 26: 7, 28: 8, 30: 9, 32: 10, 34: 11 };
  const ROM_IDX_TO_CHAR_ID = { 1: 14, 2: 16, 3: 18, 4: 20, 5: 22, 6: 24, 7: 26, 8: 28, 9: 30, 10: 32, 11: 34 };

  function fighterToRomIdx(f) {
    if (!f) return 4;
    if (f.rom_idx >= 1 && f.rom_idx <= 11) return Number(f.rom_idx);
    const cid = Number(f.id);
    if (CHAR_ID_TO_ROM_IDX[cid]) return CHAR_ID_TO_ROM_IDX[cid];
    if (cid >= 1 && cid <= 11) return cid;
    return 4;
  }

  function fighterByRomIdx(idx) {
    const cid = ROM_IDX_TO_CHAR_ID[Number(idx)];
    return cid ? getFighter(String(cid)) : getFighter(String(idx));
  }

  function getVanillaOnlineFighters() {
    // Strictly 1994 canonical 11 vanilla fighters (zero Mod fighters in Ranked / vanilla pickers)
    return (state.fighters || []).filter(f => !f.is_mod && CHAR_ID_TO_ROM_IDX[Number(f.id)]);
  }

  function buildOnlinePortraitGrid(containerEl, selectedRomIdx, onPick) {
    if (!containerEl) return;
    const list = getVanillaOnlineFighters();
    if (!list.length) return;
    const hasPortraits = list.some(f => Boolean(f.portrait_url));
    const rev = `${state.assetRev}|${selectedRomIdx ?? "none"}|${state.lang}|${hasPortraits ? 1 : 0}`;
    if (containerEl.dataset.rev === rev) return;
    containerEl.dataset.rev = rev;
    containerEl.innerHTML = list.map(f => {
      const ridx = fighterToRomIdx(f);
      const isSel = selectedRomIdx !== null && Number(selectedRomIdx) === ridx;
      const imgHtml = f.portrait_url
        ? `<img src="${assetUrl(f.portrait_url)}" alt="${escHtml(fName(f))}" class="${f.pixelated ? "pixelated" : ""}" />`
        : `<div class="op-tile-placeholder"><span class="op-ph-kanji">${escHtml(fName(f).slice(0, 1))}</span><span class="op-ph-sub">${state.lang === "en" ? "NO ROM" : "需导入ROM"}</span></div>`;
      return `
        <button type="button" class="op-tile ${isSel ? "selected" : ""}" data-ridx="${ridx}" title="${escHtml(fName(f))}">
          <div class="op-tile-img">${imgHtml}</div>
          <span class="op-tile-name">${escHtml(fName(f))}</span>
        </button>
      `;
    }).join("");
    containerEl.querySelectorAll(".op-tile").forEach(btn => {
      btn.addEventListener("click", () => onPick(Number(btn.dataset.ridx)));
    });
  }

  function populateOnlineSelects() {
    const vanillaStages = (state.stages || []).filter(s => !s.is_mod);
    const sOpts = vanillaStages.map(s => `<option value="${s.id}">${sName(s)}</option>`).join("");
    if ($("#selRoomStage") && !$("#selRoomStage").options.length && sOpts) {
      $("#selRoomStage").innerHTML = sOpts;
      $("#selRoomStage").value = "6";
    }
  }

  async function doOnlineConnect(silent = false) {
    if (onlineState.connecting) return;
    onlineState.connecting = true;
    renderOnlineConnBadge();
    let gotState = false;
    try {
      const url = ($("#inputOnlineServer")?.value || onlineState.data?.server_url || "https://lobby.yyh-ai.com").trim() || "https://lobby.yyh-ai.com";
      const res = await apiPost("/api/v1/online/connect", { server_url: url, nickname: "" });
      if (res.ok) {
        onlineState.autoConnectAttempted = true;
        if (res.state && res.state.ok) {
          gotState = true;
          await applyOnlineStateResponse(res.state);
        }
        if (!silent) {
          playSfx("confirm");
          toast(`✔ 已连接联机服：${res.player?.nickname || ""}`);
        }
      } else if (!silent) {
        toast(`⚠ 连接失败：${res.error}`, 4000);
      }
    } catch (err) {
      if (!silent) toast(`⚠ 连接异常：${err.message}`, 4000);
    } finally {
      onlineState.connecting = false;
      renderOnlineConnBadge();
      if (!gotState) {
        await refreshOnlineState(true, true);
      }
    }
  }

  async function ensureOnlineAutoConnect() {
    populateOnlineSelects();
    const inp = $("#inputOnlineServer");
    if (inp && !onlineState.data && state.settings?.online_server_url) {
      inp.value = state.settings.online_server_url;
    }
    const d = onlineState.data;
    if (!d || !d.logged_in) {
      await doOnlineConnect(true);
    } else {
      await refreshOnlineState(true, true);
    }
  }

  function renderOnlineConnBadge() {
    const b = $("#onlineConnBadge");
    if (!b) return;
    const d = onlineState.data;
    b.classList.remove("ok", "connecting", "err");
    if (onlineState.connecting) {
      b.classList.add("connecting");
      b.textContent = "⏳ 连接中...";
    } else if (d && d.server_online && d.logged_in) {
      b.classList.add("ok");
      b.textContent = "✔ 已连接";
    } else if (d && d.server_online) {
      b.classList.add("connecting");
      b.textContent = "⏳ 登录中...";
    } else {
      b.classList.add("err");
      b.textContent = "✕ 未连接 · 点此重试";
    }
  }

  async function applyOnlineStateResponse(res) {
    if (!res || !res.ok) return;
    onlineState.data = res;

    // Record any active or finished match IDs so we NEVER re-launch a finished match!
    if (res.netplay?.match_id) onlineState.launchedMatchIds.add(res.netplay.match_id);
    if (res.netplay?.last_result?.match_id) onlineState.launchedMatchIds.add(res.netplay.last_result.match_id);
    if (res.netplay?.last_settlement?.match_id) onlineState.launchedMatchIds.add(res.netplay.last_settlement.match_id);
    if (onlineState.busyAction === "launching" && res.netplay?.running) {
      onlineState.busyAction = "";
    }

    // Surface backend netplay launch/runtime errors clearly instead of failing silently
    const npErr = String(res.netplay?.error || "").trim();
    if (npErr) {
      const errKey = `${res.netplay?.match_id || ""}:${npErr}`;
      if (onlineState.lastNetplayErrShown !== errKey) {
        onlineState.lastNetplayErrShown = errKey;
        onlineState.lastRkError = npErr;
        toast(`⚠ ${npErr}`, 5500);
      }
    }

    syncQueueTicker(Boolean(res.in_ranked_queue) && !res.netplay?.running);
    try {
      renderOnlineView();
    } catch (err) {
      console.error("[YYH-ONLINE] renderOnlineView error:", err);
    }

    // Self-heal ONLY when server actually requires authentication (HTTP 401 / no token), NOT on transient network blips!
    if (res.server_online && res.auth_required && !res.logged_in && !onlineState.connecting) {
      const nowMs = Date.now();
      if (nowMs - (onlineState.lastAutoReauthMs || 0) >= 8000) {
        onlineState.lastAutoReauthMs = nowMs;
        doOnlineConnect(true);
      }
    }

    // Fallback auto-launch netplay window for freshly matched active games (idempotent with Python backend auto-launch!)
    const am = res.active_match;
    const isFreshActive = am && (am.age_sec === undefined || Number(am.age_sec) <= 45);
    if (am && isFreshActive && !am.settled && !res.netplay?.running && !onlineState.launchedMatchIds.has(am.match_id)) {
      onlineState.launchedMatchIds.add(am.match_id);
      onlineState.busyAction = "launching";
      syncQueueTicker(false);
      try { renderOnlineView(); } catch (_) {}
      playSfx("fight");
      const lres = await apiPost("/api/v1/online/match/launch", { match: am });
      onlineState.busyAction = "";
      if (!lres.ok) {
        onlineState.lastRkError = `启动联机窗口失败：${lres.error}`;
        toast(`⚠ 启动联机窗口失败：${lres.error}`, 4500);
      }
      try { renderOnlineView(); } catch (_) {}
    }
  }

  async function refreshOnlineState(silent = true, forceQueue = false) {
    if (onlineState.refreshInFlight) {
      if (forceQueue) onlineState.refreshQueued = true;
      return;
    }
    onlineState.refreshInFlight = true;
    const reqSeq = onlineState.stateSeq;
    try {
      populateOnlineSelects();
      const res = await apiGet("/api/v1/online/state");
      if (!res.ok) return;
      // Discard stale poll result if user clicked Queue/Cancel/Room action while poll was in-flight!
      if (reqSeq !== onlineState.stateSeq) return;
      await applyOnlineStateResponse(res);
    } catch (err) {
      if (!silent) toast(`⚠ 拉取联机状态失败：${err.message}`);
    } finally {
      onlineState.refreshInFlight = false;
      if (onlineState.refreshQueued) {
        onlineState.refreshQueued = false;
        refreshOnlineState(true, false);
      }
    }
  }

  function renderOnlineView() {
    const d = onlineState.data;
    renderOnlineConnBadge();
    if (!d) return;

    const dot = $("#onlineLiveDot");
    if (dot) dot.classList.toggle("offline", !(d.server_online && d.logged_in));

    const badge = $("#onlineRomBadge");
    if (badge) {
      badge.classList.remove("ok", "warn");
      if (d.ranked_rom_ok) {
        badge.classList.add("ok");
        badge.textContent = `✔ 日版原版 ${d.rom_crc32} · 天梯就绪`;
      } else if (d.rom_crc32) {
        badge.classList.add("warn");
        badge.textContent = `⚠ ROM ${d.rom_crc32} · 仅限好友房`;
      } else {
        badge.classList.add("warn");
        badge.textContent = "⚠ 未导入本地 ROM";
      }
    }

    if ($("#inputOnlineServer") && !$("#inputOnlineServer").matches(":focus") && d.server_url) {
      $("#inputOnlineServer").value = d.server_url;
    }
    const myNick = d.player?.nickname || d.identity?.nickname || "";
    if ($("#onlineNickPill") && myNick) {
      $("#onlineNickPill").textContent = `🛡 ${myNick}`;
      $("#onlineNickPill").dataset.nick = myNick;
    }

    // ---- LEFT HERO: 11-Fighter Vanilla Portrait Selector + Match CTA ----
    const queued = Boolean(d.in_ranked_queue);
    const inMatch = Boolean(d.netplay?.running);
    const busy = onlineState.busyAction;
    const lockedPicker = queued || inMatch || busy === "queueing" || busy === "launching";
    $("#rkPortraitGrid")?.classList.toggle("is-locked", lockedPicker);

    const rkRomBox = $("#rkRomCallout");
    if (rkRomBox) {
      const showNoRom = !state.rom;
      const showWrongRom = Boolean(state.rom) && !d.ranked_rom_ok;
      rkRomBox.classList.toggle("hidden", !(showNoRom || showWrongRom));
      const rkRomTxt = $("#rkRomCalloutText");
      const rkRomBtn = $("#btnRkImportRom");
      if (showNoRom) {
        if (rkRomTxt) rkRomTxt.textContent = "⚠ 尚未导入本地 ROM，无法解码 11 将头像或开启联机排位";
        if (rkRomBtn) rkRomBtn.textContent = "📂 立即导入 ROM";
      } else if (showWrongRom) {
        if (rkRomTxt) rkRomTxt.textContent = `⚠ 当前 ROM (${d.rom_crc32 || "?"}) 非日版原版 (71CEAC6F)，官方天梯需切换标准日版 ROM`;
        if (rkRomBtn) rkRomBtn.textContent = "📂 更换日版 ROM";
      }
    }

    buildOnlinePortraitGrid($("#rkPortraitGrid"), onlineState.selectedRkFighter, (ridx) => {
      if (lockedPicker) return;
      onlineState.selectedRkFighter = ridx;
      onlineState.lastRkError = "";
      playSfx("tick");
      renderOnlineView();
    });

    const selF = onlineState.selectedRkFighter ? fighterByRomIdx(onlineState.selectedRkFighter) : null;
    const avEl = $("#rkSelAvatar");
    if (avEl) {
      if (selF) {
        avEl.classList.remove("empty");
        avEl.innerHTML = selF.portrait_url
          ? `<img src="${assetUrl(selF.portrait_url)}" alt="${escHtml(fName(selF))}" class="${selF.pixelated ? "pixelated" : ""}" />`
          : `<span class="op-ph-kanji">${escHtml(fName(selF).slice(0, 1))}</span>`;
      } else {
        avEl.classList.add("empty");
        avEl.textContent = "?";
      }
    }
    const isAiMode = (onlineState.rkOpponentMode === "ai");
    if ($("#rkSelName")) {
      $("#rkSelName").textContent = selF ? `已选出战：${fName(selF)}` : "请点击下方头像选择出战角色";
    }
    if ($("#rkSelSub")) {
      const curNd = Number(state.settings?.netplay_input_delay ?? 2);
      $("#rkSelSub").textContent = selF
        ? (isAiMode
          ? "天梯 AI 排位 FT2 (先赢2局) · 0ms 本地运行 · 胜负双向结算 ELO · 强退判负"
          : `官方 1v1 FT2 (先赢2局) · 联机延迟 ${curNd} 帧 (可在「系统指南」调整)`)
        : "官方天梯仅限 1994 原版 11 位角色 · 物理禁用玩家侧 AI 注入与 Mod";
    }

    const modeLock = Boolean(inMatch || queued || busy);
    $("#rkModeToggle")?.querySelectorAll(".rk-mode-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.rkmode === onlineState.rkOpponentMode);
      b.disabled = modeLock;
    });

    const connectedOk = Boolean(d.server_online && d.logged_in);
    const canQueue = connectedOk && Boolean(d.ranked_rom_ok) && (onlineState.selectedRkFighter !== null) && !inMatch && !queued && !busy;
    const btnGo = $("#btnRkQueue");
    const btnCancel = $("#btnRkCancel");
    const activeAiOpp = d.netplay?.ai_opponent || onlineState.drawnAiOpp;
    if (btnGo) {
      btnGo.classList.remove("hidden", "is-matching", "is-ai-mode");
      if (isAiMode) btnGo.classList.add("is-ai-mode");
      if (busy === "ai_starting") {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = "⏳ 正在向天梯抽签匹配同分段 AI...";
      } else if (busy === "queueing") {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = "⏳ 正在加入天梯队列...";
      } else if (busy === "cancelling") {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = "⏳ 正在退出匹配队列...";
      } else if (busy === "launching" || inMatch) {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        if (d.netplay?.match_type === "pve" || (busy === "launching" && isAiMode)) {
          btnGo.textContent = activeAiOpp
            ? `🤖 天梯 AI 激战中：vs ${activeAiOpp.nickname} (ELO ${activeAiOpp.elo})`
            : "🤖 正在拉起 0ms 天梯 AI 对战窗口...";
        } else {
          btnGo.textContent = inMatch ? "🎮 60fps 天梯对局进行中..." : "⚡ 匹配成功！正在拉起对战窗口...";
        }
      } else if (queued) {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = `⏳ 正在匹配对手 (${formatQueueElapsed()})...`;
      } else if (!connectedOk) {
        btnGo.disabled = true;
        btnGo.textContent = "⏳ 等待连接联机服务器...";
      } else if (!d.ranked_rom_ok) {
        btnGo.disabled = true;
        btnGo.textContent = "⚠ 需纯净日版原版 ROM (71CEAC6F)";
      } else if (onlineState.selectedRkFighter === null) {
        btnGo.disabled = true;
        btnGo.textContent = "⚡ 请先点击上方角色头像";
      } else {
        btnGo.disabled = !canQueue;
        btnGo.textContent = isAiMode
          ? `🤖 挑战同分段天梯 AI (${fName(selF)} · 秒开)`
          : `⚡ 开始天梯自动匹配 (${fName(selF)})`;
      }
    }
    if (btnCancel) {
      const showCancel = (queued || busy === "cancelling") && !inMatch && busy !== "launching" && busy !== "ai_starting";
      btnCancel.classList.toggle("hidden", !showCancel);
      btnCancel.disabled = (busy === "cancelling" || busy === "queueing");
      btnCancel.textContent = (busy === "cancelling") ? "⏳ 取消中..." : "✕ 取消匹配";
    }

    if ($("#rkQueueCount")) {
      const qn = d.server_status?.ranked_queue_size ?? 0;
      const aiCnt = d.server_status?.ai_roster_count ?? 0;
      $("#rkQueueCount").textContent = isAiMode
        ? `在榜 AI ${aiCnt || 121} 档 · 0ms 秒开`
        : `当前排队 ${qn} 人`;
    }
    const statusBox = $("#rkStatusBox");
    if (statusBox) {
      statusBox.classList.toggle("is-err", Boolean(onlineState.lastRkError));
      if (onlineState.lastRkError) {
        statusBox.textContent = `⚠ ${onlineState.lastRkError}`;
      } else if (busy === "ai_starting") {
        statusBox.textContent = "🤖 正在由官方天梯服务器根据你的当前 ELO 随机抽签同分段 AI 并拉起 0ms 战局...";
      } else if (busy === "queueing") {
        statusBox.textContent = "⏳ 正在向官方香港节点提交天梯排位请求，请稍候...";
      } else if (busy === "cancelling") {
        statusBox.textContent = "⏳ 正在取消排队并释放角色选择...";
      } else if (busy === "launching") {
        statusBox.textContent = activeAiOpp && isAiMode
          ? `🤖 已抽签对手：${activeAiOpp.nickname} (ELO ${activeAiOpp.elo}) · 正在启动 0ms 天梯对战窗口！`
          : "⚡ 已找到对手！正在同步 Frame-0 WRAM 并拉起 60fps 回滚对战窗口...";
      } else if (inMatch) {
        statusBox.textContent = (d.netplay?.match_type === "pve" && activeAiOpp)
          ? `🤖 天梯 AI 激战中：vs ${activeAiOpp.nickname} (ELO ${activeAiOpp.elo}) · 完赛双向结算 ELO 并自动归档训练回放`
          : `🎮 天梯激战中 (${d.netplay.match_id}) · 结束后自动完成双向 WRAM 哈希结算`;
      } else if (queued) {
        statusBox.textContent = "⏳ 已进入官方天梯队列，匹配成功后将自动弹出对战窗口；点击右侧「✕ 取消匹配」可随时退出。";
      } else if (!connectedOk) {
        statusBox.textContent = "⏳ 尚未连上联机服务器，请等待上方绿勾亮起或点击状态重试。";
      } else if (!d.ranked_rom_ok) {
        statusBox.textContent = "⚠ 官方天梯需纯净日版原版 ROM (71CEAC6F)，其他版本可前往「好友房间」切磋。";
      } else if (onlineState.selectedRkFighter === null) {
        statusBox.textContent = "👆 服务器已连接！请先在上方点击任意原版角色头像，按钮亮起后即可开排。";
      } else if (isAiMode) {
        statusBox.textContent = `🤖 已就绪！将从你的当前分段附近随机抽签天梯 AI（含 V3.0 神经网络 7 档与原版 ROM CPU 4 档），可无限连打上分，中途强退按判负结算。`;
      } else {
        statusBox.textContent = `✔ 已就绪！点击上方按钮即可以 ${fName(selF)} 出战官方 FT2 (先赢2局) 真人天梯。`;
      }
    }

    // ---- RIGHT SECONDARY COLUMN: Profile, Settlement, Leaderboard / Logs ----
    const p = d.player;
    $("#rkTierPill").textContent = p ? `${p.tier?.code || "E"} · ${p.tier?.zh || "见习"}` : (d.server_online ? "登录中" : "离线");
    $("#rkElo").textContent = p ? String(p.elo) : "—";
    $("#rkWL").textContent = p ? `${p.wins}W / ${p.losses}L` : "—";
    $("#rkWR").textContent = p ? `${p.win_rate}%` : "—";
    $("#rkStreak").textContent = p ? `${p.streak} 连胜` : "—";

    const stl = d.netplay?.last_settlement;
    const sc = $("#onlineSettlementCard");
    if (stl && stl.match_id && sc) {
      sc.classList.remove("hidden");
      const ac = stl.anti_cheat_audit || {};
      const myDelta = p && stl.elo_delta ? stl.elo_delta[p.player_id] : null;
      const dTxt = (typeof myDelta === "number")
        ? ` · ELO <b style="color:${myDelta >= 0 ? "#4ade80" : "#fb7185"}">${myDelta >= 0 ? "+" : ""}${myDelta}</b>`
        : "";
      const rpTxt = stl.replay_saved ? ` <span class="lb-badge-replay">📼 云端已归档</span>` : "";
      const locCnt = (d.netplay?.saved_local_replays || []).length;
      const locTxt = locCnt > 0 ? ` <span class="lb-badge-replay">💾 本地已存 ${locCnt} 局</span>` : "";
      $("#onlineSettlementBody").innerHTML = `
        <div>对局 <b>${stl.match_id}</b> · <b>${stl.status}</b>${dTxt}${rpTxt}${locTxt}</div>
        <div>模式: <b>${stl.match_type === "pve" ? "🤖 天梯 AI" : "👤 联机共识"}</b> · 审计: <b>${ac.suspicious ? "⚠异常" : "✔正常"}</b></div>
      `;
    }

    const rawLb = d.leaderboard || [];
    const counts = d.leaderboard_counts || {
      all: rawLb.length,
      human: rawLb.filter(x => !x.is_ai).length,
      ai: rawLb.filter(x => x.is_ai).length,
    };
    $("#lbFilterBar")?.querySelectorAll(".lb-filter-btn").forEach(btn => {
      const k = btn.dataset.lbkind;
      btn.classList.toggle("active", k === onlineState.lbFilter);
      if (k === "all") btn.textContent = `全部 (${counts.all ?? rawLb.length})`;
      else if (k === "human") btn.textContent = `👤 仅玩家 (${counts.human ?? 0})`;
      else if (k === "ai") btn.textContent = `🤖 AI 榜 (${counts.ai ?? 0})`;
    });
    const myRankPill = $("#rkMyRankPill");
    if (myRankPill) {
      if (d.my_rank) {
        myRankPill.classList.remove("hidden");
        myRankPill.textContent = `我的排名 #${d.my_rank}`;
      } else {
        myRankPill.classList.add("hidden");
      }
    }

    const filteredLb = rawLb.filter(x => {
      if (onlineState.lbFilter === "human") return !x.is_ai;
      if (onlineState.lbFilter === "ai") return Boolean(x.is_ai);
      return true;
    });
    const myPid = p?.player_id || "";
    $("#lbTableBody").innerHTML = filteredLb.length
      ? filteredLb.map((x, idx) => {
          const isMe = Boolean(myPid && x.player_id === myPid);
          const dispRank = (onlineState.lbFilter === "all") ? x.rank : (idx + 1);
          const kindBadge = x.is_ai
            ? `<span class="lb-badge-ai">AI</span>`
            : `<span class="lb-badge-human">${isMe ? "我" : "玩家"}</span>`;
          return `
            <div class="lb-row ${isMe ? "is-me" : ""}">
              <div><b>#${dispRank}</b> ${kindBadge}${x.nickname} <span class="m-tag">${x.tier?.code || "E"}</span></div>
              <div style="font-family:var(--font-mono);color:var(--hp-gold);">ELO ${x.elo} · ${x.wins}W/${x.losses}L</div>
            </div>
          `;
        }).join("")
      : `<div class="empty-hint">暂无排位记录，完成首场天梯后即上榜！</div>`;

    const ms = d.recent_matches || [];
    $("#recentMatchesBody").innerHTML = ms.length
      ? ms.map(m => {
          const mTag = m.match_type === "pve"
            ? `<span class="lb-badge-ai">天梯AI</span>`
            : (m.ranked ? `<span class="m-tag">天梯PvP</span>` : `<span class="m-tag">${m.mode}</span>`);
          const repTag = m.has_replay ? `<span class="lb-badge-replay" title="已云端归档为 AI 训练回放">📼</span>` : "";
          return `
            <div class="lb-row">
              <div><b>${m.p0_name}</b> vs <b>${m.p1_name}</b> ${mTag}${repTag}</div>
              <div style="font-family:var(--font-mono);font-size:11px;">${m.status} · ${m.audit?.suspicious ? "⚠异常" : "✔正常"}</div>
            </div>
          `;
        }).join("")
      : `<div class="empty-hint">暂无战报记录</div>`;

    // ---- SUB-VIEW 2: Rooms Browse vs In-Room ----
    const curRoom = d.room;
    $("#lobbyBrowsePane").classList.toggle("hidden", Boolean(curRoom));
    $("#lobbyInRoomPane").classList.toggle("hidden", !curRoom);

    if (!curRoom) {
      const rooms = d.rooms || [];
      $("#roomListCount").textContent = `${rooms.length} 个房间`;
      const body = $("#roomListBody");
      if (!rooms.length) {
        body.innerHTML = `<div class="empty-hint">暂无公开房间，点击左上角「+ 创建自定义房间」立即开一局！</div>`;
      } else {
        body.innerHTML = rooms.map(r => `
          <div class="room-row">
            <div class="room-row-info">
              <div class="room-row-title">${r.name} <span class="invite-pill">${r.invite_code}</span> ${r.is_modded ? '<span class="m-tag">MOD哈希校验</span>' : '<span class="tag-green">纯净原版</span>'}</div>
              <div class="room-row-meta">${r.mode.toUpperCase()} · ${r.occupied_seats}/${r.player_count} 人 · 观战 ${r.spectator_count} · ROM:${r.rom_crc32} · ${r.status}</div>
            </div>
            <div style="display:flex;gap:6px;">
              <button class="btn-primary" data-join-room="${r.room_id}">加入</button>
              <button class="btn-ghost" data-spec-room="${r.room_id}">观战</button>
            </div>
          </div>
        `).join("");
        body.querySelectorAll("[data-join-room]").forEach(btn => {
          btn.addEventListener("click", () => joinOnlineRoom({ room_id: btn.dataset.joinRoom, as_spectator: false }));
        });
        body.querySelectorAll("[data-spec-room]").forEach(btn => {
          btn.addEventListener("click", () => joinOnlineRoom({ room_id: btn.dataset.specRoom, as_spectator: true }));
        });
      }
    } else {
      $("#curRoomTitle").textContent = curRoom.name;
      $("#curRoomInvite").textContent = `邀请码: ${curRoom.invite_code} 📋`;
      $("#curRoomInvite").dataset.code = curRoom.invite_code;
      $("#curRoomMeta").textContent = `${curRoom.mode.toUpperCase()} · FT${curRoom.rounds_to_win} · ${curRoom.is_modded ? `MOD(${curRoom.mod_count})` : "纯净原版"}`;
      const isHost = p && curRoom.host_id === p.player_id;
      $("#btnRoomStart").classList.toggle("hidden", !isHost);
      const meSeat = (curRoom.seats || []).find(s => p && s.player_id === p.player_id);
      if (meSeat) onlineState.selectedRoomFighter = Number(meSeat.fighter_id || 4);

      $("#roomSeatsGrid").innerHTML = (curRoom.seats || []).map(s => {
        const f = s.player_id ? fighterByRomIdx(s.fighter_id) : null;
        const fname = f ? fName(f) : "—";
        const avHtml = (f && f.portrait_url)
          ? `<img src="${assetUrl(f.portrait_url)}" alt="${escHtml(fname)}" class="${f.pixelated ? "pixelated" : ""}" />`
          : (f ? `<span class="op-ph-kanji">${escHtml(fname.slice(0, 1))}</span>` : `<span>?</span>`);
        return `
          <div class="room-seat-card ${s.ready ? "ready" : ""}">
            <div class="room-seat-avatar">${avHtml}</div>
            <div class="room-seat-body">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong>${s.seat + 1}P ${s.player_id === curRoom.host_id ? "👑" : ""}</strong>
                <span class="${s.ready ? "tag-green" : "m-tag"}">${s.player_id ? (s.ready ? "已准备" : "未准备") : "空位"}</span>
              </div>
              <div style="font-size:12.5px;font-weight:700;">${s.player_id ? `${s.nickname} (ELO ${s.elo})` : "等待玩家加入..."}</div>
              <div style="font-size:11px;color:var(--reigan-cyan);">出战：${fname} · 队伍 ${s.team}</div>
            </div>
          </div>
        `;
      }).join("");

      buildOnlinePortraitGrid($("#roomPortraitGrid"), onlineState.selectedRoomFighter, async (ridx) => {
        onlineState.selectedRoomFighter = ridx;
        playSfx("tick");
        await apiPost("/api/v1/online/rooms/update", { fighter_id: ridx });
        refreshOnlineState(true);
      });

      const phrases = d.server_status?.quick_phrases || {};
      const qpBar = $("#quickPhraseBar");
      if (qpBar && !qpBar.children.length) {
        qpBar.innerHTML = Object.entries(phrases).map(([k, v]) => `<button class="qp-btn" data-qp="${k}">${v.zh}</button>`).join("");
        qpBar.querySelectorAll("[data-qp]").forEach(btn => {
          btn.addEventListener("click", async () => {
            await apiPost("/api/v1/online/rooms/update", { quick_phrase: btn.dataset.qp });
            refreshOnlineState(true);
          });
        });
      }
      const qlog = curRoom.quick_log || [];
      $("#roomQuickLog").innerHTML = qlog.length
        ? qlog.map(q => `<div><b>${q.nickname}:</b> ${q.zh}</div>`).join("")
        : `<div class="empty-hint">点击上方快捷短语与房内玩家交流</div>`;
    }
  }

  async function joinOnlineRoom(opts) {
    const res = await apiPost("/api/v1/online/rooms/join", {
      ...opts,
      fighter_id: onlineState.selectedRoomFighter || 4,
      use_local_mods: false,
    });
    if (res.ok) {
      onlineState.stateSeq++;
      if (onlineState.data && res.room) {
        onlineState.data.room = res.room;
        try { renderOnlineView(); } catch (_) {}
      }
      playSfx("confirm");
      toast("✔ 已进入房间");
      refreshOnlineState(true, true);
    } else {
      toast(`⚠ 进房失败：${res.error}`, 4500);
    }
  }

  function wireOnlineEvents() {
    $$(".os-tab").forEach(tab => {
      tab.addEventListener("click", () => {
        onlineState.subtab = tab.dataset.os;
        $$(".os-tab").forEach(t => t.classList.toggle("active", t === tab));
        $$(".os-panel").forEach(p => p.classList.toggle("active", p.id === `os-panel-${onlineState.subtab}`));
        playSfx("tick");
      });
    });

    $("#rkSideTabs")?.querySelectorAll(".mini-seg-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        onlineState.sideTab = btn.dataset.rkside;
        $("#rkSideTabs").querySelectorAll(".mini-seg-btn").forEach(b => b.classList.toggle("active", b === btn));
        $("#lbTableBody")?.classList.toggle("hidden", onlineState.sideTab !== "lb");
        $("#lbFilterBar")?.classList.toggle("hidden", onlineState.sideTab !== "lb");
        $("#recentMatchesBody")?.classList.toggle("hidden", onlineState.sideTab !== "log");
        playSfx("tick");
      });
    });

    $("#lbFilterBar")?.querySelectorAll(".lb-filter-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        onlineState.lbFilter = btn.dataset.lbkind || "all";
        playSfx("tick");
        renderOnlineView();
      });
    });

    $("#rkModeToggle")?.querySelectorAll(".rk-mode-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        if (onlineState.busyAction || onlineState.data?.in_ranked_queue || onlineState.data?.netplay?.running) return;
        onlineState.rkOpponentMode = btn.dataset.rkmode === "ai" ? "ai" : "pvp";
        onlineState.lastRkError = "";
        playSfx("tick");
        renderOnlineView();
      });
    });

    $("#onlineConnBadge")?.addEventListener("click", () => doOnlineConnect(false));

    const triggerReconnect = () => doOnlineConnect(false);
    $("#inputOnlineServer")?.addEventListener("change", triggerReconnect);
    $("#inputOnlineServer")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.target.blur(); } });
    $("#onlineNickPill")?.addEventListener("click", () => {
      const nick = $("#onlineNickPill")?.dataset.nick;
      if (nick && navigator.clipboard) {
        navigator.clipboard.writeText(nick).catch(() => {});
        toast(`📋 已复制我的天梯称号：${nick}`);
      }
    });

    $("#btnRkQueue")?.addEventListener("click", async () => {
      if (onlineState.busyAction || onlineState.data?.in_ranked_queue || onlineState.data?.netplay?.running) return;
      if (!onlineState.selectedRkFighter) return;
      const isAiMode = (onlineState.rkOpponentMode === "ai");
      // 0ms immediate dim + in-button status feedback!
      onlineState.busyAction = isAiMode ? "ai_starting" : "queueing";
      onlineState.lastRkError = "";
      onlineState.drawnAiOpp = null;
      onlineState.stateSeq++;
      playSfx("tick");
      renderOnlineView();
      try {
        let res;
        if (isAiMode) {
          res = await apiPost("/api/v1/online/ranked/ai_start", {
            fighter_id: onlineState.selectedRkFighter,
            rounds_to_win: 2,
          });
        } else {
          const delay = Number(state.settings?.netplay_input_delay ?? 2);
          res = await apiPost("/api/v1/online/ranked/queue", {
            fighter_id: onlineState.selectedRkFighter,
            region: "Global",
            input_delay: delay,
            rounds_to_win: 2,
          });
        }
        onlineState.stateSeq++;
        if (res.ok) {
          if (res.matched) {
            if (res.match?.match_id) onlineState.launchedMatchIds.add(res.match.match_id);
            if (res.match?.ai_opponent) onlineState.drawnAiOpp = res.match.ai_opponent;
            onlineState.busyAction = "launching";
            syncQueueTicker(false);
            if (onlineState.data) {
              onlineState.data.in_ranked_queue = false;
              onlineState.data.netplay = {
                ...(onlineState.data.netplay || {}),
                running: true,
                match_type: isAiMode ? "pve" : "pvp",
                ai_opponent: res.match?.ai_opponent || null,
                match_id: res.match?.match_id || "",
              };
            }
            playSfx("fight");
            renderOnlineView();
            setTimeout(() => {
              if (onlineState.busyAction === "launching") {
                onlineState.busyAction = "";
                renderOnlineView();
              }
            }, 1200);
          } else {
            onlineState.busyAction = "";
            if (onlineState.data) {
              onlineState.data.in_ranked_queue = true;
              if (onlineState.data.server_status && typeof onlineState.data.server_status.ranked_queue_size === "number") {
                onlineState.data.server_status.ranked_queue_size = Math.max(1, onlineState.data.server_status.ranked_queue_size + 1);
              }
            }
            syncQueueTicker(true);
            playSfx("confirm");
            renderOnlineView();
          }
          refreshOnlineState(true);
        } else {
          onlineState.busyAction = "";
          onlineState.lastRkError = `无法排位：${res.error || "未知错误"}`;
          renderOnlineView();
        }
      } catch (err) {
        onlineState.busyAction = "";
        onlineState.lastRkError = `网络请求异常：${err.message}`;
        renderOnlineView();
      }
    });

    $("#btnRkCancel")?.addEventListener("click", async () => {
      if (onlineState.busyAction) return;
      // 0ms immediate dim + in-button cancelling state!
      onlineState.busyAction = "cancelling";
      onlineState.lastRkError = "";
      onlineState.stateSeq++;
      playSfx("tick");
      renderOnlineView();
      try {
        await apiPost("/api/v1/online/ranked/cancel", {});
        onlineState.busyAction = "";
        onlineState.stateSeq++;
        syncQueueTicker(false);
        if (onlineState.data) {
          onlineState.data.in_ranked_queue = false;
          if (onlineState.data.server_status && typeof onlineState.data.server_status.ranked_queue_size === "number") {
            onlineState.data.server_status.ranked_queue_size = Math.max(0, onlineState.data.server_status.ranked_queue_size - 1);
          }
        }
        renderOnlineView();
        refreshOnlineState(true);
      } catch (err) {
        onlineState.busyAction = "";
        onlineState.lastRkError = `取消失败：${err.message}`;
        renderOnlineView();
      }
    });

    $("#btnToggleCreateRoom")?.addEventListener("click", () => {
      $("#createRoomDrawer")?.classList.toggle("hidden");
      playSfx("tick");
    });

    $("#btnCreateRoom")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnCreateRoom"), "⏳ 建房中...", async () => {
        const delay = Number(state.settings?.netplay_input_delay ?? 2);
        const res = await apiPost("/api/v1/online/rooms/create", {
          name: $("#inpRoomName").value.trim() || "魔强切磋房",
          mode: $("#selRoomMode").value,
          rounds_to_win: Number($("#selRoomRtw").value || 2),
          input_delay: delay,
          password: $("#inpRoomPwd").value.trim(),
          transport: "relay",
          use_local_mods: false,
          fighter_id: onlineState.selectedRoomFighter || 4,
          stage: Number($("#selRoomStage")?.value || 6),
        });
        if (res.ok) {
          $("#createRoomDrawer")?.classList.add("hidden");
          onlineState.stateSeq++;
          if (onlineState.data && res.room) {
            onlineState.data.room = res.room;
            try { renderOnlineView(); } catch (_) {}
          }
          playSfx("confirm");
          toast(`✔ 房间已创建！邀请码：${res.room?.invite_code}`);
          refreshOnlineState(true, true);
        } else {
          toast(`⚠ 建房失败：${res.error}`, 4000);
        }
      });
    });

    $("#curRoomInvite")?.addEventListener("click", () => {
      const code = $("#curRoomInvite")?.dataset.code;
      if (code && navigator.clipboard) {
        navigator.clipboard.writeText(code).catch(() => {});
        toast(`📋 已复制邀请码：${code}`);
      }
    });

    $("#btnJoinInvite")?.addEventListener("click", () => {
      const code = $("#inpInviteCode").value.trim().toUpperCase();
      if (!code) return toast("请输入 6 位邀请码");
      withButtonBusy($("#btnJoinInvite"), "⏳ 进房中...", () =>
        joinOnlineRoom({ invite_code: code, password: $("#inpJoinPwd").value.trim(), as_spectator: false })
      );
    });
    $("#btnSpecInvite")?.addEventListener("click", () => {
      const code = $("#inpInviteCode").value.trim().toUpperCase();
      if (!code) return toast("请输入 6 位邀请码");
      withButtonBusy($("#btnSpecInvite"), "⏳ 进入中...", () =>
        joinOnlineRoom({ invite_code: code, password: $("#inpJoinPwd").value.trim(), as_spectator: true })
      );
    });

    $("#btnRoomReady")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnRoomReady"), "⏳ 更新中...", async () => {
        const cur = onlineState.data?.room;
        const pid = onlineState.data?.player?.player_id;
        const me = (cur?.seats || []).find(s => s.player_id === pid);
        await apiPost("/api/v1/online/rooms/update", { ready: !(me?.ready) });
        playSfx("tick");
        onlineState.stateSeq++;
        await refreshOnlineState(true);
      });
    });
    $("#selRoomStage")?.addEventListener("change", async (e) => {
      if (!onlineState.data?.room) return;
      await apiPost("/api/v1/online/rooms/update", { stage: Number(e.target.value) });
      refreshOnlineState(true);
    });
    $("#btnRoomLeave")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnRoomLeave"), "⏳ 退出中...", async () => {
        await apiPost("/api/v1/online/rooms/leave", {});
        onlineState.stateSeq++;
        await refreshOnlineState(true);
      });
    });
    $("#btnRoomStart")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnRoomStart"), "⏳ 启动中...", async () => {
        const res = await apiPost("/api/v1/online/rooms/start", {});
        if (res.ok) {
          if (res.match?.match_id) onlineState.launchedMatchIds.add(res.match.match_id);
          playSfx("fight");
          onlineState.stateSeq++;
          refreshOnlineState(true);
        } else {
          toast(`⚠ 无法开始：${res.error}`, 4000);
        }
      });
    });

    // Lightweight 2s poller while viewing Online tab (or while in Ranked queue!)
    onlineState.poller = setInterval(() => {
      if (state.activeTab === "online" || onlineState.data?.in_ranked_queue || onlineState.data?.room) {
        refreshOnlineState(true);
      }
    }, 2000);
  }

  // ---- 13. Background Live Status Polling -----------------------------------
  let lastDlReportedJobId = 0;
  let prevNetplayRunning = false;
  function startStatusPoller() {
    setInterval(async () => {
      if (!API_BASE) return;
      try {
        const res = await apiGet(`/api/v1/status?lang=${state.lang}`);
        if (!res.ok) return;
        const prevReady = state.aiReady;
        const prevRunning = state.battle.running;
        const curNetRunning = Boolean(res.netplay_running);
        const prevPadSig = getGamepadSig(state.gamepads);
        state.aiReady = Boolean(res.ai_ready);
        state.aiError = res.ai_error || "";
        state.battle = res.battle || state.battle;
        state.gamepads = res.gamepads || {};
        const curPadSig = getGamepadSig(state.gamepads);
        state.studios = res.studios || state.studios;
        state.download = res.download || { active: false };

        if (res.asset_rev && res.asset_rev > state.assetRev) {
          state.assetRev = res.asset_rev;
          refreshModsFromDisk(true);
        }

        renderStudioDots();
        if (prevReady !== state.aiReady || prevRunning !== state.battle.running || state.battle.running) {
          renderDock();
        }
        if (((prevRunning && !state.battle.running) || (prevNetplayRunning && !curNetRunning)) && state.activeTab === "replays") {
          loadReplays();
        }
        prevNetplayRunning = curNetRunning;
        const onlinePads = Object.values(state.gamepads).filter(p => p.connected).length;
        $("#padLiveDot").classList.toggle("offline", onlinePads === 0);
        if (curPadSig !== prevPadSig) {
          syncBattleDeviceSelects();
        }
        if (state.activeTab === "controls" && !state.listeningAct) {
          renderControlsView();
        }

        // Online update titlebar badge sync
        if (res.update_badge) {
          renderUpdateBadge(res.update_badge);
        }

        // Subscription download bar & recovery banner sync
        const dl = state.download;
        const bar = $("#dlProgressBar");
        const errBar = $("#dlErrorBar");
        const metaEl = $("#dlMeta");
        if (dl.active) {
          bar.classList.remove("hidden");
          if (errBar) errBar.classList.add("hidden");
          const metaParts = [];
          if (dl.total > 0) metaParts.push(`${fmtBytes(dl.got)} / ${fmtBytes(dl.total)}`);
          else if (dl.got > 0) metaParts.push(fmtBytes(dl.got));
          const spd = fmtSpeed(dl.speed_bps);
          if (spd) metaParts.push(spd);
          const eta = fmtEta(dl.eta_sec);
          if (eta) metaParts.push(`剩余 ${eta}`);
          if (Number(dl.mirror_total || 1) > 1) {
            metaParts.push(`源 ${dl.mirror_idx || 1}/${dl.mirror_total}${dl.host ? ` · ${dl.host}` : ""}`);
          } else if (dl.host) {
            metaParts.push(dl.host);
          }

          if (dl.stage === "installing" || dl.stage === "verifying") {
            $("#dlText").textContent = `📦 ${dl.stage === "verifying" ? "正在校验完整性与安全性" : "正在安装"} ${dl.title}...`;
            $("#dlFill").style.width = "100%";
          } else if (dl.stage === "retrying" || dl.stage === "failover") {
            $("#dlText").textContent = `↻ ${dl.title} · ${dl.status_msg || "正在自动重试..."}`;
            $("#dlFill").style.width = `${Math.max(0, Math.min(100, Number(dl.pct) || 0))}%`;
          } else if (dl.stage === "connecting") {
            $("#dlText").textContent = `🔗 正在连接 ${dl.title}...${dl.resumed ? " [断点续传]" : ""}`;
            $("#dlFill").style.width = `${Math.max(0, Math.min(100, Number(dl.pct) || 0))}%`;
          } else {
            const resumeTag = dl.resumed ? "[断点续传] " : "";
            $("#dlText").textContent = `⬇ ${resumeTag}正在下载 ${dl.title}... ${dl.pct || 0}%`;
            $("#dlFill").style.width = `${Math.max(0, Math.min(100, Number(dl.pct) || 0))}%`;
          }
          if (metaEl) metaEl.textContent = metaParts.join(" · ");
        } else {
          bar.classList.add("hidden");
          const jid = Number(dl.job_id || 0);
          if (jid > 0 && jid !== lastDlReportedJobId) {
            if (dl.done) {
              lastDlReportedJobId = jid;
              if (errBar) errBar.classList.add("hidden");
              toast(`✅ 安装成功：${dl.title}，已刷新可用列表！`, 4500);
              refreshModsFromDisk(true);
            } else if (dl.error) {
              lastDlReportedJobId = jid;
              toast(`⚠ 下载失败：${dl.error}`, 5500);
            }
          }
          if (errBar) {
            const showErr = Boolean(dl.error && jid > 0 && jid !== state.dlDismissedJobId && !dl.done);
            errBar.classList.toggle("hidden", !showErr);
            if (showErr) {
              const errTxt = $("#dlErrText");
              if (errTxt) errTxt.textContent = `⚠ 「${dl.title || "Mod"}」下载失败：${dl.error}`;
              const btnRetry = $("#btnRetryDl");
              if (btnRetry) btnRetry.classList.toggle("hidden", !(dl.retry_item && dl.file_url));
              const btnBr = $("#btnBrowserDl");
              if (btnBr) btnBr.classList.toggle("hidden", !(dl.file_url || dl.page_url));
            }
          }
        }
      } catch (_) {}
    }, 1200);
  }

  // ---- 14. Language & Event Wiring ------------------------------------------
  function applyLang() {
    const dict = I18N[state.lang];
    $$("[data-i18n]").forEach(el => {
      const k = el.dataset.i18n;
      if (dict[k]) el.textContent = dict[k];
    });
    $("#langZh").classList.toggle("active", state.lang === "zh");
    $("#langEn").classList.toggle("active", state.lang === "en");
    renderRomPill();
    renderBattleView();
    renderModsView();
    renderSettingsView();
  }

  function wireEvents() {
    // Left rail tabs
    $$(".rail-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        playSfx("tick");
        switchTab(btn.dataset.tab);
      });
    });

    function getStudioBaseUrl(studioKey) {
      const st = state.studios[studioKey];
      if (st?.url) return String(st.url).replace(/\/+$/, "");
      const defPorts = { character: 19940, hd: 19960, stage: 19970 };
      const port = st?.port || defPorts[studioKey] || 19940;
      return `http://127.0.0.1:${port}`;
    }

    function buildStudioQuickPrompt(studioKey) {
      const base = getStudioBaseUrl(studioKey);
      if (studioKey === "character") {
        return [
          `请作为我的《幽游白书 · 魔强统一战》角色工坊共创 Agent，协助完成【原创角色（.yyhchar）或原版 11 角色技能魔改】。`,
          ``,
          `1. 服务发现与技能规范（先读再动工）：`,
          `- 角色工坊地址：${base}（先调用 GET ${base}/api/v1/meta、${base}/api/v1/agent-guide、${base}/api/v1/openapi.json；本地脚本可用 \`from character_studio import StudioClient; StudioClient.local()\`）`,
          `- 原创角色请先读：.agents/skills/yyh-character-creator/SKILL.md（含 references/ 下 49 动作表、七招与语音验收表、四阶段验收模板）及 docs/角色工坊社区共创指南.md`,
          `- 原版技能魔改请读：.agents/skills/yyh-vanilla-fighter-mod/SKILL.md；复杂 68000 机制请读：.agents/skills/yyh-skill-forge/SKILL.md`,
          `- 合规红线：绝不修改/写出任何 .md ROM，绝不混入原版版权素材。`,
          ``,
          `2. 核心工作流与质量门禁：`,
          `- 原创角色：先定打法与视觉 → 先做 5 组低分辨率小样确认再铺量 → 覆盖 117 槽/49 动作/181 判定框（normalize-batch + auto-fit + 换线#15/投技#184/HUD 灵力条复核） → 7 招+完整终极技+8 轨 Z80 DPCM 配音（排查连打语音抢断） → 静态体检≥85且 lint/validate 0 错误 + BizHawk 实测 + 连续对战录像 → 导出/安装 .yyhchar。`,
          ``,
          `【请先和我对齐需求！我想做原创角色还是改原版角色（可留空让你先给 3 个方案）：】`,
        ].join("\n");
      }
      if (studioKey === "hd") {
        return [
          `请作为我的《幽游白书 · 魔强统一战》高清工坊 AI Agent，协助制作或二次精修【L4 赛璐璐高清扩展包（.yyhpack）】（支持原版 11 角色、自定义 .yyhchar 角色、256×256 头像与 8 张 2048×1024 双层舞台）。`,
          ``,
          `1. 服务发现与规范：`,
          `- 高清工坊地址：${base}（先调用 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog；本地可用 \`from hd_studio.studio_client import HDStudioClient; HDStudioClient("${base}")\`）`,
          `- 若工作区存在请先阅读：.agents/skills/yyh-hd-pack-creator/SKILL.md`,
          `- 合规红线：严禁修改原版 ROM，严禁把参考网格打入导出的 .yyhpack。`,
          ``,
          `2. 核心流程与门禁：`,
          `- 新建角色高清包：导出 4×4 参考网格 → 先做头像与 Sheet 1 锁赛璐璐画风 → 护白衣智能切片（use_ref_key=true）与稳脚校准 → 可选派生 2P-4P 异色皮肤；或解包已有高清包二改导出轻量增量补丁包。`,
          `- 必须通过：GET /audit（≥85 分）、/contact-sheet.png 视觉复检、POST /playtest OpenGL 3.3 实拍验证 l4_hits[0]==true，再导出/安装 .yyhpack（局内 Ctrl+F7 热重载）。`,
          ``,
          `【我想高清化或二改的目标角色/舞台/画风是：】`,
        ].join("\n");
      }
      return [
        `请作为我的《幽游白书 · 魔强统一战》地图工坊 AI Agent，协助创作或二次魔改【自定义双层舞台地图（.yyhstage）】。`,
        ``,
        `1. 服务发现与规范：`,
        `- 地图工坊地址：${base}（先调用 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog，安全区标尺 ${base}/api/v1/blueprint.png；本地可用 \`from stage_studio.studio_client import StageStudioClient; StageStudioClient("${base}")\`）`,
        `- 若工作区存在请先阅读：.agents/skills/yyh-stage-creator/SKILL.md`,
        `- 合规红线：100% 零版权 ROM 资产，仅含原创双层 2048×1024 PNG、配置 JSON 与可选循环 WAV BGM。`,
        ``,
        `2. 核心流程与门禁：`,
        `- 生成或上传无缝 Plane B（远景 RGB）与 Plane A（前景透明天空 RGBA），配置 9 种 GPU 天气着色器、场地物理规则与最多 8 个真实 68000 WRAM 地形机关及循环 WAV BGM。`,
        `- 必须通过：GET /audit（≥85 分）、POST /playtest 无头 OpenGL 3.3 抓拍（确认 tex_b/tex_a 加载且机关 triggers>0 并目视检查截图），再导出/安装至 stage_mods/（局内 Ctrl+F7 热重载）。`,
        ``,
        `【我想创作的舞台主题、天气氛围与地形机关是：】`,
      ].join("\n");
    }

    async function copyStudioQuickPrompt(studioKey) {
      const txt = buildStudioQuickPrompt(studioKey);
      let ok = false;
      if (navigator.clipboard) {
        try { await navigator.clipboard.writeText(txt); ok = true; } catch {}
      }
      if (!ok) {
        try {
          const ta = document.createElement("textarea");
          ta.value = txt;
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.focus();
          ta.select();
          ok = document.execCommand("copy");
          document.body.removeChild(ta);
        } catch {}
      }
      const meta = STUDIO_META[studioKey] || { zh: studioKey, en: studioKey };
      if (ok) {
        playSfx("confirm");
        toast(state.lang === "en"
          ? `📋 Copied ${meta.en} AI Agent quick-start prompt!`
          : `📋 已复制「${meta.zh}」AI Agent 快速启动提示词！可直接粘贴给你的 Agent`);
      } else {
        toast("⚠ 剪贴板写入受限，请进入工坊页面点击「复制提示词 → 预览」手动复制");
      }
    }

    // Studio shortcut cards inside Mods Hub
    $$("[data-open-studio]").forEach(card => {
      card.addEventListener("click", () => {
        playSfx("confirm");
        switchTab(`studio:${card.dataset.openStudio}`);
      });
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          playSfx("confirm");
          switchTab(`studio:${card.dataset.openStudio}`);
        }
      });
    });
    $$("[data-copy-studio-prompt]").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        copyStudioQuickPrompt(btn.dataset.copyStudioPrompt);
      });
    });

    // Studio Titlebar Toolbar actions
    $("#stBtnCopyPrompt")?.addEventListener("click", () => {
      if (state.activeTab.startsWith("studio:")) {
        copyStudioQuickPrompt(state.activeTab.split(":")[1]);
      }
    });
    $("#stBtnReload").addEventListener("click", () => {
      if (state.activeTab.startsWith("studio:")) desktop?.reloadStudio(state.activeTab.split(":")[1]);
    });
    $("#stBtnZoomOut").addEventListener("click", async () => {
      if (!state.activeTab.startsWith("studio:")) return;
      const r = await desktop?.zoomStudio(state.activeTab.split(":")[1], "out");
      if (r?.ok) $("#stZoomLabel").textContent = `${Math.round(r.zoom * 100)}%`;
    });
    $("#stBtnZoomReset").addEventListener("click", async () => {
      if (!state.activeTab.startsWith("studio:")) return;
      const r = await desktop?.zoomStudio(state.activeTab.split(":")[1], "reset");
      if (r?.ok) $("#stZoomLabel").textContent = "100%";
    });
    $("#stBtnZoomIn").addEventListener("click", async () => {
      if (!state.activeTab.startsWith("studio:")) return;
      const r = await desktop?.zoomStudio(state.activeTab.split(":")[1], "in");
      if (r?.ok) $("#stZoomLabel").textContent = `${Math.round(r.zoom * 100)}%`;
    });
    $("#stBtnExt").addEventListener("click", () => {
      if (state.activeTab.startsWith("studio:")) desktop?.openStudioExternal(state.activeTab.split(":")[1]);
    });
    $("#stBtnClose").addEventListener("click", async () => {
      if (!state.activeTab.startsWith("studio:")) return;
      const k = state.activeTab.split(":")[1];
      await desktop?.closeStudio(k);
      state.studios[k] = { running: false, port: state.studios[k]?.port };
      renderStudioDots();
      toast(`已关闭 ${STUDIO_META[k].zh} 并释放渲染进程内存`);
      await switchTab("battle");
      refreshModsFromDisk(true);
    });

    // Titlebar Online Update Center
    $("#pillVersion").addEventListener("click", () => openUpdateModal(true));
    $("#pillUpdateBadge").addEventListener("click", () => openUpdateModal(false));
    $("#updClose").addEventListener("click", closeUpdateModal);
    $("#updateModal").addEventListener("click", (e) => {
      if (e.target === $("#updateModal")) closeUpdateModal();
    });
    $("#updBtnCheck").addEventListener("click", () => triggerUpdateCheck());
    $("#updBtnOpenWeb").addEventListener("click", () => {
      const url = state.update?.plan?.full_package_url || "https://yyh-ai.com/#download";
      desktop?.openExternal(url);
    });
    $("#updBtnInstall").addEventListener("click", () => triggerUpdateInstall());
    $("#updBtnCancel").addEventListener("click", async () => {
      await apiPost("/api/v1/update/cancel", {});
      toast(state.lang === "en" ? "Cancelling update download..." : "正在取消更新下载...");
    });
    $("#updBtnRestart").addEventListener("click", async () => {
      playSfx("confirm");
      toast(state.lang === "en" ? "Restarting YYH-AI..." : "正在重启客户端应用新版本...");
      await desktop?.relaunchAfterUpdate?.();
    });
    $("#updSaveSettings").addEventListener("click", async () => {
      const res = await apiPost("/api/v1/update/settings", {
        auto_check: $("#updAutoCheck").checked,
        custom_mirror_url: $("#updCustomMirror").value.trim(),
      });
      if (res.ok) {
        state.update = res.update;
        playSfx("confirm");
        toast(state.lang === "en" ? "✅ Update settings saved" : "✅ 更新源设置已保存");
      } else {
        toast(`⚠ ${res.error || "保存失败"}`);
      }
    });

    // Titlebar native window controls
    $("#winMin").addEventListener("click", () => desktop?.minimize());
    $("#winMax").addEventListener("click", () => desktop?.toggleMaximize());
    $("#winClose").addEventListener("click", () => desktop?.close());
    desktop?.onMaximizeChange?.((isMax) => {
      $("#winMax").textContent = isMax ? "❐" : "□";
    });

    // ROM picker via Electron native dialog (shared across Titlebar, Global Banner & Online Ranked callouts)
    async function triggerRomImport() {
      if (!desktop?.pickRomFile) { toast("请在 Electron 桌面端中选择本地 ROM"); return; }
      const filePath = await desktop.pickRomFile();
      if (!filePath) return;
      const res = await apiPost("/api/v1/rom/import", { path: filePath });
      if (res.ok) {
        state.rom = res.rom;
        state.settings.rom_path = res.rom.path;
        if (res.asset_rev) state.assetRev = res.asset_rev;
        if (res.fighters) {
          state.fighters = res.fighters;
          state.fighterMap = Object.fromEntries(res.fighters.map(f => [f.id, f]));
        }
        if (res.stages) state.stages = res.stages;
        playSfx("confirm");
        renderRomPill();
        renderBattleView();
        renderModsView();
        renderOnlineView();
        renderSettingsPreview();
        if (onlineState.data) refreshOnlineState(true);
        toast(`✅ ROM 导入成功：${res.rom.name} (${res.rom.crc32})`);
      } else {
        toast(`⚠ ${res.error || "ROM 校验失败"}`);
      }
    }
    $("#btnRomPill").addEventListener("click", triggerRomImport);
    $("#btnBannerImportRom")?.addEventListener("click", triggerRomImport);
    $("#btnRkImportRom")?.addEventListener("click", triggerRomImport);
    $("#onlineRomBadge")?.addEventListener("click", triggerRomImport);

    // Language & Sound
    $("#langZh").addEventListener("click", () => { state.lang = "zh"; state.settings.lang = "zh"; playSfx("tick"); persistSettings(true); applyLang(); });
    $("#langEn").addEventListener("click", () => { state.lang = "en"; state.settings.lang = "en"; playSfx("tick"); persistSettings(true); applyLang(); });
    $("#btnSfx").addEventListener("click", () => {
      state.sfx = !state.sfx;
      $("#btnSfx").classList.toggle("active", state.sfx);
      $("#sfxWaves").style.opacity = state.sfx ? "1" : "0.18";
      if (state.sfx) playSfx("tick");
    });
    $("#btnQuickHelp").addEventListener("click", () => switchTab("settings"));

    // Quick switches in Battle Lobby
    $("#swHd").addEventListener("change", (e) => {
      state.settings.hd_renderer = e.target.checked;
      playSfx("tick");
      persistSettings(true);
      syncQuickSwitches();
      renderDock();
    });
    $("#swSingleLane").addEventListener("change", (e) => { state.settings.single_lane = e.target.checked; playSfx("tick"); persistSettings(); });
    $("#swReplay").addEventListener("change", (e) => { state.settings.record_replay = e.target.checked; playSfx("tick"); persistSettings(); });
    $("#swSound").addEventListener("change", (e) => { state.settings.sound_on = e.target.checked; playSfx("tick"); persistSettings(); });

    // Real Battle Start / Vanilla Menu / Stop
    $("#btnStartBattle").addEventListener("click", async () => {
      playSfx("fight");
      await flushPendingSettings();
      const res = await apiPost("/api/v1/battle/start", {});
      if (res.ok) {
        state.battle = res.battle;
        renderDock();
        toast("🔥 正在拉起实战窗口与神经网络 AI...");
      } else {
        toast(`⚠ ${res.error || "无法启动战斗"}`, 4000);
      }
    });
    const btnStartVanilla = $("#btnStartVanilla");
    if (btnStartVanilla) {
      btnStartVanilla.addEventListener("click", async () => {
        playSfx("fight");
        await flushPendingSettings();
        const res = await apiPost("/api/v1/battle/start", { compat_manual: true });
        if (res.ok) {
          state.battle = res.battle;
          renderDock();
          toast(state.lang === "en"
            ? "🕹 Launching 1994 Vanilla Menu with L4 HD & AI Auto-Pilot..."
            : "🕹 正在启动 1994 原版菜单（L4 高清皮肤 + AI 自动托管已就绪）...");
        } else {
          toast(`⚠ ${res.error || "无法启动游戏"}`, 4000);
        }
      });
    }
    $("#btnStopBattle").addEventListener("click", async () => {
      playSfx("tick");
      const res = await apiPost("/api/v1/battle/stop", {});
      if (res.ok) {
        state.battle = res.battle;
        renderDock();
        toast("■ 已安全结束对局");
      }
    });

    // Character Select Modal
    $("#cmClose").addEventListener("click", closeCharModal);
    $("#charModal").addEventListener("click", (e) => { if (e.target.id === "charModal") closeCharModal(); });
    $("#cmFilters").querySelectorAll(".cm-flt").forEach(btn => {
      btn.addEventListener("click", () => {
        state.activeCharFilter = btn.dataset.flt;
        $("#cmFilters").querySelectorAll(".cm-flt").forEach(b => b.classList.toggle("active", b === btn));
        playSfx("tick");
        renderCharGrid();
      });
    });

    // Mods Hub controls
    $("#modsSubtabs").querySelectorAll(".subtab").forEach(btn => {
      btn.addEventListener("click", () => {
        state.activeModTab = btn.dataset.modtab;
        $("#modsSubtabs").querySelectorAll(".subtab").forEach(b => b.classList.toggle("active", b === btn));
        playSfx("tick");
        renderModsView();
        if (state.activeModTab === "subs" && !state.subFetchedOnce && (state.mods.subscriptions || []).length > 0) {
          fetchCommunitySubs({ silent: true });
        }
      });
    });
    $("#btnImportMod").addEventListener("click", async () => {
      const fp = await desktop?.pickModFile();
      if (!fp) return;
      toast("📦 正在校验并导入 Mod 压缩包...");
      const res = await apiPost("/api/v1/mods/import", { path: fp });
      if (res.ok) {
        state.mods = res.mods;
        state.fighters = res.fighters;
        state.fighterMap = Object.fromEntries(res.fighters.map(f => [f.id, f]));
        state.stages = res.stages;
        playSfx("confirm");
        renderModsView();
        renderBattleView();
        toast(`✅ 导入成功：${res.info?.name || res.info?.id}`);
      } else {
        toast(`⚠ 导入失败：${res.error}`, 4000);
      }
    });
    $("#btnRefreshMods").addEventListener("click", () => refreshModsFromDisk(false));
    $("#btnOpenModDir").addEventListener("click", () => {
      const map = { hd: state.dirs.hd_packs, char: state.dirs.char_mods, stage: state.dirs.stage_mods, subs: state.dirs.hd_packs };
      desktop?.openPath(map[state.activeModTab] || state.dirs.hd_packs);
    });
    const addSubAction = async () => {
      const u = $("#inputSubUrl").value.trim();
      if (!u) return;
      const res = await apiPost("/api/v1/mods/subs/add", { url: u });
      if (res.ok) {
        $("#inputSubUrl").value = "";
        state.mods.subscriptions = res.subscriptions;
        if (state.settings) state.settings.mod_subscriptions = res.subscriptions;
        renderModsView();
        toast("🌐 已添加订阅源，正在自动拉取列表...");
        fetchCommunitySubs({ silent: false, force: true });
      } else {
        toast(`⚠ ${res.error}`);
      }
    };
    $("#btnAddSub").addEventListener("click", addSubAction);
    $("#inputSubUrl").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") addSubAction();
    });
    $("#btnFetchSubs").addEventListener("click", () => fetchCommunitySubs({ silent: false, force: true }));
    $("#btnCancelDl").addEventListener("click", () => apiPost("/api/v1/mods/subs/cancel", {}));

    const saveSubProxy = async (rawVal) => {
      const res = await apiPost("/api/v1/mods/subs/proxy", { proxy_url: rawVal });
      if (res.ok) {
        const clean = res.mod_download_proxy || "";
        if (state.settings) state.settings.mod_download_proxy = clean;
        if (state.mods) state.mods.mod_download_proxy = clean;
        updateSubProxyUi();
        toast(clean ? `✅ 已保存下载代理：${clean}` : "✅ 已清空代理（恢复系统默认/直连）");
      } else {
        toast(`⚠ ${res.error || "代理地址无效"}`, 5000);
      }
    };
    $("#btnToggleSubProxy")?.addEventListener("click", () => {
      state.subProxyOpen = !state.subProxyOpen;
      playSfx("tick");
      updateSubProxyUi();
      if (state.subProxyOpen) $("#inputSubProxy")?.focus();
    });
    $("#btnSaveSubProxy")?.addEventListener("click", () => saveSubProxy($("#inputSubProxy")?.value || ""));
    $("#btnClearSubProxy")?.addEventListener("click", () => {
      if ($("#inputSubProxy")) $("#inputSubProxy").value = "";
      saveSubProxy("");
    });
    $("#inputSubProxy")?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") saveSubProxy($("#inputSubProxy")?.value || "");
    });
    $("#btnRetryDl")?.addEventListener("click", async () => {
      const dl = state.download || {};
      if (!dl.retry_item || !dl.file_url) return;
      await startModDownloadJob(dl.retry_item, dl.file_url, dl.retry_item.mirrors || []);
    });
    $("#btnBrowserDl")?.addEventListener("click", () => {
      const dl = state.download || {};
      const u = dl.file_url || dl.page_url;
      if (!u) return;
      if (desktop?.openExternal) desktop.openExternal(u);
      else window.open(u, "_blank");
      toast("🌐 已在浏览器打开下载链接，完成后点右上角「+ 导入本地 Mod / 资源包」即可安装", 5000);
    });
    $("#btnDismissDlErr")?.addEventListener("click", () => {
      state.dlDismissedJobId = Number((state.download && state.download.job_id) || 0);
      $("#dlErrorBar")?.classList.add("hidden");
    });

    // Controllers & Live Rebinding
    $$(".m-tab").forEach(tab => {
      tab.addEventListener("click", () => {
        state.activeMapperTarget = tab.dataset.target;
        state.listeningAct = null;
        stopPadCapture();
        $$(".m-tab").forEach(t => t.classList.toggle("active", t === tab));
        playSfx("tick");
        renderControlsView();
      });
    });
    $$(".pad-key").forEach(btn => {
      btn.addEventListener("click", () => {
        const act = btn.dataset.act;
        state.listeningAct = act;
        playSfx("tick");
        if (state.activeMapperTarget === "pad") {
          $("#rebindHint").textContent = `正在监听手柄 [${act}] — 请按下实体手柄任意按键（ESC 取消）`;
          startPadButtonListen(act);
        } else {
          $("#rebindHint").textContent = `正在监听键盘 [${act}] — 请按下任意按键（ESC 取消）`;
        }
        renderControlsView();
      });
    });
    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (!$("#charModal").classList.contains("hidden")) { closeCharModal(); return; }
        if (state.listeningAct) {
          state.listeningAct = null;
          stopPadCapture();
          $("#rebindHint").textContent = "已取消监听";
          renderControlsView();
        }
        return;
      }
      if (state.listeningAct && state.activeTab === "controls" && state.activeMapperTarget !== "pad") {
        ev.preventDefault();
        const tok = eventToBizHawkKey(ev);
        if (state.activeMapperTarget === "kb1") state.settings.custom_kb[state.listeningAct] = tok;
        else state.settings.custom_kb2[state.listeningAct] = tok;
        const boundAct = state.listeningAct;
        state.listeningAct = null;
        playSfx("confirm");
        persistSettings(true);
        $("#rebindHint").textContent = `已保存: [${boundAct}] → ${formatKbDisplay(tok)}`;
        toast(`⌨️ 已绑定 [${boundAct}] → ${formatKbDisplay(tok)}`);
        renderControlsView();
      }
    });

    $("#btnPresetWasd").addEventListener("click", () => {
      state.settings.custom_kb = { ...state.catalog.kb_presets.wasd };
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast("已应用 1P WASD 推荐键位");
    });
    $("#btnPresetArrows").addEventListener("click", () => {
      state.settings.custom_kb = { ...state.catalog.kb_presets.arrows };
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast("已应用 1P 方向键街机键位");
    });
    $("#btnPresetKb2Num").addEventListener("click", () => {
      state.settings.custom_kb2 = { ...state.catalog.kb_presets.kb2_numpad };
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast("已应用 2P 小键盘无冲突方案");
    });
    $("#btnPresetPadDef").addEventListener("click", () => {
      state.settings.custom_pad = JSON.parse(JSON.stringify(state.catalog.pad_presets.default));
      state.settings.custom_pad_overrides = {};
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast("已恢复 Xbox/PS 默认手柄映射");
    });

    // Replays toolbar
    $$(".rf-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        state.replayFilter = btn.dataset.rf;
        $$(".rf-btn").forEach(b => b.classList.toggle("active", b === btn));
        playSfx("tick");
        renderReplaysView();
      });
    });
    $("#btnRefreshReplays").addEventListener("click", loadReplays);
    $("#btnOpenRepDir").addEventListener("click", () => desktop?.openPath(state.dirs.replays));

    // Settings controls (100% Zero-Copyright Compliant Live Preview!)
    $("#renderPills").querySelectorAll(".rp-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        state.activeRenderPreview = btn.dataset.render;
        $("#renderPills").querySelectorAll(".rp-btn").forEach(b => b.classList.toggle("active", b === btn));
        playSfx("tick");
        renderSettingsPreview();
      });
    });
    $("#btnRpGoMods")?.addEventListener("click", () => {
      playSfx("confirm");
      switchTab("mods");
    });
    $("#zoomBtns").querySelectorAll(".seg-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        state.settings.zoom = Number(btn.dataset.zoom);
        playSfx("tick");
        persistSettings(true);
        renderSettingsView();
        toast(`🖥 窗口缩放已设为 ${state.settings.zoom}×`);
      });
    });
    $("#swHitboxes").addEventListener("change", (e) => { state.settings.debug_hitboxes = e.target.checked; persistSettings(true); });
    $("#swCompatManual").addEventListener("change", (e) => { state.settings.compat_manual = e.target.checked; persistSettings(true); });
    $("#netDelayBtns")?.querySelectorAll(".seg-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        state.settings.netplay_input_delay = Number(btn.dataset.nd);
        playSfx("tick");
        persistSettings(true);
        renderSettingsView();
        renderOnlineView();
        toast(`🌐 联机输入延迟已设为 ${state.settings.netplay_input_delay} 帧`);
      });
    });

    // Dual-plane parallax on Battle Lobby mouse move
    const bv = $("#view-battle");
    bv.addEventListener("mousemove", (e) => {
      const r = bv.getBoundingClientRect();
      const nx = (e.clientX - r.left) / r.width - 0.5;
      const ny = (e.clientY - r.top) / r.height - 0.5;
      $("#stagePlaneB").style.transform = `translate3d(${(-nx * 10).toFixed(1)}px, ${(-ny * 6).toFixed(1)}px, 0) scale(1.03)`;
      $("#stagePlaneA").style.transform = `translate3d(${(-nx * 22).toFixed(1)}px, ${(-ny * 10).toFixed(1)}px, 0) scale(1.04)`;
    });

    // Keep embedded Studio WebContentsView aligned when window resizes
    window.addEventListener("resize", () => {
      if (state.activeTab.startsWith("studio:") && desktop?.resizeStudios) {
        desktop.resizeStudios(getWorkspaceRect());
      }
    });
  }

  // ---- 14b. Online Incremental Update Center (Ed25519 Signed) ---------------
  function renderUpdateBadge(badge) {
    const el = $("#pillUpdateBadge");
    if (!el) return;
    if (badge && badge.enabled && badge.has_update && badge.target_version) {
      el.textContent = `⬆ v${badge.target_version}`;
      el.classList.remove("hidden");
    } else {
      el.classList.add("hidden");
    }
  }

  function renderUpdateModal() {
    const u = state.update || {};
    const en = state.lang === "en";
    const plan = u.plan || null;
    $("#updModalTitle").innerHTML = en
      ? `Online Update Center <small>AUTO UPDATER</small>`
      : `在线增量更新中心 <small>AUTO UPDATER</small>`;
    $("#updLblCurrent").textContent = en ? "Installed" : "当前版本";
    $("#updLblLatest").textContent = en ? "Latest" : "线上最新";
    $("#updCurVer").textContent = `v${u.current_version || state.version}`;
    $("#updTgtVer").textContent = plan?.target_version ? `v${plan.target_version}` : "—";
    $("#updAutoCheckLbl").textContent = en
      ? "Silent background check on launch & every 30m (zero disturbance offline)"
      : "启动及每 30 分钟后台静默检查更新（离线零打扰）";
    $("#updBtnCheck").textContent = en ? "🔄 Check Now" : "🔄 重新检查";
    $("#updBtnOpenWeb").textContent = en ? "🌐 Official Download" : "🌐 官网下载页";
    $("#updSaveSettings").textContent = en ? "Save" : "保存";
    $("#updBtnCancel").textContent = en ? "Cancel" : "取消下载";
    $("#updBtnRestart").textContent = en ? "🚀 Restart to Apply" : "🚀 立即重启生效";

    if (u.settings) {
      $("#updAutoCheck").checked = Boolean(u.settings.auto_check);
      if (document.activeElement !== $("#updCustomMirror")) {
        $("#updCustomMirror").value = u.settings.custom_mirror_url || "";
      }
    }

    const banner = $("#updStatusBanner");
    banner.className = "upd-status-banner";
    const st = u.status || "idle";
    const notesBox = $("#updNotesBox");
    const progWrap = $("#updProgWrap");
    const btnInstall = $("#updBtnInstall");
    const btnCancel = $("#updBtnCancel");
    const btnRestart = $("#updBtnRestart");
    const btnCheck = $("#updBtnCheck");

    notesBox.classList.add("hidden");
    progWrap.classList.add("hidden");
    btnInstall.classList.add("hidden");
    btnCancel.classList.add("hidden");
    btnRestart.classList.add("hidden");
    btnCheck.disabled = (st === "checking" || st === "downloading" || st === "applying");

    if (plan) {
      $("#updSigChip").textContent = `🔒 ${plan.signature_info || "Ed25519 Verified"}`;
      if (plan.is_newer) {
        const saved = plan.saved_bytes > 0 ? (en ? ` · skipped ${plan.saved_text}` : ` · 已跳过 ${plan.saved_text} 未变动模型`) : "";
        $("#updSizeChip").textContent = en
          ? `Delta ${plan.total_download_text}${saved}`
          : `本次仅需下载 ${plan.total_download_text}${saved}`;
      } else {
        $("#updSizeChip").textContent = en ? `Source: ${plan.source_name}` : `更新源：${plan.source_name}`;
      }
      const notes = (en && plan.changelog_en?.length) ? plan.changelog_en : (plan.changelog_zh || []);
      if (notes.length) {
        $("#updNotesHdr").textContent = en
          ? `What's New in v${plan.target_version} (${plan.release_date || ""})`
          : `v${plan.target_version} 更新亮点（${plan.release_date || ""}）`;
        $("#updNotesList").innerHTML = notes.map(n => `<li>${escHtml(n)}</li>`).join("");
        notesBox.classList.remove("hidden");
      }
    }

    if (st === "checking") {
      banner.textContent = en
        ? "Checking updates.yyh-ai.com & verifying RFC 8032 Ed25519 signature..."
        : "正在连接 updates.yyh-ai.com 并校验 RFC 8032 Ed25519 离线签名...";
    } else if (st === "up_to_date") {
      banner.classList.add("ok");
      banner.textContent = en
        ? `✅ You are on the latest version (v${u.current_version || state.version}). Signature verified via ${plan?.source_name || "CDN"}.`
        : `✅ 当前已是最新版本（v${u.current_version || state.version}），清单已通过 Ed25519 签名验证（源：${plan?.source_name || "官网节点"}）。`;
    } else if (st === "available" && plan) {
      if (plan.requires_full_package) {
        banner.classList.add("warn");
        banner.textContent = en
          ? `⬆ v${plan.target_version} requires base runtime v${plan.min_base_version}. Please download the full portable archive.`
          : `⬆ 发现重大版本 v${plan.target_version}（需要新版底层运行库 v${plan.min_base_version}），请点击「官网下载页」获取新版完整包。`;
      } else if (u.is_dev_workspace) {
        banner.classList.add("warn");
        banner.textContent = en
          ? `⬆ v${plan.target_version} available (Delta ${plan.total_download_text}). Dev workspace overwrite protection is active.`
          : `⬆ 发现新版本 v${plan.target_version}（增量 ${plan.total_download_text}），当前为本地开发目录已启用防误覆盖保护。`;
      } else {
        banner.classList.add("ok");
        banner.textContent = en
          ? `⬆ New version v${plan.target_version} ready! Delta download is only ${plan.total_download_text} (ROMs, replays, settings & Mods are untouched).`
          : `⬆ 发现新版本 v${plan.target_version}！增量补丁仅 ${plan.total_download_text}（绝不触碰您的 ROM、回放、设置与本地 Mod）。`;
        btnInstall.textContent = en
          ? `⬇ Update Now (${plan.total_download_text})`
          : `⬇ 立即增量更新（${plan.total_download_text}）`;
        btnInstall.classList.remove("hidden");
      }
    } else if (st === "downloading" || st === "applying") {
      progWrap.classList.remove("hidden");
      const p = u.progress || {};
      const tot = Math.max(1, Number(p.total_bytes || 1));
      const done = Math.min(tot, Number(p.done_bytes || 0));
      const pct = Math.round((done / tot) * 100);
      $("#updProgFill").style.width = `${pct}%`;
      $("#updProgPct").textContent = `${pct}%`;
      const spd = p.speed_bps > 1024 ? ` · ${(p.speed_bps / 1048576).toFixed(1)} MB/s` : "";
      $("#updProgText").textContent = st === "applying"
        ? (en ? `Verifying SHA-256 & applying atomically...` : `正在校验 SHA-256 并原子替换文件...`)
        : `${p.file_label || "core_patch.zip"}${spd}`;
      banner.textContent = en
        ? `Downloading from ${p.source_name || "CDN"} with resumable Range + SHA-256 verification...`
        : `正在从 ${p.source_name || "updates.yyh-ai.com"} 高速拉取（支持断点续传与全文件校验）...`;
      if (st === "downloading") btnCancel.classList.remove("hidden");
    } else if (st === "applied") {
      banner.classList.add("ok");
      const n = u.result?.updated_files || 0;
      banner.textContent = en
        ? `✅ Updated ${n} files to v${u.result?.version || plan?.target_version}! Click Restart to launch the new version.`
        : `✅ 已安全更新 ${n} 个文件至 v${u.result?.version || plan?.target_version}！点击「立即重启生效」即可完成升级。`;
      btnRestart.classList.remove("hidden");
    } else if (st === "cancelled") {
      banner.classList.add("warn");
      banner.textContent = en ? "Download cancelled (partial progress is safely cached)." : "已取消下载（已下进度已安全保留，可随时续传）。";
      if (plan?.is_newer && !plan.requires_full_package && !u.is_dev_workspace) btnInstall.classList.remove("hidden");
    } else if (st === "error") {
      banner.classList.add("err");
      banner.textContent = `⚠ ${u.error || (en ? "Update check failed" : "更新检查失败")}`;
    } else {
      banner.textContent = en
        ? "Click Check Now to verify latest Ed25519-signed release from updates.yyh-ai.com (GitHub fallback)."
        : "点击下方「重新检查」连接 updates.yyh-ai.com（自动容灾 GitHub Releases）。";
    }
  }

  async function openUpdateModal(autoCheckIfIdle) {
    if (state.activeTab.startsWith("studio:")) {
      state.prevStudioBeforeUpdateModal = state.activeTab.split(":")[1];
      await desktop?.hideStudios?.();
    } else {
      state.prevStudioBeforeUpdateModal = null;
    }
    state.updateModalOpen = true;
    $("#updateModal").classList.remove("hidden");
    const res = await apiGet("/api/v1/update/status");
    if (res.ok) state.update = res.update;
    renderUpdateModal();
    const st = state.update?.status || "idle";
    const lastChecked = Number(state.update?.last_checked_ts || state.update?.settings?.last_check_ts || 0);
    const staleOver1Min = ((Date.now() / 1000) - lastChecked) >= 60;
    const canAutoCheck = st !== "checking" && st !== "downloading" && st !== "applying" && st !== "applied";
    if (canAutoCheck && (staleOver1Min || (autoCheckIfIdle && (!state.update || st === "idle" || st === "error")))) {
      triggerUpdateCheck();
    }
    if (state.updatePoller) clearInterval(state.updatePoller);
    state.updatePoller = setInterval(async () => {
      if (!state.updateModalOpen) return;
      const st = state.update?.status;
      if (st === "downloading" || st === "applying" || st === "checking") {
        const r = await apiGet("/api/v1/update/status");
        if (r.ok) {
          state.update = r.update;
          renderUpdateModal();
        }
      }
    }, 450);
  }

  async function closeUpdateModal() {
    state.updateModalOpen = false;
    $("#updateModal").classList.add("hidden");
    if (state.updatePoller) {
      clearInterval(state.updatePoller);
      state.updatePoller = null;
    }
    if (state.prevStudioBeforeUpdateModal && state.activeTab === `studio:${state.prevStudioBeforeUpdateModal}`) {
      await desktop?.openStudio?.(state.prevStudioBeforeUpdateModal, getWorkspaceRect());
    }
    state.prevStudioBeforeUpdateModal = null;
  }

  async function triggerUpdateCheck() {
    if (!state.update) state.update = {};
    state.update.status = "checking";
    renderUpdateModal();
    const res = await apiPost("/api/v1/update/check", {});
    if (res.update) state.update = res.update;
    if (state.update?.plan) {
      renderUpdateBadge({
        enabled: true,
        has_update: Boolean(state.update.plan.is_newer),
        target_version: state.update.plan.target_version,
      });
    }
    renderUpdateModal();
  }

  async function triggerUpdateInstall() {
    playSfx("confirm");
    const res = await apiPost("/api/v1/update/start", {});
    if (res.ok) {
      state.update = res.update;
      renderUpdateModal();
    } else {
      toast(`⚠ ${res.error || "无法启动更新"}`);
    }
  }

  // ---- 15. Bootstrap --------------------------------------------------------
  async function boot() {
    try {
      let cliDefaultLang = "";
      if (desktop?.getApiConfig) {
        const cfg = await desktop.getApiConfig();
        API_BASE = cfg.baseUrl;
        API_TOKEN = cfg.token || "";
        cliDefaultLang = cfg.defaultLang || "";
      } else {
        const qs = new URLSearchParams(location.search);
        API_BASE = qs.get("api") || "http://127.0.0.1:19930";
        API_TOKEN = qs.get("token") || "";
      }

      $("#tbLogo").src = assetUrl("/assets/app_icon.png");

      const data = await apiGet("/api/v1/bootstrap");
      if (!data.ok) throw new Error(data.error || "Bootstrap failed");

      state.version = data.version;
      state.assetRev = data.asset_rev || 1;
      state.settings = data.settings;
      state.lang = cliDefaultLang || data.settings.lang || "zh";
      state.update = data.update || null;
      state.rom = data.rom;
      state.aiReady = Boolean(data.ai_ready);
      state.aiError = data.ai_error || "";
      state.missingDeps = data.missing_deps || [];
      state.battle = data.battle || state.battle;
      state.gamepads = data.gamepads || {};
      state.kbCollisions = data.kb_collisions || [];
      state.fighters = data.fighters || [];
      state.fighterMap = Object.fromEntries(state.fighters.map(f => [f.id, f]));
      state.stages = data.stages || [];
      state.mods = data.mods || state.mods;
      state.catalog = data.catalog;
      state.helpSections = data.help_sections || [];
      state.studios = data.studios || state.studios;
      state.dirs = data.dirs || {};

      $("#pillVersion").textContent = `v${state.version}`;
      if (state.update?.plan) {
        renderUpdateBadge({
          enabled: Boolean(state.update.enabled),
          has_update: Boolean(state.update.plan.is_newer),
          target_version: state.update.plan.target_version,
        });
      }
      wireEvents();
      wireOnlineEvents();
      applyLang();
      renderStudioDots();
      renderControlsView();
      startStatusPoller();
    } catch (err) {
      $("#statusOrb").className = "status-orb error";
      $("#statusMain").textContent = `连接本地 Python 引擎失败: ${err.message}`;
      console.error(err);
    }
  }

  boot();
})();
