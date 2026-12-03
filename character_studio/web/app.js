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
    officialRom: null,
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
      opt.textContent = `${p.name} (${p.n_frames}帧)`;
      sel.appendChild(opt);
    }
    if (state.pid) sel.value = state.pid;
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
    state.voiceSummary = res.voice_summary || null;
    state.voiceReport = null;
    stopVoicePlayback();
    state.pixelCache.clear();
    state.pixUndo = [];
    state.selectedBox = null;
    markDirty(false);
    $("projectSelect").value = pid;

    updateBankMeter();
    renderProfileTab();
    renderAnimList();
    // Pick 128 (5A Jab) if available so Hitbox/Hurtbox studio immediately shines!
    const defaultAnim = state.proj.animations["128"] ? "128" : Object.keys(state.proj.animations)[0] || "0";
    await selectAnim(defaultAnim);

    renderSpriteGrid();
    const firstFr = state.framesInfo.find((f) => f.name === "idle_1")?.name || state.framesInfo[0]?.name || "idle_1";
    await selectSpriteFrame(firstFr);

    renderPaletteTab();
    renderSkillsTab();
    await loadVoicesReport();
    renderBuildReport();
    const sheetLnk = $("lnkRenderSheet");
    if (sheetLnk) sheetLnk.href = `/api/v1/projects/${encodeURIComponent(pid)}/render-sheet?pal=p1`;
    toast(`已载入工程：${state.proj.profile.name}`);
  }

  function updateBankMeter() {
    const pct = Math.min(100, (state.totalTiles / 4096) * 100);
    const kb = (state.totalTiles * 32 / 1024).toFixed(1);
    $("bankMeterText").textContent = `${state.totalTiles} / 4096 t (${kb}KB)`;
    const fill = $("bankMeterFill");
    fill.style.width = pct.toFixed(1) + "%";
    fill.className = "meter-fill" + (pct > 95 ? " over" : pct > 82 ? " warn" : "");
  }

  async function saveProject() {
    if (!state.pid || !state.proj) return;
    if (state.pixDirty) await saveActiveFramePixels();
    await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/save`, {
      profile: state.proj.profile,
      palettes: state.proj.palettes,
      slot_to_frame: state.proj.slot_to_frame,
      frames_meta: state.proj.frames_meta,
      animations: state.proj.animations,
      hitboxes: state.proj.hitboxes,
      skills: state.proj.skills,
      voices: state.proj.voices,
    });
    markDirty(false);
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

  function boxToCanvasRect(box, zoom, flipH) {
    const cx = CENTER_X + (flipH ? -box.cx : box.cx);
    const cy = GROUND_Y + box.cy;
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
  }

  function pushPixUndo() {
    const arr = state.pixelCache.get(state.activeFrame);
    if (!arr) return;
    state.pixUndo.push(new Uint8Array(arr));
    if (state.pixUndo.length > 25) state.pixUndo.shift();
  }

  function applyPixelAt(ev) {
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
  // TAB 4: DATA-DRIVEN SPECIAL MOVES BUILDER
  // ===========================================================================
  const SKILL_SCHEMA = [
    {
      key: "rush_combo",
      title: "① 连打突进技 (Rush Combo)",
      input: "连按 A / B",
      fields: [
        { k: "dash_speed", lbl: "前冲速度 (px/f)", type: "number", min: 0, max: 9, step: 0.25 },
        { k: "spawn_wave", lbl: "释放独立斩击波特效", type: "bool" },
        { k: "wave_speed", lbl: "斩击波飞行速度 (px/f)", type: "number", min: 1, max: 12, step: 0.25 },
        { k: "wave_damage", lbl: "单道斩击波伤害", type: "number", min: 1, max: 40, step: 1 },
        { k: "sparks", lbl: "残影火花特效", type: "bool" },
      ],
    },
    {
      key: "ground_projectile",
      title: "② 地面高速波动 (Projectile)",
      input: "↓↘→ + B",
      fields: [
        { k: "speed_mode", lbl: "弹道倍率", type: "select", opts: ["1.0x", "1.5x", "2.0x"] },
        { k: "startup_ticks", lbl: "起手帧 (ticks)", type: "number", min: 1, max: 20, step: 1 },
        { k: "muzzle_flash", lbl: "指尖蓄力爆闪特效", type: "bool" },
      ],
    },
    {
      key: "air_barrage",
      title: "③ 空中斜向弹幕 (Air Barrage)",
      input: "空中 ↓↘→ + B",
      fields: [
        { k: "bolt_count", lbl: "齐射箭矢数 (1~3)", type: "number", min: 1, max: 3, step: 1 },
        { k: "bolt_damage", lbl: "单发箭矢伤害", type: "number", min: 1, max: 45, step: 1 },
        { k: "bolt1_vx", lbl: "第 1 发水平速 (vx)", type: "number", min: 1, max: 10, step: 0.25 },
        { k: "bolt1_vy", lbl: "第 1 发下落速 (vy)", type: "number", min: 1, max: 10, step: 0.25 },
        { k: "bolt2_vx", lbl: "第 2 发水平速 (vx)", type: "number", min: 1, max: 10, step: 0.25 },
        { k: "bolt2_vy", lbl: "第 2 发下落速 (vy)", type: "number", min: 1, max: 10, step: 0.25 },
        { k: "bolt3_vx", lbl: "第 3 发水平速 (vx)", type: "number", min: 1, max: 10, step: 0.25 },
        { k: "bolt3_vy", lbl: "第 3 发下落速 (vy)", type: "number", min: 1, max: 10, step: 0.25 },
      ],
    },
    {
      key: "sky_strike",
      title: "④ 定点天雷/落柱 (Sky Strike)",
      input: "↓↓ + B",
      fields: [
        { k: "track_enemy", lbl: "自动锁定对手 X 坐标", type: "bool" },
        { k: "fixed_offset_x", lbl: "非锁定时前方距离 (px)", type: "number", min: 24, max: 180, step: 4 },
        { k: "warning_frames", lbl: "地面预警印记帧数", type: "number", min: 2, max: 35, step: 1 },
        { k: "pillar_damage", lbl: "雷柱单段伤害 (2段)", type: "number", min: 2, max: 60, step: 1 },
        { k: "antenna_flash", lbl: "头顶引雷闪光", type: "bool" },
      ],
    },
    {
      key: "blink_clones",
      title: "⑤ 瞬身绕背 + 分身夹击",
      input: "↓↘→ + A",
      fields: [
        { k: "teleport_behind_dist", lbl: "绕背落地距离 (px)", type: "number", min: 20, max: 120, step: 4 },
        { k: "spawn_clones", lbl: "原地生成 2 名 1:1 分身", type: "bool" },
        { k: "clone1_delay", lbl: "地面分身延迟射箭 (f)", type: "number", min: 5, max: 35, step: 1 },
        { k: "clone2_delay", lbl: "跃空分身延迟射箭 (f)", type: "number", min: 5, max: 35, step: 1 },
        { k: "arrow_speed", lbl: "分身射箭速度 (px/f)", type: "number", min: 2, max: 12, step: 0.5 },
      ],
    },
    {
      key: "fusion_heal",
      title: "⑥ 分身融合再生 (Heal)",
      input: "↓↓ + A",
      fields: [
        { k: "heal_hp", lbl: "恢复血量 (+HP)", type: "number", min: 1, max: 100, step: 1 },
        { k: "spirit_cost", lbl: "消耗灵力 (-SP)", type: "number", min: 0, max: 140, step: 2 },
        { k: "clone_merge_dist", lbl: "分身聚拢起始距离 (px)", type: "number", min: 30, max: 110, step: 4 },
        { k: "burst_damage", lbl: "融合冲击波震退伤害", type: "number", min: 0, max: 40, step: 1 },
      ],
    },
    {
      key: "super_storm",
      title: "★ 终极超必杀 · 苍穹齐射",
      input: "→↓↘ + A (满气/残血)",
      fields: [
        { k: "levitate_height", lbl: "浮空高度 (px)", type: "number", min: 0, max: 44, step: 2 },
        { k: "wave1_clones", lbl: "第 1 波：3 分身扇形展开射箭", type: "bool" },
        { k: "wave2_volley", lbl: "第 2 波：3 连汇聚雷光齐射", type: "bool" },
        { k: "volley_speed", lbl: "超必杀箭矢速度 (px/f)", type: "number", min: 3, max: 12, step: 0.25 },
      ],
    },
  ];

  function renderSkillsTab() {
    const grid = $("skillsGrid");
    grid.innerHTML = "";
    const skills = state.proj.skills || {};

    for (const sc of SKILL_SCHEMA) {
      const cfg = skills[sc.key] || (skills[sc.key] = { enabled: true });
      const card = document.createElement("div");
      card.className = "skill-card" + (cfg.enabled === false ? " disabled" : "");

      const head = document.createElement("div");
      head.className = "skill-head";
      head.innerHTML = `
        <div>
          <div class="skill-title">${sc.title}</div>
          <div class="skill-input">${sc.input}</div>
        </div>
        <label class="chk-inline"><input type="checkbox" ${cfg.enabled !== false ? "checked" : ""} /> 启用</label>
      `;
      head.querySelector("input").onchange = (e) => {
        cfg.enabled = e.target.checked;
        card.classList.toggle("disabled", !cfg.enabled);
        markDirty(true);
      };
      card.appendChild(head);

      for (const f of sc.fields) {
        const row = document.createElement("div");
        row.className = "param-row";
        const lbl = document.createElement("span");
        lbl.textContent = f.lbl;
        row.appendChild(lbl);

        if (f.type === "bool") {
          const inp = document.createElement("input");
          inp.type = "checkbox";
          inp.checked = Boolean(cfg[f.k]);
          inp.onchange = () => { cfg[f.k] = inp.checked; markDirty(true); drawTrajectoryPreview(); };
          row.appendChild(inp);
        } else if (f.type === "select") {
          const sel = document.createElement("select");
          sel.className = "input-xs";
          for (const op of f.opts) {
            const o = document.createElement("option");
            o.value = op; o.textContent = op;
            sel.appendChild(o);
          }
          sel.value = cfg[f.k] || f.opts[0];
          sel.onchange = () => { cfg[f.k] = sel.value; markDirty(true); };
          row.appendChild(sel);
        } else {
          const inp = document.createElement("input");
          inp.type = "number";
          inp.className = "input-xs";
          inp.min = f.min; inp.max = f.max; inp.step = f.step;
          inp.value = cfg[f.k] ?? 0;
          inp.oninput = () => {
            cfg[f.k] = f.step < 1 ? parseFloat(inp.value) || 0 : parseInt(inp.value, 10) || 0;
            markDirty(true);
            drawTrajectoryPreview();
          };
          row.appendChild(inp);
        }
        card.appendChild(row);
      }
      grid.appendChild(card);
    }
    drawTrajectoryPreview();
  }

  function drawTrajectoryPreview() {
    const c = $("trajPreviewCanvas");
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#0b1020";
    ctx.fillRect(0, 0, c.width, c.height);
    // Floor
    ctx.strokeStyle = "#334155";
    ctx.beginPath(); ctx.moveTo(0, 102); ctx.lineTo(c.width, 102); ctx.stroke();

    const air = (state.proj?.skills?.air_barrage) || {};
    const cnt = Math.max(1, Math.min(3, air.bolt_count || 3));
    const sx = 30, sy = 22;
    ctx.fillStyle = "#60a5fa";
    ctx.beginPath(); ctx.arc(sx, sy, 5, 0, Math.PI * 2); ctx.fill();

    const cols = ["#f43f5e", "#f59e0b", "#a855f7"];
    for (let i = 1; i <= cnt; i++) {
      const vx = air[`bolt${i}_vx`] || 4;
      const vy = air[`bolt${i}_vy`] || 4;
      const t = (102 - sy) / Math.max(0.5, vy);
      const ex = sx + vx * t;
      ctx.strokeStyle = cols[i - 1];
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(ex, 102); ctx.stroke();
      ctx.fillStyle = "#fde047";
      ctx.beginPath(); ctx.arc(ex, 102, 3, 0, Math.PI * 2); ctx.fill();
    }
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px Consolas, monospace";
    ctx.fillText(`空中斜雷轨迹预览 (${cnt}发)`, 8, 12);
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

    const totalBytes = rep.total_bytes || 0;
    const maxBytes = rep.max_bytes || 32768;
    const pct = Math.min(100, (totalBytes / maxBytes) * 100);
    const totalSec = (Math.max(0, totalBytes - 32) / 4000.0).toFixed(2);
    $("voiceBankText").textContent = `${totalBytes.toLocaleString()} / ${maxBytes.toLocaleString()} B (${totalSec}s / 8.18s)`;
    const fill = $("voiceBankFill");
    fill.style.width = pct.toFixed(1) + "%";
    fill.className = "meter-fill" + (pct > 95 ? " over" : pct > 82 ? " warn" : "");
    const note = $("voiceBankNote");
    if (rep.trimmed_scale && rep.trimmed_scale < 1.0) {
      note.textContent = `⚠️ 总时长超出 32KB 上限，已自动按 ${(rep.trimmed_scale * 100).toFixed(0)}% 比例柔和淡出压缩`;
      note.className = "voice-bank-note warn";
    } else {
      note.textContent = `✅ 容量健康 (${pct.toFixed(1)}%) · 随 Mod 打包并在内存挂载至 0x002E0000 零溢出`;
      note.className = "voice-bank-note";
    }

    grid.innerHTML = "";
    for (const s of rep.slots) {
      const isRec = Boolean(state.recState && state.recState.slot === s.slot);
      const isPlay = state.playingVoiceSlot === s.slot;
      const card = document.createElement("div");
      card.className = "voice-card" + (isPlay ? " playing" : "") + (isRec ? " recording" : "");
      card.dataset.slot = String(s.slot);

      const peaks = s.peaks || new Array(48).fill(0);
      const barsHtml = peaks
        .map((pk) => {
          const h = s.has_audio ? Math.max(8, Math.round(pk * 100)) : 10;
          const cls = !s.has_audio ? "empty" : (pk > 0.82 ? "peak" : "");
          return `<div class="wave-bar ${cls}" style="height:${h}%"></div>`;
        })
        .join("");

      const metricsHtml = s.has_audio
        ? `${s.bytes.toLocaleString()} B · ${s.duration_s.toFixed(2)}s<br/>DPCM SNR ${s.snr_db.toFixed(1)} dB`
        : `未上传<br/>建议 ~${s.rec_sec}s`;

      const pitchVal = Number(s.pitch_semitones || 0);
      const gainVal = Number(s.gain_db || 0);
      const pitchStr = (pitchVal >= 0 ? "+" : "") + pitchVal.toFixed(1) + "st";
      const gainStr = (gainVal >= 0 ? "+" : "") + gainVal.toFixed(1) + "dB";

      card.innerHTML = `
        <div class="voice-card-head">
          <div>
            <div class="voice-title-row">
              <span class="voice-slot-id">#${s.slot} · ${s.code}</span>
              <span class="voice-title">${s.name}</span>
            </div>
            <div class="voice-sub">触发条件：<code>${s.trigger}</code></div>
          </div>
          <div class="voice-metrics ${s.has_audio ? "" : "empty"}">${metricsHtml}</div>
        </div>

        <div class="voice-wave" title="${s.has_audio ? "点击立即以 MD 8kHz DPCM 实机音质试听" : "尚未上传音频"}">
          ${barsHtml}
        </div>

        <div class="voice-actions">
          <button class="btn btn-xs btn-primary" data-act="play-dpcm" ${s.has_audio ? "" : "disabled"}>🕹️ MD 实机</button>
          <button class="btn btn-xs btn-ghost" data-act="play-raw" ${s.has_audio ? "" : "disabled"}>🔊 原声 8k</button>
          <button class="btn btn-xs btn-secondary" data-act="upload">📂 上传 WAV</button>
          <button class="btn btn-xs ${isRec ? "btn-rec-active" : "btn-ghost"}" data-act="record">${isRec ? "⏹ 停止录音" : "🎙️ 录音"}</button>
          <button class="btn btn-xs btn-danger" data-act="delete" style="margin-left:auto" title="清空此槽位" ${s.has_audio ? "" : "disabled"}>🗑</button>
        </div>

        <div class="voice-controls">
          <div class="voice-ctrl-row">
            <label class="voice-slider-grp">
              <span>变调</span>
              <input type="range" min="-6" max="6" step="0.5" value="${pitchVal}" data-field="pitch_semitones" />
              <span class="voice-val" data-readout="pitch_semitones">${pitchStr}</span>
            </label>
            <label class="voice-slider-grp">
              <span>增益</span>
              <input type="range" min="-12" max="12" step="0.5" value="${gainVal}" data-field="gain_db" />
              <span class="voice-val" data-readout="gain_db">${gainStr}</span>
            </label>
          </div>
          <div class="voice-ctrl-row">
            <span>头裁切(ms)</span>
            <input type="number" class="input-xs voice-trim-inp" min="0" max="5000" step="20" value="${s.trim_start_ms || 0}" data-field="trim_start_ms" />
            <span>尾裁切(ms)</span>
            <input type="number" class="input-xs voice-trim-inp" min="0" max="5000" step="20" value="${s.trim_end_ms || 0}" data-field="trim_end_ms" />
            <label class="chk-inline" style="margin-left:auto">
              <input type="checkbox" ${s.auto_trim_silence !== false ? "checked" : ""} data-field="auto_trim_silence" /> 自动去静音
            </label>
          </div>
        </div>
      `;

      // Click waveform -> play MD DPCM
      card.querySelector(".voice-wave").onclick = () => {
        if (s.has_audio) playVoiceSlot(s.slot, "dpcm");
      };

      // Action buttons
      card.querySelector('[data-act="play-dpcm"]').onclick = () => playVoiceSlot(s.slot, "dpcm");
      card.querySelector('[data-act="play-raw"]').onclick = () => playVoiceSlot(s.slot, "raw");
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
          toast(`已清空语音槽位 #${s.slot}`);
        } catch (e) { toast(e.message, "err"); }
      };

      // Live readout while dragging range sliders + backend re-encode on commit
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
    $("profileHealthSummary").innerHTML = `
      • 工程目录 ID：<code>character_studio/projects/${state.pid}/</code><br/>
      • 唯一精灵帧数：<strong>${state.framesInfo.length}</strong> 帧 · 总占用 <strong>${state.totalTiles} / 4096</strong> tiles (${(state.totalTiles * 32 / 1024).toFixed(1)} KB / 128 KB)<br/>
      • 单帧最高瓦片：<strong>${maxT} / 56</strong> tiles · 超标帧：<strong>${overSafe}</strong> · 贴边帧：<strong>${clipped}</strong><br/>
      • 专属 Z80 语音库：${voiceHtml}
    `;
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
    panel.textContent =
