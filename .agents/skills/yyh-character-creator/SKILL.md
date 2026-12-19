---
name: yyh-character-creator
description: >-
  Community-portable end-to-end playbook (v2.2) to triage creation routes (vanilla move tuning, HD skin,
  vanilla skill mod, or original fighter), adapt to any AI environment (local, no-image relay, or web chat),
  co-create safely with revisioned saves & snapshots/rollback, apply 1994 Treasure pixel/palette/cadence DNA
  without template bloat, pass Honest Multi-Dimension Acceptance (BizHawk or pure-RAM native_libretro),
  and deliver cleanly with separated export / playtest-install / activate.
---

# YYH Original Character Creator (v2.1) — Zero-Barrier Community Playbook

Use this skill whenever asked to **design, build, iterate, audit, or deliver a brand-new Original Custom Character (`.yyhchar`)** for *Yu Yu Hakusho: Makyou Toitsusen* (1994 Mega Drive) using **YYH Character Studio v2.1**.

> **Zero-Copyright & Mod-Only Law (NEVER Violate)**
> - **NEVER** modify or write any `.md` ROM file to disk.
> - **NEVER** extract, bundle, or store vanilla ROM sprites, palettes, portraits, kanji, or voices inside `projects/` or `.yyhchar`.
> - All test runs mount strictly in volatile RAM over a player-supplied verified Official ROM (`71CEAC6F` / `FE3FB8EE` / `3AFFA6CC`). Exported `.yyhchar` packages MUST contain only 100% original or properly licensed project assets.

---

## 0. Fast 3-Route Triage & Environment Auto-Probe (DO THIS FIRST!)

### 0.1 Route Triage — Don't Force a 117-Slot Scratch Build When a Lighter Route Fits Better!
Before building from scratch, confirm which of the 3 routes actually matches the player's goal:
1. **Route A — Vanilla Appearance Reskin / Genderbend / Anime Skin (~10 min, keeps 100% vanilla feel)**
   - Example: *"Female Younger Toguro (Toguro-Mei) with identical moves"*, *"Skirt Chu"*, *"Anime-style Yusuke outfit"*.
   - **Redirect immediately to HD Pack Studio (`19960`)** and follow [../yyh-hd-pack-creator/SKILL.md](../yyh-hd-pack-creator/SKILL.md) (lock Portrait + Sheet 1 first, then run `api.align_vanilla_geometry()` + `api.geometry_audit()` so zero frames jump in size!).
2. **Route B — Vanilla 11-Fighter Skill / Balance Overhaul (~15 min, ZERO drawing required!)**
   - Example: *"Give Genkai Spirit Mirror Reflect"*, *"Give Sensui 3-Red-Ball Kick"*, *"Unlock Red-HP supers"*.
   - **Follow [../yyh-vanilla-fighter-mod/SKILL.md](../yyh-vanilla-fighter-mod/SKILL.md)** (`create_vanilla_project(..., skill_mode="hybrid")`).
3. **Route C — Brand-New 100% Original Fighter (`.yyhchar`)**
   - Continue below!

### 0.2 Tool-Agnostic Environment Auto-Probe & Human-in-the-Loop Relay
Community players use many different setups (Codex, Antigravity, Claude Code, Cursor, TraeWork, Qoder, MiniMax Code, WorkBuddy, Qwen Code, or web chat AI). **Probe what you have first and pick the matching mode**:
- **Full-Auto Local Agent** (local HTTP/shell + image generation + TTS): Connect directly to `http://127.0.0.1:19940` (`StudioClient.local()`), generate sheets, import, test, and install end-to-end.
- **No-ImageGen Agent (Human-in-the-Loop Art Relay)**: Do **NOT** fail or draw stick-figure placeholders! Output exact **copy-pasteable `4×4` sprite-sheet generation prompts** (pure flat `#FF00FF` magenta or `#00FF00` green background, 1994 16-bit anime cel shading, facing RIGHT, locked character anchor) for the player to run in JiMeng (即梦) / Doubao (豆包) / NanoBanana / Midjourney. Once the player provides the PNG path (or drops it in Studio), import with `preset="treasure_1994", lock_scale=True`!
- **No-TTS / No-Audio Agent**: Call `api.synth_default_voices(pid)` so all 8 Z80 slots work immediately, AND hand the player a concise **8-line short-shout script card** (each `< 0.9s`, `super < 1.5s`) so they can either record directly via Studio's built-in microphone button or upload TTS clips later.
- **Missing Emulator**: If BizHawk is absent, `auto_acceptance` automatically falls back to the pure-RAM **`native_libretro`** runner (`genesis_plus_gx_hd.{dll,dylib,so}`, zero BizHawk / zero ffmpeg required). If NO runtime runner or official ROM is available, `auto_acceptance` honestly reports `ok=False, runtime.status="not_run"` — NEVER claim full acceptance passed when runtime scenarios did not run! Complete static stages, save a snapshot, and explicitly list unverified runtime items.
- **Concurrent Human + Agent Safety (v2.2)**: Always save a snapshot (`api.create_snapshot(pid, ...)`) before major edits, and pass `base_revision` (or use granular PATCH/PUT endpoints) so you never overwrite edits the player made in the Studio UI.

