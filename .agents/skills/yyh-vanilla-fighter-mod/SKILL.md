---
name: yyh-vanilla-fighter-mod
description: >-
  End-to-end zero-ROM-asset playbook to thoroughly overhaul, rebalance, or mechanically rework any
  of the 11 official 1994 fighters (Genkai, Kurama, Kuwabara, Yusuke, Hiei, Sensui, Jin, Itsuki,
  Elder Toguro, Chu, Younger Toguro) in Yu Yu Hakusho: Makyou Toitsusen (Character Studio v2.0).
  Covers physics tuning, native ROM move overrides (SP/vx/vy/Red-HP/FX damage/melee scale),
  frame-data & hitbox edits, Skill-Forge 68000 native-move override & bonus moves (+ static hardware
  Linter), 4P CRAM palettes, optional symmetric custom FX/Z80 voices, snapshot-isolated single or
  Dual-Mod BizHawk verification, pure-RAM 60fps MP4 showcase recording, and compliant .yyhchar export.
---

# YYH Vanilla Fighter Overhaul & Mod Playbook (v2.0)

Use this skill whenever asked to **thoroughly rework, rebalance, awaken, or mechanically overhaul one of the 11 official 1994 fighters** in *Yu Yu Hakusho: Makyou Toitsusen* using **YYH Character Studio**.

> **100% Zero-ROM-Asset Compliance Law (NEVER Violate)**
> - **NEVER** modify or write any `.md` ROM file to disk.
> - **NEVER** save or export any vanilla ROM sprite PNG/NPY, portrait, kanji, or original voice into `projects/{pid}/` or `.yyhchar`.
> - A Vanilla Fighter Mod stores ONLY **pure JSON diffs** (`character.json`: physics, native move overrides, animation/hitbox edits, 4P palettes, Skill-Forge scripts) plus optional **100% original** custom FX / custom Z80 voices. Original character sprites & ROM FX are decoded strictly in volatile RAM from the player's own Official ROM!

For exact 1994 ROM engine internals (54 states, 16 sub-objects, CRAM Lines 1/2/3), consult [docs/ROM_SKILLS_AND_MECHANICS_ATLAS.md](../../../docs/ROM_SKILLS_AND_MECHANICS_ATLAS.md).

---

## 1. All 11 Official 1994 Fighter Slots (`vanilla_slot` vs `rom_idx`)

