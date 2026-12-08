"""OpenAPI 3.1 Schema & Agent Quickstart Guide for YYH HD Studio (`/api/v1`)."""
from __future__ import annotations

from typing import Any

from . import __version__


def build_agent_guide(base_url: str = "http://127.0.0.1:19960") -> dict[str, Any]:
    return {
        "name": "YYH HD Pack Studio Agent API",
        "version": __version__,
        "python_sdk": "from hd_studio.studio_client import HDStudioClient",
        "agent_skills": [
            ".agents/skills/yyh-hd-pack-creator/SKILL.md",
        ],
        "base_url": base_url,
        "openapi_url": f"{base_url}/api/v1/openapi.json",
        "compliance_policy": [
            "Zero bundled copyrighted IP assets or ROM bytes inside HD Studio.",
            "Vanilla 1x pixel references are decoded strictly live in RAM from the user's own verified ROM.",
            "Never include raw ROM reference sheets inside exported `.yyhpack` archives.",
            "Both Full Packs and Lightweight Incremental Patch Packs (only modified frames/stages/portraits) are supported.",
        ],
        "fighter_key_conventions": {
            "vanilla_1p": "<slug> (one of: genkai, kurama, kuwabara, yusuke, hiei, sensui, jin, itsuki, elder_toguro, chu, toguro)",
            "vanilla_alt_color": "<slug>_p2 | <slug>_p3 | <slug>_p4 (optional 2P/3P/4P alternate L4 skins)",
            "custom_yyhchar_1p": "custom:<mod_id> (e.g. custom:azure_fang, custom:kof_terry — dynamically bound to whichever ROM slot the mod mounts!)",
            "custom_yyhchar_alt_color": "custom:<mod_id>:p2 | :p3 | :p4",
        },
        "workflows": {
            "A_remix_existing_pack": [
                "1. GET /api/v1/catalog -> inspect `installed_hd_packs` (e.g. `yyh_hd_complete_v2`).",
                "2. POST /api/v1/projects/import-pack with {source_pack_id: 'yyh_hd_complete_v2', new_project_id: 'my_remix'} -> unpacks all stages, portraits & 1,145 L4 frames into editable PNGs + poses.json.",
                "3. Edit specific poses via POST /api/v1/projects/{pid}/fighters/{fkey}/poses/{pose_id}/hd or PATCH calibration (off_x, off_y, draw_w, draw_h), or run /process (defringe, grade, auto_calibrate).",
                "4. Check GET /api/v1/projects/{pid}/diff & GET /api/v1/projects/{pid}/audit (target score >= 85).",
                "5. Inspect visual contact sheet GET /api/v1/projects/{pid}/fighters/{fkey}/contact-sheet.png?only_modified=1.",
                "6. Run headless real-engine verification: POST /api/v1/projects/{pid}/playtest with {fighter_key, stage_id, mode: 'patch', headless_frames: 80, headless_shot_out: '...'} -> verify verify.l4_hits[0] == true!",
                "7. Export lightweight patch pack: POST /api/v1/projects/{pid}/export {mode: 'patch'} OR install directly via POST /api/v1/projects/{pid}/install.",
            ],
            "B_custom_yyhchar_independent_hd": [
                "1. GET /api/v1/catalog -> inspect `custom_fighters` (all `.yyhchar` in char_mods/ and character_studio/projects/).",
                "2. POST /api/v1/projects with {id: 'kof_terry_hd', init_custom_fighters: ['kof_terry']}.",
                "3. POST /api/v1/projects/{pid}/fighters/custom:kof_terry/export-ref-grids {out_dir: '...', cols: 4, rows: 4} -> exports numbered 4x4 pixel reference sheets + portrait_ref_256.png + grids_manifest.json!",
                "4. Generate/paint 1990s cel-anime sheets (locking Sheets 2..N to Sheet 1 character anchor) + 256x256 portrait.",
                "5. POST /api/v1/projects/{pid}/fighters/custom:kof_terry/poses/import-sheet {file_path, sheet_index, cols: 4, rows: 4, edge_inset: 6, strip_bg: 'auto', use_ref_key: true} -> auto-slices, removes faint grid borders, runs white-clothing-safe reference-guided keying, de-fringes & 1:1 calibrates 16 poses in one call!",
                "6. Optional: POST .../batch-calibrate {op: 'transform', params: {scale_mul: 0.96, dx: 0, dy: 0}} to adjust global height, and POST .../generate-alt-skin {target_color_slot: 1, preset: 'kof_blue'} to derive full 2P/3P/4P alt color skins in ~1.5s!",
                "7. Verify live in real OpenGL 3.3 `yyh_hd.dll`: POST /api/v1/projects/{pid}/playtest {fighter_key: 'custom:kof_terry', opponent_slug: 'hiei', stage_id: 14, action_preset: 'special_dd_b'} -> auto-stacks enabled Launcher base packs, auto-skips the ~295f '始め' intro, and proves l4_hits[0] == true!",
                "8. Export standalone `.yyhpack` OR install directly into Launcher `hd_packs/`.",
            ],
            "C_stages_and_portraits": [
                "Stages use 2048x1024 Plane B (RGB far parallax) + Plane A (RGBA near foreground) for stage_id in [0, 2, 4, 6, 8, 10, 12, 14].",
                "POST /api/v1/projects/{pid}/stages/{stage_id}/plane_b (supports make_seamless=true, grade_gamma=1.12).",
                "POST /api/v1/projects/{pid}/stages/{stage_id}/plane_a (supports strip_white=true, make_seamless=true).",
                "Portraits use 256x256 RGBA via POST /api/v1/projects/{pid}/fighters/{fkey}/portrait.",
            ],
        },
        "quality_gate": {
            "min_audit_score": 85,
            "max_avg_white_fringe_pct": 5.0,
            "required_checks": ["GET /audit ok==true", "contact-sheet visual review", "POST /playtest headless l4_hits[0]==true"],
        },
    }


