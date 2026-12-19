# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Machine-Readable OpenAPI 3.1 Specification & LLM Agent Quickstart Guide for YYH Character Studio."""
from __future__ import annotations

from typing import Any

from .fx_builder import FX_SPRITE_SPECS, FX_STYLE_CATALOG, HIT_EFFECT_PRESETS
from .m68k_parametric import CMD_BUTTON_CATALOG, CMD_MOTION_CATALOG, SKILL_ANIM_CHOICES, SKILL_BEHAVIOR_CATALOG
from .md_vdp import (
    CANVAS_CENTER_X,
    CANVAS_GROUND_Y,
    CANVAS_H,
    CANVAS_W,
    MAX_BANK_TILES,
    MAX_TILES_HARD,
    MAX_TILES_SAFE,
    MD_LEVELS,
    PALETTE_SLOT_ROLES,
)
from .treasure_tables import ANIM_CATALOG
from .voice_bank import MAX_BANK_BYTES as VOICE_MAX_BANK_BYTES, TARGET_SR as VOICE_TARGET_SR, VOICE_SLOTS


def build_agent_guide(base_url: str) -> dict[str, Any]:
    """Structured machine-readable guide so any AI Agent can autonomously design, import, validate,
    visually inspect, compile, and hardware-test a custom fighter via HTTP."""
    return {
        "service": "YYH Character Studio Agent API",
        "version": "2.2.0",
        "python_sdk": "from character_studio.studio_client import StudioClient  # use `with StudioClient.local() as api:`",
        "collaboration_and_honesty_rules": {
            "task_schema": "yyh-studio-task/1 (POST /api/v1/task/build — unified prompt & task engine across Character, HD, Stage, and Electron)",
            "revisioned_saves": "Every project has deterministic revision `r{seq}-{hash8}`. Pass `base_revision` (and `base_data` for full saves) or use granular PATCH/PUT endpoints so human UI edits and Agent edits merge cleanly (HTTP 409 on same-field conflict without losing draft).",
            "snapshots": "Create a snapshot (`POST /api/v1/projects/{pid}/snapshots`) before major edits so the player can compare or restore as a brand-new revision anytime.",
            "honest_acceptance": "`ok=True` requires ALL of: technical pass, content integrity pass (no single-frame placeholder or untouched template copy), and real runtime scenario execution via pure-RAM windowless `native_libretro` (BizHawk is permanently retired). Skipping emulator or missing backend ALWAYS yields `ok=False, emulator_ok=False, runtime.status='not_run'`.",
            "delivery_separation": "Keep export, install-for-playtest (`activate=False`), and launcher activation (`activate=True`) separate until the player confirms after playtesting.",
        },
        "three_route_triage": {
            "route_a_hd_skin": "Just want to change a vanilla fighter's appearance/gender/outfit while keeping 100% vanilla moves? Use HD Pack Studio (port 19960, yyh-hd-pack-creator) + align_vanilla_geometry()!",
            "route_b_vanilla_skill_mod": "Want to rebalance or add badass 68000 skills to any of the 11 official fighters with ZERO drawing? Use POST /api/v1/projects/from-vanilla (skill_mode='hybrid')!",
            "route_c_original_fighter": "Want a brand-new 100% original fighter (.yyhchar)? Use clone_from='minimal_4slot' (or 'jinrai') + preset='treasure_1994' + Skill-Forge v2.1 anti-template design!",
        },
        "environment_fallback_rules": {
            "no_image_gen": "Do NOT draw ugly placeholders! Output exact 4x4 sprite-sheet prompts (flat #FF00FF magenta or #00FF00 green bg, 1994 anime cel shading, facing RIGHT) for JiMeng/Doubao/NanoBanana, then import the player's PNG with preset='treasure_1994' & lock_scale=True.",
            "no_tts": "Call POST /voices/synth-defaults for immediate working Z80 voices, and provide an 8-line short-shout card so the player can record via Studio's microphone button anytime.",
        },
        "agent_skills": [
            ".agents/skills/yyh-character-creator/SKILL.md",
            ".agents/skills/yyh-vanilla-fighter-mod/SKILL.md",
            ".agents/skills/yyh-skill-forge/SKILL.md",
        ],
        "agent_skill_references": [
            ".agents/skills/yyh-character-creator/references/action_catalog_49.md",
            ".agents/skills/yyh-character-creator/references/specials_ultimate_and_voice_qa.md",
            ".agents/skills/yyh-character-creator/references/acceptance_and_delivery_template.md",
            "docs/角色工坊社区共创指南.md",
        ],
        "compliance_policy": {
            "mode": "mod_only_in_ram_soft_patch",
            "zero_modified_roms_on_disk": True,
            "zero_vanilla_assets_on_disk": True,
            "verified_official_roms": ["71CEAC6F (JP Official)", "FE3FB8EE (BR Official Sunset Fighters)", "3AFFA6CC (Verified CN)"],
            "note": "Studio NEVER modifies or outputs a .md ROM file, and NEVER saves or exports vanilla ROM sprites/portraits/kanji/voices. Vanilla Fighter Skill Mods decode original assets strictly in volatile RAM from the player's own Official ROM and export pure JSON diff + optional original FX/voices (.yyhchar).",
        },
        "base_url": base_url.rstrip("/"),
        "openapi_url": f"{base_url.rstrip('/')}/api/v1/openapi.json",
        "hardware_constraints": {
            "canvas": {"width": CANVAS_W, "height": CANVAS_H, "center_x": CANVAS_CENTER_X, "ground_y": CANVAS_GROUND_Y},
            "vram_tiles_per_frame_recommended_max": MAX_TILES_SAFE,
            "vram_tiles_per_frame_hard_cap": MAX_TILES_HARD,
            "rom_tile_bank_max_tiles": MAX_BANK_TILES,
            "rom_tile_bank_kb": 128,
            "cram_color_levels": list(MD_LEVELS),
            "hud_palette_rule": "Index 0=transparent, 1=black outline, 2=pure white (238,238,238), 3..5=red/orange/gold HUD bars. Keep these consistent so in-game HP bars & portrait borders remain intact.",
            "hitbox_coords": "All boxes use {cx, cy, hw, hh} where cx is relative to center_x=56 (positive=forward), cy is relative to ground_y=78 (negative=upward), hw/hh are half-width/half-height in pixels.",
            "z80_voice_bank": {
                "rom_addr": "0x002E0000",
                "codec": "4-bit logarithmic DPCM (exact MD Z80 driver @ 0x0393FE)",
                "sample_rate_hz": VOICE_TARGET_SR,
                "max_bytes": VOICE_MAX_BANK_BYTES,
                "max_total_seconds": 8.18,
                "slots_count": len(VOICE_SLOTS),
                "note": "Upload any WAV (or TTS output) via file_path or wav_b64; Studio auto-trims silence, resamples to 8000Hz, applies pitch/gain/pre-emphasis, and packs into the 32KB Z80 bank at runtime.",
            },
        },
        "recommended_agent_workflow": [
            "0. TRIAGE & DISCOVERY: Confirm route (HD Skin -> port 19960 | Vanilla Skill Mod -> /projects/from-vanilla | Original Fighter -> below), check GET /api/v1/rom-status & GET /api/v1/meta (check starter_templates & 14 skill_forge_presets).",
            "1. ANTI-TEMPLATE DESIGN: Pick ONE rule-breaking core gimmick (steerable self-absorb summon, kickable setup stakes + chain detonation, $A300 metallic parry + reflect, depth-sorted orbiting body bombs, decoy lane-switch, or charge beam clash). Disable filler slots (never leave a useless heal slot!).",
            "2. POST /api/v1/projects -> create with clone_from='minimal_4slot' (RECOMMENDED: 30f natural walk cadence, 4 focused slots, 192-anim/181-hitbox skeleton) or 'jinrai' / 'azure_fang'.",
            "3. PATCH /profile + PUT /palettes (10+2 body palette law: keep idx 3..5 for HUD/aura ONLY, auto_generate_alt=true) + POST /portrait (add_treasure_border=true) + POST /kanji.",
            "4. LOCK 5 VISUAL SAMPLES FIRST, then import full pose library via POST /frames/import-sheet (preset='treasure_1994', lock_scale=true, edge_inset=4) or /frames/import (preset='treasure_1994': green/magenta 2px despill, strict 10+2 body lock, sel-out outlines, 1px despeckle, <=56t cap!).",
            "5. PUT /slots (bind 100% of used ROM slots, delete leftover template frames) -> POST /frames/normalize-batch -> POST /hitboxes/auto-fit -> verify walk (#5) >= 24 ticks!",
            "6. POST /skills/{slot}/script -> install Skill-Forge v2.1 68000 scripts/presets (18 primitives / 14 presets; auto_guard_box=true auto-wires $A300 parry hitboxes!) + customize 8-slot FX workshop (/fx).",
            "7. POST /voices/batch-import (or /voices/synth-defaults) -> 8-track Z80 DPCM voice bank (place play_voice at at_kf(0, tick=1) to avoid $A030 clobber).",
            "8. POST /api/v1/projects/{pid}/auto-acceptance -> HONEST multi-dimension gate (technical + content integrity + real runtime scenarios on pure-RAM windowless native_libretro + labeled sheet). If runtime cannot execute, ok=False honestly!",
            "9. POST /api/v1/projects/{pid}/export-and-install (default activate=False) -> exports ONE candidate snapshot and installs for playtest with matching SHA-256; set activate=True only after player approves!",
        ],
        "recommended_vanilla_mod_workflow": [
            "0. GET /api/v1/vanilla-roster -> inspect all 11 official 1994 fighters (slot 0=Genkai .. slot 10=Younger Toguro).",
            "1. POST /api/v1/projects/from-vanilla -> create Zero-Asset Vanilla Fighter Mod (`skill_mode`: 'hybrid' recommended | 'vanilla' | 'replace').",
            "2. GET /api/v1/projects/{pid} -> read `vanilla_info.native_moves_full` (real ROM moves, SP, vx/vy, FX hitboxes, `override_motion`/`override_button`) and `default_physics`.",
            "3. PATCH /api/v1/projects/{pid}/physics -> tune walk_speed, jump_velocity, gravity, air_speed, dash_impulse, dizzy_threshold, weight.",
            "4. PATCH /api/v1/projects/{pid}/native-moves -> tune native SP cost, Red-HP super threshold (223=always usable), dash/jump vx/vy, native projectile FX damage/chip, or scale melee hitbox damage.",
            "5. PUT /api/v1/projects/{pid}/animations/{aid} & PUT /hitboxes/{hb_id} -> refine frame startup/active/recovery/cancel flags & hurt/hit boxes (0 vanilla sprites written to disk!).",
            "6. POST /api/v1/projects/{pid}/skills/{skill_key}/script -> use Skill-Forge v1.8/v1.9 to OVERRIDE a native move (bind exact `override_motion` + `override_button` e.g. `236 + A/B/C`) AND/OR ADD brand-new moves (non-overlapping motion e.g. `632 + A/B` Spirit Mirror Reflect) while preserving all other native moves!",
            "7. PUT /palettes + optional PATCH /fx or POST /voices -> customize 1P..4P CRAM color swaps, custom FX sprites, or custom Z80 voices.",
            "8. POST /verify-mod + POST /native-test (or /auto-acceptance) -> verify 0 modified ROMs, 0 vanilla assets in `.yyhchar`, BOTH new/overridden moves AND preserved native moves on pure-RAM windowless native_libretro, and visually inspect screenshots!",
            "9. POST /install-mod or GET /export -> install into Launcher or export copyright-free `.yyhchar`.",
        ],
        "delivery_quality_gate": {
            "min_quality_score": 85,
            "target_grade": "A or S",
            "required_checks": [
                "POST /frames/normalize-batch (consistent body scale, torso centered on X=56, feet on Y=78)",
                "POST /hitboxes/auto-fit (pixel-fitted pushbox, hurtboxes, attack boxes, guard boxes across all 181 slots)",
                "GET /quality-audit (ok=True, score>=85, 0 hard_errors, avg_hurtbox_coverage>=0.75, avg_pushbox_dx<=6.0)",
                "GET /validate (ok=True, 0 errors)",
                "Visual check of /render-sheet + /animations/{aid}/preview.png (Idle #0, Jump #6, Charge #19, 5B #128, 5A #130)",
                "POST /smoke-test (ok=True, crashed=False, z80_voice_frames>0)",
            ],
        },
        "verified_animation_ids": ANIM_CATALOG,
        "voice_slots": VOICE_SLOTS,
        "palette_roles": PALETTE_SLOT_ROLES,
        "skill_command_motions": [{"id": m["id"], "label": m["label"], "allow_ground": m["allow_ground"], "allow_air": m["allow_air"], "needs_button": m["needs_button"]} for m in CMD_MOTION_CATALOG],
        "skill_command_buttons": CMD_BUTTON_CATALOG,
        "skill_behaviors": SKILL_BEHAVIOR_CATALOG,
        "skill_anim_choices": SKILL_ANIM_CHOICES,
        "fx_specs": [{"key": s["key"], "name": s["name"], "w": s["w"], "h": s["h"]} for s in FX_SPRITE_SPECS],
        "fx_styles": FX_STYLE_CATALOG,
        "hit_effects": [{"id": k, "label": v["label"]} for k, v in HIT_EFFECT_PRESETS.items()],
    }