---

## 1. Studio Discovery & Starter Archetypes (Escape the `azure_fang` Clone Trap!)

1. **Discover live capabilities first**:
   ```python
   from character_studio import StudioClient

   with StudioClient.local() as api:
       rom = api.rom_status()
       assert rom["ok"], f"Official ROM missing: {rom}"
       meta = api.meta()  # Check starter_templates, skill_forge_presets (14), budgets
   ```
2. **Choose the right starter skeleton (`clone_from`) — DO NOT blindly keep all 7 `azure_fang` filler moves**:
   - **`clone_from="minimal_4slot"` (RECOMMENDED DEFAULT)**: Verified 192-anim / 181-hitbox skeleton with **authentic `30f` walk cadence** and only 4 core skill slots enabled (3 filler slots like `fusion_heal` / `air_barrage` / `sky_strike` start disabled — official 1994 fighters rarely have 7 moves; design with subtraction!).
   - **`clone_from="jinrai"`** (if available locally): 100% original Thunder-Iaido reference skeleton with kickable stakes, `$A300` parry, decoy lane-switch, and 4-way steerable self-absorb super.
   - **`clone_from="azure_fang"`**: Full 77-frame / 7-slot sandbox — **MUST** replace/delete ALL leftover `azure_fang` frames, rename/replace ALL demo skills, and upgrade walk `#5` cadence (`>= 24f`)!

---

## 2. 1994 Treasure 11-Fighter Aesthetics, Palette & Rhythm DNA (Hard Benchmarks)

Auditing all 11 official 1994 Treasure fighters revealed **5 measurable secrets** that separate 90-point authentic fighters from 65-point generic mods:

1. **Strict 10+2 Body Palette Law (Eliminates HUD SP-Bar & 2P–4P Bugs!)**:
   - 9-bit CRAM levels: `[0, 34, 68, 102, 136, 170, 204, 238]`.
   - `0` Transparent · `1` Pure Black `(0,0,0)` · `2` Pure White `(238,238,238)` · **`3..5` Warm HUD/Aura ONLY** (NEVER paint `3..5` onto regular body sprites — only on Spirit Charge `#19` aura or FX bursts!) · **`6..15` Character Body Ramps** (3-step primary garment `[6..8]`, 3-step secondary `[9..11]`, 2-step hair/accent `[12..13]`, 2-step warm anime skin `[14..15]`).
   - Always use **`preset="treasure_1994"`** when importing frames or sprite sheets: Studio v2.1 automatically strips green/magenta/solid backdrops, despills 2px halo edges, **locks body pixels strictly to `[1, 2, 6..15]`**, removes 1px quantization speckles, applies **Selective Colored Outlines (`sel-out`)**, and locks ONE uniform scale factor across every cell (`lock_scale=True`)!
2. **Canvas, Physique & VDP Rules**:
   - `112 × 112` 4-bit indexed PNG/NPY, **facing RIGHT** (engine auto-flips left). Torso axis `X=56`, grounded feet `Y=78`.
   - Canonical 1994 heights: **Yusuke `63 px`** (agile teen) · **Kuwabara `71 px`** (balanced martial artist) · **Sensui `80 px`** (tall slender) · **Toguro `84 px`** (hulking powerhouse). Keep standing idle within `62..86 px`; non-crouch attacks must never shrink below `0.78 × idle_height`.
   - VDP cap: `<= 56 tiles/frame` recommended (`<= 60` hard), fighter bank `<= 4096 tiles` (`128 KB`).
