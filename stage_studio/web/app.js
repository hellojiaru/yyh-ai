/* YYH Stage Studio v1.0 — Interactive Dual-Plane HD-2D & Terrain Gimmick Web IDE */
(() => {
  const state = {
    catalog: null,
    pid: null,
    revision: null,
    detail: null,
    cfg: null,
    baseCfg: null,
    selGimmickIdx: -1,
    imgB: null,
    imgA: null,
    imgOv: null,
    camX: 384,
    tSec: 0,
    dirtyTimer: null,
    pendingSaves: new Map(),
    loadSeq: 0,
    particles: [],
    lastVerify: null,
    // A4: Isolated per-project drafts + explicit unbound handoff tracking
    pendingHandoff: null,
    savedHandoffDraft: null,
    projectDrafts: {},
  };

  function deepClone(obj) {
    return obj == null ? obj : JSON.parse(JSON.stringify(obj));
  }

  const $ = (id) => document.getElementById(id);
  const canvas = $("stageCanvas");
  const ctx = canvas.getContext("2d");

  function toast(msg, isErr = false) {
    const el = $("toast");
    el.textContent = msg;
    el.className = "toast" + (isErr ? " err" : "");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  async function api(method, path, body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(path, opts);
    const data = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    return data;
  }

  // Only for structured verification endpoints where HTTP 200 + ok:false carries valid breakdown (S01/S02)
  async function apiStructuredVerify(method, path, body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(path, opts);
    let data = null;
    try {
      data = await resp.json();
    } catch {
      data = null;
    }
    if (!resp.ok) {
      throw new Error((data && data.error) || `HTTP ${resp.status}`);
    }
    if (!data || typeof data !== "object") {
      throw new Error(`服务器返回无效 JSON (HTTP ${resp.status})`);
    }
    return data;
  }

  function rgbArrToHex(arr) {
    if (!Array.isArray(arr) || arr.length < 3) return "#ffffff";
    const c = (v) => Math.max(0, Math.min(255, Math.round((v > 1.5 ? v : v * 255)))).toString(16).padStart(2, "0");
    return `#${c(arr[0])}${c(arr[1])}${c(arr[2])}`;
  }

  function hexToRgbArr(hex) {
    const s = String(hex || "#ffffff").replace("#", "");
    if (s.length !== 6) return [1, 1, 1];
    return [
      Number((parseInt(s.slice(0, 2), 16) / 255).toFixed(4)),
      Number((parseInt(s.slice(2, 4), 16) / 255).toFixed(4)),
      Number((parseInt(s.slice(4, 6), 16) / 255).toFixed(4)),
    ];
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ""));
      fr.onerror = () => reject(new Error("读取本地文件失败"));
      fr.readAsDataURL(file);
    });
  }

  function uint8ToBase64(bytes) {
    let bin = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(bin);
  }

  function isCleanPcm16Stereo44100Wav(buf) {
    if (buf.byteLength < 44) return false;
    const dv = new DataView(buf);
    if (dv.getUint32(0, false) !== 0x52494646 || dv.getUint32(8, false) !== 0x57415645) return false;
    let pos = 12;
    let fmtOk = false;
    let hasData = false;
    while (pos + 8 <= buf.byteLength) {
      const id = dv.getUint32(pos, false);
      const sz = dv.getUint32(pos + 4, true);
      if (id === 0x666d7420 && sz >= 16 && pos + 8 + 16 <= buf.byteLength) {
        const afmt = dv.getUint16(pos + 8, true);
        const ch = dv.getUint16(pos + 10, true);
        const sr = dv.getUint32(pos + 12, true);
        const bps = dv.getUint16(pos + 22, true);
        fmtOk = (afmt === 1 && ch === 2 && sr === 44100 && bps === 16);
      } else if (id === 0x64617461 && sz >= 64) {
        hasData = true;
      }
      pos += 8 + sz + (sz & 1);
    }
    return fmtOk && hasData;
  }

  function encodeAudioBufferToWavBytes(audioBuf) {
    const numCh = 2;
    const sr = audioBuf.sampleRate;
    const len = audioBuf.length;
    const left = audioBuf.getChannelData(0);
    const right = audioBuf.numberOfChannels > 1 ? audioBuf.getChannelData(1) : left;
    const dataBytes = len * numCh * 2;
    const out = new ArrayBuffer(44 + dataBytes);
    const dv = new DataView(out);
    const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(off + i, s.charCodeAt(i)); };
    writeStr(0, "RIFF");
    dv.setUint32(4, 36 + dataBytes, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    dv.setUint32(16, 16, true);
    dv.setUint16(20, 1, true);
    dv.setUint16(22, numCh, true);
    dv.setUint32(24, sr, true);
    dv.setUint32(28, sr * numCh * 2, true);
    dv.setUint16(32, numCh * 2, true);
    dv.setUint16(34, 16, true);
    writeStr(36, "data");
    dv.setUint32(40, dataBytes, true);
    let o = 44;
    for (let i = 0; i < len; i++) {
      const sL = Math.max(-1, Math.min(1, left[i]));
      const sR = Math.max(-1, Math.min(1, right[i]));
      dv.setInt16(o, sL < 0 ? sL * 0x8000 : sL * 0x7FFF, true); o += 2;
      dv.setInt16(o, sR < 0 ? sR * 0x8000 : sR * 0x7FFF, true); o += 2;
    }
    return new Uint8Array(out);
  }

  async function decodeAudioFileToWavBase64(file) {
    const rawBuf = await file.arrayBuffer();
    if (isCleanPcm16Stereo44100Wav(rawBuf)) {
      return uint8ToBase64(new Uint8Array(rawBuf));
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const OfflineCtx = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!AudioCtx || !OfflineCtx) {
      return uint8ToBase64(new Uint8Array(rawBuf));
    }
    const ac = new AudioCtx();
    try {
      const decoded = await ac.decodeAudioData(rawBuf.slice(0));
      const targetRate = 44100;
      const targetLen = Math.max(16, Math.ceil(decoded.duration * targetRate));
      if (targetLen * 4 + 44 > 96 * 1024 * 1024) {
        throw new Error("曲目时长超过 9.5 分钟上限（解码后 WAV 超过 96 MB），请裁剪后再上传");
      }
      const off = new OfflineCtx(2, targetLen, targetRate);
      const src = off.createBufferSource();
      src.buffer = decoded;
      src.connect(off.destination);
      src.start(0);
      const rendered = await off.startRendering();
      const wavBytes = encodeAudioBufferToWavBytes(rendered);
      return uint8ToBase64(wavBytes);
    } catch (decErr) {
      if (decErr && String(decErr.message || "").includes("超过 9.5 分钟")) throw decErr;
      return uint8ToBase64(new Uint8Array(rawBuf));
    } finally {
      try { await ac.close(); } catch (_) {}
    }
  }

  function loadImg(url) {
    return new Promise((resolve) => {
      const im = new Image();
      im.crossOrigin = "anonymous";
      im.onload = () => resolve(im);
      im.onerror = () => resolve(null);
      im.src = url + (url.includes("?") ? "&" : "?") + "t=" + Date.now();
    });
  }

  function initParticles() {
    state.particles = [];
    for (let i = 0; i < 120; i++) {
      state.particles.push({
        x: Math.random() * 1280,
        y: Math.random() * 768,
        s: 0.5 + Math.random() * 1.4,
        p: Math.random() * Math.PI * 2,
      });
    }
  }

  // ---- Tabs & Modals ----
  const STAGE_TAB_INFO = {
    layers: {
      name: "舞台画布",
      focus: "参照 /api/v1/blueprint.png 构图安全区，生成或上传 2048×1024 双层画布（Plane B 远景无缝 RGB + Plane A 前景透明天空 RGBA，后线地面 y=686..790，前线主战地面 y=790..948），执行 seamless 与 strip_sky 消除卷轴接缝与天空杂边",
    },
    visual: {
      name: "光影天气",
      focus: "配置 9 种 60fps GPU 天气粒子着色器（embers / rain / snow / petals / spirit_orbs / lightning / sandstorm / matrix_rain / none）与场景光影色彩分级，确保人物在正常打光、必杀压暗与受击闪白下都清晰可读",
    },
    gimmicks: {
      name: "地形机关",
      focus: "配置场地物理规则（双线/单线、重力缩放、风力、灵力/生命回复、开局灵力、红血模式、边界）与最多 8 个真实 68000 WRAM 交互式地形机关（spirit_well / heal_zone / hazard_burn / jump_pad / lightning_strike / speed_wind / ice_slide / power_altar），并确保实机触发次数 triggers > 0",
    },
    audio: {
      name: "音乐底板",
      focus: "合成或上传循环 44.1kHz 立体声 WAV 战斗配乐，配置音频混音模式（推荐 mix：SMPS-68K 精准静音原版音乐并 100% 保留原版拳脚打击与角色语音）",
    },
    publish: {
      name: "质检发布",
      focus: "通过 GET /audit（5 维质检 ≥85 分）、POST /playtest（无头 OpenGL 3.3 抓拍验证 tex_b/tex_a 与机关 triggers>0 并目视截图），再导出 .yyhstage 或安装至启动器 stage_mods/（局内 Ctrl+F7 热重载）",
    },
  };

  function getActiveStageTab() {
    const btn = document.querySelector(".dock-btn.active");
    return btn?.dataset?.tab || state.activeTab || "layers";
  }

  function updatePromptSectionLabel() {
    const tab = getActiveStageTab();
    const info = STAGE_TAB_INFO[tab] || STAGE_TAB_INFO.layers;
    if ($("apmSectionTitle")) $("apmSectionTitle").textContent = `🎯 仅针对当前板块：${info.name}`;
    if ($("btnModalPresetSection")) $("btnModalPresetSection").textContent = `🎯 当前板块：${info.name}`;
  }

  function switchTab(tabKey) {
    state.activeTab = tabKey;
    document.querySelectorAll(".dock-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabKey));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabKey}`));
    updatePromptSectionLabel();
  }

  document.querySelectorAll(".dock-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
  });

  // ---- Catalog & Project Loading ----
  async function loadCatalog(selectPid = null) {
    state.catalog = await api("GET", "/api/v1/catalog");
    const cat = state.catalog;

    // ROM status chip
    const rs = cat.rom_status || {};
    $("romStatusChip").textContent = rs.ok
      ? `✅ 已检测到官方认证 ROM (${rs.crc32 || "OK"}) · OpenGL 3.3 引擎: ${cat.hd_client_ready ? "就绪" : "未找到"}`
      : `⚠️ 未检测到认证 ROM（地图设计与 .yyhstage 导出仍可离线使用；实机试玩需放置官方 ROM）`;

    // Populate Theme grid & New Project theme dropdown
    const themeSel = $("newProjTheme");
    themeSel.innerHTML = "";
    const themeGrid = $("themeGrid");
    themeGrid.innerHTML = "";
    for (const t of cat.themes) {
      const opt = document.createElement("option");
      opt.value = t.id;
      opt.textContent = `${t.name_zh} (${t.name_en})`;
      themeSel.appendChild(opt);

      const card = document.createElement("button");
      card.type = "button";
      card.className = "theme-card";
      card.dataset.theme = t.id;
      card.innerHTML = `<span class="t-name">${t.name_zh}</span><span class="t-desc">${t.desc_zh}</span>`;
      card.addEventListener("click", () => applyProceduralTheme(t.id));
      themeGrid.appendChild(card);
    }
    const optBlank = document.createElement("option");
    optBlank.value = "blank";
    optBlank.textContent = "空白画布（从零上传自定义 PNG）";
    themeSel.appendChild(optBlank);

    // Populate Weather select
    const wSel = $("selWeatherType");
    wSel.innerHTML = "";
    for (const w of cat.weather_types) {
      const opt = document.createElement("option");
      opt.value = w.id;
      opt.textContent = `${w.name_zh} (${w.name_en})`;
      wSel.appendChild(opt);
    }

    // Populate Gimmick Type select
    const gSel = $("selGimType");
    gSel.innerHTML = "";
    for (const g of cat.gimmick_types) {
      const opt = document.createElement("option");
      opt.value = g.id;
      opt.textContent = `${g.icon} ${g.name_zh} (${g.name_en})`;
      gSel.appendChild(opt);
    }

    // Populate Vanilla Base Stage select
    const bSel = $("selBaseStage");
    bSel.innerHTML = "";
    for (const s of cat.vanilla_stages) {
      const opt = document.createElement("option");
      opt.value = String(s.id);
      opt.textContent = `#${String(s.id).padStart(2, "0")} ${s.name_zh} (${s.name_en}) · ${s.bgm_zh}`;
      bSel.appendChild(opt);
    }

    // Populate Installed Stage Mods in Import modal
    const impSel = $("impInstalledSel");
    impSel.innerHTML = `<option value="">-- 选择 stage_mods/ 中已安装地图 --</option>`;
    for (const m of cat.installed_stage_mods || []) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = `${m.name} v${m.version} [${m.id}.yyhstage · ${m.size_kb} KB]`;
      impSel.appendChild(opt);
    }

    // Populate Project Select
    const pSel = $("projectSelect");
    pSel.innerHTML = "";
    const projs = cat.projects || [];
    if (!projs.length) {
      pSel.innerHTML = `<option value="">(暂无地图工程)</option>`;
      state.pid = null;
      $("emptyState").classList.remove("hidden");
      $("studioBody").classList.add("hidden");
      return;
    }
    for (const p of projs) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `🏯 ${p.name} [${p.id}]`;
      pSel.appendChild(opt);
    }
    const targetPid = selectPid && projs.some((p) => p.id === selectPid) ? selectPid : (state.pid && projs.some((p) => p.id === state.pid) ? state.pid : projs[0].id);
    pSel.value = targetPid;
    await openProject(targetPid);
  }

  async function openProject(pid) {
    // Flush any pending debounced save for the PREVIOUS project directly to THAT project (never leaking into next pid!)
    if (state.pid && state.pid !== pid && state.pendingSaves.has(state.pid)) {
      const prevPid = state.pid;
      const pending = state.pendingSaves.get(prevPid);
      state.pendingSaves.delete(prevPid);
      if (pending && pending.timer) clearTimeout(pending.timer);
      if (pending && pending.flush) {
        // Fire-and-forget flush targeting prevPid; late response will NOT touch new project's UI
        pending.flush();
      }
    }
    const prevPid = state.pid;
    if (prevPid && prevPid !== pid) {
      const prevCur = state.projectDrafts[prevPid] || {};
      state.projectDrafts[prevPid] = {
        goal: ($("stPromptGoal")?.value ?? prevCur.goal ?? "").trim(),
        preserve: prevCur.preserve || "",
        agent_mode: $("stPromptAgentMode")?.value || prevCur.agent_mode || "local",
      };
    }
    const seq = ++state.loadSeq;
    state.pid = pid;
    state.lastVerify = null;
    if ($("verifyResultBox")) $("verifyResultBox").classList.add("hidden");
    const nextDraft = state.projectDrafts[pid] || { goal: "", preserve: "", agent_mode: "local" };
    if ($("stPromptGoal")) $("stPromptGoal").value = nextDraft.goal || "";
    if ($("stPromptAgentMode") && nextDraft.agent_mode) $("stPromptAgentMode").value = nextDraft.agent_mode;
    const detail = await api("GET", `/api/v1/projects/${encodeURIComponent(pid)}`);
    if (seq !== state.loadSeq || state.pid !== pid) return;
    await applyDetailToUI(detail, true);
  }

  async function applyDetailToUI(detail, reloadImages = false) {
    state.detail = detail;
    state.revision = detail.revision || null;
    state.cfg = deepClone(detail.config);
    state.baseCfg = deepClone(detail.config);
    const cfg = state.cfg;
    const vis = cfg.visual;
    const aud = cfg.audio;
    const rul = cfg.rules;

    $("emptyState").classList.add("hidden");
    $("studioBody").classList.remove("hidden");
    $("stageHeaderName").textContent = cfg.name;
    $("stageHeaderMeta").textContent = `base=${String(cfg.base_stage_id).padStart(2, "0")} · ${vis.weather_type} · ${cfg.gimmicks.length} 机关`;

    // Meta inputs
    $("inpNameZh").value = cfg.name || "";
    $("inpNameEn").value = cfg.name_en || "";
    $("inpVersion").value = cfg.version || "1.0";
    $("inpAuthor").value = cfg.author || "Community";
    $("inpDesc").value = cfg.description || "";

    // Theme cards highlight
    document.querySelectorAll(".theme-card").forEach((c) => c.classList.toggle("active", c.dataset.theme === cfg.theme));

    // Layer info badges
    const fmtL = (li) => (li && li.exists ? `${li.width || "?"}×${li.height || "?"} ${li.mode || ""} · ${li.size_kb || 0} KB` : "未配置");
    $("infoPlaneB").textContent = fmtL(detail.layers.plane_b);
    $("infoPlaneA").textContent = fmtL(detail.layers.plane_a);
    $("infoOverlay").textContent = fmtL(detail.layers.overlay);

    // Visual controls
    $("rngScrollA").value = vis.scroll_a_mul; $("valScrollA").textContent = vis.scroll_a_mul.toFixed(2);
    $("rngScrollB").value = vis.scroll_b_mul; $("valScrollB").textContent = vis.scroll_b_mul.toFixed(2);
    const sov = (typeof vis.scroll_overlay_mul === "number" && vis.scroll_overlay_mul >= 0) ? vis.scroll_overlay_mul : -0.05;
    if ($("rngScrollOverlay")) {
      $("rngScrollOverlay").value = sov;
      $("valScrollOverlay").textContent = sov < 0 ? "自动" : sov.toFixed(2);
    }
    if ($("chkOverlayLockY")) $("chkOverlayLockY").checked = vis.overlay_lock_y !== false;
    $("rngAutoScrollB").value = vis.auto_scroll_b_x; $("valAutoScrollB").textContent = vis.auto_scroll_b_x.toFixed(1);
    $("selWeatherType").value = vis.weather_type;
    $("colWeather").value = rgbArrToHex(vis.weather_color);
    $("rngWeatherInt").value = vis.weather_intensity; $("valWeatherInt").textContent = vis.weather_intensity.toFixed(2);
    $("rngWeatherSpd").value = vis.weather_speed; $("valWeatherSpd").textContent = vis.weather_speed.toFixed(2);
    $("colTint").value = rgbArrToHex(vis.ambient_tint);
    $("colFog").value = rgbArrToHex(vis.fog_color);
    $("rngBright").value = vis.brightness; $("valBright").textContent = vis.brightness.toFixed(2);
    $("rngContrast").value = vis.contrast; $("valContrast").textContent = vis.contrast.toFixed(2);
    $("rngSat").value = vis.saturation; $("valSat").textContent = vis.saturation.toFixed(2);
    $("rngFogStr").value = vis.fog_strength; $("valFogStr").textContent = vis.fog_strength.toFixed(2);
    $("rngVig").value = vis.vignette; $("valVig").textContent = vis.vignette.toFixed(2);
    $("chkShowZoneOverlay").checked = !!vis.show_zone_overlays;
    $("chkShowStageBanner").checked = !!vis.show_stage_banner;

    // Rules controls
    $("selLaneMode").value = rul.lane_mode;
    $("numStartSp").value = rul.start_sp_pct;
    $("rngGravity").value = rul.gravity_scale; $("valGravity").textContent = `${rul.gravity_scale.toFixed(2)}×`;
    $("rngWind").value = rul.wind_force; $("valWind").textContent = rul.wind_force.toFixed(1);
    $("rngSpRegen").value = rul.spirit_regen; $("valSpRegen").textContent = String(rul.spirit_regen);
    $("rngHpRegen").value = rul.hp_regen; $("valHpRegen").textContent = rul.hp_regen.toFixed(1);
    $("numCageL").value = rul.arena_left_pct;
    $("numCageR").value = rul.arena_right_pct;
    $("chkRedHpMode").checked = !!rul.red_hp_mode;
    $("chkHpLethal").checked = !!rul.hp_regen_lethal;

    // Audio controls
    $("selBaseStage").value = String(cfg.base_stage_id);
    const vStage = (state.catalog?.vanilla_stages || []).find((s) => s.id === cfg.base_stage_id);
    $("lblBaseStageNote").textContent = vStage ? `默认配乐：${vStage.bgm_zh} · 卷轴特性：${vStage.scroll_note}` : "";
    $("selBgmMode").value = aud.bgm_mode;
    $("rngBgmVol").value = aud.bgm_volume; $("valBgmVol").textContent = aud.bgm_volume.toFixed(2);
    $("rngCoreMix").value = aud.core_audio_mix; $("valCoreMix").textContent = aud.core_audio_mix.toFixed(2);
    const bgmPlayer = $("bgmPlayer");
    if (detail.bgm && detail.bgm.exists) {
      $("infoBgm").textContent = `${aud.bgm_filename || "bgm.wav"} · ${detail.bgm.duration_sec || "?"}s (${detail.bgm.size_kb} KB)`;
      bgmPlayer.src = `/api/v1/projects/${encodeURIComponent(state.pid)}/bgm?t=${Date.now()}`;
      bgmPlayer.classList.remove("hidden");
    } else {
      $("infoBgm").textContent = "使用原版 MD 配乐";
      bgmPlayer.classList.add("hidden");
      bgmPlayer.removeAttribute("src");
    }

    renderGimmickList();
    renderAudit(detail.audit);

    if (reloadImages) {
      const base = `/api/v1/projects/${encodeURIComponent(state.pid)}/layers`;
      state.imgB = detail.layers.plane_b.exists ? await loadImg(`${base}/plane_b`) : null;
      state.imgA = detail.layers.plane_a.exists ? await loadImg(`${base}/plane_a`) : null;
      state.imgOv = detail.layers.overlay.exists ? await loadImg(`${base}/overlay`) : null;
    }
  }

  function renderAudit(aud) {
    if (!aud) return;
    const pill = $("auditPill");
    const gimsEnabled = (state.cfg?.gimmicks || []).filter((g) => g.enabled !== false).length;
    const lv = state.lastVerify;
    let runtimeTag = gimsEnabled > 0 ? "⏳ 实机机关待验收" : "⏳ 实机画面待抓拍";
    let pillCls = aud.score >= 85 ? "" : (aud.score >= 70 ? " warn" : " bad");
    if (lv) {
      const gv = lv.gimmick_verification || {};
      const per = Array.isArray(gv.per_gimmick) ? gv.per_gimmick : [];
      if (lv.ok && lv.verified_ok) {
        runtimeTag = gimsEnabled > 0 ? `✅ 实机 ${gimsEnabled}/${gimsEnabled} 已确认` : "✅ 实机画面已确认";
      } else if (per.length > 0) {
        const passN = per.filter((g) => g.passed).length;
        const notReachN = per.filter((g) => g.status === "not_reached").length;
        const failN = per.filter((g) => !g.passed && g.status !== "not_reached").length;
        const detailBits = [];
        if (notReachN > 0) detailBits.push(`${notReachN} 项未证实进入触发区`);
        if (failN > 0) detailBits.push(`${failN} 项已证实失效`);
        runtimeTag = `⚠️ 实机 ${passN}/${per.length} 已确认${detailBits.length ? `（${detailBits.join("，")}）` : ""}`;
        pillCls = " warn";
      } else if (gv.status === "inconclusive") {
        runtimeTag = "⚠️ 实机有触发但单项未确认（需逐个复测）";
        pillCls = " warn";
      } else {
        runtimeTag = "❌ 实机存在未通过项";
        pillCls = " bad";
      }
    }
    pill.textContent = lv
      ? (lv.ok && lv.verified_ok ? `✅ 静态 ${aud.score} · 实机通过` : `⚠️ 静态 ${aud.score} · 实机待确认`)
      : `🏅 静态合规 ${aud.score}/100 (${aud.grade})`;
    pill.className = "audit-pill" + pillCls;
    // A6: Separate Static Compliance from Runtime Verification (NEVER show "通过发布门禁" alongside unverified/failed gimmicks!)
    $("auditSummary").textContent = aud.ok
      ? `静态合规通过：${aud.score} / 100（${aud.grade} 级 · 零 ROM） · ${runtimeTag}`
      : `静态检查：${aud.score} / 100（${aud.grade} 级） · ⚠️ 建议修复下方提示项后再导出`;
    const list = $("auditList");
    list.innerHTML = "";
    for (const c of aud.checks || []) {
      const row = document.createElement("div");
      row.className = "audit-row";
      const notes = (c.notes || []).length ? `<div class="muted-xs mt-6">• ${c.notes.join("<br>• ")}</div>` : "";
      row.innerHTML = `<div class="audit-row-top"><span>${c.ok ? "✅" : "⚠️"} ${c.title}</span><span class="mono">${c.score}/${c.max}</span></div>${notes}`;
      list.appendChild(row);
    }
  }

  // ---- Gimmicks Editor ----
  function renderGimmickList() {
    const gims = state.cfg?.gimmicks || [];
    $("lblGimCount").textContent = String(gims.length);
    const list = $("gimmickList");
    list.innerHTML = "";
    if (!gims.length) {
      list.innerHTML = `<div class="muted-xs">当前为纯竞技无机关舞台。点击「＋ 添加机关」可加入灵泉、岩浆、弹射板、天雷等互动地形！</div>`;
      $("gimmickEditor").classList.add("hidden");
      state.selGimmickIdx = -1;
      return;
    }
    if (state.selGimmickIdx >= gims.length) state.selGimmickIdx = gims.length - 1;
    gims.forEach((g, idx) => {
      const gmeta = (state.catalog?.gimmick_types || []).find((t) => t.id === g.type);
      const item = document.createElement("div");
      item.className = "gim-item" + (idx === state.selGimmickIdx ? " selected" : "");
      item.innerHTML = `
        <div style="display:flex;align-items:center;gap:8px;min-width:0;">
          <span class="gim-dot" style="background:${g.color || "#38bdf8"}"></span>
          <div style="min-width:0;">
            <div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${gmeta ? gmeta.icon : "⚡"} ${g.name}</div>
            <div class="muted-xs mono">X:[${g.x_min.toFixed(2)}..${g.x_max.toFixed(2)}] · ${g.lane} · ${g.interval_frames > 0 ? `每${g.interval_frames}f` : "常驻"}</div>
          </div>
        </div>
        <span class="muted-xs">${g.enabled ? "● 启用" : "○ 关闭"}</span>
      `;
      item.addEventListener("click", () => {
        state.selGimmickIdx = idx;
        renderGimmickList();
      });
      list.appendChild(item);
    });

    const ed = $("gimmickEditor");
    if (state.selGimmickIdx >= 0 && state.selGimmickIdx < gims.length) {
      const g = gims[state.selGimmickIdx];
      ed.classList.remove("hidden");
      $("gimEditTitle").textContent = `编辑机关 #${state.selGimmickIdx + 1}`;
      $("selGimType").value = g.type;
      $("inpGimName").value = g.name;
      $("selGimLane").value = g.lane;
      $("colGimColor").value = g.color || "#38bdf8";
      $("rngGimX0").value = g.x_min; $("valGimX0").textContent = g.x_min.toFixed(2);
      $("rngGimX1").value = g.x_max; $("valGimX1").textContent = g.x_max.toFixed(2);
      $("numGimPower").value = g.power;
      $("numGimInterval").value = g.interval_frames;
      $("numGimActive").value = g.active_frames;
      const gmeta = (state.catalog?.gimmick_types || []).find((t) => t.id === g.type);
      $("gimTypeDesc").textContent = gmeta ? `${gmeta.desc_zh}（单位: ${gmeta.unit}）` : "";
    } else {
      ed.classList.add("hidden");
    }
  }

  function scheduleSave(immediate = false) {
    if (!state.pid || !state.cfg) return;
    const targetPid = state.pid;
    const baseRevision = state.revision;
    const baseCfgSnapshot = deepClone(state.baseCfg);
    const cfgSnapshot = deepClone(state.cfg);

    const existing = state.pendingSaves.get(targetPid);
    if (existing && existing.timer) {
      clearTimeout(existing.timer);
    }

    const flush = async () => {
      const curPending = state.pendingSaves.get(targetPid);
      if (curPending && curPending.flush === flush) {
        state.pendingSaves.delete(targetPid);
      }
      try {
        const payload = {
          config: cfgSnapshot,
          base_revision: baseRevision,
          base_config: baseCfgSnapshot,
        };
        const res = await api("PATCH", `/api/v1/projects/${encodeURIComponent(targetPid)}`, payload);
        // Critical isolation: ONLY update UI state if user is STILL viewing targetPid!
        if (state.pid !== targetPid) return res;
        state.detail = res;
        state.revision = res.revision || state.revision;
        state.cfg = deepClone(res.config);
        state.baseCfg = deepClone(res.config);
        $("stageHeaderName").textContent = state.cfg.name;
        $("stageHeaderMeta").textContent = `base=${String(state.cfg.base_stage_id).padStart(2, "0")} · ${state.cfg.visual.weather_type} · ${state.cfg.gimmicks.length} 机关`;
        renderAudit(res.audit);
        return res;
      } catch (e) {
        if (state.pid === targetPid) {
          toast(`保存失败: ${e.message}`, true);
        }
      }
    };

    if (immediate) {
      state.pendingSaves.delete(targetPid);
      return flush();
    }
    const timer = setTimeout(flush, 380);
    state.pendingSaves.set(targetPid, { timer, flush, cfgSnapshot });
    state.dirtyTimer = timer;
  }

  // ---- Wire Inputs to state.cfg ----
  function bindVal(id, setter, fmtEl = null, fmtFn = (v) => v) {
    $(id).addEventListener("input", () => {
      if (!state.cfg) return;
      const v = $(id).type === "checkbox" ? $(id).checked : $(id).value;
      setter(v);
      if (fmtEl) $(fmtEl).textContent = fmtFn(v);
      scheduleSave();
    });
  }

  bindVal("inpNameZh", (v) => { state.cfg.name = v; });
  bindVal("inpNameEn", (v) => { state.cfg.name_en = v; });
  bindVal("inpVersion", (v) => { state.cfg.version = v; });
  bindVal("inpAuthor", (v) => { state.cfg.author = v; });
  bindVal("inpDesc", (v) => { state.cfg.description = v; });

  bindVal("rngScrollA", (v) => { state.cfg.visual.scroll_a_mul = parseFloat(v); }, "valScrollA", (v) => parseFloat(v).toFixed(2));
  bindVal("rngScrollB", (v) => { state.cfg.visual.scroll_b_mul = parseFloat(v); }, "valScrollB", (v) => parseFloat(v).toFixed(2));
  if ($("rngScrollOverlay")) {
    bindVal("rngScrollOverlay", (v) => {
      const num = parseFloat(v);
      state.cfg.visual.scroll_overlay_mul = num < 0 ? -1.0 : num;
    }, "valScrollOverlay", (v) => {
      const num = parseFloat(v);
      return num < 0 ? "自动" : num.toFixed(2);
    });
  }
  if ($("chkOverlayLockY")) {
    bindVal("chkOverlayLockY", (v) => { state.cfg.visual.overlay_lock_y = !!v; });
  }
  bindVal("rngAutoScrollB", (v) => { state.cfg.visual.auto_scroll_b_x = parseFloat(v); }, "valAutoScrollB", (v) => parseFloat(v).toFixed(1));
  bindVal("selWeatherType", (v) => {
    state.cfg.visual.weather_type = v;
    const wm = (state.catalog?.weather_types || []).find((w) => w.id === v);
    if (wm && wm.default_color) {
      $("colWeather").value = wm.default_color;
      state.cfg.visual.weather_color = hexToRgbArr(wm.default_color);
    }
  });
  bindVal("colWeather", (v) => { state.cfg.visual.weather_color = hexToRgbArr(v); });
  bindVal("rngWeatherInt", (v) => { state.cfg.visual.weather_intensity = parseFloat(v); }, "valWeatherInt", (v) => parseFloat(v).toFixed(2));
  bindVal("rngWeatherSpd", (v) => { state.cfg.visual.weather_speed = parseFloat(v); }, "valWeatherSpd", (v) => parseFloat(v).toFixed(2));
  bindVal("colTint", (v) => { state.cfg.visual.ambient_tint = hexToRgbArr(v); });
  bindVal("colFog", (v) => { state.cfg.visual.fog_color = hexToRgbArr(v); });
  bindVal("rngBright", (v) => { state.cfg.visual.brightness = parseFloat(v); }, "valBright", (v) => parseFloat(v).toFixed(2));
  bindVal("rngContrast", (v) => { state.cfg.visual.contrast = parseFloat(v); }, "valContrast", (v) => parseFloat(v).toFixed(2));
  bindVal("rngSat", (v) => { state.cfg.visual.saturation = parseFloat(v); }, "valSat", (v) => parseFloat(v).toFixed(2));
  bindVal("rngFogStr", (v) => { state.cfg.visual.fog_strength = parseFloat(v); }, "valFogStr", (v) => parseFloat(v).toFixed(2));
  bindVal("rngVig", (v) => { state.cfg.visual.vignette = parseFloat(v); }, "valVig", (v) => parseFloat(v).toFixed(2));
  bindVal("chkShowZoneOverlay", (v) => { state.cfg.visual.show_zone_overlays = !!v; });
  bindVal("chkShowStageBanner", (v) => { state.cfg.visual.show_stage_banner = !!v; });

  bindVal("selLaneMode", (v) => { state.cfg.rules.lane_mode = v; });
  bindVal("numStartSp", (v) => { state.cfg.rules.start_sp_pct = parseInt(v || "0", 10); });
  bindVal("rngGravity", (v) => { state.cfg.rules.gravity_scale = parseFloat(v); }, "valGravity", (v) => `${parseFloat(v).toFixed(2)}×`);
  bindVal("rngWind", (v) => { state.cfg.rules.wind_force = parseFloat(v); }, "valWind", (v) => parseFloat(v).toFixed(1));
  bindVal("rngSpRegen", (v) => { state.cfg.rules.spirit_regen = parseFloat(v); }, "valSpRegen", (v) => String(v));
  bindVal("rngHpRegen", (v) => { state.cfg.rules.hp_regen = parseFloat(v); }, "valHpRegen", (v) => parseFloat(v).toFixed(1));
  bindVal("numCageL", (v) => { state.cfg.rules.arena_left_pct = parseFloat(v || "0"); });
  bindVal("numCageR", (v) => { state.cfg.rules.arena_right_pct = parseFloat(v || "1"); });
  bindVal("chkRedHpMode", (v) => { state.cfg.rules.red_hp_mode = !!v; });
  bindVal("chkHpLethal", (v) => { state.cfg.rules.hp_regen_lethal = !!v; });

  bindVal("selBaseStage", (v) => {
    state.cfg.base_stage_id = parseInt(v, 10);
    const vs = (state.catalog?.vanilla_stages || []).find((s) => s.id === state.cfg.base_stage_id);
    $("lblBaseStageNote").textContent = vs ? `默认配乐：${vs.bgm_zh} · 卷轴特性：${vs.scroll_note}` : "";
  });
  bindVal("selBgmMode", (v) => { state.cfg.audio.bgm_mode = v; });
  bindVal("rngBgmVol", (v) => { state.cfg.audio.bgm_volume = parseFloat(v); }, "valBgmVol", (v) => parseFloat(v).toFixed(2));
  bindVal("rngCoreMix", (v) => { state.cfg.audio.core_audio_mix = parseFloat(v); }, "valCoreMix", (v) => parseFloat(v).toFixed(2));

  // Gimmick editor inputs
  function bindGim(id, fn) {
    $(id).addEventListener("input", () => {
      const gims = state.cfg?.gimmicks || [];
      if (state.selGimmickIdx < 0 || state.selGimmickIdx >= gims.length) return;
      fn(gims[state.selGimmickIdx], $(id).value);
      renderGimmickList();
      scheduleSave();
    });
  }
  bindGim("selGimType", (g, v) => {
    g.type = v;
    const gm = (state.catalog?.gimmick_types || []).find((t) => t.id === v);
    if (gm) { g.name = gm.name_zh; g.color = gm.default_color; g.power = gm.default_power; }
  });
  bindGim("inpGimName", (g, v) => { g.name = v; });
  bindGim("selGimLane", (g, v) => { g.lane = v; });
  bindGim("colGimColor", (g, v) => { g.color = v; });
  bindGim("rngGimX0", (g, v) => { g.x_min = parseFloat(v); if (g.x_max < g.x_min + 0.04) g.x_max = Math.min(1, g.x_min + 0.04); });
  bindGim("rngGimX1", (g, v) => { g.x_max = parseFloat(v); if (g.x_min > g.x_max - 0.04) g.x_min = Math.max(0, g.x_max - 0.04); });
  bindGim("numGimPower", (g, v) => { g.power = parseFloat(v || "0"); });
  bindGim("numGimInterval", (g, v) => { g.interval_frames = parseInt(v || "0", 10); });
  bindGim("numGimActive", (g, v) => { g.active_frames = parseInt(v || "60", 10); });

  $("btnAddGimmick").addEventListener("click", () => {
    if (!state.cfg) return;
    if (state.cfg.gimmicks.length >= 8) return toast("最多支持 8 个地形机关", true);
    state.cfg.gimmicks.push({
      enabled: true, type: "spirit_well", name: "新灵力涌泉",
      x_min: 0.42, x_max: 0.58, lane: "both", interval_frames: 0, active_frames: 120, power: 25.0, color: "#38bdf8",
    });
    state.selGimmickIdx = state.cfg.gimmicks.length - 1;
    renderGimmickList();
    scheduleSave(true);
  });
  $("btnDelGimmick").addEventListener("click", () => {
    if (!state.cfg || state.selGimmickIdx < 0) return;
    state.cfg.gimmicks.splice(state.selGimmickIdx, 1);
    state.selGimmickIdx = Math.min(state.selGimmickIdx, state.cfg.gimmicks.length - 1);
    renderGimmickList();
    scheduleSave(true);
  });

  // ---- Procedural Theme & Layer Actions ----
  async function applyProceduralTheme(themeId) {
    if (!state.pid) return;
    try {
      toast("正在生成 2048×1024 无缝双层舞台...");
      const applyRules = $("chkThemeApplyRules").checked;
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/generate-theme`, {
        theme_id: themeId, apply_visual: applyRules, apply_rules_and_gimmicks: applyRules,
      });
      await applyDetailToUI(res, true);
      toast("✅ 主题舞台与双层画布已生成！");
    } catch (e) { toast(e.message, true); }
  }

  async function handleLayerUpload(inputId, layer, extra = {}) {
    $(inputId).addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (!f || !state.pid) return;
      try {
        toast(`正在导入 ${layer} ...`);
        const b64 = await fileToBase64(f);
        const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/layers/${layer}`, {
          png_b64: b64, auto_resize: true, ...extra,
        });
        await applyDetailToUI(res, true);
        toast(`✅ ${layer} 导入成功！`);
      } catch (e) { toast(e.message, true); }
      ev.target.value = "";
    });
  }
  handleLayerUpload("filePlaneB", "plane_b");
  handleLayerUpload("filePlaneA", "plane_a");
  handleLayerUpload("fileOverlay", "overlay");

  $("btnDelOverlay").addEventListener("click", async () => {
    if (!state.pid) return;
    try {
      const res = await api("DELETE", `/api/v1/projects/${encodeURIComponent(state.pid)}/layers/overlay`);
      await applyDetailToUI(res, true);
      toast("已清除前景叠层");
    } catch (e) { toast(e.message, true); }
  });

  document.querySelectorAll("[data-proc]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!state.pid) return;
      const [layer, opRaw] = btn.dataset.proc.split(":");
      const body = opRaw === "grade_dim" ? { op: "grade", brightness: 0.88, contrast: 1.12, saturation: 1.05 } : { op: opRaw };
      try {
        toast("正在处理图像...");
        const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/layers/${layer}/process`, body);
        await applyDetailToUI(res, true);
        toast("✅ 图层处理完成！");
      } catch (e) { toast(e.message, true); }
    });
  });

  // ---- Local BGM Actions ----
  $("fileBgm").addEventListener("change", async (ev) => {
    const f = ev.target.files?.[0];
    if (!f || !state.pid) return;
    try {
      toast("正在解码并标准化战斗配乐为 44.1kHz 立体声 WAV...");
      const b64 = await decodeAudioFileToWavBase64(f);
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/bgm`, {
        wav_b64: b64, filename: f.name, bgm_mode: "mix",
      });
      await applyDetailToUI(res, false);
      toast("✅ 自定义战斗配乐已加载（实机自动关闭原版音乐，保留全部打击与语音）！");
    } catch (e) { toast(e.message, true); }
    ev.target.value = "";
  });

  $("btnDelBgm").addEventListener("click", async () => {
    if (!state.pid) return;
    try {
      const res = await api("DELETE", `/api/v1/projects/${encodeURIComponent(state.pid)}/bgm`);
      await applyDetailToUI(res, false);
      toast("已恢复原版 MD 配乐");
    } catch (e) { toast(e.message, true); }
  });

  // ---- Top Actions, Modals & Publish ----
  $("projectSelect").addEventListener("change", () => {
    const v = $("projectSelect").value;
    if (v) openProject(v);
  });

  const openNewModal = () => {
    $("newProjId").value = `stage_${Math.floor(100 + Math.random() * 899)}`;
    $("newProjNameZh").value = "";
    $("modalNew").classList.remove("hidden");
  };
  $("btnNewProject").addEventListener("click", openNewModal);
  $("btnHeroNew").addEventListener("click", openNewModal);

  $("btnConfirmNew").addEventListener("click", async () => {
    const pid = $("newProjId").value.trim();
    if (!pid) return toast("请填写工程 ID", true);
    try {
      toast("正在创建地图工程并生成双层底图...");
      const res = await api("POST", "/api/v1/projects", {
        id: pid,
        name_zh: $("newProjNameZh").value.trim(),
        author: $("newProjAuthor").value.trim() || "Community",
        theme_id: $("newProjTheme").value,
        generate_art: true,
        overwrite: $("newProjOverwrite").checked,
      });
      // A4: Bind pending handoff ONLY when newly created stage is compatible (never leak "雨夜车站不要机关" into a volcanic 4-gimmick template!)
      const ph = state.pendingHandoff;
      const newId = res.id;
      if (ph && !ph.boundPid) {
        const phText = `${ph.goal || ""} ${ph.preserve || ""}`.toLowerCase();
        const wantsNoGimmicks = /不要机关|无机关|纯视觉|不改对战规则|no gimmick|visual only/.test(phText);
        const createdGimmicks = (res.config?.gimmicks || []).filter((g) => g.enabled !== false).length;
        const themeId = String($("newProjTheme").value || res.config?.theme || "").toLowerCase();
        const createdName = String(res.config?.name || "").toLowerCase();
        const presetConflict = Boolean(
          (wantsNoGimmicks && createdGimmicks > 0)
          || (themeId === "volcanic_caldera" && phText && !/火山|熔岩|岩浆|volcan|lava/.test(phText))
          || (themeId === "cyber_neon" && phText && !/赛博|霓虹|cyber|neon/.test(phText))
          || (themeId === "spirit_temple" && phText && !/神殿|灵界|竹林|temple/.test(phText))
        );
        if (presetConflict) {
          state.savedHandoffDraft = { ...ph };
          state.pendingHandoff = null;
          state.projectDrafts[newId] = { goal: "", preserve: "", agent_mode: "local" };
        } else {
          state.projectDrafts[newId] = {
            goal: (ph.goal || "").trim(),
            preserve: (ph.preserve || "").trim(),
            agent_mode: ph.agent_mode || "local",
          };
          ph.boundPid = newId;
        }
      } else {
        state.projectDrafts[newId] = { goal: "", preserve: "", agent_mode: "local" };
      }
      $("modalNew").classList.add("hidden");
      await loadCatalog(newId);
      toast(`✅ 地图工程「${res.config.name}」(${newId}) 创建完成！`);
    } catch (e) { toast(e.message, true); }
  });

  const openImportModal = () => $("modalImport").classList.remove("hidden");
  $("btnImportStage").addEventListener("click", openImportModal);
  $("btnHeroImport").addEventListener("click", openImportModal);

  $("btnConfirmImport").addEventListener("click", async () => {
    try {
      const instId = $("impInstalledSel").value;
      const locFile = $("impLocalFile").files?.[0];
      const payload = {
        new_project_id: $("impNewId").value.trim() || null,
        overwrite: $("impOverwrite").checked,
      };
      if (locFile) {
        payload.archive_b64 = await fileToBase64(locFile);
      } else if (instId) {
        payload.source_mod_id = instId;
      } else {
        return toast("请选择已安装地图或本地 .yyhstage 文件", true);
      }
      const res = await api("POST", "/api/v1/projects/import", payload);
      $("modalImport").classList.add("hidden");
      await loadCatalog(res.id);
      toast(`✅ 已解包导入地图「${res.config.name}」！`);
    } catch (e) { toast(e.message, true); }
  });

  $("auditPill").addEventListener("click", () => switchTab("publish"));
  $("btnTopSave").addEventListener("click", async () => { await scheduleSave(true); toast("💾 配置已保存"); });
  $("btnReAudit").addEventListener("click", async () => {
    if (!state.pid) return;
    await scheduleSave(true);
    toast("🏅 质量体检已刷新");
  });

  const doExport = () => {
    if (!state.pid) return;
    window.location.href = `/api/v1/projects/${encodeURIComponent(state.pid)}/export`;
  };
  $("btnTopExport").addEventListener("click", doExport);
  $("btnPubExport").addEventListener("click", doExport);

  async function doInstall(selectInLauncher = false) {
    if (!state.pid) return;
    try {
      await scheduleSave(true);
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/install`, {
        enable: true, select_in_launcher: selectInLauncher,
      });
      toast(`⚡ 已安装 ${res.filename} (${res.size_kb} KB) 到 stage_mods/！`);
      await loadCatalog(state.pid);
    } catch (e) { toast(e.message, true); }
  }
  $("btnTopInstall").addEventListener("click", () => doInstall(false));
  $("btnPubInstall").addEventListener("click", () => doInstall(true));

  $("btnPubFeed").addEventListener("click", async () => {
    if (!state.pid) return;
    try {
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/feed`, {});
      const ta = $("feedOut");
      ta.value = JSON.stringify(res.feed, null, 2);
      ta.classList.remove("hidden");
      toast("🌐 已生成标准 feed.json（含 SHA-256 & MD5）");
    } catch (e) { toast(e.message, true); }
  });

  async function doLivePlaytest() {
    if (!state.pid) return;
    try {
      await scheduleSave(true);
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/playtest`, {
        p1_slug: $("selTestP1").value, p2_slug: $("selTestP2").value, headless: false, inspector: true,
      });
      $("btnTopStopPlaytest").classList.remove("hidden");
      toast(`🎮 已直达自定义地图 1v1 试玩窗口 (PID ${res.pid}) · F5 重开 · Ctrl+F7 热重载 · Esc 退出`);
    } catch (e) { toast(e.message, true); }
  }
  async function doStopPlaytest() {
    try {
      await api("POST", "/api/v1/playtest/stop", {});
      $("btnTopStopPlaytest").classList.add("hidden");
      toast("⏹ 已关闭实机试玩窗口");
    } catch (e) { toast(e.message, true); }
  }
  $("btnTopPlaytest").addEventListener("click", doLivePlaytest);
  $("btnLivePlaytest").addEventListener("click", doLivePlaytest);
  $("btnTopStopPlaytest").addEventListener("click", doStopPlaytest);

  function renderStageVerifyResult(res, reqPid) {
    const cs = res.verify?.custom_stage || {};
    const gimRep = res.gimmick_verification || {};
    const shotSt = res.screenshot_status || {
      ok: Boolean(res.rendered_ok && res.screenshot),
      path: res.screenshot || "",
      error: res.rendered_ok && res.screenshot ? "" : "本次运行未生成有效截图文件",
    };
    const texOk = Boolean(cs.active && cs.tex_b && cs.tex_a);
    const enabledCnt = gimRep.enabled_count ?? cs.gimmicks ?? (state.cfg?.gimmicks || []).filter((g) => g.enabled !== false).length;
    const totalTrigs = gimRep.total_triggers ?? cs.triggers ?? 0;
    const perGim = Array.isArray(gimRep.per_gimmick) ? gimRep.per_gimmick : [];
    const pendingGims = Array.isArray(gimRep.pending_gimmicks) && gimRep.pending_gimmicks.length
      ? gimRep.pending_gimmicks
      : (enabledCnt > 1 && perGim.length === 0
        ? (state.cfg?.gimmicks || []).filter((g) => g.enabled !== false).map((g, i) => ({
            index: i, name: g.name || `机关 #${i + 1}`, type: g.type || "", status: "inconclusive",
          }))
        : []);
    const gimStatus = gimRep.status || (enabledCnt === 0 ? "not_applicable" : (totalTrigs > 0 ? (enabledCnt > 1 && perGim.length < enabledCnt ? "inconclusive" : "pass") : "fail"));
    const passed = Boolean(res.ok && shotSt.ok && texOk && (gimStatus === "pass" || gimStatus === "not_applicable"));
    state.lastVerify = res;
    if (state.detail?.audit) renderAudit(state.detail.audit);

    const badge = passed
      ? "✅ OpenGL 3.3 实机通过"
      : (gimStatus === "inconclusive"
        ? "⚠️ 双层画面已加载 · 有触发但单项未确认"
        : (gimStatus === "not_reached"
          ? "⚠️ 双层画面已加载 · 部分机关未证实进入触发区（待人工/定向复测）"
          : (!shotSt.ok ? "⚠️ 截图未成功保存（请查看原因或重试）" : "❌ 实机检查存在未通过项")));

    $("verifyResultBox").classList.remove("hidden");
    $("verifyMetrics").textContent =
      `${badge} | active=${cs.active ?? false} | PlaneB=${cs.tex_b ?? false} PlaneA=${cs.tex_a ?? false} | weather=${cs.weather || "none"} | gimmicks=${enabledCnt} (${gimStatus}) | 合计触发=${totalTrigs}`;

    const shotImg = $("verifyShotImg");
    if (shotImg) {
      if (shotSt.ok) {
        shotImg.src = `/api/v1/projects/${encodeURIComponent(reqPid)}/playtest-shot.png?t=${Date.now()}`;
        shotImg.classList.remove("hidden");
      } else {
        shotImg.removeAttribute("src");
        shotImg.classList.add("hidden");
      }
    }

    const bd = $("verifyBreakdown");
    if (bd) {
      const layerRow = texOk
        ? `<div class="muted-xs">✅ <strong>1. 双层舞台画布：</strong>Plane B & Plane A 均已加载 (active=true, weather=${cs.weather || "none"})</div>`
        : `<div class="muted-xs" style="color:#fca5a5;">❌ <strong>1. 双层舞台画布：</strong>未完整加载 (active=${cs.active ?? false}, PlaneB=${cs.tex_b ?? false}, PlaneA=${cs.tex_a ?? false})</div>`;

      const shotRow = shotSt.ok
        ? `<div class="muted-xs">✅ <strong>2. 本次实机截图：</strong>已解码确认 (${shotSt.width || "?"}×${shotSt.height || "?"}px)</div>`
        : `<div class="muted-xs" style="color:#fde68a;">⚠️ <strong>2. 本次实机截图：</strong>${shotSt.error || "本次未输出有效截图（已隐藏旧图）"} <button type="button" id="btnRetryHeadlessShot" class="btn btn-xs btn-ghost" style="margin-left:6px;">🔄 重试抓拍</button></div>`;

      let gimHtml = "";
      if (gimStatus === "not_applicable") {
        gimHtml = `<div class="muted-xs">ℹ️ <strong>3. 地形机关：</strong>不适用（当前为无机关纯视觉舞台，不冒充已通过机关测试）</div>`;
      } else if (perGim.length > 0) {
        const rows = perGim.map((g) => {
          const st = g.status || (g.passed ? "pass" : "fail");
          const ic = st === "pass"
            ? "✅ 已证实触发"
            : (st === "not_reached"
              ? "⚠️ 触发条件未证实满足（未证实进入触发区/线位）"
              : (st === "inconclusive" ? "⚠️ 待确认" : "❌ 已证实失效"));
          const reachNote = g.reachability
            ? ` · 区域要求 X[${Number(g.x_min ?? 0).toFixed(2)}..${Number(g.x_max ?? 1).toFixed(2)}]/${g.lane || "both"}，实测 ${g.reachability.summary || ""}`
            : "";
          return `<li><strong>${g.name || g.type}</strong> (${g.type || "-"}) — ${ic} · 触发 ${g.triggers ?? 0} 次${g.reason ? `（${g.reason}）` : ""}${reachNote}</li>`;
        }).join("");
        const passCnt = perGim.filter((g) => g.passed).length;
        const notReachCnt = perGim.filter((g) => g.status === "not_reached").length;
        const failCnt = perGim.filter((g) => !g.passed && g.status !== "not_reached").length;
        gimHtml = `
          <div class="muted-xs"><strong>3. 地形机关逐项结果（${passCnt}/${perGim.length} 已证实触发${notReachCnt ? ` · ${notReachCnt} 项未证实进入触发区` : ""}${failCnt ? ` · ${failCnt} 项已证实失效` : ""}）：</strong></div>
          <ul class="muted-xs" style="margin:4px 0 4px 16px;padding:0;">${rows}</ul>
          <button type="button" id="btnRetestGimmicksIso" class="btn btn-xs btn-secondary">🔬 重新逐个复测</button>
        `;
      } else if (gimStatus === "inconclusive") {
        const rows = pendingGims.map((g) => `<li>⏳ <strong>${g.name}</strong> (${g.type || "-"}) — 待单项确认</li>`).join("");
        gimHtml = `
          <div class="muted-xs" style="color:#fde68a;">⚠️ <strong>3. 地形机关（有触发，单项未确认）：</strong>${enabledCnt} 个机关合计触发 ${totalTrigs} 次，单次联跑无法证明每个机关均生效。</div>
          ${rows ? `<ul class="muted-xs" style="margin:4px 0 4px 16px;padding:0;">${rows}</ul>` : ""}
          <button type="button" id="btnRetestGimmicksIso" class="btn btn-xs btn-primary">🔬 逐个复测 ${enabledCnt} 个机关</button>
        `;
      } else {
        gimHtml = `
          <div class="muted-xs" style="color:#fca5a5;">❌ <strong>3. 地形机关：</strong>${gimRep.reason || `实机触发次数为 ${totalTrigs}，未通过验证`}</div>
          ${enabledCnt > 1 ? `<button type="button" id="btnRetestGimmicksIso" class="btn btn-xs btn-secondary mt-4">🔬 逐个复测</button>` : ""}
        `;
      }

      const audioSt = res.audio_review || "not_applicable";
      const audioRow = audioSt === "pending_human_listen"
        ? `<div class="muted-xs">🎧 <strong>4. 自定义 BGM：</strong>待人工试听确认（机器不自动标音频通过）</div>`
        : `<div class="muted-xs">ℹ️ <strong>4. 自定义 BGM：</strong>不适用（沿用原版音乐）</div>`;

      bd.innerHTML = `${layerRow}${shotRow}${gimHtml}${audioRow}`;
      if ($("btnRetryHeadlessShot")) $("btnRetryHeadlessShot").onclick = () => runHeadlessStageVerify();
      if ($("btnRetestGimmicksIso")) $("btnRetestGimmicksIso").onclick = () => runIsolatedGimmicksRetest();
    }
    toast(
      passed
        ? "✅ 实机无头截图与地形机关验收完成！"
        : (gimStatus === "inconclusive"
          ? `⚠️ 双层画面已加载，${enabledCnt} 个机关合计触发 ${totalTrigs} 次，需逐个复测确认`
          : "⚠️ 实机检查存在未通过或待重试项，请查看明细"),
      !passed
    );
  }

  async function runHeadlessStageVerify() {
    if (!state.pid) return;
    const reqPid = state.pid;
    try {
      await scheduleSave(true);
      toast("📸 正在无头运行真实 yyh_hd.dll 365 帧并验收地形机关...");
      const res = await apiStructuredVerify("POST", `/api/v1/projects/${encodeURIComponent(reqPid)}/playtest`, {
        p1_slug: $("selTestP1").value, p2_slug: $("selTestP2").value, headless: true, headless_frames: 365, inspector: true,
      });
      if (state.pid !== reqPid) return;
      renderStageVerifyResult(res, reqPid);
    } catch (e) { toast(`实机验收请求失败: ${e.message}`, true); }
  }

  async function runIsolatedGimmicksRetest() {
    if (!state.pid) return;
    const reqPid = state.pid;
    try {
      await scheduleSave(true);
      toast("🔬 正在临时副本中逐个隔离复测每个地形机关（不改动当前地图）...");
      const res = await apiStructuredVerify("POST", `/api/v1/projects/${encodeURIComponent(reqPid)}/verify-gimmicks`, {
        p1_slug: $("selTestP1").value, p2_slug: $("selTestP2").value, headless_frames: 365,
      });
      if (state.pid !== reqPid) return;
      renderStageVerifyResult(res, reqPid);
    } catch (e) { toast(`逐个复测失败: ${e.message}`, true); }
  }

  $("btnHeadlessShot").addEventListener("click", runHeadlessStageVerify);

  // ---- Interactive Canvas Click to Select Gimmick & 60fps Live Preview ----
  $("rngCamX").addEventListener("input", () => {
    state.camX = parseFloat($("rngCamX").value);
    $("lblCamX").textContent = `${Math.round(state.camX)}px`;
    $("chkAutoPan").checked = false;
  });

  canvas.addEventListener("click", (ev) => {
    if (!state.cfg || !state.cfg.gimmicks.length) return;
    const rect = canvas.getBoundingClientRect();
    const cx = ((ev.clientX - rect.left) / rect.width) * 1280;
    const cy = ((ev.clientY - rect.top) / rect.height) * 768;
    const nx = cx / 1280.0;
    if (cy < 520 || cy > 740) return;
    const idx = state.cfg.gimmicks.findIndex((g) => nx >= g.x_min && nx <= g.x_max);
    if (idx >= 0) {
      state.selGimmickIdx = idx;
      switchTab("gimmicks");
      renderGimmickList();
    }
  });

  function drawTiledPlane(img, scrollX, yCrop) {
    if (!img) return;
    const sx = ((scrollX % 2048) + 2048) % 2048;
    const firstW = Math.min(1280, 2048 - sx);
    ctx.drawImage(img, sx, yCrop, firstW, 768, 0, 0, firstW, 768);
    if (firstW < 1280) {
      ctx.drawImage(img, 0, yCrop, 1280 - firstW, 768, firstW, 0, 1280 - firstW, 768);
    }
  }

  function renderWeatherPreview(vis) {
    const wt = vis.weather_type || "none";
    const inten = vis.weather_intensity ?? 0.65;
    if (wt === "none" || inten <= 0.01) return;
    const spd = vis.weather_speed ?? 1.0;
    const colHex = rgbArrToHex(vis.weather_color);
    const wind = state.cfg?.rules?.wind_force || 0;
    ctx.save();
    for (const p of state.particles) {
      if (wt === "embers" || wt === "spirit_orbs") {
        p.y -= (wt === "embers" ? 2.4 : 1.1) * spd * p.s;
        p.x += Math.sin(state.tSec * 2.4 + p.p) * 1.1 + wind * 0.6;
        if (p.y < -12) { p.y = 780; p.x = Math.random() * 1280; }
        ctx.fillStyle = colHex;
        ctx.globalAlpha = Math.min(0.95, 0.45 * inten);
        ctx.beginPath();
        ctx.arc(p.x, p.y, wt === "spirit_orbs" ? 4.5 * p.s : 2.6 * p.s, 0, Math.PI * 2);
        ctx.fill();
      } else if (wt === "rain" || wt === "lightning") {
        p.y += 14.0 * spd * p.s;
        p.x += (2.5 + wind) * spd;
        if (p.y > 780) { p.y = -20; p.x = Math.random() * 1280; }
        ctx.strokeStyle = colHex;
        ctx.globalAlpha = Math.min(0.85, 0.35 * inten);
        ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x - 5, p.y - 22); ctx.stroke();
      } else if (wt === "snow" || wt === "petals") {
        p.y += 1.8 * spd * p.s;
        p.x += Math.sin(state.tSec * 1.8 + p.p) * 1.2 + wind * 0.8;
        if (p.y > 780) { p.y = -12; p.x = Math.random() * 1280; }
        ctx.fillStyle = colHex;
        ctx.globalAlpha = Math.min(0.9, 0.55 * inten);
        ctx.beginPath();
        ctx.ellipse(p.x, p.y, wt === "petals" ? 5 * p.s : 3 * p.s, wt === "petals" ? 2.4 * p.s : 3 * p.s, state.tSec + p.p, 0, Math.PI * 2);
        ctx.fill();
      } else if (wt === "matrix_rain") {
        p.y += 7.0 * spd * p.s;
        if (p.y > 780) { p.y = -30; p.x = Math.floor(Math.random() * 64) * 20; }
        ctx.fillStyle = colHex;
        ctx.globalAlpha = Math.min(0.85, 0.42 * inten);
        ctx.fillRect(p.x, p.y, 4, 18);
      } else if (wt === "sandstorm") {
        p.x -= 12.0 * spd * p.s;
        p.y += Math.sin(state.tSec + p.p) * 0.6;
        if (p.x < -40) { p.x = 1320; p.y = Math.random() * 768; }
        ctx.fillStyle = colHex;
        ctx.globalAlpha = Math.min(0.45, 0.22 * inten);
        ctx.fillRect(p.x, p.y, 38 * p.s, 3);
      }
    }
    if (wt === "lightning" && Math.sin(state.tSec * 2.7) > 0.96) {
      ctx.fillStyle = colHex;
      ctx.globalAlpha = 0.28 * inten;
      ctx.fillRect(0, 0, 1280, 768);
    }
    ctx.restore();
  }

  function renderLoop() {
    state.tSec += 1 / 60;
    if (state.cfg && $("chkAutoPan").checked) {
      state.camX = (state.camX + 1.2) % 2048;
      $("rngCamX").value = String(Math.round(state.camX));
      $("lblCamX").textContent = `${Math.round(state.camX)}px`;
    }

    ctx.clearRect(0, 0, 1280, 768);
    if (state.cfg) {
      const vis = state.cfg.visual;
      const seamShift = $("chkShowSeam").checked ? 1024 : 0;
      const sxA = state.camX * vis.scroll_a_mul + seamShift;
      const sxB = state.camX * vis.scroll_b_mul + vis.auto_scroll_b_x * state.tSec * 4.0 + seamShift;

      ctx.save();
      ctx.filter = `brightness(${vis.brightness}) contrast(${vis.contrast}) saturate(${vis.saturation})`;
      drawTiledPlane(state.imgB, sxB, 224);
      drawTiledPlane(state.imgA, sxA, 224);
      ctx.restore();

      // Fog gradient
      if (vis.fog_strength > 0.01) {
        const fc = vis.fog_color.map((c) => Math.round(c * 255));
        const grd = ctx.createLinearGradient(0, 220, 0, 768);
        grd.addColorStop(0, `rgba(${fc[0]},${fc[1]},${fc[2]},0)`);
        grd.addColorStop(1, `rgba(${fc[0]},${fc[1]},${fc[2]},${vis.fog_strength})`);
        ctx.fillStyle = grd;
        ctx.fillRect(0, 0, 1280, 768);
      }

      renderWeatherPreview(vis);

      if (state.imgOv) {
        if (state.imgOv.naturalWidth > 1536) {
          const ovMul = (typeof vis.scroll_overlay_mul === "number" && vis.scroll_overlay_mul >= 0) ? vis.scroll_overlay_mul : vis.scroll_a_mul;
          const sxOv = state.camX * ovMul + seamShift;
          ctx.save();
          ctx.filter = `brightness(${vis.brightness}) contrast(${vis.contrast}) saturate(${vis.saturation})`;
          drawTiledPlane(state.imgOv, sxOv, 224);
          ctx.restore();
        } else {
          ctx.drawImage(state.imgOv, 0, 0, 1280, 768);
        }
      }

      // Vignette
      if (vis.vignette > 0.01) {
        const vg = ctx.createRadialGradient(640, 384, 240, 640, 384, 760);
        vg.addColorStop(0, "rgba(0,0,0,0)");
        vg.addColorStop(1, `rgba(0,0,0,${Math.min(0.8, vis.vignette * 0.72)})`);
        ctx.fillStyle = vg;
        ctx.fillRect(0, 0, 1280, 768);
      }

      // Lighting simulator
      const lsim = $("selLightSim").value;
      if (lsim === "super") {
        ctx.fillStyle = "rgba(4,8,20,0.52)";
        ctx.fillRect(0, 0, 1280, 768);
      } else if (lsim === "flash") {
        ctx.fillStyle = "rgba(255,255,255,0.42)";
        ctx.fillRect(0, 0, 1280, 768);
      }

      // Gimmick Zones & Cage Walls
      if ($("chkShowZones").checked) {
        const rul = state.cfg.rules;
        if (rul.arena_left_pct > 0.005) {
          const lx = rul.arena_left_pct * 1280;
          ctx.fillStyle = "rgba(56,189,248,0.22)"; ctx.fillRect(0, 128, lx, 640);
          ctx.fillStyle = "rgba(125,211,252,0.85)"; ctx.fillRect(lx - 2, 128, 4, 640);
        }
        if (rul.arena_right_pct < 0.995) {
          const rx = rul.arena_right_pct * 1280;
          ctx.fillStyle = "rgba(56,189,248,0.22)"; ctx.fillRect(rx, 128, 1280 - rx, 640);
          ctx.fillStyle = "rgba(125,211,252,0.85)"; ctx.fillRect(rx - 2, 128, 4, 640);
        }
        state.cfg.gimmicks.forEach((g, idx) => {
          if (!g.enabled) return;
          const x0 = g.x_min * 1280, x1 = g.x_max * 1280;
          const y0 = g.lane === "back" ? 558 : (g.lane === "front" ? 640 : 566);
          const y1 = g.lane === "back" ? 626 : (g.lane === "front" ? 722 : 720);
          const pulse = 0.65 + 0.35 * Math.sin(state.tSec * 5.0 + idx * 1.4);
          ctx.save();
          ctx.fillStyle = g.color || "#38bdf8";
          ctx.globalAlpha = idx === state.selGimmickIdx ? 0.36 : 0.22 * pulse;
          ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
          ctx.globalAlpha = idx === state.selGimmickIdx ? 1.0 : 0.85;
          ctx.strokeStyle = idx === state.selGimmickIdx ? "#ffffff" : (g.color || "#38bdf8");
          ctx.lineWidth = idx === state.selGimmickIdx ? 3 : 2;
          ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
          ctx.fillStyle = "#ffffff";
          ctx.font = "bold 14px 'Microsoft YaHei', sans-serif";
          ctx.fillText(window.__yyhTr ? window.__yyhTr(g.name) : g.name, x0 + 6, y0 + 18);
          ctx.restore();
        });
      }

      // Safe-zone guides
      if ($("chkShowSafe").checked) {
        ctx.save();
        ctx.fillStyle = "rgba(239,68,68,0.18)";
        ctx.fillRect(0, 0, 1280, 128);
        ctx.strokeStyle = "rgba(248,113,113,0.9)"; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(0, 128); ctx.lineTo(1280, 128); ctx.stroke();
        ctx.strokeStyle = "rgba(192,132,252,0.9)";
        ctx.beginPath(); ctx.moveTo(0, 560); ctx.lineTo(1280, 560); ctx.stroke();
        ctx.strokeStyle = "rgba(74,222,128,0.9)";
        ctx.beginPath(); ctx.moveTo(0, 640); ctx.lineTo(1280, 640); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(0, 722); ctx.lineTo(1280, 722); ctx.stroke();
        ctx.fillStyle = "#fde68a"; ctx.font = "bold 13px Consolas, monospace";
        ctx.fillText("HUD SAFE ZONE (TOP 128px)", 16, 26);
        ctx.fillText("BACK LANE FLOOR (y=560..626)", 16, 554);
        ctx.fillText("FRONT LANE FLOOR (y=640..722)", 16, 634);
        ctx.restore();
      }
      if ($("chkShowSeam").checked) {
        ctx.save();
        ctx.strokeStyle = "#fb923c"; ctx.lineWidth = 2; ctx.setLineDash([8, 6]);
        ctx.beginPath(); ctx.moveTo(640, 0); ctx.lineTo(640, 768); ctx.stroke();
        ctx.restore();
      }
    }
    requestAnimationFrame(renderLoop);
  }

  // ---- AI Agent Quick-Start Prompt Generator & Copy Controls ----
  const STAGE_TAB_INFO_EN = {
    layers: {
      name: "Stage Canvas",
      focus: "Follow /api/v1/blueprint.png safe-zone guidelines to generate or upload 2048×1024 dual-plane art (Plane B seamless RGB far background + Plane A RGBA foreground with transparent sky, back lane floor y=686..790, front lane floor y=790..948), and run seamless + strip_sky to remove wrap seams and sky halos",
    },
    visual: {
      name: "Lighting & Weather",
      focus: "Configure the 9 real-time 60fps GPU weather shaders (embers / rain / snow / petals / spirit_orbs / lightning / sandstorm / matrix_rain / none) and color grading so fighters stay crisp under normal lighting, super dimming, and hit flash",
    },
    gimmicks: {
      name: "Terrain Gimmicks",
      focus: "Configure global arena physics (dual/single lane, gravity scale, wind, SP/HP regen, starting SP, Red-HP mode, cage walls) and up to 8 real-time 68000 WRAM terrain gimmicks (spirit_well / heal_zone / hazard_burn / jump_pad / lightning_strike / speed_wind / ice_slide / power_altar), ensuring playtest triggers > 0",
    },
    audio: {
      name: "Audio & Base Stage",
      focus: "Synthesize or upload looping 44.1 kHz stereo WAV battle BGM and set audio mix mode (mix recommended: SMPS-68K precision muting silences vanilla music while keeping 100% of original hit SFX and fighter voices)",
    },
    publish: {
      name: "Audit & Publish",
      focus: "Pass GET /audit (5-dimension score ≥ 85), run POST /playtest (headless OpenGL 3.3 verification checking tex_b/tex_a & gimmick triggers > 0 plus visual screenshot inspection), then export .yyhstage or install to stage_mods/ (in-game Ctrl+F7 hot-reload)",
    },
  };

  function buildStageAgentPrompt(preset = "new_stage") {
    const isEn = window.__yyhGetLang?.() === "en";
    const base = window.location.origin;
    const pid = state.pid || "my_custom_stage";
    const nameZh = ($("inpNameZh")?.value || state.cfg?.meta?.name_zh || state.cfg?.name_zh || "").trim();
    const nameEn = ($("inpNameEn")?.value || state.cfg?.meta?.name_en || state.cfg?.name_en || "").trim();
    const projLabel = isEn
      ? (nameEn && nameEn !== pid ? `"${pid}" (${nameEn})` : `"${pid}"`)
      : (nameZh && nameZh !== pid ? `"${pid}"（${nameZh}）` : `"${pid}"`);
    const tabKey = getActiveStageTab();
    const tabInfo = (isEn ? STAGE_TAB_INFO_EN : STAGE_TAB_INFO)[tabKey] || (isEn ? STAGE_TAB_INFO_EN.layers : STAGE_TAB_INFO.layers);

    if (isEn) {
      if (preset === "remix_stage") {
        return [
          `Act as my AI Agent for Yu Yu Hakusho: Makyou Toitsusen — Stage Studio to [import and remix an existing .yyhstage arena mod].`,
          ``,
          `1. Service Discovery & Rules (Read First):`,
          `- Stage Studio URL: ${base} (first call GET ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json, ${base}/api/v1/catalog; locally you can use \`from stage_studio.studio_client import StageStudioClient; api = StageStudioClient("${base}")\`)`,
          `- If present in workspace, read: .agents/skills/yyh-stage-creator/SKILL.md`,
          `- Compliance red line: 100% zero copyrighted ROM assets; never modify or copy original ROM files/sprites.`,
          `- Active context: Project ${projLabel} · Active Tab [${tabInfo.name}]`,
          ``,
          `2. Remix Workflow & Verification Gates:`,
          `- Check installed stages in /catalog and call POST /api/v1/projects/import (or edit active project "${pid}" directly).`,
          `- Adjust 2048×1024 dual-plane art, 9 GPU weather shaders, arena physics, 8 real-time 68000 WRAM gimmicks, or looping WAV BGM as requested.`,
          `- Must pass: GET /audit (≥85/100) and POST /playtest (headless=true, headless_frames=365, verifying tex_b/tex_a hit & gimmick triggers > 0 + visually inspecting the screenshot), then export/install .yyhstage (in-game Ctrl+F7 hot-reload).`,
          ``,
          `[Target stage & specific remix ideas:]`,
        ].join("\n");
      }
      if (preset === "section") {
        return [
          `Act as my YYH Stage Studio AI Agent focused on the [${tabInfo.name}] tab.`,
          ``,
          `1. Studio Connection & Context:`,
          `- Stage Studio URL: ${base} (first read GET ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json, ${base}/api/v1/catalog)`,
          `- Target project: ${projLabel}`,
          `- Skill reference: .agents/skills/yyh-stage-creator/SKILL.md`,
          `- Compliance red line: Zero copyrighted ROM assets; use only original, procedural, or compliant artwork.`,
          ``,
          `2. Focus Tasks for This Tab:`,
          `- ${tabInfo.focus}.`,
          `- Verify completion with GET /audit and POST /playtest headless OpenGL 3.3 screenshots; if any local tool/asset is missing, complete all reachable steps and note what is missing.`,
          ``,
          `[Specific edits I want in this section:]`,
        ].join("\n");
      }
      return [
        `Act as my AI Agent for Yu Yu Hakusho: Makyou Toitsusen — Stage Studio to build a [100% zero-ROM-asset custom battle stage (.yyhstage)] from scratch.`,
        ``,
        `1. Service Discovery & Rules (Read First):`,
        `- Stage Studio URL: ${base} (first call GET ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json, ${base}/api/v1/catalog; check safe zones at ${base}/api/v1/blueprint.png; locally you can use \`from stage_studio.studio_client import StageStudioClient; api = StageStudioClient("${base}")\`)`,
        `- If present in workspace, read: .agents/skills/yyh-stage-creator/SKILL.md`,
        `- Compliance red line: Never touch original .md ROMs or embed ROM textures; .yyhstage contains only original dual-plane PNGs, config JSON, and optional looping WAV BGM.`,
        `- Active context: Project ${projLabel} · Active Tab [${tabInfo.name}]`,
        ``,
        `2. End-to-End Creation & Verification Gates:`,
        `- (1) Concept & Dual-Plane Art: Align on theme & gameplay first, then generate or import 2048×1024 Plane B (seamless RGB far layer) and Plane A (RGBA foreground with transparent sky, back lane y=686..790, front lane y=790..948), running seamless / strip_sky.`,
        `- (2) Weather, Physics & Gimmicks: Configure 9 GPU weather shaders, arena physics (gravity/wind/SP regen/lane lock), up to 8 live 68000 WRAM gimmicks (Spirit Well / Magma / Launch Pad / Lightning / Ice / Fury Altar), and optional looping WAV BGM (mix mode preserves original SFX & voices).`,
        `- (3) Audit & Real OpenGL 3.3 Playtest: Pass GET /audit (≥85/100), run POST /playtest (headless=true, headless_frames=365) proving tex_b/tex_a load and enabled gimmicks triggers > 0, visually inspect the screenshot, then install to stage_mods/ (in-game Ctrl+F7 hot-reload).`,
        ``,
        `[Stage theme, weather atmosphere & gimmick ideas (leave blank to get 3 proposals):]`,
      ].join("\n");
    }

    if (preset === "remix_stage") {
      return [
        `请作为我的《幽游白书 · 魔强统一战》地图工坊 AI Agent，协助【导入已有 .yyhstage 地图进行二次魔改】。`,
        ``,
        `1. 服务发现与规范（先读再动工）：`,
        `- 地图工坊地址：${base}（先调用 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog；本地可用 \`from stage_studio.studio_client import StageStudioClient; api = StageStudioClient("${base}")\`）`,
        `- 若工作区存在请先阅读：.agents/skills/yyh-stage-creator/SKILL.md`,
        `- 合规红线：100% 零版权 ROM 资产，严禁改写或复制原版 ROM/贴图。`,
        `- 当前上下文：工程 ${projLabel} · 当前板块【${tabInfo.name}】`,
        ``,
        `2. 二改工作流与验收门禁：`,
        `- 查 /catalog 的已安装地图并调用 POST /api/v1/projects/import 导入为新工程（或直接编辑当前工程 "${pid}"）。`,
        `- 按需求调整 2048×1024 双层画布、9 种 GPU 天气着色器、场地物理规则、8 种 68000 WRAM 地形机关或循环 WAV BGM。`,
        `- 必须通过：GET /audit（≥85 分）、POST /playtest（headless=true, headless_frames=365，验证 tex_b/tex_a 命中与机关 triggers>0 并目视检查截图），再导出/安装 .yyhstage（局内 Ctrl+F7 免重启热重载）。`,
        ``,
        `【我想导入并魔改的目标地图与具体改法是：】`,
      ].join("\n");
    }

    if (preset === "section") {
      return [
        `请作为我的《幽游白书 · 魔强统一战》地图工坊 Agent，聚焦协助处理【${tabInfo.name}】板块。`,
        ``,
        `1. 工坊连接与上下文：`,
        `- 地图工坊地址：${base}（先读 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog）`,
        `- 目标工程：${projLabel}`,
        `- 参考技能：.agents/skills/yyh-stage-creator/SKILL.md`,
        `- 合规红线：零原版 ROM 资产，仅使用原创/程序生成/合规素材。`,
        ``,
        `2. 本板块重点任务：`,
        `- ${tabInfo.focus}。`,
        `- 完成后请用 GET /audit 与 POST /playtest 无头 OpenGL 3.3 截图提供实机核对证据；若本地缺少某项工具或素材，请完成可达步骤并写明缺项。`,
        ``,
        `【我在这块的具体调整需求：】`,
      ].join("\n");
    }

    // Default: "new_stage"
    return [
      `请作为我的《幽游白书 · 魔强统一战》地图工坊 AI Agent，协助从零创作一张【100% 零版权合规自定义战斗舞台（.yyhstage）】。`,
      ``,
      `1. 服务发现与规范（先读再动工）：`,
      `- 地图工坊地址：${base}（先调用 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog；参考构图安全区 ${base}/api/v1/blueprint.png；本地可用 \`from stage_studio.studio_client import StageStudioClient; api = StageStudioClient("${base}")\`）`,
      `- 若工作区存在请先阅读：.agents/skills/yyh-stage-creator/SKILL.md`,
      `- 合规红线：绝不修改原版 .md ROM，绝不混入原版贴图；.yyhstage 仅包含原创双层 PNG、配置 JSON 与可选循环 WAV BGM。`,
      `- 当前上下文：工程 ${projLabel} · 当前板块【${tabInfo.name}】`,
      ``,
      `2. 端到端创作工作流与验收门禁：`,
      `- ① 舞台立意与双层画布：先对齐主题风格与玩法机制，再生成或导入 2048×1024 Plane B（远景无缝 RGB）与 Plane A（前景 RGBA，上部透明天空、后线地面 y=686..790、前线主战地面 y=790..948），运行 seamless / strip_sky 消除接缝。`,
      `- ② 光影天气与地形机关：配置 9 种 GPU 天气着色器、场地物理规则（重力/风力/灵力回复/单双线）与最多 8 个真实 68000 WRAM 地形机关（灵力涌泉/灼烧/弹射跳板/天雷/冰面/狂暴祭坛等），可选合成或上传循环 WAV BGM（mix 模式保留原版打击与语音）。`,
      `- ③ 质检与真机 OpenGL 3.3 验收：通过 GET /audit（≥85 分），调用 POST /playtest（headless=true, headless_frames=365）确认 tex_b/tex_a 均加载且启用机关 triggers > 0，并目视检查实机截图（角色落脚、HUD 可读、无接缝），最后安装至启动器 stage_mods/（局内 Ctrl+F7 热重载）。`,
      ``,
      `【我想创作的舞台主题、天气氛围与特色地形机关是（可留空让你给我 3 个方案挑选）：】`,
    ].join("\n");
  }

  async function copyTextSafe(text) {
    if (navigator.clipboard && window.isSecureContext !== false) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {}
    }
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      if (ok) return true;
    } catch {}
    return false;
  }

  let stageModalPreset = "new_stage";
  let stageTaskSeq = 0;

  function getActiveStageDraft() {
    if (state.pid) {
      return state.projectDrafts[state.pid] || { goal: "", preserve: "", agent_mode: "local" };
    }
    if (state.pendingHandoff && !state.pendingHandoff.boundPid) {
      return state.pendingHandoff;
    }
    return { goal: "", preserve: "", agent_mode: "local" };
  }

  async function buildStageUnifiedTask(preset = "new_stage") {
    const isEn = window.__yyhGetLang?.() === "en";
    const route = preset === "section" ? "continue" : "stage";
    const activeDraft = getActiveStageDraft();
    const modalOpen = Boolean($("modalAgentPrompt") && !$("modalAgentPrompt").classList.contains("hidden"));
    const agentMode = (modalOpen && $("stPromptAgentMode")?.value) || activeDraft.agent_mode || "local";
    const goal = ((modalOpen && $("stPromptGoal")) ? $("stPromptGoal").value : (activeDraft.goal || "")).trim();
    const preserve = (activeDraft.preserve || "").trim();
    // A4: Whenever a real stage project is open (`state.pid`), ALWAYS bind it as `existing` with ID, name & revision!
    const isNewMode = !state.pid;
    const payload = {
      studio: "stage",
      route,
      project_mode: isNewMode ? "new" : "existing",
      lang: isEn ? "en" : "zh",
      agent_mode: agentMode,
      studio_url: window.location.origin,
      stage_studio_url: window.location.origin,
      project: isNewMode ? {} : {
        id: state.pid || "",
        name: state.cfg?.name || state.pid || "",
        revision: state.revision || "",
        weather_type: state.cfg?.visual?.weather_type || "none",
        gimmick_count: (state.cfg?.gimmicks || []).filter((g) => g.enabled !== false).length,
        has_bgm: Boolean(state.detail?.bgm?.exists),
      },
      selection: {
        tab: getActiveStageTab(),
      },
      goal,
      preserve,
    };
    const resp = await fetch("/api/v1/task/build", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const res = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
    if (!resp.ok || res.ok === false || !res.prompt) {
      throw new Error(res.error || `地图工坊任务构建失败 (HTTP ${resp.status})`);
    }
    return res.prompt || "";
  }

  async function refreshStagePromptModal() {
    const ta = $("txtAgentPromptModal");
    if (!ta) return;
    const seq = ++stageTaskSeq;
    try {
      const txt = await buildStageUnifiedTask(stageModalPreset);
      if (seq !== stageTaskSeq) return;
      ta.value = txt;
    } catch (e) {
      if (seq !== stageTaskSeq) return;
      ta.value = "";
      toast(e.message, true);
    }
  }

  function openStagePromptModal(preset = "new_stage") {
    updatePromptSectionLabel();
    stageModalPreset = preset;
    const modal = $("modalAgentPrompt");
    const ta = $("txtAgentPromptModal");
    if (!modal || !ta) return;
    modal.querySelectorAll("[data-mp]").forEach((b) => {
      b.classList.toggle("active", b.dataset.mp === stageModalPreset);
    });
    modal.classList.remove("hidden");
    refreshStagePromptModal();
  }

  async function copyStagePrompt(preset = "new_stage") {
    let txt = "";
    try {
      txt = await buildStageUnifiedTask(preset);
    } catch (e) {
      toast(e.message, true);
      return { ok: false, blocked: true, error: "task_build_failed", message: e.message };
    }
    const ok = await copyTextSafe(txt);
    const tabName = (STAGE_TAB_INFO[getActiveStageTab()] || STAGE_TAB_INFO.layers).name;
    const lblMap = { new_stage: "舞台地图共创任务", remix_stage: "已有地图二次魔改", section: `当前板块「${tabName}」` };
    if (ok) {
      toast(`📋 已复制「${lblMap[preset] || "地图工坊"}」任务（等待外部 Agent 返回结果）`);
      const btn = $("btnTopCopyPrompt");
      if (btn) {
        btn.classList.add("copied");
        btn.textContent = "✅ 已复制任务";
        clearTimeout(btn._t);
        btn._t = setTimeout(() => {
          btn.classList.remove("copied");
          btn.textContent = "🤖 复制提示词";
        }, 1800);
      }
      return { ok: true, prompt: txt, copied: true };
    } else {
      openStagePromptModal(preset);
      toast("剪贴板受限，已在弹窗中展开任务供手动复制（尚未复制成功）", true);
      return { ok: true, prompt: txt, copied: false, manual_copy_available: true };
    }
  }

  const stTopCopyBtn = $("btnTopCopyPrompt");
  const stTopMenuBtn = $("btnTopPromptMenu");
  const stPromptMenu = $("agentPromptMenu");
  const closeStPromptMenu = () => {
    if (stPromptMenu) stPromptMenu.classList.add("hidden");
    if (stTopMenuBtn) stTopMenuBtn.setAttribute("aria-expanded", "false");
  };
  if (stTopCopyBtn) {
    stTopCopyBtn.addEventListener("click", () => {
      closeStPromptMenu();
      copyStagePrompt("new_stage");
    });
  }
  if (stTopMenuBtn && stPromptMenu) {
    stTopMenuBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      updatePromptSectionLabel();
      const willOpen = stPromptMenu.classList.contains("hidden");
      stPromptMenu.classList.toggle("hidden", !willOpen);
      stTopMenuBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    stPromptMenu.querySelectorAll("[data-prompt-preset]").forEach((item) => {
      item.addEventListener("click", () => {
        const p = item.dataset.promptPreset;
        closeStPromptMenu();
        if (p === "preview") openStagePromptModal("new_stage");
        else copyStagePrompt(p);
      });
    });
    document.addEventListener("click", (e) => {
      if (!stPromptMenu.classList.contains("hidden") && !$("agentPromptWrap")?.contains(e.target)) {
        closeStPromptMenu();
      }
    });
  }
  if ($("btnHeroCopyPrompt")) $("btnHeroCopyPrompt").addEventListener("click", () => copyStagePrompt("new_stage"));
  if ($("btnPubCopyPrompt")) $("btnPubCopyPrompt").addEventListener("click", () => copyStagePrompt("new_stage"));
  if ($("btnPubPreviewPrompt")) $("btnPubPreviewPrompt").addEventListener("click", () => openStagePromptModal("new_stage"));
  const stModal = $("modalAgentPrompt");
  if (stModal) {
    stModal.querySelectorAll("[data-mp]").forEach((b) => {
      b.addEventListener("click", () => {
        stageModalPreset = b.dataset.mp;
        stModal.querySelectorAll("[data-mp]").forEach((x) => x.classList.toggle("active", x === b));
        refreshStagePromptModal();
      });
    });
    if ($("stPromptAgentMode")) {
      $("stPromptAgentMode").addEventListener("change", () => {
        if (state.pid) {
          state.projectDrafts[state.pid] = { ...(state.projectDrafts[state.pid] || {}), agent_mode: $("stPromptAgentMode").value };
        }
        refreshStagePromptModal();
      });
    }
    if ($("stPromptGoal")) {
      $("stPromptGoal").addEventListener("input", () => {
        if (state.pid) {
          state.projectDrafts[state.pid] = { ...(state.projectDrafts[state.pid] || {}), goal: $("stPromptGoal").value };
        }
        refreshStagePromptModal();
      });
    }
    stModal.addEventListener("click", (e) => { if (e.target === stModal) stModal.classList.add("hidden"); });
    if ($("btnCopyAgentPromptModal")) {
      $("btnCopyAgentPromptModal").addEventListener("click", async () => {
        const ok = await copyTextSafe($("txtAgentPromptModal").value);
        if (ok) {
          toast("📋 已复制地图工坊 AI Agent 提示词！");
          stModal.classList.add("hidden");
        } else {
          $("txtAgentPromptModal").select();
          toast("请按 Ctrl+C 复制已选中的提示词", true);
        }
      });
    }
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeStPromptMenu();
      if (stModal && !stModal.classList.contains("hidden")) stModal.classList.add("hidden");
    }
  });
  updatePromptSectionLabel();
  window.__yyhOnLangChange?.(() => {
    const m = $("modalAgentPrompt");
    if (m && !m.classList.contains("hidden")) {
      refreshStagePromptModal();
    }
  });

  window.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
      ev.preventDefault();
      scheduleSave(true).then(() => toast("💾 配置已保存"));
    }
  });

  window.__yyhGetStudioContext = () => {
    const isNewMode = !state.pid;
    const activeDraft = getActiveStageDraft();
    const modalOpen = Boolean($("modalAgentPrompt") && !$("modalAgentPrompt").classList.contains("hidden"));
    return {
      studio: "stage",
      route: "stage",
      project_mode: isNewMode ? "new" : "existing",
      project_id: isNewMode ? "" : (state.pid || ""),
      project_name: isNewMode ? "" : (state.cfg?.name || state.pid || ""),
      revision: isNewMode ? "" : (state.revision || ""),
      lang: window.__yyhGetLang?.() || "zh",
      agent_mode: (modalOpen && $("stPromptAgentMode")?.value) || activeDraft.agent_mode || "local",
      goal: ((modalOpen && $("stPromptGoal")) ? $("stPromptGoal").value : (activeDraft.goal || "")).trim(),
      preserve: (activeDraft.preserve || "").trim(),
      studio_url: window.location.origin,
      selection: {
        tab: getActiveStageTab(),
      },
    };
  };

  window.__yyhCopyActiveTask = async () => {
    const modalOpen = Boolean($("modalAgentPrompt") && !$("modalAgentPrompt").classList.contains("hidden"));
    if (modalOpen && $("txtAgentPromptModal")?.value.trim()) {
      const txt = $("txtAgentPromptModal").value;
      const copied = await copyTextSafe(txt);
      return { ok: true, prompt: txt, copied };
    }
    return copyStagePrompt(stageModalPreset || "new_stage");
  };

  window.__yyhReceiveStudioHandoff = (draft) => {
    if (!draft || typeof draft !== "object") return;
    state.pendingHandoff = { ...draft, boundPid: null };
    state.savedHandoffDraft = { ...draft };
    if (!state.pid) {
      if ($("stPromptGoal") && draft.goal !== undefined) $("stPromptGoal").value = draft.goal;
      if ($("stPromptAgentMode") && draft.agent_mode) $("stPromptAgentMode").value = draft.agent_mode;
    }
    toast(`🏯 已带入地图共创草稿：${draft.goal || "新建自定义地图"}`);
    openStagePromptModal("new_stage");
  };
  if (window.__yyhPendingHandoff) {
    const h = window.__yyhPendingHandoff;
    window.__yyhPendingHandoff = null;
    window.__yyhReceiveStudioHandoff(h);
  }

  initParticles();
  loadCatalog().catch((e) => toast(`初始化失败: ${e.message}`, true));
  requestAnimationFrame(renderLoop);
})();
