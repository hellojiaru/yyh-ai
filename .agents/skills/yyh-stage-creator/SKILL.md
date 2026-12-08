---
name: yyh-stage-creator
description: End-to-end zero-ROM-asset playbook to design, generate or import 2048x1024 seamless dual-plane art, configure 60fps GPU weather shaders, author real-time 68000 WRAM terrain gimmicks & arena physics, synthesize or upload looping WAV BGM, pass the 85+/100 Quality Audit, verify with real headless OpenGL 3.3 yyh_hd.dll combat screenshots, and install custom .yyhstage Stage Mods into Yu Yu Hakusho: Makyou Toitsusen (Stage Studio v1.0, port 19970).
---

# YYH Stage Studio — Custom Arena & Gimmick Mod Playbook

Use this skill whenever the user wants to create, remix, visually inspect, OpenGL-verify, or install a **custom Stage Mod (`.yyhstage`)** for *Yu Yu Hakusho: Makyou Toitsusen*.

## Core Architecture & Zero-ROM Compliance
- **Studio Server**: `stage_studio/run_stage_studio.py` on **`http://127.0.0.1:19970`** (`启动_地图工坊.bat`).
- **Python SDK**: `from stage_studio.studio_client import StageStudioClient` (`stage_studio/studio_client.py`).
- **Output Package**: `.yyhstage` (ZIP archive) installed under **`stage_mods/<stage_id>.yyhstage`**.
- **Zero Copyrighted ROM Assets**: Never copy or distribute raw MD ROM files or vanilla textures. Use procedural generation (`generate_theme`), original artwork, or AI-generated 2048×1024 illustrations aligned to `/api/v1/blueprint.png`.
- **Exact VDP → 2048×1024 Coordinate Mapping**:
  - `Plane B` (`plane_b.png`, `2048×1024` RGB): seamless far sky/horizon (`GL_REPEAT`).
  - `Plane A` (`plane_a.png`, `2048×1024` RGBA): seamless foreground arena/pillars/floor (`y=0..685` mostly transparent sky, `y=686..790` back lane floor, `y=790..948` front lane main battle floor!).

## End-to-End Agent Workflow

1. **Ensure Stage Studio is Running**:
   Check `GET http://127.0.0.1:19970/api/v1/health`. If not running, start `python stage_studio/run_stage_studio.py --no-browser` in the background.
2. **Create or Remix a Stage Project**:
   - New project: `api.create_project(pid, name_zh=..., name_en=..., author=..., theme_id="volcanic_caldera" | "cyber_rooftop" | "moonlit_shrine" | "glacial_citadel" | "spirit_temple" | "storm_coliseum" | "blank", overwrite=True)`.
   - Remix existing `.yyhstage`: `api.import_yyhstage("stage_mods/foo.yyhstage", new_project_id="foo_v2", overwrite=True)`.
3. **Art & Seamless Processing (Optional Custom Art)**:
   - Upload custom `plane_b` / `plane_a` via `api.upload_layer(pid, "plane_b", path, make_seamless=True)` and `api.upload_layer(pid, "plane_a", path, strip_sky="auto", make_seamless=True)`.
   - Use `api.process_layer(pid, "plane_b", "seamless")` or `api.process_layer(pid, "plane_a", "strip_sky")` to eliminate wrap seams or sky halo.
4. **Configure Shaders, Weather, Arena Physics & Terrain Gimmicks**:
   Call `api.update_config(pid, { "visual": {...}, "rules": {...}, "gimmicks": [...] })`:
   - **9 Weather Shaders**: `none`, `embers`, `rain`, `snow`, `petals`, `spirit_orbs`, `lightning`, `sandstorm`, `matrix_rain`.
   - **Arena Rules**: `lane_mode` (`dual` / `single_front` / `single_back`), `gravity_scale` (`0.45..1.85`), `wind_force` (`-3.5..3.5`), `spirit_regen`, `hp_regen`, `start_sp_pct` (`0..100`), `red_hp_mode`, `arena_left_pct` / `arena_right_pct`.
   - **8 Interactive Terrain Gimmicks** (up to 8 per stage): `spirit_well`, `heal_zone`, `hazard_burn`, `jump_pad`, `lightning_strike`, `speed_wind`, `ice_slide`, `power_altar`.
5. **Optional Looping WAV BGM**:
   - `api.generate_bgm(pid)` (procedural 16-bit 44.1kHz stereo loop) or `api.upload_bgm(pid, wav_path, bgm_mode="mix")`.
6. **Pass 5-Dimension Audit (`>= 85/100`)**:
   - `aud = api.audit(pid)` → verify `aud["ok"]` and `aud["score"] >= 85`.
7. **Real Headless OpenGL 3.3 Combat Verification**:
   - `res = api.playtest(pid, p1_slug="yusuke", p2_slug="toguro", headless=True, headless_frames=365, inspector=True)`.
   - Verify `res["ok"]`, `res["verify"]["custom_stage"]["tex_b"] is True`, `tex_a is True`, and if gimmicks are enabled, `triggers > 0`!
   - Visually inspect `res["screenshot"]` with `read_file` to confirm fighters stand naturally on the floor, HUD is readable, weather & terrain zones render crisply, and zero clipping/seams exist.
8. **Export & Install to Launcher MOD Hub**:
   - `api.install_to_launcher(pid, enable=True, select_in_launcher=True)` installs to `stage_mods/<pid>.yyhstage` so it immediately appears in **Mods Hub → 🏯 地图 Mod** and the main **对战场地** selector!
   - Players can press **`Ctrl+F7`** in-game to hot-reload stage changes and **`Ctrl+F8`** to view live gimmick trigger counts.