| `vanilla_slot` | `rom_idx` | Fighter | Native Special Moves (Verified ROM Inputs) | Signature FX CRAM Line |
|---:|---:|---|---|---|
| `0` | `1` | **幻海 (Genkai)** | 连按 B/A 连打拳, `↓↑+B/A` 上勾拳, `↓↘→+A/B/C` 8级蓄力灵丸, `↓↓+B/A` 灵光弹(3/6发), `→↓→+A` 修之拳(红血), 空中连打/上勾 | Line 2 (蓝青) |
| `1` | `2` | **藏马 (Kurama)** | `↓↘→+B/A` 蔷薇投掷, `A+B` 风华圆舞阵, `↓↑+B/A` 蔷薇旋风(6花瓣), `↓↓+C/B/A` 魔界植物, `↓→↓+A` 妖狐乱舞(红血) | Line 1 (红金) / Line 3 (翠绿) |
| `2` | `3` | **桑原 (Kuwabara)** | `A+B` 灵剑连斩, `↓↓+C/B/A` 次元地裂斩, `↓↘→+B/A` 灵剑突刺, `↓↑+B/A` 灵力手里剑(3向), 空中 `A+B`, `↓↓→+A` 次元大斩(红血) | Line 2 (次元剑) / Line 1 (手里剑) |
| `3` | `4` | **浦饭幽助 (Yusuke)** | 连按 B/A 百裂拳, `↓↓+A/B/C` 灵光霰弹, `↓↘→+A/B/C` 8级蓄力灵丸, 空中 `↓↘→+B/A`, `→↓→+A` 灵光波动乱舞(红血) | Line 2 (蓝青) |
| `4` | `5` | **飞影 (Hiei)** | `→→→→` 残像疾步, `A+B` 邪王炎杀剑, `↓↘→+B/A` 炼狱焦, `↓↓+B/A` 居合挑空, 空中 `↓↘→+B/A`, `↓→↓→+A/B` 邪王炎杀黑龙波(红血) | Line 2 (黑炎蓝青) |
| `5` | `6` | **仙水 (Sensui)** | `A+B` 裂蹴拳连踢, `↓↓+B/A` 气钢当身, `↓↘→+A/B/C` 裂蹴红球波(可踢), 空中 `↓↘→+A/B/C`, `↓↓→+A/B/C` 圣光气弹(红血可控) | Line 1 (火红金) |
| `6` | `7` | **阵 (Jin)** | `↑↑` / 空中 `↓↓` 驭风升空/急降, `↓↘→+B/A` 修罗旋风拳(地/空), `↓↑+B/A` 双重修罗旋风拳, `↓↓+A/B` 暴风龙卷(红血) | — |
| `7` | `8` | **树 (Itsuki)** | `↓↘→+B/A` 弧线影滑踢, `↓↑+C/B/A` 亚空间瞬移, `↓↓+C/B/A` 暗抚影之手, 空中 `↓↘→+B/A`, `A+B` 里男空间·时停(红血) | Line 3 (翠绿影) |
| `8` | `9` | **户愚吕兄 (Elder Toguro)** | `A+B` 放射骨刃, `↓↓+C/B/A` 触手突刺, `↓↘→+B/A` 浮空变形剑, `↓↑+C/B/A` 诱饵分身瞬移, `→↓→↓+A` 旋风电锯(红血) | — |
| `9` | `10` | **酎 (Chu)** | 连按 B/A 醉拳, `A+B` 铁山靠, `↓↓+A/B` 切线闪避, `↓↘→+A/B/C` 妖气炼成弹(8级), 空中连打/飞踢, `↓→↗+A` 醉步升空(红血) | Line 1 (火红金) |
| `10` | `11` | **户愚吕弟 (Younger Toguro)** | `A+B` 喝声气浪, `↓↓+A/B` 弹指气功弹, `↓↘→+B/A` 爆冲铁山靠, 空中 `↓↓+B/A` 陨石急降, `↓→↓+A` 100%霸气爆发(红血) | — |

---

## 2. Choosing `skill_mode`

- **`"hybrid"` (STRONGLY RECOMMENDED for thorough overhauls!)**:
  - Preserves ALL of the fighter's authentic 1994 native moves AND lets the 7 skill slots BOTH:
    1. **Override / Rewrite specific native moves** by binding the native move's exact `(override_motion, override_button)` (e.g., `236 + A/B/C` on Sensui -> kicks 3 separate red spheres; `22 + A/B` on Genkai -> 9-pellet wide fan!) — Hybrid intercepts that command FIRST while leaving all other native moves 100% intact!
    2. **Add brand-new signature moves** on non-overlapping motions (e.g., `632 + A/B` Spirit Mirror Reflect, `226 + B` Dual Rei-Gun, `2626 + A` Time-Stop Barrage)!
- **`"vanilla"`**: Pure balance / frame-data / damage / physics / native-parameter patch (no extra skill slots).
- **`"replace"`**: Keeps the fighter's authentic appearance, normals, and voices, but replaces the ENTIRE special-move command set with 7 custom modular / Skill-Forge slots.

---

## 3. Five-Layer Complete Fighter Overhaul Workflow

```python
from character_studio import StudioClient

with StudioClient.local() as api:
    # 0. Inspect roster & create zero-asset Vanilla Mod
    roster = api.list_vanilla_fighters()
    api.create_vanilla_project(
        pid,
        vanilla_slot=4,               # e.g. 4 = Hiei (飞影)
        skill_mode="hybrid",
        name="飞影·真邪眼觉醒",
        title="黑炎极速重制版",
        author="AI Agent",
    )
    proj = api.get_project(pid)
    native_moves = api.get_native_moves(pid)  # includes real anim_id, SP, vx/vy, fx_hitboxes, override_motion/button!
```

