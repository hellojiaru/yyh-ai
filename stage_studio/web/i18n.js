/* YYH Stage Studio — Bilingual ZH/EN Runtime Translator
 * Copyright (c) 2026 hellojiaru (Runaway Enter Key)
 */
(function () {
  "use strict";

  const CJK_RE = /[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/;
  const ATTRS = ["title", "placeholder", "aria-label", "alt"];

  const EXACT = {
    // Document & Topbar
    "幽游白书 · 魔强统一战 — 地图工坊 (YYH Stage Studio)": "Yu Yu Hakusho: Makyou Toitsusen — Stage Studio (YYH Stage Studio)",
    "自定义双层高清舞台 · GPU 天气光影 · 实时 68000 地形机关工坊 (.yyhstage)": "Custom Dual-Plane HD Arenas · GPU Weather & Lighting · Live 68000 Terrain Gimmick Studio (.yyhstage)",
    "切换当前地图工程": "Switch active stage project",
    "＋ 新建地图": "+ New Stage",
    "📥 导入 .yyhstage": "📥 Import .yyhstage",
    "点击查看 5 维质量体检": "Click to inspect 5-dimension quality audit",
    "🏅 质检 --": "🏅 Audit --",
    "一键复制地图工坊 AI Agent 快速启动提示词（可粘贴给 Codex / Claude Code / Antigravity / Cursor）": "Copy Stage Studio AI Agent quick-start prompt (paste into Codex / Claude Code / Antigravity / Cursor)",
    "🤖 复制提示词": "🤖 Copy Prompt",
    "✅ 已复制提示词": "✅ Prompt Copied",
    "选择提示词模板或按当前板块复制": "Choose a prompt template or copy for the active tab",
    "选择地图工坊 AI Agent 快速启动提示词": "Choose Stage Studio AI Agent Prompt",
    "🏯 原创双层舞台地图（全流程）": "🏯 Original Dual-Plane Stage (Full Workflow)",
    "2048×1024 双层无缝视差→9种GPU天气→8种68000机关→WAV BGM→OpenGL验收": "2048×1024 seamless parallax → 9 GPU weather shaders → 8 M68K gimmicks → WAV BGM → OpenGL verify",
    "♻️ 导入已有 .yyhstage 二次魔改": "♻️ Import & Remix Existing .yyhstage",
    "从 stage_mods/ 或本地导入已有地图，改造画布、光影、规则与地形机关": "Import a stage from stage_mods/ or disk to remix artwork, lighting, rules, and gimmicks",
    "🎯 仅针对当前板块：舞台画布": "🎯 Active Tab Only: Stage Canvas",
    "携带当前地图工程与板块焦点，让 Agent 精准调优本板块": "Includes current stage project & tab focus for targeted Agent edits",
    "👁️ 预览 / 自定义提示词…": "👁️ Preview / Customize Prompt…",
    "查看完整提示词并可补充场景主题/机关想法后再复制": "Inspect full prompt and add your arena theme or gimmick ideas before copying",
    "保存当前配置 (Ctrl+S)": "Save current config (Ctrl+S)",
    "💾 保存配置": "💾 Save Config",
    "打包导出零版权合规 .yyhstage 模组": "Export zero-ROM-asset .yyhstage mod package",
    "📦 导出 .yyhstage": "📦 Export .yyhstage",
    "一键安装到主启动器 stage_mods/（Mods 中心 & 场地栏立即可选）": "Install directly into launcher stage_mods/ (available immediately in Mods Hub & Stage picker)",
    "⚡ 安装至启动器": "⚡ Install to Launcher",
    "直接启动可见窗口并瞬间进入当前地图 1v1 实战（F5 重开 · Ctrl+F7 热重载 · Esc 退出）": "Launch live 1v1 playtest in this stage (F5 Restart · Ctrl+F7 Hot-Reload · Esc Quit)",
    "▶ 实机试玩": "▶ Playtest",
    "一键关闭当前正在运行的实机试玩窗口": "Close the running live playtest window",
    "⏹ 关闭试玩": "⏹ Stop Playtest",

    // Left Dock
    "舞台画布": "Canvas",
    "光影天气": "Lighting",
    "地形机关": "Gimmicks",
    "音乐底板": "Audio",
    "质检发布": "Publish",

    // Welcome Hero
    "欢迎来到 YYH 地图工坊 (Stage Studio)": "Welcome to YYH Stage Studio",
    "打造 100% 零版权合规的全新战斗舞台": "Craft 100% zero-ROM-asset custom battle stages",
    "：支持": ": featuring",
    "2048×1024 双层无缝视差画布": "2048×1024 Seamless Dual-Plane Parallax Canvas",
    "、": ", ",
    "9 种 60fps GPU 天气粒子着色器": "9 Real-Time 60fps GPU Weather Particle Shaders",
    "8 种真实 68000 WRAM 地形机关": "8 Real-Time 68000 WRAM Terrain Gimmicks",
    "（灵力涌泉 / 岩浆灼烧 / 弹射跳板 / 天雷轰击 / 寒冰滑道 / 狂暴祭坛）以及自定义循环 WAV BGM，一键安装进启动器「Mods 扩展中心」与「对战场地」下拉栏！": " (Spirit Well / Magma Hazard / Launch Pad / Sky Lightning / Ice Floor / Fury Altar) plus looping custom WAV BGM, with 1-click install into the Launcher's Mods Hub & Stage selector!",
    "＋ 一键生成主题新地图": "+ Generate New Themed Stage",
    "📥 导入已有 .yyhstage 二次编辑": "📥 Import Existing .yyhstage to Remix",
    "🤖 复制 Agent 快速启动提示词": "🤖 Copy Agent Quick-Start Prompt",
    "正在检测引擎与本机认证 ROM 状态...": "Checking HD engine and verified local ROM status...",

    // Viewport Header & Bar
    "未命名地图": "Untitled Stage",
    "自动视差巡航": "Auto-Pan Parallax",
    "接缝居中(+50%)": "Center Seam (+50%)",
    "安全区线框": "Safe-Zone Guides",
    "显示机关区": "Show Gimmick Zones",
    "模拟局内打光状态": "Simulate in-game lighting state",
    "☀ 正常打光": "☀ Normal Lighting",
    "🌙 必杀压暗": "🌙 Super Dimming",
    "⚡ 受击闪白": "⚡ Hit Flash",
    "镜头卷轴 X:": "Camera Scroll X:",
    "点击画布中的发光地形机关可直接选中编辑 · 游戏中按 Ctrl+F7 免重启热重载": "Click any glowing gimmick zone on canvas to edit · Press Ctrl+F7 in-game to hot-reload without restarting",

    // Tab 1: Canvas & Meta
    "中文地图名": "Stage Name (ZH)",
    "如：焦热魔界 · 熔岩火山口": "e.g., Volcanic Caldera",
    "版本": "Version",
    "作者": "Author",
    "地图简介": "Stage Description",
    "特色地形、光影与玩法简介...": "Describe terrain, lighting, and gameplay gimmicks...",
    "📐 离线参数/玩法预设模板（可选快速起稿）": "📐 Offline Preset Templates (Optional Quick-Start)",
    "同时应用该主题配套天气与机关": "Also apply this theme's weather & gimmick preset",
    "🖼️ 双层画布上传与精修（支持 PNG / JPG）": "🖼️ Dual-Plane Canvas Upload & Processing (PNG / JPG)",
    "📐 下载安全区标尺图": "📐 Download Safe-Zone Blueprint",
    "Plane B · 远景天空层 (2048×1024 RGB)": "Plane B · Far Background / Sky (2048×1024 RGB)",
    "上传远景": "Upload Plane B",
    "🔄 水平无缝融合": "🔄 Horizontal Seamless Blend",
    "🌗 压暗提对比": "🌗 Dim & Boost Contrast",
    "📐 标准化 2048": "📐 Normalize 2048×1024",
    "Plane A · 前景地面与建筑层 (2048×1024 RGBA)": "Plane A · Foreground Floor & Architecture (2048×1024 RGBA)",
    "上传前景": "Upload Plane A",
    "✂️ 一键抠除天空": "✂️ Strip Sky Alpha",
    "Overlay · 前景遮挡层 (2048×1024 视差前景 / 1280×768 叠层 · 遮挡角色/阴影/火花)": "Overlay · Front Occlusion Layer (2048×1024 Parallax / 1280×768 Overlay · Foreground Props/Sparks)",
    "未配置": "Not Configured",
    "上传前景遮挡 PNG": "Upload Overlay PNG",
    "清除遮挡层": "Clear Overlay",

    // Tab 2: Visual & Weather
    "🎥 双层视差与自动流动背景": "🎥 Dual-Plane Parallax & Auto-Flow Background",
    "前景卷轴倍率 (Plane A)": "Foreground Scroll Rate (Plane A)",
    "远景视差倍率 (Plane B)": "Background Parallax Rate (Plane B)",
    "遮挡前景卷轴倍率 (Overlay · -0.05=自动)": "Overlay Scroll Rate (-0.05 = Auto)",
    "自动": "Auto",
    "远景云层/岩浆自动流速 (px/s)": "Far Sky/Magma Auto-Scroll Speed (px/s)",
    "遮挡前景锁定地面高度 (Y 轴跟随舞台地面，防止随跳跃角色漂浮)": "Lock Overlay Y to stage floor (prevents floating with jumping fighters)",
    "🌦️ 60fps GPU 实时天气与粒子着色器": "🌦️ 60fps Real-Time GPU Weather & Particle Shaders",
    "天气粒子类型": "Weather Particle Type",
    "粒子主色调": "Particle Primary Color",
    "天气粒子密度 / 强度": "Weather Density / Intensity",
    "天气流动速度": "Weather Flow Speed",
    "🌅 环境调色、地面雾效与暗角": "🌅 Color Grading, Ground Fog & Vignette",
    "环境光色偏 (Tint)": "Ambient Light Tint",
    "低空雾效色 (Fog)": "Ground Fog Color",
    "亮度 (Brightness)": "Brightness",
    "对比度 (Contrast)": "Contrast",
    "饱和度 (Saturation)": "Saturation",
    "氛围雾浓度 (Fog)": "Atmospheric Fog Density",
    "电影暗角 (Vignette)": "Cinematic Vignette",
    "局内显示机关调试框（默认关闭，保持纯手绘观感）": "Show in-game gimmick debug boxes (off by default for clean hand-drawn look)",
    "开局显示地图名横幅": "Show stage name banner at round start",

    // Tab 3: Gimmicks & Physics
    "⚙️ 场地全局物理与特殊规则（实机 68000 WRAM 生效）": "⚙️ Global Arena Physics & Rules (Live 68000 WRAM)",
    "战线模式 (Lane Mode)": "Lane Mode",
    "经典双线对战 (Dual)": "Classic Dual-Lane (Dual)",
    "🔒 锁定前线 (单线决斗)": "🔒 Lock Front Lane (Single-Lane Duel)",
    "🔒 锁定后线 (远景单线)": "🔒 Lock Back Lane (Far Single-Lane)",
    "开局初始灵力 (%)": "Starting Spirit Energy (%)",
    "重力倍率 (0.5=低重浮空 · 1.5=重压)": "Gravity Scale (0.5 = Low-G Juggle · 1.5 = Heavy)",
    "全域横风 (-左吹 / +右吹)": "Global Crosswind (-Left / +Right)",
    "被动灵力回复 (SP/秒)": "Passive Spirit Regen (SP/s)",
    "被动生命回复/灼烧 (HP/秒)": "Passive HP Regen / Burn (HP/s)",
    "铁笼左边界 (0.0~0.35)": "Cage Left Wall (0.0–0.35)",
    "铁笼右边界 (0.65~1.0)": "Cage Right Wall (0.65–1.0)",
    "🔥 永久红血绝杀模式 (开局即发红血超杀)": "🔥 Permanent Red-HP Mode (Desperation Supers from Start)",
    "地形掉血可致死": "Lethal Terrain Hazard Damage",
    "⚡ 交互式地形机关 (": "⚡ Interactive Terrain Gimmicks (",
    "＋ 添加机关": "+ Add Gimmick",
    "编辑机关": "Edit Gimmick",
    "删除": "Delete",
    "机关类型": "Gimmick Type",
    "机关名称": "Gimmick Name",
    "生效战线": "Active Lane",
    "前+后双线 (Both)": "Front + Back (Both)",
    "仅前线 (Front)": "Front Lane Only",
    "仅后线 (Back)": "Back Lane Only",
    "地面发光色": "Floor Glow Color",
    "左边界 X (0~1)": "Left Bound X (0–1)",
    "右边界 X (0~1)": "Right Bound X (0–1)",
    "强度 (Power)": "Power / Intensity",
    "周期帧 (0=常驻)": "Cycle Frames (0 = Always On)",
    "激活帧数": "Active Duration (Frames)",
    "当前为纯竞技无机关舞台。点击「＋ 添加机关」可加入灵泉、岩浆、弹射板、天雷等互动地形！": "Pure competitive arena with no gimmicks. Click '+ Add Gimmick' to place Spirit Wells, Magma Hazards, Launch Pads, Sky Lightning, and more!",
    "● 启用": "● Enabled",
    "○ 关闭": "○ Disabled",
    "常驻": "Always On",
    "新灵力涌泉": "New Spirit Well",

    // Tab 4: Audio & Base Stage
    "🏛️ 原版基础舞台底板（决定默认 1994 MD BGM 与相机曲线）": "🏛️ Vanilla Base Stage Template (Sets Default 1994 MD BGM & Camera Curve)",
    "🎵 自定义循环战斗 BGM (支持 WAV / MP3 / OGG / FLAC)": "🎵 Custom Looping Battle BGM (WAV / MP3 / OGG / FLAC)",
    "使用原版 MD 配乐": "Using Vanilla MD BGM",
    "上传本地配乐": "Upload Local Audio",
    "恢复原版配乐": "Restore Vanilla BGM",
    "支持本地上传任意 WAV / MP3 / OGG / FLAC 曲目（自动标准化为 44.1kHz 立体声）；引擎内置 SMPS-68K 精准静音，开启自定义 BGM 时会自动关闭原版背景音乐并 100% 保留原版拳脚/灵丸打击与角色语音。": "Upload any WAV / MP3 / OGG / FLAC track (auto-normalized to 44.1 kHz stereo WAV). Built-in SMPS-68K precision muting silences vanilla music while keeping 100% of original hit SFX and fighter voices.",
    "音频模式": "Audio Mix Mode",
    "原版 1994 MD 原声带 + 音效（不加载自定义 BGM）": "Vanilla 1994 MD OST + SFX (No Custom BGM)",
    "自定义 BGM + 自动关闭原版音乐，保留全部打击与语音（推荐）": "Custom BGM + Auto-Mute Vanilla Music, Keep All Hit SFX & Voices (Recommended)",
    "纯自定义 BGM（关闭全部原版音效与语音）": "Custom BGM Only (Mute All Vanilla SFX & Voices)",
    "自定义 BGM 音量": "Custom BGM Volume",
    "原版打击与角色语音音量 (SFX)": "Vanilla Hit SFX & Voices Volume",

    // Tab 5: Audit & Publish
    "🏅 5 维质量体检与零 ROM 合规门禁": "🏅 5-Dimension Quality Audit & Zero-ROM Compliance Gate",
    "重新体检": "Re-Audit",
    "📸 真实 OpenGL 3.3 实机抓拍验收": "📸 Live OpenGL 3.3 Hardware Verification Capture",
    "1P 测试角色": "P1 Test Fighter",
    "2P 测试对手": "P2 Test Opponent",
    "浦饭幽助 (Yusuke)": "Yusuke Urameshi",
    "飞影 (Hiei)": "Hiei",
    "藏马 (Kurama)": "Kurama",
    "桑原 (Kuwabara)": "Kazuma Kuwabara",
    "仙水 (Sensui)": "Shinobu Sensui",
    "户愚吕弟 (Toguro)": "Younger Toguro",
    "阵 (Jin)": "Jin",
    "📸 一键无头实机抓拍 & 机关验收": "📸 Headless OpenGL Capture & Gimmick Verify",
    "🎮 启动交互式真机窗口": "🎮 Launch Interactive Playtest Window",
    "OpenGL 3.3 实机验收截图": "OpenGL 3.3 Live Verification Screenshot",
    "🚀 导出、安装与社区订阅源": "🚀 Export, Install & Community Feed",
    "⚡ 安装到启动器并设为当前场地": "⚡ Install to Launcher & Set Active Stage",
    "📦 下载 .yyhstage": "📦 Download .yyhstage",
    "🌐 生成 feed.json": "🌐 Generate feed.json",
    "AI Agent API：": "AI Agent API:",
    "📋 复制 AI Agent 快速启动提示词": "📋 Copy AI Agent Quick-Start Prompt",
    "👁️ 预览提示词": "👁️ Preview Prompt",

    // Modals
    "＋ 新建自定义地图工程": "+ New Custom Stage Project",
    "工程 ID（英文/数字/下划线，用作 .yyhstage 文件名）": "Project ID (letters/digits/underscores, used as .yyhstage filename)",
    "例如：volcanic_caldera": "e.g., volcanic_caldera",
    "地图中文名": "Stage Display Name",
    "焦热魔界 · 熔岩火山口": "Volcanic Caldera · Scorching Makai",
    "作者署名": "Author",
    "初始主题模板（一键生成 2048×1024 无缝底图 + 配套光影与机关）": "Starter Theme Template (Auto-generates 2048×1024 seamless canvas + weather & gimmicks)",
    "如已存在同名工程则覆盖": "Overwrite if a project with the same ID exists",
    "取消": "Cancel",
    "创建地图工程": "Create Stage Project",
    "📥 导入已有 .yyhstage 二次编辑": "📥 Import Existing .yyhstage to Edit",
    "方式一：从启动器已安装的 stage_mods/ 直接导入": "Option 1: Import directly from installed stage_mods/",
    "方式二：选择本地 .yyhstage 压缩包文件": "Option 2: Choose a local .yyhstage package file",
    "新工程 ID（留空则沿用原地图 ID）": "New Project ID (leave blank to reuse original ID)",
    "覆盖同名工程": "Overwrite existing project with same ID",
    "立即导入解包": "Import & Unpack",
    "🤖 地图工坊 · AI Agent 快速启动提示词": "🤖 Stage Studio · AI Agent Quick-Start Prompt",
    "复制下方提示词发给你的 AI Agent（Codex / Claude Code / Antigravity / Cursor 等），可在末尾补充你的舞台主题、天气与机关想法。": "Copy the prompt below to your AI Agent (Codex / Claude Code / Antigravity / Cursor, etc.). Append your arena theme, weather, or gimmick ideas at the bottom.",
    "🏯 原创舞台全流程": "🏯 Full Original Stage",
    "♻️ 导入二次魔改": "♻️ Import & Remix",
    "🎯 当前板块：舞台画布": "🎯 Active Tab: Canvas",
    "关闭": "Close",
    "📋 一键复制提示词": "📋 Copy Prompt",
    "空白画布（从零上传自定义 PNG）": "Blank Canvas (Upload custom PNGs from scratch)",
    "-- 选择 stage_mods/ 中已安装地图 --": "-- Select installed stage in stage_mods/ --",
    "(暂无地图工程)": "(No stage projects yet)",

    // Backend Theme / Gimmick / Audit Titles & Toasts
    "双层分辨率与无缝衔接": "Dual-Plane Resolution & Seamless Wrap",
    "前景抠图与视差透空": "Foreground Cutout & Sky Alpha",
    "战斗可读性与光影平衡": "Combat Readability & Lighting Balance",
    "地形机关与物理规则平衡": "Terrain Gimmicks & Physics Balance",
    "零 ROM 合规与包完整性": "Zero-ROM Compliance & Package Integrity",
    "最多支持 8 个地形机关": "Maximum 8 terrain gimmicks supported",
    "正在生成 2048×1024 无缝双层舞台...": "Generating 2048×1024 seamless dual-plane arena...",
    "✅ 主题舞台与双层画布已生成！": "✅ Themed arena & dual-plane canvas generated!",
    "已清除前景叠层": "Overlay layer cleared",
    "正在处理图像...": "Processing image...",
    "✅ 图层处理完成！": "✅ Layer processing complete!",
    "正在解码并标准化战斗配乐为 44.1kHz 立体声 WAV...": "Decoding & normalizing BGM to 44.1 kHz stereo WAV...",
    "✅ 自定义战斗配乐已加载（实机自动关闭原版音乐，保留全部打击与语音）！": "✅ Custom battle BGM loaded (vanilla music auto-muted, hit SFX & voices preserved)!",
    "已恢复原版 MD 配乐": "Restored vanilla MD BGM",
    "请填写工程 ID": "Please enter a project ID",
    "正在创建地图工程并生成双层底图...": "Creating stage project & generating dual-plane art...",
    "请选择已安装地图或本地 .yyhstage 文件": "Please choose an installed stage or local .yyhstage file",
    "💾 配置已保存": "💾 Configuration saved",
    "🏅 质量体检已刷新": "🏅 Quality audit refreshed",
    "🌐 已生成标准 feed.json（含 SHA-256 & MD5）": "🌐 Generated standard feed.json (with SHA-256 & MD5)",
    "⏹ 已关闭实机试玩窗口": "⏹ Playtest window closed",
    "📸 正在无头运行真实 yyh_hd.dll 365 帧并验收地形机关...": "📸 Running headless yyh_hd.dll for 365 frames & verifying terrain gimmicks...",
    "✅ 实机无头截图与地形机关验收完成！": "✅ Headless OpenGL screenshot & gimmick verification complete!",
    "剪贴板受限，已在弹窗中展开提示词供手动复制": "Clipboard restricted — opened prompt modal for manual copy",
    "📋 已复制地图工坊 AI Agent 提示词！": "📋 Copied Stage Studio AI Agent prompt!",
    "请按 Ctrl+C 复制已选中的提示词": "Press Ctrl+C to copy the selected prompt",
    "读取本地文件失败": "Failed to read local file",
    "曲目时长超过 9.5 分钟上限（解码后 WAV 超过 96 MB），请裁剪后再上传": "Track exceeds 9.5-minute limit (decoded WAV > 96 MB). Please trim before uploading.",

    // Theme & Gimmick Presets
    "赛博霓虹 · 摩天楼天台": "Cyber Neon · Skyscraper Rooftop",
    "月下竹林 · 灵界神社": "Moonlit Bamboo · Spirit Shrine",
    "极寒冰渊 · 极光冰晶殿": "Frozen Abyss · Aurora Crystal Hall",
    "灵界浮空 · 天空神殿": "Floating Sanctuary · Sky Temple",
    "雷暴古斗技场 · 铁笼决斗": "Storm Colosseum · Steel Cage Duel",
    "熔岩桥与喷发火口，配备周期熔岩灼烧带、灵力涌泉与上升余烬粒子": "Lava bridge & erupting caldera with periodic magma burn zones, spirit well, and rising embers",
    "2099 雨夜霓虹摩天楼顶，数据雨特效 + 满灵力开局 + 高速能量弹射平台": "2099 rainy neon rooftop with cyber data rain, full starting SP, and high-speed magnetic launch pads",
    "满月朱红鸟居与飘落樱瓣，纯正竞技平衡场配中场灵泉微疗": "Full-moon crimson torii & drifting petals — balanced tournament arena with subtle mid-stage spirit sanctuary",
    "极光漫天的冰川圣殿，大雪纷飞 + 寒冰滑行地面 + 冰封疾风": "Aurora-lit glacial sanctuary with snowfall, icy slide floor, and freezing crosswinds",
    "云端之上的低重力灵界圣域，浮空连招爽感拉满 + 灵光上升粒子": "Low-gravity floating temple above the clouds for extended aerial combos + rising spirit orbs",
    "暴雨雷电笼罩的狭窄古斗技场，周期天雷轰击 + 紧凑铁笼边界 + 红血激斗": "Storm-lashed narrow colosseum with periodic lightning strikes, tight cage walls, and permanent Red-HP",
    "中央灵脉涌泉": "Central Spirit Well",
    "左侧岩浆裂口": "Left Magma Vent",
    "右侧岩浆裂口": "Right Magma Vent",
    "后线热气流弹射": "Back-Lane Thermal Updraft",
    "左侧磁浮跳板": "Left Maglev Pad",
    "右侧磁浮跳板": "Right Maglev Pad",
    "中枢超频节点": "Central Overclock Node",
    "鸟居灵泉": "Torii Healing Spring",
    "石灯灵韵": "Stone Lantern Well",
    "中央冰面滑道": "Central Ice Rink",
    "冰晶魔力核": "Crystal Spirit Core",
    "圣域跃迁阵": "Sanctuary Jump Pad",
    "左翼灵泉": "Left Wing Well",
    "右翼灵泉": "Right Wing Well",
    "中场天雷轰击": "Mid-Stage Sky Lightning",
    "雷霆战魂坛": "Thunder Fury Altar",
    "雷霆战魂坛·右": "Thunder Fury Altar (R)",
    "自定义双层高清战斗地图与地形机关模组": "Custom dual-plane HD battle arena & terrain gimmick mod",

    // Audit notes & backend errors
    "缺少 plane_b.png 或 plane_a.png 双层舞台底图": "Missing plane_b.png or plane_a.png dual-plane layers",
    "前景层未抠出天空透明区，建议点击「一键抠除天空」": "Foreground layer has no transparent sky cutout; click 'Strip Sky Alpha'",
    "战斗地面区域实色覆盖偏低，角色站立感可能略飘": "Low opaque floor coverage; fighters may appear slightly floating",
    "前景地面几乎全透明（若由远景承载地面则可忽略）": "Foreground floor is nearly transparent (ignorable if Plane B carries the floor)",
    "缺少 plane_a.png": "Missing plane_a.png",
    "亮度参数过于极端，可能影响人物剪影辨识度": "Extreme brightness setting may hurt fighter silhouette readability",
    "雾效浓度过高，建议 ≤ 0.50 以免遮挡技能判定": "Fog density too high; keep ≤ 0.50 so attack visuals remain readable",
    "铁笼边界过窄，容易导致双方出生重叠或无法拉扯": "Cage boundaries too narrow; fighters may overlap at spawn",
    "全域致死掉血过快，建议降低速率或关闭致死开关": "Lethal global HP drain is too fast; lower rate or disable lethal hazards",
    "缺少 thumbnail.png 预览缩略图": "Missing thumbnail.png preview thumbnail",
    "导出失败：缺少 plane_b.png 或 plane_a.png": "Export failed: missing plane_b.png or plane_a.png",
    "压缩包为空": "Archive is empty",
    "无效的 .yyhstage 地图模组：缺少 stage.json": "Invalid .yyhstage mod: missing stage.json",
    "仅可选图层 (overlay) 支持直接删除": "Only optional overlay layer can be deleted",
    "仅支持处理 plane_b、plane_a 或 overlay": "Only plane_b, plane_a, or overlay layers are supported",
    "抠除天空透明通道仅适用于前景层 plane_a 或 overlay": "Sky alpha cutout applies only to plane_a or overlay",
    "非法图层名": "Invalid layer name",
    "音频长度过短": "Audio duration is too short",
    "音频文件大小须在 44 B ~ 96 MB 之间": "Audio file size must be between 44 B and 96 MB",
    "解码后的 44.1kHz 立体声 WAV 超过 96 MB 上限（约 9.5 分钟），请裁剪曲目长度后再上传": "Decoded 44.1 kHz stereo WAV exceeds 96 MB limit (~9.5 min); please trim and re-upload",
    "当前工程尚未配置自定义 bgm.wav": "No custom bgm.wav configured in this project",
    "请求体超过 140 MB 上限": "Request body exceeds 140 MB limit",
    "尚未生成无头实机预览截图": "No headless verification screenshot generated yet",
  };

  const PATTERNS = [
    // Select options formatted as "中文 (English)" -> "English"
    [/^([💠💚🔥🚀⚡🌪️❄️🔮]\s*)?[\u4e00-\u9fff·/\s]+\(([A-Za-z0-9\s\-+/.→←↑↓↘↙↗↖]+)\)$/, (_, ico, en) => `${ico || ""}${en.trim()}`],
    // Vanilla base stage select option: "#06 魔界荒原 (Makai Plateau) · 魔界荒原肃杀决战曲"
    [/^(#\d+)\s+[\u4e00-\u9fff]+\s+\(([^)]+)\)\s*·\s*(.+)$/, (_, id, en, bgm) => `${id} ${en} · ${translatePhrase(bgm)}`],
    // Tab section titles
    [/^🎯 仅针对当前板块：(.+)$/, (_, n) => `🎯 Active Tab Only: ${translatePhrase(n)}`],
    [/^🎯 当前板块：(.+)$/, (_, n) => `🎯 Active Tab: ${translatePhrase(n)}`],
    // Header meta
    [/^(base=\d+(?:\s*·\s*[^·]+)?)\s*·\s*(\d+)\s*机关$/, (_, head, cnt) => `${head} · ${cnt} Gimmick${cnt === "1" ? "" : "s"}`],
    // Audit pill & summary
    [/^🏅 质检 (\d+\/\d+\s*\([^)]+\))$/, (_, s) => `🏅 Audit ${s}`],
    [/^综合得分：(\d+)\s*\/\s*(\d+)（([^）]+) 级）\s*·\s*(.+)$/, (_, sc, mx, gr, msg) =>
      `Overall Score: ${sc} / ${mx} (Grade ${gr}) · ${translatePhrase(msg)}`],
    // ROM status chip
    [/^✅ 已检测到官方认证 ROM \(([^)]+)\)\s*·\s*OpenGL 3\.3 引擎:\s*(.+)$/, (_, crc, st) =>
      `✅ Verified Official ROM Detected (${crc}) · OpenGL 3.3 Engine: ${st === "就绪" ? "Ready" : "Not Found"}`],
    [/^⚠️ 未检测到认证 ROM（地图设计与 \.yyhstage 导出仍可离线使用；实机试玩需放置官方 ROM）$/, () =>
      "⚠️ Official ROM not detected (offline stage editing & .yyhstage export still work; live playtest requires official ROM)"],
    // Base stage note
    [/^默认配乐：(.+?)\s*·\s*卷轴特性：(.+)$/, (_, bgm, sc) => `Default BGM: ${translatePhrase(bgm)} · Parallax: ${translatePhrase(sc)}`],
    // Gimmick editing
    [/^编辑机关 #(\d+)$/, (_, n) => `Edit Gimmick #${n}`],
    [/^(.+?)（单位:\s*([^）]+)）$/, (_, desc, unit) => `${translatePhrase(desc)} (Unit: ${unit})`],
    [/^(X:\[[^\]]+\]\s*·\s*\w+\s*·\s*)每(\d+)f$/, (_, pre, f) => `${pre}Every ${f}f`],
    [/^(X:\[[^\]]+\]\s*·\s*\w+\s*·\s*)常驻$/, (_, pre) => `${pre}Always On`],
    // Toasts & dynamic messages
    [/^正在导入 (\S+) \.\.\.$/, (_, l) => `Importing ${l}...`],
    [/^✅ (\S+) 导入成功！$/, (_, l) => `✅ ${l} imported!`],
    [/^✅ 地图工程「(.+)」创建完成！$/, (_, n) => `✅ Stage project "${n}" created!`],
    [/^✅ 已解包导入地图「(.+)」！$/, (_, n) => `✅ Imported stage "${n}"!`],
    [/^⚡ 已安装 (\S+) \(([^)]+)\) 到 stage_mods\/！$/, (_, fn, sz) => `⚡ Installed ${fn} (${sz}) to stage_mods/!`],
    [/^🎮 已直达自定义地图 1v1 试玩窗口 \(PID (\d+)\)\s*·\s*F5 重开\s*·\s*Ctrl\+F7 热重载\s*·\s*Esc 退出$/, (_, pid) =>
      `🎮 Launched live 1v1 stage playtest (PID ${pid}) · F5 Restart · Ctrl+F7 Hot-Reload · Esc Quit`],
    [/^✅ OpenGL 3\.3 实机通过 \| (.+?) \| 实机触发次数=(\d+)$/, (_, mid, t) =>
      `✅ OpenGL 3.3 Playtest Passed | ${mid} | Triggers=${t}`],
    [/^📋 已复制「(.+)」Agent 提示词！直接粘贴给你的 Agent 即可开干$/, (_, lbl) =>
      `📋 Copied "${translatePhrase(lbl)}" Agent prompt! Paste it directly into your AI Agent.`],
    [/^保存失败:\s*(.+)$/, (_, m) => `Save failed: ${translatePhrase(m)}`],
    [/^实机验收失败:\s*(.+)$/, (_, m) => `Playtest verification failed: ${translatePhrase(m)}`],
    [/^初始化失败:\s*(.+)$/, (_, m) => `Initialization failed: ${translatePhrase(m)}`],
    // Audit dynamic notes
    [/^建议 2048x1024（当前 (.+)）$/, (_, cur) => `Recommended 2048×1024 (current ${cur})`],
    [/^远景左右接缝色差 ([\d.]+)，建议执行「水平无缝融合」$/, (_, d) => `Background horizontal seam delta ${d}; run 'Horizontal Seamless Blend'`],
    [/^远景左右接缝较明显 \(([\d.]+)\)，请点「水平无缝融合」$/, (_, d) => `Visible background seam (${d}); click 'Horizontal Seamless Blend'`],
    [/^前景上半区透明率仅 (\d+%)，可能遮挡远景天空$/, (_, p) => `Foreground top sky transparency is only ${p}%; may block far sky`],
    [/^机关「(.+)」覆盖超过 75% 场地，缺少安全站位$/, (_, n) => `Gimmick "${translatePhrase(n)}" covers >75% of the arena, leaving little safe footing`],
    [/^发现违禁\/ROM 文件:\s*(.+)$/, (_, f) => `Prohibited/ROM files detected: ${f}`],
    // Backend errors
    [/^找不到地图工程 '([^']+)'$/, (_, id) => `Stage project '${id}' not found`],
    [/^地图工程 '([^']+)' 已存在（如需覆盖请传 overwrite=True）$/, (_, id) => `Stage project '${id}' already exists (enable overwrite to replace)`],
    [/^工程 '([^']+)' 已存在（请更换工程 ID 或勾选覆盖）$/, (_, id) => `Project '${id}' already exists (choose another ID or check overwrite)`],
    [/^不支持的图层名:\s*(.+)$/, (_, l) => `Unsupported layer name: ${l}`],
    [/^图层 (\S+) 不存在$/, (_, l) => `Layer ${l} does not exist`],
    [/^找不到 (\S+)$/, (_, f) => `File not found: ${f}`],
    [/^未知的图像处理操作:\s*(.+)$/, (_, o) => `Unknown image operation: ${o}`],
    [/^未找到高清引擎 DLL:\s*(.+)$/, (_, p) => `HD engine DLL not found: ${p}`],
    [/^找不到文件:\s*(.+)$/, (_, p) => `File not found: ${p}`],
    [/^找不到已安装地图模组:\s*(.+)$/, (_, p) => `Installed stage mod not found: ${p}`],
    [/^请提供 (.+) 或本地 file_path$/, (_, k) => `Please provide ${k} or a local file_path`],
    [/^安全拦截：非法绝对路径 \((.+)\)$/, (_, f) => `Security block: illegal absolute path (${f})`],
    [/^安全拦截：路径穿越 \((.+)\)$/, (_, f) => `Security block: path traversal (${f})`],
    [/^安全拦截：禁止可执行文件 \((.+)\)$/, (_, f) => `Security block: executable file forbidden (${f})`],
    [/^合规拦截：严禁包含 ROM 文件 \((.+)\)$/, (_, f) => `Compliance block: ROM files strictly forbidden (${f})`],
    [/^调用 ffmpeg 失败（(.+)），请通过地图工坊网页端上传或转为 WAV 格式$/, (_, e) => `ffmpeg failed (${e}); upload via Stage Studio Web UI or convert to WAV first`],
    [/^无法解码音频文件（请上传 WAV\/MP3\/OGG\/FLAC，ffmpeg 错误:\s*(.+)）$/, (_, e) => `Failed to decode audio (upload WAV/MP3/OGG/FLAC; ffmpeg error: ${e})`],
  ];

  // Longest-first phrase dictionary for composite backend/catalog descriptions
  const PHRASES = [
    // Audit titles (also in PHRASES so leading ✅ / ⚠️ badges translate cleanly)
    ["双层分辨率与无缝衔接", "Dual-Plane Resolution & Seamless Wrap"],
    ["前景抠图与视差透空", "Foreground Cutout & Sky Alpha"],
    ["战斗可读性与光影平衡", "Combat Readability & Lighting Balance"],
    ["地形机关与物理规则平衡", "Terrain Gimmicks & Physics Balance"],
    ["零 ROM 合规与包完整性", "Zero-ROM Compliance & Package Integrity"],
    // Official built-in sample stage names
    ["云海天宫 · 灵界浮空殿", "Celestial Temple · Floating Sky Palace"],
    ["绯暮古刹 · 落樱神桥", "Sakura Shrine · Crimson Torii Bridge"],
    ["焦热魔界 · 熔岩火山口", "Volcanic Caldera · Scorching Makai"],
    ["赛博霓虹 · 摩天楼天台", "Cyber Neon · Skyscraper Rooftop"],
    ["月下竹林 · 灵界神社", "Moonlit Bamboo · Spirit Shrine"],
    ["极寒冰渊 · 极光冰晶殿", "Frozen Abyss · Aurora Crystal Hall"],
    ["灵界浮空 · 天空神殿", "Floating Sanctuary · Sky Temple"],
    ["雷暴古斗技场 · 铁笼决斗", "Storm Colosseum · Steel Cage Duel"],
    ["当前环境未检测到 ffmpeg，服务端无法直接转码该压缩音频（MP3/OGG/FLAC）。", "ffmpeg not detected on server; cannot transcode compressed audio (MP3/OGG/FLAC) directly."],
    ["请在地图工坊网页端重新上传（已内置浏览器零依赖自动解码），或先转为 WAV 后再通过 API 上传。", " Please re-upload via Stage Studio Web UI (built-in browser decoder) or convert to WAV before API upload."],
    ["✅ 通过发布门禁（零 ROM 合规）", "✅ Ready to Publish (Zero-ROM Compliant)"],
    ["⚠️ 建议修复下方提示项后再导出", "⚠️ Review warnings below before exporting"],
    ["站在区域内快速恢复灵力，抢占中场放超杀", "Rapidly restores Spirit Energy while standing inside for mid-stage super pressure"],
    ["站在区域内缓慢回复生命值", "Slowly regenerates HP while standing inside"],
    ["喷发或持续灼烧区域内角色，制造走位压迫", "Erupts or burns fighters inside the zone to force positioning pressure"],
    ["踩上瞬间将角色弹射至高空，开启立体空战连段", "Launches fighters skyward on contact to enable aerial combos"],
    ["周期性预警后降下天雷轰击并浮空击飞", "Telegraphs periodically before calling down a launching lightning bolt"],
    ["区域内产生强烈水平风力（正数向右，负数向左）", "Applies strong horizontal wind force (+ right, - left)"],
    ["地面结冰打滑，冲刺与移动自带惯性滑行", "Icy floor adds momentum slide to dashes and movement"],
    ["占据祭坛获得攻击倍率强化与灵力增幅", "Control the altar to gain attack boost and bonus Spirit Energy"],
    ["暗黑武术会热血主旋律", "Dark Tournament Main Theme"],
    ["四圣兽迷宫城紧张曲", "Maze Castle Tension Theme"],
    ["异次元空间迷幻电子乐", "Subspace Psychedelic Synth"],
    ["魔界荒原肃杀决战曲", "Makai Plateau Showdown Theme"],
    ["仙水洞窟压迫感主题曲", "Sensui's Cave Menacing Theme"],
    ["暗黑森林诡谲战斗曲", "Dark Forest Eerie Battle Theme"],
    ["次元废墟苍凉激战曲", "Dimensional Ruins Battle Theme"],
    ["月夜宿命对决主题曲", "Moonlit Fateful Duel Theme"],
    ["标准双层视差 + 稳定地面", "Standard dual-plane parallax + stable floor"],
    ["云层/瀑布多段分层卷轴", "Multi-band cloud/waterfall raster scroll"],
    ["高速透视感卷轴", "High-speed perspective scroll"],
    ["大场景平滑远景视差（推荐通用底板）", "Wide smooth far parallax (recommended general base)"],
    ["洞窟暗景平缓卷轴", "Dark cavern gentle scroll"],
    ["巨木竖向延伸大景深", "Tall forest vertical depth"],
    ["遗迹双层远景视差", "Ruins dual-plane far parallax"],
    ["宽阔月夜平滑视差（推荐通用底板）", "Wide moonlit smooth parallax (recommended general base)"],
    ["原创舞台地图全流程", "Full Original Stage"],
    ["已有地图二次魔改", "Import & Remix Stage"],
    ["当前板块「", "Active Tab \""],
    ["地图工坊", "Stage Studio"],
    ["舞台画布", "Canvas"],
    ["光影天气", "Lighting"],
    ["地形机关", "Gimmicks"],
    ["音乐底板", "Audio"],
    ["质检发布", "Publish"],
    ["暗黑武术会场", "Dark Tournament"],
    ["迷宫城", "Maze Castle"],
    ["亚空间", "Subspace"],
    ["魔界荒原", "Makai Plateau"],
    ["仙水洞穴", "Sensui's Cave"],
    ["幽暗森林", "Dark Forest"],
    ["次元废墟", "Dimensional Ruins"],
    ["月夜荒野", "Moonlit Wilderness"],
    ["无天气特效", "None"],
    ["熔岩余烬", "Volcanic Embers"],
    ["倾盆暴雨", "Heavy Rain"],
    ["极寒飘雪", "Snowfall"],
    ["樱花/灵瓣飘落", "Drifting Petals"],
    ["灵力光尘上升", "Spirit Orbs"],
    ["雷暴闪电", "Thunderstorm"],
    ["魔界风沙", "Sandstorm"],
    ["赛博数据雨", "Cyber Data Rain"],
    ["灵力涌泉", "Spirit Well"],
    ["灵泉疗愈区", "Healing Sanctuary"],
    ["岩浆灼烧带", "Magma Hazard"],
    ["弹射升空板", "Launch Pad"],
    ["天雷落雷区", "Sky Lightning"],
    ["疾风推送带", "Gale Zone"],
    ["寒冰滑行带", "Ice Floor"],
    ["狂暴增幅坛", "Fury Altar"],
    ["F5=快速重开 · Ctrl+F7=热重载地图与机关 · Ctrl+F8=实时机关探针HUD · F12=无损截图 · Esc=退出试玩",
     "F5=Restart · Ctrl+F7=Hot-Reload Stage & Gimmicks · Ctrl+F8=Live Gimmick HUD · F12=Screenshot · Esc=Quit"],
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
    const tr = translatePhrase(core);
    return m[1] + tr + m[3];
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
    } else {
      if (cur !== orig) {
        lastTextWritten.delete(node);
        node.nodeValue = orig;
      }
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
      if (origTitle) {
        document.title = currentLang === "en" ? translateText(origTitle) : origTitle;
      }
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

  // Wrap confirm/alert for EN mode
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