def build_openapi_spec(base_url: str = "http://127.0.0.1:19960") -> dict[str, Any]:
    def _op(summary: str, tag: str, *, req_body: dict[str, Any] | None = None, binary_out: str | None = None) -> dict[str, Any]:
        d: dict[str, Any] = {
            "tags": [tag],
            "summary": summary,
            "responses": {
                "200": {
                    "description": "OK",
                    "content": {
                        binary_out: {"schema": {"type": "string", "format": "binary"}}
                    } if binary_out else {
                        "application/json": {"schema": {"type": "object"}}
                    },
                }
            },
        }
        if req_body is not None:
            d["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": req_body}},
            }
        return d

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "YYH HD Pack Studio API",
            "version": __version__,
            "description": "Agent-first local REST API for authoring, remixing, calibrating, auditing, and packaging HD-2D L3/L4 packs for both 11 Vanilla Fighters and Custom `.yyhchar` Fighters.",
        },
        "servers": [{"url": base_url}],
        "paths": {
            "/api/v1/agent-guide": {"get": _op("Get AI Agent workflow guide & compliance rules", "Discovery")},
            "/api/v1/openapi.json": {"get": _op("Get OpenAPI 3.1 specification", "Discovery")},
            "/api/v1/catalog": {"get": _op("List ROM status, 11 vanilla fighters, 8 stages, custom .yyhchar fighters, installed hd_packs, alt_skin_presets, and studio projects", "Discovery")},
            "/api/v1/ref-silhouette/{slug}.png": {"get": _op("Get height-comparison reference silhouette PNG + X-DRAW-W/X-DRAW-H headers", "Discovery", binary_out="image/png")},
            "/api/v1/projects": {
                "get": _op("List all HD Studio projects", "Projects"),
                "post": _op(
                    "Create a new HD Pack project (optionally pre-initializing vanilla and/or custom fighters)",
                    "Projects",
                    req_body={
                        "type": "object",
                        "required": ["id"],
                        "properties": {
                            "id": {"type": "string"},
                            "name_zh": {"type": "string"},
                            "name_en": {"type": "string"},
                            "author": {"type": "string"},
                            "version": {"type": "string"},
                            "priority": {"type": "integer", "default": 100},
                            "init_vanilla_fighters": {"type": "array", "items": {"type": "string"}},
                            "init_custom_fighters": {"type": "array", "items": {"type": "string"}},
                            "overwrite": {"type": "boolean", "default": False},
                        },
                    },
                ),
            },
            "/api/v1/projects/import-pack": {
                "post": _op(
                    "Import an existing installed HD Pack (`hd_packs/<id>`) or `.yyhpack`/`.zip` into an editable project",
                    "Projects",
                    req_body={
                        "type": "object",
                        "properties": {
                            "source_pack_id": {"type": "string"},
                            "file_path": {"type": "string"},
                            "zip_b64": {"type": "string"},
                            "new_project_id": {"type": "string"},
                            "overwrite": {"type": "boolean", "default": False},
                        },
                    },
                )
            },
            "/api/v1/projects/{pid}": {
                "get": _op("Get project metadata, fighters summary, and stages summary", "Projects"),
                "delete": _op("Delete an HD Studio project", "Projects"),
            },
            "/api/v1/projects/{pid}/meta": {
                "patch": _op("Update pack metadata (name, version, author, priority, description)", "Projects", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/add": {
                "post": _op(
                    "Add a Vanilla Fighter (1P..4P) or Custom `.yyhchar` Fighter to the project",
                    "Fighters",
                    req_body={
                        "type": "object",
                        "required": ["target_id"],
                        "properties": {
                            "target_id": {"type": "string", "description": "Vanilla slug (e.g. yusuke) or custom mod_id (e.g. azure_fang)"},
                            "kind": {"type": "string", "enum": ["vanilla", "custom"], "default": "vanilla"},
                            "color_slot": {"type": "integer", "minimum": 0, "maximum": 3, "default": 0},
                            "source_path": {"type": "string"},
                        },
                    },
                )
            },
            "/api/v1/projects/{pid}/fighters/{fkey}": {
                "get": _op("Get fighter pose manifest, animations, and portrait status", "Fighters"),
                "delete": _op("Remove fighter from project", "Fighters"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/{pose_id}/ref.png": {
                "get": _op("Render live 1x/Nx pixel reference PNG from local ROM or `.yyhchar`", "Fighters", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/{pose_id}/hd.png": {
                "get": _op("Get current HD PNG for a pose", "Fighters", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/{pose_id}/hd": {
                "post": _op(
                    "Import/replace HD PNG for a single pose (via `file_path` or `png_b64`)",
                    "Fighters",
                    req_body={
                        "type": "object",
                        "properties": {
                            "file_path": {"type": "string"},
                            "png_b64": {"type": "string"},
                            "strip_bg": {"type": "string", "enum": ["none", "white", "green", "auto"], "default": "none"},
                            "defringe": {"type": "boolean", "default": True},
                            "auto_calibrate": {"type": "boolean", "default": True},
                            "height_scale": {"type": "number", "default": 1.0},
                            "foot_y_bias": {"type": "number", "default": 0.0},
                            "keep_existing_calib": {"type": "boolean", "default": False},
                        },
                    },
                ),
                "delete": _op("Remove HD image for a pose", "Fighters"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/{pose_id}": {
                "patch": _op(
                    "Update pose alignment (`off_x`, `off_y`, `draw_w`, `draw_h`, `flags`) or reset to base",
                    "Fighters",
                    req_body={
                        "type": "object",
                        "properties": {
                            "off_x": {"type": "number"},
                            "off_y": {"type": "number"},
                            "draw_w": {"type": "number"},
                            "draw_h": {"type": "number"},
                            "flags": {"type": "integer"},
                            "reset_to_base": {"type": "boolean"},
                        },
                    },
                ),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/{pose_id}/process": {
                "post": _op(
                    "Run image op (`defringe`, `strip_white`, `strip_green`, `auto_calibrate`, `grade`, `flip_h`, `reset`)",
                    "Fighters",
                    req_body={"type": "object", "required": ["op"], "properties": {"op": {"type": "string"}, "params": {"type": "object"}}},
                ),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/batch-import": {
                "post": _op("Batch import HD pose PNGs from local `directory` or `items` list", "Fighters", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/poses/import-sheet": {
                "post": _op("Slice & import a `cols x rows` sprite sheet (supports `sheet_index`, `edge_inset`, `use_ref_key` white-clothing-safe keying, and returns white-fringe metrics)", "Fighters", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/batch-calibrate": {
                "post": _op("Batch calibrate / fast character-wide `transform` (`scale_mul`, `dx`, `dy`) / defringe / color-grade poses of a fighter", "Fighters", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/export-refs": {
                "post": _op("Export local 1x/4x single-frame reference PNGs + manifest JSON for Photoshop / ComfyUI", "Fighters", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/export-ref-grids": {
                "post": _op("Export numbered `cols x rows` reference sheets + portrait_ref_256.png + grids_manifest.json to `out_dir`", "Fighters", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/export-ref-grids.zip": {
                "get": _op("Download numbered `cols x rows` reference grids bundle as `.zip`", "Fighters", binary_out="application/zip"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/generate-alt-skin": {
                "post": _op("One-click derive full 2P/3P/4P alternate-color HD skin from P1 with skin/neutral/gold protection", "Fighters", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/contact-sheet.png": {
                "get": _op("Render visual contact sheet PNG for human / Agent review", "Fighters", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/portrait-ref.png": {
                "get": _op("Render live 32x32->256x256 portrait reference PNG", "Portraits", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/portrait.png": {
                "get": _op("Get current 256x256 HD portrait PNG", "Portraits", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/fighters/{fkey}/portrait": {
                "post": _op("Upload/replace 256x256 HD portrait PNG", "Portraits", req_body={"type": "object"}),
                "delete": _op("Remove or reset HD portrait", "Portraits"),
            },
            "/api/v1/projects/{pid}/stages/{sid}/guide.png": {
                "get": _op("Get 2048x1024 perspective safe-zone blueprint guide PNG", "Stages", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/stages/{sid}/{plane}.png": {
                "get": _op("Get stage Plane B or Plane A PNG", "Stages", binary_out="image/png"),
            },
            "/api/v1/projects/{pid}/stages/{sid}/{plane}": {
                "post": _op("Upload/replace stage Plane B (RGB) or Plane A (RGBA)", "Stages", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/stages/{sid}/{plane}/process": {
                "post": _op("Process stage plane (`seamless`, `strip_white`, `grade`, `reset`, `delete`)", "Stages", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/audit": {"get": _op("Run 5-dimension 0–100 Quality Audit", "Build & QA")},
            "/api/v1/projects/{pid}/diff": {"get": _op("Get granular diff of modified assets for Patch Pack export", "Build & QA")},
            "/api/v1/projects/{pid}/export": {
                "get": _op("Download compiled `.yyhpack` archive (`?mode=full|patch`)", "Build & QA", binary_out="application/zip"),
                "post": _op("Export `.yyhpack` to `out_path` and return build report + `feed.json` entry", "Build & QA", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/install": {
                "post": _op("Compile & install directly into Launcher `hd_packs/` at top priority", "Build & QA", req_body={"type": "object"}),
            },
            "/api/v1/projects/{pid}/playtest": {
                "post": _op("Launch live `yyh_hd.dll` preview OR run headless OpenGL 3.3 verification screenshot", "Build & QA", req_body={"type": "object"}),
            },
        },
    }
