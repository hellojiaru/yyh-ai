<div align="center">

# Yu Yu Hakusho: Makyō Tōitsusen — Deep RL Fighting AI (`yyh-ai v2.0.0`)

**The first publicly playable Reinforcement Learning AI + 4-Player Flexible Multiplayer + Procedural HD-2D Engine + Unified Mods Hub & Character Studio for the 1994 SEGA Mega Drive / Genesis classic *Yu Yu Hakusho: Makyō Tōitsusen* (Sunset Fighters)**
*All 11 Fighters · V2.4 Community-Clean 4-Tier 1v1 AI (`4f/8f/12f/16f`) · 1v3 Crowd Specialist (`87.9%` Blind Win Rate) · 1–4P Local Multiplayer & 4P FFA · Zero-Asset Procedural HD-2D · Unified Mods Hub · Character Studio (Zero-Modified-ROM Soft-Patch) · Bit-Exact 60fps Replays · Pure CPU*

[![Version](https://img.shields.io/badge/Release-v2.0.0-6366f1.svg)](https://github.com/hellojiaru/yyh-ai/releases/latest)
[![License: MIT](https://img.shields.io/badge/Launcher%20%26%20Studio-MIT-blue.svg)](#licensing--open-source-boundaries)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#3-step-quick-start-no-python-no-gpu-required)
[![HD-2D](https://img.shields.io/badge/Renderer-Procedural%20HD--2D%20OpenGL%203.3-ec4899.svg)](#-procedural-hd-2d-engine--zero-asset-ip-clean-architecture)
[![UI Language](https://img.shields.io/badge/UI-English%20%7C%20%E4%B8%AD%E6%96%87-38bdf8.svg)](#3-step-quick-start-no-python-no-gpu-required)
[![CPU Only](https://img.shields.io/badge/Inference-CPU%20~0.22ms%20%40%2060fps-22c55e.svg)](#fair-play-verification--technical-boundaries)
[![ROM Support](https://img.shields.io/badge/ROM-JP%20%7C%20Brazil%20%7C%20CN%20Verified-f59e0b.svg)](#rom-compatibility-no-rom-included)
[![Replay](https://img.shields.io/badge/Replay-60fps%200--Desync%20·%20~20KB-a855f7.svg)](#-bit-exact-60fps-local-replay-library-yyhrepgz)
[![QQ Group](https://img.shields.io/badge/QQ%20Group-958687155-12B7F5.svg)](#credits--contact)

**English** · [**简体中文**](README_CN.md) · [**Download Portable Bundle (v2.0.0)**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**What's New in v2.0.0**](#-whats-new-in-v200) · [**Character Studio & Mods**](#-unified-mods-hub--yyh-character-studio) · [**60fps Gameplay Videos**](#-gameplay-showcase-native-60fps-stereo-audio) · [**Human Hall of Fame**](#-human-challenger-hall-of-fame) · [**QQ Group: 958687155**](#credits--contact)

<br>

![YYH-AI v2.0.0 Native Desktop Launcher (English UI)](docs/images/launcher_en_screenshot.png)

*▲ Instant-launch (~0.2s) bilingual desktop launcher (`v2.0.0`, `中文 | EN` live toggle): **4 flexible match modes** (`1v1 / 2v2 / 1v3 / 4P FFA`) with 1-click Quick Scenario chips & independent per-seat Human / AI / ROM CPU assignment, **Multi-Controller Pairing & Keybinds** (dual keyboard + 1–4 gamepads), **Unified Mods Hub** (HD Packs / Character Mods / user-defined Subscriptions), **Built-in User Guide**, and **60fps Bit-Exact Replay Library***

</div>

---

## ✨ What's New in v2.0.0

[Watch the v2.0.0 gameplay demo (60 fps MP4)](https://github.com/hellojiaru/yyh-ai/releases/download/v2.0.0/yyh_v200_readme_demo_60fps.mp4)

`v2.0.0` is a ground-up evolution of `yyh-ai` into a complete, 100% copyright-clean modern arena for the 1994 classic:

### 1. New `V2.4` Community-Clean 4-Tier 1v1 AI (`V2.4S / V2.4A / V2.4B / V2.4C`)
- **Zero-Exploit Community Tournament Ruleset**: Trained natively with community-clean constraints — bans **Dash-B spam**, **instant post-move `22` exploits**, and **lane-trap throws** — while actively charging spirit, zoning at full screen (anti-statue), and confirming supers cleanly.
- **4 Human-Playable Reaction Tiers (`4f / 8f / 12f / 16f`)**: Dual-rate cadence keeps combos and guardstun crisp at `4f` while scaling neutral decision cadence cleanly across **Master (`V2.4S`, 4f)**, **Pro (`V2.4A`, 8f — Recommended)**, **Veteran (`V2.4B`, 12f)**, and **Casual (`V2.4C`, 16f)**, plus **4 fighting styles** and an optional **1v1 Single-Lane Mode** toggle.
- **Zero-PyTorch Pure-CPU ONNX Parity**: Compiled into `models/v24_duel.onnx` (`11.62 MB`, **`~0.22 ms/step`** on CPU via ONNX Runtime, max logit diff `< 7.1e-5` vs PyTorch).

### 2. Full 4-Player Local Multiplayer & Flexible Seat Roster (`1v1 / 2v2 / 1v3 / 4P FFA`)
- **Native SEGA Team Player 4P Hardware Emulation**: Mix any combination of **Human players**, **up to 4 independent neural AIs** (`V2.4S/A/B/C`, `V1.5 1v3 Spec`, `V1.6 No Dash-B Ban`), and **1994 ROM CPUs** (`SUPER / HARD / NORMAL / EASY`) on any seat (`1P`–`4P`) — including brand-new **4-Player Free-For-All (`4P FFA`)**!
- **1-Click Quick Scenario Chips**: Instantly load balanced lineups (`1P+AI vs 2AI`, `2P Co-op vs AI`, `1P+AI vs 1P+AI`, `4P Local 2v2`, `3 Humans vs Boss AI`, `4P Chaos FFA`, `4 AI Watch`, etc.).
- **Isolated Multi-Controller Pairing & Keybinds Hub**: Plug-and-play **dual keyboards** (`KB1: WASD+JKL+UIO` & `KB2: Arrows+Numpad 1-6`, zero key overlap) plus **1–4 XInput / DirectInput gamepads** (Xbox / PlayStation / Switch / USB arcade sticks) with smart auto-assignment or manual per-seat device pinning.

### 3. Unified Mods Hub & YYH Character Studio (`character_studio/`)
- **Unified 3-Tab Mods Hub (`🎨 HD Packs` · `⚔️ Character Mods` · `🌐 Subscriptions`)**:
  - **100% Clean Empty-Shell Architecture**: Ships with **zero bundled third-party IP artwork** and **zero hardcoded external mod URLs** (`mod_subscriptions` defaults to `[]`).
  - Users can import local `.zip` / `.yyhpack` / `.yyhchar` packages or subscribe to any trusted community feed (supports GameBanana game/category/mod URLs, standard JSON feeds, and direct archive links) with strict security guardrails (**HTTPS-only, 512 MB cap, MD5/SHA-256 verification, Zip-Slip protection, executable/script rejection, and Mega Drive ROM header blocking**).
- **YYH Character Studio (`character_studio/`) + Zero-Modified-ROM In-RAM Soft-Patch**:
  - Open-source browser IDE (`启动_角色工坊.bat` / `python character_studio/run_studio.py`) + OpenAPI REST Agent API (`character_studio/AGENT_API.md`) for designing **100% original Mega Drive fighters** (112×112 4bpp VDP sprites, 9-bit CRAM palettes, 181 hitboxes, parametric 68000 skills, and 32 KB Z80 voice banks; auto-seeds the 100% original demo character **`Azure Fang / 苍锋`** on first launch).
  - Exports copyright-free `.yyhchar` packages (zero ROM bytes). At launch, the engine verifies your legal official ROM (CRC32) and compiles an ephemeral `.yyhpatch` binary delta applied **strictly in volatile RAM** — **your original ROM on disk is never modified**.

### 4. Built-in Bilingual User Guide (`📖 User Guide`) & Upgraded Replay / HD-2D Engine
- **In-Launcher Help Center**: Covers 3-step onboarding, AI version breakdown, 2–4P multi-controller pairing, Mods Hub security, hotkeys, and troubleshooting in both English and Chinese.
- **4-Port Multi-Seat 0-Desync Replays & `F12` Screenshots**: Upgraded `.yyhrep.gz` replays record and reproduce full 4P FFA & multi-seat mixed Human/AI matches bit-exact in both Procedural HD-2D and classic BizHawk.

---

## 🎨 Procedural HD-2D Engine & Zero-Asset IP-Clean Architecture

While preserving 100% authentic 1994 Mega Drive physics, hitboxes, frame data, and stereo FM audio, the open-source **C11 + OpenGL 3.3 client ([`hd_client/`](hd_client/))** runs in both **live matches** and **replays** with **zero bundled ROMs and zero bundled IP derivative artwork**:

<div align="center">

![Built-in Procedural HD-2D vs Original 1994 Mega Drive Comparison](docs/images/hd2d_compare_screenshot.png)

*▲ Captured live at 60fps from OpenGL 3.3 (`1.09 ms/frame` total / `0.74 ms` GPU, ZERO external assets): Original 1994 320×192 MD (left) vs Built-in Procedural HD-2D (right — live VDP anti-dither `xBRZ-4x` parallax stage + `F6` Cel-4x sprites + procedural vector HUD & live-ROM synthesized 4× portraits + ground-locked soft shadows)*

</div>

- **Read-Only Atomic VDP Hook ([`hd_client/core_hook/yyh_vdp_export.c`](hd_client/core_hook/yyh_vdp_export.c))**: Captures active-display VDP layers directly to OpenGL 3.3 with zero upstream Genesis Plus GX patches and zero gameplay changes:
  - **Live Anti-Dither `xBRZ-4x` Parallax Stage Shader**: Dissolves 16-bit checkerboard/vertical-stripe dithering into clean high-resolution geometry directly from your loaded ROM.
  - **2-Pass 90s Cel-Anime Fighter Shader (`F6`, Zero Flicker)**: 5×5 alpha-aware `xBRZ-4x` + geometry-safe `Anime4K` line thinning & crisp hand-inked contours (press `F6` to toggle back to crisp pixels anytime).
  - **Procedural 2P & 4P (`1v1 / 2v2 / 1v3 / 4P FFA`) Vector HUD**: Live-ROM synthesized 4× Cel portraits, team color strips, KO dimming, red-HP super-ready flashing, per-seat AI version badges (`V2.4S` / `V2.4A` / `V1.5` / `V1.6`), ground-locked soft shadows (`F3`), and adaptive HDR bloom (`F2`).
  - **Pure Win64 DLL Architecture (Zero Custom `.exe`)**: `yyh_hd.dll` + `genesis_plus_gx_hd.dll` run inside official PSF-signed `runtime/pythonw.exe` — zero custom executables, zero console popups, IME-proof Win32 hardware key polling, and reproducible MSVC builds.

---

## 🧩 Unified Mods Hub & YYH Character Studio

- **HD Texture Packs ([`hd_packs/README.md`](hd_packs/README.md))**: Optionally import community L3 stage/portrait or L4 fighter `.zip` packs; any omitted asset falls back automatically to Built-in Procedural HD-2D (`F7` toggles loaded L4 fighter packs live).
- **Character Mods ([`char_mods/README.md`](char_mods/README.md))**: Import original `.yyhchar` fighters via **Mods Hub**; mounted strictly as in-RAM `.yyhpatch` deltas against a verified official ROM.
- **Character Studio ([`character_studio/AGENT_API.md`](character_studio/AGENT_API.md))**: Launch via `启动_角色工坊.bat` (or inside **Mods Hub → Character Studio**) to author sprites, palettes, animations, hitboxes, 68000 parametric skills, and Z80 voice banks visually or programmatically via REST API.
- **IP Compliance & Architecture Spec**: Full legal/architectural guidelines are documented transparently in [`docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md`](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md).

---

## 🎬 Gameplay Showcase (Native 60fps Stereo Audio)

> Every clip is captured directly from the real Sega Mega Drive engine at **native 60fps with original stereo audio**, zero cuts, and zero speedup. Pixel-art HUD badges appear above every AI-controlled fighter's health bar. **Hit play right here in your browser (unmute for authentic MD stereo audio)!**

### 1. 1v3 vs Three Max-Difficulty Super CPUs (`V5.0` / `V1.5` Crowd Specialist)

**▶ Match 1: Genkai (`V5.0`) 1v3 Sweep (45.9s)** — vs Yusuke + Elder Toguro + Genkai · **3/3 KOs (92 HP left)** · 4 Supers · 8 AOE cleaves · 167 active spirit charge

https://github.com/user-attachments/assets/9d81902d-f67c-48ca-b12d-3d0b54f30727

<details>
<summary><b>▶ Expand Match 2: Kurama (<code>V5.0</code>) 1v3 Lane Control (56.0s · 3/3 KOs, 68 HP left · 4 Supers · 8 AOE cleaves)</b></summary>

https://github.com/user-attachments/assets/5f44f0cd-7f59-4b88-af58-480e153617d1

</details>

### 2. 1v1 Cross-Style Showdown (`V6.4` / `V1.6` 4-Style Mastery League)

**▶ Match 1: Yusuke (Rushdown) vs Younger Toguro (Counter) (34.1s)** — **0-HP clutch KO!** **5 Supers landed (166 dmg)** · 64-dmg peak combo

https://github.com/user-attachments/assets/89a8f574-3963-4d78-ba7b-18bf5d1386dc

<details>
<summary><b>▶ Expand Match 2: Chu (Zoning) vs Kuwabara (Counter) (36.2s · 1-HP miracle comeback KO · 2 Supers landed)</b></summary>

https://github.com/user-attachments/assets/62f12499-f2a2-4044-bb48-4f73c8541dc8

</details>

---

## 📼 Bit-Exact 60fps Local Replay Library (`.yyhrep.gz`)

<div align="center">

![Local Replay Library](docs/images/replay_library_en_screenshot.png)

*▲ Built-in Local Replay Library: ~13–35 KB per full match, star favorites, double-click for instant 60fps stereo playback (in HD-2D or classic BizHawk, zero AI load), one-click file reveal for sharing or bug reports*

</div>

- **Automatic & Ultra-Light**: Every match longer than 3 seconds (across `1v1`, `2v2`, `1v3`, and `4P FFA`) is saved locally to `replays/` (~**13–35 KB** per match, rolling 200-match history; starred replays in `replays/starred/` are kept forever).
- **100% Local & Zero Telemetry**: Replays never leave your PC automatically. Attach any ~20 KB `.yyhrep.gz` to a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) for instant frame-exact diagnosis (includes 60Hz input stream + 15Hz AI Top-3 decision trace).

---

## 3-Step Quick Start (No Python, No GPU Required)

1. **Download & Extract**: Grab **`YYH-AI-v2.0.0-Windows-x64.zip`** from [**Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) and extract the entire archive to a normal folder (**0 custom `.exe`, 0 ROMs, 0 savestates, 0 bundled IP art packs**).
2. **Launch & Select Your ROM (Once)**: Double-click **`Launch_YYH_AI.bat`** (English) or **`运行启动器.bat`** (Chinese) — switch **`中文 | EN`** live anytime in the top-right corner. Click **Select / Change ROM** to point to your own legal `.md / .bin / .gen / .smd / .zip` copy. First launch generates local instant-entry cache once (~2–4s); every match afterward launches in **< 1 second**.
3. **Pick a Mode, Controls & Fight**: Choose `1v1` / `2v2` / `1v3` / `4P FFA` (or click a 1-click **Quick** preset), configure 1–4 keyboards/gamepads in **Controller Pairing & Keybinds**, optionally import community packs in **Mods Hub**, and hit **`▶ Start Battle`**!

<div align="center">

![Built-in Gamepad Remapper & Live Tester](docs/images/gamepad_dialog_en_screenshot.png)

*▲ Built-in Controller Pairing & Live Input Tester: plug-and-play dual keyboard + 1–4 XInput/DirectInput gamepads with instant remapping*

</div>

**In-Match Hotkeys**: `F1` Live HD-2D / CRT / Raw · `F2` Bloom · `F3` Soft Shadows · `F4` HD HUD · `F5` Instant Rematch · `F6` Cel-4x / Pixel Sprites · `F7` Toggle L4 Fighter Packs · `F9` Random Opponent & Stage · `F10` Hide Bottom OSD · `F11` Toggle AI Takeover · `F12` Screenshot · `Alt+Enter` Fullscreen.

---

## ROM Compatibility (No ROM Included)

This repository and its releases **do not include or link to any copyrighted ROM files**. Bring your own legally owned copy:

| Status | ROM Version | Size | CRC32 | Verification |
| :---: | :--- | :---: | :---: | :--- |
| 🟢 **Verified** | **Japan Original** (1994 SEGA · No-Intro: `Yu Yu Hakusho - Makyou Toitsusen (Japan)`) | `3,145,728 B` | `71CEAC6F` | **100% Native Parity** (Official Hall of Fame · 60Hz NTSC · Character Mod Soft-Patch Certified) |
| 🟢 **Verified** | **Brazil Official *Sunset Fighters*** (1999 Tec Toy · No-Intro: `Yuu Yuu Hakusho - Sunset Fighters (Brazil)`) | `3,145,728 B` | `FE3FB8EE` | **100% Combat Engine Parity** (0-byte diff across 2.25 MB combat engine · 60Hz NTSC · Character Mod Certified) |
| 🟢 **Verified** | **Simplified Chinese (SimuTianxia 2002)** (`.smd` auto de-interleaved) | `3,145,728 B` | `3AFFA6CC` | **100% Native Parity** (0-byte diff across 2.32 MB combat engine · JP↔CN cross-ROM replays bit-exact) |
| 🟡 **Compatible** | Fan English translations / other ROM hacks | — | — | Playable directly (use **Advanced → Manual Entry** if a hack alters intro menus; Character Mods require a 🟢 Verified base ROM) |

---

## AI Roster & Verified Benchmarks

### AI Engines Available in `v2.0.0`
| HUD Badge | Role | Key Characteristics |
| :---: | :--- | :--- |
| **`V2.4S` / `V2.4A` / `V2.4B` / `V2.4C`** | **1v1 Community-Clean AI (New in v2.0)** | Bans Dash-B spam, instant `22`, and lane-trap throws · 4 reaction speeds (`4f / 8f / 12f / 16f`) · 4 styles · optional Single-Lane mode · `~0.22 ms/step` CPU ONNX |
| **`V1.5`** *(core `V5.0`)* | **Multi-Target Crowd Specialist** | Standalone 6M-param attention architecture built for `1v3`, `2v2`, and `4P FFA` |
| **`V1.6`** *(core `V6.4`)* | **Unrestricted 4-Style 1v1 AI** | Allows full legacy Dash-B pressure across 4 distinct personas (Rushdown / Zoning / Trickster / Counter) |
| **`CP`** | **1994 Original ROM CPU** | Native built-in game CPU (`SUPER / HARD / NORMAL / EASY`) |

### Verified Dual-Blind Benchmarks (Genesis Plus GX Engine)
- **1v3 Super CPU (`V5.0` / `V1.5`, Unseen Matchups)**: **`145/165 (87.9%)`** unseen matchups | **`136/165 (82.4%)`** unseen seeds (100% sweeps by Kurama `30/30` and Jin `30/30`).
- **1v2 Super CPU (`V5.0` / `V1.5`, Unseen Matchups)**: **`55/55 (100.0%)`** unseen matchups | **`95/99 (96.0%)`** unseen seeds.
- **1v1 Super CPU Survival**: **`V3.3`** `33/33` sweeps (`363/363` rounds, `100.0%`); **`V6.4` / `V1.6`** `11/11` all-roster sweeps (`121/121` rounds, `100.0%`, `97.5%` KO rate vs V3.3).

---

## Fair-Play Verification & Technical Boundaries

All emulator interface code ([`lua/play_vs_ai.lua`](lua/play_vs_ai.lua), [`lua/bootstrap_states.lua`](lua/bootstrap_states.lua), and [`hd_client/`](hd_client/)) is **100% open-source** for independent audit:
1. **Zero In-Combat Memory Cheats**: Never modifies HP, spirit, positions, stun, hitboxes, invulnerability, or frame data during combat.
2. **100% Legal 6-Button Pad Input**: Controls fighters exclusively through standard Sega 6-button joypad states.
3. **Fixed Decision Cadence (`4f`–`16f`)**: Decisions occur every 4 frames (`~66.7ms`) at peak (or `8f/12f/16f` in neutral for `V2.4A/B/C`) — never 1-frame input-reading scripts.
4. **Honest Technical Disclosure**: Reads public 68000 RAM battle state (RAM-state RL rather than raw-pixel CNN); match-builder bytes are written solely at match init to skip menus and lock 4P team/port slots; pure CPU ONNX inference runs at **`~0.22–0.81 ms/step`**.

---

## 🏆 Human Challenger Hall of Fame

> Max-difficulty CPU is still 1994 logic. **How does `yyh-ai` hold up against real Fightcade & tournament legends?** Come test yourself against `V2.4S` or `V1.6`!

| Challenger ID | Main Character | AI Tier (Badge) | FT10 Score (Human : AI) | Video & Replay Proof |
| :--- | :---: | :---: | :---: | :--- |
| *First Hall of Fame spot is open!* | — | `V2.4S` Master / `V1.6` | — | [Submit a `[Hall of Fame]` Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**FT10 Rules**: 1v1 vs `V2.4S` or `V1.6` on a 🟢 Verified ROM (`Japan 71CEAC6F`, `Brazil FE3FB8EE`, or `CN 3AFFA6CC`) at 60fps (HD-2D or BizHawk both eligible) with the top AI pixel badge visible (`F10` may hide bottom OSD); no tournament-banned freeze glitches; submit a YouTube / Bilibili link (plus optional `.yyhrep.gz` replays!) via a `[Hall of Fame]` Issue.

---

## Streaming, Video & Community Tournament License

Streamers, YouTubers, Bilibili creators, and FGC tournament organizers are **100% free** to play, stream, record, host human-vs-AI bounties, and create content with `yyh-ai` with zero prior approval — simply credit `github.com/hellojiaru/yyh-ai`. Commercial resale or bundling with copyrighted ROMs is strictly prohibited.

---

## Licensing & Open-Source Boundaries

| Component | License | Notes |
| :--- | :---: | :--- |
| Launcher, Multi-Seat Runtime, Mods Subscription Engine, Lua Bridge, Bootstrapper, Docs | **MIT License** | Fully open-source in this repository |
| Procedural HD-2D & 4P OpenGL 3.3 Client ([`hd_client/src/`](hd_client/src/)) | **MIT License** | Pure C11 source published for full audit & reproducible builds |
| YYH Character Studio & In-RAM Mod Compiler ([`character_studio/`](character_studio/)) | **MIT License** | 100% original web IDE, Agent API & parametric 68K engine |
| Genesis Plus GX Core DLL & Read-Only VDP Hook ([`hd_client/core_hook/`](hd_client/core_hook/)) | **Genesis Plus GX Non-Commercial** | Unmodified upstream (`51348f6`) + 48-line read-only export hook; see [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| Standalone Inference Runtime (`core/yyh_infer.py`) & Actor-only ONNX Weights | **Free Community Non-Commercial** | Distributed via Releases; free for play, streaming, research, and events |
| Bundled [BizHawk 2.11.1](https://github.com/TASEmulators/BizHawk), SDL2, stb, Python 3.12, NumPy, Pillow, ONNX Runtime | **MIT / zlib / BSD / PSF / HPND** | Full notices in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| RL Training Framework & Reward Engineering | **Closed / Proprietary** | Private research codebase |
| Commercial Game ROMs / Savestates / Third-Party IP Art Packs | **Not Included** | Copyright 1994 Treasure / SEGA / Yoshihiro Togashi / Shueisha; see [IP Compliance Guide](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md) |

---

## Credits & Contact

- Endless respect to **Treasure / SEGA** for creating a 1994 masterpiece ahead of its time, and to the global *Yu Yu Hakusho* / *Sunset Fighters* community on Fightcade, Youju, Bilibili, and Treasure Fighters.
- Powered by [**Genesis Plus GX**](https://github.com/ekeeke/Genesis-Plus-GX), [**SDL2**](https://www.libsdl.org/), [**stb**](https://github.com/nothings/stb), [**BizHawk**](https://github.com/TASEmulators/BizHawk), [**ONNX Runtime**](https://github.com/microsoft/onnxruntime), and [**Pillow**](https://python-pillow.org/).
- **Creator**: **暴走的回车 | Runaway Enter Key** — [Bilibili](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **Community QQ Group (CN)**: **幽游白书MD开源技术交流群** (`958687155`) — AI matchups, replay sharing, Character Studio & open-source tech discussion (strictly no commercial ROM sharing).
- **Bug Reports / Match Replays / Challenges**: Open a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)!
