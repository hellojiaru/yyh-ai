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

    // v2.2 Co-Creation, Revision Merge, Snapshots, Review & Honest Acceptance
    revision: "",
    contentHash: "",
    isExample: false,
    baseProjSnapshot: null,
    lastAcceptance: null,
    reviewState: { status: "pending", approved_items: [], feedback_history: [] },
    snapshots: [],
    viewMode: "cocreate", // "cocreate" | "editor"
    ccRoute: "vanilla_tuning",
    loadSeq: 0,
    accReqSeq: 0,
    taskReqSeq: 0,
    pendingConflict: null,
    lastCopiedRevision: null,
    animComparison: null,
    diffSummary: null,
    hbEditScopeMode: "isolate", // "isolate" | "linked_confirmed" (B01)
    hbIsolationNotice: null,
    approvedConflictPending: null, // (B05)
    damageTargetMode: "config_damage", // "config_damage" | "runtime_hp_drop" (B02)
    visualCompare: { mode: "vanilla", data: null, tick: 0, playing: false, timer: null, loading: false },
    pendingRound2Spec: null,
    feedbackRelativeChoice: "",
    deliveryInfo: null,

    // v2.2.1 Unified Co-Creation Draft Store, Target Resolver & Cross-Studio Isolation
    draftsByRoute: {},
    targetFighterSlot: null,
    targetMoveId: "",
    targetAspect: "",
    targetLocked: false,
    targetConfirmed: false,
    targetResolution: null,
    hdSourceRef: "",
    lastRetryAction: null,
    lastBuiltTaskMeta: null,
    modalTextManuallyEdited: false,
    visualCompareMode: "vanilla",
    visualCompareData: null,
    visualCompareTick: 0,
    visualComparePlaying: false,
    visualCompareTimer: null,
    pendingRound2Spec: null,
    playtestedRevision: null,
  };

  function deepClone(obj) {
    return obj == null ? obj : JSON.parse(JSON.stringify(obj));
  }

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
    if ($("dirtyDot")) $("dirtyDot").classList.toggle("hidden", !flag);
    if (flag && state.lastAcceptance && !state.lastAcceptance.stale) {
      state.lastAcceptance = { ...state.lastAcceptance, stale: true };
      renderAcceptanceSummary(state.lastAcceptance);
      updateCreationStepper();
    }
  }

  async function apiPostRaw(url, body = {}) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const rawText = await r.text();
    let j = null;
    let parseError = "";
    try {
      j = rawText ? JSON.parse(rawText) : null;
    } catch (err) {
      parseError = err?.message || "Invalid JSON";
    }
    const isObj = Boolean(j && typeof j === "object");
    return {
      status: r.status,
      ok: r.ok,
      json_valid: isObj,
      raw_text: rawText,
      data: isObj
        ? j
        : {
            ok: false,
            error: parseError
              ? `服务端返回非 JSON 响应 (${parseError})`
              : (rawText.trim() ? rawText.trim().slice(0, 240) : `HTTP ${r.status}（空响应）`),
          },
    };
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
      populateCoCreateFighterSelect();
      await refreshProjectList();
      if (state.projects.length > 0) {
        await loadProject(state.projects[0].id);
      } else {
        // Fresh empty workspace (E01): clear stale default animId/frame and render Starter Home cleanly!
        state.pid = null;
        state.proj = null;
        state.animId = "";
        state.activeFrame = "";
        state.activeSkillKey = "";
        state.ccRoute = "vanilla_tuning";
        renderCoCreateHome();
        updateCreationStepper();
      }
      if (window.__yyhPendingHandoff) {
        const h = window.__yyhPendingHandoff;
        window.__yyhPendingHandoff = null;
        applyStudioHandoff(h);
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
      const exPrefix = p.is_example ? "[示例] " : "";
      opt.textContent = p.project_kind === "vanilla_mod"
        ? `${exPrefix}⚡ ${p.name} (原版技能Mod)`
        : `${exPrefix}${p.name} (${p.n_frames}帧)`;
      sel.appendChild(opt);
    }
    if (state.pid) sel.value = state.pid;
    refreshOpponentModSelect();
    renderCoCreateWorksList();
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

  async function loadProject(pid, opts = {}) {
    const seq = ++state.loadSeq;
    const prevPid = state.pid;
    const prevAnimId = state.animId;
    const prevKfIdx = state.kfIdx;
    const prevFrame = state.activeFrame;
    const res = await apiGet(`/api/projects/${encodeURIComponent(pid)}`);
    if (seq !== state.loadSeq) return; // Ignore stale out-of-order project load!

    state.pid = pid;
    state.proj = res.project;
    state.revision = res.revision || "";
    state.contentHash = res.content_hash || "";
    state.isExample = Boolean(res.is_example || pid === "azure_fang");
    state.baseProjSnapshot = deepClone(res.project);
    state.lastAcceptance = res.last_acceptance || null;
    state.reviewState = res.review || { status: "pending", approved_items: [], feedback_history: [] };
    state.damageTargetMode = state.reviewState.active_intent?.damage_target_mode || "config_damage";
    state.deliveryInfo = state.reviewState?.delivery || null;
    state.snapshots = res.snapshots || [];
    state.diffSummary = null;
    state.pendingRound2Spec = null;
    state.feedbackRelativeChoice = "";
    state.hbEditScopeMode = "isolate";
    state.hbIsolationNotice = null;
    state.hbLinkedAuthorizedAnims = [];
    state.approvedConflictPending = null;
    state.startValueMismatchConfirmed = "";
    state.modalIsRepair = false;
    state.modalRepairSpec = null;
    state.lastGeneratedPromptText = "";
    stopVisualComparePlayback();
    if ($("ccNextRoundBox")) { $("ccNextRoundBox").classList.add("hidden"); $("ccNextRoundBox").innerHTML = ""; }
    if ($("ccFeedbackDisambig")) { $("ccFeedbackDisambig").classList.add("hidden"); $("ccFeedbackDisambig").innerHTML = ""; }
    if ($("ccApprovedConflictBar")) { $("ccApprovedConflictBar").classList.add("hidden"); $("ccApprovedConflictBar").innerHTML = ""; }
    if ($("ccReviewApprovedConflictBar")) { $("ccReviewApprovedConflictBar").classList.add("hidden"); $("ccReviewApprovedConflictBar").innerHTML = ""; }
    if (prevPid !== pid) {
      state.accReqSeq++; // Cancel any in-flight acceptance response belonging to previous project!
      state.lastCopiedRevision = null;
      if ($("ccReceiptBanner")) $("ccReceiptBanner").classList.add("hidden");
    }
    if (prevPid === pid && opts.clearReceipt) {
      state.accReqSeq++;
      state.lastCopiedRevision = null;
      if ($("ccReceiptBanner")) $("ccReceiptBanner").classList.add("hidden");
    }
    if (prevPid !== pid && !opts.clearReceipt && state.reviewState.active_intent?.confirmed_by_player
        && !state.reviewState.active_intent.unbound_manual_prompt && $("ccReceiptBanner") && $("ccReceiptText")) {
      $("ccReceiptText").textContent = "已载入上次确认的任务。Agent 写回后可检查本轮变化。";
      $("ccReceiptBanner").classList.remove("hidden");
    }
    state.framesInfo = res.frames_info || [];
    state.totalTiles = res.total_tiles || 0;
    state.portraitB64 = res.portrait_b64 || "";
    state.kanjiB64 = res.kanji_b64 || "";
    state.lastBuild = res.last_build || null;
    state.officialRom = res.official_rom || state.meta?.official_rom || null;
    state.vanillaInfo = res.vanilla_info || null;
    state.voiceSummary = res.voice_summary || null;
    state.voiceReport = null;
    state.pendingConflict = null;
    if ($("externalUpdateBanner")) $("externalUpdateBanner").classList.add("hidden");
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
    if ($("csRevBadge")) $("csRevBadge").textContent = state.revision ? `版本 ${state.revision}` : "";
    if ($("csExampleBadge")) $("csExampleBadge").classList.toggle("hidden", !state.isExample);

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
    const keepSel = Boolean(opts.preserveSelection && prevPid === pid);
    const savedIntentAid = state.reviewState?.active_intent?.target_anim_id != null
      ? String(state.reviewState.active_intent.target_anim_id)
      : "";
    const defaultAnim = (keepSel && state.proj.animations[prevAnimId])
      ? prevAnimId
      : ((savedIntentAid && state.proj.animations[savedIntentAid])
        ? savedIntentAid
        : (state.proj.animations["130"] && van ? "130" : (state.proj.animations["128"] ? "128" : Object.keys(state.proj.animations)[0] || "0")));
    await selectAnim(defaultAnim, keepSel ? prevKfIdx : null);

    renderSpriteGrid();
    const firstFr = (keepSel && state.framesInfo.some((f) => f.name === prevFrame))
      ? prevFrame
      : (state.framesInfo.find((f) => f.name === "idle_1" || f.name === "rom_slot_001")?.name || state.framesInfo[0]?.name || "idle_1");
    await selectSpriteFrame(firstFr);

    renderPaletteTab();
    await loadFxReport();
    renderVanillaSkillPanel();
    renderSkillsTab();
    await loadVoicesReport();
    renderBuildReport();
    renderAcceptanceSummary(state.lastAcceptance);
    refreshDiffSummary();
    refreshQualityAudit(false);
    refreshSkillLint();
    const sheetLnk = $("lnkRenderSheet");
    if (sheetLnk) sheetLnk.href = `/api/v1/projects/${encodeURIComponent(pid)}/render-sheet?pal=p1`;
    if ($("autoAcceptanceSheetWrap")) {
      const showSheet = Boolean(state.lastAcceptance && !state.lastAcceptance.stale && state.lastAcceptance.acceptance_sheet_url);
      $("autoAcceptanceSheetWrap").classList.toggle("hidden", !showSheet);
      if (showSheet && $("imgAutoAccSheet")) {
        $("imgAutoAccSheet").src = `${state.lastAcceptance.acceptance_sheet_url}?t=${Date.now()}`;
      }
    }
    // Sync Co-Creation Home defaults to active project kind
    if (prevPid !== pid) {
      state.ccRoute = van ? "vanilla_tuning" : (state.reviewState?.feedback_history?.length ? "continue" : "original");
    }
    renderCoCreateHome();
    updateCreationStepper();
    if (!opts.silent) toast(`已载入工程：${state.proj.profile.name}`);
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
      updateCreationStepper();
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
    if (m.walk_cycle_ticks !== undefined || m.hud_body_leak_count !== undefined) {
      lines.push(
        `🛡️ v2.1 诚实工艺核查: 步态周期 ${m.walk_cycle_ticks ?? "-"}f · 体表 HUD 串色帧 ${m.hud_body_leak_count ?? 0} · 启用技能 ${m.enabled_skill_count ?? "-"} (Skill-Forge 脚本 ${m.custom_script_skill_count ?? 0})`
      );
    }
    if (rep.honest_craft_hints && rep.honest_craft_hints.length) {
      lines.push("💡 1994 原版质感提分提示:");
      rep.honest_craft_hints.forEach((h) => lines.push("  - " + h));
    }
    return lines.join("\n");
  }

  async function refreshDiffSummary() {
    if (!state.pid) { state.diffSummary = null; return null; }
    const reqPid = state.pid;
    try {
      const res = await apiGet(`/api/v1/projects/${encodeURIComponent(reqPid)}/diff-summary`);
      if (state.pid !== reqPid) return null;
      state.diffSummary = res;
      updateCreationStepper();
      return res;
    } catch {
      return null;
    }
  }

  function updateCreationStepper() {
    const stepper = $("creationStepper");
    if (!stepper) return;
    if (!state.proj) {
      for (let i = 1; i <= 5; i++) {
        const dot = $(`csDot${i}`);
        if (dot) { dot.classList.remove("done"); dot.textContent = String(i); }
      }
      return;
    }
    // L02: Built-in example projects MUST NEVER auto-light personal creation progress dots!
    // Empty snapshots != new sample; machine auto-check != human playtest; approved != delivered!
    const personal = !state.isExample;
    const acc = state.lastAcceptance;
    const accFresh = Boolean(acc && !acc.stale && acc.revision === state.revision);
    const machineChecked = Boolean(accFresh && acc?.runtime?.executed > 0);
    const rev = state.reviewState || {};
    const humanPlaytested = Boolean(rev.playtested_current_revision);
    const approvedCurrent = Boolean(rev.status === "approved" && (!rev.approved_revision || rev.approved_revision === state.revision));
    const hasCurrentFeedback = Array.isArray(rev.feedback_history) && rev.feedback_history.some((fb) => !fb.revision || fb.revision === state.revision);
    const deliv = rev.delivery || state.deliveryInfo || {};
    const deliveredCurrent = Boolean(
      rev.delivered_current_revision
      || ((deliv.exported || deliv.installed || deliv.activated) && (!deliv.revision || deliv.revision === state.revision))
    );

    const hasRealSample = personal && (
      state.diffSummary != null
        ? Boolean(state.diffSummary.has_real_content_diff)
        : (isVanillaMod()
            ? Boolean(state.animComparison && ((state.animComparison.delta_total || 0) !== 0 || (state.animComparison.delta_recovery || 0) !== 0))
            : (state.framesInfo?.length || 0) >= 5)
    );

    const stepDone = {
      1: personal && Boolean(($("ccGoalInput")?.value || "").trim() || state.targetLocked || state.proj.profile?.name),
      2: hasRealSample,
      3: personal && humanPlaytested,
      4: personal && Boolean(approvedCurrent || hasCurrentFeedback),
      5: personal && deliveredCurrent,
    };
    const stepTooltips = {
      1: stepDone[1] ? "已明确本轮想法与目标" : "尚未填写想法或选定目标",
      2: stepDone[2] ? "已有真实改动样例" : "尚无实质内容改动（仅保存空快照不算新样例）",
      3: humanPlaytested
        ? (machineChecked ? "已完成机器实机检测 + 本人试玩" : "本人已启动实机试玩")
        : (machineChecked ? "机器已跑实机检测，但尚未由你本人上手试玩" : "尚未实机试玩"),
      4: approvedCurrent ? "你已认可当前版本（独立于导出与交付）" : (hasCurrentFeedback ? "已记录本轮反馈，待下一轮精修" : "尚未做出本轮评价"),
      5: deliveredCurrent
        ? (deliv.activated ? "已导出并启用" : (deliv.installed ? "已安装试玩（未启用）" : "已导出草稿包"))
        : (approvedCurrent ? "已认可当前版 · 未交付（可随时跳过发布保留草稿）" : "尚未导出或安装"),
    };
    for (let i = 1; i <= 5; i++) {
      const dot = $(`csDot${i}`);
      if (dot) {
        dot.classList.toggle("done", Boolean(stepDone[i]));
        dot.textContent = stepDone[i] ? "✓" : String(i);
        dot.parentElement?.setAttribute("title", stepTooltips[i]);
        dot.parentElement?.setAttribute("data-step-done", stepDone[i] ? "1" : "0");
        dot.parentElement?.setAttribute("data-step-detail", stepTooltips[i]);
      }
    }
    const step3El = stepper.querySelector('.cs-step[data-stage="3"]');
    if (step3El) {
      step3El.setAttribute("data-machine-checked", machineChecked ? "1" : "0");
      step3El.setAttribute("data-human-playtested", humanPlaytested ? "1" : "0");
    }
    const step5El = stepper.querySelector('.cs-step[data-stage="5"]');
    if (step5El) {
      step5El.setAttribute("data-approved", approvedCurrent ? "1" : "0");
      step5El.setAttribute("data-delivered", deliveredCurrent ? "1" : "0");
      const lbl5 = $("csLabel5");
      if (lbl5) {
        lbl5.textContent = deliveredCurrent
          ? (deliv.activated ? "已启用" : (deliv.installed ? "已试装" : "已导出"))
          : (approvedCurrent ? "已认可·待交付" : "复查并交付");
      }
    }
    stepper.querySelectorAll(".cs-step").forEach((b) => {
      const gotoView = b.dataset.gotoView;
      const gotoTab = b.dataset.gotoTab;
      const isAct = (state.viewMode === "cocreate" && gotoView === "cocreate" && b.dataset.stage === "1")
        || (state.viewMode === "editor" && gotoTab && gotoTab === (state.activeTab || "anim"));
      b.classList.toggle("active", Boolean(isAct));
    });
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

  function openConflictModal(conflictData, pendingPayload) {
    state.pendingConflict = { data: conflictData, payload: pendingPayload };
    const modal = $("modalSaveConflict");
    const list = $("conflictList");
    if (!modal || !list) return;
    if ($("conflictSummaryText")) {
      $("conflictSummaryText").textContent =
        `版本冲突（界面基准 ${conflictData.base_revision || conflictData.expected_revision || "?"}，磁盘最新 ${conflictData.current_revision || "?"}）：同一字段两端均有改动。服务器已保持最新磁盘值，你的界面草稿也完整保留。`;
    }
    list.innerHTML = "";
    const conflicts = conflictData.conflicts || [];
    for (const c of conflicts) {
      const item = document.createElement("div");
      item.className = "conflict-item";
      const fmtVal = (v) => (typeof v === "object" ? JSON.stringify(v) : String(v ?? "-"));
      const localVal = c.local !== undefined ? c.local : c.client;
      item.innerHTML = `
        <div class="conflict-path mono">${c.path || "character.json"}</div>
        <div class="conflict-vals">
          <div class="conflict-val-box"><div class="muted-xs">基准值</div><div class="mono">${fmtVal(c.base)}</div></div>
          <div class="conflict-val-box"><div class="muted-xs">当前磁盘 / Agent 值</div><div class="mono">${fmtVal(c.server)}</div></div>
          <div class="conflict-val-box"><div class="muted-xs">你的界面草稿</div><div class="mono">${fmtVal(localVal)}</div></div>
        </div>
      `;
      list.appendChild(item);
    }
    modal.classList.remove("hidden");
  }

  async function saveProject(opts = {}) {
    if (!state.pid || !state.proj) return false;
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
    if (!opts.forceOverwrite && state.revision) {
      payload.base_revision = state.revision;
      if (state.baseProjSnapshot) payload.base_data = state.baseProjSnapshot;
    } else if (opts.expectedRevision) {
      payload.base_revision = opts.expectedRevision;
    }

    const { status, ok, data } = await apiPostRaw(`/api/projects/${encodeURIComponent(state.pid)}/save`, payload);
    if (status === 409 && data && (data.conflict || data.error === "revision_conflict" || Array.isArray(data.conflicts))) {
      openConflictModal(data, payload);
      toast("⚠️ 检测到同一字段保存冲突，请选择处理方式（草稿已保留）", "err");
      return false;
    }
    if (!ok || data.ok === false) {
      throw new Error(data.error || `HTTP ${status}`);
    }

    const prevRev = state.revision;
    if (data.revision) state.revision = data.revision;
    if (data.content_hash) state.contentHash = data.content_hash;
    if (data.project) {
      state.proj = data.project;
      state.baseProjSnapshot = deepClone(data.project);
    } else {
      state.baseProjSnapshot = deepClone(state.proj);
    }
    markDirty(false);
    if ($("csRevBadge")) $("csRevBadge").textContent = state.revision ? `版本 ${state.revision}` : "";
    if ($("externalUpdateBanner")) $("externalUpdateBanner").classList.add("hidden");
    if (data.merged) {
      renderProfileTab();
      renderFrameMeter();
      renderKeyframeStrip();
      syncKeyframeInspector();
      drawAnimCanvas();
    }
    if (prevRev && state.revision && prevRev !== state.revision) {
      state.accReqSeq++;
      if (state.lastAcceptance) {
        state.lastAcceptance = { ...state.lastAcceptance, stale: true };
        renderAcceptanceSummary(state.lastAcceptance);
      }
      if (state.reviewState && state.reviewState.status === "approved") {
        state.reviewState = { ...state.reviewState, status: "pending", stale_approval: true };
      }
      if (state.reviewState) {
        state.reviewState = { ...state.reviewState, playtested_current_revision: false, delivered_current_revision: false };
      }
    }
    refreshDiffSummary();
    refreshAnimComparison();
    renderCoCreateHome();
    refreshSkillLint();
    if (!opts.skipAudit) refreshQualityAudit(false);
    updateCreationStepper();
    toast(data.merged ? "✅ 已自动三方合并外部改动并保存！" : "工程已保存至本地！");
    return true;
  }

  async function checkExternalRevisionSync() {
    if (!state.pid || !state.revision) return;
    const pid = state.pid;
    const revision = state.revision;
    const taskId = state.reviewState?.active_intent?.intent_id;
    const runId = state.lastAcceptance?.run_id;
    try {
      const r = await apiGet(`/api/v1/projects/${encodeURIComponent(pid)}/review-status`);
      if (!r.revision || pid !== state.pid || revision !== state.revision
        || taskId !== state.reviewState?.active_intent?.intent_id || runId !== state.lastAcceptance?.run_id) return;
      if (r.revision === revision) {
        const acc = r.last_acceptance;
        const active = r.review?.active_intent;
        if (acc?.run_id === runId && active?.intent_id === taskId) return;
        const dirty = state.dirty || state.pixDirty || state.fxDirty;
        state.reviewState = r.review || state.reviewState;
        state.lastAcceptance = dirty && acc ? { ...acc, stale: true } : acc;
        if (!dirty) await refreshAnimComparison();
        if (pid !== state.pid || revision !== state.revision) return;
        renderCoCreateTargetSummary();
        renderCoCreateCompareBrief();
        if (state.lastAcceptance) renderAcceptanceSummary(state.lastAcceptance);
        if ($("ccReceiptText")) $("ccReceiptText").textContent = dirty
          ? "验收记录已更新，未保存的本地编辑已保留。"
          : "已同步最新任务和验收记录，请查看本轮结果。";
        return;
      }
      if (!state.dirty && !state.pixDirty && !state.fxDirty) {
        const oldRev = state.revision;
        await loadProject(state.pid, { preserveSelection: true, silent: true });
        if ($("ccReceiptBanner") && !$("ccReceiptBanner").classList.contains("hidden") && $("ccReceiptText")) {
          $("ccReceiptText").textContent = `🔄 检测到工程文件已更新（${oldRev} → ${r.revision}），已自动载入最新内容。`;
        }
        toast(`🔄 检测到工程更新 (${oldRev} → ${r.revision})，已自动载入`);
      } else if ($("externalUpdateBanner")) {
        $("extUpdateText").textContent = `🔄 检测到磁盘工程已更新至 ${r.revision}（当前界面基准 ${state.revision}，你的草稿已保留）`;
        $("externalUpdateBanner").classList.remove("hidden");
      }
    } catch {}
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

  async function selectAnim(aid, keepKfIdx = null) {
    state.animId = String(aid);
    state.kfIdx = 0;
    state.selectedBox = null;
    state.animTickAcc = 0;
    state.hbEditScopeMode = "isolate";
    state.hbIsolationNotice = null;
    renderAnimList();

    const cat = state.meta.anim_catalog.find((x) => String(x.id) === state.animId);
    $("animTitle").textContent = cat ? `${cat.name} (#${state.animId})` : `ROM 动画脚本 #${state.animId}`;
    $("animInputTag").textContent = cat ? cat.input : "系统脚本";

    const frames = state.proj.animations[state.animId] || [];
    // Preload frame pixels for butter-smooth 60fps playback
    await Promise.all(frames.map((fr) => ensureFramePixels(frameNameForHbSlot(fr.hb_slot))));
    if (keepKfIdx !== null && keepKfIdx >= 0 && keepKfIdx < frames.length) {
      state.kfIdx = keepKfIdx;
    } else {
      // Auto-focus the first active attack frame if this move has one (immediately showcases red hitbox!)
      const firstAtkIdx = frames.findIndex((fr) => {
        const hb = state.proj.hitboxes[fr.hb_slot];
        return Boolean(hb && hb.attack_boxes && hb.attack_boxes.length > 0);
      });
      if (firstAtkIdx >= 0) state.kfIdx = firstAtkIdx;
    }
    renderFrameMeter();
    renderKeyframeStrip();
    syncKeyframeInspector();
    drawAnimCanvas();
    refreshAnimComparison();
    renderCoCreateTargetSummary();
  }

  async function refreshAnimComparison() {
    const bar = $("animCompareBar");
    if (!state.pid || !state.animId) return;
    const reqPid = state.pid;
    const reqAid = state.animId;
    const reqRound = state.reviewState?.active_intent?.intent_id;
    const reqRevision = state.revision;
    try {
      // For vanilla_mod compare directly against official vanilla baseline;
      // for original fighters pick the latest snapshot whose revision differs from current (or oldest).
      let snapId = "";
      if (!isVanillaMod() && state.snapshots.length) {
        const diffSnap = state.snapshots.find((s) => s.revision && s.revision !== state.revision);
        snapId = (diffSnap || state.snapshots[state.snapshots.length - 1]).id || "";
      }
      const qs = snapId ? `?snapshot_id=${encodeURIComponent(snapId)}` : "";
      const cmp = await apiGet(`/api/v1/projects/${encodeURIComponent(reqPid)}/animations/${encodeURIComponent(reqAid)}/compare${qs}`);
      if (state.pid !== reqPid || state.animId !== reqAid || reqRevision !== state.revision
        || reqRound !== state.reviewState?.active_intent?.intent_id) return;
      state.animComparison = cmp;
      const cur = cmp.current || {};
      const base = cmp.baseline;
      if (bar) {
        if (base) {
          const dt = cmp.delta_total ?? cmp.delta?.total_frames ?? 0;
          const dr = cmp.delta_recovery ?? cmp.delta?.recovery ?? 0;
          const baseRec = base.recovery ?? base.recovery_frames ?? "-";
          const curRec = cur.recovery ?? cur.recovery_frames ?? "-";
          const actF = cur.earliest_actionable_frame ?? "-";
          const sign = (n) => (n > 0 ? `+${n}f` : `${n}f`);
          const prevPart = cmp.delta_vs_prev_snapshot
            ? ` · 相对上版收招 <strong>${sign(cmp.delta_vs_prev_snapshot.recovery ?? 0)}</strong>`
            : "";
          bar.classList.remove("hidden");
          bar.innerHTML =
            `<span>📊 前后对比（vs ${cmp.baseline_label || "基准"}）：总帧 ${base.total_frames}f → <strong>${cur.total_frames}f (${sign(dt)})</strong> · 收招 ${baseRec}f → <strong>${curRec}f (${sign(dr)})</strong>${prevPart} · 静态估算约第 <strong>${actF}f</strong> 可操作（非实机防御证实）</span>`;
        } else {
          bar.classList.add("hidden");
        }
      }
      renderCoCreateCompareBrief();
      if (state.viewMode === "cocreate") loadVisualCompare(state.visualCompare.mode || "vanilla");
      updateCreationStepper();
    } catch {
      if (bar) bar.classList.add("hidden");
    }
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

  function getHitboxSlotRefs(hbSlot) {
    const slotNum = Number(hbSlot);
    if (!state.proj || Number.isNaN(slotNum) || slotNum < 0) return [];
    const anims = state.proj.animations || {};
    const catalog = state.meta?.anim_catalog || [];
    const out = [];
    for (const [aidStr, kfs] of Object.entries(anims)) {
      if (!/^\d+$/.test(aidStr) || !Array.isArray(kfs)) continue;
      if (kfs.some((fr) => fr && Number(fr.hb_slot) === slotNum)) {
        const aidNum = Number(aidStr);
        const cat = catalog.find((c) => Number(c.id) === aidNum);
        out.push({
          anim_id: aidNum,
          name: cat ? cat.name : `动作 #${aidNum}`,
          input: cat ? cat.input : "",
        });
      }
    }
    out.sort((a, b) => a.anim_id - b.anim_id);
    return out;
  }

  function getMaxHitboxSlots() {
    return Math.max(1, Number(state.meta?.max_hitbox_slots || 255));
  }

  function renderHbSharedScopeBox() {
    const box = $("hbSharedScopeBox");
    if (!box) return;
    const kf = currentKf();
    if (!kf || !state.proj) {
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }
    const slot = Number(kf.hb_slot);
    const refs = getHitboxSlotRefs(slot);
    const others = refs.filter((r) => String(r.anim_id) !== String(state.animId));
    const notice = state.hbIsolationNotice;

    if (others.length > 0) {
      const refNames = refs.map((r) => `#${r.anim_id} ${r.name}`).join("、");
      const otherNames = others.map((r) => `#${r.anim_id} ${r.name}`).join("、");
      const maxSlots = getMaxHitboxSlots();
      const canIso = (state.proj.hitboxes || []).length < maxSlots;
      box.classList.remove("hidden");
      box.classList.toggle("err", Boolean(notice?.blocked));
      box.classList.toggle("warn", !notice?.blocked);
      if (notice?.blocked) {
        box.innerHTML = `
          <div><strong>⛔ 无法自动独立拆分判定槽 #${slot}</strong>：${notice.reason}</div>
          <div class="muted-xs" style="margin-top:4px;">共用招式：${refNames}。为防止偷偷扩大影响范围，已中止写入（版本与数值均未改）。</div>
          <div class="cc-inline-alert-btns" style="margin-top:6px;">
            <button type="button" id="btnHbCancelBlock" class="btn btn-xxs btn-ghost">取消修改</button>
            <button type="button" id="btnHbAllowLinked" class="btn btn-xxs btn-secondary">明确授权联动修改 (${refs.map((r) => `#${r.anim_id}`).join(" + ")})</button>
          </div>
        `;
      } else {
        const isLinked = state.hbEditScopeMode === "linked_confirmed";
        box.innerHTML = `
          <div><strong>${isLinked ? "🔗 已授权联动编辑" : "⚠️ 共享判定槽提醒"}</strong>：判定槽 <code>#${slot}</code> 由 ${refs.length} 招共用（${refNames}）。</div>
          <div class="muted-xs" style="margin-top:3px;">${
            isLinked
              ? `当前改动将同时作用于 ${refNames}，并全部列入影响范围。`
              : (canIso
                ? `默认「仅改本招」：修改伤害或判定框时会自动为 #${state.animId} 分配独立判定槽，确保 ${otherNames} 不受影响。`
                : `槽位已满 (${(state.proj.hitboxes || []).length}/${maxSlots})，修改前需先确认是否允许联动修改。`)
          }</div>
          <div class="cc-inline-alert-btns" style="margin-top:6px;">
            <button type="button" id="btnHbScopeIsolate" class="btn btn-xxs ${!isLinked ? "btn-primary" : "btn-ghost"}">🔒 仅改本招（自动独立拆分）</button>
            <button type="button" id="btnHbScopeLinked" class="btn btn-xxs ${isLinked ? "btn-secondary" : "btn-ghost"}">🔗 允许联动修改共用招式</button>
          </div>
        `;
      }
      if ($("btnHbCancelBlock")) {
        $("btnHbCancelBlock").onclick = () => {
          state.hbIsolationNotice = null;
          renderHbSharedScopeBox();
          syncKeyframeInspector();
          toast("已取消修改，原共享判定槽保持不动");
        };
      }
      if ($("btnHbAllowLinked")) {
        $("btnHbAllowLinked").onclick = () => {
          state.hbEditScopeMode = "linked_confirmed";
          state.hbIsolationNotice = null;
          state.hbLinkedAuthorizedAnims = refs.map((r) => Number(r.anim_id));
          renderHbSharedScopeBox();
          toast(`🔗 已明确授权联动修改判定槽 #${slot}（将同时影响 ${refs.map((r) => `#${r.anim_id}`).join("、")}）`);
        };
      }
      if ($("btnHbScopeIsolate")) {
        $("btnHbScopeIsolate").onclick = () => {
          state.hbEditScopeMode = "isolate";
          state.hbIsolationNotice = null;
          state.hbLinkedAuthorizedAnims = [];
          renderHbSharedScopeBox();
        };
      }
      if ($("btnHbScopeLinked")) {
        $("btnHbScopeLinked").onclick = () => {
          state.hbEditScopeMode = "linked_confirmed";
          state.hbIsolationNotice = null;
          state.hbLinkedAuthorizedAnims = refs.map((r) => Number(r.anim_id));
          renderHbSharedScopeBox();
          toast(`🔗 已切换为联动模式：修改将同时作用于 ${refs.map((r) => `#${r.anim_id}`).join("、")}`);
        };
      }
      return;
    }

    if (notice && !notice.blocked && String(notice.animId) === String(state.animId) && Number(notice.newSlot) === slot) {
      const otherNames = (notice.others || []).map((r) => `#${r.anim_id} ${r.name}`).join("、");
      box.classList.remove("hidden", "err", "warn");
      box.innerHTML = `
        <div><strong>🔒 已自动独立拆分判定槽</strong>：<code>#${state.animId}</code> 现使用专属判定槽 <code>#${slot}</code>（原 <code>#${notice.oldSlot}</code> 与 ${otherNames} 保持不变；回退快照将还原引用关系）。</div>
      `;
      return;
    }

    box.classList.add("hidden");
    box.innerHTML = "";
  }

  function ensureEditableHbForCurrentAnim(actionLabel = "编辑判定") {
    const kf = currentKf();
    const hb = currentHb();
    if (!kf || !hb || !state.proj) return null;
    const oldSlot = Number(kf.hb_slot);
    const refs = getHitboxSlotRefs(oldSlot);
    const others = refs.filter((r) => String(r.anim_id) !== String(state.animId));
    if (others.length === 0 || state.hbEditScopeMode === "linked_confirmed") {
      return hb;
    }
    const maxSlots = getMaxHitboxSlots();
    const hbs = state.proj.hitboxes || [];
    if (hbs.length >= maxSlots) {
      state.hbIsolationNotice = {
        blocked: true,
        animId: state.animId,
        oldSlot,
        others,
        reason: `判定槽表已达上限 (${hbs.length}/${maxSlots})，无法为 #${state.animId} 分配独立判定槽，已拦截「${actionLabel}」。`,
      };
      renderHbSharedScopeBox();
      syncKeyframeInspector();
      toast(`⛔ 判定槽已满，已拦截「${actionLabel}」以防连带改动 ${others.map((r) => `#${r.anim_id}`).join("、")}`, "err");
      return null;
    }
    const newSlot = hbs.length;
    const cloned = deepClone(hb);
    cloned.id = newSlot;
    hbs.push(cloned);
    // Redirect ONLY current animation's keyframes referencing oldSlot -> newSlot (durations & other anims untouched!)
    const curFrames = currentAnimFrames();
    for (const fr of curFrames) {
      if (fr && Number(fr.hb_slot) === oldSlot) {
        fr.hb_slot = newSlot;
      }
    }
    state.hbIsolationNotice = {
      blocked: false,
      animId: state.animId,
      oldSlot,
      newSlot,
      others,
    };
    if ($("lblHbId")) $("lblHbId").textContent = `#${newSlot}`;
    if ($("inpKfHbSlot")) {
      $("inpKfHbSlot").max = String(Math.max(254, hbs.length - 1));
      $("inpKfHbSlot").value = newSlot;
    }
    renderHbSharedScopeBox();
    toast(`🔒 已为 #${state.animId} 自动拆分独立判定槽 #${newSlot}（原 #${oldSlot} 与 ${others.map((r) => `#${r.anim_id}`).join("、")} 保持不变）`);
    return cloned;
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
    renderHbSharedScopeBox();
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
      const hb = ensureEditableHbForCurrentAnim("拖拽判定框");
      if (!hb) {
        state.dragState = null;
        return;
      }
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
    renderSignaturePresetStrip();
    updateCreationStepper();
  }

  function renderSignaturePresetStrip() {
    const chips = $("signaturePresetChips");
    const targetLbl = $("spbTargetSlot");
    if (!chips) return;
    const skKey = state.activeSkillKey || "ground_projectile";
    if (targetLbl) targetLbl.textContent = `当前槽：${skKey}`;
    const FEATURED_IDS = [
      "steerable_dragon_absorb",
      "kickable_stake_setup",
      "stake_chain_detonate",
      "true_parry_counter",
      "orbit_body_bombs",
      "decoy_lane_switch",
    ];
    const allPresets = state.meta?.skill_forge_presets || [];
    const featured = FEATURED_IDS
      .map((id) => allPresets.find((p) => p.id === id))
      .filter(Boolean);
    chips.innerHTML = "";
    for (const p of featured) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "spb-btn";
      btn.textContent = p.name;
      btn.title = `${p.desc}\n（点击一键挂载到当前选中的技能槽：${skKey}）`;
      btn.onclick = async () => {
        if (!state.pid) return;
        try {
          const res = await apiPost(
            `/api/v1/projects/${encodeURIComponent(state.pid)}/skills/${encodeURIComponent(skKey)}/script`,
            { preset: p.id, apply_preset_defaults: true, auto_guard_box: true }
          );
          state.proj.skills[skKey] = res.skill;
          markDirty(false);
          renderSkillsTab();
          refreshSkillLint();
          toast(`🌟 已为「${skKey}」挂载王炸机制「${res.skill.name}」！`);
        } catch (err) {
          toast("挂载王炸预设失败: " + err.message, "err");
        }
      };
      chips.appendChild(btn);
    }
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
    if (!state.pid) return;
    if (state.dirty || state.pixDirty) {
      const saved = await saveProject();
      if (!saved) return;
    }
    const alsoInstall = $("chkExportAlsoInstall") ? $("chkExportAlsoInstall").checked : false;
    const qs = alsoInstall ? "?also_install=1" : "";
    const resp = await fetch(`/api/projects/${encodeURIComponent(state.pid)}/export${qs}`);
    if (!resp.ok) {
      let errMsg = `HTTP ${resp.status}`;
      try {
        const j = await resp.json();
        if (j && j.error) errMsg = j.error;
      } catch {}
      if ($("deliveryStatusLine")) {
        $("deliveryStatusLine").textContent = `❌ 导出失败：${errMsg}（未写入产物，进度未标记为已交付）`;
      }
      toast(`❌ 导出失败：${errMsg}`, "err");
      updateCreationStepper();
      return;
    }
    const blob = await resp.blob();
    const sha256 = resp.headers.get("X-YYH-SHA256") || "";
    const expRev = resp.headers.get("X-YYH-Revision") || state.revision || "";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.pid}.yyhchar`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);

    const prevDeliv = state.reviewState?.delivery || state.deliveryInfo || {};
    const nextDeliv = {
      ...prevDeliv,
      exported: true,
      installed: alsoInstall ? true : Boolean(prevDeliv.installed && prevDeliv.revision === expRev),
      activated: Boolean(prevDeliv.activated && prevDeliv.revision === expRev),
      sha256: sha256 || prevDeliv.sha256 || "",
      revision: expRev,
    };
    state.deliveryInfo = nextDeliv;
    if (state.reviewState) {
      state.reviewState = { ...state.reviewState, delivery: nextDeliv, delivered_current_revision: true };
    }
    if ($("deliveryStatusLine")) {
      const shaShort = sha256 ? ` · SHA256:${sha256.slice(0, 12)}…` : "";
      $("deliveryStatusLine").textContent = alsoInstall
        ? `📦 已导出并试装至 char_mods/${state.pid}.yyhchar（未切换当前启用${shaShort}）`
        : `📦 已导出草稿包：${state.pid}.yyhchar（未改动 char_mods/ 与设置${shaShort}）`;
    }
    if (state.lastAcceptance) renderAcceptanceSummary(state.lastAcceptance);
    updateCreationStepper();
    toast(
      alsoInstall
        ? `📦 已导出 ${state.pid}.yyhchar 并试装至 char_mods/（未自动切换启用）`
        : `📦 已导出草稿包：${state.pid}.yyhchar（不影响已安装 Mod 与设置）`
    );
  }

  function getCurrentMoveStats(animId) {
    const aidStr = animId != null ? String(animId) : "";
    if (!aidStr || !state.proj?.animations?.[aidStr]) return null;
    const kfs = state.proj.animations[aidStr] || [];
    const hbs = state.proj.hitboxes || [];
    let total = 0;
    let firstAtk = -1;
    let lastAtk = -1;
    let maxDmg = 0;
    const durs = [];
    for (let i = 0; i < kfs.length; i++) {
      const kf = kfs[i] || {};
      const dur = kf.dur === 255 ? 8 : Math.max(1, Number(kf.dur || 1));
      durs.push(dur);
      total += dur;
      const sl = Number(kf.hb_slot ?? -1);
      const hb = (sl >= 0 && sl < hbs.length) ? hbs[sl] : null;
      const dmg = Number(hb?.attack_hdr?.damage || 0);
      const hasAtk = Boolean((hb?.attack_boxes && hb.attack_boxes.length) || dmg > 0);
      if (hasAtk) {
        if (firstAtk < 0) firstAtk = i;
        lastAtk = i;
        if (dmg > maxDmg) maxDmg = dmg;
      }
    }
    let startup = null, active = null, recovery = null;
    if (firstAtk >= 0) {
      startup = durs.slice(0, firstAtk).reduce((a, b) => a + b, 0) + 1;
      active = durs.slice(firstAtk, lastAtk + 1).reduce((a, b) => a + b, 0);
      recovery = durs.slice(lastAtk + 1).reduce((a, b) => a + b, 0);
    }
    const out = { damage: maxDmg, startup, active, recovery, total_frames: total };
    if (state.animComparison && String(state.animComparison.anim_id) === aidStr && state.animComparison.baseline) {
      const vb = state.animComparison.baseline;
      if (vb.max_damage != null) out.vanilla_damage = Number(vb.max_damage);
      if (vb.startup != null) out.vanilla_startup = Number(vb.startup);
      if (vb.active != null) out.vanilla_active = Number(vb.active);
      if (vb.recovery != null) out.vanilla_recovery = Number(vb.recovery);
    }
    return out;
  }

  function buildConfirmedAcceptanceIntent(overrideInputs = null) {
    if (!state.pid || state.isExample) return null;
    const savedIntent = state.reviewState?.active_intent || null;
    const fromModal = Boolean(overrideInputs && overrideInputs.fromModal);
    const goalText = (
      overrideInputs && overrideInputs.goal !== undefined
        ? String(overrideInputs.goal || "")
        : (fromModal ? ($("pcIdeaInput")?.value || "") : ($("ccGoalInput")?.value || ""))
    ).trim();
    const preserveText = (
      overrideInputs && overrideInputs.preserve !== undefined
        ? String(overrideInputs.preserve || "")
        : (fromModal ? ($("pcPreserveInput")?.value || "") : ($("ccPreserveInput")?.value || ""))
    ).trim();

    let intent = null;
    if (goalText) {
      const tr = resolveCurrentTargetState({ goal: goalText, preserve: preserveText, fromModal });
      if (tr && tr.status === "resolved" && tr.writable && tr.resolved_move) {
        const aid = Number(tr.resolved_move.anim_id);
        const es = tr.edit_spec || {};
        const linkedAuth = (state.hbEditScopeMode === "linked_confirmed" && Array.isArray(state.hbLinkedAuthorizedAnims) && state.hbLinkedAuthorizedAnims.length)
          ? Array.from(new Set([aid, ...state.hbLinkedAuthorizedAnims.map(Number)]))
          : [aid];
        const sameSavedRound = Boolean(
          savedIntent
          && !savedIntent.unbound_manual_prompt
          && savedIntent.confirmed_by_player !== false
          && savedIntent.project_id === state.pid
          && savedIntent.baseline_snapshot_id
          && String(savedIntent.goal_text || "").trim() === goalText
          && String(savedIntent.preserve_text || "").trim() === preserveText
          && Number(savedIntent.target_anim_id) === aid
        );
        intent = {
          project_id: state.pid,
          intent_id: sameSavedRound ? savedIntent.intent_id : undefined,
          base_revision: sameSavedRound ? (savedIntent.baseline_revision || savedIntent.base_revision || state.revision || "") : (state.lastCopiedRevision || state.revision || ""),
          baseline_revision: sameSavedRound ? (savedIntent.baseline_revision || savedIntent.base_revision || "") : undefined,
          baseline_snapshot_id: sameSavedRound ? savedIntent.baseline_snapshot_id : undefined,
          baseline_content_hash: sameSavedRound ? savedIntent.baseline_content_hash : undefined,
          baseline_summary: sameSavedRound ? savedIntent.baseline_summary : undefined,
          goal_text: goalText,
          preserve_text: preserveText,
          target_anim_id: aid,
          target_aspects: Array.isArray(es.target_aspects) ? [...es.target_aspects] : [],
          protected_aspects: Array.isArray(es.protected_aspects) ? [...es.protected_aspects] : [],
          protected_fields: Array.isArray(es.protected_fields) ? [...es.protected_fields] : [],
          strict_field_whitelist: Boolean(es.strict_field_whitelist),
          actions: Array.isArray(es.actions) ? deepClone(es.actions) : [],
          constraints: es.constraints ? { ...es.constraints } : {},
          damage_target_mode: es.damage_target_mode || state.damageTargetMode || "config_damage",
          start_value_mismatch_confirmed: Boolean(state.startValueMismatchConfirmed && state.startValueMismatchConfirmed === goalText),
          authorized_anim_ids: linkedAuth,
          confirmed_by_player: true,
        };
      } else {
        // P0-1 (R6-04): NEVER fall back to stale savedIntent when current typed goal is unresolved or conflicting!
        return null;
      }
    }
    if (!intent && !goalText && savedIntent && typeof savedIntent === "object" && savedIntent.confirmed_by_player && !savedIntent.unbound_manual_prompt && (!savedIntent.project_id || savedIntent.project_id === state.pid)) {
      intent = deepClone(savedIntent);
      if (state.hbEditScopeMode === "linked_confirmed" && Array.isArray(state.hbLinkedAuthorizedAnims) && state.hbLinkedAuthorizedAnims.length) {
        const curAuth = Array.isArray(intent.authorized_anim_ids) ? intent.authorized_anim_ids : [];
        intent.authorized_anim_ids = Array.from(new Set([...curAuth, ...state.hbLinkedAuthorizedAnims.map(Number)]));
      }
    }
    return intent;
  }

  async function persistConfirmedIntent(intentOverride = null, clear = false, opts = {}) {
    if (!state.pid || state.isExample) return null;
    try {
      const payload = clear
        ? { clear: true }
        : (opts.unboundManualPrompt
          ? {
              unbound_manual_prompt: true,
              note: opts.note || "手工自由文本，未绑定自动验收目标",
              manual_prompt_excerpt: String(opts.manualPromptExcerpt || "").slice(0, 240),
            }
          : {
              active_intent: intentOverride || buildConfirmedAcceptanceIntent(),
              force_new_round: Boolean(opts.forceNewRound),
              preserve_frozen_baseline: Boolean(opts.preserveFrozenBaseline),
            });
      if (!clear && !opts.unboundManualPrompt && !payload.active_intent) return null;
      const pid = state.pid;
      const res = await apiPostRaw(`/api/v1/projects/${encodeURIComponent(pid)}/review/intent`, payload);
      if (pid === state.pid && res.ok && res.data?.review) {
        state.reviewState = res.data.review;
        await refreshAnimComparison();
        renderCoCreateCompareBrief();
        return res.data.intent || res.data.review.active_intent || null;
      }
    } catch {}
    return null;
  }

  function buildAcceptanceRepairTask(rep) {
    const savedActive = (state.reviewState?.active_intent && (!state.reviewState.active_intent.project_id || state.reviewState.active_intent.project_id === state.pid))
      ? state.reviewState.active_intent
      : null;
    const intent = rep?.acceptance_intent || savedActive || buildConfirmedAcceptanceIntent() || {};
    const origGoal = (intent.goal_text || ($("ccGoalInput")?.value || "").trim() || "").trim();
    const origPreserve = (intent.preserve_text || ($("ccPreserveInput")?.value || "").trim() || "").trim();
    const unauth = Array.isArray(rep?.unauthorized_changed_anims) ? rep.unauthorized_changed_anims : [];
    const fieldViols = Array.isArray(rep?.field_violations) ? rep.field_violations : [];
    const failedMoves = (Array.isArray(rep?.moves) ? rep.moves : []).filter((m) => {
      const st = m.status || (m.passed ? "pass" : "fail");
      return st === "fail" || st === "inconclusive" || st === "not_run";
    });
    const targetAid = intent.target_anim_id ?? failedMoves[0]?.anim_id ?? (state.animId ? Number(state.animId) : null);
    const targetSpec = targetAid != null ? CC_MOVE_SPECS.find((m) => Number(m.anim_id) === Number(targetAid)) : null;
    const targetAnimName = targetSpec ? `${targetSpec.name_zh} (${targetSpec.input})` : "";

    const damageFixes = [];
    const fieldFixes = [];
    const unauthSpecs = [];
    const keepValues = [];
    const otherNotes = [];
    const fixNotes = [];

    for (const fv of fieldViols) {
      fieldFixes.push({
        anim_id: fv.anim_id ?? targetAid,
        field: fv.field || "",
        label: fv.label || fv.field || "未授权字段",
        before: fv.before,
        after: fv.after,
        minimal_fix: fv.minimal_fix || "",
        message: fv.message || "",
      });
      const msg = fv.minimal_fix || fv.message;
      if (msg && !fixNotes.includes(msg)) fixNotes.push(msg);
    }

    for (const u of unauth) {
      const uObj = typeof u === "object" ? u : { anim_id: u, name: "", reason: "共享判定槽连带变动" };
      unauthSpecs.push({
        anim_id: uObj.anim_id,
        name: uObj.name || "",
        reason: uObj.reason || "共享判定槽连带变动",
      });
    }
    if (unauthSpecs.length > 0) {
      const ids = unauthSpecs.map((u) => `#${u.anim_id}${u.name ? " " + u.name : ""}${u.reason ? ` (${u.reason})` : ""}`).join("、");
      fixNotes.push(`撤销越界改动的招式 ${ids}（共享判定槽请独立拆分），同时保留本轮目标动作改动`);
    }

    const fvFixStrings = new Set(fieldViols.map((fv) => String(fv.minimal_fix || fv.message || "").trim()).filter(Boolean));
    const frameFixes = [];
    const diff = rep?.move_config_diffs?.[String(targetAid)];
    for (const a of intent.actions || []) {
      if (!["startup", "active", "recovery"].includes(a.aspect)) continue;
      const base = diff?.baseline_frame_data?.[a.aspect];
      const current = diff?.current_frame_data?.[a.aspect];
      const target = a.target_value ?? (base != null && a.signed_delta != null ? base + a.signed_delta : null);
      if (current == null || target == null || current === target) continue;
      frameFixes.push({ aspect: a.aspect, baseline: base, current, target });
      fixNotes.push(`${CC_ASPECT_LABELS[a.aspect]}从 ${current} 帧调到 ${target} 帧`);
    }
    for (const fm of failedMoves) {
      const ri = String(fm.repair_instruction || "").trim();
      const isFieldViolOnly = Boolean(
        fieldViols.length > 0
        && Array.isArray(fm.field_violations) && fm.field_violations.length > 0
        && fm.expected_target_value == null
      );
      if (isFieldViolOnly) continue;
      if (fm.runtime_damage_fix && intent.damage_target_mode === "runtime_hp_drop") {
        damageFixes.push({ ...fm.runtime_damage_fix, anim_id: targetAid, mode: "runtime_hp_drop", repair_instruction: ri });
        fixNotes.push(ri);
        continue;
      }
      if (intent.damage_target_mode === "runtime_hp_drop" && ri && String(fm.case_id || "").endsWith("_hit")) {
        otherNotes.push(ri);
        fixNotes.push(ri);
        continue;
      }

      if (fm.expected_target_value != null && fm.config_damage_baseline != null && fm.config_damage_candidate != null) {
        const bVal = Number(fm.config_damage_baseline);
        const tVal = Number(fm.expected_target_value);
        const cVal = Number(fm.config_damage_candidate);
        damageFixes.push({
          anim_id: fm.anim_id ?? targetAid,
          baseline: bVal,
          target: tVal,
          current: cVal,
          gap: tVal - cVal,
          mode: intent.damage_target_mode || "config_damage",
          repair_instruction: ri || `起点 ${bVal}，目标 ${tVal}，当前 ${cVal}，需${tVal - cVal > 0 ? "补" : "减"} ${Math.abs(tVal - cVal)}`,
        });
        const dLine = `只把 #${fm.anim_id ?? targetAid ?? ""} 的配置伤害从当前 ${cVal} 调到 ${tVal}（${ri || `起点 ${bVal}，目标 ${tVal}，当前 ${cVal}`}）`;
        if (!fixNotes.includes(dLine)) fixNotes.push(dLine);
        continue;
      }

      if (ri && !fvFixStrings.has(ri)) {
        const mStart = ri.match(/起点\s*(\d+)[，,]\s*目标\s*(\d+)[，,]\s*当前\s*(\d+)/);
        if (mStart && (fm.kind === "move_hit_damage" || String(fm.case_id || "").includes("_hit"))) {
          const bVal = parseInt(mStart[1], 10);
          const tVal = parseInt(mStart[2], 10);
          const cVal = parseInt(mStart[3], 10);
          damageFixes.push({
            anim_id: fm.anim_id ?? targetAid,
            baseline: bVal,
            target: tVal,
            current: cVal,
            gap: tVal - cVal,
            mode: intent.damage_target_mode || "config_damage",
            repair_instruction: ri,
          });
          const dLine = `只把 #${fm.anim_id ?? targetAid ?? ""} 的配置伤害从当前 ${cVal} 调到 ${tVal}（${ri}）`;
          if (!fixNotes.includes(dLine)) fixNotes.push(dLine);
          continue;
        }
        otherNotes.push(`[${fm.case_id || fm.skill_name || "场景"}] ${ri}`);
        if (!fixNotes.some((x) => x.includes(ri))) fixNotes.push(ri);
        continue;
      }

      const rawReason = String(fm.reason || "")
        .replace(/保持原伤害|保持伤害不变|伤害不变/g, "旧默认保护校验")
        .replace(/实际变化\s*[+-]?\d+/g, "实测未达标");
      if (rawReason && !otherNotes.some((x) => x.includes(rawReason))) {
        otherNotes.push(`[${fm.case_id || fm.skill_name || "场景"}] ${rawReason}`);
        if (!fixNotes.some((x) => x.includes(rawReason))) fixNotes.push(rawReason);
      }
    }

    if (!damageFixes.length && !fieldFixes.length && !unauthSpecs.length && !otherNotes.length && (rep?.runtime?.reason || rep?.error_message)) {
      const rtR = String(rep.runtime?.reason || rep.error_message);
      otherNotes.push(rtR);
      fixNotes.push(rtR);
    }

    // When repairing ONLY a field violation (e.g. chip_stun 12->13) while config damage is ALREADY valid (e.g. 20), keep damage explicitly!
    if ((frameFixes.length || fieldFixes.length) && !damageFixes.length && targetAid != null) {
      const mDiff = rep?.move_config_diffs?.[String(targetAid)] || rep?.move_config_diffs?.[targetAid] || null;
      const curDmgKeep = mDiff?.current_damage ?? failedMoves.find((m) => Number(m.anim_id) === Number(targetAid))?.config_damage_candidate ?? null;
      if (curDmgKeep != null) {
        keepValues.push({ label: "配置伤害", value: Number(curDmgKeep) });
      }
    }

    const protectedItems = [];
    if (frameFixes.length) {
      protectedItems.push("未列入修复的帧段", "其余判定属性", "未授权招式");
    } else if (damageFixes.length > 0) {
      protectedItems.push("全部帧数（起手/有效/收招）", "其余判定属性", "其余未授权招式");
    } else if (fieldFixes.length > 0) {
      protectedItems.push("收招与全部帧数", "其余判定属性", "其余未授权招式");
    } else if (origPreserve) {
      protectedItems.push(origPreserve);
    } else {
      protectedItems.push("其余未授权招式");
    }

    const unverNotes = Array.isArray(rep?.unverifiable_runtime_notes) ? [...rep.unverifiable_runtime_notes] : [];
    if (fieldFixes.some((f) => String(f.field || "").includes("chip_stun")) && !unverNotes.some((n) => n.includes("眩晕") || n.includes("削血"))) {
      unverNotes.push("本次仅核对配置字段（attack_hdr.chip_stun），实机眩晕/削血效果仍需额外验证");
    }

    const repairSpec = {
      project_id: state.pid || "",
      intent_id: rep?.intent_id || intent.intent_id || "",
      target_anim_id: targetAid,
      target_anim_name: targetAnimName,
      original_goal: origGoal,
      baseline_revision: rep?.baseline_info?.revision || intent.baseline_revision || intent.base_revision || "",
      baseline_snapshot_id: rep?.baseline_info?.snapshot_id || intent.baseline_snapshot_id || "",
      current_revision: rep?.revision || state.revision || "",
      damage_fixes: damageFixes,
      frame_fixes: frameFixes,
      field_fixes: fieldFixes,
      unauthorized_anims: unauthSpecs,
      keep_values: keepValues,
      protected_items: protectedItems,
      other_notes: otherNotes,
      unverifiable_runtime_notes: unverNotes,
    };

    const repairGoal = fixNotes.length
      ? `定向修复 #${targetAid ?? ""}：${fixNotes.join("；")}`
      : (origGoal || `定向修复 #${targetAid ?? ""} 验收未通过项`);
    const safePreserve = frameFixes.length ? protectedItems.join("、") + "保持不动" : damageFixes.length > 0
      ? "全部帧数、其余判定属性与其他未授权招式保持不动"
      : (keepValues.length
        ? `${keepValues.map((k) => `${k.label}保留 ${k.value}`).join("、")}，收招与全部帧数不动，其余未授权招式保持不动`
        : (origPreserve || "其余未授权招式保持不动"));

    return {
      repairGoal,
      preserve: safePreserve,
      isRepair: true,
      repairSpec,
    };
  }

  function renderAcceptanceSummary(rep) {
    const grid = $("acceptanceDimsGrid");
    const panel = $("buildReportPanel");
    const actionsBar = $("acceptanceActionsBar");
    if (!rep) {
      if (grid) { grid.classList.add("hidden"); grid.innerHTML = ""; }
      if (actionsBar) { actionsBar.classList.add("hidden"); actionsBar.innerHTML = ""; }
      return;
    }

    // B03: Explicit Transport / HTTP 500 / 409 / Non-JSON error state (NEVER keep old version's green report!)
    if (rep.transport_error) {
      const statusTxt = rep.http_status ? `HTTP ${rep.http_status}` : "网络/连接异常";
      if (grid) {
        grid.classList.remove("hidden");
        grid.innerHTML = `
          <div class="acc-dim-card fail">
            <div class="acc-dim-title">验收请求中断</div>
            <div class="acc-dim-val">❌ ${statusTxt}</div>
            <div class="acc-dim-sub">版本 ${rep.revision || state.revision || "-"}</div>
          </div>
          <div class="acc-dim-card warn">
            <div class="acc-dim-title">当前结论</div>
            <div class="acc-dim-val">⚠️ 本轮未获验收结论</div>
            <div class="acc-dim-sub">旧版结果已清除，绝不沿用历史通过状态</div>
          </div>
        `;
      }
      if (panel) {
        const lines = [
          `❌ 诚实分维验收请求异常（${statusTxt}）`,
          `  • 当前版本指纹: ${rep.revision || state.revision || "-"}`,
          `  • 错误详情: ${rep.error_message || "服务端未能返回结构化验收报告"}`,
          `  • 下一步建议: ${rep.http_status === 409 ? "检测到版本冲突或磁盘已更新，请先刷新/保存最新工程后再重新运行验收。" : "请检查工坊后端日志或点击下方「重新运行验收」。旧版本的验收绿灯已作废。"}`,
        ];
        panel.textContent = lines.join("\n");
      }
      if (actionsBar) {
        actionsBar.classList.remove("hidden", "warn");
        actionsBar.innerHTML = `
          <div><strong>❌ 验收接口返回异常（${statusTxt}）</strong>：${rep.error_message || "未能获取验收结果"}</div>
          <div class="acc-actions-btns">
            <button type="button" id="btnAccRetryRun" class="btn btn-xs btn-primary">🔄 重新运行验收</button>
          </div>
        `;
        if ($("btnAccRetryRun")) $("btnAccRetryRun").onclick = () => doAutoAcceptance();
      }
      return;
    }

    const stale = Boolean(rep.stale || (rep.revision && state.revision && rep.revision !== state.revision));
    const tech = rep.technical || {};
    const cont = rep.content || {};
    const rt = rep.runtime || {};
    const rev = state.reviewState || rep.review || {};
    const deliv = state.deliveryInfo || rep.delivery || {};
    const unauth = Array.isArray(rep.unauthorized_changed_anims) ? rep.unauthorized_changed_anims : [];
    const intent = rep.acceptance_intent || null;

    const curActIntentSum = (state.reviewState?.active_intent && (!state.reviewState.active_intent.project_id || state.reviewState.active_intent.project_id === state.pid))
      ? state.reviewState.active_intent
      : null;
    const repIntentIdSum = String(rep.intent_id || rep.acceptance_intent?.intent_id || "").trim();
    const curIntentIdSum = String(curActIntentSum?.intent_id || "").trim();
    const intentPendingSum = Boolean(
      !stale
      && curActIntentSum
      && !curActIntentSum.unbound_manual_prompt
      && curActIntentSum.confirmed_by_player !== false
      && curIntentIdSum
      && (!repIntentIdSum || repIntentIdSum !== curIntentIdSum)
    );

    if (grid) {
      grid.classList.remove("hidden");
      const statusCls = (st) => (st === "pass" || st === "approved" ? "pass" : (st === "fail" ? "fail" : "warn"));
      const rtLabelMap = {
        pass: `已通过 (${rt.passed ?? 0}/${rt.planned ?? 0})`,
        fail: `未通过 (${rt.passed ?? 0}/${rt.planned ?? 0})`,
        not_run: `未运行 (${rt.executed ?? 0}/${rt.planned ?? 0})`,
        inconclusive: `未证实 (${rt.passed ?? 0}/${rt.planned ?? 0})`,
      };
      const revLabelMap = { pending: "待试玩确认", approved: "已认可", needs_changes: "希望再改" };
      const delivTxt = deliv.activated ? "已启用" : (deliv.installed ? "已安装试玩(未启用)" : "未安装");
      const scopeFail = unauth.length > 0;
      const cards = [
        {
          title: "1. 技术检查",
          val: tech.status === "pass" ? `✅ 通过 (${tech.score ?? rep.quality_score ?? "-"}/100)` : `❌ 阻断 (${rep.lint_error_count ?? 0} 错)`,
          sub: stale ? "⚠️ 工程已修改，结果已过期" : (intentPendingSum ? "⏳ 本轮新目标待验收（此为上一轮记录）" : `版本 ${rep.revision || "-"}`),
          cls: (stale || intentPendingSum) ? "warn" : statusCls(tech.status || (rep.static_ok ? "pass" : "fail")),
        },
        {
          title: "2. 内容与范围",
          val: scopeFail ? `❌ 连带改动 (${unauth.length} 招)` : (cont.status === "pass" ? "✅ 通过" : (cont.status === "fail" ? "❌ 未通过" : "⚠️ 提示")),
          sub: scopeFail
            ? `未授权变动：${unauth.map((u) => `#${typeof u === "object" ? u.anim_id : u}`).join("、")}`
            : ((cont.issues && cont.issues.length) ? cont.issues[0] : (cont.route || "正常")),
          cls: scopeFail ? "fail" : statusCls(cont.status || "pass"),
        },
        {
          title: "3. 运行验证",
          val: intentPendingSum ? "⏳ 本轮待执行" : (rtLabelMap[rt.status] || (rep.emulator_ok ? "✅ 通过" : "⚠️ 未运行")),
          sub: intentPendingSum
            ? `上一轮记录：${rtLabelMap[rt.status] || "-"}（不代表当前新目标通过）`
            : `${rt.backend || "none"}${rt.reason ? " · " + rt.reason : ""}`,
          cls: (stale || intentPendingSum) ? "warn" : statusCls(rt.status || (rep.emulator_ok ? "pass" : "not_run")),
        },
        {
          title: "4. 玩家评价",
          val: revLabelMap[rev.status] || "待试玩确认",
          sub: `${(rev.feedback_history || []).length} 条记录`,
          cls: statusCls(rev.status === "approved" ? "pass" : "warn"),
        },
        {
          title: "5. 导出与安装",
          val: delivTxt,
          sub: deliv.sha256 ? `SHA256: ${String(deliv.sha256).slice(0, 12)}…` : "未写入启动器",
          cls: deliv.installed ? "pass" : "warn",
        },
      ];
      grid.innerHTML = cards.map((c) => `
        <div class="acc-dim-card ${c.cls}">
          <div class="acc-dim-title">${c.title}</div>
          <div class="acc-dim-val">${c.val}</div>
          <div class="acc-dim-sub">${c.sub}</div>
        </div>
      `).join("");
    }

    if (panel) {
      const overallText = stale
        ? "⚠️ 上一次验收结果已过期（工程内容已改动，请重新运行验收）"
        : (intentPendingSum
          ? "⏳ 本轮新目标待执行（下方为上一轮目标记录，不代表本轮通过）"
          : (rep.ok
            ? (rep.already_satisfied_at_baseline ? "✅ 起点已满足并实机复核通过" : "✅ 全部技术、内容与实机场景通过")
            : (rt.status === "inconclusive"
              ? "⚠️ 存在未证实项（配置或实机证据尚不充分，不自动判绿）"
              : "⛔ 验收未通过或存在阻断项（严禁视为可发布）")));
      const lines = [
        `⚡ 诚实分维验收：${overallText}`,
        `  • 版本指纹: ${rep.revision || "-"} | 运行批次: ${rep.run_id || "-"} | 零 ROM 写入=${rep.zero_rom_modified_on_disk !== false}`,
      ];
      if (intent && (intent.goal_text || (intent.target_aspects && intent.target_aspects.length))) {
        const dmgModeLbl = intent.damage_target_mode === "runtime_hp_drop" ? "指定条件下实机扣血" : "编辑器伤害参数 (attack_hdr.damage)";
        const bInfo = rep.baseline_info || {};
        const bTag = bInfo.label ? ` | 本轮基准=${bInfo.label}${bInfo.snapshot_id ? ` (${bInfo.snapshot_id})` : ""}` : "";
        lines.push(`  • 本轮验收目标: ${intent.goal_text || (intent.target_aspects || []).join("+")} | 目标动作 #${intent.target_anim_id ?? "-"} | 伤害口径=${dmgModeLbl}${bTag}`);
      }
      lines.push(
        `  • 技术检查: ${tech.status || (rep.static_ok ? "pass" : "fail")} | 评分 ${rep.quality_score ?? "-"}/100 (${rep.quality_grade ?? "-"}) | Linter ${rep.lint_error_count ?? 0} 错 / ${rep.lint_warning_count ?? 0} 警`,
        `  • 内容完整性: ${cont.status || "-"} ${(cont.issues && cont.issues.length) ? "— " + cont.issues.join("；") : ""}`,
        `  • 运行验证: status=${rt.status || "not_run"} · backend=${rt.backend || "none"} · 通过 ${rt.passed ?? 0} / 已跑 ${rt.executed ?? 0} / 计划 ${rt.planned ?? 0}${rt.reason ? ` (${rt.reason})` : ""}`
      );
      const fViols = Array.isArray(rep.field_violations) ? rep.field_violations : [];
      if (fViols.length > 0) {
        lines.push(`  • ⛔ 字段保护/白名单违规（已阻断通过）:`);
        for (const fv of fViols) {
          lines.push(`    - ${fv.minimal_fix || fv.message}`);
        }
      }
      if (unauth.length > 0) {
        lines.push(`  • ⛔ 未授权影响范围（禁止判绿，未映射动作不视为已验证）:`);
        for (const u of unauth) {
          const ua = typeof u === "object" ? u : { anim_id: u, name: "", reason: "共享判定槽连带变动" };
          lines.push(`    - #${ua.anim_id} ${ua.name || ""}：${ua.reason || "共享判定槽连带变动"}`);
        }
      }
      const histAnims = Array.isArray(rep.historical_changed_anims) ? rep.historical_changed_anims : [];
      if (histAnims.length > 0) {
        lines.push(`  • 📜 历史修改保留项（相对原版已改、本轮未动，单列回归）: ${histAnims.map((a) => `#${a}`).join("、")}`);
      }
      const unverNotes = Array.isArray(rep.unverifiable_runtime_notes) ? rep.unverifiable_runtime_notes : [];
      if (unverNotes.length > 0) {
        lines.push(`  • ℹ️ 未单独实测项（仅核对配置）: ${unverNotes.join("；")}`);
      }
      if (rt.missing_case_ids && rt.missing_case_ids.length) {
        lines.push(`  • ⛔ 缺失场景: ${rt.missing_case_ids.join(", ")}`);
      }
      if (rt.inconclusive_case_ids && rt.inconclusive_case_ids.length) {
        lines.push(`  • ⚠️ 未证实场景: ${rt.inconclusive_case_ids.join(", ")}`);
      }
      if (Array.isArray(rep.moves) && rep.moves.length) {
        lines.push("  • 逐场景实机结果:");
        for (const mv of rep.moves) {
          const st = mv.status || (mv.passed ? "pass" : "fail");
          const icon = st === "pass" ? "✅" : (st === "inconclusive" || st === "not_run" ? "⚠️" : "❌");
          const catTag = mv.category === "preserved_control" ? "[保留对照]" : (mv.category === "historical_preserved" ? "[历史保留回归]" : "[目标改动]");
          const pSum = mv.player_summary ? ` → ${mv.player_summary}` : "";
          const reason = mv.reason ? ` | 原因: ${mv.reason}` : "";
          const calInfo = mv.calibrated_distance ? ` · 校准距:${mv.calibrated_distance}px` : "";
          const bLbl = mv.baseline_label || "基准";
          const dmgStr = mv.baseline_damage != null ? `实机扣血 ${bLbl}${mv.baseline_damage}→当前${mv.p2_damage ?? 0}` : `实机扣血:${mv.p2_damage ?? mv.p2_damage_dealt ?? 0}`;
          const vanCfgTag = (mv.config_damage_diff?.vanilla != null && mv.config_damage_diff?.baseline != null && Number(mv.config_damage_diff.vanilla) !== Number(mv.config_damage_diff.baseline))
            ? ` [累计原版 ${mv.config_damage_diff.vanilla}→${mv.config_damage_diff.current} (${mv.config_damage_diff.vanilla_delta >= 0 ? "+" : ""}${mv.config_damage_diff.vanilla_delta})]`
            : "";
          const cfgDmg = mv.config_damage_diff ? ` · 配置伤害 ${mv.config_damage_diff.baseline}→${mv.config_damage_diff.current} (${mv.config_damage_diff.delta >= 0 ? "+" : ""}${mv.config_damage_diff.delta})${vanCfgTag}` : "";
          const alignNote = mv.timing_aligned_control
            ? ` · 时序对齐复核(${(mv.timing_aligned_control.hit_timing_aligned ?? mv.timing_aligned_control.aligned) ? "已对齐" : "未对齐"}: 原版${mv.timing_aligned_control.aligned_baseline_damage ?? mv.timing_aligned_control.baseline_damage ?? "-"}→当前${mv.timing_aligned_control.aligned_candidate_damage ?? mv.timing_aligned_control.candidate_damage ?? "-"})`
            : "";
          lines.push(`    ${icon} ${catTag} [${mv.case_id || mv.skill_key || "?"}] ${mv.skill_name || mv.name || ""} (${mv.input || "-"}) — ${st} · ${dmgStr}${cfgDmg}${calInfo}${alignNote}${pSum}${reason}`);
        }
      }
      if (rt.coverage && rt.coverage.covers_all_changes === false) {
        lines.push(`  • ⚠️ 存在未覆盖/未映射的已修改动作（不可视为已验证）: ${(rt.coverage.uncovered_changed_anims || []).map((a) => "#" + a).join(", ")}`);
      }
      if (rep.honest_craft_hints && rep.honest_craft_hints.length) {
        lines.push("  • 💡 工艺与手感建议:");
        rep.honest_craft_hints.forEach((h) => lines.push("    - " + h));
      }
      panel.textContent = lines.join("\n");
    }

    // B03: Actionable next-step strip on failure / inconclusive (NEVER hides why it failed!)
    if (actionsBar) {
      if (!rep.ok && !stale) {
        const isWarnOnly = rt.status === "inconclusive" && unauth.length === 0 && (rep.lint_error_count || 0) === 0;
        const failedMove = (rep.moves || []).find((m) => (m.status || (m.passed ? "pass" : "fail")) !== "pass");
        const headline = unauth.length > 0
          ? `检测到 ${unauth.length} 个未授权连带改动动作（${unauth.map((u) => `#${typeof u === "object" ? u.anim_id : u}`).join("、")}），已阻断通过。`
          : (failedMove?.reason || rt.reason || (cont.issues && cont.issues[0]) || "存在未通过或未证实的验收项，请查看下方逐项原因。");
        actionsBar.classList.remove("hidden");
        actionsBar.classList.toggle("warn", isWarnOnly);
        const snapBtn = (state.snapshots && state.snapshots.length)
          ? `<button type="button" id="btnAccRollbackLatest" class="btn btn-xs btn-ghost">⏪ 回退到上一快照</button>`
          : "";
        actionsBar.innerHTML = `
          <div><strong>${isWarnOnly ? "⚠️ 验收存在未证实项" : "❌ 验收未通过"}</strong>（版本 ${rep.revision || state.revision || "-"}）：${headline}</div>
          <div class="acc-actions-btns">
            <button type="button" id="btnAccBuildRepairTask" class="btn btn-xs btn-primary">📋 生成定向修复任务（保留原始创作目标）</button>
            ${snapBtn}
            <button type="button" id="btnAccRetryRun" class="btn btn-xs btn-secondary">🔄 重新运行验收</button>
          </div>
        `;
        if ($("btnAccRetryRun")) $("btnAccRetryRun").onclick = () => doAutoAcceptance();
        if ($("btnAccRollbackLatest")) {
          $("btnAccRollbackLatest").onclick = () => {
            const latest = state.snapshots?.[0];
            if (latest?.id) restoreSnapshotById(latest.id);
          };
        }
        if ($("btnAccBuildRepairTask")) {
          $("btnAccBuildRepairTask").onclick = () => {
            const { repairGoal, preserve, isRepair, repairSpec } = buildAcceptanceRepairTask(rep);
            window.__yyhOpenAgentPromptModal?.("continue", { goal: repairGoal, preserve, isRepair, repairSpec });
            toast("📋 已根据失败原因生成定向修复任务（保留原始起点与创作目标，不会重复叠加增量）");
          };
        }
      } else {
        actionsBar.classList.add("hidden");
        actionsBar.innerHTML = "";
      }
    }
  }

  async function doAutoAcceptance() {
    if (!state.pid) return;
    const reqPid = state.pid;
    const reqSeq = ++state.accReqSeq;
    try {
      if (state.dirty || state.pixDirty) {
        const saved = await saveProject();
        if (!saved) return;
      }
      const reqRev = state.revision;
      toast("⚡ 正在运行诚实分维验收（技术 + 内容完整性 + 实机场景）...", "ok");
      const accIntent = buildConfirmedAcceptanceIntent();
      const focusAidAcc = (accIntent && accIntent.target_anim_id != null)
        ? Number(accIntent.target_anim_id)
        : (state.animId ? Number(state.animId) : null);
      const accBody = {
        revision: reqRev,
        scope: "auto",
        focus_anim_id: focusAidAcc,
      };
      if (accIntent) accBody.acceptance_intent = accIntent;

      const rawResp = await apiPostRaw(`/api/v1/projects/${encodeURIComponent(reqPid)}/auto-acceptance`, accBody);
      // Guard against stale late response after project switch, edit/save, rollback, or newer run (R06 & B03)
      if (state.pid !== reqPid || reqSeq !== state.accReqSeq) return;

      const rep = rawResp.data;
      const isStructuredReport = Boolean(
        rawResp.ok
        && rawResp.json_valid
        && rep
        && typeof rep === "object"
        && (rep.technical || rep.runtime || Array.isArray(rep.moves) || rep.dimensions || rep.revision)
      );

      if (!isStructuredReport) {
        const errRep = {
          ok: false,
          transport_error: true,
          http_status: rawResp.status,
          revision: state.revision || reqRev || "",
          error_message: (rep && rep.error) ? String(rep.error) : `服务端返回 HTTP ${rawResp.status}（非结构化验收报告）`,
        };
        state.lastAcceptance = errRep;
        state.lastBuild = { ok: false };
        if ($("autoAcceptanceSheetWrap")) $("autoAcceptanceSheetWrap").classList.add("hidden");
        renderAcceptanceSummary(errRep);
        updateCreationStepper();
        toast(`❌ 验收请求异常 (${rawResp.status ? `HTTP ${rawResp.status}` : "连接失败"})：${errRep.error_message}`, "err");
        return;
      }

      if (reqRev && state.revision && rep.revision && rep.revision !== state.revision) {
        rep.stale = true;
        rep.ok = false;
      }
      state.lastAcceptance = rep;
      renderAcceptanceSummary(rep);
      refreshAnimComparison();
      renderCoCreateCompareBrief();
      const wrap = $("autoAcceptanceSheetWrap");
      const img = $("imgAutoAccSheet");
      const lnk = $("lnkAutoAccSheet");
      if (wrap && img) {
        if (rep.acceptance_sheet_url && !rep.stale && rep.runtime?.executed > 0) {
          const url = `${rep.acceptance_sheet_url}?t=${Date.now()}`;
          img.src = url;
          if (lnk) lnk.href = url;
          wrap.classList.remove("hidden");
        } else {
          wrap.classList.add("hidden");
        }
      }
      state.lastBuild = { ok: Boolean(rep.ok) };
      updateCreationStepper();
      if (rep.ok) {
        toast("✅ 技术、内容与实机场景全部通过！记得亲自上手试玩确认手感");
      } else if (rep.runtime?.status === "not_run") {
        toast("⚠️ 静态检查已跑完，但实机场景未运行，不可视为已验收", "err");
      } else if (rep.runtime?.status === "inconclusive") {
        toast("⚠️ 验收存在未证实项（请查看下方实机与配置证据）", "err");
      } else {
        const firstFail = (rep.unauthorized_changed_anims?.length)
          ? `存在 ${rep.unauthorized_changed_anims.length} 个未授权连带改动动作`
          : ((rep.moves || []).find((m) => (m.status || (m.passed ? "pass" : "fail")) !== "pass")?.reason || rep.runtime?.reason || "存在未通过项");
        toast(`❌ 验收未通过：${firstFail}`, "err");
      }
    } catch (e) {
      if (state.pid !== reqPid || reqSeq !== state.accReqSeq) return;
      const errRep = {
        ok: false,
        transport_error: true,
        http_status: 0,
        revision: state.revision || "",
        error_message: e?.message || "网络连接失败",
      };
      state.lastAcceptance = errRep;
      state.lastBuild = { ok: false };
      if ($("autoAcceptanceSheetWrap")) $("autoAcceptanceSheetWrap").classList.add("hidden");
      renderAcceptanceSummary(errRep);
      updateCreationStepper();
      toast(`❌ 验收请求失败: ${errRep.error_message}`, "err");
    }
  }

  async function doInstallModToLauncher(activate = false) {
    if (!state.pid) return;
    try {
      if (state.dirty || state.pixDirty) {
        const saved = await saveProject();
        if (!saved) return;
      }
      const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/install-mod`, { activate: Boolean(activate) });
      state.deliveryInfo = {
        ...(state.deliveryInfo || {}),
        exported: Boolean(state.deliveryInfo?.exported),
        installed: Boolean(res.installed),
        activated: Boolean(res.activated),
        sha256: res.sha256 || "",
        status: res.status || "",
        revision: res.revision || state.revision || "",
      };
      if (state.reviewState) {
        state.reviewState = {
          ...state.reviewState,
          delivery: { ...(state.reviewState.delivery || {}), ...state.deliveryInfo },
          delivered_current_revision: Boolean(state.deliveryInfo.installed || state.deliveryInfo.activated || state.deliveryInfo.exported),
        };
      }
      if ($("deliveryStatusLine")) {
        const shaShort = res.sha256 ? String(res.sha256).slice(0, 14) : "-";
        $("deliveryStatusLine").textContent = res.status === "copied_not_activated"
          ? `⚠️ 已复制至 char_mods/${res.id}.yyhchar (SHA256:${shaShort}…)，但写入启用设置失败：${res.activation_error || res.error || "权限受限"}`
          : (res.activated
            ? `🚀 已安装并设为当前启用 Mod：char_mods/${res.id}.yyhchar (${res.size_kb} KB · SHA256:${shaShort}…)`
            : `🧪 已安装试玩包：char_mods/${res.id}.yyhchar (${res.size_kb} KB · SHA256:${shaShort}… · 未切换当前启用 Mod)`);
      }
      if (state.lastAcceptance) renderAcceptanceSummary(state.lastAcceptance);
      updateCreationStepper();
      if (res.status === "copied_not_activated") {
        toast(`⚠️ 包已复制到 char_mods/${res.id}.yyhchar，但启用设置写入失败`, "err");
      } else if (res.activated) {
        toast(`🚀 已安装并设为当前启用 Mod：char_mods/${res.id}.yyhchar (${res.size_kb} KB)！`);
      } else {
        toast(`🧪 已安装试玩包到 char_mods/${res.id}.yyhchar（未改动当前启用设置）`);
      }
    } catch (e) {
      toast("安装到主启动器失败: " + e.message, "err");
    }
  }

  // ===========================================================================
  // v2.2 CO-CREATION STARTER HOME, SNAPSHOTS & 2-ROUND FEEDBACK WORKBENCH
  // ===========================================================================
  function setStudioViewMode(mode, persist = true) {
    const m = mode === "editor" ? "editor" : "cocreate";
    state.viewMode = m;
    if ($("coCreateHome")) $("coCreateHome").classList.toggle("hidden", m !== "cocreate");
    if ($("workspaceShell")) $("workspaceShell").classList.toggle("hidden", m === "cocreate");
    if ($("btnToggleCoCreateView")) {
      $("btnToggleCoCreateView").textContent = m === "cocreate" ? "🔧 专业编辑器" : "🏠 共创首页";
    }
    if (persist) {
      try { localStorage.setItem("yyh_char_studio_view", m); } catch {}
    }
    if (m === "cocreate") renderCoCreateHome();
    if (m === "editor") {
      try { drawAnimCanvas(); } catch {}
    }
    updateCreationStepper();
  }

  const CC_FIGHTER_CATALOG = [
    { slot: 3, slug: "yusuke", name_zh: "浦饭幽助", name_en: "Yusuke", aliases: ["浦饭幽助", "浦饭", "幽助", "yusuke"] },
    { slot: 4, slug: "hiei", name_zh: "飞影", name_en: "Hiei", aliases: ["飞影", "hiei"] },
    { slot: 1, slug: "kurama", name_zh: "藏马", name_en: "Kurama", aliases: ["藏马", "妖狐", "kurama"] },
    { slot: 2, slug: "kuwabara", name_zh: "桑原和真", name_en: "Kuwabara", aliases: ["桑原和真", "桑原", "kuwabara"] },
    { slot: 0, slug: "genkai", name_zh: "幻海", name_en: "Genkai", aliases: ["幻海", "genkai"] },
    { slot: 5, slug: "sensui", name_zh: "仙水忍", name_en: "Sensui", aliases: ["仙水忍", "仙水", "sensui"] },
    { slot: 10, slug: "toguro", name_zh: "户愚吕弟", name_en: "Younger Toguro", aliases: ["户愚吕弟", "户愚吕(弟)", "户愚吕", "toguro"] },
    { slot: 6, slug: "jin", name_zh: "阵", name_en: "Jin", aliases: ["风使阵", "阵", "jin"] },
    { slot: 7, slug: "itsuki", name_zh: "树", name_en: "Itsuki", aliases: ["暗扶树", "树", "itsuki"] },
    { slot: 8, slug: "elder_toguro", name_zh: "户愚吕兄", name_en: "Elder Toguro", aliases: ["户愚吕兄", "户愚吕(兄)", "elder toguro"] },
    { slot: 9, slug: "chu", name_zh: "酎", name_en: "Chu", aliases: ["醉拳酎", "酎", "chu"] },
  ];

  const CC_MOVE_SPECS = [
    { anim_id: 130, input: "5A", name_zh: "站立重拳", name_en: "Standing Heavy Punch", aliases: ["站立重拳", "站立重攻击", "站重拳", "站重", "重拳", "5a", "standing heavy", "heavy punch"] },
    { anim_id: 128, input: "5B", name_zh: "站立轻拳", name_en: "Standing Light Punch", aliases: ["站立轻拳", "站立轻攻击", "站轻拳", "站轻", "轻拳", "5b", "standing light", "light punch", "jab"] },
    { anim_id: 134, input: "2A", name_zh: "蹲下重拳/重扫腿", name_en: "Crouching Heavy / Sweep", aliases: ["蹲重拳", "蹲下重拳", "蹲下重攻击", "蹲重", "下重", "蹲下重扫腿", "下扫腿", "2a", "crouching heavy", "crouch heavy", "sweep"] },
    { anim_id: 132, input: "2B", name_zh: "蹲下轻拳", name_en: "Crouching Light", aliases: ["蹲轻拳", "蹲下轻拳", "蹲下轻攻击", "蹲轻", "下轻", "2b", "crouching light", "crouch light"] },
    { anim_id: 131, input: "6A", name_zh: "前重踢/突进重击", name_en: "Forward Heavy Kick", aliases: ["前重踢", "前重拳", "前重", "6a", "forward heavy"] },
    { anim_id: 129, input: "6B", name_zh: "近身二段重击", name_en: "Close Multi-Hit", aliases: ["近身二段", "二段重击", "6b", "forward light", "close multi"] },
    { anim_id: 144, input: "jB", name_zh: "空中轻攻击", name_en: "Air Light Attack", aliases: ["空中轻", "跳轻", "jb", "air light"] },
    { anim_id: 149, input: "jA", name_zh: "空中重攻击", name_en: "Air Heavy Attack", aliases: ["空中重", "跳重", "ja", "air heavy"] },
    { anim_id: 184, input: "Throw", name_zh: "近身投技", name_en: "Throw", aliases: ["投技", "近身投技", "抓人", "摔技", "throw"] },
  ];

  function ccMatchMovesInText(text) {
    const low = String(text || "").trim().toLowerCase();
    if (!low) return [];
    const foundIds = [];
    for (const m of low.matchAll(/#(\d{1,3})\b/g)) {
      const aid = parseInt(m[1], 10);
      if (CC_MOVE_SPECS.some((s) => s.anim_id === aid) && !foundIds.includes(aid)) foundIds.push(aid);
    }
    const pairs = [];
    for (const s of CC_MOVE_SPECS) {
      for (const al of s.aliases) pairs.push([al.toLowerCase(), s.anim_id]);
    }
    pairs.sort((a, b) => b[0].length - a[0].length);
    let masked = low;
    for (const [al, aid] of pairs) {
      if (al.length <= 2 && /^[a-z0-9]+$/.test(al)) {
        const re = new RegExp(`(?<![a-z0-9])${al.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![a-z0-9])`, "g");
        if (re.test(masked)) {
          if (!foundIds.includes(aid)) foundIds.push(aid);
          masked = masked.replace(re, " ".repeat(al.length));
        }
      } else if (masked.includes(al)) {
        if (!foundIds.includes(aid)) foundIds.push(aid);
        masked = masked.split(al).join(" ".repeat(al.length));
      }
    }
    return foundIds.map((id) => CC_MOVE_SPECS.find((s) => s.anim_id === id)).filter(Boolean);
  }

  function ccMatchFightersInText(text) {
    const low = String(text || "").trim().toLowerCase();
    if (!low) return [];
    const pairs = [];
    for (const f of CC_FIGHTER_CATALOG) {
      for (const al of f.aliases) pairs.push([al.toLowerCase(), f]);
    }
    pairs.sort((a, b) => b[0].length - a[0].length);
    let masked = low;
    const found = [];
    const seen = new Set();
    for (const [al, f] of pairs) {
      if (masked.includes(al)) {
        if (!seen.has(f.slot)) {
          seen.add(f.slot);
          found.push(f);
        }
        masked = masked.split(al).join(" ".repeat(al.length));
      }
    }
    return found;
  }

  function ccMatchFighterInText(text) {
    const list = ccMatchFightersInText(text);
    return list.length ? list[0] : null;
  }

  const CC_ASPECT_LABELS = {
    startup: "起手 / 前摇",
    recovery: "收招 / 后摇",
    active: "有效帧 / 持续判定",
    damage: "伤害数值",
    hitbox: "判定范围 / 攻击框",
  };
  const CC_PROTECT_MARKERS = [
    "不要再改", "不要改", "不要动", "别再改", "别改", "别动",
    "不改", "不动", "保持原样", "保持不变", "不变", "维持",
    "现在刚好", "已经刚好", "刚好", "已经满意", "满意", "保留", "原样",
    "don't touch", "do not touch", "don't change", "do not change",
    "keep", "unchanged", "preserve", "already good", "leave untouched",
  ];
  const CC_ASPECT_KWS = {
    startup: ["起手", "前摇", "出招快", "出招慢", "出招变快", "出招变慢", "出招速度", "出招缩短", "出招提前", "startup", "windup", "faster startup"],
    recovery: ["收招", "后摇", "收不回来", "打空后", "早点防御", "恢复慢", "恢复快", "恢复时间", "恢复手感", "打空恢复", "收招恢复", "recovery", "endlag", "whiff recovery"],
    active: ["有效帧", "持续帧", "攻击帧", "active frame", "active frames"],
    damage: ["伤害", "攻击力", "扣血", "威力", "打人疼", "damage", "dmg"],
    hitbox: ["判定范围", "判定框", "攻击框", "攻击范围", "范围", "手短", "打得更远", "距离", "hitbox", "reach", "range"],
  };
  const CC_ALL_FRAMES_PROTECT_KWS = [
    "任何帧数", "所有帧数", "全部帧数", "全部帧", "所有帧", "任何帧",
    "动作和帧数", "关键帧",
    "不改帧数", "不要改帧数", "不要动帧数", "别改帧数", "别动帧数", "不动帧数",
    "帧数不变", "帧数不动", "帧数保持不变", "帧数保持原样",
    "不要改任何帧", "不要动任何帧", "别改任何帧", "别动任何帧",
    "all frames", "any frames", "frames unchanged", "no frame changes",
    "don't change frames", "do not change frames", "keep all frames",
  ];
  const CC_PROTECTED_FIELD_KWS = {
    chip_stun: ["削血/眩晕", "削血和眩晕", "削血与眩晕", "削血", "眩晕", "磨血", "晕值", "chip_stun", "chip damage", "stun"],
    hit_prop: ["命中属性", "击中属性", "打击属性", "hit_prop", "hit property"],
    hit_flag: ["命中标志", "受击标志", "受击属性", "击飞属性", "hit_flag", "hit flag"],
    attack_boxes: ["攻击框", "攻击判定框", "attack_box", "attack_boxes"],
    hurtboxes: ["受击框", "被击框", "hurtbox", "hurtboxes"],
    guard_boxes: ["防御框", "guard_box", "guard_boxes"],
    pushbox: ["挤推框", "碰撞框", "pushbox"],
    meta_slot: ["精灵帧槽", "精灵槽", "meta_slot"],
    offset: ["位移偏移", "帧位移", "dx", "dy"],
  };
  const CC_STRICT_WL_GOAL_KWS = [
    "只改", "只把", "仅改", "仅把", "只调", "仅调", "只动", "仅动",
    "只增加", "只减少", "只提高", "只降低", "只加", "只减",
    "only change", "only edit", "only modify", "only adjust",
  ];
  const CC_STRICT_WL_PRESERVE_KWS = [
    "其他任何属性", "其余任何属性", "其它任何属性",
    "其他属性", "其余属性", "其它属性",
    "其他设置", "其余设置", "其它设置",
    "其他参数", "其余参数", "其它参数",
    "其他都不动", "其他不动", "其余不动", "其他不变", "其余不变",
    "不要改其他", "别改其他", "不要动其他", "别动其他",
    "all other", "nothing else", "other properties", "other attributes",
  ];
  const CC_TOTAL_DURATION_INVARIANT_KWS = [
    "总时长不变", "总帧数不变", "总时长保持不变", "总帧数保持不变",
    "总长不变", "总时长维持不变", "总帧不变", "总时长不变动", "整体时长不变",
    "total duration unchanged", "total frames unchanged", "same total duration", "same total frames",
  ];
  const CC_RUNTIME_HP_MODE_KWS = ["实机扣血", "实战扣血", "实际扣血", "命中扣血", "游戏里扣血", "runtime hp", "hp drop"];
  const CC_UNSUPPORTED_SKILL_KWS = ["霸体", "无敌帧", "无敌", "瞬移", "分身", "当身", "弹反", "时间暂停", "时停", "新必杀", "加一招", "加个必杀", "加新招", "新增招式", "飞行道具", "发波", "super armor", "teleport", "counter stance", "time stop"];
  const CC_UNSUPPORTED_ART_KWS = ["高清贴图", "换贴图", "重画贴图", "换服装", "穿外套", "长外套", "换装", "皮肤", "换皮", "hd skin", "reskin", "outfit"];
  const CC_CN_DIGITS = { "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9 };

  function ccParseSmallNumber(tok) {
    if (tok == null) return null;
    const s = String(tok).trim();
    if (!s) return null;
    if (/^\d+$/.test(s)) return parseInt(s, 10);
    if (CC_CN_DIGITS[s] != null) return CC_CN_DIGITS[s];
    if (s === "十") return 10;
    if (s.includes("十")) {
      const [l, r] = s.split("十", 2);
      const tens = l ? CC_CN_DIGITS[l] : 1;
      const ones = r ? CC_CN_DIGITS[r] : 0;
      if (tens != null && ones != null) return tens * 10 + ones;
    }
    return null;
  }

  function ccClauseProtectsAllFrames(low, detectedAsps) {
    if (CC_ALL_FRAMES_PROTECT_KWS.some((k) => low.includes(k))) return true;
    const hasSpecificPhase = detectedAsps.some((a) => ["startup", "active", "recovery"].includes(a));
    if (!hasSpecificPhase && (low.includes("帧数") || low.includes("frames"))) return true;
    return false;
  }

  function ccDetectProtectedFields(low) {
    const out = [];
    for (const [fk, kws] of Object.entries(CC_PROTECTED_FIELD_KWS)) {
      if (kws.some((k) => low.includes(k))) out.push(fk);
    }
    return out;
  }

  function ccStripNonValueNumbers(low) {
    return low
      .replace(/#\d+\b/g, " ")
      .replace(/\b(?:[1-9][abc]|j[abc]|68000|[12]p|v\d+|r\d+(?:-[0-9a-f]+)?)\b/g, " ")
      .replace(/第[一二三四五六七八九十\d]+[轮版回次招帧个]/g, " ");
  }

  function ccExtractChangeDelta(clause, aspect) {
    const raw = String(clause || "").trim();
    const low = raw.toLowerCase();
    const unit = aspect === "damage" ? "点" : (["startup", "recovery", "active"].includes(aspect) ? "帧" : "");
    const numPat = "(\\d+|[零一二两三四五六七八九十]+)";

    // 0. Guard FIRST against fractional / approximate / percentage / multiplier numeric expressions (R5-06)
    const cleaned0 = ccStripNonValueNumbers(low);
    const hasApproxOrFrac = /\d+\.\d+/.test(cleaned0)
      || ["点半", "帧半", "差不多", "大概", "大约", "左右", "翻倍", "双倍", "减半", "一半", "百分", "%"].some((k) => cleaned0.includes(k));
    const hasAnyNum0 = /\d/.test(cleaned0)
      || /[一二两三四五六七八九十]+(?:点|帧|%|倍|半)/.test(cleaned0)
      || ["翻倍", "双倍", "减半", "一半"].some((k) => cleaned0.includes(k));
    if (hasApproxOrFrac && hasAnyNum0) {
      return {
        aspect,
        value_mode: "unparsed_numeric",
        expected_start_value: null,
        target_value: null,
        direction: "",
        amount: null,
        unit,
        signed_delta: null,
        explicit_numeric_intent: true,
        numeric_parse_ok: false,
        clause: raw,
      };
    }

    // 1. Absolute range: "从 16 改成 18" / "from 16 to 18"
    const mRange = raw.match(new RegExp(`(?:从|由)\\s*${numPat}\\s*(?:点|伤害|帧|f\\b)?\\s*(?:改成|改到|改为|调成|调到|调为|变成|变为|设为|设定为|提到|升到|降到|减到|加到|到|至|->|→)\\s*${numPat}\\s*(?:点|伤害|帧|f\\b)?`, "i"))
      || low.match(/\bfrom\s+(\d+)\s*(?:pts?|f|frames?)?\s*(?:to|->)\s*(\d+)\b/i);
    if (mRange) {
      const vFrom = ccParseSmallNumber(mRange[1]);
      const vTo = ccParseSmallNumber(mRange[2]);
      if (vFrom != null && vTo != null) {
        const sd = vTo - vFrom;
        const direction = sd > 0 ? "increase" : (sd < 0 ? "decrease" : "unchanged");
        return {
          aspect,
          value_mode: "absolute",
          expected_start_value: vFrom,
          target_value: vTo,
          direction,
          amount: Math.abs(sd),
          unit,
          signed_delta: sd,
          explicit_numeric_intent: true,
          numeric_parse_ok: true,
          clause: raw,
        };
      }
    }

    // 2. Absolute target without explicit start: "改到 18" / "调为 18" / "改成 18" / "设为 18"
    const mAbs = raw.match(new RegExp(`(?:改成|改到|改为|调成|调到|调为|变成|变为|设为|设定为|提到|升到|降到|减到|加到)\\s*${numPat}\\s*(?:点|伤害|帧|f\\b)?`, "i"))
      || low.match(/\b(?:set|change|adjust|make)\b[^0-9]{0,24}\bto\s+(\d+)\b/i);
    if (mAbs) {
      const vTo = ccParseSmallNumber(mAbs[1]);
      if (vTo != null) {
        return {
          aspect,
          value_mode: "absolute",
          expected_start_value: null,
          target_value: vTo,
          direction: "set",
          amount: null,
          unit,
          signed_delta: null,
          explicit_numeric_intent: true,
          numeric_parse_ok: true,
          clause: raw,
        };
      }
    }

    // 3. Relative delta ("加两点" / "再加一点" / "快两帧" / "减两点")
    let direction = "";
    let amount = null;
    if (aspect === "damage") {
      const mDec = raw.match(new RegExp(`(?:再减|减低|减少|降低|削弱|削减|下调|减|少|扣|降|-)\\s*${numPat}?\\s*(?:点|伤害)?`))
        || low.match(/(?:decrease|reduce|minus|less|lower)\s*(\d+)?/);
      const mInc = raw.match(new RegExp(`(?:再加|增加|提高|提升|加上|加强|上涨|加|多|增|涨|\\+)\\s*${numPat}?\\s*(?:点|伤害)?`))
        || low.match(/(?:increase|plus|add|more|higher|buff)\s*(\d+)?/);
      if (mDec && (!mInc || raw.indexOf(mDec[0]) <= raw.indexOf(mInc[0]))) {
        direction = "decrease";
        amount = ccParseSmallNumber(mDec[1]);
      } else if (mInc) {
        direction = "increase";
        amount = ccParseSmallNumber(mInc[1]);
      }
      if (direction && amount == null) {
        const mNum = raw.match(new RegExp(`${numPat}\\s*点`));
        if (mNum) amount = ccParseSmallNumber(mNum[1]);
      }
    } else if (["startup", "recovery", "active"].includes(aspect)) {
      const mShort = raw.match(new RegExp(`(?:再减|再快|缩短|减少|变快|提前|快|少|减|早|-)\\s*${numPat}?\\s*(?:帧|f\\b)?`, "i"))
        || low.match(/(?:faster|shorter|reduce|minus|less|earlier)\s*(\d+)?/);
      const mLong = raw.match(new RegExp(`(?:再加|再慢|延长|增加|拉长|变慢|慢|多|加|晚|\\+)\\s*${numPat}?\\s*(?:帧|f\\b)?`, "i"))
        || low.match(/(?:slower|longer|increase|plus|add|more|later)\s*(\d+)?/);
      if (mShort && (!mLong || raw.indexOf(mShort[0]) <= raw.indexOf(mLong[0]))) {
        direction = "decrease";
        amount = ccParseSmallNumber(mShort[1]);
      } else if (mLong) {
        direction = "increase";
        amount = ccParseSmallNumber(mLong[1]);
      }
      if (direction && amount == null) {
        const mNum = raw.match(new RegExp(`${numPat}\\s*(?:帧|f\\b)`, "i"));
        if (mNum) amount = ccParseSmallNumber(mNum[1]);
      }
    } else if (aspect === "hitbox") {
      if (/(?:扩大|变大|加长|更远|拉长|大|远|increase|bigger|wider|longer)/.test(low)) direction = "increase";
      else if (/(?:缩小|变小|缩短|变短|小|短|shrink|smaller|shorter)/.test(low)) direction = "decrease";
    }
    const signedDelta = (amount != null && direction)
      ? (direction === "decrease" ? -amount : amount)
      : null;
    if (signedDelta != null) {
      return {
        aspect,
        value_mode: "relative",
        expected_start_value: null,
        target_value: null,
        direction,
        amount,
        unit,
        signed_delta: signedDelta,
        explicit_numeric_intent: true,
        numeric_parse_ok: true,
        clause: raw,
      };
    }

    // 4. Guard: explicit numeric wording that failed to parse into concrete numbers (R5-06)
    const cleaned = ccStripNonValueNumbers(low);
    const hasUnparsedNum = /\d+(?:\.\d+)?/.test(cleaned)
      || /[一二两三四五六七八九十]+(?:点|帧|%|倍|半)/.test(cleaned)
      || ["翻倍", "双倍", "减半", "一半", "百分", "%", "点半", "帧半", "倍"].some((k) => cleaned.includes(k));
    return {
      aspect,
      value_mode: hasUnparsedNum ? "unparsed_numeric" : (direction ? "direction_only" : ""),
      expected_start_value: null,
      target_value: null,
      direction,
      amount: null,
      unit,
      signed_delta: null,
      explicit_numeric_intent: hasUnparsedNum,
      numeric_parse_ok: !hasUnparsedNum,
      clause: raw,
    };
  }

  function ccFormatActionShort(act, moveStats = null, frozenBaseStats = null, mode = "") {
    if (act.aspect === "damage" && mode === "runtime_hp_drop") {
      const start = act.expected_start_value != null ? `${act.expected_start_value} → ` : "";
      const target = act.target_value ?? (act.signed_delta == null ? "待确认" : `${act.signed_delta > 0 ? "+" : ""}${act.signed_delta}`);
      return `实机扣血目标 ${start}${target} 点（同条件命中复验）`;
    }
    const lbl = CC_ASPECT_LABELS[act.aspect] || act.aspect;
    const rawU = act.unit || "";
    const u = rawU === "damage" ? "点" : (rawU === "frames" ? "帧" : rawU);
    const liveV = moveStats && moveStats[act.aspect] != null ? Number(moveStats[act.aspect]) : null;
    const baseV = (frozenBaseStats && frozenBaseStats[act.aspect] != null) ? Number(frozenBaseStats[act.aspect]) : liveV;
    const vanV = (frozenBaseStats && frozenBaseStats[`vanilla_${act.aspect}`] != null)
      ? Number(frozenBaseStats[`vanilla_${act.aspect}`])
      : ((moveStats && moveStats[`vanilla_${act.aspect}`] != null) ? Number(moveStats[`vanilla_${act.aspect}`]) : null);
    const vanTag = (vanV != null && baseV != null && vanV !== baseV) ? `，原版 ${vanV}${u}` : "";
    const editedTag = (frozenBaseStats && baseV != null && liveV != null && liveV !== baseV) ? `，当前 ${liveV}${u}` : "";

    if (act.target_value != null) {
      if (baseV != null) {
        const d = act.target_value - baseV;
        const dStr = d > 0 ? `+${d}` : String(d);
        return editedTag
          ? `${lbl} (本轮起点 ${baseV} → 目标 ${act.target_value}${u}${editedTag}${vanTag})`
          : `${lbl} (这次从 ${baseV} 改到 ${act.target_value}${u} [${dStr}${u}]${vanTag})`;
      }
      if (act.expected_start_value != null) {
        return `${lbl} (${act.expected_start_value} → ${act.target_value}${u})`;
      }
      return `${lbl} (目标 ${act.target_value}${u})`;
    }
    if (act.explicit_numeric_intent && act.numeric_parse_ok === false) {
      return `${lbl} (数值目标待澄清)`;
    }
    if (act.signed_delta != null) {
      const sign = act.signed_delta > 0 ? `+${act.signed_delta}` : String(act.signed_delta);
      if (baseV != null) {
        const tgt = baseV + act.signed_delta;
        return editedTag
          ? `${lbl} (本轮起点 ${baseV} → 目标 ${tgt}${u}${editedTag}${vanTag})`
          : `${lbl} (这次从 ${baseV} 改到 ${tgt}${u} [${sign}${u}]${vanTag})`;
      }
      return `${lbl} (${sign}${u})`;
    }
    if (act.direction === "decrease") return `${lbl} (缩短/减少)`;
    if (act.direction === "increase") return `${lbl} (延长/增加)`;
    return lbl;
  }

  function ccSplitClauses(text) {
    const raw = String(text || "").trim();
    if (!raw) return [];
    const out = [];
    for (const p of raw.split(/[，,。.;；!\n]+/)) {
      const tp = p.trim();
      if (!tp) continue;
      for (const s1 of tp.split(/(?:但是|不过|但|而)/)) {
        const ts1 = s1.trim();
        if (!ts1) continue;
        for (const s2 of ts1.split(/(?=(?:不要再改|不要改|不要动|别再改|别改|别动)[^，,。.;；!\n]*(?:起手|前摇|收招|后摇|伤害|攻击力|判定|有效帧|帧|削血|眩晕|命中属性))/)) {
          const ts2 = s2.trim();
          if (ts2) out.push(ts2);
        }
      }
    }
    return out;
  }

  function ccDetectAspectsInClause(low) {
    const out = [];
    for (const [asp, kws] of Object.entries(CC_ASPECT_KWS)) {
      if (kws.some((k) => low.includes(k))) out.push(asp);
    }
    return out;
  }

  function ccParseModificationSpec(goal, preserve = "", explicitAspect = "") {
    const targetAspects = [];
    const protectedAspects = [];
    const protectedFields = [];
    const actions = [];
    const addUniq = (arr, v) => { if (v && !arr.includes(v)) arr.push(v); };
    let unsupportedReason = "";
    let suggestedRoute = "";
    let lastMentioned = [];
    let totalFramesUnchanged = false;
    let framesUnchanged = false;
    const goalLowAll = String(goal || "").toLowerCase();
    const preserveLowAll = String(preserve || "").toLowerCase();
    const damageTargetMode = CC_RUNTIME_HP_MODE_KWS.some((k) => goalLowAll.includes(k))
      ? "runtime_hp_drop"
      : (/配置伤害|编辑器伤害|config damage|attack_hdr\.damage/.test(goalLowAll)
        ? "config_damage" : (state.damageTargetMode || "config_damage"));

    function mergeAction(act) {
      const idx = actions.findIndex((x) => x.aspect === act.aspect);
      if (idx >= 0) {
        const ex = actions[idx];
        if (act.target_value != null && ex.target_value == null) {
          ex.target_value = act.target_value;
          ex.value_mode = "absolute";
          ex.explicit_numeric_intent = true;
          ex.numeric_parse_ok = true;
        }
        if (act.expected_start_value != null && ex.expected_start_value == null) ex.expected_start_value = act.expected_start_value;
        if (act.direction && !ex.direction) ex.direction = act.direction;
        if (act.amount != null && ex.amount == null) ex.amount = act.amount;
        if (act.signed_delta != null && ex.signed_delta == null) ex.signed_delta = act.signed_delta;
        if (ex.amount != null && ex.direction && ex.signed_delta == null) ex.signed_delta = ex.direction === "decrease" ? -ex.amount : ex.amount;
        if (act.explicit_numeric_intent && act.numeric_parse_ok === false && ex.target_value == null && ex.signed_delta == null) {
          ex.explicit_numeric_intent = true;
          ex.numeric_parse_ok = false;
        }
      } else {
        actions.push(act);
      }
    }

    for (const cl of ccSplitClauses(goal)) {
      const low = cl.toLowerCase();
      const isTotalInv = CC_TOTAL_DURATION_INVARIANT_KWS.some((k) => low.includes(k));
      if (isTotalInv) totalFramesUnchanged = true;
      const asps = ccDetectAspectsInClause(low);
      const pFields = ccDetectProtectedFields(low);
      if (isTotalInv && !asps.length) continue;

      const isProtect = !isTotalInv && CC_PROTECT_MARKERS.some((m) => low.includes(m));
      if (isProtect) {
        asps.forEach((a) => addUniq(protectedAspects, a));
        pFields.forEach((f) => addUniq(protectedFields, f));
        const protAllFrames = ccClauseProtectsAllFrames(low, asps);
        if (protAllFrames) {
          framesUnchanged = true;
          ["frames", "startup", "active", "recovery"].forEach((a) => addUniq(protectedAspects, a));
        }
        if (!asps.length && !pFields.length && !protAllFrames && lastMentioned.length && ["不要再改", "不要改", "不要动", "别改", "别动", "保持原样", "保持不变"].some((m) => low.includes(m))) {
          lastMentioned.forEach((a) => addUniq(protectedAspects, a));
        }
        continue;
      }
      if (asps.length) {
        lastMentioned = [...asps];
        for (const a of asps) {
          addUniq(targetAspects, a);
          mergeAction(ccExtractChangeDelta(cl, a));
        }
      } else if (lastMentioned.length) {
        const prevAsp = lastMentioned[lastMentioned.length - 1];
        const followAct = ccExtractChangeDelta(cl, prevAsp);
        if (followAct.direction || followAct.amount != null || followAct.target_value != null || (followAct.explicit_numeric_intent && followAct.numeric_parse_ok === false)) {
          mergeAction(followAct);
        }
      }
      if (!unsupportedReason) {
        if (CC_UNSUPPORTED_ART_KWS.some((k) => low.includes(k))) {
          unsupportedReason = "该需求属于角色外观/服装换皮，请切到【换外观（高清工坊）】路线完成，不会误改招式帧数。";
          suggestedRoute = "hd_skin";
        } else if (CC_UNSUPPORTED_SKILL_KWS.some((k) => low.includes(k))) {
          unsupportedReason = "该需求涉及新增招式或特殊战斗机制（如霸体/弹反/瞬移/新必杀），不属于纯招式微调范围，请切到【改原版技能 / Skill-Forge】或【做新角色】。";
          suggestedRoute = "vanilla_skill_mod";
        }
      }
    }
    for (const cl of ccSplitClauses(preserve)) {
      const low = cl.toLowerCase();
      if (CC_TOTAL_DURATION_INVARIANT_KWS.some((k) => low.includes(k))) {
        totalFramesUnchanged = true;
        continue;
      }
      const pAsps = ccDetectAspectsInClause(low);
      pAsps.forEach((a) => addUniq(protectedAspects, a));
      ccDetectProtectedFields(low).forEach((f) => addUniq(protectedFields, f));
      if (ccClauseProtectsAllFrames(low, pAsps)) {
        framesUnchanged = true;
        ["frames", "startup", "active", "recovery"].forEach((a) => addUniq(protectedAspects, a));
      }
    }
    const expA = String(explicitAspect || "").trim().toLowerCase();
    if (expA && CC_ASPECT_LABELS[expA] && !targetAspects.length) {
      addUniq(targetAspects, expA);
      actions.push(ccExtractChangeDelta(goal, expA));
    }
    const aspectConflicts = [];
    for (const a of targetAspects) {
      if (protectedAspects.includes(a)) addUniq(aspectConflicts, a);
      else if (["startup", "active", "recovery"].includes(a) && protectedAspects.includes("frames")) addUniq(aspectConflicts, a);
    }
    const strictFieldWhitelist = CC_STRICT_WL_GOAL_KWS.some((k) => goalLowAll.includes(k))
      || CC_STRICT_WL_PRESERVE_KWS.some((k) => preserveLowAll.includes(k));
    const preserveDamage = !targetAspects.includes("damage");
    const effFramesUnchanged = framesUnchanged || protectedAspects.includes("frames") || (
      targetAspects.length > 0
      && !targetAspects.some((a) => ["startup", "active", "recovery"].includes(a))
      && (strictFieldWhitelist || protectedAspects.length > 0)
    );
    const needsNumericClarification = actions.some((a) => Boolean(a.explicit_numeric_intent) && a.numeric_parse_ok === false);
    return {
      target_aspects: targetAspects,
      primary_aspect: targetAspects[0] || "",
      protected_aspects: protectedAspects,
      protected_fields: protectedFields,
      strict_field_whitelist: strictFieldWhitelist,
      needs_numeric_clarification: needsNumericClarification,
      actions,
      is_multi_aspect: actions.length > 1,
      constraints: {
        total_frames_unchanged: totalFramesUnchanged,
        frames_unchanged: effFramesUnchanged,
        preserve_damage: preserveDamage,
        strict_field_whitelist: strictFieldWhitelist,
      },
      damage_target_mode: damageTargetMode,
      aspect_conflicts: aspectConflicts,
      unsupported_in_route: Boolean(unsupportedReason && !targetAspects.length),
      unsupported_reason: !targetAspects.length ? unsupportedReason : "",
      suggested_route: !targetAspects.length ? suggestedRoute : "",
    };
  }

  const CC_APPROVED_ASPECT_TAGS = {
    recovery: ["收招", "后摇", "recovery"],
    startup: ["起手", "前摇", "startup"],
    active: ["有效帧", "持续帧", "active"],
    damage: ["伤害", "攻击力", "damage"],
    hitbox: ["判定", "攻击框", "hitbox"],
  };

  function findConflictingApprovedItems(animId, targetAspects) {
    const approved = Array.isArray(state.reviewState?.approved_items) ? state.reviewState.approved_items : [];
    if (!approved.length || !Array.isArray(targetAspects) || !targetAspects.length) return [];
    const aidStr = animId != null && String(animId).trim() !== "" ? String(animId).trim() : "";
    const out = [];
    for (const raw of approved) {
      const txt = String(raw || "").trim();
      if (!txt) continue;
      // Scope check: if approved item explicitly names another #anim_id, skip it!
      const mAid = txt.match(/#(\d{1,3})\b/);
      if (aidStr && mAid && mAid[1] !== aidStr) continue;
      const low = txt.toLowerCase();
      let matchedAspect = "";
      let mentionsAnySpecificAspect = false;
      for (const [asp, kws] of Object.entries(CC_APPROVED_ASPECT_TAGS)) {
        if (kws.some((k) => low.includes(k))) {
          mentionsAnySpecificAspect = true;
          if (targetAspects.includes(asp)) matchedAspect = asp;
        }
      }
      const wholeMoveCurrentlyApproved = Boolean(state.reviewState?.status === "approved" && !state.reviewState?.stale_approval);
      if (matchedAspect || (wholeMoveCurrentlyApproved && !mentionsAnySpecificAspect && mAid && aidStr && mAid[1] === aidStr)) {
        out.push({ item: txt, aspect: matchedAspect || targetAspects[0] });
      }
    }
    return out;
  }

  function stripAspectFromPreserveText(preserveText, aspects) {
    const raw = String(preserveText || "").trim();
    if (!raw || !Array.isArray(aspects) || !aspects.length) return raw;
    const kwSet = [];
    for (const a of aspects) {
      for (const k of (CC_APPROVED_ASPECT_TAGS[a] || [])) kwSet.push(k);
    }
    const kept = raw.split(/[，,。.;；]+/).map((s) => s.trim()).filter(Boolean).filter((seg) => {
      const low = seg.toLowerCase();
      return !kwSet.some((k) => low.includes(k));
    });
    return kept.join("，");
  }

  async function persistApprovedItemsUpdate(remainingApproved) {
    if (!state.pid || state.isExample) return;
    try {
      const res = await apiPostRaw(`/api/v1/projects/${encodeURIComponent(state.pid)}/review/feedback`, {
        verdict: state.reviewState?.status || "needs_changes",
        comment: "玩家确认解除旧认可项，改为允许重新调整",
        anim_id: state.animId ? Number(state.animId) : null,
        approved_items: remainingApproved,
      });
      if (res.ok && res.data?.review) {
        state.reviewState = res.data.review;
      } else if (state.reviewState) {
        state.reviewState = { ...state.reviewState, approved_items: remainingApproved };
      }
    } catch {
      if (state.reviewState) {
        state.reviewState = { ...state.reviewState, approved_items: remainingApproved };
      }
    }
  }

  function populateCoCreateFighterSelect() {
    const sel = $("ccTargetFighter");
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = `<option value="">-- 选角色 --</option>`;
    for (const f of CC_FIGHTER_CATALOG) {
      const opt = document.createElement("option");
      opt.value = String(f.slot);
      opt.textContent = `${f.name_zh} (${f.name_en})`;
      sel.appendChild(opt);
    }
    if (prev !== "") sel.value = prev;
  }

  function getHostServiceInfo(studioKey) {
    const hs = window.__yyhHostServices;
    if (hs && hs[studioKey] && hs[studioKey].url) {
      return { running: Boolean(hs[studioKey].running), url: String(hs[studioKey].url).replace(/\/+$/, ""), port: hs[studioKey].port || null };
    }
    if (studioKey === "character") {
      return { running: true, url: window.location.origin, port: Number(window.location.port) || 19940 };
    }
    return { running: false, url: "", port: null };
  }

  function resolveCurrentTargetState(overrideInputs = null) {
    const goal = overrideInputs && overrideInputs.goal !== undefined
      ? String(overrideInputs.goal || "").trim()
      : ($("ccGoalInput")?.value || "").trim();
    const preserve = overrideInputs && overrideInputs.preserve !== undefined
      ? String(overrideInputs.preserve || "").trim()
      : ($("ccPreserveInput")?.value || "").trim();
    const fromModal = Boolean(overrideInputs && overrideInputs.fromModal);
    const goalMoves = ccMatchMovesInText(goal);
    const forbiddenMoves = ccMatchMovesInText(preserve);
    const forbiddenIds = forbiddenMoves.map((m) => m.anim_id);

    const editSpec = ccParseModificationSpec(goal, preserve, state.aspectUserPicked ? state.targetAspect : "");
    const aspect = editSpec.primary_aspect || "";

    const projFighter = (state.pid && !state.isExample && state.proj?.project_kind === "vanilla_mod" && state.proj?.vanilla_slot != null)
      ? (CC_FIGHTER_CATALOG.find((f) => String(f.slot) === String(state.proj.vanilla_slot)) || null)
      : null;

    const goalFighter = ccMatchFighterInText(goal);
    const forbiddenFighters = ccMatchFightersInText(preserve);
    const forbiddenFighterSlots = forbiddenFighters.map((f) => f.slot);

    let fighter = goalFighter;
    if (!fighter && state.targetFighterSlot !== null && state.targetFighterSlot !== "") {
      fighter = CC_FIGHTER_CATALOG.find((f) => String(f.slot) === String(state.targetFighterSlot)) || null;
    }
    if (!fighter && projFighter) {
      fighter = projFighter;
    }

    const curAidStr = state.targetMoveId || (state.pid ? String(state.animId || "") : "");
    const curAid = /^\d+$/.test(curAidStr) ? parseInt(curAidStr, 10) : null;
    const curMove = curAid !== null ? (CC_MOVE_SPECS.find((m) => m.anim_id === curAid) || null) : null;

    const gLow = goal.toLowerCase();
    const vagueAttack = !goalMoves.length && ["出拳", "打人", "普攻", "攻击", "出招", "拳", "脚", "punch", "attack", "kick"].some((k) => gLow.includes(k));

    let res = null;
    // PRIORITY 0 (A1): Fighter ↔ Open Project Mismatch OR Open Project's Fighter is Forbidden in Preserve!
    if (projFighter) {
      const targetMismatch = Boolean(fighter && fighter.slot !== projFighter.slot);
      const projForbidden = forbiddenFighterSlots.includes(projFighter.slot);
      if (targetMismatch || projForbidden) {
        const reqM = goalMoves.length === 1 ? goalMoves[0] : null;
        const tName = (fighter && fighter.slot !== projFighter.slot) ? fighter.name_zh : "目标角色";
        const mSuffix = reqM ? `的${reqM.name_zh}（${reqM.input}）` : "";
        const q = targetMismatch
          ? `当前打开的是「${projFighter.name_zh}」（${state.pid}）工程，但你想改的是「${tName}」${mSuffix}。请先为「${tName}」新建微调草稿或切换到其已有工程，确认前不会改动${projFighter.name_zh}。`
          : `你要求保留「${projFighter.name_zh}」不动，但当前打开的正是「${projFighter.name_zh}」（${state.pid}）工程。请先新建或切换到其他角色工程。`;
        res = {
          status: "conflict",
          conflict_kind: "fighter_project_mismatch",
          writable: false,
          fighter,
          project_fighter: projFighter,
          forbidden_fighter_slots: forbiddenFighterSlots,
          current_move: curMove,
          requested_move: reqM,
          resolved_move: null,
          forbidden_anim_ids: forbiddenIds,
          aspect,
          edit_spec: editSpec,
          question: q,
          candidates: reqM ? [reqM] : [],
        };
      }
    }
    // PRIORITY 1 (A1): Same-Move Self-Contradiction (goal edits move X AND preserve forbids move X!)
    if (!res) {
      const contra = goalMoves.find((m) => forbiddenIds.includes(m.anim_id));
      if (contra) {
        res = {
          status: "conflict",
          conflict_kind: "same_move_contradiction",
          writable: false,
          fighter,
          project_fighter: projFighter,
          forbidden_fighter_slots: forbiddenFighterSlots,
          current_move: contra,
          requested_move: null,
          resolved_move: null,
          forbidden_anim_ids: forbiddenIds,
          aspect,
          edit_spec: editSpec,
          question: `本轮想改的招式（${contra.name_zh} ${contra.input}）与「不要动」里的限制互相矛盾。请先明确到底改哪一招，确认前不会生成写入指令。`,
          candidates: CC_MOVE_SPECS.filter((m) => [128, 130, 134, 131].includes(m.anim_id) && !forbiddenIds.includes(m.anim_id)),
        };
      }
    }
    // PRIORITY 2 (A2): Aspect Self-Contradiction
    if (!res && editSpec.aspect_conflicts.length) {
      const ca = editSpec.aspect_conflicts[0];
      const caLbl = CC_ASPECT_LABELS[ca] || ca;
      const reqM = goalMoves.length === 1 ? goalMoves[0] : curMove;
      res = {
        status: "conflict",
        conflict_kind: "aspect_contradiction",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: reqM,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: `本轮要求修改「${caLbl}」，但保留项同时禁止改动「${caLbl}」。请先消除矛盾再生成写入任务。`,
        candidates: reqM ? [reqM] : [],
      };
    }
    // PRIORITY 2.5 (R5-06): Unparsed explicit numeric target OR start-value mismatch vs current project!
    if (!res && editSpec.needs_numeric_clarification) {
      const reqM = goalMoves.length === 1 ? goalMoves[0] : curMove;
      res = {
        status: "conflict",
        conflict_kind: "numeric_clarification_required",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: reqM,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: `本轮输入包含明确数值要求（「${goal}」），但未能解析出确切数字。请先写明具体数字（例如「从 16 改成 18」或「+2 点」），确认前不会放行任意改动。`,
        candidates: reqM ? [reqM] : [],
      };
    }
    if (!res && state.pid && !state.isExample && !(state.startValueMismatchConfirmed && state.startValueMismatchConfirmed === goal)) {
      const checkMove = goalMoves.length === 1 ? goalMoves[0] : curMove;
      const savedIntentForStart = state.reviewState?.active_intent || null;
      const useFrozenStart = Boolean(
        savedIntentForStart
        && !savedIntentForStart.unbound_manual_prompt
        && savedIntentForStart.project_id === state.pid
        && savedIntentForStart.baseline_snapshot_id
        && savedIntentForStart.baseline_summary
        && checkMove
        && Number(savedIntentForStart.target_anim_id) === Number(checkMove.anim_id)
        && String(savedIntentForStart.goal_text || "").trim() === goal
      );
      const moveStats = useFrozenStart
        ? savedIntentForStart.baseline_summary
        : (checkMove ? getCurrentMoveStats(checkMove.anim_id) : null);
      if (moveStats) {
        const mmAct = (editSpec.actions || []).find((a) => !(a.aspect === "damage" && editSpec.damage_target_mode === "runtime_hp_drop")
          && a.expected_start_value != null && moveStats[a.aspect] != null && Number(moveStats[a.aspect]) !== Number(a.expected_start_value));
        if (mmAct) {
          const actualV = Number(moveStats[mmAct.aspect]);
          const vanV = moveStats[`vanilla_${mmAct.aspect}`];
          const vanTag = vanV != null ? `（原版 ${vanV}）` : "";
          const aspLbl = CC_ASPECT_LABELS[mmAct.aspect] || mmAct.aspect;
          res = {
            status: "conflict",
            conflict_kind: "start_value_mismatch",
            writable: false,
            fighter,
            project_fighter: projFighter,
            forbidden_fighter_slots: forbiddenFighterSlots,
            current_move: curMove,
            requested_move: checkMove,
            resolved_move: null,
            forbidden_anim_ids: forbiddenIds,
            aspect,
            edit_spec: editSpec,
            start_value_mismatch: {
              aspect: mmAct.aspect,
              label: aspLbl,
              expected_start: Number(mmAct.expected_start_value),
              actual_current: actualV,
              target_value: mmAct.target_value,
              vanilla_value: vanV ?? null,
            },
            question: `起点数值不符：你输入了「从 ${mmAct.expected_start_value} 改成 ${mmAct.target_value}」，但当前版本 ${checkMove.name_zh} 的${aspLbl}实际为 ${actualV}${vanTag}。请确认是否以当前值 ${actualV} 为起点改到 ${mmAct.target_value}，或先核对版本。`,
            candidates: checkMove ? [checkMove] : [],
          };
        }
      }
    }
    // PRIORITY 3 (A2): Unsupported intent in pure vanilla_tuning route
    if (!res && editSpec.unsupported_in_route) {
      res = {
        status: "unsupported",
        conflict_kind: "unsupported_in_route",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: goalMoves.length === 1 ? goalMoves[0] : null,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect: "",
        edit_spec: editSpec,
        question: editSpec.unsupported_reason,
        candidates: [],
      };
    }
    if (!res && goalMoves.length === 1) {
      const gm = goalMoves[0];
      if (!fromModal && curAid !== null && curAid !== gm.anim_id && (state.targetLocked || state.pid || forbiddenIds.includes(curAid))) {
        res = {
          status: "conflict",
          conflict_kind: "move_selection_mismatch",
          writable: false,
          fighter,
          project_fighter: projFighter,
          forbidden_fighter_slots: forbiddenFighterSlots,
          current_move: curMove,
          requested_move: gm,
          resolved_move: gm,
          forbidden_anim_ids: forbiddenIds,
          aspect,
          edit_spec: editSpec,
          question: `当前选中的是 ${curMove ? `${curMove.name_zh}（${curMove.input}）` : `#${curAid}`}。这次改 ${gm.name_zh}（${gm.input}），并保留${curMove ? curMove.name_zh : "原动作"}吗？`,
          candidates: [gm, ...(curMove ? [curMove] : [])],
        };
      } else {
        res = {
          status: "resolved",
          conflict_kind: "",
          writable: true,
          fighter,
          project_fighter: projFighter,
          forbidden_fighter_slots: forbiddenFighterSlots,
          current_move: gm,
          requested_move: gm,
          resolved_move: gm,
          forbidden_anim_ids: forbiddenIds,
          aspect,
          edit_spec: editSpec,
          question: "",
          candidates: [gm],
        };
      }
    } else if (!res && goalMoves.length > 1) {
      res = {
        status: "ambiguous",
        conflict_kind: "",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: null,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: "这段描述提到了多个招式，请先点选这一轮要改的那一招：",
        candidates: goalMoves,
      };
    } else if (!res && curAid !== null && forbiddenIds.includes(curAid)) {
      res = {
        status: "conflict",
        conflict_kind: "move_forbidden",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: null,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: `你要求保留 ${curMove ? curMove.name_zh : `#${curAid}`}，请先点选这一轮要改的另一个动作：`,
        candidates: CC_MOVE_SPECS.filter((m) => [128, 130, 134, 131].includes(m.anim_id) && !forbiddenIds.includes(m.anim_id)),
      };
    } else if (!res && vagueAttack && !state.targetLocked) {
      res = {
        status: "ambiguous",
        conflict_kind: "",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: null,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: "你想改哪一招、哪一段手感？先点选动作和「起手 / 收招」再发给 Agent：",
        candidates: CC_MOVE_SPECS.filter((m) => [130, 128, 134, 131].includes(m.anim_id)),
      };
    } else if (!res && curMove && (state.targetLocked || (state.pid && !vagueAttack))) {
      res = {
        status: "resolved",
        conflict_kind: "",
        writable: true,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: curMove,
        requested_move: curMove,
        resolved_move: curMove,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: "",
        candidates: [curMove],
      };
    } else if (!res) {
      res = {
        status: "unselected",
        conflict_kind: "",
        writable: false,
        fighter,
        project_fighter: projFighter,
        forbidden_fighter_slots: forbiddenFighterSlots,
        current_move: null,
        requested_move: null,
        resolved_move: null,
        forbidden_anim_ids: forbiddenIds,
        aspect,
        edit_spec: editSpec,
        question: "请先选定角色与要调整的招式，或在上方写出你想改哪一招。",
        candidates: CC_MOVE_SPECS.filter((m) => [130, 128, 134, 131].includes(m.anim_id)),
      };
    }
    if (!overrideInputs) state.targetResolution = res;
    return res;
  }

  function showCoCreateError(msg, opts = {}) {
    const bar = $("ccErrorBanner");
    const txt = $("ccErrorText");
    if (!bar || !txt) return;
    txt.textContent = msg;
    bar.classList.remove("hidden");
    state.lastRetryAction = typeof opts.onRetry === "function" ? opts.onRetry : null;
    if ($("btnCcRetryAction")) $("btnCcRetryAction").classList.toggle("hidden", !state.lastRetryAction);
    const manBtn = $("btnCcManualOpen");
    if (manBtn) {
      if (opts.manualLabel && typeof opts.onManual === "function") {
        manBtn.textContent = opts.manualLabel;
        manBtn.onclick = opts.onManual;
        manBtn.classList.remove("hidden");
      } else {
        manBtn.classList.add("hidden");
      }
    }
  }

  function clearCoCreateError() {
    if ($("ccErrorBanner")) $("ccErrorBanner").classList.add("hidden");
    state.lastRetryAction = null;
  }

  function saveCurrentRouteDraft() {
    const r = state.ccRoute || "vanilla_tuning";
    const key = (r === "continue" && state.pid) ? `${r}:${state.pid}` : r;
    state.draftsByRoute[key] = {
      goal: $("ccGoalInput")?.value || "",
      preserve: $("ccPreserveInput")?.value || "",
      agent_mode: $("ccAgentMode")?.value || "local",
      targetFighterSlot: state.targetFighterSlot,
      targetMoveId: state.targetMoveId,
      targetAspect: state.targetAspect,
      targetLocked: state.targetLocked,
      targetConfirmed: state.targetConfirmed,
      hdSourceRef: state.hdSourceRef,
    };
  }

  function switchCoCreateRoute(nextRoute) {
    saveCurrentRouteDraft();
    state.ccRoute = nextRoute || "vanilla_tuning";
    state.taskReqSeq++; // Cancel any in-flight task response from previous route (C04)
    clearCoCreateError();
    if ($("ccReceiptBanner")) $("ccReceiptBanner").classList.add("hidden");
    const key = (state.ccRoute === "continue" && state.pid) ? `${state.ccRoute}:${state.pid}` : state.ccRoute;
    const saved = state.draftsByRoute[key];
    if (saved) {
      if ($("ccGoalInput")) $("ccGoalInput").value = saved.goal || "";
      if ($("ccPreserveInput")) $("ccPreserveInput").value = saved.preserve || "";
      if ($("ccAgentMode") && saved.agent_mode) $("ccAgentMode").value = saved.agent_mode;
      state.targetFighterSlot = saved.targetFighterSlot ?? null;
      state.targetMoveId = saved.targetMoveId || "";
      state.targetAspect = saved.targetAspect || "";
      state.targetLocked = Boolean(saved.targetLocked);
      state.targetConfirmed = Boolean(saved.targetConfirmed);
      state.hdSourceRef = saved.hdSourceRef || "";
    } else {
      // Fresh isolated draft for a different work route (C01/C02/C03) — NEVER leak old goal/preserve/target!
      if ($("ccGoalInput")) $("ccGoalInput").value = "";
      if ($("ccPreserveInput")) $("ccPreserveInput").value = "";
      if (["original", "hd_skin", "stage"].includes(state.ccRoute)) {
        state.targetMoveId = "";
        state.targetAspect = "";
        state.targetLocked = false;
        state.targetConfirmed = false;
      }
    }
    renderCoCreateHome();
    updateCreationStepper();
  }

  function openTargetStudioWithHandoff(targetStudio, draftObj) {
    const cleanDraft = {
      studio: targetStudio,
      route: targetStudio === "stage" ? "stage" : (targetStudio === "hd" ? "hd_skin" : "original"),
      project_mode: "new",
      goal: (draftObj?.goal || "").trim(),
      preserve: (draftObj?.preserve || "").trim(),
      agent_mode: draftObj?.agent_mode || $("ccAgentMode")?.value || "local",
      lang: window.__yyhGetLang?.() || "zh",
      source_reference: draftObj?.source_reference || null,
    };
    const isEmbedded = document.documentElement.classList.contains("yyh-embedded");
    if (isEmbedded) {
      const url = `yyh-studio://open/${targetStudio}?draft=${encodeURIComponent(JSON.stringify(cleanDraft))}`;
      window.open(url, "_blank");
      return true;
    }
    const svc = getHostServiceInfo(targetStudio);
    if (svc.running && svc.url) {
      window.open(`${svc.url}/?lang=${encodeURIComponent(cleanDraft.lang)}`, "_blank");
      return true;
    }
    return false;
  }

  async function quickCreateDraftForTarget(overrideFighter = null, overrideMove = null) {
    const tr = resolveCurrentTargetState();
    const fighter = overrideFighter || tr.fighter || CC_FIGHTER_CATALOG[0];
    const move = overrideMove || tr.resolved_move || tr.requested_move || CC_MOVE_SPECS[0];
    const baseId = `mod_${fighter.slug}_vanilla`;
    const existingIds = new Set((state.projects || []).map((p) => p.id));
    let pid = baseId;
    let idx = 2;
    while (existingIds.has(pid)) {
      pid = `${baseId}_${idx++}`;
    }
    try {
      const res = await apiPost("/api/v1/projects/from-vanilla", {
        id: pid,
        vanilla_slot: fighter.slot,
        name: `${fighter.name_zh}·微调草稿`,
        skill_mode: "vanilla",
      });
      const createdPid = res.project_id || res.id || pid;
      await refreshProjectList();
      await loadProject(createdPid, { silent: true });
      state.targetFighterSlot = fighter.slot;
      state.targetMoveId = String(move.anim_id);
      state.targetLocked = true;
      state.targetConfirmed = true;
      state.animId = String(move.anim_id);
      state.ccRoute = "vanilla_tuning";
      renderAnimList();
      selectAnim(String(move.anim_id));
      renderCoCreateHome();
      await persistConfirmedIntent();
      toast(`✨ 已为「${fighter.name_zh} · ${move.name_zh} (${move.input})」创建独立微调草稿：${createdPid}`);
      return createdPid;
    } catch (e) {
      toast("创建微调草稿失败: " + e.message, "err");
      return null;
    }
  }

  function renderCoCreateTargetSummary() {
    const el = $("ccTargetSummary");
    const lblEl = $("ccTargetLabel");
    const detEl = $("ccTargetDetailBadge");
    const moveRow = $("ccMovePickerRow");
    const crossRow = $("ccCrossTargetRow");
    const ambigBar = $("ccTargetAmbigBar");
    const confBar = $("ccTargetConflictBar");
    const quickBtn = $("btnCcQuickDraft");
    if (!el) return;

    const r = state.ccRoute || "vanilla_tuning";
    if (ambigBar) { ambigBar.classList.add("hidden"); ambigBar.innerHTML = ""; }
    if (confBar) { confBar.classList.add("hidden"); confBar.innerHTML = ""; }

    // Route: New Original Fighter (C01)
    if (r === "original") {
      if (lblEl) lblEl.textContent = "写入目标（原创角色）";
      el.textContent = "🆕 新建原创角色草稿（独立于已有原版改招工程）";
      if (detEl) detEl.textContent = "新建原创 · 不携带旧工程与反馈";
      if (moveRow) moveRow.classList.add("hidden");
      if (crossRow) {
        crossRow.classList.remove("hidden");
        crossRow.innerHTML = `<button type="button" id="btnCcCreateOrigDirect" class="btn btn-xxs btn-primary">🔥 创建原创角色工程</button><span class="muted-xs">不会覆盖当前已打开的其他工程</span>`;
        if ($("btnCcCreateOrigDirect")) $("btnCcCreateOrigDirect").onclick = () => openNewModal("original");
      }
      if ($("ccReviewCard")) $("ccReviewCard").classList.add("hidden");
      return;
    }

    // Route: HD Skin (C03) — strictly separate Read-Only Source Reference vs HD Pack Write Target!
    if (r === "hd_skin") {
      if (lblEl) lblEl.textContent = "换外观目标（参考来源 ≠ 写入目标）";
      const hdSvc = getHostServiceInfo("hd");
      const curFighterName = state.proj?.vanilla_name_zh || state.proj?.profile?.name || "";
      const refSlug = state.hdSourceRef || (state.proj?.vanilla_slot != null ? (CC_FIGHTER_CATALOG.find((f) => f.slot === state.proj.vanilla_slot)?.slug || "yusuke") : "");
      const refFighter = CC_FIGHTER_CATALOG.find((f) => f.slug === refSlug);
      const refLabel = refFighter ? `${refFighter.name_zh} (vanilla:${refFighter.slug}:0)` : (curFighterName ? `${curFighterName} (只读参考)` : "尚未选择参考角色");
      el.textContent = `参考来源：${refLabel} → 写入目标：新建高清包`;
      if (detEl) detEl.textContent = hdSvc.running ? `高清工坊 ${hdSvc.url}` : "高清工坊未启动（点击打开）";
      if (moveRow) moveRow.classList.add("hidden");
      if (crossRow) {
        crossRow.classList.remove("hidden");
        const opts = `<option value="">-- 选择只读参考角色 --</option>` + CC_FIGHTER_CATALOG.map((f) => `<option value="${f.slug}" ${f.slug === refSlug ? "selected" : ""}>${f.name_zh} (${f.name_en})</option>`).join("");
        crossRow.innerHTML = `
          <select id="ccHdRefSelect" class="select-xs" title="只读参考角色（绝不改写原角色）">${opts}</select>
          <button type="button" id="btnCcOpenHdTarget" class="btn btn-xxs btn-primary">🎨 打开高清工坊新建包</button>
        `;
        if ($("ccHdRefSelect")) {
          $("ccHdRefSelect").onchange = (ev) => {
            state.hdSourceRef = ev.target.value;
            renderCoCreateTargetSummary();
          };
        }
        if ($("btnCcOpenHdTarget")) {
          $("btnCcOpenHdTarget").onclick = () => {
            const ok = openTargetStudioWithHandoff("hd", {
              goal: $("ccGoalInput")?.value || "",
              preserve: $("ccPreserveInput")?.value || "",
              agent_mode: $("ccAgentMode")?.value || "local",
              source_reference: refFighter ? { slug: refFighter.slug, name: refFighter.name_zh, fighter_key: `vanilla:${refFighter.slug}:0` } : null,
            });
            if (!ok) {
              showCoCreateError("高清工坊服务尚未启动，已保留你的草稿。请从桌面侧栏打开「高清工坊」或手动启动后重试。", {
                onRetry: () => renderCoCreateTargetSummary(),
              });
            }
          };
        }
      }
      if ($("ccReviewCard")) $("ccReviewCard").classList.add("hidden");
      return;
    }

    // Route: Stage Studio (C02 / C04) — NEVER route to Character Studio port!
    if (r === "stage") {
      if (lblEl) lblEl.textContent = "写入目标（地图工坊 · 独立服务）";
      const stSvc = getHostServiceInfo("stage");
      el.textContent = "🏯 新建自定义地图（仅写入地图工坊，不碰角色工程）";
      if (detEl) detEl.textContent = stSvc.running ? `地图工坊 ${stSvc.url}` : "地图工坊未启动";
      if (moveRow) moveRow.classList.add("hidden");
      if (crossRow) {
        crossRow.classList.remove("hidden");
        crossRow.innerHTML = `<button type="button" id="btnCcOpenStageTarget" class="btn btn-xxs btn-primary">🏯 打开地图工坊新建地图</button><span class="muted-xs">${stSvc.running ? `已连接 ${stSvc.url}` : "未启动时可点击此处直达地图工坊"}</span>`;
        if ($("btnCcOpenStageTarget")) {
          $("btnCcOpenStageTarget").onclick = () => {
            const ok = openTargetStudioWithHandoff("stage", {
              goal: $("ccGoalInput")?.value || "",
              preserve: $("ccPreserveInput")?.value || "",
              agent_mode: $("ccAgentMode")?.value || "local",
            });
            if (!ok) {
              showCoCreateError("地图工坊服务当前不可用，已保留你的地图草稿（绝不转发给角色工坊）。请打开地图工坊或重试。", {
                onRetry: () => renderCoCreateTargetSummary(),
              });
            }
          };
        }
      }
      if ($("ccReviewCard")) $("ccReviewCard").classList.add("hidden");
      return;
    }

    // Route: vanilla_tuning / continue — Interactive Fighter + Move Target Card (E01-E04)
    if ($("ccReviewCard")) $("ccReviewCard").classList.remove("hidden");
    if (lblEl) lblEl.textContent = "当前目标（可点选确认）";
    if (moveRow) moveRow.classList.remove("hidden");
    if (crossRow) crossRow.classList.add("hidden");

    const tr = resolveCurrentTargetState();
    const fSel = $("ccTargetFighter");
    const mSel = $("ccTargetMove");
    const aSel = $("ccTargetAspect");
    if (fSel && tr.fighter && fSel.value !== String(tr.fighter.slot)) {
      fSel.value = String(tr.fighter.slot);
    }
    if (mSel) {
      const displayMove = tr.status === "resolved" ? tr.resolved_move : (tr.status === "conflict" ? tr.current_move : null);
      mSel.value = displayMove ? String(displayMove.anim_id) : "";
    }
    if (aSel) {
      aSel.value = tr.aspect || "";
    }

    const fName = tr.fighter ? tr.fighter.name_zh : (state.proj?.profile?.name || "未选角色");
    const mObj = tr.status === "resolved" ? tr.resolved_move : (tr.requested_move || tr.current_move);
    const mLabel = mObj ? `${mObj.name_zh}（${mObj.input}）` : "尚未选定动作";
    const es = tr.edit_spec || {};
    const actionsList = Array.isArray(es.actions) ? es.actions : [];
    const curMoveStats = (mObj && state.pid && !state.isExample) ? getCurrentMoveStats(mObj.anim_id) : null;
    const savedActIntent = state.reviewState?.active_intent || null;
    const goalNowTrim = ($("ccGoalInput")?.value || "").trim();
    const preserveNowTrim = ($("ccPreserveInput")?.value || "").trim();
    const validSavedForMove = Boolean(
      savedActIntent
      && !savedActIntent.unbound_manual_prompt
      && savedActIntent.confirmed_by_player !== false
      && savedActIntent.project_id === state.pid
      && savedActIntent.baseline_summary
      && mObj
      && Number(savedActIntent.target_anim_id) === Number(mObj.anim_id)
    );
    const frozenBaseStats = (
      validSavedForMove
      && (
        goalNowTrim === ""
        || (String(savedActIntent.goal_text || "").trim() === goalNowTrim
            && String(savedActIntent.preserve_text || "").trim() === preserveNowTrim)
      )
    ) ? savedActIntent.baseline_summary : null;
    const displayActions = actionsList.length
      ? actionsList
      : ((goalNowTrim === "" && validSavedForMove && Array.isArray(savedActIntent.actions)) ? savedActIntent.actions : []);
    const displayTotalInv = Boolean(
      es.constraints?.total_frames_unchanged
      || (goalNowTrim === "" && validSavedForMove && savedActIntent.constraints?.total_frames_unchanged)
    );
    let aspLabel = "";
    const displayMode = goalNowTrim === "" && validSavedForMove ? savedActIntent.damage_target_mode : es.damage_target_mode;
    if (displayActions.length > 1) {
      const parts = displayActions.map((a) => ccFormatActionShort(a, curMoveStats, frozenBaseStats, displayMode)).join(" + ");
      const invPart = displayTotalInv ? " · 约束：总帧数不变" : "";
      aspLabel = ` · ${parts}${invPart}`;
    } else if (displayActions.length === 1) {
      aspLabel = ` · ${ccFormatActionShort(displayActions[0], curMoveStats, frozenBaseStats, displayMode)}`;
    } else if (tr.aspect && CC_ASPECT_LABELS[tr.aspect]) {
      aspLabel = ` · ${CC_ASPECT_LABELS[tr.aspect]}`;
    }

    const dmgRow = $("ccDamageModeRow");
    const dmgSel = $("ccDamageModeSelect");
    const targetsDamage = Array.isArray(es.target_aspects) && es.target_aspects.includes("damage");
    if (dmgRow) dmgRow.classList.toggle("hidden", !targetsDamage);
    if (dmgSel && targetsDamage) {
      const effDmgMode = es.damage_target_mode || state.damageTargetMode || "config_damage";
      if (dmgSel.value !== effDmgMode) dmgSel.value = effDmgMode;
    }

    if (tr.status === "resolved" && mObj) {
      el.textContent = `${fName} · ${mLabel}${aspLabel}`;
      const projTag = state.pid && !state.isExample ? `${state.proj?.profile?.name || state.pid} · ${state.revision || "r0"}` : "尚未建立个人草稿";
      if (detEl) detEl.textContent = `#${mObj.anim_id} · ${projTag}`;
    } else if (tr.status === "conflict") {
      if (tr.conflict_kind === "fighter_project_mismatch") {
        el.textContent = `⚠️ 角色与当前工程不符（已开：${tr.project_fighter?.name_zh || state.pid} · 想改：${fName}）`;
      } else if (tr.conflict_kind === "same_move_contradiction") {
        el.textContent = `⚠️ 想改的动作与保留项互相矛盾（${mLabel}）`;
      } else if (tr.conflict_kind === "aspect_contradiction") {
        el.textContent = `⚠️ 想改的属性与保留项互相矛盾`;
      } else if (tr.conflict_kind === "start_value_mismatch") {
        const mm = tr.start_value_mismatch || {};
        el.textContent = `⚠️ 起点数值不符（输入从 ${mm.expected_start ?? "?"} 改到 ${mm.target_value ?? "?"}，当前实际为 ${mm.actual_current ?? "?"}）`;
      } else if (tr.conflict_kind === "numeric_clarification_required") {
        el.textContent = `⚠️ 数值目标未解析，请澄清具体数字`;
      } else {
        el.textContent = `⚠️ 目标与愿望存在冲突（当前：${tr.current_move ? `${tr.current_move.name_zh}（${tr.current_move.input}）` : mLabel}）`;
      }
      if (detEl) detEl.textContent = state.pid ? `禁止写入 ${state.pid}` : "";
    } else if (tr.status === "unsupported") {
      el.textContent = `⚠️ 当前路线不适合此需求`;
      if (detEl) detEl.textContent = "建议切换路线";
    } else if (tr.status === "ambiguous") {
      el.textContent = `${fName} · 请先点选具体动作与要改的属性`;
      if (detEl) detEl.textContent = "待确认动作";
    } else {
      el.textContent = state.pid ? `${state.proj?.profile?.name || state.pid}${state.isExample ? " [示例]" : ""} · 请选动作` : "尚未建立个人草稿 · 请选角色和动作";
      if (detEl) detEl.textContent = state.pid ? `${state.revision || ""}` : "空工程起点";
    }

    // Show 1-click "用这个动作建草稿" whenever user has no personal matching vanilla_mod yet (E01)
    const needsDraft = (!state.pid || state.isExample) && tr.status === "resolved" && Boolean(tr.fighter && tr.resolved_move);
    if (quickBtn) quickBtn.classList.toggle("hidden", !needsDraft);

    // Ambiguity Disambiguation Strip (E04)
    if (tr.status === "ambiguous" && ambigBar) {
      ambigBar.classList.remove("hidden");
      const candBtns = (tr.candidates || []).map((c) =>
        `<button type="button" class="btn btn-xxs btn-secondary" data-pick-move="${c.anim_id}">${c.name_zh} (${c.input})</button>`
      ).join("");
      const aspBtns = `
        <button type="button" class="btn btn-xxs ${tr.aspect === "startup" ? "btn-primary" : "btn-ghost"}" data-pick-aspect="startup">出招慢（缩短前摇）</button>
        <button type="button" class="btn btn-xxs ${tr.aspect === "recovery" ? "btn-primary" : "btn-ghost"}" data-pick-aspect="recovery">打完收不回来（缩短收招）</button>
        <button type="button" class="btn btn-xxs ${tr.aspect === "damage" ? "btn-primary" : "btn-ghost"}" data-pick-aspect="damage">调整伤害数值</button>
      `;
      ambigBar.innerHTML = `
        <div>🤔 ${tr.question}</div>
        <div class="cc-inline-alert-btns">${candBtns}</div>
        <div class="cc-inline-alert-btns">${aspBtns}</div>
      `;
      ambigBar.querySelectorAll("[data-pick-move]").forEach((btn) => {
        btn.onclick = () => {
          state.targetMoveId = btn.dataset.pickMove;
          state.targetLocked = true;
          state.targetConfirmed = true;
          if (state.pid && state.proj?.animations?.[state.targetMoveId]) {
            selectAnim(state.targetMoveId);
          } else {
            state.animId = state.targetMoveId;
          }
          renderCoCreateTargetSummary();
          updateCreationStepper();
        };
      });
      ambigBar.querySelectorAll("[data-pick-aspect]").forEach((btn) => {
        btn.onclick = () => {
          state.targetAspect = btn.dataset.pickAspect;
          state.aspectUserPicked = true;
          renderCoCreateTargetSummary();
        };
      });
    }

    // Unsupported intent guidance strip (A2)
    if (tr.status === "unsupported" && ambigBar) {
      ambigBar.classList.remove("hidden");
      const sugg = tr.edit_spec?.suggested_route || "";
      const suggBtn = sugg === "hd_skin"
        ? `<button type="button" id="btnCcSwitchSuggested" class="btn btn-xxs btn-primary">🎨 切到【换外观（高清工坊）】</button>`
        : (sugg === "vanilla_skill_mod"
          ? `<button type="button" id="btnCcSwitchSuggested" class="btn btn-xxs btn-primary">✨ 切到【做新角色 / 改原版技能】</button>`
          : "");
      ambigBar.innerHTML = `
        <div>⚠️ ${tr.question}</div>
        <div class="cc-inline-alert-btns">
          ${suggBtn}
          <button type="button" id="btnCcBackEditUnsup" class="btn btn-xxs btn-ghost">返回修改愿望</button>
        </div>
      `;
      if ($("btnCcSwitchSuggested")) {
        $("btnCcSwitchSuggested").onclick = () => {
          if (sugg === "hd_skin") switchCoCreateRoute("hd_skin");
          else openNewModal("vanilla");
        };
      }
      if ($("btnCcBackEditUnsup")) $("btnCcBackEditUnsup").onclick = () => $("ccGoalInput")?.focus();
    }

    // Conflict Confirmation Strip (E03 & A1)
    if (tr.status === "conflict" && confBar) {
      confBar.classList.remove("hidden");
      const reqM = tr.requested_move;
      const curM = tr.current_move;
      let actionBtns = "";
      if (tr.conflict_kind === "fighter_project_mismatch") {
        const tf = tr.fighter;
        const existingMatch = tf
          ? (state.projects || []).find((p) => p.project_kind === "vanilla_mod" && Number(p.vanilla_slot) === Number(tf.slot) && p.id !== state.pid)
          : null;
        if (existingMatch) {
          actionBtns += `<button type="button" id="btnCcSwitchFighterProj" class="btn btn-xxs btn-primary">🔄 切到「${existingMatch.name || existingMatch.id}」</button>`;
        }
        if (tf && (!tr.project_fighter || tf.slot !== tr.project_fighter.slot)) {
          actionBtns += `<button type="button" id="btnCcCreateFighterDraft" class="btn btn-xxs btn-primary">✨ 为「${tf.name_zh}」新建微调草稿</button>`;
        }
      } else if (tr.conflict_kind === "start_value_mismatch") {
        const mm = tr.start_value_mismatch || {};
        actionBtns = `<button type="button" id="btnCcConfirmStartMismatch" class="btn btn-xxs btn-primary">✅ 确认按当前起点 ${mm.actual_current ?? "?"} → 目标 ${mm.target_value ?? "?"}</button>`;
      } else if (tr.conflict_kind === "numeric_clarification_required") {
        actionBtns = "";
      } else if (tr.conflict_kind === "same_move_contradiction" || tr.conflict_kind === "aspect_contradiction") {
        actionBtns = (tr.candidates || []).map((c) =>
          `<button type="button" class="btn btn-xxs btn-secondary" data-conflict-pick="${c.anim_id}">改选 ${c.name_zh} (${c.input})</button>`
        ).join("");
      } else if (reqM) {
        actionBtns = `<button type="button" id="btnCcConfirmConflict" class="btn btn-xxs btn-primary">✅ 切到 ${reqM.name_zh}（${reqM.input}）并保留${curM ? curM.name_zh : "原动作"}</button>`;
      } else {
        actionBtns = (tr.candidates || []).map((c) =>
          `<button type="button" class="btn btn-xxs btn-primary" data-conflict-pick="${c.anim_id}">改选 ${c.name_zh} (${c.input})</button>`
        ).join("");
      }
      confBar.innerHTML = `
        <div>⚠️ ${tr.question}</div>
        <div class="cc-inline-alert-btns">
          ${actionBtns}
          <button type="button" id="btnCcBackEditText" class="btn btn-xxs btn-ghost">返回改文字</button>
        </div>
      `;
      if ($("btnCcSwitchFighterProj") && tr.fighter) {
        $("btnCcSwitchFighterProj").onclick = async () => {
          const match = (state.projects || []).find((p) => p.project_kind === "vanilla_mod" && Number(p.vanilla_slot) === Number(tr.fighter.slot) && p.id !== state.pid);
          if (match) {
            await loadProject(match.id, { silent: true });
            state.targetFighterSlot = tr.fighter.slot;
            if (reqM) {
              state.targetMoveId = String(reqM.anim_id);
              state.targetLocked = true;
              state.targetConfirmed = true;
              if (state.proj?.animations?.[String(reqM.anim_id)]) selectAnim(String(reqM.anim_id));
            }
            renderCoCreateHome();
            toast(`🔄 已切换到「${match.name || match.id}」工程`);
          }
        };
      }
      if ($("btnCcCreateFighterDraft") && tr.fighter) {
        $("btnCcCreateFighterDraft").onclick = async () => {
          await quickCreateDraftForTarget(tr.fighter, reqM || CC_MOVE_SPECS[0]);
        };
      }
      if ($("btnCcConfirmConflict") && reqM) {
        $("btnCcConfirmConflict").onclick = () => {
          state.targetMoveId = String(reqM.anim_id);
          state.targetLocked = true;
          state.targetConfirmed = true;
          if (state.pid && state.proj?.animations?.[String(reqM.anim_id)]) {
            selectAnim(String(reqM.anim_id));
          } else {
            state.animId = String(reqM.anim_id);
          }
          renderCoCreateTargetSummary();
          if ($("modalAgentPrompt") && !$("modalAgentPrompt").classList.contains("hidden")) {
            window.__yyhRefreshPromptModal?.();
          }
          toast(`✅ 已将目标切换到 ${reqM.name_zh}（${reqM.input}），保留${curM ? curM.name_zh : "原动作"}不动`);
        };
      }
      confBar.querySelectorAll("[data-conflict-pick]").forEach((b) => {
        b.onclick = () => {
          const aid = b.dataset.conflictPick;
          state.targetMoveId = aid;
          state.targetLocked = true;
          state.targetConfirmed = true;
          if (state.pid && state.proj?.animations?.[aid]) selectAnim(aid);
          else state.animId = aid;
          renderCoCreateTargetSummary();
        };
      });
      if ($("btnCcConfirmStartMismatch")) {
        $("btnCcConfirmStartMismatch").onclick = () => {
          state.startValueMismatchConfirmed = ($("ccGoalInput")?.value || "").trim();
          renderCoCreateTargetSummary();
          toast("✅ 已确认按当前版本起点继续，可复制任务或运行验收");
        };
      }
      if ($("btnCcBackEditText")) {
        $("btnCcBackEditText").onclick = () => $("ccGoalInput")?.focus();
      }
    }
  }

  function stopVisualComparePlayback() {
    const vc = state.visualCompare;
    if (vc && vc.timer) {
      clearInterval(vc.timer);
      vc.timer = null;
    }
    if (vc) vc.playing = false;
  }

  async function loadVisualCompare(mode = "vanilla") {
    const box = $("ccVisualCompareBox");
    if (!box) return;
    if (!state.pid || !state.animId || state.ccRoute === "stage" || state.ccRoute === "hd_skin" || state.ccRoute === "original") {
      stopVisualComparePlayback();
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }
    const reqPid = state.pid;
    const reqAid = state.animId;
    state.visualCompare.mode = mode;
    state.visualCompare.loading = true;
    try {
      const data = await apiGet(`/api/v1/projects/${encodeURIComponent(reqPid)}/animations/${encodeURIComponent(reqAid)}/compare-visual?mode=${encodeURIComponent(mode)}&scale=2`);
      if (state.pid !== reqPid || state.animId !== reqAid) return;
      stopVisualComparePlayback();
      state.visualCompare.data = data;
      state.visualCompare.tick = 0;
      state.visualCompare.loading = false;
      renderVisualComparePlayer();
    } catch (err) {
      state.visualCompare.loading = false;
      box.classList.add("hidden");
    }
  }

  function renderVisualComparePlayer() {
    const box = $("ccVisualCompareBox");
    const vc = state.visualCompare;
    const d = vc?.data;
    if (!box || !d || !d.right_available) {
      if (box) box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    const maxTicks = Math.max(d.left_total_ticks || 0, d.right_total_ticks || 0, 1);
    const tick = Math.max(0, Math.min(maxTicks - 1, vc.tick || 0));
    vc.tick = tick;
    const lf = d.left_available && d.left_frames?.length ? d.left_frames[Math.min(tick, d.left_frames.length - 1)] : null;
    const rf = d.right_frames?.length ? d.right_frames[Math.min(tick, d.right_frames.length - 1)] : null;
    const lDone = d.left_available && tick >= (d.left_recovery_end_tick || 0) - 1;
    const rDone = tick >= (d.right_recovery_end_tick || 0) - 1;
    const srcBadge = d.is_runtime_footage
      ? `<span class="vc-badge runtime">🎥 ${d.source_label || "实机逐帧"}</span>`
      : `<span class="vc-badge preview">🖼️ ${d.source_label || "编辑器逐帧预览（非实机录像）"}</span>`;

    box.innerHTML = `
      <div class="vc-header">
        <div class="vc-modes">
          <button type="button" class="btn btn-xxs ${vc.mode === "vanilla" ? "btn-primary" : "btn-ghost"}" id="btnVcModeVanilla">原版 vs 当前</button>
          <button type="button" class="btn btn-xxs ${vc.mode === "prev_snapshot" ? "btn-primary" : "btn-ghost"}" id="btnVcModePrev">上版 vs 当前</button>
        </div>
        ${srcBadge}
      </div>
      ${d.notice ? `<div class="muted-xs" style="margin-bottom:6px;">ℹ️ ${d.notice}</div>` : ""}
      <div class="vc-stage-grid">
        <div class="vc-pane" data-vc-side="left">
          <div class="vc-pane-title">${d.left_label || "无对照"} <span class="mono muted-xs">${d.left_revision || ""}</span></div>
          ${lf
            ? `<img class="vc-img" src="data:image/png;base64,${lf.img_b64}" alt="left compare frame" />`
            : `<div class="vc-missing">尚无对应历史/实机对照素材（已留空，不复制当前版冒充）</div>`}
          <div class="vc-pane-foot">${d.left_available ? `总 ${d.left_total_ticks}f · ${lDone ? "✅ 收招已结束（可行动）" : `第 ${Math.min(tick + 1, d.left_total_ticks)}/${d.left_total_ticks}f (${lf?.phase || ""})`}` : "左侧不可用"}</div>
        </div>
        <div class="vc-pane" data-vc-side="right">
          <div class="vc-pane-title">${d.right_label || "当前版"} <span class="mono muted-xs">${d.right_revision || ""}</span></div>
          ${rf
            ? `<img class="vc-img" src="data:image/png;base64,${rf.img_b64}" alt="right compare frame" />`
            : `<div class="vc-missing">暂无画面</div>`}
          <div class="vc-pane-foot">总 ${d.right_total_ticks}f · ${rDone ? "✅ 收招已结束（可行动）" : `第 ${Math.min(tick + 1, d.right_total_ticks)}/${d.right_total_ticks}f (${rf?.phase || ""})`}</div>
        </div>
      </div>
      <div class="vc-controls">
        <button type="button" class="btn btn-xxs btn-primary" id="btnVcPlay">${vc.playing ? "⏸ 暂停对比" : "▶ 播放对比"}</button>
        <button type="button" class="btn btn-xxs btn-ghost" id="btnVcPrev">◀ 上一帧</button>
        <button type="button" class="btn btn-xxs btn-ghost" id="btnVcNext">下一帧 ▶</button>
        <button type="button" class="btn btn-xxs btn-ghost" id="btnVcJumpRec">⏭ 跳到收招结束</button>
        <span class="mono muted-xs" id="vcTickLabel">Tick ${tick + 1} / ${maxTicks}</span>
      </div>
    `;
    if ($("btnVcModeVanilla")) $("btnVcModeVanilla").onclick = () => loadVisualCompare("vanilla");
    if ($("btnVcModePrev")) $("btnVcModePrev").onclick = () => loadVisualCompare("prev_snapshot");
    if ($("btnVcPrev")) $("btnVcPrev").onclick = () => {
      stopVisualComparePlayback();
      vc.tick = Math.max(0, vc.tick - 1);
      renderVisualComparePlayer();
    };
    if ($("btnVcNext")) $("btnVcNext").onclick = () => {
      stopVisualComparePlayback();
      vc.tick = Math.min(maxTicks - 1, vc.tick + 1);
      renderVisualComparePlayer();
    };
    if ($("btnVcJumpRec")) $("btnVcJumpRec").onclick = () => {
      stopVisualComparePlayback();
      const targetEnd = Math.max(0, Math.min(d.left_available ? (d.left_recovery_end_tick || maxTicks) : maxTicks, d.right_recovery_end_tick || maxTicks) - 1);
      vc.tick = targetEnd;
      renderVisualComparePlayer();
    };
    if ($("btnVcPlay")) $("btnVcPlay").onclick = () => {
      if (vc.playing) {
        stopVisualComparePlayback();
        renderVisualComparePlayer();
      } else {
        vc.playing = true;
        if (vc.tick >= maxTicks - 1) vc.tick = 0;
        renderVisualComparePlayer();
        vc.timer = setInterval(() => {
          vc.tick = (vc.tick + 1) % maxTicks;
          renderVisualComparePlayer();
        }, 120);
      }
    };
  }

  function renderCoCreateCompareBrief() {
    const el = $("ccCompareBrief");
    if (!el) return;
    const cmp = state.animComparison;
    if (!cmp || !cmp.baseline) {
      el.textContent = "尚无前后对比记录。修改招式或载入新一轮改动后，这里会显示本轮目标属性、配置差异与实机核对结果。";
      return;
    }
    const cur = cmp.current || {};
    const base = cmp.baseline || {};
    const dt = cmp.delta_total ?? cmp.delta?.total_frames ?? 0;
    const dr = cmp.delta_recovery ?? cmp.delta?.recovery ?? 0;
    const ds = cmp.delta?.startup ?? ((cur.startup ?? 0) - (base.startup ?? 0));
    const baseSt = base.startup ?? "-";
    const curSt = cur.startup ?? "-";
    const baseRec = base.recovery ?? base.recovery_frames ?? "-";
    const curRec = cur.recovery ?? cur.recovery_frames ?? "-";
    const baseDmg = base.max_damage ?? 0;
    const curDmg = cur.max_damage ?? 0;
    const dDmg = cmp.delta?.max_damage ?? (curDmg - baseDmg);
    const actF = cur.earliest_actionable_frame ?? "-";
    const signF = (n) => (n > 0 ? `+${n}f` : `${n}f`);
    const signN = (n) => (n > 0 ? `+${n}` : `${n}`);

    const tr = resolveCurrentTargetState();
    const activeIntent = state.reviewState?.active_intent || null;
    const activeAsps = (tr?.edit_spec?.target_aspects?.length)
      ? tr.edit_spec.target_aspects
      : (Array.isArray(activeIntent?.target_aspects) ? activeIntent.target_aspects : []);
    const protAsps = (tr?.edit_spec?.protected_aspects?.length)
      ? tr.edit_spec.protected_aspects
      : (Array.isArray(activeIntent?.protected_aspects) ? activeIntent.protected_aspects : []);
    const totalInv = Boolean(tr?.edit_spec?.constraints?.total_frames_unchanged || activeIntent?.constraints?.total_frames_unchanged);

    const rb = cmp.round_baseline || null;
    const rbDelta = cmp.delta_vs_round_baseline || null;
    const hasDistinctRoundBase = Boolean(rb && rbDelta && (
      Number(rb.max_damage ?? 0) !== Number(base.max_damage ?? 0)
      || Number(rb.recovery ?? 0) !== Number(base.recovery ?? 0)
      || Number(rb.startup ?? 0) !== Number(base.startup ?? 0)
    ));

    const prevD = cmp.delta_vs_prev_snapshot;
    const prevRec = cmp.prev_snapshot?.recovery ?? cmp.prev_snapshot?.recovery_frames;
    const prevPart = (prevD && prevRec != null)
      ? ` · 相对上版 (${prevRec}f) <strong>${signF(prevD.recovery ?? 0)}</strong>`
      : "";

    const primarySegments = [];
    if (activeAsps.includes("damage") || (!activeAsps.length && dDmg !== 0 && dt === 0 && dr === 0 && ds === 0)) {
      if (hasDistinctRoundBase) {
        const rbDmg = rb.max_damage ?? baseDmg;
        const dRoundDmg = rbDelta.max_damage ?? (curDmg - rbDmg);
        primarySegments.push(`💥 配置伤害：本轮起点 ${rbDmg} → <strong>${curDmg} (${signN(dRoundDmg)})</strong> · 累计原版 ${baseDmg}→${curDmg} (${signN(dDmg)})`);
      } else {
        primarySegments.push(`💥 配置伤害 ${baseDmg} → <strong>${curDmg} (${signN(dDmg)})</strong>`);
      }
    }
    if (activeAsps.includes("startup") || (!activeAsps.length && ds !== 0)) {
      primarySegments.push(`⚡ 起手 ${baseSt}f → <strong>${curSt}f (${signF(ds)})</strong>`);
    }
    if (activeAsps.includes("recovery") || (!activeAsps.length && (dr !== 0 || primarySegments.length === 0))) {
      primarySegments.push(`⏱ 收招 ${baseRec}f → <strong>${curRec}f (${signF(dr)}</strong>${prevPart}）`);
    }

    // Protected-item confirmation badges
    const protBadges = [];
    if (protAsps.includes("frames") && !activeAsps.some((a) => ["startup", "active", "recovery"].includes(a))) {
      const fCheckDelta = hasDistinctRoundBase ? (rbDelta.total_frames ?? 0) : dt;
      const sCheckDelta = hasDistinctRoundBase ? (rbDelta.startup ?? 0) : ds;
      const rCheckDelta = hasDistinctRoundBase ? (rbDelta.recovery ?? 0) : dr;
      protBadges.push(fCheckDelta === 0 && sCheckDelta === 0 && rCheckDelta === 0
        ? `帧数 ${cur.total_frames}f (保护项未变 ✓)`
        : `⚠️ 帧数变动 ${base.total_frames}f→${cur.total_frames}f`);
    } else {
      if (protAsps.includes("recovery") && !activeAsps.includes("recovery")) {
        protBadges.push(dr === 0 ? `收招 ${curRec}f (保护项未变 ✓)` : `⚠️ 收招变动 ${baseRec}f→${curRec}f`);
      }
      if (protAsps.includes("startup") && !activeAsps.includes("startup")) {
        protBadges.push(ds === 0 ? `起手 ${curSt}f (保护项未变 ✓)` : `⚠️ 起手变动 ${baseSt}f→${curSt}f`);
      }
      if (protAsps.includes("active") && !activeAsps.includes("active")) {
        const dAct = cmp.delta?.active ?? ((cur.active ?? 0) - (base.active ?? 0));
        protBadges.push(dAct === 0 ? `有效帧 ${cur.active ?? "-"}f (保护项未变 ✓)` : `⚠️ 有效帧变动 ${base.active ?? "-"}f→${cur.active ?? "-"}f`);
      }
    }
    if (totalInv) {
      protBadges.push(dt === 0 ? `总帧 ${cur.total_frames}f (总时长不变 ✓)` : `⚠️ 总帧变动 ${base.total_frames}f→${cur.total_frames}f`);
    } else if (!protAsps.includes("frames")) {
      protBadges.push(`总帧 ${base.total_frames}f→<strong>${cur.total_frames}f (${signF(dt)})</strong> · 静态约第 ${actF}f 可操作`);
    }

    // Separate Config vs Runtime vs Stale vs New-Intent Pending vs Whiff-only vs Round-Blocked evidence (B06 + R5-12 + R6-05!)
    let runtimePart = "实机核对：尚未运行当前版本验收（以上为配置数据）";
    const acc = state.lastAcceptance;
    const accSameProject = Boolean(acc && (!acc.project_id || !state.pid || acc.project_id === state.pid));
    const curActiveIntent = (state.reviewState?.active_intent && (!state.reviewState.active_intent.project_id || state.reviewState.active_intent.project_id === state.pid))
      ? state.reviewState.active_intent
      : null;
    const accIntentId = String(acc?.intent_id || acc?.acceptance_intent?.intent_id || "").trim();
    const curIntentId = String(curActiveIntent?.intent_id || "").trim();
    const accSnapId = String(acc?.baseline_info?.snapshot_id || acc?.acceptance_intent?.baseline_snapshot_id || "").trim();
    const curSnapId = String(curActiveIntent?.baseline_snapshot_id || "").trim();
    const hasNewUnverifiedIntent = Boolean(
      curActiveIntent
      && !curActiveIntent.unbound_manual_prompt
      && curActiveIntent.confirmed_by_player !== false
      && curIntentId
      && (
        !acc
        || !accSameProject
        || acc.transport_error
        || !accIntentId
        || accIntentId !== curIntentId
        || (acc.acceptance_intent?.damage_target_mode && curActiveIntent.damage_target_mode
            && acc.acceptance_intent.damage_target_mode !== curActiveIntent.damage_target_mode)
        || (curSnapId && accSnapId && accSnapId !== curSnapId)
      )
    );

    if (curActiveIntent?.unbound_manual_prompt) {
      runtimePart = "实机核对：⚠️ 当前为手工改写自由文本任务（未绑定自动验收目标）";
    } else if (acc && !acc.transport_error && accSameProject) {
      const revMismatch = Boolean(acc.revision && state.revision && acc.revision !== state.revision);
      const mvs = Array.isArray(acc.moves) ? acc.moves : [];
      const cmpAidNum = Number(cmp.anim_id);
      const matchAnim = (m) => {
        const idVal = m.anim_id ?? m.expected_anim;
        return idVal != null && Number(idVal) === cmpAidNum;
      };
      const isHitCase = (m) => (
        m.kind === "move_hit_damage"
        || (m.case_id && String(m.case_id).includes("_hit"))
        || (m.scenario && String(m.scenario).includes("_hit"))
        || (m.hit_confirmed !== undefined)
      );
      const isWhiffCase = (m) => (
        m.kind === "move_whiff_timing"
        || (m.case_id && String(m.case_id).includes("_whiff"))
        || (m.scenario && String(m.scenario).includes("_whiff"))
      );
      const hitMv = mvs.find((m) => matchAnim(m) && isHitCase(m));
      const whiffMv = mvs.find((m) => matchAnim(m) && isWhiffCase(m));
      const backendLbl = acc.runtime?.backend || "native_libretro";

      if (acc.stale || revMismatch) {
        runtimePart = `实机核对：⚠️ 已过期（旧证据来自 ${acc.revision || "历史版本"}，当前版本 ${state.revision || "-"} 需重新验收）`;
      } else if (hasNewUnverifiedIntent) {
        const prevRef = hitMv
          ? `（上一轮参考：扣血 ${hitMv.baseline_damage ?? "-"}→${hitMv.p2_damage ?? "-"}，不代表本轮通过）`
          : "";
        runtimePart = `实机核对：⏳ 本轮待执行（已确认新目标，尚未运行当前目标验收）${prevRef}`;
      } else if (acc.runtime?.status === "not_run") {
        runtimePart = `实机核对：未运行（${acc.runtime?.reason || "待实机证实"}）`;
      } else {
        const roundUnauth = Array.isArray(acc.unauthorized_changed_anims) ? acc.unauthorized_changed_anims : [];
        const roundFieldViols = Array.isArray(acc.field_violations) ? acc.field_violations : [];
        const roundHasBlocker = acc.ok === false || roundUnauth.length > 0 || roundFieldViols.length > 0;

        if (hitMv) {
          const st = hitMv.status || (hitMv.passed ? "pass" : "fail");
          const alignTag = hitMv.timing_aligned_control
            ? ` · 时序对齐复核(${(hitMv.timing_aligned_control.hit_timing_aligned ?? hitMv.timing_aligned_control.aligned) ? "已对齐" : "未对齐"}: ${hitMv.timing_aligned_control.aligned_baseline_damage ?? hitMv.timing_aligned_control.baseline_damage ?? "-"}→${hitMv.timing_aligned_control.aligned_candidate_damage ?? hitMv.timing_aligned_control.candidate_damage ?? "-"})`
            : "";
          const hpPart = `扣血 ${hitMv.baseline_damage ?? "-"}→${hitMv.p2_damage ?? "-"}`;
          if (st === "pass" && !roundHasBlocker) {
            runtimePart = `实机(${backendLbl}): ✅ 已证实 · ${hpPart}${alignTag}`;
          } else if (st === "pass" && roundHasBlocker) {
            const blockerWhy = roundFieldViols.length
              ? (roundFieldViols[0].minimal_fix || roundFieldViols[0].message)
              : (roundUnauth.length
                ? `未授权改动 ${roundUnauth.map((u) => `#${typeof u === "object" ? u.anim_id : u}`).join("、")}`
                : (acc.runtime?.reason || "整轮存在未通过项"));
            runtimePart = `实机(${backendLbl}): ❌ 未通过（本招命中${hpPart}，但整轮存在阻断：${blockerWhy}）`;
          } else {
            const stLbl = st === "inconclusive" ? "⚠️ 未证实" : "❌ 未通过";
            const why = hitMv.player_summary || hitMv.reason || "";
            runtimePart = `实机(${backendLbl}): ${stLbl} · ${hpPart}${alignTag}${why ? `（${why}）` : ""}`;
          }
        } else if (whiffMv) {
          runtimePart = `实机(${backendLbl}): ⚠️ 仅完成挥空检查（${whiffMv.timing_label || "未测命中"}），缺少命中伤害实测（不得报已证实）`;
        } else if (mvs.length > 0) {
          runtimePart = `实机(${backendLbl}): 已运行当前版本验收，但未测这一招 (#${cmp.anim_id})（以上仅为配置数据）`;
        }
      }
    } else if (hasNewUnverifiedIntent) {
      runtimePart = "实机核对：⏳ 本轮待执行（已确认新目标，尚未运行当前目标验收）";
    }

    // Scope / Splash Honesty (B01 + B06 + R5-10/11): Separate current-round splash from preserved historical edits!
    let scopePart = "✅ 其余未改招式保持不变";
    const useRoundScope = Boolean(cmp.round_baseline);
    const otherIds = useRoundScope
      ? (Array.isArray(cmp.other_changed_anims_vs_round_start) ? cmp.other_changed_anims_vs_round_start : [])
      : (Array.isArray(cmp.other_changed_anims) ? cmp.other_changed_anims : []);
    const otherDetails = useRoundScope
      ? (Array.isArray(cmp.other_changed_vs_round_details) ? cmp.other_changed_vs_round_details : [])
      : (Array.isArray(cmp.other_changed_details) ? cmp.other_changed_details : []);
    const histIds = Array.isArray(cmp.historical_changed_anims) ? cmp.historical_changed_anims : [];
    if (otherIds.length > 0) {
      const descList = otherDetails.length
        ? otherDetails.slice(0, 4).map((d) => {
            const nm = d.name ? ` ${d.name}` : "";
            const rs = d.reason ? ` (${d.reason})` : "";
            return `#${d.anim_id}${nm}${rs}`;
          }).join("、")
        : otherIds.slice(0, 6).map((a) => `#${a}`).join("、");
      scopePart = `<span style="color:#fca5a5;">⚠️ 本轮连带影响其他招式：${descList}</span>`;
    } else if (histIds.length > 0) {
      scopePart = `✅ 本轮无连带越界 · 历史已改保留：${histIds.map((a) => `#${a}`).join("、")}`;
    }

    el.innerHTML = [
      `<div>📊 <strong>#${cmp.anim_id}</strong>（配置）：${primarySegments.join(" · ")} · ${protBadges.join(" · ")}</div>`,
      `<div style="margin-top:3px;">${runtimePart} · ${scopePart}</div>`,
    ].join("");
  }

  function renderCoCreateWorksList() {
    const box = $("ccWorksList");
    if (!box) return;
    box.innerHTML = "";
    const list = state.projects || [];
    if (!list.length) {
      box.innerHTML = `<div class="muted-xs">暂无工程，点右上角「＋ 新建」开始。</div>`;
      return;
    }
    for (const p of list.slice(0, 8)) {
      const row = document.createElement("div");
      row.className = "cc-work-row" + (p.id === state.pid ? " active" : "");
      const badge = p.is_example
        ? `<span class="example-pill">示例</span>`
        : `<span class="muted-xs">${p.project_kind === "vanilla_mod" ? "原版改招" : "原创"}</span>`;
      row.innerHTML = `<div style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"><strong>${p.name}</strong> <span class="muted-xs">(${p.id})</span></div><div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">${badge}</div>`;
      row.style.cursor = "pointer";
      row.onclick = () => loadProject(p.id);
      box.appendChild(row);
    }
  }

  function renderCoCreateSnapshots() {
    const box = $("ccSnapshotList");
    if (!box) return;
    const snaps = state.snapshots || [];
    if (!snaps.length) {
      box.innerHTML = `<div class="muted-xs">暂无快照。点击「＋ 保存当前快照」或在复制任务前自动留档，随时可一键恢复为新版本。</div>`;
      return;
    }
    box.innerHTML = "";
    for (const s of snaps.slice(0, 6)) {
      const row = document.createElement("div");
      row.className = "cc-snap-row";
      row.innerHTML = `
        <div style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
          <strong>${s.label || s.id}</strong>
          <div class="muted-xs mono">${s.revision || ""} · ${s.created_at || ""}</div>
        </div>
        <button type="button" class="btn btn-xxs btn-ghost" data-restore-snap="${s.id}">⏪ 恢复为新版本</button>
      `;
      row.querySelector("[data-restore-snap]").onclick = () => restoreSnapshotById(s.id);
      box.appendChild(row);
    }
  }

  function renderCoCreateExpectList() {
    const ul = $("ccExpectList");
    if (!ul) return;
    const r = state.ccRoute || "vanilla_tuning";
    const itemsMap = {
      vanilla_tuning: [
        "目标招式修改前后的起手 / 有效 / 收招帧数对比",
        "最早可防御 / 可操作时机变化核对",
        "修改前自动快照（不满意随时一键恢复为新版本）",
      ],
      original: [
        "先看 2 个带取舍与反制方式的核心玩法提案",
        "确认后再出 5 个动作小样与 1 个招牌技短试玩",
        "不做强行凑槽位，每一步确认后再铺全量",
      ],
      hd_skin: [
        "先看头像 + Sheet 1 关键动作小样确认画风与比例",
        "切片后执行原版几何对齐与独立几何专项检查",
        "不忽大忽小、不丢原版手感",
      ],
      stage: [
        "2048×1024 双层画布与安全区/接缝核对",
        "背景可读性与双线落脚确认",
        "天气、地形机关与自定义 BGM 全部按需可选",
      ],
      continue: [
        "携带当前工程版本、焦点位置与上一轮试玩反馈",
        "只改动本轮允许范围，保留已认可部分",
        "修改后直接对照上一版检查改善幅度",
      ],
    };
    const items = itemsMap[r] || itemsMap.vanilla_tuning;
    ul.innerHTML = items.map((x) => `<li>${x}</li>`).join("");
  }

  function renderCoCreateHome() {
    renderCoCreateTargetSummary();
    renderCoCreateCompareBrief();
    renderCoCreateWorksList();
    renderCoCreateSnapshots();
    renderCoCreateExpectList();
    document.querySelectorAll("#ccRoutePills .cc-route-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.ccRoute === state.ccRoute);
    });
    const pill = $("ccReviewStatusPill");
    if (pill) {
      const st = state.reviewState?.status || "pending";
      pill.className = `review-pill ${st}`;
      pill.textContent = st === "approved" ? "👍 已认可此版" : (st === "needs_changes" ? "✍️ 待下一轮精修" : "待试玩确认");
    }
  }

  async function saveSnapshotNow(label = "", source = "manual") {
    if (!state.pid) return null;
    if (state.dirty || state.pixDirty) {
      const ok = await saveProject({ skipAudit: true });
      if (!ok) return null;
    }
    const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/snapshots`, {
      label: label || `手动快照 (${state.revision || "cur"})`,
      source,
    });
    state.snapshots = res.snapshots || [];
    renderCoCreateSnapshots();
    refreshAnimComparison();
    toast(`📸 已保存快照：${res.snapshot?.label || res.snapshot?.id}`);
    return res.snapshot;
  }

  async function restoreSnapshotById(snapId) {
    if (!state.pid || !snapId) return;
    try {
      const prevGoal = ($("ccGoalInput")?.value || "").trim();
      const prevPreserve = ($("ccPreserveInput")?.value || "").trim();
      const prevRev = state.revision || "";
      const prevSpec = state.pendingRound2Spec ? { ...state.pendingRound2Spec } : null;

      const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/snapshots/${encodeURIComponent(snapId)}/restore`, {});
      // L03 & A5: Archive previous round task instead of leaving stale "调到15f" in goal input, and clear receipts/green lights!
      state.accReqSeq++;
      state.pendingRound2Spec = null;
      state.feedbackRelativeChoice = "";
      state.lastCopiedRevision = null;
      state.targetConfirmed = false;
      state.aspectUserPicked = false;
      state.targetAspect = "";
      if (prevGoal) {
        state.archivedRoundDraft = {
          pid: state.pid,
          from_revision: prevRev,
          goal: prevGoal,
          preserve: prevPreserve,
          route: state.ccRoute,
          spec: prevSpec,
        };
      }
      // Clear active goal, feedback-derived preserve clauses & continue route draft so clicking Copy right after restore NEVER silently re-sends the superseded task!
      if ($("ccGoalInput")) $("ccGoalInput").value = "";
      if ($("ccFeedbackInput")) $("ccFeedbackInput").value = "";
      if ($("ccPreserveInput") && prevPreserve && /保留收招|保留起手|收招不要动|起手不要动/.test(prevPreserve)) {
        $("ccPreserveInput").value = "其他所有原版招式、物理参数和声音";
      }
      delete state.draftsByRoute.continue;
      delete state.draftsByRoute[`continue:${state.pid}`];
      if (state.draftsByRoute.vanilla_tuning) {
        state.draftsByRoute.vanilla_tuning.goal = "";
      }
      if ($("ccReceiptBanner")) $("ccReceiptBanner").classList.add("hidden");
      if ($("ccNextRoundBox")) { $("ccNextRoundBox").classList.add("hidden"); $("ccNextRoundBox").innerHTML = ""; }
      if ($("ccApprovedConflictBar")) { $("ccApprovedConflictBar").classList.add("hidden"); $("ccApprovedConflictBar").innerHTML = ""; }
      if ($("ccReviewApprovedConflictBar")) { $("ccReviewApprovedConflictBar").classList.add("hidden"); $("ccReviewApprovedConflictBar").innerHTML = ""; }
      await persistConfirmedIntent(null, true);
      await loadProject(state.pid, { preserveSelection: true, silent: true, clearReceipt: true });
      state.restoredAtRevision = res.revision || state.revision;
      const archBar = $("ccRestoreArchiveBanner");
      if (archBar && state.archivedRoundDraft) {
        archBar.classList.remove("hidden");
        const shortG = state.archivedRoundDraft.goal.length > 44
          ? `${state.archivedRoundDraft.goal.slice(0, 44)}…`
          : state.archivedRoundDraft.goal;
        archBar.innerHTML = `
          <div>🗂️ 已恢复至快照版本（${res.revision || state.revision}），上一轮任务「${shortG}」已归档，不会自动重发。</div>
          <div class="cc-inline-alert-btns">
            <button type="button" id="btnCcReapplyArchived" class="btn btn-xxs btn-secondary">↩️ 恢复上一轮任务</button>
            <button type="button" id="btnCcDismissArchived" class="btn btn-xxs btn-ghost">知道了</button>
          </div>
        `;
        if ($("btnCcReapplyArchived")) {
          $("btnCcReapplyArchived").onclick = () => {
            if (!state.archivedRoundDraft) return;
            if ($("ccGoalInput")) $("ccGoalInput").value = state.archivedRoundDraft.goal || "";
            if ($("ccPreserveInput") && state.archivedRoundDraft.preserve) $("ccPreserveInput").value = state.archivedRoundDraft.preserve;
            archBar.classList.add("hidden");
            renderCoCreateHome();
          };
        }
        if ($("btnCcDismissArchived")) $("btnCcDismissArchived").onclick = () => archBar.classList.add("hidden");
      }
      renderCoCreateHome();
      toast(`⏪ 已恢复快照 ${snapId} 为新版本 (${res.revision || state.revision})，原当前版本已自动备份，上一轮任务已归档！`);
    } catch (e) {
      toast("恢复快照失败: " + e.message, "err");
    }
  }

  function parseRelativeFeedbackIntent(comment, chosenBasis = "") {
    const text = String(comment || "").trim();
    const cmp = state.animComparison || {};
    const baseRec = cmp.baseline?.recovery ?? cmp.baseline?.recovery_frames ?? null;
    const curRec = cmp.current?.recovery ?? cmp.current?.recovery_frames ?? null;
    const hasNums = (baseRec != null && curRec != null);

    // 1. Explicit quick tag or explicit "只快N帧" / "相对原版" wording -> relative to vanilla baseline!
    const mOnlyFaster = text.match(/只快\s*([一二两三12345])\s*帧/) || text.match(/(?:比原版|相对原版|较原版)快\s*([一二两三12345])\s*帧/);
    const cnNum = { "一": 1, "二": 2, "两": 2, "三": 3 };
    if (mOnlyFaster && hasNums) {
      const k = cnNum[mOnlyFaster[1]] || Number(mOnlyFaster[1]) || 1;
      const targetRec = Math.max(1, Number(baseRec) - k);
      return {
        kind: "resolved",
        basis: "vs_vanilla",
        baseline_recovery: Number(baseRec),
        previous_recovery: Number(curRec),
        target_recovery: targetRec,
        player_summary: `继续改这版：原版收招 ${baseRec} 帧，上版调到了 ${curRec} 帧，这次调到 ${targetRec} 帧（比原版快 ${k} 帧）`,
      };
    }

    // 2. Ambiguous relative phrasing ("再快一帧" / "再减一帧" / "快一帧") when cur != base -> ask user which baseline!
    const mAmbig = text.match(/(?:再快|再减|再缩短|再少)\s*([一二两三12345])\s*帧/);
    if (mAmbig && hasNums && Number(curRec) !== Number(baseRec)) {
      const k = cnNum[mAmbig[1]] || Number(mAmbig[1]) || 1;
      if (chosenBasis === "vs_vanilla") {
        const targetRec = Math.max(1, Number(baseRec) - k);
        return {
          kind: "resolved",
          basis: "vs_vanilla",
          baseline_recovery: Number(baseRec),
          previous_recovery: Number(curRec),
          target_recovery: targetRec,
          player_summary: `按原版计算：原版 ${baseRec} 帧，上版 ${curRec} 帧 → 本次目标 ${targetRec} 帧（比原版快 ${k} 帧）`,
        };
      }
      if (chosenBasis === "vs_previous") {
        const targetRec = Math.max(1, Number(curRec) - k);
        return {
          kind: "resolved",
          basis: "vs_previous",
          baseline_recovery: Number(baseRec),
          previous_recovery: Number(curRec),
          target_recovery: targetRec,
          player_summary: `按上版继续减：原版 ${baseRec} 帧，上版 ${curRec} 帧 → 本次目标 ${targetRec} 帧（比上版再快 ${k} 帧）`,
        };
      }
      return {
        kind: "ambiguous",
        k,
        baseline_recovery: Number(baseRec),
        previous_recovery: Number(curRec),
        opt_vanilla: Math.max(1, Number(baseRec) - k),
        opt_previous: Math.max(1, Number(curRec) - k),
      };
    }

    // 3. Free qualitative feedback -> NEVER blindly force "-1 frame"! Keep honest numeric context without inventing target!
    return {
      kind: "qualitative",
      basis: "",
      baseline_recovery: baseRec != null ? Number(baseRec) : null,
      previous_recovery: curRec != null ? Number(curRec) : null,
      target_recovery: null,
      player_summary: text,
    };
  }

  function refreshFeedbackDisambiguation() {
    const box = $("ccFeedbackDisambig");
    if (!box) return;
    const text = ($("ccFeedbackInput")?.value || "").trim();
    const parsed = parseRelativeFeedbackIntent(text, state.feedbackRelativeChoice);
    if (parsed.kind === "ambiguous") {
      box.classList.remove("hidden");
      box.innerHTML = `
        <div>🤔 「${text}」是相对哪一版计算？（当前原版 ${parsed.baseline_recovery}f，上版 ${parsed.previous_recovery}f）</div>
        <div class="cc-inline-alert-btns">
          <button type="button" class="btn btn-xxs btn-primary" id="btnFbPickVanilla">比原版快 ${parsed.k} 帧 (→ ${parsed.opt_vanilla}f)</button>
          <button type="button" class="btn btn-xxs btn-secondary" id="btnFbPickPrev">比上版再快 ${parsed.k} 帧 (→ ${parsed.opt_previous}f)</button>
        </div>
      `;
      if ($("btnFbPickVanilla")) $("btnFbPickVanilla").onclick = () => { state.feedbackRelativeChoice = "vs_vanilla"; refreshFeedbackDisambiguation(); };
      if ($("btnFbPickPrev")) $("btnFbPickPrev").onclick = () => { state.feedbackRelativeChoice = "vs_previous"; refreshFeedbackDisambiguation(); };
    } else {
      box.classList.add("hidden");
      box.innerHTML = "";
    }
  }

  async function submitRoundFeedback(verdict, opts = {}) {
    if (!state.pid) return;
    const comment = ($("ccFeedbackInput")?.value || "").trim();
    if (verdict === "needs_changes" && !comment) {
      toast("请先点选一个快捷标签或写一句哪一刻不满意", "err");
      return;
    }
    const parsed = verdict === "needs_changes"
      ? parseRelativeFeedbackIntent(comment, state.feedbackRelativeChoice)
      : null;
    if (parsed && parsed.kind === "ambiguous") {
      refreshFeedbackDisambiguation();
      toast("请先点选你的「再快一帧」是相对原版还是相对上版计算", "err");
      return;
    }
    const cat = (state.meta?.anim_catalog || []).find((x) => String(x.id) === String(state.animId));
    const animLbl = cat ? `#${state.animId} ${cat.name}` : `#${state.animId}`;
    const fbSpec = verdict === "needs_changes"
      ? ccParseModificationSpec(comment, "")
      : null;
    const fbAsp = fbSpec?.primary_aspect || "";
    const fbProt = fbSpec?.protected_aspects || [];
    const targetsRecovery = fbAsp === "recovery" || (!fbAsp && parsed && parsed.kind === "resolved");
    const effectiveAsp = targetsRecovery ? "recovery" : fbAsp;
    const effectiveTargetAsps = Array.from(new Set([
      ...(fbSpec?.target_aspects || []),
      ...(effectiveAsp ? [effectiveAsp] : []),
    ]));

    // B05: Detect intersection between previously approved_items and new feedback target!
    // Ask ONCE to explicitly release the old approval before sending/recording the new task.
    const reviewConfBar = $("ccReviewApprovedConflictBar");
    if (verdict === "needs_changes" && !opts.overrideApprovedConflict) {
      const conflicts = findConflictingApprovedItems(state.animId, effectiveTargetAsps);
      if (conflicts.length > 0 && reviewConfBar) {
        const conflictNames = conflicts.map((c) => `「${c.item}」`).join("、");
        const aspNames = effectiveTargetAsps.map((a) => CC_ASPECT_LABELS[a] || a).join("、");
        reviewConfBar.classList.remove("hidden");
        reviewConfBar.innerHTML = `
          <div>⚠️ <strong>跨轮意图变更确认</strong>：上一轮你曾认可 ${conflictNames}，但本轮反馈要重新调整「${aspNames}」。是否解除旧认可并按新目标继续？</div>
          <div class="cc-inline-alert-btns">
            <button type="button" id="btnCcConfirmReleaseApprovedFb" class="btn btn-xxs btn-primary">✅ 允许重新调整并移除旧认可</button>
            <button type="button" id="btnCcCancelReleaseApprovedFb" class="btn btn-xxs btn-ghost">取消，暂不发送</button>
          </div>
        `;
        if ($("btnCcConfirmReleaseApprovedFb")) {
          $("btnCcConfirmReleaseApprovedFb").onclick = async () => {
            const conflictSet = new Set(conflicts.map((c) => c.item));
            const remaining = (state.reviewState?.approved_items || []).filter((it) => !conflictSet.has(String(it || "").trim()));
            if (state.reviewState) state.reviewState = { ...state.reviewState, approved_items: remaining };
            if ($("ccPreserveInput")) {
              const cleaned = stripAspectFromPreserveText($("ccPreserveInput").value, effectiveTargetAsps);
              $("ccPreserveInput").value = cleaned || "其他所有原版招式、物理参数和声音";
            }
            reviewConfBar.classList.add("hidden");
            reviewConfBar.innerHTML = "";
            await submitRoundFeedback(verdict, { overrideApprovedConflict: true, approvedListOverride: remaining });
          };
        }
        if ($("btnCcCancelReleaseApprovedFb")) {
          $("btnCcCancelReleaseApprovedFb").onclick = () => {
            reviewConfBar.classList.add("hidden");
            reviewConfBar.innerHTML = "";
            toast("已取消，保留原有认可项，未生成或发送新任务");
          };
        }
        toast("⚠️ 新反馈与旧认可项冲突，请先确认是否解除旧认可", "err");
        return;
      }
    }
    if (reviewConfBar) { reviewConfBar.classList.add("hidden"); reviewConfBar.innerHTML = ""; }

    const goalForRound2 = (targetsRecovery && parsed && parsed.kind === "resolved")
      ? `继续改这版 ${animLbl}：${parsed.player_summary}，其余招式和伤害保持不变`
      : comment;

    // A2: Build dynamic allowed_scope & verification_hint from parsed aspect + protected aspects (NEVER hardcode recovery!)
    let allowedScope = "";
    let verifyHint = "";
    let approvedList = verdict === "approved"
      ? [animLbl]
      : (Array.isArray(opts.approvedListOverride)
          ? [...opts.approvedListOverride]
          : [...(state.reviewState?.approved_items || [])]);
    if (verdict === "needs_changes") {
      // Ensure any item explicitly overridden is NEVER kept in approvedList!
      if (opts.overrideApprovedConflict) {
        const conflictsNow = findConflictingApprovedItems(state.animId, effectiveTargetAsps);
        const cSet = new Set(conflictsNow.map((c) => c.item));
        approvedList = approvedList.filter((it) => !cSet.has(String(it || "").trim()));
      }
      const protLabels = [];
      const allFramesProtected = fbProt.includes("frames");
      if (allFramesProtected && !effectiveTargetAsps.some((a) => ["startup", "active", "recovery"].includes(a))) {
        protLabels.push("全部帧数");
      } else {
        if (fbProt.includes("recovery") && effectiveAsp !== "recovery") {
          protLabels.push("收招帧数");
          if (!approvedList.some((x) => String(x).includes("收招"))) approvedList.push(`${animLbl} 收招帧数（已满意，保持不动）`);
        }
        if (fbProt.includes("startup") && effectiveAsp !== "startup") {
          protLabels.push("起手帧数");
          if (!approvedList.some((x) => String(x).includes("起手"))) approvedList.push(`${animLbl} 起手帧数（保持不动）`);
        }
      }
      if (!effectiveTargetAsps.includes("damage")) protLabels.push("伤害");
      protLabels.push("物理参数及其他原版招式");
      const protStr = protLabels.join("、");

      if (effectiveAsp === "startup") {
        allowedScope = `仅精修 ${animLbl} 的起手/前摇帧数，保持${protStr}不变`;
        verifyHint = "重新核对起手/前摇帧数变化，确认收招帧数、伤害与其余招式保持不变";
      } else if (effectiveAsp === "damage") {
        allowedScope = `仅精修 ${animLbl} 的攻击判定伤害数值（attack_hdr.damage），严禁改动任何关键帧时长，保持${protStr}不变`;
        verifyHint = "核对同距离原版 vs 当前命中伤害变化，确认起手/有效/收招总帧数完全未变";
      } else if (effectiveAsp === "hitbox") {
        allowedScope = `仅精修 ${animLbl} 的攻击判定范围（attack_boxes），保持${protStr}不变`;
        verifyHint = "核对攻击判定范围与不同站位命中表现，确认帧数与伤害未变";
      } else if (effectiveAsp === "active") {
        allowedScope = `仅精修 ${animLbl} 的有效判定帧数，保持${protStr}不变`;
        verifyHint = "重新核对有效帧数与命中窗口，确认起手/收招与伤害未变";
      } else if (effectiveAsp === "recovery") {
        allowedScope = `仅精修 ${animLbl} 的收招帧数，保持${protStr}不变`;
        verifyHint = "重新核对收招帧数（对比原版与上版）、校准命中伤害及可操作时机";
      } else {
        allowedScope = `仅针对 ${animLbl} 按本轮反馈定向微调，保持${protStr}不变`;
        verifyHint = "重新核对本轮指定改动前后差异及实机表现";
      }
    }

    const payload = {
      verdict,
      comment,
      anim_id: state.animId ? Number(state.animId) : null,
      target_aspect: effectiveAsp,
      protected_aspects: fbProt,
      rejected_moment: verdict === "needs_changes" ? comment : "",
      approved_items: approvedList,
      allowed_scope: allowedScope,
      verification_hint: verifyHint,
      baseline_recovery: targetsRecovery ? (parsed?.baseline_recovery ?? null) : null,
      previous_recovery: targetsRecovery ? (parsed?.previous_recovery ?? null) : null,
      target_recovery: targetsRecovery ? (parsed?.target_recovery ?? null) : null,
      relative_basis: targetsRecovery ? (parsed?.basis || "") : "",
      player_summary: (targetsRecovery && parsed?.player_summary) ? parsed.player_summary : comment,
    };
    const res = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/review/feedback`, payload);
    state.reviewState = res.review || state.reviewState;
    renderCoCreateHome();
    if (state.lastAcceptance) renderAcceptanceSummary(state.lastAcceptance);
    updateCreationStepper();
    if (verdict === "approved") {
      toast("👍 已记录本轮认可！你可以继续打磨、跳过发布保留草稿，或前往导出与试玩。");
    } else {
      state.pendingRound2Spec = {
        anim_id: state.animId ? Number(state.animId) : null,
        revision: state.revision || "",
        target_aspect: effectiveAsp,
        protected_aspects: fbProt,
        for_current_goal: true,
        rejected_moment: comment,
        allowed_scope: payload.allowed_scope,
        verification_hint: payload.verification_hint,
        baseline_recovery: payload.baseline_recovery,
        previous_recovery: payload.previous_recovery,
        target_recovery: payload.target_recovery,
        relative_basis: payload.relative_basis,
        player_summary: payload.player_summary,
      };
      state.targetAspect = effectiveAsp;
      state.aspectUserPicked = false;
      if (isVanillaMod() && state.proj?.vanilla_slot != null) {
        state.targetFighterSlot = Number(state.proj.vanilla_slot);
      }
      state.ccRoute = "continue";
      if ($("ccGoalInput")) $("ccGoalInput").value = goalForRound2;
      // Preserve protection derived from feedback, while clearing stale preserve text from an earlier aborted
      // detour (e.g. "幽助不要动" left in #ccPreserveInput before the player gave Round 2 feedback on Yusuke!).
      let nextPreserve = ($("ccPreserveInput")?.value || "").trim();
      const targetsDamageR2 = effectiveTargetAsps.includes("damage");
      if (nextPreserve) {
        const probeTr = resolveCurrentTargetState({ goal: goalForRound2, preserve: nextPreserve });
        if (probeTr?.status === "conflict" && ["fighter_project_mismatch", "same_move_contradiction"].includes(probeTr.conflict_kind)) {
          nextPreserve = targetsDamageR2 ? "其他所有原版招式、物理参数和声音保持不变" : "其他所有原版招式、命中伤害与物理参数保持不变";
          if ($("ccPreserveInput")) $("ccPreserveInput").value = nextPreserve;
        }
      }
      // P1-2 (R6-13): Check `frames` protection BEFORE `recovery` (since `frames` expands to startup/active/recovery!),
      // and NEVER inject "保留收招和伤害" when the user is explicitly modifying damage!
      if (fbProt.includes("frames") && targetsDamageR2) {
        if (!nextPreserve.includes("帧")) {
          nextPreserve = nextPreserve ? `不要动任何帧数，${nextPreserve}` : "不要动任何帧数";
          if ($("ccPreserveInput")) $("ccPreserveInput").value = nextPreserve;
        }
      } else if (fbProt.includes("recovery") && effectiveAsp !== "recovery" && !nextPreserve.includes("收招")) {
        const recKeepPhrase = targetsDamageR2 ? "保留收招" : "保留收招和伤害";
        nextPreserve = nextPreserve ? `保留收招，${nextPreserve}` : recKeepPhrase;
        if ($("ccPreserveInput")) $("ccPreserveInput").value = nextPreserve;
      }
      state.draftsByRoute[`continue:${state.pid}`] = {
        goal: goalForRound2,
        preserve: nextPreserve || (targetsDamageR2 ? "不要动任何帧数，其他所有原版招式与物理参数保持不变" : "其他所有原版招式、命中伤害与物理参数保持不变"),
      };
      if ($("ccRestoreArchiveBanner")) $("ccRestoreArchiveBanner").classList.add("hidden");
      renderCoCreateHome();

      // P1-2 (R6-14): Check whether the combined Round 2 goal + preserve has a genuine player conflict!
      // NEVER claim "第二轮精修任务已就绪" or persist a broken intent when a real conflict blocks writing!
      const r2Check = resolveCurrentTargetState({ goal: goalForRound2, preserve: nextPreserve });
      const r2Blocked = Boolean(r2Check && (r2Check.status === "conflict" || r2Check.status === "unsupported" || !r2Check.writable));
      const r2Box = $("ccNextRoundBox");
      if (r2Blocked) {
        if (r2Box) {
          r2Box.classList.add("hidden");
          r2Box.innerHTML = "";
        }
        toast("⚠️ 本轮反馈与「不要动」保留项存在冲突，请先在上方消除矛盾后再生成任务", "err");
      } else {
        await persistConfirmedIntent({ goal: goalForRound2, preserve: nextPreserve, fromModal: false } ? buildConfirmedAcceptanceIntent({ goal: goalForRound2, preserve: nextPreserve, fromModal: false }) : null);
        if (r2Box) {
          r2Box.classList.remove("hidden");
          const numLine = (payload.baseline_recovery != null && payload.previous_recovery != null && payload.target_recovery != null)
            ? `原版 ${payload.baseline_recovery}f · 上版 ${payload.previous_recovery}f → <strong>本次目标 ${payload.target_recovery}f</strong>（仅改 ${animLbl}）`
            : `已携带反馈：${comment}`;
          r2Box.innerHTML = `
            <div><strong>🎯 第二轮精修任务已就绪</strong> · ${numLine}</div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-xxs btn-primary" id="btnCcCopyRound2">📋 复制第二轮任务</button>
              <button type="button" class="btn btn-xxs btn-ghost" id="btnCcPreviewRound2">👁️ 预览任务原文</button>
            </div>
          `;
          if ($("btnCcCopyRound2")) $("btnCcCopyRound2").onclick = () => window.__yyhCopyActiveTask?.({ source: "round2" });
          if ($("btnCcPreviewRound2")) $("btnCcPreviewRound2").onclick = () => window.__yyhOpenAgentPromptModal?.("auto");
        }
        toast("✍️ 已记录本轮反馈并生成第二轮任务，点「复制第二轮任务」即可继续！");
      }
    }
  }

  // Expose safe read-only context hook & unified copy/handoff hooks for Electron Launcher (E02, E06, C01-C04, A3)
  window.__yyhGetStudioContext = () => {
    const modalOpen = Boolean($("modalAgentPrompt") && !$("modalAgentPrompt").classList.contains("hidden"));
    const payload = typeof window.__yyhBuildActiveTaskPayload === "function"
      ? window.__yyhBuildActiveTaskPayload("auto", { fromModal: modalOpen, fromHome: !modalOpen })
      : null;
    if (payload) {
      return {
        studio: payload.studio || "character",
        route: payload.route || state.ccRoute || "vanilla_tuning",
        project_mode: payload.project_mode || "",
        project_id: payload.project?.id || "",
        project_name: payload.project?.name || "",
        project_kind: payload.project?.project_kind || "",
        revision: payload.project?.revision || "",
        is_example: Boolean(payload.project?.is_example),
        lang: payload.lang || (window.__yyhGetLang?.() || "zh"),
        agent_mode: payload.agent_mode || "local",
        goal: payload.goal || "",
        preserve: payload.preserve || "",
        mechanics: payload.mechanics || [],
        source_reference: payload.source_reference || null,
        target_locked: Boolean(payload.target_locked),
        target_confirmed: Boolean(payload.target_confirmed),
        target_aspect: payload.target_aspect || "",
        previous_round: payload.previous_round || null,
        selection: payload.selection || {},
        studio_url: payload.studio_url || window.location.origin,
      };
    }
    return {
      studio: "character",
      route: state.ccRoute || "vanilla_tuning",
      project_id: state.pid || "",
      project_name: state.proj?.profile?.name || "",
      project_kind: state.proj?.project_kind || "",
      revision: state.revision || "",
      is_example: Boolean(state.isExample),
      lang: window.__yyhGetLang?.() || "zh",
      agent_mode: $("ccAgentMode")?.value || "local",
      goal: ($("ccGoalInput")?.value || "").trim(),
      preserve: ($("ccPreserveInput")?.value || "").trim(),
      selection: {
        tab: state.activeTab || "anim",
        anim_id: state.pid ? (state.animId || "") : "",
        frame: state.pid ? (state.activeFrame || "") : "",
        skill_slot: state.pid ? (state.activeSkillKey || "") : "",
      },
      studio_url: window.location.origin,
    };
  };

  window.__yyhOnHostServicesUpdate = () => {
    if (state.viewMode === "cocreate") renderCoCreateTargetSummary();
  };

  function applyStudioHandoff(draft) {
    if (!draft || typeof draft !== "object") return;
    setStudioViewMode("cocreate", false);
    const route = draft.route || "original";
    switchCoCreateRoute(route);
    if (draft.goal && $("ccGoalInput")) $("ccGoalInput").value = draft.goal;
    if (draft.preserve && $("ccPreserveInput")) $("ccPreserveInput").value = draft.preserve;
    if (draft.agent_mode && $("ccAgentMode")) $("ccAgentMode").value = draft.agent_mode;
    renderCoCreateHome();
  }
  window.__yyhReceiveStudioHandoff = applyStudioHandoff;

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
      if (state.reviewState) {
        state.reviewState = { ...state.reviewState, playtested_revision: state.revision, playtested_current_revision: true };
      }
      updateCreationStepper();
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
        updateCreationStepper();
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
    if ($("btnAutoAcceptance")) $("btnAutoAcceptance").onclick = () => doAutoAcceptance();
    if ($("btnQualityAudit")) {
      $("btnQualityAudit").onclick = async () => {
        if (state.dirty || state.pixDirty) await saveProject({ skipAudit: true });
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
    if ($("btnInstallPlaytest")) $("btnInstallPlaytest").onclick = () => doInstallModToLauncher(false);
    $("btnInstallMod").onclick = () => doInstallModToLauncher(true);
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
        focus: "依次完成静态质检（quality-audit≥85、validate 0错误、lint_skills 0错误）、/verify-mod（零 ROM 落盘）、原生纯内存核分场景验收、连续对战录像，并导出/安装 .yyhchar",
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
        focus: "Pass static audit (quality-audit ≥ 85, validate 0 errors, lint_skills 0 errors), /verify-mod (zero ROM on disk), native libretro clean-state scenarios, continuous intro-to-results duel capture, and export/install .yyhchar",
      },
    };

    const PROMPT_GENE_LABELS = {
      steerable_dragon_absorb: {
        zh: "四向十字键遥控召唤 + 拉回自吸收 2× 攻霸体觉醒 (`steerable_dragon_absorb`)",
        en: "4-Way Steerable Summon + Pull-Back Self-Absorb 2x ATK Armor Awakening (`steerable_dragon_absorb`)",
      },
      kickable_stake_detonate: {
        zh: "三距浮空可斩踢设置物 + 全场连锁落柱引爆 (`kickable_stake_setup` + `stake_chain_detonate`)",
        en: "3-Distance Kickable Setup Stakes + Chain Sky-Pillar Detonation (`kickable_stake_setup` + `stake_chain_detonate`)",
      },
      true_parry_counter: {
        zh: "原生 $A300 金属弹刀当身(零伤冻敌绕背) + 1.5× 弹道反冲 (`true_parry_counter`)",
        en: "Authentic $A300 Metallic Melee Parry + 1.5x Projectile Reflect (`true_parry_counter`)",
      },
      orbit_body_bombs: {
        zh: "前后深度遮挡绕身双弹 + 近战爆破击飞 (`orbit_body_bombs`)",
        en: "Depth-Sorted Orbiting Body Bombs + Melee Blast Launch (`orbit_body_bombs`)",
      },
      decoy_lane_switch: {
        zh: "原线 1:1 实体残影延迟射弹 + 本体原生换线 (`decoy_lane_switch`)",
        en: "Delayed-Fire 1:1 Phantom Decoy + Native Lane Switch (`decoy_lane_switch`)",
      },
      overcharge_beam: {
        zh: "轻按三连发 / 长按超极限蓄力破防对波 (`overcharge_reigun_triple`)",
        en: "Tap 3-Shot / Hold Overcharge Guard-Grinding Beam Clash (`overcharge_reigun_triple`)",
      },
      time_stop_setup: {
        zh: "全屏敌方时停 + 交还自由行动布局 (`time_stop_enemies` + `end_move`)",
        en: "Full-Screen Enemy Time-Stop + Free-Movement Setup (`time_stop_enemies` + `end_move`)",
      },
    };

    const PROMPT_PHYSIQUE_MAP = {
      yusuke: { zh: "浦饭灵巧敏捷型 (~63px 站高 · 走路 24-30f)", en: "Yusuke Agile (~63px idle · 24-30f walk)" },
      kuwabara: { zh: "桑原标准武斗型 (~71px 站高 · 走路 28-36f)", en: "Kuwabara Balanced (~71px idle · 28-36f walk)" },
      sensui: { zh: "仙水修长优雅型 (~80px 站高 · 走路 36-52f)", en: "Sensui Tall & Poised (~80px idle · 36-52f walk)" },
      toguro: { zh: "户愚吕魁梧霸气型 (~84px 站高 · 走路 34-44f)", en: "Toguro Hulking Powerhouse (~84px idle · 34-44f walk)" },
    };

    function getPromptConfigOptions(fromModal = false) {
      const genes = Array.from(document.querySelectorAll("#pcGeneChips .pc-chip.active"))
        .map((el) => el.dataset.gene)
        .filter(Boolean);
      const aiEnv = fromModal
        ? ($("pcAiEnv")?.value || $("ccAgentMode")?.value || "local")
        : ($("ccAgentMode")?.value || "local");
      const goal = fromModal
        ? ($("pcIdeaInput")?.value || "").trim()
        : ($("ccGoalInput")?.value || "").trim();
      const preserve = fromModal
        ? ($("pcPreserveInput")?.value || "").trim()
        : ($("ccPreserveInput")?.value || "").trim();
      return {
        mechanics: genes, // Can be [] — NEVER forced to steerable_dragon_absorb!
        agent_mode: aiEnv,
        physique: fromModal ? ($("pcPhysique")?.value || "") : "",
        voice_plan: fromModal ? ($("pcVoicePlan")?.value || "none") : "none",
        goal,
        preserve,
      };
    }

    function resolveEffectiveRoute(preset = "auto") {
      if (preset && preset !== "auto") {
        if (preset === "vanilla") return "vanilla_skill_mod";
        return preset;
      }
      // Single source of truth: honor the active Co-Creation route (`state.ccRoute`) across Home, Topbar, Preview & Launcher!
      if (state.ccRoute) return state.ccRoute;
      return isVanillaMod() ? "vanilla_tuning" : "original";
    }

    function buildTaskRequestPayload(preset = "auto", opts = {}) {
      const fromModal = Boolean(opts.fromModal);
      const isEn = window.__yyhGetLang?.() === "en";
      const tabKey = getActiveCharTab();
      const resolvedRoute = resolveEffectiveRoute(preset);
      const cfg = getPromptConfigOptions(fromModal);

      // Strict Cross-Work Isolation (C01 / C02 / C03):
      // - `original` (when current project is vanilla_mod or none), `hd_skin`, and `stage` start clean!
      const isCrossStage = resolvedRoute === "stage";
      const isCrossHd = resolvedRoute === "hd_skin";
      const isNewOriginal = resolvedRoute === "original" && (!state.pid || isVanillaMod() || state.isExample);
      const isNewWork = isCrossStage || isCrossHd || isNewOriginal;

      const activeRepairSpec = opts.repairSpec || ((fromModal && state.modalIsRepair && state.modalRepairSpec) ? state.modalRepairSpec : null);

      const tr = (!activeRepairSpec && !isNewWork && (resolvedRoute === "vanilla_tuning" || resolvedRoute === "continue" || resolvedRoute === "section"))
        ? resolveCurrentTargetState(fromModal ? { goal: cfg.goal, preserve: cfg.preserve, fromModal: true } : null)
        : null;

      const conflictBlocked = Boolean(
        !activeRepairSpec && tr && (
          tr.status === "unsupported"
          || tr.status === "conflict"
        )
      );

      let effAnimId = "";
      let effAnimName = "";
      let effFighterSlot = null;
      if (tr) {
        if (tr.fighter) effFighterSlot = tr.fighter.slot;
        if (tr.status === "resolved" && tr.resolved_move) {
          effAnimId = String(tr.resolved_move.anim_id);
          effAnimName = isEn
            ? `${tr.resolved_move.name_en} (${tr.resolved_move.input})`
            : `${tr.resolved_move.name_zh} (${tr.resolved_move.input})`;
        } else if (tr.status === "conflict" && tr.requested_move && !conflictBlocked) {
          // NEVER send the conflicting/forbidden move (#130) when goal explicitly requested another move (#128)!
          effAnimId = String(tr.requested_move.anim_id);
          effAnimName = isEn
            ? `${tr.requested_move.name_en} (${tr.requested_move.input})`
            : `${tr.requested_move.name_zh} (${tr.requested_move.input})`;
        } else if (conflictBlocked && tr.conflict_kind === "move_selection_mismatch") {
          effAnimId = tr.current_move ? String(tr.current_move.anim_id) : (state.animId || "");
          effAnimName = tr.current_move
            ? (isEn ? `${tr.current_move.name_en} (${tr.current_move.input})` : `${tr.current_move.name_zh} (${tr.current_move.input})`)
            : "";
        } else if (conflictBlocked && tr.conflict_kind === "fighter_project_mismatch" && tr.requested_move) {
          effAnimId = String(tr.requested_move.anim_id);
          effAnimName = isEn
            ? `${tr.requested_move.name_en} (${tr.requested_move.input})`
            : `${tr.requested_move.name_zh} (${tr.requested_move.input})`;
        } else if (state.pid && !conflictBlocked && tr.status !== "ambiguous" && tr.status !== "unselected") {
          effAnimId = state.animId || "";
          const cat = (state.meta?.anim_catalog || []).find((x) => String(x.id) === String(effAnimId));
          effAnimName = cat ? cat.name : "";
        }
      } else if (!isNewWork && state.pid) {
        effAnimId = state.animId || "";
        const cat = (state.meta?.anim_catalog || []).find((x) => String(x.id) === String(effAnimId));
        effAnimName = cat ? cat.name : "";
      }

      // Filter previous_round strictly to matching project + active target move + current revision + compatible aspect (E03 / L03 / A2 / A5)!
      let previousRound = null;
      if (!isNewWork && !conflictBlocked && state.pid && !state.isExample) {
        const revHist = state.reviewState?.feedback_history || [];
        const lastFb = revHist.length ? revHist[0] : null;
        const forbiddenIds = new Set(tr?.forbidden_anim_ids || []);
        const r2 = state.pendingRound2Spec && (!effAnimId || String(state.pendingRound2Spec.anim_id || "") === String(effAnimId))
          ? state.pendingRound2Spec
          : null;
        const fbSrc = r2 || lastFb;
        const fbAid = fbSrc?.anim_id != null ? Number(fbSrc.anim_id) : null;
        const fbRev = String(fbSrc?.revision || "").trim();
        const revStale = Boolean(state.revision && fbRev && fbRev !== state.revision && !fbSrc?.carry_across_revision);
        const restoredStale = Boolean(state.restoredAtRevision && state.restoredAtRevision === state.revision && !r2?.for_current_goal);
        const fbConflict = (fbAid != null && ((effAnimId && String(fbAid) !== String(effAnimId)) || forbiddenIds.has(fbAid)))
          || (Array.from(forbiddenIds).some((fid) => JSON.stringify(fbSrc || {}).includes(`#${fid}`)));
        const curAsps = tr?.edit_spec?.target_aspects || [];
        const curProt = tr?.edit_spec?.protected_aspects || [];
        let fbAsp = String(fbSrc?.target_aspect || "").trim().toLowerCase();
        if (!fbAsp && fbSrc) {
          const blob = `${fbSrc.allowed_scope || ""} ${fbSrc.rejected_moment || ""}`;
          if (blob.includes("收招") && !blob.includes("起手") && !blob.includes("伤害")) fbAsp = "recovery";
          else if (blob.includes("起手") && !blob.includes("收招")) fbAsp = "startup";
        }
        const aspectMismatch = Boolean(
          curAsps.length && fbAsp && !curAsps.includes(fbAsp) && !r2?.for_current_goal
          && (curProt.includes(fbAsp) || curAsps.some((a) => a !== fbAsp))
        );
        if (!fbConflict && !revStale && !restoredStale && !aspectMismatch && fbSrc) {
          const approvedItems = (state.reviewState?.approved_items || []).filter(
            (it) => !Array.from(forbiddenIds).some((fid) => String(it).includes(`#${fid}`))
          );
          previousRound = {
            anim_id: effAnimId ? Number(effAnimId) : fbAid,
            revision: fbRev || state.revision || "",
            target_aspect: fbAsp,
            for_current_goal: Boolean(r2?.for_current_goal),
            approved_items: approvedItems,
            rejected_moment: r2?.rejected_moment || lastFb?.rejected_moment || lastFb?.issue_summary || lastFb?.comment || "",
            allowed_scope: r2?.allowed_scope || lastFb?.allowed_scope || "",
            verification_hint: r2?.verification_hint || lastFb?.verification_hint || lastFb?.proof_target || "",
            baseline_recovery: r2?.baseline_recovery ?? lastFb?.baseline_recovery ?? null,
            previous_recovery: r2?.previous_recovery ?? lastFb?.previous_recovery ?? null,
            target_recovery: r2?.target_recovery ?? lastFb?.target_recovery ?? null,
            relative_basis: r2?.relative_basis || lastFb?.relative_basis || "",
            player_summary: r2?.player_summary || lastFb?.player_summary || "",
          };
        }
      }

      // Separate read-only source reference for HD Skin (C03)
      let sourceReference = null;
      if (isCrossHd) {
        const refSlug = state.hdSourceRef || (state.proj?.vanilla_slot != null ? (CC_FIGHTER_CATALOG.find((f) => f.slot === state.proj.vanilla_slot)?.slug || "") : "");
        const refFighter = CC_FIGHTER_CATALOG.find((f) => f.slug === refSlug);
        if (refFighter) {
          sourceReference = {
            kind: "vanilla",
            slug: refFighter.slug,
            name: refFighter.name_zh,
            fighter_key: `vanilla:${refFighter.slug}:0`,
            label: `${refFighter.name_zh} (原版角色参考)`,
          };
        } else if (state.pid && state.proj && !state.isExample) {
          sourceReference = {
            kind: state.proj.project_kind || "custom",
            project_id: state.pid,
            name: state.proj.profile?.name || state.pid,
            fighter_key: `custom:${state.pid}:0`,
            label: `${state.proj.profile?.name || state.pid} (自定义角色参考)`,
          };
        }
      }

      const hdSvc = getHostServiceInfo("hd");
      const stSvc = getHostServiceInfo("stage");
      const targetStudio = isCrossStage ? "stage" : (isCrossHd ? "hd" : "character");
      const targetStudioUrl = isCrossStage ? stSvc.url : (isCrossHd ? hdSvc.url : window.location.origin);

      const useProject = (!isNewWork && state.pid && !state.isExample);
      const projObj = useProject
        ? {
            id: state.pid,
            name: state.proj?.profile?.name || state.pid,
            project_kind: state.proj?.project_kind || "",
            vanilla_slot: state.proj?.vanilla_slot ?? undefined,
            revision: state.revision || "",
            is_example: false,
          }
        : (state.pid && state.isExample && !isNewWork && resolvedRoute === "continue"
          ? {
              id: state.pid,
              name: state.proj?.profile?.name || state.pid,
              project_kind: state.proj?.project_kind || "",
              revision: state.revision || "",
              is_example: true,
            }
          : {});

      const modalInputsEdited = Boolean(
        fromModal && modalBaselineSnapshot && (
          String(cfg.goal || "").trim() !== String(modalBaselineSnapshot.goal || "").trim()
          || String(cfg.preserve || "").trim() !== String(modalBaselineSnapshot.preserve || "").trim()
        )
      );

      return {
        studio: targetStudio,
        route: resolvedRoute,
        project_mode: isNewWork || !projObj.id ? "new" : "existing",
        lang: isEn ? "en" : "zh",
        agent_mode: cfg.agent_mode,
        studio_url: targetStudioUrl,
        hd_studio_url: hdSvc.url,
        stage_studio_url: stSvc.url,
        project: projObj,
        source_reference: sourceReference,
        selection: isNewWork
          ? (sourceReference ? { fighter_key: sourceReference.fighter_key } : {})
          : {
              tab: state.pid ? tabKey : "",
              anim_id: effAnimId,
              anim_name: effAnimName,
              fighter_slot: effFighterSlot,
              aspect: tr?.aspect || (state.aspectUserPicked ? state.targetAspect : "") || "",
              frame: state.pid ? (state.activeFrame || "") : "",
              skill_slot: state.pid ? (state.activeSkillKey || "") : "",
            },
        target_locked: Boolean(state.targetLocked && !modalInputsEdited),
        target_confirmed: Boolean(!conflictBlocked && ((state.targetConfirmed && !modalInputsEdited) || (modalInputsEdited && tr?.status === "resolved"))),
        target_aspect: tr?.aspect || (state.aspectUserPicked ? state.targetAspect : "") || "",
        damage_target_mode: tr?.edit_spec?.damage_target_mode || state.damageTargetMode || "config_damage",
        approved_override_confirmed: Boolean(opts.approvedOverrideConfirmed),
        start_value_mismatch_confirmed: Boolean(state.startValueMismatchConfirmed && state.startValueMismatchConfirmed === String(cfg.goal || "").trim()),
        current_move_values: (!isNewWork && effAnimId) ? getCurrentMoveStats(effAnimId) : null,
        goal: cfg.goal,
        preserve: cfg.preserve,
        mechanics: cfg.mechanics,
        physique: cfg.physique,
        voice_plan: cfg.voice_plan,
        previous_round: previousRound,
        ...(activeRepairSpec ? { repair_spec: activeRepairSpec } : {}),
      };
    }
    window.__yyhBuildActiveTaskPayload = buildTaskRequestPayload;

    async function buildCharacterAgentTask(preset = "auto", opts = {}) {
      const payload = buildTaskRequestPayload(preset, opts);
      // C02 / C03 / C04: Cross-studio local tasks MUST call the real target studio service, NEVER Character Studio's port!
      let endpoint = "/api/v1/task/build";
      if (payload.studio === "stage") {
        const stSvc = getHostServiceInfo("stage");
        if (payload.agent_mode !== "web_chat") {
          if (!stSvc.running || !stSvc.url) {
            const err = new Error("地图工坊服务尚未启动或暂时不可用，已保留你的草稿（绝不转发到角色工坊）。请先打开地图工坊后重试。");
            err.code = "target_studio_unavailable";
            err.targetStudio = "stage";
            throw err;
          }
          endpoint = `${stSvc.url}/api/v1/task/build`;
        } else if (stSvc.running && stSvc.url) {
          endpoint = `${stSvc.url}/api/v1/task/build`;
        }
      } else if (payload.studio === "hd") {
        const hdSvc = getHostServiceInfo("hd");
        if (payload.agent_mode !== "web_chat") {
          if (!hdSvc.running || !hdSvc.url) {
            const err = new Error("高清工坊服务尚未启动或暂时不可用，已保留你的草稿（绝不写回角色工程）。请先打开高清工坊后重试。");
            err.code = "target_studio_unavailable";
            err.targetStudio = "hd";
            throw err;
          }
          endpoint = `${hdSvc.url}/api/v1/task/build`;
        } else if (hdSvc.running && hdSvc.url) {
          endpoint = `${hdSvc.url}/api/v1/task/build`;
        }
      }

      // E05: NEVER silently swallow task build failure or return a fake default prompt!
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
      if (!resp.ok || data.ok === false || !data.prompt) {
        const err = new Error(data.error || `任务构建失败 (HTTP ${resp.status})`);
        err.code = "task_build_failed";
        throw err;
      }
      return data;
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
      auto: "共创任务",
      vanilla_tuning: "原版改一招",
      vanilla_skill_mod: "原版加新招",
      vanilla: "原版加新招",
      original: "从零原创角色",
      hd_skin: "原版高清换皮",
      stage: "自定义地图",
      continue: "继续当前修改",
      section: "继续当前修改",
      skill_forge: "Skill-Forge 机制",
    };

    let currentModalPreset = "vanilla_tuning";
    let modalBaselineSnapshot = null;
    let modalPreviewPromise = null;

    function isPromptModalOpen() {
      const m = $("modalAgentPrompt");
      return Boolean(m && !m.classList.contains("hidden"));
    }

    function closeAgentPromptModal(restoreBaseline = true) {
      const m = $("modalAgentPrompt");
      if (!m) return;
      m.classList.add("hidden");
      if (restoreBaseline && modalBaselineSnapshot) {
        if ($("pcIdeaInput")) $("pcIdeaInput").value = modalBaselineSnapshot.goal || "";
        if ($("pcPreserveInput")) $("pcPreserveInput").value = modalBaselineSnapshot.preserve || "";
        if ($("pcAiEnv")) $("pcAiEnv").value = modalBaselineSnapshot.agent_mode || "local";
      }
      state.modalTextManuallyEdited = false;
      state.modalIsRepair = false;
      state.modalRepairSpec = null;
    }

    function syncModalEditsToHome(resolvedTargetAid = null) {
      if ($("pcIdeaInput") && $("ccGoalInput")) $("ccGoalInput").value = $("pcIdeaInput").value;
      if ($("pcPreserveInput") && $("ccPreserveInput")) $("ccPreserveInput").value = $("pcPreserveInput").value;
      if ($("pcAiEnv") && $("ccAgentMode")) $("ccAgentMode").value = $("pcAiEnv").value;
      if (resolvedTargetAid != null && String(resolvedTargetAid).trim() !== "") {
        const aidS = String(resolvedTargetAid);
        state.targetMoveId = aidS;
        state.targetLocked = true;
        state.targetConfirmed = true;
        if (state.proj?.animations?.[aidS] && String(state.animId) !== aidS) {
          state.animId = aidS;
          selectAnim(aidS);
        }
      }
      saveCurrentRouteDraft();
      renderCoCreateTargetSummary();
    }

    async function refreshPromptModalText() {
      const ta = $("txtAgentPromptModal");
      if (!ta) return;
      const showGenes = (currentModalPreset === "original" || currentModalPreset === "vanilla" || currentModalPreset === "vanilla_skill_mod" || currentModalPreset === "skill_forge");
      if ($("pcRowGenes")) $("pcRowGenes").classList.toggle("hidden", !showGenes);
      if ($("pcPhysiqueWrap")) $("pcPhysiqueWrap").classList.toggle("hidden", currentModalPreset !== "original");
      const reqId = ++state.taskReqSeq;
      const reqRoute = currentModalPreset;
      const reqPid = state.pid;
      const reqRev = state.revision;
      const p = (async () => {
        try {
          const res = await buildCharacterAgentTask(currentModalPreset, { fromModal: true });
          if (reqId !== state.taskReqSeq || reqPid !== state.pid || reqRev !== state.revision || reqRoute !== currentModalPreset) return;
          ta.value = res.prompt || "";
          state.lastGeneratedPromptText = res.prompt || "";
          state.modalTextManuallyEdited = false;
          state.lastBuiltTaskMeta = res.task || null;
        } catch (err) {
          if (reqId !== state.taskReqSeq) return;
          ta.value = "";
          showCoCreateError(err.message, {
            onRetry: () => refreshPromptModalText(),
            manualLabel: err.targetStudio === "stage" ? "🏯 打开地图工坊" : (err.targetStudio === "hd" ? "🎨 打开高清工坊" : ""),
            onManual: err.targetStudio
              ? () => openTargetStudioWithHandoff(err.targetStudio, {
                  goal: $("ccGoalInput")?.value || "",
                  preserve: $("ccPreserveInput")?.value || "",
                  agent_mode: $("ccAgentMode")?.value || "local",
                })
              : null,
          });
        }
      })();
      modalPreviewPromise = p;
      return p;
    }
    window.__yyhRefreshPromptModal = refreshPromptModalText;

    // Preview Modal is strictly READ-ONLY (zero saves, zero snapshots; Cancel restores unsaved modal edits!)
    function openAgentPromptModal(preset = "auto", prefill = null) {
      updatePromptSectionLabel();
      let resolved = resolveEffectiveRoute(preset);
      if (resolved === "section") resolved = "continue";
      currentModalPreset = resolved;
      const modal = $("modalAgentPrompt");
      const ta = $("txtAgentPromptModal");
      if (!modal || !ta) return;
      modalBaselineSnapshot = {
        goal: $("ccGoalInput")?.value || "",
        preserve: $("ccPreserveInput")?.value || "",
        agent_mode: $("ccAgentMode")?.value || "local",
      };
      const goalVal = prefill && prefill.goal !== undefined ? prefill.goal : modalBaselineSnapshot.goal;
      const preserveVal = prefill && prefill.preserve !== undefined ? prefill.preserve : modalBaselineSnapshot.preserve;
      const modeVal = prefill && prefill.agent_mode ? prefill.agent_mode : modalBaselineSnapshot.agent_mode;
      if ($("pcIdeaInput")) $("pcIdeaInput").value = goalVal;
      if ($("pcPreserveInput")) $("pcPreserveInput").value = preserveVal;
      if ($("pcAiEnv")) $("pcAiEnv").value = modeVal;
      modal.querySelectorAll("[data-modal-preset]").forEach((b) => {
        b.classList.toggle("active", b.dataset.modalPreset === currentModalPreset);
      });
      state.modalIsRepair = Boolean(prefill && prefill.isRepair);
      state.modalRepairSpec = (prefill && prefill.repairSpec) ? prefill.repairSpec : null;
      modal.classList.remove("hidden");
      if (prefill && typeof prefill.manualText === "string") {
        ta.value = prefill.manualText;
        if (prefill.isManualCopyFallback) {
          state.lastGeneratedPromptText = prefill.manualText;
          state.modalTextManuallyEdited = false;
        } else {
          state.modalTextManuallyEdited = true;
        }
      } else {
        refreshPromptModalText();
      }
    }

    async function copyCharacterPrompt(preset = "auto", opts = {}) {
      clearCoCreateError();
      const modalOpen = isPromptModalOpen();
      const fromModal = opts.fromModal !== undefined ? Boolean(opts.fromModal) : modalOpen;
      const effectivePreset = (fromModal && preset === "auto") ? (currentModalPreset || "auto") : preset;
      // A3: If modal preview is currently refreshing after fast typing, wait for it so outer & modal copy NEVER read stale text!
      if (fromModal && modalPreviewPromise) {
        try { await modalPreviewPromise; } catch {}
      }
      const reqId = ++state.taskReqSeq;
      const resolvedRoute = resolveEffectiveRoute(effectivePreset);
      const reqPid = state.pid;
      const reqRev = state.revision;
      const cfg = getPromptConfigOptions(fromModal);
      const isRepairCopy = Boolean(opts.isRepair || (fromModal && state.modalIsRepair));
      const activeRepairSpec = opts.repairSpec || ((fromModal && state.modalIsRepair && state.modalRepairSpec) ? state.modalRepairSpec : null);

      // 1. Check conflict / fighter-mismatch / unsupported intent BEFORE any save or snapshot (E03, A1, A2, R6-04)
      let hardConflictBlocked = false;
      let trCheck = null;
      if (!isRepairCopy && !["original", "hd_skin", "stage"].includes(resolvedRoute)) {
        trCheck = resolveCurrentTargetState(fromModal ? { goal: cfg.goal, preserve: cfg.preserve, fromModal: true } : null);
        if (
          trCheck.status === "unsupported"
          || trCheck.status === "conflict"
        ) {
          // R6-04: ANY unresolved conflict (including unconfirmed move_selection_mismatch!) MUST emit read-only
          // clarification ONLY — ZERO snapshot, ZERO write authorization, ZERO rebinding of active_intent!
          hardConflictBlocked = true;
          if (!fromModal) renderCoCreateTargetSummary();
        }
        // B05: Check intersection with previously approved_items on the same move!
        // Ask ONCE to explicitly release the old approval before sending a contradictory task or taking a snapshot.
        if (!hardConflictBlocked && !opts.approvedOverrideConfirmed && state.pid && !state.isExample) {
          const checkAid = trCheck?.resolved_move?.anim_id ?? trCheck?.requested_move?.anim_id ?? (state.animId ? Number(state.animId) : null);
          const checkAsps = trCheck?.edit_spec?.target_aspects || [];
          const appConflicts = findConflictingApprovedItems(checkAid, checkAsps);
          if (appConflicts.length > 0) {
            const confBar = $("ccApprovedConflictBar");
            const conflictNames = appConflicts.map((c) => `「${c.item}」`).join("、");
            const aspNames = checkAsps.map((a) => CC_ASPECT_LABELS[a] || a).join("、");
            if (confBar) {
              confBar.classList.remove("hidden");
              confBar.innerHTML = `
                <div>⚠️ <strong>跨轮意图变更确认</strong>：之前你曾确认 ${conflictNames}，但本轮任务要重新调整「${aspNames}」。是否解除旧认可，改为允许重新调整？</div>
                <div class="cc-inline-alert-btns">
                  <button type="button" id="btnCcConfirmReleaseApprovedTask" class="btn btn-xxs btn-primary">✅ 允许重新调整并移除旧认可</button>
                  <button type="button" id="btnCcCancelReleaseApprovedTask" class="btn btn-xxs btn-ghost">取消，暂不发送</button>
                </div>
              `;
              if ($("btnCcConfirmReleaseApprovedTask")) {
                $("btnCcConfirmReleaseApprovedTask").onclick = async () => {
                  const cSet = new Set(appConflicts.map((c) => c.item));
                  const remaining = (state.reviewState?.approved_items || []).filter((it) => !cSet.has(String(it || "").trim()));
                  await persistApprovedItemsUpdate(remaining);
                  if ($("ccPreserveInput")) {
                    const cleaned = stripAspectFromPreserveText($("ccPreserveInput").value, checkAsps);
                    $("ccPreserveInput").value = cleaned || "其他所有原版招式、物理参数和声音";
                  }
                  confBar.classList.add("hidden");
                  confBar.innerHTML = "";
                  renderCoCreateHome();
                  await copyCharacterPrompt(preset, { ...opts, approvedOverrideConfirmed: true });
                };
              }
              if ($("btnCcCancelReleaseApprovedTask")) {
                $("btnCcCancelReleaseApprovedTask").onclick = () => {
                  confBar.classList.add("hidden");
                  confBar.innerHTML = "";
                  toast("已取消，保留原有认可项，未发送任务");
                };
              }
            }
            toast("⚠️ 本轮目标与先前认可项冲突，请先确认是否解除旧认可", "err");
            return { ok: false, blocked: true, error: "approved_item_conflict", conflicts: appConflicts };
          }
        }
      }

      // 2. For writable character project tasks: validate dirty save (409 aborts!) and create/dedup auto-snapshot (failure aborts!) (E05, A1)
      // CRITICAL (A1): NEVER save or create a snapshot on `mod_yusuke_vanilla` when conflict/mismatch/unsupported blocks writing!
      const isWritableCharTask = (
        !hardConflictBlocked
        && !["stage", "hd_skin"].includes(resolvedRoute)
        && !(resolvedRoute === "original" && (!state.pid || isVanillaMod() || state.isExample))
        && Boolean(state.pid)
        && !state.isExample
        && !opts.skipAutoSnapshot
      );

      if (isWritableCharTask) {
        if (state.dirty || state.pixDirty) {
          const saved = await saveProject({ skipAudit: true });
          if (!saved) {
            const msg = "保存当前修改遇到冲突或失败，已中止复制可写任务（你的界面草稿已保留，未覆盖磁盘）。";
            showCoCreateError(msg, { onRetry: () => copyCharacterPrompt(preset, opts) });
            return { ok: false, blocked: true, error: "save_failed_or_conflict", message: msg };
          }
        }
        // Snapshot dedup: reuse existing `before_agent` snapshot if it already matches current `state.revision`!
        const hasDupSnap = (state.snapshots || []).some(
          (s) => s.source === "before_agent" && s.revision && s.revision === state.revision
        );
        if (!hasDupSnap) {
          try {
            const snapResp = await apiPost(`/api/v1/projects/${encodeURIComponent(state.pid)}/snapshots`, {
              label: `发任务前自动快照 (${state.revision || "cur"})`,
              source: "before_agent",
            });
            if (reqId !== state.taskReqSeq || state.pid !== reqPid) {
              return { ok: false, stale: true, error: "stale_request" };
            }
            state.snapshots = snapResp.snapshots || state.snapshots;
            renderCoCreateSnapshots();
          } catch (snapErr) {
            const msg = `发任务前自动保存快照失败（${snapErr.message}），已暂停发任务，未覆盖草稿。`;
            showCoCreateError(msg, { onRetry: () => copyCharacterPrompt(preset, opts) });
            toast("⚠️ " + msg, "err");
            return { ok: false, blocked: true, error: "snapshot_failed", message: msg };
          }
        }
      }

      // 3. Build task from real target studio service (NEVER fallback to fake default prompt on error!)
      let txt = "";
      let res = null;
      const modalManualTxt = (fromModal && state.modalTextManuallyEdited)
        ? ($("txtAgentPromptModal")?.value || "").trim()
        : "";
      const isUserManualPromptEdit = Boolean(
        !isRepairCopy
        && !opts.isManualCopyRetry
        && (
          (fromModal && state.modalTextManuallyEdited && modalManualTxt && modalManualTxt !== String(state.lastGeneratedPromptText || "").trim())
          || (typeof opts.overrideText === "string" && opts.overrideText.trim() && state.modalTextManuallyEdited && opts.overrideText.trim() !== String(state.lastGeneratedPromptText || "").trim())
        )
      );

      // P0-1 (R6-01): Build the SINGLE authoritative structured intent directly from the ACTUAL submitted inputs
      // (reading modal inputs when `fromModal === true`, NEVER stale Home inputs!).
      const submittedIntent = (!hardConflictBlocked && !isRepairCopy && !isUserManualPromptEdit)
        ? buildConfirmedAcceptanceIntent({ goal: cfg.goal, preserve: cfg.preserve, fromModal })
        : null;

      if (typeof opts.overrideText === "string" && opts.overrideText.trim()) {
        txt = opts.overrideText;
        res = { ok: true, prompt: txt, task: state.lastBuiltTaskMeta || { route: resolvedRoute } };
      } else if (modalManualTxt) {
        txt = modalManualTxt;
        res = { ok: true, prompt: txt, task: state.lastBuiltTaskMeta || { route: resolvedRoute } };
      } else {
        try {
          res = await buildCharacterAgentTask(effectivePreset, { ...opts, fromModal, repairSpec: activeRepairSpec });
        } catch (buildErr) {
          if (reqId !== state.taskReqSeq) return { ok: false, stale: true, error: "stale_request" };
          showCoCreateError(buildErr.message, {
            onRetry: () => copyCharacterPrompt(preset, opts),
            manualLabel: buildErr.targetStudio === "stage" ? "🏯 打开地图工坊" : (errLabelForStudio(buildErr.targetStudio)),
            onManual: buildErr.targetStudio
              ? () => openTargetStudioWithHandoff(buildErr.targetStudio, {
                  goal: cfg.goal,
                  preserve: cfg.preserve,
                  agent_mode: cfg.agent_mode,
                })
              : null,
          });
          toast("⚠️ " + buildErr.message, "err");
          return { ok: false, blocked: true, error: buildErr.code || "task_build_failed", message: buildErr.message };
        }
        if (reqId !== state.taskReqSeq || (reqPid && state.pid !== reqPid) || (!fromModal && reqRouteMismatch(resolvedRoute, effectivePreset))) {
          return { ok: false, stale: true, error: "stale_request" };
        }
        txt = res.prompt || "";
        state.lastGeneratedPromptText = txt;
        if (res?.task?.writable === false) hardConflictBlocked = true;
      }

      // 4. Write to clipboard — if BOTH clipboard mechanisms fail, show manual-copy modal & NEVER say "已复制"! (E05, R6-03b)
      const copied = await copyTextSafe(txt);
      const resolved = res?.task?.route || resolvedRoute;
      const lbl = hardConflictBlocked
        ? "澄清建议（只读·未授权写入）"
        : (isUserManualPromptEdit ? "手工自由文本（未绑定自动验收目标）" : (PROMPT_LABELS[resolved] || "共创任务"));
      const revShown = hardConflictBlocked ? "" : (res?.task?.project?.revision || (isWritableCharTask ? state.revision : ""));

      if (!copied) {
        if ($("ccReceiptBanner")) $("ccReceiptBanner").classList.add("hidden");
        const clipMsg = "系统剪贴板被拒绝（尚未复制成功），已在弹窗中展开完整任务供手动复制。";
        showCoCreateError(clipMsg, {
          onRetry: () => copyCharacterPrompt(preset, {
            ...opts,
            fromModal,
            skipAutoSnapshot: true,
            isManualCopyRetry: !isUserManualPromptEdit,
            overrideText: txt,
          }),
        });
        openAgentPromptModal(resolved, {
          manualText: txt,
          isManualCopyFallback: !isUserManualPromptEdit,
          goal: cfg.goal,
          preserve: cfg.preserve,
          agent_mode: cfg.agent_mode,
          isRepair: isRepairCopy,
          repairSpec: activeRepairSpec,
        });
        toast("⚠️ " + clipMsg, "err");
        return { ok: true, prompt: txt, copied: false, manual_copy_available: true, task: res?.task || null };
      }

      const canBindProjectIntent = Boolean(
        !hardConflictBlocked
        && !["stage", "hd_skin"].includes(resolvedRoute)
        && !(resolvedRoute === "original" && (!state.pid || isVanillaMod() || state.isExample))
        && state.pid
        && !state.isExample
      );
      let boundIntent = null;
      if (canBindProjectIntent) {
        state.lastCopiedRevision = state.revision;
        if (isUserManualPromptEdit) {
          // P0-1 (R6-03c): NEVER silently keep an old structured intent when user manually rewrote the full prompt text!
          boundIntent = await persistConfirmedIntent(null, false, {
            unboundManualPrompt: true,
            note: "手工自由文本，未绑定自动验收目标",
            manualPromptExcerpt: txt,
          });
        } else {
          if (fromModal && !isRepairCopy) {
            syncModalEditsToHome(submittedIntent?.target_anim_id ?? null);
          }
          if (isRepairCopy) {
            boundIntent = await persistConfirmedIntent(
              state.reviewState?.active_intent || buildConfirmedAcceptanceIntent(),
              false,
              { forceNewRound: false, preserveFrozenBaseline: true }
            );
          } else if (submittedIntent) {
            boundIntent = await persistConfirmedIntent(submittedIntent, false, {
              forceNewRound: true,
              preserveFrozenBaseline: false,
            });
          }
        }
        renderCoCreateTargetSummary();
        renderCoCreateCompareBrief();
        if (state.lastAcceptance) renderAcceptanceSummary(state.lastAcceptance);
      }
      if ($("ccReceiptBanner") && $("ccReceiptText")) {
        if (hardConflictBlocked) {
          $("ccReceiptText").textContent = `⚠️ 目标存在冲突，仅复制了只读澄清提示（未创建快照、禁止写入当前工程）。请先在上方目标卡解决冲突。`;
        } else if (isUserManualPromptEdit) {
          $("ccReceiptText").textContent = `⚠️ 已复制手工改写的自由文本（未绑定自动验收目标，已解除旧目标绑定）。如需自动核对数值，请改在「想改什么」输入框修改后重新生成。`;
        } else {
          const revPart = revShown ? `（基准版本 ${revShown}）` : "";
          $("ccReceiptText").textContent = `📋 已复制「${lbl}」任务${revPart}，等待外部 Agent 返回或写回改动。`;
        }
        $("ccReceiptBanner").classList.remove("hidden");
      }
      toast(
        hardConflictBlocked
          ? "⚠️ 检测到冲突：仅复制了只读澄清提示，未授权写入旧工程"
          : (isUserManualPromptEdit
            ? "⚠️ 已复制手工自由文本（未绑定自动验收目标）"
            : `📋 已复制「${lbl}」任务（等待外部 Agent 返回结果）`),
        (hardConflictBlocked || isUserManualPromptEdit) ? "err" : "ok"
      );
      const topBtn = $("btnTopCopyPrompt");
      if (topBtn) {
        topBtn.classList.add("copied");
        topBtn.textContent = hardConflictBlocked ? "⚠️ 已复制澄清" : (isUserManualPromptEdit ? "⚠️ 已复制自由文本" : "✅ 已复制任务");
        clearTimeout(topBtn._t);
        topBtn._t = setTimeout(() => {
          topBtn.classList.remove("copied");
          topBtn.textContent = "🤖 复制提示词";
        }, 1800);
      }
      return {
        ok: true,
        prompt: txt,
        copied: true,
        writable: !hardConflictBlocked,
        unbound_manual_prompt: isUserManualPromptEdit,
        intent: boundIntent,
        task: res?.task || null,
      };
    }

    function errLabelForStudio(st) {
      return st === "hd" ? "🎨 打开高清工坊" : (st === "stage" ? "🏯 打开地图工坊" : "");
    }

    function reqRouteMismatch(resolvedRoute, preset) {
      return preset === "auto" && state.ccRoute && state.ccRoute !== resolvedRoute;
    }

    // Unified hook for Electron Launcher topbar Copy Prompt button (E02 & A3: respects live Preview Modal when open!)
    window.__yyhCopyActiveTask = (opts = {}) => {
      const useModal = opts.fromModal !== undefined ? Boolean(opts.fromModal) : isPromptModalOpen();
      return copyCharacterPrompt(useModal ? (currentModalPreset || "auto") : "auto", { ...opts, fromModal: useModal });
    };
    window.__yyhOpenAgentPromptModal = (preset = "auto", prefill = null) => openAgentPromptModal(preset, prefill);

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
        // Uses the EXACT same unified draft (or visible modal preview when open!) as Home Copy & Electron Launcher (E02, A3)!
        const useModal = isPromptModalOpen();
        copyCharacterPrompt(useModal ? (currentModalPreset || "auto") : "auto", { fromModal: useModal });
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
          else copyCharacterPrompt(p, { fromModal: false });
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
            closeAgentPromptModal(true);
          }
          if ($("modalSaveConflict") && !$("modalSaveConflict").classList.contains("hidden")) {
            $("modalSaveConflict").classList.add("hidden");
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
          refreshPromptModalText();
        };
      });
      // Optional mechanic chips: allow 0, 1, or 2 active (NEVER force >=1!)
      modalPrompt.querySelectorAll("#pcGeneChips .pc-chip").forEach((chip) => {
        chip.onclick = () => {
          const active = modalPrompt.querySelectorAll("#pcGeneChips .pc-chip.active");
          if (chip.classList.contains("active")) {
            chip.classList.remove("active");
          } else {
            if (active.length >= 2) active[0].classList.remove("active");
            chip.classList.add("active");
          }
          refreshPromptModalText();
        };
      });
      ["pcAiEnv", "pcPhysique", "pcVoicePlan"].forEach((id) => {
        if ($(id)) $(id).onchange = refreshPromptModalText;
      });
      if ($("pcIdeaInput")) {
        $("pcIdeaInput").oninput = () => {
          if (state.modalIsRepair) { state.modalRepairSpec = null; state.modalIsRepair = false; }
          refreshPromptModalText();
        };
      }
      if ($("pcPreserveInput")) {
        $("pcPreserveInput").oninput = () => {
          if (state.modalIsRepair) { state.modalRepairSpec = null; state.modalIsRepair = false; }
          refreshPromptModalText();
        };
      }
      if ($("txtAgentPromptModal")) {
        $("txtAgentPromptModal").oninput = () => {
          const curVal = ($("txtAgentPromptModal")?.value || "").trim();
          state.modalTextManuallyEdited = (curVal !== String(state.lastGeneratedPromptText || "").trim());
        };
      }
      if ($("btnCloseAgentPrompt")) $("btnCloseAgentPrompt").onclick = () => closeAgentPromptModal(true);
      modalPrompt.onclick = (e) => { if (e.target === modalPrompt) closeAgentPromptModal(true); };
      if ($("btnCopyAgentPromptModal")) {
        $("btnCopyAgentPromptModal").onclick = async () => {
          if (modalPreviewPromise) {
            try { await modalPreviewPromise; } catch {}
          }
          const txt = ($("txtAgentPromptModal")?.value || "").trim();
          if (!txt) {
            toast("当前没有可复制的有效任务文本", "err");
            return;
          }
          const isRepModal = Boolean(state.modalIsRepair);
          const repSpecModal = state.modalRepairSpec || null;
          const isManualDiff = Boolean(state.modalTextManuallyEdited && txt !== String(state.lastGeneratedPromptText || "").trim());
          const res = await copyCharacterPrompt(currentModalPreset, {
            fromModal: true,
            isRepair: isRepModal,
            repairSpec: repSpecModal,
            overrideText: isManualDiff ? txt : undefined,
          });
          if (res?.copied) {
            state.modalIsRepair = false;
            state.modalRepairSpec = null;
            closeAgentPromptModal(false);
          }
        };
      }
    }
    if ($("btnOpenCoCreateWizard")) $("btnOpenCoCreateWizard").onclick = () => openAgentPromptModal("auto");

    // --- Co-Creation Starter Home & View Toggle ---
    let initView = "cocreate";
    try {
      const sv = localStorage.getItem("yyh_char_studio_view");
      if (sv === "editor" || sv === "cocreate") initView = sv;
    } catch {}
    setStudioViewMode(initView, false);

    if ($("btnOpenExpertEditor")) $("btnOpenExpertEditor").onclick = () => setStudioViewMode("editor");
    if ($("btnCcDiy")) {
      $("btnCcDiy").onclick = async () => {
        const r = state.ccRoute || "vanilla_tuning";
        if (r === "stage") {
          openTargetStudioWithHandoff("stage", { goal: $("ccGoalInput")?.value || "", preserve: $("ccPreserveInput")?.value || "" });
          return;
        }
        if (r === "hd_skin") {
          openTargetStudioWithHandoff("hd", { goal: $("ccGoalInput")?.value || "", preserve: $("ccPreserveInput")?.value || "" });
          return;
        }
        if (r === "original" && (!state.pid || isVanillaMod() || state.isExample)) {
          openNewModal("original");
          return;
        }
        if (!state.pid || state.isExample) {
          const tr = resolveCurrentTargetState();
          if (tr.status === "resolved" && tr.fighter && tr.resolved_move) {
            const created = await quickCreateDraftForTarget();
            if (!created) return;
          } else {
            openNewModal("vanilla");
            return;
          }
        } else if (state.targetMoveId && state.proj?.animations?.[state.targetMoveId]) {
          selectAnim(state.targetMoveId);
        }
        setStudioViewMode("editor");
      };
    }
    if ($("btnToggleCoCreateView")) {
      $("btnToggleCoCreateView").onclick = () => setStudioViewMode(state.viewMode === "cocreate" ? "editor" : "cocreate");
    }
    document.querySelectorAll("#ccRoutePills .cc-route-btn").forEach((b) => {
      b.onclick = () => switchCoCreateRoute(b.dataset.ccRoute || "vanilla_tuning");
    });
    if ($("ccGoalInput")) {
      $("ccGoalInput").oninput = () => {
        state.targetConfirmed = false;
        state.aspectUserPicked = false;
        state.startValueMismatchConfirmed = "";
        if (state.pendingRound2Spec) state.pendingRound2Spec.for_current_goal = false;
        if ($("ccRestoreArchiveBanner")) $("ccRestoreArchiveBanner").classList.add("hidden");
        saveCurrentRouteDraft();
        renderCoCreateTargetSummary();
        renderCoCreateCompareBrief();
        updateCreationStepper();
      };
    }
    if ($("ccPreserveInput")) {
      $("ccPreserveInput").oninput = () => {
        state.targetConfirmed = false;
        saveCurrentRouteDraft();
        renderCoCreateTargetSummary();
        renderCoCreateCompareBrief();
      };
    }
    if ($("ccAgentMode")) {
      $("ccAgentMode").onchange = () => {
        saveCurrentRouteDraft();
        clearCoCreateError();
      };
    }
    if ($("ccTargetFighter")) {
      $("ccTargetFighter").onchange = (e) => {
        state.targetFighterSlot = e.target.value !== "" ? Number(e.target.value) : null;
        saveCurrentRouteDraft();
        renderCoCreateTargetSummary();
      };
    }
    if ($("ccTargetMove")) {
      $("ccTargetMove").onchange = (e) => {
        state.targetMoveId = e.target.value || "";
        state.targetLocked = Boolean(state.targetMoveId);
        state.targetConfirmed = Boolean(state.targetMoveId);
        if (state.targetMoveId && state.pid && state.proj?.animations?.[state.targetMoveId]) {
          selectAnim(state.targetMoveId);
        } else if (state.targetMoveId) {
          state.animId = state.targetMoveId;
        }
        saveCurrentRouteDraft();
        renderCoCreateTargetSummary();
        updateCreationStepper();
      };
    }
    if ($("ccTargetAspect")) {
      $("ccTargetAspect").onchange = (e) => {
        state.targetAspect = e.target.value || "";
        state.aspectUserPicked = Boolean(state.targetAspect);
        saveCurrentRouteDraft();
        renderCoCreateTargetSummary();
      };
    }
    if ($("ccDamageModeSelect")) {
      $("ccDamageModeSelect").onchange = (e) => {
        state.damageTargetMode = e.target.value === "runtime_hp_drop" ? "runtime_hp_drop" : "config_damage";
        renderCoCreateTargetSummary();
        persistConfirmedIntent();
      };
    }
    if ($("btnCcQuickDraft")) $("btnCcQuickDraft").onclick = () => quickCreateDraftForTarget();
    if ($("btnCcRetryAction")) {
      $("btnCcRetryAction").onclick = () => {
        if (typeof state.lastRetryAction === "function") state.lastRetryAction();
      };
    }
    if ($("btnCcCopyTask")) $("btnCcCopyTask").onclick = () => copyCharacterPrompt("auto", { fromModal: false });
    if ($("btnCcPreviewTask")) {
      $("btnCcPreviewTask").onclick = () => openAgentPromptModal("auto");
    }
    if ($("btnCcCheckUpdate")) $("btnCcCheckUpdate").onclick = () => checkExternalRevisionSync();
    if ($("btnCcPlaytest")) $("btnCcPlaytest").onclick = () => doPlaytest("training");
    if ($("btnCcApprove")) $("btnCcApprove").onclick = () => submitRoundFeedback("approved").catch((e) => toast(e.message, "err"));
    if ($("btnCcNeedsRefine")) $("btnCcNeedsRefine").onclick = () => submitRoundFeedback("needs_changes").catch((e) => toast(e.message, "err"));
    if ($("ccFeedbackInput")) {
      $("ccFeedbackInput").oninput = () => {
        state.feedbackRelativeChoice = "";
        refreshFeedbackDisambiguation();
      };
    }
    document.querySelectorAll("#ccFeedbackTags .cc-tag-btn").forEach((b) => {
      b.onclick = () => {
        const inp = $("ccFeedbackInput");
        if (!inp) return;
        const t = b.dataset.fbTag || "";
        state.feedbackRelativeChoice = "";
        inp.value = inp.value.trim() ? `${inp.value.trim()}；${t}` : t;
        inp.focus();
        refreshFeedbackDisambiguation();
      };
    });
    if ($("btnCcSaveSnap")) $("btnCcSaveSnap").onclick = () => saveSnapshotNow().catch((e) => toast(e.message, "err"));
    if ($("btnSaveSnapshotTop")) $("btnSaveSnapshotTop").onclick = () => saveSnapshotNow().catch((e) => toast(e.message, "err"));
    if ($("btnCcNewWork")) {
      $("btnCcNewWork").onclick = () => {
        const r = state.ccRoute || "vanilla_tuning";
        if (r === "stage") {
          const ok = openTargetStudioWithHandoff("stage", {
            goal: $("ccGoalInput")?.value || "",
            preserve: $("ccPreserveInput")?.value || "",
            agent_mode: $("ccAgentMode")?.value || "local",
          });
          if (!ok) {
            showCoCreateError("地图工坊尚未启动，请从左侧栏打开「地图工坊」新建地图（你的草稿已保留）。", {});
          }
          return;
        }
        if (r === "hd_skin") {
          const ok = openTargetStudioWithHandoff("hd", {
            goal: $("ccGoalInput")?.value || "",
            preserve: $("ccPreserveInput")?.value || "",
            agent_mode: $("ccAgentMode")?.value || "local",
          });
          if (!ok) {
            showCoCreateError("高清工坊尚未启动，请从左侧栏打开「高清工坊」新建高清包（你的草稿已保留）。", {});
          }
          return;
        }
        if (r === "original") {
          openNewModal("original");
          return;
        }
        openNewModal("vanilla");
      };
    }

    // --- External Update Banner Handlers ---
    if ($("btnExtReload")) {
      $("btnExtReload").onclick = () => loadProject(state.pid, { preserveSelection: true });
    }
    if ($("btnExtViewDiff")) {
      $("btnExtViewDiff").onclick = () => {
        refreshAnimComparison();
        toast("已在动画区和共创页刷新本轮前后对比");
      };
    }
    if ($("btnExtDismiss")) {
      $("btnExtDismiss").onclick = () => $("externalUpdateBanner")?.classList.add("hidden");
    }

    // --- HTTP 409 Save Conflict Modal Handlers (SAVE02) ---
    if ($("btnConflictCancel")) {
      $("btnConflictCancel").onclick = () => {
        // Keep UI draft & dirty state completely intact!
        $("modalSaveConflict")?.classList.add("hidden");
        toast("已取消覆盖，你的界面草稿完整保留");
      };
    }
    if ($("btnConflictUseServer")) {
      $("btnConflictUseServer").onclick = async () => {
        $("modalSaveConflict")?.classList.add("hidden");
        await loadProject(state.pid, { preserveSelection: true });
        toast("已载入磁盘最新版本");
      };
    }
    if ($("btnConflictUseMine")) {
      $("btnConflictUseMine").onclick = async () => {
        const curServerRev = state.pendingConflict?.data?.current_revision || "";
        $("modalSaveConflict")?.classList.add("hidden");
        await saveProject({ forceOverwrite: true, expectedRevision: curServerRev });
      };
    }
    if ($("btnConflictSaveCopy")) {
      $("btnConflictSaveCopy").onclick = async () => {
        const draftProj = deepClone(state.proj);
        const copyId = `${state.pid}_copy_${Math.floor(Date.now() / 1000) % 10000}`;
        try {
          await apiPost("/api/projects/create", {
            id: copyId,
            name: `${draftProj.profile?.name || state.pid} (副本)`,
            kanji: draftProj.profile?.kanji || "副本",
            clone_from: state.pid,
          });
          await apiPost(`/api/projects/${encodeURIComponent(copyId)}/save`, {
            profile: draftProj.profile,
            palettes: draftProj.palettes,
            slot_to_frame: draftProj.slot_to_frame,
            frames_meta: draftProj.frames_meta,
            animations: draftProj.animations,
            hitboxes: draftProj.hitboxes,
            skills: draftProj.skills,
            fx_config: draftProj.fx_config,
            voices: draftProj.voices,
          });
          $("modalSaveConflict")?.classList.add("hidden");
          await refreshProjectList();
          await loadProject(copyId);
          toast(`已将你的草稿另存为副本：${copyId}`);
        } catch (err) {
          toast("另存副本失败: " + err.message, "err");
        }
      };
    }

    // Auto-check external revision on focus / visibility return
    window.addEventListener("focus", () => { checkExternalRevisionSync(); });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") checkExternalRevisionSync();
    });

    // Beginner / Expert View Mode Toggle (hides hex/ROM internal clutter in Beginner Mode)
    const applyBeginnerMode = (isBeginner) => {
      document.body.classList.toggle("beginner-mode", Boolean(isBeginner));
      const btn = $("btnBeginnerMode");
      if (btn) btn.textContent = isBeginner ? "🌱 新手视图" : "🔧 专家视图";
      try { localStorage.setItem("yyh_char_studio_beginner", isBeginner ? "1" : "0"); } catch {}
    };
    let initBeginner = true;
    try {
      const saved = localStorage.getItem("yyh_char_studio_beginner");
      if (saved === "0") initBeginner = false;
    } catch {}
    applyBeginnerMode(initBeginner);
    if ($("btnBeginnerMode")) {
      $("btnBeginnerMode").onclick = () => {
        const next = !document.body.classList.contains("beginner-mode");
        applyBeginnerMode(next);
        toast(next ? "🌱 已切换至新手引导视图（隐藏底层十六进制字节）" : "🔧 已切换至专家视图（显示全部 Treasure 底层字段）");
      };
    }

    // 5-Stage Honest Creation Stepper Navigation
    document.querySelectorAll("#creationStepper .cs-step").forEach((b) => {
      b.onclick = () => {
        if (b.dataset.gotoView === "cocreate") {
          setStudioViewMode("cocreate");
          return;
        }
        setStudioViewMode("editor");
        const t = b.dataset.gotoTab;
        const dock = document.querySelector(`.dock-btn[data-tab="${t}"]`);
        if (dock) dock.click();
      };
    });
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
    const populateStarterTemplates = () => {
      const sel = $("newProjTemplate");
      const list = state.meta?.starter_templates;
      if (!sel || !Array.isArray(list) || !list.length) return;
      sel.innerHTML = "";
      for (const tpl of list) {
        const opt = document.createElement("option");
        opt.value = tpl.id;
        opt.textContent = tpl.name;
        opt.title = tpl.desc || "";
        sel.appendChild(opt);
      }
      sel.value = list[0].id;
    };
    const setNewProjMode = (mode) => {
      const m = (mode === "vanilla" || mode === "hd_skin") ? mode : "original";
      state.newProjMode = m;
      const isVan = m === "vanilla";
      const isHd = m === "hd_skin";
      if ($("btnModeOriginal")) $("btnModeOriginal").classList.toggle("active", m === "original");
      if ($("btnModeVanilla")) $("btnModeVanilla").classList.toggle("active", isVan);
      if ($("btnModeHdSkin")) $("btnModeHdSkin").classList.toggle("active", isHd);
      if ($("newProjVanillaFields")) $("newProjVanillaFields").classList.toggle("hidden", !isVan);
      if ($("newProjHdSkinFields")) $("newProjHdSkinFields").classList.toggle("hidden", !isHd);
      if ($("newProjCommonFields")) $("newProjCommonFields").classList.toggle("hidden", isHd);
      if ($("newProjOriginalFields")) $("newProjOriginalFields").classList.toggle("hidden", isVan || isHd);
      if ($("btnConfirmNewProj")) $("btnConfirmNewProj").classList.toggle("hidden", isHd);
      if ($("newProjModalTitle")) {
        $("newProjModalTitle").textContent = isHd
          ? "✨ 原版角色高清换皮 / 性转（最简单 10 分钟路线）"
          : isVan
            ? "⚔️ 从本机 ROM 载入原版角色技能 Mod（0 画图）"
            : "🔥 新建原创角色工程（推荐精简 4 招特色骨架）";
      }
      if (isVan) {
        populateVanillaFighterSelect();
        autoFillVanillaDefaults();
      } else if (m === "original") {
        populateStarterTemplates();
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
    if ($("btnModeHdSkin")) $("btnModeHdSkin").onclick = () => setNewProjMode("hd_skin");
    if ($("btnJumpHdStudioFromModal")) {
      $("btnJumpHdStudioFromModal").onclick = () => {
        window.open("http://127.0.0.1:19960/", "_blank");
        toast("🎨 已打开 YYH 高清工坊 (19960)，如未启动请先在启动器左侧点「高清工坊」或运行 启动_高清工坊.bat", "ok");
      };
    }
    if ($("btnCopyHdSkinPromptFromModal")) {
      $("btnCopyHdSkinPromptFromModal").onclick = () => {
        $("modalNewProj").classList.add("hidden");
        copyCharacterPrompt("hd_skin");
      };
    }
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

    // Hitbox inspector bindings (B01: auto-isolate shared hitbox slots before mutating!)
    $("inpHbMetaSlot").oninput = async () => {
      const hb = ensureEditableHbForCurrentAnim("修改精灵槽");
      if (!hb) return;
      const maxMeta = Math.max(155, (state.vanillaInfo?.n_meta || 156) - 1);
      hb.meta_slot = Math.max(0, Math.min(maxMeta, parseInt($("inpHbMetaSlot").value, 10) || 0));
      await ensureFramePixels(frameNameForHbSlot(currentKf().hb_slot));
      markDirty(true);
      renderKeyframeStrip(); drawAnimCanvas();
    };
    const ensureAtkHdr = (hb) => hb.attack_hdr || (hb.attack_hdr = { damage: 8, chip_stun: 3, hit_prop: 0x0c, hit_flag: 0x10 });
    $("inpAtkDmg").oninput = () => {
      const val = Math.max(0, Math.min(223, parseInt($("inpAtkDmg").value, 10) || 0));
      const hb = ensureEditableHbForCurrentAnim("修改伤害");
      if (!hb) return;
      ensureAtkHdr(hb).damage = val;
      markDirty(true);
      renderFrameMeter();
    };
    $("inpAtkChip").oninput = () => {
      const val = Math.max(0, Math.min(127, parseInt($("inpAtkChip").value, 10) || 0));
      const hb = ensureEditableHbForCurrentAnim("修改削血/眩晕");
      if (!hb) return;
      ensureAtkHdr(hb).chip_stun = val;
      markDirty(true);
    };
    $("inpAtkProp").onchange = () => {
      const hb = ensureEditableHbForCurrentAnim("修改命中属性");
      if (!hb) return;
      ensureAtkHdr(hb).hit_prop = parseByte($("inpAtkProp").value, 0x0c);
      $("inpAtkProp").value = hex2(hb.attack_hdr.hit_prop);
      markDirty(true);
    };
    $("inpAtkFlag").onchange = () => {
      const hb = ensureEditableHbForCurrentAnim("修改硬直标志");
      if (!hb) return;
      ensureAtkHdr(hb).hit_flag = parseByte($("inpAtkFlag").value, 0x10);
      $("inpAtkFlag").value = hex2(hb.attack_hdr.hit_flag);
      markDirty(true);
    };

    $("btnAddAtkBox").onclick = () => {
      const hb = ensureEditableHbForCurrentAnim("新增攻击框"); if (!hb) return;
      hb.attack_boxes = hb.attack_boxes || [];
      ensureAtkHdr(hb);
      if (hb.attack_hdr.damage === 0) hb.attack_hdr.damage = 10;
      hb.attack_boxes.push({ cx: 22, cy: -38, hw: 16, hh: 10 });
      state.selectedBox = { type: "attack", idx: hb.attack_boxes.length - 1 };
      markDirty(true);
      syncKeyframeInspector(); renderFrameMeter(); renderKeyframeStrip(); drawAnimCanvas();
    };
    $("btnAddHrtBox").onclick = () => {
      const hb = ensureEditableHbForCurrentAnim("新增受击框"); if (!hb) return;
      hb.hurtboxes = hb.hurtboxes || [];
      hb.hurtboxes.push({ cx: 0, cy: -34, hw: 10, hh: 14 });
      state.selectedBox = { type: "hurt", idx: hb.hurtboxes.length - 1 };
      markDirty(true);
      renderBoxList(); drawAnimCanvas();
    };
    $("btnAddGrdBox").onclick = () => {
      const hb = ensureEditableHbForCurrentAnim("新增防御框"); if (!hb) return;
      hb.guard_boxes = hb.guard_boxes || [];
      hb.guard_boxes.push({ cx: 24, cy: -38, hw: 20, hh: 14 });
      state.selectedBox = { type: "guard", idx: hb.guard_boxes.length - 1 };
      markDirty(true);
      renderBoxList(); drawAnimCanvas();
    };
    $("btnTogglePsh").onclick = () => {
      const hb = ensureEditableHbForCurrentAnim("切换推挤框"); if (!hb) return;
      hb.pushbox = hb.pushbox ? null : { cx: 0, cy: -14, hw: 9, hh: 26 };
      state.selectedBox = hb.pushbox ? { type: "push", idx: 0 } : null;
      markDirty(true);
      renderBoxList(); drawAnimCanvas();
    };
    $("btnDelSelBox").onclick = () => {
      const hb = ensureEditableHbForCurrentAnim("删除判定框"); if (!hb || !state.selectedBox) return;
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
        const hb = ensureEditableHbForCurrentAnim("调整判定框尺寸");
        if (!hb) return;
        const box = getBoxObj(hb, state.selectedBox);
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
            preset: $("impPresetSelect")?.value || ($("impAiPreset")?.checked ? "treasure_1994" : "standard"),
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
    if (m && !m.classList.contains("hidden") && window.__yyhRefreshPromptModal) {
      window.__yyhRefreshPromptModal();
    }
    try { drawAnimCanvas(); } catch {}
  });

  bindEvents();
  requestAnimationFrame(animLoop);
  boot();
})();
