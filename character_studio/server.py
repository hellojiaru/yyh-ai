# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Zero-Dependency Local HTTP & Agent-First REST API Server for YYH Character Studio.

Exposes:
  - Full Web IDE static frontend (`/`, `/style.css`, `/app.js`)
  - Granular Agent-First REST API (`/api/v1/*`) with OpenAPI 3.1 (`/api/v1/openapi.json`),
    Agent Quickstart Guide (`/api/v1/agent-guide`), CORS, batch/sprite-sheet import (supporting local
    `file_path` or `png_b64`), granular animation/hitbox/skill CRUD, hardware validation, visual
    contact-sheet & hitbox-strip PNG renderers, real MD ROM compilation & headless BizHawk smoke tests.
  - Exclusive Windows port binding (`SO_EXCLUSIVEADDRUSE`) + automatic free-port probing to prevent collisions.
"""
from __future__ import annotations

import base64
import io
import json
import mimetypes
import socket
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np

from .acceptance_engine import probe_runtime_backends
from .bizhawk_harness import run_auto_acceptance, run_bizhawk_scenarios, run_calibrated_move_compare
from .task_engine import build_studio_task, parse_modification_spec, resolve_move_intent
from .fx_builder import (
    BOX_SCALE_MULT,
    FX_SPEC_BY_KEY,
    FX_SPRITE_SPECS,
    FX_STYLE_CATALOG,
    FX_STYLE_IDS,
    FX_SYMMETRY_MODES,
    HIT_EFFECT_PRESETS,
    import_png_to_fx_canvas,
    normalize_fx_config,
)
from .m68k_parametric import (
    CMD_BUTTON_CATALOG,
    CMD_MOTION_CATALOG,
    SKILL_ANIM_CHOICES,
    SKILL_BEHAVIOR_CATALOG,
    SKILL_ORDER,
    detect_skill_command_conflicts,
    normalize_skills_commands,
)
from .md_vdp import (
    CANVAS_H,
    CANVAS_W,
    PALETTE_SLOT_ROLES,
    analyze_frame_vdp,
    encode_portrait_png_to_32x32,
    generate_alt_palettes,
    import_png_to_112_canvas,
    indexed_to_rgba,
    render_kanji_nameplate_32x16,
    snap_palette,
)
from .mod_patcher import (
    build_runtime_mod_patch_from_project,
    get_official_rom_status,
    install_project_as_char_mod,
    scan_char_mods,
    verify_official_rom,
)
from .openapi_spec import build_agent_guide, build_openapi_spec
from .playtest import launch_playtest, run_headless_smoke_test
from .project_io import (
    STUDIO_DIR,
    autofit_project_hitboxes,
    build_animation_visual_compare,
    build_move_baseline_summary,
    can_allocate_isolated_hitbox_slot,
    compute_anim_frame_data,
    compute_animation_comparison,
    compute_project_diff_summary,
    create_char_snapshot,
    create_new_project,
    create_original_demo_project,
    create_round_baseline_snapshot,
    create_vanilla_mod_project,
    delete_frame_npy,
    delete_fx_frame_npy,
    delete_project,
    delete_voice_slot_wav,
    export_yyhchar_bytes,
    frame_to_png_b64,
    get_effective_max_hitbox_slots,
    get_hitbox_slot_references,
    get_project_acceptance_state,
    get_project_fx_report,
    get_project_quality_audit,
    get_project_review_state,
    get_project_revision,
    get_project_voices_report,
    get_voice_slot_preview_wav,
    import_yyhchar_bytes,
    isolate_hitbox_for_animation,
    list_char_snapshots,
    list_projects,
    list_starter_templates,
    load_frame_npy,
    load_fx_frame_npy,
    load_project_json,
    load_project_portrait_and_kanji,
    normalize_project_frames,
    project_dir,
    project_voice_slot_specs,
    render_anim_sheet_png,
    render_contact_sheet_png,
    restore_char_snapshot,
    save_frame_npy,
    save_fx_frame_npy,
    save_project_json,
    save_voice_slot_wav,
    scale_all_project_frames,
    slice_sprite_sheet_and_import,
    synthesize_default_voices,
    transform_project_frame,
    update_project_review_state,
    update_voice_slot_config,
    validate_project,
)
from .storage_core import RevisionConflictError, atomic_write_bytes, project_write_lock
from .quality_tools import VANILLA_PHYSIQUE_RULERS
from .treasure_tables import ANIM_CATALOG, ANIM_META_BY_ID
from .vanilla_decoder import (
    get_vanilla_fighter_bundle,
    list_vanilla_fighters_catalog,
)
from .native_skills import (
    decode_native_moves_for_fighter,
    list_fighter_native_fx_metas,
    render_rom_fx_meta_png,
)
from .skill_forge import (
    ROM_NATIVE_FX_CATALOG,
    SKILL_FORGE_CONDITIONS,
    SKILL_FORGE_PRESETS,
    SKILL_FORGE_PRIMITIVES,
    SKILL_FORGE_VERSION,
    lint_project_skills,
    lint_skill_script,
    validate_and_normalize_skill_script,
)
from .video_recorder import record_showcase_video
from .voice_bank import MAX_BANK_BYTES as VOICE_MAX_BANK_BYTES, VOICE_SLOTS

WEB_DIR = STUDIO_DIR / "web"


def _read_binary_payload(body: dict[str, Any], b64_key: str = "png_b64") -> bytes:
    """Support BOTH base64 payloads AND local file paths (super convenient for local AI Agents!)."""
    fp = body.get("file_path")
    if fp:
        p = Path(str(fp))
        if not p.is_file():
            raise FileNotFoundError(f"本地文件不存在: {p}")
        return p.read_bytes()
    raw_b64 = str(body.get(b64_key) or body.get("data_b64") or "")
    if not raw_b64:
        raise ValueError(f"请提供 `{b64_key}` (base64) 或 `file_path` (本地路径)")
    if "," in raw_b64:
        raw_b64 = raw_b64.split(",", 1)[1]
    return base64.b64decode(raw_b64)


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _base_url(self) -> str:
        host = self.headers.get("Host") or f"127.0.0.1:{self.server.server_address[1]}"
        return f"http://{host}"

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = 200,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_cors_headers()
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(raw, "application/json; charset=utf-8", status=status)

    def _read_json(self) -> dict[str, Any]:
        cl = int(self.headers.get("Content-Length", "0"))
        if cl <= 0:
            return {}
        return json.loads(self.rfile.read(cl).decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    # =========================================================================
    # Shared Project Detail Builder
    # =========================================================================
    def _build_project_detail(self, pid: str) -> dict[str, Any]:
        data = load_project_json(pid)
        pdir = project_dir(pid)
        pal = data["palettes"]["p1"]
        is_vanilla = data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None
        port_arr, kanji_arr = load_project_portrait_and_kanji(pid, data)
        port_b64 = frame_to_png_b64(port_arr, pal) if port_arr is not None else ""
        kanji_b64 = frame_to_png_b64(kanji_arr, pal) if kanji_arr is not None else ""
        slot_map = data.get("slot_to_frame", {})
        inv_slots: dict[str, list[int]] = {}
        for s_k, fn in slot_map.items():
            inv_slots.setdefault(fn, []).append(int(s_k))

        frames_info = []
        total_tiles = 0
        vanilla_info: dict[str, Any] | None = None
        if is_vanilla:
            vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
            for fn, fmeta in vb["frames_meta"].items():
                frames_info.append({
                    "name": fn,
                    "tiles": fmeta["tiles"],
                    "pieces": fmeta["pieces"],
                    "edge_clipped": fmeta["edge_clipped"],
                    "over_safe_cap": False,
                    "over_hard_cap": False,
                    "foot_y": fmeta["foot_y"],
                    "bbox": fmeta["bbox"],
                    "air": False,
                    "rom_virtual": True,
                    "slots": sorted(inv_slots.get(fn, [])),
                })
            rom_bytes_live = verify_official_rom()["bytes"]
            native_moves_full = decode_native_moves_for_fighter(
                rom_bytes_live,
                vb["slot"],
                data.get("animations", vb["animations"]),
                data.get("hitboxes", vb["hitboxes"]),
                overrides=data.get("native_move_overrides"),
            )
            vanilla_info = {
                "slot": vb["slot"],
                "rom_idx": vb["rom_idx"],
                "name_zh": vb["name_zh"],
                "name_en": vb["name_en"],
                "n_meta": vb["n_meta"],
                "n_hitboxes": vb["n_hitboxes"],
                "skill_anim_choices": vb["skill_anim_choices"],
                "native_moves": vb["native_moves"],
                "native_moves_full": native_moves_full,
                "native_fx_metas": list_fighter_native_fx_metas(vb["slot"], rom_bytes_live),
                "default_physics": vb["physics"],
            }
        else:
            fdir = pdir / "frames"
            if fdir.exists():
                for npy in sorted(fdir.glob("*.npy")):
                    arr = np.load(npy).astype(np.uint8)
                    diag = analyze_frame_vdp(arr)
                    total_tiles += diag["tiles"]
                    frames_info.append({
                        "name": npy.stem,
                        "tiles": diag["tiles"],
                        "pieces": diag["pieces"],
                        "edge_clipped": diag["edge_clipped"],
                        "over_safe_cap": diag["over_safe_cap"],
                        "over_hard_cap": diag["over_hard_cap"],
                        "foot_y": diag["foot_y"],
                        "bbox": diag["bbox"],
                        "air": bool(data.get("frames_meta", {}).get(npy.stem, {}).get("air", False)),
                        "slots": sorted(inv_slots.get(npy.stem, [])),
                    })
        build_rep = None
        for cand_name in ("mod_report.json", "build_report.json"):
            brp = pdir / "build" / cand_name
            if brp.exists():
                try:
                    build_rep = json.loads(brp.read_text(encoding="utf-8"))
                    break
                except Exception:
                    pass
        vdir = pdir / "voices"
        if data.get("project_kind") == "vanilla_mod" and vanilla_info is not None:
            v_specs = project_voice_slot_specs(data)
            v_custom = sum(1 for sp in v_specs if (vdir / sp["filename"]).exists())
            v_total = len(v_specs)
            v_filled = v_total if vanilla_info else v_custom
            vb_bytes = 0
        else:
            v_total = len(VOICE_SLOTS)
            v_filled = sum(1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists())
            vb_bytes = (pdir / "voice_bank.bin").stat().st_size if (pdir / "voice_bank.bin").exists() else 0
        rev_info = get_project_revision(pid, data)
        last_acc, acc_hist = get_project_acceptance_state(pid)
        review_st = get_project_review_state(pid)
        snaps = list_char_snapshots(pid)
        return {
            "ok": True,
            "project": data,
            "revision": rev_info["revision"],
            "content_hash": rev_info["content_hash"],
            "is_example": pid == "azure_fang" or bool(data.get("profile", {}).get("is_example", False)),
            "frames_info": frames_info,
            "total_tiles": total_tiles,
            "portrait_b64": port_b64,
            "kanji_b64": kanji_b64,
            "last_build": build_rep,
            "last_acceptance": last_acc,
            "acceptance_history": acc_hist,
            "review": review_st,
            "snapshots": snaps,
            "official_rom": get_official_rom_status(),
            "vanilla_info": vanilla_info,
            "voice_summary": {
                "slots_filled": v_filled,
                "total_slots": v_total,
                "bank_bytes": vb_bytes,
                "max_bytes": VOICE_MAX_BANK_BYTES,
            },
        }

    # =========================================================================
    # GET
    # =========================================================================
    def do_GET(self) -> None:
        try:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            qs = parse_qs(parsed.query)
            parts = [p for p in path.split("/") if p]

            if path == "/favicon.ico":
                ico = STUDIO_DIR.parent / "hd_client" / "assets" / "yyh_icon.ico"
                if ico.exists():
                    self._send_bytes(ico.read_bytes(), "image/x-icon")
                else:
                    self._send_bytes(b"", "image/x-icon", status=204)
                return

            # --- Agent API Discovery ---
            if path in ("/api/v1/openapi.json", "/openapi.json"):
                self._send_json(build_openapi_spec(self._base_url()))
                return
            if path in ("/api/v1/agent-guide", "/api/agent-guide"):
                self._send_json(build_agent_guide(self._base_url()))
                return
            if path in ("/api/meta", "/api/v1/meta"):
                _caps = [
                    "modular_skills_v1.4",
                    "fx_workshop_8slots",
                    "z80_voice_bank_32kb",
                    "frame_transform_and_normalize",
                    "hitbox_pixel_autofit",
                    "quality_audit_gate",
                    "multi_mod_4mb_expansion",
                    "vanilla_skill_mod_v1.6",
                    "native_moves_editor_v1.7",
                    "skill_forge_68k_primitives_v1.8",
                    "bizhawk_multi_scenario_harness_v1.9",
                    "studio_v2_0",
                    "studio_v2_1",
                    "skill_forge_linter_v2.0",
                    "fx_symmetry_packing_v2.0",
                    "dual_mod_bizhawk_v2.0",
                    "video_recorder_v2.0",
                    "ai_concept_import_v2.0",
                    "treasure_1994_pixel_import_v2.1",
                    "auto_acceptance_harness_v2.1",
                    "studio_v2_2",
                    "honest_acceptance_v2.2",
                    "revision_merge_v2.2",
                    "snapshots_rollback_v2.2",
                    "unified_task_engine_v2.2",
                ]
                self._send_json({
                    "ok": True,
                    "version": "2.2",
                    "features": _caps,
                    "capabilities": _caps,
                    "base_url": self._base_url(),
                    "compliance_mode": "mod_only_in_ram_soft_patch",
                    "official_rom": get_official_rom_status(),
                    "runtime_backends": probe_runtime_backends(),
                    "starter_templates": list_starter_templates(),
                    "vanilla_fighters": list_vanilla_fighters_catalog(),
                    "vanilla_physique_rulers": VANILLA_PHYSIQUE_RULERS,
                    "fx_symmetry_modes": [
                        {"id": "none", "label": "无镜像 (原样打包)"},
                        {"id": "h_mirror", "label": "左右镜像 (H-Flip 省50%瓦片)"},
                        {"id": "hv_quad", "label": "四象限镜像 (H+V 省75%瓦片)"},
                    ],
                    "vanilla_skill_modes": [
                        {"id": "hybrid",  "label": "⚔️ 原版技能 + 叠加新必杀 (Hybrid · 推荐)", "desc": "完整保留该角色全部原版必杀技，并在无冲突搓招位上叠加 1~7 个模块化新技能"},
                        {"id": "vanilla", "label": "⚖️ 仅改数值 / 帧数 / 判定 / 物理 (Vanilla)", "desc": "100% 保留原版全部招式机制，专精平衡性、伤害、判定框、取消窗口与移动手感调整"},
                        {"id": "replace", "label": "🔥 全量替换为 7 槽自定义必杀 (Replace)", "desc": "保留原版外观、普攻与配音，用 9 大技能原型与 8 槽特效完全重铸 7 大必杀"},
                    ],
                    "palette_roles": PALETTE_SLOT_ROLES,
                    "anim_catalog": ANIM_CATALOG,
                    "max_hitbox_slots": get_effective_max_hitbox_slots(),
                    "voice_slots": VOICE_SLOTS,
                    "cmd_motions": CMD_MOTION_CATALOG,
                    "cmd_buttons": CMD_BUTTON_CATALOG,
                    "skill_behaviors": SKILL_BEHAVIOR_CATALOG,
                    "skill_anim_choices": SKILL_ANIM_CHOICES,
                    "fx_specs": FX_SPRITE_SPECS,
                    "fx_styles": FX_STYLE_CATALOG,
                    "hit_effects": [{"id": k, "label": v["label"]} for k, v in HIT_EFFECT_PRESETS.items()],
                    "box_scales": [
                        {"id": "small", "label": "紧凑 (0.75x)"},
                        {"id": "normal", "label": "标准 (1.0x)"},
                        {"id": "large", "label": "宽广 (1.3x)"},
                        {"id": "huge", "label": "巨型 (1.6x)"},
                    ],
                    "skill_forge_presets": [
                        {"id": pid_k, "name": p["name"], "desc": p["desc"]}
                        for pid_k, p in SKILL_FORGE_PRESETS.items()
                    ],
                    "canvas_w": CANVAS_W,
                    "canvas_h": CANVAS_H,
                })
                return
            if path in ("/api/rom-status", "/api/v1/rom-status"):
                self._send_json(get_official_rom_status())
                return
            if path in ("/api/char-mods", "/api/v1/char-mods"):
                self._send_json({"ok": True, "mods": scan_char_mods()})
                return
            if path in ("/api/vanilla-roster", "/api/v1/vanilla-roster"):
                self._send_json({"ok": True, "fighters": list_vanilla_fighters_catalog()})
                return
            if path in ("/api/skill-forge/catalog", "/api/v1/skill-forge/catalog"):
                self._send_json({
                    "ok": True,
                    "version": SKILL_FORGE_VERSION,
                    "conditions": SKILL_FORGE_CONDITIONS,
                    "primitives": SKILL_FORGE_PRIMITIVES,
                    "rom_native_fx": ROM_NATIVE_FX_CATALOG,
                    "presets": SKILL_FORGE_PRESETS,
                })
                return

            # Normalize `/api/v1/...` and `/api/...` into unified sub-path `sub`
            if parts and parts[0] == "api":
                sub = parts[2:] if (len(parts) >= 2 and parts[1] == "v1") else parts[1:]

                # GET /projects
                if sub == ["projects"]:
                    self._send_json({"ok": True, "projects": list_projects()})
                    return

                if len(sub) >= 2 and sub[0] == "projects":
                    pid = sub[1]

                    # GET /projects/{pid}
                    if len(sub) == 2:
                        self._send_json(self._build_project_detail(pid))
                        return

                    # GET /projects/{pid}/revision (lightweight poll for external Agent edits)
                    if sub[2:] == ["revision"]:
                        rev_info = get_project_revision(pid)
                        self._send_json({"ok": True, "project_id": pid, **rev_info})
                        return

                    if sub[2:] == ["review-status"]:
                        # Review and acceptance can change independently of project content.
                        last, _ = get_project_acceptance_state(pid)
                        self._send_json({"ok": True, "project_id": pid,
                                         "revision": get_project_revision(pid)["revision"],
                                         "review": get_project_review_state(pid),
                                         "last_acceptance": last})
                        return

                    # GET /projects/{pid}/snapshots
                    if sub[2:] == ["snapshots"]:
                        self._send_json({"ok": True, "project_id": pid, "snapshots": list_char_snapshots(pid)})
                        return

                    # GET /projects/{pid}/review
                    if sub[2:] == ["review"]:
                        self._send_json({"ok": True, "project_id": pid, "review": get_project_review_state(pid)})
                        return

                    # GET /projects/{pid}/acceptance
                    if sub[2:] == ["acceptance"]:
                        last_acc, acc_hist = get_project_acceptance_state(pid)
                        self._send_json({"ok": True, "project_id": pid, "latest": last_acc, "history": acc_hist})
                        return

                    # GET /projects/{pid}/validate
                    if sub[2:] == ["validate"]:
                        self._send_json(validate_project(pid))
                        return

                    # GET /projects/{pid}/quality-audit
                    if sub[2:] in (["quality-audit"], ["quality_audit"]):
                        self._send_json(get_project_quality_audit(pid))
                        return

                    # GET /projects/{pid}/frames
                    if sub[2:] == ["frames"]:
                        det = self._build_project_detail(pid)
                        self._send_json({"ok": True, "project_id": pid, "total_tiles": det["total_tiles"], "frames": det["frames_info"]})
                        return

                    # GET /projects/{pid}/frame/{name} or /frames/{name}
                    if len(sub) == 4 and sub[2] in ("frame", "frames"):
                        fname = sub[3]
                        arr = load_frame_npy(pid, fname)
                        if qs.get("raw") == ["1"]:
                            self._send_json({
                                "ok": True,
                                "name": fname,
                                "w": CANVAS_W,
                                "h": CANVAS_H,
                                "pixels_b64": base64.b64encode(arr.tobytes()).decode("ascii"),
                                "diag": analyze_frame_vdp(arr),
                            })
                            return
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        data = load_project_json(pid)
                        pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
                        bio = io.BytesIO()
                        indexed_to_rgba(arr, pal).save(bio, format="PNG")
                        self._send_bytes(bio.getvalue(), "image/png")
                        return

                    # GET /projects/{pid}/animations
                    if sub[2:] == ["animations"]:
                        data = load_project_json(pid)
                        anims = data.get("animations", {})
                        hbs = data.get("hitboxes", [])
                        out_list = []
                        for aid_str in sorted(anims.keys(), key=lambda x: int(x)):
                            aid_int = int(aid_str)
                            cat = ANIM_META_BY_ID.get(aid_int, {})
                            fd = compute_anim_frame_data(anims[aid_str], hbs)
                            out_list.append({
                                "id": aid_int,
                                "name": cat.get("name", f"ROM Anim #{aid_int}"),
                                "group": cat.get("group", "其他"),
                                "input": cat.get("input", ""),
                                **fd,
                            })
                        self._send_json({"ok": True, "project_id": pid, "animations": out_list})
                        return

                    # GET /projects/{pid}/animations/{aid}
                    if len(sub) == 4 and sub[2] == "animations":
                        aid = sub[3]
                        data = load_project_json(pid)
                        frs = data.get("animations", {}).get(str(aid))
                        if frs is None:
                            self._send_json({"ok": False, "error": f"动画 #{aid} 不存在"}, status=404)
                            return
                        hbs = data.get("hitboxes", [])
                        used_hb = {
                            str(fr["hb_slot"]): hbs[fr["hb_slot"]]
                            for fr in frs
                            if 0 <= int(fr["hb_slot"]) < len(hbs)
                        }
                        self._send_json({
                            "ok": True,
                            "id": int(aid),
                            "meta": ANIM_META_BY_ID.get(int(aid), {}),
                            "frame_data": compute_anim_frame_data(frs, hbs),
                            "keyframes": frs,
                            "hitboxes": used_hb,
                        })
                        return

                    # GET /projects/{pid}/diff-summary (untruncated changed animations / real content diff check!)
                    if sub[2:] in (["diff-summary"], ["diff_summary"]):
                        snap_id = (qs.get("snapshot_id") or [None])[0]
                        self._send_json({"ok": True, **compute_project_diff_summary(pid, baseline_snapshot_id=snap_id)})
                        return

                    # GET /projects/{pid}/animations/{aid}/compare (before/after frame data & guardable frame diff!)
                    if len(sub) == 5 and sub[2] == "animations" and sub[4] == "compare":
                        snap_id = (qs.get("snapshot_id") or [None])[0]
                        self._send_json(compute_animation_comparison(pid, sub[3], snapshot_id=snap_id))
                        return

                    # GET /projects/{pid}/animations/{aid}/compare-visual (L04 synchronized side-by-side frame compare)
                    if len(sub) == 5 and sub[2] == "animations" and sub[4] in ("compare-visual", "compare_visual"):
                        mode = (qs.get("mode") or ["vanilla"])[0]
                        snap_id = (qs.get("snapshot_id") or [None])[0]
                        sc_v = max(1, min(3, int((qs.get("scale") or ["2"])[0])))
                        self._send_json(build_animation_visual_compare(pid, sub[3], mode=mode, snapshot_id=snap_id, scale=sc_v))
                        return

                    # GET /projects/{pid}/animations/{aid}/preview.png
                    if len(sub) == 5 and sub[2] == "animations" and sub[4] == "preview.png":
                        aid = sub[3]
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        boxes = (qs.get("boxes") or ["1"])[0] != "0"
                        scale = max(1, min(4, int((qs.get("scale") or ["2"])[0])))
                        png = render_anim_sheet_png(pid, aid, pal_key=pal_key, draw_boxes=boxes, scale=scale)
                        self._send_bytes(png, "image/png")
                        return

                    # GET /projects/{pid}/hitboxes (list all 181 hitboxes + animation references)
                    if sub[2:] == ["hitboxes"]:
                        data = load_project_json(pid)
                        hbs = data.get("hitboxes", [])
                        slot_map = data.get("slot_to_frame", {})
                        refs: dict[int, list[int]] = {}
                        for aid_s, flist in (data.get("animations") or {}).items():
                            if str(aid_s).isdigit() and isinstance(flist, list):
                                for fr in flist:
                                    refs.setdefault(int(fr.get("hb_slot", 0)), []).append(int(aid_s))
                        items = [
                            {
                                **hb,
                                "frame": slot_map.get(str(hb.get("meta_slot", idx)), ""),
                                "anims": sorted(set(refs.get(idx, []))),
                            }
                            for idx, hb in enumerate(hbs)
                        ]
                        self._send_json({"ok": True, "project_id": pid, "count": len(items), "hitboxes": items})
                        return

                    # GET /projects/{pid}/hitboxes/{hb_id}
                    if len(sub) == 4 and sub[2] == "hitboxes":
                        hb_id = int(sub[3])
                        data = load_project_json(pid)
                        hbs = data.get("hitboxes", [])
                        if hb_id < 0 or hb_id >= len(hbs):
                            self._send_json({"ok": False, "error": f"Hitbox #{hb_id} 超出范围"}, status=404)
                            return
                        refs = get_hitbox_slot_references(data, hb_id)
                        can_iso, next_slot, iso_err = can_allocate_isolated_hitbox_slot(data, hb_id)
                        self._send_json({
                            "ok": True,
                            "hitbox": hbs[hb_id],
                            "anims": [r["anim_id"] for r in refs],
                            "references": refs,
                            "is_shared": len(refs) > 1,
                            "can_isolate": can_iso,
                            "next_isolated_slot": next_slot,
                            "isolate_block_reason": iso_err,
                            "max_hitbox_slots": get_effective_max_hitbox_slots(),
                        })
                        return

                    # GET /projects/{pid}/native-fx/{meta_slot}[.png] (100% RAM-decoded 1994 ROM FX preview!)
                    if len(sub) == 4 and sub[2] == "native-fx":
                        raw_ms = sub[3].replace(".png", "")
                        meta_slot = int(raw_ms)
                        data = load_project_json(pid)
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        pal = data.get("palettes", {}).get(pal_key) or data.get("palettes", {}).get("p1")
                        crop_flag = (qs.get("crop") or ["1"])[0] != "0"
                        cram_raw = (qs.get("cram_line") or [""])[0]
                        cram_line = int(cram_raw) if cram_raw.isdigit() and int(cram_raw) in (1, 2, 3) else None
                        rom_b = verify_official_rom()["bytes"]
                        png = render_rom_fx_meta_png(rom_b, meta_slot, pal, crop=crop_flag, cram_line=cram_line)
                        self._send_bytes(png, "image/png")
                        return

                    # GET /projects/{pid}/skills
                    if sub[2:] == ["skills"]:
                        data = load_project_json(pid)
                        sk = normalize_skills_commands(data.get("skills", {}))
                        self._send_json({
                            "ok": True,
                            "skills": sk,
                            "command_conflicts": detect_skill_command_conflicts(sk),
                            "lint_issues": lint_project_skills(data),
                        })
                        return

                    # GET /projects/{pid}/skills/lint
                    if sub[2:] == ["skills", "lint"]:
                        data = load_project_json(pid)
                        issues = lint_project_skills(data)
                        err_cnt = sum(1 for i in issues if i.get("severity") == "error")
                        warn_cnt = sum(1 for i in issues if i.get("severity") != "error")
                        self._send_json({
                            "ok": err_cnt == 0,
                            "project_id": pid,
                            "error_count": err_cnt,
                            "warning_count": warn_cnt,
                            "issues": issues,
                        })
                        return

                    # GET /projects/{pid}/fx
                    if sub[2:] == ["fx"]:
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        self._send_json(get_project_fx_report(pid, pal_key=pal_key))
                        return

                    # GET /projects/{pid}/fx/{fx_key} (?raw=1 or PNG preview)
                    if len(sub) == 4 and sub[2] == "fx":
                        fkey = sub[3]
                        data = load_project_json(pid)
                        arr, is_custom = load_fx_frame_npy(pid, fkey, data=data)
                        spec = FX_SPEC_BY_KEY[fkey]
                        fxc = normalize_fx_config(data.get("fx_config"))
                        if qs.get("raw") == ["1"]:
                            self._send_json({
                                "ok": True,
                                "key": fkey,
                                "name": spec["name"],
                                "w": spec["w"],
                                "h": spec["h"],
                                "style": fxc["slot_styles"].get(fkey, fxc["global_style"]),
                                "is_custom": is_custom,
                                "pixels_b64": base64.b64encode(arr.tobytes()).decode("ascii"),
                            })
                            return
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
                        bio = io.BytesIO()
                        indexed_to_rgba(arr, pal).save(bio, format="PNG")
                        self._send_bytes(bio.getvalue(), "image/png")
                        return

                    # GET /projects/{pid}/voices
                    if sub[2:] == ["voices"]:
                        self._send_json(get_project_voices_report(pid))
                        return

                    # GET /projects/{pid}/voices/{slot}/audio.wav?mode=dpcm|raw
                    if len(sub) == 5 and sub[2] == "voices" and sub[4] == "audio.wav":
                        slot = int(sub[3])
                        mode = (qs.get("mode") or ["dpcm"])[0]
                        wav = get_voice_slot_preview_wav(pid, slot, mode=mode)
                        self._send_bytes(wav, "audio/wav")
                        return

                    # GET /projects/{pid}/render-sheet
                    if sub[2:] == ["render-sheet"]:
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        cols = max(2, min(16, int((qs.get("cols") or ["8"])[0])))
                        png = render_contact_sheet_png(pid, pal_key=pal_key, cols=cols)
                        self._send_bytes(png, "image/png")
                        return

                    # GET /projects/{pid}/showcase.mp4 -> latest recorded 60fps MP4
                    if sub[2:] == ["showcase.mp4"]:
                        bdir = project_dir(pid) / "build"
                        cand = sorted(bdir.glob("*_showcase.mp4"), key=lambda p: p.stat().st_mtime, reverse=True) if bdir.exists() else []
                        mp4_path = cand[0] if cand else (bdir / f"{pid}_showcase.mp4")
                        if not mp4_path.is_file():
                            self._send_json({"ok": False, "error": "尚未录制展示视频，请先点击「录屏演示」"}, status=404)
                            return
                        self._send_bytes(
                            mp4_path.read_bytes(),
                            "video/mp4",
                            extra_headers={"Content-Disposition": f'attachment; filename="{mp4_path.name}"'},
                        )
                        return

                    # GET /projects/{pid}/auto-acceptance-sheet.png -> latest composite acceptance sheet
                    if sub[2:] == ["auto-acceptance-sheet.png"]:
                        sp = project_dir(pid) / "build" / "auto_acceptance_sheet.png"
                        if not sp.is_file():
                            self._send_json({"ok": False, "error": "尚未生成自动验收总览图，请先运行「一键全招式实机验收」"}, status=404)
                            return
                        self._send_bytes(sp.read_bytes(), "image/png")
                        return

                    # GET /projects/{pid}/export -> .yyhchar download (optional ?also_install=1 syncs char_mods/)
                    if sub[2:] == ["export"]:
                        import hashlib
                        rev_now = get_project_revision(pid)["revision"]
                        zbytes = export_yyhchar_bytes(pid)
                        sha256 = hashlib.sha256(zbytes).hexdigest()
                        inst_res = None
                        if (qs.get("also_install") or ["0"])[0] in ("1", "true", "yes"):
                            inst_res = install_project_as_char_mod(
                                pid,
                                activate_in_launcher=False,
                                prebuilt_bytes=zbytes,
                                revision=rev_now,
                            )
                        try:
                            update_project_review_state(pid, {
                                "delivery": {
                                    "exported": True,
                                    "sha256": sha256,
                                    "revision": rev_now,
                                    "installed": bool(inst_res.get("installed")) if isinstance(inst_res, dict) else False,
                                }
                            })
                        except Exception:
                            pass
                        self._send_bytes(
                            zbytes,
                            "application/octet-stream",
                            extra_headers={
                                "Content-Disposition": f'attachment; filename="{pid}.yyhchar"',
                                "X-YYH-SHA256": sha256,
                                "X-YYH-Revision": rev_now,
                            },
                        )
                        return

                self._send_json({"ok": False, "error": f"Unknown API GET endpoint: {path}"}, status=404)
                return

            # Static Web IDE files
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (WEB_DIR / rel).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
                self._send_bytes(b"Not Found", "text/plain", status=HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            if rel.endswith(".js"):
                ctype = "application/javascript; charset=utf-8"
            elif rel.endswith(".css"):
                ctype = "text/css; charset=utf-8"
            elif rel.endswith(".html"):
                ctype = "text/html; charset=utf-8"
            self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")
        except FileNotFoundError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=500)

    # =========================================================================
    # POST / PUT / PATCH / DELETE
    # =========================================================================
    def _import_single_frame(self, pid: str, item: dict[str, Any], cur: dict[str, Any]) -> dict[str, Any]:
        fname = str(item.get("name", "")).strip()
        if not fname:
            raise ValueError("帧名称 `name` 不能为空")
        png_bytes = _read_binary_payload(item, "png_b64")
        pal = cur["palettes"]["p1"]
        arr, diag = import_png_to_112_canvas(
            png_bytes,
            pal,
            mode=str(item.get("mode", "ground")),
            target_height=int(item.get("target_height", 68)),
            strip_greenscreen=bool(item.get("strip_greenscreen", False)),
            auto_fit=bool(item.get("auto_fit", True)),
            preset=str(item.get("preset", "standard")),
            fixed_scale=(float(item["fixed_scale"]) if item.get("fixed_scale") is not None else None),
            exclude_hud_slots=(bool(item["exclude_hud_slots"]) if item.get("exclude_hud_slots") is not None else None),
            sel_out=(bool(item["sel_out"]) if item.get("sel_out") is not None else None),
            despeckle=(bool(item["despeckle"]) if item.get("despeckle") is not None else None),
        )
        save_frame_npy(pid, fname, arr)
        cur.setdefault("frames_meta", {})[fname] = {
            "air": item.get("mode") == "air",
            "tiles": diag["tiles"],
            "pieces": diag["pieces"],
            "edge_clipped": diag["edge_clipped"],
        }
        for sl in item.get("bind_slots") or []:
            cur.setdefault("slot_to_frame", {})[str(int(sl))] = fname
        return {
            "name": fname,
            "pixels_b64": base64.b64encode(arr.tobytes()).decode("ascii"),
            "diag": diag,
        }

    def do_POST(self) -> None:
        try:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            parts = [p for p in path.split("/") if p]
            if not parts or parts[0] != "api":
                self._send_json({"ok": False, "error": "Not Found"}, status=404)
                return
            sub = parts[2:] if (len(parts) >= 2 and parts[1] == "v1") else parts[1:]
            body = self._read_json()

            # POST /task/resolve-target — deterministic fighter/move/conflict/ambiguity resolver (E01-E04, A1-A2)
            if sub == ["task", "resolve-target"]:
                pid_rt = str(body.get("project_id") or "").strip()
                proj_f_slot = body.get("project_fighter_slot")
                proj_nm = str(body.get("project_name") or "").strip()
                if pid_rt and proj_f_slot is None:
                    try:
                        pinfo_rt = load_project_json(pid_rt)
                        if pinfo_rt.get("project_kind") == "vanilla_mod" and pinfo_rt.get("vanilla_slot") is not None:
                            proj_f_slot = pinfo_rt.get("vanilla_slot")
                        proj_nm = proj_nm or pinfo_rt.get("profile", {}).get("name", pid_rt)
                    except Exception:
                        pass
                res = resolve_move_intent(
                    str(body.get("goal") or ""),
                    body.get("preserve") or "",
                    current_fighter_slot=body.get("current_fighter_slot"),
                    project_fighter_slot=proj_f_slot,
                    project_id=pid_rt,
                    project_name=proj_nm,
                    current_anim_id=body.get("current_anim_id"),
                    explicit_anim_locked=bool(body.get("explicit_anim_locked")),
                    explicit_aspect=str(body.get("explicit_aspect") or ""),
                )
                self._send_json({"ok": True, **res})
                return

            # POST /task/build — unified yyh-studio-task/1 co-creation prompt & task builder
            if sub == ["task", "build"]:
                req = dict(body)
                req.setdefault("studio", "character")
                if not req.get("studio_url") and req.get("route") not in ("stage", "hd_skin"):
                    req["studio_url"] = self._base_url()
                req.setdefault("capabilities", probe_runtime_backends())
                proj_in = dict(req.get("project") or {})
                route_in = str(req.get("route") or req.get("preset") or "").strip().lower()
                is_new_mode = str(req.get("project_mode") or "").strip().lower() == "new" or route_in in ("stage", "hd_skin")
                pid_in = "" if is_new_mode else str(proj_in.get("id") or req.get("project_id") or "").strip()
                if pid_in:
                    try:
                        pinfo = load_project_json(pid_in)
                        rev_st = get_project_revision(pid_in, pinfo)
                        proj_in["id"] = pid_in
                        proj_in.setdefault("name", pinfo.get("profile", {}).get("name", pid_in))
                        # A1: ALWAYS enforce authoritative on-disk project_kind & vanilla_slot!
                        proj_in["project_kind"] = pinfo.get("project_kind", "original")
                        if pinfo.get("vanilla_slot") is not None:
                            proj_in["vanilla_slot"] = pinfo.get("vanilla_slot")
                        proj_in["revision"] = rev_st.get("revision", "") or proj_in.get("revision") or ""
                        proj_in.setdefault("is_example", bool(pinfo.get("is_example") or pid_in == "azure_fang"))
                        has_repair_spec = isinstance(req.get("repair_spec"), dict) and bool(req.get("repair_spec"))
                        if has_repair_spec:
                            req["repair_spec"] = {
                                **req["repair_spec"],
                                "project_id": pid_in,
                                "current_revision": rev_st.get("revision", "") or req["repair_spec"].get("current_revision") or "",
                            }
                        # Round 5: Attach authoritative current move values so start-value mismatch & "从 18 改到 19（原版 16）" work everywhere!
                        if not has_repair_spec and not req.get("current_move_values"):
                            sel_in = req.get("selection") if isinstance(req.get("selection"), dict) else {}
                            probe_res = resolve_move_intent(
                                str(req.get("goal") or req.get("idea") or ""),
                                req.get("preserve") or "",
                                current_fighter_slot=sel_in.get("fighter_slot", pinfo.get("vanilla_slot")),
                                project_fighter_slot=pinfo.get("vanilla_slot") if pinfo.get("project_kind") == "vanilla_mod" else None,
                                project_id=pid_in,
                                current_anim_id=sel_in.get("anim_id"),
                            )
                            rm = probe_res.get("resolved_move") or probe_res.get("requested_move") or probe_res.get("current_move")
                            aid_for_vals = (
                                int(rm["anim_id"])
                                if isinstance(rm, dict) and rm.get("anim_id") is not None
                                else (int(sel_in["anim_id"]) if sel_in.get("anim_id") is not None and str(sel_in["anim_id"]).isdigit() else None)
                            )
                            if aid_for_vals is not None and str(aid_for_vals) in (pinfo.get("animations") or {}):
                                bsum = build_move_baseline_summary(pinfo, aid_for_vals)
                                req["current_move_values"] = bsum
                                proj_in["baseline_summary"] = bsum
                        if not has_repair_spec and not req.get("previous_round") and route_in in ("continue", "section", "vanilla_tuning"):
                            rv = get_project_review_state(pid_in)
                            hist = rv.get("feedback_history") or []
                            if hist or rv.get("approved_items"):
                                last_fb = hist[0] if hist else {}
                                last_rev = str(last_fb.get("revision") or rv.get("revision") or "").strip()
                                cur_rev_str = str(proj_in.get("revision") or "").strip()
                                if not cur_rev_str or not last_rev or last_rev == cur_rev_str:
                                    req["previous_round"] = {
                                        "anim_id": last_fb.get("anim_id"),
                                        "revision": last_rev,
                                        "target_aspect": last_fb.get("target_aspect") or "",
                                        "approved_items": rv.get("approved_items") or [],
                                        "rejected_moment": last_fb.get("rejected_moment") or last_fb.get("issue_summary") or last_fb.get("comment") or "",
                                        "allowed_scope": last_fb.get("allowed_scope") or "",
                                        "verification_hint": last_fb.get("verification_hint") or last_fb.get("proof_target") or "",
                                        "baseline_recovery": last_fb.get("baseline_recovery"),
                                        "previous_recovery": last_fb.get("previous_recovery"),
                                        "target_recovery": last_fb.get("target_recovery"),
                                        "relative_basis": last_fb.get("relative_basis"),
                                        "player_summary": last_fb.get("player_summary") or "",
                                    }
                    except Exception:
                        pass
                req["project"] = {} if is_new_mode else proj_in
                self._send_json(build_studio_task(req))
                return

            # POST /skill-forge/validate — dry-run validate + compile custom_script to 68000 machine code
            if sub == ["skill-forge", "validate"]:
                raw_script = body.get("script") if "script" in body else body
                preset_id = str(body.get("preset") or "").strip()
                if preset_id and preset_id in SKILL_FORGE_PRESETS and not body.get("script"):
                    raw_script = SKILL_FORGE_PRESETS[preset_id]["script"]
                norm_script = validate_and_normalize_skill_script(raw_script)
                from .m68k_parametric import assemble_parametric_m68k_engine, default_skills_config
                test_sk = default_skills_config()
                test_sk["rush_combo"]["behavior"] = "custom_script"
                test_sk["rush_combo"]["script"] = norm_script
                eng_bytes, _ = assemble_parametric_m68k_engine(test_sk, hybrid_mode=True)
                lint_issues = lint_skill_script(
                    str(body.get("skill_key") or "rush_combo"),
                    {
                        "behavior": "custom_script",
                        "script": norm_script,
                        "cmd_motion": str(body.get("cmd_motion") or ""),
                        "anim_id": int(body.get("anim_id", 160)),
                    },
                    animations=body.get("animations"),
                )
                self._send_json({
                    "ok": True,
                    "script": norm_script,
                    "rule_count": len(norm_script["rules"]),
                    "compiled_engine_bytes": len(eng_bytes),
                    "engine_budget_bytes": 12288,
                    "lint_issues": lint_issues,
                })
                return

            # POST /projects or /projects/create or /projects/from-vanilla
            if sub in (["projects"], ["projects", "create"], ["projects", "from-vanilla"]):
                is_vanilla_req = (
                    sub == ["projects", "from-vanilla"]
                    or body.get("project_kind") == "vanilla_mod"
                    or body.get("vanilla_slot") is not None
                )
                if is_vanilla_req:
                    if body.get("vanilla_slot") is None:
                        raise ValueError("原版角色改招模式必须指定 `vanilla_slot` (0..10)")
                    data = create_vanilla_mod_project(
                        body.get("id", ""),
                        vanilla_slot=int(body["vanilla_slot"]),
                        name=body.get("name") or None,
                        title=body.get("title") or None,
                        author=body.get("author", "Community"),
                        skill_mode=str(body.get("skill_mode") or body.get("vanilla_skill_mode") or "hybrid"),
                        base_rom_path=body.get("base_rom") or None,
                    )
                else:
                    data = create_new_project(
                        body.get("id", ""),
                        name=body.get("name", "新角色"),
                        kanji=body.get("kanji", "新角"),
                        title=body.get("title", "社区原创斗士"),
                        author=body.get("author", "Community"),
                        clone_from=body.get("clone_from") if "clone_from" in body else "azure_fang",
                    )
                self._send_json({
                    "ok": True,
                    "project_id": data["id"],
                    "project_kind": data.get("project_kind", "original"),
                    "vanilla_slot": data.get("vanilla_slot"),
                    "profile": data["profile"],
                })
                return

            # POST /projects/reset-demo
            if sub == ["projects", "reset-demo"]:
                data = create_original_demo_project(force=True)
                self._send_json({"ok": True, "project_id": data["id"]})
                return

            # POST /projects/import or /projects/import_yyhchar
            if sub in (["projects", "import"], ["projects", "import_yyhchar"]):
                zbytes = _read_binary_payload(body, "data_b64")
                data = import_yyhchar_bytes(zbytes, override_id=body.get("id") or None)
                self._send_json({"ok": True, "project_id": data["id"]})
                return

            if len(sub) >= 3 and sub[0] == "projects":
                pid = sub[1]
                tail = sub[2:]

                if tail == ["save"]:
                    base_rev = body.get("base_revision") or body.get("expected_revision")
                    base_data = body.get("base_data")
                    with project_write_lock(project_dir(pid)):
                        cur = load_project_json(pid)
                        for key in ("profile", "palettes", "slot_to_frame", "frames_meta", "animations", "hitboxes", "skills", "fx_config", "voices", "physics", "vanilla_skill_mode", "native_move_overrides"):
                            if key in body:
                                cur[key] = body[key]
                        if cur.get("project_kind") == "vanilla_mod":
                            sm = str(cur.get("vanilla_skill_mode") or "hybrid").strip().lower()
                            cur["vanilla_skill_mode"] = sm if sm in ("vanilla", "hybrid", "replace") else "hybrid"
                            if isinstance(cur.get("physics"), dict) and "dizzy_threshold" in cur["physics"]:
                                cur.setdefault("profile", {})["dizzy_threshold"] = int(cur["physics"]["dizzy_threshold"])
                        if "palettes" in cur:
                            for pk in ("p1", "p2", "p3", "p4"):
                                if pk in cur["palettes"]:
                                    cur["palettes"][pk] = snap_palette(cur["palettes"][pk])
                        if "skills" in cur:
                            cur["skills"] = normalize_skills_commands(cur["skills"])
                        if "fx_config" in cur:
                            cur["fx_config"] = normalize_fx_config(cur["fx_config"])
                        rev_meta = save_project_json(pid, cur, base_revision=base_rev, base_data=base_data)
                    self._send_json({
                        "ok": True,
                        "updated_at": rev_meta["updated_at"],
                        "revision": rev_meta["revision"],
                        "content_hash": rev_meta["content_hash"],
                        "merged": rev_meta["merged"],
                        "project": cur,
                    })
                    return

                if tail == ["snapshots"]:
                    snap = create_char_snapshot(
                        pid,
                        label=str(body.get("label") or "手动快照"),
                        note=str(body.get("note") or ""),
                        source=str(body.get("source") or "manual"),
                    )
                    self._send_json({"ok": True, "snapshot": snap, "snapshots": list_char_snapshots(pid)})
                    return

                if len(tail) == 3 and tail[0] == "snapshots" and tail[2] == "restore":
                    res = restore_char_snapshot(pid, tail[1])
                    res["snapshots"] = list_char_snapshots(pid)
                    self._send_json(res)
                    return

                if tail == ["review", "feedback"]:
                    cur_rev = get_project_revision(pid)["revision"]
                    cur_state = get_project_review_state(pid)
                    hist = list(cur_state.get("feedback_history") or [])
                    raw_scope = body.get("allowed_scope")
                    if isinstance(raw_scope, str):
                        norm_scope: list[str] = [raw_scope.strip()] if raw_scope.strip() else []
                    elif isinstance(raw_scope, (list, tuple)):
                        norm_scope = [str(x).strip() for x in raw_scope if str(x).strip()]
                    else:
                        norm_scope = []
                    raw_preserve = body.get("preserve")
                    if isinstance(raw_preserve, str):
                        norm_preserve: list[str] = [raw_preserve.strip()] if raw_preserve.strip() else []
                    elif isinstance(raw_preserve, (list, tuple)):
                        norm_preserve = [str(x).strip() for x in raw_preserve if str(x).strip()]
                    else:
                        norm_preserve = []
                    msg_text = str(
                        body.get("rejected_moment")
                        or body.get("issue_summary")
                        or body.get("comment")
                        or body.get("feedback")
                        or ""
                    ).strip()
                    ver_hint = str(body.get("verification_hint") or body.get("proof_target") or "").strip()
                    entry = {
                        "id": f"fb_{len(hist) + 1}",
                        "timestamp": cur_state.get("updated_at") or "",
                        "revision": cur_rev,
                        "verdict": str(body.get("verdict") or "needs_changes"),
                        "category": str(body.get("category") or "general"),
                        "anim_id": body.get("anim_id"),
                        "frame_idx": body.get("frame_idx"),
                        "target_aspect": str(body.get("target_aspect") or "").strip().lower(),
                        "protected_aspects": list(body.get("protected_aspects") or []),
                        "approved_items": list(body.get("approved_items") or []),
                        "comment": msg_text,
                        "rejected_moment": msg_text,
                        "issue_summary": msg_text,
                        "allowed_scope": norm_scope,
                        "preserve": norm_preserve,
                        "proof_target": ver_hint,
                        "verification_hint": ver_hint,
                        "baseline_recovery": body.get("baseline_recovery"),
                        "previous_recovery": body.get("previous_recovery"),
                        "target_recovery": body.get("target_recovery"),
                        "relative_basis": str(body.get("relative_basis") or ""),
                        "player_summary": str(body.get("player_summary") or ""),
                    }
                    import time as _t
                    entry["timestamp"] = _t.strftime("%Y-%m-%d %H:%M:%S")
                    hist.insert(0, entry)
                    new_status = "approved" if entry["verdict"] == "approved" else "needs_changes"
                    next_approved = (
                        list(body["approved_items"])
                        if ("approved_items" in body and isinstance(body["approved_items"], list))
                        else (cur_state.get("approved_items") or [])
                    )
                    updated = update_project_review_state(
                        pid,
                        {
                            "status": new_status,
                            "approved_items": next_approved,
                            "feedback_history": hist[:30],
                            "active_round": entry,
                        },
                    )
                    self._send_json({"ok": True, "review": updated, "entry": entry})
                    return

                if tail == ["review", "intent"]:
                    # Round 5 (P0): Server-authoritative round intent binding + frozen round-start baseline snapshot!
                    import time as _t
                    import uuid as _uuid
                    if body.get("clear") is True:
                        updated = update_project_review_state(pid, {"active_intent": None})
                        self._send_json({"ok": True, "intent": None, "review": updated})
                        return

                    cur_proj = load_project_json(pid)
                    rev_info = get_project_revision(pid, cur_proj)
                    cur_rev = rev_info["revision"]
                    cur_hash = rev_info["content_hash"]

                    raw_in = (
                        body.get("active_intent")
                        if isinstance(body.get("active_intent"), dict)
                        else (body.get("intent") if isinstance(body.get("intent"), dict) else dict(body))
                    )
                    # Reject cross-project intent contamination immediately!
                    req_pid = str(raw_in.get("project_id") or "").strip()
                    if req_pid and req_pid != pid:
                        self._send_json({
                            "ok": False,
                            "code": "intent_project_mismatch",
                            "error": f"目标绑定归属于工程 {req_pid}，与当前工程 {pid} 不符，已拒绝绑定。",
                        }, status=409)
                        return

                    # P0-1 (R6-03c): Explicitly unbind structured auto-acceptance when user manually rewrote full prompt text!
                    if bool(body.get("unbound_manual_prompt") or raw_in.get("unbound_manual_prompt")):
                        manual_obj = {
                            "intent_id": f"manual_{_t.strftime('%Y%m%d_%H%M%S')}_{_uuid.uuid4().hex[:6]}",
                            "project_id": pid,
                            "unbound_manual_prompt": True,
                            "confirmed_by_player": False,
                            "note": str(raw_in.get("note") or "手工自由文本，未绑定自动验收目标"),
                            "manual_prompt_excerpt": str(raw_in.get("manual_prompt_excerpt") or "")[:240],
                            "confirmed_at_revision": cur_rev,
                            "updated_at": _t.strftime("%Y-%m-%d %H:%M:%S"),
                        }
                        updated = update_project_review_state(pid, {"active_intent": manual_obj})
                        self._send_json({"ok": True, "intent": manual_obj, "review": updated})
                        return

                    goal_s = str(raw_in.get("goal_text") or raw_in.get("goal") or "").strip()
                    preserve_s = str(raw_in.get("preserve_text") or raw_in.get("preserve") or "").strip()
                    t_aid_raw = raw_in.get("target_anim_id")
                    target_aid = int(t_aid_raw) if (t_aid_raw is not None and str(t_aid_raw).lstrip("-").isdigit()) else None

                    # Server independently re-parses goal & preserve (never trusts missing/stripped client actions!)
                    srv_spec = parse_modification_spec(goal_s, preserve_s) if (goal_s or preserve_s) else {}
                    existing_rv = get_project_review_state(pid)
                    prev_intent = existing_rv.get("active_intent") if isinstance(existing_rv, dict) else None
                    force_new = bool(body.get("force_new_round") or raw_in.get("force_new_round"))
                    preserve_frozen = bool(body.get("preserve_frozen_baseline") or raw_in.get("preserve_frozen_baseline"))

                    same_round_match = bool(
                        isinstance(prev_intent, dict)
                        and prev_intent.get("project_id") == pid
                        and prev_intent.get("baseline_snapshot_id")
                        and str(prev_intent.get("goal_text") or "").strip() == goal_s
                        and str(prev_intent.get("preserve_text") or "").strip() == preserve_s
                        and prev_intent.get("target_anim_id") == target_aid
                        and prev_intent.get("damage_target_mode", "config_damage")
                        == (raw_in.get("damage_target_mode") or srv_spec.get("damage_target_mode") or "config_damage")
                    )
                    keep_existing_baseline = (
                        not force_new
                        and isinstance(prev_intent, dict)
                        and bool(prev_intent.get("baseline_snapshot_id"))
                        and prev_intent.get("project_id") == pid
                        and (preserve_frozen or (same_round_match and prev_intent.get("baseline_revision") != cur_rev))
                    )

                    if keep_existing_baseline and isinstance(prev_intent, dict):
                        intent_id = str(prev_intent.get("intent_id") or f"intent_{_t.strftime('%Y%m%d_%H%M%S')}_{_uuid.uuid4().hex[:6]}")
                        baseline_snap_id = str(prev_intent["baseline_snapshot_id"])
                        baseline_rev = str(prev_intent.get("baseline_revision") or prev_intent.get("base_revision") or cur_rev)
                        baseline_hash = str(prev_intent.get("baseline_content_hash") or "")
                        baseline_frozen_at = str(prev_intent.get("baseline_frozen_at") or _t.strftime("%Y-%m-%d %H:%M:%S"))
                        baseline_summary = prev_intent.get("baseline_summary") or (
                            build_move_baseline_summary(cur_proj, target_aid) if target_aid is not None else {}
                        )
                    else:
                        snap = create_round_baseline_snapshot(
                            pid,
                            label=f"本轮起点 ({cur_rev})",
                            note=goal_s[:140],
                        )
                        intent_id = f"intent_{_t.strftime('%Y%m%d_%H%M%S')}_{_uuid.uuid4().hex[:6]}"
                        baseline_snap_id = str(snap["snapshot_id"])
                        baseline_rev = cur_rev
                        baseline_hash = str(snap.get("content_hash") or cur_hash)
                        baseline_frozen_at = str(snap.get("created_at") or _t.strftime("%Y-%m-%d %H:%M:%S"))
                        baseline_summary = (
                            build_move_baseline_summary(cur_proj, target_aid) if target_aid is not None else {}
                        )

                    auth_raw = raw_in.get("authorized_anim_ids")
                    if isinstance(auth_raw, list) and auth_raw:
                        auth_ids = sorted({int(x) for x in auth_raw if x is not None and str(x).lstrip("-").isdigit()})
                    elif target_aid is not None:
                        auth_ids = [target_aid]
                    else:
                        auth_ids = []

                    # Merge server-parsed spec with explicit client overrides (like damage_target_mode / start_value_mismatch_confirmed)
                    srv_actions = srv_spec.get("actions") or []
                    cli_actions = raw_in.get("actions") if isinstance(raw_in.get("actions"), list) else []
                    final_actions = srv_actions if srv_actions else cli_actions

                    intent_obj: dict[str, Any] = {
                        "intent_id": intent_id,
                        "project_id": pid,
                        "goal_text": goal_s,
                        "preserve_text": preserve_s,
                        "target_anim_id": target_aid,
                        "authorized_anim_ids": auth_ids,
                        "target_aspects": list(srv_spec.get("target_aspects") or raw_in.get("target_aspects") or []),
                        "protected_aspects": list(srv_spec.get("protected_aspects") or raw_in.get("protected_aspects") or []),
                        "protected_fields": list(srv_spec.get("protected_fields") or raw_in.get("protected_fields") or []),
                        "strict_field_whitelist": bool(srv_spec.get("strict_field_whitelist") or raw_in.get("strict_field_whitelist")),
                        "unverifiable_runtime_notes": list(srv_spec.get("unverifiable_runtime_notes") or raw_in.get("unverifiable_runtime_notes") or []),
                        "needs_numeric_clarification": bool(srv_spec.get("needs_numeric_clarification")),
                        "actions": final_actions,
                        "constraints": {
                            **(raw_in.get("constraints") if isinstance(raw_in.get("constraints"), dict) else {}),
                            **(srv_spec.get("constraints") if isinstance(srv_spec.get("constraints"), dict) else {}),
                        },
                        "damage_target_mode": str(raw_in.get("damage_target_mode") or srv_spec.get("damage_target_mode") or "config_damage"),
                        "start_value_mismatch_confirmed": bool(raw_in.get("start_value_mismatch_confirmed")),
                        "allow_linked_anims": bool(raw_in.get("allow_linked_anims")),
                        "confirmed_by_player": bool(raw_in.get("confirmed_by_player", True)),
                        "confirmed_at_revision": cur_rev,
                        "base_revision": baseline_rev,
                        "baseline_revision": baseline_rev,
                        "baseline_snapshot_id": baseline_snap_id,
                        "baseline_content_hash": baseline_hash,
                        "baseline_frozen_at": baseline_frozen_at,
                        "baseline_summary": baseline_summary,
                    }
                    updated = update_project_review_state(pid, {"active_intent": intent_obj})
                    self._send_json({"ok": True, "intent": intent_obj, "review": updated})
                    return

                if tail == ["agent-result"]:
                    # Optional structured handback from local Agent (verified against actual project revision!)
                    cur_rev = get_project_revision(pid)["revision"]
                    cur_state = get_project_review_state(pid)
                    handback = {
                        "task_id": str(body.get("task_id") or ""),
                        "base_revision": str(body.get("base_revision") or ""),
                        "result_revision": str(body.get("result_revision") or cur_rev),
                        "actual_current_revision": cur_rev,
                        "revision_matches_disk": str(body.get("result_revision") or cur_rev) == cur_rev,
                        "changes": list(body.get("changes") or []),
                        "untouched": list(body.get("untouched") or []),
                        "evidence": list(body.get("evidence") or []),
                        "unverified": list(body.get("unverified") or []),
                        "next_step": str(body.get("next_step") or ""),
                        "summary": str(body.get("summary") or ""),
                    }
                    # Note: Agent handback NEVER auto-approves review or marks unverified claims as passed!
                    updated = update_project_review_state(pid, {"last_agent_handback": handback})
                    self._send_json({"ok": True, "handback": handback, "review": updated})
                    return

                if tail == ["kanji"]:
                    text = str(body.get("text", "新角"))[:4]
                    karr = render_kanji_nameplate_32x16(text)
                    with project_write_lock(project_dir(pid)):
                        from .project_io import _save_npy_atomic
                        _save_npy_atomic(project_dir(pid) / "kanji.npy", karr)
                        cur = load_project_json(pid)
                        cur["profile"]["kanji"] = text
                        rev_meta = save_project_json(pid, cur)
                    self._send_json({"ok": True, "kanji_b64": frame_to_png_b64(karr, cur["palettes"]["p1"]), "revision": rev_meta["revision"]})
                    return

                if tail == ["portrait"]:
                    raw = _read_binary_payload(body, "png_b64")
                    with project_write_lock(project_dir(pid)):
                        cur = load_project_json(pid)
                        pal = cur["palettes"]["p1"]
                        idx, _ = encode_portrait_png_to_32x32(
                            raw,
                            pal,
                            exclude_hud_slots=bool(body.get("exclude_hud_slots", True)),
                            add_treasure_border=bool(body.get("add_treasure_border", False)),
                        )
                        from .project_io import _save_npy_atomic
                        _save_npy_atomic(project_dir(pid) / "portrait.npy", idx)
                        rev_info = get_project_revision(pid, cur)
                    self._send_json({"ok": True, "portrait_b64": frame_to_png_b64(idx, pal), "revision": rev_info["revision"]})
                    return

                if tail == ["auto_palettes"]:
                    with project_write_lock(project_dir(pid)):
                        cur = load_project_json(pid)
                        p1 = snap_palette(body.get("p1", cur["palettes"]["p1"]))
                        cur["palettes"] = generate_alt_palettes(p1)
                        rev_meta = save_project_json(pid, cur)
                    self._send_json({"ok": True, "palettes": cur["palettes"], "revision": rev_meta["revision"]})
                    return

                if tail == ["frame_pixels"]:
                    fname = str(body["name"])
                    raw = base64.b64decode(body["pixels_b64"])
                    arr = np.frombuffer(raw, dtype=np.uint8).reshape((CANVAS_H, CANVAS_W)).copy()
                    with project_write_lock(project_dir(pid)):
                        save_frame_npy(pid, fname, arr)
                        diag = analyze_frame_vdp(arr)
                        cur = load_project_json(pid)
                        cur.setdefault("frames_meta", {}).setdefault(fname, {})
                        cur["frames_meta"][fname].update({
                            "tiles": diag["tiles"],
                            "pieces": diag["pieces"],
                            "edge_clipped": diag["edge_clipped"],
                        })
                        rev_meta = save_project_json(pid, cur)
                    self._send_json({"ok": True, "diag": diag, "revision": rev_meta["revision"]})
                    return

                if tail in (["frame_import"], ["frames", "import"]):
                    cur = load_project_json(pid)
                    res = self._import_single_frame(pid, body, cur)
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, **res})
                    return

                if tail == ["frames", "batch-import"]:
                    items = body.get("frames") or []
                    if not isinstance(items, list) or not items:
                        raise ValueError("`frames` 必须为非空数组")
                    cur = load_project_json(pid)
                    results = []
                    for it in items:
                        r = self._import_single_frame(pid, it, cur)
                        results.append({"name": r["name"], "diag": r["diag"]})
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "imported_count": len(results), "frames": results})
                    return

                if tail == ["frames", "import-sheet"]:
                    raw = _read_binary_payload(body, "png_b64")
                    cols = int(body["cols"])
                    rows = int(body["rows"])
                    names = list(body["names"])
                    imported = slice_sprite_sheet_and_import(
                        pid,
                        raw,
                        cols,
                        rows,
                        names,
                        mode=str(body.get("mode", "ground")),
                        modes=(list(body["modes"]) if body.get("modes") is not None else None),
                        target_height=int(body.get("target_height", 68)),
                        strip_greenscreen=bool(body.get("strip_greenscreen", False)),
                        auto_fit=bool(body.get("auto_fit", True)),
                        preset=str(body.get("preset", "standard")),
                        edge_inset=(int(body["edge_inset"]) if body.get("edge_inset") is not None else None),
                        lock_scale=(bool(body["lock_scale"]) if body.get("lock_scale") is not None else None),
                        ref_cell_index=int(body.get("ref_cell_index", 0)),
                        fixed_scale=(float(body["fixed_scale"]) if body.get("fixed_scale") is not None else None),
                        exclude_hud_slots=(bool(body["exclude_hud_slots"]) if body.get("exclude_hud_slots") is not None else None),
                    )
                    self._send_json({"ok": True, "imported_count": len(imported), "frames": imported})
                    return

                # POST /projects/{pid}/frames/{name}/transform
                if len(tail) == 3 and tail[0] in ("frame", "frames") and tail[2] == "transform":
                    fname = tail[1]
                    raw_align = str(body.get("align_mode") or body.get("align") or "none")
                    if raw_align == "keep_anchor":
                        raw_align = "none"
                    res = transform_project_frame(
                        pid,
                        fname,
                        scale=float(body.get("scale", 1.0)),
                        dx=int(body.get("dx", 0)),
                        dy=int(body.get("dy", 0)),
                        align_mode=raw_align,
                        flip_x=bool(body.get("flip_x", False)),
                        anchor=str(body.get("anchor", "foot")),
                        target_height=(int(body["target_height"]) if body.get("target_height") else None),
                        max_tiles=(int(body["max_tiles"]) if body.get("max_tiles") else None),
                    )
                    dm = (res.get("diag") or {}).get("metrics") or {}
                    if "w" in dm and "h" in dm:
                        res["size"] = [dm["w"], dm["h"]]
                    self._send_json(res)
                    return

                # POST /projects/{pid}/frames/normalize-batch
                if tail in (["frames", "normalize-batch"], ["frames", "normalize_batch"]):
                    th_raw = body.get("target_stand_height") or body.get("target_idle_height")
                    res = normalize_project_frames(
                        pid,
                        target_stand_height=(int(th_raw) if th_raw else None),
                        fix_scale_outliers=bool(body.get("fix_scale_outliers", True)),
                        max_tiles_per_frame=int(body.get("max_tiles_per_frame", 56)),
                        also_autofit_hitboxes=bool(body.get("also_autofit_hitboxes", False)),
                    )
                    self._send_json(res)
                    return

                # POST /projects/{pid}/frames/scale-all
                if tail in (["frames", "scale-all"], ["frames", "scale_all"]):
                    sf_raw = body.get("scale_factor") if body.get("scale_factor") is not None else body.get("scale")
                    th_raw = body.get("target_stand_height") or body.get("target_idle_height")
                    res = scale_all_project_frames(
                        pid,
                        scale_factor=(float(sf_raw) if sf_raw is not None else None),
                        target_stand_height=(int(th_raw) if th_raw else None),
                        max_tiles_per_frame=int(body.get("max_tiles_per_frame", 56)),
                        also_autofit_hitboxes=bool(body.get("also_autofit_hitboxes", True)),
                    )
                    self._send_json(res)
                    return

                # POST /projects/{pid}/hitboxes/auto-fit
                if tail in (["hitboxes", "auto-fit"], ["hitboxes", "auto_fit"]):
                    hb_ids = [int(x) for x in body["hb_ids"]] if isinstance(body.get("hb_ids"), list) else None
                    layers = list(body["layers"]) if isinstance(body.get("layers"), list) else None
                    if layers is None and any(k in body for k in ("fit_pushbox", "fit_hurtboxes", "fit_attack_boxes", "fit_guard_boxes")):
                        layers = []
                        if body.get("fit_pushbox", True): layers.append("push")
                        if body.get("fit_hurtboxes", True): layers.append("hurt")
                        if body.get("fit_attack_boxes", True): layers.append("attack")
                        if body.get("fit_guard_boxes", True): layers.append("guard")
                    res = autofit_project_hitboxes(pid, hb_ids=hb_ids, layers=layers)
                    self._send_json(res)
                    return

                # POST /projects/{pid}/hitboxes/{hb_id}/isolate (B01: Copy-on-Write shared hitbox slot isolation!)
                if len(tail) == 3 and tail[0] == "hitboxes" and tail[2] == "isolate":
                    hb_id = int(tail[1])
                    anim_id_raw = body.get("anim_id")
                    if anim_id_raw is None:
                        raise ValueError("请提供要独立拆分判定槽的目标 `anim_id`")
                    kf_idxs = body.get("keyframe_indices")
                    max_sl = int(body["max_slots"]) if body.get("max_slots") is not None else None
                    cur = load_project_json(pid)
                    base_rev = body.get("base_revision") or body.get("expected_revision")
                    if base_rev:
                        cur_rev = get_project_revision(pid, cur)["revision"]
                        if cur_rev != base_rev:
                            self._send_json({
                                "ok": False,
                                "code": "revision_conflict",
                                "error": f"工程版本已变（期望 {base_rev}，当前 {cur_rev}），已取消拆分",
                                "current_revision": cur_rev,
                            }, status=409)
                            return
                    iso = isolate_hitbox_for_animation(
                        cur,
                        int(anim_id_raw),
                        hb_id,
                        keyframe_indices=([int(x) for x in kf_idxs] if isinstance(kf_idxs, list) else None),
                        max_slots=max_sl,
                    )
                    if not iso.get("ok"):
                        cur_rev = get_project_revision(pid, cur)["revision"]
                        self._send_json({**iso, "code": "shared_hitbox_cannot_isolate", "revision": cur_rev}, status=409)
                        return
                    rev_meta = save_project_json(pid, cur) if iso.get("isolated") else get_project_revision(pid, cur)
                    new_id = int(iso["new_hb_id"])
                    self._send_json({
                        **iso,
                        "new_slot": new_id,
                        "hitbox": cur["hitboxes"][new_id],
                        "revision": rev_meta["revision"],
                    })
                    return

                # POST /projects/{pid}/hitboxes/{hb_id}/auto-fit
                if len(tail) == 3 and tail[0] == "hitboxes" and tail[2] in ("auto-fit", "auto_fit"):
                    hb_id = int(tail[1])
                    layers = list(body["layers"]) if isinstance(body.get("layers"), list) else None
                    if layers is None and any(k in body for k in ("fit_pushbox", "fit_hurtboxes", "fit_attack_boxes", "fit_guard_boxes")):
                        layers = []
                        if body.get("fit_pushbox", True): layers.append("push")
                        if body.get("fit_hurtboxes", True): layers.append("hurt")
                        if body.get("fit_attack_boxes", True): layers.append("attack")
                        if body.get("fit_guard_boxes", True): layers.append("guard")
                    res = autofit_project_hitboxes(pid, hb_ids=[hb_id], layers=layers)
                    self._send_json(res)
                    return

                if tail == ["voices", "synth-defaults"]:
                    only_empty = bool(body.get("only_empty", False))
                    rep = synthesize_default_voices(pid, only_empty=only_empty)
                    self._send_json(rep)
                    return

                # POST /projects/{pid}/skills/{skill_key}/script — install Skill-Forge preset or custom 68000 script
                if len(tail) == 3 and tail[0] == "skills" and tail[2] == "script":
                    skey = tail[1]
                    if skey not in SKILL_ORDER:
                        raise ValueError(f"未知技能槽位: {skey} (有效槽位: {list(SKILL_ORDER)})")
                    cur = load_project_json(pid)
                    skills = normalize_skills_commands(cur.get("skills", {}))
                    preset_id = str(body.get("preset") or "").strip()
                    p_meta = SKILL_FORGE_PRESETS.get(preset_id) if preset_id else None
                    if preset_id and p_meta is None:
                        raise ValueError(f"未知 Skill-Forge 预设: {preset_id!r} (支持: {sorted(SKILL_FORGE_PRESETS)})")

                    raw_script = body.get("script") if body.get("script") is not None else (p_meta["script"] if p_meta else None)
                    norm_script = validate_and_normalize_skill_script(raw_script)

                    sk = skills[skey]
                    sk["enabled"] = bool(body.get("enabled", True))
                    sk["behavior"] = "custom_script"
                    sk["script"] = norm_script
                    if body.get("name"):
                        sk["name"] = str(body["name"]).strip()
                    elif p_meta and not body.get("keep_name"):
                        sk["name"] = p_meta["name"]
                    if body.get("cmd_motion"):
                        sk["cmd_motion"] = str(body["cmd_motion"]).strip()
                    elif p_meta and body.get("apply_preset_defaults", True):
                        sk["cmd_motion"] = p_meta["recommended_motion"]
                    if body.get("cmd_button"):
                        sk["cmd_button"] = str(body["cmd_button"]).strip()
                    elif p_meta and body.get("apply_preset_defaults", True):
                        sk["cmd_button"] = p_meta["recommended_button"]
                    if body.get("sp_cost") is not None:
                        sk["sp_cost"] = int(body["sp_cost"])
                    elif p_meta and body.get("apply_preset_defaults", True):
                        sk["sp_cost"] = int(p_meta["recommended_sp"])
                    if body.get("anim_id") is not None:
                        sk["anim_id"] = int(body["anim_id"])
                    elif p_meta and body.get("apply_preset_defaults", True):
                        sk["anim_id"] = int(p_meta["recommended_anim_id"])
                    if body.get("fx_sprite"):
                        sk["fx_sprite"] = str(body["fx_sprite"]).strip()
                    elif p_meta and body.get("apply_preset_defaults", True):
                        sk["fx_sprite"] = p_meta["recommended_fx_sprite"]
                    for opt_k in ("damage", "hit_effect", "box_scale", "require_low_hp", "voice_slot"):
                        if opt_k in body and body[opt_k] is not None:
                            sk[opt_k] = body[opt_k]

                    # Auto-ensure native $A300 guard_boxes on opening keyframe for counter_strike scripts (prevents Trap 6!)
                    has_counter_rule = any(
                        (r.get("when") or {}).get("type") == "on_got_hit"
                        for r in (norm_script.get("rules") or [])
                    )
                    auto_guard_added = False
                    if has_counter_rule and body.get("auto_guard_box", True) and cur.get("project_kind") != "vanilla_mod":
                        bound_aid = str(sk.get("anim_id", 165))
                        kfs = (cur.get("animations") or {}).get(bound_aid) or []
                        hbs_list = cur.get("hitboxes") or []
                        if kfs and isinstance(hbs_list, list):
                            for kf_item in kfs[:2]:
                                hbi = int(kf_item.get("hb_slot", -1))
                                if 0 <= hbi < len(hbs_list) and not (hbs_list[hbi].get("guard_boxes") or []):
                                    hbs_list[hbi]["guard_boxes"] = [{"cx": 10, "cy": -34, "hw": 22, "hh": 34}]
                                    auto_guard_added = True

                    # Auto-promote vanilla_mod from "vanilla" -> "hybrid" if requested so custom_script compiles!
                    if cur.get("project_kind") == "vanilla_mod" and cur.get("vanilla_skill_mode") == "vanilla" and body.get("auto_hybrid", True):
                        cur["vanilla_skill_mode"] = "hybrid"

                    norm_all = normalize_skills_commands(skills)
                    cur["skills"] = norm_all
                    save_project_json(pid, cur)
                    self._send_json({
                        "ok": True,
                        "skill_key": skey,
                        "skill": norm_all[skey],
                        "vanilla_skill_mode": cur.get("vanilla_skill_mode"),
                        "command_conflicts": detect_skill_command_conflicts(norm_all),
                        "lint_issues": lint_project_skills(cur),
                    })
                    return

                # POST /projects/{pid}/fx/{fx_key}/import
                if len(tail) == 3 and tail[0] == "fx" and tail[2] == "import":
                    fkey = tail[1]
                    if fkey not in FX_SPEC_BY_KEY:
                        raise ValueError(f"未知特效槽位: {fkey}")
                    raw = _read_binary_payload(body, "png_b64")
                    cur = load_project_json(pid)
                    pal = cur["palettes"]["p1"]
                    arr = import_png_to_fx_canvas(
                        raw,
                        fkey,
                        pal,
                        strip_greenscreen=bool(body.get("strip_greenscreen", False)),
                    )
                    save_fx_frame_npy(pid, fkey, arr)
                    self._send_json(get_project_fx_report(pid))
                    return

                if tail == ["voices", "batch-import"]:
                    items = body.get("voices") or []
                    if not isinstance(items, list) or not items:
                        raise ValueError("`voices` 必须为非空数组")
                    rep: dict[str, Any] = {}
                    for it in items:
                        sl = int(it["slot"])
                        raw = _read_binary_payload(it, "wav_b64")
                        rep = save_voice_slot_wav(pid, sl, raw, patch_cfg=it)
                    self._send_json(rep)
                    return

                if len(tail) == 2 and tail[0] == "voices":
                    sl = int(tail[1])
                    raw = _read_binary_payload(body, "wav_b64")
                    rep = save_voice_slot_wav(pid, sl, raw, patch_cfg=body)
                    self._send_json(rep)
                    return

                if tail in (["verify-mod"], ["verify_mod"], ["build"]):
                    _, rep = build_runtime_mod_patch_from_project(
                        pid,
                        out_patch_path=None,
                        base_rom_path=body.get("base_rom") or None,
                    )
                    self._send_json(rep)
                    return

                if tail in (["install-mod"], ["install_mod"]):
                    activate = bool(body.get("activate", False))
                    with project_write_lock(project_dir(pid)):
                        rev = get_project_revision(pid)["revision"]
                        zbytes = export_yyhchar_bytes(pid)
                    res = install_project_as_char_mod(
                        pid,
                        activate_in_launcher=activate,
                        prebuilt_bytes=zbytes,
                        revision=rev,
                    )
                    self._send_json(res)
                    return

                if tail in (["export-and-install"], ["export_and_install"]):
                    import hashlib
                    with project_write_lock(project_dir(pid)):
                        rev = get_project_revision(pid)["revision"]
                        zbytes = export_yyhchar_bytes(pid)
                    sha256 = hashlib.sha256(zbytes).hexdigest()
                    bdir = project_dir(pid) / "build"
                    bdir.mkdir(parents=True, exist_ok=True)
                    export_path = bdir / f"{pid}.yyhchar"
                    atomic_write_bytes(export_path, zbytes)
                    activate = bool(body.get("activate", False))
                    inst = install_project_as_char_mod(
                        pid,
                        activate_in_launcher=activate,
                        prebuilt_bytes=zbytes,
                        revision=rev,
                    )
                    try:
                        update_project_review_state(pid, {"delivery": {"exported": True, "export_path": str(export_path), "sha256": sha256}})
                    except Exception:
                        pass
                    self._send_json({
                        "ok": bool(inst.get("installed", False)) and (bool(inst.get("activated")) if activate else True),
                        "project_id": pid,
                        "revision": rev,
                        "sha256": sha256,
                        "export_path": str(export_path),
                        "export_bytes": len(zbytes),
                        "installed": inst,
                    })
                    return

                if tail in (["auto-acceptance"], ["auto_acceptance"]):
                    acc_intent = body.get("acceptance_intent") if isinstance(body.get("acceptance_intent"), dict) else None
                    res = run_auto_acceptance(
                        pid,
                        opponent_slot=body.get("opponent_slot"),
                        opponent_mod_id=body.get("opponent_mod_id") or None,
                        base_rom=body.get("base_rom") or None,
                        timeout_sec=max(45, min(300, int(body.get("timeout_sec", 160)))),
                        run_emulator=bool(body.get("run_emulator", True)),
                        scope=body.get("scope") or None,
                        focus_anim_id=(int(body["focus_anim_id"]) if body.get("focus_anim_id") is not None else None),
                        backend_preference=str(body.get("backend") or "auto"),
                        acceptance_intent=acc_intent,
                    )
                    self._send_json(res)
                    return

                if tail in (["calibrated-compare"], ["calibrated_compare"]):
                    aid = int(body.get("anim_id", 130))
                    res = run_calibrated_move_compare(
                        pid,
                        aid,
                        backend_preference=str(body.get("backend") or "auto"),
                        opponent_slot=body.get("opponent_slot"),
                        base_rom=body.get("base_rom") or None,
                        preserve_damage=bool(body.get("preserve_damage", True)),
                        capture_burst_frames=max(0, min(64, int(body.get("capture_burst_frames", 0)))),
                        timeout_sec=max(30, min(240, int(body.get("timeout_sec", 90)))),
                    )
                    self._send_json(res)
                    return

                if tail == ["playtest"]:
                    mode = str(body.get("mode", "training"))
                    cur = load_project_json(pid)
                    res = launch_playtest(
                        pid,
                        mode=mode,
                        char_title=cur["profile"].get("name", pid),
                        base_rom_path=body.get("base_rom") or None,
                        opponent_mod_id=body.get("opponent_mod_id") or None,
                    )
                    try:
                        update_project_review_state(pid, {"playtested": True})
                    except Exception:
                        pass
                    self._send_json(res)
                    return

                if tail in (["smoke_test"], ["smoke-test"]):
                    frames = max(30, min(300, int(body.get("frames", 95))))
                    res = run_headless_smoke_test(pid, frames=frames, base_rom_path=body.get("base_rom") or None)
                    self._send_json(res)
                    return

                if tail in (["bizhawk-test"], ["bizhawk_test"]):
                    self._send_json(
                        {
                            "ok": False,
                            "code": "bizhawk_retired",
                            "error": "BizHawk 后端已彻底停用，请改用纯内存无窗口原生核接口 POST /api/v1/projects/{pid}/native-test 或 /auto-acceptance。",
                        },
                        status=410,
                    )
                    return

                if tail in (["native-test"], ["native_test"]):
                    from .native_runner import run_native_scenarios
                    res = run_native_scenarios(
                        pid,
                        scenarios=body.get("scenarios"),
                        opponent_slot=body.get("opponent_slot"),
                        opponent_mod_id=body.get("opponent_mod_id") or None,
                        screenshot_dir=body.get("screenshot_dir") or None,
                        stage_id=int(body.get("stage_id", 6)),
                        base_rom=body.get("base_rom") or None,
                        timeout_sec=max(30, min(300, int(body.get("timeout_sec", 120)))),
                    )
                    self._send_json(res)
                    return

                if tail in (["record-showcase"], ["record_showcase"]):
                    res = record_showcase_video(
                        pid,
                        scenarios=body.get("scenarios"),
                        opponent_slot=body.get("opponent_slot"),
                        opponent_mod_id=body.get("opponent_mod_id") or None,
                        draw_hitboxes=bool(body.get("draw_hitboxes", False)),
                        scale=max(1, min(4, int(body.get("scale", 4)))),
                        out_path=body.get("out_mp4_path") or body.get("out_path") or None,
                        base_rom=body.get("base_rom") or None,
                        timeout_sec=max(30, min(300, int(body.get("timeout_sec", 120)))),
                    )
                    res["download_url"] = f"/api/v1/projects/{pid}/showcase.mp4"
                    self._send_json(res)
                    return

            self._send_json({"ok": False, "error": f"Unknown API POST endpoint: {path}"}, status=404)
        except RevisionConflictError as exc:
            self._send_json(exc.to_response_dict(), status=409)
        except FileNotFoundError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=400)

    def do_PUT(self) -> None:
        try:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            parts = [p for p in path.split("/") if p]
            if not parts or parts[0] != "api":
                self._send_json({"ok": False, "error": "Not Found"}, status=404)
                return
            sub = parts[2:] if (len(parts) >= 2 and parts[1] == "v1") else parts[1:]
            body = self._read_json()

            if len(sub) >= 3 and sub[0] == "projects":
                pid = sub[1]
                tail = sub[2:]
                with project_write_lock(project_dir(pid)):
                    cur = load_project_json(pid)

                    # PUT /projects/{pid}/palettes
                    if tail == ["palettes"]:
                        if body.get("auto_generate_alt") and "p1" in body:
                            cur["palettes"] = generate_alt_palettes(snap_palette(body["p1"]))
                        else:
                            for pk in ("p1", "p2", "p3", "p4"):
                                if pk in body:
                                    cur["palettes"][pk] = snap_palette(body[pk])
                        rev_meta = save_project_json(pid, cur)
                        self._send_json({"ok": True, "palettes": cur["palettes"], "revision": rev_meta["revision"]})
                        return

                    # PUT /projects/{pid}/slots
                    if tail == ["slots"]:
                        mapping = body.get("slot_to_frame") or body
                        for k, v in mapping.items():
                            cur.setdefault("slot_to_frame", {})[str(int(k))] = str(v)
                        rev_meta = save_project_json(pid, cur)
                        self._send_json({"ok": True, "updated": len(mapping), "revision": rev_meta["revision"]})
                        return

                    # PUT /projects/{pid}/animations/{aid}
                    if len(tail) == 2 and tail[0] == "animations":
                        aid = str(int(tail[1]))
                        kfs = body.get("keyframes") if isinstance(body, dict) else body
                        if not isinstance(kfs, list) or not kfs:
                            raise ValueError("`keyframes` 必须为非空数组")
                        base_rev = body.get("base_revision") or body.get("expected_revision") if isinstance(body, dict) else None
                        if base_rev:
                            cur_rev = get_project_revision(pid, cur)["revision"]
                            if cur_rev != base_rev:
                                raise RevisionConflictError(
                                    f"写入被并发版本保护拦截：请求基线为 {base_rev}，当前工程最新版本为 {cur_rev}，已保护当前修改不覆盖。",
                                    current_revision=cur_rev,
                                    base_revision=str(base_rev),
                                    conflicts=[],
                                    server_project=cur,
                                    reason="stale_revision_reload_required",
                                )
                        cur.setdefault("animations", {})[aid] = kfs
                        rev_meta = save_project_json(pid, cur)
                        fd = compute_anim_frame_data(kfs, cur.get("hitboxes", []))
                        self._send_json({"ok": True, "id": int(aid), "frame_data": fd, "revision": rev_meta["revision"]})
                        return

                    # PUT /projects/{pid}/hitboxes/{hb_id} (B01: Shared-hitbox CoW isolation & splash guard!)
                    if len(tail) == 2 and tail[0] == "hitboxes":
                        hb_id = int(tail[1])
                        base_rev = body.get("base_revision") or body.get("expected_revision") if isinstance(body, dict) else None
                        if base_rev:
                            cur_rev = get_project_revision(pid, cur)["revision"]
                            if cur_rev != base_rev:
                                raise RevisionConflictError(
                                    f"写入被并发版本保护拦截：请求基线为 {base_rev}，当前工程最新版本为 {cur_rev}，已保护当前修改不覆盖。",
                                    current_revision=cur_rev,
                                    base_revision=str(base_rev),
                                    conflicts=[],
                                    server_project=cur,
                                    reason="stale_revision_reload_required",
                                )
                        hbs = cur.get("hitboxes", [])
                        if hb_id < 0 or hb_id >= len(hbs):
                            raise ValueError(f"Hitbox ID {hb_id} 超出范围 (0..{len(hbs)-1})")

                        refs = get_hitbox_slot_references(cur, hb_id)
                        target_anim_raw = body.get("target_anim_id", body.get("anim_id"))
                        allow_shared = bool(body.get("allow_shared_edit", False))
                        max_sl = int(body["max_slots"]) if body.get("max_slots") is not None else None
                        effective_hb_id = hb_id
                        isolated_info: dict[str, Any] | None = None

                        if len(refs) > 1 and not allow_shared:
                            if target_anim_raw is not None:
                                iso = isolate_hitbox_for_animation(
                                    cur,
                                    int(target_anim_raw),
                                    hb_id,
                                    max_slots=max_sl,
                                )
                                if not iso.get("ok"):
                                    cur_rev = get_project_revision(pid, cur)["revision"]
                                    self._send_json({
                                        "ok": False,
                                        "code": "shared_hitbox_cannot_isolate",
                                        "error": iso.get("error") or "无法安全拆分共享判定槽，已中止写入以防连带修改其他招式",
                                        "shared_anims": refs,
                                        "revision": cur_rev,
                                    }, status=409)
                                    return
                                effective_hb_id = int(iso["new_hb_id"])
                                isolated_info = iso
                            else:
                                cur_rev = get_project_revision(pid, cur)["revision"]
                                can_iso, next_slot, iso_err = can_allocate_isolated_hitbox_slot(cur, hb_id, max_slots=max_sl)
                                ref_desc = "、".join(f"#{r['anim_id']} {r['name']}" for r in refs)
                                self._send_json({
                                    "ok": False,
                                    "code": "shared_hitbox_conflict",
                                    "error": (
                                        f"判定槽 #{hb_id} 被多个招式共用（{ref_desc}）。为防只改一招却连带改动其他招式，"
                                        "已拦截写入。请传入 `target_anim_id` 自动拆分独立判定槽，或显式传 `allow_shared_edit=true` 确认联动修改。"
                                    ),
                                    "shared_anims": refs,
                                    "can_isolate": can_iso,
                                    "next_isolated_slot": next_slot,
                                    "isolate_block_reason": iso_err,
                                    "revision": cur_rev,
                                }, status=409)
                                return

                        rec = cur["hitboxes"][effective_hb_id]
                        hb_in = body["hitbox"] if isinstance(body.get("hitbox"), dict) else body
                        for k in ("meta_slot", "attack_hdr", "attack_boxes", "guard_boxes", "hurtboxes", "pushbox"):
                            if k in hb_in:
                                rec[k] = hb_in[k]
                        rev_meta = save_project_json(pid, cur)
                        affected_refs = get_hitbox_slot_references(cur, effective_hb_id)
                        self._send_json({
                            "ok": True,
                            "hitbox": rec,
                            "hitbox_id": effective_hb_id,
                            "new_slot": effective_hb_id,
                            "old_hb_id": hb_id,
                            "isolated": bool(isolated_info and isolated_info.get("isolated")),
                            "linked_edit_confirmed": bool(len(refs) > 1 and allow_shared),
                            "affected_anims": [r["anim_id"] for r in affected_refs],
                            "preserved_anims": (isolated_info or {}).get("preserved_anims", []),
                            "revision": rev_meta["revision"],
                        })
                        return

                    # PUT /projects/{pid}/fx/{fx_key}
                    if len(tail) == 2 and tail[0] == "fx":
                        fkey = tail[1]
                        if fkey not in FX_SPEC_BY_KEY:
                            raise ValueError(f"未知特效槽位: {fkey}")
                        spec = FX_SPEC_BY_KEY[fkey]
                        raw = base64.b64decode(body["pixels_b64"])
                        arr = np.frombuffer(raw, dtype=np.uint8).reshape((spec["h"], spec["w"])).copy()
                        save_fx_frame_npy(pid, fkey, arr)
                        rep_fx = get_project_fx_report(pid)
                        rep_fx["revision"] = get_project_revision(pid)["revision"]
                        self._send_json(rep_fx)
                        return

            self._send_json({"ok": False, "error": f"Unknown API PUT endpoint: {path}"}, status=404)
        except RevisionConflictError as exc:
            self._send_json(exc.to_response_dict(), status=409)
        except FileNotFoundError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=400)

    def do_PATCH(self) -> None:
        try:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            parts = [p for p in path.split("/") if p]
            if not parts or parts[0] != "api":
                self._send_json({"ok": False, "error": "Not Found"}, status=404)
                return
            sub = parts[2:] if (len(parts) >= 2 and parts[1] == "v1") else parts[1:]
            body = self._read_json()

            if len(sub) >= 3 and sub[0] == "projects":
                pid = sub[1]
                tail = sub[2:]

                # PATCH /projects/{pid}/review (stored outside exported JSON)
                if tail == ["review"]:
                    updated = update_project_review_state(pid, body)
                    self._send_json({"ok": True, "review": updated})
                    return

                with project_write_lock(project_dir(pid)):
                    cur = load_project_json(pid)

                    # PATCH /projects/{pid}/profile
                    if tail == ["profile"]:
                        prof = cur.setdefault("profile", {})
                        for k in ("name", "kanji", "title", "author", "version", "dizzy_threshold", "notes"):
                            if k in body:
                                prof[k] = body[k]
                        if "kanji" in body and cur.get("project_kind") != "vanilla_mod":
                            from .project_io import _save_npy_atomic
                            karr = render_kanji_nameplate_32x16(str(body["kanji"])[:4])
                            _save_npy_atomic(project_dir(pid) / "kanji.npy", karr)
                        rev_meta = save_project_json(pid, cur)
                        self._send_json({"ok": True, "profile": prof, "revision": rev_meta["revision"]})
                        return

                    # PATCH /projects/{pid}/skills
                    if tail == ["skills"]:
                        if "vanilla_skill_mode" in body:
                            sm = str(body["vanilla_skill_mode"]).strip().lower()
                            if sm in ("vanilla", "hybrid", "replace"):
                                cur["vanilla_skill_mode"] = sm
                        sk = cur.setdefault("skills", {})
                        for k, v in body.items():
                            if k == "vanilla_skill_mode":
                                continue
                            if isinstance(v, dict) and isinstance(sk.get(k), dict):
                                sk[k].update(v)
                            else:
                                sk[k] = v
                        cur["skills"] = normalize_skills_commands(sk)
                        rev_meta = save_project_json(pid, cur)
                        self._send_json({
                            "ok": True,
                            "revision": rev_meta["revision"],
                            "vanilla_skill_mode": cur.get("vanilla_skill_mode"),
                            "skills": cur["skills"],
                            "command_conflicts": detect_skill_command_conflicts(cur["skills"]),
                            "lint_issues": lint_project_skills(cur),
                        })
                        return

                    # PATCH /projects/{pid}/native-moves
                    if tail == ["native-moves"]:
                        if cur.get("project_kind") != "vanilla_mod":
                            raise ValueError("只有原版角色技能 Mod 工程支持修改原版固有必杀参数")
                        slot = int(cur["vanilla_slot"])
                        rom_b = verify_official_rom()["bytes"]
                        if body.get("reset"):
                            cur["native_move_overrides"] = {"moves": {}, "fx_hitboxes": {}}
                        else:
                            ov = cur.setdefault("native_move_overrides", {"moves": {}, "fx_hitboxes": {}})
                            ov_m = ov.setdefault("moves", {})
                            ov_f = ov.setdefault("fx_hitboxes", {})
                            for mid, mdata in (body.get("moves") or {}).items():
                                if mdata is None:
                                    ov_m.pop(mid, None)
                                elif isinstance(mdata, dict):
                                    dst = ov_m.setdefault(mid, {})
                                    if "hp_threshold" in mdata:
                                        dst["hp_threshold"] = mdata["hp_threshold"]
                                    if isinstance(mdata.get("variants"), dict):
                                        dvars = dst.setdefault("variants", {})
                                        for vk, vdata in mdata["variants"].items():
                                            if vdata is None:
                                                dvars.pop(vk, None)
                                            elif isinstance(vdata, dict):
                                                dvars.setdefault(vk, {}).update(vdata)
                            for hbk, hdata in (body.get("fx_hitboxes") or {}).items():
                                if hdata is None:
                                    ov_f.pop(str(hbk), None)
                                elif isinstance(hdata, dict):
                                    ov_f.setdefault(str(hbk), {}).update(hdata)
                            sm = body.get("scale_melee")
                            if isinstance(sm, dict) and sm.get("move_id") and sm.get("factor") is not None:
                                factor = max(0.1, min(5.0, float(sm["factor"])))
                                vb = get_vanilla_fighter_bundle(slot)
                                mvs_def = decode_native_moves_for_fighter(rom_b, slot, vb["animations"], vb["hitboxes"])
                                target_mv = next((m for m in mvs_def if m["id"] == sm["move_id"]), None)
                                if target_mv:
                                    hb_ids: set[int] = set()
                                    for v in target_mv["variants"]:
                                        hb_ids.update(v.get("melee_hb_slots", []))
                                    hbs = cur.get("hitboxes", [])
                                    orig_hbs = vb["hitboxes"]
                                    for hid in hb_ids:
                                        if 0 <= hid < len(hbs) and 0 <= hid < len(orig_hbs):
                                            oah = orig_hbs[hid].get("attack_hdr")
                                            cah = hbs[hid].get("attack_hdr")
                                            if oah and cah:
                                                cah["damage"] = max(1, min(223, int(round(int(oah["damage"]) * factor))))
                                                cah["chip"] = max(0, min(127, int(round(int(oah["chip"]) * factor))))
                        rev_meta = save_project_json(pid, cur)
                        mvs_live = decode_native_moves_for_fighter(
                            rom_b,
                            slot,
                            cur.get("animations", {}),
                            cur.get("hitboxes", []),
                            overrides=cur.get("native_move_overrides"),
                        )
                        self._send_json({
                            "ok": True,
                            "revision": rev_meta["revision"],
                            "native_move_overrides": cur.get("native_move_overrides"),
                            "native_moves_full": mvs_live,
                            "hitboxes": cur.get("hitboxes") if body.get("scale_melee") else None,
                        })
                        return

                    # PATCH /projects/{pid}/physics
                    if tail == ["physics"]:
                        if body.get("reset") and cur.get("project_kind") == "vanilla_mod" and cur.get("vanilla_slot") is not None:
                            vb = get_vanilla_fighter_bundle(int(cur["vanilla_slot"]))
                            cur["physics"] = dict(vb["physics"])
                            cur.setdefault("profile", {})["dizzy_threshold"] = int(cur["physics"]["dizzy_threshold"])
                            rev_meta = save_project_json(pid, cur)
                            self._send_json({"ok": True, "physics": cur["physics"], "reset": True, "revision": rev_meta["revision"]})
                            return
                        phys = cur.setdefault("physics", {})
                        for k in ("dizzy_threshold", "weight", "walk_speed", "jump_velocity", "gravity", "air_speed", "dash_accel", "dash_decel", "dash_impulse", "dash_param"):
                            if k in body and body[k] is not None:
                                phys[k] = body[k]
                        if "dizzy_threshold" in phys:
                            cur.setdefault("profile", {})["dizzy_threshold"] = int(phys["dizzy_threshold"])
                        rev_meta = save_project_json(pid, cur)
                        self._send_json({"ok": True, "physics": phys, "revision": rev_meta["revision"]})
                        return

                    # PATCH /projects/{pid}/fx
                    if tail == ["fx"]:
                        fxc = normalize_fx_config(cur.get("fx_config"))
                        if "global_style" in body and str(body["global_style"]) in FX_STYLE_IDS:
                            gs = str(body["global_style"])
                            fxc["global_style"] = gs
                            if body.get("apply_to_all", True):
                                for sp in FX_SPRITE_SPECS:
                                    fxc["slot_styles"][sp["key"]] = gs
                        if isinstance(body.get("slot_styles"), dict):
                            for k, v in body["slot_styles"].items():
                                if k in FX_SPEC_BY_KEY and str(v) in FX_STYLE_IDS:
                                    fxc["slot_styles"][k] = str(v)
                        if isinstance(body.get("slot_symmetry"), dict):
                            sym_map = fxc.setdefault("slot_symmetry", {})
                            for k, v in body["slot_symmetry"].items():
                                sv = str(v).strip().lower()
                                if k in FX_SPEC_BY_KEY and sv in FX_SYMMETRY_MODES:
                                    sym_map[k] = sv
                        if body.get("clear_custom"):
                            for sp in FX_SPRITE_SPECS:
                                delete_fx_frame_npy(pid, sp["key"])
                        cur["fx_config"] = fxc
                        rev_meta = save_project_json(pid, cur)
                        rep_fx = get_project_fx_report(pid)
                        rep_fx["revision"] = rev_meta["revision"]
                        self._send_json(rep_fx)
                        return

                    # PATCH /projects/{pid}/voices/{slot}
                    if len(tail) == 2 and tail[0] == "voices":
                        sl = int(tail[1])
                        rep = update_voice_slot_config(pid, sl, body)
                        rep["revision"] = get_project_revision(pid)["revision"]
                        self._send_json(rep)
                        return

            self._send_json({"ok": False, "error": f"Unknown API PATCH endpoint: {path}"}, status=404)
        except RevisionConflictError as exc:
            self._send_json(exc.to_response_dict(), status=409)
        except FileNotFoundError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=400)

    def do_DELETE(self) -> None:
        try:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            parts = [p for p in path.split("/") if p]
            if not parts or parts[0] != "api":
                self._send_json({"ok": False, "error": "Not Found"}, status=404)
                return
            sub = parts[2:] if (len(parts) >= 2 and parts[1] == "v1") else parts[1:]

            # DELETE /projects/{pid}
            if len(sub) == 2 and sub[0] == "projects":
                ok = delete_project(sub[1])
                self._send_json({"ok": ok, "deleted": sub[1]})
                return

            # DELETE /projects/{pid}/frames/{name}
            if len(sub) == 4 and sub[0] == "projects" and sub[2] in ("frame", "frames"):
                pid, fname = sub[1], sub[3]
                with project_write_lock(project_dir(pid)):
                    ok = delete_frame_npy(pid, fname)
                    cur = load_project_json(pid)
                    cur.get("frames_meta", {}).pop(fname, None)
                    rev_meta = save_project_json(pid, cur)
                self._send_json({"ok": ok, "deleted_frame": fname, "revision": rev_meta["revision"]})
                return

            # DELETE /projects/{pid}/fx/{fx_key}
            if len(sub) == 4 and sub[0] == "projects" and sub[2] == "fx":
                pid, fkey = sub[1], sub[3]
                if fkey not in FX_SPEC_BY_KEY:
                    raise ValueError(f"未知特效槽位: {fkey}")
                delete_fx_frame_npy(pid, fkey)
                self._send_json(get_project_fx_report(pid))
                return

            # DELETE /projects/{pid}/voices/{slot}
            if len(sub) == 4 and sub[0] == "projects" and sub[2] == "voices":
                pid, slot = sub[1], int(sub[3])
                rep = delete_voice_slot_wav(pid, slot)
                self._send_json(rep)
                return

            self._send_json({"ok": False, "error": f"Unknown API DELETE endpoint: {path}"}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=400)


class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    """Prevents Windows SO_REUSEADDR silent port hijacking when another process already listens on the port."""

    allow_reuse_address = False

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _is_port_in_use(host: str, port: int) -> bool:
    if port == 0:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.15)
        return s.connect_ex((host, port)) == 0


def start_server(host: str = "127.0.0.1", port: int = 19940) -> ThreadingHTTPServer:
    if port == 0:
        return ExclusiveThreadingHTTPServer((host, 0), StudioHandler)
    for candidate in range(port, port + 20):
        if _is_port_in_use(host, candidate):
            continue
        try:
            return ExclusiveThreadingHTTPServer((host, candidate), StudioHandler)
        except OSError:
            continue
    return ExclusiveThreadingHTTPServer((host, 0), StudioHandler)