### Layer 1 — Combat Physics Overhaul (`update_physics`)
Inspect `proj["vanilla_info"]["default_physics"]` and tune movement feel (`walk_speed`, `jump_velocity`, `gravity`, `air_speed`, `dash_accel`, `dash_decel`, `dash_impulse`, `dizzy_threshold`, `weight`):
```python
api.update_physics(pid, walk_speed=2.625, jump_velocity=5.875, air_speed=2.125, dash_impulse=1.5, dizzy_threshold=46)
```

### Layer 2 — Authentic 1994 Native Move Parameter Patching (`update_native_moves`)
Modify real ROM SP costs, Red-HP super unlock (`hp_threshold=223`), dash/launch `vx`/`vy`, native projectile FX hitbox damage/chip, and melee damage multipliers (shared entries like Genkai/Chu & Yusuke/Chu are automatically isolated per fighter!):
```python
api.update_native_moves(
    pid,
    moves={
        "hiei_dragon": {"hp_threshold": 223, "variants": {"super": {"sp_cost": 140}}},  # Unlock Red-HP restriction!
        "hiei_rengoku": {"variants": {"light": {"sp_cost": 8, "vx": 5.5}, "heavy": {"sp_cost": 12, "vx": 7.0}}},
    },
    fx_hitboxes={"38": {"damage": 96, "chip": 36}},   # Buff Black Dragon head damage!
    scale_melee={"move_id": "hiei_sword", "factor": 1.35},
)
```

### Layer 3 — Frame Data & Hitbox Precision Tuning (`update_animation`, `update_hitbox`)
Read real ROM animations (`api.get_animation(pid, aid)`) and hitboxes (`api.get_hitbox(pid, hb_id)`):
- Speed up startup frames (`kf["dur"]`), add special-cancel windows (`b3 = 0x0A`), adjust damage/chip/hitstun (`attack_hdr`), or expand attack reach (`attack_boxes`) — all saved as pure JSON diffs with 0 sprite files on disk!
- Always check `api.render_anim_preview(pid, aid, out_png, boxes=True)` and inspect with `read_file`!

### Layer 4 — Hardcore Mechanic Rework via Skill-Forge 68000 Scripts (`install_skill_script`)
Read **`.agents/skills/yyh-skill-forge/SKILL.md`** for all 10 condition gates, 12 composable 68000 primitives, 21 ROM native FX IDs, and 6 built-in presets!
- Disable any unused Hybrid slots (`enabled=False`) so you don't accidentally pollute unrelated commands!
- **Override a native move**: match `cmd_motion=mv["override_motion"]`, `cmd_button=mv["override_button"]` (supports `"A/B/C"`!), and `anim_id=mv["primary_anim_id"]`.
- **Add a brand-new move**: pick a clean non-overlapping motion (`"632"`, `"226"`, `"626"`, `"262"`, `"2626"`, etc.) and verify `command_conflicts` has 0 warnings!
- **Remember authentic CRAM lines**: use `cram_line=1` for Fire/Red-Gold (`#10,#11,#13,#20..22,#25,#33..35`), `cram_line=2` for Spirit/Black-Flame Blue-Cyan (`#0..8,#12,#16`), `cram_line=3` for Demon Plant/Shadow Green (`#18,#31`).

### Layer 5 — Visual Theme (4P CRAM Palettes, Optional Custom FX & Optional Custom Z80 Voices)
- `api.set_palettes(pid, p1=new_p1, auto_generate_alt=True)`: give your reworked fighter an unmistakable awakened color scheme while obeying the **HUD Palette Law** (Index 0=transparent, 1=black, 2=white `238,238,238`, 3..5=red/orange/gold)!
- Optional: `api.update_fx_style(pid, global_style=...)` / `api.import_fx_png(...)` for any custom-FX Skill-Forge moves.
- Optional: `api.import_voice(...)` ONLY if adding original voices; otherwise leave voices untouched so the fighter keeps their authentic 1994 ROM voice lines!

