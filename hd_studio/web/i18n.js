/* YYH HD Pack Studio — Bilingual ZH/EN Runtime Translator
 * Copyright (c) 2026 hellojiaru (Runaway Enter Key)
 */
(function () {
  "use strict";

  const CJK_RE = /[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/;
  const ATTRS = ["title", "placeholder", "aria-label", "alt"];

  const EXACT = {
    // Document & Topbar
    "幽游白书 · 魔强统一战 — 高清工坊 (YYH HD Pack Studio)": "Yu Yu Hakusho: Makyou Toitsusen — HD Pack Studio (YYH HD Pack Studio)",
    "原版 11 角色 + 自定义 .yyhchar 角色 · L4/L3 全可视化高清工坊": "All 11 Vanilla Fighters + Custom .yyhchar Fighters · Visual L4/L3 HD Pack Studio",
    "切换当前高清包工程": "Switch active HD pack project",
    "创建新的空白或初始化高清包工程": "Create a new blank or initialized HD pack project",
    "＋ 新建工程": "+ New Project",
    "解包已安装高清包或本地 .yyhpack/.zip 进行二次精修": "Unpack an installed HD pack or local .yyhpack/.zip for remixing",
    "📥 导入已有高清包": "📥 Import HD Pack",
    "点击查看 5 维质量体检与差异报告": "Click to view 5-dimension quality audit & diff report",
    "🏅 质检 --": "🏅 Audit --",
    "一键复制高清工坊 AI Agent 快速启动提示词（可粘贴给 Codex / Claude Code / Antigravity / Cursor）": "Copy HD Pack Studio AI Agent quick-start prompt (paste into Codex / Claude Code / Antigravity / Cursor)",
    "🤖 复制提示词": "🤖 Copy Prompt",
    "✅ 已复制提示词": "✅ Prompt Copied",
    "选择提示词模板或按当前板块复制": "Choose a prompt template or copy for the active tab",
    "选择高清工坊 AI Agent 快速启动提示词": "Choose HD Pack Studio AI Agent Prompt",
    "✨ 角色 L4 赛璐璐高清包（全流程）": "✨ Fighter L4 Cel-Anime HD Pack (Full Workflow)",
    "支持原版 11 角色与自定义 .yyhchar：4×4 网格→护白衣切片→2P-4P→OpenGL 验收": "Vanilla 11 + custom .yyhchar: 4×4 ref grids → white-safe slicing → 2P-4P skins → OpenGL verify",
    "🩹 导入已有高清包二次精修（增量补丁）": "🩹 Import & Remix HD Pack (Incremental Patch)",
    "解包 yyh_hd_complete_v2 等底包→局部替换精修→导出轻量补丁 .yyhpack": "Unpack yyh_hd_complete_v2 or any base pack → refine targets → export lightweight patch .yyhpack",
    "🎯 仅针对当前板块：角色 L4": "🎯 Active Tab Only: Fighter L4",
    "携带当前工程、角色/舞台焦点，让 Agent 精准处理本板块": "Includes current project & fighter/stage context for targeted Agent edits",
    "👁️ 预览 / 自定义提示词…": "👁️ Preview / Customize Prompt…",
    "查看完整提示词并可补充画风/角色需求后再复制": "Inspect full prompt and add art style or fighter notes before copying",
    "仅导出已修改帧/头像/舞台的轻量增量补丁包": "Export lightweight incremental patch containing only modified frames/portraits/stages",
    "🩹 导出补丁": "🩹 Export Patch",
    "打包并下载完整 .yyhpack 高清扩展包": "Build and download full .yyhpack HD pack",
    "📦 导出完整包": "📦 Export Full",
    "一键编译并安装至主启动器 hd_packs/（游戏中按 Ctrl+F7 可热重载）": "Compile and install to launcher hd_packs/ (press Ctrl+F7 in-game to hot-reload)",
    "⚡ 安装至启动器": "⚡ Install to Launcher",
    "直接启动 yyh_hd.dll 实机检验当前角色与舞台": "Launch live yyh_hd.dll playtest for current fighter & stage",
    "▶ 实机预览": "▶ Playtest",

    // Left Dock
    "角色 L4": "Fighters L4",
    "头像 L3": "Portraits L3",
    "舞台 L3": "Stages L3",
    "差异质检": "Audit & Diff",
    "发布/API": "Publish / API",

    // Welcome Hero
    "欢迎来到 YYH 高清工坊 (HD Pack Studio)": "Welcome to YYH HD Pack Studio",
    "支持对": "Create standalone L4 cel-anime HD sprites for",
    "11 名原版角色": "All 11 Vanilla Fighters",
    "与": "and",
    "任意自定义": "Any Custom",
    "角色": "Fighter",
    "进行独立 L4 高清化、 编辑 8 张 2048×1024 双层高清舞台与 256×256 战斗头像，并可": ", edit all 8 dual-plane 2048×1024 HD stages and 256×256 battle portraits, plus",
    "一键导入已制作的高清包进行二次精修": "1-click import & remix of existing HD packs",
    "Antigravity / Claude Code / Codex / Cursor / ComfyUI 脚本": "Antigravity / Claude Code / Codex / Cursor / ComfyUI scripts",
    "与增量补丁导出。": " with lightweight incremental patch export.",
    "📥 导入已有高清包二次修改": "📥 Import & Remix Existing HD Pack",
    "＋ 从零新建高清包工程": "+ New HD Pack Project from Scratch",
    "🤖 复制 Agent 快速启动提示词": "🤖 Copy Agent Quick-Start Prompt",
    "正在检测本机认证 ROM 状态...": "Checking local verified ROM status...",

    // Tab 1: Fighters L4
    "角色列表 (原版 + 新角色)": "Fighter Roster (Vanilla + Custom)",
    "添加原版角色或 2P/3P/4P 皮肤": "Add vanilla fighter or 2P/3P/4P alt color skin",
    "＋原版": "+ Vanilla",
    "添加角色工坊或 char_mods/ 中的自定义新角色": "Add custom fighter from Character Studio or char_mods/",
    "＋新角色": "+ Custom",
    "点击上方「＋原版」或「＋新角色」添加角色": "Click '+ Vanilla' or '+ Custom' above to add a fighter",
    "全部帧": "All Frames",
    "仅已修改": "Modified Only",
    "已有高清": "Has HD",
    "待制作": "Missing HD",
    "搜索帧号 / 动作名 (如 idle, 001, 必杀)...": "Search frame ID / action (e.g., idle, 001, Special)...",
    "没有匹配的动作帧": "No matching animation frames",
    "已改": "MOD",
    "待画": "TODO",
    "🎯 单帧洋葱皮精修": "🎯 Single-Frame Onion Skin",
    "🎬 60fps 动作连播": "🎬 60fps Animation Player",
    "请选择左侧角色与动作帧": "Select a fighter and frame from the left",
    "请在左侧选择或导入角色与动作帧": "Select or import a fighter & frame on the left",
    "洋葱皮参考": "Onion Skin",
    "缩放": "Zoom",
    "对比分屏": "Split Wipe",
    "地面/外框线": "Floor / BBox Guides",
    "镜像预览": "Mirror Preview",
    "在同地面基线并排叠加原版角色剪影，一眼校准人物身高比例": "Overlay a vanilla fighter silhouette on the same ground baseline to calibrate height scale",
    "身高标尺: 关闭": "Height Ruler: Off",
    "标尺: 浦饭幽助 (标准)": "Ruler: Yusuke (Standard)",
    "标尺: 户愚吕(弟) (大体型)": "Ruler: Toguro (Large)",
    "标尺: 飞影 (小体型)": "Ruler: Hiei (Small)",
    "标尺: 桑原 (高体型)": "Ruler: Kuwabara (Tall)",
    "深色背景": "Dark BG",
    "透明棋盘": "Checkerboard",
    "绿幕检视": "Green Screen",
    "▶ 播放": "▶ Play",
    "⏸ 暂停": "⏸ Pause",
    "0.25x 慢放": "0.25x Slow",
    "顺序轮播全部动作帧": "Loop All Frames Sequentially",
    "拖拽画面微调": "Drag canvas to adjust",
    "· 滚轮缩放": "· Scroll wheel to scale",
    "· 拖拽 PNG 到此直接替换当前帧": "· Drop a PNG here to replace current frame",
    "📤 导入 / 替换当前高清帧": "📤 Import / Replace Current HD Frame",
    "点击选择或拖入 PNG / JPG / WebP": "Click or drop PNG / JPG / WebP",
    "背景抠图": "BG Keying",
    "不抠图(保留透明)": "Keep Alpha (No Keying)",
    "自动检测白/绿底": "Auto White / Green Key",
    "强制去白底": "Force Strip White BG",
    "强制去绿幕": "Force Strip Green Screen",
    "自动清白边": "Auto Defringe",
    "1:1 自动稳脚": "1:1 Auto Foot-Lock",
    "📐 精确对齐与比例校准 (MD 单位)": "📐 Precision Alignment & Scale (MD Units)",
    "水平偏移 off_x": "Offset X (off_x)",
    "脚底偏移 off_y": "Foot Y (off_y)",
    "绘制宽度 draw_w": "Draw W (draw_w)",
    "绘制高度 draw_h": "Draw H (draw_h)",
    "💾 保存对齐": "💾 Save Align",
    "📐 自动贴地": "📐 Auto Ground",
    "✨ 去白边": "✨ Defringe",
    "⬜ 抠白底": "⬜ Strip White",
    "🟩 抠绿幕": "🟩 Strip Green",
    "↔ 镜像": "↔ Flip H",
    "↩ 还原底包": "↩ Reset Base",
    "🗑 清除HD": "🗑 Clear HD",
    "🌐 全角色全局微调（批量应用到全部 HD 帧）": "🌐 Global Fighter Transform (Applies to All HD Frames)",
    "缩放×": "Scale ×",
    "🌐 应用比例/偏移到全角色": "🌐 Apply Scale/Offset to Whole Fighter",
    "🎨 色调与明暗精修": "🎨 Color & Tone Grading",
    "亮度": "Brightness",
    "对比": "Contrast",
    "饱和": "Saturation",
    "色相": "Hue",
    "应用到当前帧": "Apply to Frame",
    "批量应用全角色": "Apply to All Frames",
    "⚡ 批量工作流 & 外部工具联动": "⚡ Batch Workflow & External Tools",
    "🧩 下载 4×4 参考网格包 (.zip · 供画师/AI)": "🧩 Download 4×4 Ref Grids (.zip · for Artists / AI)",
    "✂️ 导入 4×4 整图切分（护白衣智能抠图）": "✂️ Import 4×4 Sheet Slice (White-Safe Keying)",
    "🎭 一键生成 2P / 3P / 4P 异色皮肤": "🎭 Generate 2P / 3P / 4P Alt Color Skins",
    "📁 批量导入多张 PNG（按文件名自动匹配）": "📁 Batch Import PNGs (Auto-Match by Filename)",
    "✨ 全角色一键去白边": "✨ Batch Defringe Whole Fighter",
    "📐 全角色一键 1:1 稳脚校准": "📐 Batch 1:1 Foot-Lock Calibrate",
    "📤 导出单帧 4x 参考图到本地目录": "📤 Export 4× Single-Frame Refs to Local Folder",
    "🖼️ 查看角色总览图 (Contact Sheet)": "🖼️ View Contact Sheet",
    "📸 无头实机 OpenGL 战斗抓拍验收": "📸 Headless OpenGL Combat Capture Verify",

    // Tab 2: Portraits L3
    "🖼️ 高清战斗头像工坊 (256×256 RGBA)": "🖼️ HD Battle Portrait Studio (256×256 RGBA)",
    "左侧为 ROM / Mod 原版 32×32 参考头像，右侧为 256×256 高清头像与实时 HUD 效果预览": "Left: 32×32 ROM/Mod reference portrait · Right: 256×256 HD portrait & live HUD frame preview",
    "＋ 补齐全部 11 位原版角色": "+ Add All 11 Vanilla Fighters",
    "工程中暂无角色，点击上方「＋ 补齐全部 11 位原版角色」或在角色 L4 页添加自定义角色。": "No fighters in project yet. Click '+ Add All 11 Vanilla Fighters' above or add a custom fighter in Fighters L4.",
    "已修改": "Modified",
    "已导入 HD": "HD Loaded",
    "原版参考": "Vanilla Ref",
    "原版 32×32 参考头像": "Original 32×32 reference portrait",
    "模拟局内 HD-2D 血条头像框": "Simulated in-game HD-2D HUD portrait frame",
    "📤 上传 256×256 头像": "📤 Upload 256×256 Portrait",
    "↩ 还原 / 清除": "↩ Reset / Clear",

    // Tab 3: Stages L3
    "全部 8 张双层舞台": "All 8 Dual-Plane Stages",
    "视差卷轴": "Parallax Scroll",
    "接缝居中检视": "Center Seam View",
    "安全区线框": "Safe-Zone Guides",
    "☀️ 白天标准": "☀️ Daytime Normal",
    "🌅 黄昏暖光": "🌅 Dusk Warm",
    "🌙 黑夜压光": "🌙 Night Dim",
    "⚡ 必杀闪白": "⚡ Super Flash",
    "Plane B (远景 0.5x 视差) + Plane A (前景 1.0x 透明层)": "Plane B (Far 0.5× Parallax) + Plane A (Near 1.0× Alpha Layer)",
    "🌄 Plane B 远景层 (2048×1024 RGB)": "🌄 Plane B Far Layer (2048×1024 RGB)",
    "点击或拖入 Plane B 图片": "Click or drop Plane B image",
    "🔄 水平无缝融合": "🔄 Seamless Blend",
    "🌑 压光突显人物": "🌑 Dim for Readability",
    "🗑 移除层": "🗑 Remove Layer",
    "🏟️ Plane A 前景层 (2048×1024 RGBA)": "🏟️ Plane A Foreground Layer (2048×1024 RGBA)",
    "点击或拖入 Plane A 透明图片": "Click or drop Plane A RGBA image",
    "⬜ 抠除天空白底": "⬜ Strip White Sky",
    "🗑 移除 Plane A": "🗑 Remove Plane A",

    // Tab 4: Audit & Diff
    "🏅 五维质量体检报告 (Quality Audit)": "🏅 5-Dimension Quality Audit Report",
    "🔄 重新体检": "🔄 Re-Audit",
    "🧩 增量改动清单（用于轻量补丁包 Patch Pack）": "🧩 Incremental Diff Manifest (For Lightweight Patch Packs)",
    "🔄 刷新差异": "🔄 Refresh Diff",
    "资源覆盖率": "Asset Coverage",
    "比例与脚底基线": "Scale & Foot Baseline",
    "透明边/零白边": "Alpha / Zero White Fringe",
    "GPU 图集与分辨率": "GPU Atlas & Resolution",
    "合规与清单完整": "Compliance & Manifest",
    "✅ 全部检查项通过，零警告！": "✅ All checks passed with zero warnings!",
    "全新原创工程": "Original Scratch Project",
    "当前尚未产生相对底包的增量修改（可直接导出完整包，或修改任意动作帧/头像/舞台后导出轻量补丁包）。": "No incremental edits relative to base pack yet (export a Full Pack, or modify any frame/portrait/stage to export a lightweight Patch Pack).",

    // Tab 5: Publish & API
    "📋 扩展包元数据 (`pack.json`)": "📋 HD Pack Metadata (`pack.json`)",
    "中文名称": "Name (ZH)",
    "英文名称": "Name (EN)",
    "版本号": "Version",
    "作者": "Author",
    "默认优先级 (数值越大越靠前)": "Default Priority (higher = overrides lower)",
    "中文简介": "Description (ZH)",
    "英文简介": "Description (EN)",
    "💾 保存元数据": "💾 Save Metadata",
    "🚀 导出、安装与真机验证": "🚀 Export, Install & Live Verification",
    "📦 下载完整包 (.yyhpack)": "📦 Download Full Pack (.yyhpack)",
    "🩹 下载轻量补丁包 (.yyhpack)": "🩹 Download Patch Pack (.yyhpack)",
    "⚡ 安装完整包至启动器": "⚡ Install Full Pack to Launcher",
    "⚡ 安装补丁包至启动器": "⚡ Install Patch Pack to Launcher",
    "🎮 OpenGL 3.3 实机验证 (`yyh_hd.dll` · 自动叠层已启用高清底包)": "🎮 Live OpenGL 3.3 Verification (`yyh_hd.dll` · Auto-Stacks Active Base Packs)",
    "P1 测试角色": "P1 Test Fighter",
    "P2 对手角色": "P2 Opponent",
    "默认原版浦饭": "Default Vanilla Yusuke",
    "对手: 浦饭幽助": "Opponent: Yusuke",
    "对手: 户愚吕(弟)": "Opponent: Younger Toguro",
    "对手: 飞影": "Opponent: Hiei",
    "对手: 藏马": "Opponent: Kurama",
    "对手: 桑原": "Opponent: Kuwabara",
    "对手: 幻海": "Opponent: Genkai",
    "对手: 仙水": "Opponent: Sensui",
    "测试舞台": "Test Stage",
    "自动跳过开场「始め」硬直并抓拍指定动作": "Auto-skips the 'FIGHT!' intro and captures the selected action",
    "动作预设: 待机站姿 (Idle)": "Action Preset: Standing Idle",
    "动作预设: 冲刺普攻 (→+A)": "Action Preset: Forward Heavy (→+A)",
    "动作预设: 飞行道具/必杀 B (↓↘→+B)": "Action Preset: Projectile / Special B (↓↘→+B)",
    "动作预设: 突进必杀 A (↓↘→+A)": "Action Preset: Rush Special A (↓↘→+A)",
    "动作预设: 地面/大范围必杀 (↓↓+B)": "Action Preset: Ground / Area Special (↓↓+B)",
    "完整包模式": "Full Pack Mode",
    "补丁叠加模式": "Patch Overlay Mode",
    "▶ 启动交互式高清窗口": "▶ Launch Interactive HD Window",
    "📸 无头实机战斗抓拍": "📸 Headless OpenGL Capture",
    "🤖 AI Agent API 与社区订阅片段": "🤖 AI Agent API & Community Feed Snippet",
    "支持直接让": "Let",
    "通过本地 REST API 全自动操作高清工坊：": "automate HD Pack Studio via the local REST API:",
    "Agent 指南：": "Agent Guide:",
    "OpenAPI 3.1：": "OpenAPI 3.1:",
    "全量目录：": "Full Catalog:",
    "一键复制发给 AI Agent 的提示词：": "1-Click AI Agent Quick-Start Prompt:",
    "📋 复制 Agent 提示词": "📋 Copy Agent Prompt",
    "社区订阅源 `feed.json` 标准片段（导出后自动填入 SHA-256）：": "Community `feed.json` snippet (auto-fills SHA-256 after export):",
    "🔄 生成最新 feed.json 片段": "🔄 Generate feed.json Snippet",
    "对话框": "Dialog",

    // Dynamic Modals
    "-- 暂无工程 --": "-- No Projects Yet --",
    "尚未检测到 char_mods/*.yyhchar 或角色工坊工程": "No char_mods/*.yyhchar or Character Studio projects found",
    "我的自定义高清包": "My Custom HD Pack",
    "＋ 新建高清包工程（零版权素材起步）": "+ New HD Pack Project (Zero-ROM Assets)",
    "工程 ID (英文/数字)": "Project ID (letters/digits)",
    "默认优先级": "Default Priority",
    "初始化原版角色（从本机 ROM 实时生成精确动作/哈希表）": "Initialize Vanilla Fighters (Extracts exact pose/hash table from local ROM)",
    "全选 11 名原版角色": "Select All 11 Vanilla Fighters",
    "初始化自定义 .yyhchar 新角色（独立动态槽位绑定）": "Initialize Custom .yyhchar Fighters (Dynamic Slot Binding)",
    "取消": "Cancel",
    "创建工程": "Create Project",
    "创建中...": "Creating...",
    "解包二创 →": "Unpack & Remix →",
    "hd_packs/ 目录中暂无已安装的高清扩展包": "No installed HD packs found in hd_packs/",
    "📥 导入已有高清包进行二次精修": "📥 Import Existing HD Pack for Remixing",
    "方式 1：一键解包启动器已安装的高清包（推荐）": "Option 1: 1-Click Unpack Installed HD Pack (Recommended)",
    "方式 2：上传本地 .yyhpack / .zip 压缩包": "Option 2: Upload Local .yyhpack / .zip Archive",
    "点击选择本地 .yyhpack / .zip 文件": "Click to choose local .yyhpack / .zip file",
    "新工程 ID（留空则自动命名）": "New Project ID (leave blank for auto-name)",
    "例如 yusuke_remix": "e.g., yusuke_remix",
    "关闭": "Close",
    "＋ 添加": "+ Add",
    "＋ 添加原版角色（支持 1P 默认与 2P/3P/4P 独立换色皮肤）": "+ Add Vanilla Fighter (1P Default or 2P/3P/4P Alt Color Skins)",
    "配色槽位": "Color Palette Slot",
    "1P 默认外观 (slot_col=0)": "1P Default Look (slot_col=0)",
    "2P 独立换装皮肤 (slot_col=1)": "2P Alt Skin (slot_col=1)",
    "3P 独立换装皮肤 (slot_col=2)": "3P Alt Skin (slot_col=2)",
    "4P 独立换装皮肤 (slot_col=3)": "4P Alt Skin (slot_col=3)",
    "＋ 独立高清化": "+ Add Custom L4",
    "＋ 添加自定义 .yyhchar 新角色（动态槽位独立高清化）": "+ Add Custom .yyhchar Fighter (Dynamic Slot L4)",
    "自动提取该自定义角色全部唯一帧、精确 VDP FNV-1a 哈希与动作序列，打包到": "Extracts all unique frames, VDP FNV-1a hashes, and animations into",
    "，对局时自动动态绑定！": ", auto-binding dynamically at match time!",
    "1P 默认高清皮肤": "1P Default HD Skin",
    "2P 换装皮肤": "2P Alt Skin",
    "3P 换装皮肤": "3P Alt Skin",
    "4P 换装皮肤": "4P Alt Skin",
    "未在": "No custom fighters found in",
    "或": "or",
    "发现自定义角色，请先在角色工坊创建或安装": "; create or install a .yyhchar in Character Studio first.",
    "🤖 高清工坊 · AI Agent 快速启动提示词": "🤖 HD Pack Studio · AI Agent Quick-Start Prompt",
    "复制下方提示词发给你的 AI Agent（Codex / Claude Code / Antigravity / Cursor 等），可在末尾补充你的角色或画风想法。": "Copy the prompt below to your AI Agent (Codex / Claude Code / Antigravity / Cursor, etc.). Add your fighter or art-style notes at the bottom.",
    "✨ L4 高清包全流程": "✨ Full L4 HD Pack",
    "🩹 导入二改增量补丁": "🩹 Remix Patch Pack",
    "📋 一键复制提示词": "📋 Copy Prompt",
    "目标网格页": "Target Grid Sheet",
    "列数 (cols)": "Columns (cols)",
    "行数 (rows)": "Rows (rows)",
    "去网格线内缩 (px)": "Grid Line Inset (px)",
    "高度缩放倍数": "Height Scale Multiplier",
    "🛡️ 原版参考掩码引导抠图（保护白T恤/白帽/五角星，仅挖真实背景洞）": "🛡️ Ref-Guided Alpha Keying (Protects white shirts/hats/stars, punches only real BG holes)",
    "✨ 自动去白边": "✨ Auto Defringe",
    "📐 自动 1:1 脚底校准": "📐 Auto 1:1 Foot-Lock Calibrate",
    "选择整张重绘网格图 (PNG / JPG / WebP)": "Select redrawn grid sheet image (PNG / JPG / WebP)",
    "✂️ 开始切分并入库": "✂️ Slice & Import Sheet",
    "切分抠图中...": "Slicing & keying...",
    "请先选择整张网格大图": "Please select a sprite grid sheet image first",
    "2P 经典苍蓝战衣": "2P Classic Azure",
    "暗影紫罗兰": "Shadow Violet",
    "翠玉疾风绿": "Emerald Gale",
    "赤红战神": "Crimson Warlord",
    "午夜黑曜": "Midnight Obsidian",
    "黄金斗气": "Golden Aura",
    "自定义色相偏移": "Custom Hue Shift",
    "自动基于当前角色已导入的高清帧与精确对齐参数，保留黑墨线、白衣与肤色，3 秒派生整套多 P 异色皮肤包！": "Derives a complete 2P–4P alt-color skin pack in seconds from existing HD frames & alignments while protecting black outlines, white clothing, and skin tones!",
    "目标槽位": "Target Color Slot",
    "2P 异色皮肤": "2P Alt Color Skin",
    "3P 异色皮肤": "3P Alt Color Skin",
    "4P 异色皮肤": "4P Alt Color Skin",
    "配色预设": "Color Preset",
    "自定义色相偏移 (°，留空用预设)": "Custom Hue Shift (°, blank = preset)",
    "饱和度倍率": "Saturation Multiplier",
    "预设默认": "Preset Default",
    "🛡️ 智能保护人物肤色不偏色": "🛡️ Protect Skin Tones",
    "🛡️ 智能保护金发/金色高光": "🛡️ Protect Blonde / Gold Highlights",
    "🎭 立即生成异色皮肤": "🎭 Generate Alt Color Skin",
    "生成全动作异色皮肤中...": "Generating full alt-color skin...",
    "本地目标文件夹路径": "Local Export Directory Path",
    "参考图严格保存在导出目录外，绝不会被打入最终 .yyhpack。": "Reference frames stay strictly outside the build and are never packaged into .yyhpack.",
    "开始导出": "Export Refs",

    // Toasts & Messages
    "✅ 对齐参数已保存": "✅ Alignment saved",
    "📋 已复制高清工坊 AI Agent 提示词！": "📋 Copied HD Pack Studio AI Agent prompt!",
    "📋 已复制高清工坊 Agent 提示词！": "📋 Copied HD Pack Studio Agent prompt!",
    "请按 Ctrl+C 复制已选中的提示词": "Press Ctrl+C to copy the selected prompt",
    "剪贴板受限，已在弹窗中展开提示词供手动复制": "Clipboard restricted — opened prompt modal for manual copy",
    "请先填写缩放倍数或 ΔX / ΔY 偏移量": "Enter a scale multiplier or ΔX / ΔY offset first",
    "已清除该帧高清图": "Cleared HD frame",
    "正在批量调色...": "Applying batch color grade...",
    "正在补齐 11 位原版角色槽位...": "Initializing all 11 vanilla fighter slots...",
    "✅ 已补齐全部 11 位原版角色": "✅ Initialized all 11 vanilla fighters",
    "✅ 扩展包元数据已保存": "✅ Pack metadata saved",
    "⚡ 正在编译并安装至 hd_packs/...": "⚡ Building & installing to hd_packs/...",
    "▶ 正在启动 yyh_hd.dll 实机窗口...": "▶ Launching live yyh_hd.dll window...",
    "❌ 无头实机验收失败": "❌ Headless OpenGL verification failed",
    "✅ 已生成含精确 SHA-256 的 feed.json 片段": "✅ Generated feed.json snippet with SHA-256",
    "未填写扩展包名称": "HD pack display name is empty",
    "工程中尚未包含任何高清资源（至少需 1 张角色帧、头像或舞台图层）。": "Project contains no HD assets yet (needs at least 1 fighter frame, portrait, or stage layer).",
    "增量补丁模式下没有检测到任何已修改的资源（请先修改至少 1 帧/头像/舞台，或切换为完整包导出）！": "No modified assets detected in Patch mode (modify at least 1 frame/portrait/stage, or switch to Full Pack export)!",
    "工程中没有任何已导入的高清资源可供打包！": "No imported HD assets in project to package!",
    "target_color_slot 必须为 1 (2P), 2 (3P), 或 3 (4P)": "target_color_slot must be 1 (2P), 2 (3P), or 3 (4P)",
    "plane 须为 'plane_a' 或 'plane_b'": "plane must be 'plane_a' or 'plane_b'",
    "请提供 `png_b64` 或本地 `file_path`": "Please provide `png_b64` or local `file_path`",
    "请求体超过 256MB 限制": "Request body exceeds 256 MB limit",
    "需要指定 `out_dir` 导出目录": "Must specify `out_dir` export directory",

    // 49 Action Catalog Specials & Actions
    "必杀① 连打突进·轻 (Mash B)": "Special 1: Rapid Rush Light (Mash B)",
    "必杀① 连打突进·快 (Mash A)": "Special 1: Rapid Rush Fast (Mash A)",
    "必杀② 地面波动 (236+B)": "Special 2: Ground Projectile (236+B)",
    "必杀③ 空中斜向弹幕 (空236+B)": "Special 3: Air Diagonal Shot (Air 236+B)",
    "必杀④ 定点天雷/落柱 (22+B)": "Special 4: Pillar Strike (22+B)",
    "必杀⑤ 瞬身夹击 (236+A)": "Special 5: Flash Ambush (236+A)",
    "必杀⑥ 分身融合再生 (22+A)": "Special 6: Clone Regen (22+A)",
    "★ 终极超必杀 (626+A)": "★ Ultimate Super (626+A)",
    "阵": "Jin",
    "树": "Itsuki",
    "酎": "Chu",
  };

  const PATTERNS = [
    // ROM status chip
    [/^✅ 本机已识别官方原版 ROM \(([^)]+)\)\s*·\s*可实时提取原版参考图$/, (_, lbl) =>
      `✅ Official Local ROM Detected (${translatePhrase(lbl)}) · Live Reference Extraction Ready`],
    [/^⚠️ 未检测到官方原版 ROM（仍可导入已有高清包或制作自定义 \.yyhchar 角色高清包）$/, () =>
      "⚠️ Official ROM not detected (importing existing HD packs & custom .yyhchar HD creation still work)"],
    // Active tab headers
    [/^🎯 仅针对当前板块：(.+)$/, (_, n) => `🎯 Active Tab Only: ${translatePhrase(n)}`],
    [/^🎯 当前板块：(.+)$/, (_, n) => `🎯 Active Tab: ${translatePhrase(n)}`],
    // Pose list & anim player
    [/^([A-Za-z0-9_\-]+)\s*·\s*(.+?)\s*·\s*(\d+×\d+px)$/, (_, id, act, sz) => `${id} · ${translatePhrase(act)} · ${sz}`],
    [/^(\d+\/\d+)\s*·\s*改(\d+)$/, (_, c, m) => `${c} · Mod ${m}`],
    [/^(\([^)]+\)):\s*改动帧 ×(\d+)( · 头像已改)?$/, (_, k, n, p) => `${k}: Modified Frames ×${n}${p ? " · Portrait Modified" : ""}`],
    [/^动作帧 \((\d+(?:\/\d+)?)\)$/, (_, n) => `Frames (${n})`],
    [/^帧 (\d+\/\d+)(.*)$/, (_, fr, rest) => `Frame ${fr}${rest}`],
    [/^#(\d+)\s+(.+?)\s*\((\d+)帧\)$/, (_, id, name, cnt) => `#${id} ${translatePhrase(name)} (${cnt}f)`],
    [/^必杀\/特殊 #(\d+)$/, (_, id) => `Special #${id}`],
    [/^动作 #(\d+)$/, (_, id) => `Action #${id}`],
    [/^参照身高 (\S+) \(([\d.]+) MD px\)$/, (_, sl, h) => `Ref Height ${sl} (${h} MD px)`],
    // Modal titles & options
    [/^✂️ 导入 4×4 整图切分（护白衣智能抠图）— (.+)$/, (_, f) => `✂️ Import 4×4 Sheet Slice (White-Safe Key) — ${f}`],
    [/^🎭 一键派生 2P \/ 3P \/ 4P 异色高清皮肤 — 源: (.+)$/, (_, f) => `🎭 Generate 2P / 3P / 4P Alt Color Skins — Source: ${f}`],
    [/^📤 导出 (.+) 原版 4x 参考帧（供 PS \/ ComfyUI 批处理）$/, (_, f) => `📤 Export ${f} 4× Reference Frames (for PS / ComfyUI)`],
    [/^第 (\d+) 张网格（动作 #(\d+) ~ #(\d+)）$/, (_, i, a, b) => `Sheet #${i} (Frames #${a}–#${b})`],
    // Audit & diff
    [/^🏅 质检 (\d+\/\d+\s*\([^)]+\))$/, (_, s) => `🏅 Audit ${s}`],
    [/^总分 (\d+) \/ (\d+)$/, (_, sc, mx) => `Total Score ${sc} / ${mx}`],
    [/^([SABCD])\s*级$/, (_, g) => `Grade ${g}`],
    [/^总高清资源:\s*(\d+)\s*·\s*已修改帧:\s*(\d+)\s*·\s*抽样平均白边率:\s*([\d.]+%)$/, (_, a, m, f) =>
      `Total HD Assets: ${a} · Modified Frames: ${m} · Avg White Fringe: ${f}`],
    [/^来源底包：$/, () => "Base Pack: "],
    [/^v([\d.]+)\s*·\s*优先级 (\d+)$/, (_, v, p) => `v${v} · Priority ${p}`],
    [/^舞台 (\d+)\s*·\s*头像 (\d+)\s*·\s*原版L4 (\d+)\s*·\s*自定义角色 (\d+)$/, (_, s, p, v, c) =>
      `Stages ${s} · Portraits ${p} · Vanilla L4 ${v} · Custom ${c}`],
    [/^\s*·\s*改(\d+)$/, (_, n) => ` · Mod ${n}`],
    [/^:\s*改动帧 ×(\d+)( · 头像已改)?$/, (_, n, p) => `: Modified Frames ×${n}${p ? " · Portrait Modified" : ""}`],
    [/^:\s*(Plane B 已改\s*)?(Plane A 已改)?$/, (_, b, a) =>
      `: ${b ? "Plane B Modified " : ""}${a ? "Plane A Modified" : ""}`.trimEnd()],
    [/^验收状态:\s*(✅ 成功|❌ 失败)\s*·\s*动作:\s*$/, (_, st) =>
      `Status: ${st.includes("成功") ? "✅ Pass" : "❌ Fail"} · Action: `],
    [/^·\s*L4 命中:\s*$/, () => "· L4 Hits: "],
    [/^·\s*舞台Mod:\s*$/, () => "· Stage Mod: "],
    [/^·\s*叠层:\s*$/, () => "· Stacked: "],
    // Toasts
    [/^🎯 已直达角色 (.+) 的高清工程 \(([^)]+)\)$/, (_, t, p) => `🎯 Opened HD project (${p}) for ${t}`],
    [/^✅ 已创建高清包工程:\s*(.+)$/, (_, id) => `✅ Created HD pack project: ${id}`],
    [/^正在解包 (.+)（含切分图集帧，请稍候数秒）\.\.\.$/, (_, id) => `Unpacking ${id} (slicing atlas frames, please wait)...`],
    [/^✅ 解包完成！共 (\d+) 帧高清动作可逐帧精修$/, (_, n) => `✅ Unpack complete! ${n} HD frames ready for refinement`],
    [/^正在上传并解包 (.+)\.\.\.$/, (_, f) => `Uploading & unpacking ${f}...`],
    [/^✅ 导入成功:\s*(.+)$/, (_, id) => `✅ Imported successfully: ${id}`],
    [/^✅ 已添加 (.+)$/, (_, n) => `✅ Added ${translatePhrase(n)}`],
    [/^✅ 已导入自定义角色 (.+)（(\d+) 唯一动作帧）$/, (_, n, c) => `✅ Imported custom fighter ${n} (${c} unique frames)`],
    [/^✅ 已导入 (\S+) 高清帧 \(([^)]+)\)$/, (_, p, sz) => `✅ Imported HD frame ${p} (${sz})`],
    [/^✅ 已执行处理:\s*(.+)$/, (_, op) => `✅ Applied operation: ${op}`],
    [/^✅ 已更新 (\S+) 高清头像$/, (_, fk) => `✅ Updated HD portrait for ${fk}`],
    [/^✅ 已还原 (\S+) 头像$/, (_, fk) => `✅ Reset portrait for ${fk}`],
    [/^✅ 已更新 (Stage \d+ \S+)$/, (_, s) => `✅ Updated ${s}`],
    [/^✅ 已对全角色 (\d+) 帧应用全局比例\(×([^)]+)\)与偏移\(([^)]+)\)$/, (_, n, sc, d) =>
      `✅ Applied global scale (×${sc}) & offset (${d}) to ${n} frames`],
    [/^✅ 已批量调色 (\d+) 帧$/, (_, n) => `✅ Batch color-graded ${n} frames`],
    [/^🧩 正在打包并下载 (.+) 的 4×4 参考网格包 \(\.zip\)\.\.\.$/, (_, fk) =>
      `🧩 Packing & downloading 4×4 reference grids (.zip) for ${fk}...`],
    [/^✅ 已自动切分并入库 (\d+) 帧！平均白边率 ([\d.]+%)$/, (_, n, f) =>
      `✅ Sliced & imported ${n} frames! Avg white fringe: ${f}`],
    [/^✅ 已生成 (.+) 皮肤 \(([^)]+)\)，共 (\d+) 帧！$/, (_, col, fk, n) =>
      `✅ Generated ${col} skin (${fk}) with ${n} frames!`],
    [/^正在批量导入 (\d+) 张高清帧\.\.\.$/, (_, n) => `Batch importing ${n} HD frames...`],
    [/^✅ 批量匹配并导入 (\d+) 帧！$/, (_, n) => `✅ Batch-matched & imported ${n} frames!`],
    [/^✅ 已一键清理 (\d+) 帧白边$/, (_, n) => `✅ Batch defringed ${n} frames`],
    [/^✅ 已一键校准 (\d+) 帧比例与脚底基线$/, (_, n) => `✅ Batch calibrated ${n} frames (scale & foot baseline)`],
    [/^✅ 已导出 (\d+) 张参考帧至 (.+)$/, (_, n, d) => `✅ Exported ${n} reference frames to ${d}`],
    [/^✅ (Stage \d+ \S+):\s*(\S+) 完成$/, (_, s, op) => `✅ ${s}: ${op} complete`],
    [/^📦 正在编译并下载 (增量补丁|完整) \.yyhpack\.\.\.$/, (_, m) =>
      `📦 Compiling & downloading ${m === "增量补丁" ? "Patch" : "Full"} .yyhpack...`],
    [/^✅ 已安装至 (hd_packs\/\S+)（游戏中按 Ctrl\+F7 可热重载！）$/, (_, p) =>
      `✅ Installed to ${p} (Press Ctrl+F7 in-game to hot-reload!)`],
    [/^📸 正在无头实机 OpenGL 3\.3 抓拍 \(([^)]+)\)\.\.\.$/, (_, a) =>
      `📸 Running headless OpenGL 3.3 verification capture (${a})...`],
    [/^✅ 无头实机验收通过 \(([^)]+)\)！L4 命中:\s*(.+)$/, (_, a, h) =>
      `✅ Headless OpenGL verification passed (${a})! L4 Hit: ${h}`],
    [/^✅ 已启动高清端 \(PID=(\d+)\)\s*·\s*叠层 ([^·]+)\s*·\s*(.+)$/, (_, pid, st, hk) =>
      `✅ Launched HD client (PID=${pid}) · Stacked: ${st.trim()} · ${translatePhrase(hk)}`],
    [/^📋 已复制「(.+)」Agent 提示词！直接粘贴给你的 Agent 即可开干$/, (_, lbl) =>
      `📋 Copied "${translatePhrase(lbl)}" Agent prompt! Paste directly into your AI Agent.`],
    // Audit warnings & backend errors
    [/^(\S+) 头像非正方形 \(([^)]+)\)$/, (_, f, s) => `${f} portrait is not square (${s})`],
    [/^(\S+) 标记有高清图但文件丢失$/, (_, f) => `${f} marked as HD but file is missing`],
    [/^(\S+) 预估图集面积偏大，打包时将自动等比缩放至 GPU 安全尺寸$/, (_, f) => `${f} atlas area is large; will auto-downscale to GPU-safe size on build`],
    [/^(Stage \d+ \S+) 分辨率为 (\S+)（推荐 2048x1024）$/, (_, s, r) => `${s} resolution is ${r} (recommended 2048×1024)`],
    [/^(\d+) 帧高度缩放偏离原版比例:\s*(.+)$/, (_, n, l) => `${n} frames deviate from vanilla height scale: ${l}`],
    [/^(\d+) 帧脚底偏移超过 14px:\s*(.+)$/, (_, n, l) => `${n} frames have foot offset > 14px: ${l}`],
    [/^检测到白边残留帧:\s*(.+)（可用一键去白边修复）$/, (_, l) => `White fringe detected on frames: ${l} (use Batch Defringe to fix)`],
    [/^找不到高清工程 '([^']+)'$/, (_, id) => `HD project '${id}' not found`],
    [/^工程 '([^']+)' 已存在，请更换 ID 或启用覆盖。$/, (_, id) => `Project '${id}' already exists; choose another ID or enable overwrite.`],
    [/^未知原版角色:\s*(.+)$/, (_, t) => `Unknown vanilla fighter: ${t}`],
    [/^未在 hd_packs\/ 中找到扩展包:\s*(.+)$/, (_, p) => `HD pack not found in hd_packs/: ${p}`],
    [/^安全拦截：非法路径 (.+)$/, (_, p) => `Security block: illegal path ${p}`],
    [/^工程 '([^']+)' 中未找到角色 '([^']+)'$/, (_, p, f) => `Fighter '${f}' not found in project '${p}'`],
    [/^找不到姿势帧 '([^']+)'$/, (_, p) => `Pose frame '${p}' not found`],
    [/^帧 '([^']+)' 尚未导入高清图$/, (_, p) => `Frame '${p}' has no HD image imported yet`],
    [/^不支持的处理操作:\s*(.+)$/, (_, o) => `Unsupported operation: ${o}`],
    [/^批量导入目录不存在:\s*(.+)$/, (_, d) => `Batch import directory does not exist: ${d}`],
    [/^第 (\d+) 张网格超出该角色动作总数 \((\d+) 帧\)$/, (_, i, t) => `Sheet #${i} exceeds fighter's total frame count (${t} frames)`],
    [/^无效舞台 ID:\s*(\S+)（须为 0,2,4,6,8,10,12,14）$/, (_, s) => `Invalid stage ID: ${s} (must be 0, 2, 4, 6, 8, 10, 12, or 14)`],
    [/^舞台 (\d+) (\S+) 尚未上传图片$/, (_, s, p) => `Stage ${s} ${p} has no image uploaded yet`],
    [/^不支持的舞台处理操作:\s*(.+)$/, (_, o) => `Unsupported stage operation: ${o}`],
    [/^未找到高清引擎 DLL:\s*(.+)$/, (_, p) => `HD engine DLL not found: ${p}`],
    [/^找不到自定义角色源文件 '([^']+)'，无法挂载内存补丁进行试玩$/, (_, id) => `Custom fighter source '${id}' not found; cannot mount patch for playtest`],
    [/^找不到图片文件:\s*(.+)$/, (_, p) => `Image file not found: ${p}`],
    [/^无法绑定端口 (.+?):\s*(.+)$/, (_, r, e) => `Cannot bind port ${r}: ${e}`],
    [/^YL42 文件过短 \((.+)\)$/, (_, s) => `YL42 file too short (${s})`],
    [/^无效的 YL42 魔数:\s*(.+)（应为 b'YL42'）$/, (_, m) => `Invalid YL42 magic: ${m} (expected b'YL42')`],
    [/^YL42 文件截断:\s*实际 (\d+B) < 期望 (\d+B) \(count=(\d+)\)$/, (_, a, e, c) => `YL42 file truncated: got ${a} < expected ${e} (count=${c})`],
    [/^找不到自定义角色 '([^']+)'（未在 char_mods\/ 或 character_studio\/projects\/ 中找到）$/, (_, id) => `Custom fighter '${id}' not found in char_mods/ or character_studio/projects/`],
    [/^基于 (\S+) 解包二创的高清扩展包。$/, (_, id) => `HD pack remixed from ${id}.`],
    [/^(.+)（二创改版）$/, (_, n) => `${translatePhrase(n)} (Remix)`],
    [/^(.+) \[增量补丁\]$/, (_, n) => `${translatePhrase(n)} [Patch]`],
    [/^(.+) 高清扩展包$/, (_, n) => `${n} HD Pack`],
    [/^(.+) 高清重制包$/, (_, n) => `${n} HD Remaster Pack`],
    // Action catalog names "中文 (English)" -> "English"
    [/^[\u4e00-\u9fff·/\s]+\(([A-Za-z0-9\s\-+/.→←↑↓↘↙↗↖]+)\)$/, (_, en) => en.trim()],
  ];

  const PHRASES = [
    ["含日月昼夜循环打光（uGain）及舞台前排立柱优先级遮挡；建议 Plane B 天空远景无缝循环，Plane A 赛场地板保留透明天空区。",
     "Features day/night lighting cycle (uGain) and front pillar occlusion; keep Plane B sky seamlessly tiled and Plane A sky transparent."],
    ["室内石柱城堡场景，注意地面基线与石砖水平 2048px 周期对齐。",
     "Indoor stone-pillar castle arena; align floor baseline and stone tiles seamlessly across the 2048px horizontal loop."],
    ["高速循环卷轴维度空间，360° 水平无缝拼接非常关键，Plane A 悬浮能量链建议使用半透明发光。",
     "High-speed looping dimensional space; 360° seamless wrap is essential. Use semi-transparent glow for Plane A floating energy chains."],
    ["开阔室外高地，远景云层/山脉与前景悬崖层次分明，适合强烈视差。",
     "Open highland plateau with layered far mountains/clouds and near cliffs—ideal for dramatic parallax."],
    ["洞窟暗调场景，可略微压低背景明度以突出角色轮廓与灵气泛光。",
     "Dark cavern setting; keep background value subdued so fighter silhouettes and spirit auras pop."],
    ["高跳舞台（含高位树冠），顶部区域 Y=0..128 需延展树干/夜空避免高跳露白。",
     "High-jump forest arena; extend canopy/night sky across top Y=0..128 to prevent empty gaps on high jumps."],
    ["树/里男主题遗迹，适合冷紫色调与悬浮碎石透视。",
     "Itsuki / Uraotoko themed ruins; pairs well with cool violet tones and floating stone perspective."],
    ["月下草地荒野，Plane B 月夜天空 + Plane A 前景草丘与树影。",
     "Moonlit grassy wilderness: Plane B moonlit sky + Plane A foreground hills and tree silhouettes."],
    ["F7=开关L4 · Ctrl+F7=热重载高清包 · Ctrl+F8=帧探针HUD · F12=无损截图",
     "F7=Toggle L4 · Ctrl+F7=Hot-Reload HD Pack · Ctrl+F8=Frame Probe HUD · F12=Screenshot"],
    ["暗黑武术会 (Stage 00)", "Dark Tournament (Stage 00)"],
    ["迷宫城 (Stage 02)", "Maze Castle (Stage 02)"],
    ["亚空间 (Stage 04)", "Subspace Dimension (Stage 04)"],
    ["魔界高原 (Stage 06)", "Makai Plateau (Stage 06)"],
    ["魔界洞窟 / 仙水洞穴 (Stage 08)", "Sensui's Cave (Stage 08)"],
    ["暗黑森林 (Stage 10)", "Dark Forest (Stage 10)"],
    ["异次元遗迹 (Stage 12)", "Dimensional Ruins (Stage 12)"],
    ["月夜荒野 (Stage 14)", "Moonlit Wilderness (Stage 14)"],
    ["魔界洞窟 / 仙水洞穴", "Sensui's Cave"],
    ["暗黑武术会", "Dark Tournament"],
    ["迷宫城", "Maze Castle"],
    ["亚空间", "Subspace"],
    ["魔界高原", "Makai Plateau"],
    ["暗黑森林", "Dark Forest"],
    ["异次元遗迹", "Dimensional Ruins"],
    ["月夜荒野", "Moonlit Wilderness"],
    ["L4 高清包全流程", "Full L4 HD Pack"],
    ["高清包二次精修", "HD Pack Remix"],
    ["当前板块「", "Active Tab \""],
    ["高清工坊", "HD Pack Studio"],
    ["角色 L4", "Fighters L4"],
    ["头像 L3", "Portraits L3"],
    ["舞台 L3", "Stages L3"],
    ["差异质检", "Audit & Diff"],
    ["发布/API", "Publish / API"],
    ["浦饭幽助", "Yusuke"],
    ["户愚吕兄", "Elder Toguro"],
    ["户愚吕弟", "Younger Toguro"],
    ["户愚吕(弟)", "Younger Toguro"],
    ["幻海", "Genkai"],
    ["藏马", "Kurama"],
    ["桑原", "Kuwabara"],
    ["飞影", "Hiei"],
    ["日版官方原版《幽游白书：魔强统一战》", "Official Japanese ROM (Yu Yu Hakusho: Makyou Toitsusen)"],
    ["巴西官方版《Yu Yu Hakusho: Sunset Fighters》", "Official Brazilian ROM (Yu Yu Hakusho: Sunset Fighters)"],
    ["认证简体中文版（官方原版内核校验通过）", "Verified Simplified Chinese Edition (Official Core Passed)"],
    ["L4 全 11 角色 90 年代赛璐璐重绘完整包（1,145 帧零白边）", "L4 All 11 Fighters 90s Cel-Anime Complete Pack (1,145 Frames)"],
    ["L4 全 11 角色 90 年代赛璐璐重绘完整包 (1,145 帧零白边)", "L4 All 11 Fighters 90s Cel-Anime Complete Pack (1,145 Frames)"],
    ["L4 全 11 角色 90 年代赛璐璐重绘完整包", "L4 All 11 Fighters 90s Cel-Anime Complete Pack"],
    ["1,145 帧零白边", "1,145 Frames Zero-Fringe"],
    ["L4 全 11 角色 90 年代赛璐璐…", "L4 All 11 Fighters 90s Cel-Anime…"],
    ["我的自定义高清包", "My Custom HD Pack"],
    ["特瑞 · 饿狼传说 L4 赛璐璐高清包", "Terry Bogard · Fatal Fury L4 Cel-Anime HD Pack"],
    ["特瑞 · 饿狼传说 (Terry Bogard)", "Terry Bogard (Fatal Fury)"],
    ["仙水", "Sensui"],
    ["（二创改版）", " (Remix)"],
    ["[增量补丁]", "[Patch]"],
  ].sort((a, b) => b[0].length - a[0].length);

  function cleanPunct(s) {
    return s
      .replace(/（/g, " (").replace(/）/g, ")")
      .replace(/「/g, '"').replace(/」/g, '"')
      .replace(/【/g, "[").replace(/】/g, "]")
      .replace(/：/g, ": ").replace(/，/g, ", ")
      .replace(/、/g, ", ").replace(/。/g, ".")
      .replace(/！/g, "!").replace(/？/g, "?")
      .replace(/；/g, "; ")
      .replace(/\s{2,}/g, " ")
      .replace(/\s+([,.:;!?)\]])/g, "$1")
      .trim();
  }

  function translatePhrase(s) {
    if (!s || !CJK_RE.test(s)) return s;
    const t = s.trim();
    if (Object.prototype.hasOwnProperty.call(EXACT, t)) return EXACT[t];
    const flat = t.replace(/\s+/g, " ");
    if (flat !== t && Object.prototype.hasOwnProperty.call(EXACT, flat)) return EXACT[flat];
    for (let i = 0; i < PATTERNS.length; i++) {
      const [re, fn] = PATTERNS[i];
      if (re.test(t)) return t.replace(re, fn);
      if (flat !== t && re.test(flat)) return flat.replace(re, fn);
    }
    let out = flat;
    for (let i = 0; i < PHRASES.length; i++) {
      const [zh, en] = PHRASES[i];
      if (out.includes(zh)) out = out.split(zh).join(en);
    }
    return cleanPunct(out);
  }

  function translateText(raw) {
    if (!raw || typeof raw !== "string" || !CJK_RE.test(raw)) return raw;
    const m = raw.match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!m) return raw;
    const core = m[2];
    if (!core) return raw;
    return m[1] + translatePhrase(core) + m[3];
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { translateText, translatePhrase };
    return;
  }

  // ---- Runtime DOM i18n Engine ----
  const STORAGE_KEY = "yyh_studio_lang";
  function detectInitialLang() {
    try {
      const q = new URLSearchParams(window.location.search).get("lang");
      if (q === "en" || q === "zh") {
        localStorage.setItem(STORAGE_KEY, q);
        return q;
      }
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "en" || saved === "zh") return saved;
    } catch {}
    return (navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en";
  }

  let currentLang = detectInitialLang();
  const origText = new WeakMap();
  const lastTextWritten = new WeakMap();
  const origAttrs = new WeakMap();
  const lastAttrWritten = new WeakMap();
  const listeners = [];
  let origTitle = null;
  let applying = false;
  let scheduled = false;

  function shouldSkipNode(node) {
    let el = node.nodeType === 1 ? node : node.parentElement;
    while (el) {
      if (el.hasAttribute && el.hasAttribute("data-no-i18n")) return true;
      const tag = el.tagName;
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT") return true;
      if (node.nodeType === 3 && (tag === "TEXTAREA" || tag === "INPUT")) return true;
      el = el.parentElement;
    }
    return false;
  }

  function processTextNode(node) {
    if (shouldSkipNode(node)) return;
    const cur = node.nodeValue;
    if (!cur) return;
    const prevWritten = lastTextWritten.get(node);
    if (!origText.has(node) || (prevWritten !== undefined && cur !== prevWritten && CJK_RE.test(cur))) {
      if (CJK_RE.test(cur)) origText.set(node, cur);
    }
    const orig = origText.get(node);
    if (!orig) return;
    if (currentLang === "en") {
      const tr = translateText(orig);
      if (tr !== cur) {
        lastTextWritten.set(node, tr);
        node.nodeValue = tr;
      }
    } else if (cur !== orig) {
      lastTextWritten.delete(node);
      node.nodeValue = orig;
    }
  }

  function processElementAttrs(el) {
    if (!el || el.nodeType !== 1 || shouldSkipNode(el)) return;
    let oa = origAttrs.get(el);
    let lw = lastAttrWritten.get(el);
    for (let i = 0; i < ATTRS.length; i++) {
      const a = ATTRS[i];
      if (!el.hasAttribute(a)) continue;
      const cur = el.getAttribute(a) || "";
      const prev = lw ? lw[a] : undefined;
      if ((!oa || !(a in oa)) || (prev !== undefined && cur !== prev && CJK_RE.test(cur))) {
        if (CJK_RE.test(cur)) {
          if (!oa) { oa = {}; origAttrs.set(el, oa); }
          oa[a] = cur;
        }
      }
      if (!oa || !(a in oa)) continue;
      const orig = oa[a];
      if (currentLang === "en") {
        const tr = translateText(orig);
        if (tr !== cur) {
          if (!lw) { lw = {}; lastAttrWritten.set(el, lw); }
          lw[a] = tr;
          el.setAttribute(a, tr);
        }
      } else if (cur !== orig) {
        if (lw) delete lw[a];
        el.setAttribute(a, orig);
      }
    }
  }

  function walkAndApply(root) {
    if (!root) return;
    applying = true;
    try {
      if (origTitle === null && document.title) origTitle = document.title;
      if (origTitle) document.title = currentLang === "en" ? translateText(origTitle) : origTitle;
      document.documentElement.lang = currentLang === "en" ? "en" : "zh-CN";
      if (root.nodeType === 1) processElementAttrs(root);
      const tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, null);
      let n = tw.nextNode();
      while (n) {
        if (n.nodeType === 3) processTextNode(n);
        else if (n.nodeType === 1) processElementAttrs(n);
        n = tw.nextNode();
      }
    } finally {
      applying = false;
    }
  }

  function scheduleApply() {
    if (scheduled) return;
    scheduled = true;
    Promise.resolve().then(() => {
      scheduled = false;
      if (document.body) walkAndApply(document.body);
    });
  }

  function updateToggleButton() {
    const btn = document.getElementById("yyhStudioLangBtn");
    if (!btn) return;
    btn.textContent = currentLang === "en" ? "🌐 中文" : "🌐 EN";
    btn.title = currentLang === "en" ? "Switch to Chinese (切换中文)" : "Switch to English";
  }

  function injectLangToggle() {
    if (document.getElementById("yyhStudioLangBtn")) return;
    const host = document.querySelector(".topbar .top-actions") || document.querySelector(".topbar");
    if (!host) return;
    const btn = document.createElement("button");
    btn.id = "yyhStudioLangBtn";
    btn.type = "button";
    btn.className = "btn btn-ghost";
    btn.setAttribute("data-no-i18n", "1");
    btn.style.cssText = "font-size:12px;padding:4px 9px;min-width:60px;flex-shrink:0;";
    btn.addEventListener("click", () => setLang(currentLang === "en" ? "zh" : "en"));
    host.appendChild(btn);
    updateToggleButton();
  }

  function setLang(lang) {
    const next = lang === "en" ? "en" : "zh";
    currentLang = next;
    try { localStorage.setItem(STORAGE_KEY, next); } catch {}
    updateToggleButton();
    if (document.body) walkAndApply(document.body);
    listeners.forEach((fn) => { try { fn(next); } catch {} });
  }

  const _origConfirm = window.confirm.bind(window);
  const _origAlert = window.alert.bind(window);
  window.confirm = (msg) => _origConfirm(currentLang === "en" ? translateText(String(msg || "")) : msg);
  window.alert = (msg) => _origAlert(currentLang === "en" ? translateText(String(msg || "")) : msg);

  window.__yyhGetLang = () => currentLang;
  window.__yyhSetLang = setLang;
  window.__yyhTr = (s) => (currentLang === "en" ? translateText(String(s || "")) : String(s || ""));
  window.__yyhOnLangChange = (fn) => { if (typeof fn === "function") listeners.push(fn); };

  function boot() {
    injectLangToggle();
    if (document.body) walkAndApply(document.body);
    const mo = new MutationObserver(() => {
      if (!applying && currentLang === "en") scheduleApply();
    });
    if (document.body) {
      mo.observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
        attributes: true,
        attributeFilter: ATTRS,
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
