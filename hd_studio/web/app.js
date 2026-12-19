/* YYH HD Pack Studio — Interactive Frontend (Zero External Dependencies) */
(() => {
  "use strict";

  const state = {
    catalog: null,
    pid: "",
    project: null,
    activeTab: "fighters",
    fkey: "",
    fighter: null,
    poseId: "",
    centerMode: "align", // "align" | "anim"
    onionAlpha: 0.45,
    zoom: 4.0,
    splitPct: 100,
    showGuides: true,
    flipH: false,
    bgMode: "dark",
    rulerSlug: "",
    rulerCache: new Map(), // slug -> { img, draw_w, draw_h, md_h }
    refImg: null,
    hdImg: null,
    imgCacheBust: 1,
    // Drag alignment state
    dragging: false,
    dragStartX: 0,
    dragStartY: 0,
    dragInitOffX: 0,
    dragInitOffY: 0,
    // Animation player
    animPlaying: false,
    animIdx: 0,
    animSeqId: 0,
    animTick: 0,
    animSpeed: 1.0,
    animTimer: null,
    animImgCache: new Map(),
    // Stage editor
    stageId: 0,
    stageScroll: 0,
    stageSeam: false,
    stageGuide: true,
    stageLight: "day",
    stageImgB: null,
    stageImgA: null,
    stageGuideImg: null,
    // A4: Isolated per-project drafts + explicit unbound handoff tracking
    pendingHandoff: null,
    savedHandoffDraft: null,
    projectDrafts: {},
  };

  const $ = (id) => document.getElementById(id);

  function toast(msg, kind = "ok") {
    const el = $("toast");
    el.textContent = msg;
    el.className = `toast ${kind}`;
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  async function api(method, path, body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    const txt = await res.text();
    let data = {};
    try { data = JSON.parse(txt); } catch { data = { error: txt }; }
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ""));
      fr.onerror = reject;
      fr.readAsDataURL(file);
    });
  }

  function loadImage(url) {
    return new Promise((resolve) => {
      const im = new Image();
      im.crossOrigin = "anonymous";
      im.onload = () => resolve(im);
      im.onerror = () => resolve(null);
      im.src = url;
    });
  }

  // ---------------- MODAL HELPERS ----------------
  function openModal(title, bodyHtml, footHtml = "") {
    $("modalTitle").textContent = title;
    $("modalBody").innerHTML = bodyHtml;
    $("modalFoot").innerHTML = footHtml;
    $("modalBackdrop").classList.remove("hidden");
  }
  function closeModal() {
    $("modalBox")?.classList.remove("modal-prompt-wide");
    $("modalBackdrop").classList.add("hidden");
  }
  $("modalClose").onclick = closeModal;
  $("modalBackdrop").addEventListener("click", (e) => {
    if (e.target === $("modalBackdrop")) closeModal();
  });

  // ---------------- BOOT & CATALOG ----------------
  async function boot() {
    state.catalog = await api("GET", "/api/v1/catalog");
    const rs = state.catalog.rom_status || {};
    $("romStatusChip").textContent = rs.ok
      ? `✅ 本机已识别官方原版 ROM (${rs.label || rs.crc32}) · 可实时提取原版参考图`
      : `⚠️ 未检测到官方原版 ROM（仍可导入已有高清包或制作自定义 .yyhchar 角色高清包）`;

    renderProjectSelector();
    const qs = new URLSearchParams(window.location.search);
    const reqProj = (qs.get("project") || "").trim();
    const reqTarget = (qs.get("target") || "").trim();

    if (reqProj && state.catalog.projects.some((p) => p.id === reqProj)) {
      await selectProject(reqProj);
    } else if (reqTarget) {
      // Deep-link from Character Studio (e.g. ?target=custom:kof_terry): find matching project or open pre-filled New Project modal!
      let matchedProj = "";
      for (const p of state.catalog.projects) {
        try {
          const det = await api("GET", `/api/v1/projects/${encodeURIComponent(p.id)}`);
          if ((det.fighters || []).some((f) => f.fighter_key === reqTarget)) {
            matchedProj = p.id;
            break;
          }
        } catch {}
      }
      if (matchedProj) {
        await selectProject(matchedProj);
        await selectFighter(reqTarget);
        toast(`🎯 已直达角色 ${reqTarget} 的高清工程 (${matchedProj})`);
      } else {
        if (state.catalog.projects.length > 0) await selectProject(state.catalog.projects[0].id);
        else $("emptyState").classList.remove("hidden");
        showNewProjectModal(reqTarget);
      }
    } else if (state.catalog.projects.length > 0) {
      await selectProject(state.catalog.projects[0].id);
    } else {
      $("emptyState").classList.remove("hidden");
    }
    updateAgentPrompt();
  }

  function renderProjectSelector() {
    const sel = $("projectSelect");
    const list = state.catalog?.projects || [];
    sel.innerHTML = list.length
      ? list.map((p) => {
          const shortN = (p.name_zh || p.id).length > 20 ? (p.name_zh || p.id).slice(0, 19) + "…" : (p.name_zh || p.id);
          return `<option value="${p.id}" title="${p.name_zh} (${p.id})">${shortN} (${p.id})</option>`;
        }).join("")
      : `<option value="">-- 暂无工程 --</option>`;
    if (state.pid) sel.value = state.pid;
  }

  async function selectProject(pid) {
    if (!pid) return;
    state.pid = pid;
    $("emptyState").classList.add("hidden");
    state.project = await api("GET", `/api/v1/projects/${encodeURIComponent(pid)}`);
    $("projectSelect").value = pid;
    renderRosterList();
    renderStagesList();
    renderPortraitsGrid();
    populatePublishTab();
    refreshAuditAndDiff();

    const flist = state.project.fighters || [];
    if (flist.length > 0) {
      const keep = flist.find((f) => f.fighter_key === state.fkey);
      await selectFighter(keep ? keep.fighter_key : flist[0].fighter_key);
    } else {
      state.fkey = "";
      state.fighter = null;
      state.poseId = "";
      renderPoseList();
      drawPoseCanvas();
    }
    await selectStage(state.stageId);
    updateAgentPrompt();
  }

  async function refreshProjectOnly() {
    if (!state.pid) return;
    state.catalog = await api("GET", "/api/v1/catalog");
    renderProjectSelector();
    state.project = await api("GET", `/api/v1/projects/${encodeURIComponent(state.pid)}`);
    renderRosterList();
    renderStagesList();
    renderPortraitsGrid();
    populatePublishTab();
    refreshAuditAndDiff();
  }

  // ---------------- CREATE / IMPORT MODALS ----------------
  function showNewProjectModal(prefillTarget = "") {
    const preCustomId = (typeof prefillTarget === "string" && prefillTarget.startsWith("custom:"))
      ? prefillTarget.slice(7) : "";
    const preVanillaId = (typeof prefillTarget === "string" && prefillTarget && !preCustomId)
      ? prefillTarget : "";
    const vanOpts = (state.catalog?.vanilla_fighters || [])
      .map((f) => `<label class="chk-inline"><input type="checkbox" class="np-van" value="${f.slug}" ${f.slug === preVanillaId ? "checked" : ""} /> ${f.name_zh}</label>`)
      .join("");
    const custOpts = (state.catalog?.custom_fighters || [])
      .map((c) => `<label class="chk-inline"><input type="checkbox" class="np-cust" value="${c.mod_id}" ${c.mod_id === preCustomId ? "checked" : ""} /> 🆕 ${c.name} (${c.mod_id})</label>`)
      .join("") || `<span class="muted-xs">尚未检测到 char_mods/*.yyhchar 或角色工坊工程</span>`;
    const defId = preCustomId ? `${preCustomId}_hd` : (preVanillaId ? `${preVanillaId}_hd` : "my_hd_pack");
    const defName = preCustomId ? `${preCustomId} 高清扩展包` : (preVanillaId ? `${preVanillaId} 高清重制包` : "我的自定义高清包");

    openModal(
      "＋ 新建高清包工程（零版权素材起步）",
      `
      <div class="form-grid">
        <label>工程 ID (英文/数字) <input id="npId" class="input-ctrl" value="${defId}" /></label>
        <label>中文名称 <input id="npNameZh" class="input-ctrl" value="${defName}" /></label>
        <label>作者 <input id="npAuthor" class="input-ctrl" value="Community" /></label>
        <label>默认优先级 <input id="npPrio" type="number" class="input-ctrl" value="${preCustomId ? 150 : 100}" /></label>
      </div>
      <div class="card">
        <div class="card-title">初始化原版角色（从本机 ROM 实时生成精确动作/哈希表）</div>
        <div class="opt-grid">
          <label class="chk-inline"><input type="checkbox" id="npVanAll" /> <strong>全选 11 名原版角色</strong></label>
        </div>
        <div class="opt-grid mt-6">${vanOpts}</div>
      </div>
      <div class="card">
        <div class="card-title">初始化自定义 .yyhchar 新角色（独立动态槽位绑定）</div>
        <div class="opt-grid">${custOpts}</div>
      </div>
      `,
      `<button class="btn btn-ghost" id="mCancel">取消</button><button class="btn btn-primary" id="mCreate">创建工程</button>`
    );
    $("mCancel").onclick = closeModal;
    $("npVanAll").onchange = (e) => {
      document.querySelectorAll(".np-van").forEach((cb) => { cb.checked = e.target.checked; });
    };
    $("mCreate").onclick = async () => {
      const id = $("npId").value.trim() || "my_hd_pack";
      const vans = $("npVanAll").checked ? ["all"] : [...document.querySelectorAll(".np-van:checked")].map((c) => c.value);
      const custs = [...document.querySelectorAll(".np-cust:checked")].map((c) => c.value);
      try {
        $("mCreate").disabled = true;
        $("mCreate").textContent = "创建中...";
        const res = await api("POST", "/api/v1/projects", {
          id,
          name_zh: $("npNameZh").value.trim() || id,
          name_en: id,
          author: $("npAuthor").value.trim() || "Community",
          priority: Number($("npPrio").value || 100),
          init_vanilla_fighters: vans,
          init_custom_fighters: custs,
          overwrite: false,
        });
        const newPid = res.meta.id;
        // A4: Bind pending handoff ONLY to the first matching project; isolate all subsequent / different-fighter projects!
        const ph = state.pendingHandoff;
        if (ph && !ph.boundPid) {
          const refSlug = String(ph.source_reference?.slug || "").toLowerCase();
          const hasAll = vans.includes("all");
          const matchesFighter = !refSlug || hasAll || vans.includes(refSlug);
          if (matchesFighter) {
            state.projectDrafts[newPid] = {
              goal: (ph.goal || "").trim(),
              preserve: (ph.preserve || "").trim(),
              agent_mode: ph.agent_mode || "local",
              source_reference: ph.source_reference ? { ...ph.source_reference } : null,
            };
            ph.boundPid = newPid;
          } else {
            state.savedHandoffDraft = { ...ph };
            state.pendingHandoff = null;
            state.projectDrafts[newPid] = { goal: "", preserve: "", agent_mode: "local", source_reference: null };
          }
        } else {
          // Subsequent project gets a clean isolated draft (NEVER inherits an earlier fighter's goal or source_reference!)
          state.projectDrafts[newPid] = { goal: "", preserve: "", agent_mode: "local", source_reference: null };
        }
        closeModal();
        state.catalog = await api("GET", "/api/v1/catalog");
        renderProjectSelector();
        await selectProject(newPid);
        toast(`✅ 已创建高清包工程: ${newPid}`);
      } catch (err) {
        toast(err.message, "err");
        $("mCreate").disabled = false;
        $("mCreate").textContent = "创建工程";
      }
    };
  }

  function showImportPackModal() {
    const packs = state.catalog?.installed_hd_packs || [];
    const listHtml = packs.length
      ? packs.map((p) => `
          <div class="pick-card" data-pack-id="${p.id}">
            <div>
              <strong>${p.name_zh}</strong> <span class="muted-xs">v${p.version} · 优先级 ${p.priority}</span>
              <div class="muted-xs">舞台 ${p.stages_cnt} · 头像 ${p.portraits_cnt} · 原版L4 ${p.fighters_cnt} · 自定义角色 ${p.custom_fighters_cnt}</div>
            </div>
            <button class="btn btn-xs btn-primary">解包二创 →</button>
          </div>
        `).join("")
      : `<div class="muted-xs">hd_packs/ 目录中暂无已安装的高清扩展包</div>`;

    openModal(
      "📥 导入已有高清包进行二次精修",
      `
      <div class="card">
        <div class="card-title">方式 1：一键解包启动器已安装的高清包（推荐）</div>
        <div class="btn-col">${listHtml}</div>
      </div>
      <div class="card">
        <div class="card-title">方式 2：上传本地 .yyhpack / .zip 压缩包</div>
        <div id="zipDrop" class="dropzone">点击选择本地 .yyhpack / .zip 文件<input id="fileImportZip" type="file" accept=".yyhpack,.zip" hidden /></div>
      </div>
      <label class="field-sm">新工程 ID（留空则自动命名） <input id="impNewPid" class="input-ctrl" placeholder="例如 yusuke_remix" /></label>
      `,
      `<button class="btn btn-ghost" id="mImpCancel">关闭</button>`
    );
    $("mImpCancel").onclick = closeModal;

    document.querySelectorAll(".pick-card[data-pack-id]").forEach((el) => {
      el.onclick = async () => {
        const spid = el.getAttribute("data-pack-id");
        try {
          el.style.opacity = "0.6";
          toast(`正在解包 ${spid}（含切分图集帧，请稍候数秒）...`);
          const res = await api("POST", "/api/v1/projects/import-pack", {
            source_pack_id: spid,
            new_project_id: $("impNewPid").value.trim(),
          });
          closeModal();
          state.catalog = await api("GET", "/api/v1/catalog");
          renderProjectSelector();
          await selectProject(res.meta.id);
          toast(`✅ 解包完成！共 ${res.summary.hd_poses} 帧高清动作可逐帧精修`);
        } catch (err) {
          el.style.opacity = "1";
          toast(err.message, "err");
        }
      };
    });

    $("zipDrop").onclick = () => $("fileImportZip").click();
    $("fileImportZip").onchange = async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      try {
        toast(`正在上传并解包 ${f.name}...`);
        const b64 = await fileToBase64(f);
        const res = await api("POST", "/api/v1/projects/import-pack", {
          zip_b64: b64,
          new_project_id: $("impNewPid").value.trim() || f.name.replace(/\.(yyhpack|zip)$/i, "") + "_remix",
        });
        closeModal();
        state.catalog = await api("GET", "/api/v1/catalog");
        renderProjectSelector();
        await selectProject(res.meta.id);
        toast(`✅ 导入成功: ${res.meta.id}`);
      } catch (err) {
        toast(err.message, "err");
      }
    };
  }

  function showAddVanillaModal() {
    if (!state.pid) return;
    const rows = (state.catalog?.vanilla_fighters || []).map((f) => `
      <div class="pick-card" data-slug="${f.slug}">
        <div><strong>${f.name_zh}</strong> <span class="muted-xs">${f.name_en} (bank 0x${f.bank_addr.toString(16).toUpperCase()})</span></div>
        <button class="btn btn-xs btn-primary">＋ 添加</button>
      </div>
    `).join("");
    openModal(
      "＋ 添加原版角色（支持 1P 默认与 2P/3P/4P 独立换色皮肤）",
      `
      <label class="field-sm">配色槽位
        <select id="addVanCol" class="select-ctrl">
          <option value="0">1P 默认外观 (slot_col=0)</option>
          <option value="1">2P 独立换装皮肤 (slot_col=1)</option>
          <option value="2">3P 独立换装皮肤 (slot_col=2)</option>
          <option value="3">4P 独立换装皮肤 (slot_col=3)</option>
        </select>
      </label>
      <div class="btn-col">${rows}</div>
      `,
      `<button class="btn btn-ghost" id="mAvClose">关闭</button>`
    );
    $("mAvClose").onclick = closeModal;
    document.querySelectorAll(".pick-card[data-slug]").forEach((el) => {
      el.onclick = async () => {
        try {
          const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/add`, {
            target_id: el.getAttribute("data-slug"),
            kind: "vanilla",
            color_slot: Number($("addVanCol").value || 0),
          });
          closeModal();
          await refreshProjectOnly();
          await selectFighter(res.fighter.fighter_key);
          toast(`✅ 已添加 ${res.fighter.name_zh}`);
        } catch (err) { toast(err.message, "err"); }
      };
    });
  }

  function showAddCustomModal() {
    if (!state.pid) return;
    const list = state.catalog?.custom_fighters || [];
    const rows = list.length
      ? list.map((c) => `
          <div class="pick-card" data-mid="${c.mod_id}" data-path="${c.path.replace(/"/g, "&quot;")}">
            <div>
              <strong>🆕 ${c.name}</strong> <span class="muted-xs">${c.mod_id} · ${c.project_kind} (${c.source})</span>
            </div>
            <button class="btn btn-xs btn-purple">＋ 独立高清化</button>
          </div>
        `).join("")
      : `<div class="muted-text">未在 <code>char_mods/</code> 或 <code>character_studio/projects/</code> 发现自定义角色，请先在角色工坊创建或安装 <code>.yyhchar</code>。</div>`;

    openModal(
      "＋ 添加自定义 .yyhchar 新角色（动态槽位独立高清化）",
      `
      <p class="muted-xs">自动提取该自定义角色全部唯一帧、精确 VDP FNV-1a 哈希与动作序列，打包到 <code>custom_fighters/&lt;mod_id&gt;/</code>，对局时自动动态绑定！</p>
      <label class="field-sm">配色槽位
        <select id="addCustCol" class="select-ctrl">
          <option value="0">1P 默认高清皮肤</option>
          <option value="1">2P 换装皮肤</option>
          <option value="2">3P 换装皮肤</option>
          <option value="3">4P 换装皮肤</option>
        </select>
      </label>
      <div class="btn-col">${rows}</div>
      `,
      `<button class="btn btn-ghost" id="mAcClose">关闭</button>`
    );
    $("mAcClose").onclick = closeModal;
    document.querySelectorAll(".pick-card[data-mid]").forEach((el) => {
      el.onclick = async () => {
        try {
          const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/add`, {
            target_id: el.getAttribute("data-mid"),
            kind: "custom",
            color_slot: Number($("addCustCol").value || 0),
            source_path: el.getAttribute("data-path"),
          });
          closeModal();
          await refreshProjectOnly();
          await selectFighter(res.fighter.fighter_key);
          toast(`✅ 已导入自定义角色 ${res.fighter.name_zh}（${res.fighter.poses.length} 唯一动作帧）`);
        } catch (err) { toast(err.message, "err"); }
      };
    });
  }

  // ---------------- FIGHTERS L4 WORKSPACE ----------------
  function renderRosterList() {
    const el = $("rosterList");
    const list = state.project?.fighters || [];
    if (!list.length) {
      el.innerHTML = `<div class="muted-xs" style="padding:8px">点击上方「＋原版」或「＋新角色」添加角色</div>`;
      return;
    }
    el.innerHTML = list.map((f) => {
      const act = f.fighter_key === state.fkey ? "active" : "";
      const cust = f.kind === "custom" ? "custom" : "";
      const pTag = f.color_slot > 0 ? `[${f.color_slot + 1}P] ` : "";
      const modMark = f.modified_poses > 0 ? ` · 改${f.modified_poses}` : "";
      return `
        <div class="roster-item ${act} ${cust}" data-fkey="${f.fighter_key}" title="${f.fighter_key}">
          <span class="roster-name">${f.kind === "custom" ? "🆕 " : ""}${pTag}${f.name_zh}</span>
          <span class="roster-tag ${f.kind === "custom" ? "custom-t" : ""}">${f.hd_poses}/${f.total_poses}${modMark}</span>
        </div>
      `;
    }).join("");
    el.querySelectorAll(".roster-item").forEach((it) => {
      it.onclick = () => selectFighter(it.getAttribute("data-fkey"));
    });
  }

  async function selectFighter(fkey) {
    if (!state.pid || !fkey) return;
    stopAnimPlayback();
    state.fkey = fkey;
    state.animImgCache.clear();
    state.fighter = (await api("GET", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(fkey)}`)).fighter;
    renderRosterList();
    renderPoseList();
    populateAnimSelector();
    const poses = state.fighter.poses || [];
    if (poses.length > 0) {
      const keep = poses.find((p) => p.pose_id === state.poseId);
      await selectPose(keep ? keep.pose_id : poses[0].pose_id);
    } else {
      state.poseId = "";
      drawPoseCanvas();
    }
  }

  function getFilteredPoses() {
    const poses = state.fighter?.poses || [];
    const filt = $("poseFilter").value;
    const q = ($("poseSearch").value || "").trim().toLowerCase();
    return poses.filter((p) => {
      if (filt === "modified" && !p.modified) return false;
      if (filt === "hd" && !p.has_hd) return false;
      if (filt === "missing" && p.has_hd) return false;
      if (q) {
        const hay = `${p.pose_id} ${p.rom_idx} ${p.label || ""} ${(p.anim_tags || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderPoseList() {
    const el = $("poseList");
    const poses = getFilteredPoses();
    $("poseListTitle").textContent = `动作帧 (${poses.length}/${state.fighter?.poses?.length || 0})`;
    if (!poses.length) {
      el.innerHTML = `<div class="muted-xs" style="padding:10px">没有匹配的动作帧</div>`;
      return;
    }
    el.innerHTML = poses.map((p) => {
      const act = p.pose_id === state.poseId ? "active" : "";
      const pill = p.modified ? `<span class="pill pill-mod">已改</span>`
                 : (p.has_hd ? `<span class="pill pill-hd">HD</span>` : `<span class="pill pill-ref">待画</span>`);
      return `
        <div class="pose-item ${act}" data-pose-id="${p.pose_id}">
          <div style="min-width:0">
            <div><strong class="mono">#${String(p.rom_idx).padStart(3, "0")}</strong> ${p.pose_id}</div>
            <div class="pose-sub">${p.label || ""} · ${p.md_w}×${p.md_h}px</div>
          </div>
          ${pill}
        </div>
      `;
    }).join("");
    el.querySelectorAll(".pose-item").forEach((it) => {
      it.onclick = () => selectPose(it.getAttribute("data-pose-id"));
    });
  }

  function currentPose() {
    return (state.fighter?.poses || []).find((p) => p.pose_id === state.poseId) || null;
  }

  async function selectPose(poseId) {
    state.poseId = poseId;
    renderPoseList();
    const p = currentPose();
    if (!p) return;
    $("inOffX").value = p.off_x;
    $("inOffY").value = p.off_y;
    $("inDrawW").value = p.draw_w;
    $("inDrawH").value = p.draw_h;
    $("poseMetaBar").textContent = `${state.fkey} | ${p.pose_id} (rom=${p.rom_idx}) | MD ${p.md_w}×${p.md_h} | HD ${p.hd_w || 0}×${p.hd_h || 0} | hash=${p.hash_r}`;

    const cb = ++state.imgCacheBust;
    const base = `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/${encodeURIComponent(poseId)}`;
    const [refIm, hdIm] = await Promise.all([
      loadImage(`${base}/ref.png?scale=4&v=${cb}`),
      p.has_hd ? loadImage(`${base}/hd.png?v=${cb}`) : Promise.resolve(null),
    ]);
    state.refImg = refIm;
    state.hdImg = hdIm;
    drawPoseCanvas();
  }

  function drawChecker(ctx, w, h) {
    const s = 16;
    for (let y = 0; y < h; y += s) {
      for (let x = 0; x < w; x += s) {
        ctx.fillStyle = ((x / s + y / s) % 2 === 0) ? "#1a2033" : "#111626";
        ctx.fillRect(x, y, s, s);
      }
    }
  }

  function drawPoseCanvas() {
    const cvs = $("poseCanvas");
    const ctx = cvs.getContext("2d");
    const W = cvs.width, H = cvs.height;
    ctx.clearRect(0, 0, W, H);

    if (state.bgMode === "checker") drawChecker(ctx, W, H);
    else if (state.bgMode === "green") { ctx.fillStyle = "#0b5e2e"; ctx.fillRect(0, 0, W, H); }
    else { ctx.fillStyle = "#0a0e1b"; ctx.fillRect(0, 0, W, H); }

    if (state.centerMode === "anim") {
      drawAnimFrame(ctx, W, H);
      return;
    }

    const p = currentPose();
    if (!p) {
      ctx.fillStyle = "#64748b";
      ctx.font = "14px Segoe UI";
      ctx.textAlign = "center";
      ctx.fillText(window.__yyhTr ? window.__yyhTr("请在左侧选择或导入角色与动作帧") : "请在左侧选择或导入角色与动作帧", W / 2, H / 2);
      return;
    }

    const z = state.zoom;
    const groundY = Math.round(H * 0.82);
    const mdW = p.md_w * z;
    const mdH = p.md_h * z;
    const mdX0 = Math.round((W - mdW) / 2);
    const mdY0 = groundY - mdH;

    // Reference Guides
    if (state.showGuides) {
      // Ground floor band
      ctx.fillStyle = "rgba(16,185,129,0.06)";
      ctx.fillRect(0, groundY, W, H - groundY);
      ctx.strokeStyle = "rgba(52,211,153,0.7)";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([6, 4]);
      ctx.beginPath(); ctx.moveTo(0, groundY); ctx.lineTo(W, groundY); ctx.stroke();

      // Center axis
      ctx.strokeStyle = "rgba(148,163,184,0.35)";
      ctx.beginPath(); ctx.moveTo(W / 2, 0); ctx.lineTo(W / 2, H); ctx.stroke();

      // Original MD BBox
      ctx.strokeStyle = "rgba(56,189,248,0.65)";
      ctx.strokeRect(mdX0, mdY0, mdW, mdH);
      ctx.setLineDash([]);
    }

    const drawSpriteFlipped = (im, x, y, w, h, alpha = 1.0, smooth = true) => {
      if (!im) return;
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.imageSmoothingEnabled = smooth;
      if (state.flipH) {
        ctx.translate(W, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(im, W - (x + w), y, w, h);
      } else {
        ctx.drawImage(im, x, y, w, h);
      }
      ctx.restore();
    };

    // 0. Optional Side-by-Side Reference Fighter Height Ruler Silhouette (exact same ground baseline!)
    if (state.rulerSlug && state.rulerCache.has(state.rulerSlug)) {
      const rl = state.rulerCache.get(state.rulerSlug);
      if (rl && rl.img) {
        const rw = rl.draw_w * z;
        const rh = rl.draw_h * z;
        const rx = Math.round(mdX0 + mdW + 18);
        const ry = groundY - rh;
        ctx.save();
        ctx.globalAlpha = 0.34;
        ctx.imageSmoothingEnabled = true;
        ctx.drawImage(rl.img, rx, ry, rw, rh);
        ctx.globalAlpha = 0.72;
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.moveTo(0, ry); ctx.lineTo(W, ry); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = "#38bdf8";
        ctx.font = "11px Consolas, monospace";
        const rulerLabel = `参照身高 ${state.rulerSlug} (${rl.draw_h.toFixed(1)} MD px)`;
        ctx.fillText(window.__yyhTr ? window.__yyhTr(rulerLabel) : rulerLabel, Math.min(W - 210, rx + 4), Math.max(16, ry - 6));
        ctx.restore();
      }
    }

    // 1. Original 1x Pixel Reference (onion skin!)
    if (state.refImg && state.onionAlpha > 0) {
      drawSpriteFlipped(state.refImg, mdX0, mdY0, mdW, mdH, state.onionAlpha, false);
    }

    // 2. HD Frame using EXACT yyh_hd.c placement formula!
    // oy = bh - draw_h + (flags&1 ? off_y : 0)  ->  screen_y = mdY0 + oy*z = groundY - draw_h*z + off_y*z
    if (state.hdImg) {
      const dw = p.draw_w * z;
      const dh = p.draw_h * z;
      const ox = p.off_x * z;
      const oy = ((p.flags & 1) ? p.off_y : 0) * z;
      const hx = mdX0 + ox;
      const hy = groundY - dh + oy;

      const splitX = Math.round((state.splitPct / 100) * W);
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, splitX, H);
      ctx.clip();
      drawSpriteFlipped(state.hdImg, hx, hy, dw, dh, 1.0, true);
      ctx.restore();

      if (state.splitPct < 100) {
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(splitX, 0); ctx.lineTo(splitX, H); ctx.stroke();
      }
    }
  }

  // Interactive Mouse Drag on Canvas -> tweak off_x / off_y live!
  const poseCvs = $("poseCanvas");
  poseCvs.addEventListener("mousedown", (e) => {
    if (state.centerMode !== "align" || !currentPose() || !state.hdImg) return;
    state.dragging = true;
    state.dragStartX = e.clientX;
    state.dragStartY = e.clientY;
    state.dragInitOffX = currentPose().off_x;
    state.dragInitOffY = currentPose().off_y;
  });
  window.addEventListener("mousemove", (e) => {
    if (!state.dragging) return;
    const p = currentPose();
    if (!p) return;
    const dx = (e.clientX - state.dragStartX) / state.zoom * (state.flipH ? -1 : 1);
    const dy = (e.clientY - state.dragStartY) / state.zoom;
    p.off_x = Math.round((state.dragInitOffX + dx) * 4) / 4;
    p.off_y = Math.round((state.dragInitOffY + dy) * 4) / 4;
    $("inOffX").value = p.off_x;
    $("inOffY").value = p.off_y;
    drawPoseCanvas();
  });
  window.addEventListener("mouseup", async () => {
    if (!state.dragging) return;
    state.dragging = false;
    await saveCurrentCalibration(false);
  });

  // Mouse Wheel on Canvas -> scale draw_w/draw_h proportionally (captures target pid/fkey/poseId safely!)
  poseCvs.addEventListener("wheel", (e) => {
    if (state.centerMode !== "align" || !currentPose() || !state.hdImg) return;
    e.preventDefault();
    const p = currentPose();
    const factor = e.deltaY < 0 ? 1.025 : 0.975;
    const oldW = p.draw_w, oldH = p.draw_h;
    p.draw_w = Math.round(Math.max(8, Math.min(240, oldW * factor)) * 4) / 4;
    p.draw_h = Math.round(Math.max(8, Math.min(240, oldH * factor)) * 4) / 4;
    // Keep horizontal center steady while scaling
    p.off_x = Math.round((p.off_x - (p.draw_w - oldW) * 0.5) * 4) / 4;
    $("inOffX").value = p.off_x;
    $("inDrawW").value = p.draw_w;
    $("inDrawH").value = p.draw_h;
    drawPoseCanvas();
    const cap = { pid: state.pid, fkey: state.fkey, poseId: p.pose_id, off_x: p.off_x, off_y: p.off_y, draw_w: p.draw_w, draw_h: p.draw_h };
    clearTimeout(poseCvs._wheelT);
    poseCvs._wheelT = setTimeout(() => saveCalibrationCaptured(cap, false), 350);
  }, { passive: false });

  async function saveCalibrationCaptured(cap, showToast = true) {
    if (!cap || !cap.pid || !cap.fkey || !cap.poseId) return;
    try {
      const res = await api("PATCH", `/api/v1/projects/${encodeURIComponent(cap.pid)}/fighters/${encodeURIComponent(cap.fkey)}/poses/${encodeURIComponent(cap.poseId)}`, {
        off_x: Number(cap.off_x),
        off_y: Number(cap.off_y),
        draw_w: Number(cap.draw_w),
        draw_h: Number(cap.draw_h),
      });
      if (state.pid === cap.pid && state.fkey === cap.fkey) {
        const cur = (state.fighter?.poses || []).find((x) => x.pose_id === cap.poseId);
        if (cur) Object.assign(cur, res.pose);
        renderPoseList();
        if (showToast) toast("✅ 对齐参数已保存");
        refreshAuditAndDiff();
      }
    } catch (err) {
      if (state.pid === cap.pid) toast(err.message, "err");
    }
  }

  async function saveCurrentCalibration(showToast = true) {
    const p = currentPose();
    if (!p) return;
    clearTimeout(poseCvs._wheelT);
    return saveCalibrationCaptured({
      pid: state.pid,
      fkey: state.fkey,
      poseId: p.pose_id,
      off_x: Number($("inOffX").value),
      off_y: Number($("inOffY").value),
      draw_w: Number($("inDrawW").value),
      draw_h: Number($("inDrawH").value),
    }, showToast);
  }

  // ---------------- 60FPS ANIMATION SEQUENCE PLAYER ----------------
  function populateAnimSelector() {
    const sel = $("selAnimSeq");
    const anims = state.fighter?.animations || [];
    if (!anims.length) {
      sel.innerHTML = `<option value="-1">顺序轮播全部动作帧</option>`;
      state.animSeqId = -1;
      return;
    }
    sel.innerHTML = anims.map((a) => `<option value="${a.id}">#${a.id} ${a.name} (${a.frames.length}帧)</option>`).join("")
                  + `<option value="-1">顺序轮播全部动作帧</option>`;
    state.animSeqId = anims[0].id;
    state.animIdx = 0;
  }

  function getActiveAnimFrames() {
    const anims = state.fighter?.animations || [];
    const found = anims.find((a) => a.id === Number(state.animSeqId));
    if (found && found.frames.length > 0) return found.frames;
    return (state.fighter?.poses || []).map((p) => ({ rom_idx: p.rom_idx, pose_id: p.pose_id, dur: 6, dx: 0, dy: 0 }));
  }

  async function ensureAnimFrameImg(pose) {
    if (!pose) return null;
    const key = `${pose.pose_id}_${pose.has_hd ? pose.hd_sha1 : "ref"}`;
    if (state.animImgCache.has(key)) return state.animImgCache.get(key);
    const base = `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/${encodeURIComponent(pose.pose_id)}`;
    const url = pose.has_hd ? `${base}/hd.png?v=${state.imgCacheBust}` : `${base}/ref.png?scale=4`;
    const im = await loadImage(url);
    state.animImgCache.set(key, im);
    return im;
  }

  function drawAnimFrame(ctx, W, H) {
    const seq = getActiveAnimFrames();
    if (!seq.length) return;
    const kf = seq[state.animIdx % seq.length];
    const poses = state.fighter?.poses || [];
    const pose = poses.find((p) => (kf.pose_id && p.pose_id === kf.pose_id) || p.rom_idx === kf.rom_idx);
    $("lblAnimFrame").textContent = `帧 ${(state.animIdx % seq.length) + 1}/${seq.length} · rom=${kf.rom_idx} (${pose?.has_hd ? "HD" : "REF"})`;

    const z = state.zoom;
    const groundY = Math.round(H * 0.82);
    ctx.strokeStyle = "rgba(52,211,153,0.7)";
    ctx.lineWidth = 1.5;
    ctx.setLineDash([6, 4]);
    ctx.beginPath(); ctx.moveTo(0, groundY); ctx.lineTo(W, groundY); ctx.stroke();
    ctx.setLineDash([]);

    if (!pose) return;
    const key = `${pose.pose_id}_${pose.has_hd ? pose.hd_sha1 : "ref"}`;
    const im = state.animImgCache.get(key);
    if (!im) {
      ensureAnimFrameImg(pose).then(() => drawPoseCanvas());
      return;
    }
    const mdW = pose.md_w * z, mdH = pose.md_h * z;
    const mdX0 = Math.round((W - mdW) / 2) + (kf.dx || 0) * z;
    const dw = pose.has_hd ? pose.draw_w * z : mdW;
    const dh = pose.has_hd ? pose.draw_h * z : mdH;
    const ox = pose.has_hd ? pose.off_x * z : 0;
    const oy = pose.has_hd ? (((pose.flags & 1) ? pose.off_y : 0) * z) : 0;
    const hy = groundY - dh + oy + (kf.dy || 0) * z;
    ctx.imageSmoothingEnabled = Boolean(pose.has_hd);
    ctx.drawImage(im, mdX0 + ox, hy, dw, dh);
  }

  function stopAnimPlayback() {
    state.animPlaying = false;
    if (state.animTimer) cancelAnimationFrame(state.animTimer);
    state.animTimer = null;
    $("btnAnimPlay").textContent = "▶ 播放";
  }

  function startAnimPlayback() {
    state.animPlaying = true;
    $("btnAnimPlay").textContent = "⏸ 暂停";
    let lastT = performance.now();
    let acc = 0;
    const loop = (now) => {
      if (!state.animPlaying) return;
      const dt = (now - lastT) / 1000;
      lastT = now;
      const seq = getActiveAnimFrames();
      if (seq.length > 0) {
        acc += dt * 60.0 * state.animSpeed;
        const curDur = Math.max(1, seq[state.animIdx % seq.length].dur || 5);
        if (acc >= curDur) {
          acc -= curDur;
          state.animIdx = (state.animIdx + 1) % seq.length;
        }
        drawPoseCanvas();
      }
      state.animTimer = requestAnimationFrame(loop);
    };
    state.animTimer = requestAnimationFrame(loop);
  }

  // ---------------- POSE UPLOAD & OPS ----------------
  async function uploadPoseFile(file) {
    const p = currentPose();
    if (!p || !file) return;
    try {
      const b64 = await fileToBase64(file);
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/${encodeURIComponent(p.pose_id)}/hd`, {
        png_b64: b64,
        strip_bg: $("selStripBg").value,
        defringe: $("chkDefringe").checked,
        auto_calibrate: $("chkAutoCalib").checked,
      });
      Object.assign(p, res.pose);
      state.animImgCache.clear();
      await selectPose(p.pose_id);
      await refreshProjectOnly();
      toast(`✅ 已导入 ${p.pose_id} 高清帧 (${p.hd_w}×${p.hd_h})`);
    } catch (err) { toast(err.message, "err"); }
  }

  async function runPoseOp(op, params = {}) {
    const p = currentPose();
    if (!p) return;
    try {
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/${encodeURIComponent(p.pose_id)}/process`, { op, params });
      Object.assign(p, res.pose);
      state.animImgCache.clear();
      await selectPose(p.pose_id);
      await refreshProjectOnly();
      toast(`✅ 已执行处理: ${op}`);
    } catch (err) { toast(err.message, "err"); }
  }

  // ---------------- PORTRAITS TAB ----------------
  function renderPortraitsGrid() {
    const grid = $("portraitsGrid");
    const list = state.project?.fighters || [];
    if (!list.length) {
      grid.innerHTML = `<div class="muted-text" style="padding:14px">工程中暂无角色，点击上方「＋ 补齐全部 11 位原版角色」或在角色 L4 页添加自定义角色。</div>`;
      return;
    }
    const cb = ++state.imgCacheBust;
    grid.innerHTML = list.filter((f) => f.color_slot === 0).map((f) => {
      const base = `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(f.fighter_key)}`;
      const hdSrc = f.has_portrait_hd ? `${base}/portrait.png?v=${cb}` : `${base}/portrait-ref.png?scale=8&v=${cb}`;
      return `
        <div class="port-card ${f.kind === "custom" ? "custom-card" : ""}" data-fkey="${f.fighter_key}">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <strong>${f.kind === "custom" ? "🆕 " : ""}${f.name_zh}</strong>
            <span class="pill ${f.portrait_modified ? "pill-mod" : (f.has_portrait_hd ? "pill-hd" : "pill-ref")}">
              ${f.portrait_modified ? "已修改" : (f.has_portrait_hd ? "已导入 HD" : "原版参考")}
            </span>
          </div>
          <div class="port-pair">
            <div class="port-img-box" title="原版 32×32 参考头像">
              <img src="${base}/portrait-ref.png?scale=4&v=${cb}" alt="ref" />
            </div>
            <div class="port-hud-sim" title="模拟局内 HD-2D 血条头像框">
              <div class="port-hud-avatar"><img src="${hdSrc}" alt="hd" /></div>
              <div class="hud-bars">
                <div style="font-weight:700;font-size:12px">${f.name_zh}</div>
                <div class="hud-hp"></div>
                <div class="hud-sp"></div>
              </div>
            </div>
          </div>
          <div class="btn-grid-2">
            <button class="btn btn-xs btn-secondary port-up-btn" data-fkey="${f.fighter_key}">📤 上传 256×256 头像</button>
            <button class="btn btn-xs btn-ghost port-rst-btn" data-fkey="${f.fighter_key}">↩ 还原 / 清除</button>
          </div>
        </div>
      `;
    }).join("");

    grid.querySelectorAll(".port-up-btn").forEach((btn) => {
      btn.onclick = () => {
        const inp = document.createElement("input");
        inp.type = "file"; inp.accept = "image/*";
        inp.onchange = async () => {
          const file = inp.files?.[0];
          if (!file) return;
          try {
            const fk = btn.getAttribute("data-fkey");
            const b64 = await fileToBase64(file);
            await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(fk)}/portrait`, {
              png_b64: b64, size: 256,
            });
            await refreshProjectOnly();
            toast(`✅ 已更新 ${fk} 高清头像`);
          } catch (err) { toast(err.message, "err"); }
        };
        inp.click();
      };
    });
    grid.querySelectorAll(".port-rst-btn").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const fk = btn.getAttribute("data-fkey");
          await api("DELETE", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(fk)}/portrait?reset=1`);
          await refreshProjectOnly();
          toast(`✅ 已还原 ${fk} 头像`);
        } catch (err) { toast(err.message, "err"); }
      };
    });
  }

  // ---------------- STAGES L3 DUAL-PLANE TAB ----------------
  function renderStagesList() {
    const el = $("stagesList");
    const list = state.project?.stages || [];
    el.innerHTML = list.map((s) => {
      const act = s.stage_id === state.stageId ? "active" : "";
      const bTag = s.has_plane_b ? `<span class="pill ${s.plane_b_modified ? "pill-mod" : "pill-hd"}">B</span>` : `<span class="pill pill-ref">B</span>`;
      const aTag = s.has_plane_a ? `<span class="pill ${s.plane_a_modified ? "pill-mod" : "pill-hd"}">A</span>` : `<span class="pill pill-ref">A</span>`;
      return `
        <div class="pose-item ${act}" data-sid="${s.stage_id}">
          <div style="min-width:0">
            <div><strong>${s.name_zh.split(" (")[0]}</strong></div>
            <div class="pose-sub">stage_${String(s.stage_id).padStart(2, "0")}</div>
          </div>
          <div style="display:flex;gap:3px">${bTag}${aTag}</div>
        </div>
      `;
    }).join("");
    el.querySelectorAll(".pose-item").forEach((it) => {
      it.onclick = () => selectStage(Number(it.getAttribute("data-sid")));
    });
  }

  async function selectStage(sid) {
    state.stageId = sid;
    renderStagesList();
    const sinfo = (state.project?.stages || []).find((s) => s.stage_id === sid);
    if (!sinfo) return;
    $("stageTitleBar").textContent = sinfo.name_zh;
    $("stageNoteHint").textContent = sinfo.notes_zh;
    const cb = ++state.imgCacheBust;
    const base = `/api/v1/projects/${encodeURIComponent(state.pid)}/stages/${sid}`;
    const [imgB, imgA, imgG] = await Promise.all([
      sinfo.has_plane_b ? loadImage(`${base}/plane_b.png?v=${cb}`) : Promise.resolve(null),
      sinfo.has_plane_a ? loadImage(`${base}/plane_a.png?v=${cb}`) : Promise.resolve(null),
      loadImage(`${base}/guide.png`),
    ]);
    state.stageImgB = imgB;
    state.stageImgA = imgA;
    state.stageGuideImg = imgG;
    drawStageCanvas();
  }

  function drawStageCanvas() {
    const cvs = $("stageCanvas");
    const ctx = cvs.getContext("2d");
    const W = cvs.width, H = cvs.height;
    ctx.fillStyle = "#090e1c";
    ctx.fillRect(0, 0, W, H);

    const drawTiled = (im, scrollPx) => {
      if (!im) return;
      const sx = (((scrollPx % 2048) + 2048) % 2048) * (W / 2048);
      ctx.drawImage(im, -sx, 0, W, H);
      ctx.drawImage(im, W - sx, 0, W, H);
    };

    const baseScroll = state.stageSeam ? 1024 : state.stageScroll;
    if (state.stageImgB) drawTiled(state.stageImgB, state.stageSeam ? 1024 : baseScroll * 0.5);
    if (state.stageImgA) drawTiled(state.stageImgA, baseScroll);

    // Simulated lighting (uGain / uFlash)
    if (state.stageLight === "dusk") {
      ctx.fillStyle = "rgba(180, 75, 25, 0.28)";
      ctx.fillRect(0, 0, W, H);
    } else if (state.stageLight === "night") {
      ctx.fillStyle = "rgba(8, 16, 48, 0.55)";
      ctx.fillRect(0, 0, W, H);
    } else if (state.stageLight === "flash") {
      ctx.fillStyle = "rgba(255, 255, 255, 0.45)";
      ctx.fillRect(0, 0, W, H);
    }

    if (state.stageGuide && state.stageGuideImg) {
      ctx.save();
      ctx.globalAlpha = (!state.stageImgB && !state.stageImgA) ? 0.95 : 0.35;
      ctx.drawImage(state.stageGuideImg, 0, 0, W, H);
      ctx.restore();
    }
    if (state.stageSeam) {
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.beginPath(); ctx.moveTo(W / 2, 0); ctx.lineTo(W / 2, H); ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  async function uploadStagePlane(plane, file) {
    if (!state.pid || !file) return;
    try {
      const b64 = await fileToBase64(file);
      await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/stages/${state.stageId}/${plane}`, {
        png_b64: b64, auto_resize: true,
      });
      await refreshProjectOnly();
      await selectStage(state.stageId);
      toast(`✅ 已更新 Stage ${String(state.stageId).padStart(2, "0")} ${plane}`);
    } catch (err) { toast(err.message, "err"); }
  }

  // ---------------- AUDIT, DIFF & PUBLISH ----------------
  async function jumpToFirstIdlePoseAndUpload(fighterKey = "", poseId = "") {
    const fBtn = document.querySelector('.dock-btn[data-tab="fighters"]');
    if (fBtn) fBtn.click();
    const fk = fighterKey || state.fkey || state.project?.fighters?.[0]?.fighter_key || "";
    if (fk && fk !== state.fkey) {
      await selectFighter(fk);
    }
    const poses = state.fighter?.poses || [];
    const idlePose = (poseId && poses.find((p) => p.pose_id === poseId))
      || poses.find((p) => /idle|待机/i.test(p.anim_label || "") || Number(p.rom_idx) === 1 || Number(p.rom_idx) === 0)
      || poses[0];
    if (idlePose) {
      await selectPose(idlePose.pose_id);
      toast(`🎯 已定位待机帧 ${idlePose.pose_id}，请选择或拖入你的第一张高清样图！`);
    }
    if ($("poseDropzone")) {
      $("poseDropzone").scrollIntoView({ behavior: "smooth", block: "center" });
    }
    if ($("filePoseUpload")) $("filePoseUpload").click();
  }

  async function refreshAuditAndDiff() {
    if (!state.pid) return;
    try {
      const [aud, dif] = await Promise.all([
        api("GET", `/api/v1/projects/${encodeURIComponent(state.pid)}/audit`),
        api("GET", `/api/v1/projects/${encodeURIComponent(state.pid)}/diff`),
      ]);
      const pill = $("auditPill");
      const st = aud.stats || {};
      const ga = aud.geometry_audit || {};
      const isNotStarted = aud.status === "not_started" || aud.score_applicable === false || (st.total_assets ?? 0) === 0;
      const isPartial = aud.status === "partial_sample" || (aud.target_mode === "fighter_frames" && (st.hd_poses ?? 0) > 0 && (st.total_poses ?? 0) > 0 && st.hd_poses < st.total_poses);

      // Update Topbar Pill honestly (S03/S04: NEVER show 80/100 B when 0/97!)
      if (isNotStarted) {
        pill.textContent = `⏳ 未开始 (${st.hd_poses ?? 0}/${st.total_poses ?? 0} · 待首张样图)`;
        pill.className = "audit-pill warn";
      } else if (isPartial) {
        pill.textContent = `${aud.ok ? "🧩" : "❌"} 局部样图 ${st.hd_poses}/${st.total_poses} (${aud.ok ? "已检通过" : "几何待修"})`;
        pill.className = "audit-pill " + (aud.ok ? "warn" : "bad");
      } else {
        pill.textContent = `🏅 质检 ${aud.score}/100 (${aud.grade})`;
        pill.className = "audit-pill" + (aud.score >= 85 && aud.ok ? "" : (aud.score >= 70 && aud.ok ? " warn" : " bad"));
      }

      // Update Starter Guide Banner on Fighters tab (S03)
      const guideEl = $("hdStarterGuide");
      if (guideEl) {
        if (isNotStarted) {
          guideEl.classList.remove("hidden");
          guideEl.style.display = "flex";
          if ($("hdStarterGuideText")) {
            $("hdStarterGuideText").textContent =
              `⏳ 未开始 (${st.hd_poses ?? 0}/${st.total_poses ?? 0}) · 等待第一张样图（空包不可导出，先选待机帧导入 1 张样图即可预览与校验）`;
          }
          if ($("btnHdGuidePickIdle")) {
            $("btnHdGuidePickIdle").onclick = () => jumpToFirstIdlePoseAndUpload(aud.next_step?.fighter_key || "", aud.next_step?.pose_id || "");
          }
        } else {
          guideEl.classList.add("hidden");
          guideEl.style.display = "none";
        }
      }

      // Render Audit Summary Box cleanly for not_started / partial_sample / portrait_only / full (S03/S04)
      if (isNotStarted) {
        $("auditSummaryBox").innerHTML = `
          <div style="font-size:18px;font-weight:800;margin-bottom:8px;color:#fde68a;">
            ⏳ 尚未开始评分 <span class="badge-ver">${st.hd_poses ?? 0}/${st.total_poses ?? 0} · 未开始</span>
          </div>
          <div class="muted-xs" style="margin-bottom:8px;padding:8px 10px;border-radius:6px;background:rgba(14,116,144,0.16);border:1px solid rgba(56,189,248,0.4);">
            <div><strong>等待第一张样图：</strong>目前尚未导入任何高清帧、头像或舞台图层，暂不给出误导性总分。</div>
            <div style="margin-top:6px;">
              <button type="button" id="btnAuditJumpIdle" class="btn btn-xs btn-primary">🎨 定位待机帧并导入第一张样图</button>
            </div>
          </div>
          <div class="muted-xs" style="margin-bottom:8px;padding:6px 8px;border-radius:6px;background:rgba(15,23,42,0.55);border:1px solid rgba(148,163,184,0.3);">
            <strong>📐 原版几何专项检查：</strong> ℹ️ 暂无可检查的角色帧（已制作 0 / ${st.total_poses ?? 0} 帧，角色目标尚未通过）
          </div>
          ${(aud.hard_errors || []).length ? `<ul class="alert-list alert-err">${aud.hard_errors.map((x) => `<li>⛔ ${x}</li>`).join("")}</ul>` : ""}
        `;
        if ($("btnAuditJumpIdle")) {
          $("btnAuditJumpIdle").onclick = () => jumpToFirstIdlePoseAndUpload(aud.next_step?.fighter_key || "", aud.next_step?.pose_id || "");
        }
      } else {
        const dims = [
          ["资源覆盖率", aud.dimensions.coverage ?? 0],
          ["比例与脚底基线", aud.dimensions.alignment ?? 0],
          ["透明边/零白边", aud.dimensions.alpha_cleanliness ?? 0],
          ["GPU 图集与分辨率", aud.dimensions.gpu_budget ?? 0],
          ["合规与清单完整", aud.dimensions.compliance ?? 0],
        ];
        const gaBadge = ga.status === "pass"
          ? `✅ 通过（已检 ${ga.checked_poses ?? 0} 帧 · 0 异常）`
          : (ga.status === "not_applicable"
            ? `ℹ️ 不适用（${ga.target_mode || "portrait_only"}，保留独立头像校验）`
            : (ga.status === "no_frames"
              ? `ℹ️ 暂无可检查的角色帧（0 帧）`
              : `❌ 发现 ${ga.outlier_count ?? 0} 帧几何偏差（已检 ${ga.checked_poses ?? 0} 帧 · 阈值 ±${ga.pass_threshold_px ?? 4}px）`));
        const gaOutlierRows = (ga.outliers || []).slice(0, 8).map((o) =>
          `<li><code>${o.fighter_key || ""}/${o.pose_id}</code>: dh=${o.dh_err_px}px, cx=${o.cx_err_px}px, foot=${o.foot_err_px}px</li>`
        ).join("");
        const scopeBanner = isPartial
          ? `<div class="muted-xs" style="margin-bottom:8px;padding:6px 8px;border-radius:6px;background:rgba(245,158,11,0.14);border:1px solid rgba(251,191,36,0.4);">
               🧩 <strong>局部样图状态：</strong>已制作 <strong>${st.hd_poses}/${st.total_poses}</strong> 帧（已检查 ${ga.checked_poses ?? 0} 帧）。可导出局部测试包预览，但<strong>尚未完成整套动作</strong>，可继续补齐其余帧。
             </div>`
          : "";
        const portRows = (aud.portrait_checks || []).length
          ? `<div class="muted-xs" style="margin-bottom:6px;">🖼️ 头像独立校验：${aud.portrait_checks.map((p) => `${p.fighter_key} ${p.width}×${p.height} ${p.ok ? "✅" : "❌ " + p.issues.join("；")}`).join(" · ")}</div>`
          : "";
        const allClean = Boolean(
          aud.ok
          && aud.full_set_complete
          && !(aud.hard_errors || []).length
          && !(aud.warnings || []).length
          && (ga.status === "pass" || ga.status === "not_applicable")
        );
        const tailBanner = allClean
          ? `<div class="muted-xs mt-8" style="color:#6ee7b7">✅ 整套检查项全部通过，零警告！</div>`
          : (aud.ok && isPartial && !(aud.warnings || []).length
            ? `<div class="muted-xs mt-8" style="color:#fde68a">🧩 已导入样图检查通过（${st.hd_poses}/${st.total_poses}），整套尚未完成，请继续补帧。</div>`
            : (!aud.ok
              ? `<div class="muted-xs mt-8" style="color:#fca5a5">⛔ 存在未通过项（几何或硬性阻断未通过，不能视为已通过）。</div>`
              : ""));

        $("auditSummaryBox").innerHTML = `
          <div style="font-size:20px;font-weight:800;margin-bottom:8px">
            ${isPartial ? `局部样图参考分 ${aud.score} / 100` : `总分 ${aud.score} / 100`} <span class="badge-ver">${aud.grade} 级</span>
          </div>
          ${scopeBanner}
          ${portRows}
          <div class="muted-xs" style="margin-bottom:8px;padding:6px 8px;border-radius:6px;background:rgba(14,116,144,0.14);border:1px solid rgba(56,189,248,0.35)">
            <strong>📐 独立原版几何专项检查：</strong> ${gaBadge}
            ${state.fkey && ga.status !== "not_applicable" ? ` <button type="button" id="btnAuditAlignGeom" class="btn btn-xs btn-primary" style="margin-left:8px">✨ 一键对齐原版几何</button>` : ""}
            ${gaOutlierRows ? `<ul class="alert-list alert-warn" style="margin-top:6px">${gaOutlierRows}</ul>` : ""}
          </div>
          ${dims.map(([lbl, v]) => `
            <div class="dim-row">
              <span>${lbl}</span>
              <div class="dim-track"><div class="dim-fill" style="width:${(v / 20) * 100}%"></div></div>
              <span class="mono">${v}/20</span>
            </div>
          `).join("")}
          <div class="muted-xs mt-8">已制作范围: ${aud.coverage_summary || st.total_assets} · 总高清资源: ${st.total_assets} · 已修改帧: ${st.modified_poses} · 抽样平均白边率: ${st.avg_white_fringe_pct}%</div>
          ${(aud.hard_errors || []).length ? `<ul class="alert-list alert-err">${aud.hard_errors.map((x) => `<li>❌ ${x}</li>`).join("")}</ul>` : ""}
          ${(aud.warnings || []).length ? `<ul class="alert-list alert-warn">${aud.warnings.map((x) => `<li>⚠️ ${x}</li>`).join("")}</ul>` : ""}
          ${tailBanner}
        `;
        if ($("btnAuditAlignGeom") && state.fkey) {
          $("btnAuditAlignGeom").onclick = async () => {
            try {
              toast("正在按原版几何对齐当前角色全部帧（保护分离特效主体）...");
              await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/align-vanilla-geometry`, { preserve_detached_fx_body: true });
              await refreshAuditAndDiff();
              toast("✅ 已完成原版几何对齐并刷新专项复检！");
            } catch (e) { toast(e.message, "err"); }
          };
        }
      }

      const fRows = (dif.fighters || []).map((f) => `
        <li><strong>${f.name_zh}</strong> (${f.fighter_key}): 改动帧 ×${f.modified_poses_cnt}${f.portrait_modified ? " · 头像已改" : ""}</li>
      `).join("");
      const sRows = (dif.stages || []).map((s) => `
        <li><strong>${s.name_zh}</strong>: ${s.plane_b_modified ? "Plane B 已改 " : ""}${s.plane_a_modified ? "Plane A 已改" : ""}</li>
      `).join("");
      // A6: NEVER tell a 0-asset empty HD pack "可直接导出完整包"!
      ["btnTopExportFull", "btnTopExportPatch", "btnPubExportFull", "btnPubExportPatch"].forEach((bid) => {
        const b = $(bid);
        if (!b) return;
        b.disabled = Boolean(isNotStarted);
        b.title = isNotStarted ? "0 资源空包不可导出，请先在【角色 L4】导入第一张高清样图或头像" : "";
      });
      $("diffSummaryBox").innerHTML = `
        <div class="muted-xs">来源底包：<code>${dif.base_pack_id || "全新原创工程"}</code></div>
        ${isNotStarted
          ? `<p class="muted-text" style="color:#fde68a;">⏳ 当前工程尚未导入任何高清素材（0 资源空包不可导出完整包或补丁包）。请先在【角色 L4】定位待机帧导入第一张样图，或导入头像后再质检与导出。</p>`
          : (dif.has_changes
            ? `<ul class="alert-list">${fRows}${sRows}</ul>`
            : `<p class="muted-text">当前尚未产生相对底包的增量修改（已含 ${st.total_assets ?? 0} 项高清资源；修改任意动作帧/头像/舞台后可导出轻量补丁包）。</p>`)}
      `;
    } catch (err) {
      console.error(err);
    }
  }

  function populatePublishTab() {
    const m = state.project?.meta;
    if (!m) return;
    $("metaNameZh").value = m.name_zh || "";
    $("metaNameEn").value = m.name_en || "";
    $("metaVersion").value = m.version || "1.0.0";
    $("metaAuthor").value = m.author || "Community";
    $("metaPriority").value = m.priority ?? 100;
    $("metaDescZh").value = m.description_zh || "";
    $("metaDescEn").value = m.description_en || "";

    const flist = state.project.fighters || [];
    $("selPtFighter").innerHTML = flist.map((f) => `<option value="${f.fighter_key}">${f.kind === "custom" ? "🆕 " : ""}${f.name_zh}</option>`).join("")
      || `<option value="">默认原版浦饭</option>`;
    $("selPtStage").innerHTML = (state.project.stages || []).map((s) => `<option value="${s.stage_id}">${s.name_zh}</option>`).join("");
  }

  const HD_TAB_INFO = {
    fighters: {
      name: "角色 L4",
      focus: "为原版 11 角色或自定义 .yyhchar 角色（custom:<mod_id>）导出 4×4 编号参考网格，先锁定 Sheet 1 赛璐璐画风与描边粗细再铺量，调用 /poses/import-sheet（edge_inset=6, strip_bg='auto', use_ref_key=true 护白衣去白边并 1:1 稳脚校准），按需全局比例微调或一键派生 2P-4P 异色皮肤",
    },
    portraits: {
      name: "头像 L3",
      focus: "为角色绘制或替换 256×256 RGBA 高清战斗头像（朝右经典半身构图，与 1990s 赛璐璐风格统一），通过 POST /fighters/{fkey}/portrait 导入并在实机选人/战斗 HUD 复核",
    },
    stages: {
      name: "舞台 L3",
      focus: "制作或精修 8 张原版舞台的 2048×1024 双层高清底图（Plane B 远景无缝 RGB + Plane A 前景抠天透明 RGBA），执行 seamless/strip_white/grade 压光突显人物并在接缝与安全区模式复核",
    },
    diff: {
      name: "差异质检",
      focus: "运行 GET /audit（五维质检≥85 分、白边率<5%、0 硬错误）与 GET /diff，导出 /contact-sheet.png 逐帧视觉复检去白边、肢体裁切与身高一致性",
    },
    publish: {
      name: "发布/API",
      focus: "调用 POST /playtest 在真实 OpenGL 3.3 yyh_hd.dll（自动叠层已启用高清底包）中抓拍待机与必杀技截图，确认 l4_hits[0]==true 后导出完整包或轻量增量补丁包 .yyhpack 并安装至启动器 hd_packs/",
    },
  };

  function updatePromptSectionLabel() {
    const info = HD_TAB_INFO[state.activeTab] || HD_TAB_INFO.fighters;
    if ($("apmSectionTitle")) $("apmSectionTitle").textContent = `🎯 仅针对当前板块：${info.name}`;
  }

  const HD_TAB_INFO_EN = {
    fighters: {
      name: "Fighters L4",
      focus: "Export numbered 4×4 reference grids for any of the 11 vanilla fighters or custom .yyhchar fighters (custom:<mod_id>), lock Sheet 1 cel-anime ink & shading before scaling up, call /poses/import-sheet (edge_inset=6, strip_bg='auto', use_ref_key=true for white-safe defringe + 1:1 foot-lock), then run batch-calibrate or 1-click 2P–4P alt color skins as needed",
    },
    portraits: {
      name: "Portraits L3",
      focus: "Draw or replace 256×256 RGBA HD battle portraits (classic right-facing bust matching 1990s cel-anime linework), import via POST /fighters/{fkey}/portrait, and verify in live select/combat HUD",
    },
    stages: {
      name: "Stages L3",
      focus: "Craft or refine 2048×1024 dual-plane HD layers for the 8 vanilla stages (Plane B seamless RGB far layer + Plane A transparent-sky RGBA foreground), run seamless/strip_white/grade, and verify in seam & safe-zone view",
    },
    diff: {
      name: "Audit & Diff",
      focus: "Run GET /audit (5-dimension score ≥ 85, white fringe < 5%, 0 hard errors) and GET /diff, and inspect /contact-sheet.png frame-by-frame for haloing, limb clipping, and height consistency",
    },
    publish: {
      name: "Publish / API",
      focus: "Run POST /playtest in real OpenGL 3.3 yyh_hd.dll (auto-stacking active base packs) to capture idle & special shots proving l4_hits[0]==true, then export/install a Full or Lightweight Patch .yyhpack to hd_packs/",
    },
  };

  function buildHdAgentPrompt(preset = "auto") {
    const isEn = window.__yyhGetLang?.() === "en";
    const base = window.location.origin;
    const pid = state.pid || "";
    const fkey = state.fkey || "";
    const pidLbl = pid ? `"${pid}"` : (isEn ? "(no HD pack selected yet — create or pick one first)" : "（尚未选中高清包工程——请先新建或选定目标高清包）");
    const fkeyLbl = fkey ? `"${fkey}"` : (isEn ? "(no fighter selected yet)" : "（尚未选中角色键）");
    const tabInfo = (isEn ? HD_TAB_INFO_EN : HD_TAB_INFO)[state.activeTab] || (isEn ? HD_TAB_INFO_EN.fighters : HD_TAB_INFO.fighters);
    const isRemix = Boolean(state.project?.meta?.base_pack_id || state.project?.meta?.source_pack_id || state.project?.source_pack_id);
    const mode = preset === "auto" ? (isRemix ? "remix_patch" : "custom_hd") : preset;

    if (isEn) {
      if (mode === "remix_patch") {
        return [
          `Act as my AI Agent for Yu Yu Hakusho: Makyou Toitsusen — HD Pack Studio to [import an existing HD pack, refine targeted assets, and export a lightweight incremental Patch Pack (.yyhpack)].`,
          ``,
          `1. Service Discovery & Rules (Read First):`,
          `- HD Pack Studio URL: ${base} (first call GET ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json, ${base}/api/v1/catalog; locally you can use \`from hd_studio.studio_client import HDStudioClient; api = HDStudioClient("${base}")\`)`,
          `- If present in workspace, read: .agents/skills/yyh-hd-pack-creator/SKILL.md`,
          `- Compliance red line: Never modify original .md ROMs or package raw ROM reference images into exported .yyhpack files.`,
          `- Active context: Project ${pidLbl} · Fighter Key ${fkeyLbl} · Active Tab [${tabInfo.name}]`,
          ``,
          `2. Remix Patch Workflow & Verification Gates:`,
          `- If not yet unpacked, check installed_hd_packs in /catalog and call POST /api/v1/projects/import-pack (e.g., yyh_hd_complete_v2).`,
          `- Refine target frames/portraits/stages with replacement art, defringe, color grading, or foot/scale calibration (auto_calibrate / batch-calibrate).`,
          `- Must pass: GET /diff, GET /audit (≥85/100, 0 hard errors), visual check of /contact-sheet.png?only_modified=1, and POST /playtest (mode="patch" headless OpenGL 3.3 verifying l4_hits[0]==true), then export/install with mode="patch" (in-game Ctrl+F7 hot-reload).`,
          ``,
          `[Specific fighters / frames / stages I want to refine:]`,
        ].join("\n");
      }
      if (mode === "section") {
        const targetCtx = state.activeTab === "stages"
          ? `Active Stage: Stage ${String(state.stageId).padStart(2, "0")}`
          : `Fighter Key: ${fkey}${state.poseId ? ` · Frame: ${state.poseId}` : ""}`;
        return [
          `Act as my YYH HD Pack Studio AI Agent focused on the [${tabInfo.name}] tab.`,
          ``,
          `1. Studio Connection & Context:`,
          `- HD Pack Studio URL: ${base} (first read GET ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json, ${base}/api/v1/catalog)`,
          `- Target project: ${pid} · ${targetCtx}`,
          `- Skill reference: .agents/skills/yyh-hd-pack-creator/SKILL.md`,
          `- Compliance red line: Zero copyrighted ROM assets; never touch original ROMs or embed reference grids into .yyhpack.`,
          ``,
          `2. Focus Tasks for This Tab:`,
          `- ${tabInfo.focus}.`,
          `- Provide verification evidence via /audit (≥85/100), /contact-sheet.png, and /playtest OpenGL 3.3 live capture; if any local tool/asset is missing, finish all reachable steps and report what is missing.`,
          ``,
          `[Specific edits I want in this section:]`,
        ].join("\n");
      }
      return [
        `Act as my AI Agent for Yu Yu Hakusho: Makyou Toitsusen — HD Pack Studio to create an [L4 Cel-Anime HD Pack (.yyhpack)] (supports all 11 vanilla fighters and any custom .yyhchar fighter).`,
        ``,
        `1. Service Discovery & Rules (Read First):`,
        `- HD Pack Studio URL: ${base} (first call GET ${base}/api/v1/agent-guide, ${base}/api/v1/openapi.json, ${base}/api/v1/catalog; locally you can use \`from hd_studio.studio_client import HDStudioClient; api = HDStudioClient("${base}")\`)`,
        `- If present in workspace, read: .agents/skills/yyh-hd-pack-creator/SKILL.md`,
        `- Compliance red line: Never modify original .md ROMs or bundle reference grids into .yyhpack; custom fighters use fighter_key="custom:<mod_id>" decoupled from ROM slots.`,
        `- Active context: Project "${pid}" · Fighter Key "${fkey}" · Active Tab [${tabInfo.name}]`,
        ``,
        `2. Recommended End-to-End Workflow & Quality Gates:`,
        `- (1) Export Reference Grids: Call /export-ref-grids to export numbered 4×4 pose grids and 256×256 portrait refs.`,
        `- (2) Lock Style Before Scaling Up: Generate the portrait + Sheet 1 first for my visual approval (1990s cel-anime linework, crisp hard shadows, accurate details), then anchor all remaining sheets to Sheet 1 to prevent style drift.`,
        `- (3) Smart Slicing & Strict Native Geometry Lock: Import each sheet via /poses/import-sheet (edge_inset=6, strip_bg="auto", use_ref_key=true for white-clothing-safe defringe + 1:1 foot-lock), ALWAYS run POST /fighters/{fkey}/align-vanilla-geometry (preserve_detached_fx_body=true) & verify GET /fighters/{fkey}/geometry-audit?max_px_err=4.0 returns ok=true so ZERO frames jump in size, then optionally derive 2P–4P alt skins via generate-alt-skin.`,
        `- (4) Triple Verification Delivery: GET /audit (≥85/100, 0 hard errors, white fringe <5%) → inspect /contact-sheet.png → POST /playtest in live OpenGL 3.3 yyh_hd.dll stacked over active packs (confirming l4_hits[0]==true), then export/install .yyhpack (Ctrl+F7 hot-reload).`,
        ``,
        `[Fighters / skins / art-style requirements (leave blank to inspect /catalog options first):]`,
      ].join("\n");
    }

    if (mode === "remix_patch") {
      return [
        `请作为我的《幽游白书 · 魔强统一战》高清工坊 AI Agent，协助【导入已有高清包进行二次精修并导出轻量增量补丁包（.yyhpack）】。`,
        ``,
        `1. 服务发现与规范（先读再动工）：`,
        `- 高清工坊地址：${base}（先调用 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog；本地可用 \`from hd_studio.studio_client import HDStudioClient; api = HDStudioClient("${base}")\`）`,
        `- 若工作区存在请先阅读：.agents/skills/yyh-hd-pack-creator/SKILL.md`,
        `- 合规红线：严禁修改原版 .md ROM，严禁将原版参考图打入导出的 .yyhpack。`,
        `- 当前上下文：工程 ${pidLbl} · 当前角色键 ${fkeyLbl} · 当前板块【${tabInfo.name}】`,
        ``,
        `2. 增量精修工作流与验收门禁：`,
        `- 如尚未解包，请先查 /catalog 的 installed_hd_packs 并调用 POST /api/v1/projects/import-pack 解包底包（如 yyh_hd_complete_v2）。`,
        `- 对目标帧/头像/舞台进行替换、去白边（defringe）、调色（grade）或脚底/比例校准（auto_calibrate / batch-calibrate）。`,
        `- 必须通过：GET /diff 核对改动范围、GET /audit（≥85 分，0 硬错误）、/contact-sheet.png?only_modified=1 视觉复检、POST /playtest（mode="patch" 无头 OpenGL 3.3 抓拍确认 l4_hits[0]==true），再以 mode="patch" 导出或安装至启动器（游戏中按 Ctrl+F7 可热重载）。`,
        ``,
        `【我想精修的具体角色/帧/舞台是：】`,
      ].join("\n");
    }

    if (mode === "section") {
      const targetCtx = state.activeTab === "stages"
        ? `当前舞台 ID: Stage ${String(state.stageId).padStart(2, "0")}`
        : `当前角色键: ${fkey}${state.poseId ? ` · 当前帧: ${state.poseId}` : ""}`;
      return [
        `请作为我的《幽游白书 · 魔强统一战》高清工坊 Agent，聚焦处理【${tabInfo.name}】板块。`,
        ``,
        `1. 工坊连接与上下文：`,
        `- 高清工坊地址：${base}（先读 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog）`,
        `- 目标工程：${pid} · ${targetCtx}`,
        `- 参考技能：.agents/skills/yyh-hd-pack-creator/SKILL.md`,
        `- 合规红线：零版权底图，绝不修改原版 ROM，绝不把参考网格打入 .yyhpack。`,
        ``,
        `2. 本板块重点任务：`,
        `- ${tabInfo.focus}。`,
        `- 完成后请用 /audit（≥85 分）、/contact-sheet.png 视觉图与 /playtest OpenGL 3.3 实机截图提供验收证据；若缺少某项工具或素材，请完成可达步骤并写明缺项。`,
        ``,
        `【我在这块的具体精修需求：】`,
      ].join("\n");
    }

    // Default: "custom_hd" — Full L4 Cel-Anime HD Pack Workflow
    return [
      `请作为我的《幽游白书 · 魔强统一战》高清工坊 AI Agent，协助制作一套【L4 赛璐璐高清扩展包（.yyhpack）】（支持原版 11 角色与任意自定义 .yyhchar 角色）。`,
      ``,
      `1. 服务发现与规范（先读再动工）：`,
      `- 高清工坊地址：${base}（先调用 GET ${base}/api/v1/agent-guide、${base}/api/v1/openapi.json、${base}/api/v1/catalog；本地可用 \`from hd_studio.studio_client import HDStudioClient; api = HDStudioClient("${base}")\`）`,
      `- 若工作区存在请先阅读：.agents/skills/yyh-hd-pack-creator/SKILL.md`,
      `- 合规红线：严禁修改原版 .md ROM，严禁将原版参考网格打入 .yyhpack；自定义角色使用 fighter_key="custom:<mod_id>" 与 ROM 槽位完全解耦。`,
      `- 当前上下文：工程 ${pidLbl} · 当前角色键 ${fkeyLbl} · 当前板块【${tabInfo.name}】`,
      ``,
      `2. 推荐全流程与质量门禁：`,
      `- ① 导出参考网格：调用 /export-ref-grids 导出带编号的 4×4 参考图与 256×256 头像参考。`,
      `- ② 先锁风格再铺量：先生成头像与第 1 张 4×4（Sheet 1）给我确认 1990s 赛璐璐描边、平涂硬阴影与角色细节，确认后再以 Sheet 1 为锚点批量绘制其余分页，杜绝画风漂移。`,
      `- ③ 智能切片 + 原版几何锁死（必跑防忽大忽小！）：逐页调用 /poses/import-sheet（edge_inset=6, strip_bg="auto", use_ref_key=true 护白衣去白边），导入后务必调用 POST /fighters/{fkey}/align-vanilla-geometry（preserve_detached_fx_body=true）并核验 GET /fighters/{fkey}/geometry-audit?max_px_err=4.0 全通过，再按需一键派生 2P-4P 异色皮肤（generate-alt-skin）。`,
      `- ④ 三重验收交付：GET /audit（≥85 分、0 硬错误、白边率<5%）→ 视觉复检 /contact-sheet.png → POST /playtest 在真实 OpenGL 3.3 yyh_hd.dll 叠层底包下实拍待机与必杀技（确认 l4_hits[0]==true），再导出/安装 .yyhpack（局内 Ctrl+F7 热重载）。`,
      ``,
      `【我想高清化的角色/皮肤/画风需求（可留空让你先查 /catalog 给我可选列表）：】`,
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

  function updateAgentPrompt() {
    updatePromptSectionLabel();
    if ($("txtAgentPrompt")) $("txtAgentPrompt").value = buildHdAgentPrompt("auto");
  }

  function openHdPromptModal(preset = "auto", prebuiltText = "") {
    const isRemix = Boolean(state.project?.meta?.base_pack_id || state.project?.meta?.source_pack_id || state.project?.source_pack_id);
    let activePreset = preset === "auto" ? (isRemix ? "remix_patch" : "custom_hd") : preset;
    const tabName = (HD_TAB_INFO[state.activeTab] || HD_TAB_INFO.fighters).name;
    $("modalBox").classList.add("modal-prompt-wide");
    const initText = prebuiltText || buildHdAgentPrompt(activePreset);
    openModal(
      "🤖 高清工坊 · AI Agent 快速启动提示词",
      `<p class="muted-xs" style="margin:0 0 8px">复制下方提示词发给你的 AI Agent（Codex / Claude Code / Antigravity / Cursor 等），可在末尾补充你的角色或画风想法。</p>
       <div class="apm-tabs" id="hdPromptModalTabs">
         <button type="button" class="btn btn-xs btn-ghost ${activePreset === "custom_hd" ? "active" : ""}" data-mp="custom_hd">✨ L4 高清包全流程</button>
         <button type="button" class="btn btn-xs btn-ghost ${activePreset === "remix_patch" ? "active" : ""}" data-mp="remix_patch">🩹 导入二改增量补丁</button>
         <button type="button" class="btn btn-xs btn-ghost ${activePreset === "section" ? "active" : ""}" data-mp="section">🎯 当前板块：${tabName}</button>
       </div>
       <textarea id="txtHdPromptModal" class="code-box" rows="14" style="width:100%;font-size:12px;line-height:1.5">${initText.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</textarea>`,
      `<button class="btn btn-ghost" id="mHdPrClose">关闭</button><button class="btn btn-primary" id="mHdPrCopy">📋 一键复制提示词</button>`
    );
    const loadPresetIntoModal = async (p) => {
      try {
        const res = await buildHdUnifiedTask(p);
        if ($("txtHdPromptModal")) $("txtHdPromptModal").value = res.prompt || "";
      } catch (err) {
        toast(`任务构建失败：${err.message}`, "err");
      }
    };
    if (!prebuiltText) loadPresetIntoModal(activePreset);
    $("hdPromptModalTabs").querySelectorAll("[data-mp]").forEach((b) => {
      b.onclick = () => {
        activePreset = b.dataset.mp;
        $("hdPromptModalTabs").querySelectorAll("[data-mp]").forEach((x) => x.classList.toggle("active", x === b));
        loadPresetIntoModal(activePreset);
      };
    });
    const cleanup = () => { $("modalBox").classList.remove("modal-prompt-wide"); closeModal(); };
    $("mHdPrClose").onclick = cleanup;
    $("mHdPrCopy").onclick = async () => {
      const ok = await copyTextSafe($("txtHdPromptModal").value);
      if (ok) {
        toast("📋 已复制高清工坊 AI Agent 提示词！");
        cleanup();
      } else {
        $("txtHdPromptModal").select();
        toast("请按 Ctrl+C 复制已选中的提示词", "err");
      }
    };
  }

  async function copyHdPrompt(preset = "auto") {
    let res;
    try {
      res = await buildHdUnifiedTask(preset);
    } catch (err) {
      toast(`高清工坊任务构建失败，未复制到剪贴板：${err.message}`, "err");
      return;
    }
    const txt = res.prompt || "";
    const ok = await copyTextSafe(txt);
    const tabName = (HD_TAB_INFO[state.activeTab] || HD_TAB_INFO.fighters).name;
    const isRemix = Boolean(state.project?.meta?.base_pack_id || state.project?.meta?.source_pack_id || state.project?.source_pack_id);
    const resolved = preset === "auto" ? (isRemix ? "remix_patch" : "custom_hd") : preset;
    const lblMap = { custom_hd: "L4 高清包全流程", remix_patch: "高清包二次精修", section: `当前板块「${tabName}」` };
    if (ok) {
      toast(`📋 已复制「${lblMap[resolved] || "高清工坊"}」Agent 提示词！直接粘贴给你的 Agent 即可开干`);
      const btn = $("btnTopCopyPrompt");
      if (btn) {
        btn.classList.add("copied");
        btn.textContent = "✅ 已复制提示词";
        clearTimeout(btn._t);
        btn._t = setTimeout(() => {
          btn.classList.remove("copied");
          btn.textContent = "🤖 复制提示词";
        }, 1800);
      }
    } else {
      openHdPromptModal(resolved, txt);
      toast("剪贴板受限，已在弹窗中展开提示词供手动复制", "err");
    }
  }

  // ---------------- EVENT WIRING ----------------
  document.querySelectorAll(".dock-btn").forEach((btn) => {
    btn.onclick = () => {
      const tab = btn.getAttribute("data-tab");
      state.activeTab = tab;
      document.querySelectorAll(".dock-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
      updateAgentPrompt();
      if (tab === "diff") refreshAuditAndDiff();
      if (tab === "stages") drawStageCanvas();
    };
  });

  $("projectSelect").onchange = (e) => selectProject(e.target.value);
  $("btnNewProject").onclick = showNewProjectModal;
  $("btnHeroNew").onclick = showNewProjectModal;
  $("btnImportPack").onclick = showImportPackModal;
  $("btnHeroImport").onclick = showImportPackModal;
  $("btnAddVanilla").onclick = showAddVanillaModal;
  $("btnAddCustom").onclick = showAddCustomModal;
  $("auditPill").onclick = () => document.querySelector('.dock-btn[data-tab="diff"]').click();

  $("poseFilter").onchange = renderPoseList;
  $("poseSearch").oninput = renderPoseList;

  $("btnModeAlign").onclick = () => {
    stopAnimPlayback();
    state.centerMode = "align";
    $("btnModeAlign").classList.add("active");
    $("btnModeAnim").classList.remove("active");
    $("alignToolbar").classList.remove("hidden");
    $("animToolbar").classList.add("hidden");
    drawPoseCanvas();
  };
  $("btnModeAnim").onclick = () => {
    state.centerMode = "anim";
    $("btnModeAnim").classList.add("active");
    $("btnModeAlign").classList.remove("active");
    $("alignToolbar").classList.add("hidden");
    $("animToolbar").classList.remove("hidden");
    drawPoseCanvas();
  };

  $("rngOnion").oninput = (e) => { state.onionAlpha = Number(e.target.value) / 100; drawPoseCanvas(); };
  $("rngZoom").oninput = (e) => { state.zoom = Number(e.target.value); $("lblZoom").textContent = `${state.zoom.toFixed(1)}x`; drawPoseCanvas(); };
  $("rngSplit").oninput = (e) => { state.splitPct = Number(e.target.value); drawPoseCanvas(); };
  $("chkGuides").onchange = (e) => { state.showGuides = e.target.checked; drawPoseCanvas(); };
  $("chkFlipH").onchange = (e) => { state.flipH = e.target.checked; drawPoseCanvas(); };
  $("selBgMode").onchange = (e) => { state.bgMode = e.target.value; drawPoseCanvas(); };
  $("selRulerFighter").onchange = async (e) => {
    const slug = e.target.value;
    state.rulerSlug = slug;
    if (slug && !state.rulerCache.has(slug)) {
      try {
        const resp = await fetch(`/api/v1/ref-silhouette/${encodeURIComponent(slug)}.png`);
        if (resp.ok) {
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const im = await loadImage(url);
          state.rulerCache.set(slug, {
            img: im,
            draw_w: Number(resp.headers.get("X-DRAW-W") || 48),
            draw_h: Number(resp.headers.get("X-DRAW-H") || 72),
            md_h: Number(resp.headers.get("X-MD-H") || 72),
          });
        }
      } catch {}
    }
    drawPoseCanvas();
  };

  $("selAnimSeq").onchange = (e) => { state.animSeqId = Number(e.target.value); state.animIdx = 0; drawPoseCanvas(); };
  $("selAnimSpeed").onchange = (e) => { state.animSpeed = Number(e.target.value); };
  $("btnAnimPlay").onclick = () => { state.animPlaying ? stopAnimPlayback() : startAnimPlayback(); };
  $("btnAnimPrev").onclick = () => { stopAnimPlayback(); const n = getActiveAnimFrames().length; if (n) state.animIdx = (state.animIdx - 1 + n) % n; drawPoseCanvas(); };
  $("btnAnimNext").onclick = () => { stopAnimPlayback(); const n = getActiveAnimFrames().length; if (n) state.animIdx = (state.animIdx + 1) % n; drawPoseCanvas(); };

  // Pose Upload + Drag&Drop
  $("poseDropzone").onclick = () => $("filePoseUpload").click();
  $("filePoseUpload").onchange = (e) => { if (e.target.files?.[0]) uploadPoseFile(e.target.files[0]); e.target.value = ""; };
  [$("poseDropzone"), $("poseCanvasWrap")].forEach((zone) => {
    zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("dragover"); });
    zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
    zone.addEventListener("drop", (e) => {
      e.preventDefault(); zone.classList.remove("dragover");
      const f = e.dataTransfer?.files?.[0];
      if (f) uploadPoseFile(f);
    });
  });

  $("btnApplyCalib").onclick = () => saveCurrentCalibration(true);
  $("btnAutoCalibOne").onclick = () => runPoseOp("auto_calibrate");
  $("btnBatchTransform").onclick = async () => {
    if (!state.pid || !state.fkey) return;
    const scale_mul = Number($("inBatchScale").value || 1.0);
    const dx = Number($("inBatchDx").value || 0);
    const dy = Number($("inBatchDy").value || 0);
    if (Math.abs(scale_mul - 1.0) < 1e-4 && Math.abs(dx) < 1e-4 && Math.abs(dy) < 1e-4) {
      toast("请先填写缩放倍数或 ΔX / ΔY 偏移量", "err");
      return;
    }
    try {
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/batch-calibrate`, {
        op: "transform", params: { scale_mul, dx, dy, keep_center: true },
      });
      $("inBatchScale").value = "1.00";
      $("inBatchDx").value = "0";
      $("inBatchDy").value = "0";
      await selectFighter(state.fkey);
      await refreshProjectOnly();
      toast(`✅ 已对全角色 ${res.updated_count} 帧应用全局比例(×${scale_mul})与偏移(${dx}, ${dy})`);
    } catch (err) { toast(err.message, "err"); }
  };
  document.querySelectorAll(".pose-op-btn").forEach((b) => {
    b.onclick = () => runPoseOp(b.getAttribute("data-op"));
  });
  $("btnDeletePoseHd").onclick = async () => {
    const p = currentPose();
    if (!p) return;
    await api("DELETE", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/${encodeURIComponent(p.pose_id)}/hd`);
    await selectFighter(state.fkey);
    await refreshProjectOnly();
    toast("已清除该帧高清图");
  };

  // Color grading sliders
  const bindGrade = (id, valId, fmt) => {
    $(id).oninput = (e) => { $(valId).textContent = fmt(Number(e.target.value)); };
  };
  bindGrade("rngBright", "valBright", (v) => v.toFixed(2));
  bindGrade("rngContrast", "valContrast", (v) => v.toFixed(2));
  bindGrade("rngSat", "valSat", (v) => v.toFixed(2));
  bindGrade("rngHue", "valHue", (v) => `${v}°`);

  function getGradeParams() {
    return {
      brightness: Number($("rngBright").value),
      contrast: Number($("rngContrast").value),
      saturation: Number($("rngSat").value),
      hue_shift: Number($("rngHue").value),
    };
  }
  $("btnGradeOne").onclick = () => runPoseOp("grade", getGradeParams());
  $("btnGradeAll").onclick = async () => {
    if (!state.pid || !state.fkey) return;
    try {
      toast("正在批量调色...");
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/batch-calibrate`, {
        op: "grade", params: getGradeParams(),
      });
      await selectFighter(state.fkey);
      await refreshProjectOnly();
      toast(`✅ 已批量调色 ${res.updated_count} 帧`);
    } catch (err) { toast(err.message, "err"); }
  };

  // Batch upload & fighter tools
  $("btnExportRefGrids").onclick = () => {
    if (!state.pid || !state.fkey) return;
    window.location.href = `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/export-ref-grids.zip?cols=4&rows=4&cell_size=256&labels=1`;
    toast(`🧩 正在打包并下载 ${state.fkey} 的 4×4 参考网格包 (.zip)...`);
  };

  $("btnImportSpriteSheet").onclick = () => {
    if (!state.pid || !state.fkey) return;
    const totalP = (state.fighter?.poses || []).length;
    const nSheets = Math.max(1, Math.ceil(totalP / 16));
    const sheetOpts = Array.from({ length: nSheets }, (_, i) => {
      const a = i * 16 + 1, b = Math.min(totalP, (i + 1) * 16);
      return `<option value="${i}">第 ${i + 1} 张网格（动作 #${a} ~ #${b}）</option>`;
    }).join("");
    openModal(
      `✂️ 导入 4×4 整图切分（护白衣智能抠图）— ${state.fkey}`,
      `
      <div class="form-grid">
        <label>目标网格页 <select id="ssIndex" class="select-ctrl">${sheetOpts}</select></label>
        <label>背景抠图
          <select id="ssBg" class="select-ctrl">
            <option value="auto" selected>自动检测白/绿底</option>
            <option value="white">强制去白底</option>
            <option value="green">强制去绿幕</option>
            <option value="none">不抠图(保留透明)</option>
          </select>
        </label>
        <label>列数 (cols) <input id="ssCols" type="number" value="4" min="1" max="8" class="input-ctrl" /></label>
        <label>行数 (rows) <input id="ssRows" type="number" value="4" min="1" max="8" class="input-ctrl" /></label>
        <label>去网格线内缩 (px) <input id="ssInset" type="number" value="6" min="0" max="24" class="input-ctrl" /></label>
        <label>高度缩放倍数 <input id="ssScale" type="number" step="0.02" value="1.00" class="input-ctrl" /></label>
      </div>
      <div class="opt-grid mt-6">
        <label class="chk-inline"><input id="ssRefKey" type="checkbox" checked /> 🛡️ 原版参考掩码引导抠图（保护白T恤/白帽/五角星，仅挖真实背景洞）</label>
        <label class="chk-inline"><input id="ssDefringe" type="checkbox" checked /> ✨ 自动去白边</label>
        <label class="chk-inline"><input id="ssCalib" type="checkbox" checked /> 📐 自动 1:1 脚底校准</label>
      </div>
      <div class="mt-8">
        <label class="field-sm">选择整张重绘网格图 (PNG / JPG / WebP) <input id="ssFile" type="file" accept="image/*" class="input-ctrl" /></label>
      </div>
      `,
      `<button class="btn btn-ghost" id="mSsNo">取消</button><button class="btn btn-primary" id="mSsGo">✂️ 开始切分并入库</button>`
    );
    $("mSsNo").onclick = closeModal;
    $("mSsGo").onclick = async () => {
      const f = $("ssFile").files?.[0];
      if (!f) { toast("请先选择整张网格大图", "err"); return; }
      try {
        $("mSsGo").disabled = true;
        $("mSsGo").textContent = "切分抠图中...";
        const b64 = await fileToBase64(f);
        const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/import-sheet`, {
          png_b64: b64,
          sheet_index: Number($("ssIndex").value || 0),
          cols: Number($("ssCols").value || 4),
          rows: Number($("ssRows").value || 4),
          strip_bg: $("ssBg").value,
          edge_inset: Number($("ssInset").value || 6),
          use_ref_key: $("ssRefKey").checked,
          defringe: $("ssDefringe").checked,
          auto_calibrate: $("ssCalib").checked,
          height_scale: Number($("ssScale").value || 1.0),
        });
        closeModal();
        await selectFighter(state.fkey);
        await refreshProjectOnly();
        toast(`✅ 已自动切分并入库 ${res.imported_count} 帧！平均白边率 ${res.avg_white_fringe_pct}%`);
      } catch (err) {
        toast(err.message, "err");
        $("mSsGo").disabled = false;
        $("mSsGo").textContent = "✂️ 开始切分并入库";
      }
    };
  };

  $("btnGenAltSkin").onclick = () => {
    if (!state.pid || !state.fkey) return;
    const presets = (state.catalog?.alt_skin_presets || [
      { id: "kof_blue", name_zh: "2P 经典苍蓝战衣" },
      { id: "shadow_purple", name_zh: "暗影紫罗兰" },
      { id: "emerald_jade", name_zh: "翠玉疾风绿" },
      { id: "crimson_gold", name_zh: "赤红战神" },
      { id: "midnight_noir", name_zh: "午夜黑曜" },
      { id: "golden_aura", name_zh: "黄金斗气" },
      { id: "custom_hue", name_zh: "自定义色相偏移" },
    ]).map((p) => `<option value="${p.id}">${p.name_zh}</option>`).join("");
    openModal(
      `🎭 一键派生 2P / 3P / 4P 异色高清皮肤 — 源: ${state.fkey}`,
      `
      <p class="muted-xs">自动基于当前角色已导入的高清帧与精确对齐参数，保留黑墨线、白衣与肤色，3 秒派生整套多 P 异色皮肤包！</p>
      <div class="form-grid mt-6">
        <label>目标槽位
          <select id="altSlot" class="select-ctrl">
            <option value="1" selected>2P 异色皮肤</option>
            <option value="2">3P 异色皮肤</option>
            <option value="3">4P 异色皮肤</option>
          </select>
        </label>
        <label>配色预设 <select id="altPreset" class="select-ctrl">${presets}</select></label>
        <label>自定义色相偏移 (°，留空用预设) <input id="altHue" type="number" step="5" placeholder="预设默认" class="input-ctrl" /></label>
        <label>饱和度倍率 <input id="altSat" type="number" step="0.05" placeholder="预设默认" class="input-ctrl" /></label>
      </div>
      <div class="opt-grid mt-6">
        <label class="chk-inline"><input id="altProtSkin" type="checkbox" checked /> 🛡️ 智能保护人物肤色不偏色</label>
        <label class="chk-inline"><input id="altProtGold" type="checkbox" checked /> 🛡️ 智能保护金发/金色高光</label>
      </div>
      `,
      `<button class="btn btn-ghost" id="mAltNo">取消</button><button class="btn btn-purple" id="mAltGo">🎭 立即生成异色皮肤</button>`
    );
    $("mAltNo").onclick = closeModal;
    $("mAltGo").onclick = async () => {
      try {
        $("mAltGo").disabled = true;
        $("mAltGo").textContent = "生成全动作异色皮肤中...";
        const body = {
          target_color_slot: Number($("altSlot").value || 1),
          preset: $("altPreset").value,
          protect_skin: $("altProtSkin").checked,
          protect_hair_gold: $("altProtGold").checked,
        };
        if ($("altHue").value.trim() !== "") body.hue_shift = Number($("altHue").value);
        if ($("altSat").value.trim() !== "") body.sat_scale = Number($("altSat").value);
        const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/generate-alt-skin`, body);
        closeModal();
        await refreshProjectOnly();
        await selectFighter(res.target_fighter_key);
        toast(`✅ 已生成 ${res.color_label} 皮肤 (${res.target_fighter_key})，共 ${res.generated_poses} 帧！`);
      } catch (err) {
        toast(err.message, "err");
        $("mAltGo").disabled = false;
        $("mAltGo").textContent = "🎭 立即生成异色皮肤";
      }
    };
  };

  $("btnBatchUpload").onclick = () => $("fileBatchUpload").click();
  $("fileBatchUpload").onchange = async (e) => {
    const files = [...(e.target.files || [])];
    if (!files.length || !state.fkey) return;
    try {
      toast(`正在批量导入 ${files.length} 张高清帧...`);
      const items = [];
      for (const f of files) {
        const stem = f.name.replace(/\.[^.]+$/, "");
        items.push({ pose_id: stem, png_b64: await fileToBase64(f) });
      }
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/poses/batch-import`, {
        items, strip_bg: $("selStripBg").value, defringe: $("chkDefringe").checked, auto_calibrate: $("chkAutoCalib").checked,
      });
      await selectFighter(state.fkey);
      await refreshProjectOnly();
      toast(`✅ 批量匹配并导入 ${res.imported_count} 帧！`);
    } catch (err) { toast(err.message, "err"); }
    e.target.value = "";
  };

  $("btnBatchDefringe").onclick = async () => {
    if (!state.fkey) return;
    const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/batch-calibrate`, { op: "defringe" });
    await selectFighter(state.fkey);
    await refreshProjectOnly();
    toast(`✅ 已一键清理 ${res.updated_count} 帧白边`);
  };
  $("btnBatchCalib").onclick = async () => {
    if (!state.fkey) return;
    const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/batch-calibrate`, { op: "auto_calibrate" });
    await selectFighter(state.fkey);
    await refreshProjectOnly();
    toast(`✅ 已一键校准 ${res.updated_count} 帧比例与脚底基线`);
  };
  $("btnExportRefs").onclick = () => {
    if (!state.fkey) return;
    openModal(
      `📤 导出 ${state.fkey} 原版 4x 参考帧（供 PS / ComfyUI 批处理）`,
      `<label class="field-sm">本地目标文件夹路径 <input id="expRefDir" class="input-ctrl" value="hd_studio/refs_export/${state.fkey.replace(":", "_")}" /></label>
       <p class="muted-xs">参考图严格保存在导出目录外，绝不会被打入最终 .yyhpack。</p>`,
      `<button class="btn btn-ghost" id="mErNo">取消</button><button class="btn btn-primary" id="mErGo">开始导出</button>`
    );
    $("mErNo").onclick = closeModal;
    $("mErGo").onclick = async () => {
      try {
        const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/export-refs`, {
          out_dir: $("expRefDir").value.trim(), scale: 4,
        });
        closeModal();
        toast(`✅ 已导出 ${res.count} 张参考帧至 ${res.out_dir}`);
      } catch (err) { toast(err.message, "err"); }
    };
  };
  $("btnOpenSheet").onclick = () => {
    if (!state.fkey) return;
    const url = `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/${encodeURIComponent(state.fkey)}/contact-sheet.png?v=${Date.now()}`;
    window.open(url, "_blank");
  };

  // Portraits batch init
  $("btnInitAll11Portraits").onclick = async () => {
    if (!state.pid) return;
    toast("正在补齐 11 位原版角色槽位...");
    for (const f of (state.catalog?.vanilla_fighters || [])) {
      const exists = (state.project?.fighters || []).some((x) => x.fighter_key === f.slug);
      if (!exists) {
        await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/fighters/add`, { target_id: f.slug, kind: "vanilla", color_slot: 0 });
      }
    }
    await refreshProjectOnly();
    toast("✅ 已补齐全部 11 位原版角色");
  };

  // Stages controls
  $("rngStageScroll").oninput = (e) => { state.stageScroll = Number(e.target.value); drawStageCanvas(); };
  $("chkStageSeam").onchange = (e) => { state.stageSeam = e.target.checked; drawStageCanvas(); };
  $("chkStageGuide").onchange = (e) => { state.stageGuide = e.target.checked; drawStageCanvas(); };
  $("selStageLight").onchange = (e) => { state.stageLight = e.target.value; drawStageCanvas(); };
  $("dropPlaneB").onclick = () => $("filePlaneB").click();
  $("dropPlaneA").onclick = () => $("filePlaneA").click();
  $("filePlaneB").onchange = (e) => { if (e.target.files?.[0]) uploadStagePlane("plane_b", e.target.files[0]); e.target.value = ""; };
  $("filePlaneA").onchange = (e) => { if (e.target.files?.[0]) uploadStagePlane("plane_a", e.target.files[0]); e.target.value = ""; };
  document.querySelectorAll(".stage-op-btn").forEach((btn) => {
    btn.onclick = async () => {
      const plane = btn.getAttribute("data-plane");
      const op = btn.getAttribute("data-op");
      const params = op === "grade" ? { gamma: 1.14, brightness: 0.94 } : {};
      try {
        await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/stages/${state.stageId}/${plane}/process`, { op, params });
        await refreshProjectOnly();
        await selectStage(state.stageId);
        toast(`✅ Stage ${String(state.stageId).padStart(2, "0")} ${plane}: ${op} 完成`);
      } catch (err) { toast(err.message, "err"); }
    };
  });

  // Diff & Publish controls
  $("btnRefreshAudit").onclick = refreshAuditAndDiff;
  $("btnRefreshDiff").onclick = refreshAuditAndDiff;
  $("btnSaveMeta").onclick = async () => {
    if (!state.pid) return;
    await api("PATCH", `/api/v1/projects/${encodeURIComponent(state.pid)}/meta`, {
      name_zh: $("metaNameZh").value.trim(),
      name_en: $("metaNameEn").value.trim(),
      version: $("metaVersion").value.trim(),
      author: $("metaAuthor").value.trim(),
      priority: Number($("metaPriority").value || 100),
      description_zh: $("metaDescZh").value.trim(),
      description_en: $("metaDescEn").value.trim(),
    });
    await refreshProjectOnly();
    toast("✅ 扩展包元数据已保存");
  };

  function downloadExport(mode) {
    if (!state.pid) return;
    window.location.href = `/api/v1/projects/${encodeURIComponent(state.pid)}/export?mode=${mode}`;
    toast(`📦 正在编译并下载 ${mode === "patch" ? "增量补丁" : "完整"} .yyhpack...`);
  }
  async function installPack(mode) {
    if (!state.pid) return;
    try {
      toast(`⚡ 正在编译并安装至 hd_packs/...`);
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/install`, { mode, enable: true });
      toast(`✅ 已安装至 hd_packs/${res.pack_id}（游戏中按 Ctrl+F7 可热重载！）`);
    } catch (err) { toast(err.message, "err"); }
  }

  $("btnTopExportFull").onclick = () => downloadExport("full");
  $("btnTopExportPatch").onclick = () => downloadExport("patch");
  $("btnPubExportFull").onclick = () => downloadExport("full");
  $("btnPubExportPatch").onclick = () => downloadExport("patch");
  $("btnTopInstall").onclick = () => installPack("full");
  $("btnPubInstallFull").onclick = () => installPack("full");
  $("btnPubInstallPatch").onclick = () => installPack("patch");

  async function runPlaytest(headless = false, overrideFkey = null) {
    if (!state.pid) return;
    const fk = overrideFkey !== null ? overrideFkey : ($("selPtFighter").value || state.fkey || "");
    const opp = $("selPtOpponent")?.value || "toguro";
    const sid = Number($("selPtStage").value || state.stageId || 0);
    const mode = $("selPtMode").value || "full";
    const action_preset = headless ? ($("selPtAction")?.value || "idle") : "idle";
    try {
      toast(headless ? `📸 正在无头实机 OpenGL 3.3 抓拍 (${action_preset})...` : "▶ 正在启动 yyh_hd.dll 实机窗口...");
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/playtest`, {
        fighter_key: fk, opponent_slug: opp, stage_id: sid, mode, inspector: true,
        stack_launcher_packs: true,
        action_preset,
        headless_frames: headless ? 80 : 0,
      });
      if (headless) {
        const hits = res.verify?.l4_hits || [];
        const stacked = (res.stacked_packs || []).join(" + ");
        const shotUrl = `/api/v1/projects/${encodeURIComponent(state.pid)}/playtest-shot.png?v=${Date.now()}`;
        $("ptResultBox").innerHTML = `
          <div class="muted-xs">验收状态: ${res.ok ? "✅ 成功" : "❌ 失败"} · 动作: <code>${res.action_preset || action_preset}</code> · L4 命中: <code>${JSON.stringify(hits)}</code> · 舞台Mod: <code>${res.verify?.stage_mod}</code> · 叠层: <code>${stacked}</code></div>
          ${res.ok ? `<img src="${shotUrl}" style="width:100%;border-radius:6px;margin-top:6px;border:1px solid var(--border)" alt="playtest" />` : `<div class="muted-xs">stderr: ${res.stderr || ""}</div>`}
        `;
        toast(res.ok ? `✅ 无头实机验收通过 (${action_preset})！L4 命中: ${hits[0]}` : "❌ 无头实机验收失败", res.ok ? "ok" : "err");
      } else {
        toast(`✅ 已启动高清端 (PID=${res.pid}) · 叠层 ${(res.stacked_packs || []).join("+")} · ${res.hotkeys}`);
      }
    } catch (err) { toast(err.message, "err"); }
  }
  $("btnTopPlaytest").onclick = () => runPlaytest(false, state.fkey);
  $("btnPtLive").onclick = () => runPlaytest(false);
  $("btnPtHeadless").onclick = () => runPlaytest(true);
  $("btnVerifyFighter").onclick = () => {
    document.querySelector('.dock-btn[data-tab="publish"]').click();
    $("selPtFighter").value = state.fkey;
    runPlaytest(true, state.fkey);
  };

  $("btnCopyPrompt").onclick = () => copyHdPrompt("auto");
  if ($("btnHeroCopyPrompt")) $("btnHeroCopyPrompt").onclick = () => copyHdPrompt("auto");
  const hdTopCopyBtn = $("btnTopCopyPrompt");
  const hdTopMenuBtn = $("btnTopPromptMenu");
  const hdPromptMenu = $("agentPromptMenu");
  const closeHdPromptMenu = () => {
    if (hdPromptMenu) hdPromptMenu.classList.add("hidden");
    if (hdTopMenuBtn) hdTopMenuBtn.setAttribute("aria-expanded", "false");
  };
  if (hdTopCopyBtn) {
    hdTopCopyBtn.onclick = () => {
      closeHdPromptMenu();
      copyHdPrompt("auto");
    };
  }
  if (hdTopMenuBtn && hdPromptMenu) {
    hdTopMenuBtn.onclick = (e) => {
      e.stopPropagation();
      updatePromptSectionLabel();
      const willOpen = hdPromptMenu.classList.contains("hidden");
      hdPromptMenu.classList.toggle("hidden", !willOpen);
      hdTopMenuBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
    };
    hdPromptMenu.querySelectorAll("[data-prompt-preset]").forEach((item) => {
      item.onclick = () => {
        const p = item.dataset.promptPreset;
        closeHdPromptMenu();
        if (p === "preview") openHdPromptModal("auto");
        else copyHdPrompt(p);
      };
    });
    document.addEventListener("click", (e) => {
      if (!hdPromptMenu.classList.contains("hidden") && !$("agentPromptWrap")?.contains(e.target)) {
        closeHdPromptMenu();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeHdPromptMenu();
        $("modalBox")?.classList.remove("modal-prompt-wide");
        closeModal();
      }
    });
  }
  $("btnGenFeed").onclick = async () => {
    if (!state.pid) return;
    try {
      const res = await api("POST", `/api/v1/projects/${encodeURIComponent(state.pid)}/export`, { mode: $("selPtMode").value || "full" });
      $("txtFeedJson").value = JSON.stringify({ schema_version: 1, source_name: "My Community HD Feed", packs: [res.feed_entry] }, null, 2);
      toast("✅ 已生成含精确 SHA-256 的 feed.json 片段");
    } catch (err) { toast(err.message, "err"); }
  };

  function getActiveHdDraft() {
    if (state.pid) {
      return state.projectDrafts[state.pid] || { goal: "", preserve: "", agent_mode: "local", source_reference: null };
    }
    if (state.pendingHandoff && !state.pendingHandoff.boundPid) {
      return state.pendingHandoff;
    }
    return { goal: "", preserve: "", agent_mode: "local", source_reference: null };
  }

  async function buildHdUnifiedTask(preset = "auto") {
    const isEn = window.__yyhGetLang?.() === "en";
    const hd = getActiveHdDraft();
    const hasProj = Boolean(state.pid);
    const payload = {
      studio: "hd",
      route: preset === "section" ? "continue" : "hd_skin",
      project_mode: hasProj ? "existing" : "new",
      lang: isEn ? "en" : "zh",
      agent_mode: hd.agent_mode || "local",
      studio_url: window.location.origin,
      hd_studio_url: window.location.origin,
      project: hasProj ? {
        id: state.pid,
        name: state.project?.meta?.name_zh || state.project?.meta?.name_en || state.pid,
        revision: state.project?.revision || "",
      } : {},
      // A4: NEVER bleed another project's source_reference onto a newly created fighter pack!
      source_reference: hd.source_reference || null,
      selection: {
        tab: state.activeTab || "fighters",
        fighter_key: state.fkey || "",
        pose_id: state.poseId || "",
      },
      goal: (hd.goal || "").trim(),
      preserve: (hd.preserve || "").trim(),
    };
    const resp = await fetch("/api/v1/task/build", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const j = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
    if (!resp.ok || j.ok === false || !j.prompt) {
      throw new Error(j.error || `高清工坊任务构建失败 (HTTP ${resp.status})`);
    }
    return j;
  }

  window.__yyhGetStudioContext = () => {
    const hd = getActiveHdDraft();
    const hasProj = Boolean(state.pid);
    return {
      studio: "hd",
      route: "hd_skin",
      project_mode: hasProj ? "existing" : "new",
      project_id: state.pid || "",
      project_name: state.project?.meta?.name_zh || state.project?.meta?.name_en || state.pid || "",
      revision: state.project?.revision || "",
      lang: window.__yyhGetLang?.() || "zh",
      agent_mode: hd.agent_mode || "local",
      goal: (hd.goal || "").trim(),
      preserve: (hd.preserve || "").trim(),
      source_reference: hd.source_reference || null,
      studio_url: window.location.origin,
      selection: {
        tab: state.activeTab || "fighters",
        fighter_key: state.fkey || "",
        pose_id: state.poseId || "",
      },
    };
  };

  window.__yyhCopyActiveTask = async () => {
    try {
      const mta = $("txtHdPromptModal");
      if (mta && $("modalOverlay") && !$("modalOverlay").classList.contains("hidden") && mta.value.trim()) {
        const txt = mta.value;
        const copied = await copyTextSafe(txt);
        return { ok: true, prompt: txt, copied, task: null };
      }
      const res = await buildHdUnifiedTask("auto");
      const copied = await copyTextSafe(res.prompt || "");
      return { ok: true, prompt: res.prompt || "", copied, task: res.task || null };
    } catch (err) {
      return { ok: false, blocked: true, error: "task_build_failed", message: err.message };
    }
  };

  window.__yyhReceiveStudioHandoff = (draft) => {
    if (!draft || typeof draft !== "object") return;
    state.pendingHandoff = { ...draft, boundPid: null };
    state.savedHandoffDraft = { ...draft };
    toast(`🎨 已从共创引导带入换外观草稿：${draft.goal || "新建高清包"}`);
    if (draft.project_mode === "new" && $("btnNewProject")) {
      openHdPromptModal("custom_hd");
    }
  };
  if (window.__yyhPendingHandoff) {
    const h = window.__yyhPendingHandoff;
    window.__yyhPendingHandoff = null;
    window.__yyhReceiveStudioHandoff(h);
  }

  window.__yyhOnLangChange?.(() => {
    updateAgentPrompt();
    try { drawPoseCanvas(); } catch {}
    const mta = $("txtHdPromptModal");
    if (mta) {
      const actBtn = $("hdPromptModalTabs")?.querySelector("[data-mp].active");
      mta.value = buildHdAgentPrompt(actBtn?.dataset?.mp || "auto");
    }
  });

  boot().catch((e) => toast(e.message, "err"));
})();
