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
)
from .openapi_spec import build_agent_guide, build_openapi_spec
from .playtest import launch_playtest, run_headless_smoke_test
from .project_io import (
    STUDIO_DIR,
    compute_anim_frame_data,
    create_new_project,
    create_original_demo_project,
    delete_frame_npy,
    delete_project,
    delete_voice_slot_wav,
    export_yyhchar_bytes,
    frame_to_png_b64,
    get_project_voices_report,
    get_voice_slot_preview_wav,
    import_yyhchar_bytes,
    list_projects,
    load_frame_npy,
    load_project_json,
    project_dir,
    render_anim_sheet_png,
    render_contact_sheet_png,
    save_frame_npy,
    save_project_json,
    save_voice_slot_wav,
    slice_sprite_sheet_and_import,
    synthesize_default_voices,
    update_voice_slot_config,
    validate_project,
)
from .treasure_tables import ANIM_CATALOG, ANIM_META_BY_ID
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
        port_b64 = frame_to_png_b64(np.load(pdir / "portrait.npy"), pal) if (pdir / "portrait.npy").exists() else ""
        kanji_b64 = frame_to_png_b64(np.load(pdir / "kanji.npy"), pal) if (pdir / "kanji.npy").exists() else ""
        fdir = pdir / "frames"
        slot_map = data.get("slot_to_frame", {})
        inv_slots: dict[str, list[int]] = {}
        for s_k, fn in slot_map.items():
            inv_slots.setdefault(fn, []).append(int(s_k))

        frames_info = []
        total_tiles = 0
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
        v_filled = sum(1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists())
        vb_bytes = (pdir / "voice_bank.bin").stat().st_size if (pdir / "voice_bank.bin").exists() else 0
        return {
            "ok": True,
            "project": data,
            "frames_info": frames_info,
            "total_tiles": total_tiles,
            "portrait_b64": port_b64,
            "kanji_b64": kanji_b64,
            "last_build": build_rep,
            "official_rom": get_official_rom_status(),
            "voice_summary": {
                "slots_filled": v_filled,
                "total_slots": len(VOICE_SLOTS),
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
                self._send_json({
                    "ok": True,
                    "base_url": self._base_url(),
                    "compliance_mode": "mod_only_in_ram_soft_patch",
                    "official_rom": get_official_rom_status(),
                    "palette_roles": PALETTE_SLOT_ROLES,
                    "anim_catalog": ANIM_CATALOG,
                    "voice_slots": VOICE_SLOTS,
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

                    # GET /projects/{pid}/validate
                    if sub[2:] == ["validate"]:
                        self._send_json(validate_project(pid))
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

                    # GET /projects/{pid}/animations/{aid}/preview.png
                    if len(sub) == 5 and sub[2] == "animations" and sub[4] == "preview.png":
                        aid = sub[3]
                        pal_key = (qs.get("pal") or ["p1"])[0]
                        boxes = (qs.get("boxes") or ["1"])[0] != "0"
                        scale = max(1, min(4, int((qs.get("scale") or ["2"])[0])))
                        png = render_anim_sheet_png(pid, aid, pal_key=pal_key, draw_boxes=boxes, scale=scale)
                        self._send_bytes(png, "image/png")
                        return

                    # GET /projects/{pid}/hitboxes/{hb_id}
                    if len(sub) == 4 and sub[2] == "hitboxes":
                        hb_id = int(sub[3])
                        data = load_project_json(pid)
                        hbs = data.get("hitboxes", [])
                        if hb_id < 0 or hb_id >= len(hbs):
                            self._send_json({"ok": False, "error": f"Hitbox #{hb_id} 超出范围"}, status=404)
                            return
                        self._send_json({"ok": True, "hitbox": hbs[hb_id]})
                        return

                    # GET /projects/{pid}/skills
                    if sub[2:] == ["skills"]:
                        data = load_project_json(pid)
                        self._send_json({"ok": True, "skills": data.get("skills", {})})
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

                    # GET /projects/{pid}/export -> .yyhchar download
                    if sub[2:] == ["export"]:
                        zbytes = export_yyhchar_bytes(pid)
                        self._send_bytes(
                            zbytes,
                            "application/octet-stream",
                            extra_headers={"Content-Disposition": f'attachment; filename="{pid}.yyhchar"'},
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

            # POST /projects or /projects/create
            if sub in (["projects"], ["projects", "create"]):
                data = create_new_project(
                    body.get("id", ""),
                    name=body.get("name", "新角色"),
                    kanji=body.get("kanji", "新角"),
                    title=body.get("title", "社区原创斗士"),
                    author=body.get("author", "Community"),
                    clone_from=body.get("clone_from") if "clone_from" in body else "azure_fang",
                )
                self._send_json({"ok": True, "project_id": data["id"], "profile": data["profile"]})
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
                    cur = load_project_json(pid)
                    for key in ("profile", "palettes", "slot_to_frame", "frames_meta", "animations", "hitboxes", "skills", "voices"):
                        if key in body:
                            cur[key] = body[key]
                    if "palettes" in cur:
                        for pk in ("p1", "p2", "p3", "p4"):
                            if pk in cur["palettes"]:
                                cur["palettes"][pk] = snap_palette(cur["palettes"][pk])
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "updated_at": cur["updated_at"]})
                    return

                if tail == ["kanji"]:
                    text = str(body.get("text", "新角"))[:4]
                    karr = render_kanji_nameplate_32x16(text)
                    np.save(project_dir(pid) / "kanji.npy", karr)
                    cur = load_project_json(pid)
                    cur["profile"]["kanji"] = text
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "kanji_b64": frame_to_png_b64(karr, cur["palettes"]["p1"])})
                    return

                if tail == ["portrait"]:
                    raw = _read_binary_payload(body, "png_b64")
                    cur = load_project_json(pid)
                    pal = cur["palettes"]["p1"]
                    idx, _ = encode_portrait_png_to_32x32(raw, pal)
                    np.save(project_dir(pid) / "portrait.npy", idx)
                    self._send_json({"ok": True, "portrait_b64": frame_to_png_b64(idx, pal)})
                    return

                if tail == ["auto_palettes"]:
                    cur = load_project_json(pid)
                    p1 = snap_palette(body.get("p1", cur["palettes"]["p1"]))
                    cur["palettes"] = generate_alt_palettes(p1)
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "palettes": cur["palettes"]})
                    return

                if tail == ["frame_pixels"]:
                    fname = str(body["name"])
                    raw = base64.b64decode(body["pixels_b64"])
                    arr = np.frombuffer(raw, dtype=np.uint8).reshape((CANVAS_H, CANVAS_W)).copy()
                    save_frame_npy(pid, fname, arr)
                    diag = analyze_frame_vdp(arr)
                    cur = load_project_json(pid)
                    cur.setdefault("frames_meta", {}).setdefault(fname, {})
                    cur["frames_meta"][fname].update({
                        "tiles": diag["tiles"],
                        "pieces": diag["pieces"],
                        "edge_clipped": diag["edge_clipped"],
                    })
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "diag": diag})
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
                        target_height=int(body.get("target_height", 68)),
                        strip_greenscreen=bool(body.get("strip_greenscreen", False)),
                        auto_fit=bool(body.get("auto_fit", True)),
                    )
                    self._send_json({"ok": True, "imported_count": len(imported), "frames": imported})
                    return

                if tail == ["voices", "synth-defaults"]:
                    only_empty = bool(body.get("only_empty", False))
                    rep = synthesize_default_voices(pid, only_empty=only_empty)
                    self._send_json(rep)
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
                    activate = bool(body.get("activate", True))
                    res = install_project_as_char_mod(pid, activate_in_launcher=activate)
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
                    )
                    self._send_json(res)
                    return

                if tail in (["smoke_test"], ["smoke-test"]):
                    frames = max(30, min(300, int(body.get("frames", 95))))
                    res = run_headless_smoke_test(pid, frames=frames, base_rom_path=body.get("base_rom") or None)
                    self._send_json(res)
                    return

            self._send_json({"ok": False, "error": f"Unknown API POST endpoint: {path}"}, status=404)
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
                cur = load_project_json(pid)

                # PUT /projects/{pid}/palettes
                if tail == ["palettes"]:
                    if body.get("auto_generate_alt") and "p1" in body:
                        cur["palettes"] = generate_alt_palettes(snap_palette(body["p1"]))
                    else:
                        for pk in ("p1", "p2", "p3", "p4"):
                            if pk in body:
                                cur["palettes"][pk] = snap_palette(body[pk])
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "palettes": cur["palettes"]})
                    return

                # PUT /projects/{pid}/slots
                if tail == ["slots"]:
                    mapping = body.get("slot_to_frame") or body
                    for k, v in mapping.items():
                        cur.setdefault("slot_to_frame", {})[str(int(k))] = str(v)
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "updated": len(mapping)})
                    return

                # PUT /projects/{pid}/animations/{aid}
                if len(tail) == 2 and tail[0] == "animations":
                    aid = str(int(tail[1]))
                    kfs = body.get("keyframes") if isinstance(body, dict) else body
                    if not isinstance(kfs, list) or not kfs:
                        raise ValueError("`keyframes` 必须为非空数组")
                    cur.setdefault("animations", {})[aid] = kfs
                    save_project_json(pid, cur)
                    fd = compute_anim_frame_data(kfs, cur.get("hitboxes", []))
                    self._send_json({"ok": True, "id": int(aid), "frame_data": fd})
                    return

                # PUT /projects/{pid}/hitboxes/{hb_id}
                if len(tail) == 2 and tail[0] == "hitboxes":
                    hb_id = int(tail[1])
                    hbs = cur.get("hitboxes", [])
                    if hb_id < 0 or hb_id >= len(hbs):
                        raise ValueError(f"Hitbox ID {hb_id} 超出范围 (0..{len(hbs)-1})")
                    rec = hbs[hb_id]
                    for k in ("meta_slot", "attack_hdr", "attack_boxes", "guard_boxes", "hurtboxes", "pushbox"):
                        if k in body:
                            rec[k] = body[k]
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "hitbox": rec})
                    return

            self._send_json({"ok": False, "error": f"Unknown API PUT endpoint: {path}"}, status=404)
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
                cur = load_project_json(pid)

                # PATCH /projects/{pid}/profile
                if tail == ["profile"]:
                    prof = cur.setdefault("profile", {})
                    for k in ("name", "kanji", "title", "author", "version", "dizzy_threshold", "notes"):
                        if k in body:
                            prof[k] = body[k]
                    if "kanji" in body:
                        karr = render_kanji_nameplate_32x16(str(body["kanji"])[:4])
                        np.save(project_dir(pid) / "kanji.npy", karr)
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "profile": prof})
                    return

                # PATCH /projects/{pid}/skills
                if tail == ["skills"]:
                    sk = cur.setdefault("skills", {})
                    for k, v in body.items():
                        if isinstance(v, dict) and isinstance(sk.get(k), dict):
                            sk[k].update(v)
                        else:
                            sk[k] = v
                    save_project_json(pid, cur)
                    self._send_json({"ok": True, "skills": sk})
                    return

                # PATCH /projects/{pid}/voices/{slot}
                if len(tail) == 2 and tail[0] == "voices":
                    sl = int(tail[1])
                    rep = update_voice_slot_config(pid, sl, body)
                    self._send_json(rep)
                    return

            self._send_json({"ok": False, "error": f"Unknown API PATCH endpoint: {path}"}, status=404)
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
                ok = delete_frame_npy(pid, fname)
                cur = load_project_json(pid)
                cur.get("frames_meta", {}).pop(fname, None)
                save_project_json(pid, cur)
                self._send_json({"ok": ok, "deleted_frame": fname})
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
