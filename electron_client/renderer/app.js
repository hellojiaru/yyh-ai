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
    version: "3.3.0",
    lang: "zh",
    sfx: true,
    activeTab: "battle",        // "battle" | "mods" | "controls" | "replays" | "settings" | "studio:character" | "studio:hd" | "studio:stage"
    lastStudioOpened: null,     // tracks if we just left a studio to auto-refresh mods!
    activeModTab: "hd",
    activeCharSlot: null,
    charModalContext: "battle", // "battle" | "room"
    roomCharSeat: null,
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
    shortcut: null,
  };

  const SHORTCUT_PROMPT_KEY = "yyh_shortcut_prompt_v1";

  const STUDIO_META = {
    character: { zh: "角色工坊", en: "Character Studio", dot: "#dotStudioChar" },
    hd:        { zh: "高清工坊", en: "HD Pack Studio",   dot: "#dotStudioHd" },
    stage:     { zh: "地图工坊", en: "Stage Studio",     dot: "#dotStudioStage" },
  };

  const I18N_MOD = window.YYH_I18N || {
    DICT: { zh: {}, en: {} },
    t: (_l, k) => k,
    applyDom: () => {},
    translateRemoteError: (_l, s) => s,
    buildStudioQuickPrompt: () => "",
  };
  const I18N = I18N_MOD.DICT;
  function t(key, vars) { return I18N_MOD.t(state.lang, key, vars); }
  function trErr(raw) { return I18N_MOD.translateRemoteError(state.lang, raw); }
  function studioName(key) {
    const meta = STUDIO_META[key];
    return meta ? (state.lang === "en" ? meta.en : meta.zh) : String(key || "");
  }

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
          <button class="portrait-btn" data-pick-slot="${slot}" ${compactPortrait ? 'style="width:108px;height:108px;"' : ""} title="${escHtml(t("pickPortraitTitle"))}">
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
              <button class="btn-dice" data-roll-slot="${slot}" title="${escHtml(t("rollFighterTitle"))}">${t("rollBtn")}</button>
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
        <button class="portrait-btn" data-pick-slot="${slot}" title="${escHtml(t("changeFighterTitle"))}">
          ${buildPortraitHTML(f)}
        </button>
        <div class="smc-body">
          <div class="smc-head">
            <div class="smc-head-left">
              <span class="seat-badge">${state.lang === "en" ? meta.en : meta.zh}</span>
              <span class="ingame-badge ${badgeCls}">${badgeTxt}</span>
              <span class="smc-name">${fName(f)}</span>
            </div>
            <button class="btn-dice" data-roll-slot="${slot}" title="${escHtml(t("rollFighterShortTitle"))}">🎲</button>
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
    const hasV28 = curMode === "1v1" && ["0", "3"].some(sl => {
      const b = String(state.settings.roster_by_mode["1v1"][sl].brain);
      return b.startsWith("v35_") || b.startsWith("v22_");
    });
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
        main.textContent = t("dockAiErr", { err: state.aiError });
      } else if (!state.rom) {
        orb.className = "status-orb warming";
        main.textContent = t("dockNoRom");
      } else if (!state.aiReady) {
        orb.className = "status-orb warming";
        main.textContent = t("dockWarming");
      } else {
        orb.className = "status-orb ready";
        main.textContent = state.battle.state === "error" && state.battle.text
          ? trErr(state.battle.text)
          : t("dockReady");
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
      const ren = state.settings.hd_renderer ? "HD-2D" : t("renVanillaShort");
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

  // ---- 7. Arcade Character Select Modal (Battle Lobby + Online Custom Rooms) --
  function getRoomPickerFighters() {
    const d = onlineState.data || {};
    const curRoom = d.room;
    const myPid = d.player?.player_id || "";
    const isHost = Boolean(curRoom && myPid && curRoom.host_id === myPid);
    const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
    const pool = curRoom?.host_mod_pool || [];
    const poolCharById = {};
    const poolCharBySha = {};
    for (const m of pool) {
      if (m && m.type === "char") {
        poolCharById[m.id] = m;
        if (m.sha256) poolCharBySha[String(m.sha256).toLowerCase()] = m;
      }
    }
    const isLegacy = isLegacyRoomServer(curRoom);
    const base = state.fighters.filter(f => (isLegacy ? f.kind === "vanilla" : (f.kind === "random" || f.kind === "vanilla")));
    if (isLegacy) return base;
    if (isHost) {
      const catById = {};
      for (const c of (d.host_mod_catalog || [])) {
        if (c && c.type === "char") catById[c.id] = c;
      }
      const hostMods = state.fighters
        .filter(f => f.kind === "char_mod" || f.kind === "skill_mod")
        .map(f => {
          const mid = f.id.startsWith("mod:") ? f.id.slice(4) : f.id;
          const cat = catById[mid];
          const inPool = Boolean(poolCharById[mid]);
          return {
            ...f,
            _roomSizeBytes: cat?.size_bytes || 0,
            _roomTag: inPool ? t("cmRoomInPool") : t("cmRoomAutoMount"),
            _roomReady: true,
          };
        });
      return [...base, ...hostMods];
    }
    // Guest: show vanilla + ONLY character mods curated in Host's room pool (zero clutter, zero full-library dump!)
    const localCharById = {};
    for (const f of state.fighters) {
      if (f.kind === "char_mod" || f.kind === "skill_mod") {
        localCharById[f.id.startsWith("mod:") ? f.id.slice(4) : f.id] = f;
      }
    }
    const guestMods = pool
      .filter(m => m && m.type === "char")
      .map(m => {
        const sha = String(m.sha256 || "").toLowerCase();
        const ready = Boolean(sha && localShas.has(sha));
        const localF = localCharById[m.id];
        return {
          id: `mod:${m.id}`,
          kind: m.project_kind === "vanilla_mod" ? "skill_mod" : "char_mod",
          is_mod: true,
          zh: m.name || localF?.zh || m.id,
          en: m.name || localF?.en || m.id,
          portrait_url: (ready && localF?.portrait_url) ? localF.portrait_url : "",
          thumb_b64: m.thumb_b64 || "",
          pixelated: Boolean(localF?.pixelated),
          hp: localF?.hp || 85,
          sp: localF?.sp || 85,
          bio_zh: m.title || localF?.bio_zh || (m.author ? `作者: ${m.author}` : ""),
          bio_en: m.title || localF?.bio_en || (m.author ? `By ${m.author}` : ""),
          tags_zh: [m.project_kind === "vanilla_mod" ? "原版改招" : "原创角色", fmtBytes(m.size_bytes || 0)],
          tags_en: [m.project_kind === "vanilla_mod" ? "Skill Mod" : "Custom Fighter", fmtBytes(m.size_bytes || 0)],
          _roomSizeBytes: m.size_bytes || 0,
          _roomReady: ready,
          _roomTag: ready ? t("cmRoomReady") : `⬇ ${fmtBytes(m.size_bytes || 0)}`,
        };
      });
    return [...base, ...guestMods];
  }

  function openCharModal(slot) {
    state.charModalContext = "battle";
    state.roomCharSeat = null;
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

  function openRoomCharModal(seatIdx, seatLabel, seatColor, curSpec) {
    state.charModalContext = "room";
    state.activeCharSlot = null;
    state.roomCharSeat = seatIdx;
    const pill = $("#cmSeatPill");
    pill.textContent = seatLabel;
    pill.style.background = seatColor || "#38bdf8";
    $("#charModal").classList.remove("hidden");
    playSfx("confirm");
    renderCharGrid();
    const candidates = getRoomPickerFighters();
    const curF = candidates.find(x => x.id === String(curSpec || "20")) || candidates[0];
    updateCharPreview(curF);
  }

  function closeCharModal() {
    $("#charModal").classList.add("hidden");
    state.activeCharSlot = null;
    state.roomCharSeat = null;
    state.charModalContext = "battle";
  }

  function updateCharPreview(f) {
    if (!f) return;
    const img = $("#cmpImg");
    if (f.portrait_url) {
      img.src = assetUrl(f.portrait_url);
      img.style.opacity = "1";
      img.classList.toggle("pixelated", Boolean(f.pixelated));
    } else if (f.thumb_b64) {
      img.src = f.thumb_b64;
      img.style.opacity = "1";
      img.classList.remove("pixelated");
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
    $("#cmpChips").innerHTML = tags.map(tg => `<span class="m-tag">${escHtml(tg)}</span>`).join("");
  }

  function renderCharGrid() {
    const grid = $("#cmGrid");
    const isRoom = state.charModalContext === "room";
    let curId = "";
    let sourceList = state.fighters;
    if (isRoom) {
      sourceList = getRoomPickerFighters();
      const curRoom = onlineState.data?.room;
      const seatObj = (curRoom?.seats || []).find(s => Number(s.seat) === Number(state.roomCharSeat));
      curId = String(seatObj?.fighter_spec || "20");
    } else {
      curId = state.activeCharSlot !== null ? String(state.settings.roster_by_mode[state.settings.mode][String(state.activeCharSlot)].char_id) : "";
    }
    const list = sourceList.filter(f => {
      if (state.activeCharFilter === "vanilla") return f.kind === "vanilla" || f.kind === "random";
      if (state.activeCharFilter === "mod") return f.kind === "char_mod" || f.kind === "skill_mod";
      return true;
    });

    grid.innerHTML = list.map(f => {
      const badge = f.kind === "char_mod" ? `<span class="cm-cell-badge">★ MOD</span>`
        : (f.kind === "skill_mod" ? `<span class="cm-cell-badge skill">${t("cmBadgeSkill")}</span>` : "");
      const subBadge = (isRoom && f._roomTag)
        ? `<span class="cm-cell-sub ${f._roomReady ? "ready" : "need"}">${escHtml(f._roomTag)}</span>`
        : "";
      let media = "";
      if (f.portrait_url) {
        media = `<img class="cm-cell-img ${f.pixelated ? "pixelated" : ""}" src="${assetUrl(f.portrait_url)}" alt="${escHtml(fName(f))}" />`;
      } else if (f.thumb_b64) {
        media = `<img class="cm-cell-img" src="${f.thumb_b64}" alt="${escHtml(fName(f))}" />`;
      } else {
        media = `<div class="cm-cell-img portrait-random"><div class="q-mark" style="font-size:44px;">?</div><span>${f.id === "random" ? "RANDOM" : escHtml(fName(f).slice(0, 2))}</span></div>`;
      }
      return `
        <button class="cm-cell ${f.id === curId ? "selected" : ""}" data-fid="${escHtml(f.id)}">
          ${badge}
          ${media}
          ${subBadge}
          <div class="cm-cell-name">${escHtml(fName(f))}</div>
        </button>`;
    }).join("");

    const byId = Object.fromEntries(list.map(x => [x.id, x]));
    grid.querySelectorAll(".cm-cell").forEach(cell => {
      const f = byId[cell.dataset.fid] || getFighter(cell.dataset.fid);
      cell.addEventListener("mouseenter", () => { updateCharPreview(f); playSfx("tick"); });
      cell.addEventListener("click", async () => {
        if (state.charModalContext === "room") {
          const seatIdx = state.roomCharSeat;
          const curRoom = onlineState.data?.room;
          const myPid = onlineState.data?.player?.player_id;
          const seatObj = (curRoom?.seats || []).find(s => Number(s.seat) === Number(seatIdx));
          playSfx("confirm");
          closeCharModal();
          if (seatObj && normalizeRoomSeat(seatObj).kind === "human" && seatObj.player_id === myPid) {
            const payload = { fighter_spec: f.id };
            if (!f.is_mod && f.id !== "random") payload.fighter_id = fighterToRomIdx(f);
            await updateOnlineRoom(payload);
          } else if (seatObj) {
            await updateOnlineRoom({ seat_op: { seat: seatIdx, action: "set_fighter", fighter_spec: f.id } });
          }
        } else if (state.activeCharSlot !== null) {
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
        if (!silent) toast(t("toastModsRefreshed"));
      }
    } catch (err) {
      if (!silent) toast(t("toastRefreshFail", { err: err.message }));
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
        $("#dlText").textContent = t("dlConnecting", { name: itemPayload.name || "Mod" });
        const metaEl = $("#dlMeta");
        if (metaEl) metaEl.textContent = mirrorUrls.length ? t("dlMultiMirror", { n: 1 + mirrorUrls.length }) : "";
        $("#dlFill").style.width = "0%";
      }
      toast(t("toastDlStarted", { name: itemPayload.name || "Mod" }));
    } else {
      toast(`⚠ ${trErr(res.error)}`, 4500);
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
    if (!silent) toast(t("toastSubFetching"));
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
          toast(t("toastSubFetched", { n: totalItems }));
        }
      } else if (!silent) {
        toast(`⚠ ${trErr(res.error) || t("networkError")}`);
      }
    } catch (err) {
      if (!silent) toast(t("toastSubFetchFail", { err: err.message }));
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
        btnFetch.textContent = state.subFetching ? t("subBtnFetching") : t("subBtnFetch");
      }

      const feedByUrl = new Map(state.subFeeds.map(f => [f.url, f]));
      if (state.activeSubFilter !== "all" && !subs.some(s => s.url === state.activeSubFilter)) {
        state.activeSubFilter = "all";
      }

      // Layer 1: Compact Subscription Sources Strip (NOT mixed into Mod grid!)
      const lbl = $("#subsSourcesLbl");
      if (lbl) lbl.textContent = t("subSourcesLbl", { n: subs.length });
      const srcBox = $("#subsSourcesList");
      if (!subs.length) {
        srcBox.innerHTML = `<span class="subs-empty-hint">${escHtml(t("subSourcesEmpty"))}</span>`;
      } else {
        let chipsHtml = "";
        if (subs.length > 1) {
          chipsHtml += `
            <div class="sub-chip ${state.activeSubFilter === "all" ? "active" : ""}">
              <button type="button" class="sub-chip-btn" data-sub-filter="all">
                <span>${escHtml(t("subAllSources"))}</span>
                <span class="sub-chip-cnt">${totalSubItems}</span>
              </button>
            </div>`;
        }
        chipsHtml += subs.map(s => {
          const f = feedByUrl.get(s.url);
          const dotCls = state.subFetching ? "loading" : (f ? (f.ok ? "ok" : "err") : "");
          const cntTxt = f && f.ok ? `${(f.items || []).length}` : (f && !f.ok ? "!" : "—");
          const active = state.activeSubFilter === s.url;
          const titleTip = `${s.url}${f && !f.ok ? `\n${t("subFetchFailedTip", { err: trErr(f.error) })}` : ""}`;
          return `
            <div class="sub-chip ${active ? "active" : ""}" title="${escHtml(titleTip)}">
              <button type="button" class="sub-chip-btn" data-sub-filter="${encodeURIComponent(s.url)}">
                <span class="sub-dot ${dotCls}"></span>
                <span class="sub-chip-name">${escHtml(s.name || s.url)}</span>
                <span class="sub-chip-cnt">${cntTxt}</span>
              </button>
              <button type="button" class="sub-chip-icon" data-open-sub="${encodeURIComponent(s.url)}" title="${escHtml(t("subOpenSourceTitle"))}">↗</button>
              <button type="button" class="sub-chip-icon rm" data-rm-sub="${encodeURIComponent(s.url)}" title="${escHtml(t("subRemoveSourceTitle"))}">✕</button>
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
              toast(t("toastSubRemoved"));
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
          `<div class="subs-error-item">${escHtml(t("subErrItem", { name: f.name || f.url, err: trErr(f.error) || t("networkError") }))}</div>`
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
        feedTitleEl.innerHTML = `${escHtml(t("subFeedTitle"))} <span class="m-tag">${escHtml(t("subFeedCountTag", { n: modCards.length }))}</span>${filterName ? `<span style="font-size:11.5px;color:var(--text-sub);font-weight:600;">${escHtml(filterName)}</span>` : ""}`;
      }
      if (feedMetaEl) {
        if (state.subFetching) feedMetaEl.textContent = t("subFeedSyncing");
        else if (state.subLastFetchText) feedMetaEl.textContent = t("subFeedUpdated", { time: state.subLastFetchText });
        else feedMetaEl.textContent = subs.length ? t("subFeedAutoOnEnter") : t("subFeedAutoOnAdd");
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
          if (dlMirrors.length > 0) tags.push({ text: t("subMirrorsTag", { n: 1 + dlMirrors.length }), cls: "mirror" });
          if (it.version && it.version !== "1.0") tags.push({ text: `v${it.version}`, cls: "" });
          if (sizeTxt) tags.push({ text: sizeTxt, cls: "" });
          if (it.author) tags.push({ text: `by ${it.author}`, cls: "" });
          if (!sizeTxt && dlFile) tags.push({ text: dlFile, cls: "" });
          let actionHtml = "";
          if (dlUrl) {
            if (match.installed && match.hasUpdate) {
              actionHtml = `<button class="btn-secondary" data-dl-idx="${idx}" title="${escHtml(dlFile || it.name || 'Mod')}">${t("subBtnUpdate")}</button>`;
            } else if (match.installed) {
              actionHtml = `
                <button type="button" class="btn-installed-pill" data-goto-mod-tab="${match.tab}" title="${escHtml(t("subBtnInstalledTitle"))}">${t("subBtnInstalled")}</button>
                <button type="button" class="btn-reinstall-mini" data-dl-idx="${idx}" title="${escHtml(t("subBtnReinstallTitle", { name: dlFile || it.name || 'Mod' }))}">${t("subBtnReinstall")}</button>`;
            } else {
              actionHtml = `<button class="btn-secondary" data-dl-idx="${idx}" title="${escHtml(dlFile || it.name || 'Mod')}">${t("subBtnInstall")}</button>`;
            }
          }
          return `
            <div class="mod-item ${match.installed ? "enabled" : ""}">
              <div class="mod-thumb">${thumbHtml}</div>
              <div class="mod-info">
                <div class="mod-name">
                  <span>${escHtml(it.name || "Untitled Mod")}</span>
                  ${it.page_url ? `<button type="button" class="mod-link-btn" data-open-mod="${encodeURIComponent(it.page_url)}" title="${escHtml(t("subBtnDetailsTitle"))}">${t("subBtnDetails")}</button>` : ""}
                  ${dlUrl ? `<button type="button" class="mod-link-btn dl" data-browser-dl="${encodeURIComponent(dlUrl)}" title="${escHtml(t("subBtnBrowserDlTitle"))}">${t("subBtnBrowserDl")}</button>` : ""}
                </div>
                <div class="mod-desc">${escHtml(it.summary || (dlFile ? `${dlFile} · ${feed.name}` : feed.name))}</div>
                <div class="mod-tags">
                  ${tags.map(tg => `<span class="m-tag ${tg.cls}">${escHtml(tg.text)}</span>`).join("")}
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
            toast(t("toastSubBrowserDl"), 5000);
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
              toast(t("toastSubNoUrl"));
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
        container.innerHTML = `<div class="mod-item" style="grid-column:1/-1;"><div class="mod-info"><div class="mod-name">${escHtml(t("subEmptyLoadingTitle"))}</div><div class="mod-desc">${escHtml(t("subEmptyLoadingDesc"))}</div></div></div>`;
      } else if (!subs.length) {
        container.innerHTML = `<div class="mod-item" style="grid-column:1/-1;"><div class="mod-info"><div class="mod-name">${escHtml(t("subEmptyNoSubTitle"))}</div><div class="mod-desc">${escHtml(t("subEmptyNoSubDesc"))}</div></div></div>`;
      } else {
        container.innerHTML = `<div class="mod-item" style="grid-column:1/-1;"><div class="mod-info"><div class="mod-name">${escHtml(t("subEmptyNoItemsTitle"))}</div><div class="mod-desc">${escHtml(t("subEmptyNoItemsDesc"))}</div></div></div>`;
      }
      return;
    }

    if (state.activeModTab === "hd") {
      container.innerHTML = hd.map((p, idx) => {
        const tags = [];
        if (p.stages_cnt) tags.push(t("modTagStages", { n: p.stages_cnt }));
        if (p.portraits_cnt) tags.push(t("modTagPortraits", { n: p.portraits_cnt }));
        if (p.l4_fighters_cnt) tags.push(t("modTagL4", { n: p.l4_fighters_cnt }));
        if (p.custom_fighters_cnt) tags.push(t("modTagCustomL4", { n: p.custom_fighters_cnt }));
        tags.push(`${p.size_mb} MB`);
        return `
          <div class="mod-item ${p.enabled ? "enabled" : ""}">
            <div class="mod-thumb"><img src="${assetUrl(p.thumb_url)}" alt="${escHtml(state.lang === "en" ? (p.name_en || p.name) : p.name)}" /></div>
            <div class="mod-info">
              <div class="mod-name">${escHtml(state.lang === "en" ? (p.name_en || p.name) : p.name)}</div>
              <div class="mod-desc">${escHtml(state.lang === "en" ? (p.description_en || p.description || p.author) : (p.description || p.author))}</div>
              <div class="mod-tags">${tags.map(tg => `<span class="m-tag">${escHtml(tg)}</span>`).join("")}</div>
            </div>
            <div class="mod-actions">
              <input type="checkbox" class="ios-sw" data-hd-toggle="${p.id}" ${p.enabled ? "checked" : ""} />
              <div class="prio-btns">
                <button class="prio-btn" data-hd-move="${idx}:-1" title="${escHtml(t("modPrioUpTitle"))}">▲</button>
                <button class="prio-btn" data-hd-move="${idx}:1" title="${escHtml(t("modPrioDownTitle"))}">▼</button>
                <button class="btn-danger-sm" data-rm-kind="hd_pack" data-rm-id="${p.id}" title="${escHtml(t("modDeleteTitle"))}">✕</button>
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
          <div class="mod-thumb"><img src="${assetUrl(m.portrait_url)}" alt="${escHtml(m.name)}" /></div>
          <div class="mod-info">
            <div class="mod-name">${escHtml(m.name)}</div>
            <div class="mod-desc">${escHtml(m.title || "")} · ${escHtml(t("modAuthor", { author: m.author || "Community" }))}</div>
            <div class="mod-tags">
              <span class="m-tag">${escHtml(m.project_kind === "vanilla_mod" ? t("modKindSkill") : t("modKindChar"))}</span>
              <span class="m-tag">${escHtml(t("modFrames", { n: m.n_frames || 0 }))}</span>
              <span class="m-tag">${m.size_kb} KB</span>
            </div>
          </div>
          <div class="mod-actions">
            <input type="checkbox" class="ios-sw" data-cm-toggle="${m.id}" ${m.enabled ? "checked" : ""} />
            <button class="btn-danger-sm" data-rm-kind="char_mod" data-rm-id="${m.id}">${t("modRemoveBtn")}</button>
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
          <div class="mod-thumb"><img src="${assetUrl(m.thumb_url)}" alt="${escHtml(state.lang === "en" ? (m.name_en || m.name) : m.name)}" /></div>
          <div class="mod-info">
            <div class="mod-name">${escHtml(state.lang === "en" ? (m.name_en || m.name) : m.name)}</div>
            <div class="mod-desc">${escHtml(state.lang === "en" ? (m.description_en || m.description) : m.description)}</div>
            <div class="mod-tags">
              <span class="m-tag">${escHtml(t("modWeather", { w: m.weather_type || "none" }))}</span>
              ${m.has_bgm ? `<span class="m-tag">${escHtml(t("modCustomBgm"))}</span>` : ""}
              <span class="m-tag">${(m.size_kb / 1024).toFixed(1)} MB</span>
            </div>
          </div>
          <div class="mod-actions">
            <input type="checkbox" class="ios-sw" data-sm-toggle="${m.id}" ${m.enabled ? "checked" : ""} />
            <button class="btn-danger-sm" data-rm-kind="stage_mod" data-rm-id="${m.id}">${t("modRemoveBtn")}</button>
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
        if (!confirm(t("modConfirmRemove", { id: btn.dataset.rmId }))) return;
        const res = await apiPost("/api/v1/mods/remove", { kind: btn.dataset.rmKind, id: btn.dataset.rmId });
        if (res.ok) {
          toast(t("toastModRemoved"));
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
    $("#padCountTag").textContent = t("ctrlDevCount", { total: 2 + onlinePads.length, pads: onlinePads.length });

    const banner = $("#kbCollisionBanner");
    if (state.kbCollisions?.length) {
      banner.classList.remove("hidden");
      const sep = state.lang === "en" ? ", " : "、";
      banner.innerHTML = `<span>${escHtml(t("ctrlCollision", { list: state.kbCollisions.map(c => `${c[0]} (${c[1]})`).join(sep) }))}</span>`;
    } else {
      banner.classList.add("hidden");
    }

    const devRows = [
      { name: t("ctrlKb1Name"), sub: t("ctrlKb1Sub"), online: true },
      { name: t("ctrlKb2Name"), sub: t("ctrlKb2Sub"), online: true },
    ];
    for (let i = 0; i < 4; i++) {
      const p = state.gamepads[String(i)];
      devRows.push({
        name: `${t("ctrlPadSlot", { idx: i + 1 })}${p?.connected ? ` · ${p.name}` : ""}`,
        sub: p?.connected ? t("ctrlPadConnected", { kind: p.kind || "XInput" }) : t("ctrlPadStandbySub"),
        online: Boolean(p?.connected),
      });
    }
    $("#deviceList").innerHTML = devRows.map(d => `
      <div class="dev-row ${d.online ? "online" : ""}">
        <div><div class="dev-name">${escHtml(d.name)}</div><div class="dev-sub">${escHtml(d.sub)}</div></div>
        <span class="${d.online ? "tag-green" : "m-tag"}">${d.online ? t("ctrlStatusOnline") : t("ctrlStatusStandby")}</span>
      </div>
    `).join("");

    const tTarget = state.activeMapperTarget;
    $$(".pad-key").forEach(btn => {
      const act = btn.dataset.act;
      btn.classList.toggle("listening", state.listeningAct === act);
      const valEl = btn.querySelector(".pk-val");
      if (state.listeningAct === act) {
        valEl.textContent = tTarget === "pad" ? t("ctrlPressPad") : t("ctrlPressKey");
      } else if (tTarget === "kb1") {
        valEl.textContent = formatKbDisplay(state.settings.custom_kb[act]);
        btn.title = state.settings.custom_kb[act] || "";
      } else if (tTarget === "kb2") {
        valEl.textContent = formatKbDisplay(state.settings.custom_kb2[act]);
        btn.title = state.settings.custom_kb2[act] || "";
      } else {
        valEl.textContent = formatPadTokensShort(state.settings.custom_pad[act]);
        btn.title = formatPadTokensTooltip(state.settings.custom_pad[act]);
      }
    });
  }

  // Cross-platform Web Gamepad API poller (provides native macOS / Linux controller binding & seat claiming
  // while preserving Windows XInput/DirectInput backend priority on win32).
  function pollWebGamepads() {
    const out = {};
    const raw = (typeof navigator !== "undefined" && navigator.getGamepads) ? navigator.getGamepads() : [];
    let slot = 0;
    for (let i = 0; i < raw.length && slot < 4; i++) {
      const gp = raw[i];
      if (!gp || !gp.connected) continue;
      const prefix = `X${slot + 1}`;
      const pressed = [];
      const btn = (idx) => Boolean(gp.buttons?.[idx] && (gp.buttons[idx].pressed || gp.buttons[idx].value > 0.5));
      if (btn(0))  pressed.push(`${prefix} A`);
      if (btn(1))  pressed.push(`${prefix} B`);
      if (btn(2))  pressed.push(`${prefix} X`);
      if (btn(3))  pressed.push(`${prefix} Y`);
      if (btn(4))  pressed.push(`${prefix} LeftShoulder`);
      if (btn(5))  pressed.push(`${prefix} RightShoulder`);
      if (btn(6))  pressed.push(`${prefix} LeftTrigger`);
      if (btn(7))  pressed.push(`${prefix} RightTrigger`);
      if (btn(8))  pressed.push(`${prefix} Back`);
      if (btn(9))  pressed.push(`${prefix} Start`);
      if (btn(10)) pressed.push(`${prefix} LeftThumb`);
      if (btn(11)) pressed.push(`${prefix} RightThumb`);
      if (btn(12)) pressed.push(`${prefix} DpadUp`);
      if (btn(13)) pressed.push(`${prefix} DpadDown`);
      if (btn(14)) pressed.push(`${prefix} DpadLeft`);
      if (btn(15)) pressed.push(`${prefix} DpadRight`);
      const ax = gp.axes || [];
      if (ax.length >= 2) {
        if (ax[1] < -0.45) pressed.push(`${prefix} LStickUp`);
        if (ax[1] >  0.45) pressed.push(`${prefix} LStickDown`);
        if (ax[0] < -0.45) pressed.push(`${prefix} LStickLeft`);
        if (ax[0] >  0.45) pressed.push(`${prefix} LStickRight`);
      }
      if (ax.length >= 4) {
        if (ax[3] < -0.45) pressed.push(`${prefix} RStickUp`);
        if (ax[3] >  0.45) pressed.push(`${prefix} RStickDown`);
        if (ax[2] < -0.45) pressed.push(`${prefix} RStickLeft`);
        if (ax[2] >  0.45) pressed.push(`${prefix} RStickRight`);
      }
      const cleanName = String(gp.id || `Controller #${slot + 1}`).replace(/\s*\(STANDARD GAMEPAD.*?\)/i, "").trim().slice(0, 40);
      out[String(slot)] = {
        connected: true,
        kind: "webgamepad",
        name: cleanName || `Controller #${slot + 1}`,
        pressed,
      };
      slot++;
    }
    return out;
  }

  function mergeGamepadsWithWebApi(backendPads) {
    const merged = {};
    const webPads = pollWebGamepads();
    for (let i = 0; i < 4; i++) {
      const k = String(i);
      const bp = backendPads?.[k];
      if (bp && bp.connected) {
        merged[k] = bp;
      } else if (webPads[k] && webPads[k].connected) {
        merged[k] = webPads[k];
      } else {
        merged[k] = bp || { connected: false, kind: "", name: "", pressed: [] };
      }
    }
    return merged;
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
        const pads = mergeGamepadsWithWebApi(res.gamepads || {});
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
          const liveNote = state.battle?.running ? t("ctrlLiveSyncNote") : "";
          $("#rebindHint").textContent = t("ctrlSavedPad", { lbl, note: liveNote });
          toast(t("toastPadBound", { act, lbl, note: liveNote }));
          renderControlsView();
        }
      } catch (_) {}
    }, 90);
  }

  // ---- 10. Replays Library --------------------------------------------------
  async function loadReplays() {
    try {
      const res = await apiGet(`/api/v1/replays?limit=100&lang=${encodeURIComponent(state.lang)}`);
      if (res.ok) {
        state.replays = res.replays || [];
        renderReplaysView();
      }
    } catch (err) {
      toast(t("toastReplaysLoadFail", { err: err.message }));
    }
  }

  function renderReplaysView() {
    const all = state.replays || [];
    $("#rfAllBtn").textContent = t("repFltAllCnt", { n: all.length });
    const list = state.replayFilter === "star" ? all.filter(r => r.starred) : all;
    const container = $("#replayList");

    if (!list.length) {
      container.innerHTML = `<div class="mod-item"><div class="mod-info"><div class="mod-name">${escHtml(t("repEmptyTitle"))}</div><div class="mod-desc">${escHtml(t("repEmptyDesc"))}</div></div></div>`;
      return;
    }

    container.innerHTML = list.map(r => {
      const durM = Math.floor(r.duration_s / 60);
      const durS = String(Math.floor(r.duration_s % 60)).padStart(2, "0");
      return `
        <div class="rep-row">
          <button class="star-btn ${r.starred ? "starred" : ""}" data-star-path="${encodeURIComponent(r.path)}" title="${escHtml(t("repStarTitle"))}">${r.starred ? "★" : "☆"}</button>
          <div class="rep-matchup">
            <img class="rep-ava ${r.p1_pixelated ? "pixelated" : ""}" src="${assetUrl(r.p1_portrait)}" alt="" />
            <span class="rep-vs">VS</span>
            <img class="rep-ava ${r.p2_pixelated ? "pixelated" : ""}" src="${assetUrl(r.p2_portrait)}" alt="" />
            <div style="min-width:0;">
              <div class="rep-names" title="${escHtml(r.matchup)}">${escHtml(r.matchup)}</div>
              <div class="rep-meta">${escHtml(r.mode_label)} ${r.ai_badge ? `· <span class="ai-chip-inline">${escHtml(r.ai_badge)}</span>` : ""}</div>
            </div>
          </div>
          <div>
            <div class="rep-names" style="font-size:12.5px;">${escHtml(r.stage_name)}</div>
            <div class="rep-meta">${escHtml(t("repMetaLine", { dur: `${durM}:${durS}`, date: r.created_at, kb: r.size_kb }))}</div>
          </div>
          <div class="rep-res ${r.is_win ? "win" : "lose"}">${escHtml(r.result || t("repResultDone"))}</div>
          <div class="rep-actions">
            <button class="btn-secondary" data-watch-path="${encodeURIComponent(r.path)}">${t("repBtnWatch")}</button>
            <button class="btn-ghost" data-loc-path="${encodeURIComponent(r.path)}" title="${escHtml(t("repBtnLocateTitle"))}">📂</button>
            <button class="btn-danger-sm" data-del-path="${encodeURIComponent(r.path)}" title="${escHtml(t("repBtnDeleteTitle"))}">✕</button>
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
        if (res.ok) toast(t("toastReplayWatching"));
        else toast(`⚠ ${trErr(res.error)}`);
      });
    });
    container.querySelectorAll("[data-loc-path]").forEach(btn => {
      btn.addEventListener("click", () => desktop?.showItemInFolder(decodeURIComponent(btn.dataset.locPath)));
    });
    container.querySelectorAll("[data-del-path]").forEach(btn => {
      btn.addEventListener("click", async () => {
        if (!confirm(t("repConfirmDelete"))) return;
        const res = await apiPost("/api/v1/replays/delete", { path: decodeURIComponent(btn.dataset.delPath) });
        if (res.ok) { state.replays = res.replays; toast(t("toastReplayDeleted")); renderReplaysView(); }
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
        cap.textContent = t("setCapHdActive");
      } else {
        empty.classList.remove("hidden");
        lB.style.backgroundImage = "none";
        lA.style.backgroundImage = "none";
        $("#rpEmptyText").textContent = state.settings?.hd_renderer
          ? t("setEmptyNoStageHd")
          : t("setEmptyHdOff");
        cap.textContent = t("setCapCompliance");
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
    cap.textContent = k === "crt" ? t("setCapCrt") : t("setCapRaw");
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
        <span>${escHtml(t("setDepsBanner", { deps: state.missingDeps.join(" / ") }))}</span>
        ${state.missingDeps.includes("vc_redist_x64") ? `<button class="btn-secondary" id="btnInstallVc">${escHtml(t("setDepsInstallBtn"))}</button>` : ""}
      `;
      $("#btnInstallVc")?.addEventListener("click", async () => {
        toast(t("toastVcInstalling"));
        const r = await apiPost("/api/v1/deps/install_vc", {});
        state.missingDeps = r.missing_deps || [];
        toast(r.message || (r.ok ? t("toastVcDone") : t("toastVcFail")));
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
    if (isStudio) {
      $("#shortcutPrompt")?.classList.add("hidden");
    } else if (tabKey === "settings") {
      refreshShortcutState();
    }
    renderRomBanner();

    if (isStudio) {
      const studioKey = tabKey.split(":")[1];
      const meta = STUDIO_META[studioKey];
      $$(".view").forEach(v => v.classList.toggle("active", v.id === "view-studio-host"));
      const stLabel = studioName(studioKey);
      $("#slTitle").textContent = t("stLoadingNamed", { name: stLabel });
      $("#stTbName").textContent = stLabel;
      $("#stTbPort").textContent = t("stLoadingPort");

      if (desktop?.openStudio) {
        const bounds = getWorkspaceRect();
        const res = await desktop.openStudio(studioKey, bounds, state.lang);
        if (res?.ok) {
          state.studios[studioKey] = { running: true, port: res.port, url: res.url };
          state.lastStudioOpened = studioKey;
          $("#stTbPort").textContent = `127.0.0.1:${res.port}`;
          $("#stZoomLabel").textContent = `${Math.round((res.zoom || 1) * 100)}%`;
          renderStudioDots();
        } else {
          toast(t("toastStudioFail", { err: trErr(res?.error) || t("unknownError") }));
          switchTab("battle");
        }
      } else {
        // Fallback for non-Electron browser debugging
        const res = await apiPost("/api/v1/studios/ensure", { studio: studioKey });
        if (res.ok) {
          state.studios[studioKey] = { running: true, port: res.port, url: res.url };
          renderStudioDots();
          const targetUrl = res.url.includes("?") ? `${res.url}&lang=${state.lang}` : `${res.url}?lang=${state.lang}`;
          window.open(targetUrl, "_blank");
          toast(t("toastStudioOpenedExt", { name: stLabel, url: res.url }));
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
    fastSyncPoller: null,
    autoSyncSmallMods: (() => { try { return localStorage.getItem("yyh_room_autosync_small") === "1"; } catch { return false; } })(),
    autoSyncAttemptedShas: new Set(),
    modPoolOpen: false,
    modPoolTab: "all",
    modPoolSearch: "",
    modPoolDraft: new Set(),
    pwdJoinTarget: null,
    lastRoomArenaSig: "",
    lastRoomStageSig: "",
    lastRoomModeSig: "",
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
              btnGo.textContent = t("rkBtnMatching", { elapsed: formatQueueElapsed() });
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
          toast(t("toastOnlineConnected", { nick: res.player?.nickname || "" }));
        }
      } else if (!silent) {
        toast(t("toastOnlineConnFail", { err: trErr(res.error) }), 4000);
      }
    } catch (err) {
      if (!silent) toast(t("toastOnlineConnErr", { err: err.message }), 4000);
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
      b.textContent = t("onlineConnConnecting");
    } else if (d && d.server_online && d.logged_in) {
      b.classList.add("ok");
      b.textContent = t("onlineConnOk");
    } else if (d && d.server_online) {
      b.classList.add("connecting");
      b.textContent = t("onlineConnAuthing");
    } else {
      b.classList.add("err");
      b.textContent = t("onlineConnOffline");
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
    const amParticipates = am && (Number(am.local_seat ?? -1) >= 0 || Number(am.local_ai_mask ?? 0) > 0);
    if (am && isFreshActive && amParticipates && !am.settled && !res.netplay?.running && !onlineState.launchedMatchIds.has(am.match_id)) {
      onlineState.launchedMatchIds.add(am.match_id);
      onlineState.busyAction = "launching";
      syncQueueTicker(false);
      try { renderOnlineView(); } catch (_) {}
      playSfx("fight");
      const lres = await apiPost("/api/v1/online/match/launch", { match: am });
      onlineState.busyAction = "";
      if (!lres.ok) {
        const msg = t("toastOnlineLaunchFail", { err: trErr(lres.error) });
        onlineState.lastRkError = msg;
        toast(`⚠ ${msg}`, 4500);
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
      if (!silent) toast(t("toastOnlineStateFail", { err: err.message }));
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
    if (!d) {
      if ($("#rkQueueCount")) $("#rkQueueCount").textContent = t("rkQueueCount", { n: 0 });
      if ($("#roomListCount")) $("#roomListCount").textContent = t("roomListCount", { n: 0 });
      if ($("#onlineNickPill") && !$("#onlineNickPill").dataset.nick) $("#onlineNickPill").textContent = t("onlineNickGen");
      if ($("#curRoomInvite") && !$("#curRoomInvite").dataset.code) $("#curRoomInvite").textContent = t("roomInviteLabel", { code: "—" });
      return;
    }

    const dot = $("#onlineLiveDot");
    if (dot) dot.classList.toggle("offline", !(d.server_online && d.logged_in));

    const badge = $("#onlineRomBadge");
    if (badge) {
      badge.classList.remove("ok", "warn");
      if (d.ranked_rom_ok) {
        badge.classList.add("ok");
        badge.textContent = t("onlineRomReady", { crc: d.rom_crc32 });
      } else if (d.rom_crc32) {
        badge.classList.add("warn");
        badge.textContent = t("onlineRomRoomsOnly", { crc: d.rom_crc32 });
      } else {
        badge.classList.add("warn");
        badge.textContent = t("onlineRomMissing");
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
        if (rkRomTxt) rkRomTxt.textContent = t("rkRomCalloutNoRom");
        if (rkRomBtn) rkRomBtn.textContent = t("romBannerBtn");
      } else if (showWrongRom) {
        if (rkRomTxt) rkRomTxt.textContent = t("rkRomCalloutWrongRom", { crc: d.rom_crc32 || "?" });
        if (rkRomBtn) rkRomBtn.textContent = t("rkRomSwapJp");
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
      $("#rkSelName").textContent = selF ? t("rkSelChosen", { name: fName(selF) }) : t("rkSelPrompt");
    }
    if ($("#rkSelSub")) {
      const curNd = Number(state.settings?.netplay_input_delay ?? 2);
      $("#rkSelSub").textContent = selF
        ? (isAiMode ? t("rkSelSubAi") : t("rkSelSubPvp", { nd: curNd }))
        : t("rkSelSubDefault");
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
        btnGo.textContent = t("rkBtnAiDrawing");
      } else if (busy === "queueing") {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = t("rkBtnQueueing");
      } else if (busy === "cancelling") {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = t("rkBtnCancelling");
      } else if (busy === "launching" || inMatch) {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        if (d.netplay?.match_type === "pve" || (busy === "launching" && isAiMode)) {
          btnGo.textContent = activeAiOpp
            ? t("rkBtnAiFighting", { nick: activeAiOpp.nickname, elo: activeAiOpp.elo })
            : t("rkBtnAiLaunching");
        } else {
          btnGo.textContent = inMatch ? t("rkBtnPvpFighting") : t("rkBtnPvpLaunching");
        }
      } else if (queued) {
        btnGo.disabled = true;
        btnGo.classList.add("is-matching");
        btnGo.textContent = t("rkBtnMatching", { elapsed: formatQueueElapsed() });
      } else if (!connectedOk) {
        btnGo.disabled = true;
        btnGo.textContent = t("rkBtnWaitConn");
      } else if (!d.ranked_rom_ok) {
        btnGo.disabled = true;
        btnGo.textContent = t("rkBtnNeedJpRom");
      } else if (onlineState.selectedRkFighter === null) {
        btnGo.disabled = true;
        btnGo.textContent = t("rkBtnPickFirst");
      } else {
        btnGo.disabled = !canQueue;
        btnGo.textContent = isAiMode
          ? t("rkBtnGoAi", { name: fName(selF) })
          : t("rkBtnGoPvp", { name: fName(selF) });
      }
    }
    if (btnCancel) {
      const showCancel = (queued || busy === "cancelling") && !inMatch && busy !== "launching" && busy !== "ai_starting";
      btnCancel.classList.toggle("hidden", !showCancel);
      btnCancel.disabled = (busy === "cancelling" || busy === "queueing");
      btnCancel.textContent = (busy === "cancelling") ? t("rkBtnCancellingShort") : t("rkBtnCancel");
    }

    if ($("#rkQueueCount")) {
      const qn = d.server_status?.ranked_queue_size ?? 0;
      const aiCnt = d.server_status?.ai_roster_count ?? 0;
      $("#rkQueueCount").textContent = isAiMode
        ? t("rkAiPoolCount", { n: aiCnt || 121 })
        : t("rkQueueCount", { n: qn });
    }
    const statusBox = $("#rkStatusBox");
    if (statusBox) {
      statusBox.classList.toggle("is-err", Boolean(onlineState.lastRkError));
      if (onlineState.lastRkError) {
        statusBox.textContent = `⚠ ${trErr(onlineState.lastRkError)}`;
      } else if (busy === "ai_starting") {
        statusBox.textContent = t("rkStatusAiStarting");
      } else if (busy === "queueing") {
        statusBox.textContent = t("rkStatusQueueing");
      } else if (busy === "cancelling") {
        statusBox.textContent = t("rkStatusCancelling");
      } else if (busy === "launching") {
        statusBox.textContent = activeAiOpp && isAiMode
          ? t("rkStatusAiDrawn", { nick: activeAiOpp.nickname, elo: activeAiOpp.elo })
          : t("rkStatusPvpMatched");
      } else if (inMatch) {
        statusBox.textContent = (d.netplay?.match_type === "pve" && activeAiOpp)
          ? t("rkStatusAiLive", { nick: activeAiOpp.nickname, elo: activeAiOpp.elo })
          : t("rkStatusPvpLive", { id: d.netplay.match_id });
      } else if (queued) {
        statusBox.textContent = t("rkStatusQueued");
      } else if (!connectedOk) {
        statusBox.textContent = t("rkStatusOffline");
      } else if (!d.ranked_rom_ok) {
        statusBox.textContent = t("rkStatusWrongRom");
      } else if (onlineState.selectedRkFighter === null) {
        statusBox.textContent = t("rkStatusReadyPick");
      } else if (isAiMode) {
        statusBox.textContent = t("rkStatusReadyAi");
      } else {
        statusBox.textContent = t("rkStatusReadyPvp", { name: fName(selF) });
      }
    }

    // ---- RIGHT SECONDARY COLUMN: Profile, Settlement, Leaderboard / Logs ----
    const p = d.player;
    const tierLabel = p
      ? `${p.tier?.code || "E"} · ${(state.lang === "en" ? (p.tier?.en || p.tier?.zh || "Novice") : (p.tier?.zh || "见习"))}`
      : (d.server_online ? t("rkTierAuthing") : t("rkTierOffline"));
    $("#rkTierPill").textContent = tierLabel;
    $("#rkElo").textContent = p ? String(p.elo) : "—";
    $("#rkWL").textContent = p ? `${p.wins}W / ${p.losses}L` : "—";
    $("#rkWR").textContent = p ? `${p.win_rate}%` : "—";
    $("#rkStreak").textContent = p ? t("rkStreakVal", { n: p.streak }) : "—";

    const stl = d.netplay?.last_settlement;
    const sc = $("#onlineSettlementCard");
    if (stl && stl.match_id && sc) {
      sc.classList.remove("hidden");
      const ac = stl.anti_cheat_audit || {};
      const myDelta = p && stl.elo_delta ? stl.elo_delta[p.player_id] : null;
      const dTxt = (typeof myDelta === "number")
        ? ` · ELO <b style="color:${myDelta >= 0 ? "#4ade80" : "#fb7185"}">${myDelta >= 0 ? "+" : ""}${myDelta}</b>`
        : "";
      const rpTxt = stl.replay_saved ? ` <span class="lb-badge-replay">${escHtml(t("rkStlCloudReplay"))}</span>` : "";
      const locCnt = (d.netplay?.saved_local_replays || []).length;
      const locTxt = locCnt > 0 ? ` <span class="lb-badge-replay">${escHtml(t("rkStlLocalReplay", { n: locCnt }))}</span>` : "";
      $("#onlineSettlementBody").innerHTML = `
        <div>${t("rkStlMatchLine", { id: escHtml(stl.match_id), status: escHtml(stl.status) })}${dTxt}${rpTxt}${locTxt}</div>
        <div>${t("rkStlModeLine", { mode: escHtml(stl.match_type === "pve" ? t("rkStlModeAi") : t("rkStlModePvp")), audit: escHtml(ac.suspicious ? t("rkAuditWarn") : t("rkAuditOk")) })}</div>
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
      if (k === "all") btn.textContent = t("lbFltAllCnt", { n: counts.all ?? rawLb.length });
      else if (k === "human") btn.textContent = t("lbFltHumanCnt", { n: counts.human ?? 0 });
      else if (k === "ai") btn.textContent = t("lbFltAiCnt", { n: counts.ai ?? 0 });
    });
    const myRankPill = $("#rkMyRankPill");
    if (myRankPill) {
      if (d.my_rank) {
        myRankPill.classList.remove("hidden");
        myRankPill.textContent = t("rkMyRank", { rank: d.my_rank });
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
            : `<span class="lb-badge-human">${isMe ? t("lbBadgeMe") : t("lbBadgeHuman")}</span>`;
          return `
            <div class="lb-row ${isMe ? "is-me" : ""}">
              <div><b>#${dispRank}</b> ${kindBadge}${escHtml(x.nickname)} <span class="m-tag">${escHtml(x.tier?.code || "E")}</span></div>
              <div style="font-family:var(--font-mono);color:var(--hp-gold);">ELO ${x.elo} · ${x.wins}W/${x.losses}L</div>
            </div>
          `;
        }).join("")
      : `<div class="empty-hint">${escHtml(t("lbEmpty"))}</div>`;

    const ms = d.recent_matches || [];
    $("#recentMatchesBody").innerHTML = ms.length
      ? ms.map(m => {
          const mTag = m.match_type === "pve"
            ? `<span class="lb-badge-ai">${escHtml(t("logTagAi"))}</span>`
            : (m.ranked ? `<span class="m-tag">${escHtml(t("logTagPvp"))}</span>` : `<span class="m-tag">${escHtml(m.mode)}</span>`);
          const repTag = m.has_replay ? `<span class="lb-badge-replay" title="${escHtml(t("logReplayTitle"))}">📼</span>` : "";
          return `
            <div class="lb-row">
              <div><b>${escHtml(m.p0_name)}</b> vs <b>${escHtml(m.p1_name)}</b> ${mTag}${repTag}</div>
              <div style="font-family:var(--font-mono);font-size:11px;">${escHtml(m.status)} · ${escHtml(m.audit?.suspicious ? t("rkAuditWarn") : t("rkAuditOk"))}</div>
            </div>
          `;
        }).join("")
      : `<div class="empty-hint">${escHtml(t("logEmpty"))}</div>`;

    // ---- SUB-VIEW 2: Rooms Browse vs Battle-Lobby-Style In-Room Arena ----
    const curRoom = d.room;
    $("#lobbyBrowsePane").classList.toggle("hidden", Boolean(curRoom));
    $("#lobbyInRoomPane").classList.toggle("hidden", !curRoom);

    if (!curRoom) {
      onlineState.lastRoomArenaSig = "";
      onlineState.lastRoomStageSig = "";
      onlineState.lastRoomModeSig = "";
      if (onlineState.modPoolOpen) closeRoomModPoolModal();
      syncRoomFastPoller(false);
      renderRoomsBrowseList(d);
    } else {
      syncRoomFastPoller(Boolean(d.room_mod_sync?.active));
      renderInRoomView(d, curRoom, p);
    }
  }

  const ROOM_SEAT_META = {
    "1v1": [
      { zh: "1P 蓝方", en: "1P BLUE", color: "#38bdf8" },
      { zh: "2P 红方", en: "2P RED",  color: "#fb7185" },
    ],
    "2v2": [
      { zh: "1P 蓝队", en: "1P BLUE", color: "#38bdf8" },
      { zh: "2P 蓝队", en: "2P BLUE", color: "#60a5fa" },
      { zh: "3P 红队", en: "3P RED",  color: "#fb7185" },
      { zh: "4P 红队", en: "4P RED",  color: "#f43f5e" },
    ],
    "1v3": [
      { zh: "1P 魔王", en: "1P BOSS", color: "#f59e0b" },
      { zh: "2P 围攻", en: "2P RED",  color: "#fb7185" },
      { zh: "3P 围攻", en: "3P RED",  color: "#f43f5e" },
      { zh: "4P 围攻", en: "4P RED",  color: "#ec4899" },
    ],
    "ffa": [
      { zh: "1P 蓝", en: "1P BLUE",   color: "#38bdf8" },
      { zh: "2P 红", en: "2P RED",    color: "#fb7185" },
      { zh: "3P 绿", en: "3P GREEN",  color: "#34d399" },
      { zh: "4P 黄", en: "4P GOLD",   color: "#facc15" },
    ],
  };

  const ROOM_QUICK_SCENARIOS = {
    "1v1": [
      { id: "r_1v1_pvp",  zh: "👤 真人 1v1 (留空位)", en: "👤 Human 1v1",       brains: ["human", "human"] },
      { id: "r_1v1_v35",  zh: "👑 1P vs V3.5 巅峰",    en: "👑 1P vs V3.5 Champ", brains: ["human", "v35_release"] },
      { id: "r_1v1_v3s",  zh: "🤖 1P vs V3.0 S",       en: "🤖 1P vs V3.0 S",    brains: ["human", "v22_master"] },
      { id: "r_1v1_v3a",  zh: "⚡ 1P vs V3.0 A",       en: "⚡ 1P vs V3.0 A",    brains: ["human", "v22_pro"] },
      { id: "r_1v1_rom",  zh: "🎮 1P vs 原版PC 困难",  en: "🎮 1P vs ROM Hard",  brains: ["human", "rom_hard"] },
    ],
    "2v2": [
      { id: "r_2v2_4p",   zh: "👥 4人纯真人",          en: "👥 4P Humans",       brains: ["human", "human", "human", "human"] },
      { id: "r_2v2_coop", zh: "🤝 双人联手 vs 双AI",   en: "🤝 2P Co-op vs 2AI", brains: ["human", "human", "v22_pro", "v22_pro"] },
      { id: "r_2v2_solo", zh: "🤖 我+AI vs 双AI",      en: "🤖 1P+AI vs 2AI",    brains: ["human", "v22_pro", "v22_pro", "v22_pro"] },
      { id: "r_2v2_rom",  zh: "🎮 双人 vs 双原版PC",   en: "🎮 2P vs 2 ROM CPU", brains: ["human", "human", "rom_hard", "rom_hard"] },
    ],
    "1v3": [
      { id: "r_1v3_4p",   zh: "👥 4人纯真人 1v3",      en: "👥 4P Humans 1v3",   brains: ["human", "human", "human", "human"] },
      { id: "r_1v3_boss", zh: "👑 我当魔王 vs 3AI",    en: "👑 Boss vs 3 AIs",   brains: ["human", "v50_crowd", "v50_crowd", "v50_crowd"] },
      { id: "r_1v3_mix",  zh: "⚔ 2人联机 + 2AI",      en: "⚔ 2P + 2 AIs",       brains: ["human", "human", "v50_crowd", "v50_crowd"] },
      { id: "r_1v3_rom",  zh: "🎮 1P魔王 vs 3原版PC",  en: "🎮 Boss vs 3 ROM",   brains: ["human", "rom_hard", "rom_hard", "rom_hard"] },
    ],
    "ffa": [
      { id: "r_ffa_4p",   zh: "👥 4人纯真人混战",      en: "👥 4P Human FFA",    brains: ["human", "human", "human", "human"] },
      { id: "r_ffa_3ai",  zh: "🤖 我 + 3AI 混战",      en: "🤖 1P + 3 AIs FFA",  brains: ["human", "v50_crowd", "v50_crowd", "v50_crowd"] },
      { id: "r_ffa_2ai",  zh: "⚔ 2人 + 2AI 混战",     en: "⚔ 2P + 2 AIs FFA",   brains: ["human", "human", "v50_crowd", "v50_crowd"] },
    ],
  };

  function syncRoomFastPoller(active) {
    if (active) {
      if (!onlineState.fastSyncPoller) {
        onlineState.fastSyncPoller = setInterval(() => {
          if (onlineState.data?.room_mod_sync?.active) {
            refreshOnlineState(true);
          } else {
            syncRoomFastPoller(false);
          }
        }, 650);
      }
    } else if (onlineState.fastSyncPoller) {
      clearInterval(onlineState.fastSyncPoller);
      onlineState.fastSyncPoller = null;
    }
  }

  function renderRoomsBrowseList(d) {
    const rooms = d.rooms || [];
    $("#roomListCount").textContent = t("roomListCount", { n: rooms.length });
    const body = $("#roomListBody");
    if (!rooms.length) {
      body.innerHTML = `<div class="empty-hint">${escHtml(t("roomListEmpty"))}</div>`;
      return;
    }
    body.innerHTML = rooms.map(r => {
      const reqCnt = Number(r.required_mod_count ?? r.mod_count ?? 0);
      const poolCnt = Number(r.pool_mod_count ?? 0);
      const reqBytes = Number(r.required_mod_bytes ?? 0);
      let modBadge = `<span class="tag-green">${escHtml(t("roomBadgeVanilla"))}</span>`;
      if (reqCnt > 0) {
        const szTxt = reqBytes > 0 ? ` · ${fmtBytes(reqBytes)}` : "";
        modBadge = `<span class="tag-amber">${escHtml(t("roomBadgeMod", { n: reqCnt }))}${escHtml(szTxt)}</span>`;
      } else if (poolCnt > 0) {
        modBadge = `<span class="tag-cyan">${escHtml(t("roomBadgePoolMod", { n: poolCnt }))}</span>`;
      }
      const humans = Number(r.human_seats ?? r.occupied_seats ?? 0);
      const ais = Number(r.ai_seats ?? 0);
      const aiPart = ais > 0 ? t("roomRowAiPart", { n: ais }) : "";
      const stTxt = r.status === "in_match" ? t("roomStatusInMatch") : t("roomStatusWaiting");
      const lockIcon = r.has_password ? `<span>🔒</span>` : "";
      return `
        <div class="room-row">
          <div class="room-row-info">
            <div class="room-row-title">${lockIcon}${escHtml(r.name)} <span class="invite-pill">${escHtml(r.invite_code)}</span> <span class="m-tag">${escHtml(String(r.mode || "1v1").toUpperCase())}</span> ${modBadge}</div>
            <div class="room-row-meta">${escHtml(t("roomRowMeta", { mode: String(r.mode || "1v1").toUpperCase(), humans, max: r.player_count, aiPart, spec: r.spectator_count, crc: r.rom_crc32 || "—", status: stTxt }))}</div>
          </div>
          <div style="display:flex;gap:6px;">
            <button class="btn-primary" data-join-room="${escHtml(r.room_id)}" data-has-pwd="${r.has_password ? "1" : "0"}" data-room-name="${escHtml(r.name)}">${t("roomBtnJoin")}</button>
            <button class="btn-ghost" data-spec-room="${escHtml(r.room_id)}" data-has-pwd="${r.has_password ? "1" : "0"}" data-room-name="${escHtml(r.name)}">${t("roomBtnSpec")}</button>
          </div>
        </div>
      `;
    }).join("");
    body.querySelectorAll("[data-join-room]").forEach(btn => {
      btn.addEventListener("click", () => {
        if (btn.dataset.hasPwd === "1") {
          openRoomPwdModal(btn.dataset.joinRoom, btn.dataset.roomName, false);
        } else {
          joinOnlineRoom({ room_id: btn.dataset.joinRoom, as_spectator: false });
        }
      });
    });
    body.querySelectorAll("[data-spec-room]").forEach(btn => {
      btn.addEventListener("click", () => {
        if (btn.dataset.hasPwd === "1") {
          openRoomPwdModal(btn.dataset.specRoom, btn.dataset.roomName, true);
        } else {
          joinOnlineRoom({ room_id: btn.dataset.specRoom, as_spectator: true });
        }
      });
    });
  }

  function resolveRoomFighterDisplay(spec, curRoom, localShas) {
    const sp = String(spec || "20");
    if (sp === "random") {
      return {
        id: "random",
        name: state.lang === "en" ? "Random" : "随机 (原版)",
        portrait_url: "",
        thumb_b64: "",
        pixelated: false,
        is_mod: false,
      };
    }
    if (sp.startsWith("mod:")) {
      const mid = sp.slice(4);
      const poolEnt = (curRoom.host_mod_pool || []).find(m => m && m.type === "char" && m.id === mid);
      const localF = state.fighterMap[sp] || state.fighters.find(f => f.id === sp);
      const sha = String(poolEnt?.sha256 || "").toLowerCase();
      const haveLocal = Boolean(localF && (!sha || localShas.has(sha)));
      return {
        id: sp,
        name: poolEnt?.name || (localF ? fName(localF) : mid),
        portrait_url: haveLocal && localF?.portrait_url ? localF.portrait_url : "",
        thumb_b64: poolEnt?.thumb_b64 || "",
        pixelated: Boolean(haveLocal && localF?.pixelated),
        is_mod: true,
        size_bytes: poolEnt?.size_bytes || 0,
      };
    }
    const vf = state.fighterMap[sp] || fighterByRomIdx(CHAR_ID_TO_ROM_IDX[Number(sp)] || Number(sp));
    if (vf) {
      return {
        id: vf.id,
        name: fName(vf),
        portrait_url: vf.portrait_url || "",
        thumb_b64: "",
        pixelated: Boolean(vf.pixelated),
        is_mod: false,
      };
    }
    return { id: sp, name: sp, portrait_url: "", thumb_b64: "", pixelated: false, is_mod: false };
  }

  async function updateOnlineRoom(payload) {
    const res = await apiPost("/api/v1/online/rooms/update", payload);
    onlineState.stateSeq++;
    if (res.ok) {
      if (onlineState.data && res.room) {
        onlineState.data.room = res.room;
        try { renderOnlineView(); } catch (_) {}
      }
      refreshOnlineState(true);
    } else {
      toast(`⚠ ${trErr(res.error) || t("unknownError")}`, 4000);
      refreshOnlineState(true);
    }
    return res;
  }

  async function triggerRoomModSync(modsToSync) {
    const curRoom = onlineState.data?.room;
    if (!curRoom || !modsToSync || !modsToSync.length) return;
    const res = await apiPost("/api/v1/online/rooms/mods/sync", {
      room_id: curRoom.room_id,
      mods: modsToSync,
    });
    if (res.ok) {
      syncRoomFastPoller(true);
      playSfx("tick");
      refreshOnlineState(true, true);
    } else {
      toast(`⚠ ${trErr(res.error)}`, 4000);
    }
  }

  function renderRoomModSyncBar(d, curRoom, isHost, myPid) {
    const bar = $("#roomModSyncBar");
    if (!bar) return;
    const reqMods = curRoom.required_mods || [];
    const poolMods = curRoom.host_mod_pool || [];
    if (!reqMods.length && !poolMods.length) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");

    const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
    const libShas = new Set((d.local_library_shas || []).map(x => String(x).toLowerCase()));
    const syncSt = d.room_mod_sync || {};
    const uploads = d.room_mod_uploads || {};

    const reqBytes = reqMods.reduce((acc, m) => acc + Number(m.size_bytes || 0), 0);
    $("#roomModSummary").textContent = reqMods.length
      ? t("roomModSummaryReq", { n: reqMods.length, size: fmtBytes(reqBytes) })
      : t("roomModSummaryPoolOnly", { n: poolMods.length });

    const chkAuto = $("#chkAutoSyncSmallMods");
    const lblAuto = $("#lblAutoSyncSmallMods");
    if (chkAuto && lblAuto) {
      lblAuto.classList.toggle("hidden", isHost);
      chkAuto.checked = Boolean(onlineState.autoSyncSmallMods);
    }
    $("#btnRoomModPoolQuick")?.classList.toggle("hidden", !isHost);

    const missingReqMods = isHost ? [] : reqMods.filter(m => !localShas.has(String(m.sha256 || "").toLowerCase()));
    const missingBytes = missingReqMods.reduce((acc, m) => acc + Number(m.size_bytes || 0), 0);
    const btnSync = $("#btnRoomSyncMods");
    if (btnSync) {
      const showSyncBtn = !isHost && missingReqMods.length > 0 && !syncSt.active;
      btnSync.classList.toggle("hidden", !showSyncBtn);
      if (showSyncBtn) {
        btnSync.textContent = t("roomModSyncBtn", { n: missingReqMods.length, size: fmtBytes(missingBytes) });
      }
    }

    // Optional auto-sync ONLY for tiny <2MB required Character Mods when user opted in
    if (!isHost && onlineState.autoSyncSmallMods && !syncSt.active && missingReqMods.length > 0) {
      const autoCandidates = missingReqMods.filter(m =>
        m.type === "char" &&
        Number(m.size_bytes || 0) > 0 &&
        Number(m.size_bytes || 0) <= 2 * 1024 * 1024 &&
        !onlineState.autoSyncAttemptedShas.has(String(m.sha256 || "").toLowerCase())
      );
      if (autoCandidates.length > 0) {
        autoCandidates.forEach(m => onlineState.autoSyncAttemptedShas.add(String(m.sha256 || "").toLowerCase()));
        triggerRoomModSync(autoCandidates);
      }
    }

    // Render required mod chips
    const chipsEl = $("#roomReqModChips");
    chipsEl.innerHTML = reqMods.map(m => {
      const sha = String(m.sha256 || "").toLowerCase();
      const inLib = libShas.has(sha);
      const inCache = !inLib && localShas.has(sha);
      const upJob = uploads[sha];
      const isSyncingThis = Boolean(syncSt.active && String(syncSt.current_sha || "").toLowerCase() === sha);
      let stPill = `<span class="tag-amber">${escHtml(t("roomModStatusMissing"))}</span>`;
      let saveBtn = "";
      let cls = "missing";
      if (isHost && upJob && upJob.state === "uploading") {
        const pct = upJob.total_chunks > 0 ? Math.round((upJob.sent_chunks / upJob.total_chunks) * 100) : 0;
        stPill = `<span class="tag-cyan">${escHtml(t("roomModStatusUploading", { pct }))}</span>`;
        cls = "synced";
      } else if (isSyncingThis) {
        stPill = `<span class="tag-cyan">${escHtml(t("roomModStatusSyncing"))}</span>`;
        cls = "missing";
      } else if (inLib || isHost) {
        stPill = `<span class="tag-green">${escHtml(t("roomModStatusInstalled"))}</span>`;
        cls = "synced";
      } else if (inCache) {
        stPill = `<span class="tag-green">${escHtml(t("roomModStatusCached"))}</span>`;
        saveBtn = `<button type="button" class="btn-ghost btn-xs" data-save-rmod="${escHtml(sha)}" data-save-name="${escHtml(m.name || m.id)}" title="${escHtml(t("roomModSaveLocalTitle"))}">${t("roomModSaveLocal")}</button>`;
        cls = "synced";
      }
      const thumbHtml = m.thumb_b64
        ? `<img src="${m.thumb_b64}" alt="" />`
        : `<span>${m.type === "stage" ? "🏯" : "⚡"}</span>`;
      const typeTag = m.type === "stage" ? t("roomModStageTag") : t("roomModCharTag");
      return `
        <div class="rms-chip ${cls}">
          <div class="rms-chip-thumb">${thumbHtml}</div>
          <div class="rms-chip-body">
            <div class="rms-chip-name">${escHtml(m.name || m.id)}</div>
            <div class="rms-chip-sub"><span>${escHtml(typeTag)} · ${escHtml(fmtBytes(m.size_bytes || 0))}</span> ${stPill}</div>
          </div>
          ${saveBtn}
        </div>
      `;
    }).join("");

    chipsEl.querySelectorAll("[data-save-rmod]").forEach(btn => {
      btn.addEventListener("click", async () => {
        const sha = btn.dataset.saveRmod;
        const nm = btn.dataset.saveName || sha.slice(0, 8);
        btn.disabled = true;
        const res = await apiPost("/api/v1/online/rooms/mods/save_local", { sha256: sha });
        if (res.ok) {
          playSfx("confirm");
          toast(t("roomModSavedToast", { name: nm }));
          await refreshModsFromDisk(true);
          refreshOnlineState(true, true);
        } else {
          btn.disabled = false;
          toast(`⚠ ${trErr(res.error)}`, 4000);
        }
      });
    });

    const unusedCount = Math.max(0, poolMods.length - reqMods.length);
    const poolHint = $("#roomPoolHint");
    if (poolHint) {
      poolHint.classList.toggle("hidden", unusedCount === 0);
      if (unusedCount > 0) {
        poolHint.textContent = t("roomModPoolUnusedHint", { n: unusedCount });
      }
    }

    // Progress & Error bars
    const progWrap = $("#roomModSyncProgWrap");
    if (progWrap) {
      progWrap.classList.toggle("hidden", !syncSt.active);
      if (syncSt.active) {
        const pct = Math.max(0, Math.min(100, Math.round(Number(syncSt.current_pct || 0))));
        const nm = syncSt.current_name || "Mod";
        let txt = t("roomModProgDownloading", { done: (syncSt.done_count || 0) + 1, total: syncSt.total_count || 1, name: nm });
        if (syncSt.stage === "waiting_host") txt = t("roomModProgWaiting", { name: nm });
        else if (syncSt.stage === "verifying") txt = t("roomModProgVerifying", { name: nm });
        $("#roomModSyncProgText").textContent = txt;
        $("#roomModSyncProgPct").textContent = `${pct}%`;
        $("#roomModSyncProgFill").style.width = `${pct}%`;
      }
    }
    const errWrap = $("#roomModSyncErr");
    if (errWrap) {
      const showErr = !syncSt.active && syncSt.stage === "error" && Boolean(syncSt.error);
      errWrap.classList.toggle("hidden", !showErr);
      if (showErr) {
        $("#roomModSyncErrText").textContent = `⚠ ${trErr(syncSt.error)}`;
      }
    }
  }

  function isLegacyRoomServer(curRoom) {
    if (!curRoom) return false;
    const seats = curRoom.seats || [];
    const hasSeatKind = seats.some(s => s && typeof s.kind === "string");
    return !(hasSeatKind && Array.isArray(curRoom.host_mod_pool));
  }

  function normalizeRoomSeat(rawSeat) {
    const s = rawSeat || {};
    const kind = (typeof s.kind === "string" && s.kind)
      ? s.kind
      : (s.player_id ? "human" : "open");
    const fighter_spec = (typeof s.fighter_spec === "string" && s.fighter_spec)
      ? s.fighter_spec
      : String(ROM_IDX_TO_CHAR_ID[Number(s.fighter_id || 4)] || "20");
    return { ...s, kind, fighter_spec };
  }

  function buildRoomSeatCardHTML(curRoom, rawSeat, { isHost, myPid, isHero, localShas, isLegacy, meSeated }) {
    const seat = normalizeRoomSeat(rawSeat);
    const mode = curRoom.mode || "1v1";
    const metaList = ROOM_SEAT_META[mode] || ROOM_SEAT_META["ffa"];
    const meta = metaList[seat.seat] || { zh: `${seat.seat + 1}P`, en: `${seat.seat + 1}P`, color: "#38bdf8" };
    const seatLabel = state.lang === "en" ? meta.en : meta.zh;
    const isMe = Boolean(seat.kind === "human" && myPid && seat.player_id === myPid);
    const isSeatHost = Boolean(seat.kind === "human" && seat.player_id === curRoom.host_id);
    const canPickFighter = isMe || (isHost && !isLegacy && seat.kind === "ai");
    const fDisp = resolveRoomFighterDisplay(seat.fighter_spec, curRoom, localShas);
    const missingCnt = (seat.missing_shas || []).length;

    let portInner = `<div class="portrait-random"><div class="q-mark" style="font-size:${isHero ? 36 : 26}px;">?</div><span>${seat.kind === "open" ? "OPEN" : "RANDOM"}</span></div>`;
    if (seat.kind !== "open") {
      if (fDisp.portrait_url) {
        portInner = `<img src="${assetUrl(fDisp.portrait_url)}" alt="${escHtml(fDisp.name)}" class="${fDisp.pixelated ? "pixelated" : ""}" />`;
      } else if (fDisp.thumb_b64) {
        portInner = `<img src="${fDisp.thumb_b64}" alt="${escHtml(fDisp.name)}" />`;
      } else if (fDisp.id !== "random") {
        portInner = `<div class="portrait-random portrait-norom"><div class="q-mark" style="font-size:${isHero ? 32 : 22}px;">${escHtml(fDisp.name.slice(0, 1))}</div></div>`;
      }
    }

    const clsList = ["room-seat-v2"];
    if (isHero) clsList.push("is-hero");
    if (seat.kind === "open") clsList.push("is-open");
    if (seat.kind !== "open" && seat.ready && missingCnt === 0) clsList.push("is-ready");
    if (isMe) clsList.push("is-me");
    if (missingCnt > 0) clsList.push("is-missing");

    let statusPill = "";
    let ownerLine = "";
    let controlsHtml = "";

    if (seat.kind === "open") {
      statusPill = `<span class="m-tag">${escHtml(t("roomSeatEmpty"))}</span>`;
      ownerLine = `<div class="rs-open-msg">${escHtml(t("roomSeatWaiting"))}</div>`;
      if (!isLegacy) {
        const sitLbl = meSeated ? t("roomBtnSitHere") : t("roomBtnSitEmpty");
        controlsHtml = `
          <div class="rs-actions">
            <button type="button" class="btn-secondary btn-xs" data-room-claim="${seat.seat}">${sitLbl}</button>
            ${isHost ? `<button type="button" class="btn-ghost btn-xs" data-room-add-ai="${seat.seat}">${t("roomBtnAddAi")}</button>` : ""}
          </div>`;
      }
    } else if (seat.kind === "human") {
      if (missingCnt > 0) {
        statusPill = `<span class="tag-amber">${escHtml(t("roomSeatMissingMods", { n: missingCnt }))}</span>`;
      } else if (isSeatHost) {
        statusPill = `<span class="tag-cyan">${escHtml(t("roomSeatHost"))}</span>`;
      } else if (seat.ready) {
        statusPill = `<span class="tag-green">${escHtml(t("roomSeatReady"))}</span>`;
      } else {
        statusPill = `<span class="m-tag">${escHtml(t("roomSeatUnready"))}</span>`;
      }
      const meTag = isMe ? `<span class="lb-badge-human">${escHtml(t("roomSeatMeTag"))}</span>` : "";
      ownerLine = `<div class="rs-owner-name">${meTag}${escHtml(seat.nickname)} <span style="font-size:10.5px;color:var(--hp-gold);font-family:var(--font-mono);">(ELO ${seat.elo || 1200})</span></div>`;
      controlsHtml = `
        <div class="rs-actions">
          <div class="rs-fighter-row">
            <span>${escHtml(fDisp.name)}</span>
            ${fDisp.is_mod ? `<span class="tag-amber" style="font-size:9.5px;padding:1px 5px;">MOD</span>` : ""}
            ${canPickFighter ? `<button type="button" class="btn-dice" data-room-roll="${seat.seat}" title="${escHtml(t("rollFighterShortTitle"))}">🎲</button>` : ""}
          </div>
          ${(!isLegacy && isMe) ? `<button type="button" class="btn-ghost btn-xs" data-room-self-spec="1" style="margin-left:auto;">${t("roomBtnMoveSpec")}</button>` : ""}
          ${(!isLegacy && isHost && !isMe) ? `<button type="button" class="btn-ghost btn-xs" data-room-kick-spec="${seat.seat}" style="margin-left:auto;">${t("roomBtnMoveSpec")}</button>` : ""}
        </div>`;
    } else {
      // AI Seat
      const aiBrains = (state.catalog?.brains || []).filter(b => b.kind !== "human");
      const brainObj = aiBrains.find(b => b.key === seat.brain) || { key: seat.brain, kind: String(seat.brain || "").startsWith("rom_") ? "rom_cpu" : "ai", zh: seat.nickname || "AI", en: seat.brain || "AI", badge: "AI", supports_style: false };
      const isRom = brainObj.kind === "rom_cpu";
      statusPill = `<span class="${isRom ? "tag-amber" : "tag-cyan"}">${escHtml(isRom ? t("roomSeatRomCpuTag") : t("roomSeatAiTag"))}</span>`;
      ownerLine = `
        <div class="rs-fighter-row">
          <span>${escHtml(fDisp.name)}</span>
          ${fDisp.is_mod ? `<span class="tag-amber" style="font-size:9.5px;padding:1px 5px;">MOD</span>` : ""}
          ${canPickFighter ? `<button type="button" class="btn-dice" data-room-roll="${seat.seat}" title="${escHtml(t("rollFighterShortTitle"))}">🎲</button>` : ""}
          ${isHost ? `<button type="button" class="btn-ghost btn-xs" data-room-set-open="${seat.seat}" style="margin-left:auto;">${t("roomBtnSetOpen")}</button>` : ""}
        </div>`;
      if (isHost) {
        const openOpt = `<option value="__open__">${escHtml(t("roomAiOptSetOpen"))}</option>`;
        const brainOpts = openOpt + aiBrains.map(b => `<option value="${escHtml(b.key)}" ${b.key === seat.brain ? "selected" : ""}>${escHtml(state.lang === "en" ? b.en : b.zh)}</option>`).join("");
        const styleSel = brainObj.supports_style
          ? `<select class="arcade-select" data-room-ai-style="${seat.seat}">${(state.catalog?.styles || []).map(st => `<option value="${st.id}" ${Number(seat.style_id ?? -1) === st.id ? "selected" : ""}>${escHtml(formatStyleShort(st))}</option>`).join("")}</select>`
          : "";
        controlsHtml = `
          <div class="rs-ai-selects ${styleSel ? "" : "single"}">
            <select class="arcade-select" data-room-ai-brain="${seat.seat}">${brainOpts}</select>
            ${styleSel}
          </div>`;
      } else {
        const stObj = (state.catalog?.styles || []).find(st => st.id === Number(seat.style_id ?? -1));
        const bName = state.lang === "en" ? brainObj.en : brainObj.zh;
        controlsHtml = `<div class="rs-open-msg">${escHtml(bName)}${brainObj.supports_style && stObj ? ` · ${escHtml(formatStyleShort(stObj))}` : ""}</div>`;
      }
    }

    return `
      <div class="${clsList.join(" ")}" style="--seat-color:${meta.color}">
        <button type="button" class="rs-portrait-btn" data-room-pick="${seat.seat}" data-seat-label="${escHtml(seatLabel)}" data-seat-color="${meta.color}" data-cur-spec="${escHtml(seat.fighter_spec || "20")}" ${canPickFighter ? "" : "disabled"}>
          ${portInner}
          ${seat.kind !== "open" && fDisp.is_mod ? `<span class="rs-mod-pip">MOD</span>` : ""}
          ${canPickFighter ? `<span class="rs-edit-hint">${state.lang === "en" ? "CHANGE" : "换将"}</span>` : ""}
        </button>
        <div class="rs-body">
          <div class="rs-head">
            <div class="rs-head-left">
              <span class="rs-seat-badge">${escHtml(seatLabel)}</span>
            </div>
            ${statusPill}
          </div>
          ${ownerLine}
          ${controlsHtml}
        </div>
      </div>
    `;
  }

  function renderRoomArena(d, curRoom, isHost, myPid, isLegacy) {
    const center = $("#roomArenaCenter");
    if (!center) return;
    const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
    const seats = (curRoom.seats || []).map(normalizeRoomSeat);
    const meSeated = seats.some(s => s.kind === "human" && s.player_id === myPid);
    const mode = curRoom.mode || "1v1";
    const poolSig = (curRoom.host_mod_pool || []).map(m => `${m.id}:${m.sha256}:${m.thumb_b64 ? 1 : 0}`).join(",");
    const arenaSig = `${mode}|${isHost ? 1 : 0}|${isLegacy ? 1 : 0}|${myPid}|${state.lang}|${state.assetRev}|${localShas.size}|${poolSig}|${JSON.stringify(seats)}`;
    if (onlineState.lastRoomArenaSig === arenaSig) return;
    onlineState.lastRoomArenaSig = arenaSig;

    const card = (idx, isHero = false) => {
      const s = seats[idx];
      return s ? buildRoomSeatCardHTML(curRoom, s, { isHost, myPid, isHero, localShas, isLegacy, meSeated }) : "";
    };

    if (mode === "1v1") {
      center.innerHTML = `
        <div class="vs-layout-1v1">
          ${card(0, true)}
          <div class="vs-emblem"><div class="vs-ring"><span class="vs-text">VS</span></div><div class="vs-sub">1 VS 1</div></div>
          ${card(1, true)}
        </div>`;
    } else if (mode === "2v2") {
      center.innerHTML = `
        <div class="vs-layout-2v2">
          <div class="team-col">
            <div class="team-banner blue">◆ ${state.lang === "en" ? "TEAM BLUE (1P + 2P)" : "蓝队阵营 · 1P + 2P"}</div>
            ${card(0)}
            ${card(1)}
          </div>
          <div class="vs-emblem"><div class="vs-ring" style="width:64px;height:64px;"><span class="vs-text" style="font-size:28px;">VS</span></div><div class="vs-sub">2 ON 2</div></div>
          <div class="team-col">
            <div class="team-banner red">◆ ${state.lang === "en" ? "TEAM RED (3P + 4P)" : "红队阵营 · 3P + 4P"}</div>
            ${card(2)}
            ${card(3)}
          </div>
        </div>`;
    } else if (mode === "1v3") {
      center.innerHTML = `
        <div class="vs-layout-1v3">
          <div class="team-col">
            <div class="team-banner boss">👑 ${state.lang === "en" ? "SOLO BOSS (1P)" : "孤胆魔王 · 1P 迎战三人"}</div>
            ${card(0, true)}
          </div>
          <div class="vs-emblem"><div class="vs-ring" style="width:64px;height:64px;"><span class="vs-text" style="font-size:28px;">VS</span></div><div class="vs-sub">1 VS 3</div></div>
          <div class="team-col">
            <div class="team-banner red">⚔ ${state.lang === "en" ? "CHALLENGERS (2P + 3P + 4P)" : "围攻小队 · 2P + 3P + 4P"}</div>
            ${card(1)}
            ${card(2)}
            ${card(3)}
          </div>
        </div>`;
    } else {
      center.innerHTML = `<div class="vs-layout-ffa">${[0, 1, 2, 3].map(i => card(i)).join("")}</div>`;
    }

    // Wire seat interactions
    center.querySelectorAll("[data-room-pick]:not(:disabled)").forEach(btn => {
      btn.addEventListener("click", () => {
        openRoomCharModal(Number(btn.dataset.roomPick), btn.dataset.seatLabel, btn.dataset.seatColor, btn.dataset.curSpec);
      });
    });
    center.querySelectorAll("[data-room-roll]").forEach(btn => {
      btn.addEventListener("click", async () => {
        const seatIdx = Number(btn.dataset.roomRoll);
        const sObj = seats[seatIdx];
        const vanillaPool = state.fighters.filter(f => f.kind === "vanilla");
        const pick = vanillaPool[Math.floor(Math.random() * vanillaPool.length)];
        if (!pick) return;
        playSfx("tick");
        if (sObj && sObj.kind === "human" && sObj.player_id === myPid) {
          await updateOnlineRoom({ fighter_spec: pick.id, fighter_id: fighterToRomIdx(pick) });
        } else {
          await updateOnlineRoom({ seat_op: { seat: seatIdx, action: "set_fighter", fighter_spec: pick.id } });
        }
      });
    });
    center.querySelectorAll("[data-room-claim]").forEach(btn => {
      btn.addEventListener("click", async () => {
        playSfx("confirm");
        await updateOnlineRoom({ claim_seat: Number(btn.dataset.roomClaim) });
      });
    });
    center.querySelectorAll("[data-room-add-ai]").forEach(btn => {
      btn.addEventListener("click", async () => {
        const defBrain = (mode === "1v3" || mode === "ffa") ? "v50_crowd" : "v22_pro";
        playSfx("confirm");
        await updateOnlineRoom({ seat_op: { seat: Number(btn.dataset.roomAddAi), action: "set_ai", brain: defBrain } });
      });
    });
    center.querySelectorAll("[data-room-set-open]").forEach(btn => {
      btn.addEventListener("click", async () => {
        playSfx("tick");
        await updateOnlineRoom({ seat_op: { seat: Number(btn.dataset.roomSetOpen), action: "set_open" } });
      });
    });
    center.querySelectorAll("[data-room-self-spec]").forEach(btn => {
      btn.addEventListener("click", async () => {
        playSfx("tick");
        await updateOnlineRoom({ move_to_spectator: true });
      });
    });
    center.querySelectorAll("[data-room-kick-spec]").forEach(btn => {
      btn.addEventListener("click", async () => {
        playSfx("tick");
        await updateOnlineRoom({ seat_op: { seat: Number(btn.dataset.roomKickSpec), action: "move_to_spec" } });
      });
    });
    center.querySelectorAll("[data-room-ai-brain]").forEach(sel => {
      sel.addEventListener("change", async () => {
        playSfx("tick");
        if (sel.value === "__open__") {
          await updateOnlineRoom({ seat_op: { seat: Number(sel.dataset.roomAiBrain), action: "set_open" } });
        } else {
          await updateOnlineRoom({ seat_op: { seat: Number(sel.dataset.roomAiBrain), action: "set_ai", brain: sel.value } });
        }
      });
    });
    center.querySelectorAll("[data-room-ai-style]").forEach(sel => {
      sel.addEventListener("change", async () => {
        playSfx("tick");
        await updateOnlineRoom({ seat_op: { seat: Number(sel.dataset.roomAiStyle), action: "set_style", style_id: Number(sel.value) } });
      });
    });
  }

  function renderRoomStageDock(d, curRoom, isHost, isLegacy) {
    const strip = $("#roomStageStrip");
    if (!strip) return;
    const curSpec = String(curRoom.stage_spec ?? curRoom.stage ?? "6");
    const poolStages = isLegacy ? [] : (curRoom.host_mod_pool || []).filter(m => m && m.type === "stage");
    const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
    const catStages = (isHost && !isLegacy) ? (d.host_mod_catalog || []).filter(c => c && c.type === "stage") : [];

    // Build stage item list: Random + 8 Vanilla + Room Pool Stage Mods (+ Host local Stage Mods for 1-click auto-mount)
    const items = [];
    for (const s of (state.stages || [])) {
      if (!s.is_mod && (!isLegacy || !s.random)) items.push({ ...s, _sizeBytes: 0, _thumbB64: "" });
    }
    const seenModIds = new Set();
    for (const pm of poolStages) {
      seenModIds.add(pm.id);
      const localS = (state.stages || []).find(s => s.id === `stage_mod:${pm.id}`);
      const sha = String(pm.sha256 || "").toLowerCase();
      const haveLocal = Boolean(localS && (!sha || localShas.has(sha)));
      items.push({
        id: `stage_mod:${pm.id}`,
        zh: pm.name || localS?.zh || pm.id,
        en: pm.name || localS?.en || pm.id,
        is_mod: true,
        thumb: haveLocal ? (localS.thumb || "") : "",
        bg_b: haveLocal ? (localS.bg_b || "") : "",
        bg_a: haveLocal ? (localS.bg_a || "") : "",
        pixelated: Boolean(haveLocal && localS?.pixelated),
        _thumbB64: pm.thumb_b64 || "",
        _sizeBytes: pm.size_bytes || 0,
      });
    }
    if (isHost && !isLegacy) {
      const catById = Object.fromEntries(catStages.map(c => [c.id, c]));
      for (const s of (state.stages || [])) {
        if (!s.is_mod) continue;
        const sid = s.id.startsWith("stage_mod:") ? s.id.slice(10) : s.id;
        if (seenModIds.has(sid)) continue;
        seenModIds.add(sid);
        items.push({ ...s, _thumbB64: "", _sizeBytes: catById[sid]?.size_bytes || 0 });
      }
    }

    const active = items.find(x => x.id === curSpec) || items[0];
    if ($("#roomStageActiveName")) {
      const sz = active?._sizeBytes ? ` (${fmtBytes(active._sizeBytes)})` : "";
      $("#roomStageActiveName").textContent = active ? `${sName(active)}${sz}` : curSpec;
    }
    if ($("#roomStageHint")) {
      $("#roomStageHint").textContent = isHost ? t("roomStageHostHint") : t("roomStageGuestHint");
    }

    const stageSig = `${curSpec}|${isHost ? 1 : 0}|${isLegacy ? 1 : 0}|${state.lang}|${state.assetRev}|${items.map(x => `${x.id}:${x._thumbB64 ? 1 : 0}:${x._sizeBytes}`).join(",")}`;
    if (onlineState.lastRoomStageSig === stageSig) return;
    onlineState.lastRoomStageSig = stageSig;

    strip.classList.toggle("readonly", !isHost);
    strip.innerHTML = items.map(s => {
      if (s.random) {
        return `
          <button type="button" class="stage-thumb st-random ${s.id === curSpec ? "active" : ""}" data-rstage="${escHtml(s.id)}" ${isHost ? "" : "disabled"}>
            <span class="st-dice">🎲</span>
            <span class="st-label">${escHtml(sName(s))}</span>
          </button>`;
      }
      const pixCls = s.pixelated ? "pixelated" : "";
      let thumbImg = "";
      if (s.thumb) {
        thumbImg = `<img class="${pixCls}" src="${assetUrl(s.thumb)}" alt="${escHtml(sName(s))}" />`;
      } else if (s.bg_b) {
        thumbImg = `<img class="${pixCls}" src="${assetUrl(s.bg_b)}" alt="${escHtml(sName(s))}" />${s.bg_a ? `<img class="st-fg ${pixCls}" src="${assetUrl(s.bg_a)}" alt="" />` : ""}`;
      } else if (s._thumbB64) {
        thumbImg = `<img src="${s._thumbB64}" alt="${escHtml(sName(s))}" />`;
      }
      const szTag = s.is_mod && s._sizeBytes ? `<span class="st-size-badge">${escHtml(fmtBytes(s._sizeBytes))}</span>` : "";
      return `
        <button type="button" class="stage-thumb ${s.id === curSpec ? "active" : ""}" data-rstage="${escHtml(s.id)}" ${isHost ? "" : "disabled"}>
          ${thumbImg}
          ${szTag}
          ${s.is_mod ? `<span class="st-mod-star">MOD</span>` : ""}
          <span class="st-label">${escHtml(sName(s))}</span>
        </button>`;
    }).join("");

    if (isHost) {
      strip.querySelectorAll("[data-rstage]").forEach(btn => {
        btn.addEventListener("click", async () => {
          playSfx("tick");
          const spec = btn.dataset.rstage;
          const payload = { stage_spec: spec };
          if (/^\d+$/.test(spec)) payload.stage = Number(spec);
          await updateOnlineRoom(payload);
        });
      });
    }
  }

  function renderInRoomView(d, curRoom, p) {
    const myPid = p?.player_id || "";
    const isHost = Boolean(myPid && curRoom.host_id === myPid);
    const isLegacy = isLegacyRoomServer(curRoom);
    const normSeats = (curRoom.seats || []).map(normalizeRoomSeat);
    const meSeat = normSeats.find(s => s.kind === "human" && s.player_id === myPid);
    const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
    const myMissing = (isHost || isLegacy)
      ? []
      : (curRoom.required_mods || []).filter(m => !localShas.has(String(m.sha256 || "").toLowerCase()));

    const legBanner = $("#roomLegacyBanner");
    if (legBanner) {
      legBanner.classList.toggle("hidden", !isLegacy);
      if (isLegacy && $("#roomLegacyBannerText")) {
        $("#roomLegacyBannerText").textContent = t("roomLegacyWarn", { url: d.server_url || "https://lobby.yyh-ai.com" });
      }
    }

    $("#curRoomTitle").textContent = curRoom.name;
    $("#curRoomLockIcon")?.classList.toggle("hidden", !curRoom.has_password);
    $("#curRoomInvite").textContent = `${t("roomInviteLabel", { code: curRoom.invite_code })} 📋`;
    $("#curRoomInvite").dataset.code = curRoom.invite_code;
    if ($("#curRoomRomBadge")) {
      $("#curRoomRomBadge").textContent = `ROM: ${curRoom.rom_crc32 || "—"}`;
    }

    // Host Mod Pool button
    const btnPool = $("#btnRoomModPool");
    if (btnPool) {
      btnPool.classList.toggle("hidden", !isHost || isLegacy);
      const pCnt = (curRoom.host_mod_pool || []).length;
      btnPool.textContent = pCnt > 0 ? t("roomBtnModPoolCount", { n: pCnt }) : t("roomBtnModPool");
    }

    // Ready button (for seated non-host humans)
    const btnReady = $("#btnRoomReady");
    if (btnReady) {
      const showReady = Boolean(meSeat && !isHost);
      btnReady.classList.toggle("hidden", !showReady);
      if (showReady) {
        if (myMissing.length > 0 && !meSeat.ready) {
          btnReady.disabled = true;
          btnReady.textContent = t("roomNeedSyncBeforeReady", { n: myMissing.length });
        } else {
          btnReady.disabled = false;
          btnReady.textContent = meSeat.ready ? t("roomBtnUnready") : t("roomBtnReady");
        }
      }
    }

    // Start button (Host only)
    const btnStart = $("#btnRoomStart");
    if (btnStart) {
      btnStart.classList.toggle("hidden", !isHost);
      if (isHost) {
        const hasOpen = normSeats.some(s => s.kind === "open");
        const unreadyHuman = normSeats.some(s =>
          s.kind === "human" && s.player_id !== curRoom.host_id && (!s.ready || (s.missing_shas || []).length > 0)
        );
        btnStart.disabled = hasOpen || unreadyHuman || Boolean(d.netplay?.running);
        btnStart.title = hasOpen ? t("roomStartBlockedOpen") : (unreadyHuman ? t("roomStartBlockedReady") : "");
      }
    }

    // Mode tabs (1v1 / 2v2 / 1v3 / ffa)
    const modeTabs = $("#roomModeTabs");
    const modeSig = `${curRoom.mode}|${isHost ? 1 : 0}|${isLegacy ? 1 : 0}|${state.lang}`;
    if (modeTabs && onlineState.lastRoomModeSig !== modeSig) {
      onlineState.lastRoomModeSig = modeSig;
      const modes = state.catalog?.modes || [
        { key: "1v1", zh: "1v1 单挑", en: "1v1 Duel" },
        { key: "2v2", zh: "2v2 组队", en: "2v2 Team" },
        { key: "1v3", zh: "1v3 魔王", en: "1v3 Boss" },
        { key: "ffa", zh: "4人混战",  en: "4P FFA" },
      ];
      const canSwitchMode = isHost && !isLegacy;
      modeTabs.innerHTML = modes.map(m => `
        <button type="button" class="mode-tab ${m.key === curRoom.mode ? "active" : ""}" data-rmode="${m.key}" ${canSwitchMode ? "" : "disabled"}>
          ${escHtml(state.lang === "en" ? m.en : m.zh)}
        </button>
      `).join("");
      if (canSwitchMode) {
        modeTabs.querySelectorAll("[data-rmode]").forEach(btn => {
          btn.addEventListener("click", async () => {
            if (btn.dataset.rmode === curRoom.mode) return;
            playSfx("confirm");
            await updateOnlineRoom({ mode: btn.dataset.rmode });
          });
        });
      }
    }

    // Format & Delay inline selects
    const selRtw = $("#selRoomRtw");
    if (selRtw) {
      selRtw.disabled = !isHost || isLegacy;
      if (document.activeElement !== selRtw) selRtw.value = String(curRoom.rounds_to_win || 2);
    }
    const selDelay = $("#selRoomDelay");
    if (selDelay) {
      selDelay.disabled = !isHost || isLegacy;
      if (document.activeElement !== selDelay) selDelay.value = String(curRoom.input_delay ?? 2);
    }

    // Host Quick Scenarios strip
    const scBar = $("#roomScenarioBar");
    if (scBar) {
      const scList = (isHost && !isLegacy) ? (ROOM_QUICK_SCENARIOS[curRoom.mode] || []) : [];
      scBar.classList.toggle("hidden", !isHost || isLegacy || !scList.length);
      if (isHost && !isLegacy && scList.length) {
        const scSig = `${curRoom.mode}|${state.lang}`;
        if (scBar.dataset.sig !== scSig) {
          scBar.dataset.sig = scSig;
          scBar.innerHTML = scList.map(sc => `<button type="button" class="sc-chip" data-rsc="${sc.id}">${escHtml(state.lang === "en" ? sc.en : sc.zh)}</button>`).join("");
          scBar.querySelectorAll("[data-rsc]").forEach(btn => {
            btn.addEventListener("click", async () => {
              const sc = scList.find(x => x.id === btn.dataset.rsc);
              if (!sc) return;
              playSfx("confirm");
              await updateOnlineRoom({ scenario_brains: sc.brains });
            });
          });
        }
      }
    }

    // Minimal Mod Sync Bar
    renderRoomModSyncBar(d, curRoom, isHost, myPid);

    // Arena Seats & Stage Dock
    renderRoomArena(d, curRoom, isHost, myPid, isLegacy);
    renderRoomStageDock(d, curRoom, isHost, isLegacy);

    // Spectators Strip
    const specs = curRoom.spectators || [];
    const specList = $("#roomSpecList");
    if (specList) {
      const chips = specs.length
        ? specs.map(sp => `<span class="room-spec-pill">${escHtml(sp.nickname)}${sp.player_id === curRoom.host_id ? " 👑" : ""}</span>`).join("")
        : `<span style="color:var(--text-muted);">${escHtml(t("roomSpecEmpty"))}</span>`;
      specList.innerHTML = `<strong>${escHtml(t("roomSpecTitle", { n: specs.length }))}</strong> ${chips}`;
    }
    $("#btnRoomGoSpec")?.classList.toggle("hidden", !meSeat || isLegacy);

    // Quick phrases & log
    const phrases = d.server_status?.quick_phrases || {};
    const qpBar = $("#quickPhraseBar");
    if (qpBar && qpBar.dataset.lang !== state.lang) {
      qpBar.dataset.lang = state.lang;
      qpBar.innerHTML = Object.entries(phrases).map(([k, v]) => `<button class="qp-btn" data-qp="${k}">${escHtml(state.lang === "en" ? (v.en || v.zh) : v.zh)}</button>`).join("");
      qpBar.querySelectorAll("[data-qp]").forEach(btn => {
        btn.addEventListener("click", async () => {
          await updateOnlineRoom({ quick_phrase: btn.dataset.qp });
        });
      });
    }
    const qlog = curRoom.quick_log || [];
    $("#roomQuickLog").innerHTML = qlog.length
      ? qlog.map(q => `<div><b>${escHtml(q.nickname)}:</b> ${escHtml(state.lang === "en" ? (q.en || q.zh) : q.zh)}</div>`).join("")
      : `<div class="empty-hint">${escHtml(t("roomQuickLogEmpty"))}</div>`;

    if (onlineState.modPoolOpen) {
      renderRoomModPoolModal();
    }
  }

  // ---- Host Curated Room Mod Pool Modal -------------------------------------
  function openRoomModPoolModal() {
    const curRoom = onlineState.data?.room;
    if (!curRoom) return;
    onlineState.modPoolOpen = true;
    onlineState.modPoolTab = "all";
    onlineState.modPoolSearch = "";
    onlineState.modPoolDraft = new Set((curRoom.host_mod_pool || []).map(m => `${m.type}:${m.id}`));
    if ($("#rmpSearch")) $("#rmpSearch").value = "";
    $("#rmpTabs")?.querySelectorAll(".mini-seg-btn").forEach(b => b.classList.toggle("active", b.dataset.rmptab === "all"));
    $("#roomModPoolModal")?.classList.remove("hidden");
    playSfx("confirm");
    renderRoomModPoolModal();
  }

  function closeRoomModPoolModal() {
    onlineState.modPoolOpen = false;
    $("#roomModPoolModal")?.classList.add("hidden");
  }

  function renderRoomModPoolModal() {
    const curRoom = onlineState.data?.room;
    const catalog = onlineState.data?.host_mod_catalog || [];
    const reqKeys = new Set((curRoom?.required_mods || []).map(m => `${m.type}:${m.id}`));
    // Ensure required mods are always checked in draft
    reqKeys.forEach(k => onlineState.modPoolDraft.add(k));

    const q = onlineState.modPoolSearch.trim().toLowerCase();
    const filtered = catalog.filter(c => {
      if (onlineState.modPoolTab !== "all" && c.type !== onlineState.modPoolTab) return false;
      if (q && !`${c.name} ${c.id} ${c.author}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const listEl = $("#rmpList");
    if (!filtered.length) {
      listEl.innerHTML = `<div class="empty-hint">${escHtml(t("rmpEmpty"))}</div>`;
    } else {
      listEl.innerHTML = filtered.map(c => {
        const key = `${c.type}:${c.id}`;
        const locked = reqKeys.has(key);
        const checked = locked || onlineState.modPoolDraft.has(key);
        let thumbHtml = `<span>${c.type === "stage" ? "🏯" : "⚡"}</span>`;
        if (c.type === "char") {
          const lf = state.fighterMap[`mod:${c.id}`];
          if (lf?.portrait_url) thumbHtml = `<img src="${assetUrl(lf.portrait_url)}" alt="" />`;
        } else {
          const ls = (state.stages || []).find(s => s.id === `stage_mod:${c.id}`);
          if (ls?.thumb) thumbHtml = `<img src="${assetUrl(ls.thumb)}" alt="" />`;
          else if (ls?.bg_b) thumbHtml = `<img src="${assetUrl(ls.bg_b)}" alt="" />`;
        }
        const kindTag = c.type === "stage"
          ? `<span class="tag-cyan">${escHtml(t("roomModStageTag"))}</span>`
          : `<span class="m-tag">${escHtml(c.project_kind === "vanilla_mod" ? t("modKindSkill") : t("modKindChar"))}</span>`;
        return `
          <label class="rmp-item ${checked ? "checked" : ""} ${locked ? "locked" : ""}">
            <input type="checkbox" data-rmp-key="${escHtml(key)}" ${checked ? "checked" : ""} ${locked ? "disabled" : ""} />
            <div class="rmp-thumb">${thumbHtml}</div>
            <div class="rmp-info">
              <div class="rmp-name">${escHtml(c.name || c.id)} ${kindTag} ${locked ? `<span class="tag-amber">${escHtml(t("rmpLockedReq"))}</span>` : ""}</div>
              <div class="rmp-meta">${escHtml(fmtBytes(c.size_bytes || 0))} · ${escHtml(c.author || "Community")} · ${escHtml(c.id)}</div>
            </div>
          </label>
        `;
      }).join("");

      listEl.querySelectorAll("input[data-rmp-key]").forEach(chk => {
        chk.addEventListener("change", () => {
          const key = chk.dataset.rmpKey;
          if (chk.checked) onlineState.modPoolDraft.add(key);
          else onlineState.modPoolDraft.delete(key);
          playSfx("tick");
          renderRoomModPoolModal();
        });
      });
    }

    $("#rmpSummary").textContent = t("rmpSummaryTxt", { sel: onlineState.modPoolDraft.size, req: reqKeys.size });
  }

  // ---- Password Modal for Private Rooms -------------------------------------
  function openRoomPwdModal(roomId, roomName, asSpectator) {
    onlineState.pwdJoinTarget = { room_id: roomId, room_name: roomName, as_spectator: Boolean(asSpectator) };
    if ($("#rpwdRoomName")) $("#rpwdRoomName").textContent = `${t("rpwdTitle")} · ${roomName || ""}`;
    if ($("#rpwdInput")) {
      $("#rpwdInput").value = "";
      setTimeout(() => $("#rpwdInput")?.focus(), 40);
    }
    $("#roomPwdModal")?.classList.remove("hidden");
    playSfx("tick");
  }

  function closeRoomPwdModal() {
    onlineState.pwdJoinTarget = null;
    $("#roomPwdModal")?.classList.add("hidden");
  }

  async function joinOnlineRoom(opts) {
    const res = await apiPost("/api/v1/online/rooms/join", {
      ...opts,
      fighter_id: onlineState.selectedRoomFighter || 4,
    });
    if (res.ok) {
      onlineState.stateSeq++;
      onlineState.autoSyncAttemptedShas.clear();
      if (onlineState.data && res.room) {
        onlineState.data.room = res.room;
        try { renderOnlineView(); } catch (_) {}
      }
      playSfx("confirm");
      toast(t("toastRoomJoined"));
      refreshOnlineState(true, true);
    } else {
      toast(t("toastRoomJoinFail", { err: trErr(res.error) }), 4500);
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
        toast(t("toastOnlineNickCopied", { nick }));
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
          onlineState.lastRkError = t("toastRkQueueFail", { err: trErr(res.error) || t("unknownError") });
          renderOnlineView();
        }
      } catch (err) {
        onlineState.busyAction = "";
        onlineState.lastRkError = t("toastRkNetErr", { err: err.message });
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
        onlineState.lastRkError = t("toastRkCancelFail", { err: err.message });
        renderOnlineView();
      }
    });

    $("#btnToggleCreateRoom")?.addEventListener("click", () => {
      const dr = $("#createRoomDrawer");
      dr?.classList.toggle("hidden");
      if (dr && !dr.classList.contains("hidden")) {
        setTimeout(() => $("#inpRoomName")?.focus(), 40);
      }
      playSfx("tick");
    });

    const submitCreateRoom = async () => {
      await withButtonBusy($("#btnCreateRoom"), t("busyCreating"), async () => {
        const delay = Number(state.settings?.netplay_input_delay ?? 2);
        const res = await apiPost("/api/v1/online/rooms/create", {
          name: $("#inpRoomName").value.trim() || t("roomNameDefault"),
          password: $("#inpRoomPwd").value.trim(),
          input_delay: delay,
        });
        if (res.ok) {
          $("#createRoomDrawer")?.classList.add("hidden");
          if ($("#inpRoomPwd")) $("#inpRoomPwd").value = "";
          onlineState.stateSeq++;
          onlineState.autoSyncAttemptedShas.clear();
          if (onlineState.data && res.room) {
            onlineState.data.room = res.room;
            try { renderOnlineView(); } catch (_) {}
          }
          playSfx("confirm");
          toast(t("toastRoomCreated", { code: res.room?.invite_code || "" }));
          refreshOnlineState(true, true);
        } else {
          toast(t("toastRoomCreateFail", { err: trErr(res.error) }), 4000);
        }
      });
    };
    $("#btnCreateRoom")?.addEventListener("click", submitCreateRoom);
    $("#inpRoomName")?.addEventListener("keydown", (e) => { if (e.key === "Enter") submitCreateRoom(); });
    $("#inpRoomPwd")?.addEventListener("keydown", (e) => { if (e.key === "Enter") submitCreateRoom(); });

    $("#curRoomInvite")?.addEventListener("click", () => {
      const code = $("#curRoomInvite")?.dataset.code;
      if (code && navigator.clipboard) {
        navigator.clipboard.writeText(code).catch(() => {});
        toast(t("toastRoomInviteCopied", { code }));
      }
    });

    $("#btnJoinInvite")?.addEventListener("click", () => {
      const code = $("#inpInviteCode").value.trim().toUpperCase();
      if (!code) return toast(t("toastRoomEnterCode"));
      withButtonBusy($("#btnJoinInvite"), t("busyJoining"), () =>
        joinOnlineRoom({ invite_code: code, password: $("#inpJoinPwd").value.trim(), as_spectator: false })
      );
    });
    $("#btnSpecInvite")?.addEventListener("click", () => {
      const code = $("#inpInviteCode").value.trim().toUpperCase();
      if (!code) return toast(t("toastRoomEnterCode"));
      withButtonBusy($("#btnSpecInvite"), t("busyEntering"), () =>
        joinOnlineRoom({ invite_code: code, password: $("#inpJoinPwd").value.trim(), as_spectator: true })
      );
    });

    $("#btnRoomReady")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnRoomReady"), t("busyUpdating"), async () => {
        const cur = onlineState.data?.room;
        const pid = onlineState.data?.player?.player_id;
        const me = (cur?.seats || []).map(normalizeRoomSeat).find(s => s.kind === "human" && s.player_id === pid);
        playSfx("tick");
        await updateOnlineRoom({ ready: !(me?.ready) });
      });
    });
    $("#btnStartLocalTestSrv")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnStartLocalTestSrv"), t("roomLegacyStarting"), async () => {
        const stRes = await apiPost("/api/v1/online/server/start_local", {});
        if (!stRes.ok) {
          toast(`⚠ ${trErr(stRes.error)}`, 4500);
          return;
        }
        const localUrl = stRes.server_url || "http://127.0.0.1:19990";
        if ($("#inputOnlineServer")) $("#inputOnlineServer").value = localUrl;
        await doOnlineConnect(true);
        toast(t("roomLegacySwitched"), 4500);
      });
    });
    $("#selRoomRtw")?.addEventListener("change", async (e) => {
      if (!onlineState.data?.room) return;
      playSfx("tick");
      await updateOnlineRoom({ rounds_to_win: Number(e.target.value || 2) });
    });
    $("#selRoomDelay")?.addEventListener("change", async (e) => {
      if (!onlineState.data?.room) return;
      playSfx("tick");
      await updateOnlineRoom({ input_delay: Number(e.target.value ?? 2) });
    });
    $("#btnRoomGoSpec")?.addEventListener("click", async () => {
      playSfx("tick");
      await updateOnlineRoom({ move_to_spectator: true });
    });
    $("#btnRoomModPool")?.addEventListener("click", openRoomModPoolModal);
    $("#btnRoomModPoolQuick")?.addEventListener("click", openRoomModPoolModal);

    // Minimal Mod Sync Bar events
    $("#chkAutoSyncSmallMods")?.addEventListener("change", (e) => {
      onlineState.autoSyncSmallMods = Boolean(e.target.checked);
      try { localStorage.setItem("yyh_room_autosync_small", onlineState.autoSyncSmallMods ? "1" : "0"); } catch {}
      onlineState.autoSyncAttemptedShas.clear();
      playSfx("tick");
      renderOnlineView();
    });
    $("#btnRoomSyncMods")?.addEventListener("click", () => {
      const d = onlineState.data;
      const curRoom = d?.room;
      if (!curRoom) return;
      const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
      const missing = (curRoom.required_mods || []).filter(m => !localShas.has(String(m.sha256 || "").toLowerCase()));
      triggerRoomModSync(missing);
    });
    $("#btnRoomModSyncRetry")?.addEventListener("click", () => {
      const d = onlineState.data;
      const curRoom = d?.room;
      if (!curRoom) return;
      const localShas = new Set((d.local_mod_shas || []).map(x => String(x).toLowerCase()));
      const missing = (curRoom.required_mods || []).filter(m => !localShas.has(String(m.sha256 || "").toLowerCase()));
      onlineState.autoSyncAttemptedShas.clear();
      triggerRoomModSync(missing);
    });
    $("#btnRoomModSyncCancel")?.addEventListener("click", async () => {
      await apiPost("/api/v1/online/rooms/mods/cancel", {});
      playSfx("tick");
      refreshOnlineState(true);
    });

    // Host Curated Mod Pool Modal events
    $("#rmpClose")?.addEventListener("click", closeRoomModPoolModal);
    $("#rmpBtnCancel")?.addEventListener("click", closeRoomModPoolModal);
    $("#roomModPoolModal")?.addEventListener("click", (e) => { if (e.target.id === "roomModPoolModal") closeRoomModPoolModal(); });
    $("#rmpTabs")?.querySelectorAll(".mini-seg-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        onlineState.modPoolTab = btn.dataset.rmptab || "all";
        $("#rmpTabs").querySelectorAll(".mini-seg-btn").forEach(b => b.classList.toggle("active", b === btn));
        playSfx("tick");
        renderRoomModPoolModal();
      });
    });
    $("#rmpSearch")?.addEventListener("input", (e) => {
      onlineState.modPoolSearch = e.target.value || "";
      renderRoomModPoolModal();
    });
    $("#rmpBtnClear")?.addEventListener("click", () => {
      const curRoom = onlineState.data?.room;
      const reqKeys = new Set((curRoom?.required_mods || []).map(m => `${m.type}:${m.id}`));
      onlineState.modPoolDraft = new Set(reqKeys);
      playSfx("tick");
      renderRoomModPoolModal();
    });
    $("#rmpBtnSave")?.addEventListener("click", async () => {
      const keys = Array.from(onlineState.modPoolDraft).map(k => {
        const idx = k.indexOf(":");
        return { type: k.slice(0, idx), id: k.slice(idx + 1) };
      });
      await withButtonBusy($("#rmpBtnSave"), t("busyUpdating"), async () => {
        const res = await updateOnlineRoom({ pool_mod_keys: keys });
        if (res.ok) {
          playSfx("confirm");
          closeRoomModPoolModal();
        }
      });
    });

    // Password Prompt Modal events
    $("#rpwdClose")?.addEventListener("click", closeRoomPwdModal);
    $("#rpwdBtnCancel")?.addEventListener("click", closeRoomPwdModal);
    $("#roomPwdModal")?.addEventListener("click", (e) => { if (e.target.id === "roomPwdModal") closeRoomPwdModal(); });
    const submitPwdJoin = async () => {
      const tgt = onlineState.pwdJoinTarget;
      if (!tgt) return;
      const pwd = ($("#rpwdInput")?.value || "").trim();
      closeRoomPwdModal();
      await joinOnlineRoom({ room_id: tgt.room_id, password: pwd, as_spectator: tgt.as_spectator });
    };
    $("#rpwdBtnConfirm")?.addEventListener("click", submitPwdJoin);
    $("#rpwdInput")?.addEventListener("keydown", (e) => { if (e.key === "Enter") submitPwdJoin(); });

    $("#btnRoomLeave")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnRoomLeave"), t("busyLeaving"), async () => {
        syncRoomFastPoller(false);
        closeRoomModPoolModal();
        await apiPost("/api/v1/online/rooms/leave", {});
        onlineState.stateSeq++;
        await refreshOnlineState(true);
      });
    });
    $("#btnRoomStart")?.addEventListener("click", async () => {
      await withButtonBusy($("#btnRoomStart"), t("busyStarting"), async () => {
        const res = await apiPost("/api/v1/online/rooms/start", {});
        if (res.ok) {
          if (res.match?.match_id) onlineState.launchedMatchIds.add(res.match.match_id);
          playSfx("fight");
          onlineState.stateSeq++;
          refreshOnlineState(true);
        } else {
          toast(t("toastRoomStartFail", { err: trErr(res.error) }), 4000);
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
        state.gamepads = mergeGamepadsWithWebApi(res.gamepads || {});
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
          if (eta) metaParts.push(t("dlEta", { eta }));
          if (Number(dl.mirror_total || 1) > 1) {
            metaParts.push(`${t("dlMirrorProgress", { idx: dl.mirror_idx || 1, total: dl.mirror_total })}${dl.host ? ` · ${dl.host}` : ""}`);
          } else if (dl.host) {
            metaParts.push(dl.host);
          }

          if (dl.stage === "installing" || dl.stage === "verifying") {
            $("#dlText").textContent = dl.stage === "verifying"
              ? t("dlVerifying", { title: dl.title })
              : t("dlInstalling", { title: dl.title });
            $("#dlFill").style.width = "100%";
          } else if (dl.stage === "retrying" || dl.stage === "failover") {
            $("#dlText").textContent = t("dlRetrying", { title: dl.title, msg: trErr(dl.status_msg) || t("dlRetryingFallback") });
            $("#dlFill").style.width = `${Math.max(0, Math.min(100, Number(dl.pct) || 0))}%`;
          } else if (dl.stage === "connecting") {
            $("#dlText").textContent = t("dlConnectingStage", { title: dl.title, resume: dl.resumed ? ` ${t("dlResumeTag")}` : "" });
            $("#dlFill").style.width = `${Math.max(0, Math.min(100, Number(dl.pct) || 0))}%`;
          } else {
            const resumeTag = dl.resumed ? `${t("dlResumeTag")} ` : "";
            $("#dlText").textContent = t("dlDownloadingStage", { resume: resumeTag, title: dl.title, pct: dl.pct || 0 });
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
              toast(t("toastDlInstalled", { title: dl.title }), 4500);
              refreshModsFromDisk(true);
            } else if (dl.error) {
              lastDlReportedJobId = jid;
              toast(t("toastDlFailed", { err: trErr(dl.error) }), 5500);
            }
          }
          if (errBar) {
            const showErr = Boolean(dl.error && jid > 0 && jid !== state.dlDismissedJobId && !dl.done);
            errBar.classList.toggle("hidden", !showErr);
            if (showErr) {
              const errTxt = $("#dlErrText");
              if (errTxt) errTxt.textContent = t("dlErrBanner", { title: dl.title || "Mod", err: trErr(dl.error) });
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
    I18N_MOD.applyDom(state.lang);
    $("#langZh").classList.toggle("active", state.lang === "zh");
    $("#langEn").classList.toggle("active", state.lang === "en");
    if (state.activeTab.startsWith("studio:")) {
      const sk = state.activeTab.split(":")[1];
      $("#stTbName").textContent = studioName(sk);
    }
    desktop?.setStudioLang?.(state.lang);
    renderRomPill();
    renderBattleView();
    renderModsView();
    renderControlsView();
    renderReplaysView();
    renderSettingsView();
    renderOnlineView();
    renderShortcutUi();
    if (state.updateModalOpen) renderUpdateModal();
    if (!$("#charModal")?.classList.contains("hidden") && state.activeCharSlot !== null) {
      const meta = state.catalog?.team_meta?.[state.settings.mode]?.[String(state.activeCharSlot)];
      if (meta) $("#cmSeatPill").textContent = state.lang === "en" ? meta.en : meta.zh;
      renderCharGrid();
      const curId = state.settings.roster_by_mode[state.settings.mode][String(state.activeCharSlot)].char_id;
      updateCharPreview(getFighter(curId));
    }
  }

  // ---- 14a. Native Windows Icon Shortcut UI (Strategy A) --------------------
  function renderShortcutUi() {
    const info = state.shortcut;
    const supported = Boolean(info?.supported && desktop?.createDesktopShortcut);
    const tbBtn = $("#btnDesktopShortcut");
    const setRow = $("#shortcutSetRow");
    if (!supported) {
      tbBtn?.classList.add("hidden");
      setRow?.classList.add("hidden");
      $("#shortcutPrompt")?.classList.add("hidden");
      return;
    }

    const en = state.lang === "en";
    const name = info.name || "YYH-AI 3.0";
    const desktopReady = Boolean(info.desktopExists && info.desktopUpToDate);
    const desktopExists = Boolean(info.desktopExists);

    if (tbBtn) {
      tbBtn.classList.remove("hidden");
      tbBtn.classList.toggle("shortcut-ready", desktopReady);
      if (desktopReady) {
        tbBtn.title = en
          ? `Desktop shortcut "${name}" is ready (click to refresh)`
          : `桌面快捷方式「${name}」已就绪（点击可刷新修复）`;
      } else if (desktopExists) {
        tbBtn.title = en
          ? `Refresh desktop shortcut "${name}" to match current folder`
          : `刷新桌面快捷方式「${name}」以指向当前目录`;
      } else {
        tbBtn.title = en
          ? `Create "${name}" desktop shortcut with icon`
          : `一键创建「${name}」带图标桌面快捷方式`;
      }
    }

    if (setRow) {
      setRow.classList.remove("hidden");
      const titleEl = $("#srShortcutTitle");
      const descEl = $("#srShortcutDesc");
      const deskBtn = $("#btnSetDesktopShortcut");
      const rootBtn = $("#btnSetRevealRootShortcut");
      if (titleEl) {
        titleEl.textContent = en
          ? `Icon Launcher Shortcut (${name})`
          : `带图标启动快捷方式 (${name})`;
      }
      if (descEl) {
        if (en) {
          const rootTag = info.rootExists ? `Folder "${name}" ready` : `Folder shortcut pending`;
          const deskTag = desktopReady ? " · Desktop created ✓" : (desktopExists ? " · Desktop outdated" : " · Not on Desktop yet");
          descEl.textContent = `${rootTag}${deskTag} — launches Electron directly with icon & zero black console flash; right-click taskbar icon to pin.`;
        } else {
          const rootTag = info.rootExists ? `根目录「${name}」已就绪` : `根目录快捷方式待生成`;
          const deskTag = desktopReady ? " · 桌面已创建 ✓" : (desktopExists ? " · 桌面路径待刷新" : " · 桌面暂未创建");
          descEl.textContent = `${rootTag}${deskTag}。双击直启无黑框 .bat，搬移目录自动修复，也支持右键任务栏图标固定。`;
        }
      }
      if (deskBtn) {
        deskBtn.textContent = desktopReady
          ? (en ? "↻ Refresh Desktop Shortcut" : "↻ 刷新桌面快捷方式")
          : (en ? "📌 Create Desktop Shortcut" : "📌 创建桌面快捷方式");
      }
      if (rootBtn) {
        rootBtn.textContent = en ? "📂 Show Folder Shortcut" : "📂 定位目录快捷方式";
      }
    }

    const spTitle = $("#spTitle");
    const spDesc = $("#spDesc");
    const spCreate = $("#btnSpCreate");
    const spDismiss = $("#btnSpDismiss");
    if (spTitle) {
      spTitle.textContent = en
        ? `Create "${name}" desktop shortcut?`
        : `创建「${name}」带图标桌面快捷方式？`;
    }
    if (spDesc) {
      spDesc.textContent = en
        ? `A direct-launch icon shortcut is ready in the app folder (no .bat console window). Add one to your Desktop too?`
        : `解压目录内已自动生成带图标启动入口（直启无黑框 .bat），是否同步发送到桌面？`;
    }
    if (spCreate) {
      spCreate.textContent = en ? "📌 Add to Desktop" : "📌 一键创建到桌面";
    }
    if (spDismiss) {
      spDismiss.textContent = en ? "Not now" : "暂不";
    }
  }

  async function refreshShortcutState() {
    if (!desktop?.getShortcutStatus) return null;
    try {
      state.shortcut = await desktop.getShortcutStatus();
      renderShortcutUi();
      return state.shortcut;
    } catch (_) {
      return null;
    }
  }

  function dismissShortcutPrompt(reason = "dismissed") {
    try { localStorage.setItem(SHORTCUT_PROMPT_KEY, reason); } catch (_) {}
    $("#shortcutPrompt")?.classList.add("hidden");
  }

  function maybeShowShortcutPrompt() {
    const info = state.shortcut;
    if (!info?.supported || info.desktopExists) return;
    if (state.activeTab.startsWith("studio:") || state.updateModalOpen) return;
    let pref = "";
    try { pref = localStorage.getItem(SHORTCUT_PROMPT_KEY) || ""; } catch (_) {}
    if (pref) return;
    renderShortcutUi();
    $("#shortcutPrompt")?.classList.remove("hidden");
  }

  async function handleCreateDesktopShortcut() {
    if (!desktop?.createDesktopShortcut) return;
    const en = state.lang === "en";
    const res = await desktop.createDesktopShortcut();
    if (res?.status) state.shortcut = res.status;
    renderShortcutUi();
    if (res?.ok) {
      dismissShortcutPrompt("created");
      playSfx("confirm");
      const name = state.shortcut?.name || "YYH-AI 3.0";
      toast(
        en
          ? `✅ Desktop shortcut "${name}" created (direct icon launch, no .bat flash)`
          : `✅ 已在桌面创建「${name}」带图标快捷方式（双击直启无黑框）`,
        3600
      );
    } else {
      toast(`⚠ ${res?.error || (en ? "Failed to create desktop shortcut" : "创建桌面快捷方式失败")}`, 4000);
    }
  }

  async function handleRevealRootShortcut() {
    if (!desktop?.revealRootShortcut) return;
    playSfx("tick");
    const res = await desktop.revealRootShortcut();
    if (res?.status) {
      state.shortcut = res.status;
      renderShortcutUi();
    }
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

    async function writeTextToClipboardSafe(txt) {
      if (navigator.clipboard) {
        try { await navigator.clipboard.writeText(txt); return true; } catch {}
      }
      try {
        const ta = document.createElement("textarea");
        ta.value = txt;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(ta);
        return Boolean(ok);
      } catch {
        return false;
      }
    }

    async function copyStudioQuickPrompt(studioKey) {
      const en = state.lang === "en";
      // 1. Primary path: delegate directly to the active Studio's unified copy pipeline (guarantees 100% parity with Home / Topbar / Preview!)
      if (desktop?.copyStudioPrompt) {
        try {
          const r = await desktop.copyStudioPrompt(studioKey);
          if (r && r.ok && r.prompt) {
            let copied = Boolean(r.copied);
            if (!copied) {
              copied = await writeTextToClipboardSafe(r.prompt);
            }
            if (copied) {
              playSfx("confirm");
              toast(t("toastPromptCopied", { name: studioName(studioKey) }));
              return;
            }
            toast(
              en
                ? "Clipboard blocked — full task opened in Studio for manual copy (not copied yet)"
                : "剪贴板被系统拒绝，已在当前工坊展开完整任务供手动复制（尚未复制成功）",
              4200
            );
            return;
          }
          if (r && r.blocked) {
            toast(`⚠️ ${r.message || (en ? "Please confirm target or resolve conflict in the active Studio first." : "请先在当前工坊确认目标或处理提示后再复制。")}`, 4200);
            return;
          }
          if (r && r.error && r.error !== "copy_hook_missing") {
            toast(`⚠️ ${r.message || r.error}`, 4200);
            return;
          }
        } catch {}
      }

      // 2. Fallback: read full live context via IPC; NEVER silently force local mode or blank goal if context is unavailable (E06)!
      let ctx = null;
      let realBase = getStudioBaseUrl(studioKey);
      if (desktop?.getStudioContext) {
        try {
          const r = await desktop.getStudioContext(studioKey);
          if (r?.url) realBase = String(r.url).replace(/\/+$/, "");
          if (r?.ok && r.context) ctx = r.context;
        } catch {}
      }
      if (!ctx) {
        toast(
          en
            ? `Cannot read active draft from ${studioName(studioKey)} yet — please click Copy inside the Studio page instead.`
            : `暂无法读取「${studioName(studioKey)}」当前草稿，请直接在工坊页面内点击复制任务（未擅自切换目标）。`,
          4200
        );
        return;
      }

      const targetStudio = ctx.studio || studioKey;
      const route = ctx.route || (targetStudio === "stage" ? "stage" : (targetStudio === "hd" ? "hd_skin" : (ctx.project_id ? "continue" : "vanilla_tuning")));
      const apiBase = ctx.studio_url || realBase;
      try {
        const resp = await fetch(`${apiBase}/api/v1/task/build`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            studio: targetStudio,
            route,
            project_mode: ctx.project_mode || "",
            lang: ctx.lang || (state.lang === "en" ? "en" : "zh"),
            agent_mode: ctx.agent_mode || "local",
            studio_url: apiBase,
            project: {
              id: ctx.project_id || "",
              name: ctx.project_name || "",
              project_kind: ctx.project_kind || "",
              revision: ctx.revision || "",
              is_example: Boolean(ctx.is_example),
            },
            source_reference: ctx.source_reference || undefined,
            selection: ctx.selection || {},
            target_locked: Boolean(ctx.target_locked),
            target_confirmed: Boolean(ctx.target_confirmed),
            target_aspect: ctx.target_aspect || "",
            goal: ctx.goal || "",
            preserve: ctx.preserve || "",
            mechanics: Array.isArray(ctx.mechanics) ? ctx.mechanics : [],
            previous_round: ctx.previous_round || undefined,
          }),
        });
        const j = await resp.json();
        if (!resp.ok || !j?.ok || !j.prompt) {
          toast(en ? "Task builder failed — draft preserved, nothing copied." : "任务构建失败，草稿已保留（未发送默认任务）。", 4200);
          return;
        }
        const ok = await writeTextToClipboardSafe(j.prompt);
        if (ok) {
          playSfx("confirm");
          toast(t("toastPromptCopied", { name: studioName(studioKey) }));
        } else {
          toast(t("toastPromptFail"), 4200);
        }
      } catch {
        toast(en ? "Studio task service unreachable — please retry inside the Studio." : "无法连接当前工坊任务服务，请稍后重试（未发送默认任务）。", 4200);
      }
    }

    // Listen for safe cross-studio handoff events from main process (C02/C03)
    if (desktop?.onStudioSwitchTab) {
      desktop.onStudioSwitchTab((payload) => {
        const sk = payload?.studio;
        if (["character", "hd", "stage"].includes(sk)) {
          switchTab(`studio:${sk}`);
        }
      });
    }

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
      toast(t("toastStudioClosed", { name: studioName(k) }));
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
        toast(`⚠ ${trErr(res.error) || t("toastSaveFail")}`);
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
      if (!desktop?.pickRomFile) { toast(t("toastRomNeedElectron")); return; }
      const filePath = await desktop.pickRomFile(state.lang);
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
        toast(t("toastRomImported", { name: res.rom.name, crc: res.rom.crc32 }));
      } else {
        toast(`⚠ ${trErr(res.error) || t("toastRomVerifyFail")}`);
      }
    }
    $("#btnRomPill").addEventListener("click", triggerRomImport);
    $("#btnBannerImportRom")?.addEventListener("click", triggerRomImport);
    $("#btnRkImportRom")?.addEventListener("click", triggerRomImport);
    $("#onlineRomBadge")?.addEventListener("click", triggerRomImport);

    // Language & Sound
    const onSwitchLang = (nextLang) => {
      state.lang = nextLang;
      state.settings.lang = nextLang;
      playSfx("tick");
      persistSettings(true);
      applyLang();
      if (state.activeTab === "replays") loadReplays();
    };
    $("#langZh").addEventListener("click", () => onSwitchLang("zh"));
    $("#langEn").addEventListener("click", () => onSwitchLang("en"));
    $("#btnSfx").addEventListener("click", () => {
      state.sfx = !state.sfx;
      $("#btnSfx").classList.toggle("active", state.sfx);
      $("#sfxWaves").style.opacity = state.sfx ? "1" : "0.18";
      if (state.sfx) playSfx("tick");
    });
    $("#btnQuickHelp").addEventListener("click", () => switchTab("settings"));
    $("#btnDesktopShortcut")?.addEventListener("click", handleCreateDesktopShortcut);
    $("#btnSetDesktopShortcut")?.addEventListener("click", handleCreateDesktopShortcut);
    $("#btnSetRevealRootShortcut")?.addEventListener("click", handleRevealRootShortcut);
    $("#btnSpCreate")?.addEventListener("click", handleCreateDesktopShortcut);
    $("#btnSpDismiss")?.addEventListener("click", () => { playSfx("tick"); dismissShortcutPrompt("dismissed"); });
    $("#btnSpClose")?.addEventListener("click", () => { playSfx("tick"); dismissShortcutPrompt("dismissed"); });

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
      const res = await apiPost("/api/v1/battle/start", { client_pads: state.gamepads });
      if (res.ok) {
        state.battle = res.battle;
        renderDock();
        toast(t("toastBattleStarting"));
      } else {
        toast(`⚠ ${trErr(res.error) || t("toastBattleStartFail")}`, 4000);
      }
    });
    const btnStartVanilla = $("#btnStartVanilla");
    if (btnStartVanilla) {
      btnStartVanilla.addEventListener("click", async () => {
        playSfx("fight");
        await flushPendingSettings();
        const res = await apiPost("/api/v1/battle/start", { compat_manual: true, client_pads: state.gamepads });
        if (res.ok) {
          state.battle = res.battle;
          renderDock();
          toast(t("toastVanillaStarting"));
        } else {
          toast(`⚠ ${trErr(res.error) || t("toastGameStartFail")}`, 4000);
        }
      });
    }
    $("#btnStopBattle").addEventListener("click", async () => {
      playSfx("tick");
      const res = await apiPost("/api/v1/battle/stop", {});
      if (res.ok) {
        state.battle = res.battle;
        renderDock();
        toast(t("toastBattleStopped"));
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
      const fp = await desktop?.pickModFile(state.lang);
      if (!fp) return;
      toast(t("toastModImporting"));
      const res = await apiPost("/api/v1/mods/import", { path: fp });
      if (res.ok) {
        state.mods = res.mods;
        state.fighters = res.fighters;
        state.fighterMap = Object.fromEntries(res.fighters.map(f => [f.id, f]));
        state.stages = res.stages;
        playSfx("confirm");
        renderModsView();
        renderBattleView();
        toast(t("toastModImported", { name: res.info?.name || res.info?.id || "Mod" }));
      } else {
        toast(t("toastModImportFail", { err: trErr(res.error) }), 4000);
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
        toast(t("toastSubAdded"));
        fetchCommunitySubs({ silent: false, force: true });
      } else {
        toast(`⚠ ${trErr(res.error)}`);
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
        toast(clean ? t("toastProxySaved", { proxy: clean }) : t("toastProxyCleared"));
      } else {
        toast(`⚠ ${trErr(res.error) || t("toastProxyInvalid")}`, 5000);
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
      toast(t("toastSubBrowserDl"), 5000);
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
          $("#rebindHint").textContent = t("ctrlListenPad", { act });
          startPadButtonListen(act);
        } else {
          $("#rebindHint").textContent = t("ctrlListenKb", { act });
        }
        renderControlsView();
      });
    });
    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (!$("#charModal").classList.contains("hidden")) { closeCharModal(); return; }
        if ($("#roomModPoolModal") && !$("#roomModPoolModal").classList.contains("hidden")) { closeRoomModPoolModal(); return; }
        if ($("#roomPwdModal") && !$("#roomPwdModal").classList.contains("hidden")) { closeRoomPwdModal(); return; }
        if (state.listeningAct) {
          state.listeningAct = null;
          stopPadCapture();
          $("#rebindHint").textContent = t("ctrlListenCanceled");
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
        const disp = formatKbDisplay(tok);
        $("#rebindHint").textContent = t("ctrlSavedKb", { act: boundAct, key: disp });
        toast(t("toastKbBound", { act: boundAct, key: disp }));
        renderControlsView();
      }
    });

    $("#btnPresetWasd").addEventListener("click", () => {
      state.settings.custom_kb = { ...state.catalog.kb_presets.wasd };
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast(t("toastPresetWasd"));
    });
    $("#btnPresetArrows").addEventListener("click", () => {
      state.settings.custom_kb = { ...state.catalog.kb_presets.arrows };
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast(t("toastPresetArrows"));
    });
    $("#btnPresetKb2Num").addEventListener("click", () => {
      state.settings.custom_kb2 = { ...state.catalog.kb_presets.kb2_numpad };
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast(t("toastPresetKb2Num"));
    });
    $("#btnPresetPadDef").addEventListener("click", () => {
      state.settings.custom_pad = JSON.parse(JSON.stringify(state.catalog.pad_presets.default));
      state.settings.custom_pad_overrides = {};
      playSfx("confirm"); persistSettings(true); renderControlsView(); toast(t("toastPresetPadDef"));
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
        toast(t("toastZoomSet", { z: state.settings.zoom }));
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
        toast(t("toastNetDelaySet", { nd: state.settings.netplay_input_delay }));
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
      toast(`⚠ ${trErr(res.error) || t("toastUpdStartFail")}`);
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
        if (cfg.platform === "darwin") {
          document.body.classList.add("is-macos");
        }
      } else {
        const qs = new URLSearchParams(location.search);
        API_BASE = qs.get("api") || "http://127.0.0.1:19930";
        API_TOKEN = qs.get("token") || "";
        const ql = String(qs.get("lang") || "").toLowerCase();
        if (ql === "en" || ql === "zh") cliDefaultLang = ql;
      }
      if (cliDefaultLang) {
        state.lang = cliDefaultLang;
        window.YYH_I18N?.applyDom(state.lang);
      }

      const logoUrl = assetUrl("/assets/app_icon.png");
      $("#tbLogo").src = logoUrl;
      if ($("#spIcon")) $("#spIcon").src = logoUrl;

      const data = await apiGet("/api/v1/bootstrap");
      if (!data.ok) throw new Error(data.error || "Bootstrap failed");

      state.version = data.version;
      state.assetRev = data.asset_rev || 1;
      state.settings = data.settings;
      state.lang = cliDefaultLang || data.settings.lang || "zh";
      const needSyncLang = Boolean(cliDefaultLang && state.settings && state.settings.lang !== state.lang);
      if (needSyncLang) {
        state.settings.lang = state.lang;
      }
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
      if (needSyncLang) {
        persistSettings(true);
      }
      renderStudioDots();
      renderControlsView();
      startStatusPoller();
      await refreshShortcutState();
      setTimeout(maybeShowShortcutPrompt, 1500);
    } catch (err) {
      $("#statusOrb").className = "status-orb error";
      $("#statusMain").textContent = t("dockBootFail", { err: err.message });
      console.error(err);
    }
  }

  boot();
})();
