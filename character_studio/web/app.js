// Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
// Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
// See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
// third-party platform/lobby integration, and rebranded redistribution are prohibited.
/* YYH Character Studio — Interactive Fighting Game IDE Frontend
 * Features:
 *  - 60fps Animation Player with Street Fighter 6 Frame-Data Meter & Onion Skin
 *  - Interactive Drag & 8-Handle Resize Canvas for Treasure Hitbox / Hurtbox / Pushbox / GuardBox
 *  - 112x112 Mega Drive 4bpp Pixel Studio with 8x8 VRAM Tile Grid, Foot-Baseline Lock & PNG Auto-Importer
 *  - True 9-bit MD CRAM 4P Palette Editor with HUD-Safe Guards
 *  - Zero-Assembly Parametric Special Move Builder + Live Trajectory Visualizer
 *  - 1-Click Real MD ROM Compiler, .yyhchar Exporter/Importer & Live Playtest Launchers
 */
(() => {
  "use strict";

  const CANVAS_W = 112;
  const CANVAS_H = 112;
  const CENTER_X = 56;
  const GROUND_Y = 78;
  const MD_LEVELS = [0, 34, 68, 102, 136, 170, 204, 238];

  const state = {
    meta: { palette_roles: [], anim_catalog: [] },
    projects: [],
    pid: null,
    proj: null,
    framesInfo: [],
    totalTiles: 0,
    portraitB64: "",
    kanjiB64: "",
    lastBuild: null,
    lastQuality: null,
    officialRom: null,
    vanillaInfo: null,
    newProjMode: "original",
    dirty: false,

    // Cache of raw 112x112 Uint8Array indexed pixels per frame name
    pixelCache: new Map(),

    // Animation & Hitbox Studio state
    animId: "128", // Default to 5A Jab so user immediately sees red hitbox + blue hurtboxes!
    kfIdx: 0,
    animPlaying: false,
    animTickAcc: 0,
    animLastTs: 0,
    animSpeed: 1.0,
    animZoom: 4,
    animPal: "p1",
    selectedBox: null, // { type: 'attack'|'guard'|'hurt'|'push', idx: number }
    dragState: null,

    // Sprite & Pixel Studio state
    activeFrame: "idle_1",
    pixTool: "pencil",
    pixColor: 11,
    pixBrush: 1,
    pixPal: "p1",
    pixUndo: [],
    pixDrawing: false,
    pixDirty: false,

    // Palette tab state
    editPalKey: "p1",

    // Voice & SFX Studio state
    voiceSummary: null,
    voiceReport: null,
    voiceAudio: null,
    playingVoiceSlot: -1,
    voiceUploadSlot: 0,
    voicePlayAllCancel: false,
    recState: null, // { slot, stream, ctx, src, proc, chunks, sampleRate, timer }

    // Modular Skill Stage & FX Sprite Workshop state
    activeSkillKey: "ground_projectile",
    skillSimTick: 0,
    skillSimPaused: false,
    skillSimLastTs: 0,
    fxReport: null,
    fxPixelCache: new Map(), // fxKey -> { w, h, pixels: Uint8Array, is_custom, style }
    activeFxKey: "proj_orb",
    fxTool: "pencil",
    fxColor: 11,
    fxDrawing: false,
    fxDirty: false,

    // v1.7 Authentic Native ROM Special Moves & 1994 FX state (vanilla_mod)
    vanillaSkillView: "native", // "native" | "bonus"
    activeNativeMoveId: null,
    activeNativeVariantIdx: 0,
    activeNativeFxMeta: null,
    activeNativeFxKey: null,

    // v2.0 Physique Ruler, Skill-Forge Linter & Showcase Recording
    physiqueRuler: "",
    skillLintIssues: [],
    nativeSimTick: 0,
    nativeSimPaused: false,
    nativeSimLastTs: 0,
    nativeFxImgCache: new Map(), // metaSlot -> HTMLImageElement
  };

  // --- Helpers ---
  const $ = (id) => document.getElementById(id);
  const hex2 = (v) => "0x" + ((v | 0) & 0xff).toString(16).toUpperCase().padStart(2, "0");
  const parseByte = (s, fallback = 0) => {
    const n = parseInt(String(s).trim(), 16);
    if (!Number.isNaN(n) && String(s).trim().toLowerCase().startsWith("0x")) return Math.max(0, Math.min(255, n));
    const d = parseInt(String(s).trim(), 10);
    return Number.isNaN(d) ? fallback : Math.max(0, Math.min(255, d));
  };
  const rgbCss = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;
  const rgbHex = (c) => "#" + c.map((x) => x.toString(16).padStart(2, "0")).join("");
  const isVanillaMod = () => Boolean(state.proj && state.proj.project_kind === "vanilla_mod");

  let toastTimer = null;
  function toast(msg, kind = "ok") {
    const el = $("toast");
    el.textContent = msg;
    el.className = "toast " + kind;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  function markDirty(flag = true) {
    state.dirty = flag;
    $("dirtyDot").classList.toggle("hidden", !flag);
  }

  async function apiGet(url) {
    const r = await fetch(url);
    const j = await r.json();
    if (!r.ok || j.ok === false) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  async function apiGetStatusOk(url) {
    const r = await fetch(url);
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  async function apiPost(url, body = {}) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    if (!r.ok || j.ok === false) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  async function apiPatch(url, body = {}) {
    const r = await fetch(url, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    if (!r.ok || j.ok === false) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  async function apiPut(url, body = {}) {
    const r = await fetch(url, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    if (!r.ok || j.ok === false) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  async function apiDelete(url) {
    const r = await fetch(url, { method: "DELETE" });
    const j = await r.json();
    if (!r.ok || j.ok === false) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  function b64ToUint8(b64) {
    const bin = atob(b64);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return arr;
  }

  function uint8ToB64(arr) {
    let s = "";
    for (let i = 0; i < arr.length; i++) s += String.fromCharCode(arr[i]);
    return btoa(s);
  }

  async function ensureFramePixels(fname) {
    if (!fname || !state.pid) return new Uint8Array(CANVAS_W * CANVAS_H);
    if (state.pixelCache.has(fname)) return state.pixelCache.get(fname);
    try {
      const res = await apiGet(`/api/projects/${encodeURIComponent(state.pid)}/frame/${encodeURIComponent(fname)}?raw=1`);
      const arr = b64ToUint8(res.pixels_b64);
      state.pixelCache.set(fname, arr);
      return arr;
    } catch {
      return new Uint8Array(CANVAS_W * CANVAS_H);
    }
  }

  function renderIndexedToImageData(ctx, pixels, pal, flipH = false, alphaMul = 1.0) {
    const img = ctx.createImageData(CANVAS_W, CANVAS_H);
    const d = img.data;
    const aVal = Math.round(255 * alphaMul);
    for (let y = 0; y < CANVAS_H; y++) {
      for (let x = 0; x < CANVAS_W; x++) {
        const sx = flipH ? (CANVAS_W - 1 - x) : x;
        const ci = pixels[y * CANVAS_W + sx] & 0x0f;
        if (ci === 0) continue;
        const c = pal[ci] || [255, 0, 255];
        const o = (y * CANVAS_W + x) * 4;
        d[o] = c[0]; d[o + 1] = c[1]; d[o + 2] = c[2]; d[o + 3] = aVal;
      }
    }
    return img;
  }

  // Offscreen helper canvas for nearest-neighbor scaled drawing
  const offCanvas = document.createElement("canvas");
  offCanvas.width = CANVAS_W;
  offCanvas.height = CANVAS_H;
  const offCtx = offCanvas.getContext("2d");

  function drawIndexedSprite(ctx, pixels, pal, dxPx, dyPx, zoom, flipH = false, alphaMul = 1.0) {
    offCtx.clearRect(0, 0, CANVAS_W, CANVAS_H);
    offCtx.putImageData(renderIndexedToImageData(offCtx, pixels, pal, flipH, alphaMul), 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(offCanvas, Math.round(dxPx * zoom), Math.round(dyPx * zoom), CANVAS_W * zoom, CANVAS_H * zoom);
  }

  function frameNameForHbSlot(hbSlot) {
    if (!state.proj) return "idle_1";
    const hb = state.proj.hitboxes[hbSlot];
    const mslot = hb ? hb.meta_slot : hbSlot;
    return state.proj.slot_to_frame[String(mslot)] || state.proj.slot_to_frame[String(hbSlot)] || state.framesInfo[0]?.name || "idle_1";
  }

  // ===========================================================================
  // BOOTSTRAP & PROJECT LOADING
  // ===========================================================================
  async function boot() {
    try {
      state.meta = await apiGet("/api/meta");
      await refreshProjectList();
      if (state.projects.length > 0) {
        await loadProject(state.projects[0].id);
      }
    } catch (e) {
      toast("初始化失败: " + e.message, "err");
    }
  }

  async function refreshProjectList() {
    const res = await apiGet("/api/projects");
    state.projects = res.projects || [];
    const sel = $("projectSelect");
    sel.innerHTML = "";
    for (const p of state.projects) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.project_kind === "vanilla_mod"
        ? `⚡ ${p.name} (原版技能Mod)`
        : `${p.name} (${p.n_frames}帧)`;
      sel.appendChild(opt);
    }
    if (state.pid) sel.value = state.pid;
    refreshOpponentModSelect();
  }

  function refreshOpponentModSelect() {
    const opp = $("selPlaytestOppMod");
    if (!opp) return;
    const prev = opp.value;
    opp.innerHTML = `<option value="">P2: 原版电脑</option>`;
    for (const p of state.projects || []) {
      if (p.id === state.pid) continue;
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `P2 Mod: ${p.name}`;
      opp.appendChild(opt);
    }
    if ([...opp.options].some((o) => o.value === prev)) opp.value = prev;
  }

  async function loadProject(pid) {
    const res = await apiGet(`/api/projects/${encodeURIComponent(pid)}`);
    state.pid = pid;
    state.proj = res.project;
    state.framesInfo = res.frames_info || [];
    state.totalTiles = res.total_tiles || 0;
    state.portraitB64 = res.portrait_b64 || "";
    state.kanjiB64 = res.kanji_b64 || "";
    state.lastBuild = res.last_build || null;
    state.officialRom = res.official_rom || state.meta?.official_rom || null;
    state.vanillaInfo = res.vanilla_info || null;
    state.voiceSummary = res.voice_summary || null;
    state.voiceReport = null;
    stopVoicePlayback();
    state.pixelCache.clear();
    state.fxPixelCache.clear();
    state.nativeFxImgCache.clear();
    state.fxReport = null;
    state.fxDirty = false;
    state.pixUndo = [];
    state.selectedBox = null;
    markDirty(false);
    $("projectSelect").value = pid;

    const van = isVanillaMod();
    if (van) {
      const sm = state.proj.vanilla_skill_mode || "hybrid";
      state.vanillaSkillView = sm === "replace" ? "bonus" : "native";
      const nmFull = state.vanillaInfo?.native_moves_full || [];
      state.activeNativeMoveId = nmFull[0]?.id || null;
      state.activeNativeVariantIdx = 0;
      const fxMetas = state.vanillaInfo?.native_fx_metas || [];
      state.activeNativeFxMeta = fxMetas[0]?.meta_slot ?? null;
      state.activeNativeFxKey = fxMetas[0] ? `${fxMetas[0].hb_id ?? "deco"}_${fxMetas[0].meta_slot}` : null;
      state.nativeSimTick = 0;
      state.nativeSimPaused = false;
    } else {
      state.vanillaSkillView = "bonus";
      state.activeNativeMoveId = null;
      state.activeNativeFxMeta = null;
      state.activeNativeFxKey = null;
    }
    if ($("vanillaSpritesBanner")) $("vanillaSpritesBanner").classList.toggle("hidden", !van);
    if ($("inpHbMetaSlot")) $("inpHbMetaSlot").max = String(Math.max(155, (state.vanillaInfo?.n_meta || 156) - 1));
    if ($("inpKfHbSlot")) $("inpKfHbSlot").max = String(Math.max(180, (state.proj.hitboxes?.length || 181) - 1));
    ["btnOpenImportPng", "btnSaveFrame", "btnReplaceCurrentPng", "btnPixNormalizeAll", "btnScaleAllFrames", "btnPixScaleDown", "btnPixScaleUp", "btnPixScaleApply", "btnAutoGround", "btnPixCenterGround", "btnFlipH", "btnUploadPortrait", "btnGenKanji", "btnAnimScaleDown", "btnAnimScaleUp", "btnAnimCenterGround", "btnAnimMatchIdle"].forEach((bid) => {
      if ($(bid)) $(bid).disabled = van;
    });
    refreshOpponentModSelect();

    updateBankMeter();
    renderProfileTab();
    renderAnimList();
    // Pick 128 (5B Light) if available so Hitbox/Hurtbox studio immediately shines!
    const defaultAnim = state.proj.animations["128"] ? "128" : Object.keys(state.proj.animations)[0] || "0";
    await selectAnim(defaultAnim);

    renderSpriteGrid();
    const firstFr = state.framesInfo.find((f) => f.name === "idle_1" || f.name === "rom_slot_001")?.name || state.framesInfo[0]?.name || "idle_1";
    await selectSpriteFrame(firstFr);

    renderPaletteTab();
    await loadFxReport();
    renderVanillaSkillPanel();
    renderSkillsTab();
    await loadVoicesReport();
    renderBuildReport();
    refreshQualityAudit(false);
    refreshSkillLint();
    const sheetLnk = $("lnkRenderSheet");
    if (sheetLnk) sheetLnk.href = `/api/v1/projects/${encodeURIComponent(pid)}/render-sheet?pal=p1`;
    toast(`已载入工程：${state.proj.profile.name}`);
  }

  function updateQualityPill(rep) {
    const el = $("qualityPill");
    if (!el || !rep) return;
    const sc = rep.score ?? 0;
    const gr = rep.grade || "?";
    el.textContent = `🏅 体检 ${sc}/100 (${gr})`;
    el.className = "quality-pill" + (sc >= 85 && rep.ok ? "" : sc >= 70 ? " warn" : " bad");
    const m = rep.metrics || {};
    el.title = `质量评分 ${sc}/100 (${gr}) · 受击框覆盖 ${m.avg_hurtbox_coverage_pct ?? 0}% · 推挤偏心 ${m.avg_pushbox_dx_px ?? 0}px · 点击查看完整报告`;
  }

  async function refreshQualityAudit(showInPanel = false) {
    if (!state.pid) return null;
    try {
      const rep = await apiGetStatusOk(`/api/v1/projects/${encodeURIComponent(state.pid)}/quality-audit`);
      state.lastQuality = rep;
      updateQualityPill(rep);
      if (showInPanel) renderQualityReportInPanel(rep);
      return rep;
    } catch (e) {
      console.warn("quality-audit failed:", e);
      return null;
    }
  }

  function formatQualitySummaryText(rep) {
    if (!rep) return "";
    const sc = rep.scores || {};
    const m = rep.metrics || {};
    const lines = [
      `🏅 五维质量体检: ${rep.score}/100 (${rep.grade} 级) — ${rep.ok ? "✅ 达标可交付" : "⛔ 未达交付红线"}`,
      `  • VDP 硬件预算 : ${sc.vdp_budget ?? "-"}/20 (总 ${m.total_tiles ?? 0}/4096t, 峰值 ${m.max_frame_tiles ?? 0}t)`,
      `  • 居中与脚底线 : ${sc.alignment ?? "-"}/20 (偏移帧 ${m.off_center_count ?? 0}/${m.used_frames ?? 0}, 偏离地面 ${m.ungrounded_count ?? 0})`,
      `  • 帧间体型一致 : ${sc.scale_consistency ?? "-"}/20 (待机身高 ${m.ref_stand_height ?? 0}px, 体型异常帧 ${m.scale_outlier_count ?? 0})`,
      `  • 判定框贴合度 : ${sc.hitbox_fit ?? "-"}/25 (平均受击框覆盖 ${m.avg_hurtbox_coverage_pct ?? 0}%, 最低 ${m.min_hurtbox_coverage_pct ?? 0}%, 推挤平均偏心 ${m.avg_pushbox_dx_px ?? 0}px)`,
      `  • 技能与配音   : ${sc.skills_voices ?? "-"}/15`,
    ];
    if (rep.hard_errors && rep.hard_errors.length) {
      lines.push("⛔ 阻断项 (必须修复):");
      rep.hard_errors.forEach((e) => lines.push("  - " + e));
    }
    if (rep.advisory_warnings && rep.advisory_warnings.length) {
      lines.push("⚠️ 建议优化:");
      rep.advisory_warnings.forEach((w) => lines.push("  - " + w));
    }
    return lines.join("\n");
  }

  function renderQualityReportInPanel(rep) {
    const panel = $("buildReportPanel");
    if (!panel || !rep) return;
    panel.textContent = formatQualitySummaryText(rep);
  }

  async function applyFrameTransform(fname, opts, successMsg) {
    if (!state.pid || !fname) return null;
    if (state.pixDirty && state.activeFrame === fname) await saveActiveFramePixels();
    const res = await apiPost(
      `/api/v1/projects/${encodeURIComponent(state.pid)}/frames/${encodeURIComponent(fname)}/transform`,
      opts
    );
    state.pixelCache.set(fname, b64ToUint8(res.pixels_b64));
    const fi = state.framesInfo.find((x) => x.name === fname);
    if (fi && res.diag) {
      Object.assign(fi, {
        tiles: res.diag.tiles,
        pieces: res.diag.pieces,
        edge_clipped: res.diag.edge_clipped,
        over_safe_cap: res.diag.over_safe_cap,
        over_hard_cap: res.diag.over_hard_cap,
        foot_y: res.diag.foot_y,
        bbox: res.diag.bbox,
      });
    }
    state.totalTiles = state.framesInfo.reduce((acc, f) => acc + (f.tiles || 0), 0);
    updateBankMeter();
    renderSpriteGrid();
    renderKeyframeStrip();
    syncKeyframeInspector();
    if (state.activeFrame === fname) {
      state.pixDirty = false;
      updatePixelFrameInfo();
      drawPixelCanvas();
    }
    drawAnimCanvas();
    refreshQualityAudit(false);
    const sz = res.size ? `${res.size[0]}×${res.size[1]}px` : "";
    toast(successMsg || `✅ ${fname} 已更新 (${sz}, ${res.diag?.tiles || 0}t)`);
    return res;
  }

  async function runBatchNormalizeFrames() {
    if (!state.pid) return;
    if (state.dirty || state.pixDirty) await saveProject();
    toast("正在批量归一化全帧比例、居中轴 X=56 与脚底线 Y=78...");
    const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/frames/normalize-batch`, {
      fix_scale_outliers: true,
      center_all: true,
      ground_snap: true,
    });
    state.pixelCache.clear();
    const det = await apiGet(`/api/projects/${encodeURIComponent(state.pid)}`);
    state.framesInfo = det.frames_info || [];
    state.totalTiles = det.total_tiles || 0;
    updateBankMeter();
    await ensureFramePixels(state.activeFrame);
    const kf = currentKf();
    if (kf) await ensureFramePixels(frameNameForHbSlot(kf.hb_slot));
    renderSpriteGrid();
    renderKeyframeStrip();
    updatePixelFrameInfo();
    drawPixelCanvas();
    drawAnimCanvas();
    syncKeyframeInspector();
    refreshQualityAudit(false);
    toast(`✅ 已归一化 ${res.frames_changed ?? 0}/${res.frames_total ?? 0} 帧 (基准身高 ${res.ref_stand_height ?? 64}px)！建议再点一次「✨ 贴合全 181 槽」同步判定框。`);
  }

  async function runAutoFitHitboxes(singleHbId = null) {
    if (!state.pid || !state.proj) return;
    if (state.dirty || state.pixDirty) await saveProject();
    if (singleHbId !== null) {
      const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/hitboxes/${singleHbId}/auto-fit`, {});
      if (res.hitbox) state.proj.hitboxes[singleHbId] = res.hitbox;
      renderBoxList();
      renderFrameMeter();
      renderKeyframeStrip();
      drawAnimCanvas();
      refreshQualityAudit(false);
      toast(`✨ 判定框 #${singleHbId} 已贴合至精灵像素！`);
    } else {
      toast("正在按真实像素为全部 181 个判定框槽位自动贴合...");
      const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/hitboxes/auto-fit`, {});
      if (res.hitboxes) state.proj.hitboxes = res.hitboxes;
      state.selectedBox = null;
      syncKeyframeInspector();
      renderFrameMeter();
      renderKeyframeStrip();
      drawAnimCanvas();
      const qa = await refreshQualityAudit(false);
      const qStr = qa ? ` · 体检 ${qa.score}/100 (${qa.grade})` : "";
      toast(`✨ 已自动贴合 ${res.fitted_entries ?? res.fitted_count ?? 181} 个判定框槽位${qStr}！`);
    }
  }

  function updateBankMeter() {
    const fill = $("bankMeterFill");
    if (isVanillaMod()) {
      $("bankMeterText").textContent = "🔒 0资产直读";
      fill.style.width = "100%";
      fill.className = "meter-fill";
      return;
    }
    const pct = Math.min(100, (state.totalTiles / 4096) * 100);
    const kb = (state.totalTiles * 32 / 1024).toFixed(1);
    $("bankMeterText").textContent = `${state.totalTiles} / 4096 t (${kb}KB)`;
    fill.style.width = pct.toFixed(1) + "%";
    fill.className = "meter-fill" + (pct > 95 ? " over" : pct > 82 ? " warn" : "");
  }

  async function saveProject() {
    if (!state.pid || !state.proj) return;
    if (state.pixDirty && !isVanillaMod()) await saveActiveFramePixels();
    if (state.fxDirty) await saveActiveFxPixels();
    const payload = {
      profile: state.proj.profile,
      palettes: state.proj.palettes,
      slot_to_frame: state.proj.slot_to_frame,
      frames_meta: state.proj.frames_meta,
      animations: state.proj.animations,
      hitboxes: state.proj.hitboxes,
      skills: state.proj.skills,
      fx_config: state.proj.fx_config,
      voices: state.proj.voices,
    };
    if (isVanillaMod()) {
      payload.vanilla_skill_mode = state.proj.vanilla_skill_mode || "hybrid";
      payload.physics = state.proj.physics || {};
      payload.native_move_overrides = state.proj.native_move_overrides || { moves: {}, fx_hitboxes: {} };
    }
    await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/save`, payload);
    markDirty(false);
    refreshSkillLint();
    refreshQualityAudit(false);
    toast("工程已保存至本地！");
  }

  // ===========================================================================
  // TAB 1: ANIMATION TIMELINE & INTERACTIVE HITBOX STUDIO
  // ===========================================================================
  function renderAnimList() {
    const list = $("animList");
    list.innerHTML = "";
    const q = ($("animSearch").value || "").trim().toLowerCase();
    const showAll = $("chkShowAllAnims").checked;
    const anims = state.proj.animations || {};

    if (!showAll) {
      const groups = new Map();
      for (const item of state.meta.anim_catalog) {
        if (!anims[String(item.id)]) continue;
        const hay = `${item.id} ${item.name} ${item.input} ${item.group}`.toLowerCase();
        if (q && !hay.includes(q)) continue;
        if (!groups.has(item.group)) groups.set(item.group, []);
        groups.get(item.group).push(item);
      }
      for (const [grp, items] of groups.entries()) {
        const hd = document.createElement("div");
        hd.className = "anim-group-hd";
        hd.textContent = grp;
        list.appendChild(hd);
        for (const it of items) {
          const row = document.createElement("div");
          row.className = "anim-item" + (String(it.id) === String(state.animId) ? " active" : "");
          row.innerHTML = `<span class="anim-item-name">${it.name}</span><span class="anim-item-id">#${it.id}</span>`;
          row.onclick = () => selectAnim(String(it.id));
          list.appendChild(row);
        }
      }
    } else {
      const ids = Object.keys(anims).sort((a, b) => Number(a) - Number(b));
      for (const id of ids) {
        const cat = state.meta.anim_catalog.find((x) => String(x.id) === id);
        const label = cat ? cat.name : `ROM Animation #${id}`;
        if (q && !`${id} ${label}`.toLowerCase().includes(q)) continue;
        const row = document.createElement("div");
        row.className = "anim-item" + (id === String(state.animId) ? " active" : "");
        row.innerHTML = `<span class="anim-item-name">${label}</span><span class="anim-item-id">#${id}</span>`;
        row.onclick = () => selectAnim(id);
        list.appendChild(row);
      }
    }
  }

  async function selectAnim(aid) {
    state.animId = String(aid);
    state.kfIdx = 0;
    state.selectedBox = null;
    state.animTickAcc = 0;
    renderAnimList();

    const cat = state.meta.anim_catalog.find((x) => String(x.id) === state.animId);
    $("animTitle").textContent = cat ? `${cat.name} (#${state.animId})` : `ROM 动画脚本 #${state.animId}`;
    $("animInputTag").textContent = cat ? cat.input : "系统脚本";

    const frames = state.proj.animations[state.animId] || [];
    // Preload frame pixels for butter-smooth 60fps playback
    await Promise.all(frames.map((fr) => ensureFramePixels(frameNameForHbSlot(fr.hb_slot))));
    // Auto-focus the first active attack frame if this move has one (immediately showcases red hitbox!)
    const firstAtkIdx = frames.findIndex((fr) => {
      const hb = state.proj.hitboxes[fr.hb_slot];
      return Boolean(hb && hb.attack_boxes && hb.attack_boxes.length > 0);
    });
    if (firstAtkIdx >= 0) state.kfIdx = firstAtkIdx;
    renderFrameMeter();
    renderKeyframeStrip();
    syncKeyframeInspector();
    drawAnimCanvas();
  }

  function currentAnimFrames() {
    return (state.proj && state.proj.animations[state.animId]) || [];
  }

  function currentKf() {
    const list = currentAnimFrames();
    if (!list.length) return null;
    state.kfIdx = Math.max(0, Math.min(list.length - 1, state.kfIdx));
    return list[state.kfIdx];
  }

  function currentHb() {
    const kf = currentKf();
    if (!kf || !state.proj) return null;
    return state.proj.hitboxes[kf.hb_slot] || null;
  }

  function renderFrameMeter() {
    const frames = currentAnimFrames();
    const bar = $("frameMeterBar");
    bar.innerHTML = "";
    let total = 0, firstAtk = -1, lastAtk = -1, activeTicks = 0, maxDmg = 0;

    // Determine attack frames
    const phases = frames.map((fr, idx) => {
      const dur = fr.dur === 255 ? 8 : Math.max(1, fr.dur);
      const hb = state.proj.hitboxes[fr.hb_slot];
      const hasAtk = Boolean(hb && hb.attack_boxes && hb.attack_boxes.length > 0);
      if (hasAtk) {
        if (firstAtk < 0) firstAtk = total + 1;
        lastAtk = total + dur;
        activeTicks += dur;
        if (hb.attack_hdr) maxDmg = Math.max(maxDmg, hb.attack_hdr.damage || 0);
      }
      const start = total;
      total += dur;
      return { idx, dur, hasAtk, start };
    });

    for (const ph of phases) {
      let cls = "neutral";
      if (firstAtk > 0) {
        if (ph.hasAtk) cls = "active";
        else if (ph.start + 1 < firstAtk) cls = "startup";
        else cls = "recovery";
      }
      for (let t = 0; t < Math.min(ph.dur, 32); t++) {
        const cell = document.createElement("div");
        cell.className = `fm-tick ${cls}` + (ph.idx === state.kfIdx ? " current" : "");
        cell.title = `关键帧 F${ph.idx} (持续 ${ph.dur}f)`;
        cell.onclick = () => { state.kfIdx = ph.idx; state.selectedBox = null; syncKeyframeInspector(); renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas(); };
        bar.appendChild(cell);
      }
    }

    const startupStr = firstAtk > 0 ? `${firstAtk}f` : "-";
    const activeStr = activeTicks > 0 ? `${activeTicks}f` : "-";
    const recStr = (firstAtk > 0 && lastAtk < total) ? `${total - lastAtk}f` : "-";
    const dmgStr = maxDmg > 0 ? ` · 伤害 ${maxDmg}` : "";
    $("frameDataStats").textContent = `总 ${total}f · 前摇 ${startupStr} · 持续 ${activeStr} · 收招 ${recStr}${dmgStr}`;
  }

  function renderKeyframeStrip() {
    const strip = $("keyframeStrip");
    strip.innerHTML = "";
    const frames = currentAnimFrames();
    frames.forEach((fr, idx) => {
      const fn = frameNameForHbSlot(fr.hb_slot);
      const hb = state.proj.hitboxes[fr.hb_slot];
      const hasAtk = Boolean(hb && hb.attack_boxes && hb.attack_boxes.length > 0);
      const card = document.createElement("div");
      card.className = "kf-card" + (idx === state.kfIdx ? " active" : "") + (hasAtk ? " has-atk" : "");
      card.innerHTML = `
        <img src="/api/projects/${encodeURIComponent(state.pid)}/frame/${encodeURIComponent(fn)}?pal=${state.animPal}" alt="${fn}" />
        <div class="kf-meta">F${idx} · ${fr.dur === 255 ? "HOLD" : fr.dur + "f"}</div>
        <div class="kf-meta">#${fr.hb_slot}${hasAtk ? " 🔴" : ""}</div>
      `;
      card.onclick = () => {
        state.kfIdx = idx;
        state.selectedBox = null;
        syncKeyframeInspector();
        renderFrameMeter();
        renderKeyframeStrip();
        drawAnimCanvas();
      };
      strip.appendChild(card);
    });
  }

  function syncKeyframeInspector() {
    const kf = currentKf();
    if (!kf) return;
    const hb = currentHb();

    $("inpKfDur").value = kf.dur;
    $("inpKfHbSlot").value = kf.hb_slot;
    $("inpKfDx").value = kf.dx;
    $("inpKfDy").value = kf.dy;
    $("inpKfB2").value = hex2(kf.b2);
    $("inpKfB3").value = hex2(kf.b3);
    $("inpKfB4").value = hex2(kf.b4);

    // Populate sprite frame dropdown
    const sel = $("selKfFrame");
    sel.innerHTML = "";
    for (const fi of state.framesInfo) {
      const o = document.createElement("option");
      o.value = fi.name;
      o.textContent = `${fi.name} (${fi.tiles}t)`;
      sel.appendChild(o);
    }
    sel.value = frameNameForHbSlot(kf.hb_slot);

    // Hitbox panel
    $("lblHbId").textContent = `#${kf.hb_slot}`;
    const curFn = frameNameForHbSlot(kf.hb_slot);
    const dimLbl = $("lblAnimFrameDim");
    if (dimLbl) {
      const fi = state.framesInfo.find((x) => x.name === curFn);
      if (fi && fi.bbox) {
        const bw = fi.bbox[2] - fi.bbox[0] + 1;
        const bh = fi.bbox[3] - fi.bbox[1] + 1;
        dimLbl.textContent = `${curFn} · ${bw}×${bh}px`;
      } else {
        dimLbl.textContent = curFn;
      }
    }
    if (hb) {
      $("inpHbMetaSlot").value = hb.meta_slot;
      const ah = hb.attack_hdr || { damage: 0, chip_stun: 0, hit_prop: 0x0c, hit_flag: 0x10 };
      $("inpAtkDmg").value = ah.damage;
      $("inpAtkChip").value = ah.chip_stun;
      $("inpAtkProp").value = hex2(ah.hit_prop);
      $("inpAtkFlag").value = hex2(ah.hit_flag);
    }
    renderBoxList();
  }

  function renderBoxList() {
    const list = $("boxList");
    list.innerHTML = "";
    const hb = currentHb();
    if (!hb) return;

    const addItem = (type, idx, label, color, box) => {
      const isSel = state.selectedBox && state.selectedBox.type === type && state.selectedBox.idx === idx;
      const el = document.createElement("div");
      el.className = "box-item" + (isSel ? " selected" : "");
      el.innerHTML = `<span><i class="box-dot" style="background:${color}"></i>${label}</span><span class="mono">${box.cx},${box.cy} (${box.hw*2}×${box.hh*2})</span>`;
      el.onclick = () => {
        state.selectedBox = { type, idx };
        renderBoxList();
        syncSelectedBoxPanel();
        drawAnimCanvas();
      };
      list.appendChild(el);
    };

    (hb.attack_boxes || []).forEach((b, i) => addItem("attack", i, `攻击框 #${i + 1}`, "#f43f5e", b));
    (hb.guard_boxes || []).forEach((b, i) => addItem("guard", i, `防御感应 #${i + 1}`, "#f59e0b", b));
    (hb.hurtboxes || []).forEach((b, i) => addItem("hurt", i, `受击框 #${i + 1}`, "#38bdf8", b));
    if (hb.pushbox) addItem("push", 0, "身体推挤框", "#34d399", hb.pushbox);
    syncSelectedBoxPanel();
  }

  function getBoxObj(hb, sel) {
    if (!hb || !sel) return null;
    if (sel.type === "attack") return (hb.attack_boxes || [])[sel.idx] || null;
    if (sel.type === "guard") return (hb.guard_boxes || [])[sel.idx] || null;
    if (sel.type === "hurt") return (hb.hurtboxes || [])[sel.idx] || null;
    if (sel.type === "push") return hb.pushbox || null;
    return null;
  }

  function syncSelectedBoxPanel() {
    const panel = $("selectedBoxEditor");
    const hb = currentHb();
    const box = getBoxObj(hb, state.selectedBox);
    if (!box) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");
    const names = { attack: "🔴 攻击框 Hitbox", guard: "🟡 防御感应框", hurt: "🔵 受击框 Hurtbox", push: "🟢 身体推挤框" };
    $("selBoxTitle").textContent = `${names[state.selectedBox.type]} #${state.selectedBox.idx + 1}`;
    $("inpBoxCx").value = box.cx;
    $("inpBoxCy").value = box.cy;
    $("inpBoxHw").value = box.hw;
    $("inpBoxHh").value = box.hh;
  }

  function boxToCanvasRect(box, zoom, flipH, kf = null) {
    const k = kf || currentKf();
    const kdx = k ? (flipH ? -(k.dx || 0) : (k.dx || 0)) : 0;
    const kdy = k ? ((k.dy ?? -16) + 16) : 0;
    const cx = CENTER_X + kdx + (flipH ? -box.cx : box.cx);
    const cy = GROUND_Y + kdy + box.cy;
    return {
      x: (cx - box.hw) * zoom,
      y: (cy - box.hh) * zoom,
      w: (box.hw * 2) * zoom,
      h: (box.hh * 2) * zoom,
    };
  }

  function drawAnimCanvas() {
    const canvas = $("animCanvas");
    const zoom = state.animZoom;
    if (canvas.width !== CANVAS_W * zoom || canvas.height !== CANVAS_H * zoom) {
      canvas.width = CANVAS_W * zoom;
      canvas.height = CANVAS_H * zoom;
    }
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Subtle dark stage grid + floor shadow line
    ctx.fillStyle = "#0b1020";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#101933";
    ctx.fillRect(0, GROUND_Y * zoom, canvas.width, (CANVAS_H - GROUND_Y) * zoom);

    // Crosshair & ground baseline
    ctx.strokeStyle = "rgba(148,163,184,0.22)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(CENTER_X * zoom + 0.5, 0);
    ctx.lineTo(CENTER_X * zoom + 0.5, canvas.height);
    ctx.moveTo(0, GROUND_Y * zoom + 0.5);
    ctx.lineTo(canvas.width, GROUND_Y * zoom + 0.5);
    ctx.stroke();

    const kf = currentKf();
    if (!kf || !state.proj) return;
    const pal = state.proj.palettes[state.animPal] || state.proj.palettes.p1;
    const flipH = $("chkAnimFlip").checked;

    // Onion skin of previous keyframe
    if ($("chkAnimOnion").checked && state.kfIdx > 0) {
      const prevKf = currentAnimFrames()[state.kfIdx - 1];
      const prevFn = frameNameForHbSlot(prevKf.hb_slot);
      const prevPix = state.pixelCache.get(prevFn);
      if (prevPix) {
        const pdx = flipH ? -prevKf.dx : prevKf.dx;
        const pdy = prevKf.dy + 16;
        drawIndexedSprite(ctx, prevPix, pal, pdx, pdy, zoom, flipH, 0.28);
      }
    }

    // Current frame sprite
    const fn = frameNameForHbSlot(kf.hb_slot);
    const pix = state.pixelCache.get(fn);
    if (pix) {
      const sdx = flipH ? -kf.dx : kf.dx;
      const sdy = kf.dy + 16;
      drawIndexedSprite(ctx, pix, pal, sdx, sdy, zoom, flipH, 1.0);
    }

    // Draw collision boxes
    const hb = currentHb();
    if (!hb) return;

    const drawLayer = (type, boxes, stroke, fill, enabled) => {
      if (!enabled || !boxes) return;
      boxes.forEach((box, idx) => {
        const r = boxToCanvasRect(box, zoom, flipH);
        const isSel = state.selectedBox && state.selectedBox.type === type && state.selectedBox.idx === idx;
        ctx.fillStyle = fill;
        ctx.fillRect(r.x, r.y, r.w, r.h);
        ctx.strokeStyle = isSel ? "#ffffff" : stroke;
        ctx.lineWidth = isSel ? 2.5 : 1.5;
        ctx.strokeRect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);

        if (isSel) {
          // 8 resize handles
          const pts = [
            [r.x, r.y], [r.x + r.w / 2, r.y], [r.x + r.w, r.y],
            [r.x, r.y + r.h / 2], [r.x + r.w, r.y + r.h / 2],
            [r.x, r.y + r.h], [r.x + r.w / 2, r.y + r.h], [r.x + r.w, r.y + r.h],
          ];
          ctx.fillStyle = "#ffffff";
          for (const [hx, hy] of pts) ctx.fillRect(hx - 3.5, hy - 3.5, 7, 7);
        }
      });
    };

    drawLayer("push", hb.pushbox ? [hb.pushbox] : [], "#34d399", "rgba(52,211,153,0.16)", $("chkBoxPsh").checked);
    drawLayer("hurt", hb.hurtboxes, "#38bdf8", "rgba(56,189,248,0.22)", $("chkBoxHrt").checked);
    drawLayer("guard", hb.guard_boxes, "#f59e0b", "rgba(245,158,11,0.14)", $("chkBoxGrd").checked);
    drawLayer("attack", hb.attack_boxes, "#f43f5e", "rgba(244,63,94,0.32)", $("chkBoxAtk").checked);
    drawPhysiqueRulerOverlay(ctx, zoom);
  }

  function drawPhysiqueRulerOverlay(ctx, zoom) {
    const rk = state.physiqueRuler;
    if (!rk) return;
    const rawRulers = state.meta?.vanilla_physique_rulers || [
      { id: "yusuke", label: "浦饭幽助 (标准少年 63px)", height: 63, width: 30, color: "#38bdf8" },
      { id: "kuwabara", label: "桑原和真 (高大青年 71px)", height: 71, width: 34, color: "#fbbf24" },
      { id: "sensui", label: "仙水忍 (修长BOSS 80px)", height: 80, width: 36, color: "#f43f5e" },
    ];
    const r = Array.isArray(rawRulers) ? rawRulers.find((x) => x.id === rk) : rawRulers[rk];
    if (!r) return;
    const sh = r.height || r.stand_height || 68;
    const sw = r.width || (r.torso_half_w ? r.torso_half_w * 2 : 30);
    const col = r.color || "#facc15";
    const headY = (GROUND_Y - sh) * zoom;
    const shY = (GROUND_Y - Math.round(sh * 0.76)) * zoom;
    const hw = Math.round(sw / 2) * zoom;
    const cx = CENTER_X * zoom;
    const gy = GROUND_Y * zoom;

    ctx.save();
    ctx.setLineDash([6, 4]);
    ctx.strokeStyle = col;
    ctx.lineWidth = 1.5;
    // Head height horizontal ruler
    ctx.beginPath();
    ctx.moveTo(0, headY + 0.5);
    ctx.lineTo(CANVAS_W * zoom, headY + 0.5);
    ctx.stroke();

    // Dashed torso silhouette guide box
    ctx.globalAlpha = 0.55;
    ctx.strokeRect(cx - hw + 0.5, headY + 0.5, hw * 2 - 1, gy - headY - 1);
    ctx.globalAlpha = 0.08;
    ctx.fillStyle = col;
    ctx.fillRect(cx - hw, headY, hw * 2, gy - headY);
    ctx.globalAlpha = 0.65;

    // Shoulder line
    ctx.beginPath();
    ctx.moveTo(cx - hw - 10, shY + 0.5);
    ctx.lineTo(cx + hw + 10, shY + 0.5);
    ctx.stroke();

    // Label badge
    ctx.globalAlpha = 1.0;
    ctx.setLineDash([]);
    ctx.font = "bold 11px sans-serif";
    const rawLbl = `📏 ${r.label || (rk + " " + sh + "px")}`;
    const lbl = window.__yyhTr ? window.__yyhTr(rawLbl) : rawLbl;
    const tw = ctx.measureText(lbl).width + 10;
    const ly = Math.max(4, headY - 18);
    ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
    ctx.fillRect(6, ly, tw, 16);
    ctx.fillStyle = col;
    ctx.fillText(lbl, 11, ly + 12);
    ctx.restore();
  }

  // Interactive Canvas Hitbox Hit-Testing & Dragging
  function getAnimCanvasCoords(ev) {
    const canvas = $("animCanvas");
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return {
      px: (ev.clientX - rect.left) * scaleX,
      py: (ev.clientY - rect.top) * scaleY,
    };
  }

  function findHandleHit(r, px, py) {
    const handles = [
      { id: "nw", x: r.x, y: r.y }, { id: "n", x: r.x + r.w / 2, y: r.y }, { id: "ne", x: r.x + r.w, y: r.y },
      { id: "w", x: r.x, y: r.y + r.h / 2 }, { id: "e", x: r.x + r.w, y: r.y + r.h / 2 },
      { id: "sw", x: r.x, y: r.y + r.h }, { id: "s", x: r.x + r.w / 2, y: r.y + r.h }, { id: "se", x: r.x + r.w, y: r.y + r.h },
    ];
    for (const h of handles) {
      if (Math.abs(px - h.x) <= 7 && Math.abs(py - h.y) <= 7) return h.id;
    }
    return null;
  }

  function setupAnimCanvasDrag() {
    const canvas = $("animCanvas");
    canvas.addEventListener("mousedown", (ev) => {
      const hb = currentHb();
      if (!hb) return;
      const { px, py } = getAnimCanvasCoords(ev);
      const zoom = state.animZoom;
      const flipH = $("chkAnimFlip").checked;

      // 1. Check resize handles of currently selected box first
      const selBox = getBoxObj(hb, state.selectedBox);
      if (selBox) {
        const r = boxToCanvasRect(selBox, zoom, flipH);
        const h = findHandleHit(r, px, py);
        if (h) {
          state.dragState = {
            mode: "resize",
            handle: h,
            startPx: px,
            startPy: py,
            orig: { ...selBox },
          };
          return;
        }
      }

      // 2. Hit-test boxes in priority order: attack -> hurt -> guard -> push
      const layers = [
        ["attack", hb.attack_boxes || [], $("chkBoxAtk").checked],
        ["hurt", hb.hurtboxes || [], $("chkBoxHrt").checked],
        ["guard", hb.guard_boxes || [], $("chkBoxGrd").checked],
        ["push", hb.pushbox ? [hb.pushbox] : [], $("chkBoxPsh").checked],
      ];
      for (const [type, arr, enabled] of layers) {
        if (!enabled) continue;
        for (let idx = arr.length - 1; idx >= 0; idx--) {
          const r = boxToCanvasRect(arr[idx], zoom, flipH);
          if (px >= r.x && px <= r.x + r.w && py >= r.y && py <= r.y + r.h) {
            state.selectedBox = { type, idx };
            state.dragState = {
              mode: "move",
              startPx: px,
              startPy: py,
              orig: { ...arr[idx] },
            };
            renderBoxList();
            drawAnimCanvas();
            return;
          }
        }
      }
      state.selectedBox = null;
      renderBoxList();
      drawAnimCanvas();
    });

    window.addEventListener("mousemove", (ev) => {
      if (!state.dragState) return;
      const hb = currentHb();
      const box = getBoxObj(hb, state.selectedBox);
      if (!box) return;
      const { px, py } = getAnimCanvasCoords(ev);
      const zoom = state.animZoom;
      const flipH = $("chkAnimFlip").checked;
      const dxLogical = Math.round((px - state.dragState.startPx) / zoom);
      const dyLogical = Math.round((py - state.dragState.startPy) / zoom);
      const o = state.dragState.orig;

      if (state.dragState.mode === "move") {
        box.cx = Math.max(-120, Math.min(120, o.cx + (flipH ? -dxLogical : dxLogical)));
        box.cy = Math.max(-120, Math.min(60, o.cy + dyLogical));
      } else {
        const h = state.dragState.handle;
        let x0 = o.cx - o.hw;
        let x1 = o.cx + o.hw;
        let y0 = o.cy - o.hh;
        let y1 = o.cy + o.hh;
        const sdx = flipH ? -dxLogical : dxLogical;
        if (h.includes("w")) x0 = Math.min(x1 - 2, x0 + sdx);
        if (h.includes("e")) x1 = Math.max(x0 + 2, x1 + sdx);
        if (h.includes("n")) y0 = Math.min(y1 - 2, y0 + dyLogical);
        if (h.includes("s")) y1 = Math.max(y0 + 2, y1 + dyLogical);
        box.cx = Math.round((x0 + x1) / 2);
        box.cy = Math.round((y0 + y1) / 2);
        box.hw = Math.max(2, Math.min(120, Math.round((x1 - x0) / 2)));
        box.hh = Math.max(2, Math.min(120, Math.round((y1 - y0) / 2)));
      }
      markDirty(true);
      syncSelectedBoxPanel();
      renderBoxList();
      drawAnimCanvas();
    });

    window.addEventListener("mouseup", () => {
      state.dragState = null;
    });
  }

  // 60 FPS Animation Loop
  function animLoop(ts) {
    if (state.animPlaying && state.proj) {
      const frames = currentAnimFrames();
      if (frames.length > 1) {
        if (!state.animLastTs) state.animLastTs = ts;
        const dt = (ts - state.animLastTs) / 1000.0;
        state.animLastTs = ts;
        state.animTickAcc += dt * 60.0 * state.animSpeed;
        const curDur = frames[state.kfIdx].dur === 255 ? 8 : Math.max(1, frames[state.kfIdx].dur);
        if (state.animTickAcc >= curDur) {
          state.animTickAcc -= curDur;
          state.kfIdx = (state.kfIdx + 1) % frames.length;
          syncKeyframeInspector();
          renderFrameMeter();
          renderKeyframeStrip();
          drawAnimCanvas();
        }
      }
    } else {
      state.animLastTs = 0;
    }

    // 60fps Live Skill Preview Stage tick when Tab 4 is visible
    const tabSkills = $("tab-skills");
    if (tabSkills && tabSkills.classList.contains("active") && state.proj) {
      if (isVanillaMod() && state.vanillaSkillView === "native") {
        if (!state.nativeSimPaused) {
          if (!state.nativeSimLastTs) state.nativeSimLastTs = ts;
          const dtS = Math.min(0.1, (ts - state.nativeSimLastTs) / 1000.0);
          state.nativeSimLastTs = ts;
          state.nativeSimTick = (state.nativeSimTick + dtS * 60.0) % 108.0;
        } else {
          state.nativeSimLastTs = 0;
        }
        state.skillSimLastTs = 0;
        drawNativeSkillStage();
      } else {
        if (!state.skillSimPaused) {
          if (!state.skillSimLastTs) state.skillSimLastTs = ts;
          const dtS = Math.min(0.1, (ts - state.skillSimLastTs) / 1000.0);
          state.skillSimLastTs = ts;
          state.skillSimTick = (state.skillSimTick + dtS * 60.0) % 92.0;
        } else {
          state.skillSimLastTs = 0;
        }
        state.nativeSimLastTs = 0;
        drawSkillStage();
      }
    } else {
      state.skillSimLastTs = 0;
      state.nativeSimLastTs = 0;
    }

    requestAnimationFrame(animLoop);
  }

  // ===========================================================================
  // TAB 2: SPRITES & MD VDP PIXEL STUDIO
  // ===========================================================================
  function renderSpriteGrid() {
    const grid = $("spriteGrid");
    grid.innerHTML = "";
    const q = ($("spriteSearch").value || "").trim().toLowerCase();
    $("spriteCount").textContent = state.framesInfo.length;

    const onionSel = $("selOnionFrame");
    const palPrevSel = $("palPreviewFrame");
    const prevOnion = onionSel.value;
    onionSel.innerHTML = `<option value="">无</option>`;
    palPrevSel.innerHTML = "";

    for (const fi of state.framesInfo) {
      const o1 = document.createElement("option");
      o1.value = fi.name; o1.textContent = fi.name;
      onionSel.appendChild(o1);
      const o2 = document.createElement("option");
      o2.value = fi.name; o2.textContent = fi.name;
      palPrevSel.appendChild(o2);

      if (q && !fi.name.toLowerCase().includes(q)) continue;
      const cls = fi.over_hard_cap ? "bad" : (fi.over_safe_cap || fi.edge_clipped ? "warn" : "ok");
      const card = document.createElement("div");
      card.className = "sp-card" + (fi.name === state.activeFrame ? " active" : "");
      card.innerHTML = `
        <span class="sp-badge ${cls}">${fi.tiles}t</span>
        <img src="/api/projects/${encodeURIComponent(state.pid)}/frame/${encodeURIComponent(fi.name)}?pal=${state.pixPal}&_=${Date.now()%10000}" alt="${fi.name}" />
        <div class="sp-name" title="${fi.name}">${fi.name}</div>
      `;
      card.onclick = () => selectSpriteFrame(fi.name);
      grid.appendChild(card);
    }
    onionSel.value = prevOnion;
    palPrevSel.value = state.framesInfo.find((x) => x.name === "idle_1")?.name || state.framesInfo[0]?.name || "";
  }

  async function selectSpriteFrame(fname) {
    if (state.pixDirty) await saveActiveFramePixels();
    state.activeFrame = fname;
    state.pixUndo = [];
    state.pixDirty = false;
    $("lblActiveFrameName").textContent = fname;
    await ensureFramePixels(fname);
    renderSpriteGrid();
    renderMiniPalette();
    updatePixelFrameInfo();
    drawPixelCanvas();
  }

  function renderMiniPalette() {
    const grid = $("pixPaletteGrid");
    grid.innerHTML = "";
    const pal = state.proj.palettes[state.pixPal] || state.proj.palettes.p1;
    pal.forEach((c, i) => {
      const sw = document.createElement("div");
      sw.className = "mini-swatch" + (i === state.pixColor ? " active" : "");
      sw.style.background = i === 0
        ? "repeating-conic-gradient(#334155 0% 25%, #1e293b 0% 50%) 50% / 10px 10px"
        : rgbCss(c);
      sw.innerHTML = `<span>${i}</span>${i <= 5 ? "<span>🔒</span>" : ""}`;
      sw.title = (state.meta.palette_roles[i]?.role || `Color ${i}`) + ` RGB(${c.join(",")})`;
      sw.onclick = () => {
        state.pixColor = i;
        if (i === 0) setPixTool("eraser"); else if (state.pixTool === "eraser") setPixTool("pencil");
        renderMiniPalette();
      };
      grid.appendChild(sw);
    });
  }

  function setPixTool(t) {
    state.pixTool = t;
    document.querySelectorAll(".tool-btn").forEach((b) => b.classList.toggle("active", b.dataset.tool === t));
  }

  function analyzePixelsLocal(arr) {
    let minX = CANVAS_W, maxX = -1, minY = CANVAS_H, maxY = -1;
    for (let y = 0; y < CANVAS_H; y++) {
      for (let x = 0; x < CANVAS_W; x++) {
        if (arr[y * CANVAS_W + x] > 0) {
          if (x < minX) minX = x; if (x > maxX) maxX = x;
          if (y < minY) minY = y; if (y > maxY) maxY = y;
        }
      }
    }
    if (maxX < 0) return { tiles: 0, grid: [], edgeClipped: false, footY: 0 };
    const x0 = Math.floor(minX / 8) * 8;
    const y0 = Math.floor(minY / 8) * 8;
    const x1 = (Math.floor(maxX / 8) + 1) * 8;
    const y1 = (Math.floor(maxY / 8) + 1) * 8;
    const grid = [];
    for (let ty = y0; ty < y1; ty += 8) {
      for (let tx = x0; tx < x1; tx += 8) {
        let cnt = 0;
        for (let py = 0; py < 8; py++) {
          for (let px = 0; px < 8; px++) {
            if (arr[(ty + py) * CANVAS_W + (tx + px)] > 0) cnt++;
          }
        }
        if (cnt > 0) grid.push([tx, ty, cnt]);
      }
    }
    return {
      tiles: grid.length,
      grid,
      edgeClipped: minY <= 1 || minX <= 1 || maxX >= CANVAS_W - 2,
      footY: maxY,
      w: maxX - minX + 1,
      h: maxY - minY + 1,
      cx: Math.round((minX + maxX) / 2),
    };
  }

  function updatePixelFrameInfo() {
    const arr = state.pixelCache.get(state.activeFrame);
    if (!arr) return;
    const d = analyzePixelsLocal(arr);
    const statusHtml = d.tiles > 60
      ? `<strong style="color:#f87171">⛔ 超 60t 硬上限（编译时将裁剪边缘稀疏瓦片）</strong>`
      : d.tiles > 56
      ? `<strong style="color:#fbbf24">⚠️ 接近 60t 上限（建议控制在 ≤56t）</strong>`
      : `<strong style="color:#34d399">✅ MD VDP 硬件体检通过（零裁剪风险）</strong>`;
    $("vdpHealthBox").innerHTML = `
      ${statusHtml}<br/>
      占用瓦片: <strong class="mono">${d.tiles} / 56 tiles</strong> (${(d.tiles * 32)} B)<br/>
      人物尺寸: <strong class="mono">${d.w || 0}×${d.h || 0} px</strong> · 中心 <strong class="mono">X=${d.cx ?? 56}</strong><br/>
      脚底位置: <strong class="mono">Y = ${d.footY}</strong> (标准地面线 78)<br/>
      边缘裁切风险: ${d.edgeClipped ? '<span style="color:#fbbf24">紧贴画布边缘</span>' : '<span style="color:#34d399">安全</span>'}
    `;

    // Slots referencing this frame
    const wrap = $("frameSlotChips");
    wrap.innerHTML = "";
    const slots = Object.entries(state.proj.slot_to_frame || {})
      .filter(([, v]) => v === state.activeFrame)
      .map(([k]) => Number(k))
      .sort((a, b) => a - b);
    if (!slots.length) {
      wrap.innerHTML = `<span class="muted-label">暂未被槽位引用（可在动画时间轴中绑定）</span>`;
    } else {
      for (const s of slots) {
        const chip = document.createElement("span");
        chip.className = "slot-chip";
        chip.textContent = `Slot #${s}`;
        wrap.appendChild(chip);
      }
    }
  }

  function drawPixelCanvas() {
    const canvas = $("pixelCanvas");
    const zoom = 4;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Subtle checkerboard
    for (let y = 0; y < CANVAS_H; y += 8) {
      for (let x = 0; x < CANVAS_W; x += 8) {
        ctx.fillStyle = ((x + y) / 8) % 2 === 0 ? "#0d1326" : "#111932";
        ctx.fillRect(x * zoom, y * zoom, 8 * zoom, 8 * zoom);
      }
    }

    const pal = state.proj.palettes[state.pixPal] || state.proj.palettes.p1;
    // Onion skin
    const onionName = $("selOnionFrame").value;
    if ($("chkPixOnion").checked && onionName && state.pixelCache.has(onionName)) {
      drawIndexedSprite(ctx, state.pixelCache.get(onionName), pal, 0, 0, zoom, false, 0.3);
    }

    const arr = state.pixelCache.get(state.activeFrame);
    if (arr) {
      drawIndexedSprite(ctx, arr, pal, 0, 0, zoom, false, 1.0);
      if ($("chkVdpGrid").checked) {
        const d = analyzePixelsLocal(arr);
        ctx.strokeStyle = d.tiles > 56 ? "rgba(248,113,113,0.75)" : "rgba(56,189,248,0.45)";
        ctx.lineWidth = 1;
        for (const [tx, ty] of d.grid) {
          ctx.strokeRect(tx * zoom + 0.5, ty * zoom + 0.5, 8 * zoom - 1, 8 * zoom - 1);
        }
      }
    }

    if ($("chkGroundLine").checked) {
      ctx.strokeStyle = "rgba(52,211,153,0.65)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, GROUND_Y * zoom + 0.5);
      ctx.lineTo(canvas.width, GROUND_Y * zoom + 0.5);
      ctx.stroke();

      ctx.strokeStyle = "rgba(148,163,184,0.35)";
      ctx.beginPath();
      ctx.moveTo(CENTER_X * zoom + 0.5, 0);
      ctx.lineTo(CENTER_X * zoom + 0.5, canvas.height);
      ctx.stroke();
    }
    drawPhysiqueRulerOverlay(ctx, zoom);
  }

  function pushPixUndo() {
    const arr = state.pixelCache.get(state.activeFrame);
    if (!arr) return;
    state.pixUndo.push(new Uint8Array(arr));
    if (state.pixUndo.length > 25) state.pixUndo.shift();
  }

  function applyPixelAt(ev) {
    if (isVanillaMod()) return;
    const canvas = $("pixelCanvas");
    const rect = canvas.getBoundingClientRect();
    const x = Math.floor(((ev.clientX - rect.left) / rect.width) * CANVAS_W);
    const y = Math.floor(((ev.clientY - rect.top) / rect.height) * CANVAS_H);
    $("pixCoordInfo").textContent = `坐标 (${x}, ${y}) · 当前画笔色 Index ${state.pixColor} · 脚底基线 Y=78`;
    if (x < 0 || x >= CANVAS_W || y < 0 || y >= CANVAS_H) return;
    const arr = state.pixelCache.get(state.activeFrame);
    if (!arr) return;

    if (state.pixTool === "picker") {
      state.pixColor = arr[y * CANVAS_W + x];
      setPixTool(state.pixColor === 0 ? "eraser" : "pencil");
      renderMiniPalette();
      return;
    }

    const val = state.pixTool === "eraser" ? 0 : state.pixColor;
    const r = Math.floor(state.pixBrush / 2);
    for (let dy = -r; dy <= state.pixBrush - 1 - r; dy++) {
      for (let dx = -r; dx <= state.pixBrush - 1 - r; dx++) {
        const nx = x + dx, ny = y + dy;
        if (nx >= 0 && nx < CANVAS_W && ny >= 0 && ny < CANVAS_H) {
          arr[ny * CANVAS_W + nx] = val;
        }
      }
    }
    state.pixDirty = true;
    markDirty(true);
    updatePixelFrameInfo();
    drawPixelCanvas();
  }

  function nudgeActiveFrame(dx, dy) {
    const arr = state.pixelCache.get(state.activeFrame);
    if (!arr) return;
    pushPixUndo();
    const next = new Uint8Array(CANVAS_W * CANVAS_H);
    for (let y = 0; y < CANVAS_H; y++) {
      for (let x = 0; x < CANVAS_W; x++) {
        const nx = x + dx, ny = y + dy;
        if (nx >= 0 && nx < CANVAS_W && ny >= 0 && ny < CANVAS_H) {
          next[ny * CANVAS_W + nx] = arr[y * CANVAS_W + x];
        }
      }
    }
    state.pixelCache.set(state.activeFrame, next);
    state.pixDirty = true;
    markDirty(true);
    updatePixelFrameInfo();
    drawPixelCanvas();
  }

  async function saveActiveFramePixels() {
    const arr = state.pixelCache.get(state.activeFrame);
    if (!arr || !state.pid) return;
    const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/frame_pixels`, {
      name: state.activeFrame,
      pixels_b64: uint8ToB64(arr),
    });
    state.pixDirty = false;
    const fi = state.framesInfo.find((x) => x.name === state.activeFrame);
    if (fi && res.diag) {
      fi.tiles = res.diag.tiles;
      fi.pieces = res.diag.pieces;
      fi.edge_clipped = res.diag.edge_clipped;
      fi.over_safe_cap = res.diag.over_safe_cap;
      fi.over_hard_cap = res.diag.over_hard_cap;
    }
    state.totalTiles = state.framesInfo.reduce((acc, f) => acc + (f.tiles || 0), 0);
    updateBankMeter();
    renderSpriteGrid();
    drawAnimCanvas();
    toast(`精灵帧 ${state.activeFrame} 已保存 (${res.diag.tiles} tiles)`);
  }

  // ===========================================================================
  // TAB 3: 4P CRAM PALETTE EDITOR
  // ===========================================================================
  function renderPaletteTab() {
    const pal = state.proj.palettes[state.editPalKey] || state.proj.palettes.p1;
    const box = $("paletteRows");
    box.innerHTML = "";
    pal.forEach((c, idx) => {
      const role = state.meta.palette_roles[idx] || { role: `Color ${idx}`, hud_locked: false };
      const row = document.createElement("div");
      row.className = "pal-row" + (role.hud_locked ? " locked" : "");
      const rIdx = Math.round(c[0] / 34), gIdx = Math.round(c[1] / 34), bIdx = Math.round(c[2] / 34);
      row.innerHTML = `
        <span class="mono">#${idx}</span>
        <div class="pal-chip" style="background:${idx === 0 ? '#000' : rgbCss(c)}"></div>
        <span title="${role.hint || ''}">${role.hud_locked ? "🔒 " : ""}${role.role}</span>
        <div class="pal-sliders">
          <span style="color:#f87171">R</span><input type="range" min="0" max="7" value="${rIdx}" data-ch="0" ${idx < 2 ? "disabled" : ""} />
          <span style="color:#4ade80">G</span><input type="range" min="0" max="7" value="${gIdx}" data-ch="1" ${idx < 2 ? "disabled" : ""} />
          <span style="color:#60a5fa">B</span><input type="range" min="0" max="7" value="${bIdx}" data-ch="2" ${idx < 2 ? "disabled" : ""} />
        </div>
        <span class="mono" style="font-size:11px">${rgbHex(c)}</span>
      `;
      row.querySelectorAll('input[type="range"]').forEach((sl) => {
        sl.oninput = () => {
          const ch = Number(sl.dataset.ch);
          pal[idx][ch] = MD_LEVELS[Number(sl.value)];
          row.querySelector(".pal-chip").style.background = rgbCss(pal[idx]);
          row.lastElementChild.textContent = rgbHex(pal[idx]);
          markDirty(true);
          renderPal4PPreviews();
          drawAnimCanvas();
          drawPixelCanvas();
        };
      });
      box.appendChild(row);
    });
    renderPal4PPreviews();
  }

  async function renderPal4PPreviews() {
    const grid = $("palPreviewGrid");
    grid.innerHTML = "";
    const fname = $("palPreviewFrame").value || state.activeFrame || "idle_1";
    const pix = await ensureFramePixels(fname);
    for (const pk of ["p1", "p2", "p3", "p4"]) {
      const pal = state.proj.palettes[pk] || state.proj.palettes.p1;
      offCtx.clearRect(0, 0, CANVAS_W, CANVAS_H);
      offCtx.putImageData(renderIndexedToImageData(offCtx, pix, pal, false, 1.0), 0, 0);
      const url = offCanvas.toDataURL("image/png");
      const card = document.createElement("div");
      card.className = "pal-prev-card";
      card.innerHTML = `<div style="font-weight:700;margin-bottom:4px">${pk.toUpperCase()} 实机色彩</div><img src="${url}" alt="${pk}" />`;
      grid.appendChild(card);
    }
  }

  // ===========================================================================
  // TAB 4: COMPLETE MODULAR SKILL & FX DESIGN STUDIO (LAYER 1 + LAYER 2)
  // ===========================================================================
  const SKILL_SLOTS = [
    { key: "rush_combo",        slotLbl: "技能 ①", isAir: false },
    { key: "ground_projectile", slotLbl: "技能 ②", isAir: false },
    { key: "air_barrage",       slotLbl: "技能 ③ (空中)", isAir: true },
    { key: "sky_strike",        slotLbl: "技能 ④", isAir: false },
    { key: "blink_clones",      slotLbl: "技能 ⑤", isAir: false },
    { key: "fusion_heal",       slotLbl: "技能 ⑥", isAir: false },
    { key: "super_storm",       slotLbl: "★ 技能 ⑦ (超杀)", isAir: false },
  ];

  // Archetype-specific dynamic parameters (shown cleanly based on selected `behavior`!)
  const BEHAVIOR_FIELDS = {
    rush_slash: [
      { k: "dash_speed", lbl: "前冲速度 (px/f)", type: "number", min: 0, max: 9, step: 0.25 },
      { k: "spawn_wave", lbl: "挥击释放斩击波", type: "bool" },
      { k: "wave_speed", lbl: "斩击波飞行速 (px/f)", type: "number", min: 1, max: 12, step: 0.25 },
      { k: "sparks",     lbl: "前冲火花残影", type: "bool" },
    ],
    projectile_beam: [
      { k: "shot_count",    lbl: "发射数量 (1直/2排/3扇)", type: "number", min: 1, max: 3, step: 1 },
      { k: "proj_speed",    lbl: "弹体飞行速 (px/f)", type: "number", min: 1.5, max: 12, step: 0.25 },
      { k: "spread_vy",     lbl: "3发扇形散射角 (vy)", type: "number", min: 0.25, max: 5, step: 0.25 },
      { k: "startup_ticks", lbl: "起手帧 (ticks)", type: "number", min: 1, max: 20, step: 1 },
      { k: "muzzle_flash",  lbl: "起手蓄力爆闪特效", type: "bool" },
    ],
    air_volley: [
      { k: "bolt_count", lbl: "齐射发数 (1~3)", type: "number", min: 1, max: 3, step: 1 },
      { k: "bolt1_vx",   lbl: "第1发水平速 (vx)", type: "number", min: 1, max: 10, step: 0.25 },
      { k: "bolt1_vy",   lbl: "第1发下落速 (vy)", type: "number", min: 1, max: 10, step: 0.25 },
      { k: "bolt2_vx",   lbl: "第2发水平速 (vx)", type: "number", min: 1, max: 10, step: 0.25 },
      { k: "bolt2_vy",   lbl: "第2发下落速 (vy)", type: "number", min: 1, max: 10, step: 0.25 },
      { k: "bolt3_vx",   lbl: "第3发水平速 (vx)", type: "number", min: 1, max: 10, step: 0.25 },
      { k: "bolt3_vy",   lbl: "第3发下落速 (vy)", type: "number", min: 1, max: 10, step: 0.25 },
    ],
    sky_pillar: [
      { k: "track_enemy",    lbl: "自动锁定对手 X 坐标", type: "bool" },
      { k: "fixed_offset_x", lbl: "非锁定前方距离 (px)", type: "number", min: 24, max: 180, step: 4 },
      { k: "warning_frames", lbl: "地面法阵预警帧数", type: "number", min: 2, max: 35, step: 1 },
      { k: "antenna_flash",  lbl: "头顶引雷闪光", type: "bool" },
    ],
    blink_assault: [
      { k: "teleport_behind_dist", lbl: "绕背落地距离 (px)", type: "number", min: 20, max: 120, step: 4 },
      { k: "spawn_clones",         lbl: "原地留 2 名 1:1 分身", type: "bool" },
      { k: "clone1_delay",         lbl: "地面分身射箭延迟 (f)", type: "number", min: 5, max: 35, step: 1 },
      { k: "clone2_delay",         lbl: "跃空分身射箭延迟 (f)", type: "number", min: 5, max: 35, step: 1 },
      { k: "arrow_speed",          lbl: "分身弹体速度 (px/f)", type: "number", min: 2, max: 12, step: 0.5 },
    ],
    fusion_heal: [
      { k: "heal_hp",          lbl: "恢复血量 (+HP)", type: "number", min: 1, max: 100, step: 1 },
      { k: "spirit_cost",      lbl: "额外耗气 (-SP)", type: "number", min: 0, max: 140, step: 2 },
      { k: "clone_merge_dist", lbl: "分身聚拢距离 (px)", type: "number", min: 30, max: 110, step: 4 },
    ],
    nova_burst: [
      { k: "burst_radius", lbl: "冲击波扩散半径 (px)", type: "number", min: 16, max: 96, step: 4 },
      { k: "wave_speed",   lbl: "冲击波外扩速 (px/f)", type: "number", min: 0.5, max: 8, step: 0.25 },
    ],
    rising_upper: [
      { k: "rise_vy",    lbl: "升空速度 (px/f)", type: "number", min: 1, max: 8, step: 0.5 },
      { k: "forward_vx", lbl: "前进位移 (px/f)", type: "number", min: 0, max: 6, step: 0.25 },
      { k: "sparks",     lbl: "升龙火花残影", type: "bool" },
    ],
    super_barrage: [
      { k: "levitate_height", lbl: "浮空高度 (px)", type: "number", min: 0, max: 44, step: 2 },
      { k: "wave1_clones",    lbl: "第1波：3 分身扇射", type: "bool" },
      { k: "wave2_volley",    lbl: "第2波：3 连汇聚齐射", type: "bool" },
      { k: "volley_speed",    lbl: "齐射弹速 (px/f)", type: "number", min: 3, max: 12, step: 0.25 },
    ],
  };

  const FALLBACK_CMD_MOTIONS = [
    { id: "236",       label: "↓↘→ (236 波动)",       short: "↓↘→",      kind: "dir_seq", allow_ground: true,  allow_air: true,  needs_button: true },
    { id: "632",       label: "→↘↓ (632 逆波动)",     short: "→↘↓",      kind: "dir_seq", allow_ground: true,  allow_air: true,  needs_button: true },
    { id: "22",        label: "↓↓ (22 双下)",          short: "↓↓",       kind: "dir_seq", allow_ground: true,  allow_air: true,  needs_button: true },
    { id: "28",        label: "↓↑ (28 下上)",          short: "↓↑",       kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "88",        label: "↑↑ (88 双上)",          short: "↑↑",       kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "33",        label: "↘↘ (33 双斜下)",        short: "↘↘",       kind: "dir_seq", allow_ground: true,  allow_air: true,  needs_button: true },
    { id: "626",       label: "→↓→ (626 升龙)",        short: "→↓→",      kind: "dir_seq", allow_ground: true,  allow_air: true,  needs_button: true },
    { id: "262",       label: "↓→↓ (262 下前下)",      short: "↓→↓",      kind: "dir_seq", allow_ground: true,  allow_air: true,  needs_button: true },
    { id: "226",       label: "↓↓→ (226 藏马/酎)",     short: "↓↓→",      kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "622",       label: "→↓↓ (622 前双下)",      short: "→↓↓",      kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "268",       label: "↓→↑ (268 下前上)",      short: "↓→↑",      kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "628",       label: "→↓↑ (628 前下上)",      short: "→↓↑",      kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "269",       label: "↓→↗ (269 仙水超杀)",    short: "↓→↗",      kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "2626",      label: "↓→↓→ (2626 飞影超杀)",  short: "↓→↓→",     kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "6262",      label: "→↓→↓ (6262 户愚吕超杀)",short: "→↓→↓",     kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "236236",    label: "↓↘→↓↘→ (236236 真空波)",short: "↓↘→↓↘→",   kind: "dir_seq", allow_ground: true,  allow_air: false, needs_button: true },
    { id: "ab",        label: "A+B (同时按)",          short: "A+B",      kind: "ab",      allow_ground: true,  allow_air: true,  needs_button: false },
    { id: "mash",      label: "连按 (百裂拳连打)",      short: "连按",      kind: "mash",    allow_ground: true,  allow_air: false, needs_button: true },
    { id: "charge_28", label: "蓄力 [↓]↑ (0.5s)",      short: "[↓]↑",     kind: "charge",  allow_ground: true,  allow_air: false, needs_button: true },
    { id: "214",       label: "↓↙← (214 空中反波动)",  short: "↓↙←",      kind: "dir_seq", allow_ground: false, allow_air: true,  needs_button: true },
    { id: "46",        label: "←→ (46 空中后前)",      short: "←→",       kind: "dir_seq", allow_ground: false, allow_air: true,  needs_button: true },
    { id: "64",        label: "→← (64 空中前后)",      short: "→←",       kind: "dir_seq", allow_ground: false, allow_air: true,  needs_button: true },
    { id: "426",       label: "←↓→ (426 空中半圈前)",  short: "←↓→",      kind: "dir_seq", allow_ground: false, allow_air: true,  needs_button: true },
    { id: "624",       label: "→↓← (624 空中半圈后)",  short: "→↓←",      kind: "dir_seq", allow_ground: false, allow_air: true,  needs_button: true },
  ];
  const FALLBACK_CMD_BUTTONS = [
    { id: "B",     label: "B (轻攻)" },
    { id: "A",     label: "A (重攻)" },
    { id: "A/B",   label: "A 或 B (轻重皆可)" },
    { id: "A/B/C", label: "A / B / C (任意键)" },
    { id: "C",     label: "C (防御键)" },
  ];
  const FALLBACK_BEHAVIORS = [
    { id: "rush_slash",      label: "⚔️ 突进连斩 / 冲锋波",     allow_ground: true,  allow_air: false },
    { id: "projectile_beam", label: "🔥 直线波 / 多发散射弹幕", allow_ground: true,  allow_air: true  },
    { id: "air_volley",      label: "☄️ 空中斜向弹雨",         allow_ground: false, allow_air: true  },
    { id: "sky_pillar",      label: "⚡ 定点落柱 / 召唤天雷",   allow_ground: true,  allow_air: true  },
    { id: "blink_assault",   label: "💨 瞬身绕背 + 分身夹击",   allow_ground: true,  allow_air: false },
    { id: "fusion_heal",     label: "💚 聚气再生 / 融合爆气",   allow_ground: true,  allow_air: false },
    { id: "nova_burst",      label: "💥 周身范围爆破 (AoE)",    allow_ground: true,  allow_air: true  },
    { id: "rising_upper",    label: "🐉 升龙对空斩 (DP)",       allow_ground: true,  allow_air: false },
    { id: "super_barrage",   label: "★ 终极超杀 · 浮空齐射",   allow_ground: true,  allow_air: false },
    { id: "custom_script",   label: "🧩 Skill-Forge 自定义 68000 脚本", allow_ground: true, allow_air: true },
  ];
  const FALLBACK_FX_STYLES = [
    { id: "lightning", label: "⚡ 雷霆" },
    { id: "flame",     label: "🔥 烈焰" },
    { id: "frost",     label: "❄️ 寒冰" },
    { id: "sword",     label: "⚔️ 剑气" },
    { id: "shadow",    label: "🌑 暗影" },
    { id: "holy",      label: "✨ 圣光" },
  ];
  const FALLBACK_HIT_EFFECTS = [
    { id: "light",      label: "轻硬直 (可连段)" },
    { id: "heavy",      label: "重硬直 (强击退)" },
    { id: "knockdown",  label: "吹飞倒地" },
    { id: "launch",     label: "挑空弹飞" },
    { id: "stun_heavy", label: "强削防 / 高眩晕" },
  ];
  const FALLBACK_BOX_SCALES = [
    { id: "small",  label: "紧凑 (0.75x)" },
    { id: "normal", label: "标准 (1.0x)" },
    { id: "large",  label: "宽广 (1.3x)" },
    { id: "huge",   label: "巨型 (1.6x)" },
  ];
  const FALLBACK_SKILL_ANIMS = [
    { id: 160, label: "#160 必杀·连打突进轻" }, { id: 161, label: "#161 必杀·连打突进快" },
    { id: 162, label: "#162 必杀·派生重击" },   { id: 164, label: "#164 必杀·蓄力发波" },
    { id: 165, label: "#165 必杀·瞬身起手" },   { id: 166, label: "#166 必杀·举手召雷" },
    { id: 167, label: "#167 必杀·融合聚气" },   { id: 170, label: "#170 超必杀·展开施法" },
    { id: 172, label: "#172 空中·斜下齐射" },   { id: 128, label: "#128 普攻·站立轻拳 5B" },
    { id: 130, label: "#130 普攻·站立重击 5A" }, { id: 131, label: "#131 普攻·前重踢 →A" },
    { id: 134, label: "#134 普攻·下重扫腿 2A" }, { id: 148, label: "#148 空中·飞踢 jA" },
    { id: 149, label: "#149 空中·重击 jA" },
  ];
  const SKILL_DEFAULT_CMDS = {
    rush_combo:        { cmd_motion: "mash", cmd_button: "A/B", behavior: "rush_slash",      anim_id: 160, fx_sprite: "slash_wave",  sp_cost: 12,  damage: 6,  hit_effect: "light" },
    ground_projectile: { cmd_motion: "236",  cmd_button: "B",   behavior: "projectile_beam", anim_id: 164, fx_sprite: "proj_orb",    sp_cost: 4,   damage: 14, hit_effect: "heavy" },
    air_barrage:       { cmd_motion: "236",  cmd_button: "A/B", behavior: "air_volley",      anim_id: 172, fx_sprite: "diag_bolt",   sp_cost: 24,  damage: 12, hit_effect: "heavy" },
    sky_strike:        { cmd_motion: "22",   cmd_button: "B",   behavior: "sky_pillar",      anim_id: 166, fx_sprite: "sky_pillar",  sp_cost: 32,  damage: 18, hit_effect: "knockdown" },
    blink_clones:      { cmd_motion: "236",  cmd_button: "A",   behavior: "blink_assault",   anim_id: 165, fx_sprite: "diag_bolt",   sp_cost: 4,   damage: 12, hit_effect: "heavy" },
    fusion_heal:       { cmd_motion: "22",   cmd_button: "A",   behavior: "fusion_heal",     anim_id: 167, fx_sprite: "heal_pillar", sp_cost: 32,  damage: 10, hit_effect: "knockdown" },
    super_storm:       { cmd_motion: "626",  cmd_button: "A",   behavior: "super_barrage",   anim_id: 170, fx_sprite: "diag_bolt",   sp_cost: 200, damage: 14, hit_effect: "knockdown" },
  };

  const getCmdMotions    = () => (state.meta?.cmd_motions?.length ? state.meta.cmd_motions : FALLBACK_CMD_MOTIONS);
  const getCmdButtons    = () => (state.meta?.cmd_buttons?.length ? state.meta.cmd_buttons : FALLBACK_CMD_BUTTONS);
  const getSkillBehs     = () => (state.meta?.skill_behaviors?.length ? state.meta.skill_behaviors : FALLBACK_BEHAVIORS);
  const getSkillAnims    = () => {
    if (isVanillaMod() && state.vanillaInfo?.skill_anim_choices?.length) {
      return state.vanillaInfo.skill_anim_choices;
    }
    return state.meta?.skill_anim_choices?.length ? state.meta.skill_anim_choices : FALLBACK_SKILL_ANIMS;
  };
  const getFxStyles      = () => (state.meta?.fx_styles?.length ? state.meta.fx_styles : FALLBACK_FX_STYLES);
  const getHitEffects    = () => (state.meta?.hit_effects?.length ? state.meta.hit_effects : FALLBACK_HIT_EFFECTS);
  const getBoxScales     = () => (state.meta?.box_scales?.length ? state.meta.box_scales : FALLBACK_BOX_SCALES);
  const getFxSpecs       = () => (state.meta?.fx_specs?.length ? state.meta.fx_specs : (state.fxReport?.slots || []));

  function formatSkillInputLocal(skillKey, motId, btnId, reqLowHp = false) {
    const motions = getCmdMotions();
    const meta = motions.find((m) => m.id === motId) || motions[0];
    const prefix = skillKey === "air_barrage" ? "空中 " : "";
    const suffix = reqLowHp ? " (残血)" : "";
    let core = "";
    if (meta.kind === "ab") core = "A+B 同时按";
    else if (meta.kind === "mash") core = "连按 " + (btnId === "A/B" ? "A / B" : (btnId === "A/B/C" ? "A / B / C" : btnId));
    else core = `${meta.short} + ${btnId}`;
    return `${prefix}${core}${suffix}`;
  }

  function computeLocalSkillConflicts(skills) {
    const groundKeys = SKILL_SLOTS.filter((s) => !s.isAir && skills[s.key]?.enabled !== false).map((s) => s.key);
    const btnSet = (m, b) => (m === "ab" ? ["AB"] : (b === "A/B" ? ["A", "B"] : (b === "A/B/C" ? ["A", "B", "C"] : [b])));
    const out = [];
    for (let i = 0; i < groundKeys.length; i++) {
      const k1 = groundKeys[i], def1 = SKILL_DEFAULT_CMDS[k1];
      const m1 = skills[k1].cmd_motion || def1.cmd_motion, b1 = skills[k1].cmd_button || def1.cmd_button;
      const s1 = btnSet(m1, b1);
      for (let j = i + 1; j < groundKeys.length; j++) {
        const k2 = groundKeys[j], def2 = SKILL_DEFAULT_CMDS[k2];
        const m2 = skills[k2].cmd_motion || def2.cmd_motion, b2 = skills[k2].cmd_button || def2.cmd_button;
        if (m1 !== m2) continue;
        const overlap = s1.filter((x) => btnSet(m2, b2).includes(x));
        if (!overlap.length) continue;
        const isDesp = Boolean(skills[k1].require_low_hp || skills[k2].require_low_hp);
        const n1 = skills[k1].name || k1, n2 = skills[k2].name || k2;
        const msg = isDesp
          ? `重叠提示：${n1} 与 ${n2} 共用 ${m1}+${overlap.join("/")}（残血满气优先超杀）`
          : `搓招冲突：${n1} 与 ${n2} 均绑定为 ${m1}+${overlap.join("/")}，请修改其中一项`;
        out.push({ skill_a: k1, skill_b: k2, severity: isDesp ? "info" : "warning", message: msg });
      }
    }
    return out;
  }

  // --- FX Sprite Workshop (8 Customizable FX Slots + Pixel Painter + PNG Import) ---
  async function loadFxReport() {
    if (!state.pid) return;
    try {
      const rep = await apiGet(`/api/projects/${encodeURIComponent(state.pid)}/fx?pal=p1`);
      state.fxReport = rep;
      if (state.proj && rep.fx_config) state.proj.fx_config = rep.fx_config;
      state.fxPixelCache.clear();
      await ensureFxPixels(state.activeFxKey);
      // Pre-warm common FX sprites for 60fps stage preview
      for (const fk of ["proj_orb", "slash_wave", "diag_bolt", "ground_sigil", "sky_pillar", "heal_pillar", "blink_column", "impact_burst"]) {
        ensureFxPixels(fk);
      }
      renderFxWorkshop();
    } catch (e) {
      console.warn("FX workshop load failed:", e);
    }
  }

  async function ensureFxPixels(fxKey) {
    if (!fxKey || !state.pid) return null;
    if (state.fxPixelCache.has(fxKey)) return state.fxPixelCache.get(fxKey);
    try {
      const res = await apiGet(`/api/projects/${encodeURIComponent(state.pid)}/fx/${encodeURIComponent(fxKey)}?raw=1`);
      const entry = {
        key: fxKey,
        w: res.w,
        h: res.h,
        pixels: b64ToUint8(res.pixels_b64),
        is_custom: Boolean(res.is_custom),
        style: res.style || "lightning",
      };
      state.fxPixelCache.set(fxKey, entry);
      if (fxKey === state.activeFxKey) drawFxEditorCanvas();
      return entry;
    } catch {
      return null;
    }
  }

  async function saveActiveFxPixels() {
    const entry = state.fxPixelCache.get(state.activeFxKey);
    if (!entry || !state.pid) return;
    const rep = await apiPut(`/api/projects/${encodeURIComponent(state.pid)}/fx/${encodeURIComponent(state.activeFxKey)}`, {
      pixels_b64: uint8ToB64(entry.pixels),
    });
    state.fxReport = rep;
    entry.is_custom = true;
    state.fxDirty = false;
    renderFxWorkshop();
    toast(`✨ 已保存自定义特效「${state.activeFxKey}」（将随 Mod 打包）！`);
  }

  function renderFxWorkshop() {
    const styleBar = $("fxStyleBar");
    const grid = $("fxSlotGrid");
    if (!styleBar || !grid) return;
    const fxc = state.fxReport?.fx_config || state.proj?.fx_config || { global_style: "lightning", slot_styles: {} };
    const styles = getFxStyles();

    styleBar.innerHTML = "";
    for (const st of styles) {
      const b = document.createElement("button");
      b.className = "fx-style-btn" + (fxc.global_style === st.id ? " active" : "");
      b.textContent = st.label;
      b.title = st.desc || st.label;
      b.onclick = async () => {
        try {
          const rep = await apiPatch(`/api/projects/${encodeURIComponent(state.pid)}/fx`, {
            global_style: st.id,
            apply_to_all: true,
          });
          state.fxReport = rep;
          if (state.proj) state.proj.fx_config = rep.fx_config;
          state.fxPixelCache.clear();
          await Promise.all((rep.slots || []).map((s) => ensureFxPixels(s.key)));
          renderFxWorkshop();
          toast(`✨ 已切换全局特效风格为：${st.label}`);
        } catch (e) { toast("切换特效风格失败: " + e.message, "err"); }
      };
      styleBar.appendChild(b);
    }

    grid.innerHTML = "";
    const slots = state.fxReport?.slots || [];
    for (const s of slots) {
      const tile = document.createElement("div");
      tile.className = "fx-slot-tile" + (s.key === state.activeFxKey ? " active" : "");
      tile.innerHTML = `
        ${s.is_custom ? '<span class="fx-slot-tag">自绘</span>' : ""}
        <img src="${s.preview_b64}" alt="${s.name}" />
        <div class="fx-slot-name" title="${s.name} (${s.w}×${s.h})">${s.name.split("/")[0].trim()}</div>
      `;
      tile.onclick = async () => {
        if (state.fxDirty) await saveActiveFxPixels();
        state.activeFxKey = s.key;
        await ensureFxPixels(s.key);
        renderFxWorkshop();
      };
      grid.appendChild(tile);
    }

    // Active FX controls
    const curSlot = slots.find((x) => x.key === state.activeFxKey) || slots[0];
    if (curSlot) {
      $("fxActiveName").textContent = curSlot.name;
      $("fxEditorInfo").textContent = `${curSlot.key} · ${curSlot.w}×${curSlot.h} px`;
      $("fxActiveBadge").textContent = curSlot.is_custom ? "🎨 自定义像素" : `✨ ${styles.find((x) => x.id === curSlot.style)?.label || curSlot.style}`;
      const selSt = $("selFxSlotStyle");
      if (selSt) {
        selSt.innerHTML = "";
        for (const st of styles) {
          const o = document.createElement("option");
          o.value = st.id; o.textContent = st.label;
          selSt.appendChild(o);
        }
        selSt.value = curSlot.style || fxc.global_style || "lightning";
      }
      const selSym = $("selFxSlotSym");
      if (selSym) {
        selSym.value = curSlot.symmetry || (fxc.slot_symmetry && fxc.slot_symmetry[curSlot.key]) || "none";
      }
    }

    // Compact 16-color palette strip for FX painter
    const pStrip = $("fxPaletteStrip");
    if (pStrip && state.proj?.palettes?.p1) {
      pStrip.innerHTML = "";
      state.proj.palettes.p1.forEach((c, idx) => {
        const sw = document.createElement("div");
        sw.className = "fx-swatch" + (idx === state.fxColor ? " active" : "");
        sw.style.background = idx === 0
          ? "repeating-conic-gradient(#334155 0% 25%, #1e293b 0% 50%) 50% / 8px 8px"
          : rgbCss(c);
        sw.textContent = String(idx);
        sw.onclick = () => {
          state.fxColor = idx;
          if (idx === 0) setFxTool("eraser");
          else if (state.fxTool === "eraser") setFxTool("pencil");
          renderFxWorkshop();
        };
        pStrip.appendChild(sw);
      });
    }

    drawFxEditorCanvas();
  }

  function setFxTool(t) {
    state.fxTool = t;
    document.querySelectorAll(".fx-tool-btn").forEach((b) => b.classList.toggle("active", b.dataset.fxtool === t));
  }

  function drawFxEditorCanvas() {
    const c = $("fxEditorCanvas");
    if (!c || !state.proj) return;
    const ctx = c.getContext("2d");
    ctx.clearRect(0, 0, c.width, c.height);
    for (let y = 0; y < c.height; y += 8) {
      for (let x = 0; x < c.width; x += 8) {
        ctx.fillStyle = ((x + y) / 8) % 2 === 0 ? "#0d1326" : "#121b34";
        ctx.fillRect(x, y, 8, 8);
      }
    }
    const entry = state.fxPixelCache.get(state.activeFxKey);
    if (!entry) return;
    const pal = state.proj.palettes.p1;
    const scale = Math.min(c.width / entry.w, c.height / entry.h);
    const ox = Math.floor((c.width - entry.w * scale) / 2);
    const oy = Math.floor((c.height - entry.h * scale) / 2);

    ctx.strokeStyle = "rgba(96,165,250,0.35)";
    ctx.strokeRect(ox - 0.5, oy - 0.5, entry.w * scale + 1, entry.h * scale + 1);

    for (let y = 0; y < entry.h; y++) {
      for (let x = 0; x < entry.w; x++) {
        const ci = entry.pixels[y * entry.w + x] & 0x0f;
        if (ci === 0) continue;
        const col = pal[ci] || [255, 0, 255];
        ctx.fillStyle = `rgb(${col[0]},${col[1]},${col[2]})`;
        ctx.fillRect(ox + x * scale, oy + y * scale, Math.ceil(scale), Math.ceil(scale));
      }
    }
  }

  function paintFxCanvasAt(ev, forceErase = false) {
    const entry = state.fxPixelCache.get(state.activeFxKey);
    const c = $("fxEditorCanvas");
    if (!entry || !c) return;
    const rect = c.getBoundingClientRect();
    const px = (ev.clientX - rect.left) * (c.width / rect.width);
    const py = (ev.clientY - rect.top) * (c.height / rect.height);
    const scale = Math.min(c.width / entry.w, c.height / entry.h);
    const ox = Math.floor((c.width - entry.w * scale) / 2);
    const oy = Math.floor((c.height - entry.h * scale) / 2);
    const fx = Math.floor((px - ox) / scale);
    const fy = Math.floor((py - oy) / scale);
    if (fx < 0 || fx >= entry.w || fy < 0 || fy >= entry.h) return;

    if (!forceErase && state.fxTool === "picker") {
      state.fxColor = entry.pixels[fy * entry.w + fx] & 0x0f;
      setFxTool("pencil");
      renderFxWorkshop();
      return;
    }
    const val = (forceErase || state.fxTool === "eraser") ? 0 : (state.fxColor & 0x0f);
    entry.pixels[fy * entry.w + fx] = val;
    state.fxDirty = true;
    markDirty(true);
    drawFxEditorCanvas();
  }

  // --- 60fps Live Skill Preview Stage (ALL 7 Skills & ALL 9 Archetypes!) ---
  const fxScratch = document.createElement("canvas");
  const fxScratchCtx = fxScratch.getContext("2d");

  function drawFxSpriteAt(ctx, fxKey, pal, cx, cy, zoom = 1.6, flipH = false, alpha = 1.0) {
    const entry = state.fxPixelCache.get(fxKey);
    if (!entry) return;
    if (fxScratch.width !== entry.w || fxScratch.height !== entry.h) {
      fxScratch.width = entry.w;
      fxScratch.height = entry.h;
    }
    const img = fxScratchCtx.createImageData(entry.w, entry.h);
    const d = img.data;
    const aVal = Math.round(255 * alpha);
    for (let y = 0; y < entry.h; y++) {
      for (let x = 0; x < entry.w; x++) {
        const sx = flipH ? (entry.w - 1 - x) : x;
        const ci = entry.pixels[y * entry.w + sx] & 0x0f;
        if (ci === 0) continue;
        const col = pal[ci] || [255, 0, 255];
        const o = (y * entry.w + x) * 4;
        d[o] = col[0]; d[o + 1] = col[1]; d[o + 2] = col[2]; d[o + 3] = aVal;
      }
    }
    fxScratchCtx.putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = false;
    const dw = Math.round(entry.w * zoom), dh = Math.round(entry.h * zoom);
    ctx.drawImage(fxScratch, Math.round(cx - dw / 2), Math.round(cy - dh / 2), dw, dh);
  }

  async function ensureSkillAnimFrames(skillKey) {
    if (!state.proj) return;
    const sk = state.proj.skills?.[skillKey];
    if (!sk) return;
    const aid = String(sk.anim_id || 164);
    const kfs = state.proj.animations?.[aid] || [];
    for (const kf of kfs.slice(0, 8)) {
      const fn = frameNameForHbSlot(kf.hb_slot);
      if (fn && !state.pixelCache.has(fn)) await ensureFramePixels(fn);
    }
    if (!state.pixelCache.has("idle_1")) await ensureFramePixels("idle_1");
  }

  function selectSkillForStage(skillKey) {
    state.activeSkillKey = skillKey;
    state.skillSimTick = 0;
    state.skillSimPaused = false;
    if ($("btnStagePause")) $("btnStagePause").textContent = "⏸ 暂停";
    ensureSkillAnimFrames(skillKey);
    renderSkillsTab();
  }

  function getAnimFrameAtTick(animId, tick) {
    const kfs = state.proj?.animations?.[String(animId)] || [];
    if (!kfs.length) return state.pixelCache.get("idle_1");
    let acc = 0;
    for (const kf of kfs) {
      const d = kf.dur === 255 ? 8 : Math.max(2, kf.dur || 4);
      acc += d;
      if (tick < acc) {
        const fn = frameNameForHbSlot(kf.hb_slot);
        return state.pixelCache.get(fn) || state.pixelCache.get("idle_1");
      }
    }
    const lastFn = frameNameForHbSlot(kfs[kfs.length - 1].hb_slot);
    return state.pixelCache.get(lastFn) || state.pixelCache.get("idle_1");
  }

  function drawSkillStage() {
    const c = $("skillStageCanvas");
    if (!c || !state.proj) return;
    const ctx = c.getContext("2d");
    const W = c.width, H = c.height;
    const groundY = 172;
    const pal = state.proj.palettes.p1;
    const sk = state.proj.skills?.[state.activeSkillKey];
    if (!sk) return;

    // Arena background
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#090f20");
    bg.addColorStop(0.82, "#111b36");
    bg.addColorStop(1, "#0a1020");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    // Subtle distance grid
    ctx.strokeStyle = "rgba(100,116,139,0.12)";
    ctx.lineWidth = 1;
    for (let x = 0; x < W; x += 36) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, groundY); ctx.stroke(); }
    for (let y = 28; y < groundY; y += 36) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    // Ground floor line
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(0, groundY); ctx.lineTo(W, groundY); ctx.stroke();

    const t = state.skillSimTick; // 0..92
    const beh = sk.behavior || "projectile_beam";
    const fxKey = sk.fx_sprite || "proj_orb";
    const showBox = $("chkStageHitbox") ? $("chkStageHitbox").checked : true;
    const bMult = { small: 0.75, normal: 1.0, large: 1.3, huge: 1.6 }[sk.box_scale || "normal"] || 1.0;

    // Dummy silhouette at X=390
    const dummyX = 390;
    ctx.fillStyle = "rgba(148,163,184,0.16)";
    ctx.strokeStyle = "rgba(148,163,184,0.45)";
    ctx.lineWidth = 1;
    ctx.fillRect(dummyX - 16, groundY - 82, 32, 82);
    ctx.strokeRect(dummyX - 16, groundY - 82, 32, 82);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px Consolas, monospace";
    ctx.fillText(window.__yyhTr ? window.__yyhTr("对手木桩") : "对手木桩", dummyX - 20, groundY - 88);

    // Compute fighter pose & position across simulation timeline
    let charX = 116, charY = groundY, charFlip = false;
    const zoom = 1.45;
    const fxZoom = 1.55;
    const boxes = [];

    const drawFighterAt = (fx, fy, flip, alpha = 1.0, pixelsOverride = null) => {
      const px = pixelsOverride || getAnimFrameAtTick(sk.anim_id, t);
      if (!px) return;
      const dx = (fx - CENTER_X * zoom) / zoom;
      const dy = (fy - GROUND_Y * zoom) / zoom;
      drawIndexedSprite(ctx, px, pal, dx, dy, zoom, flip, alpha);
    };

    const drawFxAndBox = (k, x, y, flip = false, alpha = 1.0, hasBox = true) => {
      drawFxSpriteAt(ctx, k, pal, x, y, fxZoom, flip, alpha);
      if (hasBox && showBox && (sk.damage || 0) > 0) {
        const entry = state.fxPixelCache.get(k);
        const hw = Math.round(((entry?.w || 32) * 0.42) * bMult * fxZoom);
        const hh = Math.round(((entry?.h || 32) * 0.42) * bMult * fxZoom);
        boxes.push({ x: x - hw, y: y - hh, w: hw * 2, h: hh * 2 });
      }
    };

    if (beh === "rush_slash") {
      const ds = Number(sk.dash_speed ?? 3.25);
      const dtMove = Math.min(t, 36);
      charX = Math.min(340, 96 + dtMove * ds * 1.45);
      if (sk.sparks && t < 38) {
        drawFighterAt(charX - 26, groundY, false, 0.28);
        drawFighterAt(charX - 13, groundY, false, 0.48);
      }
      drawFighterAt(charX, groundY, false, 1.0);
      if (sk.spawn_wave && t >= 10) {
        const ws = Number(sk.wave_speed ?? 5.25);
        const wx = 128 + (t - 10) * ws * 1.6;
        if (wx < W + 40) drawFxAndBox(fxKey, wx, groundY - 40);
      }
    } else if (beh === "projectile_beam") {
      drawFighterAt(charX, groundY, false, 1.0);
      if (sk.muzzle_flash && t >= 2 && t <= 12) {
        drawFxAndBox("impact_burst", charX + 34, groundY - 48, false, 0.9, false);
      }
      const startF = Math.max(4, Math.min(20, (sk.startup_ticks || 1) * 3 + 4));
      if (t >= startF) {
        const dt = t - startF;
        const spd = Number(sk.proj_speed ?? 6.25) * 1.5;
        const cnt = Math.max(1, Math.min(3, Number(sk.shot_count || 1)));
        const svy = Number(sk.spread_vy ?? 1.75) * 1.3;
        const list = cnt === 1
          ? [{ vx: spd, vy: 0, dy: -48 }]
          : cnt === 2
          ? [{ vx: spd, vy: 0, dy: -62 }, { vx: spd * 0.92, vy: 0, dy: -32 }]
          : [{ vx: spd, vy: 0, dy: -48 }, { vx: spd * 0.92, vy: -svy, dy: -52 }, { vx: spd * 0.92, vy: svy, dy: -44 }];
        for (const s of list) {
          const bx = charX + 32 + dt * s.vx;
          const by = groundY + s.dy + dt * s.vy;
          if (bx < W + 30 && by > -20 && by < groundY + 10) {
            drawFxAndBox(fxKey, bx, by);
          }
        }
      }
    } else if (beh === "air_volley") {
      const jumpH = t < 62 ? Math.sin(Math.min(1, t / 62) * Math.PI) * 96 : 0;
      charY = groundY - jumpH;
      charX = 96 + Math.min(t, 62) * 0.85;
      drawFighterAt(charX, charY, false, 1.0);
      const cnt = Math.max(1, Math.min(3, Number(sk.bolt_count || 3)));
      for (let i = 1; i <= cnt; i++) {
        const ft = 12 + (i - 1) * 6;
        if (t >= ft) {
          const dt = t - ft;
          const vx = Number(sk[`bolt${i}_vx`] ?? 4.5) * 1.55;
          const vy = Number(sk[`bolt${i}_vy`] ?? 4.5) * 1.35;
          const sx = 96 + ft * 0.85 + 22;
          const sy = groundY - Math.sin((ft / 62) * Math.PI) * 96 - 24;
          const bx = sx + dt * vx;
          const by = sy + dt * vy;
          if (by < groundY - 4) drawFxAndBox(fxKey, bx, by);
          else if (dt * vy < (groundY - sy) + 32) drawFxAndBox("impact_burst", sx + ((groundY - sy) / Math.max(0.5, vy)) * vx, groundY - 12, false, 0.9, false);
        }
      }
    } else if (beh === "sky_pillar") {
      drawFighterAt(charX, groundY, false, 1.0);
      const tx = sk.track_enemy !== false ? dummyX : Math.min(W - 40, charX + Number(sk.fixed_offset_x || 96) * 2.1);
      const wf = Math.max(6, Number(sk.warning_frames || 10) * 1.8);
      if (sk.antenna_flash && t <= 14) drawFxAndBox("impact_burst", charX, groundY - 94, false, 0.9, false);
      if (t >= 6 && t < 6 + wf) {
        drawFxAndBox("ground_sigil", tx, groundY - 8, false, 0.95, false);
      } else if (t >= 6 + wf && t < 44 + wf) {
        drawFxAndBox(fxKey, tx, groundY - 46);
        if (fxKey === "sky_pillar") drawFxAndBox("sky_pillar", tx, groundY - 134, false, 0.85, false);
        drawFxAndBox("impact_burst", tx, groundY - 14, false, 0.9, false);
      }
    } else if (beh === "blink_assault") {
      const tpDist = Number(sk.teleport_behind_dist || 52) * 1.4;
      if (t < 14) {
        drawFighterAt(charX, groundY, false, Math.max(0.2, 1 - t / 14));
        drawFxAndBox("blink_column", charX, groundY - 48, false, 0.95, false);
      } else {
        const destX = Math.min(W - 44, dummyX + tpDist);
        drawFighterAt(destX, groundY, true, 1.0);
        if (t < 24) drawFxAndBox("impact_burst", destX, groundY - 44, false, 0.9, false);
      }
      if (sk.spawn_clones !== false && t >= 10) {
        const d1 = Number(sk.clone1_delay || 14), d2 = Number(sk.clone2_delay || 17);
        const aspd = Number(sk.arrow_speed || 7.0) * 1.5;
        if (t < 10 + d1) drawFighterAt(charX - 24, groundY, false, 0.45);
        else drawFxAndBox(fxKey, charX - 8 + (t - 10 - d1) * aspd, groundY - 42);
        if (t < 10 + d2) drawFighterAt(charX + 22, groundY - 44, false, 0.45);
        else {
          const dt2 = t - 10 - d2;
          const bx = charX + 36 + dt2 * aspd * 0.78, by = groundY - 64 + dt2 * 3.8;
          if (by < groundY) drawFxAndBox(fxKey, bx, by);
        }
      }
    } else if (beh === "fusion_heal") {
      drawFighterAt(charX + 50, groundY, false, 1.0);
      const md = Number(sk.clone_merge_dist || 72) * 1.4;
      if (t >= 8 && t < 30) {
        const p = (t - 8) / 22;
        drawFighterAt(charX + 50 - md * (1 - p), groundY, false, 0.5);
        drawFighterAt(charX + 50 + md * (1 - p), groundY, true, 0.5);
      } else if (t >= 30 && t < 66) {
        drawFxAndBox(fxKey, charX + 50, groundY - 48);
        ctx.fillStyle = "#34d399";
        ctx.font = "bold 13px Consolas, monospace";
        ctx.fillText(`+${sk.heal_hp || 26} HP`, charX + 26, groundY - 102 - (t - 30) * 0.5);
      }
    } else if (beh === "nova_burst") {
      const cx = 240;
      drawFighterAt(cx, groundY, false, 1.0);
      if (t < 14) {
        drawFxAndBox("impact_burst", cx, groundY - 44, false, 0.95, false);
      } else if (t < 58) {
        const dt = t - 14;
        const rad = Number(sk.burst_radius || 38) * 1.3;
        const wspd = Number(sk.wave_speed ?? 2.75) * 1.3;
        drawFxAndBox(fxKey, cx, groundY - 44);
        drawFxAndBox(fxKey, cx + rad + dt * wspd, groundY - 42, false, 0.92);
        drawFxAndBox(fxKey, cx - rad - dt * wspd, groundY - 42, true, 0.92);
      }
    } else if (beh === "rising_upper") {
      const rvy = Number(sk.rise_vy || 4.0);
      const fvx = Number(sk.forward_vx ?? 2.5);
      if (t < 32) {
        charY = Math.max(groundY - 94, groundY - t * rvy * 0.85);
        charX = 120 + t * fvx * 1.45;
      } else {
        const topY = Math.max(groundY - 94, groundY - 32 * rvy * 0.85);
        charY = Math.min(groundY, topY + (t - 32) * 4.5);
        charX = 120 + 32 * fvx * 1.45;
      }
      if (sk.sparks && t < 34) drawFighterAt(charX - 10, charY + 14, false, 0.35);
      drawFighterAt(charX, charY, false, 1.0);
      if (t >= 4 && t < 38) {
        drawFxAndBox(fxKey, charX + 28, charY - 42);
      }
    } else if (beh === "custom_script") {
      // Live 60fps preview of Skill-Forge custom_script rules (projectiles / mirror reflect / time-stop / bursts)
      drawFighterAt(charX, groundY, false, 1.0);
      const sc = sk.script || { rules: [] };
      const rules = Array.isArray(sc.rules) ? sc.rules : [];
      const kfs = state.proj.animations?.[String(sk.anim_id)] || [];
      const kfStartTick = (kfIdx) => {
        let acc = 0;
        for (let i = 0; i < Math.min(kfIdx, kfs.length); i++) {
          const d = kfs[i].dur === 255 ? 8 : Math.max(2, kfs[i].dur || 4);
          acc += d;
        }
        return acc;
      };
      let hasReflect = false, hasTimeStop = false;
      for (const r of rules) {
        const w = r.when || {};
        const t0 = w.type === "on_enter" ? 0
          : (w.type === "at_kf" ? kfStartTick(w.kf || 0) + (w.tick || 0)
            : (w.type === "kf_range" ? kfStartTick(w.min_kf || 0) : 6));
        for (const act of (r.actions || [])) {
          if (act.op === "reflect_projectiles") hasReflect = true;
          if (act.op === "time_stop_enemies") hasTimeStop = true;
          if (act.op === "spawn_projectile" && t >= t0) {
            const dt = t - t0;
            const sx = charX + (act.dx ?? 28) * 1.4 + (act.vx ?? 6.5) * 1.15 * dt;
            const grav = Number(act.gravity || 0);
            const sy = groundY + (act.dy ?? -34) * 1.4 + (act.vy ?? 0) * 1.15 * dt + 0.5 * grav * 1.15 * dt * dt;
            if (sx > -30 && sx < W + 30 && sy > -20 && sy < groundY + 6) {
              if (act.fx_source === "rom_native") {
                const isRed = Number(act.cram_line ?? 2) === 1;
                const rad = 11;
                const g = ctx.createRadialGradient(sx - 2, sy - 2, 2, sx, sy, rad + 3);
                if (isRed) {
                  g.addColorStop(0, "#fff7ed");
                  g.addColorStop(0.35, "#fb923c");
                  g.addColorStop(0.75, "#dc2626");
                  g.addColorStop(1, "rgba(220,38,38,0)");
                } else {
                  g.addColorStop(0, "#ffffff");
                  g.addColorStop(0.4, "#67e8f9");
                  g.addColorStop(0.78, "#2563eb");
                  g.addColorStop(1, "rgba(37,99,235,0)");
                }
                ctx.fillStyle = g;
                ctx.beginPath();
                ctx.arc(sx, sy, rad + 3, 0, Math.PI * 2);
                ctx.fill();
                if (showBox) boxes.push({ x: sx - rad, y: sy - rad, w: rad * 2, h: rad * 2 });
              } else {
                drawFxAndBox(fxKey, sx, sy);
              }
            }
          } else if (act.op === "spawn_fx_burst" && t >= t0 && t < t0 + 10) {
            const bx = charX + (act.dx ?? 22) * 1.4;
            const by = groundY + (act.dy ?? -34) * 1.4;
            ctx.strokeStyle = "rgba(253,224,71,0.85)";
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.arc(bx, by, 8 + (t - t0) * 1.8, 0, Math.PI * 2);
            ctx.stroke();
          }
        }
      }
      if (hasReflect) {
        // Mirror shield arc + incoming/reflected spirit orb preview
        ctx.strokeStyle = "rgba(56,189,248,0.85)";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(charX + 34, groundY - 46, 34, -Math.PI * 0.42, Math.PI * 0.42);
        ctx.stroke();
        const orbX = t < 28 ? (dummyX - 24 - t * 6.8) : (charX + 60 + (t - 28) * 10.2);
        if (orbX > 20 && orbX < W - 10) {
          ctx.fillStyle = t < 28 ? "#38bdf8" : "#facc15";
          ctx.beginPath();
          ctx.arc(orbX, groundY - 46, 10, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      if (hasTimeStop && t >= 4 && t < 68) {
        ctx.fillStyle = "rgba(99,102,241,0.16)";
        ctx.fillRect(0, 0, W, groundY);
        ctx.fillStyle = "#c4b5fd";
        ctx.font = "bold 11px Consolas, monospace";
        ctx.fillText("⏱ TIME STOP", dummyX - 34, groundY - 104);
      }
    } else {
      // super_barrage
      const lh = Number(sk.levitate_height ?? 24) * 1.6;
      const curY = t < 68 ? groundY - Math.min(lh, t * 2.5) : Math.min(groundY, groundY - lh + (t - 68) * 3.5);
      drawFighterAt(charX, curY, false, 1.0);
      const vspd = Number(sk.volley_speed || 7.25) * 1.5;
      if (t < 14) drawFxAndBox("impact_burst", charX, curY - 46, false, 0.95, false);
      if (sk.wave1_clones !== false && t >= 12) {
        const pts = [[charX - 36, groundY - 42, 14], [charX + 46, groundY - 26, 12], [charX - 30, groundY, 16]];
        for (const [cx0, cy0, dly] of pts) {
          if (t < 12 + dly) drawFighterAt(cx0, cy0, false, 0.45);
          else drawFxAndBox(fxKey, cx0 + 20 + (t - 12 - dly) * vspd, cy0 - 34);
        }
      }
      if (sk.wave2_volley !== false && t >= 40) {
        const dt = t - 40;
        drawFxAndBox(fxKey, charX + 26 + dt * vspd, groundY - 92 + dt * 2.1);
        drawFxAndBox(fxKey, charX + 26 + dt * vspd, groundY - 58);
        drawFxAndBox(fxKey, charX + 26 + dt * vspd, groundY - 26);
      }
    }

    // Draw scaled Attack Hitbox overlays
    for (const b of boxes) {
      ctx.fillStyle = "rgba(244,63,94,0.22)";
      ctx.strokeStyle = "#f43f5e";
      ctx.lineWidth = 1.5;
      ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.strokeRect(b.x, b.y, b.w, b.h);
    }

    // Top-left live HUD overlay inside canvas
    const behLabel = getSkillBehs().find((x) => x.id === beh)?.label || beh;
    ctx.fillStyle = "rgba(9,15,32,0.75)";
    ctx.fillRect(6, 6, 330, 20);
    ctx.fillStyle = "#fde047";
    ctx.font = "bold 11px Consolas, monospace";
    const skHud = `▶ ${sk.name || state.activeSkillKey}  [${sk.input || ""}]  f=${Math.floor(t)}`;
    ctx.fillText(window.__yyhTr ? window.__yyhTr(skHud) : skHud, 12, 20);

    // Update meta telemetry bar below canvas
    const metaEl = $("skillStageMeta");
    if (metaEl) {
      const heLbl = getHitEffects().find((x) => x.id === sk.hit_effect)?.label || sk.hit_effect;
      const fxLbl = getFxSpecs().find((x) => x.key === fxKey)?.name || fxKey;
      metaEl.textContent = `原型: ${behLabel} | 消耗: ${sk.sp_cost ?? 0} SP | 伤害: ${sk.damage ?? 0} | 受击: ${heLbl} | 动作: #${sk.anim_id} | 特效: ${fxLbl}`;
    }
  }

  // ===========================================================================
  // v1.7 AUTHENTIC 11-FIGHTER NATIVE ROM SPECIAL MOVE & 1994 FX WORKSHOP
  // ===========================================================================
  function getNativeMovesFull() {
    return state.vanillaInfo?.native_moves_full || [];
  }

  function ensureNativeMoveOverridesObj() {
    if (!state.proj) return { moves: {}, fx_hitboxes: {} };
    if (!state.proj.native_move_overrides || typeof state.proj.native_move_overrides !== "object") {
      state.proj.native_move_overrides = { moves: {}, fx_hitboxes: {} };
    }
    if (!state.proj.native_move_overrides.moves) state.proj.native_move_overrides.moves = {};
    if (!state.proj.native_move_overrides.fx_hitboxes) state.proj.native_move_overrides.fx_hitboxes = {};
    return state.proj.native_move_overrides;
  }

  async function ensureNativeMoveFrames(moveId) {
    if (!state.proj || !isVanillaMod()) return;
    const mvs = getNativeMovesFull();
    const mv = mvs.find((x) => x.id === moveId) || mvs[0];
    if (!mv) return;
    const v = mv.variants?.[state.activeNativeVariantIdx] || mv.variants?.[0];
    const aid = String(v?.anim_id ?? mv.primary_anim_id ?? 160);
    const kfs = state.proj.animations?.[aid] || [];
    for (const kf of kfs.slice(0, 14)) {
      const fn = frameNameForHbSlot(kf.hb_slot);
      if (fn && !state.pixelCache.has(fn)) await ensureFramePixels(fn);
    }
    const idleFn = frameNameForHbSlot(state.proj.animations?.["0"]?.[0]?.hb_slot ?? 1);
    if (idleFn && !state.pixelCache.has(idleFn)) await ensureFramePixels(idleFn);
  }

  function preloadNativeFxImages() {
    if (!state.pid || !isVanillaMod()) return;
    const metas = state.vanillaInfo?.native_fx_metas || [];
    for (const item of metas) {
      const key = `${item.meta_slot}_${item.cram_line || 0}`;
      if (state.nativeFxImgCache.has(key)) continue;
      const img = new Image();
      img.src = `/api/v1/projects/${encodeURIComponent(state.pid)}/native-fx/${item.meta_slot}.png?pal=p1&cram_line=${item.cram_line || 0}`;
      state.nativeFxImgCache.set(key, img);
    }
  }

  function selectNativeMoveForStage(moveId, variantIdx = 0) {
    state.activeNativeMoveId = moveId;
    state.activeNativeVariantIdx = variantIdx;
    state.nativeSimTick = 0;
    state.nativeSimPaused = false;
    if ($("btnNativeStagePause")) $("btnNativeStagePause").textContent = "⏸ 暂停";
    const mv = getNativeMovesFull().find((x) => x.id === moveId);
    const fxList = state.vanillaInfo?.native_fx_metas || [];
    const matchedFx = fxList.find((x) => x.move_id === moveId);
    if (matchedFx) {
      state.activeNativeFxKey = `${matchedFx.hb_id ?? "deco"}_${matchedFx.meta_slot}`;
      state.activeNativeFxMeta = matchedFx.meta_slot;
    } else if (mv?.fx_preview_metas?.length) {
      state.activeNativeFxMeta = mv.fx_preview_metas[0];
    }
    ensureNativeMoveFrames(moveId);
    renderNativeSkillSection();
  }

  function getNativeAnimFrameInfo(animId, tick) {
    const kfs = state.proj?.animations?.[String(animId)] || [];
    if (!kfs.length) return { px: null, kf: null, hb: null };
    let total = 0;
    const durs = kfs.map((kf) => {
      const d = kf.dur === 255 ? 10 : Math.max(2, kf.dur || 4);
      total += d;
      return d;
    });
    const loopT = total > 0 ? (tick % Math.max(total + 16, 48)) : 0;
    let acc = 0;
    for (let i = 0; i < kfs.length; i++) {
      acc += durs[i];
      if (loopT < acc) {
        const kf = kfs[i];
        const fn = frameNameForHbSlot(kf.hb_slot);
        return {
          px: state.pixelCache.get(fn) || null,
          kf,
          hb: state.proj.hitboxes?.[kf.hb_slot] || null,
        };
      }
    }
    const lastKf = kfs[kfs.length - 1];
    const fn = frameNameForHbSlot(lastKf.hb_slot);
    return {
      px: state.pixelCache.get(fn) || null,
      kf: lastKf,
      hb: state.proj.hitboxes?.[lastKf.hb_slot] || null,
    };
  }

  function drawNativeSkillStage() {
    const c = $("nativeStageCanvas");
    if (!c || !state.proj || !isVanillaMod()) return;
    const ctx = c.getContext("2d");
    const W = c.width, H = c.height;
    const groundY = 172;
    const pal = state.proj.palettes.p1;
    const mvs = getNativeMovesFull();
    const mv = mvs.find((x) => x.id === state.activeNativeMoveId) || mvs[0];
    if (!mv) return;
    const v = mv.variants?.[state.activeNativeVariantIdx] || mv.variants?.[0];
    if (!v) return;

    // Arena background
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#090f20");
    bg.addColorStop(0.82, "#111b36");
    bg.addColorStop(1, "#0a1020");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    ctx.strokeStyle = "rgba(100,116,139,0.12)";
    ctx.lineWidth = 1;
    for (let x = 0; x < W; x += 36) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, groundY); ctx.stroke(); }
    for (let y = 28; y < groundY; y += 36) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    ctx.strokeStyle = "#34d399";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(0, groundY); ctx.lineTo(W, groundY); ctx.stroke();

    // Dummy silhouette
    const dummyX = 390;
    ctx.fillStyle = "rgba(148,163,184,0.16)";
    ctx.strokeStyle = "rgba(148,163,184,0.45)";
    ctx.lineWidth = 1;
    ctx.fillRect(dummyX - 16, groundY - 82, 32, 82);
    ctx.strokeRect(dummyX - 16, groundY - 82, 32, 82);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px Consolas, monospace";
    ctx.fillText(window.__yyhTr ? window.__yyhTr("对手木桩") : "对手木桩", dummyX - 20, groundY - 88);

    const t = state.nativeSimTick;
    const zoom = 1.45;
    const showBox = $("chkNativeStageHitbox") ? $("chkNativeStageHitbox").checked : true;
    const info = getNativeAnimFrameInfo(v.anim_id, t);

    // Authentic physics trajectory preview using the move's real ROM vx/vy!
    let charX = 128;
    let charY = mv.is_air ? groundY - 56 : groundY;
    const vx = typeof v.vx === "number" ? v.vx : 0;
    const vy = typeof v.vy === "number" ? v.vy : 0;
    const dtMove = Math.min(t, 44);
    if (vx !== 0 && Math.abs(vx) <= 16) {
      charX = Math.max(54, Math.min(350, charX + dtMove * vx * 0.9));
    }
    if (vy !== 0) {
      const grav = Number(state.proj.physics?.gravity ?? 0.22);
      const dySim = vy * dtMove * 0.7 + 0.5 * grav * dtMove * dtMove * 0.35;
      charY = Math.min(groundY, Math.max(48, charY + dySim));
    } else if (mv.is_air) {
      charY = groundY - 56 - Math.sin(Math.min(1, t / 64) * Math.PI) * 24;
    }

    if (info.px) {
      const offX = (info.kf?.dx || 0);
      const offY = ((info.kf?.dy ?? -16) + 16);
      const dx = (charX - CENTER_X * zoom) / zoom + offX;
      const dy = (charY - GROUND_Y * zoom) / zoom + offY;
      drawIndexedSprite(ctx, info.px, pal, dx, dy, zoom, false, 1.0);

      // Draw real ROM Hitboxes (Red Attack + Blue Hurtbox) from fighter's actual hitbox table!
      if (showBox && info.hb) {
        const ox = charX + offX * zoom;
        const oy = charY + offY * zoom;
        for (const b of (info.hb.hurtboxes || [])) {
          ctx.strokeStyle = "rgba(56,189,248,0.55)";
          ctx.lineWidth = 1;
          ctx.strokeRect(ox + (b.cx - b.hw) * zoom, oy + (b.cy - b.hh) * zoom, b.hw * 2 * zoom, b.hh * 2 * zoom);
        }
        for (const b of (info.hb.attack_boxes || [])) {
          ctx.fillStyle = "rgba(244,63,94,0.24)";
          ctx.strokeStyle = "#f43f5e";
          ctx.lineWidth = 1.5;
          ctx.fillRect(ox + (b.cx - b.hw) * zoom, oy + (b.cy - b.hh) * zoom, b.hw * 2 * zoom, b.hh * 2 * zoom);
          ctx.strokeRect(ox + (b.cx - b.hw) * zoom, oy + (b.cy - b.hh) * zoom, b.hw * 2 * zoom, b.hh * 2 * zoom);
        }
      }
    }

    // Honest 1994 Multi-Object Notice: Do NOT draw fake straight-line JS projectile trajectories!
    // Show the real fighter animation + hitboxes faithfully on stage, and direct players to live RAM playtest
    // (or the right-hand authentic CRAM-colored FX inspector) for complex 68000 sub-object mechanics.
    if (mv.fx_preview_metas?.length || mv.mechanism_note) {
      ctx.font = "10px Consolas, monospace";
      const rawNotice = mv.fx_preview_metas?.length
        ? `⚙ 原版 68000 (${mv.state_hex || "SUB"}) 多对象特效 · 实机弹道请点「▶ 内存试玩」`
        : `⚙ 原版 68000 (${mv.state_hex || "ROM"}) 实机本体动作与判定预览`;
      const notice = window.__yyhTr ? window.__yyhTr(rawNotice) : rawNotice;
      const badgeW = Math.min(W - 16, Math.ceil(ctx.measureText(notice).width) + 18);
      const bx = W - badgeW - 8;
      const by = H - 28;
      ctx.fillStyle = "rgba(15,23,42,0.88)";
      ctx.fillRect(bx, by, badgeW, 22);
      ctx.strokeStyle = mv.fx_preview_metas?.length ? "rgba(56,189,248,0.55)" : "rgba(148,163,184,0.35)";
      ctx.lineWidth = 1;
      ctx.strokeRect(bx + 0.5, by + 0.5, badgeW - 1, 21);
      ctx.fillStyle = mv.fx_preview_metas?.length ? "#7dd3fc" : "#cbd5e1";
      ctx.fillText(notice, bx + 9, by + 14);
    }

    // HUD Banner inside stage
    ctx.fillStyle = "rgba(9,15,32,0.78)";
    ctx.fillRect(6, 6, 440, 20);
    ctx.fillStyle = mv.is_super ? "#fda4af" : "#6ee7b7";
    ctx.font = "bold 11px Consolas, monospace";
    const spTxt = v.sp_cost != null ? `SP:${v.sp_cost}` : "";
    const natHud = `▶ [原版] ${mv.name} (${v.label})  [${mv.input}]  ${spTxt}  f=${Math.floor(t)}`;
    ctx.fillText(window.__yyhTr ? window.__yyhTr(natHud) : natHud, 12, 20);

    const metaEl = $("nativeStageMeta");
    if (metaEl) {
      const dmgTxt = v.melee_hits > 0
        ? `近身伤害: [${v.melee_damages.join("+")}] = ${v.melee_total_dmg}`
        : (mv.fx_hitboxes?.length
          ? `投射物伤害: ${Math.min(...mv.fx_hitboxes.map((x) => x.damage))} ~ ${Math.max(...mv.fx_hitboxes.map((x) => x.damage))}`
          : "位移 / 特殊机制技");
      const velTxt = (vx || vy) ? ` | 速度: vx=${vx}, vy=${vy}` : "";
      const hpTxt = mv.is_super && mv.hp_threshold != null ? ` | 红血门槛: HP ≤ ${mv.hp_threshold}/223` : "";
      const mechTxt = mv.mechanism_note ? ` — ${mv.mechanism_note}` : "";
      metaEl.textContent = `原版动作 #${v.anim_id} (${v.total_frames}f) | 耗蓝: ${v.sp_cost ?? "-"} SP | ${dmgTxt}${velTxt}${hpTxt}${mechTxt}`;
    }
  }

  function renderNativeFxInspector() {
    const box = $("nativeFxInspector");
    if (!box || !isVanillaMod()) return;
    const metas = state.vanillaInfo?.native_fx_metas || [];
    if (!metas.length) {
      box.innerHTML = `<div class="muted-text" style="line-height:1.5">该原版角色的全部必杀技均为<strong>人物本体近身判定</strong>（不调用外部 <code>0x240000</code> 飞行道具库）。可直接点击下方技能卡调整 SP 耗蓝、红血门槛、突进速度、伤害倍率，或点「🎬 精修帧与判定」进入判定框画布编辑。</div>`;
      return;
    }
    const itemKey = (x) => `${x.hb_id ?? "deco"}_${x.meta_slot}`;
    const activeItem = metas.find((x) => itemKey(x) === state.activeNativeFxKey)
      || metas.find((x) => x.meta_slot === state.activeNativeFxMeta)
      || metas[0];
    state.activeNativeFxKey = itemKey(activeItem);
    state.activeNativeFxMeta = activeItem.meta_slot;

    // Locate corresponding fx_hitbox across native_moves_full
    let hbObj = null;
    if (activeItem.hb_id != null) {
      for (const mv of getNativeMovesFull()) {
        for (const h of (mv.fx_hitboxes || [])) {
          if (h.hb_id === activeItem.hb_id) {
            hbObj = h;
            break;
          }
        }
        if (hbObj) break;
      }
    }
    const cramLine = activeItem.cram_line || 0;
    const cramLabels = { 1: "CRAM Line 1 · 红金焰", 2: "CRAM Line 2 · 蓝青灵/黑炎", 3: "CRAM Line 3 · 翠绿暗影" };
    const cramBadge = cramLabels[cramLine] ? `<span class="mono-badge" title="真实 Mega Drive 战斗 VDP 调色板行 (0x27FF68)">${cramLabels[cramLine]}</span>` : "";
    const imgUrl = `/api/v1/projects/${encodeURIComponent(state.pid)}/native-fx/${activeItem.meta_slot}.png?pal=p1&cram_line=${cramLine}`;
    if (!hbObj) {
      box.innerHTML = `
        <div class="native-fx-insp-row">
          <img src="${imgUrl}" alt="fx" />
          <div>
            <strong>${activeItem.label}</strong> <span class="mono-badge">ROM Meta #${activeItem.meta_slot}</span> ${cramBadge}
            <div class="muted-text" style="margin-top:4px">所属招式：${activeItem.move_name}（装饰/多节躯干帧，按 1994 原版 VDP CRAM 实时内存解码）</div>
          </div>
        </div>`;
      return;
    }
    box.innerHTML = `
      <div class="native-fx-insp-row">
        <img src="${imgUrl}" alt="fx" />
        <div style="flex:1; min-width:180px">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; margin-bottom:6px; flex-wrap:wrap">
            <strong>${hbObj.label} <span class="mono-badge">FX_HB #${hbObj.hb_id}</span> ${cramBadge}</strong>
            <button id="btnResetOneFxHb" class="btn btn-xxs btn-ghost">↺ 恢复原版 (${hbObj.default_damage}/${hbObj.default_chip})</button>
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px">
            <label class="mini-field"><span>投射物伤害 (原版 ${hbObj.default_damage})</span>
              <input id="inpNativeFxDmg" type="number" min="0" max="223" value="${hbObj.damage}" class="input-xs" />
            </label>
            <label class="mini-field"><span>削血 / 防御伤害 (原版 ${hbObj.default_chip})</span>
              <input id="inpNativeFxChip" type="number" min="0" max="127" value="${hbObj.chip}" class="input-xs" />
            </label>
          </div>
        </div>
      </div>`;
    const syncFxHb = (dmg, chip) => {
      const ov = ensureNativeMoveOverridesObj();
      ov.fx_hitboxes[String(hbObj.hb_id)] = { damage: dmg, chip };
      for (const mv of getNativeMovesFull()) {
        for (const h of (mv.fx_hitboxes || [])) {
          if (h.hb_id === hbObj.hb_id) { h.damage = dmg; h.chip = chip; }
        }
      }
      markDirty(true);
      renderNativeMovesGridOnly();
    };
    $("inpNativeFxDmg").oninput = (e) => {
      const d = Math.max(0, Math.min(223, parseInt(e.target.value, 10) || 0));
      syncFxHb(d, hbObj.chip);
    };
    $("inpNativeFxChip").oninput = (e) => {
      const ch = Math.max(0, Math.min(127, parseInt(e.target.value, 10) || 0));
      syncFxHb(hbObj.damage, ch);
    };
    $("btnResetOneFxHb").onclick = () => {
      const ov = ensureNativeMoveOverridesObj();
      delete ov.fx_hitboxes[String(hbObj.hb_id)];
      for (const mv of getNativeMovesFull()) {
        for (const h of (mv.fx_hitboxes || [])) {
          if (h.hb_id === hbObj.hb_id) { h.damage = h.default_damage; h.chip = h.default_chip; }
        }
      }
      markDirty(true);
      renderNativeFxInspector();
      renderNativeMovesGridOnly();
      toast(`已恢复 ${hbObj.label} 原版威力`);
    };
  }

  function renderNativeFxGallery() {
    const gal = $("nativeFxGallery");
    if (!gal || !isVanillaMod()) return;
    gal.innerHTML = "";
    const metas = state.vanillaInfo?.native_fx_metas || [];
    preloadNativeFxImages();
    const itemKey = (x) => `${x.hb_id ?? "deco"}_${x.meta_slot}`;
    for (const item of metas) {
      const k = itemKey(item);
      const tile = document.createElement("div");
      const isActive = state.activeNativeFxKey ? (k === state.activeNativeFxKey) : (item.meta_slot === state.activeNativeFxMeta);
      tile.className = "native-fx-tile" + (isActive ? " active" : "");
      tile.innerHTML = `
        <img src="/api/v1/projects/${encodeURIComponent(state.pid)}/native-fx/${item.meta_slot}.png?pal=p1&cram_line=${item.cram_line || 0}" alt="${item.label}" />
        <div class="nft-lbl" title="${item.label}">${item.label}</div>`;
      tile.onclick = () => {
        state.activeNativeFxKey = k;
        state.activeNativeFxMeta = item.meta_slot;
        renderNativeFxGallery();
        renderNativeFxInspector();
      };
      gal.appendChild(tile);
    }
    renderNativeFxInspector();
  }

  function findInterceptingSkillForNativeMove(mv) {
    if (!state.proj || !mv?.override_motion) return null;
    if ((state.proj.vanilla_skill_mode || "hybrid") === "vanilla") return null;
    const skills = state.proj.skills || {};
    const expandBtns = (m, b) => (m === "ab" ? ["AB"] : (b === "A/B/C" ? ["A", "B", "C"] : (b === "A/B" ? ["A", "B"] : [b || "B"])));
    const mvBtns = expandBtns(mv.override_motion, mv.override_button);
    for (const sl of SKILL_SLOTS) {
      if (Boolean(sl.isAir) !== Boolean(mv.is_air)) continue;
      const cfg = skills[sl.key];
      if (!cfg || cfg.enabled === false) continue;
      if (cfg.cmd_motion !== mv.override_motion) continue;
      const skBtns = expandBtns(cfg.cmd_motion, cfg.cmd_button);
      if (skBtns.some((b) => mvBtns.includes(b))) {
        return { slotKey: sl.key, slotLabel: sl.slotLbl, skill: cfg };
      }
    }
    return null;
  }

  function openNativeMoveScriptOverride(mv) {
    if (!state.proj) return;
    if ((state.proj.vanilla_skill_mode || "hybrid") === "vanilla") {
      state.proj.vanilla_skill_mode = "hybrid";
      markDirty(true);
    }
    const existing = findInterceptingSkillForNativeMove(mv);
    let targetKey = existing?.slotKey || null;
    if (!targetKey) {
      const skills = state.proj.skills || (state.proj.skills = {});
      if (mv.is_air) {
        targetKey = "air_barrage";
      } else {
        const gndSlots = SKILL_SLOTS.filter((s) => !s.isAir).map((s) => s.key);
        targetKey = gndSlots.find((k) => skills[k]?.enabled === false) || "ground_projectile";
      }
      const cfg = skills[targetKey] || (skills[targetKey] = {});
      cfg.enabled = true;
      cfg.name = `${mv.name.split(" ")[0]}·脚本魔改`;
      cfg.behavior = "custom_script";
      cfg.cmd_motion = mv.override_motion || "236";
      cfg.cmd_button = mv.override_button || "A/B/C";
      cfg.anim_id = mv.primary_anim_id || 160;
      cfg.sp_cost = mv.variants?.[0]?.sp_cost ?? 16;
      cfg.require_low_hp = Boolean(mv.is_super);
      cfg.input = formatSkillInputLocal(targetKey, cfg.cmd_motion, cfg.cmd_button, cfg.require_low_hp);
      if (!cfg.script || !Array.isArray(cfg.script.rules) || !cfg.script.rules.length) {
        const defaultPreset = (state.meta?.skill_forge_presets || []).find((p) => p.id === "triple_red_sphere")
          || (state.meta?.skill_forge_presets || [])[0];
        cfg.script = {
          version: 1,
          preset: defaultPreset?.id || "triple_red_sphere",
          desc: `接管原版「${mv.name}」(${cfg.input}) 的 Skill-Forge 68000 脚本槽`,
          rules: [],
        };
      }
      markDirty(true);
    }
    state.vanillaSkillView = "bonus";
    state.activeSkillKey = targetKey;
    state.skillSimTick = 0;
    renderVanillaSkillPanel();
    renderSkillsTab();
    toast(
      existing
        ? `🧩 已跳转到接管「${mv.name}」的脚本槽：${existing.skill.name}`
        : `🧩 已为「${mv.name}」绑定 Skill-Forge 接管槽（搓招 ${mv.override_motion} + ${mv.override_button}），可在下方套用预设或通过 Agent 编写任意 68000 机制！`
    );
  }

  function renderNativeMovesGridOnly() {
    const grid = $("nativeMovesGrid");
    if (!grid || !isVanillaMod()) return;
    grid.innerHTML = "";
    const mvs = getNativeMovesFull();
    const kindLabels = { melee: "近身必杀", projectile: "飞行道具", super: "🔥 红血超杀", utility: "位移 / 特殊" };

    for (const mv of mvs) {
      const card = document.createElement("div");
      const intercepted = findInterceptingSkillForNativeMove(mv);
      card.className = "native-move-card" + (mv.is_super ? " super" : "") + (mv.id === state.activeNativeMoveId ? " active" : "");

      const kLbl = mv.is_air ? "空中必杀" : (kindLabels[mv.kind] || "原版必杀");
      const head = document.createElement("div");
      head.className = "nmc-head";
      head.innerHTML = `
        <div>
          <div class="nmc-title">
            <span>${mv.name}</span>
            <span class="nmc-badge ${mv.kind}">${kLbl}</span>
          </div>
          <span class="nmc-input">${mv.input}</span>
        </div>
        <div class="tb-group">
          <button class="btn btn-xxs btn-primary nmc-btn-play">▶ 演武</button>
          <button class="btn btn-xxs btn-secondary nmc-btn-anim" title="跳转到「动画与判定」精修本招动作帧数与判定框">🎬 帧/判定</button>
          ${mv.override_motion ? `<button class="btn btn-xxs ${intercepted ? "btn-accent" : "btn-secondary"} nmc-btn-script" title="用 Skill-Forge 68000 脚本接管并魔改本原版招式的机制（零破坏原版其他招式）">${intercepted ? "🧩 查看脚本" : "🧩 脚本改机制"}</button>` : ""}
          <button class="btn btn-xxs btn-ghost nmc-btn-reset" title="还原该招式为官方原版参数">↺</button>
        </div>`;
      head.querySelector(".nmc-btn-play").onclick = () => selectNativeMoveForStage(mv.id, 0);
      const btnScript = head.querySelector(".nmc-btn-script");
      if (btnScript) btnScript.onclick = () => openNativeMoveScriptOverride(mv);
      head.querySelector(".nmc-btn-anim").onclick = async () => {
        const targetAid = String(mv.primary_anim_id || 160);
        document.querySelector('.dock-btn[data-tab="anim"]')?.click();
        if ($("chkShowAllAnims") && !$("chkShowAllAnims").checked) {
          $("chkShowAllAnims").checked = true;
          renderAnimList();
        }
        await selectAnim(targetAid);
        toast(`已定位到原版招式「${mv.name}」动作 #${targetAid}`);
      };
      head.querySelector(".nmc-btn-reset").onclick = () => {
        const ov = ensureNativeMoveOverridesObj();
        delete ov.moves[mv.id];
        mv.hp_threshold = mv.default_hp_threshold;
        for (const v of mv.variants) {
          v.sp_cost = v.default_sp;
          v.vx = v.default_vx;
          v.vy = v.default_vy;
        }
        for (const h of (mv.fx_hitboxes || [])) {
          delete ov.fx_hitboxes[String(h.hb_id)];
          h.damage = h.default_damage;
          h.chip = h.default_chip;
        }
        markDirty(true);
        renderNativeSkillSection();
        toast(`已将「${mv.name}」还原为原版官方数值`);
      };
      card.appendChild(head);

      if (intercepted) {
        const isSf = intercepted.skill.behavior === "custom_script";
        const ovBar = document.createElement("div");
        ovBar.className = "nmc-super-bar";
        ovBar.style.borderColor = isSf ? "rgba(56,189,248,0.55)" : "rgba(250,204,21,0.45)";
        ovBar.style.background = isSf ? "rgba(14,165,233,0.14)" : "rgba(234,179,8,0.12)";
        ovBar.innerHTML = `
          <div style="font-size:11.5px; color:#e0f2fe; line-height:1.4">
            <strong>${isSf ? "🧩 已由 Skill-Forge 68000 脚本接管" : "⚡ 已由自定义槽接管"}：</strong>
            「<strong>${intercepted.skill.name || intercepted.slotKey}</strong>」
            <code>${intercepted.skill.input || ""}</code>
            <span class="muted-label">（Hybrid 优先拦截此搓招，其余原版招式完整保留）</span>
          </div>
          <button class="btn btn-xxs btn-accent nmc-ov-jump">编辑脚本槽 →</button>`;
        ovBar.querySelector(".nmc-ov-jump").onclick = () => openNativeMoveScriptOverride(mv);
        card.appendChild(ovBar);
      }

      if (mv.desc) {
        const dEl = document.createElement("div");
        dEl.className = "nmc-desc";
        dEl.textContent = mv.desc;
        card.appendChild(dEl);
      }
      if (mv.mechanism_note) {
        const mEl = document.createElement("div");
        mEl.className = "nmc-desc";
        mEl.style.color = "#7dd3fc";
        mEl.style.fontSize = "11px";
        mEl.style.marginTop = "2px";
        mEl.textContent = `⚙ ${mv.mechanism_note}`;
        card.appendChild(mEl);
      }

      // Red-HP Super threshold control
      if (mv.is_super && mv.default_hp_threshold != null) {
        const sb = document.createElement("div");
        sb.className = "nmc-super-bar";
        const unlocked = Number(mv.hp_threshold) >= 223;
        sb.innerHTML = `
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap">
            <span>🩸 血量门槛 HP ≤</span>
            <input type="number" min="1" max="223" value="${mv.hp_threshold}" class="input-xs nmc-hp-inp" style="width:62px" />
            <span class="muted-label">/ 223 (原版 ${mv.default_hp_threshold})</span>
          </div>
          <button class="btn btn-xxs ${unlocked ? "btn-secondary" : "btn-accent"} nmc-hp-toggle">
            ${unlocked ? "恢复原版红血 (111)" : "🔓 满血随时放 (223)"}
          </button>`;
        const setHp = (val) => {
          const clamped = Math.max(1, Math.min(223, val));
          mv.hp_threshold = clamped;
          const ov = ensureNativeMoveOverridesObj();
          ov.moves[mv.id] = ov.moves[mv.id] || {};
          ov.moves[mv.id].hp_threshold = clamped;
          markDirty(true);
        };
        sb.querySelector(".nmc-hp-inp").oninput = (e) => {
          const val = parseInt(e.target.value, 10);
          if (!Number.isNaN(val)) setHp(val);
        };
        sb.querySelector(".nmc-hp-toggle").onclick = () => {
          setHp(unlocked ? mv.default_hp_threshold : 223);
          renderNativeMovesGridOnly();
          toast(unlocked ? "已恢复原版 50% 红血限制" : "已解除红血限制！满血即可发动超必杀！");
        };
        card.appendChild(sb);
      }

      // Per-variant table (SP cost + vx + vy + real anim/melee stats)
      const vt = document.createElement("div");
      vt.className = "nmc-var-table";
      mv.variants.forEach((v, vIdx) => {
        const vr = document.createElement("div");
        vr.className = "nmc-var-row";
        const meleeStr = v.melee_hits > 0
          ? `近身 ${v.melee_hits}段 · 总伤 <strong>${v.melee_total_dmg}</strong>`
          : (mv.fx_hitboxes?.length ? "飞行道具" : "特殊动作");
        const sharedTag = v.shared_entry ? ` <span class="mono-badge" title="编译时自动生成独立角色隔离桩，修改不会影响其他角色">🛡️隔离</span>` : "";
        vr.innerHTML = `
          <div class="nmc-var-top">
            <span><strong>${v.label}</strong> · 动作 <code>#${v.anim_id}</code> (${v.total_frames}f) · ${meleeStr}${sharedTag}</span>
            <button class="btn btn-xxs btn-ghost nmc-v-play" title="在演武舞台预览此形态">▶</button>
          </div>
          <div class="nmc-var-inputs"></div>`;
        vr.querySelector(".nmc-v-play").onclick = () => selectNativeMoveForStage(mv.id, vIdx);

        const inpRow = vr.querySelector(".nmc-var-inputs");
        const ensureVarOv = () => {
          const ov = ensureNativeMoveOverridesObj();
          ov.moves[mv.id] = ov.moves[mv.id] || {};
          ov.moves[mv.id].variants = ov.moves[mv.id].variants || {};
          ov.moves[mv.id].variants[v.key] = ov.moves[mv.id].variants[v.key] || {};
          return ov.moves[mv.id].variants[v.key];
        };

        if (v.default_sp != null) {
          const spLbl = document.createElement("label");
          spLbl.className = "mini-field";
          spLbl.innerHTML = `<span>SP耗蓝 (原${v.default_sp})</span><input type="number" min="0" max="223" value="${v.sp_cost}" class="input-xs" />`;
          spLbl.querySelector("input").oninput = (e) => {
            const val = Math.max(0, Math.min(223, parseInt(e.target.value, 10) || 0));
            v.sp_cost = val;
            ensureVarOv().sp_cost = val;
            markDirty(true);
          };
          inpRow.appendChild(spLbl);
        }
        if (v.vx_addr != null && v.default_vx != null) {
          const vxLbl = document.createElement("label");
          vxLbl.className = "mini-field";
          vxLbl.innerHTML = `<span>突进vx (原${v.default_vx})</span><input type="number" step="0.25" min="-12" max="12" value="${v.vx}" class="input-xs" />`;
          vxLbl.querySelector("input").oninput = (e) => {
            const val = parseFloat(e.target.value);
            if (Number.isNaN(val)) return;
            v.vx = val;
            ensureVarOv().vx = val;
            markDirty(true);
          };
          inpRow.appendChild(vxLbl);
        }
        if (v.vy_addr != null && v.default_vy != null) {
          const vyLbl = document.createElement("label");
          vyLbl.className = "mini-field";
          vyLbl.innerHTML = `<span>升空vy (原${v.default_vy})</span><input type="number" step="0.25" min="-12" max="12" value="${v.vy}" class="input-xs" />`;
          vyLbl.querySelector("input").oninput = (e) => {
            const val = parseFloat(e.target.value);
            if (Number.isNaN(val)) return;
            v.vy = val;
            ensureVarOv().vy = val;
            markDirty(true);
          };
          inpRow.appendChild(vyLbl);
        }
        vt.appendChild(vr);
      });
      card.appendChild(vt);

      // Quick Melee Damage Multiplier (for moves with melee hitboxes)
      const hasMelee = mv.variants.some((v) => v.melee_hits > 0);
      if (hasMelee) {
        const sr = document.createElement("div");
        sr.className = "nmc-scale-row";
        sr.innerHTML = `
          <span>⚔️ 快捷缩放近身伤害：</span>
          <div class="tb-group">
            <button class="btn btn-xxs btn-ghost" data-f="0.7">0.7x</button>
            <button class="btn btn-xxs btn-ghost" data-f="1.0">1.0x 原版</button>
            <button class="btn btn-xxs btn-secondary" data-f="1.5">1.5x 强化</button>
            <button class="btn btn-xxs btn-primary" data-f="2.0">2.0x 爆发</button>
          </div>`;
        sr.querySelectorAll("button").forEach((btn) => {
          btn.onclick = async () => {
            const f = parseFloat(btn.dataset.f);
            try {
              const res = await fetch(`/api/v1/projects/${encodeURIComponent(state.pid)}/native-moves`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ scale_melee: { move_id: mv.id, factor: f } }),
              }).then((r) => r.json());
              if (!res.ok) throw new Error(res.error || "调整失败");
              if (res.hitboxes) state.proj.hitboxes = res.hitboxes;
              if (res.native_moves_full && state.vanillaInfo) state.vanillaInfo.native_moves_full = res.native_moves_full;
              renderNativeMovesGridOnly();
              toast(`已将「${mv.name}」近身攻击伤害调整为原版 ${f}x！`);
            } catch (err) {
              toast("伤害调整失败: " + err.message, "err");
            }
          };
        });
        card.appendChild(sr);
      }

      // Quick Projectile FX Damage Multiplier (for projectile moves with ROM FX HBs)
      if (mv.fx_hitboxes?.length) {
        const dmgs = mv.fx_hitboxes.map((x) => x.damage);
        const minD = Math.min(...dmgs), maxD = Math.max(...dmgs);
        const fr = document.createElement("div");
        fr.className = "nmc-scale-row";
        fr.innerHTML = `
          <span>💥 投射物伤害：<strong>${minD === maxD ? minD : `${minD}~${maxD}`}</strong> (${mv.fx_hitboxes.length}档)</span>
          <div class="tb-group">
            <button class="btn btn-xxs btn-ghost" data-f="1.0">原版</button>
            <button class="btn btn-xxs btn-secondary" data-f="1.5">1.5x</button>
            <button class="btn btn-xxs btn-primary" data-f="2.0">2.0x</button>
          </div>`;
        fr.querySelectorAll("button").forEach((btn) => {
          btn.onclick = () => {
            const f = parseFloat(btn.dataset.f);
            const ov = ensureNativeMoveOverridesObj();
            for (const h of mv.fx_hitboxes) {
              if (f === 1.0) {
                delete ov.fx_hitboxes[String(h.hb_id)];
                h.damage = h.default_damage;
                h.chip = h.default_chip;
              } else {
                h.damage = Math.max(1, Math.min(223, Math.round(h.default_damage * f)));
                h.chip = Math.max(0, Math.min(127, Math.round(h.default_chip * f)));
                ov.fx_hitboxes[String(h.hb_id)] = { damage: h.damage, chip: h.chip };
              }
            }
            markDirty(true);
            renderNativeFxInspector();
            renderNativeMovesGridOnly();
            toast(`已将「${mv.name}」全部投射物伤害调整为原版 ${f}x`);
          };
        });
        card.appendChild(fr);
      }

      grid.appendChild(card);
    }
  }

  function renderNativeSkillSection() {
    if (!isVanillaMod() || !state.proj) return;
    const mvs = getNativeMovesFull();
    const nm = state.vanillaInfo?.name_zh || state.proj.vanilla_name_zh || "";
    if ($("nativeStageTitle")) {
      $("nativeStageTitle").textContent = `🎬 60fps「${nm}」原版必杀实时演武舞台（直读本机官方 ROM）`;
    }
    const pills = $("nativeStagePills");
    if (pills) {
      pills.innerHTML = "";
      for (const mv of mvs) {
        const p = document.createElement("button");
        p.className = "stage-pill" + (mv.id === state.activeNativeMoveId ? " active" : "");
        p.textContent = `${mv.is_super ? "🔥 " : ""}${mv.name}`;
        p.onclick = () => selectNativeMoveForStage(mv.id, 0);
        pills.appendChild(p);
      }
    }
    ensureNativeMoveFrames(state.activeNativeMoveId);
    renderNativeFxGallery();
    renderNativeMovesGridOnly();
  }

  function renderVanillaSkillPanel() {
    const panel = $("vanillaSkillPanel");
    const nativeSec = $("nativeSkillSection");
    const modSec = $("modularSkillSection");
    const bonusBanner = $("bonusSectionBanner");
    if (!panel) return;
    if (!isVanillaMod() || !state.proj) {
      panel.classList.add("hidden");
      if (nativeSec) nativeSec.classList.add("hidden");
      if (modSec) modSec.classList.remove("hidden");
      if (bonusBanner) bonusBanner.classList.add("hidden");
      if ($("skillsTabTitle")) $("skillsTabTitle").textContent = "⚡ 技能与特效设计工坊（9 大模块化技能原型 · 8 槽自定义特效 · 24 种搓招）";
      if ($("skillsTabSubtitle")) $("skillsTabSubtitle").textContent = "点击下方任意技能卡即可在演武舞台 60fps 实时预览「人物出招动作 + 真实 16 色特效 + 弹道/判定」；可自由切换技能原型、自定义搓招/灵力/伤害/受击/绑定动作，并在右侧手绘或导入 PNG 替换技能特效贴图。";
      return;
    }
    panel.classList.remove("hidden");
    const vi = state.vanillaInfo || {};
    const smode = state.proj.vanilla_skill_mode || "hybrid";
    const nm = vi.name_zh || state.proj.vanilla_name_zh || `Slot ${state.proj.vanilla_slot}`;
    $("vspTitle").textContent = `⚔️ 原版「${nm}」(Slot ${state.proj.vanilla_slot}) 技能与物理改造中心`;
    $("vspSubtitle").textContent = "🔒 零原版素材落盘 · 原版招式/特效/外观运行时直读本机官方 ROM";
    if ($("skillsTabTitle")) $("skillsTabTitle").textContent = `⚡ 原版「${nm}」必杀技与物理改造工坊`;
    if ($("skillsTabSubtitle")) $("skillsTabSubtitle").textContent = `直接修改「${nm}」在官方 ROM 中的真实必杀技参数（SP 耗蓝、红血超杀门槛、突进/升空速度、伤害与判定框）；在 Hybrid 模式下还可切换到右侧标签额外叠加自创新招式。`;

    const modeSel = $("selVanillaSkillMode");
    const modes = state.meta?.vanilla_skill_modes || [
      { id: "hybrid", label: "⚔️ 原版技能 + 叠加新必杀 (Hybrid · 推荐)" },
      { id: "vanilla", label: "⚖️ 仅改数值 / 帧数 / 判定 / 物理 (Vanilla)" },
      { id: "replace", label: "🔥 全量替换为 7 槽自定义必杀 (Replace)" },
    ];
    modeSel.innerHTML = "";
    for (const m of modes) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label;
      modeSel.appendChild(opt);
    }
    modeSel.value = smode;

    // View switcher visibility & active tab enforcement
    const btnNat = $("btnViewNativeMoves");
    const btnBon = $("btnViewBonusSkills");
    if (smode === "vanilla") {
      state.vanillaSkillView = "native";
      if (btnBon) btnBon.classList.add("hidden");
    } else {
      if (btnBon) {
        btnBon.classList.remove("hidden");
        btnBon.textContent = smode === "replace"
          ? "🔥 7 槽全量自定义必杀 & Skill-Forge 脚本（Replace 主编辑区）"
          : "🧩 拓展必杀 & Skill-Forge 脚本魔改槽（可新增或接管原版招式）";
      }
    }
    const showNative = state.vanillaSkillView === "native";
    if (btnNat) {
      btnNat.classList.toggle("active", showNative);
      btnNat.textContent = `📜「${nm}」原版固有必杀技（${getNativeMovesFull().length} 招 · 直读官方 ROM）`;
    }
    if (btnBon) btnBon.classList.toggle("active", !showNative);
    if (nativeSec) nativeSec.classList.toggle("hidden", !showNative);
    if (modSec) modSec.classList.toggle("hidden", showNative);
    if (bonusBanner) bonusBanner.classList.toggle("hidden", showNative);

    // Compact summary pills (shown only in bonus view so native view has zero duplication)
    const mvRow = $("vspNativeMovesRow");
    const nativeMoves = vi.native_moves || [];
    if (mvRow) {
      mvRow.classList.toggle("hidden", showNative);
      if (nativeMoves.length) {
        const statusTag = smode === "replace"
          ? '<span class="muted-label">原版必杀（Replace 模式下已被下方 7 槽接管）：</span>'
          : '<span class="muted-label">✅ 原版固有必杀（当前完整保留）：</span>';
        mvRow.innerHTML = statusTag + nativeMoves.map((mv) =>
          `<span class="native-move-pill${smode === "replace" ? " replaced" : ""}"><strong>${mv.name}</strong> <code>${mv.input}</code></span>`
        ).join("");
      } else {
        mvRow.innerHTML = "";
      }
    }

    const phys = state.proj.physics || (state.proj.physics = { ...(vi.default_physics || {}) });
    if ($("inpPhysWalk")) $("inpPhysWalk").value = Number(phys.walk_speed ?? 1.5).toFixed(4);
    if ($("inpPhysJump")) $("inpPhysJump").value = Number(phys.jump_velocity ?? 5.5).toFixed(4);
    if ($("inpPhysGrav")) $("inpPhysGrav").value = Number(phys.gravity ?? 0.21).toFixed(4);
    if ($("inpPhysAir")) $("inpPhysAir").value = Number(phys.air_speed ?? 1.75).toFixed(4);
    if ($("inpPhysDash")) $("inpPhysDash").value = Number(phys.dash_impulse ?? 0.875).toFixed(4);
    if ($("inpPhysDizzy")) $("inpPhysDizzy").value = phys.dizzy_threshold ?? state.proj.profile?.dizzy_threshold ?? 48;
    if ($("inpPhysWeight")) $("inpPhysWeight").value = phys.weight ?? 6;

    if (showNative) {
      renderNativeSkillSection();
    }
  }

  function renderSkillsTab() {
    const grid = $("skillsGrid");
    const pills = $("skillStagePills");
    if (!grid || !state.proj) return;
    grid.innerHTML = "";
    if (pills) pills.innerHTML = "";

    const skills = state.proj.skills || (state.proj.skills = {});
    const motions = getCmdMotions();
    const buttons = getCmdButtons();
    const behaviors = getSkillBehs();
    const animChoices = getSkillAnims();
    const hitEffects = getHitEffects();
    const boxScales = getBoxScales();
    const fxSpecs = getFxSpecs();
    const voiceSlots = state.meta?.voice_slots || [];

    for (const sl of SKILL_SLOTS) {
      const cfg = skills[sl.key] || (skills[sl.key] = { enabled: true });
      const def = SKILL_DEFAULT_CMDS[sl.key];
      if (!cfg.cmd_motion) cfg.cmd_motion = def.cmd_motion;
      if (!cfg.cmd_button) cfg.cmd_button = def.cmd_button;
      if (!cfg.behavior) cfg.behavior = def.behavior;
      if (cfg.anim_id == null) cfg.anim_id = def.anim_id;
      if (!cfg.fx_sprite) cfg.fx_sprite = def.fx_sprite;
      if (cfg.sp_cost == null) cfg.sp_cost = def.sp_cost;
      if (cfg.damage == null) cfg.damage = def.damage;
      if (!cfg.hit_effect) cfg.hit_effect = def.hit_effect;
      if (!cfg.box_scale) cfg.box_scale = "normal";
      if (cfg.voice_slot == null) cfg.voice_slot = 2;
      cfg.input = formatSkillInputLocal(sl.key, cfg.cmd_motion, cfg.cmd_button, Boolean(cfg.require_low_hp));
    }

    // Stage 1..7 quick selector pills
    if (pills) {
      for (const sl of SKILL_SLOTS) {
        const cfg = skills[sl.key];
        const p = document.createElement("button");
        p.className = "stage-pill" + (state.activeSkillKey === sl.key ? " active" : "") + (cfg.enabled === false ? " disabled-pill" : "");
        p.textContent = `${sl.slotLbl.replace("技能 ", "")} ${cfg.name || sl.key}`;
        p.onclick = () => selectSkillForStage(sl.key);
        pills.appendChild(p);
      }
    }

    const conflicts = computeLocalSkillConflicts(skills);
    const severeConflicts = conflicts.filter((c) => c.severity === "warning");
    const banner = $("skillsConflictBanner");
    if (banner) {
      if (severeConflicts.length) {
        banner.classList.remove("hidden");
        banner.innerHTML = `<strong>⚠️ 检测到 ${severeConflicts.length} 处地面必杀技搓招冲突：</strong><br/>` +
          severeConflicts.map((c) => `• ${c.message}`).join("<br/>");
      } else {
        banner.classList.add("hidden");
        banner.innerHTML = "";
      }
    }
    renderSkillLintBanner();

    for (const sl of SKILL_SLOTS) {
      const cfg = skills[sl.key];
      const myConflicts = conflicts.filter((c) => c.skill_a === sl.key || c.skill_b === sl.key);
      const hasSevere = myConflicts.some((c) => c.severity === "warning");
      const isSel = state.activeSkillKey === sl.key;

      const card = document.createElement("div");
      card.className = "skill-card" + (isSel ? " selected" : "") + (cfg.enabled === false ? " disabled" : "") + (hasSevere ? " has-conflict" : "");
      card.onclick = (ev) => {
        if (ev.target.closest("input, select, button, label")) return;
        selectSkillForStage(sl.key);
      };

      // 1. Header: Editable Name + Input Badge + Preview + Enable
      const head = document.createElement("div");
      head.className = "skill-head";
      head.innerHTML = `
        <div class="skill-head-left">
          <div><span class="skill-slot-tag">${sl.slotLbl}</span><input type="text" class="skill-name-inp" value="${(cfg.name || "").replace(/"/g, "&quot;")}" title="点击修改招式名称" /></div>
          <div class="skill-input">${cfg.input}</div>
        </div>
        <div class="tb-group">
          <button class="btn btn-xs ${isSel ? "btn-primary" : "btn-ghost"} btn-skill-prev" title="在演武舞台预览本招">▶ 预览</button>
          <label class="chk-inline"><input type="checkbox" class="chk-skill-en" ${cfg.enabled !== false ? "checked" : ""} /> 启用</label>
        </div>
      `;
      head.querySelector(".skill-name-inp").oninput = (e) => {
        cfg.name = e.target.value;
        markDirty(true);
      };
      head.querySelector(".btn-skill-prev").onclick = (e) => {
        e.stopPropagation();
        selectSkillForStage(sl.key);
      };
      head.querySelector(".chk-skill-en").onchange = (e) => {
        cfg.enabled = e.target.checked;
        markDirty(true);
        renderSkillsTab();
      };
      card.appendChild(head);

      // 2. Archetype Selector (9 Modular Behaviors!)
      const behBar = document.createElement("div");
      behBar.className = "skill-beh-bar";
      behBar.innerHTML = `<span>🧩 技能原型</span>`;
      const behSel = document.createElement("select");
      behSel.className = "input-xs skill-behavior-sel";
      for (const b of behaviors) {
        if (sl.isAir && !b.allow_air) continue;
        if (!sl.isAir && !b.allow_ground) continue;
        const opt = document.createElement("option");
        opt.value = b.id;
        opt.textContent = b.label;
        behSel.appendChild(opt);
      }
      behSel.value = cfg.behavior;
      behSel.onchange = () => {
        cfg.behavior = behSel.value;
        markDirty(true);
        state.activeSkillKey = sl.key;
        state.skillSimTick = 0;
        renderSkillsTab();
      };
      behBar.appendChild(behSel);
      card.appendChild(behBar);

      // 3. Custom Command Input Bar (Motion + Attack Button)
      const curMotMeta = motions.find((m) => m.id === cfg.cmd_motion) || motions[0];
      const cmdBar = document.createElement("div");
      cmdBar.className = "skill-cmd-bar";

      const motWrap = document.createElement("label");
      motWrap.className = "skill-cmd-field";
      motWrap.innerHTML = `<span>🎮 方向搓招${sl.isAir ? " (空中)" : ""}</span>`;
      const motSel = document.createElement("select");
      motSel.className = "input-xs skill-cmd-motion";
      for (const m of motions) {
        if (sl.isAir && !m.allow_air) continue;
        if (!sl.isAir && m.allow_ground === false) continue;
        const opt = document.createElement("option");
        opt.value = m.id; opt.textContent = m.label;
        motSel.appendChild(opt);
      }
      motSel.value = cfg.cmd_motion;
      motSel.onchange = () => {
        cfg.cmd_motion = motSel.value;
        const mNew = motions.find((m) => m.id === cfg.cmd_motion);
        if (mNew && mNew.kind === "ab") cfg.cmd_button = "A/B";
        else if (mNew && mNew.kind === "mash" && cfg.cmd_button === "C") cfg.cmd_button = "B";
        cfg.input = formatSkillInputLocal(sl.key, cfg.cmd_motion, cfg.cmd_button, Boolean(cfg.require_low_hp));
        markDirty(true);
        renderSkillsTab();
      };
      motWrap.appendChild(motSel);
      cmdBar.appendChild(motWrap);

      const btnWrap = document.createElement("label");
      btnWrap.className = "skill-cmd-field";
      btnWrap.innerHTML = `<span>🔘 触发按键</span>`;
      const btnSel = document.createElement("select");
      btnSel.className = "input-xs skill-cmd-btn";
      if (curMotMeta && !curMotMeta.needs_button) {
        const opt = document.createElement("option");
        opt.value = "A/B"; opt.textContent = "A+B 同时按";
        btnSel.appendChild(opt);
        btnSel.disabled = true;
      } else {
        for (const b of buttons) {
          if (curMotMeta && curMotMeta.kind === "mash" && b.id === "C") continue;
          const opt = document.createElement("option");
          opt.value = b.id; opt.textContent = b.label;
          btnSel.appendChild(opt);
        }
        btnSel.value = cfg.cmd_button;
      }
      btnSel.onchange = () => {
        cfg.cmd_button = btnSel.value;
        cfg.input = formatSkillInputLocal(sl.key, cfg.cmd_motion, cfg.cmd_button, Boolean(cfg.require_low_hp));
        markDirty(true);
        renderSkillsTab();
      };
      btnWrap.appendChild(btnSel);
      cmdBar.appendChild(btnWrap);
      card.appendChild(cmdBar);

      for (const c of myConflicts) {
        const note = document.createElement("div");
        note.className = "skill-conflict-note" + (c.severity === "info" ? " info" : "");
        note.textContent = (c.severity === "info" ? "ℹ️ " : "⚠️ ") + c.message;
        card.appendChild(note);
      }

      // 4. Core Combat & Visual Bindings (SP / Damage / Hit Effect / Box Scale / Anim / FX / Voice)
      const coreGrid = document.createElement("div");
      coreGrid.className = "skill-core-grid";

      const addCoreNum = (lbl, key, min, max, step = 1) => {
        const el = document.createElement("label");
        el.className = "skill-core-field";
        el.innerHTML = `<span>${lbl}</span>`;
        const inp = document.createElement("input");
        inp.type = "number"; inp.className = "input-xs";
        inp.min = min; inp.max = max; inp.step = step;
        inp.value = cfg[key] ?? 0;
        inp.oninput = () => {
          cfg[key] = parseInt(inp.value, 10) || 0;
          if (key === "damage") {
            if (sl.key === "rush_combo") cfg.wave_damage = cfg[key];
            if (sl.key === "air_barrage") cfg.bolt_damage = cfg[key];
            if (sl.key === "sky_strike") cfg.pillar_damage = cfg[key];
            if (sl.key === "fusion_heal") cfg.burst_damage = cfg[key];
          }
          markDirty(true);
        };
        el.appendChild(inp);
        coreGrid.appendChild(el);
      };

      const addCoreSel = (lbl, key, items, valKey, txtKey, wide = false, extraBtn = null) => {
        const el = document.createElement("label");
        el.className = "skill-core-field" + (wide ? " skill-core-wide" : "");
        el.innerHTML = `<span>${lbl}</span>`;
        const sel = document.createElement("select");
        sel.className = "input-xs";
        for (const it of items) {
          const o = document.createElement("option");
          o.value = String(it[valKey]); o.textContent = it[txtKey];
          sel.appendChild(o);
        }
        sel.value = String(cfg[key]);
        sel.onchange = () => {
          cfg[key] = (typeof cfg[key] === "number" || key === "anim_id" || key === "voice_slot")
            ? (parseInt(sel.value, 10) || 0)
            : sel.value;
          markDirty(true);
          if (key === "anim_id") ensureSkillAnimFrames(sl.key);
          if (key === "fx_sprite") ensureFxPixels(cfg.fx_sprite);
          state.activeSkillKey = sl.key;
          state.skillSimTick = 0;
        };
        el.appendChild(sel);
        if (extraBtn) el.appendChild(extraBtn);
        coreGrid.appendChild(el);
      };

      addCoreNum("灵力消耗 SP", "sp_cost", 0, 200, 2);
      addCoreNum("技能伤害", "damage", 0, 80, 1);
      addCoreSel("受击效果", "hit_effect", hitEffects, "id", "label");
      addCoreSel("判定框尺寸", "box_scale", boxScales, "id", "label");
      addCoreSel("绑定出招动作", "anim_id", animChoices, "id", "label", true);

      const editFxBtn = document.createElement("button");
      editFxBtn.type = "button";
      editFxBtn.className = "btn btn-xs btn-ghost";
      editFxBtn.textContent = "🎨 编辑";
      editFxBtn.title = "在右上角特效工坊中手绘/替换此特效";
      editFxBtn.onclick = async (e) => {
        e.preventDefault(); e.stopPropagation();
        state.activeFxKey = cfg.fx_sprite;
        await ensureFxPixels(cfg.fx_sprite);
        renderFxWorkshop();
        $("fxEditorCanvas")?.scrollIntoView({ behavior: "smooth", block: "center" });
      };
      addCoreSel("绑定技能特效", "fx_sprite", fxSpecs, "key", "name", true, editFxBtn);

      if (voiceSlots.length) {
        const vOpts = voiceSlots.map((v) => ({ id: v.slot, label: `#${v.slot} ${v.name.split("(")[0].trim()}` }));
        addCoreSel("喊招语音", "voice_slot", vOpts, "id", "label", !sl.isAir ? false : true);
      }
      if (!sl.isAir) {
        const lowRow = document.createElement("label");
        lowRow.className = "skill-core-field";
        lowRow.innerHTML = `<span>仅残血可用</span>`;
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = Boolean(cfg.require_low_hp);
        chk.onchange = () => {
          cfg.require_low_hp = chk.checked;
          cfg.input = formatSkillInputLocal(sl.key, cfg.cmd_motion, cfg.cmd_button, cfg.require_low_hp);
          markDirty(true);
          renderSkillsTab();
        };
        lowRow.appendChild(chk);
        coreGrid.appendChild(lowRow);
      }
      card.appendChild(coreGrid);

      // 5. Dynamic Archetype-Specific Parameters (or Skill-Forge v1.8 custom_script panel!)
      if (cfg.behavior === "custom_script") {
        const sfBox = document.createElement("div");
        sfBox.className = "nmc-super-bar";
        sfBox.style.flexDirection = "column";
        sfBox.style.alignItems = "stretch";
        sfBox.style.gap = "6px";
        const sc = cfg.script || { version: 1, preset: "spirit_mirror_reflect", rules: [] };
        const nRules = Array.isArray(sc.rules) ? sc.rules.length : 0;
        const presets = state.meta?.skill_forge_presets || [];
        sfBox.innerHTML = `
          <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap">
            <strong>🧩 Skill-Forge 68000 原语脚本 <span class="mono-badge">${nRules} 条规则</span></strong>
            <select class="input-xs sf-preset-sel" style="max-width:210px" title="一键套用内置硬核机制预设，或由 AI Agent 通过 Skill-Forge API 编排自定义原语">
              <option value="">-- 套用硬核机制预设 --</option>
              ${presets.map((p) => `<option value="${p.id}" ${sc.preset === p.id ? "selected" : ""}>${p.name}</option>`).join("")}
            </select>
          </div>
          <div class="muted-text" style="font-size:11px; line-height:1.45">${sc.desc || "由 Skill-Forge API / yyh-skill-forge Agent Skill 编排的 68000 自定义状态机脚本（纯 JSON，零版权素材，随 .yyhchar 打包）。"}</div>`;
        const pSel = sfBox.querySelector(".sf-preset-sel");
        if (pSel) {
          pSel.onchange = async () => {
            const pidVal = pSel.value;
            if (!pidVal || !state.pid) return;
            try {
              const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/skills/${encodeURIComponent(sl.key)}/script`, {
                preset: pidVal,
                apply_preset_defaults: true,
              });
              state.proj.skills[sl.key] = res.skill;
              markDirty(false);
              renderSkillsTab();
              toast(`🧩 已挂载 Skill-Forge 预设「${res.skill.name}」！`);
            } catch (err) {
              toast("挂载预设失败: " + err.message, "err");
            }
          };
        }
        card.appendChild(sfBox);
      }
      const behFields = BEHAVIOR_FIELDS[cfg.behavior] || [];
      for (const f of behFields) {
        const row = document.createElement("div");
        row.className = "param-row";
        const lbl = document.createElement("span");
        lbl.textContent = f.lbl;
        row.appendChild(lbl);

        if (f.type === "bool") {
          const inp = document.createElement("input");
          inp.type = "checkbox";
          inp.checked = Boolean(cfg[f.k]);
          inp.onchange = () => {
            cfg[f.k] = inp.checked;
            markDirty(true);
            state.activeSkillKey = sl.key;
            state.skillSimTick = 0;
          };
          row.appendChild(inp);
        } else {
          const inp = document.createElement("input");
          inp.type = "number";
          inp.className = "input-xs";
          inp.min = f.min; inp.max = f.max; inp.step = f.step;
          inp.value = cfg[f.k] ?? 0;
          inp.oninput = () => {
            cfg[f.k] = f.step < 1 ? (parseFloat(inp.value) || 0) : (parseInt(inp.value, 10) || 0);
            markDirty(true);
            state.activeSkillKey = sl.key;
          };
          row.appendChild(inp);
        }
        card.appendChild(row);
      }
      grid.appendChild(card);
    }

    ensureSkillAnimFrames(state.activeSkillKey);
    drawSkillStage();
  }

  // ===========================================================================
  // TAB 5: VOICE & SFX STUDIO (MEGA DRIVE Z80 4-BIT DPCM BANK)
  // ===========================================================================
  function stopVoicePlayback() {
    state.voicePlayAllCancel = true;
    if (state.voiceAudio) {
      try { state.voiceAudio.pause(); } catch {}
      state.voiceAudio = null;
    }
    state.playingVoiceSlot = -1;
    document.querySelectorAll(".voice-card.playing").forEach((c) => c.classList.remove("playing"));
  }

  function applyVoiceReport(rep) {
    state.voiceReport = rep;
    if (!rep) return;
    const filled = (rep.slots || []).filter((s) => s.has_audio).length;
    state.voiceSummary = {
      slots_filled: filled,
      total_slots: (rep.slots || []).length || 8,
      bank_bytes: rep.total_bytes || 0,
      max_bytes: rep.max_bytes || 32768,
    };
    if (state.proj) {
      state.proj.profile.has_voice_bank = Boolean(rep.has_bank);
      state.proj.voices = (rep.slots || []).map((s) => ({
        slot: s.slot,
        key: s.key,
        label: s.label,
        trim_start_ms: s.trim_start_ms,
        trim_end_ms: s.trim_end_ms,
        gain_db: s.gain_db,
        pitch_semitones: s.pitch_semitones,
        pre_emphasis: s.pre_emphasis,
        auto_trim_silence: s.auto_trim_silence,
      }));
    }
    renderVoicesTab();
    renderProfileTab();
  }

  async function loadVoicesReport() {
    if (!state.pid) return;
    try {
      const rep = await apiGet(`/api/projects/${encodeURIComponent(state.pid)}/voices`);
      applyVoiceReport(rep);
    } catch (e) {
      console.warn("Voice load failed:", e);
    }
  }

  function playVoiceSlot(slot, mode = "dpcm") {
    return new Promise((resolve) => {
      if (!state.pid) return resolve();
      if (state.voiceAudio) {
        try { state.voiceAudio.pause(); } catch {}
        state.voiceAudio = null;
      }
      document.querySelectorAll(".voice-card.playing").forEach((c) => c.classList.remove("playing"));
      state.playingVoiceSlot = slot;
      const card = document.querySelector(`.voice-card[data-slot="${slot}"]`);
      if (card) card.classList.add("playing");

      const url = `/api/projects/${encodeURIComponent(state.pid)}/voices/${slot}/audio.wav?mode=${encodeURIComponent(mode)}&_=${Date.now()}`;
      const audio = new Audio(url);
      state.voiceAudio = audio;
      const finish = () => {
        if (state.voiceAudio === audio) {
          state.voiceAudio = null;
          state.playingVoiceSlot = -1;
        }
        if (card) card.classList.remove("playing");
        resolve();
      };
      audio.onended = finish;
      audio.onerror = () => {
        toast(`槽位 #${slot} 暂无可播放音频`, "err");
        finish();
      };
      audio.play().catch(() => finish());
    });
  }

  async function playAllVoicesSequence() {
    if (!state.voiceReport || !state.voiceReport.slots) return;
    stopVoicePlayback();
    state.voicePlayAllCancel = false;
    const playable = state.voiceReport.slots.filter((s) => s.has_audio);
    if (!playable.length) return toast("当前没有任何语音素材，可点击右侧「一键合成 8 轨原创配音」！", "err");
    toast(`开始以 MD 8kHz 4-bit DPCM 实机音质连续试听 ${playable.length} 轨...`);
    for (const s of playable) {
      if (state.voicePlayAllCancel) break;
      await playVoiceSlot(s.slot, "dpcm");
      if (state.voicePlayAllCancel) break;
      await new Promise((r) => setTimeout(r, 160));
    }
  }

  function encodePcm16WavBase64(chunks, sampleRate) {
    let totalLen = 0;
    for (const ch of chunks) totalLen += ch.length;
    const dataBytes = totalLen * 2;
    const buf = new ArrayBuffer(44 + dataBytes);
    const view = new DataView(buf);
    const writeStr = (off, s) => {
      for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
    };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + dataBytes, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);      // PCM chunk size
    view.setUint16(20, 1, true);       // PCM format
    view.setUint16(22, 1, true);       // Mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);       // Block align
    view.setUint16(34, 16, true);      // Bits per sample
    writeStr(36, "data");
    view.setUint32(40, dataBytes, true);

    let off = 44;
    for (const ch of chunks) {
      for (let i = 0; i < ch.length; i++) {
        const s = Math.max(-1, Math.min(1, ch[i]));
        view.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        off += 2;
      }
    }
    return uint8ToB64(new Uint8Array(buf));
  }

  async function stopMicRecordingAndUpload() {
    const rec = state.recState;
    if (!rec) return;
    state.recState = null;
    clearTimeout(rec.timer);
    try { rec.proc.disconnect(); } catch {}
    try { rec.src.disconnect(); } catch {}
    try { rec.stream.getTracks().forEach((t) => t.stop()); } catch {}
    try { await rec.ctx.close(); } catch {}

    if (!rec.chunks.length) {
      renderVoicesTab();
      return toast("未捕获到麦克风音频", "err");
    }
    try {
      toast(`正在把你的录音编码为 MD Z80 4-bit DPCM (槽位 #${rec.slot})...`);
      const wavB64 = encodePcm16WavBase64(rec.chunks, rec.sampleRate);
      const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/voices/${rec.slot}`, {
        wav_b64: wavB64,
        auto_trim_silence: true,
      });
      applyVoiceReport(rep);
      toast(`🎙️ 槽位 #${rec.slot} 录音已写入 Z80 语音库！正在试听 MD 实机音质...`);
      playVoiceSlot(rec.slot, "dpcm");
    } catch (e) {
      renderVoicesTab();
      toast("录音编码失败: " + e.message, "err");
    }
  }

  async function toggleMicRecord(slot) {
    if (state.recState) {
      const sameSlot = state.recState.slot === slot;
      await stopMicRecordingAndUpload();
      if (sameSlot) return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return toast("当前浏览器不支持麦克风录制，请使用「上传 WAV」导入配音", "err");
    }
    try {
      stopVoicePlayback();
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      const src = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      proc.onaudioprocess = (ev) => {
        const inp = ev.inputBuffer.getChannelData(0);
        chunks.push(new Float32Array(inp));
      };
      src.connect(proc);
      proc.connect(ctx.destination);
      const timer = setTimeout(() => {
        if (state.recState && state.recState.slot === slot) stopMicRecordingAndUpload();
      }, 6000);
      state.recState = { slot, stream, ctx, src, proc, chunks, sampleRate: ctx.sampleRate || 44100, timer };
      renderVoicesTab();
      toast(`🔴 正在录制槽位 #${slot}（最多 6 秒，喊完点击「⏹ 停止」）`, "ok");
    } catch (e) {
      toast("无法打开麦克风（请允许浏览器录音权限）: " + e.message, "err");
    }
  }

  function renderVoicesTab() {
    const grid = $("voicesGrid");
    if (!grid) return;
    const rep = state.voiceReport;
    if (!rep || !rep.slots) {
      grid.innerHTML = `<div class="muted-text" style="padding:14px">正在读取 Z80 语音银行...</div>`;
      return;
    }

    const isVan = Boolean(rep.is_vanilla_mod);
    const customCnt = Number(rep.custom_override_count || 0);
    const totalSlots = rep.slots.length || 8;
    const totalBytes = isVan ? (rep.custom_bank_bytes || 0) : (rep.total_bytes || 0);
    const maxBytes = rep.max_bytes || 32768;
    const pct = Math.min(100, (totalBytes / maxBytes) * 100);
    const note = $("voiceBankNote");

    if (isVan) {
      const nativeBytes = Number(rep.native_total_bytes || 0);
      const nativeSec = (nativeBytes / 4000.0).toFixed(2);
      const customSec = (Math.max(0, totalBytes - customCnt * 4) / 4000.0).toFixed(2);
      if (customCnt > 0) {
        $("voiceBankText").textContent = `自定义 ${customCnt}/${totalSlots} 轨 · ${totalBytes.toLocaleString()} / ${maxBytes.toLocaleString()} B (${customSec}s)`;
      } else {
        $("voiceBankText").textContent = `原版 ${totalSlots} 轨还原 · ${nativeBytes.toLocaleString()} B (${nativeSec}s · 纯内存)`;
      }
      const fill = $("voiceBankFill");
      fill.style.width = (customCnt > 0 ? pct : 100).toFixed(1) + "%";
      fill.className = "meter-fill" + (customCnt > 0 ? (pct > 95 ? " over" : pct > 82 ? " warn" : "") : " vanilla-ok");
      if (rep.trimmed_scale && rep.trimmed_scale < 1.0) {
        note.textContent = `⚠️ 自定义替换语音总时长超出 32KB 上限，已按 ${(rep.trimmed_scale * 100).toFixed(0)}% 比例柔和淡出压缩`;
        note.className = "voice-bank-note warn";
      } else if (customCnt > 0) {
        note.textContent = `✨ 已自定义替换 ${customCnt}/${totalSlots} 轨 · 其余 ${totalSlots - customCnt} 轨保持原版 ROM 实机语音（零原版音频落盘）`;
        note.className = "voice-bank-note";
      } else if (rep.rom_restored) {
        note.textContent = `🔒 已从官方 ROM 纯内存还原「${rep.vanilla_name || "原版角色"}」全部 ${totalSlots} 轨 Z80 实机语音（零素材落盘）· 支持任意单轨上传/录音替换`;
        note.className = "voice-bank-note";
      } else {
        note.textContent = `⚠️ 未检测到官方认证 ROM，暂无法纯内存还原原版语音（仍可上传原创 WAV 替换）`;
        note.className = "voice-bank-note warn";
      }
    } else {
      const totalSec = (Math.max(0, totalBytes - 32) / 4000.0).toFixed(2);
      $("voiceBankText").textContent = `${totalBytes.toLocaleString()} / ${maxBytes.toLocaleString()} B (${totalSec}s / 8.18s)`;
      const fill = $("voiceBankFill");
      fill.style.width = pct.toFixed(1) + "%";
      fill.className = "meter-fill" + (pct > 95 ? " over" : pct > 82 ? " warn" : "");
      if (rep.trimmed_scale && rep.trimmed_scale < 1.0) {
        note.textContent = `⚠️ 总时长超出 32KB 上限，已自动按 ${(rep.trimmed_scale * 100).toFixed(0)}% 比例柔和淡出压缩`;
        note.className = "voice-bank-note warn";
      } else {
        note.textContent = `✅ 容量健康 (${pct.toFixed(1)}%) · 随 Mod 打包并在内存挂载至 0x002E0000 零溢出`;
        note.className = "voice-bank-note";
      }
    }

    grid.innerHTML = "";
    for (const s of rep.slots) {
      const isRec = Boolean(state.recState && state.recState.slot === s.slot);
      const isPlay = state.playingVoiceSlot === s.slot;
      const isVanillaRomSlot = s.source === "vanilla_rom";
      const isCustomSlot = Boolean(s.is_custom);
      const card = document.createElement("div");
      card.className = "voice-card" + (isPlay ? " playing" : "") + (isRec ? " recording" : "") + (isVanillaRomSlot ? " vanilla-rom" : "");
      card.dataset.slot = String(s.slot);

      const peaks = s.peaks || new Array(48).fill(0);
      const barsHtml = peaks
        .map((pk) => {
          const h = s.has_audio ? Math.max(8, Math.round(pk * 100)) : 10;
          const cls = !s.has_audio ? "empty" : (pk > 0.82 ? "peak" : "");
          return `<div class="wave-bar ${cls}" style="height:${h}%"></div>`;
        })
        .join("");

      const metricsHtml = isVanillaRomSlot
        ? `${s.bytes.toLocaleString()} B · ${s.duration_s.toFixed(2)}s<br/>原版 ROM DPCM`
        : s.has_audio
          ? `${s.bytes.toLocaleString()} B · ${s.duration_s.toFixed(2)}s<br/>DPCM SNR ${Number(s.snr_db || 0).toFixed(1)} dB`
          : `未上传<br/>建议 ~${s.rec_sec || 0.9}s`;

      const sourceBadgeHtml = isVan
        ? (isCustomSlot
          ? `<span class="voice-src-badge custom">✨ 自定义替换</span>`
          : (isVanillaRomSlot ? `<span class="voice-src-badge vanilla">🔒 原版 ROM</span>` : ""))
        : "";

      const pitchVal = Number(s.pitch_semitones || 0);
      const gainVal = Number(s.gain_db || 0);
      const pitchStr = (pitchVal >= 0 ? "+" : "") + pitchVal.toFixed(1) + "st";
      const gainStr = (gainVal >= 0 ? "+" : "") + gainVal.toFixed(1) + "dB";
      const ctrlDisabled = isVanillaRomSlot ? "disabled" : "";
      const delTitle = isVan ? (isCustomSlot ? "移除自定义语音并恢复此轨原版 ROM 语音" : "当前为原版 ROM 语音") : "清空此槽位";
      const delLabel = isVan && isCustomSlot ? "↺ 还原原版" : "🗑";

      card.innerHTML = `
        <div class="voice-card-head">
          <div>
            <div class="voice-title-row">
              <span class="voice-slot-id">#${s.slot} · ${s.code}</span>
              <span class="voice-title">${s.name}</span>
              ${sourceBadgeHtml}
            </div>
            <div class="voice-sub">触发条件：<code>${s.trigger}</code></div>
          </div>
          <div class="voice-metrics ${s.has_audio ? "" : "empty"}">${metricsHtml}</div>
        </div>

        <div class="voice-wave" title="${s.has_audio ? "点击立即以 MD 8kHz DPCM 实机音质试听" : "尚未上传音频"}">
          ${barsHtml}
        </div>

        <div class="voice-actions">
          <button class="btn btn-xs btn-primary" data-act="play-dpcm" ${s.has_audio ? "" : "disabled"}>${isVanillaRomSlot ? "🕹️ 试听原版 MD" : "🕹️ MD 实机"}</button>
          ${isVanillaRomSlot ? "" : `<button class="btn btn-xs btn-ghost" data-act="play-raw" ${s.has_audio ? "" : "disabled"}>🔊 原声 8k</button>`}
          <button class="btn btn-xs btn-secondary" data-act="upload">${isVanillaRomSlot ? "📂 上传替换" : "📂 上传 WAV"}</button>
          <button class="btn btn-xs ${isRec ? "btn-rec-active" : "btn-ghost"}" data-act="record">${isRec ? "⏹ 停止录音" : "🎙️ 录音"}</button>
          <button class="btn btn-xs btn-danger" data-act="delete" style="margin-left:auto" title="${delTitle}" ${(isVan ? !isCustomSlot : !s.has_audio) ? "disabled" : ""}>${delLabel}</button>
        </div>

        ${isVanillaRomSlot
          ? `<div class="voice-vanilla-hint">🔒 原版 ROM 语音纯内存只读试听（不写入磁盘与 .yyhchar）· 上传或录制原创音频后可单独替换此轨并调变调/增益</div>`
          : `<div class="voice-controls">
          <div class="voice-ctrl-row">
            <label class="voice-slider-grp">
              <span>变调</span>
              <input type="range" min="-6" max="6" step="0.5" value="${pitchVal}" data-field="pitch_semitones" ${ctrlDisabled} />
              <span class="voice-val" data-readout="pitch_semitones">${pitchStr}</span>
            </label>
            <label class="voice-slider-grp">
              <span>增益</span>
              <input type="range" min="-12" max="12" step="0.5" value="${gainVal}" data-field="gain_db" ${ctrlDisabled} />
              <span class="voice-val" data-readout="gain_db">${gainStr}</span>
            </label>
          </div>
          <div class="voice-ctrl-row">
            <span>头裁切(ms)</span>
            <input type="number" class="input-xs voice-trim-inp" min="0" max="5000" step="20" value="${s.trim_start_ms || 0}" data-field="trim_start_ms" ${ctrlDisabled} />
            <span>尾裁切(ms)</span>
            <input type="number" class="input-xs voice-trim-inp" min="0" max="5000" step="20" value="${s.trim_end_ms || 0}" data-field="trim_end_ms" ${ctrlDisabled} />
            <label class="chk-inline" style="margin-left:auto">
              <input type="checkbox" ${s.auto_trim_silence !== false ? "checked" : ""} data-field="auto_trim_silence" ${ctrlDisabled} /> 自动去静音
            </label>
          </div>
        </div>`}
      `;

      // Click waveform -> play MD DPCM
      card.querySelector(".voice-wave").onclick = () => {
        if (s.has_audio) playVoiceSlot(s.slot, "dpcm");
      };

      // Action buttons
      card.querySelector('[data-act="play-dpcm"]').onclick = () => playVoiceSlot(s.slot, "dpcm");
      const rawBtn = card.querySelector('[data-act="play-raw"]');
      if (rawBtn) rawBtn.onclick = () => playVoiceSlot(s.slot, "raw");
      card.querySelector('[data-act="upload"]').onclick = () => {
        state.voiceUploadSlot = s.slot;
        $("fileVoiceWav").click();
      };
      card.querySelector('[data-act="record"]').onclick = () => toggleMicRecord(s.slot);
      card.querySelector('[data-act="delete"]').onclick = async () => {
        try {
          stopVoicePlayback();
          const nextRep = await apiDelete(`/api/projects/${encodeURIComponent(state.pid)}/voices/${s.slot}`);
          applyVoiceReport(nextRep);
          toast(isVan ? `↺ 槽位 #${s.slot} 已恢复为原版 ROM 实机语音` : `已清空语音槽位 #${s.slot}`);
        } catch (e) { toast(e.message, "err"); }
      };

      // Live readout while dragging range sliders + backend re-encode on commit
      if (!isVanillaRomSlot) {
        const patchSlot = async (patchObj) => {
          try {
            const nextRep = await apiPatch(`/api/projects/${encodeURIComponent(state.pid)}/voices/${s.slot}`, patchObj);
            applyVoiceReport(nextRep);
          } catch (e) { toast("更新语音参数失败: " + e.message, "err"); }
        };

        const pitchInp = card.querySelector('[data-field="pitch_semitones"]');
        const pitchOut = card.querySelector('[data-readout="pitch_semitones"]');
        pitchInp.oninput = () => {
          const v = parseFloat(pitchInp.value) || 0;
          pitchOut.textContent = (v >= 0 ? "+" : "") + v.toFixed(1) + "st";
        };
        pitchInp.onchange = () => patchSlot({ pitch_semitones: parseFloat(pitchInp.value) || 0 });

        const gainInp = card.querySelector('[data-field="gain_db"]');
        const gainOut = card.querySelector('[data-readout="gain_db"]');
        gainInp.oninput = () => {
          const v = parseFloat(gainInp.value) || 0;
          gainOut.textContent = (v >= 0 ? "+" : "") + v.toFixed(1) + "dB";
        };
        gainInp.onchange = () => patchSlot({ gain_db: parseFloat(gainInp.value) || 0 });

        const t0Inp = card.querySelector('[data-field="trim_start_ms"]');
        t0Inp.onchange = () => patchSlot({ trim_start_ms: parseInt(t0Inp.value, 10) || 0 });

        const t1Inp = card.querySelector('[data-field="trim_end_ms"]');
        t1Inp.onchange = () => patchSlot({ trim_end_ms: parseInt(t1Inp.value, 10) || 0 });

        const autoChk = card.querySelector('[data-field="auto_trim_silence"]');
        autoChk.onchange = () => patchSlot({ auto_trim_silence: autoChk.checked });
      }

      grid.appendChild(card);
    }
  }

  // ===========================================================================
  // TAB 6: PROFILE & HUD ASSETS
  // ===========================================================================
  function renderProfileTab() {
    const p = state.proj.profile;
    $("profName").value = p.name || "";
    $("profTitle").value = p.title || "";
    $("profAuthor").value = p.author || "";
    $("profVersion").value = p.version || "1.0";
    $("profDizzy").value = p.dizzy_threshold ?? 48;
    $("profNotes").value = p.notes || "";
    $("profKanji").value = p.kanji || "";
    $("imgPortraitPreview").src = state.portraitB64 || "";
    $("imgKanjiPreview").src = state.kanjiB64 || "";

    const overSafe = state.framesInfo.filter((f) => f.over_safe_cap).length;
    const clipped = state.framesInfo.filter((f) => f.edge_clipped).length;
    const maxT = state.framesInfo.reduce((m, f) => Math.max(m, f.tiles || 0), 0);
    const vs = state.voiceSummary;
    const voiceHtml = (vs && vs.bank_bytes > 0)
      ? `<span style="color:#34d399">✅ 已装载 (${vs.slots_filled}/${vs.total_slots} 轨 · ${vs.bank_bytes.toLocaleString()} / ${vs.max_bytes.toLocaleString()} B)</span>`
      : (p.has_voice_bank ? '<span style="color:#34d399">✅ 已装载 (32KB PCM Bank)</span>' : '<span style="color:#94a3b8">使用原版默认语音（可在「🎙️ 声音配音」录制或合成）</span>');
    if (isVanillaMod()) {
      const vi = state.vanillaInfo || {};
      const smode = state.proj.vanilla_skill_mode || "hybrid";
      $("profileHealthSummary").innerHTML = `
        • 工程模式：<strong style="color:#38bdf8">⚔️ 原版角色技能 Mod (Slot ${state.proj.vanilla_slot} · ${vi.name_zh || ""})</strong><br/>
        • 技能挂载：<strong>${smode.toUpperCase()}</strong> · 原版动作 <strong>${Object.keys(state.proj.animations || {}).length}</strong> 套 · 判定槽 <strong>${(state.proj.hitboxes || []).length}</strong> 个<br/>
        • 合规状态：<strong style="color:#34d399">✅ 零原版素材落盘</strong>（原版帧图/头像/配音全部运行时直读玩家本地官方 ROM）<br/>
        • 专属 Z80 语音库：${voiceHtml}
      `;
    } else {
      $("profileHealthSummary").innerHTML = `
        • 工程目录 ID：<code>character_studio/projects/${state.pid}/</code><br/>
        • 唯一精灵帧数：<strong>${state.framesInfo.length}</strong> 帧 · 总占用 <strong>${state.totalTiles} / 4096</strong> tiles (${(state.totalTiles * 32 / 1024).toFixed(1)} KB / 128 KB)<br/>
        • 单帧最高瓦片：<strong>${maxT} / 56</strong> tiles · 超标帧：<strong>${overSafe}</strong> · 贴边帧：<strong>${clipped}</strong><br/>
        • 专属 Z80 语音库：${voiceHtml}
      `;
    }
  }

  // ===========================================================================
  // TAB 7: COMPLIANT MOD EXPORT, LAUNCHER INSTALL & IN-RAM PLAYTEST
  // ===========================================================================
  function renderRomStatusBadge() {
    const el = $("romStatusBadge");
    if (!el) return;
    const rom = state.officialRom || state.meta?.official_rom;
    if (rom && rom.ok) {
      el.textContent = `✅ 已认证官方 ROM: ${rom.label} (CRC32: ${rom.crc32})`;
      el.className = "rom-status-badge ok";
    } else {
      el.textContent = `⚠️ 未检测到已认证官方 ROM（请在主启动器导入官方原版）`;
      el.className = "rom-status-badge err";
    }
  }

  function renderBuildReport() {
    renderRomStatusBadge();
    const panel = $("buildReportPanel");
    const r = state.lastBuild;
    if (!r) {
      panel.textContent = "点击「🔍 运行 Mod 合规校验」验证精灵/判定/技能/配音的内存软补丁完整性（绝不改动原版 ROM）。";
      return;
    }
    const warnStr = (r.warnings && r.warnings.length)
      ? "\n⚠️ 警告:\n  - " + r.warnings.join("\n  - ")
      : "\n✅ 0 警告 · 0 裁剪 · 100% 硬件合规 · 硬盘 0 字节改版 ROM！";
    const isVanRep = r.project_kind === "vanilla_mod";
    const nmp = r.native_move_patches || {};
    const nmSummary = isVanRep
      ? `原版招式热改: SP=${nmp.sp_patches || 0}, 红血门槛=${nmp.hp_patches || 0}, 速度=${nmp.vel_patches || 0}, 投射物伤害=${nmp.fx_dmg_patches || 0}`
      : "";
    const modeDesc = isVanRep
      ? `原版角色技能 Mod [Slot ${r.vanilla_slot} · ${r.vanilla_name_zh || ""} · 模式=${String(r.vanilla_skill_mode || "hybrid").toUpperCase()} · 活跃新招=${r.custom_skills_active ?? 0}]（0 字节原版图片/ROM）`
      : `纯内存软补丁（原版 ROM 只读，不落盘任何改版 .md 文件）`;
    panel.textContent =
`✅ Mod 合规校验通过 (${r.elapsed_ms} ms) — ${r.verified_at || r.built_at || ""}
运行模式   : ${modeDesc}${nmSummary ? `\n原版招式改 : ${nmSummary}` : ""}
基准官方ROM: ${r.base_rom_label || "官方认证 ROM"} (CRC32: ${r.base_rom_crc32 || "-"})
内存补丁包 : ${(r.patch_bytes || 0).toLocaleString()} B (${r.patch_chunks || 0} 个差分块, 运行时校验和 ${r.checksum})
精灵瓦片库 : ${isVanRep ? "直读本机官方 ROM 原版精灵 (0 字节导出)" : `${r.total_tiles} / ${r.max_bank_tiles} tiles (${r.bank_kb} KB / 128 KB), 单帧峰值 ${r.max_frame_tiles}t`}
Meta 表    : ${r.meta_bytes} B @ ${r.meta_addr || "0x002B8000"}
动画脚本表 : ${r.anim_bytes} B @ ${r.anim_addr || "0x002BC000"}
碰撞判定表 : ${r.hbox_bytes} B @ ${r.hbox_addr || "0x002BF000"}
68000 引擎 : ${r.engine_bytes} B @ ${r.engine_addr || "0x00000000"}
搓招引擎   : ${r.cmd_engine_bytes || 0} B @ ${r.cmd_engine_addr || "0x00000000"}
FX 特效库  : ${r.fx_tiles} / 2048 tiles @ ${r.fx_bank_addr || "0x00240000"}
Z80 语音库 : ${r.voice_patched ? `内存挂载 @ ${r.voice_bank_addr || "0x002E0000"} (${(r.voice_bank_bytes || 0).toLocaleString()} / 32,768 B)` : "原版角色原生语音"}${warnStr}`;
  }

  async function doVerifyMod() {
    try {
      if (state.dirty || state.pixDirty) await saveProject();
      toast("正在校验 Mod 硬件预算与官方 ROM 内存软补丁...", "ok");
      const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/verify-mod`, {});
      state.lastBuild = rep;
      renderBuildReport();
      toast(`✅ Mod 校验通过！内存补丁 ${(rep.patch_bytes / 1024).toFixed(1)} KB (${rep.elapsed_ms}ms)`);
      const qa = await refreshQualityAudit(false);
      if (qa) {
        $("buildReportPanel").textContent += "\n\n" + formatQualitySummaryText(qa);
      }
      return rep;
    } catch (e) {
      toast("Mod 校验失败: " + e.message, "err");
      throw e;
    }
  }

  async function doExportMod() {
    if (state.dirty || state.pixDirty) await saveProject();
    window.location.href = `/api/projects/${encodeURIComponent(state.pid)}/export`;
    toast(`正在导出纯原创 Mod 包：${state.pid}.yyhchar（0 字节原版 ROM）`);
  }

  async function doInstallModToLauncher() {
    try {
      if (state.dirty || state.pixDirty) await saveProject();
      const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/install-mod`, { activate: true });
      toast(`🚀 已安装并启用到主启动器 char_mods/${res.id}.yyhchar (${res.size_kb} KB)！`);
    } catch (e) {
      toast("安装到主启动器失败: " + e.message, "err");
    }
  }

  async function refreshSkillLint() {
    if (!state.pid) return;
    try {
      const rep = await apiGet(`/api/v1/projects/${encodeURIComponent(state.pid)}/skills/lint`);
      state.skillLintIssues = rep.issues || [];
      renderSkillLintBanner();
    } catch {
      state.skillLintIssues = [];
      renderSkillLintBanner();
    }
  }

  function renderSkillLintBanner() {
    const lb = $("skillLintBanner");
    if (!lb) return;
    const issues = state.skillLintIssues || [];
    if (!issues.length) {
      lb.classList.add("hidden");
      lb.innerHTML = "";
      return;
    }
    const errs = issues.filter((i) => i.severity === "error").length;
    lb.classList.remove("hidden");
    lb.innerHTML =
      `<strong>🛡️ Skill-Forge 68000 硬件静态体检：${errs ? `${errs} 项致命阻断 + ` : ""}${issues.length - errs} 项警告</strong><br/>` +
      issues.map((i) => `• [${i.severity === "error" ? "阻断" : "提示"} · ${i.skill_key}] ${i.message}`).join("<br/>");
  }

  async function doRecordShowcase() {
    if (!state.pid) return;
    try {
      if (state.dirty || state.pixDirty) await saveProject();
      const oppMod = $("selPlaytestOppMod")?.value || "";
      toast(oppMod ? `🎬 正在纯内存录制双 Mod (${state.pid} vs ${oppMod}) 60fps 高清 MP4...` : "🎬 正在纯内存驱动 MD 核心录制 60fps 立体声展示 MP4...", "ok");
      const payload = { scale: 4, draw_hitboxes: false };
      if (oppMod) payload.opponent_mod_id = oppMod;
      const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/record-showcase`, payload);
      const mb = ((res.size_bytes || 0) / (1024 * 1024)).toFixed(2);
      toast(`✅ 录屏完成 (${res.duration_sec}s · ${mb}MB · 用时 ${res.elapsed_sec}s)，正在下载 MP4！`);
      if (res.download_url) {
        const a = document.createElement("a");
        a.href = res.download_url;
        a.download = `${state.pid}_showcase.mp4`;
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
    } catch (e) {
      toast("录屏失败: " + e.message, "err");
    }
  }

  async function doPlaytest(mode) {
    try {
      if (state.dirty || state.pixDirty) {
        await saveProject();
      }
      const oppMod = $("selPlaytestOppMod")?.value || "";
      toast(oppMod ? `正在准备双 Mod (${state.pid} vs ${oppMod}) 纯内存热加载...` : "正在基于已认证官方 ROM 准备纯内存 Mod 热加载...", "ok");
      const payload = { mode };
      if (oppMod) payload.opponent_mod_id = oppMod;
      const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/playtest`, payload);
      const labels = {
        training: "原生内存练功房 (1994 原版像素 · F10 实时判定框 · F1 切画质)",
        hd_training: "原生内存练功房 (1994 原版像素 · F10 实时判定框 · F5 速重开)",
        hd_client: "L3 高清 HD-2D 内存试玩 (yyh_hd · F5 速重开)",
        vs_ai: "官方主启动器 (--char-mod AI 实战模式)",
      };
      toast(`已启动 ${labels[res.mode || mode] || mode} (PID ${res.pid})`);
    } catch (e) {
      toast("启动试玩失败: " + e.message, "err");
    }
  }

  // ===========================================================================
  // EVENT WIRING
  // ===========================================================================
  function bindEvents() {
    // Dock navigation
    document.querySelectorAll(".dock-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll(".dock-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        state.activeTab = btn.dataset.tab;
        $("tab-" + btn.dataset.tab).classList.add("active");
        if (typeof updatePromptSectionLabel === "function") updatePromptSectionLabel();
        if (btn.dataset.tab === "sprites") drawPixelCanvas();
        if (btn.dataset.tab === "anim") drawAnimCanvas();
        if (btn.dataset.tab === "palettes") renderPal4PPreviews();
        if (btn.dataset.tab === "voices") loadVoicesReport();
        if (btn.dataset.tab === "profile") renderProfileTab();
        if (btn.dataset.tab === "skills") {
          loadFxReport();
          if (isVanillaMod()) {
            renderVanillaSkillPanel();
            ensureNativeMoveFrames(state.activeNativeMoveId);
            preloadNativeFxImages();
            drawNativeSkillStage();
          } else {
            ensureSkillAnimFrames(state.activeSkillKey);
            drawSkillStage();
          }
        }
      };
    });

    // Inspector subtabs
    document.querySelectorAll(".subtab-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll(".subtab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        $("insp-hb").classList.toggle("hidden", btn.dataset.sub !== "hb");
        $("insp-kf").classList.toggle("hidden", btn.dataset.sub !== "kf");
      };
    });

    $("projectSelect").onchange = (e) => loadProject(e.target.value);
    $("btnSave").onclick = () => saveProject().catch((e) => toast(e.message, "err"));
    $("btnExportTop").onclick = () => doExportMod().catch((e) => toast(e.message, "err"));
    if ($("btnOpenHdStudio")) {
      $("btnOpenHdStudio").onclick = () => {
        const pid = ($("projectSelect")?.value || state.projectId || "").trim();
        const url = pid
          ? `http://127.0.0.1:19960/?target=${encodeURIComponent("custom:" + pid)}`
          : "http://127.0.0.1:19960/";
        window.open(url, "_blank");
        toast("🎨 已打开 YYH 高清工坊 (如页面未启动请先运行「启动_高清工坊.bat」)", "ok");
      };
    }
    $("btnVerifyMod").onclick = () => doVerifyMod();
    if ($("btnQualityAudit")) {
      $("btnQualityAudit").onclick = async () => {
        if (state.dirty || state.pixDirty) await saveProject();
        const rep = await refreshQualityAudit(true);
        if (rep) {
          toast(`🏅 五维质量体检完成：${rep.score}/100 (${rep.grade} 级)`, rep.ok ? "ok" : "err");
        }
      };
    }
    if ($("qualityPill")) {
      $("qualityPill").onclick = async () => {
        const buildBtn = document.querySelector('.dock-btn[data-tab="build"]');
        if (buildBtn) buildBtn.click();
        await refreshQualityAudit(true);
      };
    }
    $("btnInstallMod").onclick = () => doInstallModToLauncher();
    if ($("btnRecordShowcase")) $("btnRecordShowcase").onclick = () => doRecordShowcase();
    $("btnQuickPlay").onclick = () => doPlaytest("training");
    document.querySelectorAll("[data-play]").forEach((b) => {
      b.onclick = () => doPlaytest(b.dataset.play);
    });

    $("btnSmokeTest").onclick = async () => {
      try {
        if (state.dirty || state.pixDirty) await saveProject();
        toast("正在官方原版 ROM 上以纯内存软补丁跑 95 帧实机冒烟校验...", "ok");
        const r = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/smoke_test`, {});
        if (r.ok && !r.crashed) {
          const zMsg = r.z80_voice_frames > 0 ? `，Z80 语音实播=${r.z80_voice_frames}帧` : "";
          toast(`✅ 纯内存冒烟通过！官方 ROM=${r.rom_crc32}，Hitbox=${r.hitbox_ptr}，伤害=${r.max_combo_dmg}${zMsg}`);
          $("buildReportPanel").textContent += `\n\n🧪 纯内存实机冒烟通过 (零 ROM 落盘): official_rom=${r.rom_crc32}, frames=${r.frames}, crashed=false, hitbox_ptr=${r.hitbox_ptr}, max_dmg=${r.max_combo_dmg}, z80_voice_frames=${r.z80_voice_frames || 0}`;
        } else {
          toast("冒烟失败: " + (r.error || `68000 crashed @ ${r.crash_pc}`), "err");
        }
      } catch (e) {
        toast("冒烟失败: " + e.message, "err");
      }
    };

    // Export / Import .yyhchar
    $("btnExportPkg").onclick = () => doExportMod().catch((e) => toast(e.message, "err"));

    // --- AI Agent Quick-Start Prompt Generator & Copy Controls ---
    const CHAR_TAB_INFO = {
      anim: {
        name: "动画与判定",
        focus: "核对 49 项目录动作、关键帧时序（起手/有效/收招/取消）、调用 /hitboxes/auto-fit 自动贴合 181 槽判定框后再手调偏移/空中/蹲姿/投技(#184)与换线(#15)",
      },
      sprites: {
        name: "精灵与瓦片",
        focus: "导入或绘制 112×112 朝右 4-bit 索引精灵（X=56 中轴、Y=78 脚线、单帧≤56t、总库≤4096t），全量覆盖 117 基础槽位并清理模板残留，执行 /frames/normalize-batch 统一身高比例",
      },
      palettes: {
        name: "4P 调色板",
        focus: "配置 16 色 9-bit MD CRAM 调色板（0=透明, 1=黑描边, 2=纯白, 3..5=HUD 暖色，auto_generate_alt=true 生成 HUD 安全的 2P/3P/4P 配色），并在双自定义角色同屏下复核血条/青蓝灵力条显示",
      },
      skills: {
        name: "技能与特效",
        focus: "设计 7 槽必杀与终极技（先用 9 大模块化原型跑通，复杂机制用 Skill-Forge 68000 脚本），确保零指令冲突、终极技具备完整五段命中过程，并配置 8 槽自定义 FX 与 lint_skills 零错误",
      },
      voices: {
        name: "声音配音",
        focus: "配置 8 轨 8kHz 4-bit Z80 DPCM 语音银行（0=kiai, 1=hurt, 2=proj, 3=sky, 4=rush, 5=blink, 6=super, 7=heal，总预算 32KB/8.18s），先试听重受击与终极技，按 DPCM 编码后实机混音定版并排查连打语音抢断",
      },
      profile: {
        name: "档案与 HUD",
        focus: "完善角色名称/称号/眩晕阈值、32×32 原创 HUD 头像与 32×16 点阵汉字名牌，并在选人、对战与不同玩家位复核 HUD 可读性",
      },
      build: {
        name: "导出与试玩",
        focus: "依次完成静态质检（quality-audit≥85、validate 0错误、lint_skills 0错误）、/verify-mod（零 ROM 落盘）、BizHawk 清洁存档分场景验收、连续对战录像，并导出/安装 .yyhchar",
      },
    };

    function getActiveCharTab() {
      const btn = document.querySelector(".dock-btn.active");
      return btn?.dataset?.tab || state.activeTab || "anim";
    }

    function updatePromptSectionLabel() {
      const tabKey = getActiveCharTab();
      const info = CHAR_TAB_INFO[tabKey] || CHAR_TAB_INFO.anim;
      if ($("apmSectionTitle")) $("apmSectionTitle").textContent = `🎯 仅针对当前板块：${info.name}`;
      if ($("btnModalPresetSection")) $("btnModalPresetSection").textContent = `🎯 当前板块：${info.name}`;
    }

    const CHAR_TAB_INFO_EN = {
      anim: {
        name: "Animations & Hitboxes",
        focus: "Audit all 49 catalog actions & keyframe timings (startup/active/recovery/cancel), run /hitboxes/auto-fit across all 181 hitbox slots, then fine-tune extended limbs, air/crouch poses, Throw (#184) & Lane Switch (#15)",
      },
      sprites: {
        name: "Sprites & Tiles",
        focus: "Import or draw right-facing 112×112 4-bit indexed sprites (center X=56, floor Y=78, ≤56t/frame, ≤4096t total), cover all 117 base slots with zero leftover template frames, and run /frames/normalize-batch for consistent height",
      },
      palettes: {
        name: "4P Palettes",
        focus: "Configure 16-color 9-bit MD CRAM palettes (0=transparent, 1=black outline, 2=pure white, 3..5=warm HUD tones; auto_generate_alt=true for HUD-safe 2P/3P/4P), and verify HP/cyan Spirit bars in a 2-custom-fighter match",
      },
      skills: {
        name: "Skills & FX",
        focus: "Design 7 specials & Ultimate (start with the 9 modular archetypes, upgrade complex mechanics with Skill-Forge 68000 scripts), ensure zero input conflicts, build a complete 5-stage Ultimate arc, craft 8 custom FX slots, and pass lint_skills with 0 errors",
      },
      voices: {
        name: "Voices",
        focus: "Craft 8-track 8 kHz 4-bit Z80 DPCM voice bank (0=kiai, 1=hurt, 2=proj, 3=sky, 4=rush, 5=blink, 6=super, 7=heal; 32 KB / 8.18s budget), audition hurt & super first, verify DPCM playback mix and check rapid-mash preemption",
      },
      profile: {
        name: "Profile & HUD",
        focus: "Complete fighter name/title/dizzy threshold, 32×32 original HUD portrait & 32×16 bitmap nameplate, and verify HUD legibility across select, combat, and P1–P4 slots",
      },
      build: {
        name: "Export & Playtest",
        focus: "Pass static audit (quality-audit ≥ 85, validate 0 errors, lint_skills 0 errors), /verify-mod (zero ROM on disk), BizHawk clean-savestate scenarios, continuous intro-to-results duel capture, and export/install .yyhchar",
      },
    };

    function buildCharacterAgentPrompt(preset = "auto") {
      const isEn = window.__yyhGetLang?.() === "en";
      const base = window.location.origin;
      const pid = state.pid || "my_fighter";
      const rawProjName = state.proj?.profile?.name || pid;
      const projName = isEn && window.__yyhTr ? window.__yyhTr(rawProjName) : rawProjName;
      const vanilla = isVanillaMod();
      const tabKey = getActiveCharTab();
      const tabInfo = (isEn ? CHAR_TAB_INFO_EN : CHAR_TAB_INFO)[tabKey] || (isEn ? CHAR_TAB_INFO_EN.anim : CHAR_TAB_INFO.anim);
      const mode = preset === "auto" ? (vanilla ? "vanilla" : "original") : preset;

      if (isEn) {
        if (mode === "vanilla") {
          const slotNote = vanilla && state.vanillaInfo
            ? `Active vanilla mod project: "${pid}" (${projName}, Vanilla Slot ${state.vanillaInfo.vanilla_slot ?? "?"})`
            : `Active project: "${pid}" (to start a new vanilla mod, query GET ${base}/api/v1/vanilla-roster then call POST ${base}/api/v1/projects/from-vanilla with skill_mode="hybrid")`;
          return [
            `Act as my AI Agent for Yu Yu Hakusho: Makyou Toitsusen — Character Studio to build a [Vanilla 11 Fighter Skill Mod].`,
            ``,
            `1. Rules & Discovery (Read First):`,
            `- Character Studio URL: ${base} (first read GET ${base}/api/v1/agent-guide and ${base}/api/v1/openapi.json; locally use \`from character_studio import StudioClient; StudioClient.local()\`)`,
            `- If present in workspace, read: .agents/skills/yyh-vanilla-fighter-mod/SKILL.md and .agents/skills/yyh-skill-forge/SKILL.md`,
            `- Compliance red line: Never modify/write any .md ROM or save vanilla sprites/portraits/voices in the project or .yyhchar (zero ROM assets; pure JSON recipes + optional original FX/voices only).`,
            ``,
            `2. Active Context:`,
            `- ${slotNote}`,
            `- Active Tab: [${tabInfo.name}]`,
            ``,
            `3. Recommended Workflow & Verification Gates:`,
            `- Tune as needed: Physics (/physics) → Native move tuning & Red-HP unlock (/native-moves) → Frame data & hitboxes (/animations, /hitboxes) → Skill-Forge 68000 native overrides or bonus specials (/skills/{slot}/script) → HUD-safe 4P CRAM palettes.`,
            `- Must pass: lint_skills (0 errors), verify_mod (zero_rom_modified_on_disk=true), BizHawk clean-savestate playtest (testing both modded & preserved vanilla moves) with screenshot review, then export/install .yyhchar.`,
            ``,
            `[My specific vanilla fighter overhaul ideas (or leave blank for proposals):]`,
          ].join("\n");
        }
        if (mode === "skill_forge") {
          const curSkill = state.activeSkillKey || "ground_projectile";
          return [
            `Act as my Skill-Forge 68000 Mechanics Agent in YYH Character Studio for project "${pid}" (${projName}).`,
            ``,
            `1. Rules & Discovery:`,
            `- Character Studio URL: ${base} (first query GET ${base}/api/v1/skill-forge/catalog and GET ${base}/api/v1/agent-guide; locally use StudioClient.local())`,
            `- If present in workspace, read: .agents/skills/yyh-skill-forge/SKILL.md`,
            `- Selected skill slot: ${curSkill} (Active Tab: ${tabInfo.name})`,
            ``,
            `2. 68000 Hardware Guardrails & Verification:`,
            `- Dry-run compile with /validate-skill-script first; avoid 214 on ground specials (intercepted by free-turn), avoid same-frame play_voice + spawn_fx_burst on on_enter, respect the 3 sub-object VRAM partitions and reachable at_kf indices.`,
            `- Must pass: lint_skills (0 errors), verify_mod (zero ROM on disk), and BizHawk scenario tests (hit, whiff, block, cross-lane, dual-fighter stability) with visual screenshot verification.`,
            ``,
            `[Custom 68000 mechanic I want to implement (e.g., projectile reflect / multi-stage ultimate / charge beam clash / counter stance / time-stop):]`,
          ].join("\n");
        }
        if (mode === "section") {
          const extraCtx = tabKey === "anim"
            ? `Active Anim ID: #${state.animId}`
            : tabKey === "sprites"
              ? `Active Sprite Frame: ${state.activeFrame}`
              : tabKey === "skills"
                ? `Active Skill Slot: ${state.activeSkillKey}`
                : tabKey === "palettes"
                  ? `Editing Palette: ${state.editPalKey}`
                  : "";
          return [
            `Act as my YYH Character Studio AI Agent focused on the [${tabInfo.name}] tab.`,
            ``,
            `1. Studio Connection & Context:`,
            `- Character Studio URL: ${base} (first read GET ${base}/api/v1/meta, ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json)`,
            `- Target project: ${pid} (${projName}, mode: ${vanilla ? "Vanilla Skill Mod" : "Original Fighter"})${extraCtx ? " · " + extraCtx : ""}`,
            `- Skill reference: .agents/skills/${vanilla ? "yyh-vanilla-fighter-mod" : "yyh-character-creator"}/SKILL.md${tabKey === "skills" ? " + .agents/skills/yyh-skill-forge/SKILL.md" : ""}`,
            `- Compliance red line: Never touch original .md ROMs or bundle copyrighted ROM assets.`,
            ``,
            `2. Focus Tasks for This Tab:`,
            `- ${tabInfo.focus}.`,
            `- Provide verification evidence via studio previews, quality-audit / validate / lint_skills, or live testing; if any local tool/asset is missing, complete all reachable steps and report what is missing.`,
            ``,
            `[Specific edits I want in this section:]`,
          ].join("\n");
        }
        return [
          `Act as my co-creation AI Agent in Yu Yu Hakusho: Makyou Toitsusen — Character Studio to craft a [100% Original Mega Drive Fighter (.yyhchar)] from scratch.`,
          ``,
          `1. Discovery & Guidelines (Read First):`,
          `- Character Studio URL: ${base} (first call GET ${base}/api/v1/meta, ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json; locally use \`from character_studio import StudioClient; StudioClient.local()\`)`,
          `- If present in workspace, read: .agents/skills/yyh-character-creator/SKILL.md (and .agents/skills/yyh-skill-forge/SKILL.md for custom 68000 mechanics).`,
          `- Compliance red line: Never modify/write any .md ROM; export only original/authorized assets, soft-patched in RAM over a verified official ROM.`,
          `- Active context: Project "${pid}" (${projName}) · Active Tab [${tabInfo.name}] (for a brand-new fighter, clone azure_fang as scaffold and replace all template frames).`,
          ``,
          `2. Phased Co-Creation Workflow:`,
          `- (1) Gameplay & Visual Plan: Define win condition, counterplay, silhouette/palette, and distinct roles for all 7 specials.`,
          `- (2) Lock Samples Before Scaling: Present key visual samples (idle, movement, heavy, hurt, signature special) for approval before generating all 117 base slots (112×112 right-facing, X=56, Y=78, ≤56t/frame, zero leftover template frames).`,
          `- (3) Animations, Hitboxes & HUD: Run /frames/normalize-batch & /hitboxes/auto-fit, hand-tune extreme poses, cover 49 catalog actions, Lane Switch (#15), Throw (#184), 32×32 portrait & dual-custom HUD check.`,
          `- (4) 7 Specials, Ultimate & Z80 Voices: Prototype 7 specials + full multi-stage Ultimate (startup → hit follow-up → finisher → recovery, tested on whiff/block/cross-lane) + 8-track Z80 DPCM voices (32 KB / 8.18s) checked for mash preemption.`,
          `- (5) 4-Stage Acceptance: quality-audit ≥ 85 & lint/validate 0 errors → BizHawk clean-savestate scenarios → continuous intro-to-results duel video → export/install .yyhchar.`,
          ``,
          `[Align on my fighter concept first! Initial ideas (or leave blank to get 3 original proposals):]`,
        ].join("\n");
      }

      if (mode === "vanilla") {
        const slotNote = vanilla && state.vanillaInfo
          ? `当前已打开原版改造工程 "${pid}"（${projName}，原版槽位 ${state.vanillaInfo.vanilla_slot ?? "?"}）`
          : `当前工程 "${pid}"（如需新开原版魔改，请先查 GET ${base}/api/v1/vanilla-roster 后调用 POST ${base}/api/v1/projects/from-vanilla，推荐 skill_mode="hybrid"）`;
        return [
          `请作为我的《幽游白书 · 魔强统一战》角色工坊 AI Agent，协助完成【原版 11 角色技能魔改】。`,
          ``,
          `1. 规范与接入（先读再做）：`,
          `- 工坊地址：${base}（先读 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json；本地脚本可用 \`from character_studio import StudioClient; StudioClient.local()\`）`,
          `- 若工作区存在请先阅读：.agents/skills/yyh-vanilla-fighter-mod/SKILL.md 与 .agents/skills/yyh-skill-forge/SKILL.md`,
          `- 合规红线：严禁修改/写出任何 .md ROM，严禁在工程或 .yyhchar 中保存原版精灵/头像/语音（零原版素材，仅存纯 JSON 配方与可选原创 FX/语音）。`,
          ``,
          `2. 当前上下文：`,
          `- ${slotNote}`,
          `- 当前所在板块：【${tabInfo.name}】`,
          ``,
          `3. 推荐工作流与验收门禁：`,
          `- 依次按需调整：物理参数（/physics）→ 原版必杀参数与红血解禁（/native-moves）→ 帧数与判定框（/animations, /hitboxes）→ Skill-Forge 68000 原版招式覆写或新增必杀（/skills/{slot}/script）→ 4P CRAM 配色（遵守 HUD 调色板规律）。`,
          `- 必须通过：lint_skills（0 错误）、verify_mod（zero_rom_modified_on_disk=true）、BizHawk 清洁存档实测（同时验证魔改招式与保留的原版招式）并视觉核对截图，最后导出/安装 .yyhchar。`,
          ``,
          `【我的具体改造想法（可直接补充或留空让你先给方案）：例如把飞影/幻海/仙水的某招改造成……】`,
        ].join("\n");
      }

      if (mode === "skill_forge") {
        const curSkill = state.activeSkillKey || "ground_projectile";
        return [
          `请作为我的《幽游白书 · 魔强统一战》Skill-Forge 68000 机制编写 Agent，在角色工坊为工程 "${pid}"（${projName}）编写硬核自定义技能脚本。`,
          ``,
          `1. 规范与接入：`,
          `- 工坊地址：${base}（先查 GET ${base}/api/v1/skill-forge/catalog 与 GET ${base}/api/v1/agent-guide；本地可用 StudioClient.local()）`,
          `- 若工作区存在请先阅读：.agents/skills/yyh-skill-forge/SKILL.md`,
          `- 当前选中技能槽：${curSkill}（所在板块：${tabInfo.name}）`,
          ``,
          `2. 68000 硬核防坑与验收要求：`,
          `- 先调用 /validate-skill-script 干跑编译与预算校验，再安装到目标技能槽；地面技能禁用 214（自由转身会拦截），避免 on_enter 同帧 play_voice + spawn_fx_burst 互抢，注意 3 个子物体槽位 VRAM 分区与 at_kf 可达性。`,
          `- 必须通过 lint_skills（0 错误）、verify_mod（零 ROM 落盘）以及 BizHawk 分场景实机测试（测命中、挥空、格挡、异线与双人同屏稳定性）并核对截图。`,
          ``,
          `【我想实现的技能机制（请在这里描述，如：弹反飞行道具 / 三段追位终极技 / 蓄力对波 / 当身反击 / 时停连射）：】`,
        ].join("\n");
      }

      if (mode === "section") {
        const extraCtx = tabKey === "anim"
          ? `当前选中动作 ID: #${state.animId}`
          : tabKey === "sprites"
            ? `当前选中精灵帧: ${state.activeFrame}`
            : tabKey === "skills"
              ? `当前选中技能槽: ${state.activeSkillKey}`
              : tabKey === "palettes"
                ? `当前编辑配色: ${state.editPalKey}`
                : "";
        return [
          `请作为我的《幽游白书 · 魔强统一战》角色工坊 Agent，聚焦协助处理【${tabInfo.name}】板块。`,
          ``,
          `1. 工坊连接与上下文：`,
          `- 工坊地址：${base}（先读 GET ${base}/api/v1/meta、${base}/api/v1/agent-guide、${base}/api/v1/openapi.json）`,
          `- 目标工程：${pid}（${projName}，模式：${vanilla ? "原版角色魔改" : "原创角色"}）${extraCtx ? " · " + extraCtx : ""}`,
          `- 参考规范：.agents/skills/${vanilla ? "yyh-vanilla-fighter-mod" : "yyh-character-creator"}/SKILL.md${tabKey === "skills" ? " + .agents/skills/yyh-skill-forge/SKILL.md" : ""}`,
          `- 合规红线：绝不修改原版 .md ROM，绝不混入原版版权素材。`,
          ``,
          `2. 本板块重点任务：`,
          `- ${tabInfo.focus}。`,
          `- 改完后请用对应的工坊预览图 / 体检（quality-audit、validate、lint_skills）或实机测试给出核对证据；若本地缺少某项工具或素材，请完成可达步骤并写明缺项。`,
          ``,
          `【我在这块的具体修改需求：】`,
        ].join("\n");
      }

      // Default: "original" — Full Original Character Co-Creation Prompt (distilled from 角色工坊社区共创指南 + yyh-character-creator)
      return [
        `请作为我的《幽游白书 · 魔强统一战》角色工坊共创 Agent，从零协助制作一名【100% 原创 Mega Drive 格斗角色（.yyhchar）】。`,
        ``,
        `1. 服务发现与技能规范（先读再动工）：`,
        `- 角色工坊地址：${base}（先调用 GET ${base}/api/v1/meta、${base}/api/v1/agent-guide、${base}/api/v1/openapi.json，以当前版本返回的目录/预算为准；本地可用 \`from character_studio import StudioClient; StudioClient.local()\`）`,
        `- 若工作区存在请先阅读：.agents/skills/yyh-character-creator/SKILL.md（含 references/ 下 49 动作表、七招与语音验收表、四阶段验收模板）以及 docs/角色工坊社区共创指南.md；涉及复杂 68000 机制时读 .agents/skills/yyh-skill-forge/SKILL.md。`,
        `- 合规红线：严禁修改/写出任何 .md ROM，发布包仅含原创或有授权资产，所有实测纯内存挂载于官方原版 ROM。`,
        `- 当前页面上下文：工程 "${pid}"（${projName}），当前板块【${tabInfo.name}】（如需新建请基于 azure_fang 克隆骨架并替换清理全部模板帧）。`,
        ``,
        `2. 分阶段社区共创工作流：`,
        `- ① 先定打法与视觉：一句话定胜负方式与反制手段，规划体型/轮廓/主色与 7 槽必杀各自职责。`,
        `- ② 先做小样，确认再铺量：先用立绘/设定图和待机、位移、重击、受击、代表招式 5 组低分辨率小样给我确认，通过后再铺全量精灵（112×112 朝右、X=56、Y=78、单帧≤56t、覆盖 117 基础槽位并清理模板残留）。`,
        `- ③ 动作、判定与 HUD：执行 /frames/normalize-batch 与 /hitboxes/auto-fit 后手调极限伸展/空地/蹲姿，核对 49 项目录动作、换线(#15)、投技(#184)、32×32 头像与双自定义同屏 HUD（确保灵力条配色不被误覆盖）。`,
        `- ④ 七招、终极技与配音：先用模块化原型跑通 7 招，复杂机制再上 Skill-Forge；终极技做完整「起势→命中推进→末击→收招」并测挥空/格挡/异线；8 轨 Z80 DPCM 配音（0=kiai..7=heal，8.18s）先试听 1=hurt 与 6=super，按 DPCM 编码后实机混音定版并排查连打语音抢断。`,
        `- ⑤ 四阶段验收交付：静态体检≥85且 lint/validate 0 错误 → 清洁存档分场景实测 → 开场到结算连续实机录像（含原声） → 导出/安装 .yyhchar 并附出招表与未测项清单（若缺插件/素材则完成可达阶段并如实标明）。`,
        ``,
        `【请先和我对齐角色设定！我的初步想法是（可留空让你给我 3 个原创方案挑选）：】`,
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

    const PROMPT_LABELS = {
      auto: "角色工坊快速启动",
      original: "原创角色全流程",
      vanilla: "原版角色技能魔改",
      skill_forge: "Skill-Forge 68000 机制",
      section: "当前板块精调",
    };

    let currentModalPreset = "original";
    function openAgentPromptModal(preset = "auto") {
      updatePromptSectionLabel();
      currentModalPreset = preset === "auto" ? (isVanillaMod() ? "vanilla" : "original") : preset;
      const modal = $("modalAgentPrompt");
      const ta = $("txtAgentPromptModal");
      if (!modal || !ta) return;
      ta.value = buildCharacterAgentPrompt(currentModalPreset);
      modal.querySelectorAll("[data-modal-preset]").forEach((b) => {
        b.classList.toggle("active", b.dataset.modalPreset === currentModalPreset);
      });
      modal.classList.remove("hidden");
    }

    async function copyCharacterPrompt(preset = "auto") {
      const txt = buildCharacterAgentPrompt(preset);
      const ok = await copyTextSafe(txt);
      const tabName = (CHAR_TAB_INFO[getActiveCharTab()] || CHAR_TAB_INFO.anim).name;
      const resolved = preset === "auto" ? (isVanillaMod() ? "vanilla" : "original") : preset;
      const lbl = resolved === "section" ? `当前板块「${tabName}」` : (PROMPT_LABELS[resolved] || "快速启动");
      if (ok) {
        toast(`📋 已复制「${lbl}」Agent 提示词！直接粘贴给你的 AI Agent 即可开干`);
        const topBtn = $("btnTopCopyPrompt");
        if (topBtn) {
          topBtn.classList.add("copied");
          topBtn.textContent = "✅ 已复制提示词";
          clearTimeout(topBtn._t);
          topBtn._t = setTimeout(() => {
            topBtn.classList.remove("copied");
            topBtn.textContent = "🤖 复制提示词";
          }, 1800);
        }
      } else {
        openAgentPromptModal(resolved);
        toast("剪贴板受限，已在弹窗中展开提示词供手动全选复制", "err");
      }
    }

    const topCopyBtn = $("btnTopCopyPrompt");
    const topMenuBtn = $("btnTopPromptMenu");
    const promptMenu = $("agentPromptMenu");
    const closePromptMenu = () => {
      if (promptMenu) promptMenu.classList.add("hidden");
      if (topMenuBtn) topMenuBtn.setAttribute("aria-expanded", "false");
    };
    if (topCopyBtn) {
      topCopyBtn.onclick = () => {
        closePromptMenu();
        copyCharacterPrompt("auto");
      };
    }
    if (topMenuBtn && promptMenu) {
      topMenuBtn.onclick = (e) => {
        e.stopPropagation();
        updatePromptSectionLabel();
        const willOpen = promptMenu.classList.contains("hidden");
        promptMenu.classList.toggle("hidden", !willOpen);
        topMenuBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
      };
      promptMenu.querySelectorAll("[data-prompt-preset]").forEach((item) => {
        item.onclick = () => {
          const p = item.dataset.promptPreset;
          closePromptMenu();
          if (p === "preview") openAgentPromptModal("auto");
          else copyCharacterPrompt(p);
        };
      });
      document.addEventListener("click", (e) => {
        if (!promptMenu.classList.contains("hidden") && !$("agentPromptWrap")?.contains(e.target)) {
          closePromptMenu();
        }
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          closePromptMenu();
          if ($("modalAgentPrompt") && !$("modalAgentPrompt").classList.contains("hidden")) {
            $("modalAgentPrompt").classList.add("hidden");
          }
        }
      });
    }
    const modalPrompt = $("modalAgentPrompt");
    if (modalPrompt) {
      modalPrompt.querySelectorAll("[data-modal-preset]").forEach((b) => {
        b.onclick = () => {
          currentModalPreset = b.dataset.modalPreset;
          modalPrompt.querySelectorAll("[data-modal-preset]").forEach((x) => {
            x.classList.toggle("active", x === b);
          });
          $("txtAgentPromptModal").value = buildCharacterAgentPrompt(currentModalPreset);
        };
      });
      if ($("btnCloseAgentPrompt")) $("btnCloseAgentPrompt").onclick = () => modalPrompt.classList.add("hidden");
      modalPrompt.onclick = (e) => { if (e.target === modalPrompt) modalPrompt.classList.add("hidden"); };
      if ($("btnCopyAgentPromptModal")) {
        $("btnCopyAgentPromptModal").onclick = async () => {
          const txt = $("txtAgentPromptModal").value;
          const ok = await copyTextSafe(txt);
          if (ok) {
            toast("📋 已复制编辑后的 AI Agent 提示词！");
            modalPrompt.classList.add("hidden");
          } else {
            $("txtAgentPromptModal").select();
            toast("请按 Ctrl+C 复制已选中的提示词", "err");
          }
        };
      }
    }
    const btnCopyPrompt = $("btnCopyAgentPrompt");
    if (btnCopyPrompt) btnCopyPrompt.onclick = () => copyCharacterPrompt("auto");
    if ($("btnPreviewAgentPrompt")) $("btnPreviewAgentPrompt").onclick = () => openAgentPromptModal("auto");
    updatePromptSectionLabel();
    const triggerImpPkg = () => $("fileImportPkg").click();
    $("btnImportPkg").onclick = triggerImpPkg;
    $("btnImportPkg2").onclick = triggerImpPkg;
    $("fileImportPkg").onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const res = await apiPost("/api/projects/import_yyhchar", { data_b64: reader.result });
          await refreshProjectList();
          await loadProject(res.project_id);
          toast(`成功导入社区角色包：${res.project_id}`);
        } catch (err) {
          toast("导入失败: " + err.message, "err");
        }
      };
      reader.readAsDataURL(file);
      e.target.value = "";
    };

    // New Project modal (Original Character OR Vanilla Fighter Skill Mod)
    const populateVanillaFighterSelect = () => {
      const sel = $("newVanillaSlot");
      if (!sel) return;
      const list = state.meta?.vanilla_fighters || [];
      sel.innerHTML = "";
      for (const f of list) {
        const opt = document.createElement("option");
        opt.value = String(f.slot);
        opt.textContent = `Slot ${f.slot} · ${f.name_zh} (${f.name_en})${f.n_hitboxes ? ` — ${f.n_meta}帧 / ${f.n_hitboxes}判定槽` : ""}`;
        sel.appendChild(opt);
      }
      if (!sel.value && list.length) sel.value = "3"; // default Yusuke
    };
    const autoFillVanillaDefaults = () => {
      const list = state.meta?.vanilla_fighters || [];
      const sl = parseInt($("newVanillaSlot")?.value || "3", 10);
      const f = list.find((x) => x.slot === sl);
      const mode = $("newVanillaMode")?.value || "hybrid";
      const modeLbl = { hybrid: "技能扩展", vanilla: "平衡改版", replace: "招式重制" }[mode] || "技能扩展";
      if (f) {
        $("newProjId").value = `mod_${f.name_en.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_${mode}`;
        $("newProjName").value = `${f.name_zh}·${modeLbl}`;
      }
    };
    const setNewProjMode = (mode) => {
      state.newProjMode = mode === "vanilla" ? "vanilla" : "original";
      const isVan = state.newProjMode === "vanilla";
      if ($("btnModeOriginal")) $("btnModeOriginal").classList.toggle("active", !isVan);
      if ($("btnModeVanilla")) $("btnModeVanilla").classList.toggle("active", isVan);
      if ($("newProjVanillaFields")) $("newProjVanillaFields").classList.toggle("hidden", !isVan);
      if ($("newProjOriginalFields")) $("newProjOriginalFields").classList.toggle("hidden", isVan);
      if ($("newProjModalTitle")) {
        $("newProjModalTitle").textContent = isVan ? "⚔️ 从本机 ROM 载入原版角色技能 Mod" : "＋ 新建原创角色工程";
      }
      if (isVan) {
        populateVanillaFighterSelect();
        autoFillVanillaDefaults();
      } else {
        $("newProjId").value = "";
        $("newProjName").value = "";
      }
    };
    const openNewModal = (mode = "original") => {
      setNewProjMode(mode);
      $("modalNewProj").classList.remove("hidden");
    };
    $("btnNewProject").onclick = () => openNewModal("original");
    if ($("btnNewVanillaMod")) $("btnNewVanillaMod").onclick = () => openNewModal("vanilla");
    if ($("btnModeOriginal")) $("btnModeOriginal").onclick = () => setNewProjMode("original");
    if ($("btnModeVanilla")) $("btnModeVanilla").onclick = () => setNewProjMode("vanilla");
    if ($("newVanillaSlot")) $("newVanillaSlot").onchange = autoFillVanillaDefaults;
    if ($("newVanillaMode")) $("newVanillaMode").onchange = autoFillVanillaDefaults;
    $("btnCancelNewProj").onclick = () => $("modalNewProj").classList.add("hidden");
    $("btnConfirmNewProj").onclick = async () => {
      try {
        let res;
        if (state.newProjMode === "vanilla") {
          const sl = parseInt($("newVanillaSlot").value, 10);
          res = await apiPost("/api/projects/from-vanilla", {
            id: $("newProjId").value,
            vanilla_slot: sl,
            name: $("newProjName").value || "",
            skill_mode: $("newVanillaMode").value || "hybrid",
          });
        } else {
          res = await apiPost("/api/projects/create", {
            id: $("newProjId").value,
            name: $("newProjName").value || "新角色",
            kanji: $("newProjKanji").value || "新角",
            title: $("newProjTitle").value || "社区原创斗士",
            clone_from: $("newProjTemplate").value,
          });
        }
        $("modalNewProj").classList.add("hidden");
        await refreshProjectList();
        await loadProject(res.project_id);
        toast(state.newProjMode === "vanilla"
          ? `⚔️ 已从本机 ROM 实时还原原版角色工程：${res.project_id}（零原版素材落盘）`
          : `已创建新角色工程：${res.project_id}`);
      } catch (e) {
        toast("创建失败: " + e.message, "err");
      }
    };

    // Vanilla Skill Mode, View Switcher, Native Stage & Physics Controls (Tab 4)
    if ($("btnViewNativeMoves")) {
      $("btnViewNativeMoves").onclick = () => {
        if (!isVanillaMod()) return;
        state.vanillaSkillView = "native";
        renderVanillaSkillPanel();
      };
    }
    if ($("btnViewBonusSkills")) {
      $("btnViewBonusSkills").onclick = () => {
        if (!isVanillaMod()) return;
        state.vanillaSkillView = "bonus";
        renderVanillaSkillPanel();
        ensureSkillAnimFrames(state.activeSkillKey);
      };
    }
    if ($("btnNativeStageReplay")) {
      $("btnNativeStageReplay").onclick = () => {
        state.nativeSimTick = 0;
        state.nativeSimPaused = false;
        if ($("btnNativeStagePause")) $("btnNativeStagePause").textContent = "⏸ 暂停";
      };
    }
    if ($("btnNativeStagePause")) {
      $("btnNativeStagePause").onclick = () => {
        state.nativeSimPaused = !state.nativeSimPaused;
        $("btnNativeStagePause").textContent = state.nativeSimPaused ? "▶ 播放" : "⏸ 暂停";
      };
    }
    if ($("btnResetAllNativeMoves")) {
      $("btnResetAllNativeMoves").onclick = async () => {
        if (!isVanillaMod() || !state.pid) return;
        try {
          const res = await fetch(`/api/v1/projects/${encodeURIComponent(state.pid)}/native-moves`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ reset: true }),
          }).then((r) => r.json());
          if (!res.ok) throw new Error(res.error || "还原失败");
          state.proj.native_move_overrides = { moves: {}, fx_hitboxes: {} };
          if (res.native_moves_full && state.vanillaInfo) state.vanillaInfo.native_moves_full = res.native_moves_full;
          renderNativeSkillSection();
          toast("已将全部原版必杀参数恢复为官方默认！");
        } catch (err) {
          toast("还原失败: " + err.message, "err");
        }
      };
    }
    if ($("selVanillaSkillMode")) {
      $("selVanillaSkillMode").onchange = (e) => {
        if (!isVanillaMod()) return;
        const m = e.target.value;
        state.proj.vanilla_skill_mode = m;
        if (m === "vanilla") {
          for (const k of Object.keys(state.proj.skills || {})) state.proj.skills[k].enabled = false;
          state.vanillaSkillView = "native";
        } else if (m === "replace") {
          for (const k of Object.keys(state.proj.skills || {})) state.proj.skills[k].enabled = true;
          state.vanillaSkillView = "bonus";
        } else {
          state.vanillaSkillView = "native";
        }
        markDirty(true);
        renderVanillaSkillPanel();
        renderSkillsTab();
        toast(`已切换原版技能挂载模式为：${m.toUpperCase()}`);
      };
    }
    const bindPhysNum = (elId, key, isInt = false) => {
      const el = $(elId);
      if (!el) return;
      el.oninput = () => {
        if (!state.proj) return;
        const phys = state.proj.physics || (state.proj.physics = {});
        const val = isInt ? parseInt(el.value, 10) : parseFloat(el.value);
        if (Number.isNaN(val)) return;
        phys[key] = val;
        if (key === "dizzy_threshold") {
          state.proj.profile.dizzy_threshold = val;
          if ($("profDizzy")) $("profDizzy").value = val;
        }
        markDirty(true);
      };
    };
    bindPhysNum("inpPhysWalk", "walk_speed", false);
    bindPhysNum("inpPhysJump", "jump_velocity", false);
    bindPhysNum("inpPhysGrav", "gravity", false);
    bindPhysNum("inpPhysAir", "air_speed", false);
    bindPhysNum("inpPhysDash", "dash_impulse", false);
    bindPhysNum("inpPhysDizzy", "dizzy_threshold", true);
    bindPhysNum("inpPhysWeight", "weight", true);
    if ($("btnResetVanillaPhysics")) {
      $("btnResetVanillaPhysics").onclick = () => {
        if (!isVanillaMod() || !state.vanillaInfo?.default_physics) return;
        state.proj.physics = { ...state.vanillaInfo.default_physics };
        state.proj.profile.dizzy_threshold = state.proj.physics.dizzy_threshold;
        markDirty(true);
        renderVanillaSkillPanel();
        toast("已还原该角色原版移动与战斗物理参数");
      };
    }

    // Animation controls
    $("animSearch").oninput = renderAnimList;
    $("chkShowAllAnims").onchange = renderAnimList;
    $("btnAnimPlay").onclick = () => {
      state.animPlaying = !state.animPlaying;
      $("btnAnimPlay").textContent = state.animPlaying ? "⏸ 暂停" : "▶ 播放";
    };
    $("btnAnimPrev").onclick = () => {
      const n = currentAnimFrames().length;
      if (!n) return;
      state.kfIdx = (state.kfIdx - 1 + n) % n;
      state.selectedBox = null;
      syncKeyframeInspector(); renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };
    $("btnAnimNext").onclick = () => {
      const n = currentAnimFrames().length;
      if (!n) return;
      state.kfIdx = (state.kfIdx + 1) % n;
      state.selectedBox = null;
      syncKeyframeInspector(); renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };
    $("animSpeed").onchange = (e) => { state.animSpeed = parseFloat(e.target.value); };
    $("animZoom").onchange = (e) => { state.animZoom = parseInt(e.target.value, 10); drawAnimCanvas(); };
    $("animPalSel").onchange = (e) => { state.animPal = e.target.value; renderKeyframeStrip(); drawAnimCanvas(); };
    const syncPhysRuler = (val) => {
      state.physiqueRuler = val || "";
      if ($("selAnimRuler")) $("selAnimRuler").value = state.physiqueRuler;
      if ($("selPixRuler")) $("selPixRuler").value = state.physiqueRuler;
      drawAnimCanvas();
      drawPixelCanvas();
    };
    if ($("selAnimRuler")) $("selAnimRuler").onchange = (e) => syncPhysRuler(e.target.value);
    if ($("selPixRuler")) $("selPixRuler").onchange = (e) => syncPhysRuler(e.target.value);
    ["chkBoxAtk", "chkBoxGrd", "chkBoxHrt", "chkBoxPsh", "chkAnimOnion", "chkAnimFlip"].forEach((id) => {
      $(id).onchange = drawAnimCanvas;
    });

    // Keyframe editing
    $("btnKfAdd").onclick = () => {
      const list = currentAnimFrames();
      const kf = currentKf();
      if (!kf) return;
      list.splice(state.kfIdx + 1, 0, { ...kf, b2: kf.b2 & 0x7f });
      state.kfIdx++;
      markDirty(true);
      renderFrameMeter(); renderKeyframeStrip(); syncKeyframeInspector(); drawAnimCanvas();
    };
    if ($("btnAnimDoubleAll")) {
      $("btnAnimDoubleAll").onclick = () => {
        const list = currentAnimFrames();
        if (!list.length) return;
        for (const f of list) {
          if (f.dur < 255) f.dur = Math.min(254, Math.max(1, Math.round(f.dur * 2)));
        }
        markDirty(true);
        renderFrameMeter(); renderKeyframeStrip(); syncKeyframeInspector();
        toast("已将本动画全部关键帧时长 ×2！");
      };
    }
    if ($("btnAnimFaster")) {
      $("btnAnimFaster").onclick = () => {
        const list = currentAnimFrames();
        if (!list.length) return;
        for (const f of list) {
          if (f.dur < 255) f.dur = Math.max(1, Math.round(f.dur * 0.75));
        }
        markDirty(true);
        renderFrameMeter(); renderKeyframeStrip(); syncKeyframeInspector();
        toast("已将本动画全部关键帧提速 25%！");
      };
    }
    $("btnKfDel").onclick = () => {
      const list = currentAnimFrames();
      if (list.length <= 1) return toast("至少保留 1 个关键帧", "err");
      list.splice(state.kfIdx, 1);
      state.kfIdx = Math.max(0, state.kfIdx - 1);
      markDirty(true);
      renderFrameMeter(); renderKeyframeStrip(); syncKeyframeInspector(); drawAnimCanvas();
    };
    $("btnKfLeft").onclick = () => {
      const list = currentAnimFrames();
      if (state.kfIdx <= 0) return;
      [list[state.kfIdx - 1], list[state.kfIdx]] = [list[state.kfIdx], list[state.kfIdx - 1]];
      state.kfIdx--;
      markDirty(true);
      renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };
    $("btnKfRight").onclick = () => {
      const list = currentAnimFrames();
      if (state.kfIdx >= list.length - 1) return;
      [list[state.kfIdx + 1], list[state.kfIdx]] = [list[state.kfIdx], list[state.kfIdx + 1]];
      state.kfIdx++;
      markDirty(true);
      renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };

    const bindKfNum = (id, key, min, max) => {
      $(id).oninput = async () => {
        const kf = currentKf();
        if (!kf) return;
        kf[key] = Math.max(min, Math.min(max, parseInt($(id).value, 10) || 0));
        markDirty(true);
        if (key === "hb_slot") await ensureFramePixels(frameNameForHbSlot(kf.hb_slot));
        renderFrameMeter(); renderKeyframeStrip(); syncKeyframeInspector(); drawAnimCanvas();
      };
    };
    bindKfNum("inpKfDur", "dur", 1, 255);
    $("inpKfHbSlot").oninput = async () => {
      const kf = currentKf();
      if (!kf) return;
      const maxHb = Math.max(180, (state.proj?.hitboxes?.length || 181) - 1);
      kf.hb_slot = Math.max(0, Math.min(maxHb, parseInt($("inpKfHbSlot").value, 10) || 0));
      markDirty(true);
      await ensureFramePixels(frameNameForHbSlot(kf.hb_slot));
      renderFrameMeter(); renderKeyframeStrip(); syncKeyframeInspector(); drawAnimCanvas();
    };
    bindKfNum("inpKfDx", "dx", -64, 64);
    bindKfNum("inpKfDy", "dy", -80, 40);
    ["inpKfB2", "inpKfB3", "inpKfB4"].forEach((id, i) => {
      const key = ["b2", "b3", "b4"][i];
      $(id).onchange = () => {
        const kf = currentKf();
        if (!kf) return;
        kf[key] = parseByte($(id).value, kf[key]);
        $(id).value = hex2(kf[key]);
        markDirty(true);
      };
    });
    $("selKfFrame").onchange = async (e) => {
      const hb = currentHb();
      if (!hb) return;
      state.proj.slot_to_frame[String(hb.meta_slot)] = e.target.value;
      await ensureFramePixels(e.target.value);
      markDirty(true);
      renderKeyframeStrip(); drawAnimCanvas();
    };

    // Hitbox inspector bindings
    $("inpHbMetaSlot").oninput = async () => {
      const hb = currentHb();
      if (!hb) return;
      const maxMeta = Math.max(155, (state.vanillaInfo?.n_meta || 156) - 1);
      hb.meta_slot = Math.max(0, Math.min(maxMeta, parseInt($("inpHbMetaSlot").value, 10) || 0));
      await ensureFramePixels(frameNameForHbSlot(currentKf().hb_slot));
      markDirty(true);
      renderKeyframeStrip(); drawAnimCanvas();
    };
    const ensureAtkHdr = (hb) => hb.attack_hdr || (hb.attack_hdr = { damage: 8, chip_stun: 3, hit_prop: 0x0c, hit_flag: 0x10 });
    $("inpAtkDmg").oninput = () => { const hb = currentHb(); if (!hb) return; ensureAtkHdr(hb).damage = Math.max(0, Math.min(223, parseInt($("inpAtkDmg").value, 10) || 0)); markDirty(true); renderFrameMeter(); };
    $("inpAtkChip").oninput = () => { const hb = currentHb(); if (!hb) return; ensureAtkHdr(hb).chip_stun = Math.max(0, Math.min(127, parseInt($("inpAtkChip").value, 10) || 0)); markDirty(true); };
    $("inpAtkProp").onchange = () => { const hb = currentHb(); if (!hb) return; ensureAtkHdr(hb).hit_prop = parseByte($("inpAtkProp").value, 0x0c); $("inpAtkProp").value = hex2(hb.attack_hdr.hit_prop); markDirty(true); };
    $("inpAtkFlag").onchange = () => { const hb = currentHb(); if (!hb) return; ensureAtkHdr(hb).hit_flag = parseByte($("inpAtkFlag").value, 0x10); $("inpAtkFlag").value = hex2(hb.attack_hdr.hit_flag); markDirty(true); };

    $("btnAddAtkBox").onclick = () => {
      const hb = currentHb(); if (!hb) return;
      hb.attack_boxes = hb.attack_boxes || [];
      ensureAtkHdr(hb);
      if (hb.attack_hdr.damage === 0) hb.attack_hdr.damage = 10;
      hb.attack_boxes.push({ cx: 22, cy: -38, hw: 16, hh: 10 });
      state.selectedBox = { type: "attack", idx: hb.attack_boxes.length - 1 };
      markDirty(true);
      syncKeyframeInspector(); renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };
    $("btnAddHrtBox").onclick = () => {
      const hb = currentHb(); if (!hb) return;
      hb.hurtboxes = hb.hurtboxes || [];
      hb.hurtboxes.push({ cx: 0, cy: -34, hw: 10, hh: 14 });
      state.selectedBox = { type: "hurt", idx: hb.hurtboxes.length - 1 };
      markDirty(true);
      renderBoxList(); drawAnimCanvas();
    };
    $("btnAddGrdBox").onclick = () => {
      const hb = currentHb(); if (!hb) return;
      hb.guard_boxes = hb.guard_boxes || [];
      hb.guard_boxes.push({ cx: 24, cy: -38, hw: 20, hh: 14 });
      state.selectedBox = { type: "guard", idx: hb.guard_boxes.length - 1 };
      markDirty(true);
      renderBoxList(); drawAnimCanvas();
    };
    $("btnTogglePsh").onclick = () => {
      const hb = currentHb(); if (!hb) return;
      hb.pushbox = hb.pushbox ? null : { cx: 0, cy: -14, hw: 9, hh: 26 };
      state.selectedBox = hb.pushbox ? { type: "push", idx: 0 } : null;
      markDirty(true);
      renderBoxList(); drawAnimCanvas();
    };
    $("btnDelSelBox").onclick = () => {
      const hb = currentHb(); if (!hb || !state.selectedBox) return;
      const { type, idx } = state.selectedBox;
      if (type === "attack") hb.attack_boxes.splice(idx, 1);
      else if (type === "hurt") hb.hurtboxes.splice(idx, 1);
      else if (type === "guard") hb.guard_boxes.splice(idx, 1);
      else if (type === "push") hb.pushbox = null;
      state.selectedBox = null;
      markDirty(true);
      renderBoxList(); renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };

    // Quick frame scale/align & Smart Hitbox Auto-Fit inside Tab 1 (Animation & Hitbox Studio)
    const getCurAnimFrame = () => {
      const kf = currentKf();
      return kf ? frameNameForHbSlot(kf.hb_slot) : null;
    };
    const getRefIdleHeight = () => {
      const fi = state.framesInfo.find((x) => x.name === "idle_2") || state.framesInfo.find((x) => x.name === "idle_1");
      return (fi && fi.bbox) ? (fi.bbox[3] - fi.bbox[1] + 1) : 64;
    };
    if ($("btnAnimScaleDown")) {
      $("btnAnimScaleDown").onclick = () => {
        const fn = getCurAnimFrame();
        if (fn) applyFrameTransform(fn, { scale: 0.90, align: "keep_anchor" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnAnimScaleUp")) {
      $("btnAnimScaleUp").onclick = () => {
        const fn = getCurAnimFrame();
        if (fn) applyFrameTransform(fn, { scale: 1.11, align: "keep_anchor" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnAnimCenterGround")) {
      $("btnAnimCenterGround").onclick = () => {
        const fn = getCurAnimFrame();
        if (fn) applyFrameTransform(fn, { scale: 1.0, align: "center_ground" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnAnimMatchIdle")) {
      $("btnAnimMatchIdle").onclick = () => {
        const fn = getCurAnimFrame();
        if (fn) {
          const refH = getRefIdleHeight();
          applyFrameTransform(fn, { target_height: refH, align: "center_ground" }, `✅ ${fn} 已匹配待机身高 (~${refH}px) 并居中贴地`).catch((e) => toast(e.message, "err"));
        }
      };
    }
    if ($("btnAutoFitHbOne")) {
      $("btnAutoFitHbOne").onclick = () => {
        const kf = currentKf();
        if (kf) runAutoFitHitboxes(kf.hb_slot).catch((e) => toast("自动贴合失败: " + e.message, "err"));
      };
    }
    if ($("btnAutoFitHbAll")) {
      $("btnAutoFitHbAll").onclick = () => runAutoFitHitboxes(null).catch((e) => toast("全量自动贴合失败: " + e.message, "err"));
    }

    [["inpBoxCx", "cx"], ["inpBoxCy", "cy"], ["inpBoxHw", "hw"], ["inpBoxHh", "hh"]].forEach(([id, prop]) => {
      $(id).oninput = () => {
        const box = getBoxObj(currentHb(), state.selectedBox);
        if (!box) return;
        box[prop] = parseInt($(id).value, 10) || 0;
        if (prop === "hw" || prop === "hh") box[prop] = Math.max(1, Math.min(120, box[prop]));
        markDirty(true);
        renderBoxList(); drawAnimCanvas();
      };
    });

    // Pixel Studio controls
    $("spriteSearch").oninput = renderSpriteGrid;
    document.querySelectorAll(".tool-btn").forEach((b) => { b.onclick = () => setPixTool(b.dataset.tool); });
    $("brushSize").onchange = (e) => { state.pixBrush = parseInt(e.target.value, 10); };
    $("pixPalSel").onchange = (e) => { state.pixPal = e.target.value; renderMiniPalette(); renderSpriteGrid(); drawPixelCanvas(); };
    $("chkVdpGrid").onchange = drawPixelCanvas;
    $("chkGroundLine").onchange = drawPixelCanvas;
    $("chkPixOnion").onchange = async () => {
      const fn = $("selOnionFrame").value;
      if (fn) await ensureFramePixels(fn);
      drawPixelCanvas();
    };
    $("selOnionFrame").onchange = async () => {
      const fn = $("selOnionFrame").value;
      if (fn) await ensureFramePixels(fn);
      drawPixelCanvas();
    };
    $("btnPixUndo").onclick = () => {
      if (!state.pixUndo.length) return;
      state.pixelCache.set(state.activeFrame, state.pixUndo.pop());
      state.pixDirty = true;
      updatePixelFrameInfo(); drawPixelCanvas();
    };
    $("btnNudgeL").onclick = () => nudgeActiveFrame(-1, 0);
    $("btnNudgeR").onclick = () => nudgeActiveFrame(1, 0);
    $("btnNudgeU").onclick = () => nudgeActiveFrame(0, -1);
    $("btnNudgeD").onclick = () => nudgeActiveFrame(0, 1);
    $("btnAutoGround").onclick = () => {
      const arr = state.pixelCache.get(state.activeFrame);
      if (!arr) return;
      const d = analyzePixelsLocal(arr);
      if (d.footY > 0) nudgeActiveFrame(0, GROUND_Y - 1 - d.footY);
    };
    $("btnFlipH").onclick = () => {
      const arr = state.pixelCache.get(state.activeFrame);
      if (!arr) return;
      pushPixUndo();
      const next = new Uint8Array(CANVAS_W * CANVAS_H);
      for (let y = 0; y < CANVAS_H; y++) {
        for (let x = 0; x < CANVAS_W; x++) next[y * CANVAS_W + (CANVAS_W - 1 - x)] = arr[y * CANVAS_W + x];
      }
      state.pixelCache.set(state.activeFrame, next);
      state.pixDirty = true;
      markDirty(true);
      updatePixelFrameInfo(); drawPixelCanvas();
    };
    $("btnSaveFrame").onclick = () => saveActiveFramePixels().catch((e) => toast(e.message, "err"));
    if ($("btnPixCenterGround")) {
      $("btnPixCenterGround").onclick = () => {
        if (state.activeFrame) applyFrameTransform(state.activeFrame, { scale: 1.0, align: "center_ground" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnPixScaleDown")) {
      $("btnPixScaleDown").onclick = () => {
        if (state.activeFrame) applyFrameTransform(state.activeFrame, { scale: 0.90, align: "keep_anchor" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnPixScaleUp")) {
      $("btnPixScaleUp").onclick = () => {
        if (state.activeFrame) applyFrameTransform(state.activeFrame, { scale: 1.11, align: "keep_anchor" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnPixScaleApply")) {
      $("btnPixScaleApply").onclick = () => {
        const pct = Math.max(40, Math.min(250, parseFloat($("inpPixScalePct")?.value) || 100));
        if (state.activeFrame) applyFrameTransform(state.activeFrame, { scale: pct / 100.0, align: "keep_anchor" }).catch((e) => toast(e.message, "err"));
      };
    }
    if ($("btnScaleAllFrames")) {
      $("btnScaleAllFrames").onclick = async () => {
        if (isVanillaMod()) return;
        const raw = window.prompt("输入目标站姿高度 (px)：\n参照原版：浦饭=63px · 桑原=71px · 仙水=80px\n将自动等比缩放全部帧并重算 181 个判定框！", "71");
        if (!raw) return;
        const th = parseInt(raw, 10);
        if (!Number.isFinite(th) || th < 40 || th > 96) return toast("请输入 40~96 之间的目标像素高度", "err");
        try {
          if (state.dirty || state.pixDirty) await saveProject();
          toast(`正在等比缩放全角色帧至 ${th}px 并重算 181 个判定框...`, "ok");
          const rep = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/frames/scale-all`, {
            target_stand_height: th,
            also_autofit_hitboxes: true,
          });
          await loadProject(state.pid);
          toast(`✅ 已将全角色等比缩放 ×${rep.requested_scale}（${rep.old_stand_height}→${rep.new_stand_height}px · ${rep.frames_scaled} 帧 + 181 框重算）！`);
        } catch (err) {
          toast("全角色缩放失败: " + err.message, "err");
        }
      };
    }
    if ($("btnPixNormalizeAll")) {
      $("btnPixNormalizeAll").onclick = () => runBatchNormalizeFrames().catch((e) => toast("批量归一化失败: " + e.message, "err"));
    }

    const pCanvas = $("pixelCanvas");
    pCanvas.addEventListener("mousedown", (ev) => {
      if (state.pixTool !== "picker") pushPixUndo();
      state.pixDrawing = true;
      applyPixelAt(ev);
    });
    pCanvas.addEventListener("mousemove", (ev) => {
      if (state.pixDrawing) applyPixelAt(ev);
      else {
        const rect = pCanvas.getBoundingClientRect();
        const x = Math.floor(((ev.clientX - rect.left) / rect.width) * CANVAS_W);
        const y = Math.floor(((ev.clientY - rect.top) / rect.height) * CANVAS_H);
        $("pixCoordInfo").textContent = `坐标 (${x}, ${y}) · 当前画笔色 Index ${state.pixColor} · 脚底基线 Y=78`;
      }
    });
    window.addEventListener("mouseup", () => { state.pixDrawing = false; });

    // PNG Import Modal
    const openImportModal = (defaultName) => {
      $("impFrameName").value = defaultName;
      $("impFrameFile").value = "";
      $("modalImportPng").classList.remove("hidden");
    };
    $("btnOpenImportPng").onclick = () => openImportModal("custom_pose_1");
    $("btnReplaceCurrentPng").onclick = () => openImportModal(state.activeFrame);
    $("btnCancelImpPng").onclick = () => $("modalImportPng").classList.add("hidden");
    $("btnConfirmImpPng").onclick = () => {
      const file = $("impFrameFile").files[0];
      const fname = $("impFrameName").value.trim();
      if (!file || !fname) return toast("请填写帧名称并选择图片文件", "err");
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/frame_import`, {
            name: fname,
            png_b64: reader.result,
            mode: $("impFrameMode").value,
            target_height: parseInt($("impTargetH").value, 10) || 68,
            strip_greenscreen: $("impStripGreen").checked,
            auto_fit: $("impAutoFit").checked,
            preset: $("impAiPreset")?.checked ? "ai_concept" : "standard",
          });
          state.pixelCache.set(fname, b64ToUint8(res.pixels_b64));
          const existing = state.framesInfo.find((x) => x.name === fname);
          const metaObj = { name: fname, ...res.diag, air: $("impFrameMode").value === "air" };
          if (existing) Object.assign(existing, metaObj);
          else { state.framesInfo.push(metaObj); state.framesInfo.sort((a, b) => a.name.localeCompare(b.name)); }
          state.totalTiles = state.framesInfo.reduce((acc, f) => acc + (f.tiles || 0), 0);
          $("modalImportPng").classList.add("hidden");
          updateBankMeter();
          await selectSpriteFrame(fname);
          toast(`已导入 ${fname} (${res.diag.tiles} tiles)`);
        } catch (err) {
          toast("导入失败: " + err.message, "err");
        }
      };
      reader.readAsDataURL(file);
    };

    // Palettes tab
    document.querySelectorAll(".pal-tab").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll(".pal-tab").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        state.editPalKey = b.dataset.pal;
        renderPaletteTab();
      };
    });
    $("palPreviewFrame").onchange = renderPal4PPreviews;
    $("btnAutoPal").onclick = async () => {
      try {
        const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/auto_palettes`, { p1: state.proj.palettes.p1 });
        state.proj.palettes = res.palettes;
        renderPaletteTab();
        toast("已生成 HUD 安全的 2P/3P/4P 配色！");
      } catch (e) {
        toast(e.message, "err");
      }
    };

    // Skill Stage & FX Sprite Workshop bindings
    if ($("btnStageReplay")) {
      $("btnStageReplay").onclick = () => {
        state.skillSimTick = 0;
        state.skillSimPaused = false;
        if ($("btnStagePause")) $("btnStagePause").textContent = "⏸ 暂停";
      };
    }
    if ($("btnStagePause")) {
      $("btnStagePause").onclick = () => {
        state.skillSimPaused = !state.skillSimPaused;
        $("btnStagePause").textContent = state.skillSimPaused ? "▶ 继续" : "⏸ 暂停";
      };
    }
    document.querySelectorAll(".fx-tool-btn").forEach((b) => {
      b.onclick = () => setFxTool(b.dataset.fxtool);
    });
    if ($("selFxSlotStyle")) {
      $("selFxSlotStyle").onchange = async (e) => {
        try {
          const rep = await apiPatch(`/api/projects/${encodeURIComponent(state.pid)}/fx`, {
            slot_styles: { [state.activeFxKey]: e.target.value },
          });
          state.fxReport = rep;
          if (state.proj) state.proj.fx_config = rep.fx_config;
          state.fxPixelCache.delete(state.activeFxKey);
          await ensureFxPixels(state.activeFxKey);
          renderFxWorkshop();
          toast(`已切换特效「${state.activeFxKey}」风格`);
        } catch (err) { toast(err.message, "err"); }
      };
    }
    if ($("selFxSlotSym")) {
      $("selFxSlotSym").onchange = async (e) => {
        try {
          const rep = await apiPatch(`/api/projects/${encodeURIComponent(state.pid)}/fx`, {
            slot_symmetry: { [state.activeFxKey]: e.target.value },
          });
          state.fxReport = rep;
          if (state.proj) state.proj.fx_config = rep.fx_config;
          renderFxWorkshop();
          toast(`已设置特效「${state.activeFxKey}」硬件镜像模式：${e.target.value}`);
        } catch (err) { toast(err.message, "err"); }
      };
    }
    if ($("btnFxSave")) {
      $("btnFxSave").onclick = () => saveActiveFxPixels().catch((e) => toast(e.message, "err"));
    }
    if ($("btnFxReset")) {
      $("btnFxReset").onclick = async () => {
        try {
          const rep = await apiDelete(`/api/projects/${encodeURIComponent(state.pid)}/fx/${encodeURIComponent(state.activeFxKey)}`);
          state.fxReport = rep;
          state.fxDirty = false;
          state.fxPixelCache.delete(state.activeFxKey);
          await ensureFxPixels(state.activeFxKey);
          renderFxWorkshop();
          toast(`已重置「${state.activeFxKey}」为风格自动生成`);
        } catch (err) { toast(err.message, "err"); }
      };
    }
    if ($("btnFxImportPng")) {
      $("btnFxImportPng").onclick = () => $("fileFxPng").click();
    }
    if ($("fileFxPng")) {
      $("fileFxPng").onchange = (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = async () => {
          try {
            const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/fx/${encodeURIComponent(state.activeFxKey)}/import`, {
              png_b64: reader.result,
              strip_greenscreen: Boolean($("chkFxGreen")?.checked),
            });
            state.fxReport = rep;
            state.fxDirty = false;
            state.fxPixelCache.delete(state.activeFxKey);
            await ensureFxPixels(state.activeFxKey);
            renderFxWorkshop();
            toast(`✨ 已导入 PNG 替换特效「${state.activeFxKey}」！`);
          } catch (err) { toast("导入特效图失败: " + err.message, "err"); }
        };
        reader.readAsDataURL(file);
        e.target.value = "";
      };
    }
    const fxCanvas = $("fxEditorCanvas");
    if (fxCanvas) {
      fxCanvas.addEventListener("contextmenu", (e) => e.preventDefault());
      fxCanvas.addEventListener("mousedown", (e) => {
        state.fxDrawing = true;
        paintFxCanvasAt(e, e.button === 2);
      });
      fxCanvas.addEventListener("mousemove", (e) => {
        if (state.fxDrawing) paintFxCanvasAt(e, (e.buttons & 2) !== 0);
      });
      window.addEventListener("mouseup", () => { state.fxDrawing = false; });
    }

    // Voices & SFX tab
    $("btnVoiceSynthAll").onclick = async () => {
      try {
        if (isVanillaMod()) {
          const ok = window.confirm("当前是原版角色工程，已自动还原官方 ROM 原版语音。\n确定要用程序合成的原创配音覆盖全部语音槽位吗？（覆盖后仍可对单轨点击「↺ 还原原版」恢复）");
          if (!ok) return;
        }
        stopVoicePlayback();
        toast("正在合成 100% 原创复古气合/必杀配音并编译 Z80 语音银行...");
        const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/voices/synth-defaults`, { only_empty: false });
        applyVoiceReport(rep);
        toast(`✅ 已生成 ${(rep.slots || []).length} 轨原创配音 (${(rep.custom_bank_bytes ?? rep.total_bytes).toLocaleString()} / 32,768 B)！`);
      } catch (e) { toast("合成失败: " + e.message, "err"); }
    };
    $("btnVoicePlayAll").onclick = () => playAllVoicesSequence();
    $("fileVoiceWav").onchange = (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const slot = state.voiceUploadSlot;
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          stopVoicePlayback();
          toast(`正在导入并转码槽位 #${slot} 到 MD 8kHz 4-bit DPCM...`);
          const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/voices/${slot}`, {
            wav_b64: reader.result,
          });
          applyVoiceReport(rep);
          toast(`✅ 槽位 #${slot} 语音已写入 Z80 银行！正在试听 MD 实机音质...`);
          playVoiceSlot(slot, "dpcm");
        } catch (err) {
          toast("导入语音失败: " + err.message, "err");
        }
      };
      reader.readAsDataURL(file);
      e.target.value = "";
    };

    // Profile tab
    [["profName", "name"], ["profTitle", "title"], ["profAuthor", "author"], ["profVersion", "version"], ["profNotes", "notes"]].forEach(([id, k]) => {
      $(id).oninput = () => { state.proj.profile[k] = $(id).value; markDirty(true); };
    });
    $("profDizzy").oninput = () => { state.proj.profile.dizzy_threshold = parseInt($("profDizzy").value, 10) || 48; markDirty(true); };
    $("btnGenKanji").onclick = async () => {
      try {
        const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/kanji`, { text: $("profKanji").value });
        state.kanjiB64 = res.kanji_b64;
        state.proj.profile.kanji = $("profKanji").value;
        $("imgKanjiPreview").src = res.kanji_b64;
        toast("32×16 点阵名牌已生成！");
      } catch (e) { toast(e.message, "err"); }
    };
    $("btnUploadPortrait").onclick = () => $("filePortrait").click();
    $("filePortrait").onchange = (e) => {
      const f = e.target.files[0]; if (!f) return;
      const r = new FileReader();
      r.onload = async () => {
        try {
          const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/portrait`, { png_b64: r.result });
          state.portraitB64 = res.portrait_b64;
          $("imgPortraitPreview").src = res.portrait_b64;
          toast("32×32 HUD 头像已量化保存！");
        } catch (err) { toast(err.message, "err"); }
      };
      r.readAsDataURL(f);
      e.target.value = "";
    };

    setupAnimCanvasDrag();
  }

  window.__yyhOnLangChange?.(() => {
    const m = $("modalAgentPrompt");
    const ta = $("txtAgentPromptModal");
    if (m && ta && !m.classList.contains("hidden")) {
      const actBtn = $("agentPromptModalTabs")?.querySelector("[data-modal-preset].btn-secondary");
      ta.value = buildCharacterAgentPrompt(actBtn?.dataset?.modalPreset || "auto");
    }
    try { renderAnimCanvas(); } catch {}
  });

  bindEvents();
  requestAnimationFrame(animLoop);
  boot();
})();
