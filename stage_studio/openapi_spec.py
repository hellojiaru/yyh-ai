# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""OpenAPI 3.1 Schema & Agent Quickstart Guide for YYH Stage Studio (`/api/v1`)."""
from __future__ import annotations

from typing import Any

from . import GIMMICK_TYPES, STAGE_THEMES, VANILLA_STAGES, WEATHER_TYPES, __version__


def build_agent_guide(base_url: str) -> dict[str, Any]:
    return {
        "studio": "YYH Stage Studio (幽游白书 · 魔强统一战 地图工坊)",
        "version": __version__,
        "agent_skills": [
            ".agents/skills/yyh-stage-creator/SKILL.md",
        ],
        "base_url": base_url.rstrip("/"),
        "openapi_url": f"{base_url.rstrip('/')}/api/v1/openapi.json",
        "compliance": "100% Zero-ROM-Asset Architecture. .yyhstage packages contain only original art/audio/config JSON and zero commercial ROM bytes.",
        "package_format": ".yyhstage (ZIP archive: stage.json + plane_b.png 2048x1024 RGB + plane_a.png 2048x1024 RGBA + thumbnail.png 320x180 + optional overlay.png + optional bgm.wav)",
        "installed_dir": "stage_mods/<stage_id>.yyhstage",
        "quick_workflow": [
            "1. GET /api/v1/catalog — inspect ROM status, 8 vanilla stage templates, 6 procedural art themes, 9 weather shaders, 8 terrain gimmick types, and installed stage mods.",
            "2. POST /api/v1/projects — create a new stage project (pass theme_id='volcanic_caldera' | 'cyber_rooftop' | 'moonlit_shrine' | 'glacial_citadel' | 'spirit_temple' | 'storm_coliseum' | 'blank').",
            "3. Optional Art: POST /api/v1/projects/{id}/layers/{plane_b|plane_a|overlay|thumbnail} (base64 or file_path) + POST .../process (op='seamless'|'strip_sky'|'grade').",
            "4. Configure Atmosphere, Physics & Terrain Gimmicks: PATCH /api/v1/projects/{id} with visual/audio/rules/gimmicks.",
            "5. Optional Custom BGM: POST /api/v1/projects/{id}/bgm/generate (synthesizes looping 16-bit 44.1kHz stereo WAV) or POST /api/v1/projects/{id}/bgm (upload custom WAV).",
            "6. Quality Audit (>=85/100): GET /api/v1/projects/{id}/audit",
            "7. Real OpenGL 3.3 Headless Combat Verification: POST /api/v1/projects/{id}/playtest with {headless:true, headless_frames:365} — verifies plane_b/plane_a textures, weather shader, and live gimmick triggers!",
            "8. Install to Launcher MOD Hub & Stage Selector: POST /api/v1/projects/{id}/install {enable:true, select_in_launcher:true}",
        ],
        "weather_types": [w["id"] for w in WEATHER_TYPES],
        "gimmick_types": [g["id"] for g in GIMMICK_TYPES],
        "themes": [t["id"] for t in STAGE_THEMES],
        "vanilla_stage_ids": [s["id"] for s in VANILLA_STAGES],
        "python_sdk": "from stage_studio.studio_client import StageStudioClient",
    }


def build_openapi_spec(base_url: str) -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "YYH Stage Studio Agent REST API",
            "version": __version__,
            "description": "Local zero-auth REST API to author, process, audit, OpenGL-verify, export, and install custom .yyhstage arena mods for Yu Yu Hakusho: Makyou Toitsusen.",
        },
        "servers": [{"url": base_url.rstrip("/")}],
        "paths": {
            "/api/v1/health": {"get": {"summary": "Health check"}},
            "/api/v1/agent-guide": {"get": {"summary": "Agent quickstart guide & schemas"}},
            "/api/v1/catalog": {"get": {"summary": "List ROM status, themes, weather, gimmicks, vanilla stages & installed mods"}},
            "/api/v1/blueprint.png": {"get": {"summary": "Download 2048x1024 composition safe-zone & lane coordinate guide PNG"}},
            "/api/v1/projects": {
                "get": {"summary": "List all Stage Studio projects"},
                "post": {"summary": "Create a new custom stage project (optional procedural theme initialization)"},
            },
            "/api/v1/projects/import": {"post": {"summary": "Import existing .yyhstage archive (or installed stage_mods/<id>) for remixing"}},
            "/api/v1/projects/{pid}": {
                "get": {"summary": "Get full stage config, layer info, BGM info, and 5-dimension audit"},
                "patch": {"summary": "Update metadata, visual/weather, audio, physics rules, or terrain gimmicks"},
                "delete": {"summary": "Delete a stage project"},
            },
            "/api/v1/projects/{pid}/generate-theme": {"post": {"summary": "Generate 2048x1024 seamless dual-plane art + optional preset atmosphere/gimmicks"}},
            "/api/v1/projects/{pid}/layers/{layer}": {
                "get": {"summary": "Download PNG image for plane_b, plane_a, overlay, or thumbnail"},
                "post": {"summary": "Upload/import PNG or JPG into plane_b, plane_a, overlay, or thumbnail"},
                "delete": {"summary": "Delete optional overlay.png layer"},
            },
            "/api/v1/projects/{pid}/layers/{layer}/process": {"post": {"summary": "Run image processing (seamless, strip_sky, grade, resize_2048)"}},
            "/api/v1/projects/{pid}/bgm": {
                "get": {"summary": "Download/stream custom bgm.wav"},
                "post": {"summary": "Upload 16-bit PCM WAV BGM"},
                "delete": {"summary": "Remove custom bgm.wav and revert to vanilla MD BGM"},
            },
            "/api/v1/projects/{pid}/bgm/generate": {"post": {"summary": "Synthesize seamless 16-bit stereo theme loop WAV"}},
            "/api/v1/projects/{pid}/audit": {"get": {"summary": "Run 5-dimension quality & zero-ROM compliance audit (0-100)"}},
            "/api/v1/projects/{pid}/playtest": {"post": {"summary": "Launch real yyh_hd.dll interactive playtest or headless OpenGL 3.3 verification shot"}},
            "/api/v1/projects/{pid}/playtest-shot.png": {"get": {"summary": "Fetch latest headless playtest OpenGL screenshot"}},
            "/api/v1/projects/{pid}/export": {"get": {"summary": "Export & download compliant .yyhstage package"}},
            "/api/v1/projects/{pid}/install": {"post": {"summary": "Build & install .yyhstage directly into stage_mods/ and enable in Launcher"}},
            "/api/v1/projects/{pid}/feed": {"post": {"summary": "Generate community subscription feed.json with SHA-256 & MD5"}},
        },
    }
