---
name: yyh-character-creator
description: >-
  Community-portable end-to-end playbook to co-create, draw/import sprites & palettes, lock visual
  samples before scaling up, cover all 117 slots / 49 catalog actions / 181 hitboxes, author 7
  tactical specials (modular archetypes + Skill-Forge 68000 scripts) with complete Ultimate hit
  arcs, craft 8-slot custom FX & 8-track Z80 DPCM voices (with preemption checks), pass the 85+/100
  Quality Audit & 4-stage real-hardware acceptance (including continuous intro-to-results duel
  recording), and export/install a brand-new Original Custom Character (.yyhchar) for Yu Yu
  Hakusho: Makyou Toitsusen (Mega Drive Character Studio v2.0).
---

# YYH Original Character Creator (v2.0) — Community Co-Creation Playbook

Use this skill whenever asked to **design, build, iterate, audit, or deliver a brand-new Original Custom Character (`.yyhchar`)** for *Yu Yu Hakusho: Makyou Toitsusen* (1994 Mega Drive) using **YYH Character Studio**.

> **Zero-Copyright & Mod-Only Law (NEVER Violate)**
> - **NEVER** modify or write any `.md` ROM file to disk.
> - **NEVER** extract, bundle, or store vanilla ROM sprites, palettes, portraits, kanji, or voices inside `projects/` or `.yyhchar`.
> - All test runs mount strictly in volatile RAM over a player-supplied verified Official ROM (`71CEAC6F` / `FE3FB8EE` / `3AFFA6CC`). Exported `.yyhchar` packages MUST contain only 100% original or properly licensed project assets.

---

## 1. Studio Discovery & Tool-Agnostic Graceful Degradation

1. **Discover live capabilities first** (never assume hardcoded counts or budgets if the Studio upgrades):
   - HTTP REST: `GET /api/v1/meta`, `GET /api/v1/agent-guide`, `GET /api/v1/openapi.json` (default `http://127.0.0.1:19940`, auto-probed on launch).
   - Zero-boilerplate Python SDK (when running locally inside the repo):
     ```python
     from character_studio import StudioClient

     with StudioClient.local() as api:
         rom = api.rom_status()
         assert rom["ok"], f"Official ROM missing: {rom}"
         guide = api.agent_guide()
     ```
2. **Player-chosen creative stack**: Art style, art pipeline (hand-drawn, procedural pixel art, commissioned sheets, AI-assisted, or hybrid), voice language (CN/JP/EN/non-verbal kiai), TTS/recording vendor, and screen-recording tools are **project inputs chosen by the player**, not fixed dependencies.
3. **Graceful degradation under missing tools**:
   - Missing image-gen/TTS plugins or emulator? Reuse player-provided assets, complete every reachable stage (API wiring, normalization, hitboxes, linter, audit, export), and **explicitly list every unverified gap** in the delivery report.
   - Missing audio-listening capability? Render DPCM previews + real-match audio clips for the player to audition, and pair them with waveform checks and Z80 frame trigger logs to verify timing, duration, and truncation.

---

## 2. Mega Drive Hardware & Studio Accounting Rules

1. **Inventory Accounting (Do NOT Conflate Counts)**:
   - Template baseline (`azure_fang`): **117 base meta-sprite slots** (plus expansion slots if specials need them), **192 animation table entries** (includes reuses & derivations), **181 hitbox table entries**, and **49 named real-hardware catalog actions** (`ANIM_CATALOG`). Always confirm current counts from `/api/v1/meta`.
   - Every used base slot MUST bind to your character's original frames; **delete all unused template frames** and verify animation/frame/hitbox references leave zero template residue.
2. **Sprite Canvas & Physique Calibration**:
   - `112 × 112` 4-bit indexed PNG/NPY (`0..15`), ALWAYS drawn **facing RIGHT** (engine auto-H-flips left).
   - Torso axis `center_x = 56`; grounded load-bearing feet touch `ground_y = 78`; air/tumble/knockdown frames follow their animation coordinates around `Y=56`.
   - Canonical standing heights: **Yusuke `63 px`** (standard teen), **Kuwabara `71 px`** (recommended adult martial artist default), **Sensui `80 px`** (tall slender). Keep standing idle within `62..86 px` and never let non-crouch attacks shrink below `0.78 × idle_height`.
   - VDP tile budget: recommended `<= 56 tiles/frame`, hard cap `60..64` (read `/api/v1/meta`), fighter bank `<= 4096 tiles` (`128 KB`).
3. **9-bit CRAM Palette & HUD Law (16 Colors)**:
   - Channels snap to `[0, 34, 68, 102, 136, 170, 204, 238]`.
   - `0` Transparent · `1` Black outline `(0,0,0)` · `2` Pure white `(238,238,238)` (HUD borders, kanji, eye glints) · `3..5` Warm red/orange/gold HUD tones · `6..15` Character signature colors.
   - Call `api.set_palettes(pid, p1=my_p1, auto_generate_alt=True)` for HUD-safe 2P/3P/4P swaps.
   - **Runtime HUD Palette Trap**: Always check full/draining/low HP & SP bars with **two custom fighters on screen simultaneously** in the actual target launcher! Shared warm palette overrides can turn the cyan SP bar the same color as the HP bar; never mistake a recorder-only RAM color restore for default launcher behavior.