def build_openapi_spec(base_url: str) -> dict[str, Any]:
    """Complete OpenAPI 3.1.0 specification for YYH Character Studio Agent API."""
    root = base_url.rstrip("/")
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "YYH Character Studio API",
            "version": "2.2.0",
            "description": (
                "100% Compliant Mod-Only REST API for AI Agents to create Original Fighters OR Vanilla Fighter Skill/Balance Mods "
                "(all 11 official fighters, Hybrid/Vanilla/Replace modes, zero vanilla ROM assets stored on disk), edit frames/hitboxes/physics/skills/Z80 voices, "
                "validate, visually preview, in-RAM soft-patch test, install into Launcher (char_mods/), "
                "and export copyright-free Mega Drive fighter Mods (.yyhchar — zero modified ROMs on disk)."
            ),
        },
        "servers": [{"url": root}],
        "paths": {
            "/api/v1/rom-status": {
                "get": {"summary": "Verify player-supplied Official ROM signature (CRC32 whitelist: 71CEAC6F / FE3FB8EE / 3AFFA6CC)", "responses": {"200": {"description": "Official ROM status"}}}
            },
            "/api/v1/char-mods": {
                "get": {"summary": "List installed .yyhchar Character Mods in the official Launcher's char_mods/ folder", "responses": {"200": {"description": "Installed mods"}}}
            },
            "/api/v1/vanilla-roster": {
                "get": {"summary": "List all 11 official 1994 Mega Drive fighters (slot 0..10, rom_idx, names, native moves summary) for Vanilla Fighter Mods", "responses": {"200": {"description": "11 official fighters"}}}
            },
            "/api/v1/agent-guide": {
                "get": {"summary": "Get structured LLM Agent creation guide, constraints & verified animation IDs", "responses": {"200": {"description": "OK"}}}
            },
            "/api/v1/openapi.json": {
                "get": {"summary": "Get this OpenAPI 3.1 JSON schema", "responses": {"200": {"description": "OK"}}}
            },
            "/api/v1/projects": {
                "get": {"summary": "List all character projects", "responses": {"200": {"description": "Project list"}}},
                "post": {
                    "summary": "Create a new character project (blank or cloned from azure_fang)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string", "example": "iron_monk"},
                                        "name": {"type": "string", "example": "铁僧 (Iron Monk)"},
                                        "kanji": {"type": "string", "maxLength": 4, "example": "铁僧"},
                                        "title": {"type": "string", "example": "金刚罗汉拳"},
                                        "author": {"type": "string", "example": "AI Agent"},
                                        "clone_from": {"type": "string", "default": "azure_fang"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Created project"}},
                },
            },
            "/api/v1/projects/from-vanilla": {
                "post": {
                    "summary": "Create a Zero-Asset Vanilla Fighter Skill/Balance Mod for any of the 11 official fighters (slot 0..10) decoded purely in RAM from the player's Official ROM",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["id", "vanilla_slot"],
                                    "properties": {
                                        "id": {"type": "string", "example": "hiei_awake"},
                                        "vanilla_slot": {"type": "integer", "minimum": 0, "maximum": 10, "example": 4},
                                        "skill_mode": {"type": "string", "enum": ["hybrid", "vanilla", "replace"], "default": "hybrid"},
                                        "name": {"type": "string"},
                                        "title": {"type": "string"},
                                        "author": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Created zero-asset vanilla skill mod project"}},
                }
            },
            "/api/v1/projects/import": {
                "post": {
                    "summary": "Import a community .yyhchar package (base64 data_b64 or local file_path)",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"data_b64": {"type": "string"}, "file_path": {"type": "string"}, "id": {"type": "string"}}}}}},
                    "responses": {"200": {"description": "Imported"}},
                }
            },
            "/api/v1/projects/{pid}": {
                "get": {"summary": "Get full project JSON, frame diagnostics, portrait & last build report", "responses": {"200": {"description": "OK"}}},
                "delete": {"summary": "Delete a character project", "responses": {"200": {"description": "Deleted"}}},
            },
            "/api/v1/projects/{pid}/profile": {
                "patch": {
                    "summary": "Partially update profile fields (name, kanji, title, author, version, dizzy_threshold, notes)",
                    "responses": {"200": {"description": "Updated profile"}},
                }
            },
            "/api/v1/projects/{pid}/physics": {
                "patch": {
                    "summary": "Update fighter tbl90 physics (walk_speed, jump_velocity, gravity, air_speed, dash_accel, dash_decel, dash_impulse, dash_param), dizzy_threshold, or weight (set reset=true to restore ROM defaults on Vanilla Mods)",
                    "responses": {"200": {"description": "Updated physics"}},
                }
            },
            "/api/v1/projects/{pid}/native-moves": {
                "patch": {
                    "summary": "Edit real 1994 ROM native special move parameters (SP cost, Red-HP super threshold, dash/jump vx/vy, native projectile FX hitbox damage/chip, or scale melee animation hitbox damage) with 0 vanilla ROM assets written to disk",
                    "responses": {"200": {"description": "Updated native moves"}},
                }
            },
            "/api/v1/projects/{pid}/native-fx/{meta_slot}.png": {
                "get": {
                    "summary": "Render real 1994 ROM FX meta-sprite from 0x000D8F1A+0x00240000 purely in volatile RAM using the fighter's live palette",
                    "responses": {"200": {"description": "image/png"}},
                }
            },
            "/api/v1/projects/{pid}/palettes": {
                "put": {
                    "summary": "Update 1P..4P palettes (snapped to 9-bit MD CRAM) and optionally auto-generate 2P..4P",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"p1": {"type": "array"}, "p2": {"type": "array"}, "p3": {"type": "array"}, "p4": {"type": "array"}, "auto_generate_alt": {"type": "boolean"}}}}}},
                    "responses": {"200": {"description": "Updated palettes"}},
                }
            },
            "/api/v1/projects/{pid}/portrait": {
                "post": {"summary": "Import 32x32 HUD portrait from png_b64 or local file_path", "responses": {"200": {"description": "Updated portrait"}}}
            },
            "/api/v1/projects/{pid}/kanji": {
                "post": {"summary": "Generate 32x16 MD dot-matrix nameplate from text (1..4 chars)", "responses": {"200": {"description": "Updated kanji"}}}
            },
            "/api/v1/projects/{pid}/frames": {
                "get": {"summary": "List all frames with VDP tile counts, bounding boxes, and bound slot IDs", "responses": {"200": {"description": "OK"}}}
            },
            "/api/v1/projects/{pid}/frames/import": {
                "post": {
                    "summary": "Import single PNG/greenscreen image (via file_path or png_b64) into 112x112 MD frame",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "file_path": {"type": "string"}, "png_b64": {"type": "string"}, "mode": {"type": "string", "enum": ["ground", "air"]}, "target_height": {"type": "integer", "default": 68}, "strip_greenscreen": {"type": "boolean"}, "auto_fit": {"type": "boolean", "default": True}, "bind_slots": {"type": "array", "items": {"type": "integer"}}}}}}},
                    "responses": {"200": {"description": "Imported frame diagnostics"}},
                }
            },
            "/api/v1/projects/{pid}/frames/batch-import": {
                "post": {
                    "summary": "Batch import multiple PNG frames in one API call (supports file_path or png_b64 + bind_slots)",
                    "responses": {"200": {"description": "Batch import summary"}},
                }
            },
            "/api/v1/projects/{pid}/frames/import-sheet": {
                "post": {
                    "summary": "Slice a cols x rows sprite sheet PNG into multiple named MD frames in one call",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["cols", "rows", "names"], "properties": {"file_path": {"type": "string"}, "png_b64": {"type": "string"}, "cols": {"type": "integer"}, "rows": {"type": "integer"}, "names": {"type": "array", "items": {"type": "string"}}, "mode": {"type": "string"}, "target_height": {"type": "integer"}, "strip_greenscreen": {"type": "boolean"}, "auto_fit": {"type": "boolean"}}}}}},
                    "responses": {"200": {"description": "Sliced frames report"}},
                }
            },
            "/api/v1/projects/{pid}/frames/{name}": {
                "get": {"summary": "Get frame PNG preview (?pal=p1..p4) or raw 4-bit indexed pixels (?raw=1)", "responses": {"200": {"description": "OK"}}},
                "delete": {"summary": "Delete a sprite frame", "responses": {"200": {"description": "Deleted"}}},
            },
            "/api/v1/projects/{pid}/frames/{name}/transform": {
                "post": {
                    "summary": "Crisp pixel-art resize/scale, shift, flip, and ground/center align a single 112x112 frame (with VDP <=56t guard)",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"scale": {"type": "number", "default": 1.0}, "scale_x": {"type": "number"}, "scale_y": {"type": "number"}, "target_height": {"type": "integer"}, "dx": {"type": "integer", "default": 0}, "dy": {"type": "integer", "default": 0}, "flip_x": {"type": "boolean", "default": False}, "align": {"type": "string", "enum": ["keep_anchor", "center_ground", "center_air", "ground_only", "center_x_only"]}, "max_tiles": {"type": "integer", "default": 56}}}}}},
                    "responses": {"200": {"description": "Transformed frame pixels & diagnostics"}},
                }
            },
            "/api/v1/projects/{pid}/frames/normalize-batch": {
                "post": {
                    "summary": "Batch normalize body scale consistency & center/ground alignment across frames (fixes shrunken jump frames & off-center sprites)",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"frame_names": {"type": "array", "items": {"type": "string"}}, "target_idle_height": {"type": "integer"}, "center_x": {"type": "integer", "default": 56}, "ground_y": {"type": "integer", "default": 78}, "fix_scale_outliers": {"type": "boolean", "default": True}, "center_all": {"type": "boolean", "default": True}, "ground_snap": {"type": "boolean", "default": True}}}}}},
                    "responses": {"200": {"description": "Batch normalization report"}},
                }
            },
            "/api/v1/projects/{pid}/frames/scale-all": {
                "post": {
                    "summary": "Proportionally scale EVERY sprite frame of an Original Fighter (via scale_factor or target_stand_height e.g. 63/71/80px) and auto-resync all 181 hitboxes",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"scale_factor": {"type": "number"}, "target_stand_height": {"type": "integer"}, "max_tiles_per_frame": {"type": "integer", "default": 56}, "also_autofit_hitboxes": {"type": "boolean", "default": True}}}}}},
                    "responses": {"200": {"description": "Whole-fighter scale & hitbox resync report"}},
                }
            },
            "/api/v1/projects/{pid}/slots": {
                "put": {"summary": "Batch update ROM meta-sprite slot (1..155) -> frame_name mappings", "responses": {"200": {"description": "Updated slots"}}}
            },
            "/api/v1/projects/{pid}/animations": {
                "get": {"summary": "List all animations with verified names, inputs, and computed Startup/Active/Recovery/Damage frame data", "responses": {"200": {"description": "OK"}}}
            },
            "/api/v1/projects/{pid}/animations/{aid}": {
                "get": {"summary": "Get single animation script + resolved frame data + referenced hitbox entries", "responses": {"200": {"description": "OK"}}},
                "put": {"summary": "Replace keyframes list for animation {aid}", "responses": {"200": {"description": "Updated animation"}}},
            },
            "/api/v1/projects/{pid}/animations/{aid}/preview.png": {
                "get": {"summary": "Render visual strip PNG of animation {aid} with overlaid Red/Yellow/Blue/Green collision boxes (for Vision Agents)", "responses": {"200": {"description": "image/png"}}}
            },
            "/api/v1/projects/{pid}/hitboxes": {
                "get": {"summary": "List all 181 Treasure hitbox entries with bound frame names and animation references", "responses": {"200": {"description": "Hitbox list"}}}
            },
            "/api/v1/projects/{pid}/hitboxes/auto-fit": {
                "post": {
                    "summary": "Smart pixel-driven auto-fit of Pushbox, Hurtboxes, Attack Boxes, and Guard Boxes across all (or specified) hitbox slots",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"hb_ids": {"type": "array", "items": {"type": "integer"}}, "fit_pushbox": {"type": "boolean", "default": True}, "fit_hurtboxes": {"type": "boolean", "default": True}, "fit_attack_boxes": {"type": "boolean", "default": True}, "fit_guard_boxes": {"type": "boolean", "default": True}, "preserve_damage": {"type": "boolean", "default": True}}}}}},
                    "responses": {"200": {"description": "Auto-fit summary & updated hitboxes"}},
                }
            },
            "/api/v1/projects/{pid}/hitboxes/{hb_id}": {
                "get": {"summary": "Get single Treasure hitbox entry (0..180)", "responses": {"200": {"description": "OK"}}},
                "put": {"summary": "Update single hitbox entry (meta_slot, attack_hdr, attack_boxes, guard_boxes, hurtboxes, pushbox)", "responses": {"200": {"description": "Updated hitbox"}}},
            },
            "/api/v1/projects/{pid}/hitboxes/{hb_id}/auto-fit": {
                "post": {
                    "summary": "Auto-fit single hitbox entry {hb_id} to its bound sprite's actual foreground pixels",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"fit_pushbox": {"type": "boolean", "default": True}, "fit_hurtboxes": {"type": "boolean", "default": True}, "fit_attack_boxes": {"type": "boolean", "default": True}, "fit_guard_boxes": {"type": "boolean", "default": True}}}}}},
                    "responses": {"200": {"description": "Auto-fitted hitbox entry"}},
                }
            },
            "/api/v1/skill-forge/catalog": {
                "get": {"summary": "List all Skill-Forge v2.1 68000 condition gates (11), composable combat primitives (18), ROM native FX IDs (21), and ready-to-use presets (14, including steerable_dragon_absorb, kickable_stake_setup, stake_chain_detonate, true_parry_counter, orbit_body_bombs & decoy_lane_switch)", "responses": {"200": {"description": "Skill-Forge catalog"}}},
            },
            "/api/v1/skill-forge/validate": {
                "post": {
                    "summary": "Dry-run validate and test-compile a declarative custom_script JSON payload into Motorola 68000 machine code",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"preset": {"type": "string"}, "script": {"type": "object"}}}}}},
                    "responses": {"200": {"description": "Validated script and compiled 68000 byte size"}},
                }
            },
            "/api/v1/projects/{pid}/skills": {
                "get": {"summary": "Get modular 7-skill configuration (archetype behavior, custom cmd_motion/cmd_button, sp_cost, damage, hit_effect, box_scale, anim_id, fx_sprite, voice_slot, command_conflicts & lint_issues)", "responses": {"200": {"description": "OK"}}},
                "patch": {"summary": "Partially merge/update modular 7-skill design & custom commands (10 archetypes including custom_script)", "responses": {"200": {"description": "Updated skills, command_conflicts & lint_issues"}}},
            },
            "/api/v1/projects/{pid}/skills/lint": {
                "get": {"summary": "Run static Mega Drive hardware Linter on all skills (ground 214 block, on_enter voice+FX $A030 clash, slot 1/2/3 VRAM overlap, hit-confirm dx>36, unreachable at_kf)", "responses": {"200": {"description": "Linter report"}}}
            },
            "/api/v1/projects/{pid}/skills/{skill_key}/script": {
                "post": {
                    "summary": "Install a programmable 68000 Skill-Forge script or preset (e.g. spirit_mirror_reflect, dual_reigun, mega_spirit_wave_9, counter_flash_stance, time_stop_barrage) onto a skill slot",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"preset": {"type": "string"}, "script": {"type": "object"}, "name": {"type": "string"}, "cmd_motion": {"type": "string"}, "cmd_button": {"type": "string"}, "sp_cost": {"type": "integer"}, "anim_id": {"type": "integer"}, "fx_sprite": {"type": "string"}, "auto_hybrid": {"type": "boolean", "default": True}}}}}},
                    "responses": {"200": {"description": "Installed custom_script skill"}},
                }
            },
            "/api/v1/projects/{pid}/fx": {
                "get": {"summary": "Get all 8 customizable skill FX sprite slots, global/per-slot visual style & live PNG previews", "responses": {"200": {"description": "FX workshop report"}}},
                "patch": {"summary": "Update global_style (lightning/flame/frost/sword/shadow/holy) or per-slot slot_styles", "responses": {"200": {"description": "Updated FX report"}}},
            },
            "/api/v1/projects/{pid}/fx/{fx_key}": {
                "get": {"summary": "Get single FX sprite PNG preview (?pal=p1) or raw 4-bit indexed pixels (?raw=1)", "responses": {"200": {"description": "OK"}}},
                "put": {"summary": "Save custom 4-bit indexed pixel buffer (pixels_b64) for FX slot", "responses": {"200": {"description": "Updated FX report"}}},
                "delete": {"summary": "Reset FX slot back to styled procedural artwork", "responses": {"200": {"description": "Updated FX report"}}},
            },
            "/api/v1/projects/{pid}/fx/{fx_key}/import": {
                "post": {"summary": "Import PNG or green-screen image (file_path or png_b64) as custom FX sprite for fx_key", "responses": {"200": {"description": "Updated FX report"}}},
            },
            "/api/v1/projects/{pid}/voices": {
                "get": {"summary": "Get all 8 Z80 4-bit DPCM voice slots status, 32KB bank budget, SNR & waveform peaks", "responses": {"200": {"description": "Voice bank report"}}},
            },
            "/api/v1/projects/{pid}/voices/{slot}": {
                "post": {
                    "summary": "Import WAV/audio for Z80 voice slot (0..7) via local file_path or wav_b64 + optional trim/pitch/gain",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"file_path": {"type": "string"}, "wav_b64": {"type": "string"}, "label": {"type": "string"}, "trim_start_ms": {"type": "integer"}, "trim_end_ms": {"type": "integer"}, "gain_db": {"type": "number"}, "pitch_semitones": {"type": "number"}, "pre_emphasis": {"type": "number"}, "auto_trim_silence": {"type": "boolean"}}}}}},
                    "responses": {"200": {"description": "Updated voice bank report"}},
                },
                "patch": {
                    "summary": "Update non-destructive trim/pitch/gain/pre_emphasis/auto_trim_silence/label for voice slot (0..7) and recompile 32KB Z80 bank",
                    "responses": {"200": {"description": "Updated voice bank report"}},
                },
                "delete": {
                    "summary": "Remove uploaded WAV from voice slot (0..7) and recompile Z80 bank",
                    "responses": {"200": {"description": "Updated voice bank report"}},
                },
            },
            "/api/v1/projects/{pid}/voices/{slot}/audio.wav": {
                "get": {"summary": "Download/stream playable WAV preview for slot (0..7): ?mode=dpcm (authentic MD 8kHz 4-bit DPCM) or ?mode=raw (8kHz PCM)", "responses": {"200": {"description": "audio/wav"}}},
            },
            "/api/v1/projects/{pid}/voices/batch-import": {
                "post": {
                    "summary": "Batch import multiple WAV voice clips ({voices: [{slot, file_path|wav_b64, pitch_semitones, gain_db, ...}]})",
                    "responses": {"200": {"description": "Updated voice bank report"}},
                }
            },
            "/api/v1/projects/{pid}/voices/synth-defaults": {
                "post": {
                    "summary": "Generate 100% original retro arcade vocal-formant + Qi-blade WAV clips for all (or only_empty) 8 slots",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"only_empty": {"type": "boolean", "default": False}}}}}},
                    "responses": {"200": {"description": "Updated voice bank report"}},
                }
            },
            "/api/v1/projects/{pid}/quality-audit": {
                "get": {"summary": "Run quantitative 0..100 Quality Audit across VDP budget, alignment, scale consistency, pixel-hitbox fit & skills/voices", "responses": {"200": {"description": "Quality audit report (score, grade, metrics, hard_errors, issues)"}}}
            },
            "/api/v1/projects/{pid}/validate": {
                "get": {"summary": "Run full Mega Drive hardware, slot integrity & quality-gate validation (errors, warnings, quality_score, tile budget)", "responses": {"200": {"description": "Validation result"}}}
            },
            "/api/v1/projects/{pid}/render-sheet": {
                "get": {"summary": "Render labeled contact sheet PNG of all frames in the project (for Vision Agents)", "responses": {"200": {"description": "image/png"}}}
            },
            "/api/v1/projects/{pid}/verify-mod": {
                "post": {"summary": "Verify hardware budgets & in-memory runtime Mod soft-patch against verified Official ROM (ZERO .md ROM written to disk!)", "responses": {"200": {"description": "Mod verification telemetry report"}}}
            },
            "/api/v1/projects/{pid}/install-mod": {
                "post": {"summary": "Export & install copyright-free .yyhchar Mod directly into Launcher's char_mods/ directory (and optionally activate it)", "responses": {"200": {"description": "Installed mod info"}}}
            },
            "/api/v1/projects/{pid}/export-and-install": {
                "post": {"summary": "Atomically export build/{pid}.yyhchar AND install into Launcher char_mods/ so the mod appears immediately in-game", "responses": {"200": {"description": "Export + install receipt"}}}
            },
            "/api/v1/projects/{pid}/auto-acceptance": {
                "post": {"summary": "One-call full acceptance gate: static linter + honest quality audit + validate + verify_mod + pure-RAM windowless native_libretro scenario verification + composite PNG sheet", "responses": {"200": {"description": "Full acceptance telemetry & acceptance_sheet_url"}}}
            },
            "/api/v1/projects/{pid}/auto-acceptance-sheet.png": {
                "get": {"summary": "Download latest composite PNG sheet from /auto-acceptance for instant visual review", "responses": {"200": {"description": "image/png"}}}
            },
            "/api/v1/projects/{pid}/smoke-test": {
                "post": {"summary": "Run single-move headless native yyh_hd smoke verification strictly via in-RAM soft-patching on top of verified Official ROM", "responses": {"200": {"description": "Smoke test JSON"}}}
            },
            "/api/v1/projects/{pid}/bizhawk-test": {
                "post": {
                    "summary": "[RETIRED — HTTP 410] BizHawk is permanently disabled; use /api/v1/projects/{pid}/native-test or /auto-acceptance instead",
                    "responses": {"410": {"description": "BizHawk retired; migrate to /native-test"}},
                }
            },
            "/api/v1/projects/{pid}/record-showcase": {
                "post": {
                    "summary": "Record a crisp 60fps stereo MP4 showcase video (4x nearest-neighbor, CJK move banners, optional live 68000 hitboxes, single or Dual-Mod 3MB/4MB) purely in RAM via genesis_plus_gx_hd.dll",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"scenarios": {"type": "array", "items": {"type": "object"}}, "opponent_slot": {"type": "integer"}, "opponent_mod_id": {"type": "string"}, "draw_hitboxes": {"type": "boolean", "default": False}, "scale": {"type": "integer", "default": 4}, "out_mp4_path": {"type": "string"}}}}}},
                    "responses": {"200": {"description": "MP4 path, telemetry & download_url"}},
                }
            },
            "/api/v1/projects/{pid}/showcase.mp4": {
                "get": {"summary": "Download the latest recorded 60fps stereo MP4 showcase video for project {pid}", "responses": {"200": {"description": "video/mp4"}}}
            },
            "/api/v1/projects/{pid}/playtest": {
                "post": {"summary": "Launch live in-RAM Mod playtest window (mode: training | hd_client | vs_ai, optional opponent_mod_id for Dual-Mod) on verified Official ROM", "responses": {"200": {"description": "Launched PID"}}}
            },
            "/api/v1/projects/{pid}/export": {
                "get": {"summary": "Download copyright-free .yyhchar community package ZIP", "responses": {"200": {"description": "application/octet-stream"}}}
            },
            "/api/v1/task/build": {
                "post": {"summary": "Build unified yyh-studio-task/1 structured co-creation task & prompt (supports local / local_no_image / web_chat, ZH/EN, previous_round feedback)", "responses": {"200": {"description": "Structured task + rendered prompt"}}}
            },
            "/api/v1/projects/{pid}/snapshots": {
                "get": {"summary": "List content-addressed project snapshots", "responses": {"200": {"description": "Snapshot list"}}},
                "post": {"summary": "Create a deduplicated project snapshot before major edits", "responses": {"200": {"description": "Created snapshot record"}}}
            },
            "/api/v1/projects/{pid}/snapshots/{sid}/restore": {
                "post": {"summary": "Restore snapshot {sid} atomically with safety backup and fresh revision", "responses": {"200": {"description": "Restore summary + new_revision"}}}
            },
            "/api/v1/projects/{pid}/review": {
                "get": {"summary": "Get player review status & multi-round feedback history", "responses": {"200": {"description": "Review record"}}},
                "patch": {"summary": "Update review status or approved items", "responses": {"200": {"description": "Updated review record"}}}
            },
            "/api/v1/projects/{pid}/review/feedback": {
                "post": {"summary": "Submit round playtest feedback (verdict, rejected_moment, allowed_scope, verification_hint)", "responses": {"200": {"description": "Persisted feedback entry"}}}
            },
            "/api/v1/projects/{pid}/animations/{aid}/compare": {
                "get": {"summary": "Compare animation {aid} before/after frame data (startup/active/recovery/earliest_guard_frame) against vanilla ROM or snapshot_id", "responses": {"200": {"description": "Comparison JSON"}}}
            },
            "/api/v1/projects/{pid}/native-test": {
                "post": {"summary": "Run snapshot-isolated combat scenarios purely in RAM via native_libretro (zero BizHawk & zero ffmpeg required)", "responses": {"200": {"description": "Native libretro telemetry + screenshots"}}}
            },
            "/api/v1/projects/{pid}/auto-acceptance": {
                "post": {"summary": "Run honest 5-dimension acceptance gate (technical, content integrity, runtime scenario reconciliation, review, delivery)", "responses": {"200": {"description": "5-dimension honest acceptance report"}}}
            },
            "/api/v1/projects/{pid}/export-and-install": {
                "post": {"summary": "Atomically export & install identical SHA-256 .yyhchar bytes (defaults to activate=False)", "responses": {"200": {"description": "Export/install summary + SHA-256"}}}
            },
            "/api/v1/projects/{pid}/agent-result": {
                "post": {"summary": "Submit optional structured Agent round handback verified against current disk revision", "responses": {"200": {"description": "Verified handback record"}}}
            },
        },
    }
