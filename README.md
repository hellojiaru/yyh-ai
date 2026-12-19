<div align="center">

# Yu Yu Hakusho: Makyou Toitsusen — Deep RL AI, Rollback Netplay & Mod Studios (`yyh-ai v3.3.1`)

**幽游白书·魔强统一战 AI · 幽遊白書 魔強統一戦 · *Yu Yu Hakusho: Makyo Toitsusen* (*Sunset Fighters*)**

**An unofficial, non-commercial, source-available desktop platform for the 1994 SEGA Mega Drive / Genesis classic *Yu Yu Hakusho: Makyō Tōitsusen* (*Sunset Fighters*) — featuring V3.5 & V3.0 Deep RL AI, Live 60fps GGPO Rollback Netplay, Procedural HD-2D OpenGL 3.3, and 3 Embedded AI Mod Studios.**

*All 11 Fighters · New V3.5 Champion AI + Classic V3.0 4-Tier Clean AI (`4f/8f/12f/16f`) · Public 60fps Rollback Lobby (`lobby.yyh-ai.com`) · Unified Electron 3.3 Client · Character / HD / Stage Studios v2.2 + `.agents/skills` · 1994 Vanilla Menu AI Takeover · Ed25519 Signed Delta Updater · Pure CPU*

[![Official Site](https://img.shields.io/badge/Official%20Site-yyh--ai.com-22e6ff.svg)](https://yyh-ai.com)
[![Release](https://img.shields.io/badge/Release-v3.3.0-6366f1.svg)](https://github.com/hellojiaru/yyh-ai/releases/latest)
[![Rollback Netplay](https://img.shields.io/badge/Netplay-60fps%20GGPO%20Live-10b981.svg)](#-live-60fps-ggpo-rollback-netplay-lobbyyyh-aicom)
[![Renderer](https://img.shields.io/badge/Renderer-OpenGL%203.3%20HD--2D%201.09ms-ec4899.svg)](#-procedural-hd-2d-engine-opengl-33--zero-external-assets)
[![CPU Only](https://img.shields.io/badge/AI%20Inference-CPU%20~0.92ms%20%40%2060fps-22c55e.svg)](#-ai-roster-verified-v30-benchmarks--fair-play)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20macOS%20Apple%20Silicon-0078D6.svg)](#-3-step-quick-start-no-python-no-gpu-required)
[![ROM Support](https://img.shields.io/badge/ROM-JP%20%7C%20Brazil%20%7C%20CN%20Verified-f59e0b.svg)](#-rom-compatibility-no-rom-included)
[![License](https://img.shields.io/badge/License-Source--Available%20NC-orange.svg)](LICENSE)
[![QQ Group](https://img.shields.io/badge/QQ%20Group-958687155-12B7F5.svg)](#-credits--contact)

**English** · [**简体中文**](README_CN.md) · [**Official Site (`yyh-ai.com`)**](https://yyh-ai.com) · [**Windows x64 (`v3.3.0`)**](https://updates.yyh-ai.com/releases/v3.3.0/YYH-AI-v3.3.0-Windows-x64.zip) · [**macOS Apple Silicon (`v3.3.0`)**](https://updates.yyh-ai.com/releases/v3.3.0/YYH-AI-v3.3.0-macOS-arm64.zip) · [**GitHub Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**Rollback Netplay**](#-live-60fps-ggpo-rollback-netplay-lobbyyyh-aicom) · [**3 Mod Studios**](#-unified-mods-hub--3-embedded-ai-mod-studios) · [**Gameplay Videos**](#-gameplay-showcase-native-60fps-stereo-audio) · [**Hall of Fame**](#-human-challenger-hall-of-fame)

<br>

![YYH-AI 3.0 Unified Electron Desktop Client (English UI)](docs/images/launcher_en_screenshot.png)

*▲ **YYH-AI 3.3 Unified Desktop Client (`v3.3.0` · Windows x64 & macOS Apple Silicon · live `中文 | EN` toggle)**: authentic 1994 portraits & 8 dual-plane stages decoded directly from your local ROM (zero bundled IP art, instant HD pack hot-swap), **4 flexible match modes** (`1v1 / 2v2 / 1v3 / 4P FFA`) with independent per-seat Human / V3.5 & V3.0 AI / ROM CPU assignment, **`🕹 Vanilla Menu` AI takeover**, **Public 60fps Rollback Netplay**, **3 lazy-loaded Mod Studios v2.2**, and **Ed25519 incremental auto-updates**.*

</div>

> **Compliance & Unofficial Notice**: `yyh-ai` is an independent, non-commercial, fan-made open technical project with **no affiliation with Treasure, SEGA, Yoshihiro Togashi, Studio Pierrot, or Shueisha**. Releases ship **zero commercial ROMs, zero savestates, zero copyrighted derivative artwork/audio, and zero custom `.exe` binaries**. Provide your own legally obtained 1994 Mega Drive ROM. See [`docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md`](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md).

---

## ✨ What's New in 3.3 (`v3.3.0` Latest)

> **Live Public Infrastructure**: Official Site **[yyh-ai.com](https://yyh-ai.com)** · Public Rollback Lobby **`https://lobby.yyh-ai.com`** (`relay-hk.yyh-ai.com:19991`) · Ed25519 Delta Update CDN **`https://updates.yyh-ai.com`**
>
> **`v3.3.1` Ranked Ladder V3.5 Update (132 Calibrated Tiers + Model-Capability Gating · Windows x64 + macOS Apple Silicon)** (existing `v3.3.0` users upgrade in-app via a ~3.59 MB Ed25519 core-only OTA — zero `.onnx` redownloads):
> - **👑 V3.5 Champion AI Joins the Official Ranked AI Ladder**: Calibrated via **1,518 symmetric bouts** anchored strictly onto the frozen 121-fighter Elo scale — 11 new V3.5 fighters average **1904.5 Elo** (`S+ Demon King` tier, topped by `V3.5 Sensui 2074` & `V3.5 Chu 2057`, **70.66%** win rate vs V3.0S across all 11 roles).
> - **🛡️ Strict Model-Capability Gating & Dual-Model Switching**: Clients verify local `models/v35_duel.onnx` before advertising `supported_ai_models` so older or model-less installs never match V3.5; local ranked AI server caches and switches seamlessly between V3.5 and V3.0 per opponent.
>
> **`v3.3.0` Dual-Flagship Milestone (V3.5 Champion AI + Mod Studio v2.2 Co-Creation · Windows x64 + macOS Apple Silicon)** (existing `v3.x` users upgrade in-app via Ed25519 delta OTA — unchanged models and native cores are skipped automatically):
> - **👑 New Flagship `V3.5 Champion` AI (Classic `V3.0S/A/B/C` Fully Preserved)**: Trained on 1,064 real human ladder replays (626 strictly bot-free human matches) and 664M self-play steps — achieves the project's first **385/385 (100%) anti-cheese & in-round adaptation sweep**, strongest 11-fighter balance to date, and **68.75% (+137 Elo)** symmetric H2H win rate over classic V3.0S (with P2-seat dominance). Runs zero-PyTorch via `models/v35_duel.onnx` at **~0.92 ms/step** on CPU while keeping classic V3.0S/A/B/C selectable anytime.
> - **🛠️ Mod Studios v2.2 — Guided Co-Creation & Honest Native 68000 Verification** (walkthrough: [`character_studio/Mod-Studio-Quickstart.md`](character_studio/Mod-Studio-Quickstart.md)): Unified natural-language move targeting & task builder (`local` / `local_no_image` / `web_chat`), concurrency-safe 3-way merge & reversible snapshots across all 3 studios, shared-hitbox Copy-on-Write isolation, and **zero-BizHawk pure-RAM native 68000 5-dimension acceptance** separating editor damage from measured HP drop.
> - **🌐 Netplay Relay & Launcher Hardening**: Stopped UDP relay from replaying cached `HELLO_ACK` for departed/stale peers on `BYE`; added safe cross-studio draft handoff, live Mod sync, and V3.5 custom room presets.
>
> **`v3.2.0` Dual-Platform Milestone (Windows x64 + macOS Apple Silicon)**:
> - **Native macOS Apple Silicon (`arm64`) Support**: Ships native ARM64 `libgenesis_plus_gx_hd.dylib`, `libyyh_hd.dylib`, `libSDL2.dylib`, and a self-contained relocatable Python 3.12 + ONNX Runtime bundle (zero Homebrew/Xcode CLT required; run `xattr -cr <folder>` once if macOS Gatekeeper flags the extracted zip, then launch `Launch_YYH_AI_macOS.command`). Bit-exact 64-bit WRAM determinism verified cross-platform between Windows x64 and macOS ARM64.
> - **BizHawk Completely Removed — Unified Native OpenGL 3.3 Engine**: Dropped the 45 MB legacy BizHawk dependency; HD-2D, Sony PVM CRT, and 1994 Raw Pixel modes all run natively on the pure DLL/dylib core, shrinking the Windows portable archive while adding native Windows icon shortcut management.
> - **Custom Room Multi-AI & Minimal Mod Sync + Full Bilingual i18n + `YS42` Skins**: Flexible `1v1 / 2v2 / 1v3 / FFA` online rooms with multi-seat neural AI & 1994 ROM CPU mixing, on-demand minimal chunked Mod sync, complete Chinese/English localization across the launcher and all 3 Mod Studios, and `YS42` native-pixel character skin overlays.
> - **Netplay Early-Quit & Background-Throttle Fixes**: Eliminated infinite freezes when an opponent quits mid-match (`NET_MSG_BYE` 1.2–1.5s graceful exit with bilingual `OPPONENT LEFT` banner), filtered duplicate relay-replayed `HELLO_ACK` liveness resets, added 2.5s double-tap `ESC` exit confirmation in live netplay, and disabled Electron background throttling + added backend auto-launch watchdog for instant background match launches.

`v3.0` is a complete generational leap across AI, UI, netplay, modding, and distribution:

1. **🧠 V3.0 "Three-Strikes" In-Round Adaptive 4-Tier Clean AI (`V3.0S / V3.0A / V3.0B / V3.0C`)**:
   - Powered by a **16-dim In-Round Tactical Memory (`InRoundAdaptTracker` + Adapt-FiLM / Adapt-LoRA)** that reads strictly human-observable battle state to counter repeated throws, projectile/trap spam, jump-in patterns, and guard stalemates mid-round — with `0.0` off-lane whiffs, self-healing Single-Lane rules, native `0x01A28E` dizzy mashing, and 4 emergent tactical personas (`NASH / ANTI / BRKR / WILD`).
   - Compiled to Actor-only pure-CPU ONNX (`models/v30_duel.onnx`, `11.76 MB`, **`~0.33 ms/step`** on CPU, `2.59e-4` max logit diff vs PyTorch across 352 combos, `0.00e+00` bit-exact tracker parity).
2. **🖥️ Unified Electron 3.0 Desktop Client & Live 1994 Vanilla ROM Decoding**:
   - Reuses unmodified official signed Electron 35 + PSF-signed Python 3.12 + pure Win64 DLLs (**zero custom `.exe`**).
   - Decodes authentic 1994 fighter portraits and all 8 dual-plane stages directly from your local ROM on the fly, hot-swapping cleanly to any enabled external HD pack with zero restart.
3. **🌐 Live 60fps Zero-ROM GGPO Rollback Netplay (`lobby.yyh-ai.com`)**:
   - Pre-configured public lobby + Hong Kong BGP UDP relay (`relay-hk.yyh-ai.com:19991`, `~29 ms` avg / `~70 ms` WAN RTT / `1–2f` rollback / `0 Desync`) with passwordless local Ed25519 keys, **Official 1v1 Ranked (Human PvP + 121-Fighter Calibrated Ranked AI Ladder)**, **Custom Rooms** (6-char invite codes, spectating, SHA-256 Mod handshake), and independent client renderer decoupling.
4. **🛠️ 3 Embedded AI Mod Studios + `.agents/skills` 1-Click Agent Prompts**:
   - Lazy-loaded isolated **Character Studio v2.0** (`character_studio/`), **HD Pack Studio v1.1** (`hd_studio/`), and **Stage Studio v1.0** (`stage_studio/`) right in the left rail — with 1-click **Copy Agent Prompt** backed by 5 bundled `.agents/skills/` playbooks for Codex / Claude / Antigravity.
5. **🕹️ 1994 Vanilla Menu AI Takeover + Translucent OSD & Ed25519 Delta Auto-Updater**:
   - Click **`🕹 Vanilla Menu`** to enter the original 1994 title screen with HD packs, Mods, and automatic `V3.0` / `V1.5` AI takeover on CPU slots (never hijacks Training dummy; toggle `F11` anytime) + 64-slot L4 GPU 2P–4P alt-palette remapping.
   - Click **`v3.0.6`** in the titlebar for RFC 8032 Ed25519-signed incremental updates (`~1–3 MB` via `https://updates.yyh-ai.com` with GitHub Releases failover, HTTP Range resume, atomic rollback, and strict user-data isolation).

<details>
<summary><b>📜 Expand Prior Release Highlights (<code>v2.1.0</code> · <code>v2.0.0</code> · <code>v1.x</code>)</b></summary>

- **`v2.1.0`**: Introduced `V2.7` anti-zoner AI, Character Studio v2.0 with Skill-Forge 68000 & 5-rule hardware static linter, live `F10` 68000 hardware hitboxes (`0x01EBA4`), mid-match control hot-reload, and unified project-wide Non-Commercial Source-Available License v1.0 ([`LICENSE`](LICENSE)). ([Watch v2.1.0 60fps demo](https://github.com/hellojiaru/yyh-ai/releases/download/v2.1.0/yyh_w4_readme_demo_60fps.mp4))
- **`v2.0.0`**: Launched the 100% copyright-clean zero-asset architecture, built-in OpenGL 3.3 Procedural HD-2D engine (`yyh_hd.dll`), 4-player flexible modes (`1v1 / 2v2 / 1v3 / 4P FFA`), Unified Mods Hub, and initial Character Studio.
- **`v1.0.0`–`v1.2.0`**: First public release of 11-fighter RL AI (`V5.0` 1v3 crowd specialist & `V6.4` 4-style AI), 60fps bit-exact `.yyhrep.gz` replays, zero-savestate bootstrapper, and Japan / Brazil *Sunset Fighters* / Simplified Chinese ROM parity.

</details>

---

## 🌐 Live 60fps GGPO Rollback Netplay (`lobby.yyh-ai.com`)

<div align="center">

![YYH-AI 3.0 Public 60fps Rollback Netplay Lobby](docs/images/online_lobby_en_screenshot.png)

*▲ Public 60fps Rollback Netplay Lobby (`https://lobby.yyh-ai.com`): 11-fighter authentic ROM portrait picker, 1v1 Ranked PvP & 121-Tier Ranked AI Ladder, live Elo leaderboard, and Custom Rooms.*

</div>

- **Zero-Config Public Server + HK BGP UDP Relay**: Pre-configured out of the box for **`https://lobby.yyh-ai.com`** and **`relay-hk.yyh-ai.com:19991`** — no account registration, no router port forwarding, exchanges controller bytes only (**zero ROM or Mod file transfer**). Verified `~29 ms` average relay ping, `~70 ms` cross-ISP WAN RTT (`1–2f` rollback), and **`0 Desync`** under `110 ms + 5%` packet loss.
- **Official 1v1 Ranked (Human PvP + 121-Fighter Calibrated Ranked AI Ladder)**:
  - Passwordless local **Ed25519** cryptographic identity with automatic unique titles;
  - Queue for FT2 Human Ranked matches (with instant V3.0 AI warmup) **or** challenge the **121 calibrated ranked AI opponents** (spanning Elo **`1000 → 1900+`** across all 11 fighters and smooth difficulty tiers) for 0ms local rated matches anytime!
  - Enforces clean Japan ROM (`71CEAC6F`), disables player-side AI injection and gameplay Mods, checks dual-client WRAM consensus hashes every 30 frames, and runs post-match bot-fingerprint audits.
- **Custom Rooms, Spectating & Self-Hosting**: Create public or passworded rooms with 6-character invite codes (`1v1 / 2v2 / 4P FFA`), low-latency spectating, quick chat phrases, and SHA-256 Mod manifest handshakes (server never stores or relays ROM/Mod files). Want a private community server? Self-host directly from our open-source [`online_server/`](online_server/).
- **Independent Visual Decoupling**: Rendering is 100% decoupled from the 68000 simulation — you can play in 1994 raw pixels while your opponent uses OpenGL HD-2D or an external L4 HD pack with **zero desync**.

---

## 🧩 Unified Mods Hub & 3 Embedded AI Mod Studios

<div align="center">

![YYH-AI 3.0 Unified Mods Hub & Embedded Studios](docs/images/mods_hub_en_screenshot.png)

*▲ Unified Mods Hub (`v3.0.6`): zero bundled copyrighted HD packs by default; 1-click studio launch cards + **Copy Agent Prompt**, toggleable Character / Stage / HD Packs, and blank-by-default Community Subscriptions.*

<br>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/studio_character_screenshot.webp" alt="YYH Character Studio v2.0 — 100% Original Fighter Cen Xian" />
      <br>
      <sub><b>Character Studio v2.0</b> (<code>character_studio/</code>): 100% original fighter <i>Cen Xian</i> (100/100 S-grade audit, 181 pixel-fit hitboxes, 128 KB VRAM tile gauge, Skill-Forge 68000 & 8-track Z80 voices).</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/studio_stage_screenshot.webp" alt="YYH Stage Studio v1.0 — 100% Original Neo-Tokyo Cyberpunk Rooftop" />
      <br>
      <sub><b>Stage Studio v1.0</b> (<code>stage_studio/</code>): 100% original <i>Neo-Tokyo Cyberpunk Rooftop</i> (2048×1024 seamless dual-plane parallax, 60fps OpenGL rain shader, no-code 68000 WRAM gimmicks & looping WAV BGM).</sub>
    </td>
  </tr>
</table>

</div>

- **Character Studio v2.0 ([`character_studio/`](character_studio/) · [`char_mods/README.md`](char_mods/README.md))**:
  - **Two Authoring Modes**: Build **100% original pixel fighters** with 8-track Z80 DPCM voices, or create **zero-art `10–14 KB` pure-JSON Vanilla Skill Mods** (`hybrid` mode) in 10 minutes using **Skill-Forge 68000** (projectile reflection, hold-to-charge guard-grinding beams & beam clashes, time-stop supers, counter stances, multi-slot barrages, teleport-behind) validated by a 5-rule hardware static linter — strictly volatile in-RAM patching against verified ROMs (**zero ROM bytes ever written to disk**).
  - Ships with **6 clean original / pure-JSON sample packages**: `cen_xian.yyhchar`, `lu_zhao.yyhchar`, `azure_fang.yyhchar`, `crimson_fist.yyhchar`, `mod_yusuke_awakened.yyhchar` (`12.9 KB`), and `mod_toguro_100pct.yyhchar` (`10.7 KB`).
- **HD Pack Studio v1.1 ([`hd_studio/`](hd_studio/) · [`hd_packs/README.md`](hd_packs/README.md))**:
  - Author L3 stage/portrait or L4 cel-anime fighter packs (`.yyhpack`) for both the 11 classic fighters and any custom `.yyhchar` fighter — with 4×4 reference grid export, white-safe smart sheet slicing, onion-skin baseline alignment, **real-time GPU 2P–4P alt-palette remapping** (draw 1P once, get 2P–4P automatically), and lightweight incremental patches (`Ctrl+F7` live hot-reload).
- **Stage Studio v1.0 ([`stage_studio/`](stage_studio/) · [`stage_mods/README.md`](stage_mods/README.md))**:
  - Author 100% original `2048×1024` seamless dual-plane stages (`.yyhstage`) with 1-click seam blending & sky keying, 60fps OpenGL weather shaders (rain, volcanic embers, sakura, snow, lightning), no-code 68000 WRAM terrain gimmicks (hazard zones, spirit wells, low gravity), and royalty-free looping PCM WAV BGM.
- **AI Agent Co-Creation Ready (`.agents/skills/`)**: Click **`🤖 Copy Agent Prompt`** inside Mods Hub or any Studio toolbar to hand off end-to-end creation, auditing, and playtesting to Codex, Claude Code, Antigravity, or Cursor using the 5 bundled playbooks in [`.agents/skills/`](.agents/skills/). See [`docs/角色工坊社区共创指南.md`](docs/%E8%A7%92%E8%89%B2%E5%B7%A5%E5%9D%8A%E7%A4%BE%E5%8C%BA%E5%85%B1%E5%88%9B%E6%8C%87%E5%8D%97.md).
- **Community Subscriptions (Blank-by-Default)**: Add any GameBanana URL, open community `feed.json`, or direct archive URL in Mods Hub for 1-click download, MD5/SHA-256 verification, ROM/executable blocking, and automatic installation.

---

## 🎨 Procedural HD-2D Engine (OpenGL 3.3 · Zero External Assets)

While preserving 100% authentic 1994 Mega Drive physics, hitboxes, frame data, and stereo FM audio, the source-available **C11 + OpenGL 3.3 client ([`hd_client/`](hd_client/))** runs in live matches, netplay, and replays with **zero bundled IP artwork**:

<div align="center">

![Built-in Procedural HD-2D vs Original 1994 Mega Drive Comparison](docs/images/hd2d_compare_screenshot.png)

*▲ Captured live at 60fps from OpenGL 3.3 (`1.09 ms/frame` total / `0.74 ms` GPU, ZERO external assets): Original 1994 320×192 MD (left) vs Built-in Procedural HD-2D (right — live anti-dither `xBRZ-4x` parallax stage + `F6` Cel-4x sprites + procedural vector HUD & live-ROM 4× portraits + soft ground shadows).*

</div>

- **Read-Only Atomic VDP Hook ([`hd_client/core_hook/yyh_vdp_export.c`](hd_client/core_hook/yyh_vdp_export.c))**: Splits active VDP planes directly to OpenGL 3.3 with zero gameplay modifications — live anti-dither `xBRZ-4x` stages, `F6` 2-pass 90s Cel-Anime sprites (zero flicker), procedural 2P/4P vector HUD with live AI badges (`V3.0S/A/B/C` / `V1.5` / `V1.6`) and UTF-8 Mod names, `F2` adaptive HDR bloom, `F3` soft ground shadows, **`F10` real-time 68000 hardware hitboxes** (`ATK / GRD / HRT / PSH` calibrated to `0x01EBA4`), and **64-slot L4 GPU 2P–4P alt-palette remapping** (`F7` toggles external L4 packs anytime).
- **Pure Win64 DLL Architecture (Zero Custom `.exe`)**: `yyh_hd.dll` + `genesis_plus_gx_hd.dll` run inside official PSF-signed `runtime/pythonw.exe` alongside unmodified official signed Electron 35 — zero custom executables, zero console popups, and Win32 IME-proof hardware key polling.

---

## 🎬 Gameplay Showcase (Native 60fps Stereo Audio)

> **🔥 Watch the Interactive V3.0 60fps Video Theater on [yyh-ai.com/#ai](https://yyh-ai.com/#ai)** — featuring **`V3.0S` Yusuke vs Hiei** (36 air clashes, 0 exploits), **`V3.0S` Chu vs Kuwabara** (5 Supers, 38 HP clutch KO), **`V3.0S` Single-Lane Yusuke vs 100% Toguro** (9 HP comeback KO), and **100% Original Fighters Cen Xian vs Lu Zhao** (80s full duel with Japanese Z80 voices)!
>
> Below are native 60fps stereo Mega Drive recordings playable directly inside GitHub (unmute for authentic MD FM audio):

### 1. 1v3 vs Three Max-Difficulty Super CPUs (`V5.0` / `V1.5` Crowd Specialist)

**▶ Match 1: Genkai (`V5.0`) 1v3 Sweep (45.9s)** — vs Yusuke + Elder Toguro + Genkai · **3/3 KOs (92 HP left)** · 4 Supers · 8 AOE cleaves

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

![YYH-AI 3.0 Bit-Exact Local Replay Library](docs/images/replay_library_en_screenshot.png)

*▲ Built-in Local Replay Library (`v3.0.6`): ~13–35 KB per full match across `1v1 / 2v2 / 1v3 / 4P FFA`, star favorites permanently, 1-click 60fps stereo playback (HD-2D + live `F10` hitboxes or classic BizHawk), and 1-click file reveal.*

</div>

- **Automatic, Ultra-Light & 100% Local**: Every match > 3s is saved locally to `replays/` (~**13–35 KB**, rolling 200-match history; starred replays in `replays/starred/` are never pruned). Zero automatic uploads or telemetry — attach any ~20 KB `.yyhrep.gz` to a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) for instant frame-exact diagnosis (includes 60Hz 4-port inputs + 15Hz AI Top-3 decision trace).

---

## 🚀 3-Step Quick Start (No Python, No GPU Required)

1. **Download & Extract**: Grab **`YYH-AI-v3.0.6-Windows-x64.zip`** (`207 MB`) from [**High-Speed Direct CDN (`updates.yyh-ai.com`)**](https://updates.yyh-ai.com/releases/v3.0.6/YYH-AI-v3.0.6-Windows-x64.zip), [**yyh-ai.com**](https://yyh-ai.com/#download), or [**GitHub Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) and extract the entire archive to a normal folder (**0 custom `.exe`, 0 ROMs, 0 savestates, 0 bundled IP art packs**).
   - *Already on `v3.0.0`–`v3.0.5`?* Just click the version pill in the top-left titlebar to auto-upgrade to `v3.0.6` via a **`3.09 MB`** Ed25519-verified delta patch!
2. **Launch & Select Your ROM (Once)**: Double-click **`Launch_YYH_AI.bat`** (English) or **`运行启动器.bat`** (Chinese) — switch **`中文 | EN`** live anytime in the top-right corner. Click **Swap ROM** to select your own legal `.md / .bin / .gen / .smd / .zip` copy. Your ROM is read-only and never modified.
3. **Play Solo, Go Online, or Build Mods**: Pick `1v1` / `2v2` / `1v3` / `4P FFA` (or click **`🕹 Vanilla Menu`**), pair 1–4 keyboards/gamepads in **Controls** (with mid-match hot-reload), jump into **`🌐 Online`** for 60fps rollback netplay, or launch any of the **3 Mod Studios** from the left rail!

<div align="center">

![YYH-AI 3.0 4P Controller Pairing & Keybinds](docs/images/gamepad_dialog_en_screenshot.png)

*▲ Built-in SEGA Team Player 4P Controller Pairing & Interactive 6-Button Remapper: zero-conflict dual keyboards + 1–4 hot-plug XInput/DirectInput gamepads with live button capture and mid-match hot-reload.*

</div>

<details>
<summary><b>🎮 Expand Default Dual-Keyboard / Gamepad Bindings & All In-Match Hotkeys</b></summary>

| Action | Keyboard 1 (1P) | Keyboard 2 (2P) | Xbox / PS Gamepad (Plug & Play) |
| :--- | :---: | :---: | :---: |
| Move / Jump / Crouch | `W / S / A / D` | `↑ / ↓ / ← / →` | D-Pad / Left Stick |
| Light / Special (`A`) | `J` | `Num 1` | `X` / Square |
| Heavy / Hold Charge (`B`) | `K` | `Num 2` | `A` / Cross |
| Spirit Guard (`C`) | `L` | `Num 3` | `Y` / Triangle |
| Backdash (`X`) · Lane (`Y`) · Dash (`Z`) | `U / I / O` | `Num 4 / 5 / 6` | `B` / `LB` / `RB` |
| Start / Pause | `Enter` | `Num 0` | `Start` / `Options` |

**In-Match Hotkeys (HD-2D Client)**: `F1` Cycle HD-2D / Sony PVM CRT / 1994 Raw · `F2` HDR Bloom · `F3` Soft Shadows · `F4` Vector HUD · `F5` Instant Rematch · `F6` Cel-4x / Pixel Sprites · `F7` Toggle External L4 Pack (`Ctrl+F7` Hot-Reload Studio Pack/Stage) · `F9` Random Opponent & Stage · `F10` Live 68000 Hardware Hitboxes (`H` in BizHawk) · `F11` Toggle AI Takeover · `F12` PNG Screenshot · `Alt+Enter` Fullscreen · `Space` Pause Replay.

</details>

---

## 💾 ROM Compatibility (No ROM Included)

This repository and its releases **do not include or link to any copyrighted ROM files**. Bring your own legally owned copy:

| Status | ROM Version | Size | CRC32 | Verification |
| :---: | :--- | :---: | :---: | :--- |
| 🟢 **Verified** | **Japan Original** (1994 SEGA · No-Intro: `Yu Yu Hakusho - Makyou Toitsusen (Japan)`) | `3,145,728 B` | `71CEAC6F` | **100% Native Parity** (Official Ranked & Hall of Fame · 60Hz NTSC · Character Mod Certified) |
| 🟢 **Verified** | **Brazil Official *Sunset Fighters*** (1999 Tec Toy · No-Intro: `Yuu Yuu Hakusho - Sunset Fighters (Brazil)`) | `3,145,728 B` | `FE3FB8EE` | **100% Combat Engine Parity** (0-byte diff across 2.25 MB combat engine · 60Hz NTSC · Character Mod Certified) |
| 🟢 **Verified** | **Simplified Chinese (SimuTianxia 2002)** (`.smd` auto de-interleaved) | `3,145,728 B` | `3AFFA6CC` | **100% Native Parity** (0-byte diff across 2.32 MB combat engine · JP↔CN cross-ROM replays bit-exact) |
| 🟡 **Compatible** | Fan English translations / other ROM hacks | — | — | Playable directly (use **Settings → Manual Entry** if intro menus differ; Ranked & Character Mods require a 🟢 Verified ROM) |

---

## 🤖 AI Roster, Verified V3.0 Benchmarks & Fair Play

### AI Engines Available in `v3.0.6`
| HUD Badge | Role | Key Characteristics |
| :---: | :--- | :--- |
| **`V3.0S` / `V3.0A` / `V3.0B` / `V3.0C`** | **Flagship In-Round Adaptive Clean 1v1 AI** | 16-dim "Three-Strikes" tactical memory · 4 emergent niches (`NASH / ANTI / BRKR / WILD`) · Bans Dash-B spam, instant `22` & lane-trap throws · Self-healing Single-Lane · Native dizzy mash · `models/v30_duel.onnx` (`11.76 MB`, `~0.33 ms/step` CPU) |
| **`V1.5`** *(core `V5.0`)* | **Multi-Target Crowd Specialist** | Standalone 6M-param attention network built for `1v3`, `2v2`, and `4P FFA` (`models/v50_crowd.onnx`, `~0.81 ms/step`) |
| **`V1.6`** *(core `V6.4`)* | **Unrestricted 4-Style 1v1 AI** | Allows full legacy Dash-B pressure across 4 personas (Rushdown / Zoning / Trickster / Counter; `models/v64_styles.onnx`, `~0.34 ms/step`) |
| **`CP`** | **1994 Original ROM CPU** | Native built-in 1994 game CPU (`SUPER / HARD / NORMAL / EASY`) |

### Verified Dual-Blind Benchmarks (Native Genesis Plus GX 68000 Core)
- **V3.0 In-Round Adaptive 1v1 Mastery (`models/v30_duel.onnx`)**:
  - **`V3.0S` (4f Grandmaster)**: Beats `V2.8` **`62.7%` (`+27.6` avg HP diff)**; Super hit accuracy **`81%–86%`**; **`0.0` off-lane whiffs**; **`8/8 (100.0%)`** human-stress exploit archetypes swept;
  - **`V3.0A` (8f Pro — Recommended)**: **`-60%`** mid-round switch hits after meta-adaptation distillation; **`100%`** single-lane anti-Dimension-Sword;
  - **`V3.0B` (12f Veteran)**: **`63.6%`** vs `V6.4` Clean; **`V3.0C` (16f Casual)**: **`88.6%`** vs 1994 Super CPU and **`100%`** anti-zoner / single-lane anti-Dimension-Sword;
  - **121-Fighter Online Ranked AI Pool**: Calibrated smooth ladder spanning **Elo `1000` (1994 Super CPU baseline) → `1900+` (`V3.0S` peak)** across all 11 characters;
  - **Pure-CPU ONNX Parity**: `2.59e-4` max logit diff vs PyTorch across all 352 combinations and `0.00e+00` bit-exact `InRoundAdaptTracker` parity in [`core/yyh_infer.py`](core/yyh_infer.py).
- **1v3 & 1v2 Super CPU (`V5.0` / `V1.5`, Unseen Matchups)**: **`145/165 (87.9%)`** unseen 1v3 matchups (`30/30` sweeps by Kurama & Jin) · **`55/55 (100.0%)`** unseen 1v2 matchups.

### Fair-Play Verification & Technical Boundaries
All emulator interface code ([`hd_client/`](hd_client/), [`lua/play_vs_ai.lua`](lua/play_vs_ai.lua), [`core/yyh_infer.py`](core/yyh_infer.py), [`online_server/`](online_server/)) is **100% source-available** for independent audit:
1. **Zero In-Combat Memory Cheats**: Never modifies HP, spirit, positions, stun, hitboxes, invulnerability, or frame data during combat.
2. **100% Legal 6-Button Pad Input**: Controls fighters exclusively through standard Sega 6-button joypad states (including native `0x01A28E` dizzy-shake inputs).
3. **Fixed Human-Scale Cadence (`4f`–`16f`)**: Decisions occur every 4 frames (`~66.7 ms`) at peak (`8f/12f/16f` in neutral for `V3.0A/B/C`) — never 1-frame input-reading scripts.
4. **Honest Technical Disclosure**: Reads public 68000 RAM battle state (RAM-state RL rather than raw-pixel CNN); match-builder bytes are written solely at match init to skip menus and lock 4P team/port slots; pure CPU ONNX inference runs at **`~0.33–0.81 ms/step`**.

---

## 🏆 Human Challenger Hall of Fame

> 1994 Super CPU is decades old. **How does `V3.0S` hold up against Fightcade & tournament veterans?** Come test yourself in **FT10** or the **11-Fighter 1CC Gauntlet**!

| Challenger ID | Main Character | Challenge Tier (Badge) | Result (Human : AI) | Video & Replay Proof |
| :--- | :---: | :---: | :---: | :--- |
| *First Hall of Fame spot is open!* | — | `V3.0S` Master / `V1.6` | — | [Submit a `[Hall of Fame]` Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**Rules**: 1v1 FT10 (or 11-Fighter 1CC) vs `V3.0S` or `V1.6` on a 🟢 Verified ROM (`Japan 71CEAC6F`, `Brazil FE3FB8EE`, or `CN 3AFFA6CC`) at 60fps (HD-2D or BizHawk both eligible) with the top AI pixel badge visible; no tournament-banned freeze glitches; submit a YouTube / Bilibili link (plus optional `.yyhrep.gz` replays!) via a `[Hall of Fame]` Issue.

---

## 🎥 Streaming, Video & Community Tournament License

Streamers, YouTubers, Bilibili creators, and FGC tournament organizers are **100% free** to play, stream, record, host human-vs-AI bounties, and create content with `yyh-ai` with zero prior approval — simply credit `github.com/hellojiaru/yyh-ai` / `yyh-ai.com`. Commercial resale, paid bundles, or bundling with copyrighted ROMs is strictly prohibited.

---

## ⚖️ Licensing & Source-Available Boundaries

| Component | License | Notes |
| :--- | :---: | :--- |
| Electron 3.0 Unified Client ([`electron_client/`](electron_client/)), Local API / Multi-Seat Runtime / Delta Updater ([`scripts/`](scripts/)), Procedural HD-2D Client ([`hd_client/src/`](hd_client/src/)), Rollback Lobby Server ([`online_server/`](online_server/)), 3 Embedded Mod Studios ([`character_studio/`](character_studio/), [`hd_studio/`](hd_studio/), [`stage_studio/`](stage_studio/)), [`.agents/skills/`](.agents/skills/), Lua Bridge, Inference Runtime (`core/yyh_infer.py`) & ONNX Weights | **YYH-AI Source-Available Non-Commercial v1.0** ([`LICENSE`](LICENSE)) | **Full source published for audit & 100% free for personal play, streaming, non-commercial research, free community tournaments, and original Mod creation** (creators retain 100% ownership of original `.yyhchar` / `.yyhstage` / `.yyhpack` / `.yyhrep.gz` outputs); **post-`76e73f0` (`v2.1.0+`) releases strictly prohibit commercial use, third-party platform/lobby/box integration, SaaS hosting, and rebranded redistribution** (`v1.0.0`–`v2.0.0` snapshots retain their originally shipped licenses; AI weights have always been non-commercial) |
| Genesis Plus GX Core DLL & Read-Only VDP/Input/Audio Hooks ([`hd_client/core_hook/`](hd_client/core_hook/)) | **Genesis Plus GX Non-Commercial** | Unmodified upstream (`51348f6`) + hooks, with corresponding upstream source archive in every Release; see [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| Bundled Unmodified Electron 35, [BizHawk 2.11.1](https://github.com/TASEmulators/BizHawk), SDL2, stb, Python 3.12, NumPy, Pillow, ONNX Runtime | **MIT / zlib / BSD / PSF / HPND** | Full third-party notices in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| RL Training Framework & Reward Engineering | **Closed / Proprietary** | Private research codebase |
| Commercial Game ROMs / Savestates / Third-Party IP Art Packs | **Not Included** | Copyright 1994 Treasure / SEGA / Yoshihiro Togashi / Studio Pierrot / Shueisha; see [IP Compliance Guide](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md) |

---

## 🙏 Credits & Contact

- Endless respect to **Treasure / SEGA** for creating a 1994 masterpiece decades ahead of its time, and to the global *Yu Yu Hakusho* / *Sunset Fighters* community on Fightcade, Youju, Bilibili, and Treasure Fighters.
- Powered by [**Genesis Plus GX**](https://github.com/ekeeke/Genesis-Plus-GX), [**Electron**](https://www.electronjs.org/), [**SDL2**](https://www.libsdl.org/), [**stb**](https://github.com/nothings/stb), [**BizHawk**](https://github.com/TASEmulators/BizHawk), [**ONNX Runtime**](https://github.com/microsoft/onnxruntime), and [**Pillow**](https://python-pillow.org/).
- **Official Site**: [https://yyh-ai.com](https://yyh-ai.com) · **Creator**: **暴走的回车 | Runaway Enter Key** — [Bilibili](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **Community QQ Group (CN)**: **幽游白书MD开源技术交流群** (`958687155`) — AI matchups, netplay, replay sharing, Mod Studios & technical discussion (strictly no commercial ROM sharing).
- **Bug Reports / Replays / Challenges**: Open a [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)!
