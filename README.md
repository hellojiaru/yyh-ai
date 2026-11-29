<div align="center">

# Yu Yu Hakusho: Makyō Tōitsusen — Deep RL Fighting AI (`yyh-ai`)

**The first publicly playable Reinforcement Learning AI for the 1994 SEGA Mega Drive / Genesis classic *Yu Yu Hakusho: Makyō Tōitsusen* (Sunset Fighters)**  
*All 11 Fighters · 363/363 Unbeaten vs Super CPU Survival · 87.9% Blind 1v3 Win Rate · 4 Combat Styles · Bit-Exact 60fps Replay System · Pure CPU (No GPU / No Python Required)*

[![License: MIT](https://img.shields.io/badge/Launcher%20%26%20Lua-MIT-blue.svg)](#licensing--open-source-boundaries)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#3-step-quick-start-no-python-no-gpu-required)
[![UI Language](https://img.shields.io/badge/UI-English%20%7C%20%E4%B8%AD%E6%96%87-38bdf8.svg)](#3-step-quick-start-no-python-no-gpu-required)
[![CPU Only](https://img.shields.io/badge/Inference-CPU%20~1ms%20%40%2060fps-22c55e.svg)](#fair-play-verification--technical-boundaries)
[![ROM Support](https://img.shields.io/badge/ROM-JP%20%7C%20Brazil%20%7C%20CN%20Verified-f59e0b.svg)](#rom-compatibility-no-rom-included)
[![Replay](https://img.shields.io/badge/Replay-60fps%200--Desync%20·%20~20KB-a855f7.svg)](#-bit-exact-60fps-local-replay-library-yyhrepgz)

**English** · [**简体中文**](README_CN.md) · [**Download Portable Bundle (v1.1.0)**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**60fps Gameplay Videos**](#-gameplay-showcase-native-60fps-stereo-audio) · [**Replay Library**](#-bit-exact-60fps-local-replay-library-yyhrepgz) · [**Human Hall of Fame**](#-human-challenger-hall-of-fame)

<br>

![YYH-AI Native Desktop Launcher (English UI)](docs/images/launcher_en_screenshot.png)

*▲ Instant-launch (~0.2s) bilingual desktop launcher (`中文 | EN` live toggle + OS auto-detect): 3-tier ROM verification (Japan / Brazil Official Sunset Fighters / CN), 3 AI tiers & 4 fighting styles, native keyboard & live gamepad remapper, and built-in 60fps bit-exact Replay Library*

</div>

---

## 🎬 Gameplay Showcase (Native 60fps Stereo Audio)

> Every clip is captured directly from the real Sega Mega Drive engine at **native 60fps with original stereo audio**, zero cuts, and zero speedup. Pixel-art HUD badges (`V5.0` / `V6.4`) appear above every AI-controlled fighter's health bar. **Hit play right here in your browser (unmute for authentic MD stereo audio)!**

### 1. 1v3 vs Three Max-Difficulty Super CPUs (`V5.0` Standalone Attention CrowdNet)

**▶ Match 1: Genkai (`V5.0`) 1v3 Sweep (45.9s)** — vs Yusuke + Elder Toguro + Genkai · **3/3 KOs (92 HP left)** · 4 Supers · 8 AOE cleaves · 167 active spirit charge

https://github.com/user-attachments/assets/9d81902d-f67c-48ca-b12d-3d0b54f30727

<details>
<summary><b>▶ Expand Match 2: Kurama (<code>V5.0</code>) 1v3 Lane Control (56.0s · 3/3 KOs, 68 HP left · 4 Supers · 8 AOE cleaves)</b></summary>

https://github.com/user-attachments/assets/5f44f0cd-7f59-4b88-af58-480e153617d1

</details>

### 2. 1v1 Cross-Style Showdown (`V6.4` 4-Style Mastery League)

**▶ Match 1: Yusuke (Rushdown) vs Younger Toguro (Counter) (34.1s)** — **0-HP clutch KO!** **5 Supers landed (166 dmg)** · 64-dmg peak combo

https://github.com/user-attachments/assets/89a8f574-3963-4d78-ba7b-18bf5d1386dc

<details>
<summary><b>▶ Expand Match 2: Chu (Zoning) vs Kuwabara (Counter) (36.2s · 1-HP miracle comeback KO · 2 Supers landed)</b></summary>

https://github.com/user-attachments/assets/62f12499-f2a2-4044-bb48-4f73c8541dc8

</details>

---

## What Is `yyh-ai`?

Developed by Treasure in 1994 for the SEGA Mega Drive, ***Yu Yu Hakusho: Makyō Tōitsusen*** (known in Brazil as *Sunset Fighters*) is a legendary 4-player fighting game featuring **two-plane lane switching, active spirit charging, aerial specials, and full multi-opponent team combat**.

**`yyh-ai`** is a full-roster (11-character) Reinforcement Learning AI trained from scratch across billions of simulated frames:
- **1v1 Mastery**: **363/363 rounds unbeaten (100.0%)** in Max-Difficulty Super CPU Survival, plus a 4-style persona league (**Rushdown / Zoning / Trickster / Counter**).
- **1v3 Crowd Warfare**: A standalone 6M-parameter multi-enemy attention architecture (`V5.0`) achieving **`87.9%` (145/165)** win rate in dual-blind unseen 1v3 Super CPU matchups and **`100.0%` (55/55)** in unseen 1v2.

Following the hybrid open-distribution model popularized by StarCraft II AI [`Pluto`](https://github.com/tscmoo/pluto), this repository open-sources the **launcher, ROM verifier, anti-cheat Lua bridge, first-run zero-savestate bootstrapper, and bit-exact replay system under MIT**, while shipping a **zero-setup portable Windows bundle** (official signed Python runtime + Microsoft-signed ONNX Runtime + trimmed MIT BizHawk 2.11.1 + Actor-only FP32 weights) on Releases. **No Python install, no GPU, and no setup headaches — unzip, pick your own ROM, and fight at 60fps on any laptop!**

---

## Modes & AI Tiers

| Mode | Description | AI Takeover Behavior |
| :--- | :--- | :--- |
| **1v1 Duel** | You (1P) vs Grandmaster or 4-Style AI (2P) | AI controls **2P** automatically |
| **2v2 Co-op** | You (1P) + AI Teammate (2P) vs 2 Super CPUs | AI controls **2P teammate** (zero friendly fire) |
| **1v3 Watch / Takeover** | Watch AI solo 3 Super CPUs — or jump in anytime | AI controls **1P**; press **`F11`** anytime to take over or call AI rescue! |
| **1v1 AI Exhibition** | Watch 60fps style-vs-style AI mirrors & matchups | AI controls **1P & 2P**; press **`F11`** to jump into 1P! |

### 3 Curated AI Tiers
- **Pragmatic Grandmaster** (`V3.3` in 1v1 / `V5.0` in 1v3 & 2v2): Ruthless win-rate optimization, tight defense/punishes, anti-loop pressure.
- **Agile Style Master (Recommended)** (`V6.4` in 1v1 / `V5.0` in 1v3 & 2v2): Expressive combos & specials with **4 selectable personas** in 1v1 (`Rushdown`, `Zoning`, `Trickster`, `Counter`, or auto-rotate every match).
- **Sparring Partner** (`V2.3`): Solid fundamentals with humane breathing room — ideal for warming up and practicing combos.

> **Clear Visual Identification**: Every AI-controlled fighter displays a crisp 3×5 pixel-art version badge (`V3.3` / `V6.4` / `V5.0` / `V2.3`) above their health bar. Human players and 1994 ROM CPUs remain unbadged.

---

## 📼 Bit-Exact 60fps Local Replay Library (`.yyhrep.gz`)

<div align="center">

![Local Replay Library](docs/images/replay_library_en_screenshot.png)

*▲ Built-in Local Replay Library: ~13–35 KB per full match, star favorites, double-click for instant 60fps stereo playback (zero AI load), one-click file reveal for sharing or bug reports*

</div>

- **Automatic & Ultra-Light**: Every match longer than 3 seconds is automatically saved locally to `replays/` (~**13–35 KB** per full fight, auto-pruning past 200 matches; starred replays in `replays/starred/` are kept forever).
- **Instant 60fps Stereo Playback (Zero AI Load)**: Double-click any match in the Replay Library to launch BizHawk directly into bit-exact 60fps playback (`Space` Pause/Resume · `F5` Restart · `F10` Hide OSD) with AI HUD badges intact.
- **100% Bit-Exact Replay Determinism**: Verified **0-desync** across 1v1, 2v2, and 1v3 on all 3 verified ROMs — including bit-exact cross-ROM playback between Japan (`71CEAC6F`) and Chinese (`3AFFA6CC`) ROMs, and 100% bit-exact same-ROM playback on Brazil *Sunset Fighters* (`FE3FB8EE`)!
- **100% Local & Zero Telemetry**: Replays **never** leave your PC automatically.
  - **1-Click Bug Reproduction**: Each `.yyhrep.gz` logs the 60Hz input stream plus the 15Hz AI decision trace (including **Top-3 action probabilities**). If you find an AI loop or bug, click **Locate File** and attach the ~20 KB `.yyhrep.gz` to a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) for instant frame-exact diagnosis!
  - **Voluntary Pro-Player Replays**: Strong Fightcade / tournament players who want to help train future AI generations are warmly invited to voluntarily share `.yyhrep.gz` packs via Issues.

---

## 3-Step Quick Start (No Python, No GPU Required)

1. **Download & Extract**: Grab **`YYH-AI-v1.1.0-Windows-x64.zip`** from [**Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) and extract the entire archive to a normal folder (**0 ROMs, 0 savestates included**).
2. **Launch & Select Your ROM (Once)**: Double-click **`Launch_YYH_AI.bat`** (English) or **`运行启动器.bat`** (Chinese) — auto-detects your Windows UI language and lets you switch **`中文 | EN`** live anytime in the top-right corner! Click **Select / Change ROM** at the top to point to your own `.md / .bin / .gen / .smd / .zip` copy. On your very first match with a ROM, the open-source bootstrapper (`lua/bootstrap_states.lua`) takes ~4 seconds once to generate local instant-entry cache; every match afterward enters combat in **0.3 seconds**.
3. **Configure Controls & Fight**: Supports `WASD`, `Arrow Keys`, full custom keyboard rebinding (using Windows physical Virtual-Key codes so `,` `.` `/` `;` `'` `[` `]` work cleanly), and a built-in **XInput / DirectInput Gamepad Remapper & Live Tester** (Xbox / PS / Switch / USB arcade sticks plug-and-play!).

<div align="center">

![Built-in Gamepad Remapper & Live Tester](docs/images/gamepad_dialog_en_screenshot.png)

*▲ Built-in Gamepad Remapper & Live Input Monitor: plug-and-play XInput/DirectInput detection + Standard 6-Button and LT/RT Trigger presets*

</div>

**In-Match Hotkeys**: `F5` 0.3s Instant Rematch · `F9` Random Opponent & Stage · `F10` Toggle Bottom OSD · `F11` Toggle AI Takeover · `Alt+Enter` Fullscreen.

---

## ROM Compatibility (No ROM Included)

This repository and its releases **do not include or link to any copyrighted ROM files**. Bring your own legally owned copy:

| Status | ROM Version | Size | CRC32 | Verification |
| :---: | :--- | :---: | :---: | :--- |
| 🟢 **Verified** | **Japan Original** (1994 SEGA · No-Intro: `Yu Yu Hakusho - Makyou Toitsusen (Japan)`) | `3,145,728 B` | `71CEAC6F` | **100% Native Parity** (Official Hall of Fame · 60Hz NTSC) |
| 🟢 **Verified** | **Brazil Official *Sunset Fighters*** (1999 Tec Toy · No-Intro: `Yuu Yuu Hakusho - Sunset Fighters (Brazil)`) | `3,145,728 B` | `FE3FB8EE` | **100% Combat Engine Parity** (0-byte diff across 2.25 MB combat engine · strict 60Hz NTSC · all 4 modes & 0-desync replays verified!) |
| 🟢 **Verified** | **Simplified Chinese (SimuTianxia 2002)** (`.smd` auto de-interleaved) | `3,145,728 B` | `3AFFA6CC` | **100% Native Parity** (0-byte diff across 2.32 MB combat engine · JP↔CN cross-ROM replays bit-exact) |
| 🟡 **Compatible** | Fan English translations / other ROM hacks | — | — | Allowed directly; check **Manual Entry** if a hack modifies intro menus |

---

## Benchmarks (Full Unbiased Dual-Blind Evaluation)

All metrics are measured on the authentic Genesis Plus GX engine with zero cherry-picking:

### 1v1 Duel & Super CPU Survival
| Tier (HUD Badge) | Super CPU Survival (Max Difficulty) | Head-to-Head Dual-Seat Blind (242 Matches) | Highlights |
| :--- | :---: | :--- | :--- |
| **Pragmatic (`V3.3`)** | **`33/33` sweeps (`363/363` rounds, 100.0%)** | **`62.0%`** vs V3.1 (150/242) · **`75.2%`** vs V2.3 (182/242) | Anti-loop pressure, mirror stall down to `6.1%`, `93.9%` KO rate |
| **Agile Master (`V6.4`)** | **`11/11` all-roster sweeps (`121/121` rounds, 100.0%)** | 4 distinct personas · **`97.5%`** KO rate vs V3.3 | Dynamic combos & specials across Rushdown / Zoning / Trickster / Counter |

### 1v3 & 1v2 vs Max-Difficulty Super CPUs (`V5.0` Dual-Blind Unseen Tests)
- **1v2 Super CPU**: **`55/55 (100.0%)`** unseen matchups | **`95/99 (96.0%)`** unseen seeds
- **1v3 Super CPU**: **`145/165 (87.9%)`** unseen matchups | **`136/165 (82.4%)`** unseen seeds  
  *(100% dual-blind 1v3 sweeps achieved by Kurama `30/30` and Jin `30/30`; Yusuke `29/30`, Chu `29/30`!)*

---

## Fair-Play Verification & Technical Boundaries

All emulator interface code ([`lua/play_vs_ai.lua`](lua/play_vs_ai.lua) & [`lua/bootstrap_states.lua`](lua/bootstrap_states.lua)) is **100% MIT open-source** for independent audit:
1. **Zero In-Combat Memory Cheats**: Never modifies HP, spirit, positions, stun, hitboxes, invulnerability, or frame data during combat.
2. **100% Legal 6-Button Pad Input**: Controls fighters exclusively through standard Sega 6-button joypad states (`joypad.set`).
3. **Fixed 4-Frame Decision Cadence (15 Hz)**: Decisions occur every 4 frames (`~66.7ms`) — never 1-frame input-reading scripts.
4. **Honest Technical Disclosure**:
   - **Observation Type**: Reads public 68000 RAM battle state (HP, spirit, coordinates, animations, active projectiles) — RAM-state RL rather than raw-pixel CNN.
   - **Match Setup Writes**: `lua/play_vs_ai.lua` writes M68K match-builder bytes *solely* at match initialization to skip menu navigation (0.3s entry) and lock 4P team/port slots; zero writes touch combat values afterward.
   - **Pure-CPU Speed**: Actor-only FP32 ONNX Runtime inference averages **`~0.4–1.0 ms` per step on CPU**.

---

## 🏆 Human Challenger Hall of Fame

> Max-difficulty CPU is still 1994 logic. **How does `yyh-ai` hold up against real Fightcade & tournament legends?** Come test it yourself!

| Challenger ID | Main Character | AI Tier (Badge) | FT10 Score (Human : AI) | Video & Replay Proof |
| :--- | :---: | :---: | :---: | :--- |
| *First Hall of Fame spot is open!* | — | Pragmatic (`V3.3`) / Agile (`V6.4`) | — | [Submit a `[Hall of Fame]` Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**FT10 Rules**: 1v1 vs `V3.3` or `V6.4` on a 🟢 Verified ROM (`Japan 71CEAC6F`, `Brazil Sunset Fighters FE3FB8EE`, or `CN 3AFFA6CC`) at 60fps with the top AI pixel badge visible (`F10` may hide bottom OSD); no tournament-banned freeze glitches; submit a YouTube / Bilibili link (plus optional `.yyhrep.gz` replays!) via a `[Hall of Fame]` Issue.

---

## Streaming, Video & Community Tournament License

Streamers, YouTubers, Bilibili creators, and FGC tournament organizers are **100% free** to play, stream, record, host human-vs-AI bounties, and create content with `yyh-ai` with zero prior approval — simply credit `github.com/hellojiaru/yyh-ai`. Commercial resale or bundling with copyrighted ROMs is strictly prohibited.

---

## Licensing & Open-Source Boundaries

| Component | License | Notes |
| :--- | :---: | :--- |
| Launcher, ROM verifier, Lua anti-cheat/replay bridge, bootstrapper, docs | **MIT License** | Fully open-source in this repository |
| Standalone inference runtime & Actor-only ONNX weights | **Free Community Non-Commercial** | Distributed via Releases; free for play, streaming, research, and events |
| Bundled [BizHawk 2.11.1](https://github.com/TASEmulators/BizHawk) (Genesis Plus GX) | **MIT License** | See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| RL training framework, reward engineering & Exploiter league | **Closed / Proprietary** | Private research codebase |
| Commercial Game ROMs / Savestates | **Not Included** | Copyright 1994 Treasure / SEGA / Yoshihiro Togashi / Shueisha |

---

## Credits & Contact

- Endless respect to **Treasure / SEGA** for creating a 1994 masterpiece ahead of its time, and to the global *Yu Yu Hakusho* / *Sunset Fighters* community on Fightcade, Youju, Bilibili, and Treasure Fighters.
- Powered by [**BizHawk**](https://github.com/TASEmulators/BizHawk) and [**ONNX Runtime**](https://github.com/microsoft/onnxruntime).
- **Creator**: **暴走的回车 | Runaway Enter Key** — [Bilibili](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **Bug Reports / Match Replays / Challenges**: Open a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)!