4. **Hitbox Coordinates**: `{cx, cy, hw, hh}` where `cx` is relative to `center_x=56` (`+` forward) and `cy` is relative to `ground_y=78` (`-` upward).
5. **8-Track Z80 4-bit DPCM Voice Bank (`0x002E0000`, 8 kHz mono, 32 KB / ~8.18s total)**:
   - Verified slot mapping (`character_studio/voice_bank.py`):
     `0=kiai` (`0x06`, normals/charge) · `1=hurt` (`0x07`, heavy hit/knockdown) · `2=proj` (`0x08`, ground/shared air projectile) · `3=sky` (`0x09`, sky strike) · `4=rush` (`0x0A`, rush combo) · `5=blink` (`0x0B`, blink/counter) · `6=super` (`0x0C`, ultimate super) · `7=heal` (`0x0D`, heal/recovery).

---

## 3. Six-Phase End-to-End Co-Creation Workflow

### Phase 1 — Combat Identity & 7-Slot Role Blueprint
Before drawing or coding anything:
1. State in **one sentence** how the character gains advantage and how opponents counter them.
2. Lock silhouette, posture, physique, signature weapon/garment, primary color, iconic move, and how the Ultimate wins.
3. Assign all **7 skill slots** (`rush_combo`, `ground_projectile`, `air_barrage`, `sky_strike`, `blink_clones`, `fusion_heal`, `super_storm`) so every slot serves a distinct tactical purpose without overlap.

### Phase 2 — Visual Lock & Small-Sample Confirmation Gate (Confirm BEFORE Bulk Art!)
Unless the player already supplied a complete sprite pack:
1. Lock the character's design with a portrait or unified model sheet (mandatory when garments/weapons have fixed proportions).
2. Produce **low-res MD-scale samples first** for 5 anchor categories: **Idle, Movement (walk/dash), Heavy Normal, Hitstun, and Signature Special** — present them as a contact sheet, keyframe strip, GIF, or short clip.
3. Wait for player confirmation on silhouette, proportions, palette, and motion rhythm **before** generating the full pose library.

### Phase 3 — Project Bootstrap, Full Sprite Coverage, Normalization & Hitboxes
1. Create project (`clone_from="azure_fang"` for the verified 192-anim / 181-hitbox skeleton), customize profile, 16-color 4P palettes, original `32×32` portrait, and `32×16` kanji nameplate (`api.create_project`, `update_profile`, `set_palettes`, `import_portrait`, `generate_kanji`).
2. Import complete original poses (typically 24–36+ distinct frames covering neutral, movement, normals, specials, reactions, cinematics) via `import_frame(..., preset="ai_concept")` / `import_sprite_sheet` / `batch_import_frames` (`mode="ground"` vs `mode="air"`), bind **100% of used ROM slots** via `api.bind_slots`, and delete all leftover `azure_fang` frames.
3. **Mandatory Calibration**:
   ```python
   api.normalize_frames(pid, target_idle_height=71, center_x=56, ground_y=78)
   # Optional whole-fighter rescale later: api.scale_all_frames(pid, target_stand_height=71, also_autofit_hitboxes=True)
   api.autofit_hitboxes(pid)
   ```
4. **In-Motion & Edge-Case Polish** (read [references/action_catalog_49.md](references/action_catalog_49.md)):
   - Check breathing, walk stride vs actual `walk_speed` (no foot sliding), jump anticipation/landing center of gravity, edge clipping/fringing/banding on wide swings & knockdowns.
   - Hand-tune key hitboxes (`update_hitbox`) and animations (`update_animation`) after auto-fit — especially motion offsets (`dx/dy`), facing flips, crouching/low stances, and max-reach active frames.
   - Explicitly test **Lane Switch (`#15`)** (front↔back, L/R, corners, landing & control return) and **Throw (`#184`)** (point-blank grab vs just-out-of-range whiff, both sides, snap positions, throw point, damage, knockdown, wakeup).

