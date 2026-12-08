<div align="center">

# Yu Yu Hakusho: Makyō Tōitsusen — Deep RL Fighting AI (`yyh-ai v3.0.5`)

**The first publicly playable Reinforcement Learning AI + Live 60fps GGPO Rollback Netplay + Unified Electron 3.0 Desktop Client + 3 Embedded AI Mod Studios (Character / HD / Stage) for the 1994 SEGA Mega Drive / Genesis classic *Yu Yu Hakusho: Makyō Tōitsusen* (Sunset Fighters)**
*All 11 Fighters · V3.0 In-Round Adaptive 4-Tier Clean AI (`4f/8f/12f/16f`) · Live 60fps Rollback Netplay (`lobby.yyh-ai.com`) · 1994 Vanilla Menu AI Takeover & OSD · Character / HD / Stage Studios + 1-Click Agent Prompts · Ed25519 Signed Delta Auto-Updater (`updates.yyh-ai.com`) · Pure CPU*

[![Website](https://img.shields.io/badge/Official%20Site-yyh--ai.com-22e6ff.svg)](https://yyh-ai.com)
[![Version](https://img.shields.io/badge/Release-v3.0.5-6366f1.svg)](https://github.com/hellojiaru/yyh-ai/releases/latest)
[![License](https://img.shields.io/badge/License-Source--Available%20NC-orange.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#3-step-quick-start-no-python-no-gpu-required)
[![HD-2D](https://img.shields.io/badge/Renderer-Procedural%20HD--2D%20OpenGL%203.3-ec4899.svg)](#-procedural-hd-2d-engine--zero-asset-ip-clean-architecture)
[![UI Language](https://img.shields.io/badge/UI-English%20%7C%20%E4%B8%AD%E6%96%87-38bdf8.svg)](#3-step-quick-start-no-python-no-gpu-required)
[![CPU Only](https://img.shields.io/badge/Inference-CPU%20~0.33ms%20%40%2060fps-22c55e.svg)](#fair-play-verification--technical-boundaries)
[![ROM Support](https://img.shields.io/badge/ROM-JP%20%7C%20Brazil%20%7C%20CN%20Verified-f59e0b.svg)](#rom-compatibility-no-rom-included)
[![QQ Group](https://img.shields.io/badge/QQ%20Group-958687155-12B7F5.svg)](#credits--contact)

**English** · [**简体中文**](README_CN.md) · [**Official Site (yyh-ai.com)**](https://yyh-ai.com/#download) · [**Download Portable Bundle (v3.0.5)**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**What's New in v3.0.5**](#-whats-new-in-v305) · [**3 Mod Studios**](#-unified-mods-hub--yyh-character-studio) · [**60fps Gameplay Videos**](#-gameplay-showcase-native-60fps-stereo-audio) · [**Human Hall of Fame**](#-human-challenger-hall-of-fame) · [**QQ Group: 958687155**](#credits--contact)

<br>

![YYH-AI Native Desktop Launcher (English UI)](docs/images/launcher_en_screenshot.png)

*▲ Instant-launch (~0.2s) bilingual desktop launcher (`中文 | EN` live toggle): **4 flexible match modes** (`1v1 / 2v2 / 1v3 / 4P FFA`) with 1-click Quick Scenario chips & independent per-seat Human / AI / ROM CPU assignment, **Multi-Controller Pairing & Live Hot-Reload Keybinds** (dual keyboard + 1–4 gamepads), **Unified Mods Hub**, **Built-in User Guide**, and **60fps Bit-Exact Replay Library***

</div>

---

## ✨ What's New in v3.0.5

> **Official Site**: [https://yyh-ai.com](https://yyh-ai.com) · **Public Rollback Lobby**: `https://lobby.yyh-ai.com` (`relay-hk.yyh-ai.com:19991`) · **Delta Update CDN**: `https://updates.yyh-ai.com`

> **v3.0.5 Full-Stack Stability Release — Community Mod Subscription Download Fix + Bulletproof `.bat` Launchers** (cumulative over `v3.0.0`–`v3.0.4`):
> - **Fixed 1-Click Community Mod Subscription Download & Install**: Fixed the `download_and_inspect_mod_archive` kwarg/return-tuple mismatch in `scripts/launcher_api.py` (which caused GameBanana 1-click installs to fail silently), added `job_id`-based live MB progress bar + MD5/SHA-256 verification + automatic enabling & temp-file cleanup for all 3 mod types (`hd_pack` / `char_mod` / `stage_mod`), and verified end-to-end against live GameBanana 46.3 MB HD-2D Pack v2.
> - **Bulletproof `.bat` Launchers & Clean 2-Entry Zero-Tkinter Package**: Pure 7-bit ASCII + strict Windows `CRLF (\r\n)` launchers (`运行启动器.bat` & `Launch_YYH_AI.bat`), 6,600+ lines of obsolete Tk code & `runtime/tcl/` purged, and automatic cleanup of the 5 legacy `.bat` files on OTA upgrade.
> - **Includes All `v3.0.2` & `v3.0.1` Netplay Fixes**: Bit-exact 6-button `gamepad[]`/`teamplayer[]`/YM2612 rollback persistence in `genesis_plus_gx_hd.dll` (`5,254/5,254` frames bit-exact), 2.5s visual disconnect/desync notice banner, ACK-driven 512-frame GGPO gap recovery, and persistent Ed25519 sessions.

`v3.0` is our flagship generational milestone: **V3.0 In-Round Adaptive RL AI, the unified Electron 3.0 Desktop Client, live 60fps Zero-ROM GGPO Rollback Netplay, 3 Embedded AI Mod Studios (Character / HD / Stage), full 1994 Vanilla Menu AI Takeover + OSD, and Ed25519-signed incremental auto-updates**:

### 1. New `V3.0` In-Round Adaptive 4-Tier Clean AI (`V3.0S / V3.0A / V3.0B / V3.0C`)
- **16-Dim In-Round Tactical Memory (`InRoundAdaptTracker` + Adapt-FiLM / Adapt-LoRA)**: Adapts live within a single round against repeated throws, projectile/trap spam, anti-air traps, and guard stalemates using purely human-observable frame state, with instant off-lane recovery and self-healing Single-Lane rules;
- **Pure-CPU ONNX Parity (`models/v30_duel.onnx`, `11.76 MB`)**: `~0.33 ms/step` on CPU via ONNX Runtime with `2.59e-4` max logit diff across all 352 combinations vs PyTorch and `0.00e+00` bit-exact `InRoundAdaptTracker` parity in `core/yyh_infer.py`.

### 2. Unified Electron 3.0 Desktop Client & 3 Embedded AI Mod Studios (with `.agents/skills/`)
- **100% Copyright-Clean Vanilla ROM Pixel Default + Instant HD Hot-Swap**: Decodes authentic 1994 portraits and 8 dual-plane stages directly from your local ROM on the fly, hot-swapping seamlessly to any enabled community HD pack without restarting;
- **3 Lazy-Loaded Isolated Studios**: **Character Studio v2.0** (`character_studio/`, ships 100% original sample fighters `azure_fang`, `crimson_fist`, `cen_xian`, `lu_zhao` + 13 KB pure-JSON skill mods), **HD Pack Studio v1.1** (`hd_studio/`), and **Stage Studio v1.0** (`stage_studio/`, 2048×1024 dual-plane stages, 60fps OpenGL weather shaders, 68000 WRAM gimmicks & looping WAV BGM) — plus 1-click **Copy Agent Prompt** backed by bundled `.agents/skills/` playbooks.

### 3. Live 60fps GGPO Rollback Netplay Lobby (Zero-ROM · Passwordless Ed25519)
- Pre-configured for **`https://lobby.yyh-ai.com`** + Hong Kong BGP UDP relay **`relay-hk.yyh-ai.com:19991`** (exchanges controller bytes only — zero ROM transfer);
- Features **1v1 Official Ranked (FT2 + V3.0 AI Warmup while queuing)**, **Custom Rooms** (public/passworded, SHA-256 Mod manifest handshake & spectating), dual-client WRAM consensus Elo settlement, and independent client visual decoupling (mix raw pixels and external HD packs with 0 desync).

### 4. 1994 Vanilla Menu AI Takeover + L4 GPU Alt-Palette Remap + Ed25519 Delta Updater
- **Direct `🕹 Vanilla Menu` Entry + Translucent Top OSD**: Boot straight into the 1994 title menu with HD packs, Mods, and automatic V3.0/V1.5 AI takeover on CPU slots (never hijacks Training dummy; press `F11` anytime to toggle); fixes 2v2 Tag team uniforms and multi-match L4 GPU palette remapping;
- **Ed25519-Signed Two-Tier Delta Auto-Updater**: Click `v3.0.5` in the titlebar to check `https://updates.yyh-ai.com` (with automatic GitHub Releases fallback) — routine updates download only `~1–3 MB` with HTTP Range resume, SHA-256 verification, atomic rollback, and strict user-data protection.

---

## ✨ What's New in v2.1.0 (Previous Release)

[Watch the v2.1.0 gameplay demo (60 fps MP4)](https://github.com/hellojiaru/yyh-ai/releases/download/v2.1.0/yyh_w4_readme_demo_60fps.mp4) · [Full Chinese showcase on Bilibili](https://www.bilibili.com/video/BV1TLkYz8Erz/)

Building on the 100% copyright-clean empty-shell foundation of `v2.0.0`, `v2.1.0` delivers a major leap across **AI strength, YYH Character Studio v2.0, live HD-2D hardware hitbox debugging & hot-reload controls**, and transitions the entire project under a **unified Non-Commercial Source-Available license ([`LICENSE`](LICENSE))**:

### 1. New `V2.7` Anti-Zoner & 3-Range Trap Mastery 4-Tier 1v1 AI (`V2.7S / V2.7A / V2.7B / V2.7C`)
- **Anti-Human-Exploit & Anti-Zoner Mastery**: Strictly honors the community-clean ruleset (bans **Dash-B spam**, **instant post-move `22`**, and **lane-trap throws**) while mastering projectile gauntlets and Kuwabara's 3-range Dimension Sword traps — achieving **`100.0%` win rate across all 6 human-stress archetypes** (lane-jump thrower, whiff-bait anti-air, super-bait punisher, corner poke zoner, bullet-hell zoner, and range-trap master) and **`90.9%–100.0%`** across dual-lane & single-lane anti-zoner gauntlets!
- **Native 68000 Dizzy Mash + Kuwabara Close Dimension Sword + 4 Emergent Niches**:
  - Implements ROM-verified (`0x01A28E`) human-paced dizzy-shake mashing scaled authentically across all 4 tiers (`V2.7S` ~30Hz / `V2.7A` ~20Hz / `V2.7B` ~12Hz / `V2.7C` ~7.5Hz);
  - Adds Kuwabara's close-range Dimension Sword (`28+C`) with 100% action-table parity in standalone `core/yyh_infer.py`;
  - Pure-win emergent 4-niche personas across **Master (`V2.7S`, 4f)**, **Pro (`V2.7A`, 8f — Recommended)**, **Veteran (`V2.7B`, 12f)**, and **Casual (`V2.7C`, 16f)**, plus optional **1v1 Single-Lane Mode**.
- **Zero-PyTorch Pure-CPU ONNX Parity**: Compiled into Actor-only `models/v27_duel.onnx` (`11.62 MB`, **`~0.24 ms/step`** on CPU via ONNX Runtime, max logit diff `1.58e-4` across all 352 role × style × cadence × lane combinations vs PyTorch).

### 2. YYH Character Studio v2.0 & Unified Non-Commercial Source-Available License
- **Dual Authoring Workflows (100% Original Fighters + Zero-ROM-Asset Vanilla Fighter Skill Mods)**:
  - New pure in-RAM vanilla decoder & shared-entry trampoline isolation ([`vanilla_decoder.py`](character_studio/vanilla_decoder.py) / [`native_skills.py`](character_studio/native_skills.py)) enabling deep skill overhauls for all 11 official fighters (`hybrid` / `vanilla` / `replace`) with **zero original ROM sprites or ROM bytes written to disk**;
  - New **Skill-Forge 68000 Declarative Script Engine + 5-Rule Hardware Static Linter ([`skill_forge.py`](character_studio/skill_forge.py))**: build projectile reflection (Spirit Mirror Reflect), hold-to-charge guard-grinding beams & beam clashes (`hold_charge_beam`), multi-slot non-conflicting VRAM barrages, full-screen time-stop supers, counter stances, hit-confirm follow-ups, teleport-behind, and armor/attack buffs without hand-writing 68000 assembly;
  - New **ROM-Calibrated `0x01EB40` Hitbox Auto-Fit, Vanilla Body-Size Rulers (`63px / 71px / 80px`), Anti-Shrink Audit & Whole-Character Rescale ([`quality_tools.py`](character_studio/quality_tools.py))**, **AI Concept-Art Importer Preset (`ai_concept`)**, **8-Slot FX Symmetry Packing (`h_mirror` / `hv_quad` saving up to 75% VRAM tiles, [`fx_builder.py`](character_studio/fx_builder.py))**, **Snapshot-Isolated Dual-Mod BizHawk Testing ([`bizhawk_harness.py`](character_studio/bizhawk_harness.py))**, **Pure-RAM 60fps Stereo MP4 Showcase Recorder ([`video_recorder.py`](character_studio/video_recorder.py))**, and OpenAPI v2.0 Python SDK ([`studio_client.py`](character_studio/studio_client.py));
  - Ships with **two 100% original copyright-free sample fighters**: **`Azure Fang / 苍锋`** (`azure_fang.yyhchar`) and **`Crimson Fist / 赤炎拳圣`** (`crimson_fist.yyhchar`).
- **Unified Project-Wide Non-Commercial Source-Available License (Protecting the Community Ecosystem)**:
  - Starting after commit `76e73f0` (`v2.1.0+`), the entire `yyh-ai` project (launcher, HD-2D C11 client `hd_client/src/`, Lua bridge, `character_studio/`, standalone inference runtime, and ONNX weights) is governed by one unified **[`LICENSE`](LICENSE) (`YYH-AI Non-Commercial Source-Available License v1.0`)**: 100% free and source-visible for personal non-commercial play, independent auditing, streaming, video creation, free community tournaments, and original Mod creation (with **100% creator ownership** of original `.yyhchar` / `.yyhpatch` / `.yyhpack` / `.yyhrep.gz` outputs), while strictly prohibiting commercial use, third-party platform/lobby/box bundling, cloud hosting (SaaS), and rebranded redistribution.
  - `hd_client/core_hook/` continues to follow the upstream **Genesis Plus GX Non-Commercial Open-Source License**; historical `v1.0.0`–`v2.0.0` snapshots (up to `76e73f0`) remain under their originally shipped licenses (AI weights have always been non-commercial).

### 3. Live 68000 Hardware Hitbox Debug (`F10`), Hot-Reload Controls & 4P Multi-Mod Polish
- **Real-Time 68000 Hardware Hitboxes (`F10` / `⚙ Advanced`)**: Calibrated directly against 1994 ROM assembly (`0x01EBA4`), press **`F10`** anytime during live HD-2D matches or replays (`H` in classic BizHawk) to toggle real-time Attack (`ATK`), Guard (`GRD`), Hurt (`HRT`), and Push (`PSH`) boxes for all fighters and projectiles;
- **Live Controls Hot-Reload**: Edit keyboard or gamepad bindings mid-match in **Controller Pairing & Keybinds** and click **Save & Apply** to apply immediately without restarting the battle window;
- **Multi-Slot Concurrent Character Mods + Custom UTF-8 Mod HUD Names + Distinct 4P Duplicate Palettes**: Supports custom Chinese/English Mod fighter names on the HD HUD, distinct high-contrast palettes for duplicate characters across all 4 ports, and improved child-projectile protection for L4 HD fighter packs.

---

## 🎨 Procedural HD-2D Engine & Zero-Asset IP-Clean Architecture

While preserving 100% authentic 1994 Mega Drive physics, hitboxes, frame data, and stereo FM audio, the source-available **C11 + OpenGL 3.3 client ([`hd_client/`](hd_client/))** runs in both **live matches** and **replays** with **zero bundled ROMs and zero bundled IP derivative artwork**:

<div align="center">

![Built-in Procedural HD-2D vs Original 1994 Mega Drive Comparison](docs/images/hd2d_compare_screenshot.png)

*▲ Captured live at 60fps from OpenGL 3.3 (`1.09 ms/frame` total / `0.74 ms` GPU, ZERO external assets): Original 1994 320×192 MD (left) vs Built-in Procedural HD-2D (right — live VDP anti-dither `xBRZ-4x` parallax stage + `F6` Cel-4x sprites + procedural vector HUD & live-ROM synthesized 4× portraits + ground-locked soft shadows)*

</div>

- **Read-Only Atomic VDP Hook ([`hd_client/core_hook/yyh_vdp_export.c`](hd_client/core_hook/yyh_vdp_export.c))**: Captures active-display VDP layers directly to OpenGL 3.3 with zero upstream Genesis Plus GX patches and zero gameplay changes:
  - **Live Anti-Dither `xBRZ-4x` Parallax Stage Shader**: Dissolves 16-bit checkerboard/vertical-stripe dithering into clean high-resolution geometry directly from your loaded ROM.
  - **2-Pass 90s Cel-Anime Fighter Shader (`F6`, Zero Flicker)**: 5×5 alpha-aware `xBRZ-4x` + geometry-safe `Anime4K` line thinning & crisp hand-inked contours (press `F6` to toggle back to crisp pixels anytime).
  - **Procedural 2P & 4P (`1v1 / 2v2 / 1v3 / 4P FFA`) Vector HUD**: Live-ROM synthesized 4× Cel portraits, UTF-8 custom Mod HUD names, team color strips, KO dimming, red-HP super-ready flashing, per-seat AI version badges (`V2.7S` / `V2.7A` / `V1.5` / `V1.6`), ground-locked soft shadows (`F3`), adaptive HDR bloom (`F2`), and real-time 68000 hardware hitboxes (`F10`).
  - **Pure Win64 DLL Architecture (Zero Custom `.exe`)**: `yyh_hd.dll` + `genesis_plus_gx_hd.dll` run inside official PSF-signed `runtime/pythonw.exe` — zero custom executables, zero console popups, IME-proof Win32 hardware key polling, and reproducible MSVC builds.

---

## 🧩 Unified Mods Hub & YYH Character Studio

- **HD Texture Packs ([`hd_packs/README.md`](hd_packs/README.md))**: Optionally import community L3 stage/portrait or L4 fighter `.zip` packs; any omitted asset falls back automatically to Built-in Procedural HD-2D (`F7` toggles loaded L4 fighter packs live).
- **Character Mods ([`char_mods/README.md`](char_mods/README.md))**: Import original `.yyhchar` fighters or zero-ROM-asset vanilla skill mods via **Mods Hub**; mounted strictly as volatile in-RAM `.yyhpatch` deltas against a verified official ROM.
- **3 Embedded Mod Studios (Character / HD / Stage)**: Lazy-launch directly from the Electron 3.0 left rail to author original fighters, 13 KB pure-JSON vanilla skill mods, L4 HD texture packs, and 2048×1024 dual-plane weather/gimmick stages visually or programmatically via REST API & bundled `.agents/skills`.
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

*▲ Built-in Local Replay Library: ~13–35 KB per full match, star favorites, double-click for instant 60fps stereo playback (in HD-2D with live `F10` hitboxes or classic BizHawk, zero AI load), one-click file reveal for sharing or bug reports*

</div>

- **Automatic & Ultra-Light**: Every match longer than 3 seconds (across `1v1`, `2v2`, `1v3`, and `4P FFA`) is saved locally to `replays/` (~**13–35 KB** per match, rolling 200-match history; starred replays in `replays/starred/` are kept forever).
- **100% Local & Zero Telemetry**: Replays never leave your PC automatically. Attach any ~20 KB `.yyhrep.gz` to a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) for instant frame-exact diagnosis (includes 60Hz input stream + 15Hz AI Top-3 decision trace).

---

## 3-Step Quick Start (No Python, No GPU Required)

1. **Download & Extract**: Grab **`YYH-AI-v3.0.5-Windows-x64.zip`** from [**yyh-ai.com**](https://yyh-ai.com/#download) or [**GitHub Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) and extract the entire archive to a normal folder (**0 custom `.exe`, 0 ROMs, 0 savestates, 0 bundled IP art packs**).
2. **Launch & Select Your ROM (Once)**: Double-click **`Launch_YYH_AI.bat`** (English) or **`运行启动器.bat`** (Chinese) — switch **`中文 | EN`** live anytime in the top-right corner. Click **Select / Change ROM** to point to your own legal `.md / .bin / .gen / .smd / .zip` copy. First launch generates local instant-entry cache once (~2–4s); every match afterward launches in **< 1 second**.
3. **Pick a Mode, Controls & Fight**: Choose `1v1` / `2v2` / `1v3` / `4P FFA` (or click a 1-click **Quick** preset), configure 1–4 keyboards/gamepads in **Controller Pairing & Keybinds** (supports mid-match hot-reload), optionally import community packs in **Mods Hub**, and hit **`▶ Start Battle`**!

<div align="center">

![Built-in Gamepad Remapper & Live Tester](docs/images/gamepad_dialog_en_screenshot.png)

*▲ Built-in Controller Pairing & Live Input Tester: plug-and-play dual keyboard + 1–4 XInput/DirectInput gamepads with instant remapping & mid-match hot-reload*

</div>

**In-Match Hotkeys**: `F1` Live HD-2D / CRT / Raw · `F2` Bloom · `F3` Soft Shadows · `F4` HD HUD · `F5` Instant Rematch · `F6` Cel-4x / Pixel Sprites · `F7` Toggle L4 Fighter Packs · `F9` Random Opponent & Stage · `F10` Live 68000 Hardware Hitboxes (`H` in BizHawk) · `F11` Toggle AI Takeover · `F12` Screenshot · `Alt+Enter` Fullscreen.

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

### AI Engines Available in `v3.0.2`
| HUD Badge | Role | Key Characteristics |
| :---: | :--- | :--- |
| **`V3.0S` / `V3.0A` / `V3.0B` / `V3.0C`** | **Flagship In-Round Adaptive Clean 1v1 AI (New in v3.0)** | 16-dim in-round tactical memory ("Three-Strikes" adaptation) · Bans Dash-B spam, instant `22`, and lane-trap throws · Self-healing Single-Lane · Native dizzy mash · `~0.33 ms/step` CPU ONNX |
| **`V1.5`** *(core `V5.0`)* | **Multi-Target Crowd Specialist** | Standalone 6M-param attention architecture built for `1v3`, `2v2`, and `4P FFA` |
| **`V1.6`** *(core `V6.4`)* | **Unrestricted 4-Style 1v1 AI** | Allows full legacy Dash-B pressure across 4 distinct personas (Rushdown / Zoning / Trickster / Counter) |
| **`CP`** | **1994 Original ROM CPU** | Native built-in game CPU (`SUPER / HARD / NORMAL / EASY`) |

### Verified Dual-Blind Benchmarks (Genesis Plus GX Engine)
- **1v1 Anti-Human-Exploit & Anti-Zoner Mastery (`V2.7`)**:
  - 6 Human-Stress Exploit Archetypes (lane-jump thrower, whiff-bait anti-air, super-bait punisher, corner poke zoner, bullet-hell zoner, range-trap master): **`100.0%` win rate across all 6/6 archetypes**;
  - Anti-zoner & 3-range Dimension Sword trap gauntlets (dual-lane & single-lane): **`V2.7S` 100.0% across all 4 suites**, `V2.7A` `95.5%–100.0%`, `V2.7B` `90.9%–100.0%`;
  - `V2.7S` vs 1994 Super CPU **`100.0%`** (`+187.8` avg HP diff), vs unrestricted legacy `V6.4` **`61.8%`** (clean rules beating Dash-B!), vs clean `V6.4` **`93.2%`**.
- **1v3 Super CPU (`V5.0` / `V1.5`, Unseen Matchups)**: **`145/165 (87.9%)`** unseen matchups | **`136/165 (82.4%)`** unseen seeds (100% sweeps by Kurama `30/30` and Jin `30/30`).
- **1v2 Super CPU (`V5.0` / `V1.5`, Unseen Matchups)**: **`55/55 (100.0%)`** unseen matchups | **`95/99 (96.0%)`** unseen seeds.

---

## Fair-Play Verification & Technical Boundaries

All emulator interface code ([`lua/play_vs_ai.lua`](lua/play_vs_ai.lua), [`lua/bootstrap_states.lua`](lua/bootstrap_states.lua)) and HD-2D client source ([`hd_client/`](hd_client/)) are **100% source-available** for independent audit:
1. **Zero In-Combat Memory Cheats**: Never modifies HP, spirit, positions, stun, hitboxes, invulnerability, or frame data during combat.
2. **100% Legal 6-Button Pad Input**: Controls fighters exclusively through standard Sega 6-button joypad states (including native dizzy-shake inputs).
3. **Fixed Decision Cadence (`4f`–`16f`)**: Decisions occur every 4 frames (`~66.7ms`) at peak (or `8f/12f/16f` in neutral for `V2.7A/B/C`) — never 1-frame input-reading scripts.
4. **Honest Technical Disclosure**: Reads public 68000 RAM battle state (RAM-state RL rather than raw-pixel CNN); match-builder bytes are written solely at match init to skip menus and lock 4P team/port slots; pure CPU ONNX inference runs at **`~0.24–0.81 ms/step`**.

---

## 🏆 Human Challenger Hall of Fame

> Max-difficulty CPU is still 1994 logic. **How does `yyh-ai` hold up against real Fightcade & tournament legends?** Come test yourself against `V2.7S` or `V1.6`!

| Challenger ID | Main Character | AI Tier (Badge) | FT10 Score (Human : AI) | Video & Replay Proof |
| :--- | :---: | :---: | :---: | :--- |
| *First Hall of Fame spot is open!* | — | `V2.7S` Master / `V1.6` | — | [Submit a `[Hall of Fame]` Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**FT10 Rules**: 1v1 vs `V2.7S` or `V1.6` on a 🟢 Verified ROM (`Japan 71CEAC6F`, `Brazil FE3FB8EE`, or `CN 3AFFA6CC`) at 60fps (HD-2D or BizHawk both eligible) with the top AI pixel badge visible; no tournament-banned freeze glitches; submit a YouTube / Bilibili link (plus optional `.yyhrep.gz` replays!) via a `[Hall of Fame]` Issue.

---

## Streaming, Video & Community Tournament License

Streamers, YouTubers, Bilibili creators, and FGC tournament organizers are **100% free** to play, stream, record, host human-vs-AI bounties, and create content with `yyh-ai` with zero prior approval — simply credit `github.com/hellojiaru/yyh-ai`. Commercial resale or bundling with copyrighted ROMs is strictly prohibited.

---

## Licensing & Source-Available Boundaries

| Component | License | Notes |
| :--- | :---: | :--- |
| Launcher, Multi-Seat Runtime, Mods Subscription Engine, Procedural HD-2D Client ([`hd_client/src/`](hd_client/src/)), Lua Bridge, YYH Character Studio ([`character_studio/`](character_studio/)), Standalone Inference Runtime (`core/yyh_infer.py`) & Actor-only ONNX Weights | **YYH-AI Source-Available Non-Commercial v1.0** ([`LICENSE`](LICENSE)) | **Full source published for audit & 100% free for personal play, streaming, non-commercial research, free community tournaments, and original Mod creation** (creators retain 100% ownership of `.yyhchar` / `.yyhpack` / `.yyhrep.gz` outputs); **post-`76e73f0` (`v2.1.0+`) releases strictly prohibit commercial use, third-party platform/lobby bundling, SaaS hosting, and rebranded redistribution** (`v1.0.0`–`v2.0.0` snapshots retain their originally shipped licenses; AI weights have always been non-commercial) |
| Genesis Plus GX Core DLL & Read-Only VDP Hook ([`hd_client/core_hook/`](hd_client/core_hook/)) | **Genesis Plus GX Non-Commercial** | Unmodified upstream (`51348f6`) + read-only export hook, with corresponding upstream source archive; see [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| Bundled [BizHawk 2.11.1](https://github.com/TASEmulators/BizHawk), SDL2, stb, Python 3.12, NumPy, Pillow, ONNX Runtime | **MIT / zlib / BSD / PSF / HPND** | Full third-party notices in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| RL Training Framework & Reward Engineering | **Closed / Proprietary** | Private research codebase |
| Commercial Game ROMs / Savestates / Third-Party IP Art Packs | **Not Included** | Copyright 1994 Treasure / SEGA / Yoshihiro Togashi / Shueisha; see [IP Compliance Guide](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md) |

---

## Credits & Contact

- Endless respect to **Treasure / SEGA** for creating a 1994 masterpiece ahead of its time, and to the global *Yu Yu Hakusho* / *Sunset Fighters* community on Fightcade, Youju, Bilibili, and Treasure Fighters.
- Powered by [**Genesis Plus GX**](https://github.com/ekeeke/Genesis-Plus-GX), [**SDL2**](https://www.libsdl.org/), [**stb**](https://github.com/nothings/stb), [**BizHawk**](https://github.com/TASEmulators/BizHawk), [**ONNX Runtime**](https://github.com/microsoft/onnxruntime), and [**Pillow**](https://python-pillow.org/).
- **Creator**: **暴走的回车 | Runaway Enter Key** — [Bilibili](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **Community QQ Group (CN)**: **幽游白书MD开源技术交流群** (`958687155`) — AI matchups, replay sharing, Character Studio & technical discussion (strictly no commercial ROM sharing).
- **Bug Reports / Match Replays / Challenges**: Open a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)!
