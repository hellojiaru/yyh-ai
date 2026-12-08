# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""
Built-in User Guide (Help Center) & Advanced Compatibility Settings Dialog
for Yu Yu Hakusho: Makyou Toitsusen Live AI Launcher.

Designed to dramatically lower onboarding friction for new players while tucking
away advanced/hack-ROM options (such as Manual Entry) off the main interface.
"""
from __future__ import annotations

import tkinter as tk
from typing import Any, Callable


# ---- Structured Bilingual Help Manual Content -------------------------------
# Each section: (id, zh_nav, en_nav, zh_title, en_title, blocks)
# Each block: (kind, text)
#   kind in {"h2", "p", "bullet", "tip", "warn", "code"}

def _build_help_sections(version: str, build_date: str) -> list[dict[str, Any]]:
    return [
        {
            "id": "quickstart",
            "zh_nav": "🚀 快速上手",
            "en_nav": "🚀 Quick Start",
            "zh_title": "新手 3 步极速开战",
            "en_title": "Quick Start — 3 Steps to Fight",
            "zh_blocks": [
                ("p", f"欢迎使用《幽游白书 · 魔强统一战》AI 实战启动器 v{version}！本启动器集成了高阶神经网络 AI、最多 4 人同机多人联机、HD-2D 高清渲染、Mods 扩展中心与逐帧零偏差录像回放。"),
                ("h2", "第一步：导入你自备的官方原版 ROM（仅需一次）"),
                ("bullet", "点击顶部绿色/红色状态栏右侧的【选择 / 更换 ROM】，选中你的《幽游白书：魔强统一战》日版原版 ROM（支持 .md / .bin / .gen / .smd / .zip）。"),
                ("bullet", "启动器会自动校验 CRC32 并永久记住路径；日版官方原版（71CEAC6F）亮绿灯即代表 100% 完整支持所有功能与角色 Mod。"),
                ("tip", "合规说明：本启动器不包含任何版权 ROM 或动漫素材，所有扩展均以纯内存补丁/外部资源包方式运行，绝不改写你的原版 ROM 文件。"),
                ("h2", "第二步：选玩法模式，或直接点「快捷组合」"),
                ("bullet", "主界面上方提供 4 种核心玩法：1v1 单挑、2v2 组队、1v3 围攻、4人混战。"),
                ("bullet", "不确定怎么搭配？直接点模式下方的一键【快捷组合】按钮（如「单挑 AI」「1人+AI vs 双AI」「4人同屏大混战」），立刻配好全部席位！"),
                ("bullet", "每一行席位都可以自由修改：参战角色、控制方（人类 / 各版本 AI / 原版 PC）以及人类玩家的控制器。"),
                ("h2", "第三步：点击左下角【▶ 启动实战】立刻开打！"),
                ("bullet", "启动器会自动跳过片头与繁琐选人菜单，按你选好的阵容与场地 1 秒直达战斗！"),
                ("bullet", "默认键位：键盘 1 使用 WASD 移动，J/K/L = 轻/重/灵（聚气/防御），U/I/O = 后撤/换线/前冲，Enter = 暂停；插上 Xbox/PS 手柄直接即插即用！"),
                ("h2", "原版格斗基础小贴士（萌新必看）"),
                ("bullet", "灵气与聚气：长按重攻键（默认 K / 手柄 B）或特定招式可积攒灵气（SP，上限 200）。"),
                ("bullet", "超必杀技释放条件：血量 ≤ 50%（血条「体」字闪烁）且灵气攒满 200（「霊」字闪烁）时，输入超必杀指令即可发动！（户愚吕兄等角色按原版设定消耗灵气）。"),
                ("bullet", "双线机制：本作独创前/后双线战场，按换线键（默认 I）可闪避飞行道具或绕后偷袭。"),
                ("warn", "键盘游玩时请务必将系统输入法切换为英文模式，以免中文输入法拦截方向键或攻击键导致人物卡住不动！"),
            ],
            "en_blocks": [
                ("p", f"Welcome to Yu Yu Hakusho: Makyou Toitsusen Live AI Launcher v{version}! Features neural AI opponents, up to 4-player local multiplayer, Procedural HD-2D rendering, Unified Mods Hub, and bit-exact replay playback."),
                ("h2", "Step 1: Load Your Own Official ROM (One-Time Setup)"),
                ("bullet", "Click [Select / Change ROM] in the top status strip and choose your legal ROM (.md / .bin / .gen / .smd / .zip)."),
                ("bullet", "The Japan Original ROM (CRC32: 71CEAC6F) lights up green for 100% native compatibility across all modes and Character Mods."),
                ("tip", "Compliance: This launcher ships zero copyrighted ROMs or anime assets. Mods run purely in memory without modifying your original ROM."),
                ("h2", "Step 2: Pick a Mode or Click a Quick Scenario Chip"),
                ("bullet", "Choose from 4 modes: 1v1, 2v2 Team, 1v3 Boss, or 4P Free-For-All (FFA)."),
                ("bullet", "New here? Click any 1-click [Quick:] chip right below the mode bar to fill out a balanced roster instantly."),
                ("bullet", "Every seat row can be customized independently: Fighter, Controller/AI Engine, and physical input device."),
                ("h2", "Step 3: Click [▶ Start Battle]"),
                ("bullet", "The launcher skips title screens & menus and drops you straight into battle in ~1 second."),
                ("bullet", "Default KB1: WASD move, J/K/L = A/B/C, U/I/O = X/Y/Z, Enter = Start. Plug in any Xbox/PS/XInput controller for instant plug-and-play!"),
                ("h2", "Essential 1994 Game Mechanics"),
                ("bullet", "Super Move Condition: HP ≤ 50% (flashing 体 icon) AND full Spirit meter (SP = 200, flashing 霊 icon)."),
                ("bullet", "Dual-Lane Combat: Press the Lane-Switch button (Y / default I) to dodge projectiles or flank opponents across foreground/background planes."),
            ],
        },
        {
            "id": "modes_ai",
            "zh_nav": "⚔️ 模式与 AI 版本",
            "en_nav": "⚔️ Modes & AI Guide",
            "zh_title": "四大玩法模式与 AI 版本全解析",
            "en_title": "Game Modes & AI Engines Explained",
            "zh_blocks": [
                ("h2", "四大玩法模式（全自由席位编排）"),
                ("bullet", "1v1 单挑：2 个席位（1P 蓝 vs 2P 红），适合人机练招、双人本地单挑、或双 AI 巅峰观战。"),
                ("bullet", "2v2 组队：4 个席位，1P+2P（蓝队）对抗 3P+4P（红队）。支持「1人+AI 打 双AI」「双人开黑打AI」「1人1AI vs 1人1AI」「4人本地双打」等任意组合！"),
                ("bullet", "1v3 围攻：1P（孤胆 Boss）独自迎战 2P+3P+4P 三人围攻！可以人类 1 挑 3，也可以 3 位好友联手挑战 V1.5 团战 Boss AI！"),
                ("bullet", "4人混战（FFA）：4 个席位各自为战（四支独立阵营），混战大逃杀直到最后一人存活！"),
                ("h2", "各版本 AI 区别与推荐选择"),
                ("bullet", "🤖 V3.0S 宗师：新一代旗舰纯净版 1v1 AI（单局「事不过三」深度自适应 + 错线 0 空挥秒归位 + 单线自愈 + 原生黄星摇醒）！正面 62.7% (+27.6 HP) 击败 V2.8，超杀命中率飙升至 81–86%，8 大人类压测全胜。"),
                ("bullet", "🤖 V3.0A 高手（强烈推荐新手/进阶试打）：同为 V3.0 纯净规范，8帧拟人立回 + 2.0h 24% 自适应/远程/陷阱深度蒸馏，局中变招吃招率骤降 60%，连招犀利且留有博弈空间。"),
                ("bullet", "🤖 V3.0B 进阶：12帧常规人类反应窗口，保留单局适应、错线自愈、原生摇醒与完整空连，对 V6.4 纯净版胜率升至 63.6%。"),
                ("bullet", "🤖 V3.0C 休闲：16帧宽松反应节奏，全档抗远程与单线抗三段凌空刃均达 100% 胜率，最适合刚上手的新玩家。"),
                ("bullet", "🤖 V1.5 1v3专精：专为 1v3 / 2v2 / 4人混战等多目标乱斗场景深度训练的团战专家，多目标走位与防夹击能力极强。"),
                ("bullet", "🤖 V1.6 未禁止冲B：保留完整冲B压制与高频抢招打法的激进流派 AI，压迫感极强，适合老玩家体验高强度极限对抗。"),
                ("bullet", "💻 原版 PC（最高难度 / 困难 / 普通 / 简单）：调用 1994 年游戏本体自带的经典内置电脑 AI（血条上方不显示 AI 徽章，标为 CP）。"),
                ("h2", "单线模式与战斗画面识别"),
                ("bullet", "单线模式 (1v1 V3.0)：在 1v1 中选用 V3.0 系列 AI 时会出现此勾选项；勾选后 AI 禁用主动换线（若发生意外错线会自动秒归位，杜绝跨线僵持）。"),
                ("bullet", "画面版本徽章：凡由本启动器神经网络 AI 操控的角色，血条上方都会显示醒目的版本徽章（如 [V3.0S]、[V1.5]、[V1.6]），方便一眼区分真人、AI 与原版 PC！"),
            ],
            "en_blocks": [
                ("h2", "Four Flexible Match Modes"),
                ("bullet", "1v1 Duel: 2 seats (1P Blue vs 2P Red) — solo vs AI, 2P couch versus, or AI vs AI exhibition."),
                ("bullet", "2v2 Team: 4 seats, 1P+2P (Blue) vs 3P+4P (Red) — mix any combination of humans, neural AIs, and 1994 ROM CPUs!"),
                ("bullet", "1v3 Boss: 1P solo boss vs 2P+3P+4P team — challenge 3 foes alone or team up with 2 friends against a Boss AI."),
                ("bullet", "4P Free-For-All (FFA): 4 independent teams — last fighter standing wins!"),
                ("h2", "AI Engines & Difficulty Guide"),
                ("bullet", "🤖 V3.0S Master: Next-gen community-clean 1v1 AI (Deep in-round 'Three-Strikes' neural adaptation + 0.0 off-lane whiffs & single-lane self-heal + 81–86% Super accuracy; 62.7% / +27.6 HP vs V2.8, 8/8 human stress 100%)."),
                ("bullet", "🤖 V3.0A Pro (Recommended): Clean ruleset with 8f human-like cadence + 2.0h 24% meta-adapt/zoner/trap distillation (-60% mid-round switch hits) — challenging yet fair."),
                ("bullet", "🤖 V3.0B Veteran: Standard 12f human reaction window with in-round adaptation, lane self-heal & full combos (63.6% vs V6.4 Clean)."),
                ("bullet", "🤖 V3.0C Casual: Relaxed 16f reaction pace while countering projectiles & Dimension Sword at 100% WR — ideal for newcomers."),
                ("bullet", "🤖 V1.5 (1v3 Spec): Purpose-trained multi-target crowd & 1v3 / 2v2 / FFA specialist."),
                ("bullet", "🤖 V1.6 (No Dash-B Ban): Aggressive legacy ruleset allowing full Dash-B pressure."),
                ("bullet", "💻 ROM CPU (SUPER / HARD / NORMAL / EASY): Authentic 1994 built-in game CPU."),
                ("tip", "Tip: Every neural AI fighter displays its version badge (e.g. [V3.0S], [V1.5], [V1.6]) right above its HUD health bar."),
            ],
        },
        {
            "id": "multiplayer",
            "zh_nav": "🎮 多人与多手柄",
            "en_nav": "🎮 Local Multi & Pads",
            "zh_title": "本地 2~4 人同机联机与多手柄配置",
            "en_title": "Local 2–4P Multiplayer & Multi-Gamepad Setup",
            "zh_blocks": [
                ("p", "本启动器内置 SEGA Team Player 4P 分线器硬件模拟，原生支持单台电脑最多 4 名玩家同时对战（任意混搭双键盘 + 1~4 个手柄），且设备间完全物理隔离、绝不串键！"),
                ("h2", "自动分配规则（无需折腾，插上即玩）"),
                ("bullet", "只有 1 位人类玩家（选「自动」）：同时响应【键盘 1】和【手柄 #1】，想用键盘或随时拿手柄都能直接操作！"),
                ("bullet", "有 2~4 位人类玩家（均选「自动」）：启动器会按序自动隔离开设备 —— 已插手柄优先依次分配给玩家，未插手柄的玩家自动分配【键盘 1 (WASD)】和【键盘 2 (方向键+小键盘)】。"),
                ("bullet", "你也可以在每个人类席位最右侧的「控制器」下拉框中，手动固定指定给 键盘1 / 键盘2 / 手柄#1~#4！"),
                ("h2", "双人同键盘默认键位（零冲突）"),
                ("code", "键盘 1 (默认 1P) : 移动 WASD  |  A/B/C = J/K/L  |  X/Y/Z = U/I/O  |  暂停 Enter\n键盘 2 (默认 2P) : 移动 方向键 |  A/B/C = 小键盘 1/2/3  |  X/Y/Z = 小键盘 4/5/6  |  暂停 小键盘 0"),
                ("h2", "多人控制器配对与改键中心"),
                ("bullet", "点击主界面【🎮 多人控制器配对与改键中心】打开完整控制器工作台，含 4 个独立标签页："),
                ("bullet", "① 玩家配对与手柄测试：实时显示已连接的 1~4 号手柄，**按下任意手柄的任意键，对应卡片会瞬间亮起**，彻底解决“分不清哪个手柄是 1 号还是 2 号”的痛点！"),
                ("bullet", "② 键盘 1 改键 / ③ 键盘 2 改键：支持一键套用预设，或点击任意招式按键后按下新键完成绑定。"),
                ("bullet", "④ 手柄按键设置：默认全局通用一套手柄键位（支持 Xbox / PS / Switch / 通用手柄），同时支持勾选「为单个手柄独立改键」，让每个朋友用自己顺手的布局！"),
                ("tip", "手柄支持热插拔：启动器运行期间随时插拔手柄，1.5 秒内自动识别刷新，无需重启启动器。"),
            ],
            "en_blocks": [
                ("p", "Built-in SEGA Team Player 4P multitap emulation lets up to 4 players battle on one PC using any mix of Dual Keyboards + 1–4 Gamepads with strict zero-crosstalk isolation."),
                ("h2", "Smart Auto-Assignment"),
                ("bullet", "Solo Human (Auto): Listens to BOTH Keyboard 1 and Gamepad #1 seamlessly."),
                ("bullet", "2–4 Humans (Auto): Automatically isolates devices — connected gamepads are assigned in order, and remaining players receive Keyboard 1 (WASD) and Keyboard 2 (Arrows + Numpad)."),
                ("bullet", "You can override any seat's device explicitly using the Controller dropdown on its row."),
                ("h2", "Default Dual-Keyboard Layout (Zero Overlap)"),
                ("code", "KB1 : Move WASD   |  A/B/C = J/K/L      |  X/Y/Z = U/I/O      |  Start = Enter\nKB2 : Move Arrows |  A/B/C = Num 1/2/3  |  X/Y/Z = Num 4/5/6  |  Start = Num 0"),
                ("h2", "Controller Pairing & Keybinds Hub"),
                ("bullet", "Open [🎮 Controller Pairing & Keybinds] to test all 4 gamepads live (press any button to light up that pad's card!), remap KB1/KB2, or configure shared & per-gamepad overrides."),
            ],
        },
        {
            "id": "graphics_mods",
            "zh_nav": "✨ 画质与 Mods",
            "en_nav": "✨ HD-2D & Mods",
            "zh_title": "HD-2D 高清引擎、Mods 扩展中心与角色工坊",
            "en_title": "HD-2D Renderer, Mods Hub & Character Studio",
            "zh_blocks": [
                ("h2", "内置零素材程序化 HD-2D 高清渲染"),
                ("bullet", "勾选【启用程序化高清 HD-2D】后，启动器使用自研 OpenGL 3.3 高清客户端：实时 4x 反抖动舞台重绘、人物 Cel-Ink 描边平滑、动态泛光与柔和地面投影、高清矢量血条 HUD。"),
                ("bullet", "局内随时按【F1】可在三种画风间零延迟实时切换：HD-2D 高清 → Sony PVM CRT 复古扫描线 → 1994 原版像素！"),
                ("h2", "🧩 Mods 扩展中心（一站式管理）"),
                ("bullet", "点击主界面【🧩 Mods 扩展中心】可统一管理三类扩展："),
                ("bullet", "🎨 高清材质包 (.zip / .yyhpack)：支持社区 L3 高清舞台/头像包、L4 高清重绘角色包多包叠加，可自由勾选开关并调整优先级；未覆盖的资源自动回退内置程序化高清。"),
                ("bullet", "⚔️ 角色 Mod (.yyhchar)：支持导入或通过「角色工坊」自制原创格斗角色！启用后角色将作为「★ 角色名 [Mod]」出现在所有席位的角色下拉菜单中。"),
                ("bullet", "🌐 订阅源列表：出厂纯净零预设外链；可粘贴社区订阅源链接（支持 GameBanana 链接 / feed.json / 压缩包直链）一键浏览并安全白名单安装。"),
                ("h2", "🎨 原创角色工坊（Character Studio）"),
                ("bullet", "在 Mods 扩展中心点击【🎨 打开角色工坊】（或运行根目录 启动_角色工坊.bat），可自由编辑角色像素帧、攻击/受击判定框、出招表、原创语音音效并导出合规的 .yyhchar 分享包。"),
                ("tip", "安全与合规：角色 Mod 仅在启动瞬间于内存中对已认证官方原版 ROM 热挂载（0 字节原版数据打包，绝不修改硬盘上的原版 ROM）；移出 Mod 时文件会自动归档到 char_mods/archived/ 不会误删！"),
            ],
            "en_blocks": [
                ("h2", "Built-In Zero-Asset Procedural HD-2D Engine"),
                ("bullet", "Powered by a custom OpenGL 3.3 client: real-time 4x de-dithered stages, Cel-Ink sprite smoothing, bloom lighting, soft ground shadows, and crisp vector HUD."),
                ("bullet", "Press [F1] anytime mid-match to cycle live between HD-2D → Sony PVM CRT → Raw 1994 Pixels!"),
                ("h2", "🧩 Unified Mods Hub"),
                ("bullet", "🎨 HD Packs (.zip / .yyhpack): Layer community L3 stage/portrait packs and L4 fighter atlases with toggleable priority; missing assets fall back cleanly to procedural HD-2D."),
                ("bullet", "⚔️ Character Mods (.yyhchar): Load original custom fighters into RAM at launch (zero bytes of original ROM redistributed, zero changes to your ROM file on disk)."),
                ("bullet", "🌐 Subscriptions: Blank-by-default feed manager supporting community feeds, GameBanana URLs, and direct mod archives with strict allowlist security checks."),
                ("bullet", "🎨 Character Studio: Launch directly from the Character Mods tab to design sprites, hitboxes, movesets, and custom voices, then export shareable .yyhchar packages."),
            ],
        },
        {
            "id": "replays_hotkeys",
            "zh_nav": "🎬 录像与快捷键",
            "en_nav": "🎬 Replays & Hotkeys",
            "zh_title": "逐帧零偏差录像回放与全部快捷键一览",
            "en_title": "Bit-Exact Replays & Complete Hotkey Reference",
            "zh_blocks": [
                ("h2", "自动本地录像与回放库"),
                ("bullet", "勾选【自动存回放】后，每局对战结束后会自动保存为仅 ~20 KB 的轻量 .yyhrep.gz 文件（完整记录 4 路手柄逐帧输入、席位编排、原版 PC 难度与角色 Mod）。"),
                ("bullet", "点击底部【对局回放库】可按时间浏览历史对局、收藏星标（★ 置顶永不自动清理）、定位文件、一键 60fps 原画/HD-2D 零偏差重播！"),
                ("h2", "实战中快捷键总表（HD-2D 客户端）"),
                ("code", "Alt + Enter : 切换全屏 / 窗口模式\nF1          : 循环切换画风（HD-2D 高清 / CRT 扫描线 / 原版像素）\nF2          : 开关泛光辉光 (Bloom)\nF3          : 开关地面柔和投影 (Shadows)\nF4          : 开关高清矢量 HUD / 原版血条\nF5          : 保持当前阵容 1 秒极速重开本局\nF6          : 切换人物平滑风格（Cel-Ink 卡通 / 原版像素）\nF7          : 开关外部 L4 高清角色材质（加载 L4 包时可用）\nF9          : 随机更换 AI/电脑对手角色与场地并立刻重开\nF11         : 临时暂停 / 恢复主 AI 席位接管\nF12         : 保存高清 PNG 截图到程序目录\nEsc         : 结束本局并返回启动器"),
                ("h2", "回放播放器专属快捷键"),
                ("code", "Space       : 暂停 / 继续播放\nF5          : 从第 0 帧重新播放\nF11 / Alt+Enter : 切换全屏播放\nF1 ~ F7 / F12   : 实时切换画质滤镜与高清截图\nEsc         : 关闭回放窗口"),
            ],
            "en_blocks": [
                ("h2", "Automatic Local Replays (.yyhrep.gz)"),
                ("bullet", "With [Auto-Save Replays] checked, every match saves automatically (~20 KB) with full 4-port frame-exact inputs, seat lineup, ROM difficulty, and active Character Mod."),
                ("bullet", "Open [Replay Library] to watch any match at 60fps with bit-exact accuracy, star favorites (★ never auto-pruned), or locate replay files."),
                ("h2", "Live Battle Hotkeys (HD-2D Client)"),
                ("code", "Alt + Enter : Toggle Fullscreen / Windowed\nF1          : Cycle Renderer (HD-2D / Sony PVM CRT / Raw MD)\nF2          : Toggle Bloom\nF3          : Toggle Soft Ground Shadows\nF4          : Toggle HD Vector HUD\nF5          : Instant Rematch (keep current roster)\nF6          : Toggle Cel-Ink / Sharp Pixel Sprites\nF7          : Toggle External L4 Fighter Pack (if loaded)\nF9          : Instant Random Opponent & Stage Rematch\nF11         : Pause / Resume Primary AI Takeover\nF12         : Save HD PNG Screenshot\nEsc         : End Session & Return to Launcher"),
                ("h2", "Replay Viewer Hotkeys"),
                ("code", "Space       : Pause / Resume Playback\nF5          : Restart Replay from Frame 0\nF11 / Alt+Enter : Toggle Fullscreen\nF1–F7 / F12 : Live Visual Toggles & Screenshot\nEsc         : Close Replay Viewer"),
            ],
        },
        {
            "id": "faq_about",
            "zh_nav": "❓ 常见排障与关于",
            "en_nav": "❓ FAQ & About",
            "zh_title": "常见问题解答（FAQ）与版本信息",
            "en_title": "Troubleshooting FAQ & About",
            "zh_blocks": [
                ("h2", "Q1：键盘按键没反应，或者角色一直卡在走路/原地不动？"),
                ("bullet", "请检查 Windows 右下角输入法：游玩前请切换至【英文输入法 (ENG)】，避免中文候选框拦截键盘消息。"),
                ("bullet", "如使用多人模式，请检查该人类席位右侧的「控制器」是否误选成了手柄或另一个键盘。"),
                ("h2", "Q2：插了多个手柄，怎么分清哪一个是手柄 #1 / #2？"),
                ("bullet", "打开【🎮 多人控制器配对与改键中心】→「玩家配对与手柄测试」页，直接按下手里的手柄按键，屏幕上对应的手柄卡片就会实时亮起绿色指示灯，一眼就能对号入座！"),
                ("h2", "Q3：为什么之前某个「手动进局」选项找不到了？改版 ROM 怎么兼容？"),
                ("bullet", "由于新版支持多席位与 4 种玩法编排，日常游玩请保持默认的「快捷直进」即可（1 秒直达战斗，无需手动进菜单）。"),
                ("bullet", "如果你加载了非官方魔改 ROM 遇到建局异常，或者想亲自进入 1994 原版标题画面与主菜单，请点击主界面常规开关行右侧的【⚙ 高级】按钮，在弹窗中勾选「手动进局（原版菜单模式）」即可。"),
                ("warn", "提示：开启「手动进局」后，主界面的角色、场地与多席位配置将暂时不生效；日常对战结束后记得回到【⚙ 高级】关闭它。"),
                ("h2", "Q4：为什么无法启用角色 Mod？提示需要认证官方原版 ROM？"),
                ("bullet", "角色 Mod 依赖精确的官方 ROM 地址映射执行纯内存热补丁，仅支持日版原版（71CEAC6F）、巴西官方版（FE3FB8EE）或认证中文版（3AFFA6CC）；请在顶部切换官方 ROM 后再试。"),
                ("h2", "关于本启动器"),
                ("code", f"软件名称 : 《幽游白书 · 魔强统一战》AI 实战启动器\n当前版本 : v{version}（{build_date}）\n渲染核心 : OpenGL 3.3 HD-2D 客户端 (yyh_hd.dll) + Genesis Plus GX / BizHawk\nAI 引擎  : 本地纯 CPU ONNX/PyTorch 60fps 锁步推理（零联网依赖）\n本地数据 : 录像 replays/ · 高清包 hd_packs/ · 角色 Mod char_mods/ · 设置 user_settings.json"),
            ],
            "en_blocks": [
                ("h2", "Q1: Keyboard keys not responding or fighter stuck?"),
                ("bullet", "Switch your OS input method (IME) to English while playing so candidate windows never steal keypresses."),
                ("bullet", "Check that your human seat's Controller dropdown matches the physical keyboard/gamepad you are using."),
                ("h2", "Q2: How do I tell which physical controller is Pad #1 vs Pad #2?"),
                ("bullet", "Open [🎮 Controller Pairing & Keybinds] → Pairing & Live Test tab and press any button on a controller — its live card immediately lights up green!"),
                ("h2", "Q3: Where did the 'Manual Entry' option go? How do I run custom/hack ROMs?"),
                ("bullet", "To keep the main launcher clean and beginner-friendly, Manual Entry (boot from 1994 Title Screen) has been moved into the [⚙ Advanced] dialog on the right side of the General Switches row."),
                ("warn", "Note: While Manual Entry is enabled, main-screen fighter, stage, and multi-seat selections are bypassed. Turn it off again for normal quick-entry play."),
                ("h2", "Q4: Why does Character Mod require a verified official ROM?"),
                ("bullet", "In-RAM character patching targets verified official ROM addresses (Japan 71CEAC6F / Sunset Fighters FE3FB8EE / Verified CN 3AFFA6CC) so your ROM on disk is never modified."),
                ("h2", "About This Launcher"),
                ("code", f"Application : Yu Yu Hakusho: Makyou Toitsusen Live AI Launcher\nVersion     : v{version} ({build_date})\nRenderer    : OpenGL 3.3 HD-2D Client (yyh_hd.dll) + Genesis Plus GX / BizHawk\nAI Runtime  : Local CPU ONNX / PyTorch 60fps Lockstep Inference\nLocal Paths : replays/ · hd_packs/ · char_mods/ · user_settings.json"),
            ],
        },
    ]


def open_help_guide_dialog(
    parent: tk.Misc,
    *,
    lang: str,
    version: str,
    build_date: str,
    theme: dict[str, Any],
    initial_section: str = "quickstart",
    on_open_advanced: Callable[[], None] | None = None,
    apply_icon: Callable[[tk.Toplevel], None] | None = None,
) -> tk.Toplevel:
    """Open the rich dark-themed interactive User Guide / Help Center dialog."""
    is_en = (lang == "en")
    BG = theme["BG"]
    HDR_BG = theme["HDR_BG"]
    CARD = theme["CARD"]
    CARD2 = theme["CARD2"]
    BORDER = theme["BORDER"]
    FG = theme["FG"]
    MUTED = theme["MUTED"]
    ACCENT = theme["ACCENT"]
    ACCENT_HI = theme["ACCENT_HI"]
    GREEN = theme["GREEN"]
    GOLD = theme["GOLD"]
    FONT_TITLE = theme.get("FONT_TITLE", theme["FONT_H2"])
    FONT_H2 = theme["FONT_H2"]
    FONT_BODY = theme["FONT_BODY"]
    FONT_BOLD = theme["FONT_BOLD"]
    FONT_SMALL = theme["FONT_SMALL"]
    FONT_MONO = theme["FONT_MONO"]

    dlg = tk.Toplevel(parent)
    dlg.title(
        f"User Guide & Help Center — Launcher v{version}"
        if is_en else f"使用指南与帮助文档 — 启动器 v{version}"
    )
    if apply_icon is not None:
        dlg.after(10, lambda d=dlg: apply_icon(d))
    dlg.configure(bg=BG)
    dlg.transient(parent)
    dlg.grab_set()

    sc = max(1.0, float(dlg.winfo_fpixels("1i")) / 96.0)
    sx = lambda px: int(round(px * sc))

    dlg.minsize(sx(860), sx(580))

    # Top Header (2-row stack so Title + Version Badge NEVER collide with Subtitle at any DPI!)
    hdr = tk.Frame(dlg, bg=HDR_BG, padx=sx(18), pady=sx(12))
    hdr.pack(fill="x", side="top")
    hdr_top = tk.Frame(hdr, bg=HDR_BG)
    hdr_top.pack(fill="x")
    tk.Label(
        hdr_top,
        text=("📖 User Guide & Feature Manual" if is_en else "📖 启动器使用指南与完整功能手册"),
        font=FONT_TITLE,
        bg=HDR_BG,
        fg=FG,
    ).pack(side="left")
    tk.Label(
        hdr_top,
        text=f"v{version}",
        font=FONT_BOLD,
        bg="#1e3252",
        fg=ACCENT_HI,
        padx=sx(8),
        pady=sx(2),
    ).pack(side="left", padx=(sx(10), 0))
    tk.Label(
        hdr,
        text=(
            "Step-by-step onboarding · Modes & AI Engines · 2–4P Multi-Pad · HD-2D & Mods · Replays & FAQ"
            if is_en else
            "新手 3 步极速上手 · 四大玩法与 AI 版本详解 · 本地多人与多手柄 · 高清画质与 Mods · 录像与常见排障"
        ),
        font=FONT_SMALL,
        bg=HDR_BG,
        fg=GOLD,
        anchor="w",
    ).pack(fill="x", pady=(sx(4), 0))

    # Bottom Footer (pack right action buttons FIRST so they are NEVER clipped!)
    foot = tk.Frame(dlg, bg=HDR_BG, padx=sx(18), pady=sx(10))
    foot.pack(fill="x", side="bottom")

    tk.Button(
        foot,
        text=("Close" if is_en else "我知道了，关闭"),
        font=FONT_BOLD,
        bg=ACCENT,
        fg="white",
        activebackground="#1d4ed8",
        activeforeground="white",
        relief="flat",
        padx=sx(18),
        pady=sx(5),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="right")

    if on_open_advanced is not None:
        def _jump_adv() -> None:
            dlg.destroy()
            on_open_advanced()

        tk.Button(
            foot,
            text=("⚙ Advanced / Manual Entry..." if is_en else "⚙ 打开高级兼容设置..."),
            font=FONT_SMALL,
            bg="#243452",
            fg=GOLD,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            padx=sx(12),
            pady=sx(5),
            cursor="hand2",
            command=_jump_adv,
        ).pack(side="right", padx=(0, sx(10)))

    tk.Label(
        foot,
        text=(
            f"Launcher v{version} ({build_date}) · 100% Local"
            if is_en else
            f"启动器 v{version}（{build_date}）· 纯本地运行 · 零原版 ROM 修改"
        ),
        font=FONT_SMALL,
        bg=HDR_BG,
        fg=MUTED,
        anchor="w",
    ).pack(side="left", fill="x", expand=True)

    # Main Split: Auto-sized Left Navigation Rail + Spacious Right Scrollable Document
    body = tk.Frame(dlg, bg=BG, padx=sx(14), pady=sx(10))
    body.pack(fill="both", expand=True)

    nav_rail = tk.Frame(body, bg=CARD, padx=sx(8), pady=sx(8), highlightbackground=BORDER, highlightthickness=1)
    nav_rail.pack(side="left", fill="y", padx=(0, sx(12)))

    tk.Label(
        nav_rail,
        text=("CONTENTS" if is_en else "目录导航"),
        font=FONT_SMALL,
        bg=CARD,
        fg=MUTED,
        anchor="w",
        padx=sx(8),
    ).pack(fill="x", pady=(sx(2), sx(6)))

    content_card = tk.Frame(body, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
    content_card.pack(side="left", fill="both", expand=True)

    sec_hdr = tk.Frame(content_card, bg=CARD2, padx=sx(16), pady=sx(10))
    sec_hdr.pack(fill="x")
    sec_title_var = tk.StringVar(value="")
    tk.Label(
        sec_hdr,
        textvariable=sec_title_var,
        font=FONT_H2,
        bg=CARD2,
        fg=ACCENT_HI,
        anchor="w",
    ).pack(side="left")

    txt_wrap = tk.Frame(content_card, bg=CARD)
    txt_wrap.pack(fill="both", expand=True, padx=sx(4), pady=sx(4))

    doc_txt = tk.Text(
        txt_wrap,
        font=FONT_BODY,
        bg=CARD,
        fg=FG,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        wrap="word" if is_en else "char",
        padx=sx(16),
        pady=sx(12),
        spacing1=sx(3),
        spacing2=sx(2),
        spacing3=sx(4),
        cursor="arrow",
        state="disabled",
    )
    sb = tk.Scrollbar(txt_wrap, orient="vertical", command=doc_txt.yview)
    doc_txt.configure(yscrollcommand=sb.set)
    doc_txt.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")

    # Rich formatting tags (DPI-scaled indents & spacing!)
    doc_txt.tag_configure("h2", font=FONT_H2, foreground=GOLD, spacing1=sx(12), spacing3=sx(5))
    doc_txt.tag_configure("p", font=FONT_BODY, foreground=FG, spacing1=sx(4), spacing3=sx(6))
    doc_txt.tag_configure("bullet", font=FONT_BODY, foreground=FG, lmargin1=sx(12), lmargin2=sx(26), spacing1=sx(3), spacing3=sx(4))
    doc_txt.tag_configure("tip", font=FONT_SMALL, foreground="#a7f3d0", background="#102a22", lmargin1=sx(10), lmargin2=sx(14), rmargin=sx(10), spacing1=sx(6), spacing3=sx(6))
    doc_txt.tag_configure("warn", font=FONT_SMALL, foreground="#fde68a", background="#2f240e", lmargin1=sx(10), lmargin2=sx(14), rmargin=sx(10), spacing1=sx(6), spacing3=sx(6))
    doc_txt.tag_configure("code", font=FONT_MONO, foreground="#bae6fd", background=CARD2, lmargin1=sx(12), lmargin2=sx(12), rmargin=sx(10), spacing1=sx(6), spacing3=sx(6))

    sections = _build_help_sections(version, build_date)
    sec_by_id = {s["id"]: s for s in sections}
    nav_btns: dict[str, tk.Button] = {}

    def select_section(sec_id: str) -> None:
        sec = sec_by_id.get(sec_id, sections[0])
        sec_title_var.set(sec["en_title"] if is_en else sec["zh_title"])
        for sid, btn in nav_btns.items():
            if sid == sec["id"]:
                btn.configure(bg=ACCENT, fg="white")
            else:
                btn.configure(bg=CARD, fg=FG)

        blocks = sec["en_blocks"] if is_en else sec["zh_blocks"]
        doc_txt.configure(state="normal")
        doc_txt.delete("1.0", "end")
        for kind, text in blocks:
            if kind == "h2":
                doc_txt.insert("end", f"{text}\n", "h2")
            elif kind == "bullet":
                doc_txt.insert("end", f"•  {text}\n", "bullet")
            elif kind == "tip":
                prefix = "💡 " if not text.startswith("💡") else ""
                doc_txt.insert("end", f" {prefix}{text} \n", "tip")
            elif kind == "warn":
                prefix = "⚠ " if not text.startswith("⚠") else ""
                doc_txt.insert("end", f" {prefix}{text} \n", "warn")
            elif kind == "code":
                doc_txt.insert("end", f"{text}\n", "code")
            else:
                doc_txt.insert("end", f"{text}\n", "p")
        doc_txt.configure(state="disabled")
        doc_txt.yview_moveto(0.0)

    for sec in sections:
        b = tk.Button(
            nav_rail,
            text=(sec["en_nav"] if is_en else sec["zh_nav"]),
            font=FONT_BOLD,
            bg=CARD,
            fg=FG,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            anchor="w",
            padx=sx(14),
            pady=sx(9),
            cursor="hand2",
            command=lambda sid=sec["id"]: select_section(sid),
        )
        b.pack(fill="x", pady=sx(2))
        nav_btns[sec["id"]] = b

    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    select_section(initial_section if initial_section in sec_by_id else sections[0]["id"])

    # Generous DPI-scaled default size centered cleanly on screen
    dlg.update_idletasks()
    sw = dlg.winfo_screenwidth()
    sh = dlg.winfo_screenheight()
    dw = min(sx(1120), max(sx(880), sw - sx(80)))
    dh = min(sx(780), max(sx(620), sh - sx(100)))
    try:
        px = parent.winfo_rootx() + (parent.winfo_width() - dw) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - dh) // 2
    except Exception:
        px, py = (sw - dw) // 2, (sh - dh) // 2
    px = max(20, min(sw - dw - 20, px))
    py = max(20, min(sh - dh - 40, py))
    dlg.geometry(f"{dw}x{dh}+{px}+{py}")
    return dlg


def open_advanced_settings_dialog(
    parent: tk.Misc,
    *,
    lang: str,
    version: str,
    compat_manual_var: tk.BooleanVar,
    debug_hitboxes_var: tk.BooleanVar | None = None,
    theme: dict[str, Any],
    on_changed: Callable[[], None] | None = None,
    apply_icon: Callable[[tk.Toplevel], None] | None = None,
) -> tk.Toplevel:
    """Focused Advanced / Compatibility & Debug dialog holding power-user switches (Manual Entry, Hitbox Debug)."""
    is_en = (lang == "en")
    BG = theme["BG"]
    HDR_BG = theme["HDR_BG"]
    CARD = theme["CARD"]
    CARD2 = theme["CARD2"]
    BORDER = theme["BORDER"]
    FG = theme["FG"]
    MUTED = theme["MUTED"]
    ACCENT = theme["ACCENT"]
    ACCENT_HI = theme["ACCENT_HI"]
    GREEN = theme.get("GREEN", "#4ade80")
    GOLD = theme["GOLD"]
    FONT_H2 = theme["FONT_H2"]
    FONT_BODY = theme["FONT_BODY"]
    FONT_BOLD = theme["FONT_BOLD"]
    FONT_SMALL = theme["FONT_SMALL"]

    dlg = tk.Toplevel(parent)
    dlg.title(
        f"Advanced & Debug Options — v{version}"
        if is_en else f"高级与调试选项 — 启动器 v{version}"
    )
    if apply_icon is not None:
        dlg.after(10, lambda d=dlg: apply_icon(d))
    dlg.configure(bg=BG)
    dlg.transient(parent)
    dlg.grab_set()
    dlg.resizable(False, False)

    sc = max(1.0, float(dlg.winfo_fpixels("1i")) / 96.0)
    sx = lambda px: int(round(px * sc))

    hdr = tk.Frame(dlg, bg=HDR_BG, padx=sx(16), pady=sx(10))
    hdr.pack(fill="x")
    tk.Label(
        hdr,
        text=("⚙ Advanced & Debug Options" if is_en else "⚙ 高级与调试选项（判定框调试 / 兼容模式）"),
        font=FONT_H2,
        bg=HDR_BG,
        fg=GOLD,
    ).pack(anchor="w")

    card = tk.Frame(dlg, bg=CARD, padx=sx(16), pady=sx(14), highlightbackground=BORDER, highlightthickness=1)
    card.pack(fill="both", expand=True, padx=sx(14), pady=sx(12))

    local_debug_hb = tk.BooleanVar(value=(bool(debug_hitboxes_var.get()) if debug_hitboxes_var is not None else False))
    local_manual = tk.BooleanVar(value=bool(compat_manual_var.get()))

    # --- Section 1: Real-Time 68000 Hardware Hitbox Debug Mode ---
    if debug_hitboxes_var is not None:
        chk_hb = tk.Checkbutton(
            card,
            text=(
                "🔍 Enable Hitbox Debug Mode (show real-time 68000 Attack / Guard / Hurt / Push boxes in battles & replays)"
                if is_en else "🔍 启用「判定框调试模式」（正常对战与回放中实时显示全部角色与气弹的硬件判定框）"
            ),
            variable=local_debug_hb,
            font=FONT_BOLD,
            bg=CARD,
            fg=GREEN,
            selectcolor=CARD2,
            activebackground=CARD,
            activeforeground=GREEN,
            cursor="hand2",
        )
        chk_hb.pack(anchor="w")

        hb_desc_txt = (
            "• Displays live 68000 hardware collision boxes for all fighters (1v1 / 2v2 / 4P, front & back lanes) and active projectiles across HD-2D, CRT, MD Raw, and classic BizHawk modes.\n"
            "• Color Legend: Red = Attack Box · Orange = Projectile Attack · Yellow = Guard Sensor · Blue = Hurtbox · Green = Pushbox.\n"
            "• Live Toggle In-Game: Press [F10] anytime inside the HD-2D client (or [H] in classic BizHawk) to toggle hitboxes on/off without restarting."
            if is_en else
            "• 开启后，正常进入 1v1 / 2v2 / 4P 对战或观看回放时，都会实时画出场上所有角色（含前/后线与 Mod 角色）及飞行道具的 68000 原生判定框；高清、CRT、原版像素与经典模拟器均支持。\n"
            "• 颜色图例：红 = 攻击框 (Attack) · 橙红 = 气弹攻击框 · 黄 = 防御感应框 (Guard) · 蓝 = 受击框 (Hurtbox) · 绿 = 推挤框 (Pushbox)。\n"
            "• 局内热键：对战或回放中随时按 [F10]（HD 客户端）或 [H]（经典 BizHawk）可即时开关，无需退出重开。"
        )
        tk.Label(
            card,
            text=hb_desc_txt,
            font=FONT_SMALL,
            bg=CARD2,
            fg=MUTED,
            justify="left",
            anchor="w",
            padx=sx(12),
            pady=sx(9),
            wraplength=sx(600),
        ).pack(fill="x", pady=(sx(6), sx(12)))

        tk.Frame(card, bg=BORDER, height=1).pack(fill="x", pady=(0, sx(12)))

    # --- Section 2: Manual Entry Compatibility Mode ---
    chk = tk.Checkbutton(
        card,
        text=(
            "Enable Manual Entry (boot from 1994 Title Screen instead of Quick Direct Entry)"
            if is_en else "启用「手动进局」（从 1994 原版标题画面启动，跳过自动建局）"
        ),
        variable=local_manual,
        font=FONT_BOLD,
        bg=CARD,
        fg=GOLD,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=GOLD,
        cursor="hand2",
    )
    chk.pack(anchor="w")

    desc_txt = (
        "• Recommended OFF for normal play: Quick Direct Entry skips intro menus and drops you into battle in 1s using your exact seat roster, fighters, and stage.\n"
        "• When to turn ON: Only if you are testing an unofficial/hacked ROM whose menus differ from the official ROM, or if you want to browse the original 1994 title/character menus manually.\n"
        "• Important: While Manual Entry is ON, main-screen fighter, stage, and multi-seat selections are bypassed until you turn it back OFF."
        if is_en else
        "• 日常游玩强烈建议保持关闭：默认的「快捷直进」会按主界面选好的模式、各席位角色、控制器与场地 1 秒直接开打，且支持 F5 秒重开、F9 随机换将。\n"
        "• 何时需要开启：仅在加载非官方魔改 ROM 遇到自动建局异常，或想亲自操作 1994 原版标题/选人菜单进入战斗时临时开启。\n"
        "• 注意事项：开启「手动进局」后，主界面配置的角色、场地与多席位编排不会自动注入；开启时主界面常规开关右侧会显示黄色提醒，随时可点此关闭。"
    )
    tk.Label(
        card,
        text=desc_txt,
        font=FONT_SMALL,
        bg=CARD2,
        fg=MUTED,
        justify="left",
        anchor="w",
        padx=sx(12),
        pady=sx(9),
        wraplength=sx(600),
    ).pack(fill="x", pady=(sx(6), sx(4)))

    foot = tk.Frame(dlg, bg=HDR_BG, padx=sx(16), pady=sx(10))
    foot.pack(fill="x", side="bottom")

    def _apply_and_close() -> None:
        if debug_hitboxes_var is not None:
            debug_hitboxes_var.set(bool(local_debug_hb.get()))
        compat_manual_var.set(bool(local_manual.get()))
        if on_changed is not None:
            on_changed()
        dlg.destroy()

    def _reset_default() -> None:
        local_debug_hb.set(False)
        local_manual.set(False)

    tk.Button(
        foot,
        text=("Reset to Recommended (OFF)" if is_en else "恢复默认推荐（关闭）"),
        font=FONT_SMALL,
        bg="#243452",
        fg=FG,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=sx(10),
        pady=sx(5),
        cursor="hand2",
        command=_reset_default,
    ).pack(side="left")

    tk.Button(
        foot,
        text=("Save & Close" if is_en else "保存并关闭"),
        font=FONT_BOLD,
        bg=ACCENT,
        fg="white",
        activebackground="#1d4ed8",
        activeforeground="white",
        relief="flat",
        padx=sx(16),
        pady=sx(5),
        cursor="hand2",
        command=_apply_and_close,
    ).pack(side="right")

    tk.Button(
        foot,
        text=("Cancel" if is_en else "取消"),
        font=FONT_SMALL,
        bg="#2d3b54",
        fg=FG,
        relief="flat",
        padx=sx(12),
        pady=sx(5),
        cursor="hand2",
        command=dlg.destroy,
    ).pack(side="right", padx=(0, sx(8)))

    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    dlg.update_idletasks()
    sw = dlg.winfo_screenwidth()
    sh = dlg.winfo_screenheight()
    dw = min(sw - sx(60), max(sx(640), dlg.winfo_reqwidth() + sx(24)))
    dh = min(sh - sx(80), max(sx(320), dlg.winfo_reqheight() + sx(20)))
    try:
        px = parent.winfo_rootx() + (parent.winfo_width() - dw) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - dh) // 2
    except Exception:
        px, py = (sw - dw) // 2, (sh - dh) // 2
    dlg.geometry(f"{dw}x{dh}+{max(20, min(sw - dw - 20, px))}+{max(20, min(sh - dh - 40, py))}")
    return dlg