### Phase 4 — Physics, 7 Specials, Ultimate Hit Arc & Custom FX
1. Tune combat physics (`api.update_physics`: `walk_speed`, `jump_velocity`, `gravity`, `air_speed`, `dash_impulse`, `dizzy_threshold`, `weight`).
2. Get all **7 specials** working first with Studio's **9 modular archetypes** (`api.update_skills`). When a move requires bespoke mechanics (counter stance window, hit-confirm follow-up chase, multi-stage ultimate finisher, projectile reflection, time-stop, hold-charge beam), switch to `custom_script` and consult [../yyh-skill-forge/SKILL.md](../yyh-skill-forge/SKILL.md).
3. **Ultimate (`super_storm`) Full Hit-Arc Law**: Design a complete sequence — *readable startup → catch/engage → hit progression → climactic finisher → recovery* — plus explicit whiff / blocked / interrupted recovery windows. Verify multi-hit continuity across close/mid/edge/corner/L-R/guarded/cross-lane spacing and confirm SP deducts only once.
4. Check command conflicts (`command_conflicts == 0` warnings), adjacent-motion misfires, turnaround inputs, and ground/air jump-landing boundary inputs. **Save a known-good `.yyhchar` regression snapshot** before iterating on mechanics, and update the move list whenever inputs change.
5. Configure the **8-slot Custom FX Workshop** (`api.update_fx_style` with optional `h_mirror`/`hv_quad` VRAM tile savings, or `api.import_fx_png`). Verify large bright FX alongside enemy projectiles and HUD for VRAM corruption or flicker.
   - Detailed per-slot & Ultimate checklist: [references/specials_ultimate_and_voice_qa.md](references/specials_ultimate_and_voice_qa.md).

### Phase 5 — 8-Track Z80 DPCM Voice Bank & Preemption Audit
1. **Audition the 2 hardest slots first**: `1 hurt` (interrupted-breath impact) and `6 super` (must stay intelligible over BGM + combat SFX).
2. Fill all 8 slots via `api.import_voice` / `batch_import_voices` (or `api.synth_default_voices`), trimming silence, taming plosives/sibilance, and tuning pitch/gain (`api.update_voice_params`).
3. **Always judge voice quality AFTER 8 kHz 4-bit DPCM encoding AND inside the real in-game mix** — prefer crisp onsets and clear accents over long breathy lines to fit the 32 KB / 8.18s budget.
4. **Dual-Fighter Voice Preemption Check**: Verify all 8 tracks actually play in real combat, AND test simultaneous attacks/hits/supers. Rapid multi-hit moves can have their super shout immediately cut off by subsequent hit/hurt SFX — inspect Z80 trigger logs + raw game audio and shift `play_voice` to a safe keyframe or short gap. Re-verify after any animation, FX, or audio change!
   - Full voice table & troubleshooting: [references/specials_ultimate_and_voice_qa.md](references/specials_ultimate_and_voice_qa.md).

### Phase 6 — 4-Stage Acceptance, Target-Entry Reload & Delivery
Follow [references/acceptance_and_delivery_template.md](references/acceptance_and_delivery_template.md) to complete all 4 gates:
1. **Static Studio Gate**: `lint_skills` (`error_count == 0`), `quality_audit` (`score >= 85`, `hard_errors == []`), `validate` (`errors == []`), `verify_mod` (`zero_rom_modified_on_disk is True`), plus visual inspection of `contact_sheet.png` and boxed animation strips (`#0, #6, #19, #128, #130, #160, #164, #170`).
2. **Clean-Savestate Scenario Matrix**: Run `api.run_bizhawk_test(pid, ...)` (supports `opponent_mod_id` for Dual-Mod checks!) covering movement, guard, throw, hit reactions, all 7 specials, all 8 voice tracks, L/R facing, both lanes, corners, spacing, hit & failure branches; visually inspect captured screenshots. Explicitly separate live-triggered actions from isolated-playback checks.
3. **Continuous Intro-to-Results Duel**: Record a full continuous match with raw game audio (`api.record_showcase_video` or target launcher capture), confirming HUD/SP colors, 7 specials, dual-super coexistence, voice/FX stability, and clean match settlement; log ROM version, character version, and package SHA-256.
4. **Export, Target Reload & Honest Delivery**:
   ```python
   pkg = api.export_yyhchar(pid, f"character_studio/projects/{pid}/build/{pid}.yyhchar")
   # If user asks to install:
   api.install_mod_to_launcher(pid, activate=True)
   ```
   When installing, reload from the actual target entry point to confirm the installed package matches the verified `.yyhchar`. Deliver the package, up-to-date 7-move command sheet, video/evidence summary, and an honest list of any untested routes or known limits.

---

## On-Demand Reference Guides (Load Only When Needed)
- [references/action_catalog_49.md](references/action_catalog_49.md) — Full 49-action catalog table, coverage log format, isolated-vs-live reachability notes, Lane Switch `#15`, Throw `#184`, and Dual-Custom HUD checks.
- [references/specials_ultimate_and_voice_qa.md](references/specials_ultimate_and_voice_qa.md) — 7-slot special acceptance matrix, Ultimate full hit-arc timeline audit, verified 8-track Z80 DPCM voice bank spec, and voice preemption fixes.
- [references/acceptance_and_delivery_template.md](references/acceptance_and_delivery_template.md) — 4-stage acceptance gate table, evidence & hash template, graceful-degradation reporting checklist, and Cen Xian / Lu Zhao case-study patterns.
- [../yyh-skill-forge/SKILL.md](../yyh-skill-forge/SKILL.md) — Programmable 68000 `custom_script` primitives, 5 hardware linter traps, and presets.