---

## 4. Mandatory Verification Gate (Linter + Compliance + Snapshot-Isolated Single/Dual-Mod BizHawk + 60fps MP4)

```python
# 1. Static Skill-Forge hardware Linter + Compliance check (ZERO ROMs modified on disk!)
lint = api.lint_skills(pid)
assert lint["ok"] and lint["error_count"] == 0, lint
ver = api.verify_mod(pid)
assert ver["ok"] and ver["zero_rom_modified_on_disk"] is True

# Verify project folder has ZERO vanilla sprite files!
from pathlib import Path
pdir = Path("character_studio/projects") / pid
assert not list((pdir / "frames").glob("*")) if (pdir / "frames").exists() else True

# 2. Run snapshot-isolated real headless BizHawk verifying BOTH new/overridden moves AND preserved native moves!
#    Each scenario reloads a clean savestate (zero knockdown/KO residue!) and logs `p1_state_frame_counts`,
#    `p1_anim_frame_counts`, `p2_states_seen`, and `max_scanline_est_px`.
#    Pass `opponent_mod_id="other_mod_pid"` to test Dual-Mod interactions (e.g. Yusuke Mod vs Toguro Mod)!
bh = api.run_bizhawk_test(
    pid,
    # opponent_mod_id="mod_toguro_100pct",  # Optional Dual-Mod P2 (supports 3MB in BizHawk; 4MB use record_showcase_video!)
    scenarios=[
        # Test your overridden native move
        {"name": "overridden_move", "distance": 210, "p1_input": "236+A", "observe_frames": 100},
        # Test your brand-new Skill-Forge bonus move (e.g. reflect / counter / super)
        {"name": "new_bonus_move", "distance": 180, "p1_input": "632+B", "observe_frames": 100},
        # Test an UNTOUCHED native move to prove Hybrid preservation!
        {"name": "preserved_native", "distance": 150, "p1_input": "22+B", "observe_frames": 85},
        # Test unlocked Red-HP super at FULL HP if you raised hp_threshold to 223!
        {"name": "full_hp_super", "distance": 180, "p1_hp": 223, "p1_sp": 223, "p1_input": "2626+A", "observe_frames": 120},
    ],
)
assert bh["ok"] and not bh["crashed"], bh

# 3. Record crisp 60fps stereo 4x MP4 showcase video purely in RAM (works for BOTH 3MB and 4MB Dual-Mod!)
vid = api.record_showcase_video(pid, draw_hitboxes=False, scale=4)
assert vid["ok"] and vid["zero_rom_modified_on_disk"] is True
```
**Visually inspect the PNG screenshots in `bh["scenarios"][i]["screenshots"]` (and extracted frames from `vid["mp4_path"]`) with `read_file`** to verify authentic CRAM colors, zero VRAM corruption, clear multi-projectile separation, and accurate hit feedback!

Finally, keep export, playtest install (`activate=False`), and activation (`activate=True`) separate until the player confirms after playtesting:
```python
# Recommended: single candidate snapshot with matching SHA-256 (activate=False by default!)
delivered = api.export_and_install(pid, activate=False)
# Pass activate=True ONLY when the player explicitly asks to set this mod active in Launcher.
```
Note: If BizHawk is unavailable (e.g. macOS or portable client), `api.auto_acceptance(pid)` and `POST /api/v1/projects/{pid}/native-test` automatically verify scenarios on the pure-RAM `native_libretro` core (zero BizHawk / zero ffmpeg). Always save a snapshot before major edits and pass `base_revision` (or use granular PATCH/PUT endpoints) to avoid overwriting player UI edits!