3. **Authentic 1994 Walk Cadence & Action Polish**:
   - **NEVER ship an `18f` frantic walk cycle!** Reference official ROM walk cycles: agile fighters **`24..34 ticks`**, poised tall fighters (Sensui) **`36..52 ticks`**.
   - Draw crisp **built-in motion smears / weapon arcs** directly into heavy attack keyframes (`#130`, `#131`, `#134`, `#149`) and a **3-frame animated aura** on Spirit Charge (`#19`) — this is where `idx 3..5` shines!
4. **Authentic `32×32` HUD Portrait & `32×16` Kanji Nameplate**:
   - Use a tight 1990s anime bust close-up facing right and pass **`add_treasure_border=True`** to `api.import_portrait(...)` for the exact 1994 1px black outer + 1px white inner HUD frame!
5. **8-Track Z80 4-bit DPCM Voice Bank (`0x002E0000`, 8 kHz mono, 32 KB / ~8.18s total)**:
   - `0=kiai` · `1=hurt` · `2=proj` · `3=sky` · `4=rush` · `5=blink` · `6=super` · `7=heal`.

---

## 3. Anti-Template Rule-Breaking Combat Design Law (CRITICAL!)

> **NEVER build another "7-Slot Swiss Army Knife + 5-Beat Rush-Explosion Ultimate" clone!**
> Every official 1994 Treasure fighter breaks **ONE distinct engine rule**, and their Ultimate amplifies THAT exact rule:
> - **Hiei**: 4-way steerable Black Dragon that can loop back to **self-absorb** into super-armor + `2×` attack speed!
> - **Sensui**: Floating Red Spheres that he **kicks himself** into 4 trajectories + steerable Sacred Sphere!
> - **Itsuki**: Remote-controlled Shadow Hand + full-screen **255f Time-Stop**!
> - **Elder Toguro / Jin**: Decoy clones + player-steered Tornado/Chainsaw transformations!
> - **Yusuke / Younger Toguro**: Hold-to-charge 8-tier beams & beam clashes!

**Mandatory Phase 1 Design Checklist**:
1. State in **one sentence** which **ONE core combat rule** your fighter breaks, and how opponents counter it.
2. Pick **1–2 signature Skill-Forge v2.1 mechanics** from the **14 built-in presets** / **18 primitives** (read [../yyh-skill-forge/SKILL.md](../yyh-skill-forge/SKILL.md)):
   - `steerable_dragon_absorb` — 4-way D-pad steerable multi-hit summon + pull-back **self-absorb `2×` ATK armor awakening**!
   - `kickable_stake_setup` + `stake_chain_detonate` — 3-distance floating setup props you can **slash/kick at 3 angles** OR **chain-detonate** into sky pillars!
   - `true_parry_counter` — Authentic `$A300` metallic **melee parry** (0 dmg + freeze + warp behind) + `1.5×` projectile reflect!
   - `orbit_body_bombs` — Depth-sorted **orbiting body bombs** that detonate & launch on your next melee hit!
   - `decoy_lane_switch` — Leave a **delayed-fire 1:1 phantom decoy** on your old lane while hopping lanes (`switch_lane`)!
   - `overcharge_reigun_triple` / `time_stop_barrage` — Hold-to-charge guard-grinding beam clash OR real time-stop + free-move setup!
