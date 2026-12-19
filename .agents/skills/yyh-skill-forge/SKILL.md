---
name: yyh-skill-forge
description: >-
  Design, compile, and BizHawk-verify hardcore 1994 Mega Drive custom combat mechanics
  for Yu Yu Hakusho: Makyou Toitsusen (Character Studio v2.0 Skill-Forge API).
  Use whenever implementing complex skill mechanics beyond basic UI tuning — such as
  projectile reflection (Genkai Spirit Mirror Reflect / 灵光镜反冲), multi-shot / staggered
  fan beams (Dual Rei-Gun, 9-pellet Spirit Wave, 3-Red-Ball Kick), hold-to-charge guard-grinding
  beams & beam clashes (`hold_charge_beam`), counter stances, enemy time-stop supers,
  homing/gravity projectiles, clone decoys, teleport behind, or armor/attack buffs —
  for either Vanilla Fighter Skill Mods (Hybrid/Replace) or Original Custom Characters.
---

# YYH Skill-Forge (v2.1) — Programmable 68000 Combat Mechanics Guide

This skill teaches AI Agents how to author **hardcore, 100% zero-ROM-asset 68000 combat mechanics** in *Yu Yu Hakusho: Makyou Toitsusen* using Character Studio v2.1's **Skill-Forge Primitive Compiler** (`character_studio/skill_forge.py` — **11 Condition Gates, 18 Action Primitives, 14 Built-in Presets, 6 Hardware Linter Traps**), REST API, Python SDK (`StudioClient.local()`), and Headless BizHawk Harness (`run_bizhawk_test` / `auto_acceptance`).

- Creating a **brand-new Original Fighter** end-to-end? Also read `.agents/skills/yyh-character-creator/SKILL.md`.
- Overhauling an **Official 1994 Vanilla Fighter** end-to-end? Also read `.agents/skills/yyh-vanilla-fighter-mod/SKILL.md`.

> **Mandatory Legal & Architecture Rule**
> - **NEVER** write modified `.md` ROM files to disk.
> - **NEVER** extract or store vanilla ROM sprites, palettes, portraits, kanji, or audio inside `projects/` or `.yyhchar`.
> - Every Skill-Forge mechanic is stored purely as **declarative JSON (`behavior: "custom_script"`, `script: {...}`)** inside `character.json` and compiled to native Motorola 68000 machine code purely in volatile RAM when building a `.yyhpatch`.