`✅ Mod 合规校验通过 (${r.elapsed_ms} ms) — ${r.verified_at || r.built_at || ""}
运行模式   : 纯内存软补丁（原版 ROM 只读，不落盘任何改版 .md 文件）
基准官方ROM: ${r.base_rom_label || "官方认证 ROM"} (CRC32: ${r.base_rom_crc32 || "-"})
内存补丁包 : ${(r.patch_bytes || 0).toLocaleString()} B (${r.patch_chunks || 0} 个差分块, 运行时校验和 ${r.checksum})
精灵瓦片库 : ${r.total_tiles} / ${r.max_bank_tiles} tiles (${r.bank_kb} KB / 128 KB), 单帧峰值 ${r.max_frame_tiles}t
Meta 表    : ${r.meta_bytes} B @ ${r.meta_addr || "0x002B8000"}
动画脚本表 : ${r.anim_bytes} B @ ${r.anim_addr || "0x002BC000"}
碰撞判定表 : ${r.hbox_bytes} B @ ${r.hbox_addr || "0x002BF000"} (已重定向 0x012840)
68000 引擎 : ${r.engine_bytes} B @ ${r.engine_addr || "0x002C1000"} (参数化运行时挂载)
FX 特效库  : ${r.fx_tiles} / 2048 tiles @ ${r.fx_bank_addr || "0x002C8000"}
Z80 语音库 : ${r.voice_patched ? `内存挂载 @ ${r.voice_bank_addr || "0x002E0000"} (${(r.voice_bank_bytes || 0).toLocaleString()} / 32,768 B)` : "原版默认"}${warnStr}`;
  }

  async function doVerifyMod() {
    try {
      if (state.dirty || state.pixDirty) await saveProject();
      toast("正在校验 Mod 硬件预算与官方 ROM 内存软补丁...", "ok");
      const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/verify-mod`, {});
      state.lastBuild = rep;
      renderBuildReport();
      toast(`✅ Mod 校验通过！内存补丁 ${(rep.patch_bytes / 1024).toFixed(1)} KB (${rep.elapsed_ms}ms)`);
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

  async function doPlaytest(mode) {
    try {
      if (state.dirty || state.pixDirty) {
        await saveProject();
      }
      toast("正在基于已认证官方 ROM 准备纯内存 Mod 热加载...", "ok");
      const res = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/playtest`, { mode });
      const labels = {
        training: "BizHawk 内存练功房 (不改 ROM · 按 H 显示判定框)",
        hd_client: "L3 高清 HD-2D 内存试玩 (yyh_hd.dll)",
        vs_ai: "官方主启动器 (--char-mod 模式)",
      };
      toast(`已启动 ${labels[mode] || mode} (PID ${res.pid})`);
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
        $("tab-" + btn.dataset.tab).classList.add("active");
        if (btn.dataset.tab === "sprites") drawPixelCanvas();
        if (btn.dataset.tab === "anim") drawAnimCanvas();
        if (btn.dataset.tab === "palettes") renderPal4PPreviews();
        if (btn.dataset.tab === "voices") loadVoicesReport();
        if (btn.dataset.tab === "profile") renderProfileTab();
        if (btn.dataset.tab === "skills") drawTrajectoryPreview();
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
    $("btnVerifyMod").onclick = () => doVerifyMod();
    $("btnInstallMod").onclick = () => doInstallModToLauncher();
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
    const btnCopyPrompt = $("btnCopyAgentPrompt");
    if (btnCopyPrompt) {
      btnCopyPrompt.onclick = async () => {
        const base = window.location.origin;
        const txt = `请先访问 ${base}/api/v1/agent-guide 和 ${base}/api/v1/openapi.json 阅读 YYH Character Studio 纯 Mod 合规规范（或直接 import character_studio.studio_client.StudioClient("${base}")）。帮我基于原创模板 azure_fang 创建一个新角色，导入/生成我的动作精灵帧并自动对齐脚底基线与 ≤56t 瓦片预算，调整普攻判定框、必杀技参数与 8 轨 /voices 配音，最后依次调用 /validate、/render-sheet、/verify-mod、/smoke-test 与 /install-mod 安装为 .yyhchar Mod（不改写原版 ROM）！`;
        try {
          await navigator.clipboard.writeText(txt);
          toast("已复制 AI Agent 接入提示词到剪贴板！");
        } catch {
          window.prompt("请复制下方提示词发给你的 AI Agent：", txt);
        }
      };
    }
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

    // New Project modal
    $("btnNewProject").onclick = () => $("modalNewProj").classList.remove("hidden");
    $("btnCancelNewProj").onclick = () => $("modalNewProj").classList.add("hidden");
    $("btnConfirmNewProj").onclick = async () => {
      try {
        const res = await apiPost("/api/projects/create", {
          id: $("newProjId").value,
          name: $("newProjName").value || "新角色",
          kanji: $("newProjKanji").value || "新角",
          title: $("newProjTitle").value || "社区原创斗士",
          clone_from: $("newProjTemplate").value,
        });
        $("modalNewProj").classList.add("hidden");
        await refreshProjectList();
        await loadProject(res.project_id);
        toast(`已创建新角色工程：${res.project_id}`);
      } catch (e) {
        toast("创建失败: " + e.message, "err");
      }
    };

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
    bindKfNum("inpKfHbSlot", "hb_slot", 0, 180);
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
      hb.meta_slot = Math.max(0, Math.min(155, parseInt($("inpHbMetaSlot").value, 10) || 0));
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

    // Voices & SFX tab
    $("btnVoiceSynthAll").onclick = async () => {
      try {
        stopVoicePlayback();
        toast("正在合成 8 轨 100% 原创复古气合/必杀配音并编译 Z80 语音银行...");
        const rep = await apiPost(`/api/projects/${encodeURIComponent(state.pid)}/voices/synth-defaults`, { only_empty: false });
        applyVoiceReport(rep);
        toast(`✅ 已生成 8 轨原创配音 (${rep.total_bytes.toLocaleString()} / 32,768 B)！`);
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

  bindEvents();
  requestAnimationFrame(animLoop);
  boot();
})();
