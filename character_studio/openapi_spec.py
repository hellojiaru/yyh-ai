"""Machine-Readable OpenAPI 3.1 Specification & LLM Agent Quickstart Guide for YYH Character Studio."""
from __future__ import annotations

from typing import Any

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
        "version": "1.3.0",
        "compliance_policy": {
            "mode": "mod_only_in_ram_soft_patch",
            "zero_modified_roms_on_disk": True,
            "verified_official_roms": ["71CEAC6F (JP Official)", "FE3FB8EE (BR Official Sunset Fighters)", "3AFFA6CC (Verified CN)"],
            "note": "Studio NEVER modifies or outputs a .md ROM file. Projects export strictly as copyright-free .yyhchar Mod packages (PNG+JSON+WAV) loaded in volatile RAM on top of the player's own verified Official ROM.",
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
            "0. GET /api/v1/rom-status -> verify a player-supplied Official ROM (71CEAC6F / FE3FB8EE / 3AFFA6CC) is present.",
            "1. GET /api/v1/projects -> inspect existing projects (built-in original demo is 'azure_fang').",
            "2. POST /api/v1/projects -> create a new character (set clone_from='azure_fang' to start with full 77-frame template, 181 hitboxes & 8 original voices, or clone_from='' for minimal starter).",
            "3. PATCH /api/v1/projects/{pid}/profile -> set name, kanji (auto-generates 32x16 MD nameplate), title, author, dizzy_threshold.",
            "4. PUT /api/v1/projects/{pid}/palettes -> set 16-color p1 palette + auto_generate_alt=true for HUD-safe 2P/3P/4P swaps.",
            "5. POST /api/v1/projects/{pid}/frames/batch-import OR /frames/import-sheet -> import generated PNG art (accepts local file_path OR base64 png_b64, with automatic green-screen stripping, foot-line alignment, quantization & <=56t safety fit!).",
            "6. PUT /api/v1/projects/{pid}/slots -> bind ROM sprite slots (1..155) to imported frame names.",
            "7. PUT /api/v1/projects/{pid}/animations/{aid} and PUT /api/v1/projects/{pid}/hitboxes/{hb_id} -> tune frame data (dur/dx/dy) and collision boxes/damage.",
            "8. PATCH /api/v1/projects/{pid}/skills -> tune the 7 zero-assembly 68000 special moves.",
            "9. POST /api/v1/projects/{pid}/voices/batch-import (or /voices/{slot} or /voices/synth-defaults) -> import TTS/recorded WAV voices for the 8 Z80 slots (0=kiai..7=heal), tune pitch/gain/trim via PATCH /voices/{slot}.",
            "10. GET /api/v1/projects/{pid}/validate -> verify 0 errors / 0 warnings (tile budget, missing frames, HUD safety, 32KB Z80 voice bank).",
            "11. GET /api/v1/projects/{pid}/render-sheet and GET /api/v1/projects/{pid}/animations/128/preview.png -> visually inspect your artwork & hitboxes (multimodal Vision Agents).",
            "12. POST /api/v1/projects/{pid}/verify-mod -> verify runtime soft-patch delta (ZERO .md ROM written!); then POST /api/v1/projects/{pid}/smoke-test -> verify in-RAM Mod loading, 0x002BF000 hitbox ptr, real combat damage, 0 crashes & live Z80 Bank 0x2E00 playback on BizHawk!",
            "13. POST /api/v1/projects/{pid}/install-mod -> install .yyhchar directly into Launcher's char_mods/ folder, OR GET /api/v1/projects/{pid}/export -> download copyright-free .yyhchar community Mod package.",
        ],
        "verified_animation_ids": ANIM_CATALOG,
        "voice_slots": VOICE_SLOTS,
        "palette_roles": PALETTE_SLOT_ROLES,
    }


def build_openapi_spec(base_url: str) -> dict[str, Any]:
    """Complete OpenAPI 3.1.0 specification for YYH Character Studio Agent API."""
    root = base_url.rstrip("/")
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "YYH Character Studio API",
            "version": "1.3.0",
            "description": (
                "100% Compliant Mod-Only REST API for AI Agents to create, edit, voice (Z80 4-bit DPCM), "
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
            "/api/v1/projects/{pid}/hitboxes/{hb_id}": {
                "get": {"summary": "Get single Treasure hitbox entry (0..180)", "responses": {"200": {"description": "OK"}}},
                "put": {"summary": "Update single hitbox entry (meta_slot, attack_hdr, attack_boxes, guard_boxes, hurtboxes, pushbox)", "responses": {"200": {"description": "Updated hitbox"}}},
            },
            "/api/v1/projects/{pid}/skills": {
                "get": {"summary": "Get parametric 68000 special-move configuration", "responses": {"200": {"description": "OK"}}},
                "patch": {"summary": "Partially merge/update parametric special-move parameters (zero 68000 assembly)", "responses": {"200": {"description": "Updated skills"}}},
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
            "/api/v1/projects/{pid}/validate": {
                "get": {"summary": "Run full Mega Drive hardware & slot integrity validation (errors, warnings, tile budget)", "responses": {"200": {"description": "Validation result"}}}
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
            "/api/v1/projects/{pid}/smoke-test": {
                "post": {"summary": "Run automated headless BizHawk 68000+Z80 verification strictly via in-RAM soft-patching on top of verified Official ROM", "responses": {"200": {"description": "Smoke test JSON"}}}
            },
            "/api/v1/projects/{pid}/playtest": {
                "post": {"summary": "Launch live in-RAM Mod playtest window (mode: training | hd_client | vs_ai) on verified Official ROM", "responses": {"200": {"description": "Launched PID"}}}
            },
            "/api/v1/projects/{pid}/export": {
                "get": {"summary": "Download copyright-free .yyhchar community package ZIP", "responses": {"200": {"description": "application/octet-stream"}}}
            },
        },
    }