3. **Subtract filler moves**: You do **NOT** need all 7 slots enabled! Disable unused slots (especially never leave a meaningless `fusion_heal` that wastes SP unless healing is genuinely central to the fighter's identity!).

---

## 4. Five-Phase End-to-End Co-Creation Workflow

### Phase 1 — Combat Identity, Silhouette & Rule-Breaking Blueprint
Align with the player in one concise turn: core rule-breaking gimmick, counterplay, physique ruler (`63/71/80/84 px`), 10+2 color ramps, and 4–7 interlocking moves (no filler!).

### Phase 2 — Visual Lock & 5-Anchor Sample Gate (Confirm BEFORE Bulk Art!)
Unless the player already supplied a full sprite pack:
1. Lock character design with a portrait + unified model sheet.
2. Produce **5 low-res MD-scale anchor samples** (**Idle, Walk/Dash, Heavy Normal, Hitstun, Signature Special**) imported via `preset="treasure_1994"` and show them to the player for confirmation BEFORE scaling up to the full pose set.

### Phase 3 — Full Sprite Coverage, Locked-Scale Import, Cadence & Hitboxes
1. Bootstrap project (`clone_from="minimal_4slot"` or `"jinrai"` / `"azure_fang"`), set profile, 10+2 4P palettes (`auto_generate_alt=True`), bordered `32×32` portrait (`add_treasure_border=True`), and `32×16` kanji.
2. Import full original pose library (typically 28–68 distinct frames covering all 49 catalog actions in [references/action_catalog_49.md](references/action_catalog_49.md)) using `import_sprite_sheet(..., preset="treasure_1994", lock_scale=True)` or `import_frame(..., preset="treasure_1994")`. Bind **100% of used ROM slots** (`api.bind_slots`) and delete all unused template frames.
3. Run calibration & check cadence:
   ```python
   api.normalize_frames(pid, target_idle_height=71, center_x=56, ground_y=78)
   api.autofit_hitboxes(pid)
   ```
   Verify Walk (`#5`) cycle is `>= 24 ticks` (e.g. `28–36f` balanced, `36–52f` graceful), plus hand-tune Throw (`#184`), Lane Switch (`#15`), and max-reach attack boxes.

### Phase 4 — Signature Specials, Custom FX & 8-Track Z80 Voices
1. Wire signature moves with `api.install_skill_script(...)` (uses `auto_guard_box=True` automatically for `$A300` parry stances!) + modular archetypes where appropriate. Verify **0 command conflicts** and **0 Linter errors** (`api.lint_skills(pid)`).
2. Configure the 8-slot Custom FX Workshop (`api.update_fx_style` with `h_mirror`/`hv_quad` tile savings or `api.import_fx_png`).
3. Fill all 8 Z80 voice slots (`api.import_voice` / `batch_import_voices` / `synth_default_voices`), auditioning `1=hurt` and `6=super` after 8 kHz 4-bit DPCM encoding and verifying zero rapid-hit preemption (place `play_voice` at `at_kf(0, tick=1)` rather than `on_enter` alongside FX!).

### Phase 5 — Honest Multi-Dimension Acceptance, Player Feedback & Separated Delivery
1. **Run Honest Acceptance (`auto_acceptance`)**: Checks `technical`, `content` (rejects blank placeholders & untouched/renamed template copies), and `runtime` (via BizHawk or pure-RAM `native_libretro`, strictly reconciling every `case_id` with zero silent truncation!):
   ```python
   acc = api.auto_acceptance(pid)
   # Check all 5 independent dimensions: technical, content, runtime, review, delivery
   assert acc["ok"] and acc["zero_rom_modified_on_disk"]
   # Visually inspect acc["acceptance_sheet_path"] AND contact_sheet.png via read_file!
   ```
   - Never treat `run_emulator=False` or `runtime.status == "not_run"` as passed!
2. **Playtest, Feedback & Round-2 Iteration**:
   - Let the player playtest and record feedback (`POST /api/v1/projects/{pid}/review/feedback`); save a snapshot before each refinement round so the player can roll back to any prior round as a fresh revision anytime.
3. **Separated Export / Playtest Install / Activation**:
   ```python
   # Install for playtest WITHOUT hijacking the player's currently active mod!
   delivered = api.export_and_install(pid, activate=False)
   # Pass activate=True ONLY after the player confirms they want this mod set active in Launcher.
   ```
   Deliver the package path, matching SHA-256, before/after comparison, updated move command sheet, and an honest list of any unverified gaps.

---

## On-Demand Reference Guides
- [references/action_catalog_49.md](references/action_catalog_49.md) — Full 49-action catalog table, Lane Switch `#15`, Throw `#184`, Dual-Custom HUD checks.
- [references/specials_ultimate_and_voice_qa.md](references/specials_ultimate_and_voice_qa.md) — Special & Ultimate timeline QA, 8-track Z80 DPCM voice bank spec, voice preemption fixes.
- [references/acceptance_and_delivery_template.md](references/acceptance_and_delivery_template.md) — 4-stage acceptance gate & delivery checklist.
- [../yyh-skill-forge/SKILL.md](../yyh-skill-forge/SKILL.md) — Full 18-primitive / 14-preset 68000 Skill-Forge v2.1 API & 6 hardware linter traps.