For full 1994 engine internals (all 11 fighters' 54 states, 16 sub-objects, and CRAM split palettes), read [docs/ROM_SKILLS_AND_MECHANICS_ATLAS.md](../../../docs/ROM_SKILLS_AND_MECHANICS_ATLAS.md).

---

## 1. Engine Mental Model (68000 Runtime Facts)

- **4 Fighter Slots in WRAM**: `$FF8400` (P1), `$FF8800` (P2), `$FF8C00` (P3), `$FF9000` (P4), stride `0x400`.
- **3 Sub-Object Slots per Fighter**: `+$100`, `+$200`, `+$300` (12 total across all 4 fighters).
- **Safe Fighter Scratch Bytes** (auto-cleared on `on_enter` of every `custom_script`):
  - `$4C(a5)` — active custom skill tag (`0x80 | slot_idx` in Hybrid mode; `slot_idx` in Original/Replace).
  - `$4D(a5)` — 8-bit scratch flags (`bit 0..7`), driven by `once_flag` / `set_flag` / `on_flag`.
  - `$4E(a5)` — auto sub-object slot round-robin cursor (`0..2 -> +$100/+$200/+$300`).
  - `$4F(a5)` — elapsed tick counter (`0..255`) inside current cast.
- **Collision & Ownership Rules (`0x01F21E`)**:
  - A projectile hits a defender iff `$6E(attacker) != $6E(defender)` (team differs), `$9C(attacker) == $9C(defender)` (same lane), and `btst $70(defender), $94(attacker)` is 1.
  - Flipping `$61(proj)` (`eori.b #1`) automatically flips both sprite H-flip (`$24`) and hitbox X-offset inside `0x01EB40`.
- **Authentic 1994 Battle VDP CRAM Lines (`ROM 0x0027FF68`)**:
  - **Line 1** (`cram_line: 1`): Red / Orange / Gold fire & sacred energy (Sensui Red Sphere, Kuwabara Shuriken, Chu Bomb, Kurama Rose).
  - **Line 2** (`cram_line: 2`): Black / Deep-Blue / Cyan spirit & black flames (Genkai/Yusuke Rei-Gun & Spirit Wave, Kuwabara Dimension Sword, Hiei Black Dragon).
  - **Line 3** (`cram_line: 3`): Emerald / Mint demon plant & shadow (Kurama Plant, Itsuki Shadow Hand).

---

## 2. Declarative `custom_script` Schema

A `custom_script` contains up to **16 ordered `rules`**, each with a `when` condition gate and up to **8 `actions`**. Every tick of `State 0x21` (ground) or `State 0x22` (air), matching rules execute sequentially.

### 2.1 Condition Gates (`when.type`)

| `type` | Parameters | Meaning |
|---|---|---|
| `always` | — | Fires every frame while in the skill state |
| `on_enter` | — | Fires on first frame (`kf == 0 && tick == 0`) |
| `at_kf` | `kf` (0..63), `tick` (0..63, default 0) | Fires on an exact animation keyframe & sub-tick |
| `kf_range` | `min_kf`, `max_kf`, `every_n?` (1..32) | Fires throughout keyframes `[min_kf..max_kf]` (optionally every N frames) |
| `on_hit_confirm` | — | Melee/rush attack connected (`$89` bit 0) |
| `on_clean_hit` | `kf`, `include_launch?` | Attack at keyframe `kf` landed cleanly (victim in hurt reaction, excludes guard!) |
| `on_guard_or_hit` | — | Attack connected or blocked (`$89` bit 0 or 3) |
| `on_got_hit` | — | Caster struck during `$A300` parry/counter stance (`$89` bit 2 — Counter Stance core!) |
| `on_button_press` | `buttons`: `"A"\|"B"\|"C"\|"A_OR_B"\|"ANY"` | Newly pressed button edge (`$72`) |
| `on_dir_held` | `dir`: `"U"\|"D"\|"L"\|"R"\|"F"\|"B"` | Held D-pad (`$71`); `F`/`B` auto-flip with facing `$61` |
| `on_flag` | `flag` (0..7), `value` (`1\|0`) | Tests bit `flag` in `$4D(a5)` |

Any `when` object may also set `"once_flag": 0..7` so the rule executes at most once per cast.

### 2.2 All 18 Composable 68000 Action Primitives (`actions[].op`)

1. **`reflect_projectiles`** — Spirit Mirror Reflector (`灵光镜反冲`):
   - Params: `front_range` (8..160, default 62), `back_range` (0..120, default 24), `range_y` (16..160, default 68), `speed_boost` (`"1.0x"\|"1.25x"\|"1.5x"\|"2.0x"`), `negate_vy` (bool), `sp_gain` (0..223), `flash` (bool, triggers native `$01FDBE` spark), `set_flag` (0..7 or null).
2. **`spawn_projectile`** — Custom / ROM Projectile, **D-pad Steerable Summon + Self-Absorb**, OR **Kickable Setup Prop**:
   - Core params: `dx`, `dy`, `vx`, `vy`, `slot` (`1\|2\|3\|"auto"`), `fx_source` (`"custom"\|"rom_native"`), `rom_fx_anim` (0..35), `cram_line` (`1\|2\|3`), `gravity` (-2.0..2.0), `homing_y` (0.0..1.5), `pierce` (bool), `die_on_anim_end` (bool), `arm_frames` (telegraph frames before eruption), `burst_on_hit`, `burst_on_ground`, `finisher`.
   - **v2.1 Treasure-Grade Steerable & Self-Absorb params**: `steer_mode` (`"none"\|"vertical"\|"4way"`), `steer_accel`, `max_speed`, `multi_hit_interval` (e.g. `7` frames for piercing multi-bite), `lifetime` (e.g. `150` frames), `trail_spark` (bool), `self_absorb` (bool — steering your summon back into yourself grants `+36 HP`, `+60 SP`, and 240f super-armor + `2.0×` live attack multiplier!).
   - **v2.1 Self-Interactable Kickable Prop params**: `kickable` (bool — lets caster strike/slash their own floating stake/orb with ANY attack to launch at `↑/N/↓` 3 angles + `+12 SP`!), `kick_vx` (default `8.5`).
   - **Disjoint VRAM Guarantee**: Slots `1 / 2 / 3` use disjoint VRAM tile bases `0x0040 / 0x0058 / 0x0070` (24 tiles each).
3. **`detonate_stakes`** *(v2.1)* — Chain-Detonate All Active `kickable` Props:
   - Params: `fx_mode` (`"sky_pillar"\|"impact_burst"\|"homing_bolt"`), `launch_vx`, `homing_y`, `sound` (`"explosion"`), `shake_frames`, `shake_amp`, `set_flag` (0..7 — lets empty-field fallback trigger if no stakes were active!).
4. **`spawn_fx_burst`** — One-shot FX or Native Particle:
   - Params: `kind` (`"custom_burst"\|"skill_sprite"\|"bomb_wave"\|"super_impact"\|"hit_spark"\|"dash_dust"\|"ground_dust"\|"black_flame"`), `dx`, `dy`, `slot` (1..3), `sound` (`"explosion"`), `sound_delay`.
5. **`camera_shake`** *(v2.1)* — Impact Screen Shake:
   - Params: `frames`, `amplitude` (retains longer active shake automatically).
6. **`time_stop_enemies`** — Full-Screen Enemy Time-Stop (Itsuki `State 0x3D`):
   - Params: `frames` (1..255). Writes `$69(a1) = frames` to all active enemies. Pair with `end_move` to hand full free movement back to the caster during stopped time!
7. **`counter_strike`** — Authentic `$A300` Counter Stance Reaction (Sensui `State 0x2E`):
   - Params: `refund_hp` (0..120), `freeze_enemy` (0..255), `clear_hit_flags` (bool). **MUST** have a non-empty `guard_boxes` layer on the stance's active hitbox (auto-added when installing via `/skills/{slot}/script` with `auto_guard_box=True`!).
8. **`set_velocity`** — Instant Velocity / Dash / Rise:
   - Params: `vx`, `vy`, `mode` (`"set"\|"add"`), `apply_now` (bool).
9. **`steer_velocity`** — Live D-pad Steered Caster Movement (Elder Toguro `0x3E` / Jin `0x38`):
   - Params: `speed_x`, `speed_y`, `allow_x`, `allow_y`.
10. **`teleport`** — Instant Warp (`"behind_enemy"\|"front_of_enemy"\|"forward"\|"back"`, `dist`, `auto_face`).
11. **`spawn_clone_decoy`** — 1:1 Phantom Clone Decoy / Delayed Archer (`dx`, `dy`, `vx`, `vy`, `delay`, `slot`, `action`: `"vanish"\|"fire"`, `fire_vx`, `fire_vy`).
12. **`modify_vitals`** — HP / SP / Spirit-Drain (`self_hp`, `self_sp`, `enemy_sp`).
13. **`buff_aura`** — Absorption-Style Armor & Attack Boost (`set_armor`, `atk_mult`: `1\|2`, `black_flame`).
14. **`equip_body_bombs`** *(v2.1)* — Depth-Sorted Orbiting Body Bombs (Karasu Signature):
    - Params: `bonus_damage`, `charges` (`1..2`), `orbit_style` (`"spiked"\|"spiked_depth"`), `launch_on_hit` (bool), `impact_style` (`"dark_blast"`).
15. **`switch_lane`** *(v2.1)* — Authentic Dual-Lane Hop (`#15`):
    - Cleanly exits ground script into native lane switch while leaving already-spawned decoys/stakes on the original lane!
16. **`overcharge_spirit_gun`** (alias `hold_charge_beam`) — Hold-to-Charge Multi-Tier Guard-Grinding & Beam-Clash Beam.
17. **`nine_dragons_barrage`** *(v2.1)* — Phase-2 Multi-Dragon Homing Barrage (`dragon_count`, `stagger_frames`, `damage_per_dragon`, `chip_per_dragon`, `consume_phase2`, `cram_line`).
18. **Flow Control Ops**:
    - `play_voice` (`voice_slot` 0..7) — place on `at_kf(0, tick=1)` to avoid `$A030` Z80 SFX clobber.
    - `jump_kf` (`kf`), `set_anim` (`anim_id`), `set_flag` (`flag`, `value`), `lane_shift` (`delta`), `end_move`.

---

## 3. All 14 Built-in Zero-Asset Presets (`SKILL_FORGE_PRESETS`)

**Signature Rule-Breaking Archetypes (v2.1 — Recommended for Original Fighters!):**
- `steerable_dragon_absorb` — **4-Way D-pad Steerable Summon + Self-Absorb `2×` ATK Armor Awakening** (`626 + A`, Red-HP Super)
- `kickable_stake_setup` — **3-Distance Floating Kickable Setup Stakes** (`236 + B`, hold `←/N/→`, strike with any move to launch at 3 angles!)
- `stake_chain_detonate` — **Chain-Detonate All Active Stakes into Sky Pillars** (`22 + B`, empty-field telegraph fallback!)
- `true_parry_counter` — **Authentic `$A300` Melee Parry (0 dmg + 32f freeze + warp behind) + `1.5×` Projectile Reflect** (`632 + A`)
- `orbit_body_bombs` — **Depth-Sorted Orbiting Body Bombs + Melee Blast Launch** (`22 + A`, replaces generic heal!)
- `decoy_lane_switch` — **Delayed-Fire 1:1 Phantom Decoy + Native Lane Switch** (`22 + C`)

**Classic Vanilla-Inspired Presets:**
- `spirit_mirror_reflect` — Genkai Spirit Mirror Reflect (`632 + A/B`, `1.5×` reflection + `+20 SP`)
- `dual_reigun` — Staggered 2-shot authentic CRAM Line 2 Rei-Gun (`626 + B`)
- `mega_spirit_wave_9` — 3-wave × 3-way = 9-pellet wide-fan Spirit Wave (`226 + B`)
- `counter_flash_stance` — Counter stance: HP refund + 28f freeze + warp behind + blast (`632 + C`)
- `time_stop_barrage` — 90f full-screen time-stop + twin homing bolts (`2626 + A`)
- `triple_red_sphere` — Sensui 3-Red-Ball Kick (`236 + A/B/C`, 3 separated CRAM Line 1 Red Spheres)
- `overcharge_reigun_triple` — Tap 3-shot Rei-Gun / Hold Overcharge Giant Beam + Guard-Grind & Beam Clash (`236 + A/B/C`)
- `nine_dragons_barrage` — Hiei Phase-2 9-Dragon Serpentine Homing Barrage (`2626 + A/B`)

---

## 4. Standard Agent Workflow

1. **Choose Add-New vs Override-Native in Hybrid Mode**:
   - Call `GET /api/v1/skill-forge/catalog` (or `api.skill_forge_catalog()`).
   - **To ADD a new bonus special** (keeping all native moves unchanged), pick a non-overlapping `(cmd_motion, cmd_button)` (e.g., for Genkai, `632 + A/B` or `226 + B`).
   - **To REWRITE/MOD an existing native move's mechanics** (while keeping all other native moves 100% untouched!), bind a `custom_script` slot to the native move's **exact `(cmd_motion, cmd_button)`** (including `"A/B/C"` for 3-button moves like Sensui's `236 + A/B/C`!) and `anim_id`. In Hybrid mode, `mod_cmd_ground` checks custom slots first so your script cleanly intercepts that single native move!
2. **Dry-Run Validate & Test-Compile**:
   ```python
   res = api.validate_skill_script(my_script)
   assert res["ok"] and res["compiled_engine_bytes"] <= res["engine_budget_bytes"]
   ```
3. **Install onto a Skill Slot** (`rush_combo`, `ground_projectile`, `air_barrage`, `sky_strike`, `blink_clones`, `fusion_heal`, or `super_storm`):
   ```python
   api.install_skill_script(
       pid,
       "sky_strike",
       preset="spirit_mirror_reflect",  # or script=my_script
       cmd_motion="632",
       cmd_button="A/B",
       sp_cost=16,
       anim_id=165,
       auto_hybrid=True,
   )
   ```
   - Tip: When adding ONLY 1 custom skill to a Vanilla Hybrid Mod, set unused extra slots (`enabled: False`) so they don't hijack native inputs!
4. **Verify Compliance + Real BizHawk Execution (`api.run_bizhawk_test`)**:
   ```python
   from character_studio import StudioClient

   with StudioClient.local() as api:
       assert api.verify_mod(pid)["zero_rom_modified_on_disk"] is True
       bh = api.run_bizhawk_test(
           pid,
           scenarios=[
               # Example 1: 3-ball spread check (checks pairwise distance + multi-hit drops!)
               {"name": "triple_ball", "distance": 215, "p1_input": "236+A", "observe_frames": 110},
               # Example 2: 2P-vs-1P Spirit Mirror Reflect check (auto-triggers 632+B when P2 Rei-Gun <= 120px!)
               {
                   "name": "spirit_mirror",
                   "distance": 200,
                   "p2_input": "236+A_hold14",
                   "p1_input": "632+B",
                   "p1_trigger_on_p2_proj_dist": 120,
                   "observe_frames": 140,
               },
           ],
       )
       assert bh["ok"] and not bh["crashed"]
       # Visually inspect every screenshot in bh["scenarios"][i]["screenshots"] using read_file!
   ```

---

## 5. Static Hardware Linter (`api.lint_skills`) & Battle-Tested 68000 Rules (v2.1)

Always run `lint = api.lint_skills(pid)` (and check `validate_skill_script(...)["lint_issues"]`)! Studio v2.1 automatically catches the **6 deadliest 1994 Mega Drive hardware traps** before you even boot BizHawk:

1. **`ground_214_blocked` (ERROR)**: Under YYH's 4P free-turning engine, **`214` on a ground special is silently blocked** (pressing Back turns the fighter around before the quarter-circle finishes!). Use `632`, `22`, `236`, `226`, or `626` for ground specials (`214` works ONLY in the air!).
2. **`on_enter_voice_sfx_clobber` (WARNING)**: Putting `play_voice` AND `spawn_fx_burst` both on `on_enter` lets the native SFX overwrite Z80 `$A030` and mute your voice clip! Move `play_voice` to `at_kf(kf=0, tick=1)`.
3. **`vram_slot_overlap` (WARNING)**: Slots `1 / 2 / 3` map to `0x0040 / 0x0058 / 0x0070` (24 tiles each). Oversized FX (`> 24t`, e.g. 48-tile sky pillars) placed in `slot=1` or `slot=2` can overwrite the next slot's VRAM tiles — put oversized FX in **`slot=3`** OR enable `slot_symmetry="h_mirror"` / `"hv_quad"`!
4. **`hit_confirm_dx_too_far` (WARNING)**: Inside `on_hit_confirm`, spawning a projectile with `dx > 36` can spawn it BEHIND a point-blank opponent (`0 dmg`)! Keep `dx <= 28` for close-range hit-confirm follow-ups.
5. **`at_kf_unreachable` / `at_kf_tick_unreachable` (ERROR)**: If keyframe `kf` exceeds the animation length or `tick >= kf["dur"]`, that rule will NEVER fire! Always inspect `api.get_animation(pid, anim_id)["keyframes"]` first.
6. **`counter_missing_guard_box` (WARNING)** *(v2.1)*: An `on_got_hit` melee counter stance (`State 0x21`) requires a native `$A300` `guard_boxes` layer on its active hitbox (otherwise the opponent's attack forces the caster into hurtstun `#32` before `on_got_hit` fires!). Installing via `/skills/{slot}/script` with `auto_guard_box=True` (default) adds this automatically.

**Additional 68000 Rules**:
- **Stagger multi-projectile shots by 2–4 ticks & vary `(dx, dy, vx, vy)`**: Prevents overlapping sprites AND produces genuine multi-hit combos instead of collapsing into 1 hit-invuln window!
- **Watch `vy > 0` ground destruction**: `sub_obj_forge_bolt` destroys a projectile when `vy > 0` AND `Y >= ground ($9C)`. For low ground-hugging shots, use `dy=-14, vy=0.0`.
- **Single-button vs 3-button native overrides**: Use `cmd_button="A/B/C"` to cleanly intercept 3-button native specials (`↓↘→ + A/B/C`, `↓↓ + A/B/C`), and disable unused Hybrid slots (`enabled=False`).
- **Low-level 68000 contributors (`m68k_parametric.py`)**: NEVER clear `$04(a5)` directly to destroy a sub-object (crashes Treasure's `+$40` pool walker!) — ALWAYS emit `asm.destroy_sub_obj()` (`jmp $0191C8`) and check `asm.movem_diagnostics()` for balanced register save/restore!
- **Dual-Mod & 60fps Video**: Pass `opponent_mod_id="other_pid"` to `api.run_bizhawk_test` (snapshot-isolated per scenario!) and `api.record_showcase_video(pid, opponent_mod_id=..., draw_hitboxes=True, scale=4)` (supports both 3MB and 4MB Dual-Mod purely in RAM!).
