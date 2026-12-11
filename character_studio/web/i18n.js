/* YYH Character Studio — Bilingual ZH/EN Runtime Translator
 * Copyright (c) 2026 hellojiaru (Runaway Enter Key)
 */
(function () {
  "use strict";

  const CJK_RE = /[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/;
  const ATTRS = ["title", "placeholder", "aria-label", "alt"];

  const EXACT = {
    // Document & Topbar
    "幽游白书 · 魔强统一战 — 角色工坊 (YYH Character Studio)": "Yu Yu Hakusho: Makyou Toitsusen — Character Studio (YYH Character Studio)",
    "魔强统一战 · 原创角色 & 原版技能 Mod 统一工坊": "Makyou Toitsusen · Original Fighters & Vanilla Skill Mod Studio",
    "当前工程": "Project",
    "新建原创角色工程": "Create a new original fighter project",
    "＋ 新建原创": "+ New Fighter",
    "从本机认证官方 ROM 实时还原 11 名原版角色修改技能、判定、帧数与物理（零原版素材导出）": "Reconstruct any of the 11 vanilla fighters live from local verified ROM to mod skills, hitboxes, frame data & physics (zero ROM assets exported)",
    "⚔️ 改原版技能": "⚔️ Mod Vanilla",
    "导入社区分享的 .yyhchar 模组包": "Import a community .yyhchar character mod",
    "📥 导入 .yyhchar": "📥 Import .yyhchar",
    "1994 Mega Drive 单角色 128KB 精灵瓦片库容量（上限 4096 tiles）": "1994 Mega Drive 128 KB sprite tile bank budget (max 4096 tiles)",
    "128KB 瓦片库": "128KB Tile Bank",
    "🔒 0资产直读": "🔒 0-Asset Live Read",
    "点击查看五维质量体检报告（瓦片预算 / 居中对齐 / 帧间比例 / 判定框贴合 / 技能配音）": "Click for 5-dimension quality audit (Tile Budget / Alignment / Scale / Hitbox Fit / Skills & Voices)",
    "🏅 体检 --": "🏅 Audit --",
    "一键复制角色工坊 AI Agent 快速启动提示词（可粘贴给 Codex / Claude Code / Antigravity / Cursor）": "Copy Character Studio AI Agent quick-start prompt (paste into Codex / Claude Code / Antigravity / Cursor)",
    "🤖 复制提示词": "🤖 Copy Prompt",
    "✅ 已复制提示词": "✅ Prompt Copied",
    "选择提示词模板或按当前板块复制": "Choose a prompt template or copy for the active tab",
    "选择要复制的 AI Agent 快速启动提示词": "Choose Character Studio AI Agent Prompt",
    "✨ 原创角色全流程（社区共创版）": "✨ Original Fighter Full Workflow (Co-Creation)",
    "先定打法→小样确认→117槽/49动作/181判定→7招+8轨配音→实机验收": "Gameplay plan → lock samples → 117 slots / 49 actions / 181 hitboxes → 7 specials + 8 voices → verify",
    "⚔️ 原版 11 角色技能魔改": "⚔️ Vanilla 11 Fighter Skill Mod",
    "零原版素材，改物理/帧数/判定/原版必杀参数与 Hybrid 技能覆写": "Zero ROM assets — edit physics, frame data, hitboxes, native move tuning & Hybrid overrides",
    "🧩 Skill-Forge 68000 硬核机制": "🧩 Skill-Forge 68000 Custom Mechanics",
    "编写反射、蓄力对波、当身反击、时停、多段弹幕等原生 68000 脚本": "Author native 68000 scripts: reflection, charge beam clashes, counters, time-stop, multi-shot",
    "🎯 仅针对当前板块：动画与判定": "🎯 Active Tab Only: Animations & Hitboxes",
    "携带当前工程 ID 与所在板块焦点，让 Agent 精准局部调优": "Includes active project ID & tab focus for targeted Agent refinement",
    "👁️ 预览 / 自定义提示词…": "👁️ Preview / Customize Prompt…",
    "查看完整文案，可直接补充你的角色设定后再复制": "Inspect full prompt and append your fighter concept before copying",
    "💾 保存": "💾 Save",
    "导出纯原创无版权 .yyhchar 角色 Mod 包（绝不修改原版 ROM）": "Export zero-ROM-asset .yyhchar character mod (never modifies original ROM)",
    "📦 导出 Mod": "📦 Export Mod",
    "跳转到 YYH 高清工坊 (19960) 为当前角色制作独立 L4 高清扩展包": "Open YYH HD Pack Studio (19960) to craft a standalone L4 HD pack for this fighter",
    "🎨 高清化": "🎨 Make HD",
    "可选：选择 P2 对手 Mod，实现双 Mod 同屏试玩与 60fps 演示录屏": "Optional: Pick a P2 opponent Mod for dual-mod live playtest & 60fps showcase recording",
    "P2: 原版电脑": "P2: Vanilla CPU",
    "纯内存驱动原生 MD 核心录制 60fps 立体声 4x 高清展示 MP4（零 ROM 落盘）": "Record 60fps stereo 4× HD showcase MP4 in pure RAM (zero ROM written to disk)",
    "🎬 录屏": "🎬 Record",
    "基于已认证官方 ROM 纯内存热加载试玩（支持上方选择的双 Mod 对战）": "Hot-load in pure RAM over verified official ROM for live playtest (supports Dual-Mod)",
    "▶ 内存试玩": "▶ Playtest",

    // Left Dock
    "动画与判定": "Animations",
    "精灵与瓦片": "Sprites",
    "4P 调色板": "4P Palettes",
    "技能与特效": "Skills & FX",
    "声音配音": "Voices",
    "档案与 HUD": "Profile & HUD",
    "导出与试玩": "Export & Test",

    // Tab 1: Animations & Hitboxes
    "动作列表 (Treasure Script)": "Action List (Treasure Script)",
    "全部 192": "All 192",
    "搜索招式 / 编号 (如 5A, 236, 170)...": "Search move / ID (e.g., 5A, 236, 170)...",
    "站立待机 (Idle)": "Standing Idle",
    "中立": "Neutral",
    "系统脚本": "System Script",
    "总 0f · 前摇 - · 持续 - · 收招 -": "Total 0f · Startup - · Active - · Recovery -",
    "▶ 播放": "▶ Play",
    "▶ 继续": "▶ Resume",
    "⏸ 暂停": "⏸ Pause",
    "0.5x 慢放": "0.5x Slow",
    "0.25x 逐帧": "0.25x Step",
    "1P 配色": "1P Palette",
    "2P 配色": "2P Palette",
    "3P 配色": "3P Palette",
    "4P 配色": "4P Palette",
    "叠加原版角色体型参照线（对比身高/肩宽，防止角色缩水或偏矮）": "Overlay vanilla fighter height/width reference guide to prevent undersized sprites",
    "体型标尺: 无": "Body Ruler: Off",
    "标尺: 浦饭 63px": "Ruler: Yusuke 63px",
    "标尺: 桑原 71px": "Ruler: Kuwabara 71px",
    "标尺: 仙水 80px": "Ruler: Sensui 80px",
    "攻击框": "Hitbox",
    "防御感应": "Guard",
    "受击框": "Hurtbox",
    "推挤框": "Pushbox",
    "洋葱皮": "Onion Skin",
    "左右镜像": "Flip H",
    "无": "None",
    "提示：直接点击画布中的红/蓝/绿/黄框并": "Tip: Click any Red/Blue/Green/Yellow box on canvas to",
    "拖拽平移": "drag to move",
    "或": "or",
    "拉动 8 个角点缩放": "drag its 8 handles to resize",
    "，实时写入 MD 原生碰撞表！": " — updates the native MD collision table live!",
    "关键帧时间轴 (8B/帧)": "Keyframe Timeline (8B/kf)",
    "＋ 复制当前帧": "+ Duplicate KF",
    "将本动画全部关键帧的持续帧数 ×2（如双倍百裂拳/慢放招式）": "Double duration (×2) of all keyframes in this animation",
    "×2 帧长": "×2 Dur",
    "将本动画全部关键帧提速约 25%（不低于 1 帧）": "Speed up all keyframes by ~25% (min 1f)",
    "⚡提速": "⚡Faster",
    "← 左移": "← Left",
    "右移 →": "Right →",
    "🗑 删除帧": "🗑 Delete KF",
    "判定框 & 伤害": "Hitboxes & Damage",
    "关键帧脚本": "Keyframe Script",
    "Hitbox 槽位 ID": "Hitbox Slot ID",
    "关联 Meta 精灵槽": "Linked Meta Sprite Slot",
    "📐 当前帧缩放与对齐": "📐 Scale & Align Frame",
    "将当前精灵帧等比缩小 10%": "Scale current sprite down by 10%",
    "将当前精灵帧等比放大 10%": "Scale current sprite up by 10%",
    "躯干居中至 X=56 并贴齐脚底 Y=78": "Center torso at X=56 and snap feet to Y=78",
    "⊕ 居中贴地": "⊕ Center & Ground",
    "自动匹配待机帧站立比例并居中": "Auto-match idle height scale & center",
    "匹配待机": "Match Idle",
    "✨ 像素驱动判定框自动贴合": "✨ Pixel-Driven Auto-Fit Hitboxes",
    "根据本帧实际像素自动贴合推挤/受击/攻击/防御框": "Auto-fit push/hurt/attack/guard boxes to this frame's pixels",
    "✨ 贴合本帧": "✨ Fit Frame",
    "一键对全部 181 个判定框槽位执行像素级自动贴合": "Auto-fit all 181 hitbox slots from actual sprite pixels",
    "✨ 贴合全 181 槽": "✨ Fit All 181",
    "攻击判定属性 (Flag 0x40)": "Attack Hit Properties (Flag 0x40)",
    "伤害 Damage": "Damage",
    "削血/眩晕": "Chip / Stun",
    "命中属性 (hex)": "Hit Prop (hex)",
    "硬直标志 (hex)": "Hitstun Flag (hex)",
    "碰撞框列表": "Collision Boxes",
    "＋攻": "+Hit",
    "＋受": "+Hurt",
    "＋防": "+Guard",
    "推挤": "Push",
    "已选中框": "Selected Box",
    "删除": "Delete",
    "中心 X (cx)": "Center X (cx)",
    "中心 Y (cy)": "Center Y (cy)",
    "半宽 (hw)": "Half-W (hw)",
    "半高 (hh)": "Half-H (hh)",
    "持续帧数 (dur)": "Duration (dur)",
    "Hitbox 槽 (hb_slot)": "Hitbox Slot (hb_slot)",
    "绘制偏移 X (dx)": "Draw Offset X (dx)",
    "绘制偏移 Y (dy)": "Draw Offset Y (dy)",
    "该槽位映射的精灵帧 (slot → frame)": "Sprite Frame Mapped to Slot (slot → frame)",
    "原生字节标志 (Treasure 8B)": "Native Byte Flags (Treasure 8B)",
    "说明：": "Notes:",
    "为 60fps 下的持续 tick 数；": "is duration in 60fps ticks;",
    "为标准地面站立基线；": "is the standard standing floor baseline;",
    "允许普攻/冲刺取消，": "allows normal/dash cancels,",
    "为不可取消必杀段。": "marks non-cancelable special active frames.",
    "🔴 攻击框 Hitbox": "🔴 Attack Hitbox",
    "🟡 防御感应框": "🟡 Guard Trigger Box",
    "🔵 受击框 Hurtbox": "🔵 Hurtbox",
    "🟢 身体推挤框": "🟢 Pushbox",
    "身体推挤框": "Pushbox",

    // Tab 2: Sprites & Tiles
    "🔒 零原版素材保护（原版角色技能 Mod 只读预览模式）": "🔒 Zero-ROM-Asset Protection (Vanilla Skill Mod Read-Only Preview)",
    "以下精灵帧均从你本机已认证官方 ROM 实时解码到内存预览，本地目录与导出的": "All sprites below are decoded live in RAM from your local official ROM for preview. Local folders and exported",
    "均保持": "contain",
    "0 字节原版图片": "0 bytes of copyrighted ROM art",
    "。请前往「🎬 动画与判定」「🌈 4P 调色板」「⚡ 技能与特效」进行招式、帧数、判定框与物理改造；如需重绘角色外观请新建「原创角色」。": ". Use Animations, 4P Palettes, and Skills & FX to tune moves, frame data, hitboxes & physics; create an Original Fighter to redraw sprites.",
    "精灵帧库 (": "Sprite Library (",
    "＋ 导入 PNG": "+ Import PNG",
    "筛选动作帧 (idle / walk / air)...": "Filter frames (idle / walk / air)...",
    "画笔": "Pencil",
    "✏️ 画笔": "✏️ Pencil",
    "橡皮 (透明色 0)": "Eraser (Index 0 Transparent)",
    "🧽 橡皮": "🧽 Eraser",
    "吸管": "Eyedropper",
    "💧 吸管": "💧 Picker",
    "↩ 撤销": "↩ Undo",
    "左移 1px": "Nudge Left 1px",
    "上移 1px": "Nudge Up 1px",
    "下移 1px": "Nudge Down 1px",
    "右移 1px": "Nudge Right 1px",
    "自动脚底贴齐地面线 y=78": "Auto-snap feet to ground line Y=78",
    "⬇ 脚底": "⬇ Ground",
    "躯干自动居中 X=56 并贴齐脚底 Y=78": "Auto-center torso X=56 and snap feet Y=78",
    "水平翻转": "Flip Horizontally",
    "⇄ 翻转": "⇄ Flip H",
    "💾 保存本帧": "💾 Save Frame",
    "缩放": "Scale",
    "像素画等比缩小 10%": "Scale sprite down 10%",
    "像素画等比放大 10%": "Scale sprite up 10%",
    "精确缩放百分比 (%)": "Exact scale percentage (%)",
    "按输入百分比无损像素缩放本帧": "Scale this frame by exact percentage (nearest-neighbor)",
    "应用%": "Apply %",
    "按目标站姿高度（如 63/71/80px）等比缩放全角色所有帧，并自动重算全部 181 个判定框": "Scale all fighter frames proportionally to target standing height (e.g., 63/71/80px) & recompute all 181 hitboxes",
    "📏 全角等比缩放": "📏 Scale Whole Roster",
    "一键批量归一化全角色帧的体型比例、居中轴 X=56 与脚底线 Y=78": "Batch-normalize all frames to consistent scale, center X=56, and floor Y=78",
    "📐 全帧归一化": "📐 Normalize All",
    "8×8 网格": "8×8 Grid",
    "基线": "Guides",
    "叠加原版角色体型参照线": "Overlay vanilla fighter height ruler",
    "标尺: 无": "Ruler: Off",
    "浦饭 63px": "Yusuke 63px",
    "桑原 71px": "Kuwabara 71px",
    "仙水 80px": "Sensui 80px",
    "112×112 MD 精灵画布 · 脚底基线 Y=78 · 中心轴 X=56": "112×112 MD Sprite Canvas · Floor Y=78 · Center X=56",
    "调色板画笔色 (0=透明, 1..15)": "Palette Brush Color (0=Transparent, 1–15)",
    "替换当前帧图像": "Replace Current Frame Image",
    "📂 上传 PNG / 绿幕图替换本帧": "📂 Upload PNG / Green-Screen to Replace Frame",
    "引用本帧的 ROM 槽位": "ROM Slots Referencing This Frame",
    "暂未被槽位引用（可在动画时间轴中绑定）": "Not yet referenced by any slot (bind in Animation Timeline)",
    "⛔ 超 60t 硬上限（编译时将裁剪边缘稀疏瓦片）": "⛔ Exceeds 60t hard limit (sparse edge tiles will be pruned on build)",
    "⚠️ 接近 60t 上限（建议控制在 ≤56t）": "⚠️ Near 60t limit (keep ≤56t recommended)",
    "✅ MD VDP 硬件体检通过（零裁剪风险）": "✅ MD VDP Hardware Check Passed (Zero Prune Risk)",
    "紧贴画布边缘": "Touching canvas edge",
    "安全": "Safe",

    // Tab 3: 4P Palettes
    "1P 主色": "1P Main",
    "✨ 基于 1P 自动生成 2P/3P/4P（锁 HUD 与肤色）": "✨ Auto-Generate 2P/3P/4P from 1P (Locks HUD & Skin)",
    "Mega Drive 硬件使用": "Mega Drive hardware uses",
    "9-bit CRAM 色深": "9-bit CRAM color depth",
    "（RGB 每通道仅 8 档：0 / 34 / 68 / 102 / 136 / 170 / 204 / 238），工坊自动硬件吸附。 注意": " (8 steps per RGB channel: 0/34/68/102/136/170/204/238), auto-snapped by Studio. Note:",
    "Index 0~5 同时参与原版血条/头像边框渲染": "Indices 0–5 also drive the vanilla HP bar / portrait border",
    "，请保留红/橙/金黄顺序以防破坏 HUD！": " — preserve the red/orange/gold order to keep HUD intact!",
    "4P 实时同屏换色预览": "Live 4P Side-by-Side Palette Preview",

    // Tab 4: Skills & FX
    "⚡ 技能与特效设计工坊（9 大模块化技能原型 · 8 槽自定义特效 · 24 种搓招）": "⚡ Skills & FX Studio (9 Modular Archetypes · 8 Custom FX Slots · 24 Motions)",
    "点击下方任意技能卡即可在演武舞台 60fps 实时预览「人物出招动作 + 真实 16 色特效 + 弹道/判定」；可自由切换技能原型、自定义搓招/灵力/伤害/受击/绑定动作，并在右侧手绘或导入 PNG 替换技能特效贴图。": "Click any skill card below for a live 60fps stage preview (fighter animation + authentic 16-color FX + trajectory/hitboxes). Switch archetypes, tune motion/SP/damage/hitstun/anim, and paint or import custom FX sprites on the right.",
    "⚔️ 原版角色技能改造控制中心": "⚔️ Vanilla Fighter Skill Mod Control Center",
    "技能挂载模式：": "Skill Mount Mode:",
    "📜 本角色原版固有必杀技（直读本机官方 ROM）": "📜 Native Vanilla Special Moves (Live Local ROM Read)",
    "➕ 额外叠加自创必杀 & 原创特效（可选扩展槽）": "➕ Bonus Custom Specials & Original FX (Extension Slots)",
    "🏃 战斗与移动物理参数（原生 30B": "🏃 Combat & Movement Physics (Native 30B",
    "· 实时重定位）": "· Live Relocated)",
    "↺ 还原该角色原版物理": "↺ Reset Vanilla Physics",
    "步行速度": "Walk Speed",
    "跳跃初速": "Jump Velocity",
    "重力系数": "Gravity",
    "空中横移": "Air Drift",
    "冲刺爆发": "Dash Impulse",
    "眩晕耐力": "Dizzy Endurance",
    "角色体重": "Fighter Weight",
    "🎬 60fps 原版必杀实时演武舞台（直读本机官方 ROM）": "🎬 60fps Live Vanilla Move Stage (Direct Local ROM)",
    "判定框": "Hitboxes",
    "↻ 重播": "↻ Replay",
    "选择上方或下方任意原版必杀技，实时预览角色本体动作、原版判定框与 68000 机制解析；复杂多对象特效与弹道请使用右上角「▶ 内存试玩」实机查看。": "Pick any vanilla move to preview fighter motion, native hitboxes, and 68000 behavior; use '▶ Playtest' above for live multi-object trajectories.",
    "✨ 本角色原版 ROM 特效与投射物伤害（内存直读）": "✨ Native ROM FX & Projectile Damage (Live RAM Read)",
    "将全部原版必杀的 SP 消耗、红血门槛、速度与投射物伤害恢复官方默认": "Reset all vanilla special SP costs, Red-HP thresholds, velocities & projectile damages to factory defaults",
    "↺ 全部还原原版": "↺ Reset All Vanilla",
    "🧩 拓展必杀 & Skill-Forge 68000 脚本魔改区（新增招式 / 接管原版招式）": "🧩 Bonus Specials & Skill-Forge 68000 Scripts (Add / Override Vanilla Moves)",
    "以下 7 槽既可以绑定": "These 7 slots can either bind",
    "新搓招": "new command motions",
    "叠加额外必杀（如幻海「灵光镜反冲」": "for bonus specials (e.g., Genkai's Spirit Mirror Reflect",
    "），也可以绑定与原版招式": "), or bind the",
    "相同的搓招": "same command as a vanilla move",
    "（如仙水": " (e.g., Sensui's",
    "）并用": ") with a",
    "Skill-Forge 脚本": "Skill-Forge 68000 script",
    "彻底改写该原版招式的机制（如踢出 3 颗独立红球波），其余未拦截的原版招式 100% 完整保留！": "to completely overhaul that move (e.g., 3-Red-Ball Kick) while preserving all untouched vanilla moves 100%!",
    "🎬 60fps 实时演武预览舞台": "🎬 60fps Live Move Preview Stage",
    "点击下方任意技能卡片实时演武预览...": "Click any skill card below to preview live...",
    "✨ 技能特效工坊（8 槽可编辑 MD 像素特效）": "✨ Skill FX Studio (8 Editable MD Pixel FX Slots)",
    "全局风格一键换装：": "Global FX Style Preset:",
    "左键绘制像素，右键擦除": "Left-click to paint, right-click to erase",
    "气功弹 32×32": "Energy Orb 32×32",
    "气功弹 / 波动炮": "Energy Orb / Beam",
    "斩击波 / 冲击浪": "Slash Wave / Shockwave",
    "斜光矢 / 飞刃弹": "Diagonal Bolt / Blade",
    "地面预警法阵": "Ground Warning Sigil",
    "天雷柱 / 光柱": "Sky Pillar / Lightning",
    "光环柱 / 爆破波": "Aura Pillar / Nova Burst",
    "瞬身残影柱": "Blink Afterimage Column",
    "蓄力爆闪 / 火花": "Charge Flash / Sparks",
    "超杀终结特效": "Ultimate Finisher FX",
    "风格生成": "Style Auto-Gen",
    "单槽特效风格": "Per-slot FX style",
    "MD 硬件精灵镜像打包（节省大量 VDP 瓦片预算）": "MD hardware sprite mirror packing (saves substantial VDP tiles)",
    "无镜像": "No Mirror",
    "左右镜像 (-50%)": "Mirror H (-50%)",
    "四象限镜像 (-75%)": "4-Quad Mirror (-75%)",
    "📂 导入 PNG": "📂 Import PNG",
    "去绿幕": "Strip Green",
    "恢复风格自动生成": "Reset to procedural style",
    "↺ 重置": "↺ Reset",
    "💾 保存特效": "💾 Save FX",
    "对手木桩": "Training Dummy",
    "自绘": "Custom",
    "🎨 自定义像素": "🎨 Custom Pixels",
    "▶ 演武": "▶ Preview",
    "🎬 帧/判定": "🎬 Frames/HB",
    "跳转到「动画与判定」精修本招动作帧数与判定框": "Jump to Animations & Hitboxes to refine this move's frames & hitboxes",
    "用 Skill-Forge 68000 脚本接管并魔改本原版招式的机制（零破坏原版其他招式）": "Intercept & overhaul this vanilla move with a Skill-Forge 68000 script (other vanilla moves untouched)",
    "🧩 查看脚本": "🧩 View Script",
    "🧩 脚本改机制": "🧩 Script Override",
    "还原该招式为官方原版参数": "Reset this move to vanilla defaults",
    "编辑脚本槽 →": "Edit Script Slot →",
    "🧩 已由 Skill-Forge 68000 脚本接管": "🧩 Overridden by Skill-Forge 68000 Script",
    "⚡ 已由自定义槽接管": "⚡ Overridden by Custom Slot",
    "（Hybrid 优先拦截此搓招，其余原版招式完整保留）": " (Hybrid intercepts this motion first; all other vanilla moves remain intact)",
    "🩸 血量门槛 HP ≤": "🩸 HP Threshold ≤",
    "恢复原版红血 (111)": "Restore Vanilla Red-HP (111)",
    "🔓 满血随时放 (223)": "🔓 Unlock Full-HP (223)",
    "⚔️ 快捷缩放近身伤害：": "⚔️ Quick Melee Damage Scale:",
    "1.0x 原版": "1.0x Vanilla",
    "1.5x 强化": "1.5x Boost",
    "2.0x 爆发": "2.0x Burst",
    "原版": "Vanilla",
    "近身必杀": "Melee Special",
    "飞行道具": "Projectile",
    "🔥 红血超杀": "🔥 Red-HP Super",
    "位移 / 特殊": "Mobility / Utility",
    "空中必杀": "Air Special",
    "原版必杀": "Vanilla Special",
    "特殊动作": "Special Action",
    "位移 / 特殊机制技": "Mobility / Utility Move",
    "🛡️隔离": "🛡️Isolated",
    "编译时自动生成独立角色隔离桩，修改不会影响其他角色": "Auto-generates per-fighter isolation stub on build; edits won't affect other fighters",
    "在演武舞台预览此形态": "Preview this variant on stage",
    "该原版角色的全部必杀技均为": "All special moves for this vanilla fighter use",
    "人物本体近身判定": "melee fighter hitboxes",
    "（不调用外部": " (no external",
    "飞行道具库）。可直接点击下方技能卡调整 SP 耗蓝、红血门槛、突进速度、伤害倍率，或点「🎬 精修帧与判定」进入判定框画布编辑。": " projectile bank). Use the move cards below to tune SP cost, Red-HP threshold, dash velocity, and damage scaling, or click Frames/HB to edit hitboxes.",
    "原版必杀（Replace 模式下已被下方 7 槽接管）：": "Vanilla Specials (replaced by the 7 custom slots below in Replace mode):",
    "✅ 原版固有必杀（当前完整保留）：": "✅ Native Vanilla Specials (preserved intact):",
    "🔒 零原版素材落盘 · 原版招式/特效/外观运行时直读本机官方 ROM": "🔒 Zero ROM Assets on Disk · Vanilla Moves/FX/Art Read Live from Local ROM",
    "⚔️ 原版技能 + 叠加新必杀 (Hybrid · 推荐)": "⚔️ Vanilla + Bonus Specials (Hybrid · Recommended)",
    "⚖️ 仅改数值 / 帧数 / 判定 / 物理 (Vanilla)": "⚖️ Balance / Frames / Hitboxes / Physics Only (Vanilla)",
    "🔥 全量替换为 7 槽自定义必杀 (Replace)": "🔥 Full 7-Slot Custom Replace (Replace)",
    "🔥 7 槽全量自定义必杀 & Skill-Forge 脚本（Replace 主编辑区）": "🔥 7-Slot Full Custom Specials & Skill-Forge Scripts (Replace Editor)",
    "🧩 拓展必杀 & Skill-Forge 脚本魔改槽（可新增或接管原版招式）": "🧩 Bonus Specials & Skill-Forge Script Slots (Add / Intercept Vanilla Moves)",
    "点击修改招式名称": "Click to rename move",
    "在演武舞台预览本招": "Preview this move on stage",
    "▶ 预览": "▶ Preview",
    "启用": "Enabled",
    "🧩 技能原型": "🧩 Archetype",
    "🎮 方向搓招": "🎮 Motion Input",
    "🎮 方向搓招 (空中)": "🎮 Air Motion Input",
    "🔘 触发按键": "🔘 Trigger Button",
    "A+B 同时按": "A+B Simultaneous",
    "灵力消耗 SP": "Spirit Cost (SP)",
    "技能伤害": "Skill Damage",
    "受击效果": "Hit Reaction",
    "判定框尺寸": "Hitbox Scale",
    "绑定出招动作": "Bound Animation",
    "🎨 编辑": "🎨 Edit",
    "在右上角特效工坊中手绘/替换此特效": "Paint or replace this FX in the FX Studio above",
    "绑定技能特效": "Bound FX Sprite",
    "喊招语音": "Voice Cue",
    "仅残血可用": "Red-HP Only",
    "-- 套用硬核机制预设 --": "-- Apply Skill-Forge Preset --",
    "一键套用内置硬核机制预设，或由 AI Agent 通过 Skill-Forge API 编排自定义原语": "Apply a built-in Skill-Forge preset or author custom 68000 primitives via API",
    "由 Skill-Forge API / yyh-skill-forge Agent Skill 编排的 68000 自定义状态机脚本（纯 JSON，零版权素材，随 .yyhchar 打包）。": "Custom 68000 state-machine script authored via Skill-Forge API (pure JSON, zero ROM assets, bundled in .yyhchar).",

    // Skill Slot Labels & Params
    "技能 ①": "Skill 1",
    "技能 ②": "Skill 2",
    "技能 ③ (空中)": "Skill 3 (Air)",
    "技能 ④": "Skill 4",
    "技能 ⑤": "Skill 5",
    "技能 ⑥": "Skill 6",
    "★ 技能 ⑦ (超杀)": "★ Skill 7 (Super)",
    "前冲速度 (px/f)": "Dash Speed (px/f)",
    "挥击释放斩击波": "Emit Slash Wave on Swing",
    "斩击波飞行速 (px/f)": "Slash Wave Speed (px/f)",
    "前冲火花残影": "Dash Spark Trail",
    "发射数量 (1直/2排/3扇)": "Shot Count (1/2/3 Fan)",
    "弹体飞行速 (px/f)": "Projectile Speed (px/f)",
    "3发扇形散射角 (vy)": "3-Way Fan Spread (vy)",
    "起手帧 (ticks)": "Startup (ticks)",
    "起手蓄力爆闪特效": "Startup Charge Flash FX",
    "齐射发数 (1~3)": "Volley Count (1–3)",
    "第1发水平速 (vx)": "Bolt 1 Speed X (vx)",
    "第1发下落速 (vy)": "Bolt 1 Fall Y (vy)",
    "第2发水平速 (vx)": "Bolt 2 Speed X (vx)",
    "第2发下落速 (vy)": "Bolt 2 Fall Y (vy)",
    "第3发水平速 (vx)": "Bolt 3 Speed X (vx)",
    "第3发下落速 (vy)": "Bolt 3 Fall Y (vy)",
    "自动锁定对手 X 坐标": "Auto-Track Opponent X",
    "非锁定前方距离 (px)": "Fixed Forward Dist (px)",
    "地面法阵预警帧数": "Warning Sigil Frames",
    "头顶引雷闪光": "Overhead Lightning Flash",
    "绕背落地距离 (px)": "Teleport Behind Dist (px)",
    "原地留 2 名 1:1 分身": "Spawn 2 Clone Decoys",
    "地面分身射箭延迟 (f)": "Ground Clone Delay (f)",
    "跃空分身射箭延迟 (f)": "Air Clone Delay (f)",
    "分身弹体速度 (px/f)": "Clone Shot Speed (px/f)",
    "恢复血量 (+HP)": "Heal Amount (+HP)",
    "额外耗气 (-SP)": "Extra SP Cost (-SP)",
    "分身聚拢距离 (px)": "Clone Merge Dist (px)",
    "冲击波扩散半径 (px)": "Shockwave Radius (px)",
    "冲击波外扩速 (px/f)": "Shockwave Speed (px/f)",
    "升空速度 (px/f)": "Rising Speed (px/f)",
    "前进位移 (px/f)": "Forward Drift (px/f)",
    "升龙火花残影": "DP Spark Trail",
    "浮空高度 (px)": "Levitate Height (px)",
    "第1波：3 分身扇射": "Wave 1: 3-Clone Fan Shot",
    "第2波：3 连汇聚齐射": "Wave 2: 3-Shot Focus Volley",
    "齐射弹速 (px/f)": "Volley Speed (px/f)",

    // Archetypes, Motions, Buttons, FX Styles, Hit Effects, Box Scales
    "⚔️ 突进连斩 / 冲锋波": "⚔️ Rush Slash / Dash Wave",
    "🔥 直线波 / 多发散射弹幕": "🔥 Beam / Multi-Shot Spread",
    "☄️ 空中斜向弹雨": "☄️ Air Diagonal Volley",
    "⚡ 定点落柱 / 召唤天雷": "⚡ Targeted Sky Pillar",
    "💨 瞬身绕背 + 分身夹击": "💨 Blink Behind + Clones",
    "💚 聚气再生 / 融合爆气": "💚 Spirit Heal / Fusion Burst",
    "💥 周身范围爆破 (AoE)": "💥 Radial Nova Burst (AoE)",
    "🐉 升龙对空斩 (DP)": "🐉 Rising Uppercut (DP)",
    "★ 终极超杀 · 浮空齐射": "★ Ultimate · Air Barrage",
    "🧩 Skill-Forge 自定义 68000 脚本": "🧩 Skill-Forge Custom 68000 Script",
    "🧩 可编程 68000 原语脚本 (Skill-Forge)": "🧩 Programmable 68000 Script (Skill-Forge)",
    "↓↘→ (236 波动)": "↓↘→ (236 QCF)",
    "→↘↓ (632 逆波动)": "→↘↓ (632 Reverse)",
    "↓↓ (22 双下)": "↓↓ (22 Double Down)",
    "↓↑ (28 下上)": "↓↑ (28 Down-Up)",
    "↑↑ (88 双上)": "↑↑ (88 Double Up)",
    "↘↘ (33 双斜下)": "↘↘ (33 Double DF)",
    "→↓→ (626 升龙)": "→↓→ (626 DP)",
    "↓→↓ (262 下前下)": "↓→↓ (262 D-F-D)",
    "↓↓→ (226 藏马/酎)": "↓↓→ (226 D-D-F)",
    "→↓↓ (622 前双下)": "→↓↓ (622 F-D-D)",
    "↓→↑ (268 下前上)": "↓→↑ (268 D-F-U)",
    "→↓↑ (628 前下上)": "→↓↑ (628 F-D-U)",
    "↓→↗ (269 仙水超杀)": "↓→↗ (269 Sensui Super)",
    "↓→↓→ (2626 飞影超杀)": "↓→↓→ (2626 Hiei Super)",
    "→↓→↓ (6262 户愚吕超杀)": "→↓→↓ (6262 Toguro Super)",
    "↓↘→↓↘→ (236236 真空波)": "↓↘→↓↘→ (236236 Double QCF)",
    "A+B (同时按)": "A+B (Simultaneous)",
    "连按 (百裂拳连打)": "Mash (Rapid Tap)",
    "蓄力 [↓]↑ (0.5s)": "Charge [↓]↑ (0.5s)",
    "↓↙← (214 空中反波动)": "↓↙← (214 Air QCB)",
    "←→ (46 空中后前)": "←→ (46 Air B-F)",
    "→← (64 空中前后)": "→← (64 Air F-B)",
    "←↓→ (426 空中半圈前)": "←↓→ (426 Air HCF)",
    "→↓← (624 空中半圈后)": "→↓← (624 Air HCB)",
    "B (轻攻)": "B (Light)",
    "A (重攻)": "A (Heavy)",
    "A 或 B (轻重皆可)": "A or B (Either)",
    "A / B / C (任意键)": "A / B / C (Any)",
    "C (防御键)": "C (Guard)",
    "⚡ 雷霆": "⚡ Lightning",
    "🔥 烈焰": "🔥 Flame",
    "❄️ 寒冰": "❄️ Frost",
    "⚔️ 剑气": "⚔️ Sword Aura",
    "🌑 暗影": "🌑 Shadow",
    "✨ 圣光": "✨ Holy Light",
    "⚡ 雷霆电光": "⚡ Lightning Arc",
    "🔥 烈焰爆炎": "🔥 Blazing Flame",
    "❄️ 寒冰晶刺": "❄️ Glacial Frost",
    "⚔️ 凌厉剑气": "⚔️ Razor Sword Aura",
    "🌑 暗影魔气": "🌑 Dark Shadow",
    "✨ 圣光灵能": "✨ Sacred Light",
    "轻硬直 (可连段)": "Light Hitstun (Comboable)",
    "重硬直 (强击退)": "Heavy Hitstun (Pushback)",
    "吹飞倒地": "Knockdown Blowback",
    "挑空弹飞": "Air Launch",
    "强削防 / 高眩晕": "Guard Crush / High Stun",
    "紧凑 (0.75x)": "Compact (0.75x)",
    "标准 (1.0x)": "Standard (1.0x)",
    "宽广 (1.3x)": "Wide (1.3x)",
    "巨型 (1.6x)": "Massive (1.6x)",

    // Tab 5: Voices (Z80 DPCM)
    "🎙️ 声音与配音工坊（Mega Drive Z80 4-bit DPCM）": "🎙️ Voice & Audio Studio (Mega Drive Z80 4-bit DPCM)",
    "直连 1994 MD 实机 Z80 声道（": "Direct 1994 MD Z80 voice channel (",
    "· 32KB 独立语音银行 · 8000Hz 4-bit 压缩 · 8 轨全覆盖）。支持上传 WAV / AI 配音 /": "· 32 KB bank · 8000 Hz 4-bit DPCM · 8 tracks). Upload WAV / AI voice /",
    "麦克风直录": "Live Mic Recording",
    "，随": ", packaged in",
    "Mod 包导出并在内存中热挂载。": "and hot-mounted in RAM.",
    "Z80 语音银行": "Z80 Voice Bank",
    "每轨可独立变调、增益、头尾裁切与自动去静音": "Per-track pitch shift, gain, head/tail trim & auto silence trim",
    "▶ 连续试听全套 (MD音质)": "▶ Preview All Tracks (MD DPCM)",
    "🎹 一键合成 8 轨原创配音": "🎹 Synthesize 8 Original Voices",
    "正在读取 Z80 语音银行...": "Loading Z80 voice bank...",
    "✨ 自定义替换": "✨ Custom Override",
    "🔒 原版 ROM": "🔒 Vanilla ROM",
    "移除自定义语音并恢复此轨原版 ROM 语音": "Remove custom audio and restore vanilla ROM voice",
    "当前为原版 ROM 语音": "Using vanilla ROM voice",
    "清空此槽位": "Clear this slot",
    "↺ 还原原版": "↺ Restore Vanilla",
    "触发条件：": "Trigger: ",
    "点击立即以 MD 8kHz DPCM 实机音质试听": "Click to audition in authentic MD 8 kHz DPCM audio",
    "尚未上传音频": "No audio uploaded yet",
    "🕹️ 试听原版 MD": "🕹️ Play Vanilla MD",
    "🕹️ MD 实机": "🕹️ MD DPCM",
    "🔊 原声 8k": "🔊 Raw 8k",
    "📂 上传替换": "📂 Replace WAV",
    "📂 上传 WAV": "📂 Upload WAV",
    "⏹ 停止录音": "⏹ Stop Rec",
    "🎙️ 录音": "🎙️ Record",
    "🔒 原版 ROM 语音纯内存只读试听（不写入磁盘与 .yyhchar）· 上传或录制原创音频后可单独替换此轨并调变调/增益": "🔒 Vanilla ROM voice is RAM-only read-only (never saved to disk/.yyhchar) · Upload or record custom audio to override & tune pitch/gain",
    "变调": "Pitch",
    "增益": "Gain",
    "头裁切(ms)": "Trim Start (ms)",
    "尾裁切(ms)": "Trim End (ms)",
    "自动去静音": "Auto Trim Silence",
    "普攻气合 / 呐喊 (Kiai)": "Normal Attack Shout (Kiai)",
    "受击惨叫 / 击飞 (Hurt)": "Hit Cry / Launch (Hurt)",
    "必杀② 地面波动喊招 (236+B)": "Special 2: Projectile Callout (236+B)",
    "必杀④ 定点天雷喊招 (22+B)": "Special 4: Sky Strike Callout (22+B)",
    "必杀① 连打突进喊招 (连打 A/B)": "Special 1: Rush Callout (Mash A/B)",
    "必杀⑤ 瞬身夹击喊招 (236+A)": "Special 5: Blink Callout (236+A)",
    "★ 终极超必杀喊招 (626+A)": "★ Ultimate Super Callout (626+A)",
    "必杀⑥ 归元再生喊招 (22+A)": "Special 6: Heal Callout (22+A)",
    "轻重攻 / 蓄力 / 挥拳": "Normals / Charge / Swings",
    "重受击 / 击倒": "Heavy Hit / Knockdown",
    "连按 A / B": "Mash A / B",
    "→↓↘ + A (超必杀)": "→↓↘ + A (Ultimate)",
    "普攻 / 气合短喊": "Normal / Short Kiai",
    "轻重攻 / 挥击 / 气合": "Normals / Swings / Kiai",
    "必杀技喊招": "Special Move Callout",
    "原版必杀技出招": "Vanilla Special Activation",
    "受击 / 蓄势语音": "Hurt / Charge Voice",
    "受击 / 击飞 / 蓄势": "Hurt / Knockback / Charge",
    "超必杀 / 胜利高优": "Super / Victory (High Priority)",
    "超必杀 / 爆发 / 胜利": "Super / Burst / Victory",
    "原版 ROM 触发": "Vanilla ROM Trigger",
    "原版语音": "Vanilla Voice",

    // Tab 6: Profile & HUD
    "🪪 角色档案与基础战斗参数": "🪪 Fighter Profile & Base Combat Stats",
    "角色名称": "Fighter Name",
    "称号 / 简介标题": "Title / Subtitle",
    "作者署名": "Author",
    "版本号": "Version",
    "眩晕耐力阈值 (Dizzy Threshold, 原版 40~64, 越高越难被打晕)": "Dizzy Threshold (Vanilla 40–64; higher = harder to stun)",
    "创作说明 / 招式备注": "Creator Notes / Move List",
    "🖼️ HUD 32×32 头像 & 32×16 汉字名牌": "🖼️ HUD 32×32 Portrait & 32×16 Kanji Nameplate",
    "32×32 HUD 头像 (4×4 MD Tiles)": "32×32 HUD Portrait (4×4 MD Tiles)",
    "上传替换头像 PNG": "Upload Portrait PNG",
    "32×16 点阵汉字名牌 (4×2 Tiles)": "32×16 Bitmap Nameplate (4×2 Tiles)",
    "最多4字，如 苍锋": "Up to 4 chars (e.g., FANG)",
    "生成点阵": "Generate Bitmap",
    "官方示例与工程体检": "Project Summary & Health",

    // Tab 7: Export & Playtest
    "🔒 合规纯 Mod 模式（零 ROM 修改）": "🔒 Compliant Pure-Mod Mode (Zero ROM Modification)",
    "工坊绝不修改原版 ROM，也不在硬盘生成任何改版": "Studio never alters original ROMs or writes any patched",
    "镜像。仅导出纯原创": "images to disk. Only pure original",
    "Mod 包，由启动器在已认证官方原版 ROM 上通过内存软补丁动态加载。": "Mod packages are exported and dynamically soft-patched in RAM over a verified official ROM.",
    "正在检测官方认证 ROM...": "Checking verified official ROM...",
    "🔍 Mod 硬件合规校验与内存补丁体检": "🔍 Mod Hardware Compliance & RAM Patch Audit",
    "在不改动本地原版 ROM 的前提下，验证精灵瓦片预算、重定位碰撞表 (": "Verifies sprite tile budget, relocated hitbox table (",
    ")、参数化 68000 引擎与": "), parametric 68000 engine, and",
    "32KB Z80 语音银行 (": "32 KB Z80 voice bank (",
    "的纯内存差分完整性。": " pure-RAM patch integrity without touching local ROMs.",
    "🔍 运行 Mod 合规校验": "🔍 Run Mod Compliance Check",
    "🏅 五维质量体检": "🏅 5-Dim Quality Audit",
    "🧪 运行纯内存实机冒烟校验 (95帧)": "🧪 Run 95-Frame RAM Smoke Test",
    "点击上方「🔍 运行 Mod 合规校验」检查硬件预算与内存补丁完整性（绝不改写任何 ROM 文件）。": "Click '🔍 Run Mod Compliance Check' above to verify hardware budget & RAM patch integrity (never writes ROM files).",
    "点击「🔍 运行 Mod 合规校验」验证精灵/判定/技能/配音的内存软补丁完整性（绝不改动原版 ROM）。": "Click '🔍 Run Mod Compliance Check' to validate sprites, hitboxes, skills & voices RAM patch integrity (never alters original ROM).",
    "📦 导出 Mod 包 & 加载到主启动器": "📦 Export Mod Package & Install to Launcher",
    "仅包含你的原创精灵 PNG、调色板、帧数据、判定框、招式参数与 8 轨配音 WAV（": "Contains only your original PNGs, palettes, frame data, hitboxes, skill configs & 8 WAV voices (",
    "0 字节原版版权 ROM": "0 bytes of copyrighted ROM",
    "），可合法分享社区或一键安装进主启动器": ") — safe to share or 1-click install to launcher",
    "目录。": "folder.",
    "📤 导出 .yyhchar Mod 包": "📤 Export .yyhchar Mod",
    "🚀 一键安装到主启动器": "🚀 Install to Launcher",
    "📥 导入他人 .yyhchar": "📥 Import .yyhchar",
    "🖼️ 全帧图鉴 PNG": "🖼️ Contact Sheet PNG",
    "🎮 纯内存热加载试玩（基于玩家自备官方认证 ROM）": "🎮 Pure-RAM Hot-Load Playtest (Uses Your Verified Official ROM)",
    "🥋 1994 原版像素练功房（不改 ROM · 实时判定框）": "🥋 1994 Pixel Training Room (Zero ROM Edits · Live Hitboxes)",
    "原生引擎内存热挂载本 Mod，默认以 1994 原版像素启动并自带": "Mounts this Mod in pure RAM using native 1994 pixels with",
    "实时 68000 判定框": "Live 68000 Hitboxes",
    "，": ", press",
    "随时切 HD-2D /": "to toggle HD-2D /",
    "速重开。": "for instant restart.",
    "启动原版像素练功房试玩": "Launch Pixel Training Room",
    "✨ L3 高清 HD-2D 客户端（yyh_hd.dll 纯内存软补丁）": "✨ L3 HD-2D Client (yyh_hd.dll Pure-RAM Soft Patch)",
    "OpenGL 3.3 高清客户端在内存中将本 Mod 叠加到已认证官方 ROM，60fps 实战体验高清画质与完整配音！": "Mounts this Mod in RAM on the OpenGL 3.3 HD client for 60fps live combat with HD visuals and full Z80 voices!",
    "启动 L3 高清内存试玩": "Launch L3 HD Playtest",
    "🤖 官方主启动器 · AI 实战加载 (--char-mod)": "🤖 Main Launcher · AI Battle Mode (--char-mod)",
    "以标准": "Launch the main client with standard",
    "Mod 形式拉起官方主启动器，直接用你的原创角色挑战强化学习大师 AI！": "Mod loading to fight the Master RL AI with your custom fighter!",
    "拉起主启动器加载本 Mod": "Launch Main Client with Mod",
    "🤖 AI Agent 自动化创作接口 (`/api/v1`)": "🤖 AI Agent Automation API (`/api/v1`)",
    "支持 Claude Code / Codex / Antigravity / Cursor 等 AI Agent 直接通过 HTTP API 或": "Supports Claude Code / Codex / Antigravity / Cursor AI Agents via HTTP API or",
    "自动创作、视觉自检、内存冒烟并安装/导出": "for automated creation, visual checks, RAM smoke tests, and exporting",
    "Mod。": "Mods.",
    "📋 复制 AI Agent 提示词": "📋 Copy AI Agent Prompt",
    "👁️ 预览提示词": "👁️ Preview Prompt",

    // Modals
    "＋ 新建 Mod 工程": "+ New Mod Project",
    "＋ 新建原创角色工程": "+ New Original Fighter Project",
    "⚔️ 从本机 ROM 载入原版角色技能 Mod": "⚔️ Load Vanilla Fighter Skill Mod from Local ROM",
    "🎨 原创角色模式 (Original)": "🎨 Original Fighter (Original)",
    "⚔️ 原版角色技能魔改 (Vanilla Skill Mod)": "⚔️ Vanilla Skill Mod",
    "零版权资产架构": "Zero-ROM-Asset Architecture",
    "：工坊直接从你本机已认证官方 ROM 实时还原所选原版角色的动作、帧图、判定框与物理参数；": ": Studio reconstructs the chosen vanilla fighter's animations, sprites, hitboxes & physics live from your local ROM;",
    "本地目录与导出的": "local files and exported",
    "绝不包含任何原版图像、语音或 ROM 字节": "contain zero copyrighted images, voices, or ROM bytes",
    "，仅存纯 JSON 技能/平衡配方与你的原创特效！": " — only pure JSON skill/balance recipes and your original FX!",
    "选择要改造的原版角色（全 11 人支持）": "Select Vanilla Fighter to Mod (All 11 Supported)",
    "技能改造模式": "Skill Mod Mode",
    "⚔️ 原版技能 + 叠加新必杀 (Hybrid · 推荐：保留原版全部必杀，额外叠加新技能)": "⚔️ Vanilla + Bonus Specials (Hybrid · Recommended: Keep all vanilla moves + add new specials)",
    "⚖️ 仅改数值 / 帧数 / 判定 / 物理 (Vanilla：100% 保留原版招式机制)": "⚖️ Balance / Frames / Hitboxes / Physics Only (Vanilla: 100% native move mechanics)",
    "🔥 全量替换为 7 槽自定义必杀 (Replace：用 9 大技能原型彻底重铸 7 招)": "🔥 Full 7-Slot Custom Replace (Replace: Rebuild all 7 specials with 9 archetypes)",
    "工程 ID (英文/数字，如 flame_blade / hiei_awakened)": "Project ID (letters/digits, e.g., flame_blade / hiei_awakened)",
    "显示名称": "Display Name",
    "炎刃 (Flame Blade)": "Flame Blade",
    "HUD 汉字名 (1~4 字)": "HUD Nameplate (1–4 chars)",
    "炎刃": "BLADE",
    "称号": "Title",
    "烈焰武斗家": "Blazing Martial Artist",
    "初始化模板": "Starter Template",
    "基于原创 Demo「苍锋」克隆（推荐：含完整 77 帧与 181 碰撞框框架）": "Clone Original Demo 'Azure Fang' (Recommended: full 77 frames & 181 hitboxes scaffold)",
    "全新极简空白角色模板（从 1 张占位精灵起步）": "Minimal Blank Fighter Template (starts from 1 placeholder sprite)",
    "取消": "Cancel",
    "创建工程": "Create Project",
    "📂 导入 PNG / 绿幕图到 112×112 MD 精灵库": "📂 Import PNG / Green-Screen to 112×112 MD Sprite Bank",
    "目标帧名称（可填现有帧覆盖，或填新名新增）": "Target Frame Name (existing to overwrite, or new name to add)",
    "选择图像文件 (PNG/WebP/JPG)": "Select Image File (PNG/WebP/JPG)",
    "对齐模式": "Alignment Mode",
    "地面站立 (自动脚底贴齐 y=78)": "Grounded (Auto-snap feet to y=78)",
    "空中动作 (画布居中对齐)": "Aerial (Center on canvas)",
    "目标角色高度 (px)": "Target Fighter Height (px)",
    "✨ AI 原画一键转 MD 精灵（自动抠底 + 去绿边 + 15色 CRAM + ≤56t）": "✨ 1-Click AI Art → MD Sprite (Auto BG Key + Despill + 15-Color CRAM + ≤56t)",
    "自动扣除纯绿幕背景 (#00FF00)": "Auto-strip pure green screen (#00FF00)",
    "自动缩放至 MD 比例并保证 ≤56 Tiles 安全上限": "Auto-scale to MD proportions & guarantee ≤56 tiles safe cap",
    "自动量化并导入": "Quantize & Import",
    "🤖 角色工坊 · AI Agent 快速启动提示词": "🤖 Character Studio · AI Agent Quick-Start Prompt",
    "复制下方提示词发给你的 AI Agent（Codex / Claude Code / Antigravity / Cursor 等），末尾可直接补充你的角色设定、画风、声线或技能想法。": "Copy the prompt below to your AI Agent (Codex / Claude Code / Antigravity / Cursor, etc.). Append your fighter design, art style, voice, or skill ideas at the bottom.",
    "✨ 原创角色全流程": "✨ Full Original Fighter",
    "⚔️ 原版技能魔改": "⚔️ Vanilla Skill Mod",
    "🎯 当前板块": "🎯 Active Tab",
    "关闭": "Close",
    "📋 一键复制提示词": "📋 Copy Prompt",

    // Common Toasts & Messages
    "工程已保存至本地！": "Project saved locally!",
    "正在批量归一化全帧比例、居中轴 X=56 与脚底线 Y=78...": "Batch normalizing scale, center X=56, and floor Y=78...",
    "正在按真实像素为全部 181 个判定框槽位自动贴合...": "Auto-fitting all 181 hitbox slots from sprite pixels...",
    "正在校验 Mod 硬件预算与官方 ROM 内存软补丁...": "Validating Mod hardware budget & pure-RAM soft patch...",
    "🎬 正在纯内存驱动 MD 核心录制 60fps 立体声展示 MP4...": "🎬 Recording 60fps stereo showcase MP4 in pure RAM...",
    "正在基于已认证官方 ROM 准备纯内存 Mod 热加载...": "Preparing pure-RAM hot-load over verified official ROM...",
    "🎨 已打开 YYH 高清工坊 (如页面未启动请先运行「启动_高清工坊.bat」)": "🎨 Opened YYH HD Pack Studio (if not running, launch HD Pack Studio first)",
    "正在官方原版 ROM 上以纯内存软补丁跑 95 帧实机冒烟校验...": "Running 95-frame pure-RAM smoke test over official ROM...",
    "剪贴板受限，已在弹窗中展开提示词供手动全选复制": "Clipboard restricted — opened prompt modal for manual copy",
    "📋 已复制编辑后的 AI Agent 提示词！": "📋 Copied edited AI Agent prompt!",
    "请按 Ctrl+C 复制已选中的提示词": "Press Ctrl+C to copy the selected prompt",
    "已将全部原版必杀参数恢复为官方默认！": "Restored all vanilla special parameters to factory defaults!",
    "已还原该角色原版移动与战斗物理参数": "Restored fighter's vanilla movement & combat physics",
    "已恢复原版 50% 红血限制": "Restored vanilla 50% Red-HP threshold",
    "已解除红血限制！满血即可发动超必杀！": "Unlocked Red-HP restriction! Ultimate can trigger at full HP!",
    "已将本动画全部关键帧时长 ×2！": "Doubled (×2) all keyframe durations in this animation!",
    "已将本动画全部关键帧提速 25%！": "Sped up all keyframes in this animation by 25%!",
    "至少保留 1 个关键帧": "At least 1 keyframe is required",
    "请输入 40~96 之间的目标像素高度": "Please enter a target height between 40 and 96 px",
    "请填写帧名称并选择图片文件": "Please enter a frame name and choose an image file",
    "已生成 HUD 安全的 2P/3P/4P 配色！": "Generated HUD-safe 2P / 3P / 4P palettes!",
    "正在合成 100% 原创复古气合/必杀配音并编译 Z80 语音银行...": "Synthesizing 100% original retro voices & compiling Z80 voice bank...",
    "32×16 点阵名牌已生成！": "32×16 bitmap nameplate generated!",
    "32×32 HUD 头像已量化保存！": "32×32 HUD portrait quantized & saved!",
    "当前没有任何语音素材，可点击右侧「一键合成 8 轨原创配音」！": "No voice audio loaded yet — click 'Synthesize 8 Original Voices' on the right!",
    "未捕获到麦克风音频": "No microphone audio captured",
    "当前浏览器不支持麦克风录制，请使用「上传 WAV」导入配音": "Microphone recording unsupported in this browser; use 'Upload WAV' instead",
    "⚠️ 未检测到已认证官方 ROM（请在主启动器导入官方原版）": "⚠️ Verified official ROM not detected (import official ROM in Main Launcher)",
    "⚠️ 未检测到官方认证 ROM，暂无法纯内存还原原版语音（仍可上传原创 WAV 替换）": "⚠️ Official ROM not detected; cannot preview vanilla voices in RAM (custom WAV upload still works)",
    "输入目标站姿高度 (px)：\n参照原版：浦饭=63px · 桑原=71px · 仙水=80px\n将自动等比缩放全部帧并重算 181 个判定框！": "Enter target standing height (px):\nVanilla reference: Yusuke=63px · Kuwabara=71px · Sensui=80px\nScales all frames proportionally and recomputes all 181 hitboxes!",
    "当前是原版角色工程，已自动还原官方 ROM 原版语音。\n确定要用程序合成的原创配音覆盖全部语音槽位吗？（覆盖后仍可对单轨点击「↺ 还原原版」恢复）": "This is a Vanilla Skill Mod with native ROM voices restored.\nOverwrite all tracks with synthesized original voices? (You can still click '↺ Restore Vanilla' on any track.)",

    // 49 Action Catalog & Demo Skills & Presets
    "必杀① 连打突进·轻 (Mash B)": "Special 1: Rapid Rush Light (Mash B)",
    "必杀① 连打突进·快 (Mash A)": "Special 1: Rapid Rush Fast (Mash A)",
    "必杀② 地面波动 (236+B)": "Special 2: Ground Projectile (236+B)",
    "必杀③ 空中斜向弹幕 (空236+B)": "Special 3: Air Diagonal Shot (Air 236+B)",
    "必杀④ 定点天雷/落柱 (22+B)": "Special 4: Pillar Strike (22+B)",
    "必杀⑤ 瞬身夹击 (236+A)": "Special 5: Flash Ambush (236+A)",
    "必杀⑥ 分身融合再生 (22+A)": "Special 6: Clone Regen (22+A)",
    "★ 终极超必杀 (626+A)": "★ Ultimate Super (626+A)",
    "灵光镜反冲": "Spirit Mirror Reflect",
    "双发灵丸连射": "Dual Spirit Gun Barrage",
    "九连扇形灵光弹": "9-Pellet Spirit Wave Fan",
    "气钢当身瞬杀": "Sacred Armor Counter Flash",
    "亚空间时停绝杀": "Subspace Time-Stop Barrage",
    "裂蹴三连红球波": "Triple Resshu Red Sphere Kick",
    "超极限蓄力大灵丸 & 三连灵丸": "Overcharge Mega Rei-Gun & Triple Shot",
    "邪王炎杀·九龙波": "Dragon of the Darkness Flame · Nine Dragons",
    "浦饭幽助 (标准少年 63px)": "Yusuke (Standard 63px)",
    "桑原和真 (高大青年 71px)": "Kuwabara (Tall 71px)",
    "仙水忍 (修长BOSS 80px)": "Sensui (Boss Tall 80px)",
    "苍锋连斩 (连按 A/B)": "Azure Fang Flurry (Mash A/B)",
    "青霄气刃波 (236+B)": "Azure Qi Blade Wave (236+B)",
    "御风三连矢 (空中 236+B)": "Wind Triple Bolts (Air 236+B)",
    "九霄落雷柱 (22+B)": "Sky Thunder Pillar (22+B)",
    "幻影瞬身斩 (236+A)": "Phantom Blink Slash (236+A)",
    "归元聚气阵 (22+A)": "Spirit Renewal Aura (22+A)",
    "★ 苍穹七影气刃阵 (626+A)": "★ Seven-Shadow Sky Barrage (626+A)",
    "100% 原创官方 Demo · 青霄气刃武者": "100% Original Official Demo · Azure Qi Blade Fighter",
    "使用原版默认语音（可在「🎙️ 声音配音」录制或合成）": "Using vanilla default voices (record or synthesize in Voices tab)",
    "✅ 已装载 (32KB PCM Bank)": "✅ Loaded (32 KB PCM Bank)",
    // Animation group headers & split UI fragments
    "移动/基础": "Movement / Base",
    "普通攻击": "Normal Attacks",
    "必杀/超必杀": "Specials / Supers",
    "受击/状态": "Hitstun / States",
    "· 中心": "· Center",
    "帧 · 总占用": "frames · Total",
    "气功弹": "Energy Orb",
    "斩击波": "Slash Wave",
    "斜光矢": "Diag Bolt",
    "天雷柱": "Sky Pillar",
    "光环柱": "Aura Pillar",
    "蓄力爆闪": "Charge Flash",
    "A / B / C (任意攻击或防御键)": "A / B / C (Any Attack or Guard)",
    "#0 普攻气合 / 呐喊": "#0 Normal Shout (Kiai)",
    "#1 受击惨叫 / 击飞": "#1 Hurt / Launch Cry",
    "#2 必杀② 地面波动喊招": "#2 Special 2: Projectile Callout",
    "#3 必杀④ 定点天雷喊招": "#3 Special 4: Sky Pillar Callout",
    "#4 必杀① 连打突进喊招": "#4 Special 1: Rush Callout",
    "#5 必杀⑤ 瞬身夹击喊招": "#5 Special 5: Blink Callout",
    "#6 ★ 终极超必杀喊招": "#6 ★ Ultimate Super Callout",
    "#7 必杀⑥ 归元再生喊招": "#7 Special 6: Heal Callout",
    // Palette tooltips & descriptions
    "VDP 硬件固定透明": "VDP Hardware Fixed Transparent",
    "角色轮廓与血条黑框": "Sprite outline & HP bar border",
    "HUD 头像白边框与文字": "HUD portrait white frame & text",
    "残血红端 / 角色红色主饰": "Low-HP red bar / primary red accent",
    "血条过渡橙 / 角色焰橙": "HP gradient orange / flame accent",
    "满血黄条 / 角色金饰高光": "Full-HP gold bar / gold highlight",
    "头发/披风暗部": "Hair / cape dark shade",
    "能量/高光点缀": "Energy / bright highlight",
    "武斗服深阴影": "Outfit deep shadow",
    "武斗服主色调": "Outfit mid tone",
    "武斗服亮面": "Outfit bright highlight",
    "必杀能量/护具亮色": "Special energy / armor glow",
    "腰带/金属/饰品": "Belt / metal / trim accent",
    "脸部/手臂暗部": "Face / limb skin shadow",
    "皮肤主色": "Skin mid tone",
    "皮肤亮面": "Skin highlight",
    "🔒 透明色 (Transparent)": "🔒 Transparent",
    "🔒 纯黑描边 (Outline)": "🔒 Black Outline",
    "🔒 纯白高光 (White)": "🔒 Pure White",
    "🔒 HUD 红端 (Red)": "🔒 HUD Red",
    "🔒 HUD 橙端 (Orange)": "🔒 HUD Orange",
    "🔒 HUD 金黄 (Gold)": "🔒 HUD Gold",
    // FX style descriptions
    "锯齿电弧、脉冲法阵与锋利雷枪": "Jagged lightning arcs, pulse sigils & thunder spears",
    "炽热火球、升腾炎柱与烈火弯月斩": "Blazing fireballs, rising flame pillars & crescent fire slashes",
    "六角冰晶、尖锐冰锥与寒霜裂柱": "Hexagonal ice crystals, sharp icicles & frost shatter pillars",
    "交叉剑芒、落剑光柱与疾风剑刃": "Crossed sword beams, falling blade pillars & gale slashes",
    "漩涡暗球、幽冥魔柱与暗蚀波纹": "Swirling dark orbs, abyssal pillars & shadow shockwaves",
    "璀璨圣球、十字星芒与圣环天柱": "Radiant holy orbs, cross starlight & sacred ring pillars",
    // Standalone short labels (moved out of PHRASES to avoid substring collisions)
    "阵": "Jin",
    "树": "Itsuki",
    "酎": "Chu",
    "受击": "Hit",
    "超杀": "Super",
  };

  const PATTERNS = [
    // Active tab headers & project list
    [/^🎯 仅针对当前板块：(.+)$/, (_, n) => `🎯 Active Tab Only: ${translatePhrase(n)}`],
    [/^🎯 当前板块：(.+)$/, (_, n) => `🎯 Active Tab: ${translatePhrase(n)}`],
    [/^⚡ (.+) \(原版技能Mod\)$/, (_, n) => `⚡ ${translatePhrase(n)} (Vanilla Skill Mod)`],
    [/^(.+) \((\d+)帧\)$/, (_, n, c) => `${translatePhrase(n)} (${c}f)`],
    [/^🏅 体检 (\d+\/\d+\s*\([^)]+\))$/, (_, s) => `🏅 Audit ${s}`],
    [/^质量评分 (\d+\/\d+\s*\([^)]+\))\s*·\s*受击框覆盖 ([\d.]+%)\s*·\s*推挤偏心 ([\d.]+px)\s*·\s*点击查看完整报告$/,
      (_, s, h, p) => `Quality Score ${s} · Hurtbox Cov ${h} · Pushbox ΔX ${p} · Click for full report`],
    [/^(.+?)\s+\((#\d+)\)$/, (_, a, id) => `${translatePhrase(a)} (${id})`],
    [/^(.+?)\s+\((\d+×\d+)\)$/, (_, n, sz) => `${translatePhrase(n)} (${sz})`],
    [/^[\u4e00-\u9fffA-Za-z0-9\s]+\(([A-Za-z0-9\s/+]+)\)\s+(RGB\([^)]+\))$/, (_, en, rgb) => `${en.trim()} ${rgb}`],
    [/^✨\s*(.+)$/, (_, s) => `✨ ${translatePhrase(s)}`],
    [/^((?:★\s*)?[①②③④⑤⑥⑦](?:\s*\((?:空中|超杀)\))?)\s+(.+)$/, (_, p, n) =>
      `${p.replace("空中", "Air").replace("超杀", "Super")} ${translatePhrase(n)}`],
    [/^(P[1-4]|[1-4]P) 实机色彩$/, (_, p) => `${p} Hardware Colors`],
    [/^ROM 动画脚本 #(\d+)$/, (_, id) => `ROM Anim Script #${id}`],
    [/^关键帧 F(\d+) \(持续 (\d+)f\)$/, (_, i, d) => `Keyframe F${i} (Dur ${d}f)`],
    [/^总 (\d+)f\s*·\s*前摇 ([^·]+)\s*·\s*持续 ([^·]+)\s*·\s*收招 ([^·]+)(?:\s*·\s*伤害 (\d+))?$/,
      (_, t, s, a, r, d) => `Total ${t}f · Startup ${s.trim()} · Active ${a.trim()} · Rec ${r.trim()}${d ? ` · Dmg ${d}` : ""}`],
    [/^攻击框 #(\d+)$/, (_, n) => `Hitbox #${n}`],
    [/^防御感应 #(\d+)$/, (_, n) => `Guard Box #${n}`],
    [/^受击框 #(\d+)$/, (_, n) => `Hurtbox #${n}`],
    [/^坐标 \((\d+),\s*(\d+)\)\s*·\s*当前画笔色 Index (\d+)\s*·\s*脚底基线 Y=78$/,
      (_, x, y, c) => `Pos (${x}, ${y}) · Brush Index ${c} · Floor Baseline Y=78`],
    [/^Slot (\d+)\s*·\s*[\u4e00-\u9fff]+\s*\(([^)]+)\)(?:\s*—\s*(\d+)帧 \/ (\d+)判定槽)?$/,
      (_, sl, en, m, h) => `Slot ${sl} · ${en}${m ? ` — ${m} frames / ${h} hitboxes` : ""}`],
    // Native stage & skill stage telemetry
    [/^▶ \[原版\] (.+?) \(([^)]+)\)\s+\[([^\]]+)\]\s*(SP:\d+)?\s*f=(\d+)$/,
      (_, mv, v, inp, sp, f) => `▶ [Vanilla] ${translatePhrase(mv)} (${translatePhrase(v)}) [${translatePhrase(inp)}] ${sp || ""} f=${f}`.replace(/\s{2,}/g, " ")],
    [/^⚙ 原版 68000 \(([^)]+)\) 多对象特效 · 实机弹道请点「▶ 内存试玩」$/,
      (_, st) => `⚙ Native 68000 (${st}) Multi-Object FX · Click '▶ Playtest' for live trajectories`],
    [/^⚙ 原版 68000 \(([^)]+)\) 实机本体动作与判定预览$/,
      (_, st) => `⚙ Native 68000 (${st}) Live Fighter Motion & Hitbox Preview`],
    [/^原型:\s*(.+?)\s*\|\s*消耗:\s*(\d+ SP)\s*\|\s*伤害:\s*(\d+)\s*\|\s*受击:\s*(.+?)\s*\|\s*动作:\s*(#\d+)\s*\|\s*特效:\s*(.+)$/,
      (_, b, sp, d, h, a, f) => `Type: ${translatePhrase(b)} | Cost: ${sp} | Dmg: ${d} | Hit: ${translatePhrase(h)} | Anim: ${a} | FX: ${translatePhrase(f)}`],
    [/^原版动作 (#\d+) \((\d+)f\)\s*\|\s*耗蓝:\s*([^|]+)\|\s*(.+)$/,
      (_, a, f, sp, rest) => `Vanilla Anim ${a} (${f}f) | Cost: ${sp.trim()} | ${translatePhrase(rest)}`],
    [/^🎬 60fps「(.+)」原版必杀实时演武舞台（直读本机官方 ROM）$/,
      (_, n) => `🎬 60fps "${translatePhrase(n)}" Live Vanilla Moves Stage (Local ROM)`],
    [/^⚔️ 原版「(.+)」\(Slot (\d+)\) 技能与物理改造中心$/,
      (_, n, sl) => `⚔️ Vanilla "${translatePhrase(n)}" (Slot ${sl}) Skill & Physics Center`],
    [/^⚡ 原版「(.+)」必杀技与物理改造工坊$/,
      (_, n) => `⚡ Vanilla "${translatePhrase(n)}" Specials & Physics Studio`],
    [/^直接修改「(.+)」在官方 ROM 中的真实必杀技参数（SP 耗蓝、红血超杀门槛、突进\/升空速度、伤害与判定框）；在 Hybrid 模式下还可切换到右侧标签额外叠加自创新招式。$/,
      (_, n) => `Directly tune "${translatePhrase(n)}" native ROM special parameters (SP cost, Red-HP threshold, dash/rise velocity, damage & hitboxes); switch to the right tab in Hybrid mode to add bonus specials.`],
    [/^📜「(.+)」原版固有必杀技（(\d+) 招 · 直读官方 ROM）$/,
      (_, n, c) => `📜 "${translatePhrase(n)}" Native Specials (${c} moves · Live ROM)`],
    [/^所属招式：(.+)（装饰\/多节躯干帧，按 1994 原版 VDP CRAM 实时内存解码）$/,
      (_, m) => `Move: ${translatePhrase(m)} (Decorative / multi-segment sprite, decoded live with 1994 VDP CRAM)`],
    [/^↺ 恢复原版 \(([^)]+)\)$/, (_, v) => `↺ Reset Vanilla (${v})`],
    [/^投射物伤害 \(原版 (\d+)\)$/, (_, v) => `Projectile Damage (Vanilla ${v})`],
    [/^削血 \/ 防御伤害 \(原版 (\d+)\)$/, (_, v) => `Chip / Guard Damage (Vanilla ${v})`],
    [/^SP耗蓝 \(原(\d+)\)$/, (_, v) => `SP Cost (Def ${v})`],
    [/^突进vx \(原([^)]+)\)$/, (_, v) => `Dash vx (Def ${v})`],
    [/^升空vy \(原([^)]+)\)$/, (_, v) => `Rise vy (Def ${v})`],
    [/^\/ 223 \(原版 (\d+)\)$/, (_, v) => `/ 223 (Vanilla ${v})`],
    [/^(\d+) 条规则$/, (_, n) => `${n} Rules`],
    [/^⚠️ 检测到 (\d+) 处地面必杀技搓招冲突：$/, (_, n) => `⚠️ Detected ${n} ground special command conflict(s):`],
    [/^重叠提示：(.+) 与 (.+) 共用 (\S+)（残血满气优先超杀）$/,
      (_, a, b, m) => `Overlap note: ${translatePhrase(a)} & ${translatePhrase(b)} share ${m} (Super takes priority at Red-HP + full SP)`],
    [/^搓招冲突：(.+) 与 (.+) 均绑定为 (\S+)，请修改其中一项$/,
      (_, a, b, m) => `Input conflict: ${translatePhrase(a)} & ${translatePhrase(b)} both use ${m}; change one`],
    // Voice bank stats
    [/^自定义 (\d+\/\d+) 轨\s*·\s*([\d,]+ \/ [\d,]+ B \([^)]+\))$/, (_, tr, b) => `Custom ${tr} tracks · ${b}`],
    [/^原版 (\d+) 轨还原\s*·\s*([\d,]+ B \([^)]+) · 纯内存\)$/, (_, tr, b) => `Vanilla ${tr} tracks · ${b} · RAM-only)`],
    [/^⚠️ 自定义替换语音总时长超出 32KB 上限，已按 (\d+%) 比例柔和淡出压缩$/, (_, p) => `⚠️ Custom voices exceed 32 KB cap; auto-trimmed with soft fade to ${p}`],
    [/^⚠️ 总时长超出 32KB 上限，已自动按 (\d+%) 比例柔和淡出压缩$/, (_, p) => `⚠️ Total duration exceeds 32 KB cap; auto-trimmed with soft fade to ${p}`],
    [/^✨ 已自定义替换 (\d+\/\d+) 轨\s*·\s*其余 (\d+) 轨保持原版 ROM 实机语音（零原版音频落盘）$/,
      (_, a, b) => `✨ Custom replaced ${a} tracks · remaining ${b} keep live vanilla ROM audio (zero ROM audio saved)`],
    [/^🔒 已从官方 ROM 纯内存还原「(.+)」全部 (\d+) 轨 Z80 实机语音（零素材落盘）· 支持任意单轨上传\/录音替换$/,
      (_, n, c) => `🔒 Restored all ${c} native Z80 voices for "${translatePhrase(n)}" in RAM (zero assets on disk) · Upload or record to override any track`],
    [/^✅ 容量健康 \(([\d.]+%)\)\s*·\s*随 Mod 打包并在内存挂载至 (0x[0-9A-Fa-f]+) 零溢出$/,
      (_, p, a) => `✅ Healthy budget (${p}) · Packaged in Mod & RAM-mounted at ${a} with zero overflow`],
    [/^原版轨 #(\d+)\s*·\s*(.+)$/, (_, i, r) => `Vanilla Track #${i} · ${translatePhrase(r)}`],
    [/^原版轨 #(\d+)$/, (_, i) => `Vanilla Track #${i}`],
    [/^原版语音 #(\d+)$/, (_, i) => `Vanilla Voice #${i}`],
    [/^原版 ROM 触发 \(([^)]+)\)$/, (_, c) => `Vanilla ROM Trigger (${c})`],
    [/^建议 ~([\d.]+s)$/, (_, s) => `Rec ~${s}`],
    // Profile & Build Report
    [/^✅ 已装载 \((\d+\/\d+) 轨\s*·\s*([^)]+)\)$/, (_, t, b) => `✅ Loaded (${t} tracks · ${b})`],
    [/^✅ 已认证官方 ROM:\s*(.+)$/, (_, r) => `✅ Verified Official ROM: ${translatePhrase(r)}`],
    [/^⚔️ 原版角色技能 Mod \(Slot (\d+)\s*·\s*([^)]*)\)$/, (_, s, n) => `⚔️ Vanilla Skill Mod (Slot ${s}${n ? ` · ${translatePhrase(n)}` : ""})`],
    [/^🛡️ Skill-Forge 68000 硬件静态体检：(?:(\d+) 项致命阻断 \+ )?(\d+) 项警告$/,
      (_, e, w) => `🛡️ Skill-Forge 68000 Static Linter: ${e ? `${e} Blocking Error(s) + ` : ""}${w} Warning(s)`],
    // Toasts
    [/^已载入工程：(.+)$/, (_, n) => `Loaded project: ${translatePhrase(n)}`],
    [/^初始化失败:\s*(.+)$/, (_, m) => `Initialization failed: ${translatePhrase(m)}`],
    [/^✅ (\S+) 已更新 \(([^)]+)\)$/, (_, f, s) => `✅ Updated ${f} (${s})`],
    [/^✅ 已归一化 (\d+\/\d+) 帧 \(基准身高 (\d+px)\)！建议再点一次「✨ 贴合全 181 槽」同步判定框。$/,
      (_, c, h) => `✅ Normalized ${c} frames (ref height ${h})! Click '✨ Fit All 181' to sync hitboxes.`],
    [/^✨ 判定框 #(\d+) 已贴合至精灵像素！$/, (_, id) => `✨ Auto-fitted hitbox #${id} to sprite pixels!`],
    [/^✨ 已自动贴合 (\d+) 个判定框槽位(?: · 体检 (\d+\/\d+ \([^)]+\)))?！$/,
      (_, c, q) => `✨ Auto-fitted ${c} hitbox slots${q ? ` · Audit ${q}` : ""}!`],
    [/^精灵帧 (\S+) 已保存 \((\d+) tiles\)$/, (_, f, t) => `Saved sprite ${f} (${t} tiles)`],
    [/^✨ 已保存自定义特效「(\S+)」（将随 Mod 打包）！$/, (_, k) => `✨ Saved custom FX "${k}" (bundled with Mod)!`],
    [/^✨ 已切换全局特效风格为：(.+)$/, (_, s) => `✨ Switched global FX style to: ${translatePhrase(s)}`],
    [/^切换特效风格失败:\s*(.+)$/, (_, m) => `Failed to switch FX style: ${translatePhrase(m)}`],
    [/^已恢复 (.+) 原版威力$/, (_, l) => `Restored vanilla power for ${translatePhrase(l)}`],
    [/^已定位到原版招式「(.+)」动作 (#\d+)$/, (_, n, a) => `Jumped to vanilla move "${translatePhrase(n)}" Anim ${a}`],
    [/^已将「(.+)」还原为原版官方数值$/, (_, n) => `Reset "${translatePhrase(n)}" to vanilla defaults`],
    [/^已将「(.+)」近身攻击伤害调整为原版 ([\d.]+x)！$/, (_, n, f) => `Scaled "${translatePhrase(n)}" melee damage to ${f} vanilla!`],
    [/^已将「(.+)」全部投射物伤害调整为原版 ([\d.]+x)$/, (_, n, f) => `Scaled all projectiles for "${translatePhrase(n)}" to ${f} vanilla`],
    [/^🧩 已跳转到接管「(.+)」的脚本槽：(.+)$/, (_, m, s) => `🧩 Jumped to script slot overriding "${translatePhrase(m)}": ${translatePhrase(s)}`],
    [/^🧩 已为「(.+)」绑定 Skill-Forge 接管槽（搓招 ([^）]+)），可在下方套用预设或通过 Agent 编写任意 68000 机制！$/,
      (_, m, c) => `🧩 Bound Skill-Forge override slot for "${translatePhrase(m)}" (${c}) — apply a preset below or author custom 68000 logic!`],
    [/^🧩 已挂载 Skill-Forge 预设「(.+)」！$/, (_, n) => `🧩 Mounted Skill-Forge preset "${translatePhrase(n)}"!`],
    [/^槽位 #(\d+) 暂无可播放音频$/, (_, s) => `Track #${s} has no audio yet`],
    [/^开始以 MD 8kHz 4-bit DPCM 实机音质连续试听 (\d+) 轨\.\.\.$/, (_, n) => `Previewing ${n} tracks in authentic MD 8 kHz 4-bit DPCM...`],
    [/^正在把你的录音编码为 MD Z80 4-bit DPCM \(槽位 #(\d+)\)\.\.\.$/, (_, s) => `Encoding recording to MD Z80 4-bit DPCM (Track #${s})...`],
    [/^🎙️ 槽位 #(\d+) 录音已写入 Z80 语音库！正在试听 MD 实机音质\.\.\.$/, (_, s) => `🎙️ Track #${s} recording saved to Z80 bank! Playing MD DPCM preview...`],
    [/^🔴 正在录制槽位 #(\d+)（最多 6 秒，喊完点击「⏹ 停止」）$/, (_, s) => `🔴 Recording Track #${s} (max 6s — click '⏹ Stop Rec' when done)`],
    [/^↺ 槽位 #(\d+) 已恢复为原版 ROM 实机语音$/, (_, s) => `↺ Restored Track #${s} to vanilla ROM voice`],
    [/^已清空语音槽位 #(\d+)$/, (_, s) => `Cleared voice track #${s}`],
    [/^✅ Mod 校验通过！内存补丁 ([\d.]+ KB) \((\d+ms)\)$/, (_, kb, ms) => `✅ Mod compliance passed! RAM patch ${kb} (${ms})`],
    [/^正在导出纯原创 Mod 包：(\S+)（0 字节原版 ROM）$/, (_, f) => `Exporting zero-ROM-asset Mod package: ${f}`],
    [/^🚀 已安装并启用到主启动器 (char_mods\/\S+) \(([^)]+)\)！$/, (_, p, s) => `🚀 Installed & enabled in Launcher: ${p} (${s})!`],
    [/^🎬 正在纯内存录制双 Mod \(([^)]+)\) 60fps 高清 MP4\.\.\.$/, (_, pair) => `🎬 Recording Dual-Mod (${pair}) 60fps HD MP4 in pure RAM...`],
    [/^✅ 录屏完成 \(([\d.]+s) · ([\d.]+MB) · 用时 ([\d.]+s)\)，正在下载 MP4！$/, (_, d, m, e) => `✅ Recording complete (${d} · ${m} · took ${e}), downloading MP4!`],
    [/^正在准备双 Mod \(([^)]+)\) 纯内存热加载\.\.\.$/, (_, pair) => `Preparing Dual-Mod (${pair}) pure-RAM hot-load...`],
    [/^已启动 (.+) \(PID (\d+)\)$/, (_, l, p) => `Launched ${translatePhrase(l)} (PID ${p})`],
    [/^🏅 五维质量体检完成：(\d+\/\d+) \(([^)]+) 级\)$/, (_, s, g) => `🏅 5-Dimension Audit Complete: ${s} (Grade ${g})`],
    [/^✅ 纯内存冒烟通过！官方 ROM=(\S+)，Hitbox=(\S+)，伤害=(\d+)(?:，Z80 语音实播=(\d+)帧)?$/,
      (_, c, h, d, z) => `✅ RAM Smoke Test Passed! ROM=${c}, Hitbox=${h}, Dmg=${d}${z ? `, Z80 Voice=${z}f` : ""}`],
    [/^📋 已复制「(.+)」Agent 提示词！直接粘贴给你的 AI Agent 即可开干$/,
      (_, l) => `📋 Copied "${translatePhrase(l)}" Agent prompt! Paste directly into your AI Agent.`],
    [/^成功导入社区角色包：(.+)$/, (_, id) => `Imported community character mod: ${id}`],
    [/^⚔️ 已从本机 ROM 实时还原原版角色工程：(\S+)（零原版素材落盘）$/, (_, id) => `⚔️ Reconstructed vanilla fighter project from local ROM: ${id} (zero ROM assets on disk)`],
    [/^已创建新角色工程：(.+)$/, (_, id) => `Created new fighter project: ${id}`],
    [/^已切换原版技能挂载模式为：(\S+)$/, (_, m) => `Switched vanilla skill mount mode to: ${m}`],
    [/^✅ (\S+) 已匹配待机身高 \(~(\d+px)\) 并居中贴地$/, (_, f, h) => `✅ Matched ${f} to idle height (~${h}) & centered on floor`],
    [/^正在等比缩放全角色帧至 (\d+px) 并重算 181 个判定框\.\.\.$/, (_, h) => `Scaling all fighter frames to ${h} & recomputing 181 hitboxes...`],
    [/^✅ 已将全角色等比缩放 ×([\d.]+)（(\d+)→(\d+px) · (\d+) 帧 \+ 181 框重算）！$/,
      (_, sc, o, n, c) => `✅ Scaled whole fighter ×${sc} (${o}→${n} · ${c} frames + 181 hitboxes)!`],
    [/^已导入 (\S+) \((\d+) tiles\)$/, (_, f, t) => `Imported ${f} (${t} tiles)`],
    [/^已切换特效「(\S+)」风格$/, (_, k) => `Switched FX style for "${k}"`],
    [/^已设置特效「(\S+)」硬件镜像模式：(\S+)$/, (_, k, v) => `Set hardware mirror mode for "${k}": ${v}`],
    [/^已重置「(\S+)」为风格自动生成$/, (_, k) => `Reset "${k}" to procedural style`],
    [/^✨ 已导入 PNG 替换特效「(\S+)」！$/, (_, k) => `✨ Imported PNG replacement for FX "${k}"!`],
    [/^✅ 已生成 (\d+) 轨原创配音 \(([^)]+)\)！$/, (_, n, b) => `✅ Synthesized ${n} original voice tracks (${b})!`],
    [/^正在导入并转码槽位 #(\d+) 到 MD 8kHz 4-bit DPCM\.\.\.$/, (_, s) => `Importing & transcoding Track #${s} to MD 8 kHz 4-bit DPCM...`],
    [/^✅ 槽位 #(\d+) 语音已写入 Z80 银行！正在试听 MD 实机音质\.\.\.$/, (_, s) => `✅ Track #${s} saved to Z80 bank! Playing MD DPCM preview...`],
    // Action catalog names "中文 (English)" -> "English"
    [/^#(\d+) 原版必杀动作 (0x[0-9A-Fa-f]+) \((\d+)帧\)$/, (_, a, h, c) => `#${a} Vanilla Special ${h} (${c}f)`],
    [/^#(\d+) 动作 (0x[0-9A-Fa-f]+) \((\d+)帧\)$/, (_, a, h, c) => `#${a} Action ${h} (${c}f)`],
    [/^#(\d+) 必杀·连打突进轻(.*)$/, (_, a, r) => `#${a} Special: Rapid Rush Light${r}`],
    [/^#(\d+) 必杀·连打突进快(.*)$/, (_, a, r) => `#${a} Special: Rapid Rush Fast${r}`],
    [/^#(\d+) 必杀·派生重击(.*)$/, (_, a, r) => `#${a} Special: Combo Heavy${r}`],
    [/^#(\d+) 必杀·蓄力发波(.*)$/, (_, a, r) => `#${a} Special: Charge Shot${r}`],
    [/^#(\d+) 必杀·瞬身起手(.*)$/, (_, a, r) => `#${a} Special: Blink Start${r}`],
    [/^#(\d+) 必杀·举手召雷(.*)$/, (_, a, r) => `#${a} Special: Sky Summon${r}`],
    [/^#(\d+) 必杀·融合聚气(.*)$/, (_, a, r) => `#${a} Special: Fusion Charge${r}`],
    [/^#(\d+) 超必杀·展开施法(.*)$/, (_, a, r) => `#${a} Super: Ultimate Cast${r}`],
    [/^#(\d+) 空中·斜下齐射(.*)$/, (_, a, r) => `#${a} Air: Diagonal Volley${r}`],
    [/^#(\d+) 普攻·站立轻拳 5B(.*)$/, (_, a, r) => `#${a} Normal: Standing Light 5B${r}`],
    [/^#(\d+) 普攻·站立重击 5A(.*)$/, (_, a, r) => `#${a} Normal: Standing Heavy 5A${r}`],
    [/^#(\d+) 普攻·前重踢(?:\/突进)? →A(.*)$/, (_, a, r) => `#${a} Normal: Forward Heavy →A${r}`],
    [/^#(\d+) 普攻·下重扫腿 2A(.*)$/, (_, a, r) => `#${a} Normal: Low Sweep 2A${r}`],
    [/^#(\d+) 空中·飞踢 jA(.*)$/, (_, a, r) => `#${a} Air: Flying Kick jA${r}`],
    [/^#(\d+) 空中·重击 jA(.*)$/, (_, a, r) => `#${a} Air: Heavy jA${r}`],
    [/^[\u4e00-\u9fff·/\s]+\(([A-Za-z0-9\s\-+/.→←↑↓↘↙↗↖]+)\)$/, (_, en) => en.trim()],
  ];

  // Comprehensive phrase map (sorted longest-first) covering multiline build reports,
  // quality audit reports, vanilla move names, inputs, variants, and backend errors
  const PHRASES = [
    // Build & Quality Audit Report multiline fragments
    ["🏅 五维质量体检:", "🏅 5-Dimension Quality Audit:"],
    ["✅ 达标可交付", "✅ Ready to Ship"],
    ["⛔ 未达交付红线", "⛔ Below Release Bar"],
    ["• VDP 硬件预算 :", "• VDP Tile Budget  :"],
    ["• 居中与脚底线 :", "• Center & Floor   :"],
    ["• 帧间体型一致 :", "• Scale Consistency:"],
    ["• 判定框贴合度 :", "• Hitbox Fit       :"],
    ["• 技能与配音   :", "• Skills & Voices  :"],
    ["⛔ 阻断项 (必须修复):", "⛔ Blocking Issues (Must Fix):"],
    ["⚠️ 建议优化:", "⚠️ Recommendations:"],
    ["✅ Mod 合规校验通过", "✅ Mod Compliance Check Passed"],
    ["运行模式   :", "Run Mode    :"],
    ["原版招式改 :", "Native Edits:"],
    ["基准官方ROM:", "Base ROM    :"],
    ["内存补丁包 :", "RAM Patch   :"],
    ["精灵瓦片库 :", "Sprite Bank :"],
    ["Meta 表    :", "Meta Table  :"],
    ["动画脚本表 :", "Anim Table  :"],
    ["碰撞判定表 :", "Hitbox Table:"],
    ["68000 引擎 :", "68000 Engine:"],
    ["搓招引擎   :", "Cmd Engine  :"],
    ["FX 特效库  :", "FX Bank     :"],
    ["Z80 语音库 :", "Z80 Voices  :"],
    ["✅ 0 警告 · 0 裁剪 · 100% 硬件合规 · 硬盘 0 字节改版 ROM！", "✅ 0 Warnings · 0 Pruned · 100% Hardware Compliant · 0 Bytes ROM Written!"],
    ["直读本机官方 ROM 原版精灵 (0 字节导出)", "Direct Local Official ROM Sprites (0 bytes exported)"],
    ["纯内存软补丁（原版 ROM 只读，不落盘任何改版 .md 文件）", "Pure-RAM Soft Patch (official ROM read-only; no patched .md written)"],
    ["原版角色原生语音", "Vanilla Fighter Native Voices"],
    ["内存挂载 @", "RAM Mounted @"],
    ["个差分块, 运行时校验和", "diff chunks, runtime checksum"],
    ["单帧峰值", "peak/frame"],
    ["原版招式热改:", "Native Move Patches:"],
    ["红血门槛=", "Red-HP="],
    ["速度=", "Vel="],
    ["投射物伤害=", "ProjDmg="],
    ["模式=", "Mode="],
    ["活跃新招=", "ActiveCustom="],
    ["（0 字节原版图片/ROM）", "(0 bytes vanilla art/ROM)"],
    ["🧪 纯内存实机冒烟通过 (零 ROM 落盘):", "🧪 Pure-RAM Smoke Test Passed (Zero ROM Written):"],
    ["⚠️ 警告:", "⚠️ Warnings:"],
    ["偏移帧 ", "Off-Center "],
    ["偏离地面 ", "Ungrounded "],
    ["待机身高 ", "Idle H "],
    ["体型异常帧 ", "Scale Outliers "],
    ["平均受击框覆盖 ", "Avg Hurtbox Cov "],
    ["最低 ", "Min "],
    ["推挤平均偏心 ", "Avg Push ΔX "],
    ["峰值 ", "Peak "],
    ["总 ", "Total "],
    [" 级)", ")"],
    ["级)", ")"],
    // Profile panel lines
    ["• 工程模式：", "• Project Mode: "],
    ["• 技能挂载：", "• Skill Mode: "],
    ["· 原版动作 ", "· Vanilla Anims "],
    [" 套 · 判定槽 ", " · Hitbox Slots "],
    [" 个", ""],
    ["• 合规状态：", "• Compliance: "],
    ["✅ 零原版素材落盘", "✅ Zero ROM Assets on Disk"],
    ["（原版帧图/头像/配音全部运行时直读玩家本地官方 ROM）", " (vanilla sprites/portraits/voices read live from local ROM)"],
    ["• 专属 Z80 语音库：", "• Z80 Voice Bank: "],
    ["• 工程目录 ID：", "• Project Folder: "],
    ["• 唯一精灵帧数：", "• Unique Sprites: "],
    [" 帧 · 总占用 ", " frames · Total "],
    ["• 单帧最高瓦片：", "• Max Tiles/Frame: "],
    ["· 超标帧：", "· Over-Budget: "],
    ["· 贴边帧：", "· Edge-Clipped: "],
    ["占用瓦片:", "Tiles Used:"],
    ["人物尺寸:", "Sprite Size:"],
    ["· 中心 ", "· Center "],
    ["脚底位置:", "Foot Pos:"],
    ["(标准地面线 78)", "(Floor Baseline 78)"],
    ["边缘裁切风险:", "Edge Clip Risk:"],
    // Official ROM labels
    ["日版官方原版《幽游白书：魔强统一战》", "Official Japanese ROM (Yu Yu Hakusho: Makyou Toitsusen)"],
    ["巴西官方版《Yu Yu Hakusho: Sunset Fighters》", "Official Brazilian ROM (Yu Yu Hakusho: Sunset Fighters)"],
    ["认证简体中文版（官方原版内核校验通过）", "Verified Simplified Chinese Edition (Official Core Check Passed)"],
    // Playtest launch labels
    ["原生内存练功房 (1994 原版像素 · F10 实时判定框 · F1 切画质)", "Native RAM Training Room (1994 Pixels · F10 Hitboxes · F1 Video)"],
    ["原生内存练功房 (1994 原版像素 · F10 实时判定框 · F5 速重开)", "Native RAM Training Room (1994 Pixels · F10 Hitboxes · F5 Restart)"],
    ["L3 高清 HD-2D 内存试玩 (yyh_hd · F5 速重开)", "L3 HD-2D RAM Playtest (yyh_hd · F5 Restart)"],
    ["官方主启动器 (--char-mod AI 实战模式)", "Main Launcher (--char-mod AI Battle Mode)"],
    // Native Move Card snippets
    ["CRAM Line 1 · 红金焰", "CRAM Line 1 · Crimson-Gold"],
    ["CRAM Line 2 · 蓝青灵/黑炎", "CRAM Line 2 · Cyan Spirit / Black Flame"],
    ["CRAM Line 3 · 翠绿暗影", "CRAM Line 3 · Emerald / Shadow"],
    ["原版 ROM DPCM", "Vanilla ROM DPCM"],
    ["未上传", "Empty"],
    ["近身伤害:", "Melee Dmg:"],
    ["投射物伤害:", "Projectile Dmg:"],
    ["速度:", "Vel:"],
    ["红血门槛:", "Red-HP:"],
    ["近身 ", "Melee "],
    ["段 · 总伤 ", " hits · Total "],
    ["💥 投射物伤害：", "💥 Projectile Dmg: "],
    ["档)", " tiers)"],
    ["· 动作 ", "· Anim "],
    ["[阻断 · ", "[ERROR · "],
    ["[提示 · ", "[WARN · "],
    // 11 Vanilla Fighters' 59 Native Special Move Names
    ["邪王炎杀黑龙波 (红血超杀)", "Dragon of the Darkness Flame (Red-HP Super)"],
    ["灵光波动乱舞 (红血超杀)", "Spirit Wave Rush (Red-HP Super)"],
    ["妖狐变身 · 狂乱连舞 (红血超杀)", "Yoko Kurama Wild Dance (Red-HP Super)"],
    ["妖狐乱舞 (红血超杀)", "Yoko Kurama Dance (Red-HP Super)"],
    ["次元刀 · 大斩 (红血超杀)", "Dimension Sword Mega Slash (Red-HP Super)"],
    ["次元刀·大斩 (红血超杀)", "Dimension Sword Mega Slash (Red-HP Super)"],
    ["修之拳 (红血乱舞超杀)", "Shuu no Ken Flurry (Red-HP Super)"],
    ["修之拳 (红血超杀)", "Shuu no Ken (Red-HP Super)"],
    ["圣光气弹 (可控弧线红血超杀)", "Sacred Energy Orb (Guided Red-HP Super)"],
    ["圣光气弹 (红血超杀)", "Sacred Energy Orb (Red-HP Super)"],
    ["暴风龙卷超杀 (红血)", "Tornado Super (Red-HP)"],
    ["暴风龙卷 (红血超杀)", "Tornado Super (Red-HP)"],
    ["里男空间 · 全屏时停 (红血超杀)", "Uraotoko Space · Time Stop (Red-HP Super)"],
    ["里男空间·时停 (红血超杀)", "Uraotoko Space · Time Stop (Red-HP Super)"],
    ["旋风电锯刀轮 (红血超杀)", "Cyclone Chainsaw Wheel (Red-HP Super)"],
    ["醉步升空连环踢 (红血超杀)", "Drunken Rising Kick Barrage (Red-HP Super)"],
    ["醉步升空连踢 (红血超杀)", "Drunken Rising Kicks (Red-HP Super)"],
    ["100% 霸气爆发 (红血超杀)", "100% Power Overdrive (Red-HP Super)"],
    ["裂蹴红球波 (可踢浮空球)", "Resshu Red Sphere (Kickable Orb)"],
    ["裂蹴红球波 (可踢)", "Resshu Red Sphere (Kickable)"],
    ["空中裂蹴红球波", "Air Resshu Red Sphere"],
    ["灵丸 (8级蓄力波)", "Rei-Gun (8-Lv Charge)"],
    ["灵丸 (8级蓄力)", "Rei-Gun (8-Lv Charge)"],
    ["妖气炼成弹 (8级蓄力)", "Demon Energy Orb (8-Lv Charge)"],
    ["灵光弹 (多发扇形散射)", "Spirit Wave (Multi-Pellet Fan)"],
    ["灵光弹 (3/6发散射)", "Spirit Wave (3/6-Pellet Fan)"],
    ["灵光霰弹 (Shotgun)", "Spirit Shotgun"],
    ["灵光霰弹 (连打)", "Spirit Shotgun (Mash)"],
    ["灵光上勾拳", "Spirit Uppercut"],
    ["空中灵光上勾拳", "Air Spirit Uppercut"],
    ["灵光连打拳", "Spirit Rapid Punches"],
    ["空中灵光连打拳", "Air Spirit Rapid Punches"],
    ["百裂拳连打", "Hundred-Fist Rush"],
    ["空中灵丸", "Air Rei-Gun"],
    ["蔷薇投掷", "Rose Whip Throw"],
    ["风华圆舞阵", "Rose Petal Whirlwind"],
    ["魔界植物召唤", "Demon Plant Summon"],
    ["蔷薇旋风 (6花瓣螺旋)", "Rose Cyclone (6-Petal Spiral)"],
    ["蔷薇旋风 (6花瓣)", "Rose Cyclone (6 Petals)"],
    ["灵剑连斩 (三形态)", "Spirit Sword Slash (3 Forms)"],
    ["灵剑连斩", "Spirit Sword Slash"],
    ["灵剑突刺冲锋", "Spirit Sword Lunge"],
    ["灵剑突刺", "Spirit Sword Lunge"],
    ["次元刀 · 地裂斩 (近/中/远)", "Dimension Sword Ground Slash (S/M/L)"],
    ["次元刀·地裂斩", "Dimension Sword Ground Slash"],
    ["灵力手里剑 (三向齐射)", "Spirit Shuriken (3-Way)"],
    ["灵力手里剑 (3向)", "Spirit Shuriken (3-Way)"],
    ["空中灵剑回旋斩", "Air Spirit Sword Spin"],
    ["残像疾步 (四连前)", "Afterimage Dash (→×4)"],
    ["残像疾步", "Afterimage Dash"],
    ["邪王炎杀剑", "Sword of the Darkness Flame"],
    ["炼狱焦", "Purgatory Scorch"],
    ["居合挑空跃击", "Iai Rising Leap Slash"],
    ["空中邪王斩击", "Air Darkness Flame Slash"],
    ["裂蹴拳连踢", "Resshu Kick Flurry"],
    ["气钢当身反击架势", "Sacred Armor Counter Stance"],
    ["气钢当身反击", "Sacred Armor Counter"],
    ["双重修罗旋风拳", "Double Shura Whirlwind Fist"],
    ["修罗旋风拳", "Shura Whirlwind Fist"],
    ["驭风升空 / 空中急降", "Wind Ascent / Air Dive"],
    ["驭风升空 / 急降", "Wind Ascent / Dive"],
    ["弧线影滑踢", "Shadow Arc Slide Kick"],
    ["暗抚 · 远程遥控影之手", "Shadow Hand (Remote Control)"],
    ["暗抚·遥控影之手", "Shadow Hand (Remote)"],
    ["亚空间瞬移 (左/中/右)", "Subspace Teleport (L/C/R)"],
    ["亚空间瞬移", "Subspace Teleport"],
    ["空中影爪急袭", "Air Shadow Claw Dive"],
    ["放射骨刃护体", "Radial Bone Blades"],
    ["触手变形突刺 (近/中/远)", "Morph Tentacle Pierce (S/M/L)"],
    ["触手变形突刺", "Morph Tentacle Pierce"],
    ["浮空变形剑突袭 (可上下操控)", "Floating Morph Blade (Steerable)"],
    ["浮空变形剑突袭", "Floating Morph Blade"],
    ["诱饵分身瞬移 (绕背)", "Decoy Clone Teleport (Behind)"],
    ["诱饵分身瞬移", "Decoy Clone Teleport"],
    ["空中醉拳连打", "Air Drunken Flurry"],
    ["醉拳连打", "Drunken Fist Flurry"],
    ["醉步铁山靠", "Drunken Shoulder Ram"],
    ["醉步切线闪避", "Drunken Lane-Shift Evade"],
    ["空中醉步弹跳飞踢", "Air Drunken Bounce Kick"],
    ["爆冲铁山靠 / 冲刺重拳", "Burst Shoulder Tackle / Dash Blow"],
    ["爆冲铁山靠", "Burst Shoulder Tackle"],
    ["弹指气功弹", "Finger Flick Air Bullet"],
    ["喝声气浪 / 筋肉爆发", "Battle Cry Shockwave / Muscle Burst"],
    ["喝声气浪", "Battle Cry Shockwave"],
    ["空中陨石急降重压", "Air Meteor Drop Press"],
    ["空中陨石急降", "Air Meteor Drop"],
    // Native Variant Labels & Inputs
    ["中 (B·112px)", "Mid (B · 112px)"],
    ["近 (C·48px)", "Close (C · 48px)"],
    ["远 (A·176px)", "Far (A · 176px)"],
    ["轻 (B·3发)", "Light (B · 3 shots)"],
    ["重 (A·6发)", "Heavy (A · 6 shots)"],
    ["轻 (B)", "Light (B)"],
    ["重 (A)", "Heavy (A)"],
    ["近 (C)", "Close (C)"],
    ["中 (B)", "Mid (B)"],
    ["远 (A)", "Far (A)"],
    ["左 (C)", "Left (C)"],
    ["右 (A)", "Right (A)"],
    ["形态1", "Form 1"],
    ["形态2", "Form 2"],
    ["形态3", "Form 3"],
    ["A 键", "Btn A"],
    ["B 键", "Btn B"],
    ["C 键", "Btn C"],
    ["超杀 (A)", "Super (A)"],
    ["时停超杀", "Time-Stop Super"],
    ["黑龙波", "Black Dragon"],
    ["蓄力发射", "Charge Shot"],
    ["升空", "Ascend"],
    ["急降", "Dive"],
    ["发动", "Activate"],
    ["齐射", "Volley"],
    ["(可连按推进)", "(Mash to advance)"],
    ["(可连按)", "(Mashable)"],
    ["(可连打延长)", "(Mash to extend)"],
    ["(空中按A/B派生)", "(Air A/B follow-up)"],
    ["(十字键操控+A咬击)", "(D-Pad steer + A bite)"],
    ["(可蓄力)", "(Chargeable)"],
    ["(地/空)", "(Ground/Air)"],
    ["(红血)", "(Red-HP)"],
    ["(残血)", "(Red-HP)"],
    ["方向+A+B", "Dir+A+B"],
    ["连按 B×3 / A×3", "Mash B×3 / A×3"],
    ["连按 ", "Mash "],
    ["空中 ", "Air "],
    ["空中", "Air"],
    // Tab & Prompt Names
    ["角色工坊快速启动", "Character Studio Quick-Start"],
    ["原创角色全流程", "Full Original Fighter"],
    ["原版角色技能魔改", "Vanilla Skill Mod"],
    ["Skill-Forge 68000 机制", "Skill-Forge 68000 Mechanics"],
    ["当前板块精调", "Active Tab Tuning"],
    ["当前板块「", "Active Tab \""],
    ["动画与判定", "Animations & Hitboxes"],
    ["精灵与瓦片", "Sprites & Tiles"],
    ["4P 调色板", "4P Palettes"],
    ["技能与特效", "Skills & FX"],
    ["声音配音", "Voices"],
    ["档案与 HUD", "Profile & HUD"],
    ["导出与试玩", "Export & Playtest"],
    // Error prefixes & common tokens
    ["伤害调整失败: ", "Failed to scale damage: "],
    ["挂载预设失败: ", "Failed to mount preset: "],
    ["录音编码失败: ", "Failed to encode recording: "],
    ["无法打开麦克风（请允许浏览器录音权限）: ", "Cannot access microphone (grant browser permission): "],
    ["更新语音参数失败: ", "Failed to update voice settings: "],
    ["Mod 校验失败: ", "Mod check failed: "],
    ["安装到主启动器失败: ", "Failed to install to Launcher: "],
    ["录屏失败: ", "Recording failed: "],
    ["启动试玩失败: ", "Failed to launch playtest: "],
    ["冒烟失败: ", "Smoke test failed: "],
    ["导入失败: ", "Import failed: "],
    ["创建失败: ", "Creation failed: "],
    ["还原失败: ", "Reset failed: "],
    ["自动贴合失败: ", "Auto-fit failed: "],
    ["全量自动贴合失败: ", "Batch auto-fit failed: "],
    ["全角色缩放失败: ", "Whole-fighter scale failed: "],
    ["批量归一化失败: ", "Batch normalize failed: "],
    ["导入特效图失败: ", "Failed to import FX image: "],
    ["合成失败: ", "Synthesis failed: "],
    ["导入语音失败: ", "Failed to import voice: "],
    ["调整失败", "Adjustment failed"],
    ["还原失败", "Reset failed"],
    ["·脚本魔改", " · Script Mod"],
    ["新增·升龙破空斩", "Bonus: Rising Sky Slash"],
    ["新增·三向灵能散射", "Bonus: 3-Way Spirit Spread"],
    ["新增·空中斜向弹幕", "Bonus: Air Diagonal Volley"],
    ["新增·定点落柱天雷", "Bonus: Targeted Sky Pillar"],
    ["新增·瞬身绕背夹击", "Bonus: Blink Clone Ambush"],
    ["新增·周身气浪爆破", "Bonus: Radial Nova Burst"],
    ["★ 新增·浮空齐射超杀", "★ Bonus: Air Barrage Super"],
    // Vanilla fighter names
    ["浦饭幽助", "Yusuke"],
    ["户愚吕兄", "Elder Toguro"],
    ["户愚吕弟", "Younger Toguro"],
    ["桑原和真", "Kuwabara"],
    ["仙水忍", "Sensui"],
    ["幻海", "Genkai"],
    ["藏马", "Kurama"],
    ["桑原", "Kuwabara"],
    ["飞影", "Hiei"],
    ["仙水", "Sensui"],
    ["苍锋", "Azure Fang"],
    // Action catalog inputs
    ["↓ 保持", "Hold ↓"],
    ["↓ 反向", "↓ Reverse"],
    ["反向", "Reverse"],
    ["↑ 起步", "↑ Start"],
    ["着地", "Land"],
    ["按住蓄气", "Hold Charge"],
    ["开局", "Start"],
    ["A+B+C / 胜利", "A+B+C / Win"],
    ["近身连击 A", "Close Combo A"],
    ["斜跳 A", "Diag Jump A"],
    ["近身 →+A", "Close →+A"],
    ["连段派生", "Combo Follow-up"],
    ["防住", "Blocked"],
    ["蹲防", "Crouch Block"],
    ["浮空", "Launched"],
    ["吹飞", "Blowback"],
    ["倒地", "Knockdown"],
    ["起身", "Wakeup"],
    ["连受击", "Combo Hit"],
    ["打晕", "Dizzy"],
    // Skill-Forge preset descriptions & backend messages
    ["社区呼声最高的幻海招牌机制！摆出灵光镜反冲架势，将进入前方 60px 内的敌方灵丸/灵光弹/手里剑/红球波原地反转归属并以 1.5x 速度反弹回去，同时返还 20 SP 并爆出反冲闪光！",
     "Genkai's signature reflection stance! Reverses ownership & trajectory of incoming enemy projectiles within 60px at 1.5× speed, restoring +20 SP with a counter flash."],
    ["分帧连续发射 2 发原版 CRAM Line 2 蓝青色强力灵丸（第 1 发 Lv4 牵制 + 第 2 发 Lv6 追击）！",
     "Staggered 2-shot vanilla CRAM Line 2 cyan Spirit Gun barrage (Lv4 poke + Lv6 follow-up)!"],
    ["超越原版 6 发上限！分 3 波齐射共 9 发原版蓝青灵光弹珠，广角扇形封锁全屏幕。",
     "Breaks the vanilla 6-pellet cap! Fires 9 vanilla cyan Spirit Wave pellets across 3 staggered wide-angle volleys."],
    ["仙水式当身反击架势：受击瞬间抵消伤害、冻结攻击者 28 帧、瞬移至其背后并释放近身爆裂反击！",
     "Sensui-style counter stance: negates incoming hit, freezes attacker 28f, teleports behind, and unleashes a burst counter!"],
    ["树式全屏时停 + 追踪弹幕超杀：瞬间冻结所有敌方 90 帧并放出两枚 Y 轴追踪灵弹与残影分身！",
     "Itsuki-style full-screen time stop (90f enemy freeze) followed by dual Y-homing orbs and clone decoy!"],
    ["仙水裂蹴红球波硬核魔改！单次出脚踢出 3 颗独立分离的原版 CRAM Line 1 红球波（高速中路 + 抛物线上弧 + 低空扫荡），互不重叠、3 槽独立 VRAM、最高可连击 3 段！",
     "Overhauled Resshu Red Sphere Kick! Launches 3 separate vanilla CRAM Line 1 red spheres (fast mid, high arc, low sweep) across 3 independent VRAM slots for up to 3 hits!"],
    ["浦饭幽助暗黑武术会觉醒版灵丸！轻按 ↓↘→+A/B 瞬发 3 发蓝青灵丸连射；长按可将灵力从满耗至空、突破原版 Lv8 上限蓄出 128×128 巨型灵丸，命中格挡持续推进掉血不瞬爆，与户愚吕弟 100% 终极必杀对撞时触发硬抗掉血至空血 KO 经典名场面！",
     "Dark Tournament Awakened Spirit Gun! Tap ↓↘→+A/B for a rapid 3-shot cyan barrage; hold to drain full SP past vanilla Lv8 into a giant 128×128 guard-grinding mega beam that clashes head-to-head with Toguro's 100% Super!"],
    ["飞影吸收黑龙波进入第二形态后，无视灵能再放一次终极黑龙波！一口气解放九条全龙躯黑龙在全场随机盘旋游走，随后全部锁定敌方扑杀轰炸！",
     "After absorbing the Black Dragon, unleash a zero-SP second-form ultimate! Summons nine full-body Darkness Dragons that prowl the arena before locking on and dive-bombing the opponent!"],
    ["原版角色技能 Mod 直读官方 ROM 精灵，不支持全帧缩放", "Vanilla Skill Mods read sprites live from official ROM; whole-roster scaling is disabled"],
    // Quality audit dynamic warnings & blockers
    ["受击框平均像素覆盖率仅 ", "Average hurtbox pixel coverage is only "],
    ["，存在大面积判定框错位！", " — severe hurtbox misalignment!"],
    ["请先调用 POST /frames/normalize-batch 对齐精灵，再调用 POST /hitboxes/auto-fit 自动贴合 181 槽判定框。", "Run POST /frames/normalize-batch to align sprites, then POST /hitboxes/auto-fit across all 181 hitbox slots."],
    ["个受击框像素覆盖率 <55% (平均 ", " hurtboxes have pixel coverage <55% (avg "],
    ["推挤框与人物躯干中轴平均偏差 ", "Average pushbox offset from torso center is "],
    ["请调用 POST /frames/normalize-batch 与 POST /hitboxes/auto-fit 自动校准。", "Run POST /frames/normalize-batch and POST /hitboxes/auto-fit to auto-calibrate."],
    ["个推挤框偏移 >10px:", " pushboxes offset >10px:"],
    ["个攻击框脱离精灵出招肢体:", " attack hitboxes detached from attacking limb:"],
    ["帧严重偏离中轴 X=56（如 ", " frames severely off center axis X=56 (e.g., "],
    [" 偏移 ", " offset "],
    ["请调用 POST /frames/normalize-batch 批量对齐。", "Run POST /frames/normalize-batch to align."],
    ["帧偏离中轴 X=56:", " frames off center X=56:"],
    ["个地面帧脚底未贴齐 Y=78:", " grounded frames not snapped to floor Y=78:"],
    ["站姿体型偏矮 (", "Standing height is too short ("],
    ["，低于 1994 原版浦饭 63px / 桑原 71px / 仙水 80px)！", ", below 1994 vanilla Yusuke 63px / Kuwabara 71px / Sensui 80px)!"],
    ["建议使用 POST /frames/scale-all 或前端「全角色等比缩放」放大并同步重算 181 碰撞框。", "Use POST /frames/scale-all or 'Scale Whole Roster' to enlarge and recompute all 181 hitboxes."],
    ["站姿体型偏高 (", "Standing height is too tall ("],
    ["，超过原版仙水 80px)，可能引发画布裁切或 60t VDP 超限。", ", taller than vanilla Sensui 80px) — may clip canvas or exceed 60t VDP cap."],
    ["放招缩水预警：有 ", "Action shrinkage warning: "],
    ["个非蹲姿/非翻滚帧高度 < 待机 78%:", " standing frames are <78% of idle height:"],
    ["帧身高比例明显偏离待机基准(", " frames deviate significantly from idle height ("],
    ["MD 硬件扫描线预警：最宽帧 ", "MD scanline sprite-limit warning: widest frame "],
    ["在双人+3发特效同行时预计占用 ", " with 2 fighters + 3 FX on one scanline uses ~"],
    ["(>320px/line 硬上限)，可能触发水平扫描线精灵裁切！", " (>320px/line hardware limit), risking horizontal sprite dropout!"],
    ["有 ", ""],
    ["原版 State ", "Native State "],
    ["修改耗蓝自动生成角色隔离跳板。", "SP edits auto-generate per-fighter isolation stubs."],
    ["补丁修改耗蓝时自动生成 $20(a5) 角色隔离跳板。", "SP patches auto-generate $20(a5) fighter isolation stubs."],
    ["，", ", "],
    ["只有原版角色技能 Mod 工程支持修改原版固有必杀参数", "Only Vanilla Skill Mod projects support editing native special parameters"],
    ["原版角色工程", "Vanilla fighter project"],
    ["技能扩展", "Skill Extension"],
    ["平衡改版", "Balance Mod"],
    ["招式重制", "Move Rework"],
    ["原版角色", "Vanilla Fighter"],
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
      .replace(/[ \t]{2,}/g, " ")
      .replace(/[ \t]+([,.:;!?)\]])/g, "$1")
      .trim();
  }

  function translateLine(s) {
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
    let out = t;
    for (let i = 0; i < PHRASES.length; i++) {
      const [zh, en] = PHRASES[i];
      if (out.includes(zh)) out = out.split(zh).join(en);
    }
    return cleanPunct(out);
  }

  function translatePhrase(s) {
    if (!s || !CJK_RE.test(s)) return s;
    const t = s.trim();
    if (Object.prototype.hasOwnProperty.call(EXACT, t)) return EXACT[t];
    const flat = t.replace(/\s+/g, " ");
    if (flat !== t && Object.prototype.hasOwnProperty.call(EXACT, flat)) return EXACT[flat];
    if (t.includes("\n")) {
      return t.split("\n").map((ln) => translateLine(ln)).join("\n");
    }
    return translateLine(t);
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
  const _origPrompt = window.prompt.bind(window);
  window.confirm = (msg) => _origConfirm(currentLang === "en" ? translateText(String(msg || "")) : msg);
  window.alert = (msg) => _origAlert(currentLang === "en" ? translateText(String(msg || "")) : msg);
  window.prompt = (msg, def) => _origPrompt(currentLang === "en" ? translateText(String(msg || "")) : msg, def);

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
